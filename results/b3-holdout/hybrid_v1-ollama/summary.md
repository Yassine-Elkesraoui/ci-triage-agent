# Hybrid: hybrid_v1-ollama (full mode)

30 cases: 30 decided by rules v1 (rules 1-6), 0 by agent v2 (rule 7, the fallback); 30 scored.

| decided by | cases | category correct |
|---|---|---|
| rules | 30 | 30/30 |
| agent_v2 | 0 | 0/0 |

Rules fired: 2 5, 3 5, 4 4, 6a 1, 6b 5, 6d 5, 6e 5.

## Scores

30 cases. Graded with grader v2.1: normalised grounding, quote rules, remove-type fixes left to a judge.

| metric | value |
|---|---|
| category accuracy | 30/30 (100.0%) |
| macro-F1 | 1.000 |
| failing step correct | 100.0% |
| localisation (suspect file) | 100.0% |
| grounding (cases, all quotes grounded) | 100.0% |
| grounding (quotes) | 100.0% of 83 |
| quote rules followed (quotes) | 83/83 (100.0%) |
| quote rules followed (cases, every quote) | 30/30 (100.0%) |
| quote rule breaks (quotes) | wrong source label 0, section header 0, RUN AND JOBS beyond a job or step name 0, line-number prefix 0, ellipsis 0 |
| fix match exact / partial / none, restore-type (21 cases) | 100.0% / 0.0% / 0.0% |
| fix match, remove-type | 9 need a judge (0 suggest no fix) |
| action consistent with category | 100.0% |
| mean tool calls | 6.00 |
| Brier score (lower is better) | 0.0967 |
| failing job correct | 100.0% |
| wall time per case, mean / max | 0.200 s / 0.441 s |

## Per category

| category | cases | predicted | precision | recall | F1 | step | localisation | grounded | fix exact | action |
|---|---|---|---|---|---|---|---|---|---|---|
| real_regression | 5 | 5 | 1.00 | 1.00 | 1.00 | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| flaky | 5 | 5 | 1.00 | 1.00 | 1.00 | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| dependency | 5 | 5 | 1.00 | 1.00 | 1.00 | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| environment | 5 | 5 | 1.00 | 1.00 | 1.00 | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| timeout | 5 | 5 | 1.00 | 1.00 | 1.00 | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| build | 5 | 5 | 1.00 | 1.00 | 1.00 | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |

## Confusion matrix

Rows: true category. Columns: predicted.

| true \ predicted | real_regression | flaky | dependency | environment | timeout | build |
|---|---|---|---|---|---|---|
| real_regression | 5 | 0 | 0 | 0 | 0 | 0 |
| flaky | 0 | 5 | 0 | 0 | 0 | 0 |
| dependency | 0 | 0 | 5 | 0 | 0 | 0 |
| environment | 0 | 0 | 0 | 5 | 0 | 0 |
| timeout | 0 | 0 | 0 | 0 | 5 | 0 |
| build | 0 | 0 | 0 | 0 | 0 | 5 |


## Inputs (no model or tool calls of its own)

- rules v1: `results/b3-holdout/rules/cases.jsonl` (sha256 `dd38decdb37181bd`)
- agent v2: `results/b3-holdout/agent_v2-ollama/cases.jsonl` (sha256 `167e99c3ee3f011b`)
