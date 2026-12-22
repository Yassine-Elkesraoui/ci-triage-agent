"""The MCP server (C3), offline: the tool list and schemas, blocked paths refused through MCP, the replay's scope
(no tool reaches another case or any label), and diagnose_run with a scripted model. Every call goes through a
real MCP client (the SDK's in-memory transport, and once over stdio). GitHub is the recorded inj-086 responses, the
model is scripted, and the network is blocked."""

from __future__ import annotations

import ast
import json
import sys

import anyio
import pytest
from conftest import ALL_CASES, HOLDOUT_CASES, LAB
from live_cassette import CASE_ID, DATA, CassetteTransport, forbid_network
from test_leak import leaks
from test_scope import EXTRA_RUN, OWNED

from ci_triage.agent.config import load_agent_config
from ci_triage.agent.loop import tool_specs
from ci_triage.agent.loop_v2 import SUBMIT, ToolAgentV2, no_retry_rule
from ci_triage.labpaths import REPO_ROOT
from ci_triage.live import LAB_POLICY, LAB_REPO, GitHubClient
from ci_triage.llm.calling import CallLedger, ModelCaller
from ci_triage.llm.clients import FakeClient, FakeTurn
from ci_triage.mcpserver import DIAGNOSE_RUN, LiveBackend, ReplayBackend, build_server
from ci_triage.mcpserver.__main__ import build_backend
from ci_triage.mcpserver.backends import REPLAY_REPO, LazyGeminiClient
from ci_triage.predictors.base import CaseView
from ci_triage.predictors.hybrid import HybridPredictor
from ci_triage.replay import ReplaySource
from ci_triage.replay.source import OUT_OF_SCOPE
from ci_triage.service import comment as comment_mod
from ci_triage.service.events import TriageRequest
from ci_triage.service.triage import Triager
from ci_triage.tools import TOOLS, Mode, make_toolkit
from ci_triage.tools.modes import LOG_ONLY_REASON, LOG_ONLY_REMOVED

V2 = load_agent_config(REPO_ROOT / "configs" / "agent_v2.toml")


def _child_env() -> dict[str, str]:
    """A stdio child's environment: the SDK's safe default, with tracing off so no test writes to traces/."""
    from mcp.client.stdio import get_default_environment

    return {**get_default_environment(), "TRACING": "0"}


CHILD_ENV = _child_env()
LIVE_CASE = next(case for case in ALL_CASES if case.case_id == CASE_ID)  # inj-086, the recorded live responses
FALLBACK_CASE = next(case for case in HOLDOUT_CASES if case.case_id == "inj-061")  # rules v1 fall back (rule 7)
RULES_CASE = next(case for case in HOLDOUT_CASES if case.case_id == "inj-071")  # rules v1 decide (rule 4)
ANSWER = {
    "category": "real_regression", "confidence": 0.9, "failing_job": "Import & route smoke tests",
    "failing_step": "Run smoke tests", "suspect_file": "api/main.py", "evidence": [{"source": "log", "quote": "x"}],
    "root_cause": "A scripted answer.", "suggested_fix": "SECRET-LOOKING FIX LINE", "recommended_action": "fix_code",
}


@pytest.fixture(autouse=True)
def _offline(monkeypatch):
    forbid_network(monkeypatch, allow_loopback=True)  # asyncio's self-pipe on Windows connects to 127.0.0.1


def scripted_hybrid(answers=()) -> HybridPredictor:
    client = FakeClient(script=list(answers), backend="gemini", requested_model="gemini-3.5-flash-lite")
    caller = ModelCaller(client, temperature=0.0, max_output_tokens=V2.config.generation.max_output_tokens,
                         retry=V2.config.retry, context_tokens=V2.config.context.context_tokens, sleep=lambda _: None,
                         secrets=[], no_retry=no_retry_rule(V2))
    return HybridPredictor(ToolAgentV2(caller, V2))


def live_backend(hybrid=None):
    cassette = CassetteTransport(DATA / f"{CASE_ID}.json")
    backend = LiveBackend(None, hybrid=hybrid or scripted_hybrid(),
                          client_factory=lambda: GitHubClient("read-token-for-tests", transport=cassette))
    return backend, cassette


def session(backend, steps):
    """Run ``steps(client)`` (an async function) against ``backend``'s server through an in-memory MCP client."""
    from mcp.client import Client

    async def main():
        async with Client(build_server(backend)) as client:
            return await steps(client)

    return anyio.run(main)


def call_all(backend, calls):
    """[(name, arguments)] -> [CallToolResult], in one MCP session."""
    async def steps(client):
        return [await client.call_tool(name, args) for name, args in calls]
    return session(backend, steps)


def text(result) -> str:
    return result.content[0].text


def parsed(result) -> dict:
    return json.loads(text(result))


# -- the tool list and schemas --------------------------------------------------------------------------------------


def test_replay_lists_exactly_agent_v2s_log_only_tools_and_diagnose_run():
    backend = ReplayBackend(FALLBACK_CASE, LAB, hybrid=scripted_hybrid())
    tools = session(backend, lambda client: client.list_tools()).tools
    agent = make_toolkit(ReplaySource(FALLBACK_CASE, LAB), FALLBACK_CASE.eval_commit, Mode.LOG_ONLY)
    offered = {spec.name for spec in tool_specs(agent)}  # what agent v2 is offered in log-only mode
    assert offered == set(TOOLS) - set(LOG_ONLY_REMOVED)
    assert [t.name for t in tools] == [d["name"] for d in agent.tool_definitions()] + [DIAGNOSE_RUN]
    for tool, definition in zip(tools, agent.tool_definitions()):
        assert tool.description == definition["description"]
        assert tool.input_schema == definition["input_schema"]  # the agent's input model, bounds and defaults kept
    for tool in tools:
        a = tool.annotations
        assert (a.read_only_hint, a.destructive_hint, a.idempotent_hint, a.open_world_hint) == (True, False, True, False)


def test_live_tools_are_the_agents_plus_the_target():
    backend, cassette = live_backend()
    tools = session(backend, lambda client: client.list_tools()).tools
    agent = make_toolkit(ReplaySource(LIVE_CASE, LAB), LIVE_CASE.eval_commit, Mode.LOG_ONLY).tool_definitions()
    assert [t.name for t in tools] == [d["name"] for d in agent] + [DIAGNOSE_RUN]
    for tool, definition in zip(tools, agent):
        schema = definition["input_schema"]
        assert tool.input_schema["required"] == ["repo", "triage_run_id", *schema.get("required", [])]
        props = dict(tool.input_schema["properties"])
        assert props.pop("repo")["type"] == "string" and props.pop("triage_run_id")["type"] == "integer"
        assert props == schema["properties"] and tool.description == definition["description"]
    assert all(t.annotations.read_only_hint and t.annotations.open_world_hint for t in tools)
    assert cassette.sent == []  # listing the tools reads nothing


def test_diagnose_run_takes_repo_and_run_id_only():
    backend = ReplayBackend(FALLBACK_CASE, LAB, hybrid=scripted_hybrid())
    tool = next(t for t in session(backend, lambda client: client.list_tools()).tools if t.name == DIAGNOSE_RUN)
    assert tool.input_schema["required"] == ["repo", "run_id"] and not tool.input_schema["additionalProperties"]
    [result] = call_all(backend, [(DIAGNOSE_RUN, {"repo": REPLAY_REPO, "run_id": FALLBACK_CASE.eval_run_id,
                                                  "post": True})])
    assert result.is_error and "unknown arguments: post" in text(result)


def test_the_log_only_limits_hold_through_mcp():
    backend = ReplayBackend(FALLBACK_CASE, LAB, hybrid=scripted_hybrid())
    source = backend.toolkit.source._inner
    commit, compare, old_file, too_many, bad = call_all(backend, [
        ("get_commit", {"sha": "HEAD"}),
        ("compare", {"base": source.baseline_commit, "head": "HEAD"}),
        ("get_file", {"path": ".github/workflows/ci.yml", "ref": source.baseline_commit}),
        ("get_file", {"path": ".github/workflows/ci.yml", "max_lines": 1001}),
        ("get_run", {"run_id": "not a number"}),
    ])
    assert parsed(commit) == {"available": False, "what": "tool 'get_commit'", "reason": LOG_ONLY_REASON}
    assert parsed(compare)["reason"] == LOG_ONLY_REASON
    assert parsed(old_file)["reason"].startswith(LOG_ONLY_REASON)
    assert "invalid arguments" in parsed(too_many)["reason"] and "invalid arguments" in parsed(bad)["reason"]
    assert not any(r.is_error for r in (commit, compare, old_file, too_many, bad))  # answered as the agent is


def test_every_result_fits_the_agents_cap():
    backend = ReplayBackend(FALLBACK_CASE, LAB, hybrid=scripted_hybrid())
    jobs = parsed(call_all(backend, [("get_jobs", {"run_id": FALLBACK_CASE.eval_run_id})])[0])
    job = next(j["id"] for j in jobs["jobs"] if j["conclusion"] == "failure")
    results = call_all(backend, [("get_job_log", {"job_id": job, "max_lines": 1000}),
                                 ("extract_failure_block", {"job_id": job}), ("get_file", {"path": ""})])
    assert all(len(text(r)) <= backend.toolkit.max_chars == 4000 for r in results)


# -- blocked paths, live -----------------------------------------------------------------------------------------------


def target(**args):
    return {"repo": LAB_REPO, "triage_run_id": LIVE_CASE.eval_run_id, **args}


def test_blocked_paths_are_refused_through_mcp_before_any_request():
    backend, cassette = live_backend()
    paths = [*LAB_POLICY.blocked_paths, "injections/index.json", "INJECTIONS/labels/inj-086.json", "/injections/",
             "Claude.md", "docs/app-README.md", "injections\\specs"]
    assert {"injections", "CLAUDE.md", "README.md", "LICENSE", "CHANGELOG.md"} <= set(LAB_POLICY.blocked_paths)

    async def steps(client):
        await client.call_tool("get_run", target(run_id=LIVE_CASE.eval_run_id))  # opens the run: 1 request
        sent = len(cassette.sent)
        refused = [await client.call_tool("get_file", target(path=path)) for path in paths]
        assert len(cassette.sent) == sent  # refused before any request
        root = await client.call_tool("get_file", target(path=""))
        return refused, root

    refused, root = session(backend, steps)
    for path, result in zip(paths, refused):
        assert not result.is_error and parsed(result)["available"] is False, path
        assert parsed(result)["reason"] == "not found", path  # the same refusal as a missing file
    listed = {entry["name"].lower() for entry in parsed(root)["entries"]}
    assert listed and not listed & {p.lower() for p in LAB_POLICY.blocked_paths}
    assert cassette.misses == []


def test_live_refuses_an_unwatched_repository_or_a_missing_target():
    backend, cassette = live_backend()
    other, missing, bad = call_all(backend, [
        ("get_run", {"repo": "someone/else", "triage_run_id": 1, "run_id": 1}),
        ("get_run", {"run_id": LIVE_CASE.eval_run_id}),
        (DIAGNOSE_RUN, {"repo": "someone/else", "run_id": 1}),
    ])
    assert other.is_error and "is not watched" in text(other)
    assert missing.is_error and "repo must be owner/name" in text(missing)
    assert bad.is_error and "is not watched" in text(bad)
    assert cassette.sent == []


def test_live_results_are_the_live_sources():
    backend, cassette = live_backend()
    jobs, block = call_all(backend, [("get_jobs", target(run_id=LIVE_CASE.eval_run_id)),
                                     ("extract_failure_block", target(job_id=140803053822))])
    agent = make_toolkit(_live_source(), LIVE_CASE.eval_commit, Mode.LOG_ONLY)
    assert text(jobs) == agent.call_json("get_jobs", {"run_id": LIVE_CASE.eval_run_id})
    assert text(block) == agent.call_json("extract_failure_block", {"job_id": 140803053822})
    assert "ci-triage-lab" not in text(jobs) + text(block)  # the identity is neutralised
    assert cassette.misses == []


def _live_source():
    from ci_triage.live import LiveSource

    cassette = CassetteTransport(DATA / f"{CASE_ID}.json")
    return LiveSource(LAB_REPO, LIVE_CASE.eval_run_id, GitHubClient("t", transport=cassette))


# -- the replay's scope ----------------------------------------------------------------------------------------------


@pytest.mark.parametrize("served", [FALLBACK_CASE, RULES_CASE], ids=lambda c: c.case_id)
def test_no_tool_reaches_another_cases_runs_or_logs(served):
    backend = ReplayBackend(served, LAB, hybrid=scripted_hybrid())
    calls = []
    for other, (runs, _) in OWNED.items():
        if other == served.case_id:
            continue
        for run_id in sorted(runs | {EXTRA_RUN}):
            calls += [("get_run", {"run_id": run_id}), ("get_jobs", {"run_id": run_id})]
            calls += [("get_job_log", {"job_id": job["id"]}) for job in LAB.jobs_snapshots.get(run_id, {"jobs": []})["jobs"]]
    results = call_all(backend, calls)
    for (name, args), result in zip(calls, results):
        assert parsed(result) == {"available": False, "what": parsed(result)["what"], "reason": OUT_OF_SCOPE}, (name, args)
    own = {run["id"] for run in parsed(call_all(backend, [("list_runs", {"limit": 100})])[0])["runs"]}
    assert served.eval_run_id in own and own <= OWNED[served.case_id][0] | {ReplaySource(served, LAB)._baseline_run_id}


def test_no_tool_reaches_a_label_and_nothing_served_names_a_case():
    case = FALLBACK_CASE
    backend = ReplayBackend(case, LAB, hybrid=scripted_hybrid())
    label_paths = ["injections", "injections/index.json", f"injections/{case.case_id}.json",
                   f"injections/specs/{case.case_id}.json", "injections/labels", "CHANGELOG.md", "LICENSE"]
    refused = call_all(backend, [("get_file", {"path": p}) for p in label_paths])
    assert all(parsed(r)["available"] is False for r in refused)

    async def steps(client):
        tools = (await client.list_tools()).tools
        out = [(f"tool {t.name}", {"description": t.description, "schema": t.input_schema}) for t in tools]
        runs = await client.call_tool("list_runs", {"limit": 100})
        out.append(("list_runs", json.loads(runs.content[0].text)))
        for run in json.loads(runs.content[0].text)["runs"]:
            for name in ("get_run", "get_jobs"):
                result = await client.call_tool(name, {"run_id": run["id"]})
                out.append((f"{name}({run['id']})", json.loads(result.content[0].text)))
            jobs = out[-1][1]
            for job in jobs.get("jobs", []):
                for name in ("get_job_log", "extract_failure_block"):
                    result = await client.call_tool(name, {"job_id": job["id"], **({"max_lines": 1000} if name == "get_job_log" else {})})
                    out.append((f"{name}({job['id']})", json.loads(result.content[0].text)))
        for path in ("", ".github/workflows/ci.yml", "README.md", "api/main.py"):
            result = await client.call_tool("get_file", {"path": path})
            out.append((f"get_file({path!r})", json.loads(result.content[0].text)))
        return out

    outputs = session(backend, steps) + [("instructions", backend.instructions)]
    assert len(outputs) > 10
    found = leaks(outputs)
    assert found == [], found[:5]


def test_diagnose_run_in_replay_serves_only_the_run_under_triage():
    backend = ReplayBackend(FALLBACK_CASE, LAB, hybrid=scripted_hybrid())
    other = next(c for c in HOLDOUT_CASES if c is not FALLBACK_CASE)
    wrong_run, wrong_repo, real_name = call_all(backend, [
        (DIAGNOSE_RUN, {"repo": REPLAY_REPO, "run_id": other.eval_run_id}),
        (DIAGNOSE_RUN, {"repo": "someone/else", "run_id": FALLBACK_CASE.eval_run_id}),
        (DIAGNOSE_RUN, {"repo": LAB_REPO, "run_id": FALLBACK_CASE.eval_run_id}),
    ])
    assert wrong_run.is_error and f"run {FALLBACK_CASE.eval_run_id} only" in text(wrong_run)
    assert wrong_repo.is_error and real_name.is_error and REPLAY_REPO in text(real_name)
    assert FALLBACK_CASE.case_id not in text(wrong_run) + text(wrong_repo) + text(real_name)


def test_the_replay_command_takes_holdout_cases_only(monkeypatch):
    with pytest.raises(SystemExit, match="not a holdout case"):
        build_backend("replay", "inj-001")
    with pytest.raises(SystemExit, match="needs --case"):
        build_backend("replay", None)
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    with pytest.raises(SystemExit, match="GITHUB_TOKEN is not set"):
        build_backend("live", None)
    with pytest.raises(SystemExit, match="--source replay only"):
        build_backend("live", "inj-061")


# -- diagnose_run with a scripted model ------------------------------------------------------------------------------


def test_diagnose_run_replay_agent_v2_decides_on_rule_7_and_hides_the_fix():
    answer = ANSWER | {"evidence": [{"source": "log", "quote": "invented quote, not in any log"}]}
    backend = ReplayBackend(FALLBACK_CASE, LAB, hybrid=scripted_hybrid([FakeTurn.calling((SUBMIT, answer))]))
    [result] = call_all(backend, [(DIAGNOSE_RUN, {"repo": REPLAY_REPO, "run_id": FALLBACK_CASE.eval_run_id})])
    summary, markdown = parsed(result), result.content[1].text
    assert not result.is_error and result.structured_content["result"] == summary
    assert (summary["status"], summary["decided_by"], summary["rule"], summary["source"]) == \
        ("ok", "agent_v2", "7", "replay")
    assert summary["model_calls"] == 1 and summary["tokens_in"] > 0 and summary["posted"] is False
    assert summary["diagnosis"]["category"] == "real_regression" and "suggested_fix" not in summary["diagnosis"]
    assert summary["suggested_fix_hidden"] is True and summary["quotes_left_out"] == 1
    assert summary["repo"] == REPLAY_REPO and summary["github_requests"] == 0
    assert "SECRET-LOOKING FIX LINE" not in json.dumps(result.structured_content)
    assert comment_mod.NO_FIX in markdown and "Suggested fix" not in markdown
    assert "**Decided by agent v2 (Gemini)**" in markdown and comment_mod.marker(FALLBACK_CASE.eval_run_id) in markdown
    assert FALLBACK_CASE.case_id not in json.dumps(result.structured_content)


def test_diagnose_run_replay_matches_hybrid_v1_on_the_same_inputs():
    """What a phase B hybrid run on this case gives, with the same scripted model."""
    turn = FakeTurn.calling((SUBMIT, ANSWER))
    backend = ReplayBackend(FALLBACK_CASE, LAB, hybrid=scripted_hybrid([turn]))
    [result] = call_all(backend, [(DIAGNOSE_RUN, {"repo": REPLAY_REPO, "run_id": FALLBACK_CASE.eval_run_id})])
    toolkit = make_toolkit(ReplaySource(FALLBACK_CASE, LAB), FALLBACK_CASE.eval_commit, Mode.LOG_ONLY)
    outcome = scripted_hybrid([turn]).run(CaseView(run_id=FALLBACK_CASE.eval_run_id), toolkit)
    summary = parsed(result)
    expected = outcome.diagnosis.model_dump(mode="json")
    expected.pop("suggested_fix")
    assert (summary["decided_by"], summary["rule"], summary["diagnosis"]) == (outcome.decided_by, outcome.rule, expected)
    assert summary["tool_calls"] == [call.tool for call in toolkit.calls]
    assert summary["tokens_in"] == sum(call.tokens_in or 0 for call in outcome.agent.calls)


def test_diagnose_run_replay_rules_decide_without_the_model():
    backend = ReplayBackend(RULES_CASE, LAB, hybrid=scripted_hybrid([]))  # an empty script: a model call would fail
    [result] = call_all(backend, [(DIAGNOSE_RUN, {"repo": REPLAY_REPO, "run_id": RULES_CASE.eval_run_id})])
    summary = parsed(result)
    assert (summary["status"], summary["decided_by"], summary["rule"]) == ("ok", "rules", "4")
    assert summary["model_calls"] == 0 and summary["tokens_in"] == 0
    assert "**Decided by rules** (rule 4" in result.content[1].text


def test_diagnose_run_live_is_the_services_triage_and_posts_nothing():
    backend, cassette = live_backend(scripted_hybrid([]))  # rule 3 fires on inj-086: the model is never called
    [result] = call_all(backend, [(DIAGNOSE_RUN, {"repo": LAB_REPO, "run_id": LIVE_CASE.eval_run_id})])
    summary = parsed(result)
    service_cassette = CassetteTransport(DATA / f"{CASE_ID}.json")
    record = Triager(scripted_hybrid([]), lambda: GitHubClient("t", transport=service_cassette), V2).run(
        TriageRequest(repo=LAB_REPO, run_id=LIVE_CASE.eval_run_id, attempt=1, head_sha=LIVE_CASE.eval_commit,
                      delivery=None))
    assert (summary["status"], summary["decided_by"], summary["rule"]) == (record.status, record.decided_by, record.rule) \
        == ("ok", "rules", "3")
    assert summary["diagnosis"] == {k: v for k, v in record.diagnosis.items() if k != "suggested_fix"}
    assert summary["tool_calls"] == [c["tool"] for c in record.tool_calls]
    assert summary["github_requests"] == record.github_requests  # the pre-read of the run is not counted
    assert summary["posted"] is False and summary["attempt"] == 1 and summary["head_sha"] == LIVE_CASE.eval_commit
    assert "read-token-for-tests" not in json.dumps(result.structured_content)
    assert all(url.startswith(("https://api.github.com/", "https://blob.example.invalid/")) for url, _ in cassette.sent)
    assert cassette.misses == []  # and every request was a GET: the cassette refuses anything else


def test_diagnose_run_live_reports_a_refused_token():
    from ci_triage.live.http import Response

    class Refusing:
        sent = []

        def send(self, url, headers, timeout, method="GET", body=None):
            self.sent.append(url)
            return Response(401, {"content-type": "application/json"}, b'{"message": "Bad credentials"}', url)

    backend = LiveBackend(None, hybrid=scripted_hybrid([]),
                          client_factory=lambda: GitHubClient("t", transport=Refusing(), sleep=lambda _: None))
    [result] = call_all(backend, [(DIAGNOSE_RUN, {"repo": LAB_REPO, "run_id": 50693829698})])
    summary = parsed(result)
    assert result.is_error and summary["status"] == "github_error" and "HTTP 401" in summary["errors"][0]
    assert summary["model_calls"] == 0 and summary["diagnosis"] is None and len(result.content) == 1


def test_the_model_client_is_built_only_when_agent_v2_runs(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    lazy = LazyGeminiClient(V2)
    assert (lazy.backend, lazy.requested_model) == ("gemini", V2.config.gemini.model) and lazy._client is None
    pytest.importorskip("google.genai")
    with pytest.raises(Exception, match="GEMINI_API_KEY"):
        lazy.can_force_tool_call  # noqa: B018 - the first use builds the client, which needs the key


# -- without diagnose_run (C5) ----------------------------------------------------------------------------------------


@pytest.mark.parametrize("source", ["replay", "live"])
def test_without_diagnose_run_it_is_neither_listed_nor_callable(source):
    from mcp.client import Client

    if source == "replay":
        backend, cassette = ReplayBackend(FALLBACK_CASE, LAB, hybrid=scripted_hybrid()), None
        args = {"repo": REPLAY_REPO, "run_id": FALLBACK_CASE.eval_run_id}
    else:
        backend, cassette = live_backend()
        args = {"repo": LAB_REPO, "run_id": LIVE_CASE.eval_run_id}

    async def main():
        async with Client(build_server(backend, diagnose=False)) as client:
            tools = (await client.list_tools()).tools
            answer = await client.call_tool(DIAGNOSE_RUN, args)
            unknown = await client.call_tool("no_such_tool", {})
            return tools, answer, unknown, client.instructions

    tools, answer, unknown, instructions = anyio.run(main)
    names = [t.name for t in tools]
    assert DIAGNOSE_RUN not in names and len(names) == 6
    assert DIAGNOSE_RUN not in instructions and "hybrid" not in instructions
    assert not any(DIAGNOSE_RUN in t.description for t in tools)
    refusal = parsed(answer)
    assert not answer.is_error and refusal["available"] is False and refusal["reason"].startswith("unknown tool")
    if source == "replay":  # the toolkit's own answer to any unknown tool
        assert refusal["reason"] == parsed(unknown)["reason"]
    if cassette is not None:
        assert cassette.sent == []  # nothing was read for it


def test_the_no_diagnose_option_over_stdio(monkeypatch):
    from mcp import StdioServerParameters
    from mcp.client import Client

    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    params = StdioServerParameters(command=sys.executable, cwd=str(REPO_ROOT), env=CHILD_ENV, args=[
        "-m", "ci_triage.mcpserver", "--source", "replay", "--case", "inj-061", "--no-diagnose"])

    async def main():
        async with Client(params) as client:
            return [t.name for t in (await client.list_tools()).tools]

    names = anyio.run(main)
    assert DIAGNOSE_RUN not in names and len(names) == 6


# -- the process, and the import rule -------------------------------------------------------------------------------


def test_the_server_runs_over_stdio(monkeypatch):
    """One real stdio session: a replay server in a child process (no network, no key), its tools listed."""
    from mcp import StdioServerParameters
    from mcp.client import Client

    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    params = StdioServerParameters(command=sys.executable, cwd=str(REPO_ROOT), env=CHILD_ENV,
                                   args=["-m", "ci_triage.mcpserver", "--source", "replay", "--case", "inj-061"])

    async def main():
        async with Client(params) as client:
            tools = (await client.list_tools()).tools
            run = await client.call_tool("get_run", {"run_id": FALLBACK_CASE.eval_run_id})
            return [t.name for t in tools], json.loads(run.content[0].text)

    names, run = anyio.run(main)
    assert names[-1] == DIAGNOSE_RUN and len(names) == 7 and run["id"] == FALLBACK_CASE.eval_run_id


def test_the_mcp_server_does_not_import_evaluation_and_holds_no_write_token():
    for path in (REPO_ROOT / "src" / "ci_triage" / "mcpserver").glob("*.py"):
        source = path.read_text(encoding="utf-8")
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, ast.ImportFrom):
                assert not (node.module or "").startswith("ci_triage.evaluation"), path.name
            elif isinstance(node, ast.Import):
                assert not any(a.name.startswith("ci_triage.evaluation") for a in node.names), path.name
        assert "GITHUB_WRITE_TOKEN" not in source and "Poster" not in source, path.name
