"""One local record per triage, ``live-records/<owner>__<name>/run-<id>-attempt-<n>.json`` (gitignored).

A record holds what was decided and how: the diagnosis, which path decided (rules, or agent v2 on Gemini), every
model call (model version, tokens, latency, retries), every tool call (name, arguments, output size), GitHub
requests, time, the comment and what was done with it, and any error. Before it is written, every secret in the
environment is replaced by ``<redacted>``, and the write is checked: a record that still holds one is not written.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from ci_triage.service.settings import secret_values

Status = Literal["ok", "no_diagnosis", "cap_reached", "github_error", "error"]
HANDLED = ("ok", "no_diagnosis")  # a redelivery of these is skipped; the others are retried on redelivery
REDACTED = "<redacted>"


class Quote(BaseModel):
    source: str
    quote: str


class PostResult(BaseModel):
    # printed: dry run. posted / skipped (a comment with the marker exists). not_posted: GitHub refused for lack of
    # permission (reason "permission"); the record is kept. failed: anything else. none: no diagnosis.
    action: Literal["printed", "posted", "skipped", "not_posted", "failed", "none"]
    target: str | None = None  # "pull request #12" or "commit <sha>"
    url: str | None = None
    reason: str | None = None
    attempts: list[str] = Field(default_factory=list)  # each target tried, and what GitHub answered


class TriageRecord(BaseModel):
    repo: str
    run_id: int
    attempt: int
    head_sha: str
    delivery: str | None = None
    mode: str = "log-only"
    received_at: str
    started_at: str | None = None
    finished_at: str | None = None
    wall_time_s: float = 0.0
    status: Status = "error"
    decided_by: Literal["rules", "agent_v2"] | None = None
    rule: str | None = None
    diagnosis: dict[str, Any] | None = None
    rules_diagnosis: dict[str, Any] | None = None
    agent_status: str | None = None
    agent_error: str | None = None
    grounded_quotes: list[Quote] = Field(default_factory=list)
    quotes_left_out: int = 0
    model: str | None = None
    model_calls: list[dict[str, Any]] = Field(default_factory=list)
    model_attempts: int = 0
    tokens_in: int = 0
    tokens_out: int = 0
    tool_calls: list[dict[str, Any]] = Field(default_factory=list)
    github_requests: int = 0
    comment: str | None = None
    post: PostResult = Field(default_factory=lambda: PostResult(action="none"))
    errors: list[str] = Field(default_factory=list)
    config: dict[str, str] = Field(default_factory=dict)  # sha256 of the frozen agent config and prompt used


def record_path(records_dir: Path, repo: str, run_id: int, attempt: int) -> Path:
    owner, _, name = repo.partition("/")
    return Path(records_dir) / f"{owner}__{name}" / f"run-{run_id}-attempt-{attempt}.json"


def read_record(records_dir: Path, repo: str, run_id: int, attempt: int) -> TriageRecord | None:
    path = record_path(records_dir, repo, run_id, attempt)
    try:
        return TriageRecord.model_validate_json(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return None


def scrub(text: str, secrets: list[str]) -> str:
    for secret in secrets:
        text = text.replace(secret, REDACTED)
    return text


def write_record(records_dir: Path, record: TriageRecord, secrets: list[str] | None = None) -> Path:
    secrets = secret_values() if secrets is None else secrets
    text = scrub(json.dumps(record.model_dump(mode="json"), indent=1, ensure_ascii=False), secrets)
    if any(secret in text for secret in secrets):  # cannot happen after scrub; checked anyway
        raise RuntimeError("a secret survived scrubbing; the record was not written")
    path = record_path(records_dir, record.repo, record.run_id, record.attempt)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(text + "\n", encoding="utf-8")
    os.replace(tmp, path)
    return path
