"""LiveSource: a GitHubSource over the GitHub REST API, for one failing run of a watched repository.

It has ``ReplaySource``'s interface and output shapes, so the tools, the toolkit's modes and the predictors
run on it unchanged. What it reads, per method:

- ``get_run``: ``GET /actions/runs/{id}``; ``list_runs``: ``GET /actions/runs?branch=``, paged up to ``limit``;
- ``get_jobs``: ``GET /actions/runs/{id}/jobs?filter=all``, every page (every attempt's jobs, as the lab's
  snapshots were taken);
- ``get_job_log``: ``GET /actions/jobs/{id}/logs``, which redirects to a signed blob URL;
- ``get_commit``: ``GET /commits/{sha}``, its files paged; ``compare``: ``GET /compare/{base}...{head}``;
- ``get_file``: the commit's tree (``GET /git/trees/{sha}?recursive=1``) and the blob
  (``GET /git/blobs/{sha}``), as the replay reads ``git ls-tree`` and ``git cat-file``. A requested path is
  looked up in the tree and never put in a URL.

Every output goes through the watched repository's ``RepoPolicy`` (``live/policy.py``): blocked paths are
refused before any request and left out of listings and diffs, run titles and commit messages are redacted,
and the identity is neutralised.

Differences from the replay, by design:
- **No case scope and no cutoff.** Every run, job, log and commit of the repository can be read, including
  runs created after the run under triage. The replay shows only a case's own context, as of its eval run.
- **Logs of every job.** The replay has logs only for the failed or cancelled jobs the lab saved.
- **Refs.** ``None`` and ``HEAD`` mean the commit under triage, as in the replay. Other refs (a sha, a prefix,
  a branch or a tag) are resolved by GitHub; in the replay, ``main`` also meant the eval commit.
- **README.md** is refused here; the replay serves the application's README in its place (policy, rule 6).
  **CLAUDE.md** is refused here (C2 decision 5); the replay serves it.

Missing data (404, 410, 422) is ``NotAvailable``. An API failure (retries exhausted, rate limited, access
refused) raises ``GitHubError``; the toolkit turns it into "internal error while running the tool" and records
the message, which never holds the token.

Immutable answers (logs, commits, trees and blobs by full sha, comparisons of full shas) are cached per
source, so paging through a log or file costs one request.
"""

from __future__ import annotations

import base64
import re
import urllib.parse
from typing import Any

from ci_triage.github_source import JSON, NotAvailable, TriageTarget
from ci_triage.live.http import SHA_ACCEPT, GitHubClient, GitHubError, Response
from ci_triage.live.policy import RepoPolicy, policy_for, scrub_lines
from ci_triage.replay.redaction import REDACTED, hidden_files_marker, redact_jobs, redact_run
from ci_triage.replay.source import _decode, _git_order  # the replay's own decoding and git order, for parity

DEFAULT_BRANCH = "main"
NOT_FOUND = "not found"
_HEAD_REFS = {"HEAD"}
_FULL_SHA = re.compile(r"[0-9a-fA-F]{40}")
_MISSING = (404, 410, 422)
PER_PAGE = 100
COMPARE_FILE_LIMIT = 300  # GitHub lists at most this many files in a comparison


def _quote(value: Any) -> str:
    return urllib.parse.quote(str(value), safe="")


def _as_id(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


class LiveSource:
    """A GitHubSource for one failing run (``run_id``) of the watched repository ``repo`` (``owner/name``)."""

    def __init__(self, repo: str, run_id: int, client: GitHubClient, policy: RepoPolicy | None = None) -> None:
        self.policy = policy or policy_for(repo)
        self.repo = repo
        self.client = client
        self._base = f"/repos/{_quote(repo.split('/')[0])}/{_quote(repo.split('/')[-1])}"
        self._cache: dict[tuple[str, ...], Any] = {}
        run = self._get(f"/actions/runs/{int(run_id)}")
        if run.status != 200:
            raise ValueError(f"run {run_id} of {repo}: HTTP {run.status}")
        self.target = TriageTarget(run_id=int(run_id), head_sha=run.json()["head_sha"])

    # -- requests -----------------------------------------------------------------------------------

    def _get(self, path: str, params: dict[str, Any] | None = None, accept: str | None = None) -> Response:
        response = self.client.get(self._base + path, params, **({"accept": accept} if accept else {}))
        if response.status not in (200, *_MISSING):
            raise GitHubError(f"GET {self._base}{path}: HTTP {response.status}", response.status)
        return response

    def _cached(self, key: tuple[str, ...], fetch):  # noqa: ANN001, ANN202
        if key not in self._cache:
            self._cache[key] = fetch()
        return self._cache[key]

    def _resolve(self, ref: Any) -> str | None:
        """The full sha of the commit ``ref`` names (None and HEAD: the commit under triage), else None."""
        if ref is None or ref in _HEAD_REFS:
            return self.target.head_sha
        if not isinstance(ref, str) or not ref.strip():
            return None
        if _FULL_SHA.fullmatch(ref):
            return ref.lower()  # nothing to resolve; a sha that does not exist is "not found" on the next request

        def fetch() -> str | None:
            response = self._get(f"/commits/{_quote(ref)}", accept=SHA_ACCEPT)
            return response.text().strip() if response.status == 200 else None

        return self._cached(("resolve", ref), fetch)

    # -- runs and jobs ------------------------------------------------------------------------------

    def _present_run(self, run: dict[str, Any]) -> JSON:
        return self.policy.neutralize(redact_run(run))

    def get_run(self, run_id: int) -> JSON | NotAvailable:
        number = _as_id(run_id)
        if number is None:
            return NotAvailable(f"run {run_id}", NOT_FOUND)
        response = self._get(f"/actions/runs/{number}")
        if response.status != 200:
            return NotAvailable(f"run {run_id}", NOT_FOUND)
        return self._present_run(response.json())

    def get_jobs(self, run_id: int) -> JSON | NotAvailable:
        number = _as_id(run_id)
        if number is None:
            return NotAvailable(f"jobs of run {run_id}", NOT_FOUND)
        first, jobs = self.client.get_pages(f"{self._base}/actions/runs/{number}/jobs",
                                            {"filter": "all", "per_page": PER_PAGE}, "jobs")
        if first.status in _MISSING:
            return NotAvailable(f"jobs of run {run_id}", NOT_FOUND)
        if first.status != 200:
            raise GitHubError(f"jobs of run {run_id}: HTTP {first.status}", first.status)
        return self.policy.neutralize(redact_jobs({"total_count": first.json()["total_count"], "jobs": jobs}))

    def list_runs(self, branch: str = DEFAULT_BRANCH, limit: int = 100) -> JSON | NotAvailable:
        if limit <= 0:
            return {"total_count": 0, "workflow_runs": []}
        first, runs = self.client.get_pages(f"{self._base}/actions/runs",
                                            {"branch": branch, "per_page": min(PER_PAGE, limit)},
                                            "workflow_runs", limit=limit)
        if first.status in _MISSING:
            return NotAvailable(f"runs on {branch}", NOT_FOUND)
        if first.status != 200:
            raise GitHubError(f"runs on {branch}: HTTP {first.status}", first.status)
        return {"total_count": first.json()["total_count"], "workflow_runs": [self._present_run(r) for r in runs]}

    def get_job_log(self, job_id: int) -> str | NotAvailable:
        number = _as_id(job_id)
        if number is None:
            return NotAvailable(f"log of job {job_id}", NOT_FOUND)

        def fetch() -> str | NotAvailable:
            response = self._get(f"/actions/jobs/{number}/logs")
            if response.status == 410:
                return NotAvailable(f"log of job {job_id}", "the log is no longer available on GitHub (expired)")
            if response.status != 200:
                return NotAvailable(f"log of job {job_id}", NOT_FOUND)
            text = response.body.decode("utf-8-sig", errors="replace")
            return scrub_lines(self.policy.neutralize(text))

        return self._cached(("log", str(number)), fetch)

    # -- commits and diffs --------------------------------------------------------------------------

    def _diff_payload(self, files: list[dict[str, Any]], truncated: bool = False) -> JSON:
        """The visible files of a diff, GitHub-style, plus a marker if any were withheld."""
        shown, hidden = [], 0
        for f in files:
            names = [f["filename"], *([f["previous_filename"]] if f.get("previous_filename") else [])]
            if any(self.policy.is_blocked(name) for name in names):
                hidden += 1
                continue
            patch = f.get("patch")
            shown.append({
                "filename": f["filename"],
                "status": f["status"],
                "additions": f["additions"],
                "deletions": f["deletions"],
                "patch": None if patch is None else scrub_lines(patch),
            })
        payload: JSON = {"files": shown}
        if hidden:
            payload["hidden_files"] = hidden_files_marker(hidden)
        if truncated:
            payload["files_note"] = f"GitHub lists at most {COMPARE_FILE_LIMIT} files of a comparison"
        return payload

    def get_commit(self, sha: str) -> JSON | NotAvailable:
        full = self._resolve(sha)
        if full is None:
            return NotAvailable(f"commit {sha}", NOT_FOUND)

        def fetch() -> JSON | NotAvailable:
            first, files = self.client.get_pages(f"{self._base}/commits/{full}", {"per_page": PER_PAGE}, "files")
            if first.status != 200:
                return NotAvailable(f"commit {sha}", NOT_FOUND)
            data = first.json()
            commit: JSON = {
                "sha": data["sha"],
                "tree_sha": data["commit"]["tree"]["sha"],
                "author_date": data["commit"]["author"]["date"],
                "parents": [parent["sha"] for parent in data["parents"]],
                "message": REDACTED,
            }
            return self.policy.neutralize(commit | self._diff_payload(files))

        return self._cached(("commit", full), fetch)

    def compare(self, base: str, head: str) -> JSON | NotAvailable:
        base_sha, head_sha = self._resolve(base), self._resolve(head)
        if base_sha is None or head_sha is None:
            return NotAvailable(f"compare {base}...{head}", NOT_FOUND)

        def fetch() -> JSON | NotAvailable:
            response = self._get(f"/compare/{base_sha}...{head_sha}")
            if response.status != 200:
                return NotAvailable(f"compare {base}...{head}", NOT_FOUND)
            files = response.json().get("files") or []
            payload = self._diff_payload(files, truncated=len(files) >= COMPARE_FILE_LIMIT)
            return self.policy.neutralize({"base_commit": base_sha, "head_commit": head_sha} | payload)

        return self._cached(("compare", base_sha, head_sha), fetch)

    # -- files ------------------------------------------------------------------------------------

    def _tree(self, sha: str) -> dict[str, dict[str, Any]] | None:
        """The served entries of the commit's tree, by path; None if there is no such tree.

        Blocked paths are left out, and so is a directory with nothing served under it (one that holds only
        blocked files), as the replay's ``released_tree`` leaves out a directory that holds nothing.
        """

        def fetch() -> dict[str, dict[str, Any]] | None:
            response = self._get(f"/git/trees/{sha}", {"recursive": "1"})
            if response.status != 200:
                return None
            data = response.json()
            if data.get("truncated"):
                raise GitHubError(f"the tree of {sha} is too large for one request (truncated by GitHub)")
            entries = {e["path"]: e for e in data["tree"] if not self.policy.is_blocked(e["path"])}
            leaves = [p.split("/") for p, e in entries.items() if e["type"] != "tree"]
            dirs = {"/".join(parts[:i]) for parts in leaves for i in range(1, len(parts))}
            return {p: e for p, e in entries.items() if e["type"] != "tree" or p in dirs}

        return self._cached(("tree", sha), fetch)

    def _blob(self, oid: str) -> bytes:
        def fetch() -> bytes:
            response = self._get(f"/git/blobs/{_quote(oid)}")
            if response.status != 200:
                raise GitHubError(f"blob {oid} of a listed tree entry: HTTP {response.status}", response.status)
            data = response.json()
            if data.get("encoding") != "base64":
                raise GitHubError(f"blob {oid}: unexpected encoding {data.get('encoding')!r}")
            return base64.b64decode(data["content"])

        return self._cached(("blob", oid), fetch)

    def get_file(self, path: str, ref: str | None = None) -> JSON | NotAvailable:
        what = f"{path} at {ref or DEFAULT_BRANCH}"
        clean = str(path).replace("\\", "/").strip("/")
        if clean and any(part in ("", ".", "..") for part in clean.split("/")):
            return NotAvailable(what, "invalid path")
        if self.policy.is_blocked(clean):
            return NotAvailable(what, NOT_FOUND)
        sha = self._resolve(ref)
        tree = self._tree(sha) if sha is not None else None
        if tree is None:
            return NotAvailable(what, NOT_FOUND)
        if clean:
            entry = tree.get(clean)
            if entry is None:
                return NotAvailable(what, NOT_FOUND)
            kind = entry["type"]
        else:
            kind = "tree"
        if kind == "blob":
            data = self.policy.neutralize_bytes(self._blob(entry["sha"]))
            encoding, content = _decode(data)
            if encoding != "base64":
                content = scrub_lines(content)
            return self.policy.neutralize({"type": "file", "path": clean, "sha": entry["sha"], "size": len(data),
                                           "encoding": encoding, "content": content})
        if kind == "tree":
            return {"type": "dir", "path": clean, "entries": self._listing(tree, clean)}
        return NotAvailable(what, f"unsupported entry type {kind}")

    def _listing(self, tree: dict[str, dict[str, Any]], directory: str) -> list[JSON]:
        """The children of ``directory`` in git order, as ``Git.ls_tree`` lists them."""
        children = [("", e["type"], e["sha"], name) for name, e in tree.items()
                    if name.rpartition("/")[0] == directory and e["type"] in ("blob", "tree")]
        return [{"name": name.rsplit("/", 1)[-1], "path": name, "type": "dir" if kind == "tree" else "file"}
                for _, kind, _, name in sorted(children, key=_git_order)]
