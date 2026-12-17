"""The comment the service posts (or, in a dry run, prints) for one triage, built from its record only.

The layout separates what phase B validated from what it did not:
1. a hidden marker with the run id, so a run is never commented on twice;
2. the diagnosis: category, failing step and job, root cause, and the grounded evidence;
3. "Unverified suggestions": the suspect file and the recommended action. If the file is a test
   (``touches_test``), a line says to fix the app instead if the app's change was not intended.
   - The suggested fix is shown only with ``show_fix`` (setting ``SHOW_FIX``, default off), since phase B found it
     exact in only 1 of 21 scorable cases. Off, the section ends with ``NO_FIX`` instead. The record still stores
     the fix either way.
   - With ``show_fix`` on, the fix is shown too, and a fix that names or asserts like a test also gets the warning;
4. the footer: which path decided, the calls, tokens and time, phase B's holdout numbers for this setup
   (``HOLDOUT``), and a line saying the diagnosis is automated and can be wrong.

``HOLDOUT`` is copied from ``results/b3-analysis/b3-analysis.md`` (hybrid v1, Gemini, log-only; a test checks it).
On the 30 holdout cases this setup got the category right in 25, the suspect file in 13, and the exact fix in 1 of
the 21 cases whose fix is scored automatically ("restore" fixes; the 9 "remove" fixes need a judge and were never
scored). The footer says exactly that, so the file and the fix are not read as validated.

Text from the model or from logs is defused before it goes in:
- ``@name`` cannot notify anyone (a word joiner follows the ``@``);
- ``<!--`` cannot open a comment, so no quote can carry a fake marker for another run;
- code goes in fences longer than any backtick run inside it.

Grounding (``grounded``) is the grader's v1 rule, rewritten here because live code must not import the evaluation
package: a quote counts only if it appears verbatim, with "<n>| " line-number prefixes ignored, in a result of a
tool of its declared source.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from typing import Any

from ci_triage.diagnosis import Diagnosis, EvidenceSource
from ci_triage.predictors.rules import RULE_NAMES
from ci_triage.service.records import Quote, TriageRecord
from ci_triage.tools.models import ToolCall

MARKER = "<!-- ci-triage-agent:run-id={run_id} -->"
# Phase B holdout, hybrid v1, Gemini, log-only (results/b3-analysis/b3-analysis.md): (right, out of).
HOLDOUT = {"category": (25, 30), "suspect_file": (13, 30), "exact_fix": (1, 21)}
NO_FIX = ("No fix is suggested: in phase B, the fix was exact in only {right} of {scored} cases that could be "
          "scored.").format(right=HOLDOUT["exact_fix"][0], scored=HOLDOUT["exact_fix"][1])
TEST_WARNING = "This suggestion changes a test. If the app's change was not intended, fix the app instead."
_TEST_PATH = re.compile(r"(?:^|/)(?:tests?|__tests__|spec)/|(?:^|/)test_[^/]*$|_test\.[a-z]+$|\.(?:test|spec)\.[a-z]+$"
                        r"|(?:^|/)conftest\.py$", re.IGNORECASE)
_PATH_TOKEN = re.compile(r"[\w./-]+\.[A-Za-z]{1,5}")
DISCLAIMER = ("_This is an automated diagnosis by ci-triage-agent and it can be wrong. "
              "Check it before acting on it._")
SOURCE_TOOLS: dict[str, frozenset[str]] = {  # as in the grader
    EvidenceSource.LOG.value: frozenset({"get_job_log", "extract_failure_block"}),
    EvidenceSource.DIFF.value: frozenset({"get_commit", "compare"}),
    EvidenceSource.FILE.value: frozenset({"get_file"}),
    EvidenceSource.HISTORY.value: frozenset({"list_runs", "get_run", "get_jobs", "get_commit"}),
}
_LINE_NUMBER = re.compile(r"^\d+\| ", re.MULTILINE)
_BACKTICKS = re.compile(r"`+")


def marker(run_id: int) -> str:
    return MARKER.format(run_id=int(run_id))


# -- grounding ------------------------------------------------------------------------------------------------


def _strings(value: Any) -> Iterable[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)


def grounded(diagnosis: Diagnosis, calls: Sequence[ToolCall]) -> tuple[list[Quote], int]:
    """(the quotes found verbatim in what was read, how many were not)."""
    texts: dict[str, list[str]] = {}
    for call in calls:
        if not call.available:
            continue
        for text in _strings(call.output):
            texts.setdefault(call.tool, []).append(text)
            if (stripped := _LINE_NUMBER.sub("", text)) != text:
                texts[call.tool].append(stripped)
    kept, left_out = [], 0
    for evidence in diagnosis.evidence:
        quote = evidence.quote.strip()
        tools = SOURCE_TOOLS[evidence.source.value]
        if quote and any(quote in text for tool in tools for text in texts.get(tool, ())):
            kept.append(Quote(source=evidence.source.value, quote=quote))
        else:
            left_out += 1
    return kept, left_out


# -- defusing -------------------------------------------------------------------------------------------------


def defuse(text: str) -> str:
    """Model or log text made safe to show in a comment (see the module docstring)."""
    return text.replace("<!--", "<​!--").replace("@", "@⁠")


def inline(text: str) -> str:
    """``text`` as inline code."""
    text = defuse(" ".join(text.split()))
    fence = "`" * (max((len(m) for m in _BACKTICKS.findall(text)), default=0) + 1)
    pad = " " if text.startswith("`") or text.endswith("`") else ""
    return f"{fence}{pad}{text}{pad}{fence}"


def block(text: str) -> str:
    """``text`` as a fenced code block."""
    text = defuse(text.rstrip("\n"))
    fence = "`" * max(3, max((len(m) for m in _BACKTICKS.findall(text)), default=0) + 1)
    return f"{fence}text\n{text}\n{fence}"


# -- test files ----------------------------------------------------------------------------------------------


def is_test_path(path: str | None) -> bool:
    return bool(path) and bool(_TEST_PATH.search(path.replace("\\", "/").strip()))


def touches_test(diagnosis: Diagnosis, include_fix: bool = True) -> bool:
    """A heuristic: the suspect file is a test file, or (``include_fix``) the fix names one or asserts like a test."""
    if is_test_path(diagnosis.suspect_file):
        return True
    if not include_fix:
        return False
    fix = diagnosis.suggested_fix or ""
    return any(is_test_path(token) for token in _PATH_TOKEN.findall(fix)) or \
        any(line.lstrip().startswith("assert ") for line in fix.splitlines())


# -- the comment ----------------------------------------------------------------------------------------------


def decided_line(record: TriageRecord) -> str:
    if record.decided_by == "rules":
        name = RULE_NAMES.get(record.rule or "", "")
        return f"**Decided by rules** (rule {record.rule}: {name})."
    return f"**Decided by agent v2 (Gemini)**, model `{record.model}`, after the rules fell back (rule 7)."


def stats_line(record: TriageRecord) -> str:
    return (f"Model calls: {len(record.model_calls)} ({record.model_attempts} attempts) · "
            f"tokens in/out: {record.tokens_in:,}/{record.tokens_out:,} · "
            f"GitHub requests: {record.github_requests} · time: {record.wall_time_s:.1f} s · mode: {record.mode}")


def holdout_line() -> str:
    (cat, n), (file, n_file), (fix, n_fix) = HOLDOUT["category"], HOLDOUT["suspect_file"], HOLDOUT["exact_fix"]
    return (f"In our holdout evaluation (phase B, {n} cases, log-only) this setup got the category right in "
            f"{cat}/{n} cases, the suspect file in {file}/{n_file}, and the exact fix in {fix}/{n_fix} "
            f"(the cases whose fix could be scored automatically).")


def render(record: TriageRecord, show_fix: bool = False) -> str:
    """The comment for a record that holds a diagnosis; the suggested fix only with ``show_fix``."""
    if record.diagnosis is None:
        raise ValueError("no diagnosis, so no comment")
    d = Diagnosis.model_validate(record.diagnosis)
    lines = [marker(record.run_id),
             f"### CI triage: {d.category.value.replace('_', ' ')}",
             "",
             f"- **Category:** `{d.category.value}`",
             f"- **Failing step:** {inline(d.failing_step)} in job {inline(d.failing_job)}",
             "",
             f"**Root cause:** {defuse(' '.join(d.root_cause.split()))}",
             ""]
    if record.grounded_quotes:
        lines.append("**Evidence** (each quote found verbatim in what the triager read from GitHub):")
        for quote in record.grounded_quotes:
            lines += [f"- from the {quote.source}:", block(quote.quote)]
    else:
        lines.append("**Evidence:** _no quote could be found verbatim in what the triager read._")
    if record.quotes_left_out:
        noun = "quote" if record.quotes_left_out == 1 else "quotes"
        lines.append(f"_{record.quotes_left_out} {noun} left out: not found verbatim in what the triager read._")
    lines += ["",
              "#### Unverified suggestions",
              "",
              f"- **Suspect file:** {inline(d.suspect_file) if d.suspect_file else 'none named'}",
              f"- **Recommended action:** `{d.recommended_action.value}`"]
    if show_fix:
        lines += ["- **Suggested fix:**", "", block(d.suggested_fix) if d.suggested_fix else "_none suggested_"]
    lines.append("")
    if touches_test(d, include_fix=show_fix):
        lines += [f"> {TEST_WARNING}", ""]
    if not show_fix:
        lines += [f"_{NO_FIX}_", ""]
    lines += ["---", "", decided_line(record), "", stats_line(record), "", holdout_line(), "", DISCLAIMER]
    return "\n".join(lines) + "\n"
