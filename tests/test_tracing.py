"""Tracing (C4), offline: one trace per triage, spans for the rules, each model call and each GitHub request, nothing
secret in any span, the JSONL export, and wrappers that change no result. Recorded inj-086 responses, a scripted
model, no network."""

from __future__ import annotations

import json
import subprocess
import sys
import threading

import pytest
from conftest import ALL_CASES
from live_cassette import CASE_ID, DATA, CassetteTransport, forbid_network
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor, SpanExportResult

from ci_triage import tracing
from ci_triage.agent.config import load_agent_config
from ci_triage.agent.loop_v2 import SUBMIT, ToolAgentV2, no_retry_rule
from ci_triage.diagnosis import Diagnosis
from ci_triage.labpaths import REPO_ROOT
from ci_triage.live import LAB_REPO, GitHubClient
from ci_triage.llm.calling import ModelCaller
from ci_triage.llm.clients import APICallError, FakeClient, FakeTurn
from ci_triage.predictors.base import CaseView
from ci_triage.predictors.hybrid import HybridPredictor
from ci_triage.predictors.rules import RULE_NAMES
from ci_triage.replay import ReplaySource
from ci_triage.service.events import TriageRequest
from ci_triage.service.triage import Triager
from ci_triage.tools import Mode, make_toolkit

V2 = load_agent_config(REPO_ROOT / "configs" / "agent_v2.toml")
CASE = next(case for case in ALL_CASES if case.case_id == CASE_ID)
TOKEN = "read-token-for-tracing-tests"
ANSWER = {"category": "build", "confidence": 0.8, "failing_job": "Docker image builds", "failing_step": "Build image",
          "suspect_file": "Dockerfile", "evidence": [{"source": "log", "quote": "x"}], "root_cause": "Scripted.",
          "suggested_fix": None, "recommended_action": "fix_build"}


class Collector:
    """An exporter that keeps finished spans only while a test collects them."""

    def __init__(self) -> None:
        self.spans, self.on, self.lock = [], False, threading.Lock()

    def export(self, spans):
        if self.on:
            with self.lock:
                self.spans.extend(spans)
        return SpanExportResult.SUCCESS

    def shutdown(self):
        pass

    def force_flush(self, timeout_millis=30000):
        return True


COLLECTOR = Collector()
if not isinstance(trace.get_tracer_provider(), TracerProvider):  # set once per process; other tests export nothing
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(COLLECTOR))
    trace.set_tracer_provider(provider)


@pytest.fixture
def spans(monkeypatch):
    forbid_network(monkeypatch, allow_loopback=True)
    monkeypatch.setenv("GITHUB_TOKEN", TOKEN)  # so the scrubber knows it
    COLLECTOR.spans.clear()
    COLLECTOR.on = True
    yield COLLECTOR.spans
    COLLECTOR.on = False


def scripted_hybrid(script, rules=None) -> HybridPredictor:
    client = FakeClient(script=list(script), backend="gemini", requested_model="gemini-3.5-flash-lite")
    caller = ModelCaller(client, temperature=0.0, max_output_tokens=V2.config.generation.max_output_tokens,
                         retry=V2.config.retry, context_tokens=V2.config.context.context_tokens, sleep=lambda _: None,
                         secrets=[], no_retry=no_retry_rule(V2))
    return HybridPredictor(ToolAgentV2(caller, V2), **({"rules": rules} if rules else {}))


class Rule7:
    def predict(self, case_view, toolkit):
        toolkit.call("get_jobs", {"run_id": case_view.run_id})
        return Diagnosis.model_validate(ANSWER | {"category": "real_regression", "recommended_action": "fix_code",
                                                  "root_cause": f"Rule 7 ({RULE_NAMES['7']}): nothing matched."})


def triage(hybrid):
    cassette = CassetteTransport(DATA / f"{CASE_ID}.json")
    triager = Triager(hybrid, lambda: GitHubClient(TOKEN, transport=cassette), V2)
    return triager.run(TriageRequest(repo=LAB_REPO, run_id=CASE.eval_run_id, attempt=1, head_sha=CASE.eval_commit,
                                     delivery=None)), cassette


def by_name(spans, name):
    return [s for s in spans if s.name == name]


def test_one_trace_per_triage_with_the_rules_and_every_github_request(spans):
    record, cassette = triage(scripted_hybrid([]))  # rule 3 fires on inj-086
    [root] = by_name(spans, "triage")
    assert root.parent is None and {s.context.trace_id for s in spans} == {root.context.trace_id}
    assert root.attributes["ci_triage.decided_by"] == "rules" and root.attributes["ci_triage.rule"] == "3"
    assert root.attributes["ci_triage.github_requests"] == record.github_requests
    [rules] = by_name(spans, "rules")
    assert (rules.attributes["ci_triage.rule"], rules.attributes["ci_triage.decides"],
            rules.attributes["ci_triage.category"]) == ("3", True, "build")
    assert rules.parent.span_id == root.context.span_id
    requests = by_name(spans, "github.request")
    assert len(requests) == record.github_requests == len(cassette.sent)
    assert by_name(spans, "agent_v2") == [] and by_name(spans, "model.call") == []
    hosts = {s.attributes["server.address"] for s in requests}
    assert hosts == {"api.github.com", "blob.example.invalid"}
    for s in requests:
        assert s.attributes["http.request.method"] == "GET" and s.attributes["http.response.status_code"] in (200, 302)
        if s.attributes["server.address"] == "api.github.com":
            assert s.attributes["url.path"].startswith("/repos/")
        else:
            assert "url.path" not in s.attributes  # the signed blob URL is never recorded
    text = json.dumps([dict(s.attributes) for s in spans])
    assert TOKEN not in text and "Authorization" not in text and "?" not in "".join(
        s.attributes.get("url.path", "") for s in requests)


def test_each_model_call_is_a_span_with_model_tokens_latency_and_retries(spans):
    script = [APICallError(503, "UNAVAILABLE high demand"), FakeTurn.calling((SUBMIT, ANSWER))]
    record, _ = triage(scripted_hybrid(script, rules=Rule7()))
    assert record.decided_by == "agent_v2" and record.status == "ok"
    [agent] = by_name(spans, "agent_v2")
    [call] = by_name(spans, "model.call")
    assert call.parent.span_id == agent.context.span_id
    a = call.attributes
    assert (a["gen_ai.request.model"], a["gen_ai.response.model"], a["ci_triage.purpose"]) == \
        ("gemini-3.5-flash-lite", "fake-model-001", "turn")
    assert a["gen_ai.usage.input_tokens"] == record.tokens_in and a["gen_ai.usage.output_tokens"] == record.tokens_out
    assert (a["ci_triage.attempts"], a["ci_triage.retries"]) == (2, 1)
    assert list(a["ci_triage.attempt_errors"]) == ["503: UNAVAILABLE high demand"]
    assert a["ci_triage.latency_s"] == 0.0 and "ci_triage.total_s" in a
    assert agent.attributes["ci_triage.status"] == "ok" and agent.attributes["ci_triage.model_calls"] == 1


def test_a_failed_model_call_is_an_error_span(spans):
    script = [APICallError(400, "bad request")] * 2
    record, _ = triage(scripted_hybrid(script, rules=Rule7()))
    assert record.status == "error"
    calls = by_name(spans, "model.call")
    assert calls and calls[0].status.status_code.name == "ERROR" and calls[0].attributes["ci_triage.attempts"] == 1
    [root] = by_name(spans, "triage")
    assert root.status.status_code.name == "ERROR"


def test_the_wrappers_change_no_result():
    """Hybrid v1 traced and untraced on the same replay case give the same outcome and the same tool calls."""
    from conftest import LAB

    def run(wrap):
        hybrid = scripted_hybrid([FakeTurn.calling((SUBMIT, ANSWER))], rules=Rule7())
        toolkit = make_toolkit(ReplaySource(CASE, LAB), CASE.eval_commit, Mode.LOG_ONLY)
        outcome = (tracing.traced_hybrid(hybrid) if wrap else hybrid).run(CaseView(run_id=CASE.eval_run_id), toolkit)
        return outcome.model_dump(exclude={"agent": {"calls": {"__all__": {"total_s", "latency_s"}}}}), \
            [c.model_dump() for c in toolkit.calls]

    assert run(True) == run(False)


def test_secrets_are_scrubbed_from_attributes(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "gemini-key-for-tracing-tests")
    values = tracing.attributes({"a": "x gemini-key-for-tracing-tests y", "b": None, "c": ["gemini-key-for-tracing-tests"]})
    assert values == {"a": "x <redacted> y", "c": ["<redacted>"]}


def test_the_jsonl_exporter_writes_one_scrubbed_line_per_span(tmp_path, monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", TOKEN)
    provider = TracerProvider()  # a local provider: the global one is set once per process
    exporter = tracing.JsonlExporter(tmp_path / "t.jsonl")
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    tracer = provider.get_tracer("test")
    with tracer.start_as_current_span("triage") as root:
        with tracer.start_as_current_span("rules", attributes={"note": f"echo {TOKEN}"}):
            pass
    lines = [json.loads(line) for line in (tmp_path / "t.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [line["name"] for line in lines] == ["rules", "triage"]
    rules, top = lines
    assert rules["parent_span_id"] == top["span_id"] and top["parent_span_id"] is None
    assert rules["trace_id"] == top["trace_id"] == f"{root.get_span_context().trace_id:032x}"
    assert rules["attributes"]["note"] == "echo <redacted>" and TOKEN not in (tmp_path / "t.jsonl").read_text()
    assert top["duration_ms"] >= 0 and top["start"].endswith("Z") and top["status"] == "unset"


def test_setup_is_off_with_tracing_0_and_writes_the_file_otherwise(tmp_path):
    assert tracing.setup("x", env={"TRACING": "0"}) is None
    out = tmp_path / "spans.jsonl"
    code = ("from ci_triage import tracing\n"
            f"print(tracing.setup('ci-triage-test', env={{'TRACE_FILE': {str(out)!r}}}))\n"
            "with tracing.span('triage', **{'ci_triage.run_id': 1}):\n"
            "    with tracing.span('rules'): pass\n")
    run = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120, cwd=REPO_ROOT)
    assert run.returncode == 0, run.stderr
    lines = [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()]
    assert [line["name"] for line in lines] == ["rules", "triage"]
    assert {line["service"] for line in lines} == {"ci-triage-test"}

