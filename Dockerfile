# The phase C service and MCP server (C4). Python 3.11.9 (phase B's), a non-root user, every dependency from
# requirements-runtime.lock with its hash checked. No secret is in the image: they come from the environment at run
# time (docker compose reads them from .env, which .dockerignore keeps out of the build context).
#
#   docker build -t ci-triage-agent .
#   docker compose up service           # the webhook service on 127.0.0.1:8080 (DRY_RUN=1 unless .env says 0)
#   docker compose run --rm -T mcp      # the MCP server on stdio (live)
# The tag's digest on Docker Hub, so the base cannot change under the same tag.
FROM python:3.11.9-slim@sha256:8fb099199b9f2d70342674bd9dbccd3ed03a258f26bbd1d556822c6dfc60c317

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# git: the MCP server's replay source reads the lab's history through the git CLI. The lab is mounted read-only and
# owned by the host user, so git is told to trust it.
RUN apt-get update \
    && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/* \
    && git config --system safe.directory '*' \
    && groupadd --system --gid 10001 app \
    && useradd --system --uid 10001 --gid app --home-dir /app --shell /usr/sbin/nologin app

WORKDIR /app

COPY requirements-runtime.lock ./
RUN pip install --require-hashes --no-deps -r requirements-runtime.lock && pip check

# The code, and what it reads from the repository root (labpaths.REPO_ROOT is /app): the frozen configs and prompts.
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
COPY configs ./configs
COPY prompts ./prompts
RUN pip install --no-deps -e . \
    && mkdir -p results live-records traces lab \
    && chown app:app results live-records traces

USER app

EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/health', timeout=4)"]

CMD ["python", "-m", "ci_triage.service", "--host", "0.0.0.0", "--port", "8080"]
