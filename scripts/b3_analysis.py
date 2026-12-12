"""B3: the analysis of the phase-B runs on the 30 holdout cases, fixed before any holdout result exists.

    python scripts/b3_analysis.py [--results results/b3-holdout] [--report PATH.md]
                                  [--model-output-error RUN:CASE ...]

The plan is ``docs/preregistration/phase-b.md``, section 3 (sealed by ``38a97db``). This script reads saved runs
only. It makes no model call, and no tool call except an offline replay of the recorded ``list_runs`` and
``get_run`` calls, for the same-commit-rerun table.

**Inputs.** One results root (``--results``) holding the 14 runs the plan requires: ``rules`` in both modes, and
one_call_v2, agent_v1 and agent_v2 on both backends in both modes, each in its runner's own directory
(``<name>-<backend>[-log-only]``). Hybrid v1 is computed here, case by case, from the rules run and the agent v2
run of the same mode and backend, with ``predictors.hybrid.rules_decide``. A saved ``hybrid_v1-*`` run, when
present, must agree with that case for case. Every run must hold exactly the holdout cases, each once, all graded
by grader v2.1.

**Statuses and errors** (phase-b.md, section 3, with D2 in ``docs/preregistration/phase-b-deviations.md``).
ok and invalid_output are scored; invalid_output counts as wrong. An api_error is one of two kinds:

1. A model-output error: the model's own output caused it, deterministically (the same error on every attempt
   the sealed rules allow, like phase A's Ollama tool-call parse error, inj-024). It counts as wrong
   (invalid_output), on all 30 cases, as in phase A. ``--model-output-error RUN:CASE`` names each one; the report
   lists them.
2. An infrastructure error (network, quota, timeouts, transient server errors): never scored. The case is resumed
   until it succeeds. Any api_error not named as a model-output error is treated as this kind, still unresolved.

Hybrid v1 inherits agent v2's status, and its kind of error, on the cases agent v2 decides.

**Primary tests (exactly 4, as sealed).** Exact two-sided McNemar on category correctness, log-only mode,
Bonferroni over the 4: alpha = 0.0125 each. P1 agent v2 vs agent v1, Gemini; P2 the same, Ollama; P3 hybrid v1
vs rules v1, Gemini; P4 the same, Ollama. p = min(1, 2 * P(X <= min(b, c))), X ~ Binomial(b + c, 1/2).
The primary test is over all 30 cases, model-output errors counted as wrong. If an infrastructure error is still
unresolved in either run, the test is computed twice: over the cases both runs scored (n - k), and over all 30
with each unresolved infrastructure error counted as wrong. It is significant only if both give p < alpha (D2).
The complete-case version (only the cases with no api_error of either kind in either run) is always reported
next to it. It never decides.

**Secondary (exploratory, no significance claims).** Full mode; every other pair (discordant counts and the
unadjusted exact p, as a description only); per-category recall; localisation, exact fix (restore-type cases),
grounding, quote rules and Brier; tokens, time, turns and tool use; same-commit reruns and flaky recall.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from itertools import combinations
from pathlib import Path
from statistics import mean
from typing import Any

from ci_triage.diagnosis import CATEGORIES
from ci_triage.evaluation.agent_run import AgentCaseRecord, AgentCaseRecordV2, read_agent_records
from ci_triage.evaluation.grader import DEFAULT_GRADER, CaseResult, grade_case
from ci_triage.evaluation.ground_truth import GroundTruth
from ci_triage.evaluation.hybrid_run import HybridCaseRecord
from ci_triage.evaluation.llm_run import read_records
from ci_triage.evaluation.metrics import summarise
from ci_triage.evaluation.run import results_name
from ci_triage.labpaths import RESULTS_DIR
from ci_triage.llm.calling import LLMCallRecord
from ci_triage.predictors.hybrid import fired_rule, rules_decide
from ci_triage.tools import Mode

DEFAULT_RESULTS = RESULTS_DIR / "b3-holdout"
GRADER = "v2.1"
ALPHA = 0.05 / 4  # Bonferroni over the 4 primary tests
HEADLINE = Mode.LOG_ONLY
MODES = (Mode.LOG_ONLY, Mode.FULL)
BACKENDS = ("gemini", "ollama")
SCORED = ("ok", "invalid_output")
HISTORY_TOOLS = ("list_runs", "get_run")  # the tools that can show a same-commit rerun


@dataclass(frozen=True)
class Condition:
    """A predictor on a backend (rules v1 have none)."""

    predictor: str
    backend: str | None = None

    @property
    def name(self) -> str:
        return self.predictor if self.backend is None else f"{self.predictor}-{self.backend}"

    @property
    def label(self) -> str:
        what = {"rules": "rules v1", "one_call_v2": "one-call v2", "agent_v1": "agent v1", "agent_v2": "agent v2",
                "hybrid_v1": "hybrid v1"}[self.predictor]
        return what if self.backend is None else f"{what}, {self.backend.capitalize()}"


RULES = Condition("rules")
LLM_PREDICTORS = ("one_call_v2", "agent_v1", "agent_v2")
CONDITIONS: tuple[Condition, ...] = (RULES, *(Condition(p, b) for p in (*LLM_PREDICTORS, "hybrid_v1")
                                              for b in BACKENDS))
SAVED = tuple(c for c in CONDITIONS if c.predictor != "hybrid_v1")  # the 7 conditions with runs of their own
PRIMARY: tuple[tuple[str, Condition, Condition], ...] = (
    ("P1", Condition("agent_v2", "gemini"), Condition("agent_v1", "gemini")),
    ("P2", Condition("agent_v2", "ollama"), Condition("agent_v1", "ollama")),
    ("P3", Condition("hybrid_v1", "gemini"), RULES),
    ("P4", Condition("hybrid_v1", "ollama"), RULES),
)


def run_dir_name(condition: Condition, mode: Mode) -> str:
    return results_name(condition.name, mode)


# -- statistics -------------------------------------------------------------------------------------------------


def mcnemar_exact(b: int, c: int) -> float:
    """Exact two-sided McNemar p: 2 * P(X <= min(b, c)) for X ~ Binomial(b + c, 1/2), at most 1."""
    n = b + c
    if n == 0:
        return 1.0
    tail = sum(math.comb(n, i) for i in range(min(b, c) + 1))
    return min(1.0, 2 * tail / 2**n)


def wilson(k: int, n: int, z: float = 1.959963984540054) -> tuple[float, float]:
    """95% Wilson score interval for k of n."""
    if n == 0:
        return 0.0, 1.0
    p = k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return max(0.0, centre - half), min(1.0, centre + half)


# -- one case of one run ----------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Outcome:
    case_id: str
    status: str  # ok | invalid_output | api_error
    result: CaseResult | None  # the graded case; None for an unresolved api_error
    llm_calls: tuple[LLMCallRecord, ...] = ()
    wall_time_s: float = 0.0
    turns: int | None = None  # agents only
    own_tool_calls: int | None = None  # agents only: their own calls, the bundle's left out
    repeated_calls: int = 0
    answered_by: str | None = None  # agent v2
    repeat_forced: bool = False  # agent v2
    unparseable: int = 0  # agent v2
    decided_by: str | None = None  # hybrid v1
    rule: str | None = None  # hybrid v1: the rule that fired
    history: tuple[tuple[str, Any], ...] = ()  # list_runs / get_run calls whose output the predictor saw
    diagnosed: str | None = None  # a model-output api_error, counted as invalid_output (D2 rule 1), and why

    @property
    def scored(self) -> bool:
        return self.status in SCORED

    @property
    def correct(self) -> bool:
        return self.scored and self.result is not None and self.result.category_correct

    @property
    def had_api_error(self) -> bool:
        """An api_error of either kind: a model-output error (scored as wrong) or an unresolved one."""
        return not self.scored or self.diagnosed is not None


def _history(calls: Iterable[tuple[str, Any]]) -> tuple[tuple[str, Any], ...]:
    return tuple((name, args) for name, args in calls if name in HISTORY_TOOLS)


def _lines(path: Path) -> list[str]:
    return [line for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def load_rules(path: Path) -> list[Outcome]:
    out = []
    for line in _lines(path):
        r = CaseResult.model_validate_json(line)
        out.append(Outcome(r.case_id, "ok", r, wall_time_s=r.wall_time_s,
                           history=_history((c.tool, c.arguments) for c in r.calls)))
    return out


def load_one_call(path: Path) -> list[Outcome]:
    return [Outcome(r.case_id, r.status, r.result, tuple(r.llm_calls), r.wall_time_s,
                    history=_history((c.tool, c.arguments) for c in (r.result.calls if r.result else [])))
            for r in read_records(path)]


def load_agent(path: Path, v2: bool) -> list[Outcome]:
    out = []
    for r in read_agent_records(path, AgentCaseRecordV2 if v2 else AgentCaseRecord):
        bundle = [(c.tool, c.arguments) for c in (r.result.calls[:r.bundle_tool_calls] if r.result else [])]
        own = [(t.name, t.arguments) for t in r.tool_calls if t.shown]
        extra = {}
        if isinstance(r, AgentCaseRecordV2):
            extra = dict(answered_by=r.answered_by, repeat_forced=r.repeat_forced,
                         unparseable=r.unparseable_tool_calls)
        out.append(Outcome(r.case_id, r.status, r.result, tuple(r.llm_calls), r.wall_time_s, turns=r.turns_used,
                           own_tool_calls=len(r.tool_calls), repeated_calls=r.repeated_calls,
                           history=_history(bundle + own), **extra))
    return out


def load_saved_hybrid(path: Path) -> list[HybridCaseRecord]:
    return [HybridCaseRecord.model_validate_json(line) for line in _lines(path)]


def combine_hybrid(rules: Mapping[str, Outcome], agent: Mapping[str, Outcome]) -> dict[str, Outcome]:
    """Hybrid v1 case by case: the rules' case where rules 1-6 fired, else agent v2's (``rules_decide``).
    Its wall time and model calls are what the live hybrid spends: the rules, plus the agent on a fallback."""
    out = {}
    for case_id, r in rules.items():
        diagnosis = r.result.diagnosis if r.result is not None else None
        rule = fired_rule(diagnosis)
        if rules_decide(diagnosis):
            out[case_id] = replace(r, decided_by="rules", rule=rule)
        else:
            a = agent[case_id]
            out[case_id] = replace(a, decided_by="agent_v2", rule=rule, wall_time_s=r.wall_time_s + a.wall_time_s)
    return out


# -- the whole set of runs --------------------------------------------------------------------------------------


@dataclass
class Analysis:
    case_ids: tuple[str, ...]
    truth: Mapping[str, GroundTruth]
    runs: dict[tuple[Condition, Mode], dict[str, Outcome]]
    sources: dict[str, str] = field(default_factory=dict)  # run directory -> sha256 of its cases.jsonl
    overrides: list[tuple[str, str, str]] = field(default_factory=list)  # model-output errors: (run, case, why)
    saved_hybrid_checked: list[str] = field(default_factory=list)

    def outcomes(self, condition: Condition, mode: Mode) -> dict[str, Outcome]:
        return self.runs[(condition, mode)]

    def unresolved(self, condition: Condition, mode: Mode) -> list[str]:
        """Cases still api_error: infrastructure errors not resolved by resuming (D2 rule 2)."""
        return [c for c, o in self.outcomes(condition, mode).items() if not o.scored]


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _check_cases(name: str, outcomes: Sequence[Outcome], case_ids: Sequence[str]) -> dict[str, Outcome]:
    by_case = {o.case_id: o for o in outcomes}
    if len(by_case) != len(outcomes):
        raise SystemExit(f"{name}: a case is listed twice")
    missing, foreign = sorted(set(case_ids) - set(by_case)), sorted(set(by_case) - set(case_ids))
    if missing or foreign:
        raise SystemExit(f"{name}: cases missing {missing[:5]}, cases outside the holdout {foreign[:5]}")
    graders = {o.result.grader for o in outcomes if o.result is not None}
    if graders - {GRADER}:
        raise SystemExit(f"{name}: graded with {sorted(graders)}, the plan uses grader {GRADER}")
    return {c: by_case[c] for c in case_ids}


def parse_override(spec: str) -> tuple[str, str]:
    run, sep, case = spec.rpartition(":")
    if not sep or not run or not case:
        raise SystemExit(f"--model-output-error {spec!r}: expected RUN:CASE, e.g. agent_v1-ollama-log-only:inj-071")
    return run, case


def load_analysis(results: Path, case_ids: Sequence[str], truth: Mapping[str, GroundTruth],
                  model_output_errors: Sequence[tuple[str, str]] = (),
                  reason: str = "model-output error: the same error on every attempt the sealed rules allow "
                                "(D2 rule 1)") -> Analysis:
    """Read and check every run under ``results``, count the named model-output errors as invalid_output (wrong),
    then compute hybrid v1."""
    results = Path(results)
    missing = [run_dir_name(c, m) for c in SAVED for m in MODES
               if not (results / run_dir_name(c, m) / "cases.jsonl").is_file()]
    if missing:
        raise SystemExit(f"{results}: runs not found: {', '.join(missing)}")
    analysis = Analysis(tuple(case_ids), truth, {})
    for condition in SAVED:
        for mode in MODES:
            name = run_dir_name(condition, mode)
            path = results / name / "cases.jsonl"
            if condition == RULES:
                outcomes = load_rules(path)
            elif condition.predictor == "one_call_v2":
                outcomes = load_one_call(path)
            else:
                outcomes = load_agent(path, v2=condition.predictor == "agent_v2")
            analysis.runs[(condition, mode)] = _check_cases(name, outcomes, case_ids)
            analysis.sources[name] = _sha256(path)
    by_name = {run_dir_name(c, m): (c, m) for c in SAVED for m in MODES}
    for run, case in model_output_errors:
        if run not in by_name or by_name[run][0] == RULES:
            raise SystemExit(f"--model-output-error {run}:{case}: not an LLM run (one of "
                             f"{', '.join(n for n, (c, _) in by_name.items() if c != RULES)})")
        outcomes = analysis.runs[by_name[run]]
        if case not in outcomes or outcomes[case].status != "api_error":
            raise SystemExit(f"--model-output-error {run}:{case}: only a case still api_error can be a "
                             "model-output error")
        graded = grade_case(truth[case], None, [], f"api_error counted as invalid_output: {reason}",
                            grader=DEFAULT_GRADER)
        outcomes[case] = replace(outcomes[case], status="invalid_output", result=graded, diagnosed=reason)
        analysis.overrides.append((run, case, reason))
    for backend in BACKENDS:
        for mode in MODES:
            hybrid = Condition("hybrid_v1", backend)
            combined = combine_hybrid(analysis.outcomes(RULES, mode),
                                      analysis.outcomes(Condition("agent_v2", backend), mode))
            analysis.runs[(hybrid, mode)] = combined
            saved = results / run_dir_name(hybrid, mode) / "cases.jsonl"
            if saved.is_file():
                _check_saved_hybrid(run_dir_name(hybrid, mode), load_saved_hybrid(saved), combined,
                                    {case for run, case in model_output_errors
                                     if run == run_dir_name(Condition("agent_v2", backend), mode)})
                analysis.saved_hybrid_checked.append(run_dir_name(hybrid, mode))
    return analysis


def _check_saved_hybrid(name: str, saved: Sequence[HybridCaseRecord], combined: Mapping[str, Outcome],
                        overridden: set[str]) -> None:
    """The saved hybrid run (``hybrid_run``) must agree with the one computed here, case for case. A case whose
    agent v2 api_error was counted as invalid_output here is saved as api_error."""
    by_case = {r.case_id: r for r in saved}
    if sorted(by_case) != sorted(combined):
        raise SystemExit(f"{name}: the saved hybrid run has other cases than the rules run")
    for case_id, mine in combined.items():
        theirs = by_case[case_id]
        status = "api_error" if case_id in overridden else mine.status
        if (theirs.decided_by, theirs.status) != (mine.decided_by, status) or \
                (theirs.result is not None and theirs.result.category_correct) != mine.correct:
            raise SystemExit(f"{name}: {case_id} disagrees with the hybrid computed from the rules and agent v2 runs")


# -- comparisons ------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Discordance:
    over: str  # which cases: "all 30", "both scored (n - k)", "all 30, ... as wrong", "complete cases"
    n: int
    a_only: tuple[str, ...]  # cases only A got right
    b_only: tuple[str, ...]  # cases only B got right
    a_correct: int
    b_correct: int

    @property
    def p(self) -> float:
        return mcnemar_exact(len(self.a_only), len(self.b_only))


def discordance(a: Mapping[str, Outcome], b: Mapping[str, Outcome], case_ids: Sequence[str], over: str,
                both_scored: bool = False, complete: bool = False) -> Discordance:
    """Over every case; with ``both_scored``, the cases both runs scored; with ``complete``, the cases with no
    api_error of either kind in either run."""
    cases = [c for c in case_ids if (not both_scored or (a[c].scored and b[c].scored))
             and (not complete or not (a[c].had_api_error or b[c].had_api_error))]
    return Discordance(over, len(cases), tuple(c for c in cases if a[c].correct and not b[c].correct),
                       tuple(c for c in cases if b[c].correct and not a[c].correct),
                       sum(a[c].correct for c in cases), sum(b[c].correct for c in cases))


def compare(analysis: Analysis, a: Condition, b: Condition, mode: Mode) -> list[Discordance]:
    """The versions that decide (D2): one over every case (model-output errors wrong) when neither run has an
    unresolved infrastructure error; else two, over the cases both runs scored and over every case with the
    unresolved errors counted as wrong."""
    oa, ob, ids = analysis.outcomes(a, mode), analysis.outcomes(b, mode), analysis.case_ids
    if not (analysis.unresolved(a, mode) or analysis.unresolved(b, mode)):
        return [discordance(oa, ob, ids, f"all {len(ids)}")]
    return [discordance(oa, ob, ids, "both scored (n - k)", both_scored=True),
            discordance(oa, ob, ids, f"all {len(ids)}, unresolved infrastructure error as wrong")]


def complete_case(analysis: Analysis, a: Condition, b: Condition, mode: Mode) -> Discordance:
    """D2 rule 3: only the cases with no api_error of either kind in either run. Reported; never decides."""
    return discordance(analysis.outcomes(a, mode), analysis.outcomes(b, mode), analysis.case_ids,
                       "complete cases (no api_error in either run)", complete=True)


@dataclass(frozen=True)
class PrimaryTest:
    test_id: str
    a: Condition
    b: Condition
    versions: tuple[Discordance, ...]  # the versions that decide; all must give p < alpha
    complete_case: Discordance  # reported next to them; never decides

    @property
    def significant(self) -> bool:
        return all(v.p < ALPHA for v in self.versions)


def primary_tests(analysis: Analysis) -> list[PrimaryTest]:
    return [PrimaryTest(test_id, a, b, tuple(compare(analysis, a, b, HEADLINE)),
                        complete_case(analysis, a, b, HEADLINE)) for test_id, a, b in PRIMARY]


# -- the report -------------------------------------------------------------------------------------------------


def _p(p: float) -> str:
    return f"{p:.3g}" if p >= 0.001 else f"{p:.2e}"


def _cases(ids: Sequence[str]) -> str:
    return ", ".join(ids) if ids else "-"


def _frac(k: int, n: int) -> str:
    return f"{k}/{n}"


def _table(header: Sequence[str], rows: Iterable[Sequence[Any]]) -> list[str]:
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    lines += ["| " + " | ".join(str(cell) for cell in row) + " |" for row in rows]
    return lines + [""]


def _scored_results(outcomes: Mapping[str, Outcome]) -> list[CaseResult]:
    return [o.result for o in outcomes.values() if o.scored and o.result is not None]


def section_inputs(analysis: Analysis, results: Path) -> list[str]:
    lines = ["## Inputs", "", f"Results root `{results.as_posix()}`; {len(analysis.case_ids)} holdout cases "
             f"({analysis.case_ids[0]} to {analysis.case_ids[-1]}); grader {GRADER}.", ""]
    lines += _table(["run", "cases.jsonl sha256", "ok", "invalid_output", "api_error, unresolved infrastructure"],
                    ([name, f"`{sha[:16]}`", *_status_counts(analysis, name)] for name, sha in analysis.sources.items()))
    if analysis.overrides:
        lines += ["Model-output errors, counted as invalid_output (wrong) on all 30 cases (D2 rule 1):", ""]
        lines += [f"- `{run}` {case}: {why}" for run, case, why in analysis.overrides] + [""]
    checked = ", ".join(f"`{n}`" for n in analysis.saved_hybrid_checked) or "none saved"
    lines += [f"Hybrid v1 is computed here from the rules and agent v2 runs. Saved hybrid runs that agree with it "
              f"case for case: {checked}.", ""]
    return lines


def _status_counts(analysis: Analysis, name: str) -> list[int]:
    for (condition, mode), outcomes in analysis.runs.items():
        if run_dir_name(condition, mode) == name:
            count = Counter(o.status for o in outcomes.values())
            return [count["ok"], count["invalid_output"], count["api_error"]]
    raise KeyError(name)


def section_primary(analysis: Analysis) -> list[str]:
    lines = ["## Primary tests (pre-registered: exactly 4)", "",
             f"Exact two-sided McNemar on category correctness, {HEADLINE.value} mode, Bonferroni over the 4: "
             f"alpha = {ALPHA} each. A non-significant primary test is not evidence of no effect (30 cases give "
             "low power; see the sealed power table).", ""]
    rows = []
    tests = primary_tests(analysis)
    for test in tests:
        verdict = "**significant**" if test.significant else "not significant"
        for v, role in [*((v, "decides") for v in test.versions), (test.complete_case, "reported only")]:
            rows.append([test.test_id, f"{test.a.label} vs {test.b.label}", v.over, role,
                         f"{_frac(v.a_correct, v.n)} vs {_frac(v.b_correct, v.n)}",
                         f"{len(v.a_only)} / {len(v.b_only)}", _p(v.p), verdict if role == "decides" else "-"])
    lines += _table(["test", "A vs B", "cases", "role", "correct, A vs B", "only A right / only B right", "exact p",
                     f"at alpha = {ALPHA}"], rows)
    lines += ["Errors (D2): a model-output error counts as wrong on all 30 cases. The complete-case version leaves "
              "out every case with an api_error of either kind; it is reported, and never decides.", ""]
    for test in tests:
        if len(test.versions) > 1:
            lines += [f"{test.test_id}: an infrastructure error is still unresolved, so {test.test_id} is significant "
                      "only if both deciding versions give p < alpha. "
                      + ("Both do." if test.significant else f"So {test.test_id} is not significant.")]
    if any(len(t.versions) > 1 for t in tests):
        lines += [""]
    lines += ["Discordant cases:", ""]
    for test in primary_tests(analysis):
        v = test.versions[-1]
        lines.append(f"- {test.test_id}: only {test.a.label} right: {_cases(v.a_only)}; "
                     f"only {test.b.label} right: {_cases(v.b_only)}")
    return lines + [""]


def section_accuracy(analysis: Analysis, mode: Mode) -> list[str]:
    rows = []
    for c in CONDITIONS:
        outcomes = analysis.outcomes(c, mode)
        n, k = len(outcomes), len(analysis.unresolved(c, mode))
        right = sum(o.correct for o in outcomes.values())
        lo, hi = wilson(right, n)
        scored = _scored_results(outcomes)
        rows.append([c.label, f"{right}/{n} ({right / n:.1%})", f"{lo:.0%}-{hi:.0%}",
                     f"{right}/{n - k}" if k else "-", f"{summarise(c.name, scored, mode.value).macro_f1:.3f}"])
    return [f"### Category accuracy, {mode.value}", ""] + _table(
        ["condition", "correct (api_error as wrong)", "95% Wilson", "on n - k", "macro-F1 (scored cases)"], rows)


def section_pairs(analysis: Analysis, mode: Mode, pairs: Iterable[tuple[Condition, Condition]], title: str) -> list[str]:
    rows = []
    for a, b in pairs:
        v = compare(analysis, a, b, mode)[0]
        rows.append([a.label, b.label, v.over, f"{v.a_correct} vs {v.b_correct}", f"{len(v.a_only)} / {len(v.b_only)}",
                     _p(v.p)])
    return [title, ""] + _table(["A", "B", "cases", "correct, A vs B", "only A / only B", "exact p (unadjusted)"], rows)


def other_pairs(mode: Mode) -> list[tuple[Condition, Condition]]:
    primary = {(a, b) for _, a, b in PRIMARY} | {(b, a) for _, a, b in PRIMARY}
    return [(a, b) for a, b in combinations(CONDITIONS, 2) if not (mode is HEADLINE and (a, b) in primary)]


def section_recall(analysis: Analysis, mode: Mode) -> list[str]:
    rows = []
    for c in CONDITIONS:
        outcomes = analysis.outcomes(c, mode).values()
        row = [c.label]
        for category in CATEGORIES:
            mine = [o for o in outcomes if analysis.truth[o.case_id].category == category]
            row.append(_frac(sum(o.correct for o in mine), len(mine)))
        rows.append(row)
    return [f"### Per-category recall, {mode.value}", ""] + _table(["condition", *CATEGORIES], rows)


def section_quality(analysis: Analysis, mode: Mode) -> list[str]:
    rows = []
    for c in CONDITIONS:
        scored = _scored_results(analysis.outcomes(c, mode))
        s = summarise(c.name, scored, mode.value)
        restore = [r for r in scored if r.fix_kind == "restore"]
        rows.append([c.label, len(scored), _frac(sum(r.step_correct for r in scored), len(scored)),
                     _frac(sum(r.file_correct for r in scored), len(scored)),
                     _frac(sum(r.fix_match == "exact" for r in restore), len(restore)),
                     _frac(sum(r.evidence_grounded for r in scored), len(scored)),
                     _frac(s.cases_quote_rules_followed, len(scored)), f"{s.brier:.3f}"])
    return [f"### Localisation, fix, grounding, quote rules and Brier, {mode.value}", "",
            "Over the scored cases (an invalid_output has no diagnosis: no file, fix or quote, confidence 0).", ""] + \
        _table(["condition", "scored", "failing step", "suspect file", "exact fix, restore-type", "grounding (cases)",
                "quote rules followed (cases)", "Brier"], rows)


def _per_case(values: Sequence[float]) -> str:
    return f"{mean(values):,.0f}" if values else "-"


def section_cost(analysis: Analysis, mode: Mode) -> list[str]:
    rows = []
    for c in CONDITIONS:
        outcomes = list(analysis.outcomes(c, mode).values())
        calls = [call for o in outcomes for call in o.llm_calls]
        tokens_in = [sum(x.tokens_in or 0 for x in o.llm_calls) for o in outcomes]
        tokens_out = [sum(x.tokens_out or 0 for x in o.llm_calls) for o in outcomes]
        agentic = [o for o in outcomes if o.turns is not None]
        v2 = [o for o in outcomes if o.answered_by is not None or o.unparseable or o.repeat_forced]
        notes = []
        if c.predictor in ("agent_v2", "hybrid_v1") and agentic:
            how = Counter(o.answered_by for o in agentic)
            notes.append(f"submit {how['submit_diagnosis']} / schema {how['schema']}, "
                         f"repeat_forced {sum(o.repeat_forced for o in v2)}, "
                         f"unparseable {sum(o.unparseable for o in v2)}")
        if c.predictor == "hybrid_v1":
            notes.insert(0, f"decided by rules {sum(o.decided_by == 'rules' for o in outcomes)}, "
                            f"agent v2 {sum(o.decided_by == 'agent_v2' for o in outcomes)}")
        rows.append([c.label, _per_case(tokens_in) if calls else "-", _per_case(tokens_out) if calls else "-",
                     f"{len(calls)} / {sum(x.attempts for x in calls)}" if calls else "-",
                     f"{mean(o.wall_time_s for o in outcomes):.1f} / {max(o.wall_time_s for o in outcomes):.1f}",
                     f"{mean(o.turns for o in agentic):.2f}" if agentic else "-",
                     f"{mean(o.own_tool_calls for o in agentic):.2f}" if agentic else "-",
                     sum(o.repeated_calls for o in agentic) if agentic else "-", "; ".join(notes) or "-"])
    return [f"### Tokens, time, turns and tool use, {mode.value}", "",
            "Per case over the final records (a case re-run by --resume counts once; the Gemini call ledger counts "
            "every attempt). Hybrid v1: the rules, plus agent v2 on the cases it decides.", ""] + \
        _table(["condition", "tokens in / case", "tokens out / case", "model calls / attempts",
                "wall time / case, mean / max (s)", "turns / case", "own tool calls / case", "repeated calls",
                "notes"], rows)


@dataclass(frozen=True)
class Reruns:
    """The same-commit reruns of each case, from the lab: run ids and their conclusions."""

    runs: Mapping[str, tuple[tuple[int, str], ...]]

    def has(self, case_id: str) -> bool:
        return bool(self.runs.get(case_id))

    def ids(self, case_id: str) -> frozenset[int]:
        return frozenset(run_id for run_id, _ in self.runs.get(case_id, ()))


ShowsRerun = Callable[[str, Mode, Sequence[tuple[str, Any]]], bool]


def section_reruns(analysis: Analysis, mode: Mode, reruns: Reruns, shows_rerun: ShowsRerun) -> list[str]:
    ids = analysis.case_ids
    flaky = [c for c in ids if analysis.truth[c].category == "flaky"]
    other = [c for c in ids if analysis.truth[c].category != "flaky"]
    with_rerun = [c for c in ids if reruns.has(c)]
    rows = []
    for cond in CONDITIONS:
        o = analysis.outcomes(cond, mode)
        right = lambda cases: sum(o[c].correct for c in cases)  # noqa: E731
        shown = [c for c in with_rerun if o[c].scored and shows_rerun(c, mode, o[c].history)]
        shown_flaky = [c for c in shown if c in flaky]
        rows.append([cond.label,
                     _frac(right([c for c in flaky if reruns.has(c)]), sum(reruns.has(c) for c in flaky)),
                     _frac(right([c for c in flaky if not reruns.has(c)]), sum(not reruns.has(c) for c in flaky)),
                     _frac(right([c for c in other if reruns.has(c)]), sum(reruns.has(c) for c in other)),
                     _frac(right([c for c in other if not reruns.has(c)]), sum(not reruns.has(c) for c in other)),
                     _frac(len(shown), len(with_rerun)), _frac(right(shown_flaky), len(shown_flaky))])
    passed = sorted(c for c in with_rerun if any(concl == "success" for _, concl in reruns.runs[c]))
    return [f"### Same-commit reruns and flaky recall, {mode.value}", "",
            f"{len(with_rerun)} of {len(ids)} cases have an earlier run of the triaged commit; it passed in "
            f"{_cases(passed)}. \"Shown\": a list_runs or get_run result the predictor saw lists a rerun "
            "(recorded calls replayed offline).", ""] + \
        _table(["condition", "flaky correct, with rerun", "flaky correct, without", "other correct, with rerun",
                "other correct, without", "rerun shown (cases)", "flaky correct when shown"], rows)


def report(analysis: Analysis, results: Path, reruns: Reruns, shows_rerun: ShowsRerun, script_sha256: str = "") -> str:
    lines = ["# B3: phase-B results on the holdout (generated by scripts/b3_analysis.py)", "",
             "Plan: `docs/preregistration/phase-b.md`, section 3." +
             (f" Analysis script sha256 `{script_sha256[:16]}`." if script_sha256 else ""), ""]
    lines += section_inputs(analysis, results)
    lines += section_primary(analysis)
    lines += ["## Secondary (exploratory, no significance claims)", "",
              "Everything below is descriptive. The exact p of a secondary pair is unadjusted and is not a test.", ""]
    for mode in MODES:
        lines += section_accuracy(analysis, mode)
    full_primary = [(a, b) for _, a, b in PRIMARY]
    lines += section_pairs(analysis, Mode.FULL, full_primary, "### The four primary comparisons in full mode")
    for mode in MODES:
        pairs = [p for p in other_pairs(mode) if not (mode is Mode.FULL and p in full_primary)]
        lines += section_pairs(analysis, mode, pairs, f"### Every other pair, {mode.value}")
    for section in (section_recall, section_quality, section_cost):
        for mode in MODES:
            lines += section(analysis, mode)
    for mode in MODES:
        lines += section_reruns(analysis, mode, reruns, shows_rerun)
    return "\n".join(lines).rstrip() + "\n"


def primary_json(analysis: Analysis) -> list[dict[str, Any]]:
    def one(v: Discordance) -> dict[str, Any]:
        return {"cases": v.over, "n": v.n, "a_correct": v.a_correct, "b_correct": v.b_correct,
                "a_only": list(v.a_only), "b_only": list(v.b_only), "p": v.p}

    return [{"test": t.test_id, "a": t.a.name, "b": t.b.name, "mode": HEADLINE.value, "alpha": ALPHA,
             "significant": t.significant, "versions": [one(v) for v in t.versions],
             "complete_case": one(t.complete_case)}
            for t in primary_tests(analysis)]


# -- the lab (main only: the tests use synthetic inputs) ---------------------------------------------------------


def lab_inputs() -> tuple[list[str], dict[str, GroundTruth], Reruns, ShowsRerun]:
    from ci_triage.evaluation.ground_truth import load_ground_truth
    from ci_triage.replay import CASE_SETS, ReplaySource, load_cases, load_lab
    from ci_triage.tools import make_toolkit

    lab = load_lab()
    cases = {case.case_id: case for case in load_cases(lab, CASE_SETS["holdout"])}
    truth = load_ground_truth(lab.root)
    runs = {}
    for case_id, case in cases.items():
        ids = sorted(ReplaySource(case, lab).same_commit_reruns)
        runs[case_id] = tuple((run_id, (lab.run(run_id) or {}).get("conclusion") or "") for run_id in ids)
    reruns = Reruns(runs)

    def shows_rerun(case_id: str, mode: Mode, calls: Sequence[tuple[str, Any]]) -> bool:
        wanted = reruns.ids(case_id)
        if not wanted or not calls:
            return False
        case = cases[case_id]
        toolkit = make_toolkit(ReplaySource(case, lab), case.eval_commit, mode)
        for name, arguments in calls:
            out = toolkit.call(name, arguments).model_dump(mode="json")
            seen = {out.get("id")} | {run.get("id") for run in out.get("runs") or []}
            if seen & wanted:
                return True
        return False

    return sorted(cases), {c: truth[c] for c in cases}, reruns, shows_rerun


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python scripts/b3_analysis.py", description=__doc__.split("\n")[0])
    parser.add_argument("--results", type=Path, default=DEFAULT_RESULTS, help=f"default {DEFAULT_RESULTS}")
    parser.add_argument("--report", type=Path, default=None, help="default: <results>/b3-analysis.md")
    parser.add_argument("--model-output-error", action="append", default=[], metavar="RUN:CASE",
                        help="an api_error diagnosed as a model-output error (D2 rule 1): counted as invalid_output, "
                             "wrong; repeatable")
    args = parser.parse_args(argv)
    case_ids, truth, reruns, shows_rerun = lab_inputs()
    if len(case_ids) != 30:
        raise SystemExit(f"the plan is for the 30 holdout cases; the lab gives {len(case_ids)}")
    analysis = load_analysis(args.results, case_ids, truth, [parse_override(s) for s in args.model_output_error])
    text = report(analysis, args.results, reruns, shows_rerun, _sha256(Path(__file__)))
    path = args.report or args.results / "b3-analysis.md"
    path.write_text(text, encoding="utf-8", newline="\n")
    path.with_suffix(".json").write_text(json.dumps(primary_json(analysis), indent=1) + "\n", encoding="utf-8",
                                         newline="\n")
    sys.stdout.write(text)
    print(f"wrote {path} and {path.with_suffix('.json')}")


if __name__ == "__main__":
    main()
