"""Print the evidence bundle for one failing run of a watched repository, read live. No model is called.

The bundle is the first user turn agent v2 would see (``llm_once.gather_bundle`` with the one-call config that
``configs/agent_v2.toml`` names), built through the toolkit for the mode over a ``LiveSource``. It goes to
stdout; the token check and, with ``--calls``, the tool calls go to stderr.

    python -m ci_triage.live.evidence --repo Yassine-Elkesraoui/ci-triage-lab --run-id 46883134709 --mode log-only

``GITHUB_TOKEN`` (read-only) is used if set; only whether it is set is printed. ``--mode`` is required: log-only
was phase B's headline condition, and the live mode is a C2 decision.
"""

from __future__ import annotations

import argparse
import os
import sys

from ci_triage.agent.config import DEFAULT_AGENT_CONFIG, load_agent_config
from ci_triage.live.http import GitHubClient, GitHubError
from ci_triage.live.policy import is_watched, policy_for
from ci_triage.live.source import LiveSource
from ci_triage.predictors.base import CaseView
from ci_triage.predictors.llm_once import gather_bundle
from ci_triage.tools import Mode, make_toolkit


def build_bundle(source: LiveSource, mode: Mode | str, agent_config=DEFAULT_AGENT_CONFIG):  # noqa: ANN001, ANN201
    """(bundle, toolkit) for ``source``'s run in ``mode``, as agent v2 builds its first turn."""
    one_call = load_agent_config(agent_config).bundle
    toolkit = make_toolkit(source, source.target.head_sha, mode)
    bundle = gather_bundle(CaseView(run_id=source.target.run_id), toolkit, one_call.config.budget,
                           len(one_call.prompt.system), one_call.config.generation.max_output_tokens)
    return bundle, toolkit


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m ci_triage.live.evidence", description=__doc__.split("\n\n")[0])
    parser.add_argument("--repo", required=True, help="watched repository, owner/name")
    parser.add_argument("--run-id", required=True, type=int, help="the failed workflow run to triage")
    parser.add_argument("--mode", required=True, choices=[m.value for m in Mode], help="evaluation mode (required)")
    parser.add_argument("--agent-config", default=str(DEFAULT_AGENT_CONFIG),
                        help="agent config whose bundle config is used (default: configs/agent_v2.toml)")
    parser.add_argument("--calls", action="store_true", help="also list the tool calls on stderr")
    args = parser.parse_args(argv)

    policy = policy_for(args.repo)
    if not is_watched(args.repo):
        print(f"{args.repo} has no entry in configs/live/repos.toml: no paths are blocked", file=sys.stderr)
    client = GitHubClient(os.environ.get("GITHUB_TOKEN"))
    print(f"GITHUB_TOKEN set: {client.token_set}", file=sys.stderr)
    try:
        source = LiveSource(args.repo, args.run_id, client, policy)
        bundle, toolkit = build_bundle(source, args.mode, args.agent_config)
    except (GitHubError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    sys.stdout.write(bundle.user_message())
    if args.calls:
        for call in toolkit.calls:
            flag = "" if call.available else " (not available)"
            print(f"tool {call.tool} {call.arguments}: {call.output_chars} chars{flag}"
                  + (f"; error: {call.error}" if call.error else ""), file=sys.stderr)
    print(f"{client.requests} HTTP requests", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
