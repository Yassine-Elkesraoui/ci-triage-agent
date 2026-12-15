"""Status of one B3 run, without any score: cases, statuses, error types, model calls, attempts, time, versions.
Reads cases.jsonl as raw JSON and never looks at the graded result (only its presence and its error field).

    python b3_status.py <run dir name> <run id>
"""
import json
import os
import re
import sys
from collections import Counter

REPO = r"C:\Users\Pitbull\Documents\ci-triage-agent"
ROOT = os.path.join(REPO, "results", "b3-holdout")
SCORE_WORDS = re.compile(r"correct|macro|accuracy|f1|recall|precision|brier", re.IGNORECASE)


def main() -> None:
    name, run_id = sys.argv[1], sys.argv[2]
    path = os.path.join(ROOT, name, "cases.jsonl")
    rows = [json.loads(line) for line in open(path, encoding="utf-8") if line.strip()]
    ids = [r["case_id"] for r in rows]
    print(f"run {run_id} ({name}): {len(rows)} cases recorded, {len(set(ids))} distinct, "
          f"{ids[0] if ids else '-'}..{ids[-1] if ids else '-'}")
    if rows and "llm_calls" not in rows[0]:  # rules: CaseResult lines
        raised = sum(r.get("error") is not None for r in rows)
        print(f"  predictor raised: {raised}; wall time sum {sum(r.get('wall_time_s', 0) for r in rows):.1f} s")
    else:
        status = Counter(r["status"] for r in rows)
        calls = [c for r in rows for c in r["llm_calls"]]
        errors = Counter(e[:90] for c in calls for e in c.get("attempt_errors", []))
        print(f"  status: {dict(status)}; repaired: {sum(r.get('repaired', False) for r in rows)}")
        for r in rows:
            if r["status"] == "api_error":
                print(f"  api_error {r['case_id']}: {(r.get('error') or '')[:160]}")
        print(f"  model calls {len(calls)} ({dict(Counter(c['purpose'] for c in calls))}); attempts "
              f"{sum(c['attempts'] for c in calls)}; retries {sum(c['retries'] for c in calls)}")
        print(f"  attempt errors: {dict(errors) or 'none'}")
        print(f"  model_version served: {sorted({str(c.get('model_version')) for c in calls})}")
        thoughts = [c.get("thoughts_tokens") for c in calls]
        print(f"  thoughts_tokens: none={sum(t is None for t in thoughts)}, max={max((t for t in thoughts if t), default=0)}")
        print(f"  finish_reason: {dict(Counter(str(c.get('finish_reason')) for c in calls))}")
        servers = Counter(str(r.get("environment", {}).get("ollama_server_version")) for r in rows)
        if any(k != "None" for k in servers):
            print(f"  ollama_server_version in records: {dict(servers)}")
        print(f"  wall time sum {sum(r['wall_time_s'] for r in rows) / 60:.1f} min")
    ledger = os.path.join(ROOT, "llm_call_ledger.json")
    if os.path.isfile(ledger):
        print(f"  ledger: {json.load(open(ledger, encoding='utf-8'))}")
    log = os.path.join(ROOT, "logs", f"{run_id}.log")
    tail = [line.rstrip() for line in open(log, encoding="utf-8")
            if not SCORE_WORDS.search(line) and not re.match(r"^inj-\d+: ", line)]
    print("  log (no per-case or score lines), last 6:")
    for line in tail[-6:]:
        print("   ", line[:200])


if __name__ == "__main__":
    main()
