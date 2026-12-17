"""C2a's local dry run: start the webhook service, send it a correctly signed ``workflow_run`` delivery for a real
failed run, and report what it did.

    python scripts/send_test_webhook.py --run-id 45670616233 --log <file for the service's output>

- **Secret.** A temporary webhook secret is generated here, in memory. It is passed only to the service process
  this script starts, and is never printed or written.
- **The service** is ``python -m ci_triage.service`` on 127.0.0.1 with ``DRY_RUN=1``: it prints the comment and
  posts nothing.
- **Payload.** The run's own JSON (``GET /actions/runs/{id}``, read token), wrapped as GitHub wraps it in a
  ``workflow_run`` ``completed`` delivery.
- **Deliveries.** One with a wrong signature (expects 401), then the signed one (expects 202, answered within a
  second), then the same delivery again (expects "duplicate").
- **Report.** It waits for the record and reports what it says. The record and the service's output are searched
  for every secret, and only True/False is printed.

Needs ``GITHUB_TOKEN`` (read) and ``GEMINI_API_KEY``. A rule-7 run costs agent v2's calls, at most 8 turns plus one
repair call, under the 450-a-day cap.
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from ci_triage.live import LAB_REPO, GitHubClient
from ci_triage.service.records import read_record
from ci_triage.service.settings import RECORDS_DIR, SECRET_ENVS
from ci_triage.service.signature import sign


def send(url: str, body: bytes, headers: dict[str, str]) -> tuple[int, dict, float]:
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    start = time.perf_counter()
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            status, text = response.status, response.read()
    except urllib.error.HTTPError as error:
        status, text = error.code, error.read()
    return status, json.loads(text or b"{}"), time.perf_counter() - start


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--repo", default=LAB_REPO)
    parser.add_argument("--run-id", type=int, required=True)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--log", required=True, help="file for the service's stdout and stderr")
    parser.add_argument("--wait", type=float, default=900, help="seconds to wait for the record")
    args = parser.parse_args()

    read = GitHubClient(os.environ.get("GITHUB_TOKEN"))
    print(f"GITHUB_TOKEN set: {read.token_set}, GEMINI_API_KEY set: {bool(os.environ.get('GEMINI_API_KEY'))}")
    run = read.get(f"/repos/{args.repo}/actions/runs/{args.run_id}").json()
    attempt = int(run.get("run_attempt") or 1)
    print(f"run {run['id']}: {run['status']}/{run['conclusion']}, attempt {attempt}, head {run['head_sha']}, "
          f"pull requests: {[p.get('number') for p in run.get('pull_requests') or []]}")
    existing = read_record(RECORDS_DIR, args.repo, args.run_id, attempt)
    if existing is not None:
        print(f"a record for this run already exists (status {existing.status}); the service would skip it")
        return 1
    payload = {"action": "completed", "workflow_run": run, "repository": run["repository"],
               "workflow": {"id": run.get("workflow_id"), "name": run.get("name")}}
    body = json.dumps(payload).encode("utf-8")

    secret = secrets.token_urlsafe(32)  # this test only; never printed
    env = os.environ | {"GITHUB_WEBHOOK_SECRET": secret, "DRY_RUN": "1", "PYTHONUNBUFFERED": "1", "PYTHONIOENCODING": "utf-8"}
    env.pop("GITHUB_WRITE_TOKEN", None)  # the dry run must not even hold the write token
    log_path = Path(args.log)
    with log_path.open("w", encoding="utf-8") as log:
        service = subprocess.Popen([sys.executable, "-m", "ci_triage.service", "--port", str(args.port)],
                                   env=env, stdout=log, stderr=subprocess.STDOUT)
    base = f"http://127.0.0.1:{args.port}"
    try:
        for _ in range(60):
            try:
                with urllib.request.urlopen(f"{base}/health", timeout=2) as response:
                    print(f"GET /health: {response.status} {json.loads(response.read())}")
                    break
            except OSError:
                time.sleep(0.5)
        else:
            print("the service did not come up; see the log")
            return 1
        headers = {"Content-Type": "application/json", "X-GitHub-Event": "workflow_run",
                   "X-GitHub-Delivery": f"c2a-dry-run-{args.run_id}", "User-Agent": "GitHub-Hookshot/c2a-test"}
        status, answer, took = send(f"{base}/webhook", body, headers | {"X-Hub-Signature-256": sign(b"wrong", body)})
        print(f"POST /webhook, wrong signature: {status} {answer} in {took:.3f} s")
        status, answer, took = send(f"{base}/webhook", body, headers | {"X-Hub-Signature-256": sign(secret.encode(), body)})
        print(f"POST /webhook, signed:          {status} {answer} in {took:.3f} s")
        status, answer, took = send(f"{base}/webhook", body, headers | {"X-Hub-Signature-256": sign(secret.encode(), body)})
        print(f"POST /webhook, redelivered:     {status} {answer} in {took:.3f} s")
        deadline = time.monotonic() + args.wait
        while (record := read_record(RECORDS_DIR, args.repo, args.run_id, attempt)) is None:
            if time.monotonic() > deadline or service.poll() is not None:
                print("no record; see the log")
                return 1
            time.sleep(2)
        status, answer, took = send(f"{base}/webhook", body, headers | {"X-Hub-Signature-256": sign(secret.encode(), body)})
        print(f"POST /webhook, after the record: {status} {answer} in {took:.3f} s")
    finally:
        service.terminate()
        service.wait(10)

    print(f"\nrecord: {RECORDS_DIR.name}/{args.repo.replace('/', '__')}/run-{args.run_id}-attempt-{attempt}.json")
    print(f"status {record.status}; decided by {record.decided_by} (rule {record.rule}); mode {record.mode}")
    print(f"model {record.model}: {len(record.model_calls)} calls, {record.model_attempts} attempts, "
          f"tokens in {record.tokens_in}, out {record.tokens_out}")
    for n, call in enumerate(record.model_calls, start=1):
        print(f"  call {n}: {call.get('purpose')}, model_version {call.get('model_version')}, tokens "
              f"{call.get('tokens_in')}/{call.get('tokens_out')}, attempts {call.get('attempts')}, "
              f"finish {call.get('finish_reason')}, {call.get('latency_s')} s")
    print(f"tool calls {len(record.tool_calls)}: {[c['tool'] for c in record.tool_calls]}")
    print(f"GitHub requests {record.github_requests}; wall time {record.wall_time_s} s; errors {record.errors}")
    print(f"grounded quotes {len(record.grounded_quotes)}, left out {record.quotes_left_out}")
    print(f"post: {record.post.action} -> {record.post.target} ({record.post.reason})")
    record_text = (RECORDS_DIR / args.repo.replace("/", "__") / f"run-{args.run_id}-attempt-{attempt}.json") \
        .read_text(encoding="utf-8")
    log_text = log_path.read_text(encoding="utf-8")
    values = {"temporary webhook secret": secret} | {name: os.environ.get(name) for name in SECRET_ENVS[1:]}
    for name, value in values.items():
        if value:
            print(f"{name} in the record: {value in record_text}; in the service output: {value in log_text}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
