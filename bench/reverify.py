"""Re-check every stored finding's quotes against the correct commit with the current verifier.

Runs recorded before the per-pack cache fix (see CLAIMS.md) could have checked quotes against the
wrong pack, and with a looser verifier. This rewrites only the evidence fields (file, lines,
verified) of stored findings; it makes no model calls and leaves refute/Snap decisions as recorded.

usage: uv run python -m bench.reverify [--before ISO-TIME] [arm ...]
"""

from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

from unbarked.citations import verify_all
from unbarked.models import RunResult
from unbarked.pack import pack_repo
from unbarked.source import fetch_commit

from .cases import load_cases

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"
CACHE = ROOT / ".cache" / "repos"


def reverify_file(path: Path, case, kind: str) -> tuple[int, int]:
    doc = json.loads(path.read_text(encoding="utf-8"))
    run = RunResult.model_validate(doc["run"])
    if not run.findings or run.status != "ok":  # non-ok runs are being rerun with the current code
        return 0, 0
    sha = case.vulnerable_commit if kind == "vuln" else case.fixed_commit
    pack = pack_repo(fetch_commit(case.repo, sha, CACHE), repo=case.repo, commit=sha)
    changed = total = 0
    new = []
    for f in run.findings:
        ev = verify_all(f.evidence, pack)
        total += len(ev)
        changed += sum(a.verified != b.verified or a.line_start != b.line_start or a.file != b.file
                       for a, b in zip(f.evidence, ev))
        new.append(f.model_copy(update={"evidence": ev}))
    run = run.model_copy(update={"findings": new, "pack": {**run.pack, "reverified": True}})
    doc["run"] = run.model_dump()
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(doc, indent=1), encoding="utf-8")
    tmp.replace(path)
    return changed, total


def main(argv: list[str]) -> None:
    before = None
    if argv and argv[0] == "--before":
        before = datetime.fromisoformat(argv[1]).timestamp()
        argv = argv[2:]
    arms = argv or ["full-fork", "full-single", "rag-single"]
    cases = {c.id: c for c in load_cases()}
    for arm in arms:
        for path in sorted((RESULTS / arm).glob("*/*.json")):
            if path.stem not in ("vuln", "fixed") or path.parent.name not in cases:
                continue
            if before and path.stat().st_mtime >= before:
                continue  # written with the current verifier already
            changed, total = reverify_file(path, cases[path.parent.name], path.stem)
            print(f"{arm} {path.parent.name} {path.stem}: {changed}/{total} evidence entries changed", flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
