# C2 live demos: the service on real pull requests

Two demo failures on [ci-triage-lab](https://github.com/Yassine-Elkesraoui/ci-triage-lab), each on its own branch
from the lab's `main` (`721d502`) and opened as a pull request into `main`. The service ran with `-Post`, so it
posted its comment on each PR. Both PRs were then closed unmerged, and nothing was merged into the lab's `main`.

| | demo 1 | demo 2 |
|---|---|---|
| branch, commit | `demo-1`, `eb23b2c` "Update requirements.txt" | `demo-2`, `0c16354` "Update api/main.py" |
| pull request | [#1](https://github.com/Yassine-Elkesraoui/ci-triage-lab/pull/1) | [#2](https://github.com/Yassine-Elkesraoui/ci-triage-lab/pull/2) "Demo 2" |
| run | `50693829698`, attempt 2 (attempt 1: HTTP 401, below) | `50878794199`, attempt 1 |
| what failed | job `Import & route smoke tests`, step `Install dependencies` | job `Import & route smoke tests`, step `Run smoke tests` |
| diagnosis | `dependency`, `fix_dependency` | `real_regression`, `fix_code` |
| decided by | rules, rule 4 (the failing step installs dependencies) | agent v2 on `gemini-3.5-flash-lite`, after rule 7 (fallback) |
| model calls (attempts) | 0 (0) | 2 (3): one turn, one repair; the repair hit one 503 and was retried |
| tokens in / out | 0 / 0 | 6,080 / 378 |
| tool calls, GitHub requests | 5, 6 | 9, 10 |
| wall time | 3.9 s | 25.3 s |
| comment | [posted on PR #1](https://github.com/Yassine-Elkesraoui/ci-triage-lab/pull/1#issuecomment-7897035396) | [posted on PR #2](https://github.com/Yassine-Elkesraoui/ci-triage-lab/pull/2#issuecomment-7923734743) |
| received (UTC) | 2026-12-20 23:51:46 | 2026-12-21 19:20:14 |

The records are in `live-records/Yassine-Elkesraoui__ci-triage-lab/` (gitignored): `run-50693829698-attempt-1.json`,
`run-50693829698-attempt-2.json` and `run-50878794199-attempt-1.json`. Screenshots of the posted comments:
[demo 1](img/demo-1-comment.png), [demo 2](img/demo-2-comment.png).

## Demo 1: a requirements file that does not exist

The commit adds `-r requirements-extra.txt` to the top of `requirements.txt`, and no such file exists, so
`pip install -r requirements.txt` fails in `Install dependencies`.

Rule 4 decided it, so no model was called. The comment's root cause is the rule's generic sentence ("step 'Install
dependencies' failed"), although the first evidence quote states the real error. Two of its three quotes are GitHub
log markers (`##[error]Process completed with exit code 1.` and `##[endgroup]`), which tell the reader nothing. Both
points are follow-ups, below.

### The attempt-1 401, and how it was handled

The first run of demo 1 (attempt 1, delivery received 2026-12-20 23:20:11 UTC) was received, verified and queued as
expected, but the service's first GitHub read failed:

```text
GET /repos/Yassine-Elkesraoui/ci-triage-lab/actions/runs/50693829698: HTTP 401
```

- A 401 means GitHub refused the read token (`GITHUB_TOKEN`) as a credential, not that it lacked a permission.
- The service did what it should: the record has status `github_error`, no diagnosis, 0 model calls, 0 tokens, post
  action `none` ("no diagnosis (github_error)"). Nothing was posted, and it stopped after 1 GitHub request (0.67 s).
- Fix: the read token was replaced and the service restarted with `-Post`. The failed job was then re-run on PR #1,
  which made attempt 2 and a new `workflow_run` delivery. Attempt 2 was triaged and posted (above).
- The attempt-1 record is kept as it was written. Records are keyed by run and attempt, so the re-run did not
  overwrite it.

### Comment posted on PR #1

````markdown
<!-- ci-triage-agent:run-id=50693829698 -->
### CI triage: dependency

- **Category:** `dependency`
- **Failing step:** `Install dependencies` in job `Import & route smoke tests`

**Root cause:** Rule 4 (the failing step installs dependencies): step 'Install dependencies' failed.

**Evidence** (each quote found verbatim in what the triager read from GitHub):
- from the log:
```text
ERROR: Could not open requirements file: [Errno 2] No such file or directory: '/home/runner/work/app/app/requirements-extra.txt'
```
- from the log:
```text
##[error]Process completed with exit code 1.
```
- from the log:
```text
##[endgroup]
```

#### Unverified suggestions

- **Suspect file:** none named
- **Recommended action:** `fix_dependency`

_No fix is suggested: in phase B, the fix was exact in only 1 of 21 cases that could be scored._

---

**Decided by rules** (rule 4: the failing step installs dependencies).

Model calls: 0 (0 attempts) · tokens in/out: 0/0 · GitHub requests: 6 · time: 3.9 s · mode: log-only

In our holdout evaluation (phase B, 30 cases, log-only) this setup got the category right in 25/30 cases, the suspect file in 13/30, and the exact fix in 1/21 (the cases whose fix could be scored automatically).

_This is an automated diagnosis by ci-triage-agent and it can be wrong. Check it before acting on it._
````

## Demo 2: a router that is no longer registered

The commit deletes `app.include_router(eval_dashboard.router)` from `api/main.py`, so the `/eval/data` route is
gone and `tests/test_app.py::test_expected_routes_registered` fails in `Run smoke tests`.

No specific rule matched, so rule 7 fell back and agent v2 decided it. It read the run, the jobs, the failure block
and `.github/workflows/ci.yml`. `get_commit` was unavailable because the live source withholds the lab's commit
messages. The diagnosis's suspect file is `tests/test_app.py`, the test that failed, not `api/main.py`, where the
change was. The comment shows the test-file warning for this case, and the suspect file is listed under
"Unverified suggestions".

### Comment posted on PR #2

````markdown
<!-- ci-triage-agent:run-id=50878794199 -->
### CI triage: real regression

- **Category:** `real_regression`
- **Failing step:** `Run smoke tests` in job `Import & route smoke tests`

**Root cause:** A code change removed or failed to register the expected route '/eval/data', causing the smoke test assertion to fail.

**Evidence** (each quote found verbatim in what the triager read from GitHub):
- from the log:
```text
>           assert expected in paths, f"missing route: {expected}"
E           AssertionError: missing route: /eval/data
```
- from the log:
```text
FAILED tests/test_app.py::test_expected_routes_registered - AssertionError: missing route: /eval/data
```

#### Unverified suggestions

- **Suspect file:** `tests/test_app.py`
- **Recommended action:** `fix_code`

> This suggestion changes a test. If the app's change was not intended, fix the app instead.

_No fix is suggested: in phase B, the fix was exact in only 1 of 21 cases that could be scored._

---

**Decided by agent v2 (Gemini)**, model `gemini-3.5-flash-lite`, after the rules fell back (rule 7).

Model calls: 2 (3 attempts) · tokens in/out: 6,080/378 · GitHub requests: 10 · time: 25.3 s · mode: log-only

In our holdout evaluation (phase B, 30 cases, log-only) this setup got the category right in 25/30 cases, the suspect file in 13/30, and the exact fix in 1/21 (the cases whose fix could be scored automatically).

_This is an automated diagnosis by ci-triage-agent and it can be wrong. Check it before acting on it._
````

## Setup used

No secret appears here. The service prints only whether each secret is set, and scrubs records of every secret
before writing them.

- **Service:** `.\scripts\run_service.ps1 -Post` on the local machine: `python -m ci_triage.service` on
  127.0.0.1:8080 with `DRY_RUN=0`, `SHOW_FIX` at its default (off) and log-only mode. Hybrid v1: rules first, agent
  v2 on `gemini-3.5-flash-lite` only on rule 7. Records had agent config sha256 `f063c715…a33c` and prompt sha256
  `0ff716df…e474`.
- **Tunnel:** a Cloudflare quick tunnel, `cloudflared tunnel --url http://127.0.0.1:8080`. Its host changes every
  time it starts, so demo 2 ran on a new address, and the webhook was updated to it before the PR was opened.
- **Webhook** (on ci-triage-lab): payload URL `https://<tunnel host>/webhook`, content type `application/json`,
  secret equal to `GITHUB_WEBHOOK_SECRET`, SSL verification on, events **Workflow runs** only. GitHub's ping got
  200 before each demo (redelivered after the tunnel moved). The service acts only on `workflow_run`, `completed`,
  conclusion `failure`, for a repository in `configs/live/repos.toml`.
- **Read token** (`GITHUB_TOKEN`): fine-grained, ci-triage-lab only, with Actions, Contents and Metadata, all
  read-only, and nothing else. It reads runs, jobs, logs and files. It was replaced between demo 1's attempts 1 and
  2 (the 401, above).
- **Write token** (`GITHUB_WRITE_TOKEN`): fine-grained, ci-triage-lab only, as set out in `docs/c2a-service.md`:
  Pull requests read and write (PR comments, through the issue-comments endpoint), Contents read-only (commit
  comments, the fallback when a run has no PR), Metadata read-only (the marker check), no account permissions.
  Both demos posted to their PR, so the commit fallback was not used.
- **Lab blocks:** the paths and identity rewrites in `configs/live/repos.toml`. That is why the paths in the comments
  read `/home/runner/work/app/app/…`.
- **Demo flow:** each branch was pushed alone, so no run started until the PR into `main` was opened. The lab's CI
  runs on pull requests into `main` and on pushes to `main`. After the demos, each PR is to be closed unmerged and its
  branch deleted, as in `docs/phase-c-plan.md` (decision 8).

## Follow-ups (later, not done here)

1. **Drop GitHub log markers from the evidence.** Lines such as `##[group]…`, `##[endgroup]` and
   `##[error]Process completed with exit code N.` are runner markup, not evidence. In demo 1, two of the three quotes
   were markers. Filter them out of the quotes the comment shows, and out of what the rules pick as evidence.
2. **When the rules decide, use the first real error line as the root cause.** Today the rules write a generic
   sentence ("Rule 4 …: step 'Install dependencies' failed."). The first real error line in the failure block, after
   the markers are dropped, would say what actually happened. In demo 1 that is `ERROR: Could not open requirements
   file: [Errno 2] No such file or directory: …/requirements-extra.txt`. Keep the rule number in the "Decided by" line.
