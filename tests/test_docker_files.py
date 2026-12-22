"""The Docker files (C4), read as text: Python 3.11.9, a non-root user, the runtime lock installed with hashes, no
secret in the image or the build context, secrets from a gitignored .env, ports on the host's loopback only. The
image itself is built and run by hand (docs/c4-ops.md); CI has no Docker step."""

from __future__ import annotations

import re
import subprocess

from ci_triage.labpaths import REPO_ROOT
from ci_triage.service.settings import SECRET_ENVS

DOCKERFILE = (REPO_ROOT / "Dockerfile").read_text(encoding="utf-8")
COMPOSE = (REPO_ROOT / "compose.yaml").read_text(encoding="utf-8")
IGNORED = [line.strip() for line in (REPO_ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()
           if line.strip() and not line.startswith("#")]
EXAMPLE = (REPO_ROOT / ".env.example").read_text(encoding="utf-8")


def instructions(keyword: str) -> list[str]:
    return [line for line in DOCKERFILE.splitlines() if line.startswith(keyword + " ")]


def test_python_3_11_9_by_digest_and_a_non_root_user():
    [base] = instructions("FROM")
    assert re.fullmatch(r"FROM python:3\.11\.9-slim@sha256:[0-9a-f]{64}", base)
    [user] = instructions("USER")
    assert user == "USER app" and "--uid 10001" in DOCKERFILE
    assert DOCKERFILE.index("USER app") > DOCKERFILE.index("pip install --no-deps -e .")  # nothing installs as app


def test_dependencies_come_from_the_runtime_lock_with_hashes():
    assert "pip install --require-hashes --no-deps -r requirements-runtime.lock" in DOCKERFILE
    assert "pip install --no-deps -e ." in DOCKERFILE and "pip check" in DOCKERFILE
    assert not re.search(r"pip install (?!--require-hashes|--no-deps -e)", DOCKERFILE)


def test_no_secret_enters_the_image():
    for name in SECRET_ENVS:
        assert name not in DOCKERFILE, name  # no ENV, ARG or copy of any secret
    assert not instructions("ARG") and not any("COPY . " in line for line in instructions("COPY"))
    copied = {part for line in instructions("COPY") for part in line.split()[1:-1]}
    assert copied <= {"requirements-runtime.lock", "pyproject.toml", "README.md", "LICENSE", "src", "configs", "prompts"}
    for path in (".env", ".env.*", ".git", ".venv", "results", "live-records", "traces", "lab"):
        assert path in IGNORED, path
    assert "!.env.example" in IGNORED


def test_compose_reads_secrets_from_a_gitignored_env_file_and_holds_none():
    assert COMPOSE.count("env_file: ${ENV_FILE:-.env}") == 2
    for name in SECRET_ENVS:
        assert not re.search(rf"^\s*-?\s*{name}\s*[:=]", COMPOSE, re.M), name  # never given a value here
    ignored = subprocess.run(["git", "check-ignore", "-q", ".env"], cwd=REPO_ROOT).returncode
    assert ignored == 0, ".env must be gitignored"
    for name in SECRET_ENVS:
        assert re.search(rf"^{name}=$", EXAMPLE, re.M), f".env.example must name {name} with no value"


def test_ports_are_published_on_the_hosts_loopback_only():
    ports = re.findall(r'^\s*- "([^"]+)"', COMPOSE, re.M)
    published = [p for p in ports if re.fullmatch(r"[\d.]+:\d+:\d+", p)]
    assert published and all(p.startswith("127.0.0.1:") for p in published)


def test_the_service_listens_on_loopback_unless_told_otherwise():
    source = (REPO_ROOT / "src" / "ci_triage" / "service" / "__main__.py").read_text(encoding="utf-8")
    assert 'parser.add_argument("--host", default="127.0.0.1"' in source
    assert '"--host", "0.0.0.0"' in DOCKERFILE  # inside the container only; compose publishes 127.0.0.1
