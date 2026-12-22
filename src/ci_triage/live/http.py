"""A small read-only GitHub REST client: retries, rate limits, pagination and redirects.

Standard library only (``urllib``), so the package gains no dependency. All network access goes through a
``Transport``, which tests replace with recorded responses (no network in CI).

The token is kept private:
- it is sent only to the API host, never to a redirect target such as the job-log blob store;
- it never appears in a URL, an exception message or a ``repr``;
- callers that report on it use ``token_set`` (True/False) only.

Behaviour:
- **Timeouts**: every request has one (``timeout``); a timeout or a dropped connection is retried like a 5xx.
- **Retries**: 500, 502, 503 and 504 are retried with exponential backoff, ``max_tries`` attempts in all.
- **Rate limits**: a 403 or 429 with ``x-ratelimit-remaining: 0`` waits until ``x-ratelimit-reset``; one with
  ``retry-after`` waits that long; a bare 429 waits a minute. A wait longer than ``max_rate_wait_s``, or more
  than ``max_rate_waits`` waits for one request, raises ``RateLimited`` instead.
- **Redirects** (301, 302, 303, 307, 308) are followed, at most 5, to https URLs only, with the token only
  when the target is the API host. ``GET /actions/jobs/{id}/logs`` answers 302 to a signed blob URL; the
  signature is a credential too, so error messages show a URL without its query.
- **Pagination** follows ``Link: <...>; rel="next"`` on the API host only.
- **POST** (``post_json``, the phase C service's comments only) is sent once: never retried, never redirected, so a
  comment cannot be posted twice by the client. A rate-limit answer raises ``RateLimited``.
"""

from __future__ import annotations

import http.client
import json
import re
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Protocol

from ci_triage.tracing import traced_transport

API_URL = "https://api.github.com"
API_VERSION = "2022-11-28"
USER_AGENT = "ci-triage-agent"
JSON_ACCEPT = "application/vnd.github+json"
SHA_ACCEPT = "application/vnd.github.sha"  # GET /commits/{ref}: the full sha as plain text

RETRY_STATUSES = (500, 502, 503, 504)
REDIRECT_STATUSES = (301, 302, 303, 307, 308)
MAX_REDIRECTS = 5
_NEXT_LINK = re.compile(r'<([^>]+)>\s*;\s*rel="next"')


@dataclass(frozen=True)
class Response:
    status: int
    headers: Mapping[str, str]  # names lower-cased
    body: bytes
    url: str

    def json(self) -> Any:
        return json.loads(self.body.decode("utf-8"))

    def text(self) -> str:
        return self.body.decode("utf-8", errors="replace")


class Transport(Protocol):
    def send(self, url: str, headers: Mapping[str, str], timeout: float, method: str = "GET",
             body: bytes | None = None) -> Response:
        """One request (GET unless ``method`` says otherwise), following no redirect. Raises ``TimeoutError`` or
        ``ConnectionError`` when no HTTP response arrives; any HTTP status, errors included, is a ``Response``."""


class GitHubError(RuntimeError):
    """The API could not be read: retries exhausted, access refused, or an unexpected answer."""

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


class RateLimited(GitHubError):
    """A rate limit would need a longer wait than allowed."""


def safe_url(url: str) -> str:
    """``url`` without its query or fragment, for messages: signed URLs carry their credential there."""
    parts = urllib.parse.urlsplit(url)
    return urllib.parse.urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001, D102
        return None  # the client follows redirects itself, to control where the token goes


class UrllibTransport:
    """The real network, through urllib, with redirects left to the client."""

    def __init__(self) -> None:
        self._opener = urllib.request.build_opener(_NoRedirect)

    def send(self, url: str, headers: Mapping[str, str], timeout: float, method: str = "GET",
             body: bytes | None = None) -> Response:
        request = urllib.request.Request(url, data=body, headers=dict(headers), method=method)
        try:
            with self._opener.open(request, timeout=timeout) as answer:
                return Response(answer.status, _lower(answer.headers), answer.read(), url)
        except urllib.error.HTTPError as error:
            try:
                body = error.read()
            except (OSError, http.client.HTTPException):
                body = b""
            return Response(error.code, _lower(error.headers or {}), body, url)
        except urllib.error.URLError as error:
            if isinstance(error.reason, (TimeoutError, socket.timeout)):
                raise TimeoutError(f"GET {safe_url(url)} timed out") from None
            raise ConnectionError(f"GET {safe_url(url)}: {type(error.reason).__name__}") from None
        except (TimeoutError, socket.timeout):
            raise TimeoutError(f"GET {safe_url(url)} timed out") from None
        except (OSError, http.client.HTTPException) as error:
            raise ConnectionError(f"GET {safe_url(url)}: {type(error).__name__}") from None


def _lower(headers: Any) -> dict[str, str]:
    return {str(name).lower(): str(value) for name, value in headers.items()}


class GitHubClient:
    """GET requests to the GitHub REST API, with the behaviour in the module docstring."""

    def __init__(self, token: str | None, *, transport: Transport | None = None, api_url: str = API_URL,
                 timeout: float = 30.0, max_tries: int = 5, backoff_initial_s: float = 2.0,
                 backoff_factor: float = 2.0, backoff_max_s: float = 30.0, max_rate_wait_s: float = 900.0,
                 max_rate_waits: int = 3, sleep: Callable[[float], None] = time.sleep,
                 clock: Callable[[], float] = time.time) -> None:
        self.__token = token or None
        self.transport = traced_transport(transport or UrllibTransport())  # a github.request span per request
        self.api_url = api_url.rstrip("/")
        self._api_host = urllib.parse.urlsplit(self.api_url).netloc.lower()
        self.timeout = timeout
        self.max_tries = max_tries
        self.backoff_initial_s = backoff_initial_s
        self.backoff_factor = backoff_factor
        self.backoff_max_s = backoff_max_s
        self.max_rate_wait_s = max_rate_wait_s
        self.max_rate_waits = max_rate_waits
        self.sleep = sleep
        self.clock = clock
        self.requests = 0  # HTTP requests sent, retries and redirects included

    @property
    def token_set(self) -> bool:
        return self.__token is not None

    def __repr__(self) -> str:
        return f"GitHubClient(api_url={self.api_url!r}, token_set={self.token_set})"

    # -- requests ---------------------------------------------------------------------------------

    def url(self, path: str, params: Mapping[str, Any] | None = None) -> str:
        query = f"?{urllib.parse.urlencode(params)}" if params else ""
        return f"{self.api_url}{path}{query}"

    def get(self, path: str, params: Mapping[str, Any] | None = None, accept: str = JSON_ACCEPT) -> Response:
        """The final response to ``GET path``, after retries, rate-limit waits and redirects."""
        return self.get_url(self.url(path, params), accept)

    def get_url(self, url: str, accept: str = JSON_ACCEPT) -> Response:
        tries = rate_waits = redirects = 0
        while True:
            headers = self._headers(url, accept)
            self.requests += 1
            try:
                response = self.transport.send(url, headers, self.timeout)
            except (TimeoutError, ConnectionError) as error:
                tries += 1
                if tries >= self.max_tries:
                    raise GitHubError(f"{error} (after {tries} tries)") from None
                self.sleep(self._backoff(tries))
                continue
            status = response.status
            if status in RETRY_STATUSES:
                tries += 1
                if tries >= self.max_tries:
                    raise GitHubError(f"GET {safe_url(url)}: HTTP {status} after {tries} tries", status)
                self.sleep(self._backoff(tries))
                continue
            wait = self._rate_limit_wait(response)
            if wait is not None:
                rate_waits += 1
                if wait > self.max_rate_wait_s or rate_waits > self.max_rate_waits:
                    raise RateLimited(f"GET {safe_url(url)}: rate limited (HTTP {status}); "
                                      f"a wait of {wait:.0f} s is needed", status)
                self.sleep(wait)
                continue
            if status in REDIRECT_STATUSES:
                redirects += 1
                location = response.headers.get("location")
                if not location or redirects > MAX_REDIRECTS:
                    raise GitHubError(f"GET {safe_url(url)}: HTTP {status} without a usable redirect", status)
                url = urllib.parse.urljoin(url, location)
                if urllib.parse.urlsplit(url).scheme != "https":
                    raise GitHubError(f"GET {safe_url(url)}: refusing a redirect that is not https", status)
                continue
            return response

    def post_json(self, path: str, data: Any) -> Response:
        """One POST of ``data`` as JSON to the API, sent once (see the module docstring)."""
        url = self.url(path)
        headers = self._headers(url, JSON_ACCEPT) | {"Content-Type": "application/json"}
        self.requests += 1
        try:
            response = self.transport.send(url, headers, self.timeout, method="POST",
                                           body=json.dumps(data).encode("utf-8"))
        except (TimeoutError, ConnectionError) as error:
            raise GitHubError(f"POST {safe_url(url)}: {error}; not retried") from None
        if self._rate_limit_wait(response) is not None:
            raise RateLimited(f"POST {safe_url(url)}: rate limited (HTTP {response.status}); not retried",
                              response.status)
        return response

    def get_pages(self, path: str, params: Mapping[str, Any] | None, key: str | None,
                  limit: int | None = None) -> tuple[Response, list[Any]]:
        """The first response and the items of every page, following ``rel="next"``.

        Items are the list under ``key`` in each page's JSON, or the page itself when ``key`` is None. Stops once
        ``limit`` items are in. A first page that is not 200 is returned with no items; a later one raises.
        """
        first = self.get(path, params)
        if first.status != 200:
            return first, []
        items: list[Any] = []
        response: Response | None = first
        while response is not None:
            page = response.json()
            items.extend(page[key] if key is not None else page)
            if limit is not None and len(items) >= limit:
                return first, items[:limit]
            response = self._next_page(response)
        return first, items

    def _next_page(self, response: Response) -> Response | None:
        match = _NEXT_LINK.search(response.headers.get("link", ""))
        if match is None:
            return None
        url = match[1]
        if urllib.parse.urlsplit(url).netloc.lower() != self._api_host:
            raise GitHubError(f"refusing a next-page link off the API host: {safe_url(url)}")
        page = self.get_url(url)
        if page.status != 200:
            raise GitHubError(f"GET {safe_url(url)}: HTTP {page.status} on a later page", page.status)
        return page

    # -- helpers ------------------------------------------------------------------------------------

    def _headers(self, url: str, accept: str) -> dict[str, str]:
        headers = {"User-Agent": USER_AGENT}
        if urllib.parse.urlsplit(url).netloc.lower() == self._api_host:
            headers |= {"Accept": accept, "X-GitHub-Api-Version": API_VERSION}
            if self.__token is not None:
                headers["Authorization"] = f"Bearer {self.__token}"
        return headers

    def _backoff(self, failed_tries: int) -> float:
        return min(self.backoff_max_s, self.backoff_initial_s * self.backoff_factor ** (failed_tries - 1))

    def _rate_limit_wait(self, response: Response) -> float | None:
        """Seconds to wait if ``response`` is a rate-limit refusal, else None."""
        if response.status not in (403, 429):
            return None
        headers = response.headers
        if (retry_after := headers.get("retry-after")) is not None:
            try:
                return max(0.0, float(retry_after))
            except ValueError:
                return 60.0
        if headers.get("x-ratelimit-remaining") == "0":
            try:
                return max(0.0, float(headers["x-ratelimit-reset"]) - self.clock()) + 1.0
            except (KeyError, ValueError):
                return 60.0
        return 60.0 if response.status == 429 else None  # a plain 403 is a refusal, not a rate limit
