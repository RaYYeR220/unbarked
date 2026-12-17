"""BAC-Bench cases (Absentia, arXiv 2610.00977), fetched at a pinned commit and never redistributed.

Only factual fields (advisory id/URL, commits, affected routes, files) leave this module through
`Case.public()`. The authors' oracle prose is used for scoring only.
"""

from __future__ import annotations

import hashlib
import json
import urllib.request
from pathlib import Path

from pydantic import BaseModel

DATA_SHA = "80e30361ebe3d6a779886ecb42a8ecbe7e75a561"
DATA_URL = f"https://raw.githubusercontent.com/avduarte333/Absentia/{DATA_SHA}/data/authz_instances.jsonl"
DATA_SHA256 = "c630f6c4b2b576ac893797a5d3ca4a3df93aa4e22f83d20226080ba748a58607"
CACHE = Path(__file__).resolve().parent.parent / ".cache" / "bacbench.jsonl"

# Prompts were developed on these three cases only (declared before any test-case run; see bench/SPLIT.md).
DEV_CASES = {"payload-puck-ghsa-65w6-pf7x-5g85", "git-proxy-ghsa-39p2-8hq9-fwj6", "wger-ghsa-42cr-w2gr-m54q"}

PUBLIC_FIELDS = ("id", "repo", "language", "framework", "vulnerable_commit", "fixed_commit", "advisory_url", "fix_url",
                 "affected_routes", "root_files", "expected_cwes")


class Case(BaseModel):
    id: str
    repo: str
    language: str
    framework: str
    vulnerable_commit: str
    fixed_commit: str
    advisory_url: str
    fix_url: str
    affected_routes: list[str]
    root_files: list[str]
    root_symbols: list[str] = []
    invariant: str = ""
    violation: str = ""
    expected_cwes: list[str] = []
    match_keywords: list[str] = []
    match_criteria: str = ""
    sink_files: list[str] = []
    sink_locations: list[dict] = []

    def public(self) -> dict:
        return {k: getattr(self, k) for k in PUBLIC_FIELDS}

    @property
    def ghsa(self) -> str:
        return "GHSA-" + self.advisory_url.rstrip("/").split("GHSA-")[-1] if "GHSA-" in self.advisory_url else self.id


def load_cases(cache: Path = CACHE) -> list[Case]:
    if not cache.exists():
        cache.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(DATA_URL, timeout=60) as r:  # noqa: S310 - fixed https URL
            data = r.read()
        if hashlib.sha256(data).hexdigest() != DATA_SHA256:
            raise RuntimeError("BAC-Bench data does not match the pinned checksum")
        cache.write_bytes(data)
    rows = [json.loads(line) for line in cache.read_text(encoding="utf-8").splitlines() if line.strip()]
    return [Case.model_validate({k: v for k, v in r.items() if k in Case.model_fields}) for r in rows]
