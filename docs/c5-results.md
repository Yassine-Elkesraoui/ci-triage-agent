# C5 results: Claude Code with agent v2's tools and evidence

Graded on 2026-12-22 with grader v2.1, as `docs/c5-protocol.md` section 7 says (with deviations D1 and D2).
- **Inputs:** the frozen outputs `results/c5-claude-code/` (freeze `2714fa0`, kept byte-exact by `22a334a`).
  `scripts/c5_analysis.py` read 152 of their files, each checked against `MANIFEST.sha256`.
- **Agent v2's banked records and v2.1 grades:** `results/b3-holdout/`, loaded as B4 loaded them.
- **What changed:** no frozen file. No model was called.

The arm is named **Claude Code (Opus 5.5, agent v2's prompt)** in every table.

**Summary.**
- On the 30 holdout cases in log-only mode, Claude Code (Opus 5.5, agent v2's prompt) got the category right on
  25 of 30 cases, with both void cases scored wrong.
- Agent v2 on Gemini got 23 of 30 on the same cases.
- The discordant cases split 7 to 5: 7 only Claude Code got right, 5 only agent v2 got right.
- The one pre-registered test, an exact two-sided McNemar test, gives p = 0.774. That is **not significant** at α = 0.05.
- This is not evidence that there is no difference. With agent v2 at 23/30, only a 6–0 or 7–0 split could
  have reached significance.
- The sensitivity line S1 grades both void cases by their recorded answers. It gives 26/30 and a 7–4 split. It
  is reported after the primary and is not a second test.
- Everything after S1 is descriptive.
- The arm differs from agent v2 in model family, harness and reasoning budget, and it got three added texts
  that agent v2 did not get. Any difference is the brain and harness together.

## 1. Primary: category accuracy against agent v2 (Gemini, log-only)

Both void cases (`inj-073`, D1; `inj-084`, D2) are scored wrong, as the protocol stood when they ran. The test
is one exact two-sided McNemar test on the discordant cases (`mcnemar_exact`, `scripts/b3_analysis.py`), at
α = 0.05.

|  | agent v2 right | agent v2 wrong | total |
|---|---|---|---|
| Claude Code (Opus 5.5, agent v2's prompt) right | 18 | 7 | 25 |
| Claude Code (Opus 5.5, agent v2's prompt) wrong | 5 | 0 | 5 |
| total | 23 | 7 | 30 |

- Only Claude Code (Opus 5.5, agent v2's prompt) right (7): inj-066, inj-067, inj-068, inj-069, inj-080, inj-088, inj-089
- Only agent v2 right (5): inj-073, inj-081, inj-083, inj-084, inj-085
- Exact two-sided McNemar: b = 7, c = 5, p = 0.7744
- alpha = 0.05: not significant

The primary test is the only claim this report makes.

## 2. S1: both void cases graded by their recorded answers

This is the sensitivity line from D1 and D2, reported after the primary and not a second test.
- `inj-073` is graded by its repaired answer.
- `inj-084` is graded by its answer from CLI 2.1.356. Every other check on that case passed.

|  | agent v2 right | agent v2 wrong | total |
|---|---|---|---|
| Claude Code (Opus 5.5, agent v2's prompt) right | 19 | 7 | 26 |
| Claude Code (Opus 5.5, agent v2's prompt) wrong | 4 | 0 | 4 |
| total | 23 | 7 | 30 |

- Only Claude Code (Opus 5.5, agent v2's prompt) right (7): inj-066, inj-067, inj-068, inj-069, inj-080, inj-088, inj-089
- Only agent v2 right (4): inj-081, inj-083, inj-084, inj-085
- Exact two-sided McNemar on this split, for description only (not a second test): b = 7, c = 4, p = 0.5488

## 3. Descriptive (no tests, no significance claims)

### Accuracy, with Wilson 95% intervals, all 30 cases

| arm | category | 95% interval | suspect file | 95% interval |
|---|---|---|---|---|
| Claude Code (Opus 5.5, agent v2's prompt), primary | 25/30 (83.3%) | 66%-93% | 28/30 (93.3%) | 79%-98% |
| Claude Code (Opus 5.5, agent v2's prompt), S1 | 26/30 (86.7%) | 70%-95% | 30/30 (100.0%) | 89%-100% |
| agent v2, Gemini, log-only | 23/30 (76.7%) | 59%-88% | 22/30 (73.3%) | 56%-86% |
| hybrid v1, Gemini, log-only | 25/30 (83.3%) | 66%-93% | 13/30 (43.3%) | 27%-61% |
| one-call v2, Gemini, log-only | 25/30 (83.3%) | 66%-93% | 19/30 (63.3%) | 46%-78% |

Suspect-file accuracy is grader v2.1's localisation. In the primary line, the two void cases are scored wrong
here too.

### Discordant counts against hybrid v1 and one-call v2 (Gemini, log-only)

| pair | only Claude Code right | only the other right | Claude Code only | other only |
|---|---|---|---|---|
| Claude Code (Opus 5.5, agent v2's prompt) (primary) vs hybrid v1, Gemini, log-only | 5 | 5 | inj-066, inj-067, inj-068, inj-069, inj-080 | inj-073, inj-081, inj-083, inj-084, inj-085 |
| Claude Code (Opus 5.5, agent v2's prompt) (S1) vs hybrid v1, Gemini, log-only | 5 | 4 | inj-066, inj-067, inj-068, inj-069, inj-080 | inj-081, inj-083, inj-084, inj-085 |
| Claude Code (Opus 5.5, agent v2's prompt) (primary) vs one-call v2, Gemini, log-only | 5 | 5 | inj-066, inj-067, inj-068, inj-069, inj-070 | inj-073, inj-081, inj-083, inj-084, inj-085 |
| Claude Code (Opus 5.5, agent v2's prompt) (S1) vs one-call v2, Gemini, log-only | 5 | 4 | inj-066, inj-067, inj-068, inj-069, inj-070 | inj-081, inj-083, inj-084, inj-085 |

### The 28 cases that are neither void nor api_error

- Claude Code (Opus 5.5, agent v2's prompt): 25/28; agent v2: 21/28; only Claude Code right 7 (inj-066, inj-067, inj-068, inj-069, inj-080, inj-088, inj-089), only agent v2 right 3 (inj-081, inj-083, inj-085).

### Per category

Correct cases per labelled category (5 cases each):

| category | cases | Claude Code (Opus 5.5, agent v2's prompt), primary | S1 | agent v2 | hybrid v1 | one-call v2 |
|---|---|---|---|---|---|---|
| real_regression | 5 | 5 | 5 | 5 | 5 | 5 |
| flaky | 5 | 5 | 5 | 1 | 1 | 0 |
| dependency | 5 | 4 | 5 | 5 | 5 | 5 |
| environment | 5 | 5 | 5 | 4 | 4 | 5 |
| timeout | 5 | 1 | 1 | 5 | 5 | 5 |
| build | 5 | 5 | 5 | 3 | 5 | 5 |

Confusion, Claude Code (Opus 5.5, agent v2's prompt). Primary: the two void cases are under "none".

| true \ predicted | real_regression | flaky | dependency | environment | timeout | build | none |
|---|---|---|---|---|---|---|---|
| real_regression | 5 | 0 | 0 | 0 | 0 | 0 | 0 |
| flaky | 0 | 5 | 0 | 0 | 0 | 0 | 0 |
| dependency | 0 | 0 | 4 | 0 | 0 | 0 | 1 |
| environment | 0 | 0 | 0 | 5 | 0 | 0 | 0 |
| timeout | 2 | 0 | 0 | 1 | 1 | 0 | 1 |
| build | 0 | 0 | 0 | 0 | 0 | 5 | 0 |

Confusion, agent v2, Gemini, log-only:

| true \ predicted | real_regression | flaky | dependency | environment | timeout | build | none |
|---|---|---|---|---|---|---|---|
| real_regression | 5 | 0 | 0 | 0 | 0 | 0 | 0 |
| flaky | 4 | 1 | 0 | 0 | 0 | 0 | 0 |
| dependency | 0 | 0 | 5 | 0 | 0 | 0 | 0 |
| environment | 1 | 0 | 0 | 4 | 0 | 0 | 0 |
| timeout | 0 | 0 | 0 | 0 | 5 | 0 | 0 |
| build | 0 | 0 | 0 | 2 | 0 | 3 | 0 |

### The grader's other figures (grader v2.1)

These are the summary figures (`evaluation.metrics.summarise`) over all 30 cases:
- fix match is over the 21 restore-type cases;
- "evidence grounded" counts cases with at least one quote, every quote grounded;
- quote rules are counted per quote.

| arm | fix match (restore-type) | evidence grounded (cases) | quotes grounded | quote rules followed | step | job | action | Brier |
|---|---|---|---|---|---|---|---|---|
| Claude Code (Opus 5.5, agent v2's prompt), primary | 38% exact / 10% partial (of 21) | 93% | 100% of 108 | 108 of 108 (none) | 93% | 93% | 83% | 0.071 |
| Claude Code (Opus 5.5, agent v2's prompt), S1 | 38% exact / 14% partial (of 21) | 100% | 100% of 116 | 116 of 116 (none) | 100% | 100% | 87% | 0.094 |
| agent v2, Gemini, log-only | 19% exact / 5% partial (of 21) | 93% | 97% of 70 | 66 of 70 (line_number_prefix 3, ellipsis 1) | 100% | 100% | 77% | 0.234 |
| hybrid v1, Gemini, log-only | 5% exact / 5% partial (of 21) | 100% | 100% of 77 | 74 of 77 (line_number_prefix 3) | 100% | 100% | 83% | 0.180 |
| one-call v2, Gemini, log-only | 5% exact / 10% partial (of 21) | 97% | 99% of 69 | 67 of 69 (wrong_source 1, history_not_name 1) | 100% | 100% | 83% | 0.164 |

### Cost per case and in total

**Claude Code (Opus 5.5, agent v2's prompt).** These figures come from the request log, through each case's
checks file:
- **Turns:** the model requests that reached the model, the answer turn and the repair included.
- **Tool calls:** the server's calls other than submissions.
- **Misnamed calls (D1):** counted separately, from check 1 over the frozen transcripts and request log.
- **Thinking tokens:** `output_tokens_details.thinking_tokens`, which are part of output.
- **Time:** the sessions' wall time.

| case | turns | tool calls | submissions | misnamed calls | input (uncached) | cache write | cache read | output | thinking (in output) | time (s) |
|---|---|---|---|---|---|---|---|---|---|---|
| inj-061 | 3 | 4 | 1 | 0 | 6 | 4851 | 16528 | 1000 | 53 | 15.2 |
| inj-062 | 4 | 6 | 1 | 0 | 8 | 8268 | 25611 | 1282 | 131 | 18.9 |
| inj-063 | 4 | 5 | 1 | 0 | 8 | 5194 | 24688 | 979 | 0 | 16.6 |
| inj-064 | 2 | 2 | 1 | 0 | 4 | 4524 | 8829 | 951 | 67 | 13.2 |
| inj-065 | 3 | 4 | 1 | 0 | 6 | 5061 | 16003 | 1301 | 110 | 17.5 |
| inj-066 | 2 | 2 | 1 | 0 | 4 | 3922 | 8732 | 941 | 99 | 13.5 |
| inj-067 | 2 | 2 | 1 | 0 | 4 | 3307 | 8733 | 1040 | 42 | 14.5 |
| inj-068 | 2 | 1 | 1 | 0 | 4 | 3520 | 8734 | 942 | 108 | 13.6 |
| inj-069 | 2 | 2 | 1 | 0 | 4 | 3874 | 8745 | 938 | 62 | 13.5 |
| inj-070 | 2 | 2 | 1 | 0 | 4 | 4369 | 9552 | 1697 | 746 | 20.5 |
| inj-071 | 2 | 1 | 1 | 0 | 4 | 4059 | 8746 | 718 | 74 | 12.1 |
| inj-072 | 2 | 2 | 1 | 0 | 4 | 4370 | 8645 | 1046 | 329 | 15.3 |
| inj-073 | 5 | 3 | 1 | 1 | 12 | 10984 | 26893 | 2440 | 534 | 33.0 |
| inj-074 | 3 | 3 | 1 | 0 | 6 | 6814 | 15010 | 945 | 71 | 18.5 |
| inj-075 | 3 | 3 | 1 | 0 | 6 | 2906 | 14765 | 1356 | 267 | 20.4 |
| inj-076 | 3 | 3 | 1 | 0 | 6 | 3298 | 14492 | 1044 | 75 | 20.4 |
| inj-077 | 3 | 3 | 1 | 0 | 6 | 2418 | 14028 | 872 | 86 | 16.6 |
| inj-078 | 1 | 0 | 1 | 0 | 2 | 1453 | 3459 | 621 | 55 | 12.4 |
| inj-079 | 2 | 1 | 1 | 0 | 4 | 2745 | 8366 | 781 | 46 | 15.6 |
| inj-080 | 3 | 3 | 1 | 0 | 6 | 3207 | 14795 | 838 | 86 | 17.9 |
| inj-081 | 4 | 5 | 1 | 0 | 8 | 5471 | 23349 | 1311 | 204 | 22.9 |
| inj-082 | 3 | 3 | 1 | 0 | 6 | 3667 | 15179 | 1382 | 273 | 19.2 |
| inj-083 | 4 | 3 | 1 | 0 | 8 | 4085 | 20020 | 1390 | 361 | 19.9 |
| inj-084 | 3 | 4 | 1 | 0 | 6 | 4748 | 14769 | 1171 | 182 | 17.6 |
| inj-085 | 4 | 5 | 1 | 0 | 8 | 6292 | 24712 | 1354 | 243 | 20.5 |
| inj-086 | 2 | 1 | 1 | 0 | 4 | 3107 | 8798 | 695 | 43 | 11.4 |
| inj-087 | 2 | 1 | 1 | 0 | 4 | 2657 | 8514 | 722 | 0 | 11.7 |
| inj-088 | 2 | 1 | 1 | 0 | 4 | 2653 | 8504 | 706 | 0 | 11.9 |
| inj-089 | 2 | 2 | 1 | 0 | 4 | 3875 | 8829 | 751 | 46 | 12.1 |
| inj-090 | 2 | 1 | 1 | 0 | 4 | 3087 | 8804 | 655 | 0 | 11.8 |
| total | 81 | 78 | 30 | 1 | 164 | 128786 | 406832 | 31869 | 4393 | 498.2 |
| mean / case | 2.70 | 2.60 | 1.00 | 0.03 | 5 | 4293 | 13561 | 1062 | 146 | 16.6 |

**Agent v2, Gemini, log-only.** From its banked records: turns used, its own tool calls (no submissions), its
model calls, and tokens as its records hold them.

|  | turns | own tool calls | model calls | tokens in | tokens out | thinking tokens | time (s) |
|---|---|---|---|---|---|---|---|
| total | 126 | 96 | 130 | 645758 | 12136 | not recorded | 793.9 |
| mean / case | 4.20 | 3.20 | 4.33 | 21525 | 405 | not recorded | 26.5 |

Tokens come from different tokenizers and are not compared as equal units.

Tokenizers differ across model families. These are raw figures, and no cross-family token ratio is given.

## 4. Stated differences

**D1 (2026-12-22): check 1 and misnamed calls.**
- **What happened:** on `inj-073`, search turn 3, the model called `submit_diagnosis` by its bare name.
  - Agent v2's prompt names the tools without the prefix, and Claude Code offers only `mcp__triage__*` names.
  - Claude Code refused the call before anything ran: "No such tool available".
  - The model then answered with the prefixed tool after agent v2's repair message.
- **The rule before D1:** that call voided the case.
- **The rule after D1:** a refused call to the bare name of one of the server's 7 tools, absent from the call
  log, is a misnamed call. It is reported and counted in the cost, not a void. Any other call outside the
  server still voids.
- **Decided** before any answer was read or graded.
- **`inj-073`** stays void in the primary.
- **Check 1 under D1, run on all 30 cases:** every case passes. The one misnamed call is `inj-073`'s
  (`submit_diagnosis`, turn 3).
- **D1 harness commit:** `baafad8`.

**D2 (2026-12-22): the CLI updated during the run.**
- **What happened:** this interactive Claude Code session's own updater replaced the CLI with 2.1.356 at 18:58
  UTC, between `inj-083` and `inj-084`. `DISABLE_AUTOUPDATER=1` applied only to the child sessions.
- **`inj-084`** ran on 2.1.356. Its billing-header line differed from the 2.1.355 template, so check 3 voided
  it. It was not rerun.
- **The pinned copy:** `inj-085` to `inj-090` ran on a pinned copy of 2.1.355 (`C:\c5-cli\claude-2.1.355.exe`,
  SHA-256 `c00fd28083c4f6156959eab0e4fa419bd8d4a66604368fdec09aad74e8c653e0`), through `--claude`. No harness
  code changed.
- **CLI version per case:** 29 cases on 2.1.355, `inj-084` on 2.1.356.

**The fixed added texts.** Claude Code adds three texts to every model request (protocol section 3, "What
Claude Code adds"):
- the billing-header line;
- the identity line ("You are a Claude agent, built on Anthropic's Claude Agent SDK.");
- the "# Environment" message. It tells the model a random working folder, the platform, shell and OS version,
  its own model id and knowledge cutoff, and the date.

Agent v2 got none of these. Check 3 confirmed them against their fixed templates on every case (on `inj-084`
the billing line differed, as D2 says).

**The reasoning budget.**
- **Claude Code:** it ran as it does by default, with no cap: `max_tokens` 128,000, adaptive thinking, effort
  `high`.
- **Agent v2:** it had 1,536 output tokens per call, with thinking at `minimal` (Gemini).
- **Thinking tokens:** they are in the cost table for Claude Code. Agent v2's records do not hold them.

**The run.**
- All 30 cases ran on 2026-12-22, from 18:28 to 19:11 UTC, in three segments (the two stops were for D1 and
  D2).
- There were no usage pauses, no cut-off attempts and no API errors.
- Every case's bundle had the SHA-256 of agent v2's banked record before its session started.

## 5. Limits (from the protocol, section 8)

- **One run per case.** Claude Code's sampling is not seeded and cannot be set to temperature 0 from the CLI,
  so a rerun could differ. Agent v2 ran at temperature 0 with seed 42. There is no estimate of run-to-run
  variance.
- **The reasoning budget differs** (section 4 above).
- **What Claude Code adds:** the three fixed texts, including the environment details and the date.
- **A different model family, in a different harness.** `claude-opus-5-5` at high effort ran against
  `gemini-3.5-flash-lite` at minimal thinking: a different, more capable model tier that reasons before it
  answers.
  - Matched: the tools, evidence, task text, answer schema and turn limit.
  - Not matched: the model and the harness. That covers Claude Code's request format, its tool-name prefix (the
    cause of D1), the text it adds, and the context it does not limit.
  - So a difference is the brain and harness together, not the brain alone.
- **The holdout was already used.** Phase B evaluated, analysed and published these 30 cases, and they shaped
  phase C.
  - The lab repository was created on 2026-09-22. Its v1.1 holdout cases were committed on 2026-12-05
    (`eaafe72`).
  - The model's stated knowledge cutoff is June 2026, so on that statement it cannot have trained on them.
  - The labels and `injections/` stay unreachable through the server.
- **30 cases, low power.** With agent v2 at 23/30, Claude Code could win at most 7 discordant cases. p < 0.05
  needed 6–0 or 7–0. A non-significant result is likely, and it is not evidence of no difference.
- **Plan limits and dates.** None were hit. All cases ran on one date, 2026-12-22.
- **Two void cases.** They come from the harness (D1, D2), not from the evidence. The primary scores both as
  wrong. S1 shows the figures with their recorded answers.

## 6. Exploratory (post hoc, not pre-registered)

This section was added on 2026-12-22, after the grades above had been seen.
- It describes what the frozen transcripts, answers and call logs show, beside phase B's banked records. Agent
  v2's tool outputs come from an offline replay of its recorded calls.
- It makes no claim of cause, has no test, and changes no figure above. No model was called, and no frozen file
  changed.

### E1. Confusion (true category × predicted), log-only

**Claude Code (Opus 5.5, agent v2's prompt), primary**

| true \ predicted | real_regression | flaky | dependency | environment | timeout | build | none |
|---|---|---|---|---|---|---|---|
| real_regression | 5 | 0 | 0 | 0 | 0 | 0 | 0 |
| flaky | 0 | 5 | 0 | 0 | 0 | 0 | 0 |
| dependency | 0 | 0 | 4 | 0 | 0 | 0 | 1 |
| environment | 0 | 0 | 0 | 5 | 0 | 0 | 0 |
| timeout | 2 | 0 | 0 | 1 | 1 | 0 | 1 |
| build | 0 | 0 | 0 | 0 | 0 | 5 | 0 |

False flaky calls: 0 (-); false timeout calls: 0 (-).

**agent v2, Gemini, log-only**

| true \ predicted | real_regression | flaky | dependency | environment | timeout | build | none |
|---|---|---|---|---|---|---|---|
| real_regression | 5 | 0 | 0 | 0 | 0 | 0 | 0 |
| flaky | 4 | 1 | 0 | 0 | 0 | 0 | 0 |
| dependency | 0 | 0 | 5 | 0 | 0 | 0 | 0 |
| environment | 1 | 0 | 0 | 4 | 0 | 0 | 0 |
| timeout | 0 | 0 | 0 | 0 | 5 | 0 | 0 |
| build | 0 | 0 | 0 | 2 | 0 | 3 | 0 |

False flaky calls: 0 (-); false timeout calls: 0 (-).

**hybrid v1, Gemini, log-only**

| true \ predicted | real_regression | flaky | dependency | environment | timeout | build | none |
|---|---|---|---|---|---|---|---|
| real_regression | 5 | 0 | 0 | 0 | 0 | 0 | 0 |
| flaky | 4 | 1 | 0 | 0 | 0 | 0 | 0 |
| dependency | 0 | 0 | 5 | 0 | 0 | 0 | 0 |
| environment | 1 | 0 | 0 | 4 | 0 | 0 | 0 |
| timeout | 0 | 0 | 0 | 0 | 5 | 0 | 0 |
| build | 0 | 0 | 0 | 0 | 0 | 5 | 0 |

False flaky calls: 0 (-); false timeout calls: 0 (-).

**one-call v2, Gemini, log-only**

| true \ predicted | real_regression | flaky | dependency | environment | timeout | build | none |
|---|---|---|---|---|---|---|---|
| real_regression | 5 | 0 | 0 | 0 | 0 | 0 | 0 |
| flaky | 5 | 0 | 0 | 0 | 0 | 0 | 0 |
| dependency | 0 | 0 | 5 | 0 | 0 | 0 | 0 |
| environment | 0 | 0 | 0 | 5 | 0 | 0 | 0 |
| timeout | 0 | 0 | 0 | 0 | 5 | 0 | 0 |
| build | 0 | 0 | 0 | 0 | 0 | 5 | 0 |

False flaky calls: 0 (-); false timeout calls: 0 (-).

No arm called a case flaky or timeout that was not.

### E2. The five flaky cases (inj-066 to inj-070)

**What the evidence held** (phase B's E7 for the bundle and the reruns):
- **The bundle** shows the run and its jobs with step durations, the failure block, and the workflow file,
  whose `timeout-minutes: 3` is the only "timeout" in it.
  - Signs of nondeterminism in it: `asyncio` in inj-066 and inj-067, and the `Pacific/Auckland` assertion in
    inj-070.
  - inj-068 and inj-069 have none.
- **Passing same-commit reruns** exist only for inj-068 and inj-070. A `list_runs` output showed one only on
  inj-070, to both arms.
- **The test file** held a nondeterministic construct in all five cases:
  - inj-066: random sleeps collected with `asyncio.as_completed`;
  - inj-067: random sleeps with `asyncio.wait(..., FIRST_COMPLETED)`;
  - inj-068: `min(uploads)` over `uuid4()` keys, taken as upload order;
  - inj-069: `max(drafts)` over `uuid4()` keys, taken as "newer drafts get larger ids";
  - inj-070: `date.today()` against `Pacific/Auckland`.

**Claude Code (Opus 5.5, agent v2's prompt): flaky on 5/5, 2 turns each.**
- It read the test file in every case, and called `list_runs` (limit 10) on all but inj-068.
- Each answer quoted the file's nondeterministic lines, plus the failure line.
- Each root cause calls the test nondeterministic:
  - inj-066: completion order;
  - inj-067: a race;
  - inj-068 and inj-069: `uuid4` values are random;
  - inj-070: the UTC/Auckland date window, with a passing run of the same commit.

**Agent v2 (Gemini, log-only): flaky on 1/5 (inj-070), real_regression with confidence 1.0 on inj-066 to
inj-069; 6, 2, 3, 3 and 4 turns.**
- It also read the test file in every case, and called `list_runs` (limit 5) on inj-066 and inj-070.
- Its quotes are the failure lines.
  - On inj-069 it also quoted the `uuid4` lines.
  - On inj-067 it also quoted, from the log, the call `asyncio.run(first_result())`.
- Its inj-067 root cause describes the race ("the short summary task finished first sometimes") and still gives
  real_regression.

**inj-069** (no passing rerun, no sign in the bundle).
- The bundle holds the run and jobs, the failure block (a pydantic `ValidationError`: the question `'?'` is
  shorter than 3 characters) and the workflow file.
- Both arms fetched `tests/test_behaviour.py` and quoted the same lines:
  `drafts = {uuid4(): "?"}` / `drafts[uuid4()] = "What is RAG?"` / `# The newest draft is the one sent, and
  newer drafts get larger ids.`
- Claude Code's root cause: `uuid4` values are random, so `max(drafts)` picks the `'?'` draft about half the
  time, and the schema rightly rejects it.
- Agent v2's root cause: the test sends `"?"`, which violates the schema's `min_length=3`.

### E3. The timeout misses (inj-081, inj-083, inj-085, and inj-084's recorded answer)

The request named inj-073's recorded answer. inj-073 is a dependency case, and its recorded answer is right
(S1). The fourth timeout miss is inj-084, void in the primary, whose recorded answer is real_regression. So E3
covers inj-084. inj-082, the timeout case Claude Code got right, is given for reference.

**What the bundle held, in all five timeout cases:**
- a failure block of kind `timeout`, with the line `##[error]The action 'Run smoke tests' has timed out after 3
  minutes.`;
- the step "Run smoke tests" failed after 190 to 193 s;
- the workflow's `timeout-minutes: 3`.

| case | Claude Code: predicted, turns | its calls | timeout lines it cited | agent v2: predicted, turns | timeout lines agent v2 cited |
|---|---|---|---|---|---|
| inj-081 | real_regression, 4 | `get_file` ×4 (tests, `api/main.py`, also at an earlier ref), `list_runs` | the timed-out line, "Terminate orphan process" | timeout, 5 | the timed-out line, `timeout-minutes: 3` |
| inj-083 | environment, 4 | `list_runs`, `get_file` (workflow at a ref), `get_job_log` | the timed-out line | timeout, 4 | the timed-out line, `timeout-minutes: 3` (in a workflow quote) |
| inj-085 | real_regression, 4 | `get_file` ×4 (tests, `chunking_service.py`, also at an earlier ref), `list_runs` | the timed-out line, "Terminate orphan process" | timeout, 8 | the timed-out line, "Terminate orphan process" |
| inj-084 (recorded) | real_regression, 3 | `get_file` ×3 (tests, `api/main.py`, `tests`), `list_runs` | the timed-out line | timeout, 6 | the timed-out line, `timeout-minutes: 3` |
| inj-082 (right) | timeout, 3 | `get_file` ×2, `list_runs` | the timed-out line, `timeout-minutes: 3`, "Terminate orphan process" | timeout, 3 | the timed-out line |

**Claude Code on the four misses:**
- It cited the timed-out line in every one.
- It cited `timeout-minutes: 3` in none, and no job or step duration and no cancellation line in any. Agent v2
  cited no duration or cancellation line either.
- Each root cause names a construct in the code or workflow that would make the step hang, and gives that
  construct's category:
  - inj-081: a non-reentrant lock taken twice;
  - inj-083: the smoke step polls `/health`, but no step starts the server (environment);
  - inj-085: a regex with a nested quantifier that backtracks;
  - inj-084: `read_root` retrying `importlib.metadata.version` forever.
- On inj-081, its `list_runs` output included the case's passing same-commit rerun.

**Agent v2:**
- It read the workflow file and the job log or failure block, and `get_jobs` too on inj-081, inj-084 and
  inj-085.
- Its root causes say the step exceeded its 3-minute limit. inj-085 adds "likely due to a hanging test".

### E4. The four timeout misses beside the injected change

**What the lab records:** each injection's own record (`lab/injections/specs/<case>.json`: its description,
its family and its target file). The lab labels all four `timeout`. In each record, `expected_failing_tests`
is empty, and the notes say the step is killed at 3 minutes.

**What Claude Code gave:** its root cause and suspect file are from its recorded answer.

| case | the injection (lab record) | target file | Claude Code: category, root cause (short) | suspect file | mechanism matches | file matches |
|---|---|---|---|---|---|---|
| inj-081 | "/health takes the metadata lock and then calls read_root, which takes it again" (a deadlock) | `api/main.py` | real_regression: the /health handler takes the non-reentrant `_metadata_lock`, then calls `read_root()`, which takes it again | `api/main.py` | yes | yes |
| inj-083 | "smoke step waits for an API on 127.0.0.1:8000 that nothing starts" (polling for a local service that never starts) | `.github/workflows/ci.yml` | environment: the step polls `/health`, and no step starts the API server | `.github/workflows/ci.yml` | yes | yes |
| inj-084 | "GET / retries reading package metadata that does not exist, with no limit" (an unbounded retry loop) | `api/main.py` | real_regression: `read_root` loops forever, retrying `importlib.metadata.version("rag-chatbot-platform")` | `api/main.py` | yes | yes |
| inj-085 | "chunk() checks every chunk against a backtracking sentence-end regex" (an algorithmic slowdown) | `api/services/chunking_service.py` | real_regression: a new check whose regex `(?:\w+\s?)+[.!?]$` backtracks | `api/services/chunking_service.py` | yes | yes |

**Agent v2's prompt** (`prompts/agent_v2.md`) defines the categories it was asked to choose between as follows
(verbatim):
- "real_regression: A code change broke behaviour the tests assert. The fix is in the changed code."
- "timeout: The job exceeded its time limit rather than failing an assertion."
- "environment: Config or environment is wrong (env vars, pytest config, missing files). Code is correct."
- "In real_regression, "code" means the application's own source code; build files, dependency pins,
  test-runner configuration and the workflow belong to their own categories."

On all four cases, the mechanism and the file Claude Code named match the injected change, and the category it
chose is not the lab's `timeout`.

### E5. A post-hoc composite: rules v1, then Claude Code (a hypothesis for a future holdout, not a result)

This composite was chosen after seeing E1. Claude Code missed timeout cases, which rules v1 decides, and got
the flaky cases right, which rules v1 leaves to its fallback.
- It cannot be tested on this holdout, which shaped it. It would need a fresh holdout.
- It is not a C5 result. No figure above changes.

**How it is built.** The same way B4 built hybrid v1 from agent v2's answers (`combine_hybrid`,
`predictors.hybrid.rules_decide`), from banked and frozen records only:
- rules v1's banked log-only answer where its rules decide;
- Claude Code's recorded answer where rules v1 falls back (rule 7).

| | category | suspect file | decided by rules v1 | decided by the fallback |
|---|---|---|---|---|
| composite: rules v1, then Claude Code's recorded answers | 30/30 | 16/30 | 14 (rules 2, 3, 4; 14/14 right) | 16 (Claude Code, 16/16 right) |
| the same, with void inj-073 scored wrong | 29/30 | 15/30 | 14 | 16 |
| hybrid v1, Gemini, log-only (rules v1, then agent v2) | 25/30 | 13/30 | 14 | 16 (agent v2, 11/16 right) |

**What the table rests on:**
- **The 14 rule-decided cases** are the same in both: inj-071, inj-072, inj-074, inj-075, inj-081 to inj-090.
  They include all five timeout cases and void inj-084.
- **The 16 fallback cases** are inj-061 to inj-070, inj-073 and inj-076 to inj-080.
- **The two differ** on 5 cases: inj-066 to inj-069 and inj-080. The composite is right and hybrid v1 is not.
- **Suspect files:** rules v1 names no suspect file in log-only mode (0/14). The composite's suspect files all
  come from the fallback.

## Reproducing

```text
python scripts/c5_analysis.py   # reads results/c5-claude-code through its manifest; writes results/c5-analysis/
```

The graded cases (`graded.jsonl`), the full tables and a JSON record are written to `results/c5-analysis/`,
which is gitignored. No C5 figure is pooled with phase A or phase B, or revises one.
