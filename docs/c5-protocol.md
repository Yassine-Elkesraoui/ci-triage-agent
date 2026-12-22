# C5 protocol: Claude Code with agent v2's tools and evidence

Written on 2026-12-22 and committed before any C5 code runs on a holdout case. The plan's decisions 17 to 19
(`docs/phase-c-plan.md`) make C5 this comparison. Changing anything below after the first holdout run is a
**deviation**. A deviation is dated, committed and reported with the results it affects, as phase B's were
(`docs/preregistration/phase-b-deviations.md`).

## 1. Question

On the 30 holdout cases (lab v1.1, `inj-061` to `inj-090`), in log-only mode, how does Claude Code do when it
has exactly agent v2's tools and evidence?

The comparison is with agent v2 on Gemini (`results/b3-holdout/agent_v2-gemini-log-only`): the same agent
setup with a different brain. Agent v2 is phase B's pre-registered agent (`configs/agent_v2.toml`,
`prompts/agent_v2.md`). Its banked outputs stay as they are; nothing in phase B is rerun or regraded.

## 2. What Claude Code gets

The same as agent v2 in log-only mode, through the C3 MCP server:

- **Task text:** agent v2's system prompt. That is the text of `prompts/agent_v2.md` above the REPAIR MESSAGE
  marker, as `load_agent_config` gives it (`prompt.system`). It is passed with `--system-prompt`, which replaces
  Claude Code's own system prompt.
- **Starting evidence:** the first user turn is exactly agent v2's bundle for the case in log-only mode. It is
  built by the same code and configuration (`gather_bundle`, `configs/one_call_v2.toml`), on the case's replay.
  It is passed on stdin. Its sha256 is recorded, and its length plus the system prompt's length must equal
  `prompt_chars` in agent v2's banked record for the case.
- **Tools:** the C3 MCP server, `--source replay --case inj-0NN --no-diagnose`. It serves the six log-only tools,
  with agent v2's descriptions, schemas and 4,000-character result cap, plus `submit_diagnosis` (below).
  - Claude Code shows the tools to the model as `mcp__ci-triage__<name>`. That prefix is the one difference in
    the tool definitions.
  - The server sends no MCP instructions for C5, because agent v2 had none.
- **Answer schema:** `submit_diagnosis`. Its description is agent v2's (`SUBMIT_DESCRIPTION`) and its input
  schema is `response_schema(Diagnosis)`, the schema agent v2's answer used. Agent v2 answers by calling this
  tool, so the answer is a tool call here too.
  - Claude Code's `--json-schema` option is not used: it answers through a built-in tool, which the transcript
    check (section 6) would void.

### The server's C5 additions (C5a code, written and tested offline before any run)

These are new options of `ci_triage.mcpserver`. Nothing frozen changes. Each applies one of agent v2's rules
that the CLI cannot apply:

- `--submit` adds `submit_diagnosis` and keeps the case's state:
  - A valid submission is recorded and closes the case. The result says the diagnosis was received and the case
    is closed. Every later call is refused and recorded.
  - An invalid submission gets agent v2's repair message, with the validation errors, as the tool's result. That
    is the one repair: after it, only `submit_diagnosis` is answered. A second invalid submission makes the
    case invalid_output, scored as wrong.
  - A repeated call (same tool and arguments as an earlier call in the case) is answered from the earlier result,
    as agent v2 does. After the second repeated call, every other tool is refused with agent v2's final-turn
    message, so the next answer must be a submission (agent v2's change c).
- `--answer-only` lists `submit_diagnosis` only. It is used on the answer turn, as agent v2's answer turn offers
  only that tool.
- `--no-instructions` sends no MCP instructions.
- `--call-log <file>` writes every call: tool, arguments, result, result size, time, and whether it was refused.
- `--dev-case inj-0NN` serves one v1.0 development case, for the pre-run check (section 4) only.

### Turns

Agent v2 has 8 model turns, the answer turn included, plus one repair call. A turn can hold several tool calls.
A turn here is one model request in the conversation: one `/v1/messages` request, counted from the request log
(below). Claude Code's own side requests, if any, are not turns. They are recorded and checked like the rest.

`claude --help` (2.1.355) does not list a turn limit. The binary accepts `--max-turns <turns>` (the string is in
its argument parser). The pre-run check confirms that `--max-turns 7` stops after the 7th model request. If it
does not, this section is amended, as a deviation, before any holdout run.

1. **Search turns (1 to 7):** `--max-turns 7`, with the server in `--submit` mode. The case ends as soon as a
   valid submission is recorded.
2. **Answer turn (8):** used only if the search turns end with no valid submission. The harness resumes the same
   session (`--resume <session id>`) with `--max-turns 1`, or 2 if the repair is still unused, and the server in
   `--answer-only` mode. The user turn depends on how the search ended:
   - if it ended at the turn limit or by the repeat rule, agent v2's final-turn message;
   - if the model stopped with text and no submission, agent v2's repair message.
3. Still no valid submission: invalid_output, scored as wrong, as for agent v2.

Agent v2's context budget (16,384 tokens) is not imposed: the CLI has no such limit, and it would come from
Claude Code's own context handling. In agent v2's log-only holdout run it never bound (`context_forced`: 0), so
nothing agent v2 saw was cut by it.

## 3. The Claude Code session

One fresh session per case, in id order. Each case gets a new empty folder
`C:\c5\<case>\work` as its working directory, and a new empty config folder `C:\c5\<case>\config`.

- The run root is under `C:\` so that no parent folder holds a `CLAUDE.md` or `.claude`. The harness checks
  every parent folder before each case.
- Nothing from the repository or `%USERPROFILE%` is a parent of either folder.

The command (search turns; the bundle comes on stdin):

```text
claude -p --output-format stream-json --verbose
  --model claude-opus-5-5 --effort high
  --system-prompt <agent v2's system text>
  --tools ""
  --strict-mcp-config --mcp-config C:\c5\<case>\mcp.json
  --allowedTools "mcp__ci-triage__*"
  --permission-mode dontAsk --permission-prompts none
  --restricted --disable-slash-commands --no-chrome
  --session-id <new uuid> --max-turns 7
```

### What is blocked, and how

Every row is checked again on each case, from the session's `init` event and the request log (section 6).

| what must not reach the session | how it is blocked |
|---|---|
| built-in tools (shell, file reading and writing, web, subagents, todo, skills) | `--tools ""` gives no built-in tool. `--restricted` also removes the code-running tools and WebFetch, and confines file tools to the empty folder. `--disable-slash-commands` turns off skills and commands. `ENABLE_TOOL_SEARCH=false`. `--allowedTools` allows only the server's tools, and `--permission-prompts none` denies anything else that would ask. |
| other MCP servers (this machine's, and the claude.ai connectors) | `--strict-mcp-config` loads only `mcp.json`, which names only the C3 server. `ENABLE_CLAUDEAI_MCP_SERVERS=false`. |
| user settings, hooks, plugins, agents, output styles | `CLAUDE_CONFIG_DIR` is the case's new empty config folder, so `~/.claude` (settings, plugins, skills, history, projects) is never read. `--restricted` ignores user, project and local settings files. The working folder is empty and has no `.claude` folder. |
| CLAUDE.md | No `CLAUDE.md` exists in the empty config folder, the working folder or any parent; the harness checks before each case. `CLAUDE_CODE_DISABLE_CLAUDE_MDS=1`. |
| memory (auto-memory, and the account's memory server) | `CLAUDE_CODE_DISABLE_AUTO_MEMORY=1`. The empty config folder holds no memory files. `--strict-mcp-config` keeps out any memory server not in `mcp.json`. |
| project history and other sessions | the empty config folder has no `projects` or `history.jsonl`. Each session gets a new `--session-id`, and is resumed only for its own answer turn. |
| this machine's environment, paths and git state | `--system-prompt` replaces the default prompt, which holds the working folder, environment and git status. The working folder is empty and not in a git repository. |
| other traffic | `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1`. |

`--bare` would block most of this in one flag, but it accepts only an API key and never reads a Claude plan's
sign-in. The runs must use the plan, so `--bare` is not used.

**Sign-in.** It is a long-lived plan token from `claude setup-token`, run once by you. It is passed as
`CLAUDE_CODE_OAUTH_TOKEN` in the session's environment only. It is never written to the run folder, printed or
logged. Before a case's files are kept, the harness scans them for the token.

**Request log.** `ANTHROPIC_BASE_URL` points at a recording proxy on `127.0.0.1`, which is C5a code. It
forwards each request to Anthropic unchanged and writes the request and response bodies, never a header. This
is the exact record of what the model received: system prompt, tool definitions, messages, and token usage.
If Claude Code will not use the plan sign-in through a custom base URL, the pre-run check shows it. The checks
then use the stream-json transcript and the session file only, and that is a deviation, recorded before any
holdout run.

### Model and effort

These are the model and effort this Claude Code uses by default. Your user settings give the model `opus` and,
for `claude-opus-5-5`, `effortLevel: high`. `opus` resolves to `claude-opus-5-5`, the model this session runs on.

- The C5 sessions do not read those settings (empty config folder), so both are pinned with flags:
  `--model claude-opus-5-5 --effort high`.
- The CLI version is `2.1.355`. Every case records the `claude --version` output, the model id from the `init`
  event, and the model id in each response. A different id in any response voids the case.
- The CLI is not updated during the 30 runs. If it updates anyway, the version change is reported.

### Usage limits and errors

- **Plan limits:** the runs count against your Claude plan's limits. If a session stops on a usage limit, the
  harness pauses, waits for the reset the error gives, and resumes, as with the Gemini cap.
  - A case cut off by a limit is run again from the start in a new session.
  - The cut-off attempt is kept in the frozen folder and reported, but neither graded nor read for its answer.
- **Other API errors:** for a session that fails on another API error after Claude Code's own retries, phase B's
  rule applies. It is rerun at most twice. If it still fails, it is api_error, and the run is reported on n − k
  cases plus the 30-case figure with those cases as wrong.

## 4. Pre-run check (before any holdout case)

The harness runs once, end to end, on one v1.0 development case (`inj-001`, through `--dev-case`). Its output is
not part of C5, and its diagnosis is not graded. It must show:

- the `init` event lists exactly one MCP server, `ci-triage`, connected, and exactly its tools, with no built-in
  tool;
- the request log's system prompt is exactly agent v2's system text, and the first user message is exactly the
  bundle;
- in every request, any text Claude Code adds is listed, and none of it is from this machine (section 6);
- `--max-turns 7` stops after the 7th model request, and the answer-turn resume works;
- the token is not in any kept file;
- the model id and the effort flag are as above.

Any finding is fixed, and recorded as a deviation if it changes this protocol, before case `inj-061` starts.

## 5. Blinding and freezing

- No output is graded, or read for correctness, until all 30 cases have run and are frozen. Before freezing,
  only the section 6 checks look at the files. They are automated, and print counts and check results, never a
  diagnosis.
- **The frozen folder:** `results/c5-claude-code/`. It holds:
  - for each case: the stream-json transcript, the session file, the request log, the server's call log, the
    bundle's sha256 and the timings;
  - `run-notes.md` (pauses, errors, any deviation);
  - `MANIFEST.sha256`, with the SHA-256 of every file.
- **The freeze:** the folder is force-added and committed as B3's raw outputs were (`0cde213`), with its
  manifest, before any grading code reads it. Grading reads it only through the manifest's hashes.

## 6. Checks on every case (automated, before freezing)

A case is **void** if any of these fails. A void case is reported with its reason, counted as wrong for Claude
Code in the primary test, and not rerun (one run per case). After a void, the remaining cases wait until the
cause is fixed and recorded in `run-notes.md`, so the same fault does not repeat.

1. Every tool call in the transcript and the request log is one of the server's tools (`mcp__ci-triage__*`). Any
   other tool call voids the case, even a refused one.
2. The `init` event shows only the C3 server and its tools, and no built-in tool.
3. Nothing from this machine reaches the model. No request holds any of these:
   - a path on this machine (`C:\Users`, `ci-triage-agent`, the run folders);
   - the user name, an e-mail address, the repository's or the lab's real name (`Yassine-Elkesraoui`, `ci-triage-lab`);
   - text from a `CLAUDE.md`, a memory file or a note;
   - git output or environment details.

   The replay serves the lab as `example-org/app`, so none of these comes from the evidence. Text Claude Code
   adds that holds none of them, such as the date, is listed in the report, and does not void the case.
4. The bundle check (section 2) holds, and the system prompt is agent v2's text.
5. Every model id in the case is `claude-opus-5-5`.
6. The token appears in no kept file.

## 7. Analysis (decided now)

Every output is graded with grader v2.1 (`ci_triage.evaluation.grader`, the default):
- the same `grade_case` as phase B;
- the case's tool results, from the server's call log, as the tool sections that quotes may come from, as for
  agent v2;
- invalid_output and void cases are wrong.

**Primary (one test):**
- category accuracy, Claude Code against agent v2 on Gemini, log-only, on all 30 cases;
- agent v2's grades are its banked v2.1 grades from B4;
- one exact two-sided McNemar test on the discordant cases (`mcnemar_exact` in `scripts/b3_analysis.py`), at
  α = 0.05.

To reach p < 0.05, the split of discordant cases must be at least (exact, two-sided):

| losses | wins needed |
|---|---|
| 0 | 6 |
| 1 | 8 |
| 2 | 10 |
| 3 | 12 |
| 4 | 13 |

A non-significant result is not evidence that the two are equal.

**Descriptive only (no test, no significance claim):**
- category accuracy against hybrid v1 and one-call v2, both Gemini log-only, from their banked B4 grades;
- suspect-file accuracy (grader v2.1's localisation), for Claude Code and the three phase B predictors;
- cost per case and in total:
  - model turns, tool calls (with refusals and repeats), input, output and cached tokens (from the request
    log), and wall time;
  - with agent v2's turns, tool calls, tokens and time beside them;
  - tokens are from different tokenizers and are not compared as equal units;
- per-category results: correct cases per labelled category, and the confusion against agent v2's;
- the grader's other figures (fix match, grounding, quote rules, Brier), printed as the grader prints them;
- the figures on the n − k cases that are neither void nor api_error, if there are any.

The report is a C5 section of the phase C report (C6). No C5 figure is pooled with phase A or phase B or
revises one.

## 8. Limits to state with the results

- **One run per case.** Claude Code's sampling is not seeded and cannot be set to temperature 0 from the CLI,
  so a rerun could differ. Agent v2 ran at temperature 0 with seed 42. There is no estimate of run-to-run
  variance.
- **A different model family, in a different harness.** `claude-opus-5-5` at high effort, against
  `gemini-3.5-flash-lite` at minimal thinking: a much larger model that thinks before it answers.
  - The tools, evidence, task text, answer schema and turn limit are matched. The model and the harness are not:
    Claude Code's request format, its tool-name prefix, any text it adds, and the context it does not limit.
  - A difference is the brain and harness together, not the brain alone.
- **The holdout was already used.** Phase B evaluated, analysed and published these 30 cases, and they shaped
  phase C. They are not new to the project.
  - The model cannot have trained on them: the lab was created in September 2026 and its v1.1 cases
    committed in December 2026, both after the model's stated knowledge cutoff (June 2026).
  - The labels and `injections/` stay unreachable through the server, as in phase B.
- **30 cases, low power** (see the table above).
- **Plan limits.** A pause between cases does not change a case, but the runs may span days; the dates are
  reported.

## 9. Order

1. Commit this protocol and the plan's decisions 17 to 19. No C5 run before this commit.
2. Write the C5a code (the server options, the harness, the recording proxy), with offline tests in CI. CI
   makes no model call and does not run Claude Code.
3. Run the pre-run check (section 4). Record any deviation.
4. Run the 30 cases, with the section 6 checks after each.
5. Freeze: manifest, commit, push.
6. Grade and analyse as section 7 says. Report in C6.
