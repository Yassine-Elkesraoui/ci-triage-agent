"""The FastAPI app: ``POST /webhook`` and ``GET /health``.

``POST /webhook``:
- **Signature.** ``X-Hub-Signature-256`` is checked against the raw body with ``GITHUB_WEBHOOK_SECRET`` (HMAC
  SHA-256, constant-time). A missing or wrong signature gets 401 before anything else is read.
- **Events.** ``ping`` gets 200. A ``workflow_run`` that completed with conclusion ``failure`` in a watched
  repository is queued (202). Anything else gets 200 with the reason it was ignored. The body must be JSON (the
  webhook's content type ``application/json``).
- **Speed.** The handler only verifies, parses, filters and queues, so it answers at once. The triage runs on
  the background worker, one at a time.
- **Dedupe.** A delivery for a run and attempt that is queued, running or already handled gets 200 "duplicate".

Per triage, ``Service.handle``: the triage (``triage.Triager``), then, if there is a diagnosis, the comment
(``comment.render``), delivered or printed (``poster.Poster``), then the record (``records.write_record``).
"""

from __future__ import annotations

import json
import logging
from contextlib import asynccontextmanager
from datetime import UTC, datetime

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from ci_triage.service import comment, signature
from ci_triage.service.events import TriageRequest, select
from ci_triage.service.poster import Poster
from ci_triage.service.records import HANDLED, PostResult, read_record, write_record
from ci_triage.service.settings import Settings
from ci_triage.service.triage import Triager
from ci_triage.tracing import set_attributes, span
from ci_triage.service.worker import TriageWorker

log = logging.getLogger("ci_triage.service")


class Service:
    def __init__(self, settings: Settings, triager: Triager, poster: Poster, policies: dict | None = None) -> None:
        self.settings, self.triager, self.poster, self.policies = settings, triager, poster, policies
        self.received: dict[tuple[str, int, int], str] = {}
        self.worker = TriageWorker(self.handle, self.handled)

    def handled(self, request: TriageRequest) -> bool:
        record = read_record(self.settings.records_dir, request.repo, request.run_id, request.attempt)
        return record is not None and record.status in HANDLED

    def handle(self, request: TriageRequest) -> None:
        """One trace: the triage, the comment's delivery and the record."""
        with span("webhook.triage", **{"ci_triage.repo": request.repo, "ci_triage.run_id": request.run_id,
                                       "ci_triage.attempt": request.attempt}) as s:
            self._handle(request)
            set_attributes(s, **{"ci_triage.dry_run": self.settings.dry_run})

    def _handle(self, request: TriageRequest) -> None:
        record = self.triager.run(request, self.received.pop(request.key, None))
        if record.diagnosis is not None:
            record.comment = comment.render(record, self.settings.show_fix)
            try:
                record.post = self.poster.deliver(record.repo, record.run_id, record.comment)
            except Exception as error:  # noqa: BLE001
                record.post = PostResult(action="failed", reason=f"{type(error).__name__}: {error}"[:500])
        else:
            record.post = PostResult(action="none", reason=f"no diagnosis ({record.status})")
        path = write_record(self.settings.records_dir, record)
        log.info("run %s attempt %s: %s, decided by %s, post %s, record %s", record.run_id, record.attempt,
                 record.status, record.decided_by, record.post.action, path)


def create_app(service: Service) -> FastAPI:
    @asynccontextmanager
    async def lifespan(_: FastAPI):
        service.worker.start()
        yield
        service.worker.stop()

    app = FastAPI(title="ci-triage-agent webhook", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.service = service

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/webhook")
    async def webhook(request: Request) -> JSONResponse:
        body = await request.body()
        if not signature.verify(service.settings.webhook_secret, body, request.headers.get("x-hub-signature-256")):
            return JSONResponse({"status": "unauthorized", "reason": "missing or invalid signature"}, 401)
        event = request.headers.get("x-github-event")
        if event == "ping":
            return JSONResponse({"status": "pong"}, 200)
        try:
            payload = json.loads(body)
        except ValueError:
            return JSONResponse({"status": "bad_request", "reason": "the body is not JSON (content type must be "
                                 "application/json)"}, 400)
        selected = select(event, payload, request.headers.get("x-github-delivery"), service.policies)
        if isinstance(selected, str):
            return JSONResponse({"status": "ignored", "reason": selected}, 200)
        service.received.setdefault(selected.key, datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"))
        submitted = service.worker.submit(selected)
        if submitted == "full":
            return JSONResponse({"status": "busy", "reason": "the triage queue is full"}, 503)
        status = 202 if submitted == "queued" else 200
        return JSONResponse({"status": submitted, "run_id": selected.run_id, "attempt": selected.attempt}, status)

    return app
