# LLM baseline: one_call_v2-gemini (full mode)

30 of 30 cases recorded: 30 ok (0 after a repair call), 0 invalid_output (scored as wrong), 0 api_error (not scored).

## Model calls

| | |
|---|---|
| requested model | gemini-3.5-flash-lite |
| model_version served | gemini-3.5-flash-lite |
| calls (repairs) | 30 (0) |
| attempts (retries) | 32 (2) |
| tokens in / out | 62053 / 8481 |
| thinking tokens | 0 |
| latency mean / max | 2.32 s / 5.22 s |
| prompts over the context budget | 0 |

## Scores (ok and invalid_output cases)

30 cases. Graded with grader v2.1: normalised grounding, quote rules, remove-type fixes left to a judge.

| metric | value |
|---|---|
| category accuracy | 22/30 (73.3%) |
| macro-F1 | 0.699 |
| failing step correct | 100.0% |
| localisation (suspect file) | 90.0% |
| grounding (cases, all quotes grounded) | 93.3% |
| grounding (quotes) | 97.3% of 75 |
| quote rules followed (quotes) | 74/75 (98.7%) |
| quote rules followed (cases, every quote) | 29/30 (96.7%) |
| quote rule breaks (quotes) | wrong source label 1, section header 0, RUN AND JOBS beyond a job or step name 0, line-number prefix 0, ellipsis 0 |
| fix match exact / partial / none, restore-type (21 cases) | 66.7% / 9.5% / 23.8% |
| fix match, remove-type | 9 need a judge (3 suggest no fix) |
| action consistent with category | 73.3% |
| mean tool calls | 6.00 |
| Brier score (lower is better) | 0.2576 |
| failing job correct | 100.0% |
| wall time per case, mean / max | 6.180 s / 12.362 s |

## Per category

| category | cases | predicted | precision | recall | F1 | step | localisation | grounded | fix exact | action |
|---|---|---|---|---|---|---|---|---|---|---|
| real_regression | 5 | 13 | 0.38 | 1.00 | 0.56 | 100.0% | 100.0% | 100.0% | 60.0% | 100.0% |
| flaky | 5 | 0 | 0.00 | 0.00 | 0.00 | 100.0% | 100.0% | 100.0% | 50.0% | 0.0% |
| dependency | 5 | 5 | 1.00 | 1.00 | 1.00 | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| environment | 5 | 4 | 1.00 | 0.80 | 0.89 | 100.0% | 80.0% | 100.0% | 100.0% | 80.0% |
| timeout | 5 | 3 | 1.00 | 0.60 | 0.75 | 100.0% | 60.0% | 80.0% | 0.0% | 60.0% |
| build | 5 | 5 | 1.00 | 1.00 | 1.00 | 100.0% | 100.0% | 80.0% | 100.0% | 100.0% |

## Confusion matrix

Rows: true category. Columns: predicted.

| true \ predicted | real_regression | flaky | dependency | environment | timeout | build |
|---|---|---|---|---|---|---|
| real_regression | 5 | 0 | 0 | 0 | 0 | 0 |
| flaky | 5 | 0 | 0 | 0 | 0 | 0 |
| dependency | 0 | 0 | 5 | 0 | 0 | 0 |
| environment | 1 | 0 | 0 | 4 | 0 | 0 |
| timeout | 2 | 0 | 0 | 0 | 3 | 0 |
| build | 0 | 0 | 0 | 0 | 0 | 5 |


## Settings (pre-registered)

Config `one_call_v2.toml` (sha256 `74f39cba5f5eb95e`), prompt `prompts/one_call_v2.md` (sha256 `a9934294e8caff4f`).

```toml
# D6a: the one-call LLM baseline. Pre-registered settings, committed before any evaluation run.
# Every report of this baseline prints this file verbatim. Changing a value makes a new version
# (one_call_v2.toml, ...); never edit this file after its first evaluation.

name = "one_call_v2"
prompt = "prompts/one_call_v2.md"

[generation]                # both backends
temperature = 0.0
max_output_tokens = 1536    # a full Diagnosis (5 quotes, root cause, fix) is well under this
repair_calls = 1            # one follow-up call if the first answer is not a valid Diagnosis

[budget]                    # the prompt must fit the local model's context with room for the answer
context_tokens = 8192
reserve_tokens = 256        # chat template and slack, on top of max_output_tokens
chars_per_token = 3.0       # conservative estimate (logs and code run at ~3.5-4 chars per token)
jobs_chars = 2500           # run, jobs and steps summary
failure_block_chars = 4000  # extract_failure_block for the failing job (the tool's own cap)
workflow_chars = 3500       # the workflow file at the commit under triage
diff_chars = 4000           # compare(last green run, run under triage); full mode only

[gemini]
model = "gemini-3.5-flash-lite"
thinking_level = "minimal"  # closest to the local model's think=false
seed = 42
max_requests_per_minute = 10
daily_call_cap = 450        # attempts per Pacific-time day, retries and repairs included
timeout_s = 120

[ollama]
model = "qwen3.5:4b"
think = false
num_ctx = 8192
seed = 42
host = "http://localhost:11434"
timeout_s = 600

[retry]
max_tries = 5               # attempts per model call, the first one included
statuses = [429, 503, 504]  # a client-side timeout counts as 504
backoff_initial_s = 5.0
backoff_factor = 2.0
backoff_max_s = 60.0
```
