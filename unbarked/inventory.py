"""Deterministic route inventory from the scout's patterns: the coverage ledger's denominator."""

from __future__ import annotations

import logging
import re
from fnmatch import fnmatch

from .models import Route, RoutePattern
from .pack import Pack

log = logging.getLogger(__name__)


def _glob_hit(path: str, globs: list[str]) -> bool:
    for g in globs:
        if fnmatch(path, g) or (g.startswith("**/") and fnmatch(path, g[3:])):
            return True
    return False


def _group(m: re.Match, idx: int | None) -> str | None:
    if idx is None or idx < 1 or idx > (m.re.groups or 0):
        return None
    return m.group(idx)


def build_inventory(pack: Pack, patterns: list[RoutePattern], route_files: list[str] | None = None) -> tuple[list[Route], list[str]]:
    """Apply every pattern to the files its globs select. Returns (routes, named route files nothing matched)."""
    compiled = []
    for p in patterns:
        try:
            compiled.append((p, re.compile(p.regex, re.MULTILINE)))
        except re.error as e:
            log.warning("skipping invalid route pattern %r: %s", p.regex, e)
    seen: set[tuple] = set()
    found: list[tuple[str, int, str | None, str | None, str]] = []
    for f in pack.files:
        for p, rx in compiled:
            if not _glob_hit(f.path, p.globs):
                continue
            for m in rx.finditer(f.text):
                line = f.text.count("\n", 0, m.start()) + 1
                method = _group(m, p.method_group)
                path = _group(m, p.path_group)
                key = (f.path, line, method and method.upper(), path)
                if key in seen:
                    continue
                seen.add(key)
                decl = f.text.split("\n")[line - 1].strip()[:200]
                found.append((f.path, line, method.upper() if method else None, path, decl))
    found.sort(key=lambda x: (x[0], x[1]))
    routes = [Route(id=f"R{i:04d}", method=m, path=p, file=fp, line=ln, decl=d) for i, (fp, ln, m, p, d) in enumerate(found, 1)]
    have = {r.file for r in routes}
    in_pack = {f.path for f in pack.files}
    named = [f.replace("\\", "/").removeprefix("./").lstrip("/") for f in (route_files or [])]
    unmatched = list(dict.fromkeys(f for f in named if f in in_pack and f not in have))
    return routes, unmatched


def batch_routes(routes: list[Route], max_per_batch: int = 30) -> list[list[Route]]:
    """Group routes by file (a file is never split unless it alone exceeds the max)."""
    by_file: dict[str, list[Route]] = {}
    for r in routes:
        by_file.setdefault(r.file, []).append(r)
    batches: list[list[Route]] = []
    cur: list[Route] = []
    for file in sorted(by_file):
        rs = by_file[file]
        if len(rs) > max_per_batch:
            if cur:
                batches.append(cur)
                cur = []
            batches.extend(rs[i:i + max_per_batch] for i in range(0, len(rs), max_per_batch))
            continue
        if len(cur) + len(rs) > max_per_batch:
            batches.append(cur)
            cur = []
        cur.extend(rs)
    if cur:
        batches.append(cur)
    return batches
