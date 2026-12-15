# B5: exploratory analysis of the B3 holdout runs: plan

**Exploratory, not pre-registered, no p-values.**

Written and committed before any of E1-E5 is computed. When this was written, no per-case record of
`results/b3-holdout/` had been opened for this analysis; only the record schemas in `src/` were read. The sealed
analysis (B4, `results/b3-analysis/`, `07a8057`) is already done and is not changed. Nothing here is a test: no
p-value, no significance claim, no threshold. Counts on 30 cases describe these runs only.

## Inputs and rules

- Frozen files only: `results/b3-holdout/` as committed in `0cde213` and `ac19311`, checked against
  `MANIFEST.sha256` and `MANIFEST-hybrids.sha256` before and after. Each run's `cases.jsonl`; `cases.pass1.jsonl`
  is not used.
- No new runs, no model or API call, no tool or replay call, no file under `lab/` opened. No frozen file is
  written. Outputs go to `results/b3-exploratory/` only, from one script kept beside them.
- Statuses as in the sealed analysis: ok and invalid_output are scored, invalid_output counts as wrong; the
  model-output errors are the ones named in B4 (`results/b3-analysis/`); any other api_error is listed as
  unscored, never counted as right or wrong.
- Candidates: rules v1; one_call_v2, agent_v1, agent_v2 and hybrid_v1, each on Gemini and Ollama; in both modes.
  Hybrid v1 is taken from the frozen `hybrid_v1-*` runs.

## Questions

**E1. Rules in full mode.** For each case: which rule fired (from the rule id in the rules' `root_cause`), the
predicted and true category, and where the trigger came from. From `predictors/rules.py`, the sources are not
only "file path" or "log text", so each rule is assigned one of:
- *code change*: rules 6a-6e (the changed files' paths; 6a's pyproject check and 6d also read the patch);
- *log text*: rule 2 by its "has timed out after" line;
- *job/step metadata*: rule 2 by a cancelled job's duration against timeout-minutes; rules 3, 4, 5 (job and
  step names and conclusions);
- *run history*: rule 1 (an empty commit and an earlier green run of the same tree);
- *none*: rule 7, the fallback.
Reported as a per-case table and counts by rule and by source, with category correct per source.

**E2. Log-only errors.** For each log-only candidate: the cases it got wrong, with true and predicted category
(or its status when not ok), and its errors counted by true category. Then the cases every candidate got wrong
(all 9 log-only candidates; an unscored case is shown, and a case only counts as missed by all if every
candidate scored it wrong).

**E3. Cost.** For each candidate, backend and mode: AI calls (logical model calls, and attempts with retries),
tokens in / out / thinking where recorded (a missing count is reported as missing, not zero), and minutes
(sum of per-case `wall_time_s`, and mean per case). For each hybrid: the cases rules answered (rules 1-6) and
the cases that went to agent v2 (rule 7). Hybrid cost is rules on every case plus agent v2 on the cases it
answered, as the sealed analysis adds them.

**E4. Agent v1 vs v2 behaviour**, per backend and mode: tool calls per case (mean, max, distribution;
`submit_diagnosis` counted separately if it appears among the tool calls), repeated identical tool calls (same
name and arguments as an earlier call in the case; total and cases with any), cases whose answer was forced by
the turn limit, v2's repeat_forced cases, and cases ending invalid_output (and api_error, if any).

**E5. Gemini agents, full vs log-only.** For agent v1 and agent v2 on Gemini: the cases right in log-only but
wrong in full, with the true category and what full mode predicted instead (or its status). The count in the
other direction (right in full, wrong in log-only) is given as one number beside it, for scale.
