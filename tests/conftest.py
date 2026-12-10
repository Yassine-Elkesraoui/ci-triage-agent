"""Shared lab fixtures.

``CASES`` are the 60 v1.0 cases, on which every predictor, grader and bundle test runs (phase B develops on
them only). ``HOLDOUT_CASES`` are the 30 cases lab v1.1 added (empty on a v1.0 lab, ``$CI_TRIAGE_LAB``), and
``ALL_CASES`` both. A test module that only checks the replay itself (what is served, scope, leaks; no
predictor) sets ``REPLAY_ALL_CASES = True`` to run its ``case`` tests on ``ALL_CASES``.
"""

import pytest

from ci_triage.evaluation.ground_truth import load_ground_truth
from ci_triage.labpaths import default_lab_dir
from ci_triage.replay import ReplaySource, load_cases, load_lab

LAB_DIR = default_lab_dir()
if not (LAB_DIR / "injections" / "index.json").is_file():
    raise RuntimeError(f"lab submodule missing at {LAB_DIR}; run: git submodule update --init")

LAB = load_lab(LAB_DIR)
if LAB.git.is_shallow():
    raise RuntimeError("lab/ is a shallow clone; the replay layer needs its full git history")

CASES = load_cases(LAB, added_in="1.0")
HOLDOUT_CASES = load_cases(LAB, added_in="1.1") if LAB.schema_version != "1.0" else []
ALL_CASES = load_cases(LAB)
TRUTH = load_ground_truth(LAB_DIR)
RERUN_CASES = [case for case in CASES if not TRUTH[case.case_id].eval_commit_is_injection]
LATEST_CASE = max(CASES, key=lambda case: LAB.run(case.eval_run_id)["created_at"])  # sees the most history


def pytest_generate_tests(metafunc):
    if "case" in metafunc.fixturenames:
        cases = ALL_CASES if getattr(metafunc.module, "REPLAY_ALL_CASES", False) else CASES
        metafunc.parametrize("case", cases, ids=[c.case_id for c in cases])
    if "rerun_case" in metafunc.fixturenames:
        metafunc.parametrize("rerun_case", RERUN_CASES, ids=[c.case_id for c in RERUN_CASES])
    if "holdout_case" in metafunc.fixturenames:
        metafunc.parametrize("holdout_case", HOLDOUT_CASES, ids=[c.case_id for c in HOLDOUT_CASES])


@pytest.fixture(scope="session")
def lab():
    return LAB


@pytest.fixture(scope="session")
def truth():
    return TRUTH


@pytest.fixture
def source(case, lab):
    return ReplaySource(case, lab)
