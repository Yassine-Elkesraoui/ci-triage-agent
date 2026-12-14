# Hybrid: hybrid_v1-ollama (log-only mode)

30 cases: 14 decided by rules v1 (rules 1-6), 16 by agent v2 (rule 7, the fallback); 30 scored.

| decided by | cases | category correct |
|---|---|---|
| rules | 14 | 14/14 |
| agent_v2 | 16 | 11/16 |

Rules fired: 2 5, 3 5, 4 4, 7 16.

## Scores

30 cases. Graded with grader v2.1: normalised grounding, quote rules, remove-type fixes left to a judge.

| metric | value |
|---|---|
| category accuracy | 25/30 (83.3%) |
| macro-F1 | 0.815 |
| failing step correct | 100.0% |
| localisation (suspect file) | 26.7% |
| grounding (cases, all quotes grounded) | 96.7% |
| grounding (quotes) | 98.8% of 85 |
| quote rules followed (quotes) | 83/85 (97.6%) |
| quote rules followed (cases, every quote) | 28/30 (93.3%) |
| quote rule breaks (quotes) | wrong source label 2, section header 0, RUN AND JOBS beyond a job or step name 0, line-number prefix 0, ellipsis 0 |
| fix match exact / partial / none, restore-type (21 cases) | 4.8% / 0.0% / 95.2% |
| fix match, remove-type | 9 need a judge (6 suggest no fix) |
| action consistent with category | 83.3% |
| mean tool calls | 6.93 |
| Brier score (lower is better) | 0.1671 |
| failing job correct | 100.0% |
| wall time per case, mean / max | 77.876 s / 260.317 s |

## Per category

| category | cases | predicted | precision | recall | F1 | step | localisation | grounded | fix exact | action |
|---|---|---|---|---|---|---|---|---|---|---|
| real_regression | 5 | 10 | 0.50 | 1.00 | 0.67 | 100.0% | 40.0% | 80.0% | 20.0% | 100.0% |
| flaky | 5 | 1 | 1.00 | 0.20 | 0.33 | 100.0% | 60.0% | 100.0% | 0.0% | 20.0% |
| dependency | 5 | 5 | 1.00 | 1.00 | 1.00 | 100.0% | 20.0% | 100.0% | 0.0% | 100.0% |
| environment | 5 | 4 | 1.00 | 0.80 | 0.89 | 100.0% | 40.0% | 100.0% | 0.0% | 80.0% |
| timeout | 5 | 5 | 1.00 | 1.00 | 1.00 | 100.0% | 0.0% | 100.0% | 0.0% | 100.0% |
| build | 5 | 5 | 1.00 | 1.00 | 1.00 | 100.0% | 0.0% | 100.0% | 0.0% | 100.0% |

## Confusion matrix

Rows: true category. Columns: predicted.

| true \ predicted | real_regression | flaky | dependency | environment | timeout | build |
|---|---|---|---|---|---|---|
| real_regression | 5 | 0 | 0 | 0 | 0 | 0 |
| flaky | 4 | 1 | 0 | 0 | 0 | 0 |
| dependency | 0 | 0 | 5 | 0 | 0 | 0 |
| environment | 1 | 0 | 0 | 4 | 0 | 0 |
| timeout | 0 | 0 | 0 | 0 | 5 | 0 |
| build | 0 | 0 | 0 | 0 | 0 | 5 |


## Inputs (no model or tool calls of its own)

- rules v1: `results/b3-holdout/rules-log-only/cases.jsonl` (sha256 `5664acedb73baa6f`)
- agent v2: `results/b3-holdout/agent_v2-ollama-log-only/cases.jsonl` (sha256 `affb7129cd9b6370`)
