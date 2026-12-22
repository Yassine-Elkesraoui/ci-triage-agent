"""C5's request log: a recording proxy for Claude Code's API traffic (``docs/c5-protocol.md``, section 3, as amended).

``ANTHROPIC_BASE_URL`` points Claude Code here. The proxy:
- listens on loopback only (``127.0.0.1``, a free port);
- forwards every request unchanged to the upstream (Anthropic's API), and streams the answer back as it comes;
- writes one JSON line per exchange to the case's private folder: method, path, status, timings, the request body
  and the response body, and **never a header** (the plan sign-in travels in a header);
- counts the conversation's turns: a ``/v1/messages`` request whose tools include the C5 server's is a turn, and
  a retry of it (the same messages) is the same turn. The turn number is written to the case's ``turn`` file
  before the request goes upstream, so the server, which only sees that turn's tool calls after its answer, reads
  the right number;
- asks the harness (``gate``) before sending a new turn: a turn the protocol does not allow is answered 503 here
  and never reaches the model;
- with ``refuse_other_messages``, answers 503 to any other model request (one without the server's tools): if
  the server failed to start, the bundle never reaches the model without its tools.

Its log stays local (it holds account and session ids). Only the response is streamed back, decompressed:
the request asks the upstream for an uncompressed answer, so the log holds the text Claude Code received.
"""

from __future__ import annotations

import hashlib
import http.client
import json
import ssl
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from collections.abc import Callable
from typing import Any

UPSTREAM = "https://api.anthropic.com"
HOP_BY_HOP = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailers",
              "transfer-encoding", "upgrade", "host", "content-length", "accept-encoding"}
RESPONSE_DROP = {"connection", "keep-alive", "transfer-encoding", "content-length", "content-encoding"}


def is_turn(path: str, body: Any, tool_prefix: str) -> bool:
    """A model request of the conversation: messages, with the C5 server's tools on offer."""
    if not urllib.parse.urlsplit(path).path.rstrip("/").endswith("/v1/messages") or not isinstance(body, dict):
        return False
    return any(isinstance(t, dict) and str(t.get("name", "")).startswith(tool_prefix) for t in body.get("tools") or [])


class RecordingProxy:
    def __init__(self, log_path: Path, turn_path: Path | None = None, *, upstream: str = UPSTREAM,
                 tool_prefix: str = "mcp__triage__", timeout_s: float = 600.0,
                 gate: Callable[[int], bool] | None = None, refuse_other_messages: bool = False) -> None:
        self.log_path, self.turn_path = Path(log_path), turn_path
        self.gate = gate  # called with each new turn's number; False: the turn is not sent upstream
        self.refused: list[int] = []
        # a model request that does not offer the C5 server's tools never reaches the model (a setup fault)
        self.refuse_other_messages = refuse_other_messages
        self.refused_other = 0
        self._last_turn_key: str | None = None
        target = urllib.parse.urlsplit(upstream)
        self.scheme, self.host, self.port = target.scheme, target.hostname, target.port
        self.tool_prefix, self.timeout_s = tool_prefix, timeout_s
        self.turns, self.exchanges = 0, 0
        self._lock = threading.Lock()
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    # -- life ---------------------------------------------------------------------------------------------------
    def start(self) -> int:
        proxy = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args: Any) -> None:  # nothing on stderr: the path is in the log file
                pass

            def _handle(self) -> None:
                proxy._exchange(self)

            do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = do_HEAD = do_OPTIONS = _handle

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._server.daemon_threads = True
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        return self._server.server_address[1]

    @property
    def address(self) -> tuple[str, int]:
        assert self._server is not None
        return self._server.server_address[:2]

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None

    # -- one exchange -------------------------------------------------------------------------------------------
    def _connection(self) -> http.client.HTTPConnection:
        if self.scheme == "https":
            return http.client.HTTPSConnection(self.host, self.port or 443, timeout=self.timeout_s,
                                               context=ssl.create_default_context())
        return http.client.HTTPConnection(self.host, self.port or 80, timeout=self.timeout_s)

    def _write(self, entry: dict[str, Any]) -> None:
        with self._lock, self.log_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")

    def _exchange(self, handler: BaseHTTPRequestHandler) -> None:
        start = time.time()
        length = int(handler.headers.get("Content-Length") or 0)
        raw = handler.rfile.read(length) if length else b""
        text = raw.decode("utf-8", errors="replace")
        try:
            body: Any = json.loads(text) if text else None
        except ValueError:
            body = text
        turn, retry = None, False
        if handler.command == "POST" and is_turn(handler.path, body, self.tool_prefix):
            key = hashlib.sha256(json.dumps(body.get("messages"), sort_keys=True).encode()).hexdigest()
            with self._lock:
                retry = key == self._last_turn_key  # a retry of the same request is the same turn
                if not retry:
                    self.turns += 1
                    self._last_turn_key = key
                turn = self.turns
                if self.turn_path is not None and not retry:
                    tmp = self.turn_path.with_name(self.turn_path.name + ".tmp")
                    tmp.write_text(str(turn), encoding="utf-8")
                    tmp.replace(self.turn_path)
        with self._lock:
            self.exchanges += 1
            seq = self.exchanges
        other = (turn is None and self.refuse_other_messages and handler.command == "POST"
                 and urllib.parse.urlsplit(handler.path).path.rstrip("/").endswith("/v1/messages"))
        if other or (turn is not None and not retry and self.gate is not None and not self.gate(turn)):
            if other:
                self.refused_other += 1
            else:
                self.refused.append(turn)
            self._write({"seq": seq, "turn": turn, "method": handler.command, "path": handler.path,
                         "start": round(start, 3), "request": body, "status": 503, "refused": True,
                         "end": round(time.time(), 3), "response": ""})
            message = b"c5 proxy: turn not allowed"
            try:
                handler.send_response(503)
                handler.send_header("Content-Type", "text/plain")
                handler.send_header("Content-Length", str(len(message)))
                handler.end_headers()
                handler.wfile.write(message)
            except OSError:
                pass
            return
        headers = {k: v for k, v in handler.headers.items() if k.lower() not in HOP_BY_HOP}
        headers["Accept-Encoding"] = "identity"
        entry: dict[str, Any] = {"seq": seq, "turn": turn, "retry": retry, "method": handler.command,
                                 "path": handler.path, "start": round(start, 3), "request": body}
        chunks: list[bytes] = []
        try:
            conn = self._connection()
            conn.request(handler.command, handler.path, body=raw or None, headers=headers)
            response = conn.getresponse()
            entry["status"] = response.status
            handler.send_response(response.status)
            for key, value in response.getheaders():
                if key.lower() not in RESPONSE_DROP:
                    handler.send_header(key, value)
            no_body = handler.command == "HEAD" or response.status in (204, 304) or 100 <= response.status < 200
            if no_body:
                handler.send_header("Content-Length", "0")
                handler.end_headers()
            else:
                handler.send_header("Transfer-Encoding", "chunked")
                handler.end_headers()
                while chunk := response.read1(65536):
                    chunks.append(chunk)
                    handler.wfile.write(b"%x\r\n%s\r\n" % (len(chunk), chunk))
                    handler.wfile.flush()
                handler.wfile.write(b"0\r\n\r\n")
                handler.wfile.flush()
            conn.close()
        except Exception as error:  # noqa: BLE001 - recorded, and answered as a gateway error
            entry["error"] = f"{type(error).__name__}: {error}"[:500]
            if "status" not in entry:
                entry["status"] = 502
                message = b"c5 proxy: upstream failed"
                try:
                    handler.send_response(502)
                    handler.send_header("Content-Type", "text/plain")
                    handler.send_header("Content-Length", str(len(message)))
                    handler.end_headers()
                    handler.wfile.write(message)
                except OSError:
                    pass
        entry["end"] = round(time.time(), 3)
        entry["response"] = b"".join(chunks).decode("utf-8", errors="replace")
        self._write(entry)


def read_log(path: Path) -> list[dict[str, Any]]:
    if not Path(path).exists():
        return []
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def sse_events(text: str) -> list[dict[str, Any]]:
    """The JSON events of a server-sent-events body (a streamed answer); a plain JSON body gives one."""
    events = []
    for line in text.splitlines():
        if line.startswith("data:"):
            try:
                events.append(json.loads(line[5:].strip()))
            except ValueError:
                continue
    if not events and text.strip().startswith("{"):
        try:
            events.append(json.loads(text))
        except ValueError:
            pass
    return events


def usage_and_model(entry: dict[str, Any]) -> dict[str, Any]:
    """A turn's model id and token usage, from its streamed answer: input, cache writes and reads, output, and the
    thinking tokens inside the output (``output_tokens_details.thinking_tokens``)."""
    usage: dict[str, int] = {}
    model = None
    for event in sse_events(entry.get("response") or ""):
        message = event.get("message") if isinstance(event.get("message"), dict) else event
        if event.get("type") in ("message_start", "message") or "usage" in message:
            model = message.get("model") or model
        for source in (message.get("usage"), event.get("usage")):
            if isinstance(source, dict):
                details = source.get("output_tokens_details")
                values = {**source, **({"thinking_tokens": details.get("thinking_tokens")}
                                       if isinstance(details, dict) else {})}
                for key, value in values.items():
                    if isinstance(value, int) and not isinstance(value, bool):
                        usage[key] = max(usage.get(key, 0), value)
    return {"model": model, "usage": usage}
