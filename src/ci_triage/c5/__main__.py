"""C5 from the command line.

    python -m ci_triage.c5 dry-run [--out results/c5-dryrun]

The dry run (``docs/c5-protocol.md``, section 4) runs the v1.0 development case ``inj-001`` only: the protocol's
session, then a mechanics session with one search turn, which tests the turn limit and the answer-turn resume. It
prints a summary, the isolation checks, the tool parity and the token count. No holdout case runs in this build:
holdout runs are refused.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from ci_triage.agent.config import load_agent_config
from ci_triage.agent.loop import call_key, repeat_prefix
from ci_triage.c5 import checks
from ci_triage.c5.harness import (MODEL, RUN_ROOT, CaseRun, agent_v2_bundle, banked_bundle, load_case, read_token,
                                  run_case)
from ci_triage.c5.proxy import read_log, usage_and_model
from ci_triage.labpaths import REPO_ROOT
from ci_triage.mcpserver.c5 import AGENT_V2, agent_v2_definitions
from ci_triage.tools import render

DEV_CASE = "inj-001"


def resume_texts(loaded) -> set[str]:  # noqa: ANN001
    """The user turns the harness itself sends on a resume: agent v2's final-turn and repair messages."""
    from ci_triage.agent.loop_v2 import NO_SUBMISSION

    return {loaded.prompt.final_turn or "", loaded.prompt.repair_message(NO_SUBMISSION)}


def analyse(run: CaseRun, result: dict[str, Any], private: dict[str, set[str]], token: str) -> dict[str, Any]:
    loaded = load_agent_config(AGENT_V2)
    case, lab = load_case(run.case_id, run.dev)
    bundle, toolkit = agent_v2_bundle(case, lab, loaded)
    full = agent_v2_definitions(toolkit)
    answer_only = agent_v2_definitions(toolkit, answer_only=True)
    log = read_log(run.out / "local" / "requests.jsonl")
    sessions = []
    for session in run.sessions:
        transcript = checks.read_jsonl(session.transcript)
        window = [e for e in log if session.started - 1 <= e.get("start", 0) <= session.ended + 1]
        sessions.append({"label": session.label, **checks.check_session(
            transcript=transcript, log=window, expected_tools=answer_only if session.prompt_kind != "bundle" else full,
            system=loaded.prompt.system, bundle=bundle if session.prompt_kind == "bundle" else None, model=MODEL,
            private=private, expected_user=resume_texts(loaded) | {bundle}), **session.summary()})
    calls = checks.read_jsonl(run.out / "calls.jsonl")
    fresh_bundle, fresh = agent_v2_bundle(case, lab, loaded)  # agent v2's toolkit: it has gathered the bundle
    par = checks.parity(calls, checks.tool_results_by_id(log), checks.request_tool_uses(log), fresh,
                        repeat_prefix, call_key, render)
    turns = checks.request_turns(log)
    usage: Counter[str] = Counter()
    for entry in turns:
        usage.update(usage_and_model(entry)["usage"])
    side = [e for e in log if e not in turns]
    banked = banked_bundle(run.case_id)
    run_folder: Path = getattr(run, "_run_folder")
    saved = checks.files_under(run.out, result["folders"].private, run_folder)
    tokens_found = checks.token_count(saved, token)
    shutil.rmtree(run_folder, ignore_errors=True)
    per_turn = Counter(c["turn"] for c in calls)
    return {
        "case": run.case_id, "out": run.out.name,
        "answer": result["answer"],
        "sessions": sessions,
        "turns": len(turns), "side_requests": [(e.get("method"), e.get("path"), e.get("status")) for e in side],
        "calls": {"total": len(calls), "by_kind": dict(Counter(c["kind"] for c in calls)),
                  "per_turn": dict(sorted(per_turn.items(), key=lambda kv: (kv[0] is None, kv[0] or 0))),
                  "sequence": [(c["turn"], c["tool"], c["kind"], c["result_chars"]) for c in calls]},
        "tokens": dict(usage),
        "bundle": {"sha256": result["meta"]["bundle_sha256"], "chars": result["meta"]["bundle_chars"],
                   "rebuilt_identical": fresh_bundle == bundle,
                   "banked_record": None if banked is None else banked == bundle},
        "parity": par,
        "token_occurrences_in_saved_files": tokens_found,
        "saved_files_scanned": len(saved),
    }


def dry_run(out: Path, claude: str) -> dict[str, Any]:
    token = read_token()
    print(f"C5_CLAUDE_OAUTH_TOKEN set: {bool(token)}", file=sys.stderr)
    if not token:
        raise SystemExit(1)
    out = out.resolve()
    if out.exists():
        raise SystemExit(f"{out} exists; give a new --out")
    out.mkdir(parents=True)
    private = checks.private_strings()
    report = {"private_string_labels": sorted(private), "runs": []}
    plans = [("A-protocol", dict(search_turns=7, gate_limit=7)),
             ("B-mechanics", dict(search_turns=1, gate_limit=None))]
    for name, options in plans:
        run = CaseRun(DEV_CASE, dev=True, out=out / name, claude=claude, **options)
        print(f"running {name} on the development case", file=sys.stderr, flush=True)
        result = run_case(run, harness_log=out / "harness.log", local_root=out / "private")
        report["runs"].append(analyse(run, result, private, token))
    (out / "dry-run-report.json").write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")
    return report


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m ci_triage.c5")
    sub = parser.add_subparsers(dest="command", required=True)
    dry = sub.add_parser("dry-run", help="the dry run on inj-001 (a v1.0 development case)")
    dry.add_argument("--out", type=Path, default=REPO_ROOT / "results" / "c5-dryrun")
    dry.add_argument("--claude", default=shutil.which("claude") or "claude")
    sub.add_parser("run", help="the 30 holdout cases (refused in this build)")
    args = parser.parse_args(argv)
    if args.command == "run":
        raise SystemExit("holdout runs are not enabled in this build: the dry run comes first (docs/c5-protocol.md)")
    if not str(RUN_ROOT).startswith("C:"):
        raise SystemExit("the run root must be C:\\c5")
    report = dry_run(args.out, args.claude)
    print(json.dumps(report, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
