"""Regression (C4), offline: today's code reproduces banked phase A/B outputs exactly.

- Rules v1 on all 90 lab cases (the 60 v1.0 cases and the 30 holdout cases), in both modes: the same diagnosis and
  the same tool calls (tool, arguments, output size, availability) as banked.
- Hybrid v1 (log-only) on six holdout cases that agent v2 decided, with the model replaying the Gemini answers that
  agent v2's banked records hold: the banked diagnosis, and the same turns and tool calls.

The banked outputs come from ``results/`` (gitignored) through ``scripts/extract_regression_fixtures.py`` into
``tests/data/regression/``, which holds no label. Some banked runs were written with ``exclude_none``, so a diagnosis
is compared in the form it was banked: with its null fields, or without them where the banked one has none.
"""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

import pytest
from conftest import ALL_CASES, LAB

from ci_triage.agent.config import load_agent_config
from ci_triage.agent.loop_v2 import SUBMIT, ToolAgentV2, no_retry_rule
from ci_triage.labpaths import REPO_ROOT
from ci_triage.llm.calling import ModelCaller
from ci_triage.llm.clients import FakeClient, FakeTurn
from ci_triage.predictors.base import CaseView
from ci_triage.predictors.hybrid import HybridPredictor
from ci_triage.predictors.rules import RulesPredictor
from ci_triage.replay import ReplaySource
from ci_triage.tools import Mode, make_toolkit

DATA = Path(__file__).parent / "data" / "regression"
RULES = [json.loads(line) for line in (DATA / "rules.jsonl").read_text(encoding="utf-8").splitlines()]
HYBRID = json.loads((DATA / "hybrid.json").read_text(encoding="utf-8"))["cases"]
CASES = {case.case_id: case for case in ALL_CASES}
V2 = load_agent_config(REPO_ROOT / "configs" / "agent_v2.toml")
CALL_KEYS = ("tool", "arguments", "output_chars", "available")
INVALID = {"category": "not a category"}  # what a submission that failed validation is replayed as


def as_banked(diagnosis, banked: dict) -> dict:
    actual = diagnosis.model_dump(mode="json")
    return actual if set(actual) == set(banked) else diagnosis.model_dump(mode="json", exclude_none=True)


def test_the_fixtures_cover_every_case_in_both_modes():
    assert len(RULES) == 180 and len(CASES) == 90
    assert {(r["case_id"], r["mode"]) for r in RULES} == {(c, m) for c in CASES for m in ("full", "log-only")}
    assert len(HYBRID) == 6 and all(CASES[h["case_id"]].case_id >= "inj-061" for h in HYBRID)


@pytest.mark.parametrize("banked", RULES, ids=[f"{r['case_id']}-{r['mode']}" for r in RULES])
def test_rules_v1_reproduce_the_banked_outputs(banked):
    case = CASES[banked["case_id"]]
    toolkit = make_toolkit(ReplaySource(case, LAB), case.eval_commit, Mode(banked["mode"]))
    diagnosis = RulesPredictor().predict(CaseView(run_id=case.eval_run_id), toolkit)
    assert as_banked(diagnosis, banked["diagnosis"]) == banked["diagnosis"]
    calls = [{k: v for k, v in call.model_dump(mode="json").items() if k in CALL_KEYS} for call in toolkit.calls]
    assert calls == banked["calls"]


def recorded_answers(banked: dict) -> list[FakeTurn]:
    """Agent v2's Gemini answers, one per turn, as its banked record holds them; then the repair's, if any."""
    calls = defaultdict(list)
    for call in banked["tool_calls"]:
        calls[call["turn"]].append((call["name"], call["arguments"]))
    last = banked["turns"][-1]["turn"]
    answers = []
    for turn in banked["turns"]:
        requests = list(calls[turn["turn"]])
        if turn["submitted"]:  # the submission that a repair followed had failed validation
            requests.append((SUBMIT, INVALID if banked["repaired"] and turn["turn"] == last else banked["diagnosis"]))
        answers.append(FakeTurn.calling(*requests))
    if banked["repaired"]:
        answers.append(FakeTurn.calling((SUBMIT, banked["diagnosis"])))
    return answers


@pytest.mark.parametrize("banked", HYBRID, ids=[h["case_id"] for h in HYBRID])
def test_hybrid_v1_reproduces_the_banked_diagnoses_on_recorded_gemini_answers(banked):
    case = CASES[banked["case_id"]]
    client = FakeClient(script=recorded_answers(banked), backend="gemini", requested_model=banked["model"])
    caller = ModelCaller(client, temperature=V2.config.generation.temperature,
                         max_output_tokens=V2.config.generation.max_output_tokens, retry=V2.config.retry,
                         context_tokens=V2.config.context.context_tokens, sleep=lambda _: None, secrets=[],
                         no_retry=no_retry_rule(V2))
    toolkit = make_toolkit(ReplaySource(case, LAB), case.eval_commit, Mode.LOG_ONLY)
    outcome = HybridPredictor(ToolAgentV2(caller, V2)).run(CaseView(run_id=case.eval_run_id), toolkit)
    assert (outcome.decided_by, outcome.rule, outcome.status) == (banked["decided_by"], banked["rule"], banked["status"])
    assert as_banked(outcome.diagnosis, banked["diagnosis"]) == banked["diagnosis"]
    agent = outcome.agent
    assert [(t.turn, t.submitted, t.forced) for t in agent.turns] == \
        [(t["turn"], t["submitted"], t["forced"]) for t in banked["turns"]]
    assert [(c.name, c.arguments, c.output_chars) for c in agent.tool_calls] == \
        [(c["name"], c["arguments"], c["output_chars"]) for c in banked["tool_calls"]]
    assert [c.purpose for c in agent.calls] == banked["llm_purposes"] and agent.repaired == banked["repaired"]
    assert client.script == []  # every recorded answer was used, and no other
