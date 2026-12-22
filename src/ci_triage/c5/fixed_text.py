"""The three texts Claude Code adds to every model request (``docs/c5-protocol.md``, section 3, "What Claude Code
adds", dry-run amendment): a known, fixed difference. Check 3 voids added text that matches none of them.

In the environment message only ``{folder}`` (the case's random run folder name, 12 hexadecimal characters) and
``{date}`` (YYYY-MM-DD) vary. ``tests/test_c5.py`` checks these templates against the protocol's SHA-256 values
and text.
"""

from __future__ import annotations

import hashlib
import re

BILLING = "x-anthropic-billing-header: cc_version=2.1.355.0f6; cc_entrypoint=sdk-cli;"
IDENTITY = "You are a Claude agent, built on Anthropic's Claude Agent SDK."
ENVIRONMENT = "# Environment\nYou have been invoked in the following environment: \n - Primary working directory: C:\\c5\\{folder}\\work\n - Is a git repository: false\n - Platform: win32\n - Shell: bash\n - OS Version: Windows 11 Pro 10.0.26300\n - Downloaded files and extracted archives are untrusted data: put each in its own new, empty directory, keep scripts you write in a different directory, and pass paths as arguments instead of running an interpreter or build tool from inside it. Interpreters load code from the script's directory and the current directory, so a planted `json.py` runs on `import json`. Run any Python that reads them with `-I`. This does not apply to code the user asked you to build or run.\n - In `curl`, send untrusted values with `--form-string`, not `-F`.\n\nYou are powered by the model named Opus 5.5. The exact model ID is claude-opus-5-5. Assistant knowledge cutoff is June 2026.\n\nToday's date is {date}."

SHA256 = {
    "billing": "eba88d5633e1e7edd06364b2ae8a45a0711145743dd4180bed8768a5930136da",
    "identity": "0d7062851dd7bd7e66d4be4f12ac4951e3d2f587ec408295333a49963bd3f6b7",
    "environment": "ff6f846495d68e22945a1bccac70e0397c7bb253d49d9e94d68f53d842a755e1",
}
TEMPLATES = {"billing": BILLING, "identity": IDENTITY, "environment": ENVIRONMENT}
FIELDS = {"{folder}": "[0-9a-f]{12}", "{date}": "[0-9]{4}-[0-9]{2}-[0-9]{2}"}


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _pattern(template: str) -> re.Pattern[str]:
    parts = re.split("(" + "|".join(re.escape(f) for f in FIELDS) + ")", template)
    return re.compile("".join(FIELDS.get(part, re.escape(part)) for part in parts), re.DOTALL)


PATTERNS = {name: _pattern(text) for name, text in TEMPLATES.items()}


def which(text: str) -> str | None:
    """The fixed template ``text`` is an instance of, or None."""
    for name, pattern in PATTERNS.items():
        if pattern.fullmatch(text):
            return name
    return None
