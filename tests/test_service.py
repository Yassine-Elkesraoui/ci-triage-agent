"""The webhook service (C2a), offline: signature, event filtering, dedupe, the background queue, the comment, the
dry run and posting, records, and two end-to-end triages on the recorded inj-086 responses (rules deciding, and
agent v2 deciding on a scripted model). GitHub is mocked, the model is scripted, and the network is blocked."""

from __future__ import annotations

import ast
import json
import threading
import time
from pathlib import Path

import pytest
from conftest import ALL_CASES
from fastapi.testclient import TestClient
from live_cassette import CASE_ID, DATA, CassetteTransport, RoutedTransport, forbid_network, json_response

from ci_triage.agent.config import load_agent_config
from ci_triage.agent.loop_v2 import SUBMIT, ToolAgentV2, no_retry_rule
from ci_triage.diagnosis import Diagnosis
from ci_triage.labpaths import REPO_ROOT
from ci_triage.live import LAB_REPO, GitHubClient
from ci_triage.live.http import Response
from ci_triage.llm.calling import CallLedger, ModelCaller
from ci_triage.llm.clients import FakeClient, FakeTurn
from ci_triage.predictors.hybrid import HybridPredictor
from ci_triage.predictors.rules import RULE_NAMES
from ci_triage.service import comment as comment_mod
from ci_triage.service.app import Service, create_app
from ci_triage.service.events import TriageRequest, select
from ci_triage.service.poster import Poster
from ci_triage.service.records import PostResult, Quote, TriageRecord, read_record, write_record
from ci_triage.service.settings import Settings, secret_values
from ci_triage.service.signature import sign, verify
from ci_triage.service.triage import Triager, gemini_caller

SECRET = b"test-webhook-secret-for-tests-only"
CASE = next(case for case in ALL_CASES if case.case_id == CASE_ID)
V2 = load_agent_config(REPO_ROOT / "configs" / "agent_v2.toml")
QUOTE = "failed to solve: builder: failed to resolve source metadata for docker.io/library/builder:latest"


@pytest.fixture(autouse=True)
def _offline(monkeypatch):
    forbid_network(monkeypatch, allow_loopback=True)


def test_the_ban_still_refuses_anything_but_loopback():
    import socket

    with pytest.raises(RuntimeError, match="network"):
        socket.create_connection(("api.github.com", 443))
    with socket.socket() as sock, pytest.raises(RuntimeError, match="network"):
        sock.connect(("140.82.112.6", 443))


def settings(tmp_path: Path, **kwargs) -> Settings:
    return Settings(webhook_secret=SECRET, read_token="read-token-for-tests", write_token=None,
                    records_dir=tmp_path / "records", ledger_file=tmp_path / "ledger.json", **kwargs)


def payload(run_id=CASE.eval_run_id, attempt=1, action="completed", conclusion="failure", repo=LAB_REPO,
            head_sha=CASE.eval_commit) -> dict:
    return {"action": action, "repository": {"full_name": repo},
            "workflow_run": {"id": run_id, "run_attempt": attempt, "conclusion": conclusion, "head_sha": head_sha}}


def post(client: TestClient, body: dict | bytes, event="workflow_run", secret=SECRET, signature=None):
    raw = body if isinstance(body, bytes) else json.dumps(body).encode()
    headers = {"X-GitHub-Event": event, "X-GitHub-Delivery": "d-1", "Content-Type": "application/json"}
    sig = sign(secret, raw) if signature is None else signature
    if sig:
        headers["X-Hub-Signature-256"] = sig
    return client.post("/webhook", content=raw, headers=headers)


class StubTriager:
    """Records the requests it gets; optionally blocks until released, to test the queue."""

    def __init__(self, block: threading.Event | None = None, status="ok", diagnosis=None):
        self.requests, self.block, self.status, self.diagnosis = [], block, status, diagnosis
        self.running = self.max_running = 0
        self.lock = threading.Lock()

    def run(self, request, received_at=None):
        with self.lock:
            self.running += 1
            self.max_running = max(self.max_running, self.running)
        if self.block is not None:
            self.block.wait(5)
        time.sleep(0.01)
        with self.lock:
            self.running -= 1
            self.requests.append(request)
        return TriageRecord(repo=request.repo, run_id=request.run_id, attempt=request.attempt,
                            head_sha=request.head_sha, received_at=received_at or "t", status=self.status,
                            diagnosis=self.diagnosis)


def stub_service(tmp_path, triager=None, poster=None) -> Service:
    poster = poster or Poster(GitHubClient(None, transport=RoutedTransport({})), None, dry_run=True, out=lambda _: None)
    return Service(settings(tmp_path), triager or StubTriager(), poster)


# -- signature ------------------------------------------------------------------------------------------------


def test_verify_accepts_only_the_exact_signature():
    body = b'{"a": 1}'
    good = sign(SECRET, body)
    assert good.startswith("sha256=") and len(good) == 7 + 64
    assert verify(SECRET, body, good)
    assert not verify(SECRET, body + b" ", good)
    assert not verify(b"other-secret", body, good)
    assert not verify(SECRET, body, good.replace("sha256=", "sha1="))
    assert not verify(SECRET, body, good[:-1] + ("0" if good[-1] != "0" else "1"))
    assert not verify(SECRET, body, None) and not verify(SECRET, body, "") and not verify(b"", body, good)
    assert not verify(SECRET, body, "sha256=ünïcode")


def test_verify_uses_a_constant_time_compare():
    source = (REPO_ROOT / "src" / "ci_triage" / "service" / "signature.py").read_text(encoding="utf-8")
    assert "hmac.compare_digest" in source and "==" not in source.split("def verify")[1]


@pytest.mark.parametrize("signature", ["", "sha256=" + "0" * 64, "sha1=abc", "garbage"])
def test_unsigned_or_wrongly_signed_requests_get_401(tmp_path, signature):
    service = stub_service(tmp_path)
    with TestClient(create_app(service)) as client:
        response = post(client, payload(), signature=signature)
        assert response.status_code == 401
        assert post(client, payload(), secret=b"wrong-secret").status_code == 401
        assert post(client, b"not json at all", signature=signature).status_code == 401  # 401 before parsing
    assert service.triager.requests == []


def test_a_valid_signature_on_a_tampered_body_gets_401(tmp_path):
    with TestClient(create_app(stub_service(tmp_path))) as client:
        raw = json.dumps(payload()).encode()
        response = client.post("/webhook", content=raw.replace(b"failure", b"success"),
                               headers={"X-GitHub-Event": "workflow_run", "X-Hub-Signature-256": sign(SECRET, raw)})
        assert response.status_code == 401


def test_the_service_refuses_to_start_without_a_secret():
    with pytest.raises(SystemExit, match="GITHUB_WEBHOOK_SECRET"):
        Settings.from_env({})
    with pytest.raises(SystemExit, match="GITHUB_WRITE_TOKEN"):
        Settings.from_env({"GITHUB_WEBHOOK_SECRET": "s" * 20, "DRY_RUN": "0"})


def test_dry_run_is_the_default_and_no_secret_is_described():
    env = {"GITHUB_WEBHOOK_SECRET": "webhook-secret-value", "GITHUB_TOKEN": "read-token-value",
           "GITHUB_WRITE_TOKEN": "write-token-value", "GEMINI_API_KEY": "gemini-key-value"}
    s = Settings.from_env(env)
    assert s.dry_run and not s.show_fix
    assert Settings.from_env(env | {"SHOW_FIX": "1"}).show_fix and not Settings.from_env(env | {"SHOW_FIX": "0"}).show_fix
    assert not Settings.from_env(env | {"DRY_RUN": "0"}).dry_run
    assert Settings.from_env(env | {"DRY_RUN": "1"}).dry_run
    text = s.describe() + repr(s)
    assert not any(value in text for value in env.values())
    assert set(secret_values(env)) == set(env.values())


# -- events ---------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("event, body, reason", [
    ("push", payload(), "not workflow_run"),
    ("workflow_job", payload(), "not workflow_run"),
    ("workflow_run", payload(action="requested"), "not completed"),
    ("workflow_run", payload(action="in_progress"), "not completed"),
    ("workflow_run", payload(conclusion="success"), "not failure"),
    ("workflow_run", payload(conclusion="cancelled"), "not failure"),
    ("workflow_run", payload(conclusion="timed_out"), "not failure"),
    ("workflow_run", payload(repo="someone/else"), "not watched"),
    ("workflow_run", {"action": "completed"}, "no workflow_run"),
    ("workflow_run", payload(run_id="x"), "no usable id"),
    ("workflow_run", [1, 2], "not a JSON object"),
])
def test_everything_but_a_failed_watched_run_is_ignored_quickly(tmp_path, event, body, reason):
    service = stub_service(tmp_path)
    with TestClient(create_app(service)) as client:
        start = time.perf_counter()
        response = post(client, body, event=event)
        assert time.perf_counter() - start < 1.0
        assert response.status_code == 200 and response.json()["status"] == "ignored"
        assert reason in response.json()["reason"]
        service.worker.join()
    assert service.triager.requests == []


def test_select_keeps_the_run_attempt_and_the_delivery():
    request = select("workflow_run", payload(attempt=3), "abc")
    assert request == TriageRequest(LAB_REPO, CASE.eval_run_id, 3, CASE.eval_commit, "abc")
    assert select("workflow_run", payload(repo=LAB_REPO.upper())).repo == LAB_REPO.upper()  # case ignored


def test_ping_health_and_non_json(tmp_path):
    with TestClient(create_app(stub_service(tmp_path))) as client:
        assert post(client, {"zen": "hi"}, event="ping").json() == {"status": "pong"}
        assert client.get("/health").json() == {"status": "ok"}
        assert post(client, b"payload=%7B%7D").status_code == 400  # form-encoded: wrong content type


# -- the queue and dedupe -------------------------------------------------------------------------------------


def test_the_webhook_answers_at_once_and_triages_in_the_background(tmp_path):
    release = threading.Event()
    service = stub_service(tmp_path, StubTriager(block=release))
    with TestClient(create_app(service)) as client:
        start = time.perf_counter()
        response = post(client, payload())
        assert time.perf_counter() - start < 1.0
        assert response.status_code == 202 and response.json()["status"] == "queued"
        assert service.triager.requests == []  # still running
        release.set()
        service.worker.join()
    assert [r.run_id for r in service.triager.requests] == [CASE.eval_run_id]


def test_triages_run_one_at_a_time_in_arrival_order(tmp_path):
    release = threading.Event()
    service = stub_service(tmp_path, StubTriager(block=release))
    with TestClient(create_app(service)) as client:
        for run_id in (11, 12, 13, 14):
            assert post(client, payload(run_id=run_id)).status_code == 202
        release.set()
        service.worker.join()
    assert [r.run_id for r in service.triager.requests] == [11, 12, 13, 14]
    assert service.triager.max_running == 1


def test_a_redelivery_is_skipped_while_queued_and_after_it_was_handled(tmp_path):
    release = threading.Event()
    service = stub_service(tmp_path, StubTriager(block=release))
    with TestClient(create_app(service)) as client:
        assert post(client, payload()).json()["status"] == "queued"
        assert post(client, payload()).json()["status"] == "duplicate"  # queued or running
        release.set()
        service.worker.join()
        assert read_record(service.settings.records_dir, LAB_REPO, CASE.eval_run_id, 1).status == "ok"
        again = post(client, payload())
        assert again.status_code == 200 and again.json()["status"] == "duplicate"  # handled: its record says ok
        assert post(client, payload(attempt=2)).json()["status"] == "queued"  # a new attempt is a new triage
        service.worker.join()
    assert [(r.run_id, r.attempt) for r in service.triager.requests] == [(CASE.eval_run_id, 1), (CASE.eval_run_id, 2)]


@pytest.mark.parametrize("status, retried", [("ok", False), ("no_diagnosis", False), ("cap_reached", True),
                                             ("github_error", True), ("error", True)])
def test_only_infrastructure_failures_are_retried_on_redelivery(tmp_path, status, retried):
    service = stub_service(tmp_path, StubTriager(status=status))
    with TestClient(create_app(service)) as client:
        post(client, payload())
        service.worker.join()
        assert post(client, payload()).json()["status"] == ("queued" if retried else "duplicate")
        service.worker.join()
    assert len(service.triager.requests) == (2 if retried else 1)


def test_a_crashing_triage_does_not_stop_the_worker(tmp_path):
    class Crashing(StubTriager):
        def run(self, request, received_at=None):
            if request.run_id == 1:
                raise RuntimeError("boom")
            return super().run(request, received_at)

    service = stub_service(tmp_path, Crashing())
    with TestClient(create_app(service)) as client:
        post(client, payload(run_id=1))
        post(client, payload(run_id=2))
        service.worker.join()
    assert [r.run_id for r in service.triager.requests] == [2]


# -- the comment ----------------------------------------------------------------------------------------------

DIAGNOSIS = {
    "category": "build", "confidence": 0.85, "failing_job": "Docker image builds", "failing_step": "Build image",
    "suspect_file": "Dockerfile", "evidence": [{"source": "log", "quote": QUOTE}],
    "root_cause": "The image's base stage `builder` is pulled from Docker Hub; ping @someone <!-- x -->",
    "suggested_fix": "FROM python:3.11-slim AS builder\n```\nnested fence", "recommended_action": "fix_build",
}


def record(**kwargs) -> TriageRecord:
    base = dict(repo=LAB_REPO, run_id=42, attempt=1, head_sha="a" * 40, received_at="t", status="ok",
                decided_by="rules", rule="3", diagnosis=DIAGNOSIS, grounded_quotes=[Quote(source="log", quote=QUOTE)],
                quotes_left_out=1, github_requests=9, wall_time_s=1.234, model="gemini-3.5-flash-lite")
    return TriageRecord(**(base | kwargs))


HOLDOUT_LINE = ("In our holdout evaluation (phase B, 30 cases, log-only) this setup got the category right in 25/30 "
                "cases, the suspect file in 13/30, and the exact fix in 1/21 (the cases whose fix could be scored "
                "automatically).")


def test_the_comment_has_every_part_in_order_and_no_fix_by_default():
    text = comment_mod.render(record())
    assert text.startswith("<!-- ci-triage-agent:run-id=42 -->\n")
    parts = ["**Category:** `build`", "**Failing step:** `Build image` in job `Docker image builds`",
             "**Root cause:**", "**Evidence**", "from the log:", QUOTE, "_1 quote left out: not found verbatim",
             "#### Unverified suggestions", "**Suspect file:** `Dockerfile`", "**Recommended action:** `fix_build`",
             "_No fix is suggested: in phase B, the fix was exact in only 1 of 21 cases that could be scored._",
             "---", f"**Decided by rules** (rule 3: {RULE_NAMES['3']}).",
             "Model calls: 0 (0 attempts) · tokens in/out: 0/0 · GitHub requests: 9 · time: 1.2 s · mode: log-only",
             HOLDOUT_LINE, "automated diagnosis", "can be wrong"]
    positions = [text.index(part) for part in parts]
    assert positions == sorted(positions)
    assert "Suggested fix" not in text and "FROM python:3.11-slim" not in text and "nested fence" not in text
    assert text.count("<!-- ci-triage-agent:run-id=") == 1
    assert comment_mod.TEST_WARNING not in text  # the Dockerfile is not a test
    head, _ = text.split("#### Unverified suggestions")
    assert "Dockerfile" not in head  # the file is not shown as validated
    section = text.split("#### Unverified suggestions")[1].split("\n---\n")[0]
    assert section.rstrip().endswith(f"_{comment_mod.NO_FIX}_")  # the section ends with it


def test_with_show_fix_the_fix_is_shown_and_the_no_fix_line_is_not():
    text = comment_mod.render(record(), show_fix=True)
    parts = ["#### Unverified suggestions", "**Suspect file:** `Dockerfile`", "**Recommended action:** `fix_build`",
             "- **Suggested fix:**", "FROM python:3.11-slim AS builder", "---", HOLDOUT_LINE]
    positions = [text.index(part) for part in parts]
    assert positions == sorted(positions)
    assert comment_mod.NO_FIX not in text


def test_the_holdout_numbers_are_phase_bs():
    """The footer's numbers are the hybrid v1, Gemini, log-only rows of the tracked B3 analysis."""
    analysis = (REPO_ROOT / "results" / "b3-analysis" / "b3-analysis.md").read_text(encoding="utf-8")
    accuracy = analysis.split("### Category accuracy, log-only")[1].split("###")[0]
    row = next(line for line in accuracy.splitlines() if line.startswith("| hybrid v1, Gemini |"))
    assert row.split("|")[2].strip().startswith("25/30")
    table = analysis.split("### Localisation, fix, grounding, quote rules and Brier, log-only")[1].split("###")[0]
    header = next(line for line in table.splitlines() if line.startswith("| condition |"))
    row = next(line for line in table.splitlines() if line.startswith("| hybrid v1, Gemini |"))
    cells = dict(zip([c.strip() for c in header.split("|")], [c.strip() for c in row.split("|")]))
    assert cells["suspect file"] == "13/30" and cells["exact fix, restore-type"] == "1/21"
    assert comment_mod.HOLDOUT == {"category": (25, 30), "suspect_file": (13, 30), "exact_fix": (1, 21)}


@pytest.mark.parametrize("change, warned_hidden, warned_shown", [
    ({}, False, False),
    ({"suspect_file": "tests/test_app.py"}, True, True),
    ({"suspect_file": "api/main.py", "suggested_fix": "In tests/test_app.py, expect state."}, False, True),
    ({"suspect_file": "api/main.py", "suggested_fix": '    assert body["state"] == "running"'}, False, True),
    ({"suspect_file": "api/main.py", "suggested_fix": 'return {"status": "running"}'}, False, False),
    ({"suspect_file": None, "suggested_fix": None}, False, False),
])
def test_a_suggestion_that_changes_a_test_is_flagged(change, warned_hidden, warned_shown):
    """The suspect file is always checked; the fix only when it is shown."""
    for show_fix, warned in ((False, warned_hidden), (True, warned_shown)):
        text = comment_mod.render(record(diagnosis=DIAGNOSIS | change), show_fix=show_fix)
        assert (comment_mod.TEST_WARNING in text) is warned, show_fix
        if warned:
            assert text.index(comment_mod.TEST_WARNING) > text.index("#### Unverified suggestions")
        if warned and not show_fix:
            assert text.index(comment_mod.TEST_WARNING) < text.index(comment_mod.NO_FIX)


def test_the_no_fix_line_comes_from_the_holdout_numbers():
    assert comment_mod.NO_FIX == ("No fix is suggested: in phase B, the fix was exact in only 1 of 21 cases that "
                                  "could be scored.")


def test_the_comment_says_when_agent_v2_on_gemini_decided():
    calls = [{"tokens_in": 1000, "tokens_out": 50}, {"tokens_in": 1200, "tokens_out": 80}]
    text = comment_mod.render(record(decided_by="agent_v2", rule="7", model_calls=calls, model_attempts=3,
                                     tokens_in=2200, tokens_out=130))
    assert "**Decided by agent v2 (Gemini)**, model `gemini-3.5-flash-lite`" in text
    assert "Model calls: 2 (3 attempts) · tokens in/out: 2,200/130" in text
    assert "Decided by rules" not in text


def test_model_text_cannot_mention_anyone_fake_a_marker_or_break_a_fence():
    text = comment_mod.render(record(), show_fix=True)
    assert "@someone" not in text and "@⁠someone" in text
    assert "<!-- x -->" not in text
    body = text.split("\n", 1)[1]
    assert "<!--" not in body  # only the real marker, on the first line
    fix_block = text.split("- **Suggested fix:**\n\n", 1)[1]
    assert fix_block.startswith("````text\n") and "\n````\n" in fix_block  # a fence longer than the ``` inside


def test_no_diagnosis_no_comment():
    with pytest.raises(ValueError):
        comment_mod.render(record(diagnosis=None, status="no_diagnosis"))


def test_grounding_keeps_only_quotes_found_in_a_tool_of_their_source():
    from ci_triage.tools.models import ToolCall

    calls = [ToolCall(tool="extract_failure_block", arguments={}, output_chars=1, available=True,
                      output={"blocks": [{"text": f"10| ERROR: failed to build: {QUOTE}\n11| next"}]}),
             ToolCall(tool="get_file", arguments={}, output_chars=1, available=True, output={"content": "1| FROM x"})]
    diagnosis = Diagnosis.model_validate(DIAGNOSIS | {"evidence": [
        {"source": "log", "quote": QUOTE}, {"source": "log", "quote": "made up line"},
        {"source": "diff", "quote": "FROM x"}, {"source": "file", "quote": "FROM x"},
        {"source": "log", "quote": "10| ERROR"}]})
    kept, left_out = comment_mod.grounded(diagnosis, calls)
    # As in the grader's v1 rule, the raw text is searched too, so a quote that keeps "10| " is found.
    assert [(q.source, q.quote) for q in kept] == [("log", QUOTE), ("file", "FROM x"), ("log", "10| ERROR")]
    assert left_out == 2  # made up; and right text, but no diff tool returned it


# -- delivery: dry run and posting ----------------------------------------------------------------------------

API = f"https://api.github.com/repos/{LAB_REPO}"


def routes(pull_requests=(), existing=()):
    run = {"id": 42, "head_sha": "a" * 40, "pull_requests": [{"number": n} for n in pull_requests]}
    target = f"{API}/issues/{pull_requests[0]}/comments" if pull_requests else f"{API}/commits/{'a' * 40}/comments"
    return {f"{API}/actions/runs/42": json_response(run),
            f"{target}?per_page=100": json_response([{"body": body} for body in existing]),
            ("POST", target): Response(201, {}, b'{"html_url": "https://github.com/x/1#c"}', "")}, target


def test_the_dry_run_prints_the_comment_and_sends_nothing():
    table, _ = routes()
    read, printed = RoutedTransport(table), []
    poster = Poster(GitHubClient("read-token-for-tests", transport=read), None, dry_run=True, out=printed.append)
    result = poster.deliver(LAB_REPO, 42, "THE COMMENT\n")
    assert (result.action, result.target, result.reason) == \
        ("printed", f"commit {'a' * 40}", "DRY_RUN=1: printed, not posted")
    assert printed and "THE COMMENT" in printed[0] and f"would comment on commit {'a' * 40}" in printed[0]
    assert read.posts == [] and [url for url, _ in read.sent] == [f"{API}/actions/runs/42"]


def two_targets(pr_post: int = 201, commit_post: int = 201, pr_list: int = 200):
    run = {"id": 42, "head_sha": "a" * 40, "pull_requests": [{"number": 7}]}
    pr, commit = f"{API}/issues/7/comments", f"{API}/commits/{'a' * 40}/comments"
    table = {f"{API}/actions/runs/42": json_response(run),
             f"{pr}?per_page=100": json_response([], status=pr_list),
             f"{commit}?per_page=100": json_response([]),
             ("POST", pr): Response(pr_post, {}, b'{"html_url": "https://github.com/x/pr#c"}', ""),
             ("POST", commit): Response(commit_post, {}, b'{"html_url": "https://github.com/x/commit#c"}', "")}
    read, write = RoutedTransport(table), RoutedTransport(table)
    poster = Poster(GitHubClient("read-token-for-tests", transport=read),
                    GitHubClient("write-token-for-tests", transport=write), dry_run=False)
    return poster, read, write, pr, commit


def test_posting_tries_the_pull_request_first():
    poster, read, write, pr, _ = two_targets()
    result = poster.deliver(LAB_REPO, 42, "body\n")
    assert (result.action, result.target, result.url) == ("posted", "pull request #7", "https://github.com/x/pr#c")
    assert write.posts == [(pr, {"body": "body\n"})]
    assert read.posts == []  # the read token never posts
    assert all(h["Authorization"] == "Bearer write-token-for-tests" for _, h in write.sent)


@pytest.mark.parametrize("refusal", [403, 404, 422])
def test_a_refused_pull_request_falls_back_to_the_commit(refusal):
    poster, _, write, pr, commit = two_targets(pr_post=refusal)
    result = poster.deliver(LAB_REPO, 42, "body\n")
    assert (result.action, result.target) == ("posted", f"commit {'a' * 40}")
    assert [url for url, _ in write.posts] == [pr, commit]
    assert result.attempts == [f"pull request #7: HTTP {refusal}", f"commit {'a' * 40}: posted"]


def test_a_403_on_the_commit_comment_is_recorded_as_not_posted_permission():
    poster, _, write, pr, commit = two_targets(pr_post=403, commit_post=403)
    result = poster.deliver(LAB_REPO, 42, "body\n")
    assert (result.action, result.reason) == ("not_posted", "permission")
    assert [url for url, _ in write.posts] == [pr, commit]  # one POST each, nothing retried
    table, target = routes()
    table[("POST", target)] = Response(403, {}, b'{"message": "Resource not accessible"}', "")
    write = RoutedTransport(table)
    result = Poster(GitHubClient("r", transport=RoutedTransport(table)), GitHubClient("w", transport=write),
                    False).deliver(LAB_REPO, 42, "x")  # no pull request: the commit only
    assert (result.action, result.reason, result.target) == ("not_posted", "permission", f"commit {'a' * 40}")
    assert len(write.posts) == 1


def test_a_403_reading_the_pull_requests_comments_also_falls_back():
    poster, _, write, _, commit = two_targets(pr_list=403)
    result = poster.deliver(LAB_REPO, 42, "body\n")
    assert result.action == "posted" and [url for url, _ in write.posts] == [commit]


def test_a_failure_that_may_have_posted_does_not_fall_back():
    poster, _, write, pr, _ = two_targets(pr_post=502)
    result = poster.deliver(LAB_REPO, 42, "body\n")
    assert result.action == "failed" and "502" in result.reason and result.target == "pull request #7"
    assert [url for url, _ in write.posts] == [pr]


def test_posting_never_comments_twice():
    table, target = routes(existing=("hello", "<!-- ci-triage-agent:run-id=42 -->\nold"))
    write = RoutedTransport(table)
    poster = Poster(GitHubClient("r", transport=RoutedTransport(table)), GitHubClient("w", transport=write), False)
    result = poster.deliver(LAB_REPO, 42, "new\n")
    assert result.action == "skipped" and result.target == f"commit {'a' * 40}" and write.posts == []
    table, target = routes(existing=("<!-- ci-triage-agent:run-id=421 -->",))  # another run's marker
    write = RoutedTransport(table)
    assert Poster(GitHubClient("r", transport=RoutedTransport(table)), GitHubClient("w", transport=write),
                  False).deliver(LAB_REPO, 42, "new\n").action == "posted"
    assert len(write.posts) == 1


def test_a_permission_refusal_keeps_the_local_record(tmp_path):
    table, target = routes()
    table[("POST", target)] = Response(403, {}, b"{}", "")
    poster = Poster(GitHubClient("r", transport=RoutedTransport(table)),
                    GitHubClient("w", transport=RoutedTransport(table)), dry_run=False)
    service = stub_service(tmp_path, StubTriager(diagnosis=DIAGNOSIS), poster)
    service.handle(TriageRequest(LAB_REPO, 42, 1, "a" * 40, None))
    rec = read_record(service.settings.records_dir, LAB_REPO, 42, 1)
    assert (rec.status, rec.post.action, rec.post.reason) == ("ok", "not_posted", "permission")
    assert rec.comment and rec.diagnosis


def test_posting_needs_the_write_token():
    with pytest.raises(ValueError, match="GITHUB_WRITE_TOKEN"):
        Poster(GitHubClient("r", transport=RoutedTransport({})), None, dry_run=False)


# -- records --------------------------------------------------------------------------------------------------


def test_records_hold_no_secret(tmp_path):
    secret = "ghp_" + "S" * 30
    rec = record(errors=[f"something echoed {secret}"], comment=f"x {secret}")
    path = write_record(tmp_path, rec, secrets=[secret])
    text = path.read_text(encoding="utf-8")
    assert secret not in text and "<redacted>" in text
    assert path == tmp_path / "Yassine-Elkesraoui__ci-triage-lab" / "run-42-attempt-1.json"
    assert read_record(tmp_path, LAB_REPO, 42, 1).run_id == 42


# -- end to end on the recorded inj-086 responses -------------------------------------------------------------


def cassette_service(tmp_path, hybrid, printed):
    cassette = CassetteTransport(DATA / f"{CASE_ID}.json")
    triager = Triager(hybrid, lambda: GitHubClient("read-token-for-tests", transport=cassette), V2)
    poster = Poster(GitHubClient("read-token-for-tests", transport=cassette), None, dry_run=True, out=printed.append)
    return Service(settings(tmp_path), triager, poster), cassette


def scripted_agent(answers, ledger: CallLedger | None = None) -> ToolAgentV2:
    client = FakeClient(script=list(answers), backend="gemini", requested_model="gemini-3.5-flash-lite")
    caller = ModelCaller(client, temperature=0.0, max_output_tokens=V2.config.generation.max_output_tokens,
                         retry=V2.config.retry, context_tokens=V2.config.context.context_tokens, sleep=lambda _: None,
                         secrets=[], ledger=ledger, no_retry=no_retry_rule(V2))
    return ToolAgentV2(caller, V2)


class Rule7:
    """Rules that always fall back, to send the case to agent v2."""

    def predict(self, case_view, toolkit):
        toolkit.call("get_jobs", {"run_id": case_view.run_id})
        return Diagnosis.model_validate(DIAGNOSIS | {"category": "real_regression", "recommended_action": "fix_code",
                                                     "root_cause": f"Rule 7 ({RULE_NAMES['7']}): nothing matched."})


def test_end_to_end_rules_decide_and_the_dry_run_prints(tmp_path):
    printed = []
    hybrid = HybridPredictor(scripted_agent([]))  # the agent must not be called: rule 3 fires on inj-086
    service, cassette = cassette_service(tmp_path, hybrid, printed)
    with TestClient(create_app(service)) as client:
        assert post(client, payload()).status_code == 202
        service.worker.join()
    assert cassette.misses == []
    rec = read_record(service.settings.records_dir, LAB_REPO, CASE.eval_run_id, 1)
    assert (rec.status, rec.decided_by, rec.rule, rec.mode) == ("ok", "rules", "3", "log-only")
    assert rec.model_calls == [] and rec.tokens_in == 0 and rec.github_requests > 0
    assert rec.post.action == "printed" and rec.post.target == f"commit {CASE.eval_commit}"
    assert rec.diagnosis["category"] == "build" and rec.comment and printed == [printed[0]]
    assert "Decided by rules** (rule 3" in rec.comment and rec.comment in printed[0]
    assert "Suggested fix" not in rec.comment and comment_mod.NO_FIX in rec.comment
    assert {call["tool"] for call in rec.tool_calls} >= {"get_run", "get_jobs", "extract_failure_block"}
    assert "get_commit" not in {c["tool"] for c in rec.tool_calls if c["available"]}  # log-only
    assert "read-token-for-tests" not in (service.settings.records_dir / "Yassine-Elkesraoui__ci-triage-lab" /
                                          f"run-{CASE.eval_run_id}-attempt-1.json").read_text(encoding="utf-8")


def test_end_to_end_agent_v2_decides_on_rule_7(tmp_path):
    answer = DIAGNOSIS | {"evidence": [{"source": "log", "quote": QUOTE}, {"source": "log", "quote": "invented"}],
                          "root_cause": "The Dockerfile's base stage does not exist on Docker Hub."}
    printed = []
    hybrid = HybridPredictor(scripted_agent([FakeTurn.calling((SUBMIT, answer))]), rules=Rule7())
    service, cassette = cassette_service(tmp_path, hybrid, printed)
    with TestClient(create_app(service)) as client:
        post(client, payload())
        service.worker.join()
    assert cassette.misses == []
    rec = read_record(service.settings.records_dir, LAB_REPO, CASE.eval_run_id, 1)
    assert (rec.status, rec.decided_by, rec.rule, rec.agent_status) == ("ok", "agent_v2", "7", "ok")
    assert len(rec.model_calls) == 1 and rec.model_attempts == 1 and rec.tokens_in > 0
    assert rec.model == "gemini-3.5-flash-lite"
    assert [q.quote for q in rec.grounded_quotes] == [QUOTE] and rec.quotes_left_out == 1
    assert "**Decided by agent v2 (Gemini)**" in rec.comment and "Model calls: 1 (1 attempts)" in rec.comment
    assert rec.diagnosis["suggested_fix"] == answer["suggested_fix"]  # the record stores the fix ...
    assert "FROM python:3.11-slim" not in rec.comment and "Suggested fix" not in rec.comment  # ... the comment hides it
    assert comment_mod.NO_FIX in rec.comment
    assert rec.config == {"agent_config_sha256": V2.sha256, "agent_prompt_sha256": V2.prompt.sha256}


def test_the_daily_cap_stops_the_agent_and_no_comment_is_made(tmp_path):
    ledger = CallLedger(tmp_path / "ledger.json", "gemini-3.5-flash-lite", cap=0)
    printed = []
    service, _ = cassette_service(tmp_path, HybridPredictor(scripted_agent([], ledger), rules=Rule7()), printed)
    with TestClient(create_app(service)) as client:
        post(client, payload())
        service.worker.join()
    rec = read_record(service.settings.records_dir, LAB_REPO, CASE.eval_run_id, 1)
    assert rec.status == "cap_reached" and "daily cap" in rec.errors[0]
    assert rec.comment is None and rec.post.action == "none" and printed == []


# -- the frozen settings, and the import rule ---------------------------------------------------------------


def test_the_gemini_caller_is_agent_runs_own(tmp_path):
    from ci_triage.evaluation.agent_run import make_agent_caller

    fake = FakeClient(script=[], backend="gemini", requested_model=V2.config.gemini.model)
    ours = gemini_caller(V2, tmp_path / "llm_call_ledger.json", client=fake)
    theirs = make_agent_caller(fake, V2, tmp_path)
    for name in ("temperature", "max_output_tokens", "retry", "context_tokens", "no_retry"):
        assert getattr(ours, name) == getattr(theirs, name), name
    assert ours.pacer.interval == theirs.pacer.interval == 6.0  # 10 per minute
    assert (ours.ledger.path, ours.ledger.model, ours.ledger.cap) == (theirs.ledger.path, theirs.ledger.model, 450)


def test_the_service_ledger_is_the_runners_ledger():
    from ci_triage.evaluation.llm_run import LEDGER_FILE
    from ci_triage.labpaths import RESULTS_DIR
    from ci_triage.service.settings import LEDGER_FILE as SERVICE_LEDGER

    assert SERVICE_LEDGER == RESULTS_DIR / LEDGER_FILE


def test_service_modules_do_not_import_evaluation():
    for path in (REPO_ROOT / "src" / "ci_triage" / "service").glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else \
                [node.module or ""] if isinstance(node, ast.ImportFrom) else []
            assert not any(name.startswith("ci_triage.evaluation") for name in names), (path.name, names)


def test_the_service_writes_its_console_in_utf8():
    import io

    from ci_triage.service.__main__ import utf8_console

    raw = io.BytesIO()
    stream = io.TextIOWrapper(raw, encoding="cp1252", newline="\n")
    utf8_console(stream)
    stream.write("tokens in/out: 1/2 · time: 1 s · \u2060@\n")
    stream.flush()
    assert raw.getvalue().decode("utf-8") == "tokens in/out: 1/2 · time: 1 s · \u2060@\n"
