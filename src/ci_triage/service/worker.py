"""The background queue: triages run one at a time on one worker thread, in arrival order.

Dedupe: a request whose (repo, run id, attempt) is queued, running, or already handled (its record's status is
``ok`` or ``no_diagnosis``) is skipped, since GitHub can deliver one event more than once. A run whose record says
it failed for an infrastructure reason (GitHub error, daily cap, crash) is triaged again if it is delivered again.
"""

from __future__ import annotations

import logging
import queue
import threading
from collections.abc import Callable
from typing import Literal

from ci_triage.service.events import TriageRequest

log = logging.getLogger("ci_triage.service")
Submitted = Literal["queued", "duplicate", "full"]


class TriageWorker:
    def __init__(self, handle: Callable[[TriageRequest], None], handled: Callable[[TriageRequest], bool],
                 maxsize: int = 50) -> None:
        self._handle, self._handled = handle, handled
        self._queue: queue.Queue[TriageRequest | None] = queue.Queue(maxsize)
        self._pending: set[tuple[str, int, int]] = set()
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread is None:
            self._thread = threading.Thread(target=self._loop, name="triage-worker", daemon=True)
            self._thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        if self._thread is not None:
            self._queue.put(None)
            self._thread.join(timeout)
            self._thread = None

    def submit(self, request: TriageRequest) -> Submitted:
        with self._lock:
            if request.key in self._pending or self._handled(request):
                return "duplicate"
            try:
                self._queue.put_nowait(request)
            except queue.Full:
                return "full"
            self._pending.add(request.key)
            return "queued"

    def join(self) -> None:
        """Wait until every queued triage is done (tests, and shutdown)."""
        self._queue.join()

    @property
    def pending(self) -> int:
        with self._lock:
            return len(self._pending)

    def _loop(self) -> None:
        while True:
            request = self._queue.get()
            try:
                if request is None:
                    return
                self._handle(request)
            except Exception:  # noqa: BLE001 - one bad triage must not stop the worker
                log.exception("triage of run %s failed outside its record", getattr(request, "run_id", "?"))
            finally:
                if request is not None:
                    with self._lock:
                        self._pending.discard(request.key)
                self._queue.task_done()
