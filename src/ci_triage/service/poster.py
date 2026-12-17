"""Where a comment goes, and the dry run.

The targets are read from the raw run with the read token: the run's pull request first, if it has one, then its
head commit.
- **Dry run** (``DRY_RUN=1``, the default): the comment is printed with the first target, and nothing is sent to
  GitHub.
- **Posting** (``DRY_RUN=0``) uses the write token only, one target at a time:
  - Pull request: ``GET``/``POST /repos/{repo}/issues/{number}/comments``.
  - Commit: ``GET``/``POST /repos/{repo}/commits/{sha}/comments``.
  - Existing comments on the target are read first; if one holds the run's marker, nothing is posted ("skipped").
    Then one POST is sent, never retried.
  - Only a definite refusal (403, 404 or 422) moves on to the next target. A timeout or a 5xx may have created
    the comment, so it stops there ("failed"), rather than risk a second comment elsewhere.
  - When every target was refused and a refusal was a 403, the result is ``not_posted`` with reason
    ``permission``. The service does not ask for more permissions, and the local record is kept either way.
"""

from __future__ import annotations

import sys
from collections.abc import Callable
from dataclasses import dataclass

from ci_triage.live.http import GitHubClient, GitHubError
from ci_triage.service.comment import marker
from ci_triage.service.records import PostResult

REFUSED = (403, 404, 422)  # definite: nothing was created, so the next target may be tried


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


def find_targets(read: GitHubClient, repo: str, run_id: int) -> list[Target]:
    """The run's pull request (the first, if any), then its head commit."""
    response = read.get(f"/repos/{repo}/actions/runs/{int(run_id)}")
    if response.status != 200:
        raise GitHubError(f"run {run_id}: HTTP {response.status}", response.status)
    run = response.json()
    pulls = [p for p in run.get("pull_requests") or [] if isinstance(p, dict) and p.get("number")]
    targets = [Target("pull_request", str(int(pulls[0]["number"])), repo)] if pulls else []
    return targets + [Target("commit", str(run["head_sha"]), repo)]


class Poster:
    def __init__(self, read: GitHubClient, write: GitHubClient | None, dry_run: bool = True,
                 out: Callable[[str], None] | None = None) -> None:
        if not dry_run and write is None:
            raise ValueError("posting needs the write client (GITHUB_WRITE_TOKEN)")
        self.read, self.write, self.dry_run = read, write, dry_run
        self.out = out or (lambda text: print(text, file=sys.stdout, flush=True))

    def deliver(self, repo: str, run_id: int, comment: str) -> PostResult:
        try:
            targets = find_targets(self.read, repo, run_id)
        except GitHubError as error:
            return PostResult(action="failed", reason=f"could not find where to comment: {error}")
        if self.dry_run:
            self.out(f"--- DRY RUN: would comment on {targets[0].label} of {repo} ---\n{comment}--- end of comment ---")
            return PostResult(action="printed", target=targets[0].label, reason="DRY_RUN=1: printed, not posted",
                              attempts=[f"{t.label}: not tried (dry run)" for t in targets])
        attempts, statuses = [], []
        for target in targets:
            result, status = self._try(target, run_id, comment)
            attempts.append(f"{target.label}: {result.action if status is None else f'HTTP {status}'}")
            if status is None or status not in REFUSED:  # posted, skipped, or a failure that may have posted
                result.attempts = attempts
                return result
            statuses.append(status)
        if 403 in statuses:
            return PostResult(action="not_posted", target=targets[-1].label, reason="permission", attempts=attempts)
        return PostResult(action="failed", target=targets[-1].label,
                          reason=f"every target refused: HTTP {statuses}", attempts=attempts)

    def _try(self, target: Target, run_id: int, comment: str) -> tuple[PostResult, int | None]:
        """(result, the refusing HTTP status or None)."""
        assert self.write is not None
        try:
            first, comments = self.write.get_pages(target.comments_path, {"per_page": 100}, None)
            if first.status != 200:
                return PostResult(action="failed", target=target.label,
                                  reason=f"could not read existing comments: HTTP {first.status}"), first.status
            if any(marker(run_id) in (c.get("body") or "") for c in comments):
                return PostResult(action="skipped", target=target.label, reason="a comment for this run exists"), None
            response = self.write.post_json(target.comments_path, {"body": comment})
        except GitHubError as error:
            return PostResult(action="failed", target=target.label, reason=str(error)), None
        if response.status == 201:
            return PostResult(action="posted", target=target.label, url=response.json().get("html_url")), None
        return PostResult(action="failed", target=target.label,
                          reason=f"POST answered HTTP {response.status}"), response.status
