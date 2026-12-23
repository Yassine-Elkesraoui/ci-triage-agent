# ci-triage-agent

**It triages failing GitHub Actions runs.** When a run fails, it reads the run, its jobs, the failed job's log and
the repository's files through GitHub's API, read-only. It then posts a comment on the pull request with:
- the failure's category (real regression, flaky, dependency, environment, timeout or build);
- the failing step and the root cause;
- evidence quotes, each checked to appear verbatim in what it read.

Hand-written rules decide the cases they recognise with no model call. Everything else goes to a tool-using LLM
agent. It was built and evaluated offline first, on a lab of 90 labelled CI failures
([ci-triage-lab](https://github.com/Yassine-Elkesraoui/ci-triage-lab)), under pre-registered plans, and then run
live.

```mermaid
flowchart LR
    GH["GitHub Actions<br/>run failed"] -- "workflow_run webhook<br/>(signed)" --> S["webhook service<br/>verifies the signature"]
    S --> L["live source<br/>read-only token, log-only tools"]
    L --> R{"rules v1"}
    R -- "rules 1-6 fire" --> C["comment"]
    R -- "rule 7: fallback" --> A["agent v2<br/>Gemini, up to 8 turns of tools"]
    A --> C
    C -- "write token" --> PR["comment on the PR"]
    MC["MCP client<br/>(e.g. Claude Code)"] -- stdio --> M["MCP server<br/>same tools, diagnose_run"]
    M --> L
```

## Results

Category accuracy, one run per candidate, in log-only mode (no diff) unless a row says full mode. Each phase is a different set of cases or a
different question, so the rows are not pooled or compared across phases.

| phase | cases | what was compared | result |
|---|---|---|---|
| **A** (development) | lab v1.0, 60 cases | rules v1 against LLM predictors | rules v1 39/60; best LLM, agent v1 on qwen (Ollama), 51/60 (exact McNemar p = 0.004). With the diff (full mode), rules v1 got 58/60. |
| **B** (holdout, pre-registered), log-only | lab v1.1, 30 unseen cases | 5 candidates, 2 models, 2 modes | hybrid v1 (rules, then agent v2) 25/30 on both models; agent v2 23/30; rules v1 19/30. None of the 4 pre-registered tests was significant at α = 0.0125. Full mode: rules v1 and hybrid v1 30/30; 16 cases were decided by the changed file paths. |
| **C5** (pre-registered), log-only | the same 30 holdout cases | Claude Code (Opus 5.5) with agent v2's tools, evidence and prompt, against agent v2 on Gemini | 25/30 against 23/30, p = 0.774, not significant. Descriptive: suspect file 28/30 against 22/30. |
| **C, live** | 2 demo pull requests | the webhook service, end to end | Both triaged from GitHub's event and commented on their PR. Demo 1 needed a job re-run after a 401 on its first attempt. No accuracy is claimed from two demos. |

The demo 2 comment, posted by the service on a pull request in the lab
([PR #2](https://github.com/Yassine-Elkesraoui/ci-triage-lab/pull/2)):

![The CI triage comment posted on demo 2's pull request](docs/img/demo-2-comment.png)

## Run it

```bash
git clone --recurse-submodules https://github.com/Yassine-Elkesraoui/ci-triage-agent && cd ci-triage-agent
python -m venv .venv && . .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install --require-hashes --no-deps -r requirements.lock && pip install --no-deps -e .
pytest                                              # offline: no network, no keys
```

- **Replay (offline, no key).** Run rules v1 on the 30 holdout cases from the lab's recorded data:
  `python -m ci_triage.evaluation.run --predictor rules --cases holdout --mode log-only`.
- **MCP server.** On one replayed holdout case:
  `python -m ci_triage.mcpserver --source replay --case inj-061 --no-diagnose`.
  To register it live in Claude Code (needs `GITHUB_TOKEN`; `GEMINI_API_KEY` for `diagnose_run`):
  `claude mcp add --scope local ci-triage -- <venv python> -m ci_triage.mcpserver --source live`.
- **Webhook service, in Docker.** It prints the comment and posts nothing unless `DRY_RUN=0`:
  `cp .env.example .env` (fill it in), then `docker compose up -d service`. The health check is at
  `http://127.0.0.1:8080/health`.

## Limits

- **The benchmark:** one app and one workflow, with injected failures that one person built and labelled. The
  30-case holdout gives low power, and no main comparison was significant.
- **Live use:** two demos I built, served from a laptop behind a quick tunnel, posting with a personal token.
  They show it runs end to end, not how accurate it is.
- **Live mode is log-only:** live, the run listing reaches only the newest ~19 runs, so full mode could silently
  miss its baseline.
- **C5 compares whole setups:** the model, the harness and the reasoning budget differ together, with one run per
  case, on a holdout already used.

## Reports

- **Phase A:** [`reports/d7-summary.md`](reports/d7-summary.md), the 60 development cases.
- **Phase B:** [`reports/b5-summary.md`](reports/b5-summary.md), the pre-registered holdout. Its plan is
  [`docs/preregistration/phase-b.md`](docs/preregistration/phase-b.md).
- **Phase C:** [`reports/c-summary.md`](reports/c-summary.md), live triage and the Claude Code comparison.
  Details:
  - C1 parity: [`reports/c1-parity.md`](reports/c1-parity.md);
  - the live demos: [`docs/c2-live-demo.md`](docs/c2-live-demo.md);
  - the service: [`docs/c2a-service.md`](docs/c2a-service.md);
  - MCP: [`docs/c3-mcp.md`](docs/c3-mcp.md);
  - Docker and tracing: [`docs/c4-ops.md`](docs/c4-ops.md);
  - C5: [`docs/c5-protocol.md`](docs/c5-protocol.md) and [`docs/c5-results.md`](docs/c5-results.md).
- **Code, tools, modes and predictor design:** [`docs/development.md`](docs/development.md).
