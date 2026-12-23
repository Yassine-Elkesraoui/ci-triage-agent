# Phase C: live CI triage and a Claude Code comparison

This page is built only from committed files and from the service's local records. No model was called and no
predictor was run for it. Its sources:
- `docs/phase-c-plan.md`: the plan, written before any phase C code, and its decisions 1 to 19;
- `reports/c1-parity.md`: the live vs replay parity check (C1);
- `docs/c2a-service.md` and `docs/c2-live-demo.md`: the webhook service and the two live demos (C2);
- `docs/c3-mcp.md`: the MCP server (C3);
- `docs/c4-ops.md`: lockfiles, Docker, tracing and regression tests (C4);
- `docs/c5-protocol.md` and `docs/c5-results.md`: the Claude Code comparison, its protocol, deviations and
  results (C5);
- the service's records in `live-records/` (gitignored), for the live figures in section 3.

Each file is named where it is used. **No live or C5 figure is pooled with phase A or phase B, and none revises
a phase B figure.** Phase B's figures are quoted from `reports/b5-summary.md` only to say what was compared.

## 1. Summary

Phase C ran the phase B design on real GitHub Actions failures, served it over MCP, packaged it, and compared it
with Claude Code on the phase B holdout.

- **Live triage works end to end, on two demos.** The webhook service took GitHub's `workflow_run` event for
  each demo, triaged the failed run with hybrid v1 in log-only mode, and posted a comment on its pull request.
  - Demo 2 needed no manual step after the push.
  - Demo 1 needed one: a re-run of the job after its first attempt hit a 401.
  - Demo 1 was decided by the rules with no model call (3.9 s).
  - Demo 2 was decided by agent v2 on Gemini after the rules fell back (2 model calls, 6,080 / 378 tokens,
    25.3 s).
  - Two demos built by me are not a sample, and no accuracy is claimed from them.
- **What went wrong live.**
  - Demo 1's first attempt got HTTP 401: GitHub refused the read token. Nothing was posted. The token was
    replaced and the job re-run.
  - Demo 2's repair call got one 503 and was retried.
  - Before the demos, a dry run's suggested fix edited a test to match a regression. The live comment now
    hides the suggested fix by default (plan decision 7).
- **The same tools and replay are served over MCP** (C3), in a Docker image with locked dependencies and one
  trace per triage (C4). CI runs offline and is green.
- **C5: Claude Code (Opus 5.5, agent v2's prompt) against agent v2 (Gemini).** The comparison used the 30
  holdout cases in log-only mode, with agent v2's tools, evidence, task text, answer schema and turn limit.
  - **Primary (the one pre-registered test):** category right on 25/30 against 23/30. The discordant cases
    split 7 to 5. Exact two-sided McNemar p = 0.774, **not significant** at α = 0.05. With agent v2 at 23/30,
    only a 6–0 or 7–0 split could have been significant, so this is not evidence of no difference.
  - **S1** (both void cases graded by their recorded answers, not a second test): 26/30, split 7 to 4.
  - **Descriptive:** suspect file right on 28/30 against 22/30. All 5 flaky cases right against 1. 1 of the
    5 timeout cases right against 5.
  - **Post hoc (E1–E5):** on the four timeout misses, Claude Code named the injected mechanism and file and
    chose that mechanism's category over `timeout`. A composite of rules v1 then Claude Code scores 30/30 on
    this holdout, but it was chosen after seeing these results. It is a hypothesis for a fresh holdout, not a
    result.
  - The arm differs from agent v2 in model family, harness and reasoning budget together, so no difference is
    the model alone.

## 2. What phase C built

Each step had one success check in the plan (`docs/phase-c-plan.md`, "Steps"). C3, C4 and C5 were redefined
before their code (decisions 9, 13 and 17 to 19).

| step | what | success check, and its result | commits |
|---|---|---|---|
| C1 | **Live GitHub source.** `GitHubSource` over the REST API with the read-only token, the same interface as the replay, and the replay's path blocks. Pagination, timeouts, retries on 5xx, rate limits and the job-log redirect, tested offline on recorded responses. | For 6 lab v1.1 cases, one per category, every tool gave identical output live and in replay, or a difference listed and explained. **Met**: 260 comparisons, 81 differences, all expected; the log-only bundle and the rules v1 diagnosis were identical on all 6 (`reports/c1-parity.md`). | `daefda1`, `1bedff4` |
| C2 | **Decisions, then the webhook service (C2a).** It verifies GitHub's signature, takes failed `workflow_run` events for watched repositories, and triages each in the background with the live source and hybrid v1, log-only. It writes one local record per run, and prints the comment (dry run, the default) or posts it. | The decisions were committed before any C2 code (`c448371`). The offline tests pass in CI. **Met**: one signed payload for a real failed lab run gave a record and a printed comment on 2026-12-17, with nothing posted. Then the two live demos (section 3). | `c448371`, `567dd79`, `a02ed05`, `1f26a78`, `ab807a0`, `5b2e007`, `db9a3c5` |
| C3 | **MCP server.** `python -m ci_triage.mcpserver` over stdio (`mcp==2.4.0`). It serves agent v2's six log-only tools with their limits, plus `diagnose_run` (hybrid v1, nothing posted), from `--source live` or `--source replay --case inj-0NN`. | Offline MCP tests pass in CI. **Met**: on 2026-12-21, one manual `diagnose_run` through Claude Code on the demo 2 run gave the service's diagnosis, tokens and tool calls (`docs/c3-mcp.md`). | `cc4420c` |
| C4 | **Packaging, tracing and regression tests.** Two hashed lockfiles at phase B's versions, a non-root Docker image and compose file with no secret in the image, OpenTelemetry tracing (one trace per triage), and offline regression tests against banked outputs. | **Met**: CI installs from the lock and passes the regression tests (rules v1 on all 90 cases in both modes; hybrid v1 on six holdout cases on recorded Gemini answers). The image builds, compose answers `/health`, and one triage in the container gave one 17-span trace (`docs/c4-ops.md`). | `b8fd70e`, `d4e2e48`, `3d42555` |
| C5 | **Claude Code comparison.** Headless Claude Code, one fresh isolated session per holdout case, with only the C3 server (replay, `--no-diagnose`) and agent v2's task text, bundle, answer schema and turn limit. | **Met**: the protocol was committed before any run. All 30 cases ran, were checked, and were frozen with a manifest before any was graded. They were then graded with grader v2.1 as the protocol says (section 4). | `9f65608` to `78f99bd` (section 5) |
| C6 | This report and the README. | The live and C5 results are in their own sections and tables, not pooled with phase A or B. See limitation 1 for the live labels. | this commit |

## 3. Live operation

### What ran live

The two demos are the live cases (plan decisions 8 and 17). Each was a branch from the lab's `main`, with a
neutral commit message, opened as a pull request into `main`. Both PRs were closed unmerged, and nothing was
merged into the lab's `main` (`docs/c2-live-demo.md`, with screenshots of
[demo 1's](../docs/img/demo-1-comment.png) and [demo 2's](../docs/img/demo-2-comment.png) posted comments).

| | demo 1, attempt 1 | demo 1, attempt 2 | demo 2 |
|---|---|---|---|
| what the commit changed | `requirements.txt` includes a file that does not exist | the same run, re-run | `api/main.py` no longer registers a router |
| received (UTC) | 2026-12-20 23:20:11 | 2026-12-20 23:51:46 | 2026-12-21 19:20:14 |
| status | `github_error` (HTTP 401) | `ok` | `ok` |
| decided by | — | rules v1, rule 4 | agent v2 on `gemini-3.5-flash-lite`, after rule 7 |
| diagnosis | none | `dependency`, `fix_dependency` | `real_regression`, `fix_code`, suspect file `tests/test_app.py` |
| model calls (attempts) | 0 (0) | 0 (0) | 2 (3): one turn, one repair; the repair hit one 503 |
| tokens in / out | 0 / 0 | 0 / 0 | 6,080 / 378 |
| tool calls, GitHub requests | 0, 1 | 5, 6 | 9, 10 |
| wall time | 0.67 s | 3.9 s | 25.3 s |
| comment | not posted | [posted on PR #1](https://github.com/Yassine-Elkesraoui/ci-triage-lab/pull/1#issuecomment-7897035396) | [posted on PR #2](https://github.com/Yassine-Elkesraoui/ci-triage-lab/pull/2#issuecomment-7923734743) |

**Live total, both demos and the failed attempt:** 2 model calls (3 attempts), 6,080 input and 378 output
tokens, 17 GitHub requests and 29.9 s of triage time. Both comments were posted to their PR, so the commit
fallback was never used.

**Other live triages (checks, not demos).** These read real lab runs from GitHub and are reported only for cost.
- **The C2a dry run, 2026-12-17.** Run `45670616233`, which is holdout case `inj-061`'s run. Agent v2 decided
  after rule 7: 4 model calls (4 attempts), 17,517 / 268 tokens, 13 GitHub requests, 29.6 s. The comment was
  printed, not posted.
- **C3's manual `diagnose_run` through Claude Code, 2026-12-21,** on the demo 2 run: 2 model calls (2
  attempts), 6,080 / 378 tokens, 10 GitHub requests, 18.5 s, nothing posted.
- **C4's triage in the container, 2026-12-22,** on the demo 2 run: 2 model calls (3 attempts), 6,080 / 378
  tokens, 10 GitHub requests, 25.5 s, nothing posted.

### What went wrong

1. **HTTP 401 on demo 1, attempt 1.**
   - What happened: the first GitHub read, `GET /repos/…/actions/runs/50693829698`, got 401. GitHub refused the
     read token as a credential.
   - What the service did: it recorded `github_error` with no diagnosis and 0 model calls. It posted nothing and
     stopped after 1 request.
   - The fix: the token was replaced, the service restarted, and the failed job re-run on PR #1, which made
     attempt 2. Records are keyed by run and attempt, so attempt 1's record was kept.
2. **A 503 on demo 2's repair call.** Gemini answered "UNAVAILABLE … high demand" once, and the frozen retry
   policy retried it. The comment counts "2 model calls (3 attempts)".
3. **A wrong suggested fix in the dry run, before any comment was posted.**
   - The case: on `inj-061`'s run the injection renamed a response field in `api/main.py` (`status` to `state`).
   - The answer: agent v2 named `tests/test_app.py` as the suspect file. Its suggested fix,
     `assert body["state"] == "running"`, edits the test to accept the broken app.
   - The comment printed at 16:59 UTC showed that fix as a plain line.
   - What followed the same day:
     - `1f26a78` moved the suspect file, action and fix into an "Unverified suggestions" section, with a
       warning whenever the suggestion changes a test.
     - `ab807a0` hid the fix by default. The recorded reason is phase B's figure: on the holdout, hybrid v1's
       fix was exact in 1 of 21 scorable cases (decision 7).
   - The record still stores the fix.
4. **Weak points in the posted comments** (not failures of the run; `docs/c2-live-demo.md`, follow-ups).
   - Demo 1: two of the three evidence quotes are GitHub log markers (`##[error]Process completed with exit
     code 1.`, `##[endgroup]`). The root cause is the rule's generic sentence, although the first quote states
     the real error.
   - Demo 2: the suspect file is the failing test, not `api/main.py`, where the change was. The test-file
     warning was shown.

### The comment design

The comment (`docs/c2a-service.md`, `docs/c2-live-demo.md`) separates what phase B validated from what it did
not:
- **First, the validated parts:** category, failing step and job, root cause, and evidence quotes. Each quote is
  checked to appear verbatim in what the triager read from GitHub.
- **"Unverified suggestions":** the suspect file (13/30 right for hybrid v1 on the phase B holdout) and the
  recommended action.
  - There is a warning when the suggestion changes a test.
  - There is no fix, with a line saying why.
- **The footer:**
  - who decided (rules and the rule's number, or agent v2 and its model);
  - the calls, tokens, GitHub requests and time;
  - phase B's holdout figures for this setup: category 25/30, suspect file 13/30, exact fix 1/21;
  - a disclaimer that the diagnosis can be wrong.
- **Delivery:**
  - A hidden run-id marker is checked before posting, so a redelivery does not post twice.
  - The comment goes to the pull request, then to the commit, moving on only after a definite refusal (403,
    404, 422).
  - The service never retries a POST.

The service runs on 127.0.0.1 behind a Cloudflare quick tunnel only while demoing, and the webhook signature is
the only gate. The read and write tokens are separate fine-grained tokens for the lab only. Records and logs
show only whether each secret is set.

## 4. C5: Claude Code with agent v2's tools and evidence

Graded on 2026-12-22 with grader v2.1, from the frozen outputs (`2714fa0`, kept byte-exact by `22a334a`), as
`docs/c5-protocol.md` section 7 says, with deviations D1 and D2 (section 5). Full tables are in
`docs/c5-results.md`. The arm is named **Claude Code (Opus 5.5, agent v2's prompt)**:
- `claude-opus-5-5`, effort high, adaptive thinking;
- CLI 2.1.355 on 29 cases, 2.1.356 on `inj-084`.

Agent v2 is `gemini-3.5-flash-lite`, log-only, from its banked phase B records and grades.

### Primary (pre-registered, one test)

Category accuracy against agent v2 on Gemini, log-only, all 30 cases. Both void cases (`inj-073`, D1;
`inj-084`, D2) are scored wrong.

|  | agent v2 right | agent v2 wrong | total |
|---|---|---|---|
| Claude Code (Opus 5.5, agent v2's prompt) right | 18 | 7 | 25 |
| Claude Code (Opus 5.5, agent v2's prompt) wrong | 5 | 0 | 5 |
| total | 23 | 7 | 30 |

- Only Claude Code right (7): inj-066, inj-067, inj-068, inj-069, inj-080, inj-088, inj-089.
- Only agent v2 right (5): inj-073, inj-081, inj-083, inj-084, inj-085.
- Exact two-sided McNemar: b = 7, c = 5, **p = 0.7744, not significant at α = 0.05.**
- **Power:** agent v2 missed 7 cases, so p < 0.05 needed 6–0 (p = 0.031) or 7–0 (p = 0.016). A
  non-significant result was likely, and it is not evidence of no difference.

This is the only claim C5 makes.

### S1: both void cases graded by their recorded answers (not a second test)

`inj-073` is graded by its repaired answer, and `inj-084` by its answer from CLI 2.1.356, which passed every
other check.
- **Claude Code:** 26/30.
- **The split:** 7 only Claude Code right, 4 only agent v2 right (inj-081, inj-083, inj-084, inj-085).
- **McNemar, for description only:** p = 0.5488.

### Descriptive (no tests)

| arm, log-only, 30 holdout cases | category | 95% Wilson | suspect file | 95% Wilson |
|---|---|---|---|---|
| Claude Code (Opus 5.5, agent v2's prompt), primary | 25/30 | 66%-93% | 28/30 | 79%-98% |
| Claude Code (Opus 5.5, agent v2's prompt), S1 | 26/30 | 70%-95% | 30/30 | 89%-100% |
| agent v2, Gemini | 23/30 | 59%-88% | 22/30 | 56%-86% |
| hybrid v1, Gemini | 25/30 | 66%-93% | 13/30 | 27%-61% |
| one-call v2, Gemini | 25/30 | 66%-93% | 19/30 | 46%-78% |

The phase B rows are the banked B4 grades, unchanged.

| category (5 cases each) | Claude Code, primary | agent v2 | hybrid v1 | one-call v2 |
|---|---|---|---|---|
| real_regression | 5 | 5 | 5 | 5 |
| flaky | 5 | 1 | 1 | 0 |
| dependency | 4 | 5 | 5 | 5 |
| environment | 5 | 4 | 4 | 5 |
| timeout | 1 | 5 | 5 | 5 |
| build | 5 | 3 | 5 | 5 |

**Cost, over all 30 cases.**
- **Claude Code:** 81 turns, 78 tool calls, 30 submissions and 1 misnamed call (D1), in 498.2 s.
  - Input tokens: 164 uncached, 128,786 cache writes, 406,832 cache reads.
  - Output tokens: 31,869, of which 4,393 thinking.
- **Agent v2:** 126 turns, 96 own tool calls and 130 model calls, in 793.9 s.
  - Tokens: 645,758 in, 12,136 out. Its thinking tokens were not recorded.
- The tokenizers differ, so no token ratio is given.

**Other grader figures:**
- Exact fix on the 21 restore-type cases: 38% for Claude Code against 19% for agent v2.
- Brier score: 0.071 against 0.234.
- Every one of Claude Code's 108 quotes was grounded.

### Exploratory (post hoc, not pre-registered)

E1 to E5 were added on 2026-12-22, after the grades had been seen (`docs/c5-results.md`, section 6). They
describe what the transcripts show, make no claim of cause, and have no test.

- **E1, confusion.** No arm (Claude Code, agent v2, hybrid v1, one-call v2) called any case flaky or timeout
  that was not.
  - Claude Code's misses: 2 timeout cases called real_regression, 1 called environment, and the two void
    cases.
  - Agent v2 called 4 flaky cases real_regression.
- **E2, the flaky cases.**
  - What both arms saw: each read the test file in all five cases, and the file held a nondeterministic
    construct each time. A passing same-commit rerun was shown to either arm only on `inj-070`.
  - What they answered: Claude Code quoted the nondeterministic lines and answered flaky on all five. Agent v2
    answered real_regression at confidence 1.0 on `inj-066` to `inj-069`.
  - `inj-069` had neither a rerun nor a sign in the bundle. Both arms quoted the same `uuid4` lines.
- **E3, the timeout misses** (`inj-081`, `inj-083`, `inj-085`, and `inj-084`'s recorded answer).
  - Every bundle held the "has timed out after 3 minutes" line, and Claude Code cited it in all four.
  - It cited `timeout-minutes: 3` or a duration in none. Agent v2 cited `timeout-minutes: 3` on three of the
    four.
- **E4, beside the lab's record of each injection.** On all four misses, the mechanism and the file Claude Code
  named match the injected change. The category it chose is not the lab's `timeout`.
  - Agent v2's prompt defines timeout as "The job exceeded its time limit rather than failing an assertion".
  - It defines real_regression as "A code change broke behaviour the tests assert. The fix is in the changed
    code."
- **E5, a composite: a hypothesis for a fresh holdout, not a result.**
  - How it is built: rules v1 (log-only, banked) where its rules decide, and Claude Code's recorded answer on
    rule 7, the same way B4 built hybrid v1.
  - Its scores: category 30/30 and suspect file 16/30 (29/30 and 15/30 with void `inj-073` scored wrong),
    against hybrid v1's 25/30 and 13/30.
  - Its limits: it was chosen after seeing E1, on the holdout that shaped it. It cannot be tested here, and it
    would need a fresh holdout.

## 5. Deviations, amendments and decisions

Each entry is dated and committed. The plan's decisions 1 to 8 (C2, 2026-12-17: `c448371` for 1 to 6, and
`ab807a0` for 7 and 8) are in `docs/phase-c-plan.md` with the rest.

**Plan decisions 9 to 19** (`docs/phase-c-plan.md`):

| decisions | date | commit | what |
|---|---|---|---|
| 9-12 (C3) | 2026-12-21 | `cc4420c` | C3 becomes an MCP server, not a separate runner. It serves agent v2's log-only tools with their limits (the loop limits stay with the loop), and `diagnose_run` runs hybrid v1 and never posts. Two sources: live (watched repositories, read token) and replay (one holdout case, phase B's scope). |
| 13-16 (C4) | 2026-12-22 | `b8fd70e` | C4 becomes packaging, tracing and regression tests, with `--no-diagnose` for C5. Locked dependencies at phase B's versions. No secret in Docker or tracing, and tracing wraps the frozen code. The regression fixtures are copies, not results, with no label and no model call. |
| 17-19 (C5, C6) | 2026-12-22 | `9f65608` | The old C4 and C5 rows are superseded by the C2 demos. C5 is the Claude Code comparison, under a protocol committed before any run, with its outputs frozen before grading. C6 is the report and the portfolio, with no figure pooled with phase A or B. |

**C5 protocol amendments, all before any holdout case** (`docs/c5-protocol.md`):

| amendment | date | commit | what |
|---|---|---|---|
| review amendments | 2026-12-22 | `7ea1401` | The four open points (answer tool, sign-in, dry run, freeze) and a to g: calls per turn, no case id visible, request-log limits, power at α = 0.05, the arm's name. The tool schemas served are agent v2's flattened ones. |
| dry-run amendment | 2026-12-22 | `516c1af` | The dry run on `inj-001` showed Claude Code adds three fixed texts to every request. They are accepted as a known difference with their exact templates. Check 3 voids only text that differs from them, and the reasoning budget is stated as a difference. |
| bundle-check and runner amendment | 2026-12-22 | `265eead` | Each case's bundle is checked against agent v2's banked record (SHA-256, no length fallback) before its session starts. A mismatch or missing text stops the run. It also sets the runner's rules for cut-offs, pauses and voids, and a per-session turn limit so the answer turn and repair get through. |

Harness commits: `fb4451c`, then `855111a`, then `93568bf` (CI 51134687166). The runner was enabled in
`6083b2a`, a commit that changed only `HOLDOUT_ENABLED = True` (CI 51135499164).

**C5 deviations, during the run, before any answer was read or graded:**

| deviation | date | commits | what |
|---|---|---|---|
| D1, check 1 and misnamed calls | 2026-12-22 | `7447aca` (protocol), `baafad8` (harness, CI 51141251904), `c76ae21` | On `inj-073` the model called `submit_diagnosis` by its bare name. Claude Code refused it ("No such tool available") before anything ran. Under D1, such a refused call to one of the server's own 7 tools is counted, not voided. Any other call outside the server still voids. `inj-073` stays void in the primary. `inj-074` to `inj-090` ran under D1. |
| D2, the CLI updated mid-run | 2026-12-22 | `f6eec1c` | The interactive session's updater replaced the CLI with 2.1.356 between `inj-083` and `inj-084`. Check 3 voided `inj-084` on its billing-header line, and it was not rerun. `inj-085` to `inj-090` ran on a pinned 2.1.355 copy, SHA-256 `c00fd280…c653e0`. S1 grades both void cases by their recorded answers. |

**Freeze and results:**
- `2714fa0`: the freeze, 92 files with a manifest of 426 entries (CI 51145705396).
- `22a334a`: the `.gitattributes` line that keeps the frozen files byte-exact.
- `56f872b`: the results.
- `52999ba` and `78f99bd`: E1–E5.

## 6. Limitations

1. **The live cases are two demos I built.** They show that the design runs end to end on real data. They say
   nothing about accuracy on real repositories.
   - The plan required the intended category of each demo to be written down before it ran, outside anything
     the live source can serve (decision 17).
   - `docs/c2-live-demo.md`, the only committed record of the demos, was written after both had run
     (`5b2e007`, 2026-12-21 19:21 UTC).
   - No earlier, dated copy of the intended categories is committed. So the committed files cannot show that
     the labels came before the diagnoses, and no label or accuracy is claimed for the demos.
2. **Hosting.** The service ran on a laptop behind a quick tunnel, only while demoing. Deliveries while it is
   down are lost unless redelivered by hand, and the webhook signature is the only gate while the tunnel is
   up.
3. **Identity.** Comments are posted with a fine-grained personal token, so they appear as the repository
   owner, not as a bot.
4. **Log-only only.** Full mode stays off live. Live `list_runs` shows only the newest ~19 runs, so full mode
   can silently get no diff (`reports/c1-parity.md`, finding 2).
5. **C5 is one run per case.** Claude Code's sampling is not seeded, and there is no variance estimate.
6. **C5 compares a whole setup, not a model.** These differ together:
   - the model family and tier (`claude-opus-5-5` at high effort, against `gemini-3.5-flash-lite` at minimal
     thinking);
   - the harness;
   - the reasoning budget (128,000 output tokens against 1,536);
   - the three fixed texts Claude Code adds, including the date and environment.
7. **C5's holdout was already used.** Phase B evaluated and published these 30 cases, and they shaped phase C.
   The lab is younger than the model's stated knowledge cutoff, so on that statement the model did not train on
   it.
8. **30 cases, low power.** p < 0.05 needed 6–0 or 7–0.
9. **E1–E5 are post hoc.** E5 in particular was shaped by the results it is computed on.
10. **One person.** One person built the lab, wrote the labels, the predictors, the grader and both demos, and
    no one else checked the labels.

## 7. What I'd change

1. **A fresh holdout with a second labeller, to test E5.** New cases, labelled independently by a second person
   before any run, with the composite (rules v1, then Claude Code on rule 7) and hybrid v1 pre-registered
   against each other.
2. **A category-precedence rule, as a pre-registered change.** "When the job hit its time limit, the category
   is timeout, whatever made it slow" would address what E3 and E4 describe. It changes the prompt, so it must
   be sealed before the fresh holdout, not tried on this one.
3. **The C2 follow-ups.**
   - Drop GitHub log markers (`##[group]`, `##[endgroup]`, "Process completed with exit code N") from the
     evidence quotes.
   - When the rules decide, use the first real error line as the root cause, keeping the rule's number in the
     "Decided by" line.
4. **A GitHub App identity.** Comments would come from a bot with its own installation token, scoped to the
   watched repositories, not from a personal token.
5. **Pin the harness before a run.** For C5, that means the CLI binary from the start, with updates off in the
   session that drives the run as well as in the child sessions. D2 came from that gap.
6. **Write each live case's intended category in a committed, dated file before it runs** (limitation 1).

## 8. Reproducibility

- **Tests:** `pytest`, offline, with no key or network. CI installs from `requirements.lock` with hashes, on
  Python 3.11.9.
- **C1 parity:** `python scripts/c1_parity.py`. It needs the read token and makes no model call.
- **C5 grading:** `python scripts/c5_analysis.py`. It reads the frozen files after checking their SHA-256, and
  makes no model call.
- **Frozen C5 outputs:** `results/c5-claude-code/`, committed with `MANIFEST.sha256`.
  - The manifest also lists the per-case local files kept out of git.
  - On a clone, check the 91 committed files with
    `cd results/c5-claude-code && sha256sum -c --ignore-missing MANIFEST.sha256`.
- **Live records:** `live-records/` is gitignored. The figures in section 3 are copied from its four records,
  which are scrubbed of every secret.
- **Lab:** `lab/` pinned at v1.1 (`eaafe72`) throughout.
