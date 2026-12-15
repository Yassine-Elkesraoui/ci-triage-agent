# Phase B deviations record

The record of every departure from `docs/preregistration/phase-b.md` (sealed by commit `38a97db`, not edited
since). Under its section 4, a change to the frozen plan or to a sealed phase-B component is called **v3** and
is reported with the results it affects. Each entry gives the date, what was found, why it was handled as it
was, exactly what changed, and what was seen of the holdout at that point.

## D1 (v3). The replay serves the lab's release files as v1.0 saw them

**Date:** 2026-12-10, during B1d (lab pin moved to v1.1, holdout sanity checks), before B3.

**Blind.** At the time of this change, no phase-B predictor (rules v1, one-call v2, agent v1, agent v2,
hybrid v1) and no sanity predictor (constant, random) had run on any holdout case. No LLM was called on it:
the call ledger's last entry is 2026-11-19, before the holdout's first lab commit (2026-11-20). The only
predictor that had seen the holdout was the test-only oracle (`tests/oracle.py`), which answers from ground
truth, in the B1d sanity checks. The change was made from the lab's git trees, not from any predictor output.

### What was found

`tests/test_leak.py::test_every_visible_file_is_clean` failed on lab v1.1. The lab's v1.0 release commit
`2b362bc` ("docs: lab README, MIT license, API snapshots") changed three files outside `injections/`:

- it replaced the application's `README.md` with the dataset README;
- it added `LICENSE`, which names the lab's owner;
- it added `docs/app-README.md`, which is the application's README, moved.

All 60 v1.0 eval commits predate `2b362bc`, and all 30 holdout eval commits descend from it. So at every
holdout commit, `get_file("README.md")` served the dataset README, in both modes, at the default ref. It
holds the benchmark description ("A labelled benchmark of 60 real GitHub Actions failures..."), a
per-category table (how each category was injected, where CI breaks, typical log evidence, what it is easily
confused with), and the v1.0 case ids. The root listing also showed `LICENSE` and `docs/`. No holdout label,
record or log was in these files, and `injections/` stayed hidden. But no v1.0 case was ever served them, and
section 1 says labels are isolated "exactly as in v1.0".

### Classification

Every path outside `injections/` that differs between the tree of the last v1.0 eval commit (`inj-060`,
`5a4a5ce`) and the tree of any holdout eval commit, other than that case's own injected change. The same
four paths differ in all 30 cases:

| path | change | class | why |
|---|---|---|---|
| `README.md` | modified | lab | the dataset README replaced the application's README in `2b362bc` |
| `LICENSE` | added | lab | added by `2b362bc` |
| `docs/app-README.md` | added | lab | added by `2b362bc` (the application's README, moved) |
| `requirements.txt` | modified | app | `inj-060`'s own injected pin, present at its eval commit and reverted by `a128998`. Every holdout tree has the version from before that pin, the one the other v1.0 eval commits have. |

No other path differs. A test (`tests/test_lab_release.py`) recomputes this table for every holdout case.

### Why it was fixed before B3

- The exposure would not affect every predictor alike. Rules v1 and the one-call bundle never read
  `README.md`. Agent v1 and v2 can call `get_file("README.md")` or list the root. In the saved agent v1
  runs on v1.0, no call did. But nothing prevents it, and the README is a category cheat sheet that no v1.0
  case offered. So it could bias P1 and P2 (agent v2 vs agent v1) and, through agent v2, P3 and P4.
- Section 1 promises the holdout the same conditions as v1.0. Restoring them is a narrow change that can be
  tested.
- Fixing it before any phase-B predictor has seen the holdout means the fix cannot be tuned on holdout
  results. Leaving it and only reporting reads afterwards (the alternative) would have left the primary
  tests exposed to an unequal condition.

### What changed

A new redaction rule 6, in `src/ci_triage/replay/redaction.py` and `src/ci_triage/replay/source.py`:

- `LAB_RELEASE = 2b362bc7d69862b534cfd102ed5dc9c9e297dccc`, and
  `LAB_RELEASE_FILES = (LICENSE, README.md, docs/app-README.md)`, the paths outside `injections/` that this
  commit changed.
- At a commit that descends from `LAB_RELEASE`, `get_file` reads and directory listings use
  `released_tree`. That is the commit's tree with each release file taken from `LAB_RELEASE`'s parent
  instead: `README.md` is the application's README (blob `3cc8f5a`, the blob every v1.0 eval commit has),
  and `LICENSE` and `docs/app-README.md` are absent. So `docs/` is absent too, and the root listing is the
  v1.0 one. A missing release file is refused as "not found", the same refusal as any path that never
  existed.
- At a commit that does not descend from `LAB_RELEASE`, nothing changes: the replay reads git as before.
  No commit in any v1.0 case's scope descends from it.
- Guards in `ReplaySource`: a case whose scope (its baseline plus its own commits) straddles `LAB_RELEASE`
  is refused, as is one where a commit in scope after it has different release files. With both guards, no
  diff in scope can touch a release file, so `get_commit` and `compare` agree with `get_file` and needed no
  change. All 90 cases pass both guards.
- `Git.ls_tree_all` (`src/ci_triage/_git.py`): the full recursive tree, used to build `released_tree`.
- Not changed: runs, jobs, logs, diffs, `HIDDEN_PATHS`, the identity rules, every predictor, prompt, config
  and the grader. One thing is left as it was: a commit's `tree_sha` (in `get_commit`) and a run's
  `head_commit.tree_id` are still the real git tree ids. They are opaque hashes, no tool accepts a tree id
  as a ref, and changing them would mean making up ids.

### Proof that the 60 v1.0 cases are served byte-identically

1. **By construction.** Rule 6 applies only at commits that descend from `LAB_RELEASE`. For every v1.0 case,
   no commit in its scope does. Each of those commits also has the release files exactly as
   `LAB_RELEASE`'s parent has them: the application's README, no `LICENSE`, no `docs/`
   (`test_no_v1_0_scope_reaches_the_release`, all 60).
2. **Snapshot.** `tests/test_same_commit_reruns.py` recomputes `tests/data/replay_v1_0.json` (written at
   `38a97db`, before any phase-B replay change): the one-call bundle, a fixed battery of tool calls and every
   tool output rules v1 reads, for all 60 cases in both modes. Every digest is unchanged, against lab v1.1 and
   against lab v1.0.
3. **Old code against new code.** The replay from before this change (`source.py` at `3ff5c94`) and the
   new one were run side by side on everything a case can reach: `list_runs`; `get_run`, `get_jobs` and
   `get_job_log` for every listed run and job; `get_commit` for HEAD, main and every commit in scope;
   `compare` for every pair in scope; and `get_file` for every path of every tree in scope, plus the
   release files, `injections` and a missing path. For the 60 v1.0 cases, 53,186 outputs were compared, every
   one byte-identical (`repr` equal), against lab v1.1 (`eaafe72`) and against lab v1.0 (`2b362bc`). On the
   holdout (lab v1.1, 106,816 outputs), the only outputs that differ are `get_file` of the root listing,
   `README.md`, `LICENSE`, `docs` and `docs/app-README.md`: 150 each (30 cases × 5 refs), 750 in all, which
   is exactly what rule 6 is for.
4. **Full test suite** against lab v1.1 and against a full clone of lab v1.0 (`2b362bc`):
   - lab v1.1 (`eaafe72`): 4912 passed, 0 failed, 59 skipped. That includes
     `test_every_visible_file_is_clean`, the B1d failure, which passes unchanged.
   - lab v1.0: 3599 passed, 0 failed, 125 skipped (83 holdout-only tests skip themselves on v1.0: 77 in `test_holdout.py`, 6 in `test_lab_release.py`).
   - The other skips are the same as before this change: 14 "not a rules run" and 4 "an LLM run's
     summary.md also holds the model-call figures" (both labs); 41 (v1.1) and 24 (v1.0) "no removed line of
     8+ characters is absent from the eval-commit version of the file".

### What the holdout is served now

At every holdout commit in scope, in both modes and at every ref, the replay serves every path exactly as at
the last v1.0 eval commit, byte for byte. The only exceptions are the case's injected file and
`requirements.txt` (the app difference above). `README.md` is the application's README; `LICENSE`, `docs/`
and `docs/app-README.md` are "not found"; the root listing is the v1.0 one (`tests/test_lab_release.py`).
`test_every_visible_file_is_clean` now passes on all 90 cases, unchanged.

### Related harness change (not a v3 change)

The runners no longer pick a case set by default. `evaluation.llm_run`, `evaluation.agent_run` and
`evaluation.run` require `--cases holdout|v1.0|all`. Also, `--resume` refuses a run directory that holds
cases outside the selected set: before this change it would have silently dropped them. With lab v1.1
pinned, an unqualified run would otherwise have covered all 90 cases. The change touches no predictor,
config or prompt.

## D2 (v3). Unresolved errors: how they are scored and tested

**Date:** 2026-12-12, before B3. An analysis clarification, decided before any B3 run. One part of it (rule 2,
resuming infrastructure errors past two passes) changes a sealed rule, so under section 4 it is v3.

**Blind.** No phase-B predictor had run on any holdout case. No B3 output existed (`results/b3-holdout/` was
absent), and no LLM had been called since 2026-11-19 (the call ledger's last day). The analysis script
(`scripts/b3_analysis.py`) had been tested on synthetic runs only.

### What the sealed plan says, and what it leaves open

Section 3, "Scoring": "An api_error is re-run with `--resume` at most twice. If it persists, it is diagnosed as in
D6b: if the cause is model output the server cannot parse, the case counts as invalid_output; otherwise the run
is reported on n − k cases, plus a conservative 30-case figure counting those cases as wrong." It does not say
which of the two figures a primary test is decided on, or whether an infrastructure failure may use up both
passes.

### The rule

1. **Model-output errors count as wrong, on all 30 cases, as in phase A. That is the primary test.** A
   model-output error is caused by the model's own output, deterministically: the same error on every attempt
   the sealed rules allow (the retries of each call, in the run and in its two `--resume` passes). Phase A's
   Ollama tool-call parse error (D6b, inj-024) is the example. Such a case counts as invalid_output, and the
   report lists it with its evidence (the records' `attempt_errors`, and for Ollama the server log). Agent v2
   already turns a tool call the server cannot parse into an error turn, then invalid_output (change d), so this
   rule matters mostly for one-call v2 and agent v1.
2. **Infrastructure errors are never scored.** Network failures, quota, timeouts and transient server errors:
   the case is resumed with `--resume` until it succeeds, with no limit of two passes. If one is still unresolved
   at the end of B3, a test that uses that run is significant only if it gives p < 0.0125 both over the cases
   both runs scored (n − k) and over all 30 with the error counted as wrong. The report says so for that test.
   An api_error not classified under rule 1 is treated as this kind.
3. **The complete-case version is always reported next to the primary one.** It uses only the cases with no
   api_error of either kind in either run. It never decides a test. With no api_error, it is the same 30 cases.

### What changes from the sealed text

- "At most twice" still holds for model-output errors: the two passes are what show the error is deterministic.
  For infrastructure errors it no longer holds (rule 2). This is the v3 part.
- The sealed n − k figure and the conservative 30-case figure are both still computed, for unresolved
  infrastructure errors. What is new is that a test needs both to reach p < 0.0125.
- Rule 3 adds a reported figure. It decides nothing.
- Unchanged: the 4 primary tests, their pairs, the exact two-sided McNemar test, log-only mode,
  alpha = 0.0125, and "invalid_output counts as wrong".

### Why

An infrastructure failure says nothing about a predictor. Counting it as wrong would let an outage or a quota
decide a primary test, and capping the passes at two would make that more likely. A model-output error is the
predictor's own failure, and phase A scored it as wrong. The same scoring keeps the two phases comparable.

### What changed

`scripts/b3_analysis.py` and `tests/test_b3_analysis.py`, both new. The analysis takes each model-output error as
`--model-output-error RUN:CASE`. It computes the primary tests by rules 1 to 3 and prints which versions decide
and which are reported only. No predictor, config, prompt, runner or grader changed.

**One case the runner cannot keep apart, if it happens.** `--resume` re-runs every api_error case in a run. A run
might hold a model-output error after its two passes and also an infrastructure error that needs more. Then a
further pass would run the model-output case again too. If that happens, it is stopped and recorded as a
deviation before that pass.

## Known condition differences (no action)

**K1. Baseline jobs: served in 24 holdout cases, none in v1.0.** Lab v1.1 snapshotted the jobs of every run
it references. So when a holdout case's baseline is one of its own parent runs, `get_jobs(baseline)` returns
that run's jobs, all green. Lab v1.0 captured no baseline jobs, and there the replay answers "jobs were not
captured for this run". This follows the sealed design, which serves a baseline "as run status and jobs (no
logs)", and no log is served in any case. Jobs are served in 4 holdout cases per category, so their
presence says nothing about the label (`test_baseline_jobs_are_served_alike_in_every_category`). It is a
condition difference between v1.0 and the holdout, reported here and with the B3 results. No action.

**K2. Ollama server 0.40.21 for B3; phase A's agent runs used 0.40.16.** The sealed plan fixes the models
(`qwen3.5:4b`, section 2, "Unchanged: models, ...") but not the Ollama server version. The weights digest is
the same as in phase A (`d8b0f5e9760c`). The server log reads "Listening on 127.0.0.1:11434 (version 0.40.21)"
on 2026-12-12, before any B3 run. All six B3 Ollama runs (one-call v2, agent v1, agent v2, both modes) use
0.40.21, so P2 and P4 compare runs made on one server version. A comparison with phase A's Ollama figures
crosses server versions: D6a ran on 0.40.14 or 0.40.15 and D6b on 0.40.16 (`reports/d7-summary.md`,
limitation 8). The server parses the model's tool calls and applies its chat template, so the version can affect
output as well as latency. No action beyond keeping 0.40.21 for all six runs and checking it in every record.

Automatic updates. The Ollama app's automatic updates were on during phase A: the server moved from 0.40.14 to
0.40.16 over D6a and D6b (`reports/d7-summary.md`, limitation 8). They stayed on after it. On 2026-12-07 the app
ran a staged installer silently at start (`app-5.log`: "starting upgrade"; `upgrade.log`: "Installation process
succeeded"), from 0.40.19 to 0.40.21. On 2026-12-12 at 18:00 UTC it downloaded 0.40.22
(`%LOCALAPPDATA%\Ollama\updates_v2\3039692b...\OllamaSetup.exe`). It was not installed: the app's next launch,
at 18:27 UTC, found the running instance and exited.

Also on 2026-12-12, before any B3 run, automatic updates were turned off in the Ollama app's settings, and the
staged 0.40.22 installer was moved out of `updates_v2`, outside `%LOCALAPPDATA%\Ollama`. Checked read-only
afterwards:
- `auto_update_enabled = 0` in the app's settings store (`%LOCALAPPDATA%\Ollama\db.sqlite`, table `settings`);
- no `OllamaSetup*.exe` anywhere under `%LOCALAPPDATA%\Ollama`;
- `GET /api/version` returns `0.40.21`, and the server has not restarted since 16:56 UTC.

The app's hourly update check still runs: it logged "New update available" for 0.40.22 at 18:56 UTC, with no
download after it. The server version is read before and after every Ollama run, and every record stores it.

## D3. Rules scores written to console logs before the freeze

**Date:** recorded 2026-12-15, after B4 and the B5 exploratory analysis. Found while drafting the phase-B report
(`reports/b5-summary.md`, section 7). Not a v3 change: no plan, predictor, config, prompt, grader or analysis
changed.

### What was found

The rules runner (`ci_triage.evaluation.run`) prints its score at the end of a run. Through the launcher
(`results/b3-support/b3_launch.py`), that output went only to the run's console log, and the frozen logs hold it:
`results/b3-holdout/logs/R1.log` has "rules (log-only): 19/30 correct, macro-F1 0.561" and `R2.log` has
"rules: 30/30 correct, macro-F1 1.000", both written on 2026-12-12 (R1 19:57:01Z to 19:57:45Z, R2 19:57:50Z to
19:58:18Z), before the freeze commit `0cde213` (2026-12-14 22:21:27Z). The run notes say no score was computed
or read before the freeze, but did not mention these lines. The B3 operating plan had foreseen them ("R1/R2 print
the rules' accuracy at the end ... No decision about the remaining runs is taken from a score":
`results/b3-support/b3-plan.txt`, section 3a, step 6; that file was committed only on 2026-12-15).

### Whether they were seen

All local Claude Code session transcripts (`~/.claude/projects/*/*.jsonl`) were searched on 2026-12-15 for
"19/30 correct" and "30/30 correct". The transcripts of both B3 run days are among them: day 1 (2026-12-12
17:13Z to 2026-12-13 00:38Z, R1 to O3) and day 2 (2026-12-14 17:57Z to 2026-12-15 00:56Z, G4 to the freeze and
B4). Found:
- **"19/30 correct"**: first appears on 2026-12-15 at 12:52Z, in the B5 session, when the logs were read
  while drafting the report. Never before the freeze.
- **"30/30 correct"**: before the freeze, only on 2026-12-10, in the B1d sanity checks of the test-only oracle
  ("oracle, full: 30/30 correct"), two days before R2. That is the oracle's score, not the rules'. After that,
  first on 2026-12-15, in the B5 session.
- The tool results that reported R1 and R2 at the time (2026-12-12 19:57:46Z and 19:58:18Z) came from
  `results/b3-support/b3_status.py`. That helper drops every log line that matches a score word ("log (no
  per-case or score lines)"). So they showed exit code, case counts and the START/END lines only, not the score.

So neither rules score appeared in a tool result in the transcripts searched before the freeze. The search has
two limits:
- **A gap.** No transcript exists for 2026-12-13 00:38Z to 2026-12-14 17:57Z. The run notes' inj-071 check
  ("2026-12-14 ... user's check before day 2") falls in that gap, so whatever that session showed is not
  covered.
- **Outside Claude Code.** The search covers session transcripts only, not a terminal or an editor outside
  Claude Code.

### Assessment

- The user does not remember seeing them.
- Rules v1 are deterministic and use no model. Their output is fixed by the sealed code (`0d80623`) and the lab
  data, so seeing their score could not change it.
- The analysis script was committed in `113d602` (2026-12-12 18:19:14Z), before R1 started (19:57:01Z), and was
  not changed afterwards. So no test, threshold or table could be adjusted to the rules' score.
- No figure could change. No action beyond this record.

## D4. The sealed analysis's "rerun shown" column overstates full mode

**Date:** recorded 2026-12-15, after B4 and the B5 exploratory analysis. Found while drafting the phase-B report.
Not a v3 change: the sealed analysis and its output stay as they are.

### What was found

The secondary table "Same-commit reruns and flaky recall" of `results/b3-analysis/b3-analysis.md` has a column
"rerun shown (cases)", defined as "a list_runs or get_run result the predictor saw lists a rerun". For the LLM
candidates, `scripts/b3_analysis.py` counts the bundle's own tool calls as calls whose output the predictor saw
(`load_one_call`, `load_agent`). In full mode the bundle calls `list_runs` to find the diff's baseline, but
`predictors/llm_once.py` (`_baseline`, `_diff_text`) does not put that call's output in the prompt; the bundle
shows only the triaged run's line, its jobs, the failure block, the workflow file and the diff. So in full mode
the column reads 12/12 for one-call v2 and for both agents on both backends, although the model was not shown
the run list.

Not affected:
- **Log-only mode:** the bundle makes no `list_runs` call there. Its `get_run` is of the triaged run, which
  lists no rerun: one-call v2 log-only reads 0/12 on both backends.
- **Rules v1:** they read `list_runs` themselves. Hybrid v1 in full mode is rules v1 on all 30 cases.
- **The primary tests (P1-P4)** and every accuracy, recall, localisation, grounding, Brier and cost figure: the
  column is used by no other table.

### What is done

- The sealed output stays as it is. `results/b3-analysis/` and `scripts/b3_analysis.py` are unchanged.
- A corrected table is added to `results/b3-exploratory/b5-exploratory.md` and `.json`, section "D4", labelled
  "corrected after the fact", from the frozen records only, with no replay. One-call v2 in full mode: 0/12
  (exact). Agents in full mode: their own shown `list_runs` calls and `get_run` calls on another run. Both Gemini
  agents get 0/12 (exact, no such call). Agent v1 Ollama gets at most 2/12 and agent v2 Ollama at most 1/12
  (upper bounds: the frozen records keep no tool outputs, and the exact count needs the recorded calls replayed
  against the lab, which the B5 plan excludes).
- No E7 statement relies on the full-mode column. E7 uses only the sealed analysis's list of the cases with a
  passing rerun (inj-068, inj-070). The report's derivation for inj-068 uses the log-only column "flaky correct
  when shown", which D4 does not affect.
