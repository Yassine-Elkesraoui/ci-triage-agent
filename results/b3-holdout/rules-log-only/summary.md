# Evaluation: rules (log-only mode)

30 cases. Graded with grader v2.1: normalised grounding, quote rules, remove-type fixes left to a judge.

| metric | value |
|---|---|
| category accuracy | 19/30 (63.3%) |
| macro-F1 | 0.561 |
| failing step correct | 100.0% |
| localisation (suspect file) | 0.0% |
| grounding (cases, all quotes grounded) | 100.0% |
| grounding (quotes) | 100.0% of 83 |
| quote rules followed (quotes) | 83/83 (100.0%) |
| quote rules followed (cases, every quote) | 30/30 (100.0%) |
| quote rule breaks (quotes) | wrong source label 0, section header 0, RUN AND JOBS beyond a job or step name 0, line-number prefix 0, ellipsis 0 |
| fix match exact / partial / none, restore-type (21 cases) | 0.0% / 0.0% / 100.0% |
| fix match, remove-type | 9 need a judge (9 suggest no fix) |
| action consistent with category | 63.3% |
| mean tool calls | 6.00 |
| Brier score (lower is better) | 0.1275 |
| failing job correct | 100.0% |
| wall time per case, mean / max | 0.055 s / 0.084 s |

## Per category

| category | cases | predicted | precision | recall | F1 | step | localisation | grounded | fix exact | action |
|---|---|---|---|---|---|---|---|---|---|---|
| real_regression | 5 | 16 | 0.31 | 1.00 | 0.48 | 100.0% | 0.0% | 100.0% | 0.0% | 100.0% |
| flaky | 5 | 0 | 0.00 | 0.00 | 0.00 | 100.0% | 0.0% | 100.0% | 0.0% | 0.0% |
| dependency | 5 | 4 | 1.00 | 0.80 | 0.89 | 100.0% | 0.0% | 100.0% | 0.0% | 80.0% |
| environment | 5 | 0 | 0.00 | 0.00 | 0.00 | 100.0% | 0.0% | 100.0% | 0.0% | 0.0% |
| timeout | 5 | 5 | 1.00 | 1.00 | 1.00 | 100.0% | 0.0% | 100.0% | 0.0% | 100.0% |
| build | 5 | 5 | 1.00 | 1.00 | 1.00 | 100.0% | 0.0% | 100.0% | 0.0% | 100.0% |

## Confusion matrix

Rows: true category. Columns: predicted.

| true \ predicted | real_regression | flaky | dependency | environment | timeout | build |
|---|---|---|---|---|---|---|
| real_regression | 5 | 0 | 0 | 0 | 0 | 0 |
| flaky | 5 | 0 | 0 | 0 | 0 | 0 |
| dependency | 1 | 0 | 4 | 0 | 0 | 0 |
| environment | 5 | 0 | 0 | 0 | 0 | 0 |
| timeout | 0 | 0 | 0 | 0 | 5 | 0 |
| build | 0 | 0 | 0 | 0 | 0 | 5 |
