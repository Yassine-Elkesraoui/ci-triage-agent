"""Where a comment goes, and the dry run.

The target is read from the raw run (read token): the run's first pull request if it has one, else its head commit.
- **Dry run** (``DRY_RUN=1``, the default): the comment is printed with its target, and nothing is sent to GitHub.
- **Posting** (``DRY_RUN=0``) uses the write token only. Existing comments on the target are read first, and if
  one holds the run's marker, nothing is posted. Then one POST is sent, never retried.
  - Pull request: ``GET``/``POST /repos/{repo}/issues/{number}/comments``.
  - Commit: ``GET``/``POST /repos/{repo}/commits/{sha}/comments``.
"""

from __future__ import annotations

import sys
from collections.abc import Callable
from dataclasses import dataclass

from ci_triage.live.http import GitHubClient, GitHubError
from ci_triage.service.comment import marker
from ci_triage.service.records import PostResult


@dataclass(frozen=True)
class Target:
    kind: str  # "pull_request" or "commit"
    ref: str  # the PR number or the commit sha
    repo: str

    @property
    def label(self) -> str:
        return f"pull request #{self.ref}" if self.kind == "pull_request" else f"commit {self.ref}"

    @property
    def comments_path(self) -> str:
        if self.kind == "pull_request":
            return f"/repos/{self.repo}/issues/{self.ref}/comments"
        return f"/repos/{self.repo}/commits/{self.ref}/comments"


def find_target(read: GitHubClient, repo: str, run_id: int) -> Target:
    response = read.get(f"/repos/{repo}/actions/runs/{int(run_id)}")
    if response.status != 200:
        raise GitHubError(f"run {run_id}: HTTP {response.status}", response.status)
    run = response.json()
    pulls = [p for p in run.get("pull_requests") or [] if isinstance(p, dict) and p.get("number")]
    if pulls:
        return Target("pull_request", str(int(pulls[0]["number"])), repo)
    return Target("commit", str(run["head_sha"]), repo)


class Poster:
    def __init__(self, read: GitHubClient, write: GitHubClient | None, dry_run: bool = True,
                 out: Callable[[str], None] | None = None) -> None:
        if not dry_run and write is None:
            raise ValueError("posting needs the write client (GITHUB_WRITE_TOKEN)")
        self.read, self.write, self.dry_run = read, write, dry_run
        self.out = out or (lambda text: print(text, file=sys.stdout, flush=True))

    def deliver(self, repo: str, run_id: int, comment: str) -> PostResult:
        try:
            target = find_target(self.read, repo, run_id)
        except GitHubError as error:
            return PostResult(action="failed", reason=f"could not find where to comment: {error}")
        if self.dry_run:
            self.out(f"--- DRY RUN: would comment on {target.label} of {repo} ---\n{comment}--- end of comment ---")
            return PostResult(action="printed", target=target.label, reason="DRY_RUN=1: printed, not posted")
        assert self.write is not None
        try:
            first, comments = self.write.get_pages(target.comments_path, {"per_page": 100}, None)
            if first.status != 200:
                return PostResult(action="failed", target=target.label,
                                  reason=f"could not read existing comments: HTTP {first.status}")
            if any(marker(run_id) in (c.get("body") or "") for c in comments):
                return PostResult(action="skipped", target=target.label, reason="a comment for this run exists")
            response = self.write.post_json(target.comments_path, {"body": comment})
        except GitHubError as error:
            return PostResult(action="failed", target=target.label, reason=str(error))
        if response.status != 201:
            return PostResult(action="failed", target=target.label, reason=f"POST answered HTTP {response.status}")
        return PostResult(action="posted", target=target.label, url=response.json().get("html_url"))
