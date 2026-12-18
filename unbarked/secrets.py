"""API key lookup: environment first, then a local KEY=value file (parsed, never executed)."""

from __future__ import annotations

import os
from pathlib import Path

SECRETS_FILE = Path(os.environ.get("UNBARKED_SECRETS_FILE", Path.home() / ".config" / "unbarked" / ".env"))


def load_key(name: str = "SUBQ_API_KEY", path: Path = SECRETS_FILE) -> str:
    if os.environ.get(name):
        return os.environ[name].strip()
    if path.exists():
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            k, sep, v = line.partition("=")
            if sep and k.strip() == name:
                return v.strip().strip('"').strip("'")
    raise RuntimeError(f"{name} is not set (env var or {path})")
