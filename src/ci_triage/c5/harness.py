"""C5's harness (``docs/c5-protocol.md``, sections 2 to 4, as amended): one fresh, isolated Claude Code session per
case, with only the C5 MCP server, agent v2's task text and bundle, and agent v2's turns, answer turn and repair.

Per case:
1. a run folder ``C:\\c5\\<12 random hex>`` (work, config, home, tmp), and a private folder with another random
   name under the output folder; the case id is only in the private folder's ``case`` file and in the harness log;
2. agent v2's system text and bundle, built by agent v2's own code on the case's replay;
3. the request log (``proxy.py``) on loopback, which also counts turns and refuses a turn the protocol does not
   allow;
4. the search session: ``claude -p`` with ``--max-turns`` (7), the server in ``--submit`` mode; it ends after a
   valid submission (the harness ends it);
5. if there is no answer yet, the answer turn: the same session resumed, the server in ``--answer-only`` mode, with
   agent v2's final-turn or repair message;
6. the files: the stream-json transcripts, the server's call log and the answer; the request log, session files and
   stderr stay in ``local``.

The plan token comes from ``C5_CLAUDE_OAUTH_TOKEN`` (the process or the user environment) and goes to each Claude
Code child only, as ``CLAUDE_CODE_OAUTH_TOKEN``. Nothing here prints or writes it.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ci_triage.agent.config import LoadedAgentConfig, load_agent_config
from ci_triage.agent.loop_v2 import NO_SUBMISSION
from ci_triage.c5.proxy import RecordingProxy, read_log
from ci_triage.mcpserver.c5 import (AGENT_V2, CASE_FILE, TURN_FILE, agent_v2_definitions, mark_invalid_output,
                                    mark_repair_used, read_state)
from ci_triage.predictors.base import CaseView
from ci_triage.predictors.llm_once import gather_bundle
from ci_triage.replay import Case, ReplaySource, load_cases, load_lab
from ci_triage.tools import Mode, Toolkit, make_toolkit

RUN_ROOT = Path("C:/c5")
SERVER = "triage"
MODEL, EFFORT = "claude-opus-5-5", "high"
SEARCH_TURNS = 7  # agent v2's max_turns (8) minus its answer turn
TOKEN_ENV = "C5_CLAUDE_OAUTH_TOKEN"
KEEP_ENV = ("SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT", "PATH", "SYSTEMDRIVE", "PROCESSOR_ARCHITECTURE",
            "NUMBER_OF_PROCESSORS", "OS", "PROGRAMFILES", "PROGRAMFILES(X86)", "PROGRAMW6432", "PROGRAMDATA",
            "COMMONPROGRAMFILES", "COMMONPROGRAMFILES(X86)", "COMMONPROGRAMW6432")
ISOLATION_ENV = {
    "ENABLE_CLAUDEAI_MCP_SERVERS": "false",
    "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1",
    "CLAUDE_CODE_DISABLE_CLAUDE_MDS": "1",
    "ENABLE_TOOL_SEARCH": "false",
    "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
    "DISABLE_AUTOUPDATER": "1",
}
SESSION_TIMEOUT_S = 1800


class RunStopped(Exception):
    """A fault that stops the whole run (no session of the case has started, or the protocol says the remaining
    cases wait)."""


# -- the token -----------------------------------------------------------------------------------------------------
def read_token() -> str | None:
    """The plan token, from the process environment or the user environment (Windows registry). Never printed."""
    token = os.environ.get(TOKEN_ENV)
    if token:
        return token
    if sys.platform == "win32":
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
                value, _ = winreg.QueryValueEx(key, TOKEN_ENV)
                return str(value) or None
        except OSError:
            return None
    return None


# -- the case and its evidence -------------------------------------------------------------------------------------
def load_case(case_id: str, dev: bool) -> tuple[Case, Any]:
    lab = load_lab()
    cases = {c.case_id: c for c in load_cases(lab, added_in="1.0" if dev else "1.1")}
    if case_id not in cases:
        raise ValueError(f"{case_id} is not a {'v1.0 development' if dev else 'holdout'} case")
    return cases[case_id], lab


def agent_v2_toolkit(case: Case, lab: Any) -> Toolkit:
    """A toolkit of the case's scope, as phase B's runners made it."""
    return make_toolkit(ReplaySource(case, lab), case.eval_commit, Mode.LOG_ONLY)


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def banked_bundle(case_id: str) -> str | None:
    """Agent v2's own first user turn for a holdout case, from its banked Gemini log-only record (B3)."""
    from ci_triage.labpaths import REPO_ROOT

    path = REPO_ROOT / "results" / "b3-holdout" / "agent_v2-gemini-log-only" / "cases.jsonl"
    if not path.exists():
        return None
    for line in path.read_text(encoding="utf-8").splitlines():
        record = json.loads(line)
        if record.get("case_id") == case_id:
            return record.get("user_message")
    return None


def agent_v2_bundle(case: Case, lab: Any, loaded: LoadedAgentConfig) -> tuple[str, Toolkit]:
    """Agent v2's first user turn for the case, by agent v2's own code (``ToolAgentV2.run``), and its toolkit."""
    toolkit = agent_v2_toolkit(case, lab)
    one_call = loaded.bundle
    bundle = gather_bundle(CaseView(run_id=case.eval_run_id), toolkit, one_call.config.budget, len(one_call.prompt.system),
                           one_call.config.generation.max_output_tokens)
    return bundle.user_message(), toolkit


# -- folders, config, environment, command -------------------------------------------------------------------------
@dataclass
class Folders:
    run: Path
    private: Path

    @property
    def work(self) -> Path:
        return self.run / "work"

    @property
    def config(self) -> Path:
        return self.run / "config"

    @property
    def home(self) -> Path:
        return self.run / "home"

    @property
    def tmp(self) -> Path:
        return self.run / "tmp"


def make_folders(case_id: str, local_root: Path, run_root: Path = RUN_ROOT) -> Folders:
    """New random folders; only ``private/case`` names the case."""
    run = Path(run_root).resolve() / secrets.token_hex(6)
    private = Path(local_root).resolve() / secrets.token_hex(6)  # absolute: the server runs in the session's folder
    for path in (run / "work", run / "config", run / "home", run / "tmp", private):
        path.mkdir(parents=True, exist_ok=False)
    (private / CASE_FILE).write_text(case_id, encoding="utf-8")
    return Folders(run, private)


def ancestor_problems(folder: Path) -> list[str]:
    """Anything Claude Code could read as instructions or settings in ``folder`` or a parent."""
    problems = []
    for parent in [folder, *folder.parents]:
        for name in ("CLAUDE.md", "CLAUDE.local.md", ".claude", ".mcp.json", ".git"):
            if (parent / name).exists():
                problems.append(str(parent / name))
    return problems


def mcp_config(folders: Folders, *, answer_only: bool, dev: bool) -> dict[str, Any]:
    args = ["-m", "ci_triage.mcpserver", "--source", "replay", "--state", str(folders.private), "--no-diagnose",
            "--submit", "--no-instructions", *(["--answer-only"] if answer_only else []), *(["--dev"] if dev else [])]
    return {"mcpServers": {SERVER: {"type": "stdio", "command": sys.executable, "args": args,
                                    "env": {"TRACING": "0", "PYTHONIOENCODING": "utf-8"}}}}


def child_env(folders: Folders, token: str, base_url: str | None, source: dict[str, str] | None = None) -> dict[str, str]:
    """The Claude Code child's whole environment: system basics, the case's own folders, the isolation switches,
    the request log and the token. Nothing else from this machine's environment."""
    source = os.environ if source is None else source
    env = {k: v for k, v in source.items() if k.upper() in KEEP_ENV}
    for name in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA"):
        env[name] = str(folders.home)
    env["TEMP"] = env["TMP"] = str(folders.tmp)
    env["CLAUDE_CONFIG_DIR"] = str(folders.config)
    env.update(ISOLATION_ENV)
    if base_url:
        env["ANTHROPIC_BASE_URL"] = base_url
    env["CLAUDE_CODE_OAUTH_TOKEN"] = token
    return env


def claude_command(claude: str, *, system: str, mcp_json: Path, max_turns: int, session_id: str,
                   resume: bool, model: str = MODEL, effort: str = EFFORT) -> list[str]:
    return [claude, "-p", "--output-format", "stream-json", "--verbose",
            "--model", model, "--effort", effort,
            "--system-prompt", system,
            "--tools", "",
            "--strict-mcp-config", "--mcp-config", str(mcp_json),
            "--allowedTools", f"mcp__{SERVER}",
            "--permission-mode", "dontAsk", "--permission-prompts", "none",
            "--restricted", "--disable-slash-commands", "--no-chrome",
            *(["--resume", session_id] if resume else ["--session-id", session_id]),
            "--max-turns", str(max_turns)]


def kill_tree(pid: int) -> None:
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(pid)], capture_output=True)
    else:
        try:
            os.kill(pid, 9)
        except OSError:
            pass


# -- one session ---------------------------------------------------------------------------------------------------
@dataclass
class Session:
    label: str
    prompt_kind: str  # bundle, final_turn, repair
    max_turns: int
    transcript: Path
    started: float = 0.0
    ended: float = 0.0
    exit_code: int | None = None
    ended_by_harness: str | None = None
    server_status: str | None = None  # the MCP server's status in the init event
    result: dict[str, Any] | None = None
    first_turn: int = 0
    last_turn: int = 0

    def summary(self) -> dict[str, Any]:
        result = self.result or {}
        return {"label": self.label, "prompt": self.prompt_kind, "max_turns": self.max_turns,
                "wall_time_s": round(self.ended - self.started, 1), "exit_code": self.exit_code,
                "ended_by_harness": self.ended_by_harness, "result_subtype": result.get("subtype"),
                "num_turns": result.get("num_turns"), "turns": [self.first_turn, self.last_turn],
                "total_cost_usd_notional": result.get("total_cost_usd")}


@dataclass
class CaseRun:
    case_id: str
    dev: bool
    out: Path  # the case's output folder
    claude: str = "claude"
    search_turns: int = SEARCH_TURNS
    gate_limit: int | None = None  # the last search turn the request log lets through (None: no gate limit)
    use_proxy: bool = True
    run_root: Path = RUN_ROOT
    sessions: list[Session] = field(default_factory=list)
    session_limit: int | None = None  # the current session's last allowed turn (set by run_session)
    failure: dict[str, Any] | None = None  # set when a session ended on a plan limit or another API error


def run_session(run: CaseRun, folders: Folders, proxy: RecordingProxy | None, token: str, *, system: str,
                prompt: str, prompt_kind: str, max_turns: int, session_id: str, resume: bool, answer_only: bool,
                label: str) -> Session:
    mcp_json = folders.run / f"mcp-{label}.json"
    mcp_json.write_text(json.dumps(mcp_config(folders, answer_only=answer_only, dev=run.dev), indent=1),
                        encoding="utf-8")
    base_url = f"http://127.0.0.1:{proxy.address[1]}" if proxy is not None else None
    env = child_env(folders, token, base_url)
    command = claude_command(run.claude, system=system, mcp_json=mcp_json, max_turns=max_turns,
                             session_id=session_id, resume=resume)
    session = Session(label, prompt_kind, max_turns, run.out / f"transcript-{label}.jsonl")
    session.first_turn = (proxy.turns if proxy is not None else 0) + 1
    stderr_path = run.out / "local" / f"stderr-{label}.txt"
    session.started = time.time()
    proc = subprocess.Popen(command, cwd=folders.work, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=stderr_path.open("wb"), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    run._current_pid = proc.pid  # type: ignore[attr-defined] - for the gate
    watchdog = threading.Timer(SESSION_TIMEOUT_S, lambda: (kill_tree(proc.pid), setattr(session, "ended_by_harness",
                                                                                        "timeout")))
    watchdog.start()
    assert proc.stdin is not None and proc.stdout is not None
    run.session_limit = session.first_turn - 1 + max_turns  # the request log lets no later turn through
    proc.stdin.write(prompt.encode("utf-8"))
    proc.stdin.close()
    seen_messages: set[str] = set()
    with session.transcript.open("wb") as out:
        for raw in proc.stdout:
            out.write(raw)
            out.flush()
            try:
                event = json.loads(raw.decode("utf-8"))
            except ValueError:
                continue
            if event.get("type") == "system" and event.get("subtype") == "init":
                session.server_status = next((s.get("status") for s in event.get("mcp_servers") or []
                                              if s.get("name") == SERVER), "missing")
            if event.get("type") == "result":
                session.result = {k: event.get(k) for k in ("subtype", "num_turns", "total_cost_usd", "is_error",
                                                            "duration_ms", "duration_api_ms", "usage")}
                if event.get("is_error") and event.get("subtype") != "error_max_turns":
                    session.result["error_text"] = str(event.get("result"))[:1000]  # an error message, not an answer
            if proxy is None and event.get("type") == "assistant":  # the turn file without the request log
                message_id = (event.get("message") or {}).get("id")
                if message_id and message_id not in seen_messages:
                    seen_messages.add(message_id)
                    (folders.private / TURN_FILE).write_text(str(session.first_turn - 1 + len(seen_messages)),
                                                             encoding="utf-8")
            outcome = read_state(folders.private)["outcome"] if event.get("type") == "user" else None
            if outcome is not None:  # the answer (or invalid_output) is settled and its result delivered: end it
                session.ended_by_harness = session.ended_by_harness or outcome
                kill_tree(proc.pid)
                break
    try:
        proc.wait(timeout=60)
    except subprocess.TimeoutExpired:
        kill_tree(proc.pid)
        proc.wait(timeout=30)
    watchdog.cancel()
    session.exit_code = proc.returncode
    session.ended = time.time()
    session.last_turn = proxy.turns if proxy is not None else session.first_turn - 1 + len(seen_messages)
    run.sessions.append(session)
    return session


# -- one case ------------------------------------------------------------------------------------------------------
def check_bundle_against_banked(case_id: str, bundle: str) -> None:
    """The pre-session bundle check (bundle-check amendment): a holdout case's bundle must have the SHA-256 of agent
    v2's banked ``user_message``. A missing record, a record with no text, or a different hash stops the whole
    run before any model request."""
    banked = banked_bundle(case_id)
    if not banked:
        raise RunStopped(f"bundle check: agent v2's banked record for {case_id} is missing or holds no bundle text")
    if sha256(banked) != sha256(bundle):
        raise RunStopped(f"bundle check: {case_id}'s bundle SHA-256 {sha256(bundle)[:12]} differs from agent v2's "
                         f"banked {sha256(banked)[:12]}")


def make_gate(run: CaseRun, state_dir: Path):  # noqa: ANN201
    """The request log asks this before sending each new turn upstream."""
    def gate(turn: int) -> bool:
        state = read_state(state_dir)
        allowed = True
        if state["outcome"] is not None:
            allowed = False
        elif state.get("repair_pending") and state.get("repair_due_turn") and turn > state["repair_due_turn"]:
            mark_invalid_output(state_dir, f"turn {turn} came after the repair turn {state['repair_due_turn']}")
            allowed = False
        elif run.gate_limit is not None and turn > (run.session_limit if run.session_limit is not None
                                                    else run.gate_limit):
            allowed = False
        if not allowed and getattr(run, "_current_pid", None):
            threading.Timer(0.5, kill_tree, args=(run._current_pid,)).start()  # type: ignore[attr-defined]
        return allowed
    return gate


LIMIT_TEXT = re.compile(r"limit", re.IGNORECASE)


def session_failure(session: Session, log_path: Path | None) -> dict[str, Any] | None:
    """Did the session end on a plan limit or another API error (after Claude Code's own retries)? None if it ended
    normally: the harness ended it, it hit the turn limit, or it stopped with no error."""
    if session.ended_by_harness == "timeout":
        return {"kind": "api_error", "detail": "the session timed out", "statuses": []}
    if session.ended_by_harness:
        return None
    result = session.result
    if result is not None and (not result.get("is_error") or result.get("subtype") == "error_max_turns"):
        return None
    window = [e for e in (read_log(log_path) if log_path is not None else [])
              if e.get("start", 0) >= session.started - 1 and not e.get("refused")]
    statuses = [e.get("status") for e in window]
    bodies = " ".join(str(e.get("response") or "")[:300] for e in window if (e.get("status") or 0) >= 400)
    text = (result or {}).get("error_text") or ("no result event" if result is None else "")
    limit = 429 in statuses or bool(LIMIT_TEXT.search(text))
    return {"kind": "limit" if limit else "api_error", "detail": f"{text} {bodies}".strip()[:1500],
            "statuses": statuses}


def run_case(run: CaseRun, *, harness_log: Path, local_root: Path) -> dict[str, Any]:
    token = read_token()
    if not token:
        raise SystemExit(f"{TOKEN_ENV} set: False")
    loaded = load_agent_config(AGENT_V2)
    case, lab = load_case(run.case_id, run.dev)
    bundle, _ = agent_v2_bundle(case, lab, loaded)
    if not run.dev:  # before any folder, request log or session
        check_bundle_against_banked(run.case_id, bundle)
    run.out.mkdir(parents=True, exist_ok=False)
    (run.out / "local").mkdir()
    folders = make_folders(run.case_id, local_root, run_root=run.run_root)
    problems = ancestor_problems(folders.work) + [str(p) for p in folders.config.iterdir()]
    if problems:
        shutil.rmtree(folders.run, ignore_errors=True)
        raise SystemExit(f"the run folder is not clean: {problems}")
    with harness_log.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"time": time.time(), "case": run.case_id, "dev": run.dev, "run_folder": folders.run.name,
                            "private_folder": folders.private.name, "out": run.out.name}) + "\n")

    state_dir = folders.private
    gate = make_gate(run, state_dir)
    log_path = run.out / "local" / "requests.jsonl" if run.use_proxy else None

    proxy = None
    if run.use_proxy:
        proxy = RecordingProxy(log_path, state_dir / TURN_FILE, gate=gate,
                               refuse_other_messages=True)
        proxy.start()
    session_id = str(uuid.uuid4())
    prompt = loaded.prompt
    try:
        search = run_session(run, folders, proxy, token, system=prompt.system, prompt=bundle, prompt_kind="bundle",
                             max_turns=run.search_turns, session_id=session_id, resume=False, answer_only=False,
                             label="1-search")
        if search.server_status != "connected":  # a setup fault: no resume, the case stops here
            mark_invalid_output(state_dir, f"setup fault: the MCP server is {search.server_status}")
        for attempt in range(3):  # the answer turn, then at most the repair
            state = read_state(state_dir)
            if state["outcome"] is not None:
                break
            last = run.sessions[-1]
            if proxy is not None and any(t >= last.first_turn for t in proxy.refused):
                mark_invalid_output(state_dir, "the request log refused a turn past the session's turn limit")
                break
            failure = session_failure(last, log_path)
            if failure is not None:  # a plan limit or an API error: this attempt is cut off, and not graded
                run.failure = failure
                mark_invalid_output(state_dir, f"cut off: {failure['kind']}")
                break
            if last.prompt_kind == "repair":  # the repair was the case's last chance
                mark_invalid_output(state_dir, "no valid answer after the repair")
                break
            if last.server_status != "connected":
                mark_invalid_output(state_dir, f"setup fault: the MCP server is {last.server_status}")
                break
            subtype = (last.result or {}).get("subtype")
            next_turn = (proxy.turns if proxy is not None else last.last_turn) + 1
            if state["repair_pending"]:  # an invalid submission on the last turn of the session
                message, kind, turns = prompt.repair_message(state["last_errors"] or "invalid"), "repair", 1
                mark_repair_used(state_dir, state["last_errors"], next_turn)
            elif subtype == "success":  # the model stopped with text and no submission
                if state["repair_used"]:
                    mark_invalid_output(state_dir, "a reply with no submission after the repair")
                    break
                message, kind, turns = prompt.repair_message(NO_SUBMISSION), "repair", 1
                mark_repair_used(state_dir, NO_SUBMISSION, next_turn)
            elif attempt == 0:  # the turn limit (or the repeat rule): agent v2's answer turn
                message, kind = prompt.final_turn or "", "final_turn"
                turns = 1 if state["repair_used"] else 2
            else:
                mark_invalid_output(state_dir, f"no valid answer after the answer turn ({subtype})")
                break
            run_session(run, folders, proxy, token, system=prompt.system, prompt=message, prompt_kind=kind,
                        max_turns=turns, session_id=session_id, resume=True, answer_only=True,
                        label=f"{2 + attempt}-{kind}")
        state = read_state(state_dir)
        if state["outcome"] is None:
            mark_invalid_output(state_dir, "no valid answer")
    finally:
        if proxy is not None:
            proxy.stop()
    return finish_case(run, folders, bundle, search)


def finish_case(run: CaseRun, folders: Folders, bundle: str, search: Session) -> dict[str, Any]:
    """Keep the files, then remove the run folder. The session files go to ``local``."""
    state = read_state(folders.private)
    answer = {"status": "ok" if state["outcome"] == "answered" else "invalid_output", "diagnosis": state["answer"],
              "answer_turn": state["answer_turn"], "repaired": state["repair_used"] and state["outcome"] == "answered",
              "invalid_submissions": state["invalid"], "repeated_calls": state["repeated_calls"],
              "ended_by": state.get("ended_by")}
    (run.out / "answer.json").write_text(json.dumps(answer, indent=1, ensure_ascii=False), encoding="utf-8")
    calls = folders.private / "calls.jsonl"
    if calls.exists():
        shutil.copy2(calls, run.out / "calls.jsonl")
    if (folders.private / "state.json").exists():
        shutil.copy2(folders.private / "state.json", run.out / "local" / "state.json")
    for path in folders.config.rglob("*.jsonl"):
        shutil.copy2(path, run.out / "local" / f"session-{path.name}")
    for path in folders.run.glob("mcp-*.json"):
        shutil.copy2(path, run.out / "local" / path.name)
    meta = {"case_dev": run.dev, "sessions": [s.summary() for s in run.sessions],
            "failure_kind": run.failure["kind"] if run.failure else None,
            "bundle_sha256": hashlib.sha256(bundle.encode("utf-8")).hexdigest(),
            "bundle_chars": len(bundle), "model": MODEL, "effort": EFFORT,
            "run_folder_files": sorted(str(p.relative_to(folders.run)) for p in folders.run.rglob("*") if p.is_file())}
    (run.out / "local" / "meta.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    run._run_folder = folders.run  # type: ignore[attr-defined] - scanned for the token, then removed
    return {"answer": answer, "meta": meta, "folders": folders}
