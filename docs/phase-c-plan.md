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
3. **Still open: the model and the hosting.** Also open, and decided with them in C2: the evaluation mode
   used live (log-only, as the phase B headline, or full). These are decided and written down before the first
   live model call.

## Steps

Each step has one success check. A step is done when its check passes and the result is committed.

| step | what | success check |
|---|---|---|
| C1 | **Live GitHub source.** A `GitHubSource` over the REST API with the read-only `GITHUB_TOKEN`, with the same interface as `ReplaySource`, so every tool reads live data. The replay's path blocks are applied (the lab's `injections/`, label and dataset files, and the D1 release files are refused). It handles pagination, timeouts, retries on 5xx, rate limits and the job-log redirect. Offline tests run on recorded responses, plus a CLI that prints the evidence bundle for a repo and run id. No model call. | For 6 lab v1.1 cases, one per category, every tool called through live and replay with the same arguments gives identical output, or a difference listed and explained as expected. CI is green with no network. |
| C2 | **Model, hosting and mode decision.** A written decision record: which model (hosted or local), where the live triager runs, which mode, and the call budget. | The decision record is committed before the first live model call, and nothing in it changes a frozen file. |
| C3 | **Live triage runner.** A runner that takes a repo and run id, builds the live toolkit, runs hybrid v1 unchanged and writes one record per run: the diagnosis, `decided_by`, the rule that fired, every tool call and model call, and the environment. | On recorded responses with a scripted model, the runner's record equals what `HybridPredictor` gives on the same inputs. One live run on an existing lab failure writes a complete record. |
| C4 | **Demo failures.** New failures on ci-triage-lab, each written to a plan with its intended category recorded before it runs. Commit messages and branch names are neutral (see below). | Every planned demo run failed on GitHub, and a check finds no category hint in any commit message, branch name or run title. |
| C5 | **Watching.** A failed run on the watched repository is triaged without a manual step, in the C2 hosting. | A new failing run on ci-triage-lab gets a record from the runner with no manual step after the push. |
| C6 | **Phase C report.** What ran live, the cost, the failures, and the live cases, labelled and reported on their own. | The report's live results are in their own section and table, each live case's label was written before its diagnosis was read, and no live figure is pooled with phase A or phase B. |

## Demo failures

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
- Parity between live and replay (C1) shows that the tools read the same data in both. It is not evidence about
  predictor accuracy.
