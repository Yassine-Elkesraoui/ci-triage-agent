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
