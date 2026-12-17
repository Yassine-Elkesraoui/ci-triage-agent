"""The live GitHub client: pagination, timeouts, retries on 5xx, rate limits, redirects, and where the token goes.

Scripted responses only; the network is blocked in every test.
"""

import socket
import urllib.error
from email.message import Message

import pytest
from live_cassette import ScriptedTransport, forbid_network, json_response

from ci_triage.live import GitHubClient, GitHubError, LiveSource, RateLimited
from ci_triage.live.http import Response, UrllibTransport, _NoRedirect, safe_url

TOKEN = "test-token-0000-wxyz"  # a stand-in; nothing here talks to GitHub
API = "https://api.github.com"
RUNS = f"{API}/repos/o/r/actions/runs"


@pytest.fixture(autouse=True)
def _offline(monkeypatch):
    forbid_network(monkeypatch)


def client(*script, **kwargs):
    transport = ScriptedTransport(*script)
    sleeps = []
    return GitHubClient(TOKEN, transport=transport, sleep=sleeps.append, clock=lambda: 1_000.0, **kwargs), \
        transport, sleeps


def page(items, next_url=None):
    headers = {"link": f'<{next_url}>; rel="next", <{RUNS}?page=9>; rel="last"'} if next_url else {}
    return json_response({"total_count": 250, "workflow_runs": items}, headers=headers)


# -- pagination -----------------------------------------------------------------------------------------------


def test_pagination_follows_next_links_until_the_last_page():
    gh, transport, _ = client(page([1] * 100, f"{RUNS}?page=2"), page([2] * 100, f"{RUNS}?page=3"), page([3] * 50))
    first, items = gh.get_pages("/repos/o/r/actions/runs", {"per_page": 100}, "workflow_runs")
    assert first.status == 200 and len(items) == 250
    assert [url for url, _ in transport.sent] == [f"{RUNS}?per_page=100", f"{RUNS}?page=2", f"{RUNS}?page=3"]


def test_pagination_stops_at_the_limit():
    gh, transport, _ = client(page([1] * 100, f"{RUNS}?page=2"), page([2] * 100, f"{RUNS}?page=3"))
    _, items = gh.get_pages("/repos/o/r/actions/runs", {"per_page": 100}, "workflow_runs", limit=150)
    assert items == [1] * 100 + [2] * 50
    assert len(transport.sent) == 2


def test_a_next_link_off_the_api_host_is_refused():
    gh, _, _ = client(page([1], "https://elsewhere.example/runs?page=2"))
    with pytest.raises(GitHubError, match="off the API host"):
        gh.get_pages("/repos/o/r/actions/runs", None, "workflow_runs")


def test_a_failing_first_page_is_returned_and_a_failing_later_page_raises():
    gh, _, _ = client(json_response({"message": "Not Found"}, 404))
    first, items = gh.get_pages("/repos/o/r/actions/runs", None, "workflow_runs")
    assert first.status == 404 and items == []
    gh, _, _ = client(page([1], f"{RUNS}?page=2"), json_response({}, 404))
    with pytest.raises(GitHubError, match="later page"):
        gh.get_pages("/repos/o/r/actions/runs", None, "workflow_runs")


# -- retries and timeouts -------------------------------------------------------------------------------------


def test_5xx_is_retried_with_exponential_backoff():
    gh, transport, sleeps = client(json_response({}, 502), json_response({}, 503), json_response({"ok": 1}))
    assert gh.get("/x").json() == {"ok": 1}
    assert sleeps == [2.0, 4.0] and len(transport.sent) == 3


def test_5xx_after_the_last_try_raises():
    gh, transport, sleeps = client(*[json_response({}, 500)] * 5)
    with pytest.raises(GitHubError, match="HTTP 500 after 5 tries"):
        gh.get("/x")
    assert len(transport.sent) == 5 and sleeps == [2.0, 4.0, 8.0, 16.0]


def test_timeouts_and_dropped_connections_are_retried():
    gh, _, sleeps = client(TimeoutError("GET /x timed out"), ConnectionError("reset"), json_response({"ok": 1}))
    assert gh.get("/x").status == 200
    assert sleeps == [2.0, 4.0]


def test_backoff_is_capped():
    gh, _, sleeps = client(*[TimeoutError("t")] * 6 + [json_response({})], max_tries=7, backoff_max_s=5.0)
    gh.get("/x")
    assert sleeps == [2.0, 4.0, 5.0, 5.0, 5.0, 5.0]


def test_every_request_carries_the_timeout():
    seen = []

    class Recorder:
        def send(self, url, headers, timeout):
            seen.append(timeout)
            return Response(200, {}, b"{}", url)

    GitHubClient(None, transport=Recorder(), timeout=12.5).get("/x")
    assert seen == [12.5]


def test_4xx_is_not_retried():
    gh, transport, sleeps = client(json_response({"message": "Not Found"}, 404))
    assert gh.get("/x").status == 404
    assert len(transport.sent) == 1 and sleeps == []


# -- rate limits ----------------------------------------------------------------------------------------------


def test_primary_rate_limit_waits_until_the_reset():
    limited = json_response({}, 403, {"x-ratelimit-remaining": "0", "x-ratelimit-reset": "1030"})
    gh, _, sleeps = client(limited, json_response({"ok": 1}))
    assert gh.get("/x").status == 200
    assert sleeps == [31.0]  # reset - now + 1 s


def test_secondary_rate_limit_waits_retry_after():
    gh, _, sleeps = client(json_response({}, 429, {"retry-after": "7"}), json_response({}))
    assert gh.get("/x").status == 200
    assert sleeps == [7.0]


def test_a_bare_429_waits_a_minute():
    gh, _, sleeps = client(json_response({}, 429), json_response({}))
    gh.get("/x")
    assert sleeps == [60.0]


def test_a_rate_limit_longer_than_allowed_raises_without_waiting():
    limited = json_response({}, 403, {"x-ratelimit-remaining": "0", "x-ratelimit-reset": "99999"})
    gh, _, sleeps = client(limited)
    with pytest.raises(RateLimited):
        gh.get("/x")
    assert sleeps == []


def test_repeated_rate_limits_give_up():
    gh, _, sleeps = client(*[json_response({}, 429, {"retry-after": "1"})] * 4, max_rate_waits=3)
    with pytest.raises(RateLimited):
        gh.get("/x")
    assert sleeps == [1.0, 1.0, 1.0]


def test_a_plain_403_is_a_refusal_not_a_rate_limit():
    gh, _, sleeps = client(json_response({"message": "Resource not accessible"}, 403))
    assert gh.get("/x").status == 403 and sleeps == []


# -- redirects and the token ------------------------------------------------------------------------------------


SIGNED = "https://blob.example.invalid/logs/1?sv=2025&sig=SECRET-SIGNATURE"


def test_the_job_log_redirect_is_followed_without_the_token():
    gh, transport, _ = client(Response(302, {"location": SIGNED}, b"", ""), Response(200, {}, b"\xef\xbb\xbfline 1\n", ""))
    response = gh.get("/repos/o/r/actions/jobs/7/logs")
    assert response.body.endswith(b"line 1\n")
    (first_url, first), (second_url, second) = transport.sent
    assert first["Authorization"] == f"Bearer {TOKEN}" and first_url.startswith(API)
    assert second_url == SIGNED and "Authorization" not in second and "Accept" not in second


def test_a_same_host_redirect_keeps_the_token():
    moved = Response(301, {"location": "/repositories/42/actions/runs/1"}, b"", "")
    gh, transport, _ = client(moved, json_response({"id": 1}))
    gh.get("/repos/o/r/actions/runs/1")
    assert transport.sent[1][0] == f"{API}/repositories/42/actions/runs/1"
    assert transport.sent[1][1]["Authorization"] == f"Bearer {TOKEN}"


def test_a_redirect_that_is_not_https_is_refused():
    gh, _, _ = client(Response(302, {"location": "http://blob.example.invalid/x"}, b"", ""))
    with pytest.raises(GitHubError, match="not https"):
        gh.get("/x")


def test_redirect_loops_stop():
    gh, _, _ = client(*[Response(302, {"location": f"{API}/again"}, b"", "")] * 7)
    with pytest.raises(GitHubError, match="redirect"):
        gh.get("/x")


def test_the_token_is_in_no_repr_message_or_url():
    gh, transport, _ = client(*[json_response({}, 503)] * 5)
    with pytest.raises(GitHubError) as error:
        gh.get("/x", {"ref": "main"})
    assert TOKEN not in repr(gh) and TOKEN[-4:] not in repr(gh) and "token_set=True" in repr(gh)
    assert TOKEN not in str(error.value)
    assert all(TOKEN not in url for url, _ in transport.sent)


def test_signed_urls_lose_their_query_in_messages():
    assert safe_url(SIGNED) == "https://blob.example.invalid/logs/1"
    gh, _, _ = client(Response(302, {"location": SIGNED}, b"", ""), *[Response(503, {}, b"", "")] * 5)
    with pytest.raises(GitHubError) as error:
        gh.get("/repos/o/r/actions/jobs/7/logs")
    assert "SECRET-SIGNATURE" not in str(error.value)


def test_no_token_means_anonymous_requests():
    transport = ScriptedTransport(json_response({}))
    gh = GitHubClient(None, transport=transport)
    gh.get("/x")
    assert not gh.token_set and "Authorization" not in transport.sent[0][1]


def test_a_live_source_turns_a_missing_log_into_not_available():
    run = json_response({"id": 5, "head_sha": "a" * 40})
    for status, reason in ((404, "not found"), (410, "no longer available")):
        gh, _, _ = client(run, json_response({}, status))
        result = LiveSource("Yassine-Elkesraoui/ci-triage-lab", 5, gh).get_job_log(9)
        assert not isinstance(result, str) and reason in result.reason


def test_a_live_source_raises_on_an_api_failure_rather_than_calling_it_missing():
    gh, _, _ = client(json_response({"id": 5, "head_sha": "a" * 40}), json_response({"message": "Bad credentials"}, 401))
    with pytest.raises(GitHubError, match="HTTP 401"):
        LiveSource("Yassine-Elkesraoui/ci-triage-lab", 5, gh).get_run(6)


# -- the urllib transport, without a network --------------------------------------------------------------------


def test_urllib_transport_does_not_follow_redirects_itself():
    assert _NoRedirect().redirect_request(None, None, 302, "Found", {}, SIGNED) is None
    assert any(isinstance(h, _NoRedirect) for h in UrllibTransport()._opener.handlers)


def test_urllib_transport_turns_errors_into_responses_and_exceptions(monkeypatch):
    transport = UrllibTransport()
    headers = Message()
    headers["Location"] = SIGNED

    def http_error(request, timeout):
        assert timeout == 3
        raise urllib.error.HTTPError(request.full_url, 302, "Found", headers, None)

    monkeypatch.setattr(transport._opener, "open", http_error)
    response = transport.send(f"{API}/x", {}, 3)
    assert response.status == 302 and response.headers["location"] == SIGNED

    def timeout(request, timeout):
        raise urllib.error.URLError(socket.timeout("timed out"))

    monkeypatch.setattr(transport._opener, "open", timeout)
    with pytest.raises(TimeoutError):
        transport.send(SIGNED, {}, 3)

    def refused(request, timeout):
        raise urllib.error.URLError(ConnectionRefusedError())

    monkeypatch.setattr(transport._opener, "open", refused)
    with pytest.raises(ConnectionError) as error:
        transport.send(SIGNED, {}, 3)
    assert "SECRET-SIGNATURE" not in str(error.value)


def test_requests_name_the_api_version_and_a_generic_user_agent():
    gh, transport, _ = client(json_response({}))
    gh.get("/x")
    headers = transport.sent[0][1]
    assert headers["X-GitHub-Api-Version"] == "2022-11-28" and headers["User-Agent"] == "ci-triage-agent"
