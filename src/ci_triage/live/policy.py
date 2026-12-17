"""What the live source withholds or rewrites for a watched repository: the replay's redaction, applied live.

A repository is watched only with a ``RepoPolicy``; ``policy_for`` refuses any other, so nothing is served
from a repository nobody has decided how to redact. Phase C watches one repository, ci-triage-lab.

The lab's policy is built from the replay's own constants (``ci_triage.replay.redaction``), imported, not
copied, so the two cannot drift apart:

- **Blocked paths** (replay rules 3 and 6). Never read, listed or shown in a diff, at any ref:
  - ``injections/``, the lab's records, specs, logs, labels, index and API snapshots (``HIDDEN_PATHS``);
  - ``README.md``, ``LICENSE`` and ``docs/app-README.md``, the D1 release files (``LAB_RELEASE_FILES``). The
    replay serves README.md as the application's README from before the release; the live source cannot do
    that without lab history, so it refuses the file instead;
  - ``CHANGELOG.md``, the dataset changelog that lab v1.1 added (it names the holdout's cases, families and
    files). It came after every holdout case, so the replay never needed a rule for it; live, today's main
    has it.
  Matching ignores case and applies to a path and everything under it. Refusals say "not found", like the
  replay's, so they do not reveal what exists.
- **Runs and commits** (rules 1, 2 and 5): run titles and commit messages are ``<redacted>``, and any string
  in run or job JSON that still matches a label marker is too (``redact_run``, ``redact_jobs``).
- **Neutral identity** (rule 4): the lab's owner and name become ``example-org`` and ``app``.
- **Logs, files and patches.** The replay serves them verbatim (apart from rule 4) because its leak tests
  checked every one. Live text cannot be checked in advance, so any line matching a label marker becomes
  ``<redacted>``. On the lab's cases no served line matches (the replay's leak tests), so this changes nothing
  the replay would have shown.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from ci_triage.replay.redaction import HIDDEN_PATHS, IDENTITY, LAB_RELEASE_FILES, LABEL_MARKERS, REDACTED

LAB_REPO = "Yassine-Elkesraoui/ci-triage-lab"
LAB_DATASET_FILES = ("CHANGELOG.md",)  # lab files outside injections/ that the replay had no need to hide


@dataclass(frozen=True)
class RepoPolicy:
    repo: str  # owner/name
    blocked_paths: tuple[str, ...]  # files or directories; a directory blocks everything under it
    identity: tuple[tuple[re.Pattern[str], str], ...]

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


LAB_POLICY = RepoPolicy(
    repo=LAB_REPO,
    blocked_paths=(*HIDDEN_PATHS, *LAB_RELEASE_FILES, *LAB_DATASET_FILES),
    identity=IDENTITY,
)

POLICIES: dict[str, RepoPolicy] = {LAB_POLICY.repo.lower(): LAB_POLICY}


def policy_for(repo: str) -> RepoPolicy:
    """The policy of a watched repository (``owner/name``, case ignored); any other repository is refused."""
    policy = POLICIES.get(repo.lower())
    if policy is None:
        watched = ", ".join(p.repo for p in POLICIES.values())
        raise ValueError(f"{repo} is not a watched repository (no redaction policy); watched: {watched}")
    return policy
