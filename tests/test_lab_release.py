"""Redaction rule 6 (phase B, v3 replay change): the lab's own release files are served as v1.0 saw them.

The lab's v1.0 release commit (``LAB_RELEASE``) replaced the application's README.md with the dataset README and
added LICENSE and docs/app-README.md. Every v1.0 eval commit predates it; every v1.1 (holdout) commit descends
from it. Without rule 6 the holdout cases would be served the dataset README (category table, case ids) and a
LICENSE naming the lab's owner, which no v1.0 case ever saw. See docs/preregistration/phase-b-deviations.md.

What is checked here:

- the classification: every path outside injections/ that differs between the last v1.0 eval tree and a holdout
  eval tree, other than the case's injected change, is either a lab release file or requirements.txt, an app
  file whose only difference is the last v1.0 case's own injected pin (reverted after it);
- v1.0 is untouched by construction: no commit in any v1.0 case's scope descends from the release, so rule 6
  never applies to them (and tests/data/replay_v1_0.json, test_same_commit_reruns, pins their output);
- at every holdout commit in scope, every path is served exactly as at the last v1.0 eval commit, but for the
  case's injected file and requirements.txt: README.md is the application's README, LICENSE and docs/ are not
  found, in both modes;
- the served tree reproduces git's own listing where rule 6 changes nothing, and a scope that straddles the
  release, or changes a release file, is refused rather than served inexactly.
"""

from __future__ import annotations

import dataclasses

import pytest
from conftest import CASES, HOLDOUT_CASES, LAB

from ci_triage.github_source import NotAvailable
from ci_triage.replay import ReplaySource
from ci_triage.replay.redaction import LAB_RELEASE, LAB_RELEASE_FILES
from ci_triage.replay.source import ls_released
from ci_triage.tools import Mode, make_toolkit

GIT = LAB.git
RELEASE_PARENT = GIT.commit_header(LAB_RELEASE)[1][0]
# The v1.0 case whose eval commit every other v1.0 eval commit is an ancestor of (inj-060).
LAST_V1_0 = next(c for c in CASES if all(GIT.is_ancestor(o.eval_commit, c.eval_commit) for o in CASES))
APP_DIFFERENCE = "requirements.txt"  # the last v1.0 case's own injected change, reverted after it
needs_holdout = pytest.mark.skipif(not HOLDOUT_CASES, reason="the lab is v1.0: no holdout")


def _changed(base: str, head: str) -> dict[str, str]:
    """path -> status letter, outside injections/."""
    out = GIT.text("diff-tree", "-r", "--no-renames", "--name-status", base, head, "--", ".", ":(exclude)injections")
    return {path: status for status, path in (line.split("\t", 1) for line in out.splitlines())}


def _scope(source: ReplaySource, case) -> list[str]:
    return [*GIT.rev_list(f"{GIT.commit_header(case.injection_commit)[1][0]}..{case.eval_commit}"),
            source.baseline_commit]


def _release_entries(sha: str) -> set:
    return {entry for entry in GIT.ls_tree_all(sha) if entry[3] in LAB_RELEASE_FILES}


def _served_tree(source: ReplaySource, ref: str | None = None, path: str = "") -> dict[str, object]:
    """Every path the replay serves at ``ref``, walked through get_file listings: path -> get_file output."""
    listing = source.get_file(path, ref)
    out: dict[str, object] = {path: listing}
    for entry in listing["entries"]:
        if entry["type"] == "dir":
            out.update(_served_tree(source, ref, entry["path"]))
        else:
            out[entry["path"]] = source.get_file(entry["path"], ref)
    return out


# -- the classification ---------------------------------------------------------------------------------------


def test_release_files_are_what_the_release_commit_changed_outside_injections():
    assert _changed(RELEASE_PARENT, LAB_RELEASE) == {"README.md": "M", "LICENSE": "A", "docs/app-README.md": "A"}
    assert set(LAB_RELEASE_FILES) == set(_changed(RELEASE_PARENT, LAB_RELEASE))
    # docs/app-README.md is the application's README, moved: the file rule 6 serves as README.md
    assert GIT.ls_tree(LAB_RELEASE, "docs/app-README.md")[0][2] == GIT.ls_tree(RELEASE_PARENT, "README.md")[0][2]


def test_last_v1_0_eval_commit_and_its_own_change():
    assert LAST_V1_0.case_id == "inj-060"
    assert GIT.is_ancestor(LAST_V1_0.eval_commit, LAB_RELEASE)
    assert _changed(GIT.commit_header(LAST_V1_0.injection_commit)[1][0], LAST_V1_0.eval_commit) == {APP_DIFFERENCE: "M"}


@needs_holdout
def test_every_tree_difference_from_v1_0_is_classified(holdout_case):
    """Outside injections/ and the case's injected change, a holdout eval tree differs from the last v1.0 eval tree
    only in the lab release files and in requirements.txt, where it holds the version before inj-060's pin."""
    case = holdout_case
    parent = GIT.commit_header(case.injection_commit)[1][0]
    injected = _changed(parent, case.eval_commit)
    assert len(injected) == 1  # one injected change per case
    differing = {path for path in _changed(LAST_V1_0.eval_commit, case.eval_commit) if path not in injected}
    differing |= {path for path in _changed(LAST_V1_0.eval_commit, parent) if path in injected}
    assert differing == set(LAB_RELEASE_FILES) | {APP_DIFFERENCE}
    before_pin = GIT.commit_header(LAST_V1_0.injection_commit)[1][0]
    assert GIT.ls_tree(parent, APP_DIFFERENCE) == GIT.ls_tree(before_pin, APP_DIFFERENCE)


# -- which side of the release each scope is on ---------------------------------------------------------------


def test_no_v1_0_scope_reaches_the_release(case):
    """Rule 6 never applies to a v1.0 case: no commit in its scope descends from the release, and each has the
    release files as the release's parent has them (the application's README; no LICENSE, no docs/)."""
    source = ReplaySource(case, LAB)
    for sha in _scope(source, case):
        assert not GIT.is_ancestor(LAB_RELEASE, sha), sha
        assert _release_entries(sha) == _release_entries(RELEASE_PARENT), sha


@needs_holdout
def test_every_holdout_scope_follows_the_release(holdout_case):
    source = ReplaySource(holdout_case, LAB)
    for sha in _scope(source, holdout_case):
        assert GIT.is_ancestor(LAB_RELEASE, sha), sha
        assert _release_entries(sha) == _release_entries(LAB_RELEASE), sha  # what rule 6 replaces, unchanged


# -- what the holdout is served -------------------------------------------------------------------------------


@needs_holdout
def test_holdout_trees_are_served_as_the_last_v1_0_tree(holdout_case):
    """Every served path and listing at the eval and baseline commits equals the last v1.0 eval commit's, output
    for output, but for the case's injected file and requirements.txt (app changes, served from the case's tree)."""
    case = holdout_case
    source = ReplaySource(case, LAB)
    v1_0 = _served_tree(ReplaySource(LAST_V1_0, LAB))
    injected = set(_changed(GIT.commit_header(case.injection_commit)[1][0], case.eval_commit))
    for ref in (None, source.baseline_commit):
        served = _served_tree(source, ref)
        assert served.keys() == v1_0.keys(), (ref, served.keys() ^ v1_0.keys())
        differing = {path for path in served if served[path] != v1_0[path]}
        assert differing <= injected | {APP_DIFFERENCE}, (ref, differing)
        assert "README.md" not in differing and served["README.md"]["type"] == "file"


@needs_holdout
@pytest.mark.parametrize("mode", list(Mode))
def test_release_files_through_the_tools_as_in_v1_0(holdout_case, mode):
    """README.md, LICENSE, docs/ and the root, through the toolkit at every ref: the same result as v1.0's last
    case gets, byte for byte (a missing file is refused alike: "not found")."""
    case = holdout_case
    source = ReplaySource(case, LAB)
    toolkit = make_toolkit(source, case.eval_commit, mode)
    v1_0_source = ReplaySource(LAST_V1_0, LAB)
    reference = make_toolkit(v1_0_source, LAST_V1_0.eval_commit, mode)
    refs = {None: None, "HEAD": "HEAD", "main": "main", case.eval_commit: LAST_V1_0.eval_commit,
            source.baseline_commit: v1_0_source.baseline_commit}  # holdout ref -> the same ref in the v1.0 case
    for path in ("README.md", "LICENSE", "docs", "docs/", "docs/app-README.md", "", "/", "./README.md"):
        for ref, v1_0_ref in refs.items():
            args = {"path": path} if ref is None else {"path": path, "ref": ref}
            v1_0_args = {"path": path} if v1_0_ref is None else {"path": path, "ref": v1_0_ref}
            got = toolkit.call("get_file", args).model_dump_json()
            expected = reference.call("get_file", v1_0_args).model_dump_json()
            if ref is not None and ref == v1_0_ref:
                assert got == expected, (path, ref)
            else:  # the output echoes the ref it was given: the rest must agree byte for byte
                assert got.replace(str(ref), "<ref>") == expected.replace(str(v1_0_ref), "<ref>"), (path, ref)
    for missing in ("LICENSE", "docs", "docs/app-README.md"):
        result = source.get_file(missing)
        assert isinstance(result, NotAvailable) and result.reason == "not found", missing


# -- the served tree, and the guards --------------------------------------------------------------------------


def test_ls_released_reproduces_git_where_rule_6_changes_nothing():
    """On a tree whose release files are already as before the release (the last v1.0 eval commit), the served
    tree is git's own: every path and every directory listing, in git's order."""
    sha = LAST_V1_0.eval_commit
    entries = GIT.ls_tree_all(sha)
    for _, kind, _, path in entries:
        assert ls_released(GIT, sha, path) == GIT.ls_tree(sha, path), path
    for directory in [""] + [path + "/" for _, kind, _, path in entries if kind == "tree"]:
        assert ls_released(GIT, sha, directory) == GIT.ls_tree(sha, directory), directory
    assert ls_released(GIT, sha, "no/such/path") == GIT.ls_tree(sha, "no/such/path") == []


def test_a_scope_that_straddles_the_release_is_refused():
    straddling = dataclasses.replace(LAST_V1_0, eval_commit=LAB_RELEASE)  # inj-060's injection up to the release
    with pytest.raises(ValueError, match="straddles the lab release"):
        ReplaySource(straddling, LAB)


@needs_holdout
def test_a_scope_that_changes_a_release_file_is_refused():
    """The v1.1 release commit rewrote README.md; a case ending there could not be served exactly by rule 6."""
    v1_1 = GIT.text("rev-parse", "v1.1^{commit}").strip()
    assert "README.md" in _changed(GIT.commit_header(v1_1)[1][0], v1_1)
    latest = max(HOLDOUT_CASES, key=lambda c: LAB.run(c.eval_run_id)["created_at"])
    case = dataclasses.replace(latest, eval_commit=v1_1, injection_commit=v1_1)
    with pytest.raises(ValueError, match="changed a lab release file"):
        ReplaySource(case, LAB)
