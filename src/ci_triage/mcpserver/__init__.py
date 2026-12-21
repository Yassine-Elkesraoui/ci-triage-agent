"""Phase C, C3: an MCP server (stdio) over the agent's read-only tools, in log-only mode, plus ``diagnose_run``.

``python -m ci_triage.mcpserver --source live`` or ``--source replay --case inj-0NN`` (see ``__main__``).

- ``backends``: what the tools read. ``LiveBackend``: GitHub through the C1 live source, with each watched
  repository's policy (``configs/live/repos.toml``). ``ReplayBackend``: one phase B holdout case, scoped exactly as
  phase B scoped it (``ReplaySource`` in log-only mode).
- ``server``: the MCP ``Server``: the tools, their schemas and annotations, and the calls.

The server only reads. It never posts to GitHub and holds no write token. Like the rest of the live code, it must
not import ``ci_triage.evaluation``.
"""

from ci_triage.mcpserver.backends import DIAGNOSE_RUN, Backend, LiveBackend, ReplayBackend
from ci_triage.mcpserver.server import build_server

__all__ = ["DIAGNOSE_RUN", "Backend", "LiveBackend", "ReplayBackend", "build_server"]
