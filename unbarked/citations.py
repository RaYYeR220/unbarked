"""Resolve the model's verbatim quotes to real file lines. A quote that matches nowhere is unverified."""

from __future__ import annotations

import re
from typing import Iterable

from .models import Evidence
from .pack import Pack

_WS = re.compile(r"\s+")
_ELLIPSIS = {"...", "…", "# ...", "// ..."}
_cache: dict[int, dict[str, list[str]]] = {}


def _norm(s: str) -> str:
    return _WS.sub(" ", s).strip()


def _lines(pack: Pack) -> dict[str, list[str]]:
    key = id(pack)
    if key not in _cache:
        _cache.clear()
        _cache[key] = {f.path: [_norm(x) for x in f.text.replace("\r\n", "\n").split("\n")] for f in pack.files}
    return _cache[key]


def _quote_lines(quote: str) -> list[str]:
    out = [_norm(x) for x in quote.replace("\r\n", "\n").split("\n")]
    return [x for x in out if x and x not in _ELLIPSIS]


def _find(lines: list[str], ql: list[str]) -> tuple[int, int] | None:
    first, last = ql[0], ql[-1]
    short = len(first) < 4

    def hit(line: str, q: str) -> bool:
        return line == q if short else q in line

    for i, line in enumerate(lines):
        if not hit(line, first):
            continue
        if len(ql) == 1:
            return i + 1, i + 1
        for j in range(i + 1, min(len(lines), i + len(ql) + 50)):
            if hit(lines[j], last):
                return i + 1, j + 1
    return None


def resolve(ev: Evidence, pack: Pack) -> Evidence:
    ql = _quote_lines(ev.quote)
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
