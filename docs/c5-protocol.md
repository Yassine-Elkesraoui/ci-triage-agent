# C5 protocol: Claude Code with agent v2's tools and evidence

Written on 2026-12-22 and committed before any C5 code runs on a holdout case. The plan's decisions 17 to 19
(`docs/phase-c-plan.md`) make C5 this comparison. Changing anything below after the first holdout run is a
**deviation**. A deviation is dated, committed and reported with the results it affects, as phase B's were
(`docs/preregistration/phase-b-deviations.md`).

**Review amendments (2026-12-22, before any C5 code ran on any case).** The first version is `9f65608`. The
review settled the four open points and added a to g. Each section below now reads as amended:
- the answer tool (section 2);
- the sign-in (section 3);
- the dry run on `inj-001`, with tool parity, the bundle check and the token count (section 4);
- what the freeze commits (section 5);
- calls per turn (a, section 2);
- no case id in anything the session can see (b, section 3);
- the request log's limits (e, section 3);
- the power at α = 0.05 given agent v2's 23/30 (f, section 7);
- the wording of the limits, and the arm's name (g, sections 7 and 8).

The amendments also correct the tool schemas. The C3 server serves each tool's raw input schema, with titles,
defaults and `anyOf`. Agent v2 was offered the flattened schema of `tool_specs(toolkit)`. With `--submit`, the
server now serves the latter (section 2).

The arm is named **Claude Code (Opus 5.5, agent v2's prompt)** in every table.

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
  It is passed on stdin.
  - **The bundle check (d):** agent v2's banked records hold the bundle's text (`user_message`). For every
    holdout case, the SHA-256 of the bundle sent must equal the SHA-256 of that text. This also holds in
    length: in all 30 records, `prompt_chars` equals the system prompt's 4,049 characters plus `user_message`.
  - `inj-001` has no agent v2 record. In the dry run, the bundle is checked against the one agent v2's code
    builds for it.
- **Tools:** the C3 MCP server in replay mode, with `--no-diagnose`, `--submit` and `--no-instructions`. It
  serves the six log-only tools, with agent v2's 4,000-character result cap, plus `submit_diagnosis` (below).
  - Each tool's name, description and input schema are byte-identical to what agent v2 was offered
    (`tool_specs(toolkit)`, tested).
  - Claude Code shows the tools to the model as `mcp__triage__<name>`. That prefix is the one difference in the
    tool definitions.
  - The server sends no MCP instructions for C5, because agent v2 had none.
- **Tool results (c):** each result is the text agent v2's loop gave for the same call:
  - `render(toolkit.call(...))`, on a toolkit of the case's scope;
  - a repeated call is answered with `repeat_prefix(turn of the first call)`, a newline, then the earlier result.
- **Calls per turn (a):** agent v2's loop ran every tool call of a turn (`run_tools`), with no maximum and no
  limit message. In its banked Gemini log-only holdout run, every one of its 126 turns made one call, and no
  case made more than 7 tool calls.
  - Claude Code cannot make more calls in 7 turns than agent v2's loop allowed, so the server sets no maximum.
  - Tool calls are reported per case and per turn, beside agent v2's.
- **Answer schema:** `submit_diagnosis`, a new server option, off by default.
  - Its description is agent v2's (`SUBMIT_DESCRIPTION`) and its input schema is `response_schema(Diagnosis)`,
    the schema agent v2's answer used. Both are byte-identical to agent v2's `submit_spec()` (tested).
  - Agent v2 answers by calling this tool, so the answer is a tool call here too.
  - Claude Code's `--json-schema` option is not used: it answers through a built-in tool, which the transcript
    check (section 6) would void.

### The server's C5 additions (C5a code, written and tested offline before any run)

These are new options of `ci_triage.mcpserver`. Nothing frozen changes. Each applies one of agent v2's rules
that the CLI cannot apply:

- `--submit` adds `submit_diagnosis`, serves agent v2's tool schemas, and keeps the case's state in the case's
  private folder, so the answer turn's server process carries it on:
  - The first valid call is the answer. It is checked with agent v2's `validate_submission` and recorded.
  - Every later call, of any tool, gets agent v2's own refusal: `render(NotAvailableResult.of("<name> call",
    NOT_RUN))`, where `NOT_RUN` is "not run: this turn submitted a diagnosis". The harness then ends the session.
  - An invalid call gets agent v2's repair message, with the validation errors, as the tool's result, once, as
    agent v2 did. After it, only `submit_diagnosis` is answered; other tools are refused with the same repair
    message. A second invalid submission makes the case invalid_output, scored as wrong.
  - A repeated call (same tool and arguments as an earlier call in the case) is answered from the earlier result,
    as agent v2 does. After the second repeated call, every other tool is refused with agent v2's final-turn
    message, so the next answer must be a submission (agent v2's change c).
- `--answer-only` lists `submit_diagnosis` only. It is used on the answer turn, as agent v2's answer turn offers
  only that tool.
- `--no-instructions` sends no MCP instructions.
- `--state <folder>` names the case's private folder. The server reads the case id from a file there and writes
  every call to `calls.jsonl`: turn, tool, arguments, result, result size, time, and whether it was refused.
  It reads the current turn number from a file the request log writes (below).
- `--dev` lets `--state` name a v1.0 development case, for the dry run (section 4) only.

### Turns

Agent v2 has 8 model turns, the answer turn included, plus one repair call. A turn can hold several tool calls.
A turn here is one model request in the conversation: one `/v1/messages` request whose tools include the
server's, counted from the request log (below). Claude Code's own side requests, if any, are not turns. They
are recorded and checked like the rest.

The request log writes the turn number when it receives a turn's request. A turn's tool calls reach the server
only after that request's answer, so the server reads the right turn. It uses it for the call log and for
`repeat_prefix`. Without the request log (section 3), the harness writes the number from each assistant message
in the stream-json output instead.

`claude --help` (2.1.355) does not list a turn limit. The binary accepts `--max-turns <turns>` (the string is in
its argument parser). The pre-run check confirms that `--max-turns 7` stops after the 7th model request. If it
does not, this section is amended, as a deviation, before any holdout run.

1. **Search turns (1 to 7):** `--max-turns 7`, with the server in `--submit` mode. The case ends as soon as a
   valid submission is recorded.
2. **Answer turn (8):** used only if the search turns end with no valid submission. The harness resumes the same
   session (`--resume <session id>`) with `--max-turns 1`, or 2 if the repair is still unused, and the server in
   `--answer-only` mode. The user turn depends on how the search ended:
   - if it ended at the turn limit or by the repeat rule, agent v2's final-turn message;
   - if the model stopped with text and no submission, agent v2's repair message, with agent v2's
     `NO_SUBMISSION` as the error (the repair is then used, and `--max-turns 1`);
   - if an invalid submission came on the last search turn, agent v2's repair message with its errors (the
     repair is then used, and `--max-turns 1`). Claude Code needs a user turn to resume, so here the repair
     message is a user turn as well as the tool's result.
3. Still no valid submission: invalid_output, scored as wrong, as for agent v2.

Agent v2's context budget (16,384 tokens) is not imposed: the CLI has no such limit, and it would come from
Claude Code's own context handling. In agent v2's log-only holdout run it never bound (`context_forced`: 0), so
nothing agent v2 saw was cut by it.

## 3. The Claude Code session

One fresh session per case, in id order. Each case gets a new run folder, `C:\c5\<random>`, with these empty
folders:
- `work`: the working directory;
- `config`: `CLAUDE_CONFIG_DIR`;
- `home`: `HOME`, `USERPROFILE`, `APPDATA` and `LOCALAPPDATA`;
- `tmp`: `TEMP` and `TMP`.

**No case id in anything the session can see (b).**
- `<random>` is 12 random hex characters, and the server's name in `mcp.json` is `triage`.
- The case id is only in a file in the case's private folder, which also has a random name and is outside
  `C:\c5`. Only the server reads that file.
- The map from case to folders is only in the harness log, which the session cannot reach.
- The checks (section 6) search every request and every saved file for a case id (`inj-` and three digits).

- The run root is under `C:\` so that no parent folder holds a `CLAUDE.md` or `.claude`. The harness checks
  every parent folder before each case.
- Nothing from the repository or `%USERPROFILE%` is a parent of either folder.

The command (search turns; the bundle comes on stdin):

```text
claude -p --output-format stream-json --verbose
  --model claude-opus-5-5 --effort high
  --system-prompt <agent v2's system text>
  --tools ""
  --strict-mcp-config --mcp-config C:\c5\<random>\mcp.json
  --allowedTools "mcp__triage"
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

**Sign-in.** It is a long-lived plan token from `claude setup-token`, stored as the user environment variable
`C5_CLAUDE_OAUTH_TOKEN`.
- The harness reads it, from the process environment or from the user environment, and passes it as
  `CLAUDE_CODE_OAUTH_TOKEN` to each Claude Code child process only.
- It is never printed, logged, recorded or committed. Output says only whether it is set (True/False).
- Every saved file is scanned for it, and only the count of occurrences is shown.

**Request log (e).** `ANTHROPIC_BASE_URL` points at a recording proxy, which is C5a code.
- It listens on loopback only (`127.0.0.1`), and forwards each request to Anthropic unchanged.
- It writes the request and response bodies and never a header. That is the exact record of what the model
  received: system prompt, tool definitions, messages, and token usage.
- The dry run must show 0 occurrences of the token in every saved file (count only).
- If the proxy fails with the plan token, it is dropped, as a dated amendment, for the stream-json transcript
  plus the server's call logs.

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

The harness runs on one v1.0 development case (`inj-001`, through `--dev`) and on no holdout case. Its output is
not part of C5, and its diagnosis is never graded.

There are two sessions:
- the protocol's run, end to end;
- a mechanics run with `--max-turns 1`, which tests the turn limit and the answer-turn resume, since the first
  session may submit before turn 7.

They must show:

- the `init` event lists exactly one MCP server, `triage`, connected, and exactly its tools, with no built-in
  tool;
- the request log's system prompt is exactly agent v2's system text, and the first user message is exactly the
  bundle;
- in every request, any text Claude Code adds is listed, and none of it is from this machine (section 6);
- `--max-turns 7` stops after the 7th model request, and the answer-turn resume works;
- the token occurs 0 times in every saved file (count only);
- the model id and the effort flag are as above;
- **tool parity (c):** the session's call sequence, replayed through agent v2's toolkit and loop rules (on a
  toolkit that first gathered the bundle, as agent v2's did), gives byte-identical outputs to those the session
  received through MCP;
- no case id in any request.

Anything that does not hold becomes a dated amendment, committed before the first holdout case.

## 5. Blinding and freezing

- No output is graded, or read for correctness, until all 30 cases have run and are frozen. Before freezing,
  only the section 6 checks look at the files. They are automated, and print counts and check results, never a
  diagnosis.
- **The frozen folder:** `results/c5-claude-code/`. It holds:
  - for each case: the stream-json transcript, the server's call log and the answer;
  - `run-notes.md` (pauses, errors, any deviation);
  - `MANIFEST.sha256`.
- **What stays local:** the request log (the proxy's captures), the session files and the harness log stay
  local and gitignored. Request bodies carry account and session ids. The manifest lists them by SHA-256
  only.
- **The freeze:** only the transcripts, call logs, answers and the manifest are force-added, as B3's raw outputs
  were (`0cde213`), before any grading code reads them. Grading reads them only through the manifest's hashes.
- **The scan before the freeze commit:** every file to commit is scanned for the token (count only), the user
  name, e-mail addresses, local paths and the real repository names. Any hit stops the commit.
  - These strings are read at run time (the environment, git config and the remotes). No file in the repository
    holds them.

## 6. Checks on every case (automated, before freezing)

A case is **void** if any of these fails. A void case is reported with its reason, counted as wrong for Claude
Code in the primary test, and not rerun (one run per case). After a void, the remaining cases wait until the
cause is fixed and recorded in `run-notes.md`, so the same fault does not repeat.

1. Every tool call in the transcript and the request log is one of the server's tools (`mcp__triage__*`). Any
   other tool call voids the case, even a refused one.
2. The `init` event shows only the C3 server and its tools, and no built-in tool.
3. Nothing from this machine reaches the model. No request holds any of these:
   - a path on this machine (`C:\Users`, `ci-triage-agent`, the run folders);
   - the user name, an e-mail address, the repository's or the lab's real name (`Yassine-Elkesraoui`, `ci-triage-lab`);
   - text from a `CLAUDE.md`, a memory file or a note;
   - git output or environment details.

   No request, transcript or call log holds a case id (`inj-` and three digits).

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

**Power (f).** Agent v2 missed 7 of the 30 cases (23/30), so Claude Code can win at most 7 discordant cases:
- p < 0.05 needs 6 wins and 0 losses (p = 0.031), or 7 and 0 (p = 0.016);
- 7 wins and 1 loss gives p = 0.070, and every other split is higher.

A non-significant result is likely, and it is not evidence of no difference.

Every table names this arm **Claude Code (Opus 5.5, agent v2's prompt)**.

**Descriptive only (no test, no significance claim):**
- category accuracy against hybrid v1 and one-call v2, both Gemini log-only, from their banked B4 grades;
- suspect-file accuracy (grader v2.1's localisation), for Claude Code and the three phase B predictors;
- cost per case and in total:
  - model turns, tool calls per case and per turn (with refusals and repeats), input, output and cached
    tokens (from the request log), and wall time;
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
  `gemini-3.5-flash-lite` at minimal thinking: a different, more capable model tier that reasons before it
  answers.
  - The tools, evidence, task text, answer schema and turn limit are matched. The model and the harness are not:
    Claude Code's request format, its tool-name prefix, any text it adds, and the context it does not limit.
  - A difference is the brain and harness together, not the brain alone.
- **The holdout was already used.** Phase B evaluated, analysed and published these 30 cases, and they shaped
  phase C. They are not new to the project.
  - Training contamination:
    - The lab repository (`ci-triage-lab`, public) was created on 2026-09-22, and its first commit is
      2026-09-22. Its v1.1 holdout cases were committed in December 2026 (`eaafe72`, 2026-12-05).
    - The model's stated knowledge cutoff is June 2026. The lab is younger than that, so the model cannot have
      trained on it.
    - This rests on the stated cutoff. The lab's public history cannot be older than its creation date.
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
