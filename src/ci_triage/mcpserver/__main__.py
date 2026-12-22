"""Run the MCP server over stdio.

    python -m ci_triage.mcpserver --source live
    python -m ci_triage.mcpserver --source replay --case inj-0NN
    python -m ci_triage.mcpserver --source replay --case inj-0NN --no-diagnose   # no diagnose_run (C5)
    python -m ci_triage.mcpserver --source replay --state DIR --no-diagnose --submit --no-instructions [--answer-only]

The last is C5's mode (``mcpserver/c5.py``, ``docs/c5-protocol.md``): the case id comes from ``DIR/case``, never
from the command line, and ``--dev`` allows a v1.0 development case there (the dry run only).

Live needs ``GITHUB_TOKEN`` (read-only) and, for ``diagnose_run`` on a rules fallback, ``GEMINI_API_KEY``. Replay
needs the lab submodule at v1.1 and, for ``diagnose_run`` on a fallback, ``GEMINI_API_KEY``. Only whether each is
set is printed, on stderr; stdout is the protocol.
"""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Sequence

import anyio


def _say(text: str) -> None:
    print(f"ci-triage MCP: {text}", file=sys.stderr, flush=True)


def build_backend(source: str, case_id: str | None, dev: bool = False):  # noqa: ANN201
    from ci_triage.mcpserver.backends import LiveBackend, ReplayBackend

    if source == "live":
        if case_id is not None:
            raise SystemExit("--case is for --source replay only")
        token = os.environ.get("GITHUB_TOKEN") or None
        _say(f"source live; GITHUB_TOKEN set: {token is not None}; "
             f"GEMINI_API_KEY set: {bool(os.environ.get('GEMINI_API_KEY'))}")
        if token is None:
            raise SystemExit("GITHUB_TOKEN is not set: the live source needs the read-only token")
        return LiveBackend(token)
    from ci_triage.replay import load_cases, load_lab

    if case_id is None:
        raise SystemExit("--source replay needs --case inj-0NN (a holdout case, inj-061 to inj-090)")
    lab = load_lab()
    if dev:  # C5's dry run: one v1.0 development case, never a holdout one
        development = {case.case_id: case for case in load_cases(lab, added_in="1.0")}
        if case_id not in development:
            raise SystemExit("--dev serves a v1.0 development case only")
        _say("source replay, one development case (--dev)")
        return ReplayBackend(development[case_id], lab)
    holdout = {case.case_id: case for case in load_cases(lab, added_in="1.1")}
    if case_id not in holdout:
        raise SystemExit(f"{case_id} is not a holdout case (inj-061 to inj-090)")
    _say(f"source replay, one holdout case; GEMINI_API_KEY set: {bool(os.environ.get('GEMINI_API_KEY'))}")
    return ReplayBackend(holdout[case_id], lab)


async def serve(backend, diagnose: bool = True, c5=None, instructions: bool = True) -> None:  # noqa: ANN001
    from mcp.server.stdio import stdio_server

    from ci_triage.mcpserver.server import build_server

    server = build_server(backend, diagnose, c5=c5, instructions=instructions)
    async with stdio_server() as (read_stream, write_stream):
        await server.run(read_stream, write_stream, server.create_initialization_options())


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m ci_triage.mcpserver", description=__doc__.split("\n\n")[0])
    parser.add_argument("--source", choices=("live", "replay"), required=True)
    parser.add_argument("--case", help="replay only: the holdout case to serve (inj-061 to inj-090)")
    parser.add_argument("--no-diagnose", action="store_true",
                        help="leave diagnose_run out: not listed, and refused like an unknown tool")
    c5 = parser.add_argument_group("C5 (docs/c5-protocol.md); all off by default")
    c5.add_argument("--state", help="replay only: the case's private folder; the case id is read from its 'case' file")
    c5.add_argument("--dev", action="store_true", help="with --state: a v1.0 development case (the dry run only)")
    c5.add_argument("--submit", action="store_true",
                    help="agent v2's tool definitions plus submit_diagnosis and its loop rules (needs --state)")
    c5.add_argument("--answer-only", action="store_true", help="with --submit: list submit_diagnosis only")
    c5.add_argument("--no-instructions", action="store_true", help="send no MCP instructions")
    args = parser.parse_args(argv)
    if args.state and (args.source != "replay" or args.case):
        raise SystemExit("--state is for --source replay, instead of --case")
    if (args.submit or args.dev) and not args.state:
        raise SystemExit("--submit and --dev need --state")
    if args.answer_only and not args.submit:
        raise SystemExit("--answer-only needs --submit")
    if args.no_diagnose:
        _say("diagnose_run is off")
    from ci_triage.tracing import setup

    _say(f"traces: {setup('ci-triage-mcp') or 'off'}")
    case_id = args.case
    if args.state:
        from ci_triage.mcpserver.c5 import read_case_id

        case_id = read_case_id(args.state)
    backend = build_backend(args.source, case_id, dev=args.dev)
    c5_tools = None
    if args.submit:
        from ci_triage.mcpserver.c5 import C5Tools

        c5_tools = C5Tools(backend.toolkit, args.state, answer_only=args.answer_only)
        _say("C5 mode: agent v2's tools and submit_diagnosis" + (", answer turn only" if args.answer_only else ""))
    anyio.run(serve, backend, not args.no_diagnose, c5_tools, not args.no_instructions)


if __name__ == "__main__":
    main()
