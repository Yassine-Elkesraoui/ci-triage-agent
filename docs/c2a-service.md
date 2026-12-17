# The webhook service (C2a)

`python -m ci_triage.service --port 8080` listens on 127.0.0.1 and serves two routes:

- `POST /webhook` takes GitHub's deliveries.
- `GET /health` answers `{"status": "ok"}`.

It acts on one kind of delivery: a `workflow_run` event with action `completed` and conclusion `failure`, for a
repository listed in `configs/live/repos.toml`. Every other delivery gets a quick 2xx and is ignored.

Each triage runs in the background, one at a time:
1. the live source reads the run, in log-only mode;
2. hybrid v1 diagnoses it: rules first, and agent v2 on `gemini-3.5-flash-lite` only on rule 7;
3. a record goes to `live-records/` (gitignored);
4. the comment is printed (`DRY_RUN=1`, the default) or posted (`DRY_RUN=0`).

## Where a comment goes

The pull request first, if the run has one, then the commit. Only a definite refusal (403, 404 or 422) moves on
to the commit. A timeout or a 5xx may have created the comment, so the service stops there. Before posting
anywhere, it reads that target's comments and skips it if one already holds the run's marker.

## Starting it

`.\scripts\run_service.ps1` starts the service on 127.0.0.1:8080 with `DRY_RUN=1`; `-Post` starts it with
`DRY_RUN=0`. It refuses to start unless all four secrets below are set, and prints only True/False for each.

## Environment

| Variable | Needed | What for |
|---|---|---|
| `GITHUB_WEBHOOK_SECRET` | always; the service will not start without it | verifying `X-Hub-Signature-256` |
| `GITHUB_TOKEN` | always | reading runs, jobs, logs and files (read-only token) |
| `GEMINI_API_KEY` | always | agent v2 on rule 7 |
| `DRY_RUN` | no; default `1` | `1`: print the comment; `0`: post it |
| `SHOW_FIX` | no; default `0` | `1`: show the suggested fix in comments (hidden by default: exact in 1 of 21 scorable phase B cases); the record stores it either way |
| `GITHUB_WRITE_TOKEN` | with `DRY_RUN=0` (the launcher requires it always) | posting comments, and reading existing ones for the marker check |

The service prints only whether each secret is set. Records are scrubbed of every secret before they are written.

## The write token (fine-grained, ci-triage-lab only)

Create it with:
- **Repository access:** "Only select repositories", then `Yassine-Elkesraoui/ci-triage-lab`.
- **Repository permissions:**
  - **Pull requests: Read and write.** This is for comments on a run's pull request. GitHub posts them through the
    issue-comments endpoint, `POST /repos/{owner}/{repo}/issues/{n}/comments`. Its permissions table lists that
    endpoint under both Issues (write) and Pull requests (write), so either one works and one is enough.
  - **Contents: Read-only.** This is for comments on a run's commit when it has no pull request:
    `POST /repos/{owner}/{repo}/commits/{sha}/comments`. GitHub's table, "Permissions required for fine-grained
    personal access tokens", lists it under Contents with access `read`.
    - If GitHub answers 403 there, the service does not ask for more: the record says `not_posted`, reason
      `permission`, and the comment stays in the local record.
  - **Metadata: Read-only.** The token page always includes it. It covers listing commit comments,
    `GET /repos/{owner}/{repo}/commits/{sha}/comments`, which the marker check reads before posting.
  - Nothing else.
- **Account permissions:** none.

## The webhook (on ci-triage-lab: Settings, Webhooks, Add webhook)

- **Payload URL:** `https://<the quick tunnel's host>/webhook`. Run `cloudflared tunnel --url http://127.0.0.1:8080`.
  The host changes every time the tunnel starts, so update the webhook for each demo.
- **Content type:** `application/json`. A form-encoded body gets 400.
- **Secret:** the same value as `GITHUB_WEBHOOK_SECRET`.
- **SSL verification:** enabled.
- **Events:** "Let me select individual events", then **Workflow runs** only. GitHub sends `ping` when the webhook
  is created, and the service answers it.
- **Active:** on while demoing. Deliveries made while the tunnel is down fail and are not retried by GitHub. Use
  "Redeliver" on the webhook's Recent Deliveries page; the service skips runs it has already handled.

## Local dry run

`python scripts/send_test_webhook.py --run-id <failed run> --log <file>` does the following:
- generates a temporary secret, which is never printed;
- starts the service with `DRY_RUN=1` and no write token;
- sends a wrongly signed delivery, a correctly signed one and a redelivery;
- reports the record, and checks the record and the service output for every secret.
