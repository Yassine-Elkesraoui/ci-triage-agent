# Phase B: holdout results for CI failure triage (draft)

This page is built only from committed files. No model was called and no predictor was run for it. Its
sources:
- `results/b3-analysis/b3-analysis.md` and `.json`: the sealed analysis (B4), run once;
- `results/b3-exploratory/b5-exploratory.md` and `.json`: the exploratory (E1-E5) and post-hoc (E6-E7)
  analysis, with its plan in `results/b3-exploratory/plan.md`.

Sections 2, 7, 8 and 9 also quote the sealed plan, the deviations record and the run notes. Section 4's
comparison with phase A quotes phase A's committed report. Each of those files is named where it is used.
Figures marked "computed after the fact" were computed for this report from the sources above.

## 1. Summary

Phase B scored 5 candidates on 30 CI failures none of them had seen, 5 in each of 6 categories, on 2 models
and in 2 modes, under a plan sealed before the runs.

None of the 4 pre-registered tests was significant at α = 0.0125.
- **Agent v2 vs agent v1** (log-only, 30 holdout cases). Agent v2 was right on 23/30 cases with both
  models.
  - P1, Gemini: agent v1 right on 24/30; 1 / 2 discordant cases, p = 1, not significant at 0.0125.
  - P2, Ollama: agent v1 right on 25/30; 1 / 3, p = 0.625, not significant at 0.0125.
- **Hybrid v1 vs rules v1.** Hybrid v1 was right on 25/30 with both models, rules v1 on 19/30.
  - P3, Gemini: 6 / 0 discordant cases, p = 0.0312, not significant at 0.0125.
  - P4, Ollama: 6 / 0, p = 0.0312, not significant at 0.0125. These are the same 6 cases as P3 (section 3).
- **Errors.** No run had an api_error. One invalid_output (agent v1, Ollama, inj-071) is counted as wrong.
  So the D2 complete-case version covers the same 30 cases and gives the same results.
- **Power.** 30 cases give low power. A non-significant test here is not evidence of no effect.
- **Descriptive results.**
  - In full mode, rules v1 was right on 30/30. That reflects the benchmark design more than triage skill
    (section 8, limitation 3).
  - In log-only mode, every candidate missed the four flaky cases inj-066 to inj-069.
  - In log-only mode, the agents were within two cases of one-call v2 on the same model: one case more for
    agent v1 on Ollama, one or two fewer otherwise. On Gemini, the agents used about 9 to 12 times
    one-call's input tokens per case and the hybrid about 7 times; Ollama's counts leave out cached prompt
    tokens, so its ratios are not comparable (section 4, cost table; ratios computed after the fact).
- **Status of the rest.** Everything after section 3 is description, exploratory analysis or post-hoc
  analysis, and none of it is a test.

## 2. Setup

**Plan.** `docs/preregistration/phase-b.md`, sealed by commit `38a97db` and not edited since. Departures from
it are in `docs/preregistration/phase-b-deviations.md` (section 7 below).

**Holdout.** 30 new cases, `inj-061` to `inj-090`, from ci-triage-lab v1.1 (`lab/` at `eaafe72`, tag `v1.1`).
- **Categories.** There are 6, with 5 cases each: real_regression, flaky, dependency, environment, timeout
  and build.
- **Injections.** Each case is one injected change to the same app and CI workflow as the 60 v1.0 cases.
  The injection families differ from v1.0's (`phase-b.md`, section 1).
- **Same-commit reruns.** 12 of the 30 cases have an earlier run of the same commit. In the 2 flaky cases
  with one, that run passed. In the other 10, it failed the same way (`phase-b.md`, section 1;
  `b3-analysis.md`, same-commit rerun tables).

**Candidates (5).**

| candidate | what it does |
|---|---|
| rules v1 | Hand-written decision table, no LLM (phase A, unchanged). |
| one-call v2 | One fixed evidence bundle and one schema-constrained model call (phase A, unchanged). |
| agent v1 | The same bundle, then up to 8 turns with the mode's read-only tools (phase A, unchanged). |
| agent v2 | Agent v1 with changes a-e of `phase-b.md`, section 2 (answer through `submit_diagnosis`; one sentence after the verbatim category definitions; repeated calls end the search; unparseable tool calls handled; context estimate). |
| hybrid v1 | Rules v1 decide when their rules 1-6 fire; on the fallback (rule 7), agent v2 decides. It is scored from the saved rules and agent v2 runs and makes no model calls of its own. |

Change f (the replay shows same-commit reruns to `list_runs` and `get_run`) applies to every predictor.

**Models (2).** Each LLM candidate ran on two models:
- `gemini-3.5-flash-lite`, hosted;
- `qwen3.5:4b` on Ollama, local.

All LLM runs used temperature 0, seed 42, at most 1,536 output tokens and one repair call. The agents also had
at most 8 turns.

**Modes (2).**
- **Log-only** is the headline condition: no diff, and files only at the commit under triage.
- **Full** adds `get_commit` and `compare`, and one-call's bundle includes the diff.

Rules v1 run once per mode. That gives 14 runs, plus the 4 hybrids computed from them.

**Scoring.** Grader v2.1 scores all 30 cases, and category accuracy is the primary metric. invalid_output
counts as wrong.

## 3. Primary results (pre-registered)

Exact two-sided McNemar test on category correctness, log-only mode, with a Bonferroni correction over the 4
tests (α = 0.0125 each). The table is copied exactly from the sealed analysis.

| test | A vs B | cases | role | correct, A vs B | only A right / only B right | exact p | at alpha = 0.0125 |
|---|---|---|---|---|---|---|---|
| P1 | agent v2, Gemini vs agent v1, Gemini | all 30 | decides | 23/30 vs 24/30 | 1 / 2 | 1 | not significant |
| P1 | agent v2, Gemini vs agent v1, Gemini | complete cases (no api_error in either run) | reported only | 23/30 vs 24/30 | 1 / 2 | 1 | - |
| P2 | agent v2, Ollama vs agent v1, Ollama | all 30 | decides | 23/30 vs 25/30 | 1 / 3 | 0.625 | not significant |
| P2 | agent v2, Ollama vs agent v1, Ollama | complete cases (no api_error in either run) | reported only | 23/30 vs 25/30 | 1 / 3 | 0.625 | - |
| P3 | hybrid v1, Gemini vs rules v1 | all 30 | decides | 25/30 vs 19/30 | 6 / 0 | 0.0312 | not significant |
| P3 | hybrid v1, Gemini vs rules v1 | complete cases (no api_error in either run) | reported only | 25/30 vs 19/30 | 6 / 0 | 0.0312 | - |
| P4 | hybrid v1, Ollama vs rules v1 | all 30 | decides | 25/30 vs 19/30 | 6 / 0 | 0.0312 | not significant |
| P4 | hybrid v1, Ollama vs rules v1 | complete cases (no api_error in either run) | reported only | 25/30 vs 19/30 | 6 / 0 | 0.0312 | - |

Source: `results/b3-analysis/b3-analysis.md`, "Primary tests".

**Errors (D2).** A model-output error counts as wrong on all 30 cases, and that version decides. The
complete-case version leaves out every case with an api_error of either kind in either run; it is reported
and never decides.

No run holds an api_error, so the two versions cover the same 30 cases. The analysis was run without
`--model-output-error`, the option that names an api_error case as a model-output error, because no case
needed it (`results/b3-analysis/notes.md`, A1). The one invalid_output, agent v1 Ollama inj-071, is in P2's
agent v1 run and counts as wrong. Section 7 gives the decision.

**Discordant cases.**

| test | only A right | only B right |
|---|---|---|
| P1 | agent v2, Gemini: inj-084 | agent v1, Gemini: inj-080, inj-088 |
| P2 | agent v2, Ollama: inj-071 | agent v1, Ollama: inj-080, inj-086, inj-089 |
| P3 | hybrid v1, Gemini: inj-070, inj-073, inj-076, inj-077, inj-078, inj-079 | rules v1: - |
| P4 | hybrid v1, Ollama: inj-070, inj-073, inj-076, inj-077, inj-078, inj-079 | rules v1: - |

Source: `results/b3-analysis/b3-analysis.md`, "Discordant cases".

**Power.** The sealed power table (section 8) shows that p < 0.0125 needs at least 8 discordant cases, all
going one way. P3 and P4 had 6 each.

**P3 and P4 are not independent.** They have the same 6 discordant cases (inj-070, inj-073, inj-076 to
inj-079). The rules decide every other case in both hybrids, and on these 6 the Gemini and Ollama agents
gave the same right answers. So P3 and P4 must not be read together as 12 / 0.

## 4. Descriptive results (not tests)

Nothing in this section is a test. The intervals are 95% Wilson intervals on one run per candidate.
`b3-analysis.md` also lists every other pair with an unadjusted exact p. Those values are descriptions too,
are not repeated here, and support no claim of a difference.

### Category accuracy

| candidate | log-only, correct | log-only, 95% Wilson | full, correct | full, 95% Wilson |
|---|---|---|---|---|
| rules v1 | 19/30 (63.3%) | 46%-78% | 30/30 (100.0%) | 89%-100% |
| one-call v2, Gemini | 25/30 (83.3%) | 66%-93% | 22/30 (73.3%) | 56%-86% |
| one-call v2, Ollama | 24/30 (80.0%) | 63%-90% | 24/30 (80.0%) | 63%-90% |
| agent v1, Gemini | 24/30 (80.0%) | 63%-90% | 18/30 (60.0%) | 42%-75% |
| agent v1, Ollama | 25/30 (83.3%) | 66%-93% | 24/30 (80.0%) | 63%-90% |
| agent v2, Gemini | 23/30 (76.7%) | 59%-88% | 17/30 (56.7%) | 39%-73% |
| agent v2, Ollama | 23/30 (76.7%) | 59%-88% | 23/30 (76.7%) | 59%-88% |
| hybrid v1, Gemini | 25/30 (83.3%) | 66%-93% | 30/30 (100.0%) | 89%-100% |
| hybrid v1, Ollama | 25/30 (83.3%) | 66%-93% | 30/30 (100.0%) | 89%-100% |

Source: `results/b3-analysis/b3-analysis.md`, "Category accuracy, log-only" and "Category accuracy, full".

### Phase A (v1.0, 60 cases) vs holdout (30 cases)

| candidate | log-only, phase A | log-only, holdout | full, phase A | full, holdout |
|---|---|---|---|---|
| rules v1 | 39/60 (65.0%) | 19/30 (63.3%) | 58/60 (96.7%) | 30/30 (100.0%) |
| one-call v2, Gemini | 49/60 (81.7%) | 25/30 (83.3%) | 50/60 (83.3%) | 22/30 (73.3%) |
| one-call v2, Ollama | 43/60 (71.7%) | 24/30 (80.0%) | 42/60 (70.0%) | 24/30 (80.0%) |
| agent v1, Gemini | 47/60 (78.3%) | 24/30 (80.0%) | 41/60 (68.3%) | 18/30 (60.0%) |
| agent v1, Ollama | 51/60 (85.0%) | 25/30 (83.3%) | 42/60 (70.0%) | 24/30 (80.0%) |
| agent v2, hybrid v1 | not run on v1.0 | see above | not run on v1.0 | see above |

Sources: phase A, `reports/d7-summary.md` at tag `results-v1.0.1` (`7e11a5b`), "Headline tables"; holdout,
`results/b3-analysis/b3-analysis.md`.

The two phases are not directly comparable:
- **Cases.** They are different cases, 60 against 30, with different injection families (`phase-b.md`,
  section 1).
- **Replay.** Phase A's runs came before change f (same-commit reruns shown) and D1 (release files), and the
  v1.0 cases have no same-commit reruns.
- **Ollama server.** The versions differ (K2, section 7).

### Per-category accuracy (recall, out of 5)

**Log-only**

| candidate | real_regression | flaky | dependency | environment | timeout | build |
|---|---|---|---|---|---|---|
| rules v1 | 5/5 | 0/5 | 4/5 | 0/5 | 5/5 | 5/5 |
| one-call v2, Gemini | 5/5 | 0/5 | 5/5 | 5/5 | 5/5 | 5/5 |
| one-call v2, Ollama | 5/5 | 0/5 | 5/5 | 4/5 | 5/5 | 5/5 |
| agent v1, Gemini | 5/5 | 1/5 | 5/5 | 5/5 | 4/5 | 4/5 |
| agent v1, Ollama | 5/5 | 1/5 | 4/5 | 5/5 | 5/5 | 5/5 |
| agent v2, Gemini | 5/5 | 1/5 | 5/5 | 4/5 | 5/5 | 3/5 |
| agent v2, Ollama | 5/5 | 1/5 | 5/5 | 4/5 | 5/5 | 3/5 |
| hybrid v1, Gemini | 5/5 | 1/5 | 5/5 | 4/5 | 5/5 | 5/5 |
| hybrid v1, Ollama | 5/5 | 1/5 | 5/5 | 4/5 | 5/5 | 5/5 |

**Full**

| candidate | real_regression | flaky | dependency | environment | timeout | build |
|---|---|---|---|---|---|---|
| rules v1 | 5/5 | 5/5 | 5/5 | 5/5 | 5/5 | 5/5 |
| one-call v2, Gemini | 5/5 | 0/5 | 5/5 | 4/5 | 3/5 | 5/5 |
| one-call v2, Ollama | 5/5 | 0/5 | 5/5 | 5/5 | 5/5 | 4/5 |
| agent v1, Gemini | 5/5 | 0/5 | 4/5 | 3/5 | 1/5 | 5/5 |
| agent v1, Ollama | 5/5 | 0/5 | 5/5 | 4/5 | 5/5 | 5/5 |
| agent v2, Gemini | 5/5 | 0/5 | 4/5 | 4/5 | 0/5 | 4/5 |
| agent v2, Ollama | 5/5 | 0/5 | 5/5 | 4/5 | 5/5 | 4/5 |
| hybrid v1, Gemini | 5/5 | 5/5 | 5/5 | 5/5 | 5/5 | 5/5 |
| hybrid v1, Ollama | 5/5 | 5/5 | 5/5 | 5/5 | 5/5 | 5/5 |

Source: `results/b3-analysis/b3-analysis.md`, "Per-category recall, log-only" and "Per-category recall, full".

Localisation, exact fix, grounding, quote rules and Brier scores are in the same file, under "Localisation,
fix, grounding, quote rules and Brier".

### Cost

Two kinds of figure, from two sources:
- **Per case** (from B4): model calls / attempts, tokens per case and mean wall time.
- **Run totals** (from E3): tokens and minutes over all 30 cases.

A hybrid's cost is the rules on all 30 cases plus agent v2 on the cases it decided. Gemini's time includes
my pacing at 10 requests per minute, and Ollama ran locally on a laptop.

**Minutes.** "Minutes" is the sum of the per-case wall times (`wall_time_s`) in a run's records. It differs
from the launcher's elapsed times in `run-notes.md`, which include process start, loading and writing the
summary, and, for an interrupted pass, the case that was lost. Two examples (computed after the fact):
- **O1:** 59.4 min (pass 1, 20:27:50Z to the kill at about 21:27:12Z) + 18.4 min (pass 2) = 77.8 min,
  against 75.0 min here.
- **O4:** one pass, 47.2 min against 46.9 min.

**Thinking tokens.** No call has a thinking-token count (`thoughts_tokens` is null on every call):
- **Ollama:** thinking was off (`think = false` in every config), and the Ollama client records no such
  count.
- **Gemini:** thinking was not off. The configs set `thinking_level = "minimal"`, the lowest level, and the
  API reported no thoughts count on any call. Thinking tokens are output tokens, so Gemini's output token
  totals may leave out thinking tokens and should be treated as a lower bound; input counts are unaffected.

**Ollama input tokens.** Ollama's token counts leave out the prompt it has cached, so in multi-turn cases
they are lower than the prompt length (README, D6b). Ollama's input-token figures, and their ratios to
one-call's, are therefore not comparable with Gemini's.

| candidate | mode | model calls / attempts | tokens in / out per case | tokens in / out, total | wall time per case, mean (s) | minutes, total |
|---|---|---|---|---|---|---|
| rules v1 | log-only | - | - | 0 / 0 | 0.1 | 0.0 |
| one-call v2, Gemini | log-only | 30 / 30 | 1,816 / 254 | 54,474 / 7,611 | 5.7 | 2.9 |
| one-call v2, Ollama | log-only | 30 / 30 | 1,780 / 289 | 53,403 / 8,668 | 49.3 | 24.7 |
| agent v1, Gemini | log-only | 120 / 120 | 17,233 / 408 | 516,981 / 12,230 | 23.7 | 11.9 |
| agent v1, Ollama | log-only | 235 / 235 | 45,351 / 809 | 1,360,518 / 24,269 | 203.3 | 101.6 |
| agent v2, Gemini | log-only | 130 / 131 | 21,525 / 405 | 645,758 / 12,136 | 26.5 | 13.2 |
| agent v2, Ollama | log-only | 137 / 138 | 24,401 / 658 | 732,042 / 19,737 | 150.0 | 75.0 |
| hybrid v1, Gemini | log-only | 75 / 75 | 13,287 / 234 | 398,600 / 7,017 | 15.3 | 7.6 |
| hybrid v1, Ollama | log-only | 79 / 79 | 13,002 / 343 | 390,063 / 10,295 | 77.9 | 39.0 |
| rules v1 | full | - | - | 0 / 0 | 0.2 | 0.1 |
| one-call v2, Gemini | full | 30 / 32 | 2,068 / 283 | 62,053 / 8,481 | 6.2 | 3.1 |
| one-call v2, Ollama | full | 30 / 30 | 2,019 / 314 | 60,575 / 9,412 | 50.7 | 25.4 |
| agent v1, Gemini | full | 62 / 62 | 8,029 / 375 | 240,864 / 11,252 | 12.5 | 6.2 |
| agent v1, Ollama | full | 215 / 215 | 42,804 / 886 | 1,284,117 / 26,595 | 211.5 | 105.7 |
| agent v2, Gemini | full | 67 / 67 | 10,008 / 373 | 300,241 / 11,199 | 13.9 | 7.0 |
| agent v2, Ollama | full | 64 / 64 | 10,472 / 472 | 314,149 / 14,170 | 93.8 | 46.9 |
| hybrid v1, Gemini | full | - | - | 0 / 0 | 0.2 | 0.1 |
| hybrid v1, Ollama | full | - | - | 0 / 0 | 0.2 | 0.1 |

Sources: `results/b3-analysis/b3-analysis.md`, "Tokens, time, turns and tool use" (calls, per-case tokens and
wall time); `results/b3-exploratory/b5-exploratory.md`, E3 (totals).

## 5. Exploratory results

Exploratory (E1-E5) and post-hoc (E6-E7) results. Neither part has p-values or tests, and each figure
describes one run on 30 cases.
- **E1-E5** were planned before they were computed (`plan.md`, commit `a038103`).
- **E6-E7** were added after E1-E5 had been seen (`plan.md` addendum, commit `a3bf031`), so they cannot
  confirm anything E1-E5 suggested.

### E1-E5: exploratory, not pre-registered

**E1. Rules v1 in full mode: which rule fired, and from what.** Rules v1 were right on 30/30, and no case
reached the fallback.

| trigger source | rules | cases | category correct |
|---|---|---|---|
| code change (changed file paths) | 6a (1), 6b (5), 6d (5), 6e (5) | 16 | 16/16 |
| job/step metadata (job and step names, conclusions) | 3 (5), 4 (4) | 9 | 9/9 |
| log text ("has timed out after" line) | 2 (5) | 5 | 5/5 |

Source: `results/b3-exploratory/b5-exploratory.md`, E1.

**E2. Log-only errors.**

| candidate | right | wrong | wrong by true category |
|---|---|---|---|
| rules v1 | 19/30 | 11 | dependency 1, environment 5, flaky 5 |
| one-call v2, Gemini | 25/30 | 5 | flaky 5 |
| one-call v2, Ollama | 24/30 | 6 | environment 1, flaky 5 |
| agent v1, Gemini | 24/30 | 6 | build 1, flaky 4, timeout 1 |
| agent v1, Ollama | 25/30 | 5 | dependency 1 (invalid_output), flaky 4 |
| agent v2, Gemini | 23/30 | 7 | build 2, environment 1, flaky 4 |
| agent v2, Ollama | 23/30 | 7 | build 2, environment 1, flaky 4 |
| hybrid v1, Gemini | 25/30 | 5 | environment 1, flaky 4 |
| hybrid v1, Ollama | 25/30 | 5 | environment 1, flaky 4 |

All 9 log-only candidates got four cases wrong: inj-066, inj-067, inj-068 and inj-069. All four are flaky,
and every candidate predicted real_regression for them. 14 cases were right for every candidate.

Source: `results/b3-exploratory/b5-exploratory.md`, E2.

**E3. Cost.** The totals are in the cost table of section 4.

In log-only mode, rules answered 14 cases in each hybrid (rules 2, 3 and 4) and 16 went to agent v2. In
full mode, rules answered all 30 and agent v2 none.

Source: `results/b3-exploratory/b5-exploratory.md`, E3.

**E4. Agent v1 vs v2 behaviour.**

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

Tool calls are the agent's own calls to the mode's tools; bundle calls and `submit_diagnosis` are not
counted. "Turn limit" is the number of cases whose answer was forced by the 8-turn limit.

Source: `results/b3-exploratory/b5-exploratory.md`, E4.

**E5. Gemini agents: right in log-only, wrong in full.**
- **Agent v1:** 7 cases right in log-only and wrong in full, and 1 the other way.
- **Agent v2:** 9 cases right in log-only and wrong in full, and 3 the other way.
- **Shared cases.** Five of these cases are the same for both agents: inj-070, inj-077, inj-081, inj-082
  and inj-083.
- **What full mode predicted.** On these 16 agent-case pairs, full mode predicted real_regression in 14 and
  environment in 2 (inj-083, both agents).
- **Named file.** In several of them, the file the agent named was the injected file (for example
  `requirements.txt` in inj-073, `Dockerfile` in inj-090), but the category was wrong.

Source: `results/b3-exploratory/b5-exploratory.md`, E5.

### E6-E7: post-hoc, added after looking

**E6. Rules + one-call, log-only.** This is hybrid v1's switch, with the frozen one-call v2 answer in place of
agent v2 on the 16 rule-7 cases.

| candidate | right | AI calls | tokens in | tokens out | minutes |
|---|---|---|---|---|---|
| rules+one_call_v2-gemini | 25/30 | 16 | 29,249 | 3,908 | 1.5 |
| one_call_v2-gemini | 25/30 | 30 | 54,474 | 7,611 | 2.9 |
| hybrid_v1-gemini | 25/30 | 75 | 398,600 | 7,017 | 7.6 |
| rules+one_call_v2-ollama | 24/30 | 16 | 28,516 | 4,587 | 13.1 |
| one_call_v2-ollama | 24/30 | 30 | 53,403 | 8,668 | 24.7 |
| hybrid_v1-ollama | 25/30 | 79 | 390,063 | 10,295 | 39.0 |

Cases where it differs from hybrid v1:
- **Gemini:** inj-070 (hybrid right) and inj-080 (rules + one-call right).
- **Ollama:** the same two, plus inj-076 (hybrid right).

Source: `results/b3-exploratory/b5-exploratory.md`, E6.

**E7. Flaky cases inj-066 to inj-070.** The frozen records keep tool-call names and arguments, not tool
outputs. So what a candidate could see is limited to three things:
- the bundle text stored in each record;
- the recorded calls;
- the list of passing same-commit reruns in the sealed analysis.

Findings:
- **Same-commit reruns.** inj-068 and inj-070 have an earlier passing run of the same commit; inj-066,
  inj-067 and inj-069 have none.
- **One-call.** Its bundle shows only the triaged run's line ("attempt 1" in all five cases), never a run
  list.
- **Rules v1.** They call `list_runs` in both modes. Their rule 1 needs an empty eval-commit diff, so it
  cannot fire on these cases, which all arrive with a commit.
- **Log signs in the bundle.**
  - inj-066 and inj-067: `asyncio` concurrency.
  - inj-070: a date assertion across time zones (`date.today()` against `Pacific/Auckland`).
  - inj-068 and inj-069: none.
  - The `uuid` matches in inj-067 and inj-068 are document ids, not signs of flakiness.
- **Tools called, log-only.** Over 20 agent-case pairs:
  - `list_runs` was called in 10, always with a limit of 5 or less;
  - `get_run` on a run other than the triaged one, in 5;
  - `get_job_log` or `extract_failure_block`, once.
- **Conclusions, log-only.**
  - inj-070: right for all 4 agents.
  - inj-066 to inj-069: real_regression for all 4 agents.
  - Several root causes describe the nondeterminism ("races", "random delays", "non-deterministic completion
    order") and still give real_regression.
  - 4 of 20 root causes mention a rerun, an earlier run or flakiness.
- **Full mode.**
  - Rules v1: 5/5 (rule 6d).
  - Both one-call runs and all 4 agents: 0/5.
  - No agent root cause mentions a rerun or flakiness.
- **inj-068, derived from two sources.** The sealed analysis gives, for agent v1 Gemini in log-only mode,
  "flaky correct when shown" 0/1. E2 shows it right on inj-070. Together these imply that the one flaky case
  where it was shown a passing rerun was inj-068, which it answered real_regression. For the other three
  agents, the same column reads 1/1 and fits inj-070.

Sources: `results/b3-exploratory/b5-exploratory.md`, E7; `results/b3-analysis/b3-analysis.md`, "Same-commit
reruns and flaky recall, log-only".

The sealed analysis's full-mode "rerun shown" column overstates what the LLM candidates saw. The log-only
column used above is not affected (D4, section 7).

## 6. What the results suggest (interpretation, not tested)

My reading of the tables above, written after seeing every result. None of it is tested.

- **(a) Accuracy and cost.** Log-only accuracy is tied within noise: every LLM candidate scored 23-25/30,
  with overlapping intervals. On Gemini, the agents used about 9 to 12 times one-call's input tokens per
  case and the hybrid about 7 times; Ollama's counts leave out cached prompt tokens, so its ratios are not
  comparable (section 4, cost table). This suggests that, on these cases, the agents' extra tool use bought no
  measured accuracy (at most one case more than one-call v2 on the same model). Needs new cases.
- **(b) Agent v2's changes.** On qwen, agent v2 cut repeated calls (25 to 0 full, 38 to 4 log-only),
  turn-limit endings (25 to 1, 29 to 7) and model calls (215 to 64, 235 to 137), with accuracy within two
  cases of agent v1 (E4; P2). This suggests that v2's changes made the small model cheaper and steadier,
  not more accurate. Needs new cases.
- **(c) The diff and the Gemini agents.** With the diff, the Gemini agents mostly answered real_regression
  where they had been right without it: 14 of 16 such answers (E5). This suggests that seeing a change
  seems to pull the Gemini agents toward blaming it, whatever kind of file it is. Needs new cases.
- **(d) Flaky misses.** These seem to come from three things (E7):
  - thin evidence: 2 of 5 cases have a passing rerun, and 2 show no sign in the bundle; inj-069 had
    neither a passing rerun nor a sign in the bundle;
  - shallow history checks: `list_runs` was called in 10 of 20 pairs, with a limit of 5 or less;
  - the flaky/real_regression boundary: root causes describe nondeterminism, then say real_regression.

  Needs new cases.
- **(e) Rules + one-call.** It matched one-call's accuracy with about half its calls (E6). It was designed
  after looking, so it is a lead for a cheaper design, not a result. Needs new cases.
- **(f) Phase A vs holdout.** Every candidate run in both phases scored at most 10 points from its phase A
  figure, in both modes (differences computed after the fact). Agent v1 on Gemini scored lower with the
  diff in both phases: 78.3% log-only vs 68.3% full in phase A, 80.0% vs 60.0% here (section 4). These are
  different cases, and the difference was not tested. Needs new cases.

## 7. Deviations and known differences

Source for D1-D4, K1 and K2: `docs/preregistration/phase-b-deviations.md`. D3 and D4 were recorded on
2026-12-15, after B4 and the exploratory analysis, while this report was drafted.

**D1 (v3). The replay serves the lab's release files as v1.0 saw them.**
- **When and why.** Found on 2026-12-10 in B1d, before any phase-B predictor had run on the holdout. The
  lab's v1.0 release commit `2b362bc` had replaced the app's `README.md` with the dataset README (a
  per-category description), and added `LICENSE` and `docs/app-README.md`. Every holdout commit descends
  from it, and no v1.0 case was served these files.
- **The fix.** A new redaction rule 6 serves those paths as at the release commit's parent.
- **Checks.** All 60 v1.0 cases are served byte-identically: 53,186 outputs were compared, every one
  byte-identical. On the holdout, the only outputs that change are the 750 reads of those paths.
- **Commit.** `530dc20`.

**D2 (v3). Unresolved errors: how they are scored and tested.** Decided on 2026-12-12, before any B3 run.
1. Model-output errors count as wrong on all 30 cases, and that version decides.
2. Infrastructure errors are never scored and are resumed without the two-pass cap (the v3 part). A test
   with one still unresolved needs p < 0.0125 both on n − k cases and with the error counted as wrong.
3. A complete-case version is always reported and never decides.

Commit `113d602`.

**The inj-071 decision (agent v1, Ollama, log-only).** Source: `results/b3-holdout/logs/run-notes.md`,
2026-12-14.
- **Record.** Status invalid_output: "Invalid JSON: EOF while parsing a string at line 1 column 1611".
  The case used 8 turns, and 6 of its 7 tool calls repeated `get_file requirements.txt`.
- **Why the answer was cut off.**
  - Both the answer and the repair call stopped with finish_reason "length", at 1,059 and 1,100 output
    tokens, below the 1,536 limit.
  - In both, prompt plus output equals 16,384 tokens exactly, the sealed context window.
  - The server log shows "truncated = 1" and HTTP 200 for both. The run was not interrupted.
- **Decision.** On 2026-12-14 I classed it as model-caused under D2 rule 1. A retry would not change
  the outcome: under the sealed config the overflow is deterministic and came from the model's own repeated
  calls. The record is unchanged and counts as wrong.
- **Disclosure.** To check the record, the first 200 characters of the two call outputs were printed, so its
  predicted category was seen before the freeze. The label was not looked at and no score was computed.
- **Sensitivity (computed after the fact).** With inj-071 left out, P2 is 0 / 3 on 29 cases, p = 0.25. That
  uses `mcnemar_exact` in `scripts/b3_analysis.py`, which also reproduces the sealed 0.625 for 1 / 3. Either
  way P2 is not significant at 0.0125, so the decision cannot change P2.

**K1. Baseline jobs are served in 24 holdout cases and in no v1.0 case.**
- Lab v1.1 snapshotted the jobs of every run it references, so `get_jobs(baseline)` returns all-green jobs
  where the baseline is a parent run.
- They are served in 4 cases per category, so their presence says nothing about the label.
- No action.

**K2. Ollama server 0.40.21 for B3; phase A's agent runs used 0.40.16.**
- **B3.** The weights digest is the same as in phase A (`d8b0f5e9760c`). All six B3 Ollama runs used 0.40.21,
  so P2 and P4 compare runs on one server version.
- **Phase A's own drift.** The Ollama app's automatic updates were on during phase A, and the server moved
  from 0.40.14 to 0.40.16 over D6a and D6b. D6a ran on 0.40.14 or 0.40.15 (not recorded) and D6b on 0.40.16
  (`reports/d7-summary.md`, limitation 8).
- **Between the phases.** Updates stayed on after phase A. On 2026-12-07 the app silently ran a staged
  installer at start, from 0.40.19 to 0.40.21. On 2026-12-12 it downloaded 0.40.22, which was not installed.
- **Before B3.** On 2026-12-12, before any B3 run, I turned automatic updates off and moved the staged
  0.40.22 installer out of the app's folder. The version was checked before and after every Ollama run and
  is stored in the agent records.
- **Effect.** Comparisons with phase A's Ollama figures cross server versions. The server parses the model's
  tool calls and applies its chat template, so the version can affect output as well as latency.

**D3. Rules scores written to console logs before the freeze** (recorded 2026-12-15).
- **What.** The rules runner prints its score. `logs/R1.log` and `logs/R2.log` hold "19/30 correct" and "30/30
  correct", written on 2026-12-12, before the freeze commit `0cde213`. The B3 operating plan had foreseen it
  (`b3-plan.txt`, section 3a, step 6).
- **Search.** All local Claude Code transcripts were searched for both strings:
  - "19/30 correct" first appears on 2026-12-15, after the freeze.
  - Before the freeze, "30/30 correct" appears only on 2026-12-10, as the test-only oracle's score in B1d.
  - The tool results that reported R1 and R2 came from `b3_status.py`, which drops score lines.
  - So neither rules score appeared in a tool result before the freeze, in the transcripts searched.
- **Was it seen?** No, as far as the record shows:
  - the transcripts show neither rules score in a tool result before the freeze;
  - the search has a gap, with no transcript for 2026-12-13 00:38Z to 2026-12-14 17:57Z, and covers Claude
    Code only;
  - I don't remember seeing them.
- **Could it change anything?** No:
  - rules v1 are deterministic and use no model;
  - the analysis script was committed (`113d602`) before R1;
  - no later decision used a rules score, including the inj-071 classification and the day-2 run order.
    Those rested on the record, the server log, power, the reaper setting and the Gemini day
    (`run-notes.md`).

**D4. The sealed analysis's "rerun shown" column overstates full mode** (recorded 2026-12-15).
- **Cause.** In full mode, `scripts/b3_analysis.py` counts the bundle's `list_runs` call as output the model
  saw, but the bundle does not render it. So one-call and the agents read 12/12 there.
- **Handling.** The sealed output stays as it is. A table labelled "corrected after the fact" is added to
  `b5-exploratory.md`, section D4, from the frozen records only:
  - one-call 0/12 (exact);
  - both Gemini agents 0/12 (exact);
  - agent v1 Ollama at most 2/12 and agent v2 Ollama at most 1/12 (upper bounds without a replay).
- **Not affected:** log-only mode, rules v1, hybrid v1 in full mode (= rules), and the primary tests.
- **E7.** No E7 statement relies on the full-mode column. The inj-068 derivation in section 5 uses the
  log-only column, which D4 leaves unchanged.

### Operational notes

Sources: `results/b3-holdout/logs/run-notes.md` (up to the freeze) and `results/b3-analysis/notes.md` (after
it). Run ids:
- R1-R2: rules;
- G1-G6: Gemini;
- O1-O6: Ollama, in each backend's order agent v2, agent v1, one-call v2;
- 1-3 log-only, 4-6 full.

1. **O1 pass 1 interrupted (2026-12-12).**
   - The run stopped after 21 cases (inj-061 to inj-081). Claude Code's background-shell memory-pressure
     reaper ended the launcher and its child; the runner did not crash.
   - The case in progress, inj-082, left no partial record.
   - This is an infrastructure interruption, not an api_error.
   - `cases.jsonl` was copied to `cases.pass1.jsonl`, the model was unloaded and the identical command was
     resumed with `--resume`.
2. **Memory rule, from O1 on (my instruction).**
   - After each case, free RAM and runner memory are logged to `logs/<id>.mem.jsonl`.
   - If free RAM is below 2 GB between cases, the model is unloaded first.
   - The model is always unloaded between Ollama runs.
   - A case after an unload includes the reload in its wall time.
3. **O1 pass 2.**
   - inj-082 to inj-090 ran. One transient Ollama 500 on inj-085 was retried under the sealed rules and
     succeeded.
   - Result: 30/30 ok, 137 calls, 138 attempts.
4. **O2 pass 1 interrupted.**
   - The same reaper stopped it after 8 cases (inj-061 to inj-068), during inj-069, which left no partial
     record.
   - Runner memory grew each case, likely from the llama-server prompt cache (8,192 MiB limit, from the
     server log). Nothing was changed.
   - Claude Code was restarted with `CLAUDE_CODE_DISABLE_BG_SHELL_PRESSURE_REAP=1`, then the run was resumed
     with `--resume`.
5. **O2 pass 2.**
   - inj-069 to inj-090 ran. Result: 29 ok, 1 invalid_output (inj-071, above), 235 calls, 0 retries.
6. **O3.** One pass: 30/30 ok.
   - llm_run records carry no environment field, so O3's server version rests on the checks before and after
     (0.40.21 both).
   - The Gemini ledger read 281 attempts for Pacific day 2026-12-12.
7. **Run order: planned and actual.**
   - **Planned** (`b3-plan.txt`, sections 2a, 2b and 3a):
     - day 1: R1, R2, then G1-G3 and O1-O3, with Gemini and Ollama allowed to overlap;
     - day 2: G4-G6 and O4-O6.
   - **Actual, day 1:** R1, R2, G1, G2, G3, then O1 (two passes), O2 (two passes) and O3, one at a time.
   - **Actual, day 2:**
     - I first set O4-O6, then G4-G6 (not before 08:05 UTC);
     - I then revised it to G4-G6 first, because that Pacific day was unused;
     - the runs went G4, G5, G6, O4, O5, O6, one at a time.
   - The two backends share no state, so the order changes nothing else.
8. **Checks failed before the day-2 runs.**
   - At about 18:00Z: the reaper variable was not set in the new session, and the machine was on battery.
   - At 18:23Z: still on battery.
   - No run was started until both checks passed.
   - The checks also found that the Ollama app had been quit and relaunched twice since O3, not by Claude
     Code, with version and server configuration unchanged.
9. **G4, G5, G6.** Each ran in one pass, 30/30 ok, with every call served as "gemini-3.5-flash-lite".
   - G6 had 2 retries (Gemini 503 "high demand", inj-080 and inj-084), and both succeeded.
   - The ledger read 161 attempts for Pacific day 2026-12-14.
10. **O4, O5, O6.** Each ran in one pass, 30/30 ok, on server 0.40.21, with one server start for all of
    day 2.
    - O4 and O5 each had one call ending with finish_reason length, and both cases still ended ok.
11. **Freeze (`0cde213`).**
    - `results/` is gitignored, so the folder was force-added.
    - It was added with `core.autocrlf=false`, so the 29 files with CRLF line endings are stored byte-exact
      (commit message of `0cde213`).
    - A byte search found no API key or token in any file.
    - `MANIFEST.sha256` covers 66 files.
12. **H1-H4 (`ac19311`).**
    - Computed with the sealed `hybrid_run` command, each under an audit hook. Each opened no file under
      `lab/`, made 0 socket connects and wrote only its own outputs.
    - `MANIFEST-hybrids.sha256` covers 16 files.
13. **Checkable on any clone.**
    - `710eb39` adds `.gitattributes` (`results/b3-holdout/** -text`).
    - Both manifests verified on a fresh clone.
    - Tag `b3-frozen` is on `ac19311`.
14. **A1, the analysis, run once.**
    - `b3_analysis.py` was unchanged since `113d602`, which was committed before the first B3 run.
    - It ran once, without `--model-output-error`, with exit 0. Both manifests verified afterwards.

### Gaps found while drafting, and how each is handled

Seven gaps were found while drafting this report. None changes a figure above. Files added for them were
committed on 2026-12-15, after the runs.

1. **No run-notes entries for R1, R2, G1, G2 and G3.**
   - `run-notes.md` starts at O1. These five runs are documented by their launcher logs (`logs/<id>.log`,
     `logs/<id>.meta.jsonl`: command, start, end, exit code and, for G1-G3, "30 cases run").
   - No file was changed for this.
2. **Day 1's Gemini attempts.**
   - The frozen ledger keeps only the last Pacific day (2026-12-14: 161), because it drops older days by
     design (`llm/calling.py`).
   - Day 1's 281 attempts are documented by the run notes (O3 entry).
   - The per-run attempt counts of G1, G2 and G3, 131 + 120 + 30, sum to 281 (`b3-analysis.md`, "model calls
     / attempts", log-only). The launcher logs date all three runs to 2026-12-12.
   - No file was changed for this.
3. **Rules scores in console logs:** recorded as D3, above.
4. **The B3 operating plan was outside the repo.** `b3-plan.txt` is now committed unchanged in
   `results/b3-support/`.
5. **The launch helpers were not in the repo.** `b3_launch.py`, `b3_memwatch.py` and `audit_open.py` are
   now committed unchanged in `results/b3-support/`, with `b3_status.py`, which D3 relies on. The folder's
   `README.md` lists each file's SHA-256 and last-modified time.
6. **The B4 commit was not in its notes.** `results/b3-analysis/notes.md` now ends with "Committed in 07a8057
   on 15 Dec."
7. **The "rerun shown" definition:** recorded as D4, above.

## 8. Limitations

1. **n = 30.** One case moves a category's recall by 0.20 and overall accuracy by 3.3 points. To reach
   p < 0.0125, the discordant split must be at least:

   | losses | wins needed | net gain |
   |---|---|---|
   | 0 | 8 | 8 cases (27 points) |
   | 1 | 10 | 9 cases |
   | 2 | 13 | 11 cases |
   | 3 | 15 | 12 cases |

   Source: `docs/preregistration/phase-b.md`, section 3, "Power". A real improvement of a few cases will
   usually not be significant at this size.
2. **One run per candidate.** Each LLM figure is one run at temperature 0 and seed 42, so no
   run-to-run variance was measured. Hosted models are not guaranteed to be deterministic.
3. **Single-purpose injected commits make full mode easy for rules.** Each case is one injected change. In
   16 of the 30, the changed file's path alone decided the rules' answer, and all 16 were right (E1). Rules
   v1's 30/30 and hybrid v1's 30/30 in full mode say more about the benchmark design than about triage of
   real failures.
4. **Injected flaky failures arrive with a commit.** All five flaky cases carry a change to test code.
   - So rules v1's rule 1 (an unchanged commit that passed before) cannot fire on them.
   - In full mode, rule 6d reads the diff, which a real flaky failure would not have.
   - In log-only mode, only 2 of the 5 have a passing same-commit rerun.
5. **The holdout is now used.** E1-E7 were computed on these 30 cases, and E6-E7 were chosen after seeing
   E1-E5. Any change they suggest needs new, unseen cases before it can be evaluated. That includes
   rules + one-call, a flaky-specific prompt change and a different turn limit.
6. **Setup-specific.**
   - The benchmark is one app, one workflow and the lab's category definitions.
   - Time and cost depend on this laptop and on my Gemini pacing.
   - `gemini-3.5-flash-lite` may change or be retired.
7. **One person, no second labeller.** One person built the lab, wrote the labels, the predictors and the
   grader, and no one else checked the labels.

## 9. Reproducibility

**Operation.** The runs were operated through Claude Code, and my decisions during B3 are recorded in
`run-notes.md` (after the freeze, in `results/b3-analysis/notes.md`). R1-G3 have no entries there
(section 7, gap 1).

**Hashes.** Commit ids are git short ids. SHA-256 values are shown as their first 16 hex digits, except in
`results/b3-support/README.md`, which gives them in full.

**Tags and commits.**

| what | where |
|---|---|
| sealed phase-B plan | `38a97db` (`docs/preregistration/phase-b.md`) |
| lab holdout release | ci-triage-lab tag `v1.1`, `lab/` at `eaafe72` |
| raw outputs frozen | `0cde213` (14 runs), `ac19311` (hybrids), `710eb39` (`.gitattributes`); annotated tag `b3-frozen` on `ac19311` |
| sealed analysis | `113d602` (script, sha256 `3700de40a8815d7b`), run once; outputs committed in `07a8057` |
| exploratory plan, results | `a038103` (plan), `91044d8` (E1-E5), `a3bf031` (addendum), `588bc61` (E6-E7); D4 table added on 2026-12-15 |
| B3 operating plan and helpers | `results/b3-support/` (committed on 2026-12-15, after the runs; SHA-256 in its `README.md`) |

Sources: `results/b3-analysis/b3-analysis.md`, `results/b3-analysis/notes.md`, git history.

**Manifests.** `results/b3-holdout/MANIFEST.sha256` covers 66 files and `MANIFEST-hybrids.sha256` covers 16.
To check them:

```bash
cd results/b3-holdout && sha256sum -c MANIFEST.sha256 && sha256sum -c MANIFEST-hybrids.sha256
```

**Commands.** These are the sealed run commands, as the launcher logs record them. Runs go in the plan's
order: log-only before full for each backend.

```bash
python -m ci_triage.evaluation.run --predictor rules --cases holdout --mode log-only|full --out results/b3-holdout
python -m ci_triage.evaluation.agent_run --config configs/agent_v2.toml --backend gemini|ollama --cases holdout --mode log-only|full --out results/b3-holdout
python -m ci_triage.evaluation.agent_run --config configs/agent_v1.toml --backend gemini|ollama --cases holdout --mode log-only|full --out results/b3-holdout
python -m ci_triage.evaluation.llm_run --config configs/one_call_v2.toml --backend gemini|ollama --cases holdout --mode log-only|full --out results/b3-holdout
python -m ci_triage.evaluation.hybrid_run --backend gemini|ollama --mode log-only|full --out results/b3-holdout
python scripts/b3_analysis.py --results results/b3-holdout --report results/b3-analysis/b3-analysis.md
python -I results/b3-exploratory/b5_exploratory.py      # E1-E7, offline, reads the frozen files only
```

Sources: `results/b3-holdout/logs/*.meta.jsonl`, `results/b3-analysis/notes.md`.

**Versions.**

| component | version |
|---|---|
| Ollama server | 0.40.21 for all six Ollama runs (checked before and after each; the O4 and O5 records carry it on all 30 cases), auto-update off |
| local model | `qwen3.5:4b`, weights digest `d8b0f5e9760c`, GGUF Q4_K_M, 4.2B parameters |
| context window | 16,384 (agents), 8,192 (one-call) |
| hosted model | `gemini-3.5-flash-lite`; model_version "gemini-3.5-flash-lite" on every call of G4-G6 |
| configs | `agent_v2.toml` sha256 `f063c715a1ac9bc1`, `agent_v1.toml` `6923a11809bccb7e`, `one_call_v2.toml` `74f39cba5f5eb95e`; prompts `agent_v2.md` `0ff716dfec7507e1`, `agent_v1.md` `87b633e93edbc9bd`, `one_call_v2.md` `a9934294e8caff4f` |
| grader | v2.1 |
| environment | Windows 11 (Python's `platform` module records it as "Windows 10"); Intel64 Family 6 Model 186, 12 logical CPUs; 25,395,916,800 bytes of RAM; NVIDIA GeForce MX570 A, 2,048 MiB; Python 3.11.9; langgraph 1.2.17, langchain-core 1.7.6, google-genai 2.34.0, ollama client 0.6.3, pydantic 2.14.1. No lockfile: `pyproject.toml` pins only `langgraph==1.2.17`, and the installed versions are recorded in every agent record's `environment` field. |

Sources: `results/b3-holdout/logs/run-notes.md` (O4 checks, G4-G6), `docs/preregistration/phase-b-deviations.md`
(K2), `results/b3-holdout/logs/G1.log`, `G2.log` and `G3.log` (config and prompt hashes), and the
`environment` field of the agent records in `results/b3-holdout/agent_v2-ollama/cases.jsonl` (environment).

Each `cases.jsonl` record holds every model call (model_version, tokens, latency, retries), every tool call,
the bundle and the grades. Every figure on this page can be recomputed offline from them.

## 10. What I would change next time

1. **Keep the run plan and launch helpers in the repo, hashed before the first run.** This means
   `b3-plan.txt`, `b3_launch.py`, `b3_memwatch.py` and `audit_open.py`, so the procedure is part of the
   record and not only its output.
2. **Write a run-notes entry for every run, from the first one**, with the model_version check, retries and
   ledger count, and the commit that publishes each output.
3. **Keep the full call ledger.** Store every day, not only the current one, inside the frozen folder.
4. **Stop runners from printing scores during blinded runs.** Or route that output to a file that is not
   opened before the freeze.
5. **Settle the local server before the plan is sealed.** Pin the Ollama server version, disable the
   prompt cache or bound its memory, and turn off the Claude Code reaper. All of these were found during
   the runs.
6. **Define "seen" as what was rendered to the model, not which calls were made**, and test that
   definition on a full-mode case before sealing the analysis.
7. **Build flaky cases that look like real flakiness:** a failure on a commit that already passed, with no
   change, and more of them. The holdout's flaky cases all arrive with a test-code change, so they test the
   category definitions as much as the triage.
8. **Plan for power.** About 8 one-way discordant cases are needed for one primary test at this α. Either
   more cases per category, or fewer primary tests with a larger expected effect.
9. **Measure variance.** Run each LLM candidate several times, or with several seeds, on a subset, so
   one-run differences of one to three cases can be judged.
10. Commit a lockfile with every dependency pinned before the runs.
11. Have someone else label a sample of cases before sealing.
