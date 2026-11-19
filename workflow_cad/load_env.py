"""Load workflow_cad/.env into os.environ (no third-party dependency).

Variables already set in the environment win over the file.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ENV_FILE = Path(__file__).resolve().parent / ".env"

KNOWN_KEYS = frozenset({
    "OPENAI_API_KEY",
    "OPENAI_BASE_URL",
    "WORKFLOW_CAD_MODEL",
    "WORKFLOW_CAD_CONTEXT_LIMIT",
    "SW_API_URL",
    "SOLIDWORKS_EXE",
    "GEOMCHECK_PYTHON",
    "WORKFLOW_CAD_BENCH",
})

_loaded = False


def parse_env_file(path: Path) -> dict[str, str]:
    if not path.is_file():
        return {}
    result: dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].strip()
        key, sep, value = line.partition("=")
        key, value = key.strip(), value.strip()
        if not sep or not key:
            continue
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        result[key] = value
    return result


def ensure_env_loaded() -> bool:
    global _loaded
    if not _loaded:
        _loaded = True
        for key, value in parse_env_file(ENV_FILE).items():
            if key in KNOWN_KEYS and value:
                os.environ.setdefault(key, value)
        os.environ.setdefault("PYTHONUTF8", "1")
        os.environ.setdefault("PYTHONIOENCODING", "utf-8")
        # Windows 控制台可能是 GBK，打印中文 / emoji 时会抛异常
        for stream in (sys.stdout, sys.stderr):
            reconfigure = getattr(stream, "reconfigure", None)
            if reconfigure is not None:
                reconfigure(encoding="utf-8", errors="backslashreplace")
    return ENV_FILE.is_file()
