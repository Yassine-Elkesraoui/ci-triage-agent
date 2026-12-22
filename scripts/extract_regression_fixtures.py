"""Extract the C4 regression fixtures from the banked phase A/B results (``results/``, gitignored) into
``tests/data/regression/`` (committed), so CI can check the banked outputs with no access to ``results/``.

    python scripts/extract_regression_fixtures.py

Writes:
- ``rules.jsonl``: rules v1 on all 90 cases, both modes (180 lines). Each line holds the case id, the mode, the
  banked diagnosis exactly as banked, and the banked tool calls (tool, arguments, output size, availability), from:
  - ``results/rules`` and ``results/rules-log-only``: the 60 v1.0 cases;
  - ``results/b3-holdout/rules`` and ``results/b3-holdout/rules-log-only``: the 30 holdout cases.
- ``hybrid.json``: hybrid v1 (Gemini, log-only) on six holdout cases that agent v2 decided. Each holds the banked
  hybrid diagnosis (``b3-holdout/hybrid_v1-gemini-log-only``) and what agent v2's banked record
  (``b3-holdout/agent_v2-gemini-log-only``) holds of each Gemini answer: per turn, the tool calls with their
  arguments and whether it submitted, and whether a repair call followed. The test rebuilds the model's answers
  from that. Gemini is not called.

No label is copied: no true category, no grade, no case description. Each source file's sha256 is recorded with it,
and the holdout files are checked against ``results/b3-holdout/MANIFEST*.sha256`` first.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results"
OUT = ROOT / "tests" / "data" / "regression"
RULES = {("v1.0", "full"): "rules/cases.jsonl", ("v1.0", "log-only"): "rules-log-only/cases.jsonl",
         ("holdout", "full"): "b3-holdout/rules/cases.jsonl",
         ("holdout", "log-only"): "b3-holdout/rules-log-only/cases.jsonl"}
HYBRID = "b3-holdout/hybrid_v1-gemini-log-only/cases.jsonl"
AGENT = "b3-holdout/agent_v2-gemini-log-only/cases.jsonl"
HYBRID_CASES = ("inj-061", "inj-064", "inj-067", "inj-073", "inj-077", "inj-079")  # plain x4, a repair, max_turns
CALL_KEYS = ("tool", "arguments", "output_chars", "available")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check_manifests() -> None:
    for manifest in sorted((RESULTS / "b3-holdout").glob("MANIFEST*.sha256")):
        for line in manifest.read_text(encoding="utf-8").splitlines():
            digest, name = line.split(maxsplit=1)
            path = RESULTS / "b3-holdout" / name.strip()
            if path.is_file() and sha256(path) != digest:
                raise SystemExit(f"{path} does not match {manifest.name}")


def rows(relative: str) -> list[dict]:
    return [json.loads(line) for line in (RESULTS / relative).read_text(encoding="utf-8").splitlines() if line]


def main() -> None:
    check_manifests()
    OUT.mkdir(parents=True, exist_ok=True)
    lines = []
    for (case_set, mode), relative in RULES.items():
        source = {"file": f"results/{relative}", "sha256": sha256(RESULTS / relative)}
        for row in rows(relative):
            lines.append({"case_id": row["case_id"], "set": case_set, "mode": mode, "diagnosis": row["diagnosis"],
                          "calls": [{k: call[k] for k in CALL_KEYS} for call in row["calls"]], "source": source})
    (OUT / "rules.jsonl").write_text("".join(json.dumps(line, ensure_ascii=False) + "\n" for line in lines),
                                     encoding="utf-8", newline="\n")

    hybrid = {row["case_id"]: row for row in rows(HYBRID)}
    agent = {row["case_id"]: row for row in rows(AGENT)}
    cases = []
    for case_id in HYBRID_CASES:
        h, a = hybrid[case_id], agent[case_id]
        if h["decided_by"] != "agent_v2" or h["result"]["diagnosis"] != a["result"]["diagnosis"]:
            raise SystemExit(f"{case_id}: the hybrid's banked diagnosis is not agent v2's")
        cases.append({
            "case_id": case_id, "decided_by": h["decided_by"], "rule": h["rule"], "status": h["status"],
            "diagnosis": h["result"]["diagnosis"],
            "turns": [{"turn": t["turn"], "submitted": t["submitted"], "forced": t["forced"]} for t in a["turns"]],
            "tool_calls": [{"turn": c["turn"], "name": c["name"], "arguments": c["arguments"],
                            "output_chars": c["output_chars"]} for c in a["tool_calls"]],
            "repaired": a["repaired"], "llm_purposes": [c["purpose"] for c in a["llm_calls"]],
            "model": a["llm_calls"][0]["requested_model"],
        })
    payload = {"sources": {name: {"file": f"results/{name}", "sha256": sha256(RESULTS / name)} for name in (HYBRID, AGENT)},
               "cases": cases}
    (OUT / "hybrid.json").write_text(json.dumps(payload, indent=1, ensure_ascii=False) + "\n", encoding="utf-8",
                                     newline="\n")
    print(f"wrote {len(lines)} rules lines and {len(cases)} hybrid cases to {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
