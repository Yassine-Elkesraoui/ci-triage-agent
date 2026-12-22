# C4: packaging, tracing and regression tests

C4 adds a lockfile, a Docker image with a compose file, OpenTelemetry tracing and offline regression tests. No frozen
file changed. The decisions are in `docs/phase-c-plan.md` (C4 decisions 13 to 16).

## Lockfiles

Two lockfiles pin every dependency, with sha256 hashes, for every platform (Windows-only packages carry markers):

| file | extras | used by |
|---|---|---|
| `requirements.lock` | dev, agent, llm, service, mcp, otel, plot (88 packages) | CI and development |
| `requirements-runtime.lock` | agent, llm, service, mcp, otel (74 packages) | the Docker image |

- **The versions:** every pin is the version installed in the project's virtual environment, where phase B ran. The
  packages that phase B's banked records name keep the versions they record: langgraph 1.2.17, langchain-core
  1.7.6, google-genai 2.34.0, ollama 0.6.3 and pydantic 2.14.1, on Python 3.11.9. CI now runs Python 3.11.9 too, on `ubuntu-24.04`: `ubuntu-latest` is 26.04, which has no 3.11.9 build.
  The one entry not in that venv is `httpx2-jsfetch`, which installs only on emscripten.
- **CI's install:** `pip install --require-hashes --no-deps -r requirements.lock`, then
  `pip install --no-deps -e .` and `pip check`. Nothing is resolved in CI.
- **Tests** (`tests/test_lockfile.py`):
  - every entry is pinned and hashed;
  - phase B's versions are kept;
  - the runtime lock is part of the full one;
  - pyproject's exact pins agree with the locks;
  - on Python 3.11, everything the lock lists for the platform is installed at its version.

To regenerate, using uv in any environment:

```powershell
.venv\Scripts\python.exe -m pip list --format=freeze --exclude-editable > venv-freeze.txt
uv pip compile pyproject.toml --extra dev --extra agent --extra llm --extra service --extra mcp --extra otel --extra plot `
  --universal --python-version 3.11 -c venv-freeze.txt --generate-hashes --no-header -o requirements.lock
```

Do the same with the runtime extras for `requirements-runtime.lock`, then put back the header comment.

## Docker

- **Image:** `Dockerfile` builds on `python:3.11.9-slim`, pinned by digest. It runs as the non-root user `app`
  (uid 10001), installs `requirements-runtime.lock` with `--require-hashes`, and has `git` for the replay.
  - The repository root inside the image is `/app`, holding the code, the frozen `configs/` and `prompts/`. Its
    default command is the webhook service on port 8080.
  - The healthcheck calls `GET /health`.
- **Secrets:** no secret is in the image. `.dockerignore` keeps `.env`, `.git`, `.venv`, `lab/`, `results/`,
  `live-records/` and `traces/` out of the build context, and the Dockerfile has no `ARG` or `ENV` for any secret.
- **Compose:** `compose.yaml` reads the secrets at run time from `.env`, which is gitignored (`.env.example`
  lists the names with no values). `ENV_FILE` points it at another file.
- **Ports:** they are published on the host's 127.0.0.1 only, as when the service runs without Docker. Inside
  the container the service listens on 0.0.0.0 (`--host`).

```powershell
copy .env.example .env      # then fill it in
docker compose up -d service                                          # http://127.0.0.1:8080/health
docker compose run --rm -T mcp                                        # the MCP server on stdio, live
docker compose run --rm -T mcp --source replay --case inj-061 --no-diagnose
docker compose --profile jaeger up -d jaeger                          # Jaeger UI: http://127.0.0.1:16686
```

Volumes:
- `live-records/` and `traces/` come from the host.
- `results/` is mounted too, because the model's daily cap is counted in `results/llm_call_ledger.json`, shared
  with the host's runners (C2 decision 1). The ledger is rewritten by replacing the file, so its directory is
  mounted rather than the file. Only the ledger is written there.
- The `mcp` service also mounts the lab submodule and its git directory, `.git/modules/lab`, read-only for the
  replay.

Claude Code can run the dockerised MCP server with
`claude mcp add --scope local ci-triage -- docker compose -f <repo>/compose.yaml run --rm -T mcp` (not tried here).

### Checked on 2026-12-22 (Docker Desktop 29.5.3)

- **Image:** `ci-triage-agent:c4` is **511 MB** on disk (116 MB compressed). It runs as `uid=10001(app)` on
  Python 3.11.9, holds no `.env`, and `pip check` passed in the build.
- **`/health`:** `docker compose up -d service`, with an env file of placeholder values (not the real secrets),
  became `healthy` and answered `GET http://127.0.0.1:8080/health` with `{"status":"ok"}` and HTTP 200. It was
  published on `127.0.0.1:8080` only. The startup log gave only True/False for each secret.
- **A real triage in the container:** the MCP server ran in it (`docker compose run --rm -T mcp --source live`),
  with the two keys passed through by name from the environment, and `diagnose_run` was called on the demo 2 run
  (50878794199). Result: `ok`, agent v2 after rule 7, 2 model calls (3 attempts), 6,080/378 tokens, 10 GitHub
  requests, 25.5 s, nothing posted. Its trace is below. Jaeger received the same 17 spans.

## Tracing

`ci_triage.tracing` uses OpenTelemetry and gives one trace per triage. Its root is `triage` (`Triager.run`, or the MCP
replay's `diagnose_run`). In the webhook service, `webhook.triage` sits around the triage and the comment's delivery.
Under the root:

| span | attributes |
|---|---|
| `rules` | the rule that fired, whether it decides, the category |
| `agent_v2` (rule 7 only) | model, status, turns, model calls |
| `model.call` (each logical call) | `gen_ai.request.model`, `gen_ai.response.model`, input and output tokens, purpose, latency of the answering attempt, total time, attempts, retries, each attempt's error, finish reason |
| `github.request` (each HTTP request, retries and redirects included) | method, host, status, and the path on `api.github.com` only |

No header is recorded, no query string, and no URL off the API host: the job log's signed blob URL is a credential,
so only its host is kept. Attributes and JSONL lines are scrubbed of every secret in the environment.

The spans come from wrappers around the frozen predictors, the agent's `ModelCaller` and the GitHub client's
transport. They pass every call and result through unchanged (`tests/test_tracing.py` checks hybrid v1 traced
against untraced). The MCP SDK adds its own spans (`tools/call`, `tools/list`), so in the MCP server a triage sits
under `tools/call diagnose_run`.

Settings:
- `setup()` runs in both entry points;
- `TRACING=0` turns it off;
- `TRACE_FILE` sets the JSONL file (default `traces/<service>.jsonl`, gitignored), one finished span per line;
- `OTEL_EXPORTER_OTLP_ENDPOINT` (in compose: `http://jaeger:4318`) also sends spans to Jaeger over OTLP/HTTP.

### One trace

This is the containerised `diagnose_run` on the demo 2 run: trace `18db44732cc8ff5d3da0784b639e4973`, 17 spans.
Durations are in ms.

```text
tools/call diagnose_run                               26095
  github.request  api.github.com  .../actions/runs/50878794199  200     547   (diagnose_run's pre-read of the run)
  triage  ok, agent_v2, rule 7, real_regression, 6,080/378 tokens, 10 GitHub requests   25488
    github.request  .../actions/runs/50878794199                    200     493
    rules  rule 7, decides: false, real_regression                          3724
      github.request  .../actions/runs/50878794199                  200     573
      github.request  .../actions/runs/50878794199/jobs             200     727
      github.request  .../actions/jobs/157044655686/logs            302     759
      github.request  productionresultssa32.blob.core.windows.net   200     827   (host only)
      github.request  .../actions/runs                              200     731
    agent_v2  gemini-3.5-flash-lite, ok                                    21182
      github.request  .../actions/runs/50878794199                  200     686
      github.request  .../actions/runs/50878794199/jobs             200     548
      github.request  .../git/trees/0c16354...                      200     828
      github.request  .../git/blobs/6b4f3de...                      200     510
      model.call  turn    3,251 in / 190 out, latency 2.85 s, attempts 1, retries 0      2899
      model.call  repair  2,829 in / 188 out, latency 2.10 s, attempts 2, retries 1 (a 503)  15384
```

## Regression tests

`tests/test_regression.py` runs offline in CI, from fixtures in `tests/data/regression/`. They are extracted from the
gitignored `results/` by `scripts/extract_regression_fixtures.py`, which records each source file's sha256, checks
the holdout files against their manifests, and copies no label.

- **Rules v1:** all 90 cases (60 v1.0 and 30 holdout), both modes, 180 outputs. Each gives the banked diagnosis
  and the same tool calls (tool, arguments, output size, availability). The log-only runs were banked with
  `exclude_none`, so each diagnosis is compared in the form it was banked.
- **Hybrid v1 (Gemini, log-only):** six holdout cases that agent v2 decided: inj-061, 064, 067 and 073, inj-077
  (a repair) and inj-079 (the answer forced at max turns).
  - The model replays the Gemini answers that agent v2's banked records hold: per turn, the tool calls with
    their arguments and the submission. No new Gemini call was made.
  - Each case gives the banked diagnosis, with the same turns, tool calls and output sizes, the same model-call
    purposes, and every recorded answer used.

## CI

CI installs from the lock, runs `pytest`, and adds the summary line as a public annotation ("pytest: N passed,
M skipped in T s"). The counts can then be read without the job log, which GitHub serves only to repository admins.

The run on `d4e2e48` (50944234519) succeeded: **5,314 passed, 50 skipped in 92 s**.

The full suite run locally on the same tree gave 5,391 passed and 59 skipped, in 48 min. The 86 tests CI does not
have are the saved-run checks of `test_grader_v2.py` and `test_grader_v2_1.py`. They are parametrized over runs
saved in the gitignored `results/` (5 tests × 16 runs, plus 6), so a clean checkout does not collect them. A fresh
clone collects 5,364 tests, which is CI's count exactly.

The first C4 run (50943985650) failed in `setup-python`: `ubuntu-latest` is now Ubuntu 26.04, and it has no
Python 3.11.9 build. CI now runs on `ubuntu-24.04`.
