"""The MCP server's C5 mode (``--submit``, ``--answer-only``, ``--state``): agent v2's answer tool and the loop rules
of agent v2 that a client's own loop cannot apply (``docs/c5-protocol.md``, section 2, as amended).

- **Tools.** The six log-only tools with exactly the name, description and input schema agent v2 was offered
  (``tool_specs(toolkit)``: the flattened schemas, not the toolkit's raw ones the C3 server serves), and
  ``submit_diagnosis`` exactly as agent v2's ``submit_spec()``. ``--answer-only`` lists ``submit_diagnosis`` only,
  as agent v2's answer turn offers.
- **Results.** A tool's result is ``render(toolkit.call(...))``, as agent v2's loop gave it. A repeated call (agent
  v2's ``call_key``) is answered with ``repeat_prefix(first turn)``, a newline, and the earlier result.
- **The answer.** The first valid ``submit_diagnosis`` (agent v2's ``validate_submission``) is the answer; every
  later call gets agent v2's own refusal (``NOT_RUN``). An invalid one gets agent v2's repair message with the
  errors, once; until the next submission other tools get the same message. A second invalid one: invalid_output.
- **Repeats.** Once the case has ``repeated_calls_to_answer`` repeated calls, calls in later turns, other than
  ``submit_diagnosis``, get agent v2's final-turn message (change c).
- **State.** Everything lives in the case's private folder (``--state``): ``case`` (the case id, read only here),
  ``turn`` (the current turn, written by the harness's request log), ``state.json`` (carried from the search
  session's server to the answer turn's) and ``calls.jsonl`` (every call). Nothing the client sees names the case.

This module imports agent v2's own helpers and texts; it changes none of them.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

from ci_triage.agent.config import LoadedAgentConfig, load_agent_config
from ci_triage.agent.loop import call_key, repeat_prefix, tool_specs
from ci_triage.agent.loop_v2 import NOT_RUN, SUBMIT, submit_spec, validate_submission
from ci_triage.labpaths import REPO_ROOT
from ci_triage.tools import NotAvailableResult, Toolkit, render

AGENT_V2 = REPO_ROOT / "configs" / "agent_v2.toml"
CASE_FILE, TURN_FILE, STATE_FILE, CALLS_FILE = "case", "turn", "state.json", "calls.jsonl"
CASE_ENDED = "not run: the case has ended"  # only after invalid_output, when the harness is already ending it
ACCEPTED = json.dumps({"accepted": True})


def spec_dict(spec: Any) -> dict[str, Any]:
    return {"name": spec.name, "description": spec.description, "input_schema": spec.parameters}


def agent_v2_definitions(toolkit: Toolkit, answer_only: bool = False) -> list[dict[str, Any]]:
    """What agent v2 was offered on a search turn (the mode's tools, then submit_diagnosis), or on its answer turn."""
    submit = spec_dict(submit_spec())
    return [submit] if answer_only else [*(spec_dict(s) for s in tool_specs(toolkit)), submit]


def read_case_id(state_dir: Path) -> str:
    return (Path(state_dir) / CASE_FILE).read_text(encoding="utf-8").strip()


def write_atomic(path: Path, text: str) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def current_turn(state_dir: Path) -> int | None:
    try:
        return int((Path(state_dir) / TURN_FILE).read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return None


class C5Tools:
    """The tools and rules of one case. ``call`` gives the text result, and logs the call."""

    def __init__(self, toolkit: Toolkit, state_dir: Path, *, answer_only: bool = False,
                 loaded: LoadedAgentConfig | None = None) -> None:
        self.toolkit = toolkit
        self.state_dir = Path(state_dir)
        self.answer_only = answer_only
        self.loaded = loaded or load_agent_config(AGENT_V2)
        self.state = self._load()

    # -- state ------------------------------------------------------------------------------------------------
    def _load(self) -> dict[str, Any]:
        return read_state(self.state_dir)

    def _save(self) -> None:
        save_state(self.state_dir, self.state)

    def _log(self, turn: int | None, name: str, arguments: Any, result: str, kind: str, **extra: Any) -> None:
        self.state["calls"] += 1
        entry = {"seq": self.state["calls"], "time": round(time.time(), 3), "turn": turn, "tool": name,
                 "arguments": arguments, "kind": kind, "result": result, "result_chars": len(result), **extra}
        with (self.state_dir / CALLS_FILE).open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")

    # -- tools ------------------------------------------------------------------------------------------------
    def definitions(self) -> list[dict[str, Any]]:
        return agent_v2_definitions(self.toolkit, self.answer_only)

    def call(self, name: str, arguments: dict[str, Any]) -> str:
        turn = current_turn(self.state_dir)
        result, kind, extra = self._answer(name, arguments, turn)
        self._log(turn, name, arguments, result, kind, **extra)
        self._save()
        return result

    def _answer(self, name: str, arguments: dict[str, Any], turn: int | None) -> tuple[str, str, dict[str, Any]]:
        state, prompt = self.state, self.loaded.prompt
        if state["outcome"] == "answered":  # agent v2's own refusal: the case has its answer
            return render(NotAvailableResult.of(f"{str(name)[:200]} call", NOT_RUN)), "refused_after_answer", {}
        if state["outcome"] is not None:
            return render(NotAvailableResult.of(f"{str(name)[:200]} call", CASE_ENDED)), "refused_case_ended", {}
        if name == SUBMIT:
            return self._submit(arguments, turn)
        offered = [d["name"] for d in self.definitions()]
        if name not in offered:  # the toolkit's unknown-tool answer, naming what is offered
            return render(NotAvailableResult.of(f"tool {str(name)[:200]!r}", f"unknown tool; tools are: "
                                                f"{', '.join(offered)}")), "not_offered", {}
        if state["repair_pending"]:
            return prompt.repair_message(state["last_errors"] or "invalid"), "refused_repair_pending", {}
        forced_after = state["repeat_forced_after"]
        if forced_after is not None and (turn is None or turn > forced_after):
            return prompt.final_turn or "", "refused_repeat_forced", {}
        key = call_key(name, arguments)
        if key in state["earlier"]:
            first_turn, first_seq, output = state["earlier"][key]
            state["repeated_calls"] += 1
            if state["repeated_calls"] >= (self.loaded.config.agent.repeated_calls_to_answer or 0) and \
                    state["repeat_forced_after"] is None:
                state["repeat_forced_after"] = turn if turn is not None else -1
            return f"{repeat_prefix(first_turn)}\n{output}", "repeat", {"repeat_of": first_seq}
        output = render(self.toolkit.call(name, arguments))
        state["earlier"][key] = [turn, state["calls"] + 1, output]
        return output, "tool", {}

    def _submit(self, arguments: dict[str, Any], turn: int | None) -> tuple[str, str, dict[str, Any]]:
        state, prompt = self.state, self.loaded.prompt
        diagnosis, errors = validate_submission(arguments)
        if diagnosis is not None:
            state.update(outcome="answered", answer=diagnosis.model_dump(mode="json"), answer_turn=turn,
                         repair_pending=False)
            return ACCEPTED, "submission_valid", {}
        state["invalid"] += 1
        state["last_errors"] = errors
        if state["repair_used"]:
            state.update(outcome="invalid_output", repair_pending=False)
            return prompt.repair_message(errors or "invalid"), "submission_invalid_final", {"errors": errors}
        state.update(repair_used=True, repair_pending=True, repair_due_turn=turn + 1 if turn is not None else None)
        return prompt.repair_message(errors or "invalid"), "submission_invalid", {"errors": errors}



def read_state(state_dir: Path) -> dict[str, Any]:
    path = Path(state_dir) / STATE_FILE
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {"outcome": None, "answer": None, "answer_turn": None, "invalid": 0, "repair_pending": False,
            "repair_used": False, "repair_due_turn": None, "last_errors": None, "repeated_calls": 0,
            "repeat_forced_after": None, "earlier": {}, "calls": 0}


def save_state(state_dir: Path, state: dict[str, Any]) -> None:
    write_atomic(Path(state_dir) / STATE_FILE, json.dumps(state, indent=1, ensure_ascii=False))


def mark_repair_used(state_dir: Path, errors: str | None, due_turn: int | None) -> None:
    """The harness gives the repair as a user turn (the model stopped with text, or an invalid submission came on
    the last search turn): the case's one repair is used now, on ``due_turn``, and only submit_diagnosis is
    answered."""
    state = read_state(state_dir)
    state.update(repair_used=True, repair_pending=True, repair_due_turn=due_turn, last_errors=errors)
    save_state(state_dir, state)


def mark_invalid_output(state_dir: Path, why: str) -> None:
    """The harness ends a case with no valid answer (a turn after the repair turn): invalid_output."""
    state = read_state(state_dir)
    if state["outcome"] is None:
        state.update(outcome="invalid_output", repair_pending=False, ended_by=why)
        save_state(state_dir, state)
