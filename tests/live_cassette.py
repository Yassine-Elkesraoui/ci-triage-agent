"""Recorded GitHub responses for the live-source tests: a Transport that replays them, and the calls they cover.

``scripts/record_live_fixtures.py`` makes ``tests/data/live/<name>.json`` by running ``exercise`` over a
``LiveSource`` on the real API once; the tests run the same ``exercise`` over the recording, with no network.

The recording keeps, per request, only the URL, the status, three response headers (content-type, link and
location) and the body. Request headers, the token among them, are never stored. Two trims keep the file small,
and neither changes any tool output: workflow-run objects inside run listings keep only the fields the source
and tools read (``RUN_FIELDS``), and tree entries drop their ``url``. The job-log redirect's signed blob URL is a
credential, so it is replaced with a placeholder on ``blob.example.invalid``.
"""

from __future__ import annotations

import base64
import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from ci_triage.live.http import Response
from ci_triage.live.source import LiveSource
from ci_triage.predictors.base import CaseView
from ci_triage.predictors.rules import RulesPredictor
from ci_triage.tools import make_toolkit

DATA = Path(__file__).parent / "data" / "live"
KEPT_HEADERS = ("content-type", "link", "location")
RUN_FIELDS = ("id", "name", "path", "display_title", "run_number", "run_attempt", "event", "status", "conclusion",
              "head_branch", "head_sha", "created_at", "run_started_at", "updated_at", "head_commit")
BLOB_HOST = "https://blob.example.invalid"

# The lab case the recording covers: inj-086 (build), whose failing log is the smallest of the parity cases.
CASE_ID = "inj-086"


class CassetteTransport:
    """Serves recorded responses by URL. A request with no recording is noted in ``misses`` and answered 599, which
    the client treats as an error; tests assert ``misses == []``. Every request is kept in ``sent``."""

    def __init__(self, path: Path) -> None:
        data = json.loads(path.read_text(encoding="utf-8"))
        self.meta = {k: v for k, v in data.items() if k != "interactions"}
        self.responses: dict[str, dict[str, Any]] = {i["url"]: i for i in data["interactions"]}
        self.sent: list[tuple[str, dict[str, str]]] = []
        self.misses: list[str] = []

    def send(self, url: str, headers: Mapping[str, str], timeout: float, method: str = "GET",
             body: bytes | None = None) -> Response:
        assert method == "GET", "the recording holds GET requests only"
        self.sent.append((url, dict(headers)))
        recorded = self.responses.get(url)
        if recorded is None:
            self.misses.append(url)
            return Response(599, {}, b"", url)
        body = base64.b64decode(recorded["body_b64"]) if "body_b64" in recorded else recorded["body"].encode("utf-8")
        return Response(recorded["status"], dict(recorded["headers"]), body, url)


def exercise(source: LiveSource, run_id: int, base_sha: str, changed: list[str]) -> dict[str, Any]:
    """The calls the recording covers: the bundle and rules v1 in both modes, then each tool on the run, its jobs,
    commit, baseline diff and changed files. Returns rendered outputs by label."""
    from ci_triage.live.evidence import build_bundle
    from ci_triage.tools import render

    out: dict[str, Any] = {}
    for mode in ("log-only", "full"):
        bundle, _ = build_bundle(source, mode)
        out[f"bundle {mode}"] = bundle.user_message()
        out[f"rules {mode}"] = RulesPredictor().predict(CaseView(run_id), make_toolkit(source, source.target.head_sha,
                                                                                      mode)).model_dump(mode="json")
    toolkit = make_toolkit(source, source.target.head_sha, "full")
    head = source.target.head_sha
    calls: list[tuple[str, dict]] = [
        ("get_run", {"run_id": run_id}), ("get_jobs", {"run_id": run_id}),
        ("get_commit", {"sha": head}), ("get_commit", {"sha": "HEAD"}),
        ("compare", {"base": base_sha, "head": head}),
        ("get_file", {"path": ""}), ("get_file", {"path": ".github/workflows/ci.yml"}), ("get_file", {"path": "tests"}),
    ]
    for name in changed:
        calls += [("get_file", {"path": name}), ("get_file", {"path": name, "ref": base_sha})]
    jobs = toolkit.call("get_jobs", {"run_id": run_id})
    for job in (j for j in jobs.jobs if j.conclusion != "success"):  # a green job's log is large and adds nothing
        calls += [("get_job_log", {"job_id": job.id}), ("extract_failure_block", {"job_id": job.id})]
    for tool, args in calls:
        out[f"{tool} {json.dumps(args, sort_keys=True)}"] = json.loads(render(toolkit.call(tool, args)))
    return out


# -- synthetic transports and the network guard, for the live tests -------------------------------------------


class ScriptedTransport:
    """Answers requests in order from ``script``: a ``Response`` (its url is ignored) or an exception to raise."""

    def __init__(self, *script: Response | Exception) -> None:
        self.script = list(script)
        self.sent: list[tuple[str, dict[str, str]]] = []
        self.bodies: list[tuple[str, bytes | None]] = []  # (method, body) of each request, in order

    def send(self, url: str, headers: Mapping[str, str], timeout: float, method: str = "GET",
             body: bytes | None = None) -> Response:
        self.sent.append((url, dict(headers)))
        self.bodies.append((method, body))
        step = self.script.pop(0)
        if isinstance(step, Exception):
            raise step
        return Response(step.status, step.headers, step.body, url)


class RoutedTransport:
    """Answers by URL from ``routes`` (url -> Response); anything else is 404. Keeps every request in ``sent``."""

    def __init__(self, routes: Mapping[str, Response]) -> None:
        self.routes = dict(routes)  # url -> Response for GET; ("POST", url) -> Response for POST
        self.sent: list[tuple[str, dict[str, str]]] = []
        self.posts: list[tuple[str, Any]] = []  # (url, decoded JSON body) of each POST

    def send(self, url: str, headers: Mapping[str, str], timeout: float, method: str = "GET",
             body: bytes | None = None) -> Response:
        self.sent.append((url, dict(headers)))
        if method == "POST":
            self.posts.append((url, json.loads(body or b"null")))
            return self.routes.get(("POST", url)) or Response(201, {}, b'{"html_url": "https://github.invalid/c/1"}', url)
        return self.routes.get(url) or Response(404, {}, b'{"message": "Not Found"}', url)


def json_response(data: Any, status: int = 200, headers: Mapping[str, str] | None = None) -> Response:
    return Response(status, {"content-type": "application/json", **(headers or {})},
                    json.dumps(data).encode("utf-8"), "")


def _no_network(*args: Any, **kwargs: Any) -> Any:
    raise RuntimeError("a live-source test tried to use the network")


def forbid_network(monkeypatch, allow_loopback: bool = False) -> None:  # noqa: ANN001
    """Make any socket connection or name lookup in the test fail loudly.

    ``allow_loopback``: still let a socket connect to 127.0.0.1 by address (no name lookup). The service tests
    need it: on Windows, asyncio's event loop (under FastAPI's TestClient) builds its self-pipe with
    ``socket.socketpair()``, which connects to 127.0.0.1. Every other address, and every lookup, still fails."""
    import socket

    if not allow_loopback:
        monkeypatch.setattr(socket.socket, "connect", _no_network)
        monkeypatch.setattr(socket.socket, "connect_ex", _no_network)
    else:
        connect, connect_ex = socket.socket.connect, socket.socket.connect_ex

        def _loopback(real):  # noqa: ANN001, ANN202
            def guarded(self, address, *args, **kwargs):  # noqa: ANN001, ANN202
                if not (isinstance(address, tuple) and address and address[0] == "127.0.0.1"):
                    _no_network()
                return real(self, address, *args, **kwargs)
            return guarded

        monkeypatch.setattr(socket.socket, "connect", _loopback(connect))
        monkeypatch.setattr(socket.socket, "connect_ex", _loopback(connect_ex))
    monkeypatch.setattr(socket, "create_connection", _no_network)
    monkeypatch.setattr(socket, "getaddrinfo", _no_network)
