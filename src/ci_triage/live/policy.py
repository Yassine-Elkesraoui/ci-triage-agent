"""What the live source withholds or rewrites for a repository: the replay's redaction, applied live, per repository.

The policies come from ``configs/live/repos.toml``, keyed by ``owner/name`` (case ignored). A repository with an
entry there is *watched*: the service acts on its failures. A repository without one gets ``RepoPolicy.none``:
nothing blocked and no identity rewrite, so the lab's blocks never apply to another repository. The lab's entry
lists the replay's own blocked paths (``ci_triage.replay.redaction``), and a test checks that it still does.

The lab's entry:
- **Blocked paths** (replay rules 3 and 6). Never read, listed or shown in a diff, at any ref:
  - ``injections/``, the lab's records, specs, logs, labels, index and API snapshots (``HIDDEN_PATHS``);
  - ``README.md``, ``LICENSE`` and ``docs/app-README.md``, the D1 release files (``LAB_RELEASE_FILES``). The
    replay serves README.md as the application's README from before the release; the live source cannot do
    that without lab history, so it refuses the file instead;
  - ``CHANGELOG.md``, the dataset changelog that lab v1.1 added (it names the holdout's cases, families and
    files). It came after every holdout case, so the replay never needed a rule for it;
  - ``CLAUDE.md`` (C2 decision 5), blocked before anyone edits it to describe the lab. The replay serves it.
  Matching ignores case and applies to a path and everything under it. Refusals say "not found", like the
  replay's, so they do not reveal what exists.
- **Neutral identity** (rule 4): the lab's owner and name become ``example-org`` and ``app``.

For every repository, watched or not:
- **Runs and commits** (rules 1, 2 and 5): run titles and commit messages are ``<redacted>``, and any string
  in run or job JSON that still matches a label marker is too (``redact_run``, ``redact_jobs``).
- **Logs, files and patches.** The replay serves them verbatim (apart from rule 4) because its leak tests
  checked every one. Live text cannot be checked in advance, so any line matching a label marker becomes
  ``<redacted>``. On the lab's cases no served line matches (the replay's leak tests), so this changes nothing
  the replay would have shown.
"""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from ci_triage.labpaths import REPO_ROOT
from ci_triage.replay.redaction import LABEL_MARKERS, REDACTED

LAB_REPO = "Yassine-Elkesraoui/ci-triage-lab"
REPOS_CONFIG = REPO_ROOT / "configs" / "live" / "repos.toml"


@dataclass(frozen=True)
class RepoPolicy:
    repo: str  # owner/name
    blocked_paths: tuple[str, ...]  # files or directories; a directory blocks everything under it
    identity: tuple[tuple[re.Pattern[str], str], ...]

    @classmethod
    def none(cls, repo: str) -> RepoPolicy:
        """The policy of a repository with no entry in the config: nothing blocked, no identity rewrite."""
        return cls(repo=repo, blocked_paths=(), identity=())

    def is_blocked(self, path: str) -> bool:
        clean = path.replace("\\", "/").strip("/").lower()
        return any(clean == blocked.lower() or clean.startswith(blocked.lower() + "/") for blocked in self.blocked_paths)

    def neutralize(self, value):  # noqa: ANN001, ANN201 - JSON-like value in, same shape out
        """Rule 4 with this repository's identity, over strings, dict keys and lists."""
        if isinstance(value, str):
            for pattern, replacement in self.identity:
                value = pattern.sub(replacement, value)
            return value
        if isinstance(value, dict):
            return {self.neutralize(key): self.neutralize(item) for key, item in value.items()}
        if isinstance(value, list):
            return [self.neutralize(item) for item in value]
        return value

    def neutralize_bytes(self, data: bytes) -> bytes:
        for pattern, replacement in self.identity:
            data = re.compile(pattern.pattern.encode(), pattern.flags & re.IGNORECASE).sub(replacement.encode(), data)
        return data


def scrub_lines(text: str) -> str:
    """``text`` with every line that matches a label marker replaced by ``<redacted>``; line breaks kept."""
    if not LABEL_MARKERS.search(text):
        return text
    return "".join(REDACTED + line[len(line.rstrip("\r\n")):] if LABEL_MARKERS.search(line) else line
                   for line in text.splitlines(keepends=True))


class _Replace(BaseModel):
    model_config = ConfigDict(extra="forbid")
    find: str = Field(min_length=3)
    replace: str


class _RepoEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    blocked_paths: list[str] = []
    identity: list[_Replace] = []


def load_policies(path: Path = REPOS_CONFIG) -> dict[str, RepoPolicy]:
    """The watched repositories' policies, by ``owner/name`` lower-cased."""
    data = tomllib.loads(Path(path).read_text(encoding="utf-8"))
    policies = {}
    for repo, raw in data.get("repos", {}).items():
        if repo.count("/") != 1:
            raise ValueError(f"{path}: {repo!r} is not owner/name")
        entry = _RepoEntry.model_validate(raw)
        policies[repo.lower()] = RepoPolicy(
            repo=repo,
            blocked_paths=tuple(p.replace("\\", "/").strip("/") for p in entry.blocked_paths),
            identity=tuple((re.compile(re.escape(r.find), re.IGNORECASE), r.replace) for r in entry.identity),
        )
    return policies


POLICIES: dict[str, RepoPolicy] = load_policies()
LAB_POLICY = POLICIES[LAB_REPO.lower()]


def is_watched(repo: str, policies: dict[str, RepoPolicy] | None = None) -> bool:
    return repo.lower() in (POLICIES if policies is None else policies)


def policy_for(repo: str, policies: dict[str, RepoPolicy] | None = None) -> RepoPolicy:
    """The configured policy of ``repo`` (``owner/name``, case ignored), else ``RepoPolicy.none``."""
    return (POLICIES if policies is None else policies).get(repo.lower()) or RepoPolicy.none(repo)
