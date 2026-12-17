"""The live source on recorded GitHub responses (``tests/data/live/inj-086.json``), against the replay of the same case.

The recording was made once from the real API by ``scripts/record_live_fixtures.py``. Here the network is
blocked, and every request must be one the recording holds. C1's parity check (``scripts/c1_parity.py``,
``reports/c1-parity.md``) runs the same comparison on six cases against the live API, by hand.
"""

import ast
import json
import subprocess
import sys
from pathlib import Path

import pytest
from conftest import ALL_CASES, LAB
from live_cassette import CASE_ID, DATA, CassetteTransport, exercise, forbid_network
from test_leak import _report, leaks

from ci_triage.github_source import GitHubSource
from ci_triage.live import LAB_REPO, GitHubClient, LiveSource
from ci_triage.replay import ReplaySource
from ci_triage.replay.redaction import REDACTED

CASE = next(case for case in ALL_CASES if case.case_id == CASE_ID)
RECORDING = DATA / f"{CASE_ID}.json"
TOKEN = "test-token-0000-wxyz"

# What the recording shows differently from the replay, and why (the parity report gives the same reasons):
EXPECTED_DIFFERENCES = {
    # README.md: the replay serves the application's README (redaction rule 6); the live source refuses it.
    # CLAUDE.md: the replay serves it; the live source refuses it (C2 decision 5).
    'get_file {"path": ""}',
    # The recorded run listing is today's newest runs, none before this case's run, so in full mode neither the
    # bundle nor the rules find a baseline: no diff (parity report, pass B).
    "bundle full",
    "rules full",
}


@pytest.fixture(autouse=True)
def _offline(monkeypatch):
    forbid_network(monkeypatch)


@pytest.fixture
def cassette():
    return CassetteTransport(RECORDING)


@pytest.fixture
def live(cassette):
    return LiveSource(LAB_REPO, CASE.eval_run_id, GitHubClient(TOKEN, transport=cassette))


def _exercise(source, cassette=None):
    meta = (cassette or CassetteTransport(RECORDING)).meta
    return exercise(source, CASE.eval_run_id, meta["baseline_commit"], meta["changed"])


def test_implements_the_protocol(live):
    assert isinstance(live, GitHubSource)
    assert live.target == CASE.target


def test_the_recording_is_for_this_case_and_holds_no_secret():
    meta = CassetteTransport(RECORDING).meta
    replay = ReplaySource(CASE, LAB)
    assert (meta["case"], meta["run_id"], meta["baseline_commit"]) == (CASE_ID, CASE.eval_run_id, replay.baseline_commit)
    text = RECORDING.read_text(encoding="utf-8")
    assert "Authorization" not in text and "Bearer" not in text and "sig=" not in text


def test_every_request_is_in_the_recording(live, cassette):
    _exercise(live, cassette)
    assert cassette.misses == []
    hosts = {url.split("/")[2] for url, _ in cassette.sent}
    assert hosts == {"api.github.com", "blob.example.invalid"}


def test_the_token_goes_only_to_the_api_host(live, cassette):
    _exercise(live, cassette)
    for url, headers in cassette.sent:
        on_api = url.startswith("https://api.github.com/")
        assert ("Authorization" in headers) == on_api, url


def test_live_matches_the_replay_except_where_expected(live, cassette):
    live_out = _exercise(live, cassette)
    replay_out = _exercise(ReplaySource(CASE, LAB), cassette)
    assert live_out.keys() == replay_out.keys()
    differing = {key for key in live_out if live_out[key] != replay_out[key]}
    assert differing == EXPECTED_DIFFERENCES
    replay_root = {entry["name"] for entry in replay_out['get_file {"path": ""}']["entries"]}
    live_root = {entry["name"] for entry in live_out['get_file {"path": ""}']["entries"]}
    assert replay_root - live_root == {"README.md", "CLAUDE.md"} and live_root <= replay_root
    assert "no earlier successful run found" in live_out["bundle full"]


def test_paging_a_log_costs_one_request(live, cassette):
    from ci_triage.tools import Toolkit

    toolkit = Toolkit(live)
    job = next(j for j in toolkit.call("get_jobs", {"run_id": CASE.eval_run_id}).jobs if j.conclusion == "failure")
    before = len(cassette.sent)
    pages = [toolkit.call("get_job_log", {"job_id": job.id, "offset": n, "max_lines": 20}) for n in (0, 20, 40)]
    assert all(page.available for page in pages)
    assert len(cassette.sent) - before == 2  # the redirect and the blob, once
    assert cassette.misses == []


def test_run_titles_and_commit_messages_are_redacted(live, cassette):
    run = live.get_run(CASE.eval_run_id)
    assert run["display_title"] == REDACTED and run["head_commit"]["message"] == REDACTED
    assert "author" not in run["head_commit"]
    assert live.get_commit("HEAD")["message"] == REDACTED
    raw = cassette.responses[f"https://api.github.com/repos/{LAB_REPO}/actions/runs/{CASE.eval_run_id}"]["body"]
    assert json.loads(raw)["display_title"].startswith("Update ")  # the raw title names the changed file


def test_nothing_served_leaks_a_label_or_the_lab(live, cassette):
    outputs = list(_exercise(live, cassette).items())
    outputs.append(("list_runs (raw source output)", live.list_runs(limit=100)))
    found = leaks(outputs)
    assert not found, f"{len(found)} leak(s):\n{_report(found)}"
    raw = [(i["url"], i.get("body", "")) for i in cassette.responses.values()]
    assert leaks(raw), "the recording itself names the lab, so the check above is not vacuous"


def test_live_modules_do_not_import_evaluation():
    root = Path(__file__).resolve().parents[1] / "src" / "ci_triage" / "live"
    for path in root.glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else \
                [node.module or ""] if isinstance(node, ast.ImportFrom) else []
            assert not any(name.startswith("ci_triage.evaluation") for name in names), (path.name, names)
    out = subprocess.run([sys.executable, "-c", "import sys, ci_triage.live, ci_triage.live.evidence; "
                          "print([m for m in sys.modules if m.startswith('ci_triage.evaluation')])"],
                         capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "[]"
