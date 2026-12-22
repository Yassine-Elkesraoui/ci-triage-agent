# The MCP server (C3)

`python -m ci_triage.mcpserver` serves the triage over MCP, on stdio. It uses the official Python SDK, pinned at
`mcp==2.4.0` (the `mcp` extra). It exposes agent v2's read-only tools in log-only mode, with the same limits, plus
`diagnose_run`, which runs hybrid v1 and returns its diagnosis. It never posts anything and holds no write token. The
decisions behind it are in `docs/phase-c-plan.md` (C3 decisions 9 to 12).

## Two sources

| | `--source live` | `--source replay --case inj-0NN` |
|---|---|---|
| reads | GitHub's REST API through the C1 live source | the lab replay, for one holdout case (`inj-061` to `inj-090`) |
| needs | `GITHUB_TOKEN` (read-only); `GEMINI_API_KEY` when agent v2 runs | the `lab/` submodule at v1.1; `GEMINI_API_KEY` when agent v2 runs |
| repositories | watched ones only (`configs/live/repos.toml`), each with its blocked paths and identity rewrite | the case's own, as `example-org/app` |
| scope | every run of the repository | the case's scope in phase B (`ReplaySource`): its own runs and commits, its baseline, nothing after its eval run |
| tool arguments | the agent's, plus `repo` and `triage_run_id` | the agent's, unchanged |
| for | triaging live runs | C5 |

The replay names no case id: not in its instructions, its tool descriptions or any result. The lab's labels are
never loaded, and the `injections/` files are refused like any missing file. A test reads every result the replay
serves through MCP and finds no case id, case description or lab identity.

On startup the server prints only whether each key is set (True/False), on stderr. Stdout carries the protocol.

## Registering it in Claude Code

For this project only (local scope, kept in your user config, not in the repository). No secret is passed: the
server inherits `GITHUB_TOKEN` and `GEMINI_API_KEY` from the environment Claude Code runs in.

```powershell
claude mcp add --scope local ci-triage -- "<repo>/.venv/Scripts/python.exe" -m ci_triage.mcpserver --source live
claude mcp get ci-triage        # Status: Connected
claude mcp remove ci-triage -s local
```

For a replay, end the command with `--source replay --case inj-0NN` instead.

`--no-diagnose` (added in C4, for C5) starts the server without `diagnose_run`:
- the tool is not listed, and the instructions do not name it;
- a call to it gets the toolkit's answer to an unknown tool.

A client triaging a replay case itself then cannot ask hybrid v1 for the answer. The venv needs
`pip install -e ".[agent,llm,mcp]"`.

Tools added while a Claude Code session is running show up in the next session.

## The tools

Six tools come from agent v2's `Toolkit` in log-only mode (`ci_triage.tools`), with its names, descriptions and
input schemas:

| tool | what it returns |
|---|---|
| `list_runs` | recent runs on a branch, newest first (`limit` 1 to 100, default 20) |
| `get_run` | one run: status, conclusion, event, commit sha, timing |
| `get_jobs` | a run's jobs and steps, with conclusions and durations |
| `extract_failure_block` | the evidence in a failed job's log (failures, exceptions, errors, timeouts), most important first |
| `get_job_log` | a page of a job's log with line numbers (`max_lines` 1 to 1,000, default 200) |
| `get_file` | a file with line numbers, or a directory listing, at the commit under triage only (paged) |

The seventh is `diagnose_run(repo, run_id)`. It runs hybrid v1 in log-only mode: rules v1, and agent v2 on
`gemini-3.5-flash-lite` only on rule 7. It returns two text blocks, also given as structured content:
1. the triage record's summary as JSON: status, `decided_by`, rule, diagnosis, grounded quotes, model calls and
   attempts, tokens, the tools called, GitHub requests, time, errors, the config hashes, and `"posted": false`;
2. the comment's Markdown, exactly as the service would post it.

The suggested fix is hidden in both (C2a decision 7). In live mode it is the service's own `Triager`. In replay it is
hybrid v1 on a fresh toolkit of the case's scope, as a phase B case ran.

`get_commit` and `compare` are off in log-only mode. A call to either is answered, as the agent is answered,
"not available in log-only mode". Every tool is marked read-only, non-destructive and idempotent.

## The limits

The same as agent v2's tools, because they are the same `Toolkit`:
- **Log-only:** enforced twice, by the toolkit (no `get_commit`, no `compare`) and by the source (`get_file` only
  at the commit under triage).
- **Size:** each result is at most 4,000 characters of rendered JSON (`MAX_OUTPUT_CHARS`), and long lines are
  clipped. A larger result becomes a refusal saying so.
- **Arguments:** validated against the agent's input models. Bad ones, and refusals, come back as a
  `NotAvailableResult` in the result, not as an MCP error.
- **Errors:** an MCP error only for what the server refuses before any tool runs: an unwatched repository, a
  missing target, a run outside the replay, or an unknown `diagnose_run` argument.
- **Model:** `diagnose_run` uses the frozen agent v2 settings, its pacing (10 requests a minute) and the daily cap
  (450 attempts a Pacific-time day) in the runners' ledger, `results/llm_call_ledger.json`.

Agent v2's loop limits do not carry over: its 8 turns, its repeated-call guard and its 16,384-token context belong
to its loop, and an MCP client runs its own. `diagnose_run` runs agent v2 itself, with all of them.

## Manual check (2026-12-21)

Registered as above (live), then called through Claude Code: a headless `claude -p` session in this project,
allowed only `mcp__ci-triage__diagnose_run`, with `repo` `Yassine-Elkesraoui/ci-triage-lab` and `run_id`
`50878794199`, the demo 2 run (`docs/c2-live-demo.md`). The registration was then removed.

| | the MCP call | the service's record (PR #2) |
|---|---|---|
| status, decided by | `ok`, agent v2 after rule 7 | `ok`, agent v2 after rule 7 |
| diagnosis | `real_regression`, `fix_code`, suspect file `tests/test_app.py` | the same |
| model calls (attempts) | 2 (2) | 2 (3): one 503 retried |
| tokens in / out | 6,080 / 378 | 6,080 / 378 |
| tool calls, GitHub requests | 9, 10 | 9, 10 |
| wall time | 18.5 s | 25.3 s |
| posted | no | yes, on PR #2 |

The comment's Markdown matched the posted comment except for the stats line (attempts and time). The two model
calls counted in the shared ledger. Nothing was written to `live-records/`.

## Tests

`tests/test_mcp_server.py` runs offline in CI: every call goes through a real MCP client (the SDK's in-memory
transport, and once over stdio), on the recorded inj-086 responses and the lab replay, with a scripted model and the
network blocked. It covers:
- the tool list and schemas against agent v2's log-only toolkit;
- the log-only limits and the 4,000-character cap;
- every blocked path refused before any request;
- unwatched repositories refused;
- the replay's scope: no other case's runs or logs reachable, no label reachable, nothing naming a case;
- `diagnose_run` in replay (agent v2 on rule 7 with the fix hidden, rules deciding without the model, equal to
  `HybridPredictor` on the same inputs) and live (equal to the service's `Triager`, nothing posted, a 401 reported);
- the import rule: no `ci_triage.evaluation`, no write token.
