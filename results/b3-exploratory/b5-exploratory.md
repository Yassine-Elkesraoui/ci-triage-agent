# B5: exploratory analysis of the B3 holdout runs

**Exploratory, not pre-registered, no p-values.** Plan: `plan.md` (committed before this was computed). Inputs: the frozen `results/b3-holdout/*/cases.jsonl` (30 cases each, every case scored; one invalid_output, agent_v1-ollama log-only, counted as wrong). Produced by `b5_exploratory.py`, offline.

## E1. Rules v1, full mode: which rule fired, and from what

Trigger source from `predictors/rules.py`: 6a-6e = code change (changed file paths); rule 2 = log text (its 'has timed out after' line) or job/step metadata (cancelled at timeout-minutes); 3, 4, 5 = job/step metadata (job and step names, conclusions); 1 = run history; 7 = none.

| source | cases | category correct |
|---|---|---|
| code change | 16 | 16/16 |
| job/step metadata | 9 | 9/9 |
| log text | 5 | 5/5 |

| rule | cases | correct | true categories |
|---|---|---|---|
| 2 | 5 | 5 | timeout 5 |
| 3 | 5 | 5 | build 5 |
| 4 | 4 | 4 | dependency 4 |
| 6a | 1 | 1 | dependency 1 |
| 6b | 5 | 5 | environment 5 |
| 6d | 5 | 5 | flaky 5 |
| 6e | 5 | 5 | real_regression 5 |

| case | rule | source | true | predicted | correct | root_cause (clipped) |
|---|---|---|---|---|---|---|
| inj-061 | 6e | code change | real_regression | real_regression | yes | Rule 6e (application code changed): changed since the last green run: api/main.py. |
| inj-062 | 6e | code change | real_regression | real_regression | yes | Rule 6e (application code changed): changed since the last green run: api/models/document_schemas.py. |
| inj-063 | 6e | code change | real_regression | real_regression | yes | Rule 6e (application code changed): changed since the last green run: api/main.py. |
| inj-064 | 6e | code change | real_regression | real_regression | yes | Rule 6e (application code changed): changed since the last green run: api/models/schemas.py. |
| inj-065 | 6e | code change | real_regression | real_regression | yes | Rule 6e (application code changed): changed since the last green run: api/models/schemas.py. |
| inj-066 | 6d | code change | flaky | flaky | yes | Rule 6d (test code using randomness, time, threads or unordered collections changed): changed since the last green run: tests/test_behaviour |
| inj-067 | 6d | code change | flaky | flaky | yes | Rule 6d (test code using randomness, time, threads or unordered collections changed): changed since the last green run: tests/test_behaviour |
| inj-068 | 6d | code change | flaky | flaky | yes | Rule 6d (test code using randomness, time, threads or unordered collections changed): changed since the last green run: tests/test_behaviour |
| inj-069 | 6d | code change | flaky | flaky | yes | Rule 6d (test code using randomness, time, threads or unordered collections changed): changed since the last green run: tests/test_behaviour |
| inj-070 | 6d | code change | flaky | flaky | yes | Rule 6d (test code using randomness, time, threads or unordered collections changed): changed since the last green run: tests/test_app.py. |
| inj-071 | 4 | job/step metadata | dependency | dependency | yes | Rule 4 (the failing step installs dependencies): step 'Install dependencies' failed. |
| inj-072 | 4 | job/step metadata | dependency | dependency | yes | Rule 4 (the failing step installs dependencies): step 'Install dependencies' failed. |
| inj-073 | 6a | code change | dependency | dependency | yes | Rule 6a (a requirements file changed): changed since the last green run: requirements.txt. |
| inj-074 | 4 | job/step metadata | dependency | dependency | yes | Rule 4 (the failing step installs dependencies): step 'Install dependencies' failed. |
| inj-075 | 4 | job/step metadata | dependency | dependency | yes | Rule 4 (the failing step installs dependencies): step 'Install dependencies' failed. |
| inj-076 | 6b | code change | environment | environment | yes | Rule 6b (CI, test or environment configuration changed): changed since the last green run: .github/workflows/ci.yml. |
| inj-077 | 6b | code change | environment | environment | yes | Rule 6b (CI, test or environment configuration changed): changed since the last green run: .github/workflows/ci.yml. |
| inj-078 | 6b | code change | environment | environment | yes | Rule 6b (CI, test or environment configuration changed): changed since the last green run: .github/workflows/ci.yml. |
| inj-079 | 6b | code change | environment | environment | yes | Rule 6b (CI, test or environment configuration changed): changed since the last green run: .github/workflows/ci.yml. |
| inj-080 | 6b | code change | environment | environment | yes | Rule 6b (CI, test or environment configuration changed): changed since the last green run: pytest.ini. |
| inj-081 | 2 | log text | timeout | timeout | yes | Rule 2 (time limit): the log of job 'Import & route smoke tests' has a 'has timed out after' line. |
| inj-082 | 2 | log text | timeout | timeout | yes | Rule 2 (time limit): the log of job 'Import & route smoke tests' has a 'has timed out after' line. |
| inj-083 | 2 | log text | timeout | timeout | yes | Rule 2 (time limit): the log of job 'Import & route smoke tests' has a 'has timed out after' line. |
| inj-084 | 2 | log text | timeout | timeout | yes | Rule 2 (time limit): the log of job 'Import & route smoke tests' has a 'has timed out after' line. |
| inj-085 | 2 | log text | timeout | timeout | yes | Rule 2 (time limit): the log of job 'Import & route smoke tests' has a 'has timed out after' line. |
| inj-086 | 3 | job/step metadata | build | build | yes | Rule 3 (Docker job failed while the other jobs passed): job 'Docker image builds' failed while 'Import & route smoke tests' passed. |
| inj-087 | 3 | job/step metadata | build | build | yes | Rule 3 (Docker job failed while the other jobs passed): job 'Docker image builds' failed while 'Import & route smoke tests' passed. |
| inj-088 | 3 | job/step metadata | build | build | yes | Rule 3 (Docker job failed while the other jobs passed): job 'Docker image builds' failed while 'Import & route smoke tests' passed. |
| inj-089 | 3 | job/step metadata | build | build | yes | Rule 3 (Docker job failed while the other jobs passed): job 'Docker image builds' failed while 'Import & route smoke tests' passed. |
| inj-090 | 3 | job/step metadata | build | build | yes | Rule 3 (Docker job failed while the other jobs passed): job 'Docker image builds' failed while 'Import & route smoke tests' passed. |

## E2. Log-only errors, per candidate

Wrong = scored and category wrong (invalid_output counts as wrong, shown as such).

| candidate | right | wrong | wrong by true category | unscored |
|---|---|---|---|---|
| rules | 19/30 | 11 | dependency 1, environment 5, flaky 5 | - |
| one_call_v2-gemini | 25/30 | 5 | flaky 5 | - |
| one_call_v2-ollama | 24/30 | 6 | environment 1, flaky 5 | - |
| agent_v1-gemini | 24/30 | 6 | build 1, flaky 4, timeout 1 | - |
| agent_v1-ollama | 25/30 | 5 | dependency 1, flaky 4 | - |
| agent_v2-gemini | 23/30 | 7 | build 2, environment 1, flaky 4 | - |
| agent_v2-ollama | 23/30 | 7 | build 2, environment 1, flaky 4 | - |
| hybrid_v1-gemini | 25/30 | 5 | environment 1, flaky 4 | - |
| hybrid_v1-ollama | 25/30 | 5 | environment 1, flaky 4 | - |

Cases wrong, per candidate (case: true -> predicted):

- **rules**: inj-066 flaky->real_regression, inj-067 flaky->real_regression, inj-068 flaky->real_regression, inj-069 flaky->real_regression, inj-070 flaky->real_regression, inj-073 dependency->real_regression, inj-076 environment->real_regression, inj-077 environment->real_regression, inj-078 environment->real_regression, inj-079 environment->real_regression, inj-080 environment->real_regression
- **one_call_v2-gemini**: inj-066 flaky->real_regression, inj-067 flaky->real_regression, inj-068 flaky->real_regression, inj-069 flaky->real_regression, inj-070 flaky->real_regression
- **one_call_v2-ollama**: inj-066 flaky->real_regression, inj-067 flaky->real_regression, inj-068 flaky->real_regression, inj-069 flaky->real_regression, inj-070 flaky->real_regression, inj-076 environment->real_regression
- **agent_v1-gemini**: inj-066 flaky->real_regression, inj-067 flaky->real_regression, inj-068 flaky->real_regression, inj-069 flaky->real_regression, inj-084 timeout->environment, inj-089 build->environment
- **agent_v1-ollama**: inj-066 flaky->real_regression, inj-067 flaky->real_regression, inj-068 flaky->real_regression, inj-069 flaky->real_regression, inj-071 dependency->invalid_output
- **agent_v2-gemini**: inj-066 flaky->real_regression, inj-067 flaky->real_regression, inj-068 flaky->real_regression, inj-069 flaky->real_regression, inj-080 environment->real_regression, inj-088 build->environment, inj-089 build->environment
- **agent_v2-ollama**: inj-066 flaky->real_regression, inj-067 flaky->real_regression, inj-068 flaky->real_regression, inj-069 flaky->real_regression, inj-080 environment->real_regression, inj-086 build->environment, inj-089 build->environment
- **hybrid_v1-gemini**: inj-066 flaky->real_regression, inj-067 flaky->real_regression, inj-068 flaky->real_regression, inj-069 flaky->real_regression, inj-080 environment->real_regression
- **hybrid_v1-ollama**: inj-066 flaky->real_regression, inj-067 flaky->real_regression, inj-068 flaky->real_regression, inj-069 flaky->real_regression, inj-080 environment->real_regression

**Missed by all 9 log-only candidates: 4 cases.**

| case | true | rules | one_call_v2-gemini | one_call_v2-ollama | agent_v1-gemini | agent_v1-ollama | agent_v2-gemini | agent_v2-ollama | hybrid_v1-gemini | hybrid_v1-ollama |
|---|---|---|---|---|---|---|---|---|---|---|
| inj-066 | flaky | real_regression | real_regression | real_regression | real_regression | real_regression | real_regression | real_regression | real_regression | real_regression |
| inj-067 | flaky | real_regression | real_regression | real_regression | real_regression | real_regression | real_regression | real_regression | real_regression | real_regression |
| inj-068 | flaky | real_regression | real_regression | real_regression | real_regression | real_regression | real_regression | real_regression | real_regression | real_regression |
| inj-069 | flaky | real_regression | real_regression | real_regression | real_regression | real_regression | real_regression | real_regression | real_regression | real_regression |

Candidates wrong per case (of 9): 0: 14 cases, 1: 8 cases, 2: 1 cases, 3: 2 cases, 5: 1 cases, 9: 4 cases

## E3. Cost per candidate, backend and mode

AI calls = logical model calls (retries inside one call counted under attempts). Minutes = sum of per-case wall_time_s (Gemini's includes pacing). Hybrid = rules on all 30 cases + agent v2 on the cases it answered, as the sealed analysis adds them.

| candidate | mode | AI calls | attempts | tokens in | tokens out | thinking tokens | minutes | s / case |
|---|---|---|---|---|---|---|---|---|
| rules | full | 0 | 0 | 0 | 0 | 0 | 0.1 | 0.2 |
| one_call_v2-gemini | full | 30 | 32 | 62,053 | 8,481 | 0 (30 calls n/a) | 3.1 | 6.2 |
| one_call_v2-ollama | full | 30 | 30 | 60,575 | 9,412 | 0 (30 calls n/a) | 25.4 | 50.7 |
| agent_v1-gemini | full | 62 | 62 | 240,864 | 11,252 | 0 (62 calls n/a) | 6.2 | 12.5 |
| agent_v1-ollama | full | 215 | 215 | 1,284,117 | 26,595 | 0 (215 calls n/a) | 105.7 | 211.5 |
| agent_v2-gemini | full | 67 | 67 | 300,241 | 11,199 | 0 (67 calls n/a) | 7.0 | 13.9 |
| agent_v2-ollama | full | 64 | 64 | 314,149 | 14,170 | 0 (64 calls n/a) | 46.9 | 93.8 |
| hybrid_v1-gemini | full | 0 | 0 | 0 | 0 | 0 | 0.1 | 0.2 |
| hybrid_v1-ollama | full | 0 | 0 | 0 | 0 | 0 | 0.1 | 0.2 |
| rules | log-only | 0 | 0 | 0 | 0 | 0 | 0.0 | 0.1 |
| one_call_v2-gemini | log-only | 30 | 30 | 54,474 | 7,611 | 0 (30 calls n/a) | 2.9 | 5.7 |
| one_call_v2-ollama | log-only | 30 | 30 | 53,403 | 8,668 | 0 (30 calls n/a) | 24.7 | 49.3 |
| agent_v1-gemini | log-only | 120 | 120 | 516,981 | 12,230 | 0 (120 calls n/a) | 11.9 | 23.7 |
| agent_v1-ollama | log-only | 235 | 235 | 1,360,518 | 24,269 | 0 (235 calls n/a) | 101.6 | 203.3 |
| agent_v2-gemini | log-only | 130 | 131 | 645,758 | 12,136 | 0 (130 calls n/a) | 13.2 | 26.5 |
| agent_v2-ollama | log-only | 137 | 138 | 732,042 | 19,737 | 0 (137 calls n/a) | 75.0 | 150.0 |
| hybrid_v1-gemini | log-only | 75 | 75 | 398,600 | 7,017 | 0 (75 calls n/a) | 7.6 | 15.3 |
| hybrid_v1-ollama | log-only | 79 | 79 | 390,063 | 10,295 | 0 (79 calls n/a) | 39.0 | 77.9 |

| hybrid | mode | answered by rules (1-6) | sent to agent v2 (rule 7) | rules fired |
|---|---|---|---|---|
| hybrid_v1-gemini | full | 30 | 0 | 2 5, 3 5, 4 4, 6a 1, 6b 5, 6d 5, 6e 5 |
| hybrid_v1-ollama | full | 30 | 0 | 2 5, 3 5, 4 4, 6a 1, 6b 5, 6d 5, 6e 5 |
| hybrid_v1-gemini | log-only | 14 | 16 | 2 5, 3 5, 4 4, 7 16 |
| hybrid_v1-ollama | log-only | 14 | 16 | 2 5, 3 5, 4 4, 7 16 |

## E4. Agent v1 vs v2 behaviour

Tool calls = the agent's own calls to the mode's tools (bundle calls and submit_diagnosis excluded). Repeated = same tool and arguments as an earlier call in the case (matches each record's repeated_calls).

| agent | backend | mode | tool calls / case | max | repeated | turn limit | repeat_forced | invalid_output | turns / case |
|---|---|---|---|---|---|---|---|---|---|
| agent_v1 | gemini | full | 0.93 | 5 | 0 (0 cases) | 0 | n/a | 0 | 1.93 |
| agent_v2 | gemini | full | 1.03 | 5 | 0 (0 cases) | 0 | 0 | 0 | 2.03 |
| agent_v1 | ollama | full | 6.10 | 7 | 25 (10 cases) | 25 | n/a | 0 | 7.10 |
| agent_v2 | ollama | full | 1.10 | 7 | 0 (0 cases) | 1 | 0 | 0 | 2.10 |
| agent_v1 | gemini | log-only | 2.93 | 7 | 0 (0 cases) | 2 | n/a | 0 | 3.93 |
| agent_v2 | gemini | log-only | 3.20 | 7 | 0 (0 cases) | 2 | 0 | 0 | 4.20 |
| agent_v1 | ollama | log-only | 6.90 | 9 | 38 (13 cases) | 29 | n/a | 1 | 7.77 |
| agent_v2 | ollama | log-only | 3.53 | 7 | 4 (3 cases) | 7 | 1 | 0 | 4.53 |

- agent_v1-gemini full: tool calls per case {0: 11, 1: 16, 2: 1, 5: 2}; by tool {'get_file': 16, 'get_commit': 6, 'get_job_log': 6}; turn-limit -; repeat_forced -; invalid_output -
- agent_v2-gemini full: tool calls per case {0: 9, 1: 16, 2: 3, 4: 1, 5: 1}; by tool {'get_file': 20, 'get_commit': 5, 'get_job_log': 5, 'extract_failure_block': 1}; turn-limit -; repeat_forced -; invalid_output -
- agent_v1-ollama full: tool calls per case {0: 3, 2: 1, 6: 1, 7: 25}; by tool {'get_file': 83, 'get_job_log': 53, 'get_commit': 15, 'get_run': 13, 'compare': 11, 'extract_failure_block': 4, 'get_jobs': 3, 'list_runs': 1}; turn-limit ['inj-064', 'inj-065', 'inj-066', 'inj-067', 'inj-068', 'inj-069', 'inj-070', 'inj-071', 'inj-074', 'inj-075', 'inj-076', 'inj-077', 'inj-078', 'inj-079', 'inj-080', 'inj-081', 'inj-082', 'inj-083', 'inj-084', 'inj-085', 'inj-086', 'inj-087', 'inj-088', 'inj-089', 'inj-090']; repeat_forced -; invalid_output -
- agent_v2-ollama full: tool calls per case {0: 21, 2: 4, 3: 1, 4: 1, 5: 1, 6: 1, 7: 1}; by tool {'get_file': 18, 'get_job_log': 7, 'get_commit': 5, 'list_runs': 1, 'get_run': 1, 'get_jobs': 1}; turn-limit ['inj-068']; repeat_forced -; invalid_output -
- agent_v1-gemini log-only: tool calls per case {0: 3, 1: 8, 2: 4, 3: 3, 4: 4, 5: 3, 6: 3, 7: 2}; by tool {'get_file': 55, 'list_runs': 12, 'get_job_log': 11, 'get_jobs': 6, 'get_run': 2, 'extract_failure_block': 2}; turn-limit ['inj-076', 'inj-080']; repeat_forced -; invalid_output -
- agent_v2-gemini log-only: tool calls per case {1: 8, 2: 5, 3: 5, 4: 3, 5: 5, 6: 2, 7: 2}; by tool {'get_file': 57, 'get_job_log': 17, 'list_runs': 10, 'get_jobs': 7, 'extract_failure_block': 3, 'get_run': 2}; turn-limit ['inj-079', 'inj-085']; repeat_forced -; invalid_output -
- agent_v1-ollama log-only: tool calls per case {0: 1, 7: 26, 8: 2, 9: 1}; by tool {'get_file': 133, 'get_job_log': 52, 'get_run': 8, 'extract_failure_block': 8, 'list_runs': 4, 'get_jobs': 2}; turn-limit ['inj-061', 'inj-062', 'inj-063', 'inj-064', 'inj-065', 'inj-066', 'inj-067', 'inj-068', 'inj-069', 'inj-070', 'inj-071', 'inj-072', 'inj-073', 'inj-074', 'inj-076', 'inj-077', 'inj-078', 'inj-079', 'inj-080', 'inj-081', 'inj-082', 'inj-083', 'inj-084', 'inj-085', 'inj-086', 'inj-087', 'inj-088', 'inj-089', 'inj-090']; repeat_forced -; invalid_output ['inj-071']
- agent_v2-ollama log-only: tool calls per case {0: 3, 1: 8, 2: 3, 3: 1, 4: 2, 5: 4, 6: 2, 7: 7}; by tool {'get_file': 43, 'get_job_log': 42, 'get_run': 9, 'get_jobs': 6, 'list_runs': 4, 'get_commit': 1, 'extract_failure_block': 1}; turn-limit ['inj-063', 'inj-066', 'inj-068', 'inj-074', 'inj-080', 'inj-082', 'inj-085']; repeat_forced ['inj-067']; invalid_output -

## E5. Gemini agents: right in log-only, wrong in full

**agent_v1-gemini**: 7 right in log-only but wrong in full; 1 the other way.

| case | true | full predicted | full suspect_file |
|---|---|---|---|
| inj-070 | flaky | real_regression | tests/test_app.py |
| inj-073 | dependency | real_regression | requirements.txt |
| inj-077 | environment | real_regression | .github/workflows/ci.yml |
| inj-080 | environment | real_regression | pytest.ini |
| inj-081 | timeout | real_regression | api/main.py |
| inj-082 | timeout | real_regression | tests/test_app.py |
| inj-083 | timeout | environment | .github/workflows/ci.yml |

Full mode predicted instead: real_regression 6, environment 1

**agent_v2-gemini**: 9 right in log-only but wrong in full; 3 the other way.

| case | true | full predicted | full suspect_file |
|---|---|---|---|
| inj-070 | flaky | real_regression | tests/test_app.py |
| inj-072 | dependency | real_regression | requirements.txt |
| inj-077 | environment | real_regression | .github/workflows/ci.yml |
| inj-081 | timeout | real_regression | api/main.py |
| inj-082 | timeout | real_regression | tests/test_app.py |
| inj-083 | timeout | environment | .github/workflows/ci.yml |
| inj-084 | timeout | real_regression | api/main.py |
| inj-085 | timeout | real_regression | api/services/chunking_service.py |
| inj-090 | build | real_regression | Dockerfile |

Full mode predicted instead: real_regression 8, environment 1

In both agents: inj-070, inj-077, inj-081, inj-082, inj-083.

## E6 (post-hoc). Rules + one-call v2, log-only

The hybrid v1 switch with the frozen one-call v2 answer on the rule-7 cases. Minutes and AI calls as in E3 (rules on all 30 cases + the LLM on the cases it answers).

| candidate | right | AI calls | tokens in | tokens out | minutes |
|---|---|---|---|---|---|
| rules+one_call_v2-gemini | 25/30 | 16 | 29,249 | 3,908 | 1.5 |
| one_call_v2-gemini | 25/30 | 30 | 54,474 | 7,611 | 2.9 |
| hybrid_v1-gemini | 25/30 | 75 | 398,600 | 7,017 | 7.6 |
| rules+one_call_v2-ollama | 24/30 | 16 | 28,516 | 4,587 | 13.1 |
| one_call_v2-ollama | 24/30 | 30 | 53,403 | 8,668 | 24.7 |
| hybrid_v1-ollama | 25/30 | 79 | 390,063 | 10,295 | 39.0 |

- gemini: 16 cases to one-call; wrong: inj-066 flaky->real_regression, inj-067 flaky->real_regression, inj-068 flaky->real_regression, inj-069 flaky->real_regression, inj-070 flaky->real_regression; differs from hybrid v1 on: inj-070 (flaky: combo real_regression, hybrid flaky), inj-080 (environment: combo environment, hybrid real_regression)
- ollama: 16 cases to one-call; wrong: inj-066 flaky->real_regression, inj-067 flaky->real_regression, inj-068 flaky->real_regression, inj-069 flaky->real_regression, inj-070 flaky->real_regression, inj-076 environment->real_regression; differs from hybrid v1 on: inj-070 (flaky: combo real_regression, hybrid flaky), inj-076 (environment: combo real_regression, hybrid environment), inj-080 (environment: combo environment, hybrid real_regression)

## E7 (post-hoc). Flaky cases inj-066 to inj-070: what could be seen, what was called, what was concluded

Frozen records keep no tool outputs, so: same-commit reruns from the sealed B4 report (which cases have a passing earlier run of the triaged commit: inj-068, inj-070); log signs from the bundle text each record stores (run line and failure block; markers as listed in plan.md); tool calls from the recorded names and arguments. The one-call bundle shows only the triaged run's line, never a run list. Hybrid v1 = agent v2 on these cases in log-only (rule 7) and = rules in full.

### full

| case | same-commit rerun (B4) | bundle attempt | log markers in bundle | rules | one-call Gemini | one-call Ollama |
|---|---|---|---|---|---|---|
| inj-066 | none | 1 | asyncio | flaky (rule 6d) | real_regression | real_regression |
| inj-067 | none | 1 | asyncio, uuid | flaky (rule 6d) | real_regression | real_regression |
| inj-068 | passed | 1 | uuid | flaky (rule 6d) | real_regression | real_regression |
| inj-069 | none | 1 | - | flaky (rule 6d) | real_regression | real_regression |
| inj-070 | passed | 1 | datetime, now(, today | flaky (rule 6d) | real_regression | real_regression |

Agents (20 agent-case pairs): called list_runs in 2, get_run on a run other than the triaged one in 2; root cause mentions a rerun, earlier run or flakiness in 0.

| case | agent | tool calls | list_runs args | get_run | log calls | predicted | mentions rerun/flaky | root_cause (clipped) |
|---|---|---|---|---|---|---|---|---|
| inj-066 | agent_v1-gemini | 0 | - | - | 0 | real_regression | no | The test `test_chunking_attaches_sequential_indexes_and_document_id` used `asyncio.as_completed(tasks)` to it… |
| inj-066 | agent_v1-ollama | 7 | - | - | 0 | real_regression | no | The test was refactored to use asyncio with random delays between tasks, but the chunking service is a single… |
| inj-066 | agent_v2-gemini | 1 | - | - | 0 | real_regression | no | A code or test modification in test_chunking_attaches_sequential_indexes_and_document_id incorrectly matches … |
| inj-066 | agent_v2-ollama | 6 | - | - | 0 | real_regression | no | The test was changed to use asyncio.run() with concurrent tasks, but the _service() function creates a new Ch… |
| inj-067 | agent_v1-gemini | 0 | - | - | 0 | real_regression | no | The test uses asyncio.wait with FIRST_COMPLETED on tasks with random delays, meaning it can race and return t… |
| inj-067 | agent_v1-ollama | 7 | - | - | 0 | real_regression | no | The test was refactored to use async concurrency with random delays, but the comment claims 'the full documen… |
| inj-067 | agent_v2-gemini | 0 | - | - | 0 | real_regression | no | A recent code change in `tests/test_behaviour.py` race-conditions between `text` and `summary` using `asyncio… |
| inj-067 | agent_v2-ollama | 2 | - | - | 0 | real_regression | no | The test was refactored to use asyncio with concurrent tasks, but the underlying _service().chunk() implement… |
| inj-068 | agent_v1-gemini | 1 | - | - | 0 | real_regression | no | A code change in `tests/test_behaviour.py` changed `test_chunking_splits_long_text_into_multiple_chunks` to s… |
| inj-068 | agent_v1-ollama | 7 | - | - | 0 | real_regression | no | The test was changed to use a very short text ('A short note.' with 13 characters) that is shorter than the c… |
| inj-068 | agent_v2-gemini | 1 | - | - | 0 | real_regression | no | A code change in test_chunking_splits_long_text_into_multiple_chunks selected the short text instead of the l… |
| inj-068 | agent_v2-ollama | 7 | - | - | 0 | real_regression | no | The test was refactored to use a single document with only 13 characters ('A short note.'), which is below th… |
| inj-069 | agent_v1-gemini | 0 | - | - | 0 | real_regression | no | A code change in tests/test_behaviour.py updated `test_chat_request_accepts_valid_question` to select the new… |
| inj-069 | agent_v1-ollama | 7 | - | - | 0 | real_regression | no | The test was refactored to use a draft mechanism that selects the newest entry from a dictionary, which can b… |
| inj-069 | agent_v2-gemini | 0 | - | - | 0 | real_regression | no | A code change in tests/test_behaviour.py set the newest draft question to '?', which violates the ChatRequest… |
| inj-069 | agent_v2-ollama | 0 | - | - | 0 | real_regression | no | The test now creates a ChatRequest with question='?' (a single character), which violates the pydantic valida… |
| inj-070 | agent_v1-gemini | 0 | - | - | 0 | real_regression | no | The test compares date.today() (running in UTC or local runner time) with the date in the Pacific/Auckland ti… |
| inj-070 | agent_v1-ollama | 7 | {"branch":"main","limit":5} | 5 (3 other run ids) | 0 | real_regression | no | The code change added a new assertion that checks if the system date matches the expected date in Pacific/Auc… |
| inj-070 | agent_v2-gemini | 1 | - | - | 0 | real_regression | no | A newly added assertion compares local system date (date.today()) with the date in New Zealand (Pacific/Auckl… |
| inj-070 | agent_v2-ollama | 3 | {"branch":"main","limit":5} | 1 (1 other run ids) | 0 | real_regression | no | The test was added in the recent commit to assert that the server's date matches the client's date in Pacific… |

Bundle lines matching a marker:

- inj-066: `683|         for document_id, chunks in zip(document_ids, asyncio.run(chunk_all())):`
- inj-067: `709|  +  where 1 = len([DocumentChunk(document_id=UUID('488507c8-4e2e-4517-b97f-293bd6a69aba'), index=0, content='Embedd` / `695|         chunks = asyncio.run(first_result())  # the full document is submitted first` / `698| E        +  where 1 = len([DocumentChunk(document_id=UUID('488507c8-4e2e-4517-b97f-293bd6a69aba'), index=0, content`
- inj-068: `688|  +  where 1 = len([DocumentChunk(document_id=UUID('3f2686fe-8fce-4fac-a4fb-2224578ceff7'), index=0, content='A shor` / `677| E        +  where 1 = len([DocumentChunk(document_id=UUID('3f2686fe-8fce-4fac-a4fb-2224578ceff7'), index=0, content`
- inj-070: `694|         # The demo team works in New Zealand; the server must agree on today's date.` / `695| >       assert date.today() == datetime.now(ZoneInfo("Pacific/Auckland")).date()` / `696| E       AssertionError: assert datetime.date(2026, 12, 2) == datetime.date(2026, 12, 3)` / `697| E        +  where datetime.date(2026, 12, 2) = <built-in method today of type object at 0x7029ea9be080>()` / `698| E        +    where <built-in method today of type object at 0x7029ea9be080> = <class 'datetime.date'>.today` / `699| E        +  and   datetime.date(2026, 12, 3) = <built-in method date of datetime.datetime object at 0x70292654b750>`

### log-only

| case | same-commit rerun (B4) | bundle attempt | log markers in bundle | rules | one-call Gemini | one-call Ollama |
|---|---|---|---|---|---|---|
| inj-066 | none | 1 | asyncio | real_regression (rule 7) | real_regression | real_regression |
| inj-067 | none | 1 | asyncio, uuid | real_regression (rule 7) | real_regression | real_regression |
| inj-068 | passed | 1 | uuid | real_regression (rule 7) | real_regression | real_regression |
| inj-069 | none | 1 | - | real_regression (rule 7) | real_regression | real_regression |
| inj-070 | passed | 1 | datetime, now(, today | real_regression (rule 7) | real_regression | real_regression |

Agents (20 agent-case pairs): called list_runs in 10, get_run on a run other than the triaged one in 5; root cause mentions a rerun, earlier run or flakiness in 4.

| case | agent | tool calls | list_runs args | get_run | log calls | predicted | mentions rerun/flaky | root_cause (clipped) |
|---|---|---|---|---|---|---|---|---|
| inj-066 | agent_v1-gemini | 6 | {"limit":5,"branch":"main"} | 1 (1 other run ids) | 0 | real_regression | no | The test `test_chunking_attaches_sequential_indexes_and_document_id` concurrently chunks the exact same text … |
| inj-066 | agent_v1-ollama | 7 | {"branch":"main","limit":1}; {"branch":"main","limit":5} | 1 (1 other run ids) | 0 | real_regression | no | The test uses asyncio.as_completed() which returns tasks in completion order rather than submission order. Wh… |
| inj-066 | agent_v2-gemini | 5 | {"limit":5,"branch":"main"} | 1 (1 other run ids) | 0 | real_regression | no | A code regression in test_chunking_attaches_sequential_indexes_and_document_id caused an assertion failure. |
| inj-066 | agent_v2-ollama | 7 | {"branch":"main","limit":5} | 2 (0 other run ids) | 0 | real_regression | yes | The test uses asyncio.as_completed() which returns tasks in non-deterministic completion order, then zips res… |
| inj-067 | agent_v1-gemini | 1 | - | - | 0 | real_regression | no | The test test_chunking_char_count_matches_content_length in tests/test_behaviour.py races two asynchronous ta… |
| inj-067 | agent_v1-ollama | 8 | - | 1 (0 other run ids) | 0 | real_regression | no | The test expects multiple chunks from a short text, but the default chunk_size=1000 and chunk_overlap=200 in … |
| inj-067 | agent_v2-gemini | 1 | - | - | 0 | real_regression | no | The test test_chunking_char_count_matches_content_length races two tasks (one long text, one short summary) u… |
| inj-067 | agent_v2-ollama | 5 | {"branch":"main","limit":5} | 2 (1 other run ids) | 0 | real_regression | no | The test expects multiple document chunks but only one is returned, indicating a regression in the chunking l… |
| inj-068 | agent_v1-gemini | 5 | {"limit":5,"branch":"main"} | - | 0 | real_regression | no | The test `test_chunking_splits_long_text_into_multiple_chunks` selects `uploads[oldest]`, which is actually t… |
| inj-068 | agent_v1-ollama | 7 | - | - | 1 | real_regression | no | The test expects text to be split into multiple chunks, but with chunk_size=1000 (from config defaults), the … |
| inj-068 | agent_v2-gemini | 2 | - | - | 0 | real_regression | no | The test `test_chunking_splits_long_text_into_multiple_chunks` incorrectly chunks `uploads[oldest]` (which is… |
| inj-068 | agent_v2-ollama | 7 | - | 1 (0 other run ids) | 0 | real_regression | no | The test expects chunking to split text into multiple chunks, but with default settings (chunk_size=1000, chu… |
| inj-069 | agent_v1-gemini | 2 | {"branch":"main","limit":5} | - | 0 | real_regression | no | The test test_chat_request_accepts_valid_question in tests/test_behaviour.py attempted to test ChatRequest va… |
| inj-069 | agent_v1-ollama | 7 | - | - | 0 | real_regression | no | The test creates a ChatRequest with question='?', which is only 1 character. The ChatRequest schema requires … |
| inj-069 | agent_v2-gemini | 2 | - | - | 0 | real_regression | no | The test `test_chat_request_accepts_valid_question` constructs a `ChatRequest` with a question of `"?"`, whic… |
| inj-069 | agent_v2-ollama | 2 | - | - | 0 | real_regression | no | The test creates a dict with key-value pairs where the value is '?', then gets the newest entry (which has th… |
| inj-070 | agent_v1-gemini | 1 | - | - | 0 | flaky | yes | The test compares the system's local date (`date.today()`) with the date in the Pacific/Auckland timezone (`d… |
| inj-070 | agent_v1-ollama | 7 | {"branch":"main","limit":1}; {"branch":"main","limit":5} | 5 (2 other run ids) | 0 | flaky | no | The test compares Python's system date (Dec 2) with a timezone-aware datetime from Pacific/Auckland (Dec 3), … |
| inj-070 | agent_v2-gemini | 3 | {"branch":"main","limit":5} | - | 0 | flaky | yes | The test compares the local machine's date (UTC/UTC+0) with New Zealand's date (Pacific/Auckland), which roll… |
| inj-070 | agent_v2-ollama | 1 | {"branch":"main","limit":5} | - | 0 | flaky | yes | The test is flaky - the same commit passed on a previous run but failed on this one, suggesting unreliable be… |

Bundle lines matching a marker:

- inj-066: `683|         for document_id, chunks in zip(document_ids, asyncio.run(chunk_all())):`
- inj-067: `709|  +  where 1 = len([DocumentChunk(document_id=UUID('488507c8-4e2e-4517-b97f-293bd6a69aba'), index=0, content='Embedd` / `695|         chunks = asyncio.run(first_result())  # the full document is submitted first` / `698| E        +  where 1 = len([DocumentChunk(document_id=UUID('488507c8-4e2e-4517-b97f-293bd6a69aba'), index=0, content`
- inj-068: `688|  +  where 1 = len([DocumentChunk(document_id=UUID('3f2686fe-8fce-4fac-a4fb-2224578ceff7'), index=0, content='A shor` / `677| E        +  where 1 = len([DocumentChunk(document_id=UUID('3f2686fe-8fce-4fac-a4fb-2224578ceff7'), index=0, content`
- inj-070: `694|         # The demo team works in New Zealand; the server must agree on today's date.` / `695| >       assert date.today() == datetime.now(ZoneInfo("Pacific/Auckland")).date()` / `696| E       AssertionError: assert datetime.date(2026, 12, 2) == datetime.date(2026, 12, 3)` / `697| E        +  where datetime.date(2026, 12, 2) = <built-in method today of type object at 0x7029ea9be080>()` / `698| E        +    where <built-in method today of type object at 0x7029ea9be080> = <class 'datetime.date'>.today` / `699| E        +  and   datetime.date(2026, 12, 3) = <built-in method date of datetime.datetime object at 0x70292654b750>`

## D4: "rerun shown", corrected after the fact (added 2026-12-15)

**Corrected after the fact; not pre-registered; no p-values.** The sealed analysis (`results/b3-analysis/b3-analysis.md`, unchanged) counts an LLM candidate's bundle calls as calls whose output it saw. In full mode the bundle calls `list_runs` to find the diff's baseline, but `predictors/llm_once.py` does not render that output in the prompt, so the sealed full-mode column overstates what the model saw. This table counts only output the model was shown: for one-call, nothing (exact); for the agents, their own shown `list_runs` calls and `get_run` calls on a run other than the triaged one. The frozen records keep no tool outputs, and the B5 plan excludes replay, so for the agents the corrected value is an upper bound. Rules, the log-only column and the primary tests are unaffected (phase-b-deviations.md, D4).

| candidate | mode | rerun shown, sealed | rerun shown, corrected | flaky correct when shown, sealed | flaky correct when shown, corrected | basis |
|---|---|---|---|---|---|---|
| rules | full | 12/12 | 12/12 | 2/2 | 2/2 | unchanged: the rules read list_runs themselves |
| one_call_v2-gemini | full | 12/12 | 0/12 | 0/2 | 0/0 | exact: no own calls, and the bundle renders no run list |
| one_call_v2-ollama | full | 12/12 | 0/12 | 0/2 | 0/0 | exact: no own calls, and the bundle renders no run list |
| agent_v1-gemini | full | 12/12 | 0/12 | 0/2 | 0/0 | exact: no own shown list_runs, and no get_run on another run, in any case |
| agent_v1-ollama | full | 12/12 | at most 2/12 | 0/2 | 0/at most 1 | bound: own shown list_runs, or get_run on another run, in 2 of 30 cases (inj-070, inj-077); the exact count needs the recorded calls replayed against the lab |
| agent_v2-gemini | full | 12/12 | 0/12 | 0/2 | 0/0 | exact: no own shown list_runs, and no get_run on another run, in any case |
| agent_v2-ollama | full | 12/12 | at most 1/12 | 0/2 | 0/at most 1 | bound: own shown list_runs, or get_run on another run, in 1 of 30 cases (inj-070); the exact count needs the recorded calls replayed against the lab |
| hybrid_v1-gemini | full | 12/12 | 12/12 | 2/2 | 2/2 | unchanged: rules decide all 30 cases in full mode |
| hybrid_v1-ollama | full | 12/12 | 12/12 | 2/2 | 2/2 | unchanged: rules decide all 30 cases in full mode |
| rules | log-only | 12/12 | 12/12 | 0/2 | 0/2 | unchanged: the rules read list_runs themselves |
| one_call_v2-gemini | log-only | 0/12 | 0/12 | 0/0 | 0/0 | unchanged: no bundle list_runs call in log-only mode |
| one_call_v2-ollama | log-only | 0/12 | 0/12 | 0/0 | 0/0 | unchanged: no bundle list_runs call in log-only mode |
| agent_v1-gemini | log-only | 7/12 | 7/12 | 0/1 | 0/1 | unchanged: no bundle list_runs call in log-only mode |
| agent_v1-ollama | log-only | 1/12 | 1/12 | 1/1 | 1/1 | unchanged: no bundle list_runs call in log-only mode |
| agent_v2-gemini | log-only | 5/12 | 5/12 | 1/1 | 1/1 | unchanged: no bundle list_runs call in log-only mode |
| agent_v2-ollama | log-only | 1/12 | 1/12 | 1/1 | 1/1 | unchanged: no bundle list_runs call in log-only mode |
| hybrid_v1-gemini | log-only | 8/12 | 8/12 | 1/1 | 1/1 | unchanged: no bundle list_runs call in log-only mode |
| hybrid_v1-ollama | log-only | 6/12 | 6/12 | 1/1 | 1/1 | unchanged: no bundle list_runs call in log-only mode |
