"""Tracing (phase C, C4): OpenTelemetry spans for each triage, written to a local JSONL file, or also to Jaeger.

One trace per triage. Its root span is ``triage`` (``service.triage.Triager.run`` and the MCP replay's
``diagnose_run``), or ``webhook.triage`` when the service also posts, around the triage and the comment. Under it:
- ``rules``: rules v1, with the rule that fired and the category;
- ``agent_v2``: only on the rules' fallback, with its status and turns;
- ``model.call``: each logical model call (its retries included), with the model, tokens in and out, the latency of
  the attempt that answered, the total time, attempts, retries and each attempt's error;
- ``github.request``: each HTTP request to GitHub (``GitHubClient``'s transport), retries and redirects included,
  with the method, the host, the API path and the status. Request headers are never recorded. Neither is any URL
  that is not on the API host (the job-log redirect's signed blob URL is a credential), nor any query string.

Nothing frozen is changed. The spans come from wrappers (``traced_hybrid`` and ``TracedTransport``) around the frozen
predictors, the agent and its ``ModelCaller``. They pass every call and result through unchanged.

``setup(service_name)`` turns tracing on, from the environment:
- ``TRACING=0`` turns it off;
- ``TRACE_FILE`` is the JSONL file, one finished span per line. The default is ``traces/<service name>.jsonl``,
  which is gitignored;
- ``OTEL_EXPORTER_OTLP_ENDPOINT`` set (for example ``http://jaeger:4318``) also sends every span over OTLP/HTTP.
Without ``setup``, the OpenTelemetry API's default tracer records nothing, so tests and the phase B runners pay
nothing. Span attributes and the JSONL lines are scrubbed of every secret in the environment.

Needs ``opentelemetry-sdk`` (the ``otel`` extra) for ``setup``; the spans themselves need only the API, and without
it every helper here is a no-op.
"""

from __future__ import annotations

import atexit
import json
import os
import threading
import urllib.parse
from collections.abc import Iterator, Mapping
from contextlib import contextmanager, nullcontext
from pathlib import Path
from typing import Any

from ci_triage.labpaths import REPO_ROOT

try:
    from opentelemetry import trace as _trace
    from opentelemetry.trace import SpanKind, Status, StatusCode
except ImportError:  # pragma: no cover - the service and the MCP server always have the API (fastapi, mcp)
    _trace = None

TRACER = "ci_triage"
TRACES_DIR = REPO_ROOT / "traces"  # gitignored
API_HOST = "api.github.com"
MAX_ATTRIBUTE_CHARS = 500


def _secrets() -> list[str]:
    from ci_triage.service.settings import secret_values

    return secret_values()


def _clean(value: Any, secrets: list[str]) -> Any:
    if isinstance(value, str):
        for secret in secrets:
            value = value.replace(secret, "<redacted>")
        return value[:MAX_ATTRIBUTE_CHARS]
    if isinstance(value, list | tuple):
        return [_clean(item, secrets) for item in value]
    return value


def attributes(values: Mapping[str, Any]) -> dict[str, Any]:
    """``values`` as span attributes: None dropped, strings scrubbed of secrets and clipped."""
    secrets = _secrets()
    return {key: _clean(value, secrets) for key, value in values.items() if value is not None}


@contextmanager
def span(name: str, kind: str = "internal", **values: Any) -> Iterator[Any]:
    """A span named ``name`` around the block (a child of the current one), or nothing without the API."""
    if _trace is None:
        with nullcontext(None) as nothing:
            yield nothing
        return
    span_kind = SpanKind.CLIENT if kind == "client" else SpanKind.INTERNAL
    with _trace.get_tracer(TRACER).start_as_current_span(name, kind=span_kind, attributes=attributes(values)) as s:
        yield s


def set_attributes(s: Any, **values: Any) -> None:
    if s is not None:
        s.set_attributes(attributes(values))


def set_error(s: Any, description: str) -> None:
    if s is not None:
        s.set_status(Status(StatusCode.ERROR, attributes({"d": description}).get("d")))


# -- GitHub requests ---------------------------------------------------------------------------------------------


def request_attributes(url: str, method: str) -> dict[str, Any]:
    """What a ``github.request`` span may record of a URL: the host, and the path only on the API host."""
    parts = urllib.parse.urlsplit(url)
    host = parts.netloc.lower()
    return {"http.request.method": method, "server.address": host,
            "url.path": parts.path if host == API_HOST else None}


class TracedTransport:
    """A ``live.http.Transport`` that records each request as a ``github.request`` span."""

    def __init__(self, inner: Any) -> None:
        self.inner = inner

    def __getattr__(self, name: str) -> Any:
        return getattr(self.inner, name)

    def send(self, url: str, headers: Mapping[str, str], timeout: float, *args: Any, **kwargs: Any) -> Any:
        """The inner ``send`` with exactly these arguments, in a span."""
        method = kwargs.get("method", args[0] if args else "GET")
        with span("github.request", "client", **request_attributes(url, method)) as s:
            try:
                response = self.inner.send(url, headers, timeout, *args, **kwargs)
            except Exception as error:
                set_error(s, type(error).__name__)
                raise
            set_attributes(s, **{"http.response.status_code": response.status})
            if response.status >= 400:
                set_error(s, f"HTTP {response.status}")
            return response


def traced_transport(transport: Any) -> Any:
    return transport if isinstance(transport, TracedTransport) else TracedTransport(transport)


# -- the rules, the agent and its model calls ------------------------------------------------------------------------


def _model_values(record: Any) -> dict[str, Any]:
    return {"gen_ai.system": record.backend, "gen_ai.request.model": record.requested_model,
            "gen_ai.response.model": record.model_version, "gen_ai.usage.input_tokens": record.tokens_in,
            "gen_ai.usage.output_tokens": record.tokens_out, "ci_triage.purpose": record.purpose,
            "ci_triage.latency_s": record.latency_s, "ci_triage.total_s": round(record.total_s, 3),
            "ci_triage.attempts": record.attempts, "ci_triage.retries": record.retries,
            "ci_triage.attempt_errors": list(record.attempt_errors) or None,
            "ci_triage.finish_reason": record.finish_reason}


class TracedCaller:
    """A ``ModelCaller`` whose ``call`` and ``chat`` are each one ``model.call`` span."""

    def __init__(self, inner: Any) -> None:
        self.inner = inner

    def __getattr__(self, name: str) -> Any:
        return getattr(self.inner, name)

    def _traced(self, purpose: str, method: Any, *args: Any, **kwargs: Any) -> Any:
        with span("model.call", "client", **{"ci_triage.purpose": purpose,
                                             "gen_ai.request.model": self.inner.client.requested_model}) as s:
            try:
                response, record = method(purpose, *args, **kwargs)
            except Exception as error:
                record = getattr(error, "record", None)
                if record is not None:
                    set_attributes(s, **_model_values(record))
                set_error(s, f"{type(error).__name__}: {error}")
                raise
            set_attributes(s, **_model_values(record))
            return response, record

    def call(self, purpose: str, *args: Any, **kwargs: Any) -> Any:
        return self._traced(purpose, self.inner.call, *args, **kwargs)

    def chat(self, purpose: str, *args: Any, **kwargs: Any) -> Any:
        return self._traced(purpose, self.inner.chat, *args, **kwargs)


class TracedRules:
    def __init__(self, inner: Any) -> None:
        self.inner = inner

    def __getattr__(self, name: str) -> Any:
        return getattr(self.inner, name)

    def predict(self, case_view: Any, toolkit: Any) -> Any:
        from ci_triage.predictors.hybrid import fired_rule, rules_decide

        with span("rules", **{"ci_triage.run_id": case_view.run_id}) as s:
            diagnosis = self.inner.predict(case_view, toolkit)
            set_attributes(s, **{"ci_triage.rule": fired_rule(diagnosis), "ci_triage.decides": rules_decide(diagnosis),
                                 "ci_triage.category": getattr(getattr(diagnosis, "category", None), "value", None)})
            return diagnosis


class TracedAgent:
    def __init__(self, inner: Any) -> None:
        self.inner = inner

    def __getattr__(self, name: str) -> Any:
        return getattr(self.inner, name)

    def run(self, case_view: Any, toolkit: Any) -> Any:
        with span("agent_v2", **{"gen_ai.request.model": self.inner.caller.client.requested_model}) as s:
            outcome = self.inner.run(case_view, toolkit)
            set_attributes(s, **{"ci_triage.status": outcome.status, "ci_triage.turns": len(outcome.turns),
                                 "ci_triage.model_calls": len(outcome.calls)})
            if outcome.status != "ok":
                set_error(s, outcome.error or outcome.status)
            return outcome


def traced_hybrid(hybrid: Any) -> Any:
    """``hybrid`` (a ``HybridPredictor``) with spans for the rules, the agent and each model call; same results."""
    if _trace is None or isinstance(hybrid.rules, TracedRules):
        return hybrid
    from ci_triage.agent.loop_v2 import ToolAgentV2
    from ci_triage.predictors.hybrid import HybridPredictor

    agent = hybrid.agent
    if isinstance(agent, ToolAgentV2):  # a stand-in agent (tests) is traced as a whole, its caller as it is
        agent = ToolAgentV2(TracedCaller(agent.caller), agent.loaded, name=agent.name)
    traced = HybridPredictor(TracedAgent(agent), rules=TracedRules(hybrid.rules))
    traced.name = hybrid.name
    return traced


# -- export ------------------------------------------------------------------------------------------------------------


def _ns_iso(ns: int | None) -> str | None:
    if ns is None:
        return None
    from datetime import UTC, datetime

    return datetime.fromtimestamp(ns / 1e9, UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def span_line(s: Any) -> dict[str, Any]:
    """One finished span as a JSON object: ids in hex, times in UTC, its attributes and status."""
    context, parent = s.get_span_context(), s.parent
    return {
        "trace_id": f"{context.trace_id:032x}", "span_id": f"{context.span_id:016x}",
        "parent_span_id": f"{parent.span_id:016x}" if parent is not None else None,
        "name": s.name, "kind": s.kind.name.lower(), "start": _ns_iso(s.start_time), "end": _ns_iso(s.end_time),
        "duration_ms": round((s.end_time - s.start_time) / 1e6, 3) if s.end_time and s.start_time else None,
        "status": s.status.status_code.name.lower(), "status_description": s.status.description,
        "attributes": dict(s.attributes or {}),
        "service": (s.resource.attributes or {}).get("service.name") if s.resource is not None else None,
    }


class JsonlExporter:
    """An OpenTelemetry ``SpanExporter`` that appends one JSON line per finished span to ``path``."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self._lock = threading.Lock()

    def export(self, spans: Any) -> Any:
        from opentelemetry.sdk.trace.export import SpanExportResult

        secrets = _secrets()
        lines = []
        for s in spans:
            text = json.dumps(span_line(s), ensure_ascii=False, default=str)
            for secret in secrets:
                text = text.replace(secret, "<redacted>")
            lines.append(text + "\n")
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as out:
                out.writelines(lines)
        return SpanExportResult.SUCCESS

    def shutdown(self) -> None:
        pass

    def force_flush(self, timeout_millis: int = 30000) -> bool:
        return True


def setup(service_name: str, env: Mapping[str, str] | None = None) -> Path | None:
    """Turn tracing on for this process (see the module docstring); the JSONL file, or None when it is off."""
    env = os.environ if env is None else env
    if _trace is None or (env.get("TRACING") or "1").strip().lower() in ("0", "false", "no", "off"):
        return None
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor, SimpleSpanProcessor

    path = Path(env.get("TRACE_FILE") or TRACES_DIR / f"{service_name}.jsonl")
    provider = TracerProvider(resource=Resource.create({"service.name": service_name}))
    provider.add_span_processor(SimpleSpanProcessor(JsonlExporter(path)))
    if env.get("OTEL_EXPORTER_OTLP_ENDPOINT"):
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
    _trace.set_tracer_provider(provider)
    atexit.register(provider.shutdown)
    return path
