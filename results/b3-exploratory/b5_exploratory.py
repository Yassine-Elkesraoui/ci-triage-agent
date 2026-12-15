"""B5: exploratory analysis E1-E5, post-hoc E6-E7, and the D4 correction (added 2026-12-15) of the frozen B3 holdout
runs (plan: plan.md beside this file).

    python results/b3-exploratory/b5_exploratory.py

Exploratory, not pre-registered, no p-values. Reads results/b3-holdout/*/cases.jsonl only (never
cases.pass1.jsonl, never lab/), and for E7 the sealed B4 report's list of passing same-commit reruns
(results/b3-analysis/b3-analysis.md), and for D4 that report's same-commit rerun tables, with plain json; no model, API, tool or replay call. Writes only into this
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


# -- E6 (post-hoc) -------------------------------------------------------------------------


def e6() -> tuple[list[str], dict]:
    mode = "log-only"
    rules = by_case(RUNS[mode]["rules"])
    rules_min = sum(r["wall_time_s"] for r in rules.values()) / 60
    data, rows_out, diff_lines = {}, [], []
    for b in BACKENDS:
        one = by_case(RUNS[mode][f"one_call_v2-{b}"])
        hyb = by_case(RUNS[mode][f"hybrid_v1-{b}"])
        to_llm = [c for c in CASES if rule_id(rules[c]) == "7"]
        assert to_llm == [c for c in CASES if hyb[c]["decided_by"] == "agent_v2"]
        combo = {c: (one[c] if c in to_llm else rules[c]) for c in CASES}
        right = sum(correct(combo[c]) is True for c in CASES)
        cost = llm_cost([one[c] for c in to_llm])
        cost["minutes"] += rules_min
        e3c = e3()[1]
        for label, n_right, c in (
                (f"rules+one_call_v2-{b}", right, cost),
                (f"one_call_v2-{b}", sum(correct(one[x]) is True for x in CASES), e3c[f"one_call_v2-{b}|{mode}"]),
                (f"hybrid_v1-{b}", sum(correct(hyb[x]) is True for x in CASES), e3c[f"hybrid_v1-{b}|{mode}"])):
            rows_out.append([label, f"{n_right}/30", c["ai_calls"], f"{c['tokens_in']:,}", f"{c['tokens_out']:,}",
                             f"{c['minutes']:.1f}"])
        differs = [dict(case_id=c, true=TRUE[c], combo=predicted(combo[c]), hybrid=predicted(hyb[c]),
                        combo_correct=correct(combo[c]), hybrid_correct=correct(hyb[c]))
                   for c in CASES if correct(combo[c]) != correct(hyb[c])]
        wrong = [f"{c} {TRUE[c]}->{predicted(combo[c])}" for c in CASES if correct(combo[c]) is False]
        data[b] = dict(right=right, to_one_call=len(to_llm), cost=cost, differs_from_hybrid=differs, wrong=wrong)
        diff_lines.append(f"- {b}: {len(to_llm)} cases to one-call; wrong: {', '.join(wrong) or '-'}; "
                          f"differs from hybrid v1 on: " + (", ".join(
                              f"{d['case_id']} ({d['true']}: combo {d['combo']}, hybrid {d['hybrid']})"
                              for d in differs) or "none"))
    lines = ["## E6 (post-hoc). Rules + one-call v2, log-only", "",
             "The hybrid v1 switch with the frozen one-call v2 answer on the rule-7 cases. Minutes and AI calls "
             "as in E3 (rules on all 30 cases + the LLM on the cases it answers).", "",
             *table(["candidate", "right", "AI calls", "tokens in", "tokens out", "minutes"], rows_out), "",
             *diff_lines, ""]
    return lines, data


# -- E7 (post-hoc) -------------------------------------------------------------------------

FLAKY_CASES = [f"inj-0{n}" for n in range(66, 71)]
MARKERS = ["random", "seed", "shuffle", "uuid", "datetime", "now(", "today", "hour", "time.time", "sleep",
           "thread", "asyncio", "gather", "concurrent", "listdir", "glob", "order", "sorted", "tmp", "tempfile",
           "race", "intermittent", "flaky", "nondetermin"]
MENTIONS = re.compile(r"(?i)re-?run|earlier run|previous run|same commit|passed (?:before|earlier|on)|flak|"
                      r"intermittent|nondetermin|non-determin")
_SECTION_LINE = re.compile(r"^=== (RUN AND JOBS|FAILURE BLOCK|WORKFLOW FILE|DIFF) \[(\w+)\](?::[^\n]*)? ===$",
                           re.MULTILINE)
_ATTEMPT = re.compile(r"^Run (\d+): .*?attempt (\w+), conclusion", re.MULTILINE)


def bundle_parts(user_message: str) -> dict[str, str]:
    found = list(_SECTION_LINE.finditer(user_message))
    return {m[1]: user_message[m.end() + 1:(after.start() - 2 if after else len(user_message) - 1)]
            for m, after in zip(found, [*found[1:], None])}


def b4_passing_reruns() -> list[str]:
    text = (HERE.parent / "b3-analysis" / "b3-analysis.md").read_text(encoding="utf-8")
    m = re.search(r"of the triaged commit; it passed in ([^.]+)\.", text)
    return [c.strip() for c in m[1].split(",")] if m else []


def bundle_facts(user_message: str) -> dict:
    parts = bundle_parts(user_message)
    runs = _ATTEMPT.findall(parts.get("RUN AND JOBS", ""))
    shown = parts.get("RUN AND JOBS", "") + "\n" + parts.get("FAILURE BLOCK", "")
    hits = sorted({mk for line in shown.splitlines() for mk in MARKERS if mk in line.lower()})
    lines = [ln.strip()[:120] for ln in shown.splitlines() if any(mk in ln.lower() for mk in MARKERS)]
    return dict(runs_in_bundle=[dict(run_id=int(r), attempt=a) for r, a in runs], markers=hits,
                marker_lines=lines[:6], diff_shown="DIFF" in parts)


def clip(text: str | None, n: int = 110) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= n else text[:n - 1] + "…"


def e7() -> tuple[list[str], dict]:
    passing = b4_passing_reruns()
    data: dict = {"passing_same_commit_rerun_b4": passing, "modes": {}}
    lines = ["## E7 (post-hoc). Flaky cases inj-066 to inj-070: what could be seen, what was called, what was "
             "concluded", "",
             "Frozen records keep no tool outputs, so: same-commit reruns from the sealed B4 report (which cases "
             f"have a passing earlier run of the triaged commit: {', '.join(passing)}); log signs from the bundle "
             "text each record stores (run line and failure block; markers as listed in plan.md); tool calls from "
             "the recorded names and arguments. The one-call bundle shows only the triaged run's line, never a "
             "run list. Hybrid v1 = agent v2 on these cases in log-only (rule 7) and = rules in full.", ""]
    for mode in MODES:
        mdata: dict = {}
        rows_case, rows_agent = [], []
        one = by_case(RUNS[mode]["one_call_v2-gemini"])
        rules = by_case(RUNS[mode]["rules"])
        for c in FLAKY_CASES:
            facts = bundle_facts(one[c]["user_message"])
            for name in ("one_call_v2-ollama", "agent_v1-gemini", "agent_v1-ollama", "agent_v2-gemini",
                         "agent_v2-ollama"):
                other = bundle_facts(by_case(RUNS[mode][name])[c]["user_message"])
                assert other["markers"] == facts["markers"] and other["runs_in_bundle"] == facts["runs_in_bundle"], (
                    mode, name, c)
            triaged = facts["runs_in_bundle"][0]["run_id"] if facts["runs_in_bundle"] else None
            rr = rules[c]
            rules_calls = Counter(call["tool"] for call in rr["calls"])
            preds = {"rules": f"{predicted(rr)} (rule {rule_id(rr)})"}
            for b in BACKENDS:
                preds[f"one_call_v2-{b}"] = predicted(by_case(RUNS[mode][f"one_call_v2-{b}"])[c])
            cell = dict(passing_rerun=c in passing, bundle=facts, rules_list_runs=rules_calls.get("list_runs", 0),
                        rules=dict(predicted=predicted(rr), rule=rule_id(rr),
                                   root_cause=clip(rr["diagnosis"]["root_cause"], 200)),
                        one_call={b: dict(predicted=predicted(by_case(RUNS[mode][f"one_call_v2-{b}"])[c]),
                                          root_cause=clip(((result_of(by_case(RUNS[mode][f"one_call_v2-{b}"])[c])
                                                            or {}).get("diagnosis") or {}).get("root_cause"), 200))
                                  for b in BACKENDS},
                        agents={})
            rows_case.append([c, "passed" if c in passing else "none", facts["runs_in_bundle"][0]["attempt"]
                              if facts["runs_in_bundle"] else "?", ", ".join(facts["markers"]) or "-",
                              preds["rules"], preds["one_call_v2-gemini"], preds["one_call_v2-ollama"]])
            for p in ("agent_v1", "agent_v2"):
                for b in BACKENDS:
                    r = by_case(RUNS[mode][f"{p}-{b}"])[c]
                    calls = [t for t in r["tool_calls"] if t["name"] != SUBMIT]
                    lr = [t["arguments"] for t in calls if t["name"] == "list_runs"]
                    gr = [t["arguments"] for t in calls if t["name"] == "get_run"]
                    ids = {int(a["run_id"]) if str(a.get("run_id", "")).isdigit() else str(a.get("run_id"))
                           for a in gr}
                    other_runs = sorted((i for i in ids if i != triaged), key=str)
                    logs = sum(t["name"] in ("get_job_log", "extract_failure_block") for t in calls)
                    diag = (result_of(r) or {}).get("diagnosis") or {}
                    cause = diag.get("root_cause")
                    mention = bool(MENTIONS.search(cause or ""))
                    cell["agents"][f"{p}-{b}"] = dict(list_runs=lr, get_run=gr, get_run_other_ids=other_runs,
                                                     log_calls=logs, tool_calls=len(calls), predicted=predicted(r),
                                                     correct=correct(r), mentions_rerun_or_flaky=mention,
                                                     root_cause=clip(cause, 200))
                    rows_agent.append([c, f"{p}-{b}", len(calls),
                                       "; ".join(json.dumps(a, separators=(",", ":")) for a in lr) or "-",
                                       f"{len(gr)} ({len(other_runs)} other run ids)" if gr else "-", logs,
                                       predicted(r), "yes" if mention else "no", clip(cause).replace("|", "\\|")])
            mdata[c] = cell
        data["modes"][mode] = mdata
        n_lr = sum(bool(v["list_runs"]) for cell in mdata.values() for v in cell["agents"].values())
        n_gr = sum(bool(v["get_run_other_ids"]) for cell in mdata.values() for v in cell["agents"].values())
        n_m = sum(v["mentions_rerun_or_flaky"] for cell in mdata.values() for v in cell["agents"].values())
        lines += [f"### {mode}", "",
                  *table(["case", "same-commit rerun (B4)", "bundle attempt", "log markers in bundle", "rules",
                          "one-call Gemini", "one-call Ollama"], rows_case), "",
                  f"Agents (20 agent-case pairs): called list_runs in {n_lr}, get_run on a run other than the "
                  f"triaged one in {n_gr}; root cause mentions a rerun, earlier run or flakiness in {n_m}.", "",
                  *table(["case", "agent", "tool calls", "list_runs args", "get_run", "log calls", "predicted",
                          "mentions rerun/flaky", "root_cause (clipped)"], rows_agent), ""]
        marker_lines = {c: cell["bundle"]["marker_lines"] for c, cell in mdata.items() if cell["bundle"]["marker_lines"]}
        if marker_lines:
            lines += ["Bundle lines matching a marker:", ""]
            lines += [f"- {c}: " + " / ".join(f"`{ln}`" for ln in ls) for c, ls in marker_lines.items()] + [""]
    return lines, data


# -- D4: "rerun shown", corrected after the fact (added 2026-12-15) ------------------------

_B4_RERUN_ROW = re.compile(r"^\| (?P<cond>[^|]+?) \| [^|]+ \| [^|]+ \| [^|]+ \| [^|]+ \| (?P<shown>\d+/\d+) \| "
                           r"(?P<flaky>\d+/\d+) \|$")
B4_NAMES = {"rules v1": "rules", **{f"{p}, {b.capitalize()}": f"{k}-{b}" for p, k in
                                     (("one-call v2", "one_call_v2"), ("agent v1", "agent_v1"),
                                      ("agent v2", "agent_v2"), ("hybrid v1", "hybrid_v1")) for b in BACKENDS}}
HISTORY = ("list_runs", "get_run")


def b4_rerun_table(mode: str) -> dict[str, tuple[str, str]]:
    text = (HERE.parent / "b3-analysis" / "b3-analysis.md").read_text(encoding="utf-8")
    section = text.split(f"### Same-commit reruns and flaky recall, {mode}", 1)[1].split("\n### ", 1)[0]
    rows = {}
    for line in section.splitlines():
        if m := _B4_RERUN_ROW.match(line):
            rows[B4_NAMES[m["cond"]]] = (m["shown"], m["flaky"])
    assert len(rows) == 9, (mode, rows)
    return rows


def own_history_cases(rows: list[dict]) -> list[str]:
    """Cases where the agent itself made a shown list_runs call, or a shown get_run on a run other than the
    triaged one (the bundle's get_run of the triaged run lists no rerun: one-call log-only shows 0/12)."""
    out = []
    for r in rows:
        runs = bundle_facts(r["user_message"])["runs_in_bundle"]
        triaged = runs[0]["run_id"] if runs else None
        for t in r["tool_calls"]:
            if not t.get("shown", True) or t["name"] not in HISTORY:
                continue
            rid = t["arguments"].get("run_id") if isinstance(t["arguments"], dict) else None
            if t["name"] == "list_runs" or str(rid) != str(triaged):
                out.append(r["case_id"])
                break
    return out


def d4() -> tuple[list[str], dict]:
    passing = b4_passing_reruns()
    data, rows_out = {}, []
    for mode in MODES:
        b4 = b4_rerun_table(mode)
        for name in ("rules", *(f"{p}-{b}" for p in LLM_PREDICTORS + ("hybrid_v1",) for b in BACKENDS)):
            shown, flaky = b4[name]
            if name == "rules" or (name.startswith("hybrid_v1") and mode == "full"):
                corrected, flaky_c, how = shown, flaky, "unchanged: the rules read list_runs themselves"
                if name.startswith("hybrid_v1"):
                    how = "unchanged: rules decide all 30 cases in full mode"
            elif mode == "log-only":
                corrected, flaky_c, how = shown, flaky, "unchanged: no bundle list_runs call in log-only mode"
                if name.startswith("agent"):  # consistency: B4's count cannot exceed the agent's own history calls
                    assert int(shown.split("/")[0]) <= len(own_history_cases(RUNS[mode][name])), (name, shown)
            elif name.startswith("one_call_v2"):
                corrected, flaky_c, how = "0/12", "0/0", "exact: no own calls, and the bundle renders no run list"
            else:
                own = own_history_cases(RUNS[mode][name])
                own_flaky = [c for c in own if c in passing]
                corrected = f"at most {min(12, len(own))}/12" if own else "0/12"
                flaky_c = f"0/at most {len(own_flaky)}" if own_flaky else "0/0"
                how = (f"bound: own shown list_runs, or get_run on another run, in {len(own)} of 30 cases "
                       f"({', '.join(own)}); the exact count needs the recorded calls replayed against the lab"
                       if own else "exact: no own shown list_runs, and no get_run on another run, in any case")
            data[f"{name}|{mode}"] = dict(b4_shown=shown, b4_flaky_when_shown=flaky, corrected_shown=corrected,
                                          corrected_flaky_when_shown=flaky_c, basis=how)
            rows_out.append([name, mode, shown, corrected, flaky, flaky_c, how])
    lines = ["## D4: \"rerun shown\", corrected after the fact (added 2026-12-15)", "",
             "**Corrected after the fact; not pre-registered; no p-values.** The sealed analysis "
             "(`results/b3-analysis/b3-analysis.md`, unchanged) counts an LLM candidate's bundle calls as calls whose "
             "output it saw. In full mode the bundle calls `list_runs` to find the diff's baseline, but "
             "`predictors/llm_once.py` does not render that output in the prompt, so the sealed full-mode column "
             "overstates what the model saw. This table counts only output the model was shown: for one-call, "
             "nothing (exact); for the agents, their own shown `list_runs` calls and `get_run` calls on a run other "
             "than the triaged one. The frozen records keep no tool outputs, and the B5 plan excludes replay, so "
             "for the agents the corrected value is an upper bound. Rules, the log-only column and the primary "
             "tests are unaffected (phase-b-deviations.md, D4).", "",
             *table(["candidate", "mode", "rerun shown, sealed", "rerun shown, corrected", "flaky correct when "
                     "shown, sealed", "flaky correct when shown, corrected", "basis"], rows_out), ""]
    return lines, data


def main() -> None:
    parts = [("E1", e1()), ("E2", e2()), ("E3", e3()), ("E4", e4()), ("E5", e5()), ("E6", e6()), ("E7", e7()),
             ("D4", d4())]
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
