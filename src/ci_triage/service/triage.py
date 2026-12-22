"""One triage: the live source (C1) for the run, a log-only toolkit, and hybrid v1 unchanged.

Rules v1 run first; only when they fall back (rule 7) does agent v2 run, on Gemini, with the frozen
``configs/agent_v2.toml`` settings. The pacing (10 per minute) and the daily cap (450 attempts per Pacific day, in
the phase A/B runners' ledger file) are those of ``evaluation.agent_run.make_agent_caller``, rebuilt here because
live code must not import the evaluation package; a test checks that the two agree.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from ci_triage.agent.config import LoadedAgentConfig, load_agent_config
from ci_triage.labpaths import REPO_ROOT
from ci_triage.live.http import GitHubClient, GitHubError
from ci_triage.live.source import LiveSource
from ci_triage.llm.calling import CallLedger, DailyCapReached, ModelCaller, Pacer
from ci_triage.predictors.base import CaseView
from ci_triage.predictors.hybrid import HybridOutcome, HybridPredictor
from ci_triage.service.comment import grounded
from ci_triage.service.events import TriageRequest
from ci_triage.service.records import TriageRecord
from ci_triage.tools import Mode, make_toolkit
from ci_triage.tracing import set_attributes, set_error, span, traced_hybrid

AGENT_CONFIG = REPO_ROOT / "configs" / "agent_v2.toml"
LIVE_MODE = Mode.LOG_ONLY  # C2 decision 3


def now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def gemini_caller(loaded: LoadedAgentConfig, ledger_file: Path, client=None) -> ModelCaller:  # noqa: ANN001
    """Agent v2's Gemini caller with the frozen settings, pacing and daily cap."""
    from ci_triage.agent.loop_v2 import no_retry_rule
    from ci_triage.llm.clients import GeminiClient

    c, g = loaded.config, loaded.config.gemini
    client = client or GeminiClient(g.model, thinking_level=g.thinking_level, seed=g.seed, timeout_s=g.timeout_s)
    return ModelCaller(client, temperature=c.generation.temperature, max_output_tokens=c.generation.max_output_tokens,
                       retry=c.retry, context_tokens=c.context.context_tokens, pacer=Pacer(g.max_requests_per_minute),
                       ledger=CallLedger(ledger_file, client.requested_model, g.daily_call_cap),
                       no_retry=no_retry_rule(loaded))


def gemini_hybrid(ledger_file: Path, loaded: LoadedAgentConfig | None = None) -> HybridPredictor:
    from ci_triage.agent.loop_v2 import ToolAgentV2

    loaded = loaded or load_agent_config(AGENT_CONFIG)
    return HybridPredictor(ToolAgentV2(gemini_caller(loaded, ledger_file), loaded))


class Triager:
    def __init__(self, hybrid: HybridPredictor, read_client: Callable[[], GitHubClient],
                 loaded: LoadedAgentConfig | None = None) -> None:
        self.hybrid = hybrid
        self.read_client = read_client  # a fresh client per triage, so its request count is the triage's
        self.loaded = loaded or hybrid.agent.loaded

    def run(self, request: TriageRequest, received_at: str | None = None) -> TriageRecord:
        """One triage, as one trace (``tracing``): its root span, or a child of the service's."""
        with span("triage", **{"ci_triage.repo": request.repo, "ci_triage.run_id": request.run_id,
                               "ci_triage.attempt": request.attempt, "ci_triage.mode": LIVE_MODE.value}) as s:
            record = self._run(request, received_at)
            trace_record(s, record)
            return record

    def _run(self, request: TriageRequest, received_at: str | None = None) -> TriageRecord:
        record = TriageRecord(repo=request.repo, run_id=request.run_id, attempt=request.attempt,
                              head_sha=request.head_sha, delivery=request.delivery, mode=LIVE_MODE.value,
                              received_at=received_at or now(), started_at=now(),
                              model=self.hybrid.agent.caller.client.requested_model,
                              config={"agent_config_sha256": self.loaded.sha256,
                                      "agent_prompt_sha256": self.loaded.prompt.sha256})
        start = time.perf_counter()
        client = self.read_client()
        toolkit = None
        try:
            source = LiveSource(request.repo, request.run_id, client)
            if source.target.head_sha != request.head_sha:
                record.errors.append(f"the run's head sha is now {source.target.head_sha}, not the event's")
            toolkit = make_toolkit(source, source.target.head_sha, LIVE_MODE)
            outcome = traced_hybrid(self.hybrid).run(CaseView(run_id=request.run_id), toolkit)
            self._fill(record, outcome, toolkit)
        except DailyCapReached as error:
            record.status = "cap_reached"
            record.errors.append(str(error))
        except GitHubError as error:
            record.status = "github_error"
            record.errors.append(str(error))
        except Exception as error:  # noqa: BLE001 - the service keeps running; the record says what broke
            record.status = "error"
            record.errors.append(f"{type(error).__name__}: {error}"[:1000])
        if toolkit is not None:
            record.tool_calls = [call.model_dump(mode="json") for call in toolkit.calls]
        record.github_requests = client.requests
        record.wall_time_s = round(time.perf_counter() - start, 3)
        record.finished_at = now()
        return record

    @staticmethod
    def _fill(record: TriageRecord, outcome: HybridOutcome, toolkit) -> None:  # noqa: ANN001
        record.decided_by, record.rule = outcome.decided_by, outcome.rule
        record.rules_diagnosis = outcome.rules_diagnosis.model_dump(mode="json")
        if outcome.agent is not None:
            record.agent_status, record.agent_error = outcome.agent.status, outcome.agent.error
            record.model_calls = [call.model_dump(mode="json") for call in outcome.agent.calls]
            record.model_attempts = sum(call.attempts for call in outcome.agent.calls)
            record.tokens_in = sum(call.tokens_in or 0 for call in outcome.agent.calls)
            record.tokens_out = sum(call.tokens_out or 0 for call in outcome.agent.calls)
        if outcome.diagnosis is None:  # api_error is infrastructure (retried on redelivery); invalid_output is not
            record.status = "error" if outcome.status == "api_error" else "no_diagnosis"
            record.errors.append(outcome.error or f"agent v2 gave no diagnosis ({outcome.status})")
            return
        record.status = "ok"
        record.diagnosis = outcome.diagnosis.model_dump(mode="json")
        record.grounded_quotes, record.quotes_left_out = grounded(outcome.diagnosis, toolkit.calls)


def trace_record(s, record: TriageRecord) -> None:  # noqa: ANN001
    """The triage's outcome on its root span."""
    set_attributes(s, **{"ci_triage.status": record.status, "ci_triage.decided_by": record.decided_by,
                         "ci_triage.rule": record.rule, "ci_triage.category": (record.diagnosis or {}).get("category"),
                         "ci_triage.model_calls": len(record.model_calls), "gen_ai.usage.input_tokens": record.tokens_in,
                         "gen_ai.usage.output_tokens": record.tokens_out, "ci_triage.tool_calls": len(record.tool_calls),
                         "ci_triage.github_requests": record.github_requests, "ci_triage.wall_time_s": record.wall_time_s})
    if record.status not in ("ok", "no_diagnosis"):
        set_error(s, record.status)
