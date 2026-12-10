"""ReplaySource: GitHub as one case's triage agent may see it, from lab data only."""

from __future__ import annotations

import base64
from datetime import datetime
from functools import lru_cache
from typing import Any

from ci_triage._git import EMPTY_TREE, Git
from ci_triage.github_source import JSON, NotAvailable
from ci_triage.replay.cases import Case
from ci_triage.replay.labdata import LabData, load_lab
from ci_triage.replay.redaction import (
    HIDDEN_PATHS,
    LAB_RELEASE,
    LAB_RELEASE_FILES,
    REDACTED,
    hidden_files_marker,
    is_hidden,
    neutralize,
    neutralize_bytes,
    redact_jobs,
    redact_run,
)

DEFAULT_BRANCH = "main"
OUT_OF_SCOPE = "not available in this case's scope"
_BRANCH_REFS = {"main", "HEAD", "refs/heads/main"}

TreeEntry = tuple[str, str, str, str]  # (mode, type, object id, path), as Git.ls_tree gives them


def _ts(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _as_id(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _decode(data: bytes) -> tuple[str, str]:
    """(encoding, content): text where it decodes, base64 otherwise, like the contents API."""
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            return "utf-16", data.decode("utf-16")
        except UnicodeDecodeError:
            pass
    try:
        return "utf-8", data.decode("utf-8")
    except UnicodeDecodeError:
        return "base64", base64.b64encode(data).decode("ascii")


def _git_order(entry: TreeEntry) -> bytes:
    """How git orders the entries of one tree: by name, a tree's name read as if it ended in "/"."""
    name = entry[3].rsplit("/", 1)[-1]
    return (name + "/" if entry[1] == "tree" else name).encode("utf-8")


@lru_cache(maxsize=None)
def released_tree(git: Git, sha: str) -> dict[str, TreeEntry]:
    """Every path of ``sha``'s tree as served at a commit after the lab release (redaction rule 6).

    The paths in ``LAB_RELEASE_FILES`` are taken from the release's parent instead of ``sha``: kept where they
    existed there (README.md, the application's), left out where they did not (LICENSE, docs/app-README.md).
    A directory exists if something served is under it.
    """
    before = {entry[3]: entry for entry in git.ls_tree_all(git.commit_header(LAB_RELEASE)[1][0])}
    real = git.ls_tree_all(sha)
    leaves = [entry for entry in real if entry[1] != "tree" and entry[3] not in LAB_RELEASE_FILES]
    leaves += [before[path] for path in LAB_RELEASE_FILES if path in before]
    trees = {entry[3]: entry for entry in real if entry[1] == "tree"}
    dirs = {"/".join(parts[:i]) for parts in (entry[3].split("/") for entry in leaves) for i in range(1, len(parts))}
    return {entry[3]: entry for entry in leaves + [trees.get(d) or before[d] for d in sorted(dirs)]}


def ls_released(git: Git, sha: str, path: str = "") -> list[TreeEntry]:
    """``Git.ls_tree(sha, path)`` over ``released_tree(git, sha)``: one entry for a path, the children in git
    order for a directory (``path`` ending in "/", or "" for the root)."""
    tree = released_tree(git, sha)
    if path and not path.endswith("/"):
        return [tree[path]] if path in tree else []
    parent = path.rstrip("/")
    return sorted((entry for name, entry in tree.items() if name.rpartition("/")[0] == parent), key=_git_order)


def diff_payload(git: Git, base: str, head: str) -> JSON:
    """The visible files changed from ``base`` to ``head``, plus a marker if any were hidden."""
    payload: JSON = {"files": [dict(f) for f in git.diff_files(base, head, HIDDEN_PATHS)]}
    if hidden := git.hidden_count(base, head, HIDDEN_PATHS):
        payload["hidden_files"] = hidden_files_marker(hidden)
    return payload


class ReplaySource:
    """A GitHubSource for one lab case, frozen at the moment its eval run finished.

    Scope (a deliberate benchmark choice). The lab ran its 60 cases one after
    another on one branch, grouped by category, so the real history around any
    case is mostly other cases, often of the same category. A real repository
    has no such neighbours, so serving them would hand the agent a category
    prior it could not have in practice. Each case therefore reaches only its
    own context:

    - the baseline: the most recent green run on main before the injection
      commit, as run status and jobs (no logs). ``get_commit`` on its commit
      gives metadata without a diff, and ``get_file`` may read files there;
    - the case's own commits, from the injection commit up to the eval commit
      (for flaky cases, the empty rerun commits too), and their runs up to the
      eval run, including earlier green reruns of the same code;
    - ``compare(baseline, eval)``, the diff across the case;
    - same-commit reruns (phase B, change f): every earlier run of the triaged
      commit, created before the triaged run, is in scope for ``list_runs`` and
      ``get_run``, whatever its outcome. They are named here on their own, so
      they stay in scope whatever the rule for the case's own commits says. The
      v1.0 cases have none (every v1.0 commit ran once), so their outputs do not
      change;
    - the lab's own release files (README.md, LICENSE, docs/) are served at
      every commit as the v1.0 eval commits have them (redaction rule 6, a
      phase-B v3 change): the application's README, no LICENSE, no docs/.
      Every v1.0 commit predates the lab release, so v1.0 output does not change.

    Anything else, including other cases' runs and commits, later runs (no time
    travel: nothing created after the eval run finished) and unknown ids,
    returns ``NotAvailable`` with the same reason, so the refusal does not
    reveal what exists. ``main`` and ``HEAD`` mean the eval commit. The source
    keeps only the triage target and its scope, never the case id or a label.
    """

    def __init__(self, case: Case, lab: LabData | None = None) -> None:
        self._lab = lab or load_lab()
        git = self._lab.git
        self.target = case.target
        self._head = case.eval_commit

        eval_run = self._lab.run(case.eval_run_id)
        jobs = self._lab.jobs_snapshots.get(case.eval_run_id, {"jobs": []})["jobs"]
        self.cutoff = max([_ts(eval_run["updated_at"])] + [_ts(j["completed_at"]) for j in jobs if j["completed_at"]])

        parent = git.commit_header(case.injection_commit)[1][0]
        self._own_commits = frozenset(git.rev_list(f"{parent}..{case.eval_commit}"))
        before = set(git.rev_list(parent))
        green = [run for run in self._lab.listed_runs.values()
                 if run["conclusion"] == "success" and run["head_sha"] in before and self._before_cutoff(run)]
        baseline_run = max(green, key=lambda run: (_ts(run["created_at"]), run["id"]))
        self.baseline_commit: str = baseline_run["head_sha"]
        self._baseline_run_id: int = baseline_run["id"]
        triaged_created = _ts(eval_run["created_at"])
        self.same_commit_reruns: frozenset[int] = frozenset(
            run["id"] for run in self._lab.listed_runs.values()
            if run["head_sha"] == case.eval_commit and run["id"] != case.eval_run_id
            and _ts(run["created_at"]) < triaged_created
        )
        self._run_ids = {self._baseline_run_id} | self.same_commit_reruns | {
            run["id"] for run in self._lab.listed_runs.values()
            if run["head_sha"] in self._own_commits and self._before_cutoff(run)
        }
        self._check_lab_release()

    # -- the lab release (redaction rule 6) -------------------------------------

    def _after_release(self, sha: str) -> bool:
        return self._lab.git.is_ancestor(LAB_RELEASE, sha)

    def _check_lab_release(self) -> None:
        """Rule 6 is exact only if the scope lies on one side of the release and, after it, no commit in scope
        changed a lab release file: then no diff in scope touches one, and file reads agree with every diff."""
        git = self._lab.git
        scope = self._own_commits | {self.baseline_commit}
        after = {sha for sha in scope if self._after_release(sha)}
        if after and after != scope:
            raise ValueError("this case's scope straddles the lab release commit; the replay cannot serve it")

        def release_files(sha: str) -> set[TreeEntry]:
            return {entry for entry in git.ls_tree_all(sha) if entry[3] in LAB_RELEASE_FILES}

        if any(release_files(sha) != release_files(LAB_RELEASE) for sha in after):
            raise ValueError("a commit in this case's scope changed a lab release file; the replay cannot serve it")

    def _ls_tree(self, sha: str, path: str = "") -> list[TreeEntry]:
        """``Git.ls_tree`` as served: the real tree before the lab release, ``released_tree`` after it."""
        if not self._after_release(sha):
            return self._lab.git.ls_tree(sha, path)
        return ls_released(self._lab.git, sha, path)

    # -- scope ----------------------------------------------------------------

    def _before_cutoff(self, run: dict[str, Any]) -> bool:
        return _ts(run["created_at"]) <= self.cutoff

    def _finished(self, run: dict[str, Any]) -> bool:
        return _ts(run["updated_at"]) <= self.cutoff

    def _scoped_run(self, run_id: Any) -> dict[str, Any] | None:
        run_id = _as_id(run_id)
        return self._lab.run(run_id) if run_id in self._run_ids else None

    def _scoped_commit(self, ref: Any) -> str | None:
        """Full sha for ``ref`` if it is the baseline or one of the case's own commits."""
        if ref is None or ref in _BRANCH_REFS:
            return self._head
        sha = self._lab.git.resolve_commit(str(ref))
        return sha if sha in self._own_commits or sha == self.baseline_commit else None

    # -- runs -----------------------------------------------------------------

    def _present_run(self, run: dict[str, Any]) -> JSON:
        run = redact_run(run)
        if not self._finished(run):
            run.update(status="in_progress", conclusion=None, updated_at=self.cutoff.strftime("%Y-%m-%dT%H:%M:%SZ"))
        return neutralize(run)

    def get_run(self, run_id: int) -> JSON | NotAvailable:
        run = self._scoped_run(run_id)
        if run is None:
            return NotAvailable(f"run {run_id}", OUT_OF_SCOPE)
        return self._present_run(run)

    def get_jobs(self, run_id: int) -> JSON | NotAvailable:
        run = self._scoped_run(run_id)
        if run is None:
            return NotAvailable(f"jobs of run {run_id}", OUT_OF_SCOPE)
        if not self._finished(run):
            return NotAvailable(f"jobs of run {run_id}", "run still in progress")
        if run["id"] not in self._lab.jobs_snapshots:
            return NotAvailable(f"jobs of run {run_id}", "jobs were not captured for this run")
        return neutralize(redact_jobs(self._lab.jobs_snapshots[run["id"]]))

    def get_job_log(self, job_id: int) -> str | NotAvailable:
        job_id = _as_id(job_id)
        run_id = self._lab.run_of_job.get(job_id)
        run = self._scoped_run(run_id)
        if run is None or run_id == self._baseline_run_id or not self._finished(run):
            return NotAvailable(f"log of job {job_id}", OUT_OF_SCOPE)
        log = self._lab.log_text(job_id)
        if log is None:
            job = next(j for j in self._lab.jobs_snapshots[run_id]["jobs"] if j["id"] == job_id)
            return NotAvailable(
                f"log of job {job_id}",
                f"no log was saved for this job (conclusion: {job['conclusion']}); "
                "logs exist only for failed or cancelled jobs",
            )
        return neutralize(log)

    def list_runs(self, branch: str = DEFAULT_BRANCH, limit: int = 100) -> JSON | NotAvailable:
        if branch != DEFAULT_BRANCH:
            return {"total_count": 0, "workflow_runs": []}
        runs = sorted((self._lab.run(run_id) for run_id in self._run_ids),
                      key=lambda run: (_ts(run["created_at"]), run["id"]), reverse=True)
        return {"total_count": len(runs), "workflow_runs": [self._present_run(run) for run in runs[: max(limit, 0)]]}

    # -- git ------------------------------------------------------------------

    def get_commit(self, sha: str) -> JSON | NotAvailable:
        full = self._scoped_commit(sha) if sha is not None else None
        if full is None:
            return NotAvailable(f"commit {sha}", OUT_OF_SCOPE)
        tree, parents, author_date = self._lab.git.commit_header(full)
        commit: JSON = {
            "sha": full,
            "tree_sha": tree,
            "author_date": author_date,
            "parents": list(parents),
            "message": REDACTED,
        }
        if full not in self._own_commits:
            commit["diff"] = f"the baseline commit's own diff is {OUT_OF_SCOPE}"
            return commit
        return neutralize(commit | diff_payload(self._lab.git, parents[0] if parents else EMPTY_TREE, full))

    def compare(self, base: str, head: str) -> JSON | NotAvailable:
        base_sha, head_sha = self._scoped_commit(base), self._scoped_commit(head)
        if base_sha is None or head_sha is None:
            return NotAvailable(f"compare {base}...{head}", OUT_OF_SCOPE)
        return neutralize({"base_commit": base_sha, "head_commit": head_sha} | diff_payload(self._lab.git, base_sha, head_sha))

    def get_file(self, path: str, ref: str | None = None) -> JSON | NotAvailable:
        what = f"{path} at {ref or DEFAULT_BRANCH}"
        sha = self._scoped_commit(ref)
        if sha is None:
            return NotAvailable(what, OUT_OF_SCOPE)
        clean = str(path).replace("\\", "/").strip("/")
        if clean and any(part in ("", ".", "..") for part in clean.split("/")):
            return NotAvailable(what, "invalid path")
        if is_hidden(clean):
            return NotAvailable(what, "not found")
        if clean:
            entries = self._ls_tree(sha, clean)
            entry = next((e for e in entries if e[3] == clean), None)
            if entry is None:
                return NotAvailable(what, "not found")
            kind, oid = entry[1], entry[2]
        else:
            kind, oid = "tree", None
        if kind == "blob":
            data = neutralize_bytes(self._lab.git.blob(oid))
            encoding, content = _decode(data)
            return neutralize(
                {"type": "file", "path": clean, "sha": oid, "size": len(data), "encoding": encoding, "content": content}
            )
        if kind == "tree":
            listing = self._ls_tree(sha, clean + "/" if clean else "")
            return {
                "type": "dir",
                "path": clean,
                "entries": [
                    {"name": name.rsplit("/", 1)[-1], "path": name, "type": "dir" if k == "tree" else "file"}
                    for _, k, _, name in listing
                    if k in ("blob", "tree") and not is_hidden(name)
                ],
            }
        return NotAvailable(what, f"unsupported entry type {kind}")
