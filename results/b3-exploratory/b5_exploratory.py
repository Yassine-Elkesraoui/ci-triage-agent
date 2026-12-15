"""B5: exploratory analysis E1-E5 of the frozen B3 holdout runs (plan: plan.md beside this file).

    python results/b3-exploratory/b5_exploratory.py

Exploratory, not pre-registered, no p-values. Reads results/b3-holdout/*/cases.jsonl only (never
cases.pass1.jsonl, never lab/), with plain json; no model, API, tool or replay call. Writes only into this
script's own folder: b5-exploratory.md and b5-exploratory.json.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path
from statistics import mean

HERE = Path(__file__).resolve().parent
FROZEN = HERE.parent / "b3-holdout"
BACKENDS = ("gemini", "ollama")
MODES = ("full", "log-only")
LLM_PREDICTORS = ("one_call_v2", "agent_v1", "agent_v2")
SCORED = ("ok", "invalid_output")
SUBMIT = "submit_diagnosis"
RULE_ID = re.compile(r"^Rule (\w+) \(")


def run_dir(name: str, mode: str) -> str:
    return name if mode == "full" else f"{name}-log-only"


def load(name: str, mode: str) -> list[dict]:
    path = FROZEN / run_dir(name, mode) / "cases.jsonl"
    with path.open(encoding="utf-8") as f:
        rows = [json.loads(line) for line in f if line.strip()]
    ids = [r["case_id"] for r in rows]
    assert len(ids) == len(set(ids)) == 30, (path, len(ids))
    return sorted(rows, key=lambda r: r["case_id"])


def result_of(row: dict) -> dict | None:
    """The graded CaseResult: a rules row is one; an LLM or hybrid row holds one under 'result'."""
    return row if "true_category" in row else row.get("result")


def status_of(row: dict) -> str:
    return row.get("status", "ok")


def correct(row: dict) -> bool | None:
    """True/False when scored (invalid_output is wrong); None when not scored."""
    if status_of(row) not in SCORED:
        return None
    res = result_of(row)
    return bool(res and res["category_correct"]) and status_of(row) == "ok"


def predicted(row: dict) -> str:
    res = result_of(row)
    if status_of(row) != "ok":
        return status_of(row)
    return (res or {}).get("predicted_category") or "none"


def rule_id(rules_row: dict) -> str:
    m = RULE_ID.match((rules_row.get("diagnosis") or {}).get("root_cause") or "")
    return m[1] if m else "?"


def trigger_source(rule: str, root_cause: str) -> str:
    if rule.startswith("6"):
        return "code change"
    if rule == "2":
        return "log text" if "has timed out after" in root_cause and "line" in root_cause else "job/step metadata"
    if rule in ("3", "4", "5"):
        return "job/step metadata"
    if rule == "1":
        return "run history"
    if rule == "7":
        return "none (fallback)"
    return "?"


def table(header: list[str], rows: list[list]) -> list[str]:
    out = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    out += ["| " + " | ".join(str(c) for c in row) + " |" for row in rows]
    return out


# -- candidates --------------------------------------------------------------------------


def candidates(mode: str) -> dict[str, list[dict]]:
    out = {"rules": load("rules", mode)}
    for p in LLM_PREDICTORS + ("hybrid_v1",):
        for b in BACKENDS:
            out[f"{p}-{b}"] = load(f"{p}-{b}", mode)
    return out


RUNS = {m: candidates(m) for m in MODES}
TRUE = {r["case_id"]: r["true_category"] for r in RUNS["full"]["rules"]}
CASES = sorted(TRUE)
for m in MODES:
    for name, rows in RUNS[m].items():
        assert [r["case_id"] for r in rows] == CASES, (m, name)
        for r in rows:
            res = result_of(r)
            if res is not None:
                assert res["true_category"] == TRUE[r["case_id"]]


def by_case(rows: list[dict]) -> dict[str, dict]:
    return {r["case_id"]: r for r in rows}


# -- E1 ------------------------------------------------------------------------------------


def e1() -> tuple[list[str], dict]:
    rows, data = [], []
    for r in RUNS["full"]["rules"]:
        cause = r["diagnosis"]["root_cause"]
        rule = rule_id(r)
        src = trigger_source(rule, cause)
        data.append(dict(case_id=r["case_id"], rule=rule, source=src, true=r["true_category"],
                         predicted=r["predicted_category"], correct=r["category_correct"], root_cause=cause))
        rows.append([r["case_id"], rule, src, r["true_category"], r["predicted_category"],
                     "yes" if r["category_correct"] else "no", cause.replace("|", "\\|")[:140]])
    by_rule = Counter(d["rule"] for d in data)
    by_src: dict[str, list[bool]] = {}
    for d in data:
        by_src.setdefault(d["source"], []).append(d["correct"])
    rule_rows = []
    for rule in sorted(by_rule, key=lambda x: (x[0], x)):
        mine = [d for d in data if d["rule"] == rule]
        rule_rows.append([rule, len(mine), sum(d["correct"] for d in mine),
                          ", ".join(f"{k} {v}" for k, v in sorted(Counter(d["true"] for d in mine).items()))])
    lines = ["## E1. Rules v1, full mode: which rule fired, and from what", "",
             "Trigger source from `predictors/rules.py`: 6a-6e = code change (changed file paths); rule 2 = log text "
             "(its 'has timed out after' line) or job/step metadata (cancelled at timeout-minutes); 3, 4, 5 = "
             "job/step metadata (job and step names, conclusions); 1 = run history; 7 = none.", "",
             *table(["source", "cases", "category correct"],
                    [[s, len(v), f"{sum(v)}/{len(v)}"] for s, v in sorted(by_src.items())]), "",
             *table(["rule", "cases", "correct", "true categories"], rule_rows), "",
             *table(["case", "rule", "source", "true", "predicted", "correct", "root_cause (clipped)"], rows), ""]
    return lines, dict(cases=data)


# -- E2 ------------------------------------------------------------------------------------


def e2() -> tuple[list[str], dict]:
    runs = RUNS["log-only"]
    lines = ["## E2. Log-only errors, per candidate", "",
             "Wrong = scored and category wrong (invalid_output counts as wrong, shown as such).", ""]
    data, summary_rows = {}, []
    for name, rows in runs.items():
        wrong = [r for r in rows if correct(r) is False]
        unscored = [r["case_id"] for r in rows if correct(r) is None]
        data[name] = dict(wrong=[dict(case_id=r["case_id"], true=TRUE[r["case_id"]], predicted=predicted(r))
                                 for r in wrong], unscored=unscored)
        per_cat = Counter(TRUE[r["case_id"]] for r in wrong)
        summary_rows.append([name, f"{30 - len(wrong) - len(unscored)}/30", len(wrong),
                             ", ".join(f"{k} {v}" for k, v in sorted(per_cat.items())) or "-",
                             ", ".join(unscored) or "-"])
    lines += table(["candidate", "right", "wrong", "wrong by true category", "unscored"], summary_rows) + [""]
    lines += ["Cases wrong, per candidate (case: true -> predicted):", ""]
    for name, d in data.items():
        lines.append(f"- **{name}**: " + ", ".join(f"{w['case_id']} {w['true']}->{w['predicted']}"
                                                   for w in d["wrong"]))
    every = [c for c in CASES if all(correct(by_case(rows)[c]) is False for rows in runs.values())]
    lines += ["", f"**Missed by all {len(runs)} log-only candidates: {len(every)} cases.**", ""]
    if every:
        lines += table(["case", "true", *runs.keys()],
                       [[c, TRUE[c], *(predicted(by_case(rows)[c]) for rows in runs.values())] for c in every])
    per_case_wrong = {c: sum(correct(by_case(rows)[c]) is False for rows in runs.values()) for c in CASES}
    lines += ["", "Candidates wrong per case (of 9): " +
              ", ".join(f"{k}: {v} cases" for k, v in sorted(Counter(per_case_wrong.values()).items())), ""]
    return lines, dict(per_candidate=data, missed_by_all=every, wrong_count_per_case=per_case_wrong)


# -- E3 ------------------------------------------------------------------------------------


def llm_cost(rows: list[dict]) -> dict:
    calls = [c for r in rows for c in r.get("llm_calls", [])]
    def total(key):
        vals = [c.get(key) for c in calls]
        return sum(v for v in vals if v is not None), sum(v is None for v in vals)
    tin, tin_missing = total("tokens_in")
    tout, tout_missing = total("tokens_out")
    think, think_missing = total("thoughts_tokens")
    wall = sum(r.get("wall_time_s", 0.0) for r in rows)
    return dict(cases=len(rows), ai_calls=len(calls), attempts=sum(c.get("attempts", 0) for c in calls),
                tokens_in=tin, tokens_in_missing=tin_missing, tokens_out=tout, tokens_out_missing=tout_missing,
                thinking=think, thinking_missing=think_missing, minutes=wall / 60,
                min_per_case=(wall / 60 / len(rows)) if rows else 0.0)


def e3() -> tuple[list[str], dict]:
    data, rows_out, hyb_rows = {}, [], []
    for mode in MODES:
        for name, rows in RUNS[mode].items():
            if name.startswith("hybrid_v1"):
                backend = name.split("-")[1]
                rules = by_case(RUNS[mode]["rules"])
                agent = by_case(RUNS[mode][f"agent_v2-{backend}"])
                to_agent = [r["case_id"] for r in rows if r["decided_by"] == "agent_v2"]
                cost = llm_cost([agent[c] for c in to_agent])
                rules_min = sum(r["wall_time_s"] for r in rules.values()) / 60
                cost["minutes"] += rules_min
                cost["min_per_case"] = cost["minutes"] / 30
                cost["cases"] = 30
                cost.update(rules_answered=30 - len(to_agent), to_agent_v2=len(to_agent), to_agent_cases=to_agent)
                hyb_rows.append([name, mode, 30 - len(to_agent), len(to_agent),
                                 ", ".join(f"{k} {v}" for k, v in sorted(Counter(r["rule"] for r in rows).items()))])
            elif name == "rules":
                wall = sum(r["wall_time_s"] for r in rows)
                cost = dict(cases=30, ai_calls=0, attempts=0, tokens_in=0, tokens_in_missing=0, tokens_out=0,
                            tokens_out_missing=0, thinking=0, thinking_missing=0, minutes=wall / 60,
                            min_per_case=wall / 60 / 30)
            else:
                cost = llm_cost(rows)
            data[f"{name}|{mode}"] = cost
            def tok(v, miss):
                return f"{v:,}" + (f" ({miss} calls n/a)" if miss else "")
            rows_out.append([name, mode, cost["ai_calls"], cost["attempts"],
                             tok(cost["tokens_in"], cost["tokens_in_missing"]),
                             tok(cost["tokens_out"], cost["tokens_out_missing"]),
                             tok(cost["thinking"], cost["thinking_missing"]),
                             f"{cost['minutes']:.1f}", f"{cost['min_per_case'] * 60:.1f}"])
    lines = ["## E3. Cost per candidate, backend and mode", "",
             "AI calls = logical model calls (retries inside one call counted under attempts). Minutes = sum of "
             "per-case wall_time_s (Gemini's includes pacing). Hybrid = rules on all 30 cases + agent v2 on the "
             "cases it answered, as the sealed analysis adds them.", "",
             *table(["candidate", "mode", "AI calls", "attempts", "tokens in", "tokens out", "thinking tokens",
                     "minutes", "s / case"], rows_out), "",
             *table(["hybrid", "mode", "answered by rules (1-6)", "sent to agent v2 (rule 7)", "rules fired"],
                    hyb_rows), ""]
    return lines, data


# -- E4 ------------------------------------------------------------------------------------


def e4() -> tuple[list[str], dict]:
    data, rows_out, detail = {}, [], []
    for mode in MODES:
        for b in BACKENDS:
            for p in ("agent_v1", "agent_v2"):
                rows = RUNS[mode][f"{p}-{b}"]
                own = [[t for t in r["tool_calls"] if t["name"] != SUBMIT] for r in rows]
                submits = sum(t["name"] == SUBMIT for r in rows for t in r["tool_calls"])
                n = [len(o) for o in own]
                rep = [sum(t.get("repeat_of") is not None for t in o) for o in own]
                assert rep == [r["repeated_calls"] for r in rows], (p, b, mode)
                cell = dict(
                    tool_calls_total=sum(n), tool_calls_mean=mean(n), tool_calls_max=max(n),
                    tool_calls_dist=dict(sorted(Counter(n).items())), submit_in_tool_calls=submits,
                    repeated_total=sum(rep), cases_with_repeat=sum(x > 0 for x in rep),
                    max_turns_forced=[r["case_id"] for r in rows if r["max_turns_forced"]],
                    repeat_forced=[r["case_id"] for r in rows if r.get("repeat_forced")],
                    invalid_output=[r["case_id"] for r in rows if r["status"] == "invalid_output"],
                    api_error=[r["case_id"] for r in rows if r["status"] == "api_error"],
                    turns_mean=mean(r["turns_used"] for r in rows),
                    by_tool=dict(Counter(t["name"] for o in own for t in o).most_common()))
                data[f"{p}-{b}|{mode}"] = cell
                rows_out.append([p, b, mode, f"{cell['tool_calls_mean']:.2f}", cell["tool_calls_max"],
                                 f"{cell['repeated_total']} ({cell['cases_with_repeat']} cases)",
                                 len(cell["max_turns_forced"]),
                                 len(cell["repeat_forced"]) if p == "agent_v2" else "n/a",
                                 len(cell["invalid_output"]), f"{cell['turns_mean']:.2f}"])
                detail.append(f"- {p}-{b} {mode}: tool calls per case {cell['tool_calls_dist']}; by tool "
                              f"{cell['by_tool']}; turn-limit {cell['max_turns_forced'] or '-'}; repeat_forced "
                              f"{cell['repeat_forced'] or '-'}; invalid_output {cell['invalid_output'] or '-'}"
                              + (f"; submit_diagnosis in tool_calls {submits}" if submits else ""))
    lines = ["## E4. Agent v1 vs v2 behaviour", "",
             "Tool calls = the agent's own calls to the mode's tools (bundle calls and submit_diagnosis excluded). "
             "Repeated = same tool and arguments as an earlier call in the case (matches each record's "
             "repeated_calls).", "",
             *table(["agent", "backend", "mode", "tool calls / case", "max", "repeated", "turn limit",
                     "repeat_forced", "invalid_output", "turns / case"], rows_out), "", *detail, ""]
    return lines, data


# -- E5 ------------------------------------------------------------------------------------


def e5() -> tuple[list[str], dict]:
    lines, data = ["## E5. Gemini agents: right in log-only, wrong in full", ""], {}
    for p in ("agent_v1", "agent_v2"):
        log, full = by_case(RUNS["log-only"][f"{p}-gemini"]), by_case(RUNS["full"][f"{p}-gemini"])
        lost = [c for c in CASES if correct(log[c]) is True and correct(full[c]) is False]
        gained = [c for c in CASES if correct(full[c]) is True and correct(log[c]) is False]
        data[p] = dict(right_log_wrong_full=[dict(case_id=c, true=TRUE[c], full_predicted=predicted(full[c]))
                                             for c in lost], right_full_wrong_log=gained)
        lines += [f"**{p}-gemini**: {len(lost)} right in log-only but wrong in full; "
                  f"{len(gained)} the other way.", ""]
        if lost:
            lines += table(["case", "true", "full predicted", "full suspect_file"],
                           [[c, TRUE[c], predicted(full[c]),
                             ((result_of(full[c]) or {}).get("diagnosis") or {}).get("suspect_file")]
                            for c in lost]) + [""]
            fp = Counter(predicted(full[c]) for c in lost)
            lines += ["Full mode predicted instead: " + ", ".join(f"{k} {v}" for k, v in fp.most_common()), ""]
    both = sorted(set(d["case_id"] for d in data["agent_v1"]["right_log_wrong_full"])
                  & set(d["case_id"] for d in data["agent_v2"]["right_log_wrong_full"]))
    lines += [f"In both agents: {', '.join(both) or 'none'}.", ""]
    data["in_both"] = both
    return lines, data


def main() -> None:
    parts = [("E1", e1()), ("E2", e2()), ("E3", e3()), ("E4", e4()), ("E5", e5())]
    md = ["# B5: exploratory analysis of the B3 holdout runs", "",
          "**Exploratory, not pre-registered, no p-values.** Plan: `plan.md` (committed before this was computed). "
          "Inputs: the frozen `results/b3-holdout/*/cases.jsonl` (30 cases each, every case scored; one "
          "invalid_output, agent_v1-ollama log-only, counted as wrong). Produced by `b5_exploratory.py`, offline.",
          ""]
    for _, (lines, _) in parts:
        md += lines
    (HERE / "b5-exploratory.md").write_text("\n".join(md), encoding="utf-8", newline="\n")
    (HERE / "b5-exploratory.json").write_text(json.dumps({k: d for k, (_, d) in parts}, indent=1),
                                              encoding="utf-8", newline="\n")
    print("wrote", HERE / "b5-exploratory.md", "and b5-exploratory.json")


if __name__ == "__main__":
    main()
