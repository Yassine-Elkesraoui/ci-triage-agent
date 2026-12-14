# Agent: agent_v1-ollama (log-only mode)

30 of 30 cases recorded: 29 ok (1 after a repair call), 1 invalid_output (scored as wrong), 0 api_error (not scored).

## Agent

| | |
|---|---|
| model turns per case, mean / max | 7.77 / 8 |
| turns used, distribution | 1: 1, 8: 29 |
| tool calls (all cases), per case mean | 207, 6.90 |
| tool calls by tool | get_file 133, get_job_log 52, get_run 8, extract_failure_block 8, list_runs 4, get_jobs 2 |
| tool results not available (bad name, arguments or scope) | 21 |
| repeated tool calls (same name and arguments, not run again) | 38 |
| answer forced by the turn limit | 29 |
| context_forced (answer early or results dropped) | 0 |
| tool results dropped, never shown | 0 |
| prompt size estimate, max | 12332 tokens |

## Model calls

| | |
|---|---|
| requested model | qwen3.5:4b |
| model_version served | qwen3.5:4b@d8b0f5e9760c |
| calls by purpose | turn 204, answer 29, repair 2 |
| attempts (retries) | 235 (0) |
| tokens in / out | 1360518 / 24269 |
| thinking tokens | 0 |
| latency per call, mean / max | 25.93 s / 388.84 s |

## Environment

- cpu Intel64 Family 6 Model 186 Stepping 3, GenuineIntel, cpu_count 12, google-genai 2.34.0, gpu NVIDIA GeForce MX570 A, 2048 MiB, langchain-core 1.7.6, langgraph 1.2.17, machine AMD64, memory_bytes 25395916800, model_size_bytes 3673486785, model_vram_bytes 166985728, ollama 0.6.3, ollama_server_version 0.40.21, os Windows 10, pydantic 2.14.1, python 3.11.9

## Scores (ok and invalid_output cases)

30 cases, 1 with no diagnosis (the predictor raised). Graded with grader v2.1: normalised grounding, quote rules, remove-type fixes left to a judge.

| metric | value |
|---|---|
| category accuracy | 25/30 (83.3%) |
| macro-F1 | 0.823 |
| failing step correct | 96.7% |
| localisation (suspect file) | 50.0% |
| grounding (cases, all quotes grounded) | 76.7% |
| grounding (quotes) | 91.1% of 90 |
| quote rules followed (quotes) | 70/90 (77.8%) |
| quote rules followed (cases, every quote) | 17/30 (56.7%) |
| quote rule breaks (quotes) | wrong source label 3, section header 2, RUN AND JOBS beyond a job or step name 1, line-number prefix 14, ellipsis 0 |
| fix match exact / partial / none, restore-type (21 cases) | 19.0% / 0.0% / 81.0% |
| fix match, remove-type | 9 need a judge (6 suggest no fix) |
| action consistent with category | 83.3% |
| mean tool calls | 9.63 |
| Brier score (lower is better) | 0.1215 |
| failing job correct | 96.7% |
| wall time per case, mean / max | 203.297 s / 832.571 s |

## Per category

| category | cases | predicted | precision | recall | F1 | step | localisation | grounded | fix exact | action |
|---|---|---|---|---|---|---|---|---|---|---|
| real_regression | 5 | 9 | 0.56 | 1.00 | 0.71 | 100.0% | 100.0% | 80.0% | 40.0% | 100.0% |
| flaky | 5 | 1 | 1.00 | 0.20 | 0.33 | 100.0% | 80.0% | 80.0% | 0.0% | 20.0% |
| dependency | 5 | 4 | 1.00 | 0.80 | 0.89 | 80.0% | 40.0% | 60.0% | 20.0% | 80.0% |
| environment | 5 | 5 | 1.00 | 1.00 | 1.00 | 100.0% | 20.0% | 80.0% | 0.0% | 100.0% |
| timeout | 5 | 5 | 1.00 | 1.00 | 1.00 | 100.0% | 0.0% | 60.0% | 0.0% | 100.0% |
| build | 5 | 5 | 1.00 | 1.00 | 1.00 | 100.0% | 60.0% | 100.0% | 33.3% | 100.0% |

## Confusion matrix

Rows: true category. Columns: predicted.

| true \ predicted | real_regression | flaky | dependency | environment | timeout | build | (none) |
|---|---|---|---|---|---|---|---|
| real_regression | 5 | 0 | 0 | 0 | 0 | 0 | 0 |
| flaky | 4 | 1 | 0 | 0 | 0 | 0 | 0 |
| dependency | 0 | 0 | 4 | 0 | 0 | 0 | 1 |
| environment | 0 | 0 | 0 | 5 | 0 | 0 | 0 |
| timeout | 0 | 0 | 0 | 0 | 5 | 0 | 0 |
| build | 0 | 0 | 0 | 0 | 0 | 5 | 0 |


## Settings (pre-registered)

Config `agent_v1.toml` (sha256 `6923a11809bccb7e`), prompt `prompts/agent_v1.md` (sha256 `87b633e93edbc9bd`), bundle from `configs/one_call_v2.toml` (sha256 `74f39cba5f5eb95e`).

```toml
# D6b: the tool-using agent. Pre-registered settings, committed before any evaluation run.
# Every report of this agent prints this file verbatim. Changing a value makes a new version
# (agent_v2.toml, ...); never edit this file after its first evaluation.

name = "agent_v1"
prompt = "prompts/agent_v1.md"     # prompts/one_call_v2.md, one sentence dropped, plus a Tools section
bundle = "configs/one_call_v2.toml"  # the first user turn is exactly this config's bundle for the mode

[agent]
max_turns = 8               # model turns per case, the answer turn included; the repair call is extra
# Turns 1 to max_turns - 1 offer the mode's tools and leave the answer unconstrained; a turn that calls
# no tool is the answer. Turn max_turns offers no tools and constrains the answer to the Diagnosis
# schema. So does any earlier turn when the conversation plus one more answer would not fit the context
# budget (recorded as context_forced); tool results that still do not fit are dropped, never shown,
# and so never count as seen for grounding.

[generation]                # both backends
temperature = 0.0
max_output_tokens = 1536
repair_calls = 1            # one follow-up call if the answer is not a valid Diagnosis; still invalid: invalid_output

[context]                   # both backends, so the two see the same conversations
context_tokens = 16384      # system prompt, tool definitions, every turn so far and the answer must fit
reserve_tokens = 256        # chat template and slack, on top of max_output_tokens
chars_per_token = 3.0       # the estimate the check uses (Ollama's own counts skip its cached prompt)

[gemini]
model = "gemini-3.5-flash-lite"
thinking_level = "minimal"
seed = 42
max_requests_per_minute = 10
daily_call_cap = 450        # attempts per Pacific-time day, retries and repairs included, shared with D6a
timeout_s = 120

[ollama]
model = "qwen3.5:4b"
think = false
num_ctx = 16384             # = context_tokens
seed = 42
host = "http://localhost:11434"
timeout_s = 600

[retry]
max_tries = 5               # attempts per model call, the first one included
statuses = [429, 500, 503, 504]  # a client-side timeout counts as 504
backoff_initial_s = 5.0
backoff_factor = 2.0
backoff_max_s = 60.0

# The registered run plan, in order. Log-only runs first for each backend: it is the headline condition.
# The runner refuses a run until every earlier run of the same backend has all 60 cases scored.
[[run]]
backend = "gemini"
mode = "log-only"

[[run]]
backend = "gemini"
mode = "full"

[[run]]
backend = "ollama"
mode = "log-only"

[[run]]
backend = "ollama"
mode = "full"
```
