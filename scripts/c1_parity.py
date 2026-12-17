"""C1 parity check, run by hand (it calls GitHub; never run in CI): live vs replay, tool by tool.

For 6 lab v1.1 cases, the first holdout case of each category in index order, every tool is called through a
full-mode toolkit over ``ReplaySource`` and over ``LiveSource`` with the same arguments, every page of paged
results included, and the two rendered outputs (the JSON a model reads) are compared. The evidence bundle
agent v2 starts from is compared too, in both modes, and so is the rules v1 diagnosis (no model).

Each difference is put in a class by the rules in ``classify`` below, written after the first run had shown the
differences; a difference no rule explains is "UNEXPECTED". Ground truth is read only to pick the cases.

    GITHUB_TOKEN=... python scripts/c1_parity.py --out reports/c1-parity.md --json <scratch>/c1-parity.json
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from ci_triage.evaluation.ground_truth import load_ground_truth
from ci_triage.labpaths import default_lab_dir
from ci_triage.live import LAB_REPO, GitHubClient, LiveSource
from ci_triage.live.evidence import build_bundle
from ci_triage.predictors.base import CaseView
from ci_triage.predictors.rules import RulesPredictor
from ci_triage.replay import ReplaySource, load_cases, load_lab
from ci_triage.tools import Toolkit, render
from ci_triage.tools.models import NotAvailableResult

CATEGORIES = ("real_regression", "flaky", "dependency", "environment", "timeout", "build")
NOTES_MARKER = "<!-- written by hand below; kept when this script rewrites the file -->"
BLOCKED_PROBES = ("README.md", "LICENSE", "CHANGELOG.md", "docs", "docs/app-README.md", "injections",
                  "injections/index.json")


def _next_offset(result) -> int | None:  # noqa: ANN001
    if isinstance(result, NotAvailableResult):
        return None
    if hasattr(result, "next_offset"):
        return result.next_offset
    return result.files[0].next_offset if getattr(result, "files", None) else None


def pages(toolkit: Toolkit, tool: str, args: dict) -> list:
    out = [toolkit.call(tool, {**args, "offset": 0})]
    while (offset := _next_offset(out[-1])) is not None:
        out.append(toolkit.call(tool, {**args, "offset": offset}))
    return out


def json_diff(a: Any, b: Any, path: str = "$") -> list[str]:
    """Paths where two JSON values differ (at most a few per branch)."""
    if type(a) is not type(b):
        return [path]
    if isinstance(a, dict):
        return [d for key in sorted(set(a) | set(b)) for d in json_diff(a.get(key), b.get(key), f"{path}.{key}")]
    if isinstance(a, list):
        if len(a) != len(b):
            return [f"{path} (length {len(a)} vs {len(b)})"]
        return [d for i, (x, y) in enumerate(zip(a, b)) for d in json_diff(x, y, f"{path}[{i}]")]
    return [] if a == b else [path]


def classify(tool: str, args: dict, replay: Any, live: Any, paths: list[str]) -> tuple[str, str]:
    """(class, explanation) of one difference; "UNEXPECTED" when no rule explains it. Each rule checks its claim."""
    if tool == "bundle (full)" and "no earlier successful run found" in live and paths == ["DIFF"]:
        return "expected: follows list_runs", "no baseline among the runs live list_runs shows, so no diff"
    if tool == "rules v1 diagnosis (full)":
        return "expected: follows list_runs", "no baseline among the runs live list_runs shows, so no diff for rule 6"
    if not isinstance(live, dict):
        return "UNEXPECTED", ""
    r_avail, l_avail = replay.get("available", True), live.get("available", True)
    if tool == "list_runs":
        r_runs = {run["id"]: run for run in replay.get("runs", [])}
        l_runs = {run["id"]: run for run in live.get("runs", [])}
        both = set(r_runs) & set(l_runs)
        if any(r_runs[i] != l_runs[i] for i in both):
            return "UNEXPECTED", "a run listed by both differs"
        cap = " (cut by the tool's 4,000-character cap)" if "size cap" in (live.get("note") or "") else ""
        return ("expected: no case scope, no cutoff",
                f"replay lists the case's {len(r_runs)} in-scope runs; live lists the newest {len(l_runs)} of "
                f"{live.get('total_count')} runs on main{cap}; {len(both)} in both, identical where both list one")
    if tool in ("get_job_log", "extract_failure_block") and not r_avail and not l_avail \
            and "conclusion: skipped" in replay.get("reason", "") and live.get("reason") == "not found":
        return "expected: both refuse", "a skipped job has no log; the refusals are worded differently"
    if tool in ("get_job_log", "extract_failure_block") and not r_avail and l_avail and args.get("_baseline"):
        return "expected: no case scope", "the replay serves no log of the baseline run's jobs; live serves them"
    if tool in ("get_job_log", "extract_failure_block") and not r_avail and l_avail \
            and "no log was saved" in replay.get("reason", ""):
        return "expected: replay has saved logs only", "the lab saved no log for this job; GitHub has one"
    if tool == "get_jobs" and not r_avail and l_avail and "not captured" in replay.get("reason", ""):
        return "expected: lab snapshot gap", "the lab did not snapshot this run's jobs (K1); GitHub has them"
    if tool == "get_commit" and replay.get("diff_note") and set(paths) <= {"$.diff_note", "$.hidden_files", "$.files"}:
        return "expected: no case scope", "the replay withholds the baseline commit's own diff; live shows it"
    if tool == "get_file" and replay.get("type") == "dir" and live.get("type") == "dir":
        missing = {e["name"] for e in replay["entries"]} - {e["name"] for e in live["entries"]}
        extra = {e["name"] for e in live["entries"]} - {e["name"] for e in replay["entries"]}
        if missing == {"README.md"} and not extra:
            return "expected: release file refused", "only README.md is missing live (replay rule 6 serves the app's)"
    if tool == "get_file" and args.get("path") == "README.md" and r_avail and live.get("reason") == "not found":
        return "expected: release file refused", "replay serves the application's README (rule 6); live refuses it"
    return "UNEXPECTED", ""


def tool_calls(case, replay: ReplaySource) -> list[tuple[str, dict]]:  # noqa: ANN001
    """The calls compared for one case: every tool, on what the case's own run, baseline and diff name."""
    toolkit = Toolkit(replay)
    eval_run, base_run = case.eval_run_id, replay._baseline_run_id  # noqa: SLF001 - a script, reading only
    base_sha, head_sha = replay.baseline_commit, case.eval_commit
    calls: list[tuple[str, dict]] = [("list_runs", {"limit": 100}), ("list_runs", {"limit": 5}),
                                     ("get_run", {"run_id": eval_run}), ("get_run", {"run_id": base_run}),
                                     ("get_jobs", {"run_id": eval_run}), ("get_jobs", {"run_id": base_run})]
    for run_id, baseline in ((eval_run, False), (base_run, True)):
        jobs = toolkit.call("get_jobs", {"run_id": run_id})
        for job in getattr(jobs, "jobs", []):
            calls += [("get_job_log", {"job_id": job.id, "_baseline": baseline}),
                      ("extract_failure_block", {"job_id": job.id, "_baseline": baseline})]
    calls += [("get_commit", {"sha": head_sha}), ("get_commit", {"sha": "HEAD"}), ("get_commit", {"sha": base_sha}),
              ("compare", {"base": base_sha, "head": head_sha}), ("compare", {"base": base_sha, "head": "HEAD"})]
    changed = [f.filename for f in toolkit.call("compare", {"base": base_sha, "head": head_sha}).files]
    for name in changed:
        calls += [("get_commit", {"sha": head_sha, "path": name}),
                  ("compare", {"base": base_sha, "head": head_sha, "path": name})]
    calls += [("get_file", {"path": ""}), ("get_file", {"path": ".github/workflows/ci.yml"}),
              ("get_file", {"path": "tests"}), ("get_file", {"path": "", "ref": base_sha})]
    for name in changed:
        calls += [("get_file", {"path": name}), ("get_file", {"path": name, "ref": base_sha})]
    calls += [("get_file", {"path": probe}) for probe in BLOCKED_PROBES]
    return calls


class CutListing:
    """Pass B only (a diagnostic, not part of the live source): live data, but ``list_runs`` leaves out runs created
    after the replay's cutoff for the case, as the replay's no-time-travel rule does. Other cases' earlier runs
    stay, so the case scope still differs."""

    def __init__(self, live: LiveSource, cutoff) -> None:  # noqa: ANN001
        self._live, self._cutoff, self._runs = live, cutoff, None
        self.target = live.target

    def __getattr__(self, name: str):  # noqa: ANN204
        return getattr(self._live, name)

    def list_runs(self, branch: str = "main", limit: int = 100):  # noqa: ANN201
        from datetime import datetime
        if self._runs is None:
            listing = self._live.list_runs(branch, limit=1000)
            ts = lambda v: datetime.fromisoformat(v.replace("Z", "+00:00"))  # noqa: E731
            self._runs = [r for r in listing["workflow_runs"] if ts(r["created_at"]) <= self._cutoff]
        return {"total_count": len(self._runs), "workflow_runs": self._runs[: max(limit, 0)]}


PAGED = {"get_job_log", "get_file"}


def compare_case(case, category: str, lab, client: GitHubClient, cut: bool = False) -> list[dict]:  # noqa: ANN001
    replay = ReplaySource(case, lab)
    live = LiveSource(LAB_REPO, case.eval_run_id, client)
    if cut:
        live = CutListing(live, replay.cutoff)
    passname = "B" if cut else "A"
    rows = []
    for tool, args in tool_calls(case, replay):
        if cut and tool != "list_runs":
            continue
        call_args = {k: v for k, v in args.items() if not k.startswith("_")}
        rt, lt = Toolkit(replay), Toolkit(live)
        paged = tool in PAGED or (tool in ("get_commit", "compare") and "path" in call_args)
        r_out = pages(rt, tool, call_args) if paged else [rt.call(tool, call_args)]
        l_out = pages(lt, tool, call_args) if paged else [lt.call(tool, call_args)]
        r_json = [json.loads(render(x)) for x in r_out]
        l_json = [json.loads(render(x)) for x in l_out]
        errors = [c.error for c in lt.calls if c.error]
        row = {"pass": passname, "case": case.case_id, "category": category, "tool": tool, "args": call_args,
               "pages": [len(r_json), len(l_json)], "identical": r_json == l_json, "live_errors": errors}
        if not row["identical"]:
            first = next(i for i, (a, b) in enumerate(zip(r_json, l_json)) if a != b) if len(r_json) == len(l_json) else 0
            paths = json_diff(r_json[first], l_json[first]) if len(r_json) == len(l_json) else ["(page count)"]
            row["paths"] = paths[:8]
            row["class"], row["why"] = classify(tool, args, r_json[first], l_json[first], paths)
            row["replay"], row["live"] = r_json[first], l_json[first]
        rows.append(row)
    for mode in ("log-only", "full"):
        r_bundle, _ = build_bundle(replay, mode)
        l_bundle, l_kit = build_bundle(live, mode)
        r_text, l_text = r_bundle.user_message(), l_bundle.user_message()
        row = {"pass": passname, "case": case.case_id, "category": category, "tool": f"bundle ({mode})", "args": {},
               "identical": r_text == l_text, "live_errors": [c.error for c in l_kit.calls if c.error]}
        if not row["identical"]:
            row["paths"] = [s.title for s, t in zip(r_bundle.sections, l_bundle.sections) if s.text != t.text]
            row["class"], row["why"] = classify(row["tool"], {}, {}, l_text, row["paths"])
            row["replay"], row["live"] = r_text, l_text
        rows.append(row)
        r_rules = RulesPredictor().predict(CaseView(case.eval_run_id), _kit(replay, case, mode))
        l_rules = RulesPredictor().predict(CaseView(case.eval_run_id), _kit(live, case, mode))
        row = {"pass": passname, "case": case.case_id, "category": category, "tool": f"rules v1 diagnosis ({mode})", "args": {},
               "identical": r_rules == l_rules, "rule": [r_rules.root_cause.split(":")[0], l_rules.root_cause.split(":")[0]],
               "live_errors": []}
        if not row["identical"]:
            row["paths"] = json_diff(r_rules.model_dump(mode="json"), l_rules.model_dump(mode="json"))
            row["class"], row["why"] = classify(row["tool"], {}, {}, {}, row["paths"])
            row["replay"], row["live"] = r_rules.model_dump(mode="json"), l_rules.model_dump(mode="json")
        rows.append(row)
    if cut:  # pass B must explain itself: a difference that only the listing explains is not explained here
        for row in rows:
            if row.get("class", "").startswith("expected: follows list_runs"):
                row["class"], row["why"] = "UNEXPECTED", "differs even with the listing cut at the case"
    return rows


def _kit(source, case, mode):  # noqa: ANN001, ANN202
    from ci_triage.tools import make_toolkit
    return make_toolkit(source, case.eval_commit, mode)


def markdown(rows: list[dict], requests: int) -> str:
    lines = ["# C1 parity: live GitHub vs replay", "",
             f"Generated by `scripts/c1_parity.py`: {len(rows)} comparisons, {requests} HTTP requests. Each row "
             "compares the rendered output (every page) of the same call through a full-mode toolkit over "
             "`ReplaySource` and over `LiveSource`, or the bundle and the rules v1 diagnosis built over each.", "",
             "- **Pass A**: live as it is.",
             "- **Pass B** (diagnostic): live, with `list_runs` cut at the replay's cutoff for the case, so runs created "
             "after the case are left out; only the calls that read the run listing are repeated.", ""]
    for passname in ("A", "B"):
        mine = [r for r in rows if r["pass"] == passname]
        cases = list(dict.fromkeys((r["case"], r["category"]) for r in mine))
        lines += [f"## Pass {passname}", "", "| case | category | calls | identical | different |", "|---|---|---|---|---|"]
        for case, category in cases:
            these = [r for r in mine if r["case"] == case]
            lines.append(f"| {case} | {category} | {len(these)} | {sum(r['identical'] for r in these)} | "
                         f"{sum(not r['identical'] for r in these)} |")
        diffs = [r for r in mine if not r["identical"]]
        lines += ["", f"Differences ({len(diffs)}):", "", "| case | tool | arguments | where | class | explanation |",
                  "|---|---|---|---|---|---|"]
        for r in diffs:
            where = ", ".join(r.get("paths", []))[:100]
            lines.append(f"| {r['case']} | {r['tool']} | `{json.dumps(r['args'])}` | {where} | {r['class']} | {r['why']} |")
        counts = Counter(r["class"] for r in diffs)
        lines += ["", "Classes: " + (", ".join(f"{k}: {v}" for k, v in sorted(counts.items())) or "none"), ""]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--out", type=Path, help="write the Markdown table here")
    parser.add_argument("--json", type=Path, help="write every row, outputs included, here")
    args = parser.parse_args()
    lab = load_lab()
    truth = load_ground_truth(default_lab_dir())
    holdout = load_cases(lab, added_in="1.1")
    chosen = [(next(c for c in holdout if truth[c.case_id].category == cat), cat) for cat in CATEGORIES]
    client = GitHubClient(os.environ.get("GITHUB_TOKEN"))
    print(f"GITHUB_TOKEN set: {client.token_set}", file=sys.stderr)
    rows = []
    for case, category in chosen:
        print(f"{case.case_id} ({category}) ...", file=sys.stderr)
        rows += compare_case(case, category, lab, client)
    for case, category in chosen:
        print(f"{case.case_id} ({category}), pass B ...", file=sys.stderr)
        rows += compare_case(case, category, lab, client, cut=True)
    text = markdown(rows, client.requests)
    print(text)
    if args.out:
        old = args.out.read_text(encoding="utf-8") if args.out.exists() else ""
        notes = old[old.index(NOTES_MARKER):] if NOTES_MARKER in old else NOTES_MARKER + "\n"
        args.out.write_text(text + "\n" + notes, encoding="utf-8", newline="\n")
    if args.json:
        args.json.write_text(json.dumps(rows, indent=1, default=str), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
