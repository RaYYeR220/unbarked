"""Resolve the model's verbatim quotes to real file lines. A quote that matches nowhere is unverified."""

from __future__ import annotations

import re
from typing import Iterable

from .models import Evidence
from .pack import Pack

_WS = re.compile(r"\s+")
_ELLIPSIS = {"...", "…", "# ...", "// ..."}


def _norm(s: str) -> str:
    return _WS.sub(" ", s).strip()


def _lines(pack: Pack) -> dict[str, list[str]]:
    """Normalized lines per file, cached on the pack itself (never shared between packs)."""
    cached = getattr(pack, "_unbarked_lines", None)
    if cached is None:
        cached = {f.path: [_norm(x) for x in f.text.replace("\r\n", "\n").split("\n")] for f in pack.files}
        pack._unbarked_lines = cached
    return cached


MIN_SINGLE = 10  # a one-line quote shorter than this proves nothing


def _segments(quote: str) -> list[list[str]]:
    """Quote lines split into runs separated by ellipsis lines; each run must be consecutive in the file."""
    segs: list[list[str]] = [[]]
    for raw in quote.replace("\r\n", "\n").split("\n"):
        x = _norm(raw)
        if not x:
            continue
        if x in _ELLIPSIS:
            if segs[-1]:
                segs.append([])
            continue
        segs[-1].append(x)
    return [s for s in segs if s]


def _seg_at(lines: list[str], i: int, seg: list[str]) -> bool:
    """Does `seg` match file lines starting at i? Edge lines may be truncated, middle lines must be whole."""
    if i + len(seg) > len(lines):
        return False
    for k, q in enumerate(seg):
        line = lines[i + k]
        if len(seg) == 1:
            ok = q in line if len(q) >= MIN_SINGLE else (q == line and len(q) >= 6)
        elif k == 0:
            ok = line.endswith(q) or q in line if len(q) >= 4 else q == line
        elif k == len(seg) - 1:
            ok = line.startswith(q) or q in line if len(q) >= 4 else q == line
        else:
            ok = q == line
        if not ok:
            return False
    return True


def _find(lines: list[str], segs: list[list[str]]) -> tuple[int, int] | None:
    total = sum(len(s) for s in segs)
    if total == 1 and len(segs[0][0]) < 6:
        return None

    def place(si: int, start: int) -> tuple[int, int] | None:
        seg = segs[si]
        for i in range(start, len(lines)):
            if _seg_at(lines, i, seg):
                if si == len(segs) - 1:
                    return i, i + len(seg) - 1
                rest = place(si + 1, i + len(seg))
                if rest:
                    return i, rest[1]
        return None

    span = place(0, 0)
    return (span[0] + 1, span[1] + 1) if span else None


def resolve(ev: Evidence, pack: Pack) -> Evidence:
    ql = _segments(ev.quote)
    if not ql:
        return ev.model_copy(update={"verified": False, "line_start": None, "line_end": None})
    files = _lines(pack)
    if ev.file in files:
        span = _find(files[ev.file], ql)
        if span:
            return ev.model_copy(update={"verified": True, "line_start": span[0], "line_end": span[1]})
    hits = [(path, span) for path, lines in files.items() if path != ev.file and (span := _find(lines, ql))]
    if len(hits) == 1:
        path, span = hits[0]
        return ev.model_copy(update={"file": path, "verified": True, "line_start": span[0], "line_end": span[1]})
    return ev.model_copy(update={"verified": False, "line_start": None, "line_end": None})


def verify_all(items: Iterable[Evidence], pack: Pack) -> list[Evidence]:
    return [resolve(e, pack) for e in items]
