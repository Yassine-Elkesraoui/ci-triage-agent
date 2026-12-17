"""The phase C webhook service: GitHub ``workflow_run`` failures in, hybrid v1 diagnoses out (C2a).

- ``signature``: ``X-Hub-Signature-256`` verification;
- ``events``: which deliveries are acted on;
- ``triage``: the live source (C1) and hybrid v1 in log-only mode for one run;
- ``worker``: the background queue, one triage at a time, with dedupe;
- ``comment``: the comment for a diagnosis; ``poster``: where it goes, and the dry run;
- ``records``: one local record per triage (``live-records/``, gitignored);
- ``app``: the FastAPI app (``POST /webhook``, ``GET /health``); ``python -m ci_triage.service`` runs it.

Needs the ``service`` extra (fastapi, uvicorn), ``agent`` (langgraph) and, for a real triage, ``llm`` (google-genai).
Must not import ``ci_triage.evaluation``.
"""
