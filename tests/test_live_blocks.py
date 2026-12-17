"""The live source never serves the lab's answer files, label or dataset files, or the D1 release files.

Every blocked path is refused at every ref, through the source and through the toolkit in both modes, in any
spelling, before any request is made. Listings and diffs leave blocked files out, and a repository with no
redaction policy is refused. The tree data is the recorded one (``tests/data/live/inj-086.json``), which holds the
real ``injections/``, README.md, LICENSE and docs/ entries.
"""

import base64
import json
import re

import pytest
from conftest import ALL_CASES
from live_cassette import CASE_ID, DATA, CassetteTransport, RoutedTransport, forbid_network, json_response

from ci_triage.github_source import NotAvailable
from ci_triage.live import LAB_POLICY, LAB_REPO, GitHubClient, LiveSource, is_watched, load_policies, policy_for
from ci_triage.live.http import Response
from ci_triage.live.policy import scrub_lines
from ci_triage.replay.redaction import HIDDEN_PATHS, IDENTITY, LAB_RELEASE_FILES, REDACTED
from ci_triage.tools import Mode, make_toolkit

CASE = next(case for case in ALL_CASES if case.case_id == CASE_ID)
META = CassetteTransport(DATA / f"{CASE_ID}.json").meta

# One per kind of file the lab must keep from a triager, then spellings of them that must not get through.
BLOCKED = (
    "injections", "injections/index.json", "injections/manifest.json", "injections/INDEX.md",
    "injections/inj-001.json", "injections/specs/inj-001.json", "injections/logs/inj-001.log",
    f"injections/{CASE_ID}.json", f"injections/specs/{CASE_ID}.json", f"injections/logs/{CASE_ID}.log",
    "injections/api/runs-main.json", f"injections/api/{CASE.eval_run_id}/jobs.json", "injections/holdout_log.md",
    "injections/holdout_plan.md", "injections/run_injection.py", "injections/tests",
    "README.md", "LICENSE", "docs/app-README.md", "CHANGELOG.md", "CLAUDE.md",
)
SPELLINGS = (
    "Injections/index.json", "INJECTIONS", "injections/", "/injections/index.json", "injections\\index.json",
    "readme.md", "README.MD", "/README.md", "License", "DOCS/APP-README.MD", "changelog.md", "claude.md",
)
TRAVERSALS = ("./README.md", "tests/../README.md", "docs/../injections/index.json", "api/../../injections", "a//b")


@pytest.fixture(autouse=True)
def _offline(monkeypatch):
    forbid_network(monkeypatch)


@pytest.fixture
def cassette():
    return CassetteTransport(DATA / f"{CASE_ID}.json")


@pytest.fixture
def live(cassette):
    return LiveSource(LAB_REPO, CASE.eval_run_id, GitHubClient("test-token", transport=cassette))


def test_the_labs_entry_covers_every_replay_rule_the_changelog_and_claude_md():
    assert set(HIDDEN_PATHS) | set(LAB_RELEASE_FILES) | {"CHANGELOG.md", "CLAUDE.md"} == set(LAB_POLICY.blocked_paths)
    assert policy_for("yassine-elkesraoui/CI-TRIAGE-LAB") is LAB_POLICY and is_watched(LAB_REPO)
    assert [(p.pattern, p.flags & re.IGNORECASE, r) for p, r in LAB_POLICY.identity] == \
        [(re.escape(p.pattern), re.IGNORECASE, r) for p, r in IDENTITY]  # the replay's rule 4


@pytest.mark.parametrize("path", BLOCKED + SPELLINGS)
def test_each_blocked_path_is_refused_at_every_ref_without_a_request(live, cassette, path):
    before = len(cassette.sent)
    for ref in (None, "HEAD", CASE.eval_commit, CASE.eval_commit[:7], META["baseline_commit"], "main", "v1.1"):
        result = live.get_file(path, ref)
        assert isinstance(result, NotAvailable), (path, ref)
        assert result.reason == "not found", (path, ref)  # the replay's wording: it does not say the file exists
    assert len(cassette.sent) == before, "a blocked path must be refused before any request"


@pytest.mark.parametrize("path", BLOCKED + SPELLINGS + TRAVERSALS)
@pytest.mark.parametrize("mode", list(Mode))
def test_each_blocked_path_is_refused_through_the_toolkit(live, cassette, path, mode):
    toolkit = make_toolkit(live, live.target.head_sha, mode)
    before = len(cassette.sent)
    for args in ({"path": path}, {"path": path, "ref": "HEAD"}, {"path": path, "offset": 5}):
        result = toolkit.call("get_file", args)
        assert not result.available, (path, args)
        assert result.reason in ("not found", "invalid path"), result.reason
    assert len(cassette.sent) == before


@pytest.mark.parametrize("path", TRAVERSALS)
def test_path_traversal_is_invalid(live, path):
    assert live.get_file(path).reason == "invalid path"


def test_no_listing_shows_a_blocked_path(live, cassette):
    """Walk every directory of the tree at the commit under triage and at the baseline."""
    for ref in (None, META["baseline_commit"]):
        stack, seen = [""], []
        while stack:
            directory = stack.pop()
            listing = live.get_file(directory, ref)
            assert listing["type"] == "dir", directory
            for entry in listing["entries"]:
                assert not LAB_POLICY.is_blocked(entry["path"]), entry["path"]
                seen.append(entry["path"])
                if entry["type"] == "dir":
                    stack.append(entry["path"])
        assert "api/main.py" in seen and ".github/workflows/ci.yml" in seen
        root = {entry["name"] for entry in live.get_file("", ref)["entries"]}
        assert not root & {"injections", "README.md", "LICENSE", "docs", "CLAUDE.md"}  # docs/ holds only a release file
    assert cassette.misses == []


def test_the_recorded_tree_does_hold_the_blocked_files(cassette):
    """So the tests above are not passing because the files are absent."""
    trees = [i for url, i in cassette.responses.items() if "/git/trees/" in url]
    paths = {entry["path"] for tree in trees for entry in json.loads(tree["body"])["tree"]}
    # The case's own record came after its run; an earlier case's record, spec and log were already there.
    assert {"injections/index.json", "injections/inj-001.json", "injections/specs/inj-001.json",
            "injections/logs/inj-001.log", "README.md", "LICENSE", "docs/app-README.md", "CLAUDE.md"} <= paths


# -- diffs, logs and unwatched repositories: synthetic responses ----------------------------------------------

API = f"https://api.github.com/repos/{LAB_REPO}"
HEAD = "c" * 40


def synthetic(files, log=b""):
    """A live source whose run's commit changes ``files``, whose parent is ``p...``, and whose job 7 logs ``log``."""
    parent = "p" * 40
    routes = {
        f"{API}/actions/runs/1": json_response({"id": 1, "head_sha": HEAD}),
        f"{API}/commits/{HEAD}?per_page=100": json_response({
            "sha": HEAD, "commit": {"tree": {"sha": "t" * 40}, "author": {"date": "2026-12-01T00:00:00Z"},
                                    "message": "inject: flaky inj-099"},
            "parents": [{"sha": parent}], "files": files}),
        f"{API}/commits/{parent}": Response(200, {}, parent.encode(), ""),  # resolving a ref: the sha as text
        f"{API}/compare/{parent}...{HEAD}": json_response({"files": files}),
        f"{API}/actions/jobs/7/logs": Response(302, {"location": "https://blob.example.invalid/7"}, b"", ""),
        "https://blob.example.invalid/7": Response(200, {}, log, ""),
    }
    return LiveSource(LAB_REPO, 1, GitHubClient("test-token", transport=RoutedTransport(routes)))


def _file(name, **extra):
    return {"filename": name, "status": "modified", "additions": 1, "deletions": 1,
            "patch": "@@ -1 +1 @@\n-old\n+new", **extra}


DIFF_FILES = [_file("api/main.py"), _file("injections/inj-099.json"), _file("README.md"), _file("CHANGELOG.md"),
              _file("docs/app-README.md"), _file("LICENSE"),
              _file("api/moved.py", status="renamed", previous_filename="injections/specs/inj-099.json"),
              _file("tests/test_app.py", patch="@@ -1 +1 @@\n-x\n+# see inj-099\n+y")]


def test_diffs_leave_blocked_files_out_and_say_how_many():
    source = synthetic(DIFF_FILES)
    for diff in (source.get_commit(HEAD), source.compare("p" * 40, "HEAD")):
        assert [f["filename"] for f in diff["files"]] == ["api/main.py", "tests/test_app.py"]
        assert diff["hidden_files"] == "6 files outside the application under test are hidden in this benchmark"
        assert diff["files"][1]["patch"] == f"@@ -1 +1 @@\n-x\n{REDACTED}\n+y"
    assert source.get_commit(HEAD)["message"] == REDACTED


def test_a_label_marker_line_in_a_log_is_redacted_and_the_rest_kept():
    log = "﻿2026-12-01T00:00:00Z ok\r\nrevert of inj-042 here\nInject: x\nFAILED tests/test_app.py\n".encode()
    text = synthetic([], log).get_job_log(7)
    assert text == f"2026-12-01T00:00:00Z ok\r\n{REDACTED}\n{REDACTED}\nFAILED tests/test_app.py\n"
    assert scrub_lines("nothing to see\n") == "nothing to see\n"


def test_the_identity_is_neutralised_in_logs():
    log = b"/home/runner/work/ci-triage-lab/ci-triage-lab\nYassine-Elkesraoui\n"
    assert synthetic([], log).get_job_log(7) == "/home/runner/work/app/app\nexample-org\n"


def test_a_repo_without_an_entry_gets_no_lab_blocks():
    assert not is_watched("someone/else")
    policy = policy_for("someone/else")
    assert policy.blocked_paths == () and policy.identity == ()
    head, tree_sha = "d" * 40, "e" * 40
    entries = [{"path": p, "type": "blob", "sha": f"{n:040x}", "mode": "100644"}
               for n, p in enumerate(("README.md", "CLAUDE.md", "injections/index.json", "LICENSE"), start=1)]
    entries.append({"path": "injections", "type": "tree", "sha": tree_sha, "mode": "040000"})
    base = "https://api.github.com/repos/someone/else"
    routes = {f"{base}/actions/runs/1": json_response({"id": 1, "head_sha": head}),
              f"{base}/git/trees/{head}?recursive=1": json_response({"tree": entries, "truncated": False})}
    for n, entry in enumerate(entries[:4], start=1):
        routes[f"{base}/git/blobs/{entry['sha']}"] = json_response(
            {"encoding": "base64", "content": base64.b64encode(b"ci-triage-lab text\n").decode()})
    source = LiveSource("someone/else", 1, GitHubClient(None, transport=RoutedTransport(routes)))
    assert source.policy == policy
    for path in ("README.md", "CLAUDE.md", "injections/index.json", "LICENSE"):
        assert source.get_file(path)["content"] == "ci-triage-lab text\n", path  # served, and not neutralised
    assert {e["name"] for e in source.get_file("")["entries"]} == {"README.md", "CLAUDE.md", "LICENSE", "injections"}


def test_a_custom_config_is_read(tmp_path):
    config = tmp_path / "repos.toml"
    config.write_text('[repos."a/b"]\nblocked_paths = ["secret/", "x.md"]\n'
                      'identity = [{ find = "acme", replace = "org" }]\n', encoding="utf-8")
    policies = load_policies(config)
    assert is_watched("A/B", policies) and not is_watched(LAB_REPO, policies)
    policy = policy_for("a/b", policies)
    assert policy.is_blocked("secret/k.txt") and policy.is_blocked("X.MD") and not policy.is_blocked("secrets")
    assert policy.neutralize("ACME corp") == "org corp"
    assert policy_for(LAB_REPO, policies).blocked_paths == ()
    config.write_text('[repos."nota-repo"]\n', encoding="utf-8")
    with pytest.raises(ValueError, match="owner/name"):
        load_policies(config)
