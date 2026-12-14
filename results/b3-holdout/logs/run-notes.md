# B3 run notes (status only, no scores)

## 2026-12-12: O1 (agent v2, Ollama, log-only), pass 1 interrupted

Kind: infrastructure interruption (D2 rule 2). b3-plan.txt, "process interrupted": finished cases are kept,
the case in progress was never recorded and is re-run whole by --resume. Not an api_error.

- What stopped: the O1 background shell (Claude Code task b9ejx4pav), i.e. the launcher b3_launch.py and its
  child `python -m ci_triage.evaluation.agent_run --config configs/agent_v2.toml --backend ollama --cases holdout
  --mode log-only --out results/b3-holdout`. Claude Code's memory-pressure reaper stopped it ("stopped because the
  system is running low on memory", while the session was idle). Not stopped by us, not a crash of the runner.
- Exit code: none recorded. The process tree was terminated from outside, so the launcher never wrote its END
  line or O1.meta.jsonl entry; the task output reads only "[killed]". No agent_run process was left afterwards.
- Time: pass 1 started 2026-12-12T20:27:50Z. Last case appended 21:24:49Z (cases.jsonl mtime). The in-flight
  /api/chat request of inj-082 was cancelled at 21:27:12Z (server.log: `[GIN] 21:27:12 | 500 | POST /api/chat`,
  then `srv stop: cancel task`), the moment the client died. Kill time: about 21:27:12Z.
- Last completed case: inj-081 (21 cases recorded, inj-061..inj-081, all ok, 1 repaired; 100 calls, 100
  attempts, 0 retries, 0 attempt errors; wall time sum 56.8 min).
- Interrupted case: inj-082. No partial result kept: cases.jsonl has 21 complete lines (ends with a newline,
  all parse), none for inj-082; the run directory holds only cases.jsonl (no summary.md, written only at the end).
- Memory seen at 21:27Z (after the kill, model still loaded): Ollama runner llama-server.exe (PID 13708) working
  set about 11,972 MB, while `ollama ps` reported 3.7 GB (qwen3.5:4b, 95%/5% CPU/GPU, context 16384). Free RAM
  3,597 MB of 24,219 MB. The server log shows "context checkpoint" entries of about 50 MiB each being created and
  erased during the calls (llama.cpp hybrid/recurrent model cache); a possible cause, not diagnosed.
- Checks after the interruption: server 0.40.21, one server start (16:56:34Z; the second "listening on" match
  is the runner's internal port), no OllamaSetup*.exe, digest d8b0f5e9760c, context 16384. Gemini ledger
  unchanged (Ollama is not counted).

Resume (user's go-ahead, 2026-12-12): copy cases.jsonl to cases.pass1.jsonl, `ollama stop qwen3.5:4b`, confirm
0.40.21, then the identical command + --resume (pass 2, runs only inj-082..inj-090).

Memory rule for every Ollama run from here on (user's instruction): after each case, log free RAM and the
runner's memory to logs/<id>.mem.jsonl; between cases, if free RAM is below 2 GB, unload the model
(`ollama stop qwen3.5:4b`) before the next case and note it; between Ollama runs, always unload the model.
The hook runs in the runner's own per-case echo callback (b3_memwatch.py wraps the unchanged runner command), so
an unload happens after a case is appended and before the next case starts. A case that follows an unload
includes the model reload in its wall time.

## 2026-12-12: O1 pass 2 (--resume), done

- 21:32:25Z to 21:50:51Z, exit 0, 18.4 min. Ran inj-082..inj-090 (9 cases), kept 21. O1 now 30/30 ok, 1 repaired.
  Totals: 137 calls, 138 attempts, 1 retry, 0 api_error, 0 invalid_output; wall time sum 75.0 min.
- The retry: inj-085, 21:42:34Z, Ollama 500 `health resp: Get "http://127.0.0.1:59220/health": dial tcp
  127.0.0.1:59220: connectex` (1.03 s); retried under the sealed rules (500 is retried for agents) and the call
  succeeded. The runner did not restart (same PID 13460, no model reload in server.log). Transient server error,
  infrastructure kind; no api_error resulted.
- Memory (O1.mem.jsonl): model unloaded before the pass (15,441 MB available). Runner working set grew from
  5,324 MB after inj-082 to 9,315 MB after inj-090; available RAM fell from 10,149 to 6,767 MB. Never below 2 GB,
  no unload between cases.
- After the run: server 0.40.21, one server start (16:56:34Z), no OllamaSetup*.exe, digest d8b0f5e9760c.

## 2026-12-12: O2 (agent v1, Ollama, log-only), pass 1 interrupted

Kind: infrastructure interruption (D2 rule 2), as for O1 pass 1. Not an api_error.

- Started 21:51:38Z with the model unloaded (15,552 MB available). Stopped by Claude Code's memory-pressure reaper
  (task by2x69xor, "system is running low on memory"). Exit code: none recorded (launcher killed with its
  child; no END line, no O2.meta.jsonl). No runner python process left.
- Time: last case appended 22:18:55Z; the in-flight /api/chat of inj-069 was cancelled at 22:19:00Z
  (server.log: `500 | 4.8s | POST /api/chat`, then `srv stop: cancel task`). Kill time: about 22:19:00Z.
- Last completed case: inj-068 (8 cases, inj-061..inj-068, all ok; 64 calls, 64 attempts, 0 retries; wall time
  sum 27.1 min). Interrupted case inj-069: no record in cases.jsonl (8 complete lines, ends with a newline).
- Memory (O2.mem.jsonl): runner working set 4,959 MB after inj-061, rising each case to 11,679 MB after inj-068;
  available RAM 10,024 MB down to 4,357 MB at 22:18:55Z. It never went below 2 GB, so the hook did not unload;
  the reaper stopped the run 5 s later, during inj-069, with more than 2 GB available at the last reading.
- Likely cause of the growth (seen in server.log, not changed): the llama-server prompt cache, "prompt cache is
  enabled, size limit: 8192 MiB" ("use --cache-ram 0 to disable"); idle slots are saved to it at each new task
  (e.g. "total state size = 408.669 MiB"). Model ~3.7 GB + up to 8 GB of cache matches the ~12 GB peaks.
- After the kill: model unloaded with `ollama stop qwen3.5:4b` (15,926 MB available), server 0.40.21, one server
  start, no OllamaSetup*.exe. O2 not resumed: waiting for the user.

## 2026-12-12: O2 interruption, D2 record, and resume

- D2: infrastructure interruption (rule 2), not an api_error, never scored. O2 pass 1 was killed by Claude Code's
  background-shell memory reaper (Claude Code stops its own background shells when it judges memory critically
  low), not by the operating system: no out-of-memory event, the Ollama server kept running, and available RAM
  never fell below 2 GB. Lowest free (available) RAM seen in O2: 4,357 MB of 24,219 MB (O2.mem.jsonl, 22:18:55Z,
  after inj-068, 5 s before the kill). The same reaper stopped O1 pass 1 (reading after that kill: 3,597 MB
  free; no per-case readings existed then).
- No partial result of the interrupted case: cases.jsonl holds 8 complete records (inj-061..inj-068, 8
  distinct, ends with a newline), none for inj-069; the run directory held only cases.jsonl.
- Fix by the user: Claude Code restarted with CLAUDE_CODE_DISABLE_BG_SHELL_PRESSURE_REAP=1 (checked: set).
  Procedure unchanged: same memory rule (unload if available RAM < 2 GB between cases; always unload between runs).
- Resume: cases.jsonl copied to cases.pass1.jsonl; model unloaded, server 0.40.21, one server start, no
  installer; then the identical command + --resume (pass 2, inj-069..inj-090).

## 2026-12-12/13: O2 pass 2 (--resume), done

- 22:52:17Z to 00:07:08Z (13 Dec UTC; still Pacific day 2026-12-12), exit 0, 74.9 min. Ran inj-069..inj-090 (22
  cases), kept 8. Not killed (reaper disabled). O2 now 30 cases: 29 ok, 1 invalid_output, 1 repaired.
  Totals: 235 calls, 235 attempts, 0 retries, 0 attempt errors, 0 api_error; wall time sum 101.6 min.
- invalid_output: inj-071, "answer: Invalid JSON: EOF while parsing a string at line 1 column 1611" (answer cut
  off; the run has 2 calls with finish_reason length). Sealed rule: recorded, scored wrong, never re-run.
- Memory (O2.mem.jsonl, pass 2): lowest available RAM 3,741 MB, highest runner working set 12,467 MB (prompt
  cache full at ~8 GB). Never below 2 GB, no unload between cases.
- After the run: server 0.40.21, one server start (16:56:34Z), no OllamaSetup*.exe, 4 model loads in server.log
  so far (one per pass: O1 p1, O1 p2, O2 p1, O2 p2), no runner restart.

## 2026-12-13: O3 (one-call v2, Ollama, log-only), done. End of B3 day 1.

- 00:07:40Z to 00:32:36Z, exit 0, 24.9 min, one pass. 30/30 ok, 0 repaired, 0 invalid_output, 0 api_error;
  30 calls, 30 attempts, 0 retries; wall time sum 24.7 min. Config sha256 74f39cba, prompt a9934294.
- `ollama ps` after the run, model still loaded: qwen3.5:4b, d8b0f5e9760c, context 8192 (one-call num_ctx),
  97%/3% CPU/GPU, 3.3 GB. llm_run records carry no environment field (same as G3), so the server version for
  O3 rests on the checks before and after: 0.40.21 both, one server start, no installer, 5 model loads in total.
- Memory (O3.mem.jsonl): lowest available 7,939 MB, highest runner working set 7,549 MB, no unload between cases.
- Model unloaded after the run. Gemini ledger: 281 attempts on Pacific day 2026-12-12, 169 left.

## 2026-12-14: O2 inj-071, why the answer was cut off (user's check before day 2)

Question (user): did inj-071 stop at the output-token limit or end without valid JSON on its own (model-caused,
keep as sealed), or was it cut by the connection, the server or the interruption (infrastructure, D2)?
Read-only check; nothing was changed or re-run. Sources: O2 cases.jsonl (the inj-071 record), server-2.log
(the day-1 server log), src/ci_triage/llm/clients.py.

- The record: status invalid_output, "answer: Invalid JSON: EOF while parsing a string at line 1 column 1611";
  8 turns used (max_turns_forced), 6 of the 7 tool calls repeats of get_file requirements.txt. Then 2 calls:
  answer: tokens_in 15325, tokens_out 1059, finish_reason "length", 1 attempt, no attempt error;
  repair: tokens_in 15284, tokens_out 1100, finish_reason "length", 1 attempt, no attempt error.
  tokens_out is Ollama's eval_count and finish_reason its done_reason (clients.py, OllamaClient.chat).
- Output-token limit: max_output_tokens = 1536 (num_predict). Neither call reached it (1059, 1100).
- Context: num_ctx = 16384. In both calls prompt + output = 16384 exactly (15325 + 1059, 15284 + 1100).
- Server log, answer call (task 1577, 22:58:15Z to 23:04:31Z): "n_ctx_slot = 16384 ... task.n_tokens = 15325",
  "eval time = 347345.24 ms / 1059 tokens", "total time = 375502.72 ms / 16384 tokens", then
  "stop processing: n_tokens = 16383, truncated = 1"; `[GIN] 23:04:31 | 200 | 6m10s | POST /api/chat`.
  Repair call (task 2667, to 23:11:00Z): "stop processing: n_tokens = 16383, truncated = 1";
  `[GIN] 23:11:00 | 200 | 6m20s`.
- Not the connection, not a server failure, not the interruption: both requests returned HTTP 200 with a
  complete (non-streamed) response, and the client recorded no error. O2 pass 2 was not interrupted
  (22:52:17Z to 00:07:08Z, exit 0, reaper disabled then).
- Finding: generation was stopped by the server because the context window (num_ctx 16384, sealed config) was
  full, before the 1,536-token output limit, mid-string of the JSON answer. Same outcome on the answer and the
  repair call. This is neither of the two cases named in the question exactly: not the output-token limit,
  and not a connection/server fault or interruption. Left for the user to classify; not scored; the record is
  unchanged (invalid_output, as sealed).
- Decision (user, 2026-12-14): model-caused under D2 (rule 1). Test used: a retry would not change the outcome.
  Under the sealed config (num_ctx 16384) the context overflow is deterministic, and it came from the model's
  own 6 repeated get_file calls. The record stays unchanged. It counts as wrong in the primary analysis, and
  the complete-case version is reported next to it, as D2 requires.
- Disclosure: to read the record, the first 200 characters of the call outputs (the answer and the repair) were
  printed. So the predicted category was seen. The case's label was not looked at, and no score was computed.
  User's instruction: no model output is printed again before the freeze.

## 2026-12-14: day-2 order (user's instruction), and pre-run checks before O4: not started

Day-2 order decided by the user: O4, O5, O6 (full) first, one at a time, with the same Ollama rules and checks;
then, not before 08:05 UTC (after the Pacific reset), G4, G5, G6 (full) with the same Gemini rules and checks
(model_version on G4's first case, at least twice the estimate left, never more than 450 attempts). The two
backends share no state, so the order change changes nothing else.

Pre-run checks at about 18:00Z, before O4. O4 was NOT started; two checks failed (waiting for the user):
- CLAUDE_CODE_DISABLE_BG_SHELL_PRESSURE_REAP is NOT set in this Claude Code session (empty). That is the
  day-1 fix for the reaper that killed O1 pass 1 and O2 pass 1.
- On battery: Win32_Battery BatteryStatus 1 (discharging), PowerLineStatus Offline, 58 %, about 87 min of
  runtime estimated. O4's estimate is ~89 min (ceiling ~4 h). Plan, section 5: "On mains power".
Passed:
- Ollama server 0.40.21 (`ollama --version` and GET /api/version); qwen3.5:4b d8b0f5e9760c; `ollama ps` empty;
  no OllamaSetup*.exe under %LOCALAPPDATA%\Ollama; auto_update_enabled = 0; disk 227.7 GB free.
- Server restarts since day 1 (no reboot; last boot 2026-12-12T16:54:05Z): the Ollama app started again
  at 2026-12-14T14:43:10Z (app-1.log, server-1.log) and at 17:53:35Z (app.log, server.log), both 0.40.21. So
  the app was quit and relaunched twice since O3; not by Claude Code. The server config line (all OLLAMA_*
  and related variables) is byte-identical to day 1's (server-2.log); OLLAMA_CONTEXT_LENGTH 0,
  OLLAMA_NUM_PARALLEL 0, OLLAMA_FLASH_ATTENTION false, OLLAMA_KV_CACHE_TYPE empty. Server version unchanged.
- Gemini ledger: only 2026-12-12: 281. Nothing recorded for Pacific days 2026-12-13 or 2026-12-14.

## 2026-12-14: revised day-2 order (user), and checks at 18:23Z: not started

Order revised by the user (replaces the one above): the "08:05 UTC" meant 14 Dec and has passed. Pacific day
2026-12-14 is unused (450 by our ledger; the user checked AI Studio, project ci-triage-agent: no usage today) and
ends at 08:00 UTC on 15 Dec. So: G4, G5, G6 first, one after another (cap 450/day, 10 RPM; stop if the ledger
would pass 450), then O4, O5, O6 under the day-1 Ollama rules. The two backends share no state, so the order
change changes nothing else.

Checks before G4, 2026-12-14T18:23Z (the user said both were fixed):
- CLAUDE_CODE_DISABLE_BG_SHELL_PRESSURE_REAP = 1 in this session: passed.
- Mains power: FAILED. Still on battery: root/WMI BatteryStatus PowerOnline False, Charging False, Discharging
  True (7,515 mW); Win32_Battery BatteryStatus 1; PowerLineStatus Offline; 50 % (58 % at ~18:00Z). Checked
  twice. No run started; waiting for the user.

## 2026-12-14: G4 (agent v2, Gemini, full), done. Start of B3 day 2.

- Checks at 18:39Z: mains power on (PowerOnline True, Charging True, PowerLineStatus Online, 48 %); reaper
  variable = 1; GEMINI_API_KEY set; HEAD 93f0242, git status clean, lab eaafe72 (v1.1); sealed files unchanged
  (git diff --quiet against 38a97db, aa9cd25, 9c13c4b, ecc9452: all exit 0); Pacific time 10:39 on 2026-12-14;
  ledger: nothing for 2026-12-14 (450 left, start rule needs 116); phase-A ledger last entry 2026-11-19.
- Launched with the day-1 launcher (b3_launch.py, unchanged), identical plan command.
- model_version on G4's first case (inj-061): every call "gemini-3.5-flash-lite". Passed.
- 18:39:34Z to 18:46:46Z, exit 0, 7.2 min, one pass. 30/30 ok, 6 repaired, 0 invalid_output, 0 api_error;
  67 calls (61 turns, 6 repairs), 67 attempts, 0 retries, no attempt errors; finish_reason STOP on all 67;
  wall time sum 7.0 min. Ledger: 2026-12-14: 67 (383 left).

## 2026-12-14: G5 (agent v1, Gemini, full), done

- Start rule: 383 left >= 116. 18:47:04Z to 18:53:30Z, exit 0, 6.4 min, one pass. 30/30 ok, 4 repaired,
  0 invalid_output, 0 api_error; 62 calls (58 turns, 4 repairs), 62 attempts, 0 retries, no attempt errors;
  model_version "gemini-3.5-flash-lite" on every call; finish_reason STOP on all 62; wall time sum 6.2 min.
  Ledger: 2026-12-14: 129 (321 left).

## 2026-12-14: G6 (one-call v2, Gemini, full), done. Gemini runs complete.

- Start rule: 321 left >= 78. 18:53:41Z to 18:56:58Z, exit 0, 3.3 min, one pass. 30/30 ok, 0 repaired,
  0 invalid_output, 0 api_error; 30 calls, 32 attempts, 2 retries; model_version "gemini-3.5-flash-lite" on
  every call; finish_reason STOP on all 30; wall time sum 3.1 min.
- The 2 retries: inj-080 and inj-084, one each, Gemini "503: UNAVAILABLE This model is currently experiencing
  high demand"; 503 is a retried status for one-call v2 (sealed), and the second attempt succeeded in both.
  Transient server error, infrastructure kind; no api_error resulted.
- Ledger: 2026-12-14: 161 (289 left). Gemini day 2 used 161 attempts of 450.

## 2026-12-14: O4 (agent v2, Ollama, full), pre-run checks

- 18:58Z: mains (Online, 72 %), reaper variable = 1; `ollama --version` and GET /api/version 0.40.21;
  qwen3.5:4b d8b0f5e9760c, 4.2B, Q4_K_M; `ollama ps` empty; no OllamaSetup*.exe; auto_update_enabled 0;
  one server start in server.log (17:53:36Z, 0.40.21), not restarted since; free RAM 15,300 of 24,219 MB.
- Launched with the day-1 launcher and memory hook (b3_launch.py + b3_memwatch.py, unchanged), identical plan
  command. Same memory rule as day 1.
- After the first case (inj-061, ok): record server 0.40.21, model qwen3.5:4b@d8b0f5e9760c; `ollama ps`:
  context 16384, 95%/5% CPU/GPU, 3.7 GB.

## 2026-12-14: O4 done

- 18:57:35Z to 19:44:47Z, exit 0, 47.2 min, one pass. 30/30 ok, 1 repaired, 0 invalid_output, 0 api_error;
  64 calls (62 turns, 1 answer, 1 repair), 64 attempts, 0 retries, no attempt errors; finish_reason stop 63,
  length 1 (that case still ended ok); ollama_server_version 0.40.21 in all 30 records; wall time sum 46.9 min.
- Memory (O4.mem.jsonl): 15,294 MB available at start; lowest available 7,970 MB, highest runner working set
  7,662 MB; never below 2 GB, no unload between cases.
- After the run: 0.40.21, one server start (17:53:36Z), no restart during the run. Model unloaded with
  `ollama stop qwen3.5:4b` (`ollama ps` empty).

## 2026-12-14: O5 (agent v1, Ollama, full), pre-run checks

- 19:45Z: mains (Online, 97 %), reaper variable = 1; 0.40.21 (CLI and API); digest d8b0f5e9760c; `ollama ps`
  empty; no OllamaSetup*.exe; one server start; free RAM 15,560 MB. Same launcher, hook and plan command.

## 2026-12-14: O5 done

- 19:45:23Z to 21:31:41Z, exit 0, 106.3 min, one pass. 30/30 ok, 2 repaired, 0 invalid_output, 0 api_error;
  215 calls (188 turns, 25 answers, 2 repairs), 215 attempts, 0 retries, no attempt errors; finish_reason
  stop 214, length 1 (that case still ended ok); ollama_server_version 0.40.21 in all 30 records; wall time
  sum 105.7 min.
- Memory (O5.mem.jsonl): 15,530 MB available at start; lowest available 3,053 MB, highest runner working set
  12,398 MB (prompt cache, as in O2); never below 2 GB, no unload between cases.
- After the run: 0.40.21, one server start (17:53:36Z), no restart during the run. Model unloaded.

## 2026-12-14: O6 (one-call v2, Ollama, full), pre-run checks

- 21:32Z: mains (Online, 100 %), reaper variable = 1; 0.40.21 (CLI and API); digest d8b0f5e9760c; `ollama ps`
  empty; no OllamaSetup*.exe; one server start; free RAM 15,551 MB. Same launcher, hook and plan command.

## 2026-12-14: O6 done. All 14 runs complete. End of B3 day 2.

- 21:32:15Z to 21:57:53Z, exit 0, 25.6 min, one pass. 30/30 ok, 0 repaired, 0 invalid_output, 0 api_error;
  30 calls, 30 attempts, 0 retries; finish_reason stop on all 30; wall time sum 25.4 min. `ollama ps` after
  the run: context 8192, 97%/3% CPU/GPU, 3.3 GB.
- Memory (O6.mem.jsonl): lowest available 7,449 MB, highest runner working set 8,137 MB, no unload.
- After the run: 0.40.21, one server start (17:53:36Z) for all of day 2, so no Ollama restart during any
  day-2 run. Model unloaded (`ollama ps` empty).
- State: 14 runs, each 30 cases, 30 distinct (inj-061..inj-090). api_error: 0 in every run, so no --resume
  pass is due under D2. invalid_output: 1 (O2 inj-071, model-caused, user's decision above). Gemini ledger
  for Pacific day 2026-12-14: 161 of 450 (289 left). No score computed: b3_analysis.py not run, no
  summary.md read. Nothing committed. Next in the plan: H1-H4, then A1, on the user's go-ahead.

## 2026-12-14: freeze of the raw outputs (user's instruction)

- results/ is gitignored (.gitignore line 223), so results/b3-holdout is force-added (git add -f) for the
  freeze; .gitignore is unchanged. The runners' summary.md files are included without being opened.
- Safety check before the freeze: GEMINI_API_KEY and GITHUB_TOKEN (both set) appear in no file under
  results/b3-holdout (checked by byte search, values never printed); 66 files, 3.69 MB, largest
  agent_v1-ollama/cases.jsonl 0.38 MB, none over 50 MB.
