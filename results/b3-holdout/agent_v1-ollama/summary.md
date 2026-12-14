# Agent: agent_v1-ollama (full mode)

30 of 30 cases recorded: 30 ok (2 after a repair call), 0 invalid_output (scored as wrong), 0 api_error (not scored).

## Agent

| | |
|---|---|
| model turns per case, mean / max | 7.10 / 8 |
| turns used, distribution | 1: 3, 3: 1, 7: 1, 8: 25 |
| tool calls (all cases), per case mean | 183, 6.10 |
| tool calls by tool | get_file 83, get_job_log 53, get_commit 15, get_run 13, compare 11, extract_failure_block 4, get_jobs 3, list_runs 1 |
| tool results not available (bad name, arguments or scope) | 23 |
| repeated tool calls (same name and arguments, not run again) | 25 |
| answer forced by the turn limit | 25 |
| context_forced (answer early or results dropped) | 0 |
| tool results dropped, never shown | 0 |
| prompt size estimate, max | 10237 tokens |

## Model calls

| | |
|---|---|
| requested model | qwen3.5:4b |
| model_version served | qwen3.5:4b@d8b0f5e9760c |
| calls by purpose | turn 188, repair 2, answer 25 |
| attempts (retries) | 215 (0) |
| tokens in / out | 1284117 / 26595 |
| thinking tokens | 0 |
| latency per call, mean / max | 29.47 s / 430.84 s |

## Environment

- cpu Intel64 Family 6 Model 186 Stepping 3, GenuineIntel, cpu_count 12, google-genai 2.34.0, gpu NVIDIA GeForce MX570 A, 2048 MiB, langchain-core 1.7.6, langgraph 1.2.17, machine AMD64, memory_bytes 25395916800, model_size_bytes 3673486785, model_vram_bytes 166985728, ollama 0.6.3, ollama_server_version 0.40.21, os Windows 10, pydantic 2.14.1, python 3.11.9

## Scores (ok and invalid_output cases)

30 cases. Graded with grader v2.1: normalised grounding, quote rules, remove-type fixes left to a judge.

| metric | value |
|---|---|
| category accuracy | 24/30 (80.0%) |
| macro-F1 | 0.744 |
| failing step correct | 100.0% |
| localisation (suspect file) | 73.3% |
| grounding (cases, all quotes grounded) | 86.7% |
| grounding (quotes) | 95.9% of 97 |
| quote rules followed (quotes) | 85/97 (87.6%) |
| quote rules followed (cases, every quote) | 22/30 (73.3%) |
| quote rule breaks (quotes) | wrong source label 2, section header 3, RUN AND JOBS beyond a job or step name 1, line-number prefix 6, ellipsis 0 |
| fix match exact / partial / none, restore-type (21 cases) | 42.9% / 4.8% / 52.4% |
| fix match, remove-type | 9 need a judge (3 suggest no fix) |
| action consistent with category | 80.0% |
| mean tool calls | 11.27 |
| Brier score (lower is better) | 0.1788 |
| failing job correct | 100.0% |
| wall time per case, mean / max | 211.494 s / 922.789 s |

## Per category

| category | cases | predicted | precision | recall | F1 | step | localisation | grounded | fix exact | action |
|---|---|---|---|---|---|---|---|---|---|---|
| real_regression | 5 | 10 | 0.50 | 1.00 | 0.67 | 100.0% | 100.0% | 100.0% | 20.0% | 100.0% |
| flaky | 5 | 0 | 0.00 | 0.00 | 0.00 | 100.0% | 100.0% | 100.0% | 25.0% | 0.0% |
| dependency | 5 | 6 | 0.83 | 1.00 | 0.91 | 100.0% | 100.0% | 60.0% | 100.0% | 100.0% |
| environment | 5 | 4 | 1.00 | 0.80 | 0.89 | 100.0% | 40.0% | 100.0% | 0.0% | 80.0% |
| timeout | 5 | 5 | 1.00 | 1.00 | 1.00 | 100.0% | 0.0% | 60.0% | 0.0% | 100.0% |
| build | 5 | 5 | 1.00 | 1.00 | 1.00 | 100.0% | 100.0% | 100.0% | 66.7% | 100.0% |

## Confusion matrix

Rows: true category. Columns: predicted.

| true \ predicted | real_regression | flaky | dependency | environment | timeout | build |
|---|---|---|---|---|---|---|
| real_regression | 5 | 0 | 0 | 0 | 0 | 0 |
| flaky | 5 | 0 | 0 | 0 | 0 | 0 |
| dependency | 0 | 0 | 5 | 0 | 0 | 0 |
| environment | 0 | 0 | 1 | 4 | 0 | 0 |
| timeout | 0 | 0 | 0 | 0 | 5 | 0 |
| build | 0 | 0 | 0 | 0 | 0 | 5 |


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
