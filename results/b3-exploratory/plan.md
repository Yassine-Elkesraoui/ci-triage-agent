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

## Addendum: added after seeing E1-E5 (post-hoc)

Written after E1-E5 were computed and seen, and committed before E6-E7 are computed. Same rules as above:
exploratory, no p-values, frozen files only, no new runs, no model, API, tool or replay call, nothing under
`lab/` opened, no frozen file written. These questions were chosen because of E1-E5, so they cannot confirm
anything E1-E5 suggested.

**E6. Rules + one-call (log-only, both backends).** The hybrid v1 switch (`predictors.hybrid.rules_decide`: the
rules' answer when rules 1-6 fire, read from the rules' `root_cause`) with the frozen `one_call_v2-<backend>`
log-only answer in place of agent v2 on the rule-7 cases. Reported per backend next to one-call v2 alone and
hybrid v1: category accuracy (invalid_output wrong), AI calls, tokens in / out, and minutes (rules'
`wall_time_s` on all 30 cases plus one-call's on the cases it answers, as E3 adds them for hybrid v1). Also the
cases where it differs from hybrid v1. Full mode is not computed: rule 7 never fired there (E3), so it would
equal rules v1.

**E7. Flaky cases inj-066 to inj-070.** The frozen records keep no tool outputs (`ToolCall.output` is left out
of dumps), so "could see" is limited to what the frozen files hold:
- *Same-commit rerun.* Which of the 5 cases have an earlier run of the triaged commit, and whether it passed,
  as the sealed B4 report (`results/b3-analysis/b3-analysis.md`) states them. Whether a given candidate could
  reach it is taken from code: the one-call bundle never shows the run list (only the triaged run's line,
  with its attempt number); agents can reach it through `list_runs` or `get_run`; rules call `list_runs` in
  both modes, but rule 1 also needs an empty eval-commit diff, and `get_commit` is off in log-only.
- *Log signs.* In the bundle text stored in each record's `user_message` (the triaged run's line and the
  failure block; agent `get_job_log` outputs are not stored): the run's attempt number, and lines matching a
  fixed marker list written here: `random`, `seed`, `shuffle`, `uuid`, `datetime`, `now(`, `today`, `hour`,
  `time.time`, `sleep`, `thread`, `asyncio`, `gather`, `concurrent`, `listdir`, `glob`, `order`, `sorted`,
  `tmp`, `tempfile`, `race`, `intermittent`, `flaky`, `nondetermin` (case-insensitive).
- *Tools called.* For each agent (v1, v2; both backends): whether it called `list_runs` or `get_run`, with the
  arguments, and `get_job_log` / `extract_failure_block`. Whether a `list_runs` result actually listed the
  rerun is not in the frozen files; B4's aggregate "rerun shown" figure is quoted instead of being re-derived.
- *Conclusion.* Each candidate's predicted category and its `root_cause` (clipped), and whether the root cause
  mentions a rerun, an earlier run or flakiness.
Log-only is the primary view (all 9 candidates missed inj-066 to inj-069 there); the same table is given for
full mode, where the diff is also visible.
