"""The B3 analysis (scripts/b3_analysis.py), on synthetic runs only: no holdout result exists when it is fixed."""

from __future__ import annotations

import json
import sys
from dataclasses import replace

import pytest
import synthetic as s

from ci_triage.agent.loop import AgentToolCall
from ci_triage.diagnosis import ACTION_FOR, CATEGORIES, Category, Diagnosis
from ci_triage.evaluation.agent_run import AgentCaseRecord, AgentCaseRecordV2
from ci_triage.evaluation.grader import CaseResult, QuoteRules
from ci_triage.evaluation.hybrid_run import score
from ci_triage.evaluation.llm_run import LLMCaseRecord
from ci_triage.evaluation.run import results_name
from ci_triage.labpaths import REPO_ROOT
from ci_triage.llm.calling import LLMCallRecord
from ci_triage.predictors.rules import RULE_NAMES
from ci_triage.tools import Mode, ToolCall

sys.path.insert(0, str(REPO_ROOT / "scripts"))
import b3_analysis as b3  # noqa: E402

ANSWER = json.loads(s.VALID_DIAGNOSIS)
IDS = [f"inj-{n:03d}" for n in range(61, 91)]
TRUTH = {cid: replace(s.truth(cid), category=CATEGORIES[i // 5]) for i, cid in enumerate(IDS)}
FALLBACK = {IDS[i] for i in (0, 5, 6, 10, 11, 15, 20, 21, 25, 26)}  # rules v1 fall back (rule 7) on these 10
FLAKY = [cid for cid in IDS if TRUTH[cid].category == "flaky"]
RERUNS = b3.Reruns({cid: ((9000 + i, "success" if cid in FLAKY else "failure"),)
                    for i, cid in enumerate(IDS) if i % 5 in (0, 1)})  # 2 per category, 12 in all


def shows_any_history(case_id, mode, calls):
    return bool(calls)


# -- synthetic runs -----------------------------------------------------------------------------------------------


def result(cid: str, correct: bool, rule: str | None = None, *, grader: str = "v2.1",
           invalid: bool = False) -> CaseResult:
    true = TRUTH[cid].category
    predicted = true if correct else ("build" if true != "build" else "flaky")
    diagnosis = None if invalid else Diagnosis.model_validate(
        {**ANSWER, "category": predicted, "recommended_action": ACTION_FOR[Category(predicted)].value,
         "root_cause": f"Rule {rule} ({RULE_NAMES[rule]}): detail." if rule else "detail."})
    return CaseResult(case_id=cid, true_category=true, predicted_category=None if invalid else predicted,
                      confidence=0.0 if invalid else 0.9, category_correct=correct and not invalid, step_correct=True,
                      job_correct=True, file_correct=correct, quotes=0 if invalid else 1,
                      quotes_grounded=0 if invalid else 1, evidence_grounded=not invalid, fix_kind="restore",
                      fix_match="exact" if correct else "none", action_correct=correct, tool_calls=1, wall_time_s=0.5,
                      error="invalid" if invalid else None, diagnosis=diagnosis,
                      calls=[ToolCall(tool="get_run", arguments={"run_id": 1}, output_chars=10, available=True)],
                      grader=grader, quote_rules=None if invalid else QuoteRules(followed=1))


def _call(backend: str) -> LLMCallRecord:
    return LLMCallRecord(purpose="turn", backend=backend, requested_model="m", model_version="m", tokens_in=100,
                         tokens_out=10, latency_s=1.0, attempts=1)


def _write(root, name: str, lines) -> None:
    (root / name).mkdir(parents=True, exist_ok=True)
    (root / name / "cases.jsonl").write_text("".join(line + "\n" for line in lines), encoding="utf-8")


def _llm_line(predictor: str, backend: str, cid: str, cell) -> str:
    status = cell if isinstance(cell, str) else "ok"
    graded = None if status == "api_error" else result(cid, cell is True, invalid=status == "invalid_output")
    calls = [_call(backend)]
    if predictor == "one_call_v2":
        return LLMCaseRecord(case_id=cid, run_id=1, status=status, llm_calls=calls, prompt_chars=0,
                             prompt_tokens_estimate=0, diff_included=False, wall_time_s=2.0,
                             result=graded).model_dump_json()
    kind = AgentCaseRecordV2 if predictor == "agent_v2" else AgentCaseRecord
    extra = {"answered_by": "submit_diagnosis"} if predictor == "agent_v2" and graded else {}
    return kind(case_id=cid, run_id=1, status=status, llm_calls=calls * 3, turns=[], turns_used=3,
                tool_calls=[AgentToolCall(turn=1, name="list_runs", arguments={"branch": "main"}, output_chars=9,
                                          available=True)],
                bundle_tool_calls=1, context_forced=False, max_turns_forced=False, prompt_chars=0,
                max_prompt_tokens_estimate=0, diff_included=False, wall_time_s=20.0, result=graded,
                **extra).model_dump_json()


def write_tree(root, cells: dict[str, dict[str, object]] | None = None):
    """All 14 runs, every case right unless ``cells[<run dir>][<case>]`` says False, invalid_output or api_error.
    The rules fall back on FALLBACK and are wrong there unless cells say otherwise."""
    cells = cells or {}
    for mode in b3.MODES:
        name = results_name("rules", mode)
        _write(root, name, (result(cid, cells.get(name, {}).get(cid, cid not in FALLBACK),
                                   "7" if cid in FALLBACK else "6e").model_dump_json(exclude_none=True)
                            for cid in IDS))
        for predictor in b3.LLM_PREDICTORS:
            for backend in b3.BACKENDS:
                name = results_name(f"{predictor}-{backend}", mode)
                _write(root, name, (_llm_line(predictor, backend, cid, cells.get(name, {}).get(cid, True))
                                    for cid in IDS))
    return root


def analyse(root, overrides=()):
    return b3.load_analysis(root, IDS, TRUTH, overrides)


def primary(analysis, test_id) -> b3.PrimaryTest:
    return {t.test_id: t for t in b3.primary_tests(analysis)}[test_id]


# -- the statistics, against the sealed plan and phase A -----------------------------------------------------------


@pytest.mark.parametrize(("b", "c", "p"), [(4, 6, 0.754), (2, 11, 0.0225), (9, 1, 0.0215), (5, 5, 1.0),
                                           (13, 5, 0.0963), (14, 2, 0.00418), (2, 6, 0.289), (6, 7, 1.0)])
def test_mcnemar_reproduces_the_phase_a_p_values(b, c, p):
    assert b3.mcnemar_exact(b, c) == pytest.approx(p, abs=5e-4 if p > 0.01 else 5e-6)
    assert b3.mcnemar_exact(c, b) == b3.mcnemar_exact(b, c)


def test_mcnemar_edges():
    assert b3.mcnemar_exact(0, 17) == pytest.approx(1.53e-5, rel=1e-2)
    assert b3.mcnemar_exact(0, 16) == pytest.approx(3.05e-5, rel=1e-2)
    assert b3.mcnemar_exact(0, 0) == 1.0 and b3.mcnemar_exact(3, 3) == 1.0
    assert b3.mcnemar_exact(0, 8) == 2 / 2**8


def test_the_sealed_power_table():
    """phase-b.md, section 3: to reach p < 0.0125, 0 losses need 8 wins, 1 needs 10, 2 need 13, 3 need 15."""
    for losses, wins in ((0, 8), (1, 10), (2, 13), (3, 15)):
        assert b3.mcnemar_exact(wins, losses) < b3.ALPHA <= b3.mcnemar_exact(wins - 1, losses)


def test_the_primary_tests_are_the_sealed_four():
    assert b3.ALPHA == 0.0125 and b3.HEADLINE is Mode.LOG_ONLY
    assert [(t, a.name, b.name) for t, a, b in b3.PRIMARY] == [
        ("P1", "agent_v2-gemini", "agent_v1-gemini"), ("P2", "agent_v2-ollama", "agent_v1-ollama"),
        ("P3", "hybrid_v1-gemini", "rules"), ("P4", "hybrid_v1-ollama", "rules")]
    assert len(b3.CONDITIONS) == 9 and len(b3.SAVED) == 7


def test_wilson():
    lo, hi = b3.wilson(51, 60)
    assert (round(lo, 2), round(hi, 2)) == (0.74, 0.92)  # D7, limitation 2
    assert b3.wilson(0, 30)[0] == pytest.approx(0.0) and b3.wilson(30, 30)[1] == pytest.approx(1.0)


# -- the primary tests on synthetic runs ---------------------------------------------------------------------------


def test_primary_tests(tmp_path):
    v1g = results_name("agent_v1-gemini", Mode.LOG_ONLY)
    v1o = results_name("agent_v1-ollama", Mode.LOG_ONLY)
    v2g = results_name("agent_v2-gemini", Mode.LOG_ONLY)
    cells = {v1g: {cid: False for cid in IDS[1:9] + [IDS[12]]},  # 9 wrong, 8 of them where v2 is right
             v2g: {IDS[12]: False},  # wrong where v1 is wrong too, and the rules decide: discordant nowhere
             v1o: {cid: False for cid in IDS[1:8]}}  # 7 wins: p = 0.0156, not significant
    a = analyse(write_tree(tmp_path, cells))
    p1, p2, p3, p4 = (primary(a, t) for t in ("P1", "P2", "P3", "P4"))
    assert [len(p1.versions), p1.versions[0].over, len(p1.versions[0].a_only), len(p1.versions[0].b_only)] == \
        [1, "all 30", 8, 0]
    assert p1.versions[0].p == 2 / 2**8 and p1.significant
    assert (len(p2.versions[0].a_only), p2.significant) == (7, False)
    # hybrid = agent v2 on the 10 fallback cases, where the rules are wrong and the agent right
    assert sorted(p3.versions[0].a_only) == sorted(FALLBACK) and p3.versions[0].b_only == () and p3.significant
    # IDS[12]: agent v2 is wrong, but the rules decide there, and are right
    assert p4.significant and (p3.versions[0].a_correct, p3.versions[0].b_correct) == (30, 20)
    # D2 rule 3: the complete-case version is always there; with no api_error it is the same 30 cases
    for test in (p1, p2, p3, p4):
        assert test.complete_case.n == 30
        assert (test.complete_case.a_only, test.complete_case.b_only) == (test.versions[0].a_only,
                                                                         test.versions[0].b_only)


def test_an_unresolved_infrastructure_error_gives_two_versions_and_both_must_pass(tmp_path):
    """D2 rule 2: an api_error not named as a model-output error is an infrastructure error still unresolved."""
    v1o = results_name("agent_v1-ollama", Mode.LOG_ONLY)
    v1g = results_name("agent_v1-gemini", Mode.LOG_ONLY)
    cells = {v1o: {**{cid: False for cid in IDS[1:8]}, IDS[20]: "api_error"},  # 7 wins + 1 api_error
             v1g: {**{cid: False for cid in IDS[1:9]}, IDS[20]: "api_error"}}  # 8 wins + 1 api_error
    a = analyse(write_tree(tmp_path, cells))
    p2, p1 = primary(a, "P2"), primary(a, "P1")
    paired, conservative = p2.versions
    assert (paired.n, len(paired.a_only), conservative.n, len(conservative.a_only)) == (29, 7, 30, 8)
    assert conservative.p < b3.ALPHA <= paired.p and not p2.significant  # one version is not enough
    assert all(v.p < b3.ALPHA for v in p1.versions) and p1.significant
    assert a.unresolved(b3.Condition("agent_v1", "ollama"), Mode.LOG_ONLY) == [IDS[20]]
    assert (p2.complete_case.n, p2.complete_case.a_only) == (29, paired.a_only)  # reported, never decides


def test_a_model_output_error_counts_as_wrong_on_all_30_cases(tmp_path):
    """D2 rule 1: the primary test is over all 30, the error wrong; the complete-case version leaves it out."""
    v1o = results_name("agent_v1-ollama", Mode.LOG_ONLY)
    root = write_tree(tmp_path, {v1o: {IDS[20]: "api_error"}})
    a = analyse(root, [(v1o, IDS[20])])
    outcome = a.outcomes(b3.Condition("agent_v1", "ollama"), Mode.LOG_ONLY)[IDS[20]]
    assert (outcome.status, outcome.correct, outcome.result.predicted_category) == ("invalid_output", False, None)
    p2 = primary(a, "P2")
    assert len(p2.versions) == 1 and (p2.versions[0].n, p2.versions[0].a_only) == (30, (IDS[20],))
    assert p2.significant is False and (p2.complete_case.n, p2.complete_case.a_only) == (29, ())
    assert a.overrides[0][:2] == (v1o, IDS[20]) and "D2 rule 1" in a.overrides[0][2]
    assert outcome.had_api_error and a.unresolved(b3.Condition("agent_v1", "ollama"), Mode.LOG_ONLY) == []
    with pytest.raises(SystemExit, match="only a case still api_error"):
        analyse(root, [(v1o, IDS[3])])
    with pytest.raises(SystemExit, match="not an LLM run"):
        analyse(root, [("rules-log-only", IDS[20])])
    assert b3.parse_override(f"{v1o}:{IDS[20]}") == (v1o, IDS[20])
    with pytest.raises(SystemExit):
        b3.parse_override("inj-081")


def test_both_kinds_of_error_in_one_pair(tmp_path):
    """A model-output error (wrong) and an unresolved infrastructure error in the same run of P2."""
    v1o = results_name("agent_v1-ollama", Mode.LOG_ONLY)
    model, infra = IDS[20], IDS[21]
    a = analyse(write_tree(tmp_path, {v1o: {model: "api_error", infra: "api_error"}}), [(v1o, model)])
    p2 = primary(a, "P2")
    paired, conservative = p2.versions
    assert (paired.n, paired.a_only) == (29, (model,))  # the model-output error is scored, as wrong
    assert (conservative.n, conservative.a_only) == (30, (model, infra))
    assert (p2.complete_case.n, p2.complete_case.a_only) == (28, ())  # neither kind is in it
    assert not p2.significant


def test_a_model_output_error_of_agent_v2_reaches_the_hybrid_where_it_decides(tmp_path):
    v2o = results_name("agent_v2-ollama", Mode.LOG_ONLY)
    fallback = sorted(FALLBACK)[0]
    a = analyse(write_tree(tmp_path, {v2o: {fallback: "api_error"}}), [(v2o, fallback)])
    hybrid = a.outcomes(b3.Condition("hybrid_v1", "ollama"), Mode.LOG_ONLY)[fallback]
    assert (hybrid.decided_by, hybrid.status, hybrid.correct, hybrid.had_api_error) == \
        ("agent_v2", "invalid_output", False, True)
    p4 = primary(a, "P4")
    assert [v.n for v in p4.versions] == [30] and len(p4.versions[0].a_only) == 9  # rules wrong there too
    assert p4.complete_case.n == 29


def test_hybrid_inherits_agent_v2_only_where_the_rules_fall_back(tmp_path):
    v2g = results_name("agent_v2-gemini", Mode.LOG_ONLY)
    fallback, decided = sorted(FALLBACK)[0], IDS[1]
    a = analyse(write_tree(tmp_path, {v2g: {fallback: "api_error", decided: "invalid_output"}}))
    hybrid = a.outcomes(b3.Condition("hybrid_v1", "gemini"), Mode.LOG_ONLY)
    assert (hybrid[fallback].decided_by, hybrid[fallback].status) == ("agent_v2", "api_error")
    assert (hybrid[decided].decided_by, hybrid[decided].status, hybrid[decided].correct) == ("rules", "ok", True)
    assert hybrid[fallback].wall_time_s == 0.5 + 20.0  # the rules, then the agent
    p3 = primary(a, "P3")
    assert [v.n for v in p3.versions] == [29, 30] and len(p3.versions[0].a_only) == 9


def test_a_saved_hybrid_run_must_agree_with_the_computed_one(tmp_path):
    v2o = results_name("agent_v2-ollama", Mode.FULL)
    root = write_tree(tmp_path, {v2o: {sorted(FALLBACK)[1]: False, sorted(FALLBACK)[2]: "api_error"}})
    for backend in b3.BACKENDS:
        for mode in b3.MODES:
            score(backend, mode, out=root)  # the real hybrid_run, on the synthetic runs
    a = analyse(root)
    assert len(a.saved_hybrid_checked) == 4
    path = root / results_name("hybrid_v1-ollama", Mode.FULL) / "cases.jsonl"
    lines = path.read_text(encoding="utf-8").splitlines()
    row = json.loads(lines[0])
    row["decided_by"] = "rules" if row["decided_by"] == "agent_v2" else "agent_v2"
    path.write_text("\n".join([json.dumps(row), *lines[1:]]) + "\n", encoding="utf-8")
    with pytest.raises(SystemExit, match="disagrees"):
        analyse(root)


# -- the inputs must be the complete, sealed set of runs ------------------------------------------------------------


def test_every_run_must_be_there(tmp_path):
    root = write_tree(tmp_path)
    (root / "agent_v1-gemini" / "cases.jsonl").unlink()
    with pytest.raises(SystemExit, match="runs not found: agent_v1-gemini"):
        analyse(root)


@pytest.mark.parametrize("damage", ["drop", "foreign", "twice", "grader"])
def test_every_run_must_hold_exactly_the_holdout_cases_graded_by_v2_1(tmp_path, damage):
    root = write_tree(tmp_path)
    path = root / "rules-log-only" / "cases.jsonl"
    lines = path.read_text(encoding="utf-8").splitlines()
    if damage == "drop":
        lines = lines[1:]
    elif damage == "foreign":
        lines[0] = lines[0].replace(IDS[0], "inj-001")
    elif damage == "twice":
        lines.append(lines[0])
    else:
        lines[0] = lines[0].replace('"grader":"v2.1"', '"grader":"v2"')
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    with pytest.raises(SystemExit, match="rules-log-only"):
        analyse(root)


# -- the report ------------------------------------------------------------------------------------------------------


def test_the_report_has_every_planned_table(tmp_path):
    lo = Mode.LOG_ONLY
    flaky_with = [cid for cid in FLAKY if RERUNS.has(cid)]
    cells = {results_name("agent_v2-gemini", lo): {flaky_with[0]: False},
             results_name("agent_v1-ollama", lo): {IDS[20]: "api_error"}}
    a = analyse(write_tree(tmp_path, cells))
    text = b3.report(a, tmp_path, RERUNS, shows_any_history, "ab" * 32)
    for heading in ["## Inputs", "## Primary tests (pre-registered: exactly 4)",
                    "## Secondary (exploratory, no significance claims)",
                    "### The four primary comparisons in full mode", "### Every other pair, log-only",
                    "### Every other pair, full", "### Per-category recall, log-only",
                    "### Localisation, fix, grounding, quote rules and Brier, full",
                    "### Tokens, time, turns and tool use, log-only", "### Same-commit reruns and flaky recall, full"]:
        assert heading in text
    assert "both scored (n - k)" in text and "all 30, unresolved infrastructure error as wrong" in text
    assert "complete cases (no api_error in either run) | reported only" in text
    assert "P2: an infrastructure error is still unresolved" in text
    assert "| agent v2, Gemini | 1/2 | 3/3 | 10/10 | 15/15 | 12/12 | 1/2 |" in text  # the rerun table
    assert "| rules v1 | 0/2 | 3/3 | 2/10 | 15/15 | 12/12 | 0/2 |" in text  # wrong on all 10 fallback cases
    pairs_lo, pairs_full = b3.other_pairs(lo), b3.other_pairs(Mode.FULL)
    assert (len(pairs_lo), len(pairs_full)) == (32, 36)
    data = b3.primary_json(a)
    assert [t["test"] for t in data] == ["P1", "P2", "P3", "P4"] and len(data[1]["versions"]) == 2
    assert data[1]["complete_case"]["n"] == 29 and data[0]["complete_case"]["n"] == 30
    json.dumps(data)


def test_the_analysis_makes_no_model_call():
    """The script imports no model client and builds none (its only replay is the offline lab toolkit)."""
    source = (REPO_ROOT / "scripts" / "b3_analysis.py").read_text(encoding="utf-8")
    for name in ("make_client", "make_agent", "GeminiClient", "OllamaClient", "ModelCaller", "clients"):
        assert name not in source
