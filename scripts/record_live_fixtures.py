"""Record the GitHub responses the live-source tests replay (``tests/data/live/<case>.json``). Run by hand.

    GITHUB_TOKEN=... python scripts/record_live_fixtures.py

It runs ``tests/live_cassette.exercise`` over a ``LiveSource`` on the real API for the lab case named there,
through a transport that keeps what ``tests/live_cassette.py`` describes, then checks that the token's bytes
appear nowhere in the file (it prints only True/False).
"""

from __future__ import annotations

import base64
import json
import os
import sys
import urllib.parse
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))

from live_cassette import BLOB_HOST, CASE_ID, DATA, KEPT_HEADERS, RUN_FIELDS, exercise  # noqa: E402

from ci_triage.live import LAB_REPO, GitHubClient, LiveSource, UrllibTransport  # noqa: E402
from ci_triage.live.http import API_URL, Response  # noqa: E402
from ci_triage.replay import ReplaySource, load_cases, load_lab  # noqa: E402

API_HOST = urllib.parse.urlsplit(API_URL).netloc


class RecordingTransport:
    def __init__(self) -> None:
        self.inner = UrllibTransport()
        self.interactions: dict[str, dict] = {}
        self.placeholders: dict[str, str] = {}  # signed blob URL -> placeholder

    def send(self, url: str, headers: Mapping[str, str], timeout: float) -> Response:
        response = self.inner.send(url, headers, timeout)
        kept = {k: v for k, v in response.headers.items() if k in KEPT_HEADERS}
        if "location" in kept and urllib.parse.urlsplit(kept["location"]).netloc != API_HOST:
            placeholder = f"{BLOB_HOST}/job-logs/{len(self.placeholders) + 1}"
            self.placeholders[urllib.parse.urljoin(url, kept["location"])] = placeholder
            kept["location"] = placeholder
        stored_url = self.placeholders.get(url, url)
        body = trim(stored_url, response.body, kept.get("content-type", ""))
        entry = {"url": stored_url, "status": response.status, "headers": kept}
        try:
            entry["body"] = body.decode("utf-8")
        except UnicodeDecodeError:
            entry["body_b64"] = base64.b64encode(body).decode("ascii")
        self.interactions[stored_url] = entry
        return response


def trim(url: str, body: bytes, content_type: str) -> bytes:
    """Run listings keep RUN_FIELDS per run; trees drop each entry's url. Nothing else is changed."""
    if "json" not in content_type:
        return body
    path = urllib.parse.urlsplit(url).path
    data = json.loads(body)
    if path.endswith("/actions/runs") and isinstance(data, dict):
        data["workflow_runs"] = [{k: run[k] for k in RUN_FIELDS if k in run} for run in data["workflow_runs"]]
    elif "/git/trees/" in path and isinstance(data, dict):
        data["tree"] = [{k: v for k, v in entry.items() if k != "url"} for entry in data["tree"]]
    else:
        return body
    return json.dumps(data, separators=(",", ":")).encode("utf-8")


def main() -> int:
    token = os.environ.get("GITHUB_TOKEN")
    print(f"GITHUB_TOKEN set: {bool(token)}", file=sys.stderr)
    lab = load_lab()
    case = next(c for c in load_cases(lab, added_in="1.1") if c.case_id == CASE_ID)
    replay = ReplaySource(case, lab)
    changed = [f["filename"] for f in replay.compare(replay.baseline_commit, case.eval_commit)["files"]]
    transport = RecordingTransport()
    source = LiveSource(LAB_REPO, case.eval_run_id, GitHubClient(token, transport=transport))
    exercise(source, case.eval_run_id, replay.baseline_commit, changed)
    out = DATA / f"{CASE_ID}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    meta = {"case": CASE_ID, "repo": LAB_REPO, "run_id": case.eval_run_id, "baseline_commit": replay.baseline_commit,
            "changed": changed, "recorded_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "recorded_by": "scripts/record_live_fixtures.py", "trims": "see tests/live_cassette.py"}
    text = json.dumps(meta | {"interactions": list(transport.interactions.values())}, indent=1, ensure_ascii=False)
    out.write_text(text + "\n", encoding="utf-8", newline="\n")
    print(f"{len(transport.interactions)} responses, {len(text):,} chars -> {out}", file=sys.stderr)
    print(f"token found in the recording: {bool(token) and token in text}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
