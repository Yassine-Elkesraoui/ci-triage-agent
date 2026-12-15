# B3 support files (committed on 15 Dec 2026, after the runs)

The B3 operating plan and the helper scripts used to launch and check the B3 runs. B3 ran on 12-14 Dec 2026, so
these were **committed on 15 Dec 2026, after the runs**, as gaps 4 and 5 of `reports/b5-summary.md`, section 6.
Each file is copied byte for byte from where it was used: its SHA-256 below equals the original's. It is not
covered by `results/b3-holdout/MANIFEST.sha256`, and nothing under `results/b3-holdout/` was changed.

"Last modified" is the original file's modification time (UTC), read when it was copied. It is the latest
evidence of when each file reached this content, not proof that it was never changed earlier.

| file | SHA-256 | last modified (UTC) | bytes | what it is |
|---|---|---|---|---|
| `b3-plan.txt` | `174502c2e0e9356fd48744d5fc41f6298939b2990a705adf0d3af9bf45d2e362` | 2026-12-12T18:35:47Z | 29,667 | The B3 operating plan (run ids, commands, order, error handling, pre-flight checks), written on 12 Dec before R1. CRLF line endings. |
| `b3_launch.py` | `9e05cda018b5973cf4808ee1633ea78f54456ccfd36d4899cbd8b7e128b73e67` | 2026-12-12T19:56:38Z | 1,592 | Runs one B3 command with its output going only to `logs/<id>.log`, and records start, end and exit code in `logs/<id>.meta.jsonl`. |
| `b3_status.py` | `df2f82fded3752723871addba2b164ecdb0e5de7ad5c639d8b092d2968d1fcde` | 2026-12-12T19:56:48Z | 3,115 | Prints a run's status without any score: it drops log lines matching score words. Not one of the four files first listed; added because D3 relies on it. |
| `b3_memwatch.py` | `22c80be236f0f474e0c872fde73c185197a92c0e818dbef18171b07cd70952a0` | 2026-12-12T21:32:05Z | 4,384 | Runs an unchanged runner command with the memory hook between cases (`logs/<id>.mem.jsonl`, unload below 2 GB). Last modified 20 s before O1 pass 2 started (21:32:25Z); used from O1 pass 2 on. |
| `audit_open.py` | `c7e644c042f569de72ab393b25c0c00f2a8c4b0f19f7f6de75c83b1942d3882a` | 2026-12-14T22:22:48Z | 2,284 | Runs an unchanged module under a Python audit hook that records the data files opened and socket connects. Used for H1-H4 (after the freeze commit `0cde213`, before H1). |

Where they came from: `b3-plan.txt` from the local console folder used during the lab and B3 work; the four
scripts from the Claude Code session scratchpads of B3 day 1 (`b3_launch.py`, `b3_status.py`, `b3_memwatch.py`)
and day 2 (`audit_open.py`). The scripts hard-code the repo path of the machine they ran on.

The plan is as written before the runs. Where the runs differed from it, `results/b3-holdout/logs/run-notes.md`
and `docs/preregistration/phase-b-deviations.md` record it. Two differences not noted as such there: console output
went to the log through `b3_launch.py`, not through `Tee-Object` (plan, section 0); and the analysis wrote to
`results/b3-analysis/`, not `results/b3-holdout/` (plan, section 4).

Check: `cd results/b3-support && sha256sum b3-plan.txt b3_launch.py b3_status.py b3_memwatch.py audit_open.py`
