"""What the MCP server's tools read, and how ``diagnose_run`` runs: live GitHub, or one phase B holdout case.

Both backends offer the tools agent v2 is offered in log-only mode, with its limits, because they are the same
``Toolkit``:
- the six log-only tools (``get_commit`` and ``compare`` are switched off, ``get_file`` reads only the commit under
  triage; ``tools/modes.py`` enforces this in the toolkit and again in the source);
- each tool's input model, so the same arguments, defaults and bounds (``max_lines`` at most 1,000, ``limit`` at
  most 100);
- the 4,000-character cap on each rendered result (``MAX_OUTPUT_CHARS``), and long lines clipped;
- a refusal, bad arguments or an API failure is a ``NotAvailableResult`` in the result, as the agent sees it.

What a backend cannot carry over is agent v2's loop: its 8 turns, its repeated-call guard and its 16,384-token
context belong to the agent, not to the tools. An MCP client runs its own loop.

**Live** (``--source live``). GitHub through the C1 live source with the read token (``GITHUB_TOKEN``), for the
watched repositories only (``configs/live/repos.toml``), each with its blocked paths and identity rewrite. Every
tool takes two more arguments, ``repo`` and ``triage_run_id``: the failing run whose commit is "the commit under
triage". One live source is kept per run, so paging a log costs one request. ``diagnose_run`` is the webhook
service's own ``Triager`` (hybrid v1 unchanged, log-only, the frozen agent v2 Gemini settings, pacing and the
daily cap in the runners' ledger), with nothing posted.

**Replay** (``--source replay --case inj-0NN``). One holdout case (lab v1.1, ``inj-061`` to ``inj-090``), served
exactly as the phase B runners served it: ``make_toolkit(ReplaySource(case, lab), case.eval_commit, log-only)``.
The case's scope is ReplaySource's (its own runs and commits, its baseline, nothing after its eval run), and the
lab's labels are never loaded. The tools take the agent's arguments only. The case id is never shown: the server
names only the run under triage and the replay's neutral identity (``example-org/app``). ``diagnose_run`` runs
hybrid v1 on a fresh toolkit of the same scope, as a phase B case ran.

Results of ``diagnose_run``: the triage record's summary as JSON, and the comment's Markdown, with the suggested
fix hidden in both (C2a decision 7).
"""

from __future__ import annotations

import json
import time
import urllib.parse
from collections.abc import Callable
from typing import Any, Protocol

from ci_triage.agent.config import LoadedAgentConfig, load_agent_config
from ci_triage.github_source import NotAvailable
from ci_triage.live.http import GitHubClient, GitHubError
from ci_triage.live.policy import POLICIES, is_watched
from ci_triage.live.source import LiveSource
from ci_triage.llm.calling import DailyCapReached
from ci_triage.predictors.base import CaseView
from ci_triage.predictors.hybrid import HybridPredictor
from ci_triage.replay import Case, LabData, ReplaySource
from ci_triage.service import comment as comment_mod
from ci_triage.service.events import TriageRequest
from ci_triage.service.records import TriageRecord, scrub
from ci_triage.service.settings import LEDGER_FILE, secret_values
from ci_triage.service.triage import AGENT_CONFIG, LIVE_MODE, Triager, gemini_caller, now, trace_record
from ci_triage.tools import Toolkit, make_toolkit
from ci_triage.tracing import span, traced_hybrid

DIAGNOSE_RUN = "diagnose_run"
REPLAY_REPO = "example-org/app"  # the replay's neutral identity (redaction rule 4)
TARGET_ARGS = ("repo", "triage_run_id")  # what a live tool takes on top of the agent's arguments

DIAGNOSE_DESCRIPTION = (
    "Diagnose one failed workflow run with hybrid v1 in log-only mode (rules v1, and agent v2 on Gemini only when "
    "the rules fall back), exactly as the webhook service does, and return the diagnosis as JSON and as the "
    "comment's Markdown. The suggested fix is hidden. Nothing is posted anywhere."
)
DIAGNOSE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "repo": {"type": "string", "description": "owner/name of the repository."},
        "run_id": {"type": "integer", "description": "Id of the failed workflow run."},
    },
    "required": ["repo", "run_id"],
    "additionalProperties": False,
}


class ToolError(Exception):
    """A call the server refuses before any tool runs (bad target, unwatched repository); shown as an MCP error."""


class Backend(Protocol):
    source: str  # "live" or "replay"
    instructions: str
    instructions_without_diagnose: str  # the same, for a server without diagnose_run

    def tool_definitions(self) -> list[dict[str, Any]]:
        """The tools besides ``diagnose_run``: name, description, input JSON schema."""

    def call(self, name: str, arguments: dict[str, Any]) -> str:
        """A tool's rendered JSON result, as agent v2 reads it. Raises ``ToolError``."""

    def diagnose(self, repo: Any, run_id: Any) -> dict[str, Any]:
        """``diagnose_run``: {"result": summary, "comment_markdown": text or None}. Raises ``ToolError``."""


# -- the model, built only when agent v2 runs --------------------------------------------------------------------


class LazyGeminiClient:
    """Agent v2's Gemini client, created on first use: a run the rules decide needs no ``GEMINI_API_KEY``."""

    backend = "gemini"

    def __init__(self, loaded: LoadedAgentConfig) -> None:
        self._loaded = loaded
        self._client = None
        self.requested_model = loaded.config.gemini.model

    def __getattr__(self, name: str) -> Any:
        if name.startswith("_"):
            raise AttributeError(name)
        if self._client is None:
            from ci_triage.llm.clients import GeminiClient

            g = self._loaded.config.gemini
            self._client = GeminiClient(g.model, thinking_level=g.thinking_level, seed=g.seed, timeout_s=g.timeout_s)
        return getattr(self._client, name)


def default_hybrid(loaded: LoadedAgentConfig | None = None) -> HybridPredictor:
    """Hybrid v1 with agent v2 on Gemini: the service's (``service.triage.gemini_hybrid``), with a lazy client."""
    from ci_triage.agent.loop_v2 import ToolAgentV2

    loaded = loaded or load_agent_config(AGENT_CONFIG)
    return HybridPredictor(ToolAgentV2(gemini_caller(loaded, LEDGER_FILE, client=LazyGeminiClient(loaded)), loaded))


# -- results ------------------------------------------------------------------------------------------------------


def _int(value: Any, what: str) -> int:
    if isinstance(value, bool):
        raise ToolError(f"{what} must be an integer")
    try:
        return int(value)
    except (TypeError, ValueError):
        raise ToolError(f"{what} must be an integer") from None


def summary(record: TriageRecord, source: str) -> dict[str, Any]:
    """The record's summary for an MCP client: the diagnosis without the suggested fix, and counts, not transcripts."""
    diagnosis = None
    if record.diagnosis is not None:
        diagnosis = {k: v for k, v in record.diagnosis.items() if k != "suggested_fix"}
    return {
        "source": source, "repo": record.repo, "run_id": record.run_id, "attempt": record.attempt,
        "head_sha": record.head_sha, "mode": record.mode, "status": record.status,
        "decided_by": record.decided_by, "rule": record.rule, "diagnosis": diagnosis, "suggested_fix_hidden": True,
        "grounded_quotes": [q.model_dump() for q in record.grounded_quotes], "quotes_left_out": record.quotes_left_out,
        "agent_status": record.agent_status, "agent_error": record.agent_error, "model": record.model,
        "model_calls": len(record.model_calls), "model_attempts": record.model_attempts,
        "tokens_in": record.tokens_in, "tokens_out": record.tokens_out,
        "tool_calls": [call["tool"] for call in record.tool_calls], "github_requests": record.github_requests,
        "wall_time_s": record.wall_time_s, "errors": record.errors, "config": record.config, "posted": False,
    }


def finish(record: TriageRecord, source: str) -> dict[str, Any]:
    """The ``diagnose_run`` answer for ``record``; the comment only with a diagnosis, and never with the fix."""
    markdown = comment_mod.render(record, show_fix=False) if record.diagnosis is not None else None
    return {"result": summary(record, source), "comment_markdown": markdown}


def scrubbed(text: str) -> str:
    """``text`` with every secret in the environment replaced, as records are (none should be there)."""
    return scrub(text, secret_values())


# -- live ---------------------------------------------------------------------------------------------------------


class LiveBackend:
    source = "live"

    def __init__(self, read_token: str | None, *, hybrid: HybridPredictor | None = None,
                 client_factory: Callable[[], GitHubClient] | None = None, policies: dict | None = None) -> None:
        self._client_factory = client_factory or (lambda: GitHubClient(read_token))
        self._hybrid = hybrid
        self.policies = POLICIES if policies is None else policies
        self._toolkits: dict[tuple[str, int], Toolkit] = {}
        watched = ", ".join(policy.repo for policy in self.policies.values()) or "none"
        self.instructions = (
            "Read-only CI triage tools over live GitHub Actions runs, in log-only mode: the tools agent v2 uses, "
            "with its limits. Watched repositories: " + watched + ". The tools take repo (owner/name) and "
            "triage_run_id, the failed run under triage; get_file reads only that run's commit. "
            "Some paths are blocked per repository, and owner and repository names are neutralised in results."
        )
        self.instructions_without_diagnose = self.instructions
        self.instructions += (" diagnose_run takes repo and run_id instead: it runs hybrid v1 on that run and posts "
                              "nothing.")

    @property
    def hybrid(self) -> HybridPredictor:
        if self._hybrid is None:
            self._hybrid = default_hybrid()
        return self._hybrid

    def tool_definitions(self) -> list[dict[str, Any]]:
        definitions = []
        for definition in make_toolkit(_NoSource(), "", LIVE_MODE).tool_definitions():
            schema = json.loads(json.dumps(definition["input_schema"]))
            schema["properties"] = {
                "repo": {"type": "string", "description": "owner/name of a watched repository."},
                "triage_run_id": {"type": "integer", "description": "Id of the failed workflow run under triage."},
                **schema.get("properties", {}),
            }
            schema["required"] = [*TARGET_ARGS, *schema.get("required", [])]
            definitions.append({**definition, "input_schema": schema})
        return definitions

    def _repo(self, repo: Any) -> str:
        if not isinstance(repo, str) or repo.count("/") != 1:
            raise ToolError("repo must be owner/name")
        if not is_watched(repo, self.policies):
            raise ToolError(f"repository {repo} is not watched (configs/live/repos.toml)")
        return repo

    def _toolkit(self, repo: str, run_id: int) -> Toolkit:
        key = (repo.lower(), run_id)
        if key not in self._toolkits:
            try:
                source = LiveSource(repo, run_id, self._client_factory(), self.policies[repo.lower()])
            except (GitHubError, ValueError) as error:
                raise ToolError(f"cannot open run {run_id} of {repo}: {error}") from None
            self._toolkits[key] = make_toolkit(source, source.target.head_sha, LIVE_MODE)
        return self._toolkits[key]

    def call(self, name: str, arguments: dict[str, Any]) -> str:
        arguments = dict(arguments or {})
        repo, run_id = arguments.pop("repo", None), arguments.pop("triage_run_id", None)
        toolkit = self._toolkit(self._repo(repo), _int(run_id, "triage_run_id"))
        return scrubbed(toolkit.call_json(name, arguments))

    def diagnose(self, repo: Any, run_id: Any) -> dict[str, Any]:
        repo, run_id = self._repo(repo), _int(run_id, "run_id")
        owner, name = (urllib.parse.quote(part, safe="") for part in repo.split("/"))
        path = f"/repos/{owner}/{name}/actions/runs/{run_id}"
        try:  # its own client, so the record counts only the triage's requests, as the service's does
            response = self._client_factory().get(path)
            reason = None if response.status == 200 else f"GET {path}: HTTP {response.status}"
        except GitHubError as error:
            reason = str(error)
        if reason is not None:
            record = TriageRecord(repo=repo, run_id=run_id, attempt=0, head_sha="", received_at=now(),
                                  status="github_error", errors=[reason])
            return json.loads(scrubbed(json.dumps(finish(record, self.source))))
        run = response.json()
        request = TriageRequest(repo=repo, run_id=run_id, attempt=int(run.get("run_attempt") or 1),
                                head_sha=str(run["head_sha"]), delivery=None)
        record = Triager(self.hybrid, self._client_factory).run(request)
        return json.loads(scrubbed(json.dumps(finish(record, self.source))))


# -- replay -------------------------------------------------------------------------------------------------------


class ReplayBackend:
    source = "replay"

    def __init__(self, case: Case, lab: LabData, *, hybrid: HybridPredictor | None = None) -> None:
        self._case, self._lab = case, lab
        self._hybrid = hybrid
        self.run_id = case.eval_run_id
        self.toolkit = self._new_toolkit()  # the session's: one case, like one phase B case
        self.instructions = (
            f"Read-only CI triage tools over a replay of one failed GitHub Actions run: run {self.run_id} of "
            f"{REPLAY_REPO}, in log-only mode, as GitHub looked when that run finished. These are the tools "
            "agent v2 uses, with its limits; get_file reads only the run's commit."
        )
        self.instructions_without_diagnose = self.instructions
        self.instructions += " diagnose_run runs hybrid v1 on that run and posts nothing."

    @property
    def hybrid(self) -> HybridPredictor:
        if self._hybrid is None:
            self._hybrid = default_hybrid()
        return self._hybrid

    def _new_toolkit(self) -> Toolkit:
        return make_toolkit(ReplaySource(self._case, self._lab), self._case.eval_commit, LIVE_MODE)

    def tool_definitions(self) -> list[dict[str, Any]]:
        return self.toolkit.tool_definitions()

    def call(self, name: str, arguments: dict[str, Any]) -> str:
        return self.toolkit.call_json(name, arguments)

    def diagnose(self, repo: Any, run_id: Any) -> dict[str, Any]:
        if not isinstance(repo, str) or repo.lower() != REPLAY_REPO:
            raise ToolError(f"this replay serves {REPLAY_REPO} only")
        if _int(run_id, "run_id") != self.run_id:
            raise ToolError(f"this replay serves run {self.run_id} only")
        with span("triage", **{"ci_triage.source": "replay", "ci_triage.run_id": self.run_id,
                               "ci_triage.mode": LIVE_MODE.value}) as s:
            record = self._diagnose()
            trace_record(s, record)
        return json.loads(scrubbed(json.dumps(finish(record, self.source))))

    def _diagnose(self) -> TriageRecord:
        loaded = self.hybrid.agent.loaded
        record = TriageRecord(repo=REPLAY_REPO, run_id=self.run_id, attempt=1, head_sha=self._case.eval_commit,
                              mode=LIVE_MODE.value, received_at=now(), started_at=now(),
                              model=self.hybrid.agent.caller.client.requested_model,
                              config={"agent_config_sha256": loaded.sha256,
                                      "agent_prompt_sha256": loaded.prompt.sha256})
        start = time.perf_counter()
        toolkit = self._new_toolkit()
        try:
            outcome = traced_hybrid(self.hybrid).run(CaseView(run_id=self.run_id), toolkit)
            Triager._fill(record, outcome, toolkit)  # noqa: SLF001 - the service's own record filling
        except Exception as error:  # noqa: BLE001 - the server keeps running; the result says what broke
            record.status = "cap_reached" if isinstance(error, DailyCapReached) else "error"
            record.errors.append(f"{type(error).__name__}: {error}"[:1000])
        record.tool_calls = [call.model_dump(mode="json") for call in toolkit.calls]
        record.wall_time_s = round(time.perf_counter() - start, 3)
        record.finished_at = now()
        return record


# -- helpers --------------------------------------------------------------------------------------------------------


class _NoSource:
    """A source that serves nothing: only to list the tools' definitions."""

    def __getattr__(self, name: str) -> Callable[..., NotAvailable]:
        return lambda *args, **kwargs: NotAvailable(name, "no source")
