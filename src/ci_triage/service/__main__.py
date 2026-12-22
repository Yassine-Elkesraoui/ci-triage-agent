"""Run the webhook service: ``python -m ci_triage.service [--port 8080]``.

It listens on 127.0.0.1 by default; a cloudflared quick tunnel exposes it while demoing (C2 decision 2). In the
Docker image it listens on 0.0.0.0 inside the container (``--host``), and docker compose publishes it on the host's
127.0.0.1 only. It needs
``GITHUB_WEBHOOK_SECRET`` (it will not start without it), ``GITHUB_TOKEN`` (read-only) and ``GEMINI_API_KEY``.
``DRY_RUN`` defaults to 1 (print the comment, post nothing); posting (``DRY_RUN=0``) also needs
``GITHUB_WRITE_TOKEN``. Only whether each secret is set is printed. Console output is UTF-8 whatever the console's
code page (``utf8_console``), so comments print as they would be posted.
"""

from __future__ import annotations

import argparse
import logging
import os
import sys

from ci_triage.live.http import GitHubClient
from ci_triage.service.app import Service, create_app
from ci_triage.service.poster import Poster
from ci_triage.service.settings import Settings
from ci_triage.service.triage import Triager, gemini_hybrid


def utf8_console(*streams) -> None:  # noqa: ANN002
    """Write ``streams`` (default: stdout and stderr) in UTF-8, replacing what cannot be encoded."""
    for stream in streams or (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")


def build(settings: Settings) -> Service:
    hybrid = gemini_hybrid(settings.ledger_file)
    triager = Triager(hybrid, lambda: GitHubClient(settings.read_token))
    write = GitHubClient(settings.write_token) if settings.write_token else None
    poster = Poster(GitHubClient(settings.read_token), write, settings.dry_run)
    return Service(settings, triager, poster)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m ci_triage.service", description=__doc__.split("\n\n")[0])
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--host", default="127.0.0.1", help="address to listen on (the container: 0.0.0.0)")
    args = parser.parse_args(argv)
    utf8_console()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    settings = Settings.from_env()
    from ci_triage.tracing import setup

    print(f"traces: {setup('ci-triage-service') or 'off'}", file=sys.stderr)
    print(f"settings: {settings.describe()}, GEMINI_API_KEY set: {bool(os.environ.get('GEMINI_API_KEY'))}",
          file=sys.stderr)
    import uvicorn

    uvicorn.run(create_app(build(settings)), host=args.host, port=args.port, log_level="info")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
