"""The lab's cases, reduced to their triage targets.

Only ``id``, ``eval_run_id``, ``eval_commit`` and ``injection_commit`` (which
bounds the case's scope, see ``ReplaySource``) are read from
``injections/index.json``; labels live in ``ci_triage.evaluation``.

Each lab release adds a fixed range of case ids (``RELEASES``), and a release's
index holds its own cases and every earlier release's, unchanged. ``load_cases``
checks that, and ``added_in`` selects the cases of one release: ``"1.0"`` for
the 60 phase-A cases, ``"1.1"`` for the 30-case holdout.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

from ci_triage.github_source import TriageTarget
from ci_triage.replay.labdata import SUPPORTED_SCHEMA_VERSIONS, LabData, load_lab

# The case numbers each release added (lab README, version table), in release order.
RELEASES: dict[str, range] = {"1.0": range(1, 61), "1.1": range(61, 91)}
assert tuple(RELEASES) == SUPPORTED_SCHEMA_VERSIONS

# The case sets a runner can be asked for (``--cases``, required, no default): name -> ``added_in``.
CASE_SETS: dict[str, str | None] = {"holdout": "1.1", "v1.0": "1.0", "all": None}
CASES_HELP = "which cases to run (required): holdout = inj-061..090 (lab v1.1), v1.0 = inj-001..060, all = every case"


@dataclass(frozen=True)
class Case:
    case_id: str
    eval_run_id: int
    eval_commit: str  # full sha
    injection_commit: str  # full sha; the eval commit or an ancestor of it

    @property
    def target(self) -> TriageTarget:
        return TriageTarget(run_id=self.eval_run_id, head_sha=self.eval_commit)


def release_of(case_id: str) -> str:
    """The lab release that added ``case_id`` (``inj-NNN``)."""
    number = int(case_id.removeprefix("inj-"))
    for release, numbers in RELEASES.items():
        if number in numbers:
            return release
    raise ValueError(f"{case_id} belongs to no known lab release")


def _releases_up_to(version: str) -> list[str]:
    releases = list(RELEASES)
    return releases[: releases.index(version) + 1]


def load_cases(lab: LabData | None = None, added_in: str | None = None) -> list[Case]:
    """The lab's cases in index order; with ``added_in``, only those that release added.

    ``added_in`` must be a release the lab includes: asking a v1.0 lab for the v1.1 cases is an error, not an
    empty list.
    """
    lab = lab or load_lab()
    included = _releases_up_to(lab.schema_version)
    if added_in is not None and added_in not in included:
        raise ValueError(f"added_in={added_in!r}: the lab is schema_version {lab.schema_version}, "
                         f"which includes releases {', '.join(included)}")
    index = json.loads((lab.root / "injections" / "index.json").read_text(encoding="utf-8"))
    ids = [entry["id"] for entry in index["cases"]]
    expected = {f"inj-{n:03d}" for release in included for n in RELEASES[release]}
    if len(ids) != len(set(ids)) or set(ids) != expected:
        raise ValueError(f"index.json of a schema_version {lab.schema_version} lab must hold each of "
                         f"inj-001 to inj-{max(RELEASES[included[-1]]):03d} once")
    cases = []
    for entry in index["cases"]:
        if added_in is not None and release_of(entry["id"]) != added_in:
            continue
        run_id = int(entry["eval_run_id"])
        head_sha = lab.run(run_id)["head_sha"]
        if not head_sha.startswith(entry["eval_commit"]):
            raise ValueError(f"{entry['id']}: eval run {run_id} ran on {head_sha}, not {entry['eval_commit']}")
        injection = lab.git.resolve_commit(entry["injection_commit"])
        if injection is None or not lab.git.is_ancestor(injection, head_sha):
            raise ValueError(f"{entry['id']}: injection commit {entry['injection_commit']} is not behind the eval commit")
        cases.append(Case(case_id=entry["id"], eval_run_id=run_id, eval_commit=head_sha, injection_commit=injection))
    return cases
