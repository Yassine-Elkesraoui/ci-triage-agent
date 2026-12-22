"""C5 (docs/c5-protocol.md), offline: the server's C5 mode (agent v2's tools, answer tool and loop rules), the
request log, the isolation and transcript checks, tool parity, and the harness's folders, environment and command.
Nothing here starts Claude Code or reaches the network."""

from __future__ import annotations

import http.client
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import anyio
import pytest
from mcp.client import Client

from ci_triage.agent.config import load_agent_config
from ci_triage.agent.loop import call_key, repeat_prefix, tool_specs
from ci_triage.agent.loop_v2 import NO_SUBMISSION, NOT_RUN, submit_spec
from ci_triage.c5 import checks, harness
from ci_triage.c5.proxy import RecordingProxy, read_log, usage_and_model
from ci_triage.mcpserver.backends import ReplayBackend
from ci_triage.mcpserver.c5 import (ACCEPTED, AGENT_V2, CASE_ENDED, CASE_FILE, TURN_FILE, C5Tools,
                                    agent_v2_definitions, mark_repair_used, read_state)
from ci_triage.mcpserver.server import build_server
from ci_triage.replay import load_cases, load_lab
from ci_triage.tools import NotAvailableResult, render

LOADED = load_agent_config(AGENT_V2)
PROMPT = LOADED.prompt
CASE_ID = "inj-061"


@pytest.fixture(scope="module")
def lab():
    return load_lab()


@pytest.fixture(scope="module")
def held(lab):  # not "case": conftest parametrizes that name
    return {c.case_id: c for c in load_cases(lab, added_in="1.1")}[CASE_ID]


def new_tools(held, lab, state: Path, answer_only: bool = False) -> C5Tools:
    state.mkdir(exist_ok=True)
    (state / CASE_FILE).write_text(held.case_id, encoding="utf-8")
    return C5Tools(harness.agent_v2_toolkit(held, lab), state, answer_only=answer_only)


def set_turn(state: Path, turn: int) -> None:
    (state / TURN_FILE).write_text(str(turn), encoding="utf-8")


VALID = {"category": "real_regression", "confidence": 0.7, "failing_job": "test", "failing_step": "Run tests",
         "suspect_file": "app/core.py", "evidence": [{"quote": "AssertionError", "source": "log"}],
         "root_cause": "A change broke it.", "suggested_fix": None, "recommended_action": "fix_code"}


# -- the server's C5 mode ------------------------------------------------------------------------------------------
def test_the_tools_are_byte_identical_to_what_agent_v2_was_offered(held, lab, tmp_path):
    tools = new_tools(held, lab, tmp_path / "s")
    toolkit = harness.agent_v2_toolkit(held, lab)
    want = [*({"name": s.name, "description": s.description, "input_schema": s.parameters} for s in tool_specs(toolkit)),
            {"name": submit_spec().name, "description": submit_spec().description,
             "input_schema": submit_spec().parameters}]
    assert json.dumps(tools.definitions(), sort_keys=True) == json.dumps(want, sort_keys=True)
    assert [d["name"] for d in tools.definitions()][-1] == "submit_diagnosis"
    assert agent_v2_definitions(toolkit, answer_only=True) == want[-1:]
    assert CASE_ID not in json.dumps(tools.definitions())


def test_through_mcp_the_definitions_arrive_unchanged_and_there_are_no_instructions(held, lab, tmp_path):
    tools = new_tools(held, lab, tmp_path / "s")
    server = build_server(ReplayBackend(held, lab), c5=tools, instructions=False)

    async def listed():
        async with Client(server) as client:
            return client.instructions, (await client.list_tools()).tools

    instructions, listed_tools = anyio.run(listed)
    assert not instructions
    got = [{"name": t.name, "description": t.description, "input_schema": t.input_schema} for t in listed_tools]
    assert json.dumps(got, sort_keys=True) == json.dumps(tools.definitions(), sort_keys=True)
    answer_server = build_server(ReplayBackend(held, lab), c5=new_tools(held, lab, tmp_path / "a", answer_only=True),
                                 instructions=False)

    async def answer_listed():
        async with Client(answer_server) as client:
            return [t.name for t in (await client.list_tools()).tools]

    assert anyio.run(answer_listed) == ["submit_diagnosis"]


def test_results_and_repeats_are_agent_v2s(held, lab, tmp_path):
    state = tmp_path / "s"
    tools = new_tools(held, lab, state)
    reference = harness.agent_v2_toolkit(held, lab)
    set_turn(state, 2)
    first = tools.call("get_run", {"run_id": held.eval_run_id})
    assert first == render(reference.call("get_run", {"run_id": held.eval_run_id}))
    set_turn(state, 3)
    again = tools.call("get_run", {"run_id": held.eval_run_id})
    assert again == f"{repeat_prefix(2)}\n{first}"
    logged = checks.read_jsonl(state / "calls.jsonl")
    assert [(c["turn"], c["kind"]) for c in logged] == [(2, "tool"), (3, "repeat")]
    assert logged[1]["repeat_of"] == 1


def test_after_the_second_repeat_later_turns_get_the_final_turn_message(held, lab, tmp_path):
    state = tmp_path / "s"
    tools = new_tools(held, lab, state)
    set_turn(state, 1)
    tools.call("get_run", {"run_id": held.eval_run_id})
    tools.call("get_run", {"run_id": held.eval_run_id})  # repeat 1
    set_turn(state, 2)
    tools.call("get_run", {"run_id": held.eval_run_id})  # repeat 2: the next turn is the answer turn
    assert tools.call("get_jobs", {"run_id": held.eval_run_id}) != PROMPT.final_turn  # the same turn still runs
    set_turn(state, 3)
    assert tools.call("get_jobs", {"run_id": held.eval_run_id}) == PROMPT.final_turn
    assert tools.call("submit_diagnosis", VALID) == ACCEPTED


def test_the_first_valid_submission_is_the_answer_and_later_calls_get_agent_v2s_refusal(held, lab, tmp_path):
    state = tmp_path / "s"
    tools = new_tools(held, lab, state)
    set_turn(state, 4)
    assert tools.call("submit_diagnosis", VALID) == ACCEPTED
    refusal = render(NotAvailableResult.of("get_run call", NOT_RUN))
    assert tools.call("get_run", {"run_id": held.eval_run_id}) == refusal
    assert tools.call("submit_diagnosis", {**VALID, "category": "flaky"}) == render(
        NotAvailableResult.of("submit_diagnosis call", NOT_RUN))
    saved = read_state(state)
    assert saved["outcome"] == "answered" and saved["answer"]["category"] == "real_regression"
    assert saved["answer_turn"] == 4


def test_an_invalid_submission_gets_the_repair_message_once(held, lab, tmp_path):
    state = tmp_path / "s"
    tools = new_tools(held, lab, state)
    set_turn(state, 2)
    first = tools.call("submit_diagnosis", {**VALID, "category": "not a category"})
    assert first.startswith(PROMPT.repair_message("").split("{errors}")[0][:20]) and "category" in first
    assert read_state(state)["repair_due_turn"] == 3
    assert tools.call("get_run", {"run_id": held.eval_run_id}) == first  # other tools: the same message
    tools.call("submit_diagnosis", {"category": "still wrong"})
    assert read_state(state)["outcome"] == "invalid_output"
    assert tools.call("get_run", {"run_id": held.eval_run_id}) == render(NotAvailableResult.of("get_run call", CASE_ENDED))


def test_a_repaired_submission_is_the_answer(held, lab, tmp_path):
    state = tmp_path / "s"
    tools = new_tools(held, lab, state)
    tools.call("submit_diagnosis", {**VALID, "confidence": 7})
    assert tools.call("submit_diagnosis", VALID) == ACCEPTED
    assert read_state(state)["outcome"] == "answered" and read_state(state)["invalid"] == 1


def test_the_state_carries_over_to_the_answer_turns_server(held, lab, tmp_path):
    state = tmp_path / "s"
    tools = new_tools(held, lab, state)
    set_turn(state, 1)
    tools.call("get_run", {"run_id": held.eval_run_id})
    mark_repair_used(state, NO_SUBMISSION, 8)
    answer = new_tools(held, lab, state, answer_only=True)
    refused = answer.call("get_run", {"run_id": held.eval_run_id})
    assert "unknown tool; tools are: submit_diagnosis" in refused  # the answer turn offers submit_diagnosis only
    assert answer.call("submit_diagnosis", VALID) == ACCEPTED
    assert read_state(state)["repair_used"] and read_state(state)["outcome"] == "answered"


def test_the_command_line_keeps_c5_off_by_default_and_the_dev_case_apart(tmp_path):
    from ci_triage.mcpserver.__main__ import build_backend, main

    with pytest.raises(SystemExit, match="need --state"):
        main(["--source", "replay", "--case", CASE_ID, "--submit"])
    with pytest.raises(SystemExit, match="instead of --case"):
        main(["--source", "replay", "--case", CASE_ID, "--state", str(tmp_path)])
    with pytest.raises(SystemExit, match="development case only"):
        build_backend("replay", CASE_ID, dev=True)
    with pytest.raises(SystemExit, match="not a holdout case"):
        build_backend("replay", "inj-001")
    assert build_backend("replay", "inj-001", dev=True).source == "replay"


# -- the request log -----------------------------------------------------------------------------------------------
class Upstream:
    """A local stand-in for the API: records what reaches it, answers with a short event stream."""

    def __init__(self) -> None:
        self.seen: list[dict] = []
        upstream = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):
                pass

            def do_POST(self):
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                upstream.seen.append({"headers": dict(self.headers), "body": body})
                events = (b'event: message_start\ndata: {"type":"message_start","message":{"model":"claude-opus-5-5",'
                          b'"usage":{"input_tokens":11,"cache_read_input_tokens":3,"output_tokens":1}}}\n\n'
                          b'event: message_delta\ndata: {"type":"message_delta","usage":{"output_tokens":7,'
                          b'"output_tokens_details":{"thinking_tokens":2}}}\n\n')
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Content-Length", str(len(events)))
                self.end_headers()
                self.wfile.write(events)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"


def post(port: int, body: dict, headers: dict | None = None) -> tuple[int, bytes]:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    conn.request("POST", "/v1/messages?beta=true", body=json.dumps(body),
                 headers={"Content-Type": "application/json", **(headers or {})})
    response = conn.getresponse()
    data = response.read()
    conn.close()
    return response.status, data


def turn_body(messages: list) -> dict:
    return {"model": "claude-opus-5-5", "messages": messages, "tools": [{"name": "mcp__triage__get_run"}]}


def test_the_request_log_forwards_everything_and_writes_no_header(tmp_path):
    upstream = Upstream()
    proxy = RecordingProxy(tmp_path / "requests.jsonl", tmp_path / "turn", upstream=upstream.url)
    port = proxy.start()
    assert proxy.address[0] == "127.0.0.1"
    secret = "sk-ant-oat01-NOT-A-REAL-TOKEN-0123456789"
    status, data = post(port, turn_body([{"role": "user", "content": "hi"}]),
                        {"Authorization": f"Bearer {secret}", "anthropic-beta": "oauth-2025-04-20"})
    proxy.stop()
    assert status == 200 and b"message_delta" in data
    assert upstream.seen[0]["headers"]["Authorization"] == f"Bearer {secret}"  # forwarded unchanged
    assert upstream.seen[0]["headers"]["Accept-Encoding"] == "identity"
    text = (tmp_path / "requests.jsonl").read_text(encoding="utf-8")
    assert secret not in text and "Authorization" not in text and "anthropic-beta" not in text
    entry = read_log(tmp_path / "requests.jsonl")[0]
    assert entry["request"]["messages"][0]["content"] == "hi" and entry["turn"] == 1
    assert usage_and_model(entry) == {"model": "claude-opus-5-5", "usage": {
        "input_tokens": 11, "cache_read_input_tokens": 3, "output_tokens": 7, "thinking_tokens": 2}}
    assert checks.token_count([tmp_path / "requests.jsonl"], secret) == 0


def test_a_model_request_without_the_servers_tools_can_be_refused(tmp_path):
    upstream = Upstream()
    proxy = RecordingProxy(tmp_path / "requests.jsonl", tmp_path / "turn", upstream=upstream.url,
                           refuse_other_messages=True)
    port = proxy.start()
    status, _ = post(port, {"model": "claude-opus-5-5", "messages": [{"role": "user", "content": "bundle"}]})
    ok, _ = post(port, turn_body([{"role": "user", "content": "bundle"}]))
    proxy.stop()
    assert (status, ok) == (503, 200) and proxy.refused_other == 1 and len(upstream.seen) == 1


def test_folders_are_absolute_whatever_the_output_folder_is_given_as(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    folders = harness.make_folders(CASE_ID, Path("local"), run_root=Path("c5"))
    assert folders.private.is_absolute() and folders.run.is_absolute()
    assert str(folders.private) in json.dumps(harness.mcp_config(folders, answer_only=False, dev=False)).replace("\\\\", "\\")


def test_turns_are_counted_retries_are_not_and_the_gate_can_refuse(tmp_path):
    upstream = Upstream()
    allowed = {1, 2}
    proxy = RecordingProxy(tmp_path / "requests.jsonl", tmp_path / "turn", upstream=upstream.url,
                           gate=lambda turn: turn in allowed)
    port = proxy.start()
    one = [{"role": "user", "content": "bundle"}]
    two = [*one, {"role": "assistant", "content": "x"}, {"role": "user", "content": "result"}]
    post(port, turn_body(one))
    assert (tmp_path / "turn").read_text() == "1"
    post(port, turn_body(one))  # a retry: the same turn
    post(port, {"model": "claude-haiku", "messages": [{"role": "user", "content": "title"}]})  # a side request
    post(port, turn_body(two))
    status, _ = post(port, turn_body([*two, {"role": "user", "content": "more"}]))
    proxy.stop()
    assert status == 503 and proxy.refused == [3] and len(upstream.seen) == 4
    log = read_log(tmp_path / "requests.jsonl")
    assert [(e["turn"], e["retry"] if "retry" in e else None) for e in log][:4] == [
        (1, False), (1, True), (None, False), (2, False)]
    assert len(checks.request_turns(log)) == 2


# -- the checks ----------------------------------------------------------------------------------------------------
EXPECTED = [{"name": "get_run", "description": "Get a run.", "input_schema": {"type": "object"}},
            {"name": "submit_diagnosis", "description": "Submit.", "input_schema": {"type": "object"}}]
SYSTEM = "You are a CI triage assistant."
BILLING = "x-anthropic-billing-header: cc_version=2.1.355.0f6; cc_entrypoint=sdk-cli;"
PRIVATE = {"user name": {"someone"}, "repository name": {"secret-repo"}}


def session_files(tool_name: str = "mcp__triage__get_run", user_text: str = "BUNDLE", model: str = "claude-opus-5-5"):
    transcript = [
        {"type": "system", "subtype": "init", "cwd": "C:\\c5\\abc\\work", "model": model,
         "tools": ["mcp__triage__get_run", "mcp__triage__submit_diagnosis"],
         "mcp_servers": [{"name": "triage", "status": "connected"}]},
        {"type": "assistant", "message": {"id": "m1", "content": [
            {"type": "tool_use", "id": "t1", "name": tool_name, "input": {"run_id": 5}}]}},
    ]
    tools = [{"name": "mcp__triage__" + t["name"], "description": t["description"], "input_schema": t["input_schema"]}
             for t in EXPECTED]
    request = {"model": model, "system": [{"type": "text", "text": BILLING}, {"type": "text", "text": SYSTEM}],
               "tools": tools, "messages": [{"role": "user", "content": [{"type": "text", "text": user_text}]}]}
    response = 'data: {"type":"message_start","message":{"model":"%s","usage":{"input_tokens":5}}}\n' % model
    log = [{"seq": 1, "method": "POST", "path": "/v1/messages", "request": request, "response": response, "start": 1}]
    return transcript, log


def check(transcript, log, **kw):
    return checks.check_session(transcript=transcript, log=log, expected_tools=EXPECTED, system=SYSTEM,
                                bundle="BUNDLE", model="claude-opus-5-5", private=PRIVATE, **kw)


def test_a_clean_session_passes_with_the_fixed_texts():
    from ci_triage.c5 import fixed_text

    transcript, log = session_files()
    log[0]["request"]["system"][0]["text"] = fixed_text.BILLING
    log[0]["request"]["system"].insert(1, {"type": "text", "text": fixed_text.IDENTITY})
    environment = fixed_text.ENVIRONMENT.replace("{folder}", "0123456789ab").replace("{date}", "2026-12-23")
    log[0]["request"]["messages"].append({"role": "system", "content": [{"type": "text", "text": environment}]})
    result = check(transcript, log)
    assert result["ok"], result["failures"]
    assert result["turns"] == 1 and any("billing" in n and "environment" in n for n in result["notes"])


def test_added_text_that_is_not_a_fixed_template_voids_the_session():
    from ci_triage.c5 import fixed_text

    for changed in (fixed_text.ENVIRONMENT.replace("{folder}", "0123456789ab").replace("{date}", "2026-12-23")
                    .replace("10.0.26300", "10.0.26301"),  # a Windows update
                    fixed_text.ENVIRONMENT.replace("{folder}", "inj-061-0000").replace("{date}", "2026-12-23"),
                    "x-billing"):
        transcript, log = session_files()
        log[0]["request"]["system"][0]["text"] = fixed_text.BILLING
        log[0]["request"]["messages"].append({"role": "system", "content": changed})
        assert not check(transcript, log)["ok"], changed[:30]


def test_the_fixed_templates_are_the_protocols():
    import hashlib
    import re as _re

    from ci_triage.c5 import fixed_text
    from ci_triage.labpaths import REPO_ROOT

    protocol = (REPO_ROOT / "docs" / "c5-protocol.md").read_text(encoding="utf-8")
    for name, text in fixed_text.TEMPLATES.items():
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
        assert digest == fixed_text.SHA256[name] and f"(`{digest}`):" in protocol, name
        block = protocol.split(f"(`{digest}`):\n\n   ```text\n")[1].split("\n   ```")[0]
        assert "\n".join(_re.sub(r"^   ", "", line) for line in block.split("\n")) == text, name


def test_other_environment_text_added_to_the_conversation_voids_the_session():
    transcript, log = session_files()
    log[0]["request"]["messages"].insert(1, {"role": "system", "content": "# Environment\n - OS Version: X"})
    result = check(transcript, log)
    assert not result["ok"] and any("differs from the fixed templates" in f for f in result["failures"])
    transcript, log = session_files()
    log[0]["request"]["messages"].append({"role": "user", "content": "This is your last turn."})
    assert check(transcript, log, expected_user={"This is your last turn."})["ok"]


def test_a_non_mcp_tool_call_voids_the_session():
    result = check(*session_files(tool_name="Bash"))
    assert not result["ok"] and any("non-MCP" in f for f in result["failures"])


# -- check 1 under deviation D1 ---------------------------------------------------------------------------------------
SERVER_NAMES = {"get_run", "submit_diagnosis"}


def misnamed_case(name="submit_diagnosis", result_text="<tool_use_error>Error: No such tool available: "
                  "submit_diagnosis</tool_use_error>", is_error=True, logged=()):
    """A session whose model called ``name`` (no prefix), and a next turn that carries Claude Code's reply."""
    transcript, log = session_files()
    use = {"type": "tool_use", "id": "t2", "name": name, "input": {"category": "x"}}
    transcript.append({"type": "assistant", "message": {"id": "m2", "content": [use]}})
    transcript.append({"type": "user", "message": {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": "t2", "is_error": is_error, "content": result_text}]}})
    second = json.loads(json.dumps(log[0]))
    second.update(seq=2, turn=2, start=2)
    second["request"]["messages"] += [{"role": "assistant", "content": [use]}, {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": "t2", "is_error": is_error, "content": result_text}]}]
    log[0]["turn"] = 1
    calls = [{"tool": "get_run", "arguments": {"run_id": 5}}, *logged]
    return transcript, log + [second], calls


def test_a_refused_bare_name_call_to_a_server_tool_is_a_misnamed_call_reported_not_a_void():
    transcript, log, calls = misnamed_case()
    found = checks.tool_call_check(transcripts=[transcript], log=log, calls=calls, server_tools=SERVER_NAMES)
    assert found["ok"] and found["misnamed"] == [{"id": "t2", "name": "submit_diagnosis", "turn": 1}]
    assert check(transcript, log, misnamed_ids={"t2"})["ok"]
    assert not check(transcript, log)["ok"]  # the rule before D1


@pytest.mark.parametrize("name", ["Bash", "Agent", "submit", "mcp_triage_get_run", "SUBMIT_DIAGNOSIS"])
def test_a_built_in_or_any_other_name_still_voids(name):
    transcript, log, calls = misnamed_case(name=name, result_text=f"No such tool available: {name}")
    found = checks.tool_call_check(transcripts=[transcript], log=log, calls=calls, server_tools=SERVER_NAMES)
    assert not found["ok"] and found["misnamed"] == [] and "non-MCP" in found["failures"][0]


def test_a_bare_name_call_that_was_not_refused_as_unknown_or_that_ran_still_voids():
    for kw in ({"is_error": False}, {"result_text": "permission denied"}):
        transcript, log, calls = misnamed_case(**kw)
        assert not checks.tool_call_check(transcripts=[transcript], log=log, calls=calls,
                                          server_tools=SERVER_NAMES)["ok"]
    transcript, log, calls = misnamed_case(logged=[{"tool": "submit_diagnosis", "arguments": {"category": "x"}}])
    found = checks.tool_call_check(transcripts=[transcript], log=log, calls=calls, server_tools=SERVER_NAMES)
    assert not found["ok"] and "reached the server" in found["failures"][0]


def test_a_prefixed_call_with_the_same_arguments_does_not_hide_a_misnamed_one():
    transcript, log, calls = misnamed_case(logged=[{"tool": "submit_diagnosis", "arguments": {"category": "x"}}])
    prefixed = {"type": "tool_use", "id": "t3", "name": "mcp__triage__submit_diagnosis", "input": {"category": "x"}}
    transcript.append({"type": "assistant", "message": {"id": "m3", "content": [prefixed]}})
    found = checks.tool_call_check(transcripts=[transcript], log=log, calls=calls, server_tools=SERVER_NAMES)
    assert found["ok"] and [m["id"] for m in found["misnamed"]] == ["t2"]


def test_the_recheck_names_the_servers_seven_tools(held, lab):
    from ci_triage.c5 import runner

    toolkit = harness.agent_v2_toolkit(held, lab)
    assert set(runner.SERVER_TOOLS) == {t["name"] for t in agent_v2_definitions(toolkit)}


def test_anything_from_this_machine_or_a_case_id_voids_the_session():
    for text in ("BUNDLE from someone", "see Secret-Repo", "case inj-061"):
        transcript, log = session_files()
        log[0]["request"]["messages"].append({"role": "user", "content": text})
        result = check(transcript, log)
        assert not result["ok"] and any("private strings" in f for f in result["failures"]), text


def test_a_changed_bundle_tool_or_model_fails():
    assert any("bundle" in f for f in check(*session_files(user_text="OTHER"))["failures"])
    transcript, log = session_files()
    log[0]["request"]["tools"][0]["description"] = "changed"
    assert any("differ" in f for f in check(transcript, log)["failures"])
    assert not check(*session_files(model="claude-sonnet-5-6"))["ok"]


def test_private_strings_are_read_at_run_time_and_reported_by_label():
    found = checks.private_strings()
    assert "user name" in found and "repository folder" in found
    assert checks.count_private("nothing here", found) == {}
    assert checks.count_private("inj-001 inj-090", {}) == {"case id": 2}


def test_parity_compares_with_agent_v2s_loop(held, lab, tmp_path):
    state = tmp_path / "s"
    tools = new_tools(held, lab, state)
    set_turn(state, 1)
    tools.call("get_run", {"run_id": held.eval_run_id})
    set_turn(state, 2)
    tools.call("get_jobs", {"run_id": held.eval_run_id})
    tools.call("get_run", {"run_id": held.eval_run_id})
    calls = checks.read_jsonl(state / "calls.jsonl")
    _, reference = harness.agent_v2_bundle(held, lab, LOADED)
    result = checks.parity(calls, {}, [], reference, repeat_prefix, call_key, render)
    assert result["compared"] == 3 and result["identical_to_server"] == 3
    calls[1]["result"] += " "
    _, reference = harness.agent_v2_bundle(held, lab, LOADED)
    assert checks.parity(calls, {}, [], reference, repeat_prefix, call_key, render)["server_diffs"] == [2]


# -- the harness ---------------------------------------------------------------------------------------------------
def test_folders_are_random_and_only_the_private_case_file_names_the_case(tmp_path):
    folders = harness.make_folders(CASE_ID, tmp_path / "local", run_root=tmp_path / "c5")
    assert len(folders.run.name) == 12 and len(folders.private.name) == 12 and folders.run.name != folders.private.name
    assert (folders.private / CASE_FILE).read_text() == CASE_ID
    assert all(not any(p.iterdir()) for p in (folders.work, folders.config, folders.home, folders.tmp))
    config = json.dumps(harness.mcp_config(folders, answer_only=False, dev=False))
    assert "inj-" not in config and '"triage"' in config and "--submit" in config and "--no-diagnose" in config
    assert "--answer-only" in json.dumps(harness.mcp_config(folders, answer_only=True, dev=False))


def test_the_child_gets_the_token_under_claude_codes_name_and_nothing_else_secret(tmp_path):
    folders = harness.make_folders(CASE_ID, tmp_path / "local", run_root=tmp_path / "c5")
    source = {"PATH": "p", "SYSTEMROOT": "s", "GITHUB_TOKEN": "g", "GEMINI_API_KEY": "k", "C5_CLAUDE_OAUTH_TOKEN": "t",
              "USERPROFILE": "C:\\Users\\someone", "ANTHROPIC_API_KEY": "a"}
    env = harness.child_env(folders, "the-token", "http://127.0.0.1:1", source)
    assert env["CLAUDE_CODE_OAUTH_TOKEN"] == "the-token"
    assert not {"GITHUB_TOKEN", "GEMINI_API_KEY", "C5_CLAUDE_OAUTH_TOKEN", "ANTHROPIC_API_KEY"} & set(env)
    assert env["USERPROFILE"] == env["HOME"] == str(folders.home) and env["CLAUDE_CONFIG_DIR"] == str(folders.config)
    assert env["ANTHROPIC_BASE_URL"] == "http://127.0.0.1:1" and env["ENABLE_CLAUDEAI_MCP_SERVERS"] == "false"


def test_the_command_disables_every_built_in_and_names_no_case(tmp_path):
    command = harness.claude_command("claude", system=PROMPT.system, mcp_json=tmp_path / "mcp.json", max_turns=7,
                                     session_id="00000000-0000-0000-0000-000000000000", resume=False)
    assert command[command.index("--tools") + 1] == ""
    assert command[command.index("--max-turns") + 1] == "7" and "--strict-mcp-config" in command
    assert command[command.index("--model") + 1] == "claude-opus-5-5" and command[command.index("--effort") + 1] == "high"
    assert command[command.index("--system-prompt") + 1] == PROMPT.system
    assert {"--restricted", "--disable-slash-commands", "--no-chrome"} <= set(command)
    assert not any("inj-" in part for part in command)
    resumed = harness.claude_command("claude", system=PROMPT.system, mcp_json=tmp_path / "mcp.json", max_turns=2,
                                     session_id="s", resume=True)
    assert "--resume" in resumed and "--session-id" not in resumed


def test_instructions_or_settings_in_a_parent_folder_are_found(tmp_path):
    work = tmp_path / "a" / "work"
    work.mkdir(parents=True)
    assert not [p for p in harness.ancestor_problems(work) if str(tmp_path) in p]
    (tmp_path / "a" / "CLAUDE.md").write_text("x")
    assert [p for p in harness.ancestor_problems(work) if p.endswith("CLAUDE.md")]


def fake_sessions(monkeypatch, plan):
    """Stand in for Claude Code: each session ends as ``plan`` says (server status, result subtype)."""
    started = []

    def run_session(run, folders, proxy, token, *, prompt_kind, label, **kw):
        status, subtype = plan[len(started)]
        session = harness.Session(label, prompt_kind, kw["max_turns"], run.out / f"transcript-{label}.jsonl")
        session.server_status, session.result = status, {"subtype": subtype}
        session.transcript.write_text("", encoding="utf-8")
        started.append(prompt_kind)
        run.sessions.append(session)
        return session

    monkeypatch.setattr(harness, "run_session", run_session)
    monkeypatch.setattr(harness, "read_token", lambda: "not-a-token")
    monkeypatch.setattr(harness, "ancestor_problems", lambda folder: [])
    return started


def test_a_server_that_did_not_connect_stops_the_case_with_no_resume(tmp_path, monkeypatch):
    started = fake_sessions(monkeypatch, [("failed", "success")])
    run = harness.CaseRun("inj-001", dev=True, out=tmp_path / "out", use_proxy=False, run_root=tmp_path / "c5")
    result = harness.run_case(run, harness_log=tmp_path / "harness.log", local_root=tmp_path / "private")
    assert started == ["bundle"] and result["answer"]["status"] == "invalid_output"
    assert "setup fault" in result["answer"]["ended_by"]


def test_the_repair_is_used_once(tmp_path, monkeypatch):
    started = fake_sessions(monkeypatch, [("connected", "success"), ("connected", "success"), ("connected", "success")])
    run = harness.CaseRun("inj-001", dev=True, out=tmp_path / "out", use_proxy=False, run_root=tmp_path / "c5")
    result = harness.run_case(run, harness_log=tmp_path / "harness.log", local_root=tmp_path / "private")
    assert started == ["bundle", "repair"] and result["answer"]["status"] == "invalid_output"


def test_the_turn_limit_leads_to_one_answer_turn(tmp_path, monkeypatch):
    started = fake_sessions(monkeypatch, [("connected", "error_max_turns"), ("connected", "error_max_turns")])
    run = harness.CaseRun("inj-001", dev=True, out=tmp_path / "out", use_proxy=False, run_root=tmp_path / "c5")
    result = harness.run_case(run, harness_log=tmp_path / "harness.log", local_root=tmp_path / "private")
    assert started == ["bundle", "final_turn"] and result["answer"]["status"] == "invalid_output"
    assert run.sessions[1].max_turns == 2  # the answer turn, and its repair if needed


# -- the pre-session bundle check (bundle-check amendment) -----------------------------------------------------------
def holdout_run(tmp_path):
    return harness.CaseRun(CASE_ID, dev=False, out=tmp_path / "out", use_proxy=False, run_root=tmp_path / "c5")


def the_bundle(lab):
    case = next(c for c in load_cases(lab, added_in="1.1") if c.case_id == CASE_ID)
    return harness.agent_v2_bundle(case, lab, LOADED)[0]


def test_a_holdout_bundle_that_matches_agent_v2s_record_starts_the_session(tmp_path, monkeypatch, lab):
    bundle = the_bundle(lab)
    started = fake_sessions(monkeypatch, [("connected", "error_max_turns"), ("connected", "error_max_turns")])
    monkeypatch.setattr(harness, "banked_bundle", lambda case_id: bundle if case_id == CASE_ID else None)
    harness.run_case(holdout_run(tmp_path), harness_log=tmp_path / "harness.log", local_root=tmp_path / "private")
    assert started == ["bundle", "final_turn"]


@pytest.mark.parametrize("banked", [None, "", "a different bundle"])
def test_a_missing_record_or_a_different_bundle_stops_the_run_before_any_session(tmp_path, monkeypatch, banked):
    started = fake_sessions(monkeypatch, [("connected", "success")])
    monkeypatch.setattr(harness, "banked_bundle", lambda case_id: banked)
    run = holdout_run(tmp_path)
    with pytest.raises(harness.RunStopped, match="bundle check"):
        harness.run_case(run, harness_log=tmp_path / "harness.log", local_root=tmp_path / "private")
    assert started == [] and not run.out.exists() and not (tmp_path / "c5").exists()


def test_the_banked_records_hold_every_holdout_bundle():
    from ci_triage.c5.runner import HOLDOUT

    assert all(harness.banked_bundle(case_id) for case_id in HOLDOUT)


# -- the turn limit and failures -------------------------------------------------------------------------------------
def test_the_gate_lets_the_answer_turn_through_but_no_turn_past_the_sessions_limit(tmp_path):
    run = harness.CaseRun("inj-001", dev=True, out=tmp_path / "out", gate_limit=7)
    gate = harness.make_gate(run, tmp_path)
    assert gate(7) and not gate(8)  # no session yet: the search limit
    run.session_limit = 7
    assert not gate(8)
    run.session_limit = 9  # the answer turn and its repair, after 7 search turns
    assert gate(8) and gate(9) and not gate(10)


def session_with(result=None, ended_by=None):
    session = harness.Session("1-search", "bundle", 7, Path("t.jsonl"))
    session.started, session.result, session.ended_by_harness = 100.0, result, ended_by
    return session


def test_a_session_that_ends_normally_is_no_failure():
    assert harness.session_failure(session_with({"subtype": "error_max_turns", "is_error": True}), None) is None
    assert harness.session_failure(session_with({"subtype": "success", "is_error": False}), None) is None
    assert harness.session_failure(session_with(None, ended_by="answered"), None) is None


def test_a_plan_limit_and_other_api_errors_are_told_apart(tmp_path):
    limit = harness.session_failure(session_with({"subtype": "success", "is_error": True,
                                                  "error_text": "Claude AI usage limit reached|1900000000"}), None)
    assert limit["kind"] == "limit"
    log = tmp_path / "requests.jsonl"
    log.write_text(json.dumps({"seq": 1, "start": 101.0, "status": 429, "response": "rate_limit_error"}) + "\n")
    assert harness.session_failure(session_with({"subtype": "success", "is_error": True, "error_text": "API Error"}),
                                   log)["kind"] == "limit"
    log.write_text(json.dumps({"seq": 1, "start": 101.0, "status": 529, "response": "overloaded"}) + "\n")
    assert harness.session_failure(session_with({"subtype": "success", "is_error": True, "error_text": "API Error"}),
                                   log)["kind"] == "api_error"
    assert harness.session_failure(session_with(None), None)["kind"] == "api_error"
    assert harness.session_failure(session_with(None, ended_by="timeout"), None)["kind"] == "api_error"


def test_a_cut_off_session_ends_the_attempt_with_no_resume(tmp_path, monkeypatch):
    started = fake_sessions(monkeypatch, [("connected", "success")])
    original = harness.run_session

    def cut_off(*a, **kw):
        session = original(*a, **kw)
        session.result = {"subtype": "success", "is_error": True, "error_text": "usage limit reached"}
        return session

    monkeypatch.setattr(harness, "run_session", cut_off)
    run = harness.CaseRun("inj-001", dev=True, out=tmp_path / "out", use_proxy=False, run_root=tmp_path / "c5")
    result = harness.run_case(run, harness_log=tmp_path / "harness.log", local_root=tmp_path / "private")
    assert started == ["bundle"] and run.failure["kind"] == "limit" and result["meta"]["failure_kind"] == "limit"


def test_the_pause_follows_the_reset_time_in_the_error():
    from ci_triage.c5 import runner

    assert runner.pause_seconds("limit reached|1798003600", 1798000000.0)[0] == 3600 + runner.RESET_MARGIN_S
    wait, why = runner.pause_seconds("You've hit your limit", 1798000000.0)
    assert wait == runner.DEFAULT_PAUSE_S and "default" in why
    wait, _ = runner.pause_seconds("limit · resets 3pm", 1798000000.0)
    assert 0 < wait <= 24 * 3600 + runner.RESET_MARGIN_S


# -- the runner ------------------------------------------------------------------------------------------------------
def fake_attempts(monkeypatch, plan):
    """Stand in for run_case and the checks: plan[case] is a list of (failure kind or None, checks ok)."""
    from ci_triage.c5 import runner

    seen = []

    def run_case(run, *, harness_log, local_root):
        kind, ok = plan[run.case_id][sum(1 for c in seen if c[0] == run.case_id)]
        seen.append((run.case_id, kind))
        run.out.mkdir(parents=True)
        (run.out / "answer.json").write_text("{}")
        (run.out / "calls.jsonl").write_text("")
        (run.out / "transcript-1-search.jsonl").write_text("{}\n")
        (run.out / "local").mkdir()
        (run.out / "local" / "requests.jsonl").write_text("")
        run.failure = {"kind": kind, "detail": "usage limit reached|1798003600"} if kind else None
        run._ok = ok
        return {}

    monkeypatch.setattr(runner, "run_case", run_case)
    monkeypatch.setattr(runner, "check_attempt", lambda run, result, private, token: {
        "ok": run._ok, "failures": [] if run._ok else ["1-search: init MCP servers: []"]})
    monkeypatch.setattr(runner, "read_token", lambda: "not-a-token")
    monkeypatch.setattr(runner.checks, "private_strings", lambda: PRIVATE)
    monkeypatch.setattr(runner, "harness_commit", lambda: "abc")
    return seen


def run_two(tmp_path, **kw):
    from ci_triage.c5 import runner

    sleeps = []
    state = runner.run_holdout(tmp_path / "c5out", "claude", cases=["inj-061", "inj-062"], sleep=sleeps.append,
                               now=lambda: 1798000000.0, log=lambda m: None, **kw)
    return state, sleeps


def test_a_cut_off_case_pauses_and_runs_again_in_a_new_session_and_the_cut_off_attempt_is_kept(tmp_path, monkeypatch):
    seen = fake_attempts(monkeypatch, {"inj-061": [("limit", True), (None, True)], "inj-062": [(None, True)]})
    state, sleeps = run_two(tmp_path)
    out = tmp_path / "c5out"
    assert seen == [("inj-061", "limit"), ("inj-061", None), ("inj-062", None)]
    assert sleeps == [3600 + 120] and len(state["pauses"]) == 1
    assert state["cases"]["inj-061"]["status"] == "done"
    assert [a["kind"] for a in state["cases"]["inj-061"]["attempts"]] == ["limit", "graded"]
    assert (out / "attempts" / "inj-061-1-limit" / "answer.json").exists() and (out / "cases" / "inj-061").exists()
    assert "paused" in (out / "run-notes.md").read_text()


def test_an_api_error_is_rerun_at_most_twice(tmp_path, monkeypatch):
    seen = fake_attempts(monkeypatch, {"inj-061": [("api_error", True)] * 3, "inj-062": [(None, True)]})
    state, _ = run_two(tmp_path)
    assert [k for c, k in seen if c == "inj-061"] == ["api_error"] * 3
    assert state["cases"]["inj-061"]["status"] == "api_error" and state["cases"]["inj-062"]["status"] == "done"
    assert not (tmp_path / "c5out" / "cases" / "inj-061").exists()


def test_a_void_case_stops_the_run_is_not_rerun_and_the_rest_wait_for_a_recorded_fix(tmp_path, monkeypatch):
    from ci_triage.c5 import runner

    seen = fake_attempts(monkeypatch, {"inj-061": [(None, False)], "inj-062": [(None, True)]})
    with pytest.raises(runner.RunStopped, match="void"):
        run_two(tmp_path)
    assert seen == [("inj-061", None)]
    with pytest.raises(runner.RunStopped, match="--void-fixed"):
        run_two(tmp_path)
    state, _ = run_two(tmp_path, void_fixed="the cause, fixed")
    assert seen == [("inj-061", None), ("inj-062", None)]
    assert state["cases"]["inj-061"]["status"] == "void" and state["cases"]["inj-061"]["void_reasons"]
    assert "the cause, fixed" in (tmp_path / "c5out" / "run-notes.md").read_text()


def test_a_finished_case_is_not_run_again_on_resume(tmp_path, monkeypatch):
    seen = fake_attempts(monkeypatch, {"inj-061": [(None, True)], "inj-062": [(None, True)]})
    run_two(tmp_path)
    run_two(tmp_path)
    assert seen == [("inj-061", None), ("inj-062", None)]


def test_the_pre_session_bundle_check_stops_the_runner(tmp_path, monkeypatch):
    from ci_triage.c5 import runner

    fake_attempts(monkeypatch, {})
    monkeypatch.setattr(runner, "run_case", lambda run, **kw: (_ for _ in ()).throw(
        runner.RunStopped("bundle check: differs")))
    with pytest.raises(runner.RunStopped, match="bundle check"):
        run_two(tmp_path)
    state = json.loads((tmp_path / "c5out" / "run-state.json").read_text())
    assert state["cases"]["inj-061"]["attempts"] == [] and "bundle check" in state["runs"][-1]["stopped"]


# -- the freeze ------------------------------------------------------------------------------------------------------
def frozen_folder(tmp_path, monkeypatch, transcript_text="{}\n"):
    seen = fake_attempts(monkeypatch, {"inj-061": [("limit", True), (None, True)], "inj-062": [(None, True)]})
    run_two(tmp_path)
    (tmp_path / "c5out" / "cases" / "inj-062" / "transcript-1-search.jsonl").write_text(transcript_text)
    return tmp_path / "c5out", seen


def test_the_freeze_lists_every_file_and_commits_only_transcripts_call_logs_answers_and_the_manifest(tmp_path,
                                                                                                    monkeypatch):
    from ci_triage.c5 import runner

    out, _ = frozen_folder(tmp_path, monkeypatch)
    found = runner.freeze(out, cases=["inj-061", "inj-062"], token="not-a-token", private=PRIVATE)
    names = sorted(Path(f).relative_to(out).as_posix() if Path(f).is_absolute() else f for f in found["files"])
    assert all(runner.COMMITTED.match(n) or n == "MANIFEST.sha256" for n in names) and len(names) == 3 * 3 + 1
    manifest = (out / "MANIFEST.sha256").read_text().splitlines()
    listed = {line.split("  ", 1)[1] for line in manifest}
    assert "run-state.json" in listed and "cases/inj-061/local/requests.jsonl" in listed
    assert found["scan"] == {"files_scanned": 10, "token_occurrences": 0, "private_hits": {}}


@pytest.mark.parametrize("leak", ["not-a-token", "Someone", "secret-repo"])
def test_a_privacy_hit_stops_the_freeze_and_writes_no_manifest(tmp_path, monkeypatch, leak):
    from ci_triage.c5 import runner

    out, _ = frozen_folder(tmp_path, monkeypatch, transcript_text=json.dumps({"x": leak}) + "\n")
    with pytest.raises(runner.RunStopped, match="privacy scan"):
        runner.freeze(out, cases=["inj-061", "inj-062"], token="not-a-token", private=PRIVATE)
    assert not (out / "MANIFEST.sha256").exists()


def test_the_freeze_waits_for_every_case(tmp_path, monkeypatch):
    from ci_triage.c5 import runner

    out, _ = frozen_folder(tmp_path, monkeypatch)
    with pytest.raises(runner.RunStopped, match="not finished"):
        runner.freeze(out, cases=["inj-061", "inj-062", "inj-063"], token="t", private=PRIVATE)


# -- the switch ------------------------------------------------------------------------------------------------------
def test_holdout_runs_are_refused_unless_enabled(monkeypatch):
    from ci_triage.c5 import __main__ as entry

    monkeypatch.setattr(entry, "HOLDOUT_ENABLED", False)
    called = []
    monkeypatch.setattr(entry.runner, "run_holdout", lambda *a, **kw: called.append(a) or {"cases": {}})
    with pytest.raises(SystemExit, match="not enabled"):
        entry.main(["run"])
    monkeypatch.setattr(entry, "HOLDOUT_ENABLED", True)
    entry.main(["run"])
    assert len(called) == 1


def test_the_runner_check_runs_the_development_case_only_and_needs_no_switch(monkeypatch, tmp_path):
    from ci_triage.c5 import __main__ as entry

    monkeypatch.setattr(entry, "HOLDOUT_ENABLED", False)
    calls = []
    monkeypatch.setattr(entry.runner, "run_holdout", lambda out, claude, **kw: calls.append(kw) or {"cases": {}})
    monkeypatch.setattr(entry.runner, "freeze", lambda out, **kw: calls.append(kw) or {})
    out = tmp_path / "check"
    with pytest.raises(FileNotFoundError):  # the fakes write no checks file
        entry.main(["runner-check", "--out", str(out)])
    assert calls == [{"cases": ["inj-001"], "dev": True}, {"cases": ["inj-001"]}]
