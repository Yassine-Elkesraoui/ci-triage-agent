"""The lockfiles (C4): every dependency pinned with hashes, phase B's versions kept, agreeing with pyproject and with
each other, and, where they apply, what is installed."""

from __future__ import annotations

import re
import sys
import tomllib
from importlib import metadata

import pytest
from packaging.markers import Marker
from packaging.requirements import Requirement

from ci_triage.labpaths import REPO_ROOT

FULL, RUNTIME = REPO_ROOT / "requirements.lock", REPO_ROOT / "requirements-runtime.lock"
# What phase B's banked agent records give as their environment (results/b3-holdout/agent_v2-*/cases.jsonl).
PHASE_B = {"langgraph": "1.2.17", "langchain-core": "1.7.6", "google-genai": "2.34.0", "ollama": "0.6.3",
           "pydantic": "2.14.1"}
_ENTRY = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._\-]*)==([^\s;\\]+)\s*(?:;\s*([^\\]+?))?\s*\\?$", re.M)


def norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def entries(path) -> dict[str, tuple[str, str | None, list[str]]]:
    """name -> (version, marker, hashes)."""
    text = path.read_text(encoding="utf-8")
    out = {}
    for block in re.split(r"\n(?=[A-Za-z0-9])", text):  # one block per entry: its line, its hashes, its comments
        match = _ENTRY.match(block.split("\n")[0].strip())
        if match:
            out[norm(match[1])] = (match[2], match[3], re.findall(r"--hash=(sha256:[0-9a-f]{64})", block))
    return out


LOCK, RUN = entries(FULL), entries(RUNTIME)


def test_every_entry_is_pinned_with_hashes():
    assert len(LOCK) > 80 and len(RUN) > 60
    for name, (version, _, hashes) in {**LOCK, **RUN}.items():
        assert re.fullmatch(r"[0-9][0-9A-Za-z.\-+]*", version), name
        assert hashes, f"{name} has no hash"


def test_phase_b_versions_are_kept():
    for name, version in PHASE_B.items():
        assert LOCK[name][0] == version and RUN[name][0] == version, name
    assert "3.11.9" in (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")


def test_the_runtime_lock_is_part_of_the_full_one():
    for name, entry in RUN.items():
        assert LOCK[name] == entry, name
    assert {"pytest", "matplotlib"} <= set(LOCK) and not {"pytest", "matplotlib"} & set(RUN)


def test_pyprojects_exact_pins_are_the_locks():
    project = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    requirements = [Requirement(r) for r in project["dependencies"]]
    requirements += [Requirement(r) for extra in project["optional-dependencies"].values() for r in extra]
    for requirement in requirements:
        name = norm(requirement.name)
        assert name in LOCK, name
        assert requirement.specifier.contains(LOCK[name][0], prereleases=True), (name, LOCK[name][0])


@pytest.mark.skipif(sys.version_info[:2] != (3, 11), reason="the lock is for Python 3.11")
def test_what_is_installed_is_the_lock():
    """CI installs from the full lock: every entry whose marker applies here is installed at its version."""
    missing, wrong = [], []
    for name, (version, marker, _) in LOCK.items():
        if marker and not Marker(marker).evaluate():
            continue
        try:
            installed = metadata.version(name)
        except metadata.PackageNotFoundError:
            missing.append(name)
            continue
        if installed != version:
            wrong.append((name, installed, version))
    assert wrong == [] and missing == []
