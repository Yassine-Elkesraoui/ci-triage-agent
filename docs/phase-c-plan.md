# Phase C plan: the phase B design on live GitHub failures

Written on 2026-12-17, before any phase C code. Phase B is finished and released (tag `results-v2`,
`reports/b5-summary.md`).

## Goal

Run the phase B design live on real GitHub Actions failures. The same predictor, tools, prompts and configs
that were evaluated offline against the lab replay should read a real repository through the GitHub REST API
and produce a diagnosis for a failing run.

## Rules for all of phase C

- Never change the frozen predictors, configs, prompts or any phase B file (`src/ci_triage/predictors/`,
  `src/ci_triage/agent/`, `configs/`, `prompts/`, `docs/preregistration/`, `reports/` as of `results-v2`,
  `results/`). New code goes in new modules.
- Never print or log a token or key. Output says only whether it is set (True/False), or its last 4 characters.
- CI must not call GitHub or any model. Tests that touch the live code run on recorded HTTP responses.
- The lab stays pinned at v1.1 (`lab/` at `eaafe72`).

## Decisions

1. **Hybrid v1 goes live.** Rules v1 decide when one of rules 1-6 fires. Agent v2 decides only on the rules'
   fallback (rule 7). `HybridPredictor` in `predictors/hybrid.py` is used unchanged.
   - **Why.** It was the only phase B candidate at the top score in both modes and on both models: 25/30
     log-only and 30/30 full, on Gemini and on Ollama (`reports/b5-summary.md`, section 4).
   - **What that reason does not say.** It is a description, not a test result. P3 and P4 (hybrid v1 vs
     rules v1) were not significant at α = 0.0125. In log-only mode, one-call v2 on Gemini and agent v1 on
     Ollama also scored 25/30. In full mode, the hybrid's 30/30 is the rules' 30/30: on single-change lab
     commits the rules decided every case, which limitation 3 of the B5 report attributes to the benchmark
     design. Post-hoc E6 (rules + one-call) matched the hybrid's log-only accuracy with far fewer model
     calls; it was chosen after looking and is not evaluated. So the choice rests on the hybrid being at the
     top everywhere, and on rules handling the cases they can without a model call. It does not rest on a
     demonstrated advantage.
2. **The first watched repository is ci-triage-lab** (`Yassine-Elkesraoui/ci-triage-lab`). Its redaction
   policy is the replay's (path blocks, commit messages and run titles redacted, label markers scrubbed,
   neutral identity), so the live predictor reads the same kind of data it was evaluated on.
3. **The model, the hosting and the mode were open after C1. They are decided in C2 (below).**

## C2 decisions (2026-12-17, before any C2 code)

1. **Model: `gemini-3.5-flash-lite`**, through the frozen agent v2 Gemini settings (`configs/agent_v2.toml`: temperature
   0, seed 42, thinking level minimal, 1,536 output tokens, 8 turns, one repair call). The pacing (10 requests per
   minute) and the daily cap (450 attempts per Pacific-time day) stay as frozen. The cap is counted in the same ledger
   file as the phase A and B runners (`results/llm_call_ledger.json`), so it holds across all of them.
2. **Hosting: my laptop**, exposed with a cloudflared quick tunnel only while demoing.
   - A quick tunnel gets a new random URL each time it starts, so the webhook's URL on GitHub must be updated for each
     demo.
   - GitHub does not retry a failed delivery on its own, so failures while the tunnel or the laptop is down are lost
     unless redelivered by hand.
   - The URL is public while the tunnel runs, so the webhook signature is the only gate.
3. **Live mode: log-only.**
   - It matches the replay exactly (C1 parity: the bundle and the rules' decision on all 6 cases), and it is phase B's
     headline condition.
   - Full mode stays off until a run can record whether a baseline was found. C1 showed that live `list_runs` shows
     only the newest ~19 runs, so full mode can silently get no diff.
4. **Blocked paths become a per-repository config.** The lab's list applies only to ci-triage-lab. A repository with
   no entry gets none of the lab's blocks.
5. **The lab's `CLAUDE.md` must be on the lab's blocked list before anyone edits it.**
   - Today it describes the application under test and is served by the replay.
   - Once edited to describe the lab, it would describe the dataset.
   - It is blocked from C2 on, and that is a new live-vs-replay difference beyond those in the C1 parity report:
     the replay serves it, live refuses it.
6. **Nothing is posted to GitHub in C2a.**
   - The service's dry run (`DRY_RUN=1`, the default) prints the comment it would post.
   - Posting will use a separate token, `GITHUB_WRITE_TOKEN`. The read token stays read-only.

## C2a review decisions (2026-12-17, presentation only: no predictor, config or prompt changed)

7. **The suggested fix is hidden in live comments.**
   - On the phase B holdout (hybrid v1, Gemini, log-only), the fix was exact in only 1 of the 21 cases whose fix
     can be scored automatically (`results/b3-analysis/b3-analysis.md`).
   - So the service's `show_fix` setting (`SHOW_FIX`) defaults to off. The comment then has no fix block, and its
     "Unverified suggestions" section ends with "No fix is suggested: in phase B, the fix was exact in only 1 of 21
     cases that could be scored."
   - The suspect file (13/30 right on the holdout) and the recommended action stay, as unverified suggestions.
     The test-file warning still applies to the suspect file.
   - The local record still stores the fix.
8. **Demos go through pull requests, which are closed without merging.**
   - The lab's CI (`.github/workflows/ci.yml`) runs only on a push to main and on a pull request into main.
     Pushing a demo branch alone starts no run, and nothing is ever merged into the lab's main.
   - Each demo is a branch from main (`demo-1`, `demo-2`), opened as a pull request into main. Its run then lists
     the PR, so the comment goes on the PR. Afterwards the PR is closed unmerged and the branch deleted.
   - Every banked lab run so far was a push to main, with no PR attached.

## C3 decisions (2026-12-21: C3 redefined as an MCP server)

9. **C3 is an MCP server, not a separate live triage runner.**
   - The old C3 row asked for a runner that takes a repo and a run id, runs hybrid v1 and writes one record per run.
     The C2a service's `Triager` already does that for the webhook. That row's success check is not claimed here.
   - C3 now exposes the triage over MCP instead: `python -m ci_triage.mcpserver`, over stdio, on the official Python
     SDK pinned at `mcp==2.4.0`, in a new module. No frozen file changes.
10. **The same tools and limits as agent v2, in log-only mode.**
    - These are the six log-only tools of the same `Toolkit`, with their input schemas, the 4,000-character cap and
      the double log-only enforcement.
    - Agent v2's loop limits (8 turns, the repeat guard, the 16,384-token context) belong to its loop, so an MCP
      client does not get them.
11. **`diagnose_run(repo, run_id)` runs hybrid v1 log-only and never posts.**
    - It returns the record's summary as JSON and the comment's Markdown, with the suggested fix hidden in both
      (decision 7).
    - The server holds no write token.
12. **Two sources.**
    - `--source live`: GitHub with the read token, for watched repositories only, with each repository's blocked
      paths.
    - `--source replay --case inj-0NN`: one holdout case, scoped exactly as in phase B (`ReplaySource`, log-only),
      naming no case id. The replay source is meant for C5.

## C4 decisions (2026-12-22: C4 redefined as packaging, tracing and regression tests)

13. **C4 is packaging, tracing and regression tests.**
    - The old C4 row was the demo failures. Both C2 demos ran (`docs/c2-live-demo.md`); decision 17 marks the
      old row superseded.
    - The MCP server also gets `--no-diagnose` (for C5): `diagnose_run` is neither listed nor callable.
14. **Locked dependencies, phase B's versions.**
    - The two lockfiles pin every package at the version in the venv where phase B ran.
    - CI installs from `requirements.lock` with hashes, on Python 3.11.9.
15. **Docker and tracing add no secret anywhere.**
    - Secrets come from `.env` (gitignored, outside the build context) at run time.
    - Tracing records no header, no query and no URL off the API host, and scrubs every secret.
    - Tracing wraps the frozen code; it does not edit it.
16. **The regression fixtures are copies, not results.**
    - `tests/data/regression/` holds banked diagnoses and tool calls extracted from the gitignored `results/`,
      with no label.
    - `results/` stays uncommitted.
    - Hybrid v1's Gemini answers are rebuilt from agent v2's banked records, so the regression makes no model call.

## C5 and C6 decisions (2026-12-22, after C4 was accepted, before any C5 code or run)

17. **The old C4 row ("Demo failures") and the old C5 row ("Watching") are superseded by the C2 demos.**
    - Both demo failures were pushed to ci-triage-lab with neutral commit messages and branch names. Their
      intended categories were written down before they ran (`docs/c2-live-demo.md`).
    - Each was triaged by the webhook service from GitHub's `workflow_run` event, with no manual step after
      the push, and its comment was posted on the pull request.
    - That covers the old rows' checks: the demo failures, and a new failing run getting a record with no
      manual step.
    - The demo-failure rules below still apply to any later live case.

    **Erratum (2026-12-23).** The claim that the demos' intended categories were written down before they ran
    is withdrawn.
    - `docs/c2-live-demo.md` was committed after both demos had run (`5b2e007`, 2026-12-21 19:21 UTC).
    - The repository holds no earlier dated record of the intended categories, so the committed files cannot
      show that they came first.
    - No label or accuracy is claimed for the demos (`reports/c-summary.md`, limitation 1).
    - The rest of this decision is unchanged.

18. **C5 is a comparison with Claude Code** (`docs/c5-protocol.md`). It runs on the 30 holdout cases, log-only,
    with exactly agent v2's tools and evidence through the C3 MCP server.
    - The protocol is committed before any C5 harness code is run on a holdout case.
    - Its raw outputs are frozen with a manifest and committed before any is graded, as in B3. The frozen run
      folder is force-added like `results/b3-holdout`; other `results/` output stays uncommitted.
19. **C6 is the phase C report plus the portfolio.**
    - The report covers what ran live, the cost and the failures, with C5's results in their own section.
    - The portfolio presents the project, from phase A to phase C.
    - No live or C5 figure is pooled with phase A or phase B, and none revises a phase B figure.

## Steps

Each step has one success check. A step is done when its check passes and the result is committed.

| step | what | success check |
|---|---|---|
| C1 | **Live GitHub source.** A `GitHubSource` over the REST API with the read-only `GITHUB_TOKEN`, with the same interface as `ReplaySource`, so every tool reads live data. The replay's path blocks are applied (the lab's `injections/`, label and dataset files, and the D1 release files are refused). It handles pagination, timeouts, retries on 5xx, rate limits and the job-log redirect. Offline tests run on recorded responses, plus a CLI that prints the evidence bundle for a repo and run id. No model call. | For 6 lab v1.1 cases, one per category, every tool called through live and replay with the same arguments gives identical output, or a difference listed and explained as expected. CI is green with no network. |
| C2 | **Model, hosting and mode decision** (above), then **C2a: the webhook service.** It verifies GitHub's signature, takes failed `workflow_run` events for configured repositories and triages each in the background with the live source and hybrid v1 in log-only mode. It writes one local record per run and prints, in a dry run, the comment it would post. It is tested offline, then in one local dry run. | The decisions are committed before any C2 code. The offline tests pass in CI. One correctly signed payload for a real failed lab run gives a record and a printed comment, with nothing posted. |
| C3 | **MCP server** (redefined on 2026-12-21, see C3 decisions). `ci_triage.mcpserver` over stdio, on the official Python MCP SDK: agent v2's log-only tools with their limits, plus `diagnose_run` (hybrid v1, log-only, nothing posted), from `--source live` or `--source replay --case inj-0NN`. | Offline tests pass in CI: the tool list and schemas, blocked paths refused through MCP, the replay's scope (no tool reaches another case or any label), and `diagnose_run` with a scripted model. One manual `diagnose_run` on a live lab run through Claude Code. |
| C4 | **Packaging, tracing and regression tests** (redefined on 2026-12-22, see C4 decisions). A lockfile CI installs from, a Docker image and compose file, OpenTelemetry tracing (one trace per triage), and offline regression tests against banked phase A/B outputs. | CI installs from the lock and passes the regression tests (rules v1 on all 90 cases in both modes; hybrid v1 on six holdout cases on recorded Gemini answers). The image builds, compose answers `/health`, and one triage gives one trace. |
| C5 | **Claude Code comparison** (redefined on 2026-12-22, see decisions 17 and 18; the old row, "Watching", is superseded by the C2 demos). Claude Code in headless mode, one fresh isolated session per holdout case, with only the C3 MCP server (replay, `--no-diagnose`) and agent v2's task text, bundle, answer schema and turn limit, under the protocol in `docs/c5-protocol.md`. | The protocol is committed before any run. All 30 cases run, are checked (MCP tool calls only, nothing from this machine) and are frozen with a manifest and committed before any is graded. They are then graded with grader v2.1 and analysed as the protocol says. |
| C6 | **Phase C report and portfolio** (redefined on 2026-12-22, see decision 19). What ran live, the cost, the failures, C5's comparison in its own section, and a portfolio presentation of the project. | The report's live and C5 results are in their own sections and tables. Each live case's label was written before its diagnosis was read, and no live or C5 figure is pooled with phase A or phase B. |

## Demo failures

(Applied to the two C2 demos; they stay the rules for any later live case.)

- Commit messages and branch names are neutral. They describe the change as an ordinary developer would
  ("Update requirements.txt", "Adjust test timeout"), never the category, the word "inject", a case id or the
  failure mode.
- The intended category of each demo failure is written down before it runs, outside anything the live
  source can serve.
- The live source keeps redacting commit messages and run titles for the lab, as the replay did. Neutral
  messages are a second line of defence. Branch names are visible to the predictor (`head_branch`), so they
  must be neutral too.

## What phase C will not claim

- No new accuracy claim from live cases, unless the cases are labelled and reported separately from phase A
  and phase B. Live cases are not pooled with the holdout or the v1.0 cases, and they do not revise any
  phase B figure.
- Live cases are few, not sampled from real-world failures, and partly built by me. At most they show that the
  design runs end to end on real data and how it behaves there. They do not estimate accuracy on real
  repositories.
- C5 compares Claude Code with agent v2 on the phase B holdout, one run per case. It says how a different
  model, in a different harness, does with the same tools and evidence on those 30 cases. It is not a phase B
  result and does not revise one.
- Parity between live and replay (C1) shows that the tools read the same data in both. It is not evidence about
  predictor accuracy.
