"""C5's holdout runner and freeze (``docs/c5-protocol.md``, sections 3 to 6, and the runner amendment).

The run: the 30 holdout cases in id order, one attempt each, with the section 6 checks after each attempt.
- An attempt cut off by a plan limit pauses the run until the reset (or 30 minutes if no reset time is given).
  The case is then run again from the start in a new session. The cut-off attempt is kept, ungraded.
- An attempt that ends on another API error is rerun at most twice; then the case is api_error.
- A void case (a failed check) stops the run: the remaining cases wait until the cause is fixed and recorded in
  ``run-notes.md`` (``--void-fixed``). A void case is not rerun.
- A fault before any session (the pre-session bundle check) stops the run.

Folders under the output folder:
- ``cases/<case>/``: the graded attempt; ``attempts/<case>-<n>-<kind>/``: cut-off and API-error attempts;
- ``checks/``, ``private/``, ``harness.log``, ``run-state.json`` and ``run-notes.md`` stay local.

The freeze writes ``MANIFEST.sha256`` (every file in the folder), then scans the files to commit (transcripts,
call logs and answers, and the manifest) for the token (count only) and the private strings. Any hit stops it.

Nothing here prints or returns a diagnosis.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import sys
import time
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Callable

from ci_triage.agent.config import load_agent_config
from ci_triage.agent.loop import call_key, repeat_prefix
from ci_triage.c5 import checks
from ci_triage.c5.harness import (MODEL, SEARCH_TURNS, CaseRun, RunStopped, agent_v2_bundle, banked_bundle, load_case,
                                  read_token, run_case, sha256)
from ci_triage.c5.proxy import read_log, usage_and_model
from ci_triage.labpaths import REPO_ROOT
from ci_triage.mcpserver.c5 import AGENT_V2, agent_v2_definitions
from ci_triage.tools import render

HOLDOUT = [f"inj-{n:03d}" for n in range(61, 91)]
API_RERUNS = 2  # phase B's rule: an API error is rerun at most twice
DEFAULT_PAUSE_S = 30 * 60
RESET_MARGIN_S = 120
MAX_PAUSES = 24
FINAL = ("done", "void", "api_error")
COMMITTED = re.compile(r"^(cases|attempts)/[^/]+/(transcript-[^/]+\.jsonl|calls\.jsonl|answer\.json)$")
MANIFEST = "MANIFEST.sha256"


# -- the checks on one attempt (section 6) -------------------------------------------------------------------------
def check_attempt(run: CaseRun, result: dict[str, Any], private: dict[str, set[str]], token: str) -> dict[str, Any]:
    """Section 6's checks, as counts and check results only. Removes the run folder after the token scan."""
    loaded = load_agent_config(AGENT_V2)
    case, lab = load_case(run.case_id, run.dev)
    bundle, toolkit = agent_v2_bundle(case, lab, loaded)
    full = agent_v2_definitions(toolkit)
    answer_only = agent_v2_definitions(toolkit, answer_only=True)
    log = read_log(run.out / "local" / "requests.jsonl")
    failures: list[str] = []
    sessions = []
    versions: set[str] = set()
    calls_path = run.out / "calls.jsonl"
    calls = checks.read_jsonl(calls_path)
    # 1. every call is the server's, or a misnamed call that never ran (deviation D1)
    tool_check = checks.tool_call_check(transcripts=[checks.read_jsonl(s.transcript) for s in run.sessions],
                                        log=log, calls=calls, server_tools={t["name"] for t in full})
    failures += tool_check["failures"]
    misnamed_ids = {m["id"] for m in tool_check["misnamed"]}
    for session in run.sessions:
        transcript = checks.read_jsonl(session.transcript)
        versions.update(str(e.get("claude_code_version")) for e in checks.init_events(transcript))
        window = [e for e in log if session.started - 1 <= e.get("start", 0) <= session.ended + 1]
        found = checks.check_session(
            transcript=transcript, log=window, expected_tools=answer_only if session.prompt_kind != "bundle" else full,
            system=loaded.prompt.system, bundle=bundle if session.prompt_kind == "bundle" else None, model=MODEL,
            private=private, expected_user=checks.resume_texts(loaded) | {bundle}, misnamed_ids=misnamed_ids)
        failures += [f"{session.label}: {f}" for f in found["failures"]]
        summary = session.summary()
        sessions.append({"label": session.label, "ok": found["ok"], "failures": found["failures"],
                         "notes": found["notes"], "turns": found["turns"], "models": found["models"],
                         "tools_offered": len(found["tools_offered"]), "wall_time_s": summary["wall_time_s"],
                         "result_subtype": summary["result_subtype"], "ended_by_harness": summary["ended_by_harness"]})
    # 4. the bundle check, again after the session
    sent = result["meta"]["bundle_sha256"]
    banked = banked_bundle(run.case_id)
    if sent != sha256(bundle):
        failures.append("bundle check: the bundle sent is not the one agent v2's code builds")
    if not run.dev and (not banked or sha256(banked) != sent):
        failures.append("bundle check: the bundle sent differs from agent v2's banked record")
    # 3. no case id in the call log either
    if calls_path.exists() and checks.CASE_ID.search(calls_path.read_text(encoding="utf-8")):
        failures.append("a case id is in the call log")
    # 6. the token in no kept file
    run_folder: Path = getattr(run, "_run_folder")
    saved = checks.files_under(run.out, result["folders"].private, run_folder)
    occurrences = checks.token_count(saved, token)
    if occurrences:
        failures.append(f"the token occurs {occurrences} times in the kept files")
    shutil.rmtree(run_folder, ignore_errors=True)
    fresh_bundle, fresh = agent_v2_bundle(case, lab, loaded)  # a toolkit that has gathered the bundle
    par = checks.parity(calls, checks.tool_results_by_id(log), checks.request_tool_uses(log), fresh,
                        repeat_prefix, call_key, render)
    turns = checks.request_turns(log)
    usage: Counter[str] = Counter()
    for entry in turns:
        usage.update(usage_and_model(entry)["usage"])
    return {
        "ok": not failures, "failures": failures, "sessions": sessions,
        "claude_code_versions": sorted(versions),
        "turns": len(turns), "refused_requests": sum(1 for e in log if e.get("refused")),
        "calls": {"total": len(calls) + len(misnamed_ids), "server": len(calls), "misnamed": len(misnamed_ids),
                  "per_turn": dict(Counter(str(c["turn"]) for c in calls))},
        "misnamed_calls": [{"name": m["name"], "turn": m["turn"]} for m in tool_check["misnamed"]],
        "tokens": dict(usage),
        "wall_time_s": round(sum(s.ended - s.started for s in run.sessions), 1),
        "parity": {k: par[k] for k in ("compared", "identical_to_server", "identical_to_model_input")},
        "token_occurrences_in_kept_files": occurrences, "kept_files_scanned": len(saved),
    }


# -- pauses ----------------------------------------------------------------------------------------------------------
EPOCH = re.compile(r"\b(\d{10})\b")
CLOCK = re.compile(r"resets?\s+(?:at\s+)?(\d{1,2})(?::(\d{2}))?\s*([ap]m)\b", re.IGNORECASE)


def pause_seconds(detail: str, now: float) -> tuple[float, str]:
    """How long to wait for a plan limit's reset, from the error's text: a Unix time, a clock time, or neither."""
    match = EPOCH.search(detail)
    if match and now < int(match[1]) <= now + 7 * 24 * 3600:
        return int(match[1]) - now + RESET_MARGIN_S, "reset time in the error (Unix time)"
    match = CLOCK.search(detail)
    if match:
        hour = int(match[1]) % 12 + (12 if match[3].lower() == "pm" else 0)
        current = datetime.fromtimestamp(now)
        reset = current.replace(hour=hour, minute=int(match[2] or 0), second=0, microsecond=0)
        if reset <= current:
            reset += timedelta(days=1)
        return reset.timestamp() - now + RESET_MARGIN_S, "reset time in the error (clock time)"
    return float(DEFAULT_PAUSE_S), "no reset time in the error: the default pause"


# -- the run -----------------------------------------------------------------------------------------------------------
def iso(t: float) -> str:
    return datetime.fromtimestamp(t).astimezone().isoformat(timespec="seconds")


def harness_commit() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO_ROOT, capture_output=True, text=True,
                              timeout=30).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def load_state(out: Path) -> dict[str, Any]:
    path = out / "run-state.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {"cases": {}, "pauses": [], "notes": [], "runs": []}


def save_state(out: Path, state: dict[str, Any]) -> None:
    path = out / "run-state.json"
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)
    write_run_notes(out, state)


def write_run_notes(out: Path, state: dict[str, Any]) -> None:
    lines = ["# C5 run notes", "", "Written by the runner (`ci_triage.c5.runner`). No diagnosis is recorded here.", ""]
    for run in state["runs"]:
        lines.append(f"- run started {run['started']} at harness commit `{run['commit']}`"
                     + (f", ended {run['ended']}" if run.get("ended") else "")
                     + (f", stopped: {run['stopped']}" if run.get("stopped") else ""))
    lines += ["", "## Cases", ""]
    for case_id, record in state["cases"].items():
        kinds = ", ".join(f"{a['n']}: {a['kind']}{'' if a['ok'] else ' (checks failed)'}" for a in record["attempts"])
        lines.append(f"- {case_id}: {record.get('status', 'not finished')} (attempts {kinds or 'none'})"
                     + (f"; void: {'; '.join(record['void_reasons'])}" if record.get("status") == "void" else ""))
    lines += ["", "## Pauses", ""]
    lines += [f"- {p['case']} attempt {p['attempt']}: paused {p['from']} to {p['until']} ({p['why']})"
              for p in state["pauses"]] or ["- none"]
    lines += ["", "## Notes", ""] + ([f"- {n}" for n in state["notes"]] or ["- none"])
    (out / "run-notes.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def run_holdout(out: Path, claude: str, *, cases: list[str] | None = None, void_fixed: str | None = None, dev: bool = False,
                sleep: Callable[[float], None] = time.sleep, now: Callable[[], float] = time.time,
                log: Callable[[str], None] = lambda m: print(m, file=sys.stderr, flush=True)) -> dict[str, Any]:
    token = read_token()
    log(f"C5_CLAUDE_OAUTH_TOKEN set: {bool(token)}")
    if not token:
        raise RunStopped("the plan token is not set")
    out = Path(out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    state = load_state(out)
    voids = [c for c, r in state["cases"].items() if r.get("status") == "void"]
    if voids and not void_fixed and not state.get("void_fixed_for", []) == voids:
        raise RunStopped(f"void cases {voids} stopped the run: fix the cause, then resume with --void-fixed <note>")
    if void_fixed:
        state["notes"].append(f"{iso(now())}: after void {voids}: {void_fixed}")
        state["void_fixed_for"] = voids
    run_record = {"started": iso(now()), "commit": harness_commit()}
    state["runs"].append(run_record)
    running = out / "running"
    for leftover in sorted(running.glob("*")) if running.exists() else []:  # an attempt the runner did not finish
        case_id = leftover.name.rsplit("-", 1)[0]
        record = state["cases"].setdefault(case_id, {"attempts": []})
        n = len(record["attempts"]) + 1
        dest = out / "attempts" / f"{case_id}-{n}-interrupted"
        dest.parent.mkdir(parents=True, exist_ok=True)
        leftover.rename(dest)
        record["attempts"].append({"n": n, "kind": "interrupted", "folder": dest.relative_to(out).as_posix(),
                                   "ok": False, "failures": ["the runner stopped during this attempt"]})
        state["notes"].append(f"{iso(now())}: {case_id} attempt {n} was interrupted; kept ungraded and rerun")
    save_state(out, state)
    private = checks.private_strings()
    try:
        for case_id in cases or HOLDOUT:
            record = state["cases"].setdefault(case_id, {"attempts": []})
            if record.get("status") in FINAL:
                continue
            while True:
                n = len(record["attempts"]) + 1
                folder = running / f"{case_id}-{n}"
                run = CaseRun(case_id, dev=dev, out=folder, claude=claude, search_turns=SEARCH_TURNS,
                              gate_limit=SEARCH_TURNS)
                started = now()
                log(f"{case_id} attempt {n}: running")
                result = run_case(run, harness_log=out / "harness.log", local_root=out / "private")
                check = check_attempt(run, result, private, token)
                kind = run.failure["kind"] if run.failure else "graded"
                dest = out / "cases" / case_id if kind == "graded" else out / "attempts" / f"{case_id}-{n}-{kind}"
                dest.parent.mkdir(parents=True, exist_ok=True)
                folder.rename(dest)
                (out / "checks").mkdir(exist_ok=True)
                (out / "checks" / f"{dest.name}.json").write_text(json.dumps(check, indent=1, ensure_ascii=False),
                                                                 encoding="utf-8")
                record["attempts"].append({"n": n, "kind": kind, "folder": dest.relative_to(out).as_posix(),
                                           "started": iso(started), "ended": iso(now()), "ok": check["ok"],
                                           "failures": check["failures"],
                                           "misnamed_calls": len(check.get("misnamed_calls", []))})
                log(f"{case_id} attempt {n}: {kind}, checks {'pass' if check['ok'] else 'FAIL'}")
                if kind == "graded":
                    record["status"] = "done" if check["ok"] else "void"
                    if not check["ok"]:
                        record["void_reasons"] = check["failures"]
                        save_state(out, state)
                        raise RunStopped(f"{case_id} is void ({len(check['failures'])} failed checks); the "
                                         f"remaining cases wait until the cause is fixed (section 6)")
                    break
                if kind == "limit":
                    if len(state["pauses"]) >= MAX_PAUSES:
                        save_state(out, state)
                        raise RunStopped(f"{MAX_PAUSES} pauses for plan limits: stopped; resume later")
                    wait, why = pause_seconds(run.failure["detail"], now())
                    state["pauses"].append({"case": case_id, "attempt": n, "from": iso(now()),
                                            "until": iso(now() + wait), "seconds": round(wait), "why": why})
                    save_state(out, state)
                    log(f"plan limit: paused until {iso(now() + wait)} ({why})")
                    sleep(wait)
                    continue
                api_errors = sum(1 for a in record["attempts"] if a["kind"] == "api_error")
                if api_errors > API_RERUNS:
                    record["status"] = "api_error"
                    save_state(out, state)
                    break
                save_state(out, state)
        run_record["ended"] = iso(now())
    except RunStopped as stop:
        run_record["stopped"] = str(stop)
        raise
    finally:
        save_state(out, state)
    return state


# -- check 1 again, on the saved files (deviation D1) ----------------------------------------------------------------
SERVER_TOOLS = ("extract_failure_block", "get_file", "get_job_log", "get_jobs", "get_run", "list_runs",
                "submit_diagnosis")


def recheck_tool_calls(out: Path) -> dict[str, dict[str, Any]]:
    """Check 1 under deviation D1 on every kept attempt (``cases/`` and ``attempts/``), from its saved transcripts,
    request log and call log. Counts, names and turns only."""
    out = Path(out).resolve()
    found = {}
    for folder in sorted([*out.glob("cases/*"), *out.glob("attempts/*")]):
        transcripts = [checks.read_jsonl(p) for p in sorted(folder.glob("transcript-*.jsonl"))]
        result = checks.tool_call_check(transcripts=transcripts, log=read_log(folder / "local" / "requests.jsonl"),
                                        calls=checks.read_jsonl(folder / "calls.jsonl"), server_tools=set(SERVER_TOOLS))
        found[folder.relative_to(out).as_posix()] = {
            "ok": result["ok"], "failures": result["failures"],
            "misnamed_calls": [{"name": m["name"], "turn": m["turn"]} for m in result["misnamed"]]}
    return found


# -- the freeze --------------------------------------------------------------------------------------------------------
def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def freeze(out: Path, *, cases: list[str] | None = None, token: str | None = None,
           private: dict[str, set[str]] | None = None) -> dict[str, Any]:
    """Scan the files to commit, then write the manifest. Returns the files to force-add (relative to the
    repository when ``out`` is inside it) and the scan's counts. Any hit raises ``RunStopped``."""
    out = Path(out).resolve()
    state = load_state(out)
    unfinished = [c for c in cases or HOLDOUT if state["cases"].get(c, {}).get("status") not in FINAL]
    if unfinished:
        raise RunStopped(f"cases not finished: {unfinished}")
    if (out / "running").exists() and any((out / "running").iterdir()):
        raise RunStopped("an attempt is still in running/")
    token = read_token() if token is None else token
    private = checks.private_strings() if private is None else private
    files = [p for p in checks.files_under(out) if p.name != MANIFEST]
    commit = [p for p in files if COMMITTED.match(p.relative_to(out).as_posix())]
    hits: dict[str, int] = {}
    token_hits = 0
    for path in commit:
        text = path.read_text(encoding="utf-8", errors="replace")
        token_hits += checks.token_count([path], token)
        for label, n in checks.count_private(text, private).items():
            if label != "case id":  # case ids are checked per case (check 3); the folder names hold them
                hits[label] = hits.get(label, 0) + n
    scan = {"files_scanned": len(commit), "token_occurrences": token_hits, "private_hits": hits}
    if token_hits or hits:
        raise RunStopped(f"the privacy scan found {token_hits} token occurrences and {hits}: nothing is committed")
    lines = [f"{file_sha256(p)}  {p.relative_to(out).as_posix()}" for p in sorted(files)]
    (out / MANIFEST).write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    to_add = commit + [out / MANIFEST]
    manifest_scan = checks.count_private((out / MANIFEST).read_text(encoding="utf-8"), private)
    manifest_scan.pop("case id", None)
    if manifest_scan or checks.token_count([out / MANIFEST], token):
        (out / MANIFEST).unlink()
        raise RunStopped(f"the manifest holds private strings {manifest_scan}: nothing is committed")
    scan["files_scanned"] += 1

    def shown(p: Path) -> str:
        try:
            return p.relative_to(REPO_ROOT).as_posix()
        except ValueError:
            return p.as_posix()
    return {"files": [shown(p) for p in to_add], "manifest_entries": len(lines), "scan": scan}
