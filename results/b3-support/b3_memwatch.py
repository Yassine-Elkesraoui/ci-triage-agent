"""Run an unchanged B3 runner command with a memory hook between cases.

    python b3_memwatch.py <id> <module> <runner args...>      e.g. O1 ci_triage.evaluation.agent_run --config ...
    python b3_memwatch.py --selftest                          imports and measures only, runs nothing

The runner's run_cases() calls its `echo` callback right after a case is appended to cases.jsonl and before the
next case starts. The hook prints the same line (so the log is unchanged), then appends one JSON line to
results/b3-holdout/logs/<id>.mem.jsonl with available RAM and the Ollama runner's working set. If available RAM
is below 2 GB, it unloads the model (`ollama stop qwen3.5:4b`), waits until /api/ps lists no model, measures
again and records the unload, all before returning, so before the next case. Nothing else in the run changes.
"""
import csv
import ctypes
import io
import json
import os
import subprocess
import sys
import time
import urllib.request
from datetime import UTC, datetime

REPO = r"C:\Users\Pitbull\Documents\ci-triage-agent"
LOGS = os.path.join(REPO, "results", "b3-holdout", "logs")
MODEL = "qwen3.5:4b"
THRESHOLD_MB = 2048


class MEMORYSTATUSEX(ctypes.Structure):
    _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]


def ram_mb() -> tuple[int, int]:
    m = MEMORYSTATUSEX()
    m.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
    return m.ullAvailPhys // 2**20, m.ullTotalPhys // 2**20


def runner_mb() -> dict[str, int]:
    out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq llama-server.exe", "/FO", "CSV", "/NH"],
                         capture_output=True, text=True).stdout
    procs = {}
    for row in csv.reader(io.StringIO(out)):
        if len(row) >= 5 and row[0].lower() == "llama-server.exe":
            procs[row[1]] = int(row[4].replace("K", "").replace(",", "").replace(".", "").strip()) // 1024
    return procs


def loaded_models() -> list[str]:
    with urllib.request.urlopen("http://localhost:11434/api/ps", timeout=10) as r:
        return [m["name"] for m in json.load(r).get("models", [])]


def now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def snapshot() -> dict:
    avail, total = ram_mb()
    return {"avail_mb": avail, "total_mb": total, "runner_ws_mb": runner_mb()}


def unload() -> dict:
    subprocess.run(["ollama", "stop", MODEL], capture_output=True, text=True)
    t0 = time.perf_counter()
    while loaded_models() and time.perf_counter() - t0 < 120:
        time.sleep(1)
    return {"unloaded": not loaded_models(), "wait_s": round(time.perf_counter() - t0, 1)}


def make_hook(run_id: str):
    path = os.path.join(LOGS, f"{run_id}.mem.jsonl")

    def write(entry: dict) -> None:
        with open(path, "a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(entry) + "\n")

    def hook(line: str) -> None:
        print(line, flush=True)
        entry = {"id": run_id, "time": now(), "case": line.split(":", 1)[0], **snapshot(), "action": None}
        if entry["avail_mb"] < THRESHOLD_MB:
            entry["action"] = {"why": f"avail {entry['avail_mb']} MB < {THRESHOLD_MB} MB", **unload(),
                               "after": snapshot()}
        write(entry)

    write({"id": run_id, "time": now(), "case": "(start)", **snapshot(), "action": None})
    return hook


def main() -> None:
    if sys.argv[1:] == ["--selftest"]:
        import ci_triage.evaluation.agent_run as a
        import ci_triage.evaluation.llm_run as l
        print("echo kwdefault agent_run:", a.run_cases.__kwdefaults__["echo"])
        print("echo kwdefault llm_run:", l.run_cases.__kwdefaults__["echo"])
        print("snapshot:", snapshot(), "loaded:", loaded_models())
        return
    run_id, module, args = sys.argv[1], sys.argv[2], sys.argv[3:]
    mod = __import__(module, fromlist=["main"])
    mod.run_cases.__kwdefaults__["echo"] = make_hook(run_id)
    mod.main(args)


if __name__ == "__main__":
    main()
