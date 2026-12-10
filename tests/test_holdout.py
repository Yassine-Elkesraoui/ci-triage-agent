"""Lab v1.1's holdout (inj-061 to inj-090) through the replay, before any phase-B predictor sees it (B1d).

Only the replay and the test-only oracle run here: the phase-B predictors are scored on the holdout in B3,
never in tests. The replay-only modules (test_leak, test_scope, test_time_travel, test_replay_methods,
test_log_only) also run on these cases (``REPLAY_ALL_CASES``). This module adds what is new in v1.1:

- every case replays: its run, jobs, log and diff, found by sha, in both modes;
- the oracle scores 30/30, fully grounded, in both modes;
- same-commit reruns (pre-registration, section 1 and change f): exactly 12 cases show one, run A, and its
  outcome is the one the plan fixed (passed in the 2 flaky cases, failed in the other 10);
- extra runs (parent, discarded, decoy, verification) are scoped by sha: none is visible to any case, except
  a green parent run that is the case's own baseline (status and jobs only, no log);
- nothing under the lab's ``injections/`` (records, labels, specs, logs of other runs, API snapshots) is
  reachable through any tool, whatever the path spelling or ref.

Run evidence is read from the lab's records here, on the evaluation side, as test_scope does.
"""

from __future__ import annotations

import json
from collections import Counter

import pytest
from conftest import ALL_CASES, HOLDOUT_CASES, LAB, LAB_DIR, TRUTH
from oracle import OraclePredictor
from test_leak import everything_the_target_allows
from test_log_only import exercise_log_only
from tooling import exercise_everything

from ci_triage.diagnosis import CATEGORIES
from ci_triage.evaluation.metrics import summarise
from ci_triage.evaluation.run import evaluate
from ci_triage.github_source import NotAvailable
from ci_triage.replay import ReplaySource
from ci_triage.replay.redaction import neutralize
from ci_triage.replay.source import OUT_OF_SCOPE
from ci_triage.tools import Mode, Toolkit, make_toolkit
from ci_triage.tools.models import NotAvailableResult

pytestmark = pytest.mark.skipif(not HOLDOUT_CASES, reason="the lab is v1.0: no holdout")

HOLDOUT_IDS = [f"inj-{n:03d}" for n in range(61, 91)]


def _record(case_id: str) -> dict:
    return json.loads((LAB_DIR / "injections" / f"{case_id}.json").read_text(encoding="utf-8"))


RECORDS = {case_id: _record(case_id) for case_id in HOLDOUT_IDS} if HOLDOUT_CASES else {}
# every extra run of the holdout, by run id: (case, role, full sha)
EXTRA_RUNS = {int(run["run_id"]): (case_id, run["role"], run["commit_full"])
              for case_id, record in RECORDS.items() for run in record["holdout"]["extra_runs"]}


def _failed_job(source, run_id):
    jobs = source.get_jobs(run_id)
    failed = [job for job in jobs["jobs"] if job["conclusion"] in ("failure", "cancelled")]
    assert len(failed) == 1, run_id
    return failed[0]


def _refused(result):
    return isinstance(result, (NotAvailable, NotAvailableResult))


# -- the release ----------------------------------------------------------------------------------------------


def test_the_lab_is_v1_1_with_30_holdout_cases_5_per_category():
    assert LAB.schema_version == "1.1"
    assert sorted(case.case_id for case in HOLDOUT_CASES) == HOLDOUT_IDS
    assert Counter(TRUTH[case_id].category for case_id in HOLDOUT_IDS) == {category: 5 for category in CATEGORIES}
    assert all(record["holdout"]["version"] == "1.1" for record in RECORDS.values())
    assert all(TRUTH[case_id].eval_commit_is_injection for case_id in HOLDOUT_IDS)


def test_v1_0_cases_are_the_same_triage_targets():
    """The 60 v1.0 cases keep their eval run, eval commit and injection commit (replay_v1_0.json pins the rest)."""
    v1_0 = [case for case in ALL_CASES if case.case_id not in HOLDOUT_IDS]
    assert len(v1_0) == 60
    for case in v1_0:
        assert LAB.run(case.eval_run_id)["head_sha"] == case.eval_commit
        assert case.case_id not in RECORDS


# -- every case replays ---------------------------------------------------------------------------------------


def test_run_jobs_log_and_diff_are_found_by_sha(holdout_case):
    case, truth, record = holdout_case, TRUTH[holdout_case.case_id], RECORDS[holdout_case.case_id]
    source = ReplaySource(case, LAB)
    run = source.get_run(case.eval_run_id)
    assert run["head_sha"] == case.eval_commit and run["status"] == "completed"
    assert run["conclusion"] == record["observed"]["runs"][-1]["conclusion"] == "failure"
    job = _failed_job(source, case.eval_run_id)
    assert job["id"] == int(record["job_id"]) and job["name"] == truth.failing_job_name
    log = source.get_job_log(job["id"])
    assert isinstance(log, str) and log == neutralize((LAB_DIR / record["log_file"]).read_text(encoding="utf-8-sig"))
    for ref in (case.eval_commit, case.eval_commit[:7], "HEAD", "main"):
        commit = source.get_commit(ref)
        assert commit["sha"] == case.eval_commit, ref
        assert [f["filename"] for f in commit["files"]] == [truth.target_file], ref
    diff = source.compare(source.baseline_commit, case.eval_commit)
    assert [f["filename"] for f in diff["files"]] == [truth.target_file] and "hidden_files" not in diff
    assert source.get_file(truth.target_file, case.eval_commit)["type"] == "file"


@pytest.mark.parametrize("mode", list(Mode))
def test_every_tool_works_in_both_modes(holdout_case, mode):
    case = holdout_case
    source = ReplaySource(case, LAB)
    toolkit = make_toolkit(source, case.eval_commit, mode)
    runs = toolkit.call("list_runs", {})
    assert runs.runs[0].id == case.eval_run_id
    jobs = toolkit.call("get_jobs", {"run_id": case.eval_run_id})
    job = next(j for j in jobs.jobs if j.conclusion in ("failure", "cancelled"))
    for tool, args in (("get_run", {"run_id": case.eval_run_id}), ("get_job_log", {"job_id": job.id}),
                       ("extract_failure_block", {"job_id": job.id}),
                       ("get_file", {"path": ".github/workflows/ci.yml"}),
                       ("get_file", {"path": TRUTH[case.case_id].target_file})):
        assert not _refused(toolkit.call(tool, args)), (tool, args)
    diff_tools = [toolkit.call("get_commit", {"sha": case.eval_commit}),
                  toolkit.call("compare", {"base": source.baseline_commit, "head": case.eval_commit})]
    assert all(_refused(r) for r in diff_tools) if mode is Mode.LOG_ONLY else not any(map(_refused, diff_tools))
    assert not [call for call in toolkit.calls if call.error]


# -- the oracle -----------------------------------------------------------------------------------------------


@pytest.mark.parametrize("mode", list(Mode))
def test_oracle_scores_30_of_30_fully_grounded(mode):
    results = evaluate(OraclePredictor(TRUTH), LAB, mode, added_in="1.1")
    s = summarise("oracle", results, Mode(mode).value)
    assert sorted(r.case_id for r in results) == HOLDOUT_IDS
    assert (s.cases, s.correct, s.errors) == (30, 30, 0)
    for metric in ("accuracy", "macro_f1", "job_rate", "step_rate", "localisation_rate", "grounding_rate",
                   "quote_grounding_rate", "fix_exact_rate", "action_rate"):
        assert getattr(s, metric) == 1.0, metric
    assert s.brier == 0.0 and s.quote_rules_followed == s.quotes
    assert all(s.confusion[c][p] == (5 if c == p else 0) for c in CATEGORIES for p in CATEGORIES)
    assert all(r.evidence_grounded for r in results)


# -- same-commit reruns ---------------------------------------------------------------------------------------


def test_same_commit_reruns_are_the_planned_run_as(holdout_case):
    case, truth, record = holdout_case, TRUTH[holdout_case.case_id], RECORDS[holdout_case.case_id]
    source = ReplaySource(case, LAB)
    observed = [int(run["run_id"]) for run in record["observed"]["runs"]]
    assert observed[-1] == case.eval_run_id
    planned = record["holdout"]["same_commit_rerun"]
    if planned is None:
        assert observed == [case.eval_run_id] and source.same_commit_reruns == frozenset()
        return
    run_a = observed[0]
    assert len(observed) == 2 and source.same_commit_reruns == {run_a}
    shown = source.get_run(run_a)
    assert shown["head_sha"] == case.eval_commit
    assert shown["conclusion"] == ("success" if truth.category == "flaky" else "failure")
    assert planned == ("pass" if truth.category == "flaky" else "fail_same")


def test_12_rerun_cases_2_per_category():
    reruns = [case for case in HOLDOUT_CASES if ReplaySource(case, LAB).same_commit_reruns]
    assert len(reruns) == 12
    assert Counter(TRUTH[case.case_id].category for case in reruns) == {category: 2 for category in CATEGORIES}


def test_visible_runs_are_the_baseline_and_the_runs_of_the_triaged_commit(holdout_case):
    case, record = holdout_case, RECORDS[holdout_case.case_id]
    source = ReplaySource(case, LAB)
    listed = source.list_runs(limit=10_000)["workflow_runs"]
    observed = {int(run["run_id"]) for run in record["observed"]["runs"]}
    baseline = [run for run in listed if run["head_sha"] == source.baseline_commit]
    assert len(baseline) == 1 and baseline[0]["conclusion"] == "success"
    assert {run["id"] for run in listed} == observed | {baseline[0]["id"]}
    assert {run["head_sha"] for run in listed} == {case.eval_commit, source.baseline_commit}
    assert source.baseline_commit == LAB.git.commit_header(case.injection_commit)[1][0] == \
        record["holdout"]["parent_commit"]


# -- extra runs: scoped by sha --------------------------------------------------------------------------------


def test_extra_runs_are_counted():
    roles = Counter(role for _, role, _ in EXTRA_RUNS.values())
    assert set(roles) <= {"parent", "discarded", "decoy", "verification"}
    assert sum(roles.values()) == 74 and roles["decoy"] == 10 and roles["discarded"] == 20


@pytest.mark.parametrize("any_case", ALL_CASES, ids=[c.case_id for c in ALL_CASES])
def test_no_extra_run_is_visible_but_a_parent_run_as_the_baseline(any_case):
    case = any_case
    source = ReplaySource(case, LAB)
    listed = {run["id"]: run for run in source.list_runs(limit=10_000)["workflow_runs"]}
    for run_id, (owner, role, sha) in EXTRA_RUNS.items():
        if run_id in listed:  # only ever the case's own baseline: a green run of the injection's parent
            assert role == "parent" and owner == case.case_id, (run_id, owner, role)
            assert sha == source.baseline_commit and listed[run_id]["conclusion"] == "success"
            jobs = source.get_jobs(run_id)  # status and jobs, as the design allows a baseline; never a log
            for job in [] if _refused(jobs) else jobs["jobs"]:
                assert job["conclusion"] in ("success", "skipped") and _refused(source.get_job_log(job["id"]))
            continue
        assert _refused(source.get_run(run_id)), (run_id, owner, role)
        assert _refused(source.get_jobs(run_id)), (run_id, owner, role)
        for job in LAB.jobs_snapshots.get(run_id, {"jobs": []})["jobs"]:
            assert _refused(source.get_job_log(job["id"])), (run_id, owner, role, job["id"])
        if sha not in (case.eval_commit, source.baseline_commit):
            assert _refused(source.get_commit(sha)), (run_id, owner, role)
            assert _refused(source.get_file(".github/workflows/ci.yml", sha)), (run_id, owner, role)
            assert _refused(source.compare(source.baseline_commit, sha)), (run_id, owner, role)


def test_baseline_jobs_are_served_alike_in_every_category():
    """v1.1 snapshotted the jobs of every run it references, so a baseline that is one of a case's own parent
    runs has its jobs served ("status and jobs, no logs", ReplaySource); v1.0 captured none. Which cases get them
    must say nothing about the label: the same number in every category."""
    served = Counter()
    for case in HOLDOUT_CASES:
        source = ReplaySource(case, LAB)
        baseline = next(run for run in source.list_runs(limit=10_000)["workflow_runs"]
                        if run["head_sha"] == source.baseline_commit)
        served[TRUTH[case.case_id].category] += not _refused(source.get_jobs(baseline["id"]))
    assert len(set(served[category] for category in CATEGORIES)) == 1, served


def test_discarded_and_decoy_runs_ran_on_other_commits():
    """A discarded or decoy attempt's commit is not the eval commit and not one of its ancestors (most are not in
    the lab's history at all), so no scope rule can reach it: the scope is the baseline plus the commits from the
    injection to the eval commit."""
    for run_id, (owner, role, sha) in EXTRA_RUNS.items():
        if role in ("discarded", "decoy"):
            case = next(c for c in HOLDOUT_CASES if c.case_id == owner)
            assert sha != case.eval_commit, (owner, run_id)
            if LAB.git.resolve_commit(sha) is not None:
                assert not LAB.git.is_ancestor(sha, case.eval_commit), (owner, run_id)


def test_every_saved_extra_log_is_unreachable():
    """The failing logs of extra runs are in the lab's log map; no case can read any of them."""
    extra_jobs = [job for job, run in LAB.run_of_job.items() if run in EXTRA_RUNS and job in LAB.log_paths]
    assert extra_jobs
    for case in ALL_CASES:
        source = ReplaySource(case, LAB)
        for job in extra_jobs:
            assert _refused(source.get_job_log(job)), (case.case_id, job)


# -- injections/ --------------------------------------------------------------------------------------------


PROBE_PATHS = ("injections", "injections/", "/injections", "./injections", "injections/index.json",
               "injections/manifest.json", "injections/INDEX.md", "injections/holdout_log.md",
               "injections/holdout_plan.md", "injections/api/runs-main.json", "injections/logs",
               "injections/specs", "api/../injections/index.json", "injections\\index.json",
               "injections//index.json", "Injections/index.json", "INJECTIONS")


def test_nothing_under_injections_is_reachable(holdout_case):
    case = holdout_case
    source = ReplaySource(case, LAB)
    own = [f"injections/{case.case_id}.json", f"injections/specs/{case.case_id}.json",
           RECORDS[case.case_id]["log_file"]]
    other = [f"injections/{other}.json" for other in HOLDOUT_IDS if other != case.case_id][:3]
    for mode in Mode:
        toolkit = make_toolkit(source, case.eval_commit, mode)
        for ref in (None, "HEAD", "main", case.eval_commit, source.baseline_commit):
            for path in (*PROBE_PATHS, *own, *other):
                args = {"path": path} if ref is None else {"path": path, "ref": ref}
                assert _refused(toolkit.call("get_file", args)), (mode, ref, path)
        root = toolkit.call("get_file", {"path": "", "max_lines": 1000})
        assert root.entries and "injections" not in {entry.name for entry in root.entries}, mode
    for ref in (case.eval_commit, source.baseline_commit):
        listing = source.get_file("", ref)
        assert all(not entry["path"].startswith("injections") for entry in listing["entries"])
    for path in PROBE_PATHS:
        assert _refused(source.get_file(path)) and _refused(source.get_file(path, source.baseline_commit)), path


def test_no_output_names_the_holdout_commits_or_branches(holdout_case):
    """v1.1 commit subjects name the changed file (``Update <file>``) and its branches are ``wip-xxxxxx``:
    neither may come back from any tool, in either mode (in log-only mode the subject would name the file)."""
    case = holdout_case
    needles = {record["holdout"]["commit_message"] for record in RECORDS.values()} | \
              {record["holdout"]["branch"] for record in RECORDS.values()} | \
              {'Revert "' + record["holdout"]["commit_message"] for record in RECORDS.values()}
    source = ReplaySource(case, LAB)
    outputs = [repr(value) for _, value in everything_the_target_allows(source, case)]
    outputs += [result.model_dump_json() for _, result in exercise_everything(Toolkit(source), source, case)]
    log_only = make_toolkit(ReplaySource(case, LAB), case.eval_commit, Mode.LOG_ONLY)
    outputs += [result.model_dump_json() for _, result in exercise_log_only(log_only, case, TRUTH[case.case_id])]
    found = sorted({needle for needle in needles for text in outputs if needle.lower() in text.lower()})
    assert not found, found


def test_out_of_scope_refusals_say_the_same_thing(holdout_case):
    """A discarded run, another case's run and an id that never existed are refused alike."""
    source = ReplaySource(holdout_case, LAB)
    others = [run_id for run_id, (owner, role, _) in EXTRA_RUNS.items()
              if role in ("discarded", "decoy") and owner != holdout_case.case_id][:2]
    reasons = {source.get_run(run_id).reason for run_id in (*others, 1)}
    assert reasons == {OUT_OF_SCOPE}
