# Agent: agent_v1-gemini (full mode)

30 of 30 cases recorded: 30 ok (4 after a repair call), 0 invalid_output (scored as wrong), 0 api_error (not scored).

## Agent

| | |
|---|---|
| model turns per case, mean / max | 1.93 / 6 |
| turns used, distribution | 1: 11, 2: 16, 3: 1, 6: 2 |
| tool calls (all cases), per case mean | 28, 0.93 |
| tool calls by tool | get_file 16, get_commit 6, get_job_log 6 |
| tool results not available (bad name, arguments or scope) | 3 |
| repeated tool calls (same name and arguments, not run again) | 0 |
| answer forced by the turn limit | 0 |
| context_forced (answer early or results dropped) | 0 |
| tool results dropped, never shown | 0 |
| prompt size estimate, max | 9794 tokens |

## Model calls

| | |
|---|---|
| requested model | gemini-3.5-flash-lite |
| model_version served | gemini-3.5-flash-lite |
| calls by purpose | turn 58, repair 4 |
| attempts (retries) | 62 (0) |
| tokens in / out | 240864 / 11252 |
| thinking tokens | 0 |
| latency per call, mean / max | 2.12 s / 14.35 s |

## Environment

- google-genai 2.34.0, langchain-core 1.7.6, langgraph 1.2.17, ollama 0.6.3, pydantic 2.14.1, python 3.11.9

## Scores (ok and invalid_output cases)

30 cases. Graded with grader v2.1: normalised grounding, quote rules, remove-type fixes left to a judge.

| metric | value |
|---|---|
| category accuracy | 18/30 (60.0%) |
| macro-F1 | 0.561 |
| failing step correct | 100.0% |
| localisation (suspect file) | 90.0% |
| grounding (cases, all quotes grounded) | 96.7% |
| grounding (quotes) | 98.8% of 81 |
| quote rules followed (quotes) | 81/81 (100.0%) |
| quote rules followed (cases, every quote) | 30/30 (100.0%) |
| quote rule breaks (quotes) | wrong source label 0, section header 0, RUN AND JOBS beyond a job or step name 0, line-number prefix 0, ellipsis 0 |
| fix match exact / partial / none, restore-type (21 cases) | 61.9% / 0.0% / 38.1% |
| fix match, remove-type | 9 need a judge (5 suggest no fix) |
| action consistent with category | 60.0% |
| mean tool calls | 6.93 |
| Brier score (lower is better) | 0.3915 |
| failing job correct | 100.0% |
| wall time per case, mean / max | 12.458 s / 36.394 s |

## Per category

| category | cases | predicted | precision | recall | F1 | step | localisation | grounded | fix exact | action |
|---|---|---|---|---|---|---|---|---|---|---|
| real_regression | 5 | 16 | 0.31 | 1.00 | 0.48 | 100.0% | 80.0% | 100.0% | 40.0% | 100.0% |
| flaky | 5 | 0 | 0.00 | 0.00 | 0.00 | 100.0% | 100.0% | 80.0% | 75.0% | 0.0% |
| dependency | 5 | 4 | 1.00 | 0.80 | 0.89 | 100.0% | 100.0% | 100.0% | 100.0% | 80.0% |
| environment | 5 | 4 | 0.75 | 0.60 | 0.67 | 100.0% | 80.0% | 100.0% | 100.0% | 60.0% |
| timeout | 5 | 1 | 1.00 | 0.20 | 0.33 | 100.0% | 80.0% | 100.0% | 0.0% | 20.0% |
| build | 5 | 5 | 1.00 | 1.00 | 1.00 | 100.0% | 100.0% | 100.0% | 66.7% | 100.0% |

## Confusion matrix

Rows: true category. Columns: predicted.

| true \ predicted | real_regression | flaky | dependency | environment | timeout | build |
|---|---|---|---|---|---|---|
| real_regression | 5 | 0 | 0 | 0 | 0 | 0 |
| flaky | 5 | 0 | 0 | 0 | 0 | 0 |
| dependency | 1 | 0 | 4 | 0 | 0 | 0 |
| environment | 2 | 0 | 0 | 3 | 0 | 0 |
| timeout | 3 | 0 | 0 | 1 | 1 | 0 |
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
