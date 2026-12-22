"""Run the MCP server over stdio.

    python -m ci_triage.mcpserver --source live
    python -m ci_triage.mcpserver --source replay --case inj-0NN
    python -m ci_triage.mcpserver --source replay --case inj-0NN --no-diagnose   # no diagnose_run (C5)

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


def build_backend(source: str, case_id: str | None):  # noqa: ANN201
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
    holdout = {case.case_id: case for case in load_cases(lab, added_in="1.1")}
    if case_id not in holdout:
        raise SystemExit(f"{case_id} is not a holdout case (inj-061 to inj-090)")
    _say(f"source replay, one holdout case; GEMINI_API_KEY set: {bool(os.environ.get('GEMINI_API_KEY'))}")
    return ReplayBackend(holdout[case_id], lab)


async def serve(backend, diagnose: bool = True) -> None:  # noqa: ANN001
    from mcp.server.stdio import stdio_server

    from ci_triage.mcpserver.server import build_server

    server = build_server(backend, diagnose)
    async with stdio_server() as (read_stream, write_stream):
        await server.run(read_stream, write_stream, server.create_initialization_options())


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m ci_triage.mcpserver", description=__doc__.split("\n\n")[0])
    parser.add_argument("--source", choices=("live", "replay"), required=True)
    parser.add_argument("--case", help="replay only: the holdout case to serve (inj-061 to inj-090)")
    parser.add_argument("--no-diagnose", action="store_true",
                        help="leave diagnose_run out: not listed, and refused like an unknown tool")
    args = parser.parse_args(argv)
    if args.no_diagnose:
        _say("diagnose_run is off")
    from ci_triage.tracing import setup

    _say(f"traces: {setup('ci-triage-mcp') or 'off'}")
    anyio.run(serve, build_backend(args.source, args.case), not args.no_diagnose)


if __name__ == "__main__":
    main()
