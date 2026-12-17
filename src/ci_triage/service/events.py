"""Which webhook deliveries the service acts on: a ``workflow_run`` that completed with conclusion ``failure``, in a
watched repository (``configs/live/repos.toml``). Everything else is acknowledged and ignored."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ci_triage.live.policy import is_watched


@dataclass(frozen=True)
class TriageRequest:
    repo: str  # owner/name, as the payload spells it
    run_id: int
    attempt: int
    head_sha: str
    delivery: str | None  # X-GitHub-Delivery, for the record

    @property
    def key(self) -> tuple[str, int, int]:
        """What dedupe compares: GitHub may deliver the same event more than once."""
        return self.repo.lower(), self.run_id, self.attempt


def select(event: str | None, payload: Any, delivery: str | None = None,
           policies: dict | None = None) -> TriageRequest | str:
    """The triage request for this delivery, or the reason it is ignored."""
    if event != "workflow_run":
        return f"event {event!r} is not workflow_run"
    if not isinstance(payload, dict):
        return "payload is not a JSON object"
    if payload.get("action") != "completed":
        return f"action {payload.get('action')!r} is not completed"
    run = payload.get("workflow_run")
    repo = (payload.get("repository") or {}).get("full_name")
    if not isinstance(run, dict) or not isinstance(repo, str):
        return "payload has no workflow_run or repository"
    if run.get("conclusion") != "failure":
        return f"conclusion {run.get('conclusion')!r} is not failure"
    if not is_watched(repo, policies):
        return f"repository {repo} is not watched"
    try:
        return TriageRequest(repo=repo, run_id=int(run["id"]), attempt=int(run.get("run_attempt") or 1),
                             head_sha=str(run["head_sha"]), delivery=delivery)
    except (KeyError, TypeError, ValueError):
        return "workflow_run has no usable id, run_attempt or head_sha"
