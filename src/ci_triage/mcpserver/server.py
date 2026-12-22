"""The MCP server: the backend's tools and ``diagnose_run``, on the official Python SDK's low-level ``Server``.

The low-level server takes each tool's input schema as given, so the tools keep the exact JSON schemas of the
agent's input models; the toolkit validates the arguments itself and answers bad ones as the agent's toolkit does,
with a ``NotAvailableResult``. A call the server refuses before any tool runs (``ToolError``: no such target, an
unwatched repository, a run outside the replay) comes back as an error result.

``build_server(backend, diagnose=False)`` (``--no-diagnose``) leaves ``diagnose_run`` out: it is not listed, and a
call to it is answered like a call to any unknown tool. C5 needs that: a client that triages a replay case itself
must not be able to ask hybrid v1 for the answer.

``build_server(backend, c5=C5Tools(...), instructions=False)`` is C5's mode (``--submit``, ``--no-instructions``;
``mcpserver/c5.py``): agent v2's exact tool definitions plus ``submit_diagnosis``, its loop's rules, and no
instructions, since agent v2 had none.

Every tool is marked read-only, non-destructive and idempotent. Calls run one at a time in a worker thread, since
the tools and the triage block on HTTP and on the model.
"""

from __future__ import annotations

import json
from typing import Any

import anyio
import mcp_types as types
from mcp.server import Server

from ci_triage.tools import TOOLS, render
from ci_triage.tools.models import NotAvailableResult
from ci_triage.agent.loop_v2 import SUBMIT
from ci_triage.mcpserver.backends import DIAGNOSE_DESCRIPTION, DIAGNOSE_RUN, DIAGNOSE_SCHEMA, Backend, ToolError
from ci_triage.mcpserver.c5 import C5Tools

SERVER_NAME = "ci-triage"
SERVER_VERSION = "0.1.0"


def _annotations(backend: Backend) -> types.ToolAnnotations:
    return types.ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True,
                                 open_world_hint=backend.source == "live")


def tool_list(backend: Backend, diagnose: bool = True) -> list[types.Tool]:
    annotations = _annotations(backend)
    tools = [types.Tool(name=d["name"], description=d["description"], input_schema=d["input_schema"],
                        annotations=annotations) for d in backend.tool_definitions()]
    if diagnose:
        tools.append(types.Tool(name=DIAGNOSE_RUN, description=DIAGNOSE_DESCRIPTION, input_schema=DIAGNOSE_SCHEMA,
                                annotations=annotations))
    return tools


def _text(text: str, is_error: bool = False) -> types.CallToolResult:
    return types.CallToolResult(content=[types.TextContent(type="text", text=text)], is_error=is_error)


def c5_tool_list(backend: Backend, c5: C5Tools) -> list[types.Tool]:
    """C5: agent v2's definitions as given (``C5Tools.definitions``); the six tools read-only, the answer not."""
    annotations = _annotations(backend)
    return [types.Tool(name=d["name"], description=d["description"], input_schema=d["input_schema"],
                       annotations=None if d["name"] == SUBMIT else annotations) for d in c5.definitions()]


def build_server(backend: Backend, diagnose: bool = True, *, c5: C5Tools | None = None,
                 instructions: bool = True) -> Server:
    lock = anyio.Lock()
    if c5 is not None:
        diagnose = False
    text = (backend.instructions if diagnose else backend.instructions_without_diagnose) if instructions else None

    async def list_tools(ctx: Any, params: types.PaginatedRequestParams | None) -> types.ListToolsResult:
        return types.ListToolsResult(tools=c5_tool_list(backend, c5) if c5 is not None else tool_list(backend, diagnose))

    def run(name: str, arguments: dict[str, Any]) -> types.CallToolResult:
        if c5 is not None:
            return _text(c5.call(name, arguments))
        try:
            if name == DIAGNOSE_RUN and not diagnose:  # exactly the toolkit's answer to an unknown tool
                return _text(render(NotAvailableResult.of(f"tool {name!r}", f"unknown tool; tools are: {', '.join(TOOLS)}")))
            if name == DIAGNOSE_RUN:
                extra = set(arguments) - set(DIAGNOSE_SCHEMA["properties"])
                if extra:
                    raise ToolError(f"unknown arguments: {', '.join(sorted(extra))}")
                answer = backend.diagnose(arguments.get("repo"), arguments.get("run_id"))
                result = types.CallToolResult(
                    content=[types.TextContent(type="text", text=json.dumps(answer["result"], indent=1,
                                                                            ensure_ascii=False)),
                             *([types.TextContent(type="text", text=answer["comment_markdown"])]
                               if answer["comment_markdown"] else [])],
                    structured_content=answer, is_error=answer["result"]["status"] != "ok")
                return result
            return _text(backend.call(name, arguments))
        except ToolError as error:
            return _text(str(error), is_error=True)

    async def call_tool(ctx: Any, params: types.CallToolRequestParams) -> types.CallToolResult:
        arguments = params.arguments if isinstance(params.arguments, dict) else {}
        async with lock:
            return await anyio.to_thread.run_sync(run, params.name, dict(arguments))

    return Server(SERVER_NAME, version=SERVER_VERSION, instructions=text,
                  on_list_tools=list_tools, on_call_tool=call_tool)
