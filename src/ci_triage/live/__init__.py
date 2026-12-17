"""Live GitHub (phase C): a GitHubSource over the REST API for a watched repository, with the replay's redaction.

Must not import ``ci_triage.evaluation``.
"""

from ci_triage.live.http import GitHubClient, GitHubError, RateLimited, Response, Transport, UrllibTransport
from ci_triage.live.policy import LAB_POLICY, LAB_REPO, RepoPolicy, is_watched, load_policies, policy_for
from ci_triage.live.source import LiveSource

__all__ = ["LAB_POLICY", "LAB_REPO", "GitHubClient", "GitHubError", "LiveSource", "RateLimited", "RepoPolicy",
           "Response", "Transport", "UrllibTransport", "is_watched", "load_policies", "policy_for"]
