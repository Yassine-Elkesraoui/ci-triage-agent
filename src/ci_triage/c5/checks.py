"""C5's checks (``docs/c5-protocol.md``, sections 4 to 6, as amended): isolation, transcript, tool parity, and the
scans for the token and for anything from this machine.

The private strings searched for are read at run time: the user name and home folder, the repository's folder,
the e-mail addresses in git's config and history, and the owners and names in the git remotes. No file in the
repository holds them. Reports give a label and a count for each, never the string; the token gives a count only.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from collections import Counter
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from ci_triage.c5 import fixed_text
from ci_triage.c5.proxy import is_turn, read_log, usage_and_model
from ci_triage.labpaths import REPO_ROOT

CASE_ID = re.compile(r"inj-\d{3}")
TOOL_PREFIX = "mcp__triage__"


# -- private strings -----------------------------------------------------------------------------------------------
def _git(*args: str, cwd: Path = REPO_ROOT) -> str:
    try:
        return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, timeout=30).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def _path_forms(path: str) -> set[str]:
    """A Windows path as text may hold it: backslashes, doubled (JSON), forward slashes, and the Git-Bash form."""
    p = str(path).rstrip("\\/")
    forms = {p, p.replace("\\", "\\\\"), p.replace("\\", "/")}
    if len(p) > 2 and p[1] == ":":
        forms.add("/" + p[0].lower() + p[2:].replace("\\", "/"))
    return {f for f in forms if len(f) > 3}


def private_strings(extra_paths: Iterable[str | Path] = ()) -> dict[str, set[str]]:
    """label -> the strings (case-insensitive) that must not reach the model or be committed."""
    found: dict[str, set[str]] = {}
    home = Path(os.environ.get("USERPROFILE") or Path.home())
    names = {os.environ.get("USERNAME", ""), home.name}
    found["user name"] = {n for n in names if len(n) >= 3}
    found["home folder"] = _path_forms(str(home))
    found["repository folder"] = _path_forms(str(REPO_ROOT))
    for extra in extra_paths:
        found.setdefault("local path", set()).update(_path_forms(str(extra)))
    emails = set(_git("config", "user.email").split())
    for repo in (REPO_ROOT, REPO_ROOT / "lab"):
        emails.update(_git("log", "--format=%ae%n%ce", cwd=repo).split())
    found["e-mail address"] = {e for e in emails if "@" in e and not e.endswith("noreply.github.com")
                               and not e.endswith("anthropic.com")}
    owners, repos = set(), set()
    for repo in (REPO_ROOT, REPO_ROOT / "lab"):
        url = _git("remote", "get-url", "origin", cwd=repo).strip()
        match = re.search(r"[:/]([^/:]+)/([^/]+?)(?:\.git)?$", url)
        if match:
            owners.add(match[1])
            repos.add(match[2])
    found["repository owner"] = {o for o in owners if len(o) >= 3}
    found["repository name"] = {r for r in repos if len(r) >= 3}
    return {label: values for label, values in found.items() if values}


def count_private(text: str, private: dict[str, set[str]]) -> dict[str, int]:
    low = text.lower()
    counts = {label: sum(low.count(s.lower()) for s in values) for label, values in private.items()}
    counts["case id"] = len(CASE_ID.findall(text))
    return {label: n for label, n in counts.items() if n}


def token_count(paths: Iterable[Path], token: str | None) -> int:
    """How many times the token occurs in these files (and in their JSON-escaped form). Only the count is used."""
    if not token:
        return 0
    total = 0
    for path in paths:
        try:
            text = Path(path).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        total += text.count(token) + (text.count(json.dumps(token)[1:-1]) if json.dumps(token)[1:-1] != token else 0)
    return total


def files_under(*roots: Path) -> list[Path]:
    out: list[Path] = []
    for root in roots:
        root = Path(root)
        if root.is_file():
            out.append(root)
        elif root.is_dir():
            out.extend(p for p in root.rglob("*") if p.is_file())
    return sorted(out)


def resume_texts(loaded) -> set[str]:  # noqa: ANN001
    """The user turns the harness itself sends on a resume: agent v2's final-turn and repair messages."""
    from ci_triage.agent.loop_v2 import NO_SUBMISSION

    return {loaded.prompt.final_turn or "", loaded.prompt.repair_message(NO_SUBMISSION)}


# -- the transcript and the request log ----------------------------------------------------------------------------
def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not Path(path).exists():
        return []
    out = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line.startswith("{"):
            try:
                out.append(json.loads(line))
            except ValueError:
                continue
    return out


def init_events(transcript: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [e for e in transcript if e.get("type") == "system" and e.get("subtype") == "init"]


def transcript_tool_uses(transcript: list[dict[str, Any]]) -> list[dict[str, Any]]:
    uses = []
    for event in transcript:
        message = event.get("message") if event.get("type") == "assistant" else None
        for block in (message or {}).get("content") or []:
            if isinstance(block, dict) and block.get("type") in ("tool_use", "server_tool_use", "mcp_tool_use"):
                uses.append(block)
    return uses


def _text_of(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text")
    return ""


def request_turns(log: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The conversation's model requests that reached the model: one per turn (no retry, none the gate refused)."""
    return [e for e in log if e.get("method") == "POST" and not e.get("retry") and not e.get("refused")
            and is_turn(e.get("path", ""), e.get("request"), TOOL_PREFIX)]


def system_blocks(request: dict[str, Any]) -> list[str]:
    system = request.get("system")
    if isinstance(system, str):
        return [system]
    return [b.get("text", "") for b in system or [] if isinstance(b, dict)]


def tool_results_by_id(log: list[dict[str, Any]]) -> dict[str, str]:
    """tool_use id -> the text the model received as its result (from the requests that carried it)."""
    out: dict[str, str] = {}
    for entry in request_turns(log):
        for message in entry["request"].get("messages") or []:
            for block in message.get("content") or [] if isinstance(message.get("content"), list) else []:
                if isinstance(block, dict) and block.get("type") == "tool_result":
                    out.setdefault(block.get("tool_use_id"), _text_of(block.get("content")))
    return out


def request_tool_uses(log: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen, uses = set(), []
    for entry in request_turns(log):
        for message in entry["request"].get("messages") or []:
            if message.get("role") != "assistant" or not isinstance(message.get("content"), list):
                continue
            for block in message["content"]:
                if isinstance(block, dict) and block.get("type", "").endswith("tool_use") and block.get("id") not in seen:
                    seen.add(block.get("id"))
                    uses.append(block)
    return uses


# -- check 1 (as changed by deviation D1) --------------------------------------------------------------------------
REFUSED_UNKNOWN = "No such tool available"


def _key(arguments: Any) -> str:
    return json.dumps(arguments, sort_keys=True, ensure_ascii=False)


def tool_results_with_errors(transcripts: list[list[dict[str, Any]]], log: list[dict[str, Any]]) -> dict[str, dict]:
    """tool_use id -> {"is_error", "text"} of the result the model got, from the transcripts and the request log."""
    out: dict[str, dict[str, Any]] = {}
    messages = [m for entry in request_turns(log) for m in entry["request"].get("messages") or []]
    messages += [e.get("message") or {} for t in transcripts for e in t if e.get("type") == "user"]
    for message in messages:
        content = message.get("content")
        for block in content if isinstance(content, list) else []:
            if isinstance(block, dict) and block.get("type") == "tool_result":
                found = out.setdefault(block.get("tool_use_id"), {"is_error": False, "text": ""})
                found["is_error"] = found["is_error"] or bool(block.get("is_error"))
                found["text"] = found["text"] or _text_of(block.get("content"))
    return out


def tool_call_check(*, transcripts: list[list[dict[str, Any]]], log: list[dict[str, Any]],
                    calls: list[dict[str, Any]], server_tools: set[str]) -> dict[str, Any]:
    """Check 1, as changed by deviation D1, over a whole case.

    Every call is one of the server's tools (``mcp__triage__<name>``), or a **misnamed call**: its name is exactly
    the bare name of one of the server's tools, Claude Code refused it before anything ran ("No such tool
    available"), and the server's call log shows it never reached the server. A misnamed call is reported, not a
    void. Any other call (a built-in tool, any other name, a bare-name call that was not refused or that ran)
    fails the check."""
    uses: dict[str, dict[str, Any]] = {}
    for transcript in transcripts:
        for use in transcript_tool_uses(transcript):
            uses.setdefault(use.get("id"), use)
    for use in request_tool_uses(log):
        uses.setdefault(use.get("id"), use)
    results = tool_results_with_errors(transcripts, log)
    prefixed = Counter((u["name"][len(TOOL_PREFIX):], _key(u.get("input"))) for u in uses.values()
                       if str(u.get("name")).startswith(TOOL_PREFIX))
    logged = Counter((c.get("tool"), _key(c.get("arguments"))) for c in calls)
    first_seen: dict[str, int | None] = {}
    for entry in request_turns(log):
        for message in entry["request"].get("messages") or []:
            content = message.get("content")
            for block in content if message.get("role") == "assistant" and isinstance(content, list) else []:
                if isinstance(block, dict) and block.get("id") not in first_seen and entry.get("turn"):
                    first_seen[block.get("id")] = entry["turn"] - 1  # made by the previous turn's answer
    misnamed: list[dict[str, Any]] = []
    failures: list[str] = []
    for use_id, use in uses.items():
        name = str(use.get("name"))
        if name.startswith(TOOL_PREFIX):
            continue
        if name not in server_tools:
            failures.append(f"non-MCP tool call: {name!r}")
            continue
        result = results.get(use_id)
        refused = result is not None and result["is_error"] and REFUSED_UNKNOWN in result["text"]
        key = (name, _key(use.get("input")))
        ran = logged[key] > prefixed[key]
        if not refused:
            failures.append(f"a call to the bare name {name!r} was not refused as an unknown tool")
        elif ran:
            failures.append(f"a call to the bare name {name!r} reached the server")
        else:
            misnamed.append({"id": use_id, "name": name, "turn": first_seen.get(use_id)})
    return {"ok": not failures, "failures": failures, "misnamed": misnamed}


def added_messages(request: dict[str, Any], expected_user: set[str]) -> list[str]:
    """Texts in the conversation that neither the model, the tools nor the harness wrote: messages in a role other
    than user and assistant, and user text other than the expected (the bundle, agent v2's resume messages)."""
    out = []
    for message in request.get("messages") or []:
        role, content = message.get("role"), message.get("content")
        if role == "assistant":
            continue
        blocks = [content] if isinstance(content, str) else [b.get("text", "") for b in content or []
                                                            if isinstance(b, dict) and b.get("type") == "text"]
        for text in blocks:
            if role != "user" or text not in expected_user:
                out.append(text)
    return out


def check_session(*, transcript: list[dict[str, Any]], log: list[dict[str, Any]], expected_tools: list[dict[str, Any]],
                  system: str, bundle: str | None, model: str, private: dict[str, set[str]],
                  answer_only_tools: list[dict[str, Any]] | None = None,
                  expected_user: set[str] | None = None, misnamed_ids: set[str] | None = None) -> dict[str, Any]:
    """One session's isolation and transcript checks. ``bundle`` is the first user message (None on a resume);
    ``expected_user`` the other user texts the harness sends (agent v2's final-turn and repair messages);
    ``misnamed_ids`` the misnamed calls ``tool_call_check`` confirmed for the case (deviation D1)."""
    failures: list[str] = []
    notes: list[str] = []
    expected_names = sorted(TOOL_PREFIX + t["name"] for t in expected_tools)
    allowed_sets = [expected_names] + ([sorted(TOOL_PREFIX + t["name"] for t in answer_only_tools)]
                                       if answer_only_tools is not None else [])

    # 1. only the server's tools are offered (init event) and called (transcript and request log)
    inits = init_events(transcript)
    if not inits:
        failures.append("no init event in the transcript")
    for init in inits:
        tools = sorted(init.get("tools") or [])
        if tools not in allowed_sets:
            failures.append(f"init offers other tools: {[t for t in tools if t not in expected_names]} "
                            f"or misses {[t for t in expected_names if t not in tools]}")
        servers = [(s.get("name"), s.get("status")) for s in init.get("mcp_servers") or []]
        if servers != [("triage", "connected")]:
            failures.append(f"init MCP servers: {servers}")
        if init.get("model") != model:
            failures.append(f"init model {init.get('model')!r}")
    called = transcript_tool_uses(transcript) + request_tool_uses(log)
    other = sorted({str(u.get("name")) for u in called if not str(u.get("name")).startswith(TOOL_PREFIX)
                    and u.get("id") not in (misnamed_ids or set())})
    if other:
        failures.append(f"non-MCP tool calls: {other}")

    # 2. what the model received: system prompt, tools, first message, models
    turns = request_turns(log)
    if log and not turns:
        failures.append("no conversation request in the request log")
    added_system: set[str] = set()
    tool_mismatch: set[str] = set()
    models: set[str] = set()
    by_name = {TOOL_PREFIX + t["name"]: t for t in expected_tools + (answer_only_tools or [])}
    for entry in turns:
        request = entry["request"]
        blocks = system_blocks(request)
        if system not in blocks:
            failures.append(f"request {entry['seq']}: agent v2's system text is not a system block")
        added_system.update(b for b in blocks if b != system)
        for tool in request.get("tools") or []:
            want = by_name.get(tool.get("name"))
            if want is None:
                failures.append(f"request {entry['seq']}: tool {tool.get('name')!r} offered")
                continue
            if tool.get("description") != want["description"] or tool.get("input_schema") != want["input_schema"]:
                tool_mismatch.add(tool.get("name"))
        found = usage_and_model(entry)
        if found["model"]:
            models.add(found["model"])
        if request.get("model") != model:
            failures.append(f"request {entry['seq']}: model {request.get('model')!r}")
    if tool_mismatch:
        failures.append(f"tool definitions differ from agent v2's: {sorted(tool_mismatch)}")
    if models - {model}:
        failures.append(f"answers from other models: {sorted(models - {model})}")
    added_user: list[str] = []
    if turns and bundle is not None:
        first = (turns[0]["request"].get("messages") or [{}])[0]
        content = first.get("content")
        texts = [content] if isinstance(content, str) else [b.get("text", "") for b in content or []
                                                            if isinstance(b, dict) and b.get("type") == "text"]
        if bundle not in texts:
            failures.append("the first user message does not hold the bundle as one text block")
        added_user = [t for t in texts if t != bundle]
    expected = set(expected_user or set()) | ({bundle} if bundle is not None else set())
    added_messages_seen: list[str] = []
    for entry in turns:
        for text in added_messages(entry["request"], expected):
            if text not in added_messages_seen:
                added_messages_seen.append(text)
    fixed: dict[str, int] = {}
    for text in sorted(added_system) + added_user + added_messages_seen:
        name = fixed_text.which(text)
        if name is None:  # check 3: added text that differs from the fixed templates
            failures.append(f"added text differs from the fixed templates ({len(text)} chars: {text[:40]!r})")
            notes.append(f"added, not a fixed template ({len(text)} chars): {text[:80]!r}")
        else:
            fixed[name] = fixed.get(name, 0) + 1
    if fixed:
        notes.append(f"fixed texts added by Claude Code: {sorted(fixed)}")

    # 3. nothing from this machine, and no case id, in any request or in the transcript
    leaks: dict[str, int] = {}
    for entry in log:
        for label, n in count_private(json.dumps(entry.get("request"), ensure_ascii=False), private).items():
            leaks[label] = leaks.get(label, 0) + n
    for event in transcript:
        if event.get("type") == "system" and event.get("subtype") == "init":
            event = {k: v for k, v in event.items() if k not in ("cwd",)}  # the run folder, checked below
        for label, n in count_private(json.dumps(event, ensure_ascii=False), private).items():
            leaks[label] = leaks.get(label, 0) + n
    if leaks:
        failures.append(f"private strings or case ids: {leaks}")
    return {"ok": not failures, "failures": failures, "notes": notes, "turns": len(turns),
            "models": sorted(models), "tools_offered": sorted(inits[0].get("tools") or []) if inits else []}


# -- tool parity ---------------------------------------------------------------------------------------------------
def parity(calls: list[dict[str, Any]], received: dict[str, str], uses: list[dict[str, Any]], toolkit: Any,
           repeat_prefix: Any, call_key: Any, render: Any) -> dict[str, Any]:
    """Replay the server's call sequence through agent v2's loop rules on ``toolkit`` (one that has gathered the
    bundle, as agent v2's had), and compare each result with what the server returned and the model received."""
    earlier: dict[str, tuple[int, str]] = {}
    compared, server_diffs, model_diffs = 0, [], []
    remaining = list(uses)
    for call in calls:
        if call["kind"] not in ("tool", "repeat"):
            continue
        name, arguments = call["tool"], call["arguments"]
        key = call_key(name, arguments)
        if key in earlier:
            first_turn, output = earlier[key]
            expected = f"{repeat_prefix(first_turn)}\n{output}"
        else:
            expected = render(toolkit.call(name, arguments))
            earlier[key] = (call["turn"], expected)
        compared += 1
        if call["result"] != expected:
            server_diffs.append(call["seq"])
        use = next((u for u in remaining if u.get("name") == TOOL_PREFIX + name and u.get("input") == arguments), None)
        if use is not None:
            remaining.remove(use)
            if received.get(use.get("id")) is not None and received[use["id"]] != expected:
                model_diffs.append(call["seq"])
    return {"compared": compared, "identical_to_server": compared - len(server_diffs),
            "identical_to_model_input": compared - len(model_diffs), "server_diffs": server_diffs,
            "model_input_diffs": model_diffs}
