"""C5: the analysis of Claude Code's 30 holdout outputs, as ``docs/c5-protocol.md`` section 7 says (with D1, D2).

    python scripts/c5_analysis.py [--frozen results/c5-claude-code] [--out results/c5-analysis]

Reads the frozen folder only through its manifest: every file it reads must have the SHA-256 the manifest gives.
It changes no frozen file. It makes no model call; the only tool calls are the offline replay of the recorded
calls, which rebuilds the toolkit's call log as agent v2's runner graded it.

**Grading (grader v2.1, as agent v2's runner, ``evaluation.agent_run``).** For each case:
- the toolkit gathers agent v2's bundle (its SHA-256 must be the banked record's), then replays every call the
  server ran (call-log kind ``tool``), and each replayed output must equal the one the session received;
- ``calls``: the toolkit's calls (the bundle's, then the session's own); ``sections``: the bundle's sections plus
  the outputs of the session's own calls; ``seen_calls``: the session's own calls;
- the diagnosis is the recorded answer; invalid_output is graded with no diagnosis (wrong).

**Primary.** A void case (D1: inj-073; D2: inj-084) is graded with no diagnosis, wrong. One exact two-sided
McNemar test against agent v2, Gemini, log-only (its banked v2.1 grades), at alpha = 0.05.
**S1.** The same with both void cases graded by their recorded answers; reported after the primary, not a test.
**Descriptive.** No test: discordant counts against hybrid v1 and one-call v2 (Gemini, log-only), Wilson 95%
intervals, suspect-file accuracy, per-category results, the grader's other figures, the 28 non-void cases, and
cost from the request log (via each case's checks file) beside agent v2's.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path
from statistics import mean
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import b3_analysis as b3  # noqa: E402

from ci_triage.agent.config import load_agent_config  # noqa: E402
from ci_triage.c5 import checks  # noqa: E402
from ci_triage.c5.runner import SERVER_TOOLS  # noqa: E402
from ci_triage.c5.harness import agent_v2_bundle, banked_bundle, load_case, sha256  # noqa: E402
from ci_triage.diagnosis import CATEGORIES, Diagnosis, EvidenceSource  # noqa: E402
from ci_triage.evaluation.grader import CaseResult, grade_case, tool_sections  # noqa: E402
from ci_triage.evaluation.metrics import summarise  # noqa: E402
from ci_triage.labpaths import RESULTS_DIR  # noqa: E402
from ci_triage.mcpserver.c5 import AGENT_V2  # noqa: E402
from ci_triage.predictors.llm_once import bundle_sections  # noqa: E402
from ci_triage.tools import Mode, render  # noqa: E402

FROZEN = RESULTS_DIR / "c5-claude-code"
OUT = RESULTS_DIR / "c5-analysis"
ARM = "Claude Code (Opus 5.5, agent v2's prompt)"
ALPHA = 0.05
VOID = {"inj-073": "D1", "inj-084": "D2"}
GEMINI_LOG_ONLY = {"agent v2": b3.Condition("agent_v2", "gemini"), "hybrid v1": b3.Condition("hybrid_v1", "gemini"),
                   "one-call v2": b3.Condition("one_call_v2", "gemini")}
TOKENS = ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens",
          "thinking_tokens")


# -- the frozen folder, through its manifest --------------------------------------------------------------------
class Frozen:
    def __init__(self, root: Path) -> None:
        self.root = Path(root)
        lines = (self.root / "MANIFEST.sha256").read_text(encoding="utf-8").splitlines()
        self.manifest = {line.split("  ", 1)[1]: line.split("  ", 1)[0] for line in lines if line.strip()}
        self.read: list[str] = []

    def bytes(self, rel: str) -> bytes:
        data = (self.root / rel).read_bytes()
        if self.manifest.get(rel) != hashlib.sha256(data).hexdigest():
            raise SystemExit(f"{rel}: not as the manifest gives it")
        self.read.append(rel)
        return data

    def json(self, rel: str) -> Any:
        return json.loads(self.bytes(rel).decode("utf-8"))

    def jsonl(self, rel: str) -> list[dict[str, Any]]:
        return [json.loads(line) for line in self.bytes(rel).decode("utf-8").splitlines() if line.strip()]


# -- grading one case -------------------------------------------------------------------------------------------
def grade_c5(case_id: str, frozen: Frozen, truth: Any, loaded: Any) -> dict[str, Any]:
    answer = frozen.json(f"cases/{case_id}/answer.json")
    calls_log = frozen.jsonl(f"cases/{case_id}/calls.jsonl")
    check = frozen.json(f"checks/{case_id}.json")
    case, lab = load_case(case_id, dev=False)
    bundle, toolkit = agent_v2_bundle(case, lab, loaded)
    if sha256(bundle) != sha256(banked_bundle(case_id) or ""):
        raise SystemExit(f"{case_id}: the bundle is not agent v2's banked one")
    bundle_calls = len(toolkit.calls)
    for entry in calls_log:
        if entry["kind"] == "tool":
            if render(toolkit.call(entry["tool"], entry["arguments"])) != entry["result"]:
                raise SystemExit(f"{case_id}: call {entry['seq']} does not replay to the result the session got")
    own = list(toolkit.calls[bundle_calls:])
    sections: dict[EvidenceSource, list[str]] = {source: [] for source in EvidenceSource}
    for source, texts in bundle_sections(bundle).items():
        sections[EvidenceSource(source)] += texts
    for source, texts in tool_sections(own).items():
        sections[source] += texts
    diagnosis = Diagnosis.model_validate(answer["diagnosis"]) if answer["status"] == "ok" else None
    error = None if diagnosis is not None else f"invalid_output: {answer.get('ended_by')}"
    args = dict(wall_time_s=check["wall_time_s"], grader="v2.1", sections=sections, seen_calls=own)
    recorded = grade_case(truth, diagnosis, toolkit.calls, error, **args)
    primary = recorded
    if case_id in VOID:
        primary = grade_case(truth, None, toolkit.calls, f"void ({VOID[case_id]}), scored as wrong", **args)
    transcripts = [frozen.jsonl(rel) for rel in sorted(frozen.manifest)
                   if rel.startswith(f"cases/{case_id}/transcript-")]
    tool_check = checks.tool_call_check(transcripts=transcripts,
                                        log=frozen.jsonl(f"cases/{case_id}/local/requests.jsonl"),
                                        calls=calls_log, server_tools=set(SERVER_TOOLS))  # check 1 under D1
    if not tool_check["ok"]:
        raise SystemExit(f"{case_id}: check 1 (D1) fails: {tool_check['failures']}")
    kinds = Counter(e["kind"] for e in calls_log)
    submissions = sum(n for k, n in kinds.items() if k.startswith("submission"))
    return {"primary": primary, "s1": recorded, "status": answer["status"],
            "cost": {"turns": check["turns"], "tool_calls": len(calls_log) - submissions,
                     "submissions": submissions, "misnamed": len(tool_check["misnamed"]),
                     "repeats": kinds.get("repeat", 0),
                     "refused": sum(n for k, n in kinds.items() if k.startswith("refused")),
                     **{k: check["tokens"].get(k, 0) for k in TOKENS}, "time_s": check["wall_time_s"]}}


# -- tables -------------------------------------------------------------------------------------------------------
def frac(k: int, n: int) -> str:
    lo, hi = b3.wilson(k, n)
    return f"{k}/{n} ({100 * k / n:.1f}%)", f"{100 * lo:.0f}%-{100 * hi:.0f}%"


def table(header: list[str], rows: list[list[Any]]) -> list[str]:
    return ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)] + \
        ["| " + " | ".join(str(x) for x in row) + " |" for row in rows]


def ids(xs: list[str]) -> str:
    return ", ".join(xs) or "-"


def mcnemar_block(name: str, c5: dict[str, bool], v2: dict[str, bool], cases: list[str]) -> tuple[list[str], dict]:
    both = sum(c5[c] and v2[c] for c in cases)
    only_c5 = [c for c in cases if c5[c] and not v2[c]]
    only_v2 = [c for c in cases if v2[c] and not c5[c]]
    neither = sum(not c5[c] and not v2[c] for c in cases)
    p = b3.mcnemar_exact(len(only_c5), len(only_v2))
    lines = table(["", "agent v2 right", "agent v2 wrong", "total"], [
        [f"{ARM} right", both, len(only_c5), both + len(only_c5)],
        [f"{ARM} wrong", len(only_v2), neither, len(only_v2) + neither],
        ["total", both + len(only_v2), len(only_c5) + neither, len(cases)]])
    lines += ["", f"- Only {ARM} right ({len(only_c5)}): {ids(only_c5)}",
              f"- Only agent v2 right ({len(only_v2)}): {ids(only_v2)}",
              f"- Exact two-sided McNemar: b = {len(only_c5)}, c = {len(only_v2)}, p = {p:.4g}"]
    return lines, {"name": name, "both": both, "only_c5": only_c5, "only_agent_v2": only_v2, "neither": neither,
                   "p": p, "c5_correct": both + len(only_c5), "agent_v2_correct": both + len(only_v2)}


def summary_row(label: str, results: list[CaseResult]) -> list[Any]:
    s = summarise(label, results, Mode.LOG_ONLY.value)
    breaks = ", ".join(f"{k} {v}" for k, v in s.quote_rule_breaks.items() if v) or "none"
    return [label, f"{s.fix_exact_rate:.0%} exact / {s.fix_partial_rate:.0%} partial (of {s.fix_cases})",
            f"{s.grounding_rate:.0%}", f"{s.quote_grounding_rate:.0%} of {s.quotes}",
            f"{s.quote_rules_followed} of {s.quotes} ({breaks})", f"{s.step_rate:.0%}", f"{s.job_rate:.0%}",
            f"{s.action_rate:.0%}", f"{s.brier:.3f}"]


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python scripts/c5_analysis.py")
    parser.add_argument("--frozen", type=Path, default=FROZEN)
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args(argv)
    case_ids, truth, _, _ = b3.lab_inputs()
    if len(case_ids) != 30:
        raise SystemExit("the 30 holdout cases are expected")
    frozen = Frozen(args.frozen)
    state = frozen.json("run-state.json")
    voids = sorted(c for c, r in state["cases"].items() if r.get("status") == "void")
    if voids != sorted(VOID) or any(state["cases"][c].get("status") not in ("done", "void") for c in case_ids):
        raise SystemExit(f"the run state does not match the protocol's void cases: {voids}")
    analysis = b3.load_analysis(b3.DEFAULT_RESULTS, case_ids, truth)
    phase_b = {name: analysis.outcomes(cond, Mode.LOG_ONLY) for name, cond in GEMINI_LOG_ONLY.items()}
    right = {name: {c: o.correct for c, o in out.items()} for name, out in phase_b.items()}
    if sum(right["agent v2"].values()) != 23:
        raise SystemExit("agent v2, Gemini, log-only is not 23/30 as banked")
    loaded = load_agent_config(AGENT_V2)
    graded = {c: grade_c5(c, frozen, truth[c], loaded) for c in case_ids}
    primary = {c: g["primary"].category_correct for c, g in graded.items()}
    s1 = {c: g["s1"].category_correct for c, g in graded.items()}

    out: list[str] = [f"# C5 analysis ({ARM})", "", "Written by `scripts/c5_analysis.py`. Grader v2.1.", ""]
    record: dict[str, Any] = {}
    lines, record["primary"] = mcnemar_block("primary", primary, right["agent v2"], case_ids)
    out += ["## Primary: category accuracy against agent v2 (Gemini, log-only), void cases wrong", "", *lines,
            f"- alpha = {ALPHA}: {'significant' if record['primary']['p'] < ALPHA else 'not significant'}", ""]
    lines, record["s1"] = mcnemar_block("S1", s1, right["agent v2"], case_ids)
    out += ["## S1: both void cases graded by their recorded answers (not a second test)", "", *lines, ""]

    arms = {f"{ARM}, primary": primary, f"{ARM}, S1": s1, **{f"{n}, Gemini, log-only": r for n, r in right.items()}}
    files = {f"{ARM}, primary": {c: g["primary"].file_correct for c, g in graded.items()},
             f"{ARM}, S1": {c: g["s1"].file_correct for c, g in graded.items()},
             **{f"{n}, Gemini, log-only": {c: bool(o.scored and o.result and o.result.file_correct)
                                            for c, o in phase_b[n].items()} for n in phase_b}}
    rows = []
    for label, r in arms.items():
        acc, ci = frac(sum(r.values()), 30)
        facc, fci = frac(sum(files[label].values()), 30)
        rows.append([label, acc, ci, facc, fci])
    out += ["## Descriptive (no tests)", "", "### Accuracy, Wilson 95% intervals, all 30 cases", "",
            *table(["arm", "category", "95% interval", "suspect file", "95% interval"], rows), ""]
    record["accuracy"] = rows
    disc = []
    for name in ("hybrid v1", "one-call v2"):
        for label, mine in (("primary", primary), ("S1", s1)):
            a = [c for c in case_ids if mine[c] and not right[name][c]]
            b = [c for c in case_ids if right[name][c] and not mine[c]]
            disc.append([f"{ARM} ({label}) vs {name}, Gemini, log-only", len(a), len(b), ids(a), ids(b)])
    out += ["### Discordant counts (no tests)", "",
            *table(["pair", "only Claude Code right", "only the other right", "Claude Code only", "other only"],
                   disc), ""]
    record["discordant"] = disc

    non_void = [c for c in case_ids if c not in VOID]
    a = [c for c in non_void if primary[c] and not right["agent v2"][c]]
    b = [c for c in non_void if right["agent v2"][c] and not primary[c]]
    out += [f"### The {len(non_void)} cases that are neither void nor api_error", "",
            f"- {ARM}: {sum(primary[c] for c in non_void)}/{len(non_void)}; agent v2: "
            f"{sum(right['agent v2'][c] for c in non_void)}/{len(non_void)}; only Claude Code right {len(a)} "
            f"({ids(a)}), only agent v2 right {len(b)} ({ids(b)}).", ""]

    cats = [c for c in CATEGORIES if any(truth[x].category == c for x in case_ids)]
    per = []
    for cat in cats:
        cs = [x for x in case_ids if truth[x].category == cat]
        per.append([cat, len(cs), sum(primary[x] for x in cs), sum(s1[x] for x in cs),
                    *[sum(right[n][x] for x in cs) for n in right]])
    out += ["### Per category: correct cases per labelled category", "",
            *table(["category", "cases", f"{ARM}, primary", "S1", *[f"{n}" for n in right]], per), ""]
    record["per_category"] = per

    def confusion(pred: dict[str, str | None]) -> list[str]:
        cols = [*cats, "none"]
        rows = [[cat, *[sum(1 for x in case_ids if truth[x].category == cat and (pred[x] or "none") == col)
                         for col in cols]] for cat in cats]
        return table(["true \\ predicted", *cols], rows)
    c5_pred = {c: (g["primary"].predicted_category.value if g["primary"].predicted_category else None)
               for c, g in graded.items()}
    v2_pred = {c: (o.result.predicted_category.value if o.result and o.result.predicted_category else None)
               for c, o in phase_b["agent v2"].items()}
    out += [f"### Confusion, {ARM} (primary; void cases as none)", "", *confusion(c5_pred), "",
            "### Confusion, agent v2, Gemini, log-only", "", *confusion(v2_pred), ""]

    grader_rows = [summary_row(f"{ARM}, primary", [g["primary"] for g in graded.values()]),
                   summary_row(f"{ARM}, S1", [g["s1"] for g in graded.values()]),
                   *[summary_row(f"{n}, Gemini, log-only", [o.result for o in phase_b[n].values() if o.result])
                     for n in phase_b]]
    out += ["### The grader's other figures (grader v2.1)", "",
            *table(["arm", "fix match (restore-type)", "evidence grounded (cases)", "quotes grounded",
                    "quote rules followed", "step", "job", "action", "Brier"], grader_rows), ""]

    cost_rows = [[c, *[graded[c]["cost"][k] for k in ("turns", "tool_calls", "submissions", "misnamed", *TOKENS)],
                  f"{graded[c]['cost']['time_s']:.1f}"] for c in case_ids]
    totals = {k: sum(graded[c]["cost"][k] for c in case_ids) for k in
              ("turns", "tool_calls", "submissions", "misnamed", *TOKENS, "time_s")}
    cost_rows.append(["total", *[totals[k] for k in ("turns", "tool_calls", "submissions", "misnamed", *TOKENS)],
                      f"{totals['time_s']:.1f}"])
    cost_rows.append(["mean / case", *[f"{totals[k] / 30:.2f}" for k in ("turns", "tool_calls", "submissions",
                                                                           "misnamed")],
                      *[f"{totals[k] / 30:.0f}" for k in TOKENS], f"{totals['time_s'] / 30:.1f}"])
    out += [f"### Cost per case, {ARM} (request log, via each case's checks file)", "",
            *table(["case", "turns", "tool calls", "submissions", "misnamed calls", "input (uncached)",
                    "cache write", "cache read", "output", "thinking (in output)", "time (s)"], cost_rows), ""]
    v2 = list(phase_b["agent v2"].values())
    v2_tokens = {k: sum(sum(getattr(x, k) or 0 for x in o.llm_calls) for o in v2)
                 for k in ("tokens_in", "tokens_out", "thoughts_tokens")}
    if all(x.thoughts_tokens is None for o in v2 for x in o.llm_calls):
        v2_tokens["thoughts_tokens"] = "not recorded"
    v2_row = {"turns": sum(o.turns or 0 for o in v2), "tool_calls": sum(o.own_tool_calls or 0 for o in v2),
              "model_calls": sum(len(o.llm_calls) for o in v2), "time_s": sum(o.wall_time_s for o in v2), **v2_tokens}
    out += ["### Agent v2, Gemini, log-only, beside it (banked records; Gemini's tokenizer)", "",
            *table(["", "turns", "own tool calls", "model calls", "tokens in", "tokens out", "thinking tokens",
                    "time (s)"],
                   [["total", v2_row["turns"], v2_row["tool_calls"], v2_row["model_calls"], v2_row["tokens_in"],
                     v2_row["tokens_out"], v2_row["thoughts_tokens"], f"{v2_row['time_s']:.1f}"],
                    ["mean / case", f"{v2_row['turns'] / 30:.2f}", f"{v2_row['tool_calls'] / 30:.2f}",
                     f"{v2_row['model_calls'] / 30:.2f}", f"{v2_row['tokens_in'] / 30:.0f}",
                     f"{v2_row['tokens_out'] / 30:.0f}",
                     v2_row["thoughts_tokens"] if isinstance(v2_row["thoughts_tokens"], str)
                     else f"{v2_row['thoughts_tokens'] / 30:.0f}",
                     f"{v2_row['time_s'] / 30:.1f}"]]),
            "", "Tokens come from different tokenizers and are not compared as equal units.", ""]
    record["cost"] = {"c5_totals": totals, "agent_v2_totals": v2_row}
    record["files_read"] = len(frozen.read)
    out += [f"Frozen files read (answers, call logs, transcripts, request logs, checks, run state), each checked against `MANIFEST.sha256`: {len(frozen.read)}.", ""]

    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "c5-analysis.md").write_text("\n".join(out), encoding="utf-8", newline="\n")
    (args.out / "c5-analysis.json").write_text(json.dumps(record, indent=1, default=str) + "\n", encoding="utf-8")
    with (args.out / "graded.jsonl").open("w", encoding="utf-8", newline="\n") as f:
        for c, g in graded.items():
            f.write(json.dumps({"case_id": c, "status": g["status"], "void": VOID.get(c),
                                "primary": g["primary"].model_dump(mode="json", exclude={"calls", "diagnosis"}),
                                "s1": g["s1"].model_dump(mode="json", exclude={"calls", "diagnosis"}),
                                "cost": g["cost"]}) + "\n")
    print("\n".join(out))


if __name__ == "__main__":
    main()
