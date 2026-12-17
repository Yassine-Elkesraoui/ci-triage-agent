"""The service's settings, from the environment only. No secret is ever printed: ``describe`` gives True/False."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from ci_triage.labpaths import REPO_ROOT, RESULTS_DIR

RECORDS_DIR = REPO_ROOT / "live-records"  # gitignored
LEDGER_FILE = RESULTS_DIR / "llm_call_ledger.json"  # the phase A/B runners' ledger: one daily cap for all of them
SECRET_ENVS = ("GITHUB_WEBHOOK_SECRET", "GITHUB_TOKEN", "GITHUB_WRITE_TOKEN", "GEMINI_API_KEY")


def _flag(value: str | None, default: bool) -> bool:
    if value is None or not value.strip():
        return default
    return value.strip().lower() not in ("0", "false", "no", "off")


@dataclass(frozen=True)
class Settings:
    webhook_secret: bytes = field(repr=False)
    read_token: str | None = field(repr=False)
    write_token: str | None = field(repr=False)
    dry_run: bool = True
    show_fix: bool = False  # SHOW_FIX: put the suggested fix in comments (phase B: exact in 1 of 21 scorable cases)
    records_dir: Path = RECORDS_DIR
    ledger_file: Path = LEDGER_FILE

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None) -> Settings:
        env = dict(os.environ if env is None else env)
        secret = env.get("GITHUB_WEBHOOK_SECRET", "")
        if not secret:
            raise SystemExit("GITHUB_WEBHOOK_SECRET is not set: the service refuses to start without it")
        settings = cls(webhook_secret=secret.encode("utf-8"), read_token=env.get("GITHUB_TOKEN") or None,
                       write_token=env.get("GITHUB_WRITE_TOKEN") or None, dry_run=_flag(env.get("DRY_RUN"), True),
                       show_fix=_flag(env.get("SHOW_FIX"), False),
                       records_dir=Path(env.get("LIVE_RECORDS_DIR") or RECORDS_DIR))
        if not settings.dry_run and settings.write_token is None:
            raise SystemExit("DRY_RUN is off but GITHUB_WRITE_TOKEN is not set")
        return settings

    def describe(self) -> str:
        return (f"dry_run={self.dry_run}, show_fix={self.show_fix}, GITHUB_WEBHOOK_SECRET set: True, GITHUB_TOKEN set: {self.read_token is not None}, "
                f"GITHUB_WRITE_TOKEN set: {self.write_token is not None}, records: {self.records_dir}")


def secret_values(env: dict[str, str] | None = None) -> list[str]:
    """The secrets in the environment, longest first, for scrubbing what is written to disk."""
    env = os.environ if env is None else env
    return sorted({v for k in SECRET_ENVS if (v := env.get(k)) and len(v) >= 8}, key=len, reverse=True)
