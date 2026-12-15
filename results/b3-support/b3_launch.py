"""Run one B3 command with its output going only to results/b3-holdout/logs/<id>.log (appended), and record
start, end and exit code in logs/<id>.meta.jsonl. Prints one line at the end, no run output.

    python b3_launch.py <id> <python args...>
"""
import json
import os
import subprocess
import sys
import time
from datetime import UTC, datetime

REPO = r"C:\Users\Pitbull\Documents\ci-triage-agent"
PY = os.path.join(REPO, ".venv", "Scripts", "python.exe")
LOGS = os.path.join(REPO, "results", "b3-holdout", "logs")


def now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def main() -> None:
    run_id, args = sys.argv[1], sys.argv[2:]
    os.makedirs(LOGS, exist_ok=True)
    env = dict(os.environ, PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8")
    start, t0 = now(), time.perf_counter()
    with open(os.path.join(LOGS, f"{run_id}.log"), "a", encoding="utf-8") as log:
        log.write(f"### {start} START {' '.join(args)}\n")
        log.flush()
        code = subprocess.run([PY, *args], cwd=REPO, env=env, stdout=log, stderr=subprocess.STDOUT).returncode
        end = now()
        log.write(f"### {end} END exit={code}\n")
    seconds = time.perf_counter() - t0
    with open(os.path.join(LOGS, f"{run_id}.meta.jsonl"), "a", encoding="utf-8") as meta:
        meta.write(json.dumps({"id": run_id, "args": args, "start": start, "end": end, "exit": code,
                               "seconds": round(seconds, 1)}) + "\n")
    print(f"{run_id} exit={code} start={start} end={end} took={seconds / 60:.1f} min")


if __name__ == "__main__":
    main()
