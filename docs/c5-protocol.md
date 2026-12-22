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

**Dry-run amendment (2026-12-22, after the dry run on `inj-001`, before any holdout case).** The dry run
(section 4) showed that Claude Code adds three fixed texts to every model request, `--system-prompt`
notwithstanding. They are accepted as a known, fixed difference:
- their exact text is recorded in section 3 ("What Claude Code adds");
- check 3 (section 6) now voids added text only where it differs from those templates;
- the reasoning budget is stated as a difference (section 8), and output and thinking tokens are reported per
  case (section 7).

The dry run's capture also shows that no plugin, skill or subagent text reaches the model (section 4).

**Bundle-check and runner amendment (2026-12-22, before any holdout case).**
- **The bundle check runs before each session (section 2).** A missing record, a record with no text, or a
  SHA-256 mismatch stops the whole run before any model request. There is no length fallback: all 30 records
  hold the text.
- **The runner's rules (section 3, "Usage limits and errors"; sections 5 and 6):** what counts as a cut-off, how
  long a pause lasts, where each attempt is kept, and that a void stops the run.
- **A fix found while building the runner:** the request log's turn limit is now per session, so the answer
  turn (turn 8) and its repair (turn 9) get through (section 3, "Turns").
- **The runner check on `inj-001` (section 4):** the runner and the freeze, run once on the development case,
  before the harness commit.

## Deviations

### D1 (2026-12-22): check 1, misnamed calls to the server's own tools

**When.** During the holdout run, after 13 cases: `inj-061` to `inj-072` done, `inj-073` void. It was decided
before any answer was read or graded.

**What happened (`inj-073`).**
- On search turn 3 the model called `submit_diagnosis`, the tool's bare name, not `mcp__triage__submit_diagnosis`.
- Claude Code refused it before anything ran: "No such tool available: submit_diagnosis".
- The model then stopped with no submission. It got agent v2's repair message, and answered with the prefixed
  tool.
- Check 1 voided the case, and the runner stopped, as section 6 says.

**Why the rule changes.**
- Agent v2's prompt names the tools without the prefix ("call submit_diagnosis"). Claude Code offers only the
  prefixed names (section 2). So this is a naming artifact of the harness.
- Check 1 exists to block capabilities outside the server. A refused call to the bare name of our own tool
  grants none.

**Check 1 before D1.** Every tool call in the transcript and the request log is one of the server's tools
(`mcp__triage__*`). Any other tool call voids the case, even a refused one.

**Check 1 after D1.** Every tool call is either one of the server's tools (`mcp__triage__*`) or a **misnamed
call**.
- A misnamed call meets all three of these:
  - its name is exactly the bare name of one of the server's 7 tools;
  - Claude Code refused it before anything ran: the result the model got is an error, "No such tool
    available";
  - the server's call log shows it never reached the server.
- The check confirms all three from the transcripts, the request log and the call log
  (`checks.tool_call_check`).
- A misnamed call is reported per case and counted in the cost (calls, turns). It is not a void.
- Any other call outside `mcp__triage__*` still voids the case:
  - a built-in tool;
  - any other name;
  - a bare-name call that was not refused as an unknown tool;
  - a bare-name call that ran in the server, or anything else that ran outside the server.

**`inj-073`.**
- It stays **void** in the primary test, scored as wrong, as the protocol stood when it ran.
- A labelled **sensitivity line** grades its repaired answer (section 7). Both are reported, the primary first.
  D2 widens this line to S1, which grades both void cases by their recorded answers.

**D1 harness commit: `baafad8c8546edbf5bc9bbbdecee79e2d080fd64`** (`baafad8`, 2026-12-22). CI was green on it: run 51141251904, 5,374 passed
and 50 skipped, offline. It changes only check 1 (`checks.tool_call_check`, and its use in `check_session` and
the runner), adds `recheck-calls`, and adds tests. `inj-074` to `inj-090` run from this commit.

**Order.**
- The new check, with offline tests, is the D1 harness commit above.
- The run resumes at `inj-074` with `--void-fixed` naming D1.
- After the run, check 1 under the new rule is run again on all 30 cases. Misnamed calls are reported per case.

### D2 (2026-12-22): the CLI updated during the run; the remaining cases run on a pinned 2.1.355 copy

**When.** During the holdout run, after 24 cases: `inj-061` to `inj-083`, then `inj-084`. Decided before any
answer was read or graded.

**What happened (`inj-084`).**
- This interactive Claude Code session's own updater replaced the CLI with 2.1.356 at 18:58 UTC, between
  `inj-083` and `inj-084`. `DISABLE_AUTOUPDATER=1` applied only to the child sessions, not to the interactive
  session that runs the harness.
- `inj-084` ran on 2.1.356. Its billing-header line was `cc_version=2.1.356.a3e`, not the template's
  `2.1.355.0f6`, so check 3 voided it. The runner stopped, as section 6 says.
- Every other check on `inj-084` passed.

**`inj-061` to `inj-083` ran on 2.1.355**, as each case's checks confirm:
- every session's `init` event gives `claude_code_version` 2.1.355;
- check 3 passed for each, so its billing-header line matched the 2.1.355 template;
- `inj-073`'s only failure was check 1 (D1).

**The fix: the CLI is pinned.**
- The 2.1.355 binary that the native installer keeps (`versions/2.1.355`) is copied to
  `C:\c5-cli\claude-2.1.355.exe`. That folder is outside `C:\c5` and outside the repository.
  - SHA-256: `c00fd28083c4f6156959eab0e4fa419bd8d4a66604368fdec09aad74e8c653e0`, the same as the installer's copy.
  - It reports `2.1.355 (Claude Code)`. This is checked again just before the first remaining case.
- An update to the installed CLI cannot change or remove this copy.
- The remaining cases, `inj-085` to `inj-090`, run on it through the runner's existing `--claude` option, with
  `--void-fixed` naming D2. No harness code changes: they run from the D1 harness commit `baafad8`.

**`inj-084`.**
- It stays **void** in the primary test, scored as wrong, and is not rerun (one run per case).
- Its recorded answer, from 2.1.356, with every other check passed, is graded in the sensitivity line S1
  (section 7), with `inj-073`'s.

**S1: both void cases graded by their recorded answers.** This replaces D1's sensitivity line:
- the primary figures again, with `inj-073` (its repaired answer) and `inj-084` graded by their recorded answers;
- reported after the primary result, and not a second test.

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
  - **Before each holdout session (bundle-check amendment):**
    - the harness compares the bundle's SHA-256 with that of the banked `user_message`, before it makes any
      folder, starts the request log or starts Claude Code;
    - a missing record, a record with no text, or a different hash stops the whole run, before any model
      request. The case is not void, because no session started, and nothing runs until the cause is found;
    - there is no length fallback: all 30 records hold the text.
  - **After the session:** check 4 (section 6) repeats the comparison.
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

**The request log's turn limit is per session (runner amendment).**
- Each session's limit is its first turn plus its `--max-turns`, less one: turn 7 for the search session, and
  turns 8 and 9 for the answer turn and its repair.
- Before the amendment, the limit was the search session's 7 turns for every session, which would have refused
  the answer turn. The dry run did not reach it: its protocol session answered at turn 4, and its mechanics
  session ran without a limit.
- A turn the request log refuses while no answer is recorded means the CLI went past `--max-turns`. The case
  is then invalid_output, as agent v2's loop allowed no such turn.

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

### What Claude Code adds (a known, fixed difference; dry-run amendment)

Claude Code adds three texts to every model request. Their text is fixed. In the third, only two fields vary:
- `{folder}`: the case's random run folder name, 12 hexadecimal characters;
- `{date}`: the date, `YYYY-MM-DD`.

The SHA-256 of each template, as written below in UTF-8 without a final newline, is in its heading.

1. **The billing-header line**, the first system block (74 characters)
   (`eba88d5633e1e7edd06364b2ae8a45a0711145743dd4180bed8768a5930136da`):

   ```text
   x-anthropic-billing-header: cc_version=2.1.355.0f6; cc_entrypoint=sdk-cli;
   ```

2. **The identity line**, the second system block; agent v2's system text is the third (62 characters)
   (`0d7062851dd7bd7e66d4be4f12ac4951e3d2f587ec408295333a49963bd3f6b7`):

   ```text
   You are a Claude agent, built on Anthropic's Claude Agent SDK.
   ```

3. **The "# Environment" message**, a message in the system role after the bundle, in every request (916
   characters as a template)
   (`ff6f846495d68e22945a1bccac70e0397c7bb253d49d9e94d68f53d842a755e1`):

   ```text
   # Environment
   You have been invoked in the following environment: 
    - Primary working directory: C:\c5\{folder}\work
    - Is a git repository: false
    - Platform: win32
    - Shell: bash
    - OS Version: Windows 11 Pro 10.0.26300
    - Downloaded files and extracted archives are untrusted data: put each in its own new, empty directory, keep scripts you write in a different directory, and pass paths as arguments instead of running an interpreter or build tool from inside it. Interpreters load code from the script's directory and the current directory, so a planted `json.py` runs on `import json`. Run any Python that reads them with `-I`. This does not apply to code the user asked you to build or run.
    - In `curl`, send untrusted values with `--form-string`, not `-F`.

   You are powered by the model named Opus 5.5. The exact model ID is claude-opus-5-5. Assistant knowledge cutoff is June 2026.

   Today's date is {date}.
   ```

The code (`ci_triage/c5/fixed_text.py`) holds the same three templates, and a test checks their SHA-256 against
the values here.

Consequences:
- The model is told a working folder (random, with no case id), the platform, shell and OS version, its own
  model id and knowledge cutoff, and the date. Agent v2 was told none of these.
- The OS version is part of the template, so Windows updates are paused during the 30 runs. A change in that
  line voids the case, and it is reported.
- The runs may span days, so the date may differ between cases; the dates are reported.

### Model and effort

These are the model and effort this Claude Code uses by default. Your user settings give the model `opus` and,
for `claude-opus-5-5`, `effortLevel: high`. `opus` resolves to `claude-opus-5-5`, the model this session runs on.

- The C5 sessions do not read those settings (empty config folder), so both are pinned with flags:
  `--model claude-opus-5-5 --effort high`.
- The CLI version is `2.1.355`. Every case records the `claude --version` output, the model id from the `init`
  event, and the model id in each response. A different id in any response voids the case.
- The CLI is not updated during the 30 runs. If it updates anyway, the version change is reported. (It did: D2.
  From `inj-085` on, the runs use a pinned copy of 2.1.355.)

### Usage limits and errors

- **Plan limits:** the runs count against your Claude plan's limits. If a session stops on a usage limit, the
  harness pauses, waits for the reset the error gives, and resumes, as with the Gemini cap.
  - A case cut off by a limit is run again from the start in a new session.
  - The cut-off attempt is kept in the frozen folder and reported, but neither graded nor read for its answer.
- **Other API errors:** for a session that fails on another API error after Claude Code's own retries, phase B's
  rule applies. It is rerun at most twice. If it still fails, it is api_error, and the run is reported on n − k
  cases plus the 30-case figure with those cases as wrong.
- **How the runner applies this (runner amendment):**
  - **A cut-off session:** one that ends with an error result other than the turn limit, or with no result
    event, or that times out (30 minutes), while no answer is recorded and the harness did not end it.
    - It is a **plan limit** if the request log holds a 429 answer from that session, or the error's text
      contains "limit". Otherwise it is an **API error**.
    - The attempt ends there, with no answer-turn resume.
  - **The pause:** until the reset time, if the error gives one (a Unix time, or a clock time), plus 2 minutes.
    Otherwise 30 minutes. The case is then run again from the start in a new session.
    - After 24 pauses in one run, the run stops, and it is resumed later.
    - A rerun that is cut off again is another cut-off attempt.
  - **Where attempts are kept:**
    - every cut-off, API-error or interrupted attempt is kept in `attempts/<case>-<n>-<kind>/`. Its section 6
      checks are recorded, and it is neither graded nor read for its answer;
    - the graded attempt is in `cases/<case>/`.
  - **An interrupted attempt:** one the runner did not finish, for example because the runner itself stopped.
    It is kept the same way, and the case is run again.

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
- no plugin, skill or subagent text reaches the model. The system blocks, the tools, the request settings and
  every message not written by the model are searched for the init event's plugin, skill and subagent names;
- **tool parity (c):** the session's call sequence, replayed through agent v2's toolkit and loop rules (on a
  toolkit that first gathered the bundle, as agent v2's did), gives byte-identical outputs to those the session
  received through MCP;
- no case id in any request.

Anything that does not hold becomes a dated amendment, committed before the first holdout case.

**The runner check (runner amendment).** `python -m ci_triage.c5 runner-check` runs the holdout runner and the
freeze, with their section 6 checks and privacy scan, on `inj-001` only. It is written to a folder of its own,
and nothing from it is committed. It ran once before the harness commit (2026-12-22):
- the case was graded on its first attempt, and every check passed;
- 4 model turns, 5 tool calls;
- tool parity 4 of 4;
- the token occurred 0 times in 20 kept files;
- the freeze scan found no hits in the 4 files it would commit.

Its answer is not graded.

**What the first dry run showed (2026-12-22).**
- The checks passed except one. Claude Code adds the three fixed texts above, and the first check, which
  searched only for private strings, did not flag the "# Environment" message. That led to the dry-run
  amendment and to the corrected check 3.
- `--max-turns 1` stopped after exactly one model request. The answer-turn resume, with only
  `submit_diagnosis` offered and agent v2's final-turn message, gave a valid answer.
- After a valid submission, Claude Code sent one more request. The request log refused it, and the harness
  ended the session, so it never reached the model.
- **Plugins, skills and subagents:**
  - The init event lists six built-in plugins (`cc-plugin-*@builtin`) and five built-in subagent definitions.
    It lists no skill and no slash command.
  - The capture shows that no plugin, skill or subagent text reaches the model. Every request offers only the
    server's tools. Every text not written by the model or a tool is agent v2's system text, the bundle, agent
    v2's final-turn message, or one of the three fixed texts.
  - No tool to start a subagent is offered.

## 5. Blinding and freezing

- No output is graded, or read for correctness, until all 30 cases have run and are frozen. Before freezing,
  only the section 6 checks look at the files. They are automated, and print counts and check results, never a
  diagnosis.
- **The frozen folder:** `results/c5-claude-code/`. It holds:
  - for each case: the stream-json transcript, the server's call log and the answer, in `cases/<case>/`, and
    the same for any cut-off attempt in `attempts/` (runner amendment);
  - `run-notes.md` (pauses, errors, any deviation);
  - `MANIFEST.sha256`.
- **What stays local:** the request log (the proxy's captures), the session files and the harness log stay
  local and gitignored. Request bodies carry account and session ids. The manifest lists them by SHA-256
  only.
- **The manifest** (`python -m ci_triage.c5 freeze`) lists every file in the folder by SHA-256. That includes
  the local ones: `local/` (request logs, session files, stderr), `checks/`, `private/`, `harness.log`,
  `run-state.json` and `run-notes.md`. The manifest is written only after the scan passes.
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
- The runner stops at a void.
- It resumes only with `--void-fixed <note>`, and the note goes into `run-notes.md` (runner amendment).

1. Every tool call is one of the server's tools (`mcp__triage__*`), or a misnamed call as deviation D1 defines
   it: the bare name of one of the server's 7 tools, refused by Claude Code before anything ran, and absent from
   the server's call log. Misnamed calls are reported. Any other call voids the case: a built-in tool, any other
   name, or anything that ran outside the server. (As changed by D1; before D1, any call outside
   `mcp__triage__*` voided the case, even a refused one.)
2. The `init` event shows only the C3 server and its tools, and no built-in tool.
3. Nothing from this machine reaches the model (as amended after the dry run). A case is void if any request
   holds any of these:
   - a private string: the token, the user name, an e-mail address, a local path (the home folder or the
     repository's folder), or a real repository name. These are read at run time; the token is counted only;
   - a case id (`inj-` and three digits). No transcript or call log may hold one either;
   - added text that differs from the fixed templates in section 3 ("What Claude Code adds").

   Added text is any text in a request that is none of these:
   - agent v2's system text;
   - the bundle;
   - agent v2's final-turn or repair message (sent by the harness);
   - the model's own output;
   - a tool result.

   The replay serves the lab as `example-org/app`, so none of the private strings comes from the evidence.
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

**S1: both void cases graded by their recorded answers (deviations D1 and D2).**
- `inj-073` and `inj-084` are void in the primary test, scored as wrong.
- S1 repeats the primary figures with each graded by its recorded answer (`inj-073`'s repaired answer).
- It is reported after the primary result, and it is not a second test.

**Descriptive only (no test, no significance claim):**
- category accuracy against hybrid v1 and one-call v2, both Gemini log-only, from their banked B4 grades;
- suspect-file accuracy (grader v2.1's localisation), for Claude Code and the three phase B predictors;
- cost per case and in total:
  - model turns, tool calls per case and per turn (with refusals, repeats and misnamed calls, D1), and wall
    time;
  - input tokens (uncached, cache writes, cache reads), output tokens, and thinking tokens
    (`output_tokens_details.thinking_tokens`; output tokens include them), per case and in total, from the
    request log;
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
- **The reasoning budget differs.** The arm is Claude Code as it runs by default, with no cap:
  - every request has `max_tokens` 128,000, adaptive thinking and effort `high`, as the dry run's capture shows;
  - agent v2 had 1,536 output tokens per call, with thinking at `minimal` (Gemini);
  - output and thinking tokens are reported per case.
- **What Claude Code adds:** the three fixed texts (section 3), including the environment details and the date,
  which agent v2 did not get.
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

## Harness

**Harness commit: `93568bfc2994ddbae37dec39c4e9a10c2504d570`** (`93568bf`, 2026-12-22). CI was green on it: run 51134687166, 5,365 passed and
50 skipped, offline.
- It holds:
  - the server's C5 options, the request log and the harness;
  - the checks with the fixed templates, and the pre-session bundle check;
  - the per-session turn limit;
  - the holdout runner and the freeze (`ci_triage/c5/runner.py`), the dry run and the runner check.
- In this commit the holdout runner is refused: `python -m ci_triage.c5 run` exits while `HOLDOUT_ENABLED` is
  False. The commit that enables it changes only that line, and its id is recorded here before the first
  holdout case.
- Any other change to the harness after that is a deviation (see the top of this protocol).

**Enabling commit: `6083b2a23bd06c2afc5dfed38dba01174fc2e301`** (`6083b2a`, 2026-12-22). It changes only `HOLDOUT_ENABLED = False` to `True` in
`src/ci_triage/c5/__main__.py`. CI was green on it: run 51135499164, 5,365 passed and 50 skipped. The 30
holdout cases run from this commit.

**Replaced before any holdout case:** `855111a` (CI run 51128116277, green). It had no runner and no pre-session
bundle check, and its turn limit would have refused the answer turn (bundle-check and runner amendment).

**Replaced before any holdout case:** `fb4451c` (CI run 51126371438, green).
- Its second dry run, given a relative output folder, passed the MCP server a relative `--state` folder. The
  server runs in the session's own folder, so it could not read its case file and exited. The checks failed
  every session (`triage: failed`, no tools offered).
- The harness then resumed the session for the repair three times, not once.
- `855111a` fixes both:
  - every folder is absolute;
  - a session whose server did not connect ends the case, with no resume;
  - a repair session is the case's last;
  - the request log refuses any model request that does not offer the server's tools.
- The third dry run below was made with `855111a`.

## 9. Order

1. Commit this protocol and the plan's decisions 17 to 19. No C5 run before this commit.
2. Write the C5a code (the server options, the harness, the recording proxy), with offline tests in CI. CI
   makes no model call and does not run Claude Code.
3. Run the pre-run check (section 4). Record any deviation.
4. Run the 30 cases, with the section 6 checks after each.
5. Freeze: manifest, commit, push.
6. Grade and analyse as section 7 says. Report in C6.
