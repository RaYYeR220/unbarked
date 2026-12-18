"""The retrieval baseline: function-level chunks + BM25, packed into a 128K window.

Used only by the short-context arms of the benchmark, to show what the same model
and the same harness do when they can see a retrieved slice instead of the whole repo.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

import bm25s

from . import prompts
from .models import AuthModel, Finding, Route
from .pack import Pack
from .tokens import count_tokens

DEFAULT_BUDGET = 120_000
MAX_CHUNK_TOKENS = 1_500
BOUNDARY = re.compile(r"^(?:@|def |async def |class |function |async function |export |module\.exports|router\.|app\.)")
STOP = {"the", "a", "an", "of", "and", "or", "self", "return", "def", "import", "from", "const", "let", "var", "function",
        "if", "else", "in", "is", "to", "for", "await", "async", "export", "this", "none", "true", "false", "null", "new"}
RAG_PREAMBLE = prompts.PREAMBLE.replace(
    "Below is the application's source code, packed as file blocks",
    "Below are EXCERPTS of the application's source code, retrieved for this task by a search engine (you do not see the rest), packed as file blocks",
)
AUTHZ_TERMS = "authorization permission owner user admin role check access tenant workspace organization member share delete update"


@dataclass
class Chunk:
    file: str
    start_line: int
    end_line: int
    text: str
    tokens: int


def _split(lines: list[str]) -> list[tuple[int, int]]:
    starts = [0]
    for i, line in enumerate(lines):
        if i == 0 or not BOUNDARY.match(line):
            continue
        prev = next((lines[j] for j in range(i - 1, -1, -1) if lines[j].strip()), "")
        if line.startswith("@") and prev.startswith("@"):
            continue
        if not line.startswith("@") and prev.startswith("@"):
            continue
        starts.append(i)
    return [(a, b) for a, b in zip(starts, starts[1:] + [len(lines)])]


def chunk_pack(pack: Pack) -> list[Chunk]:
    raw: list[tuple[str, int, int, str]] = []
    for f in pack.files:
        lines = f.text.split("\n")
        if lines and lines[-1] == "":
            lines = lines[:-1]
        for a, b in _split(lines):
            raw.append((f.path, a + 1, b, "\n".join(lines[a:b])))
    toks = count_tokens([r[3] for r in raw])
    out: list[Chunk] = []
    for (path, a, b, text), t in zip(raw, toks):
        if t <= MAX_CHUNK_TOKENS or b - a < 2:
            out.append(Chunk(path, a, b, text, t))
            continue
        parts = math.ceil(t / MAX_CHUNK_TOKENS)
        lines = text.split("\n")
        step = math.ceil(len(lines) / parts)
        pieces = [(a + i, "\n".join(lines[i:i + step])) for i in range(0, len(lines), step)]
        for (start, ptext), pt in zip(pieces, count_tokens([p[1] for p in pieces])):
            out.append(Chunk(path, start, start + ptext.count("\n"), ptext, pt))
    return out


def _terms(text: str) -> list[str]:
    words = re.findall(r"[A-Za-z][A-Za-z0-9]*", re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", text))
    return [w.lower() for w in words if len(w) > 1 and w.lower() not in STOP]


_index_cache: list[tuple[list[Chunk], bm25s.BM25]] = []


def _index(chunks: list[Chunk]) -> bm25s.BM25:
    """BM25 index for exactly this chunk list (identity check on a held reference, never on id())."""
    if _index_cache and _index_cache[0][0] is chunks:
        return _index_cache[0][1]
    bm = bm25s.BM25()
    bm.index([_terms(c.file + "\n" + c.text) or ["_"] for c in chunks], show_progress=False)
    _index_cache[:] = [(chunks, bm)]
    return bm


def _render(chunks: list[Chunk], nonce: str) -> str:
    return "".join(f"<<<FILE {nonce} path={c.file} lines={c.start_line}-{c.end_line}>>>\n{c.text}\n<<<END FILE {nonce}>>>\n"
                   for c in sorted(chunks, key=lambda c: (c.file, c.start_line)))


def rag_pack(chunks: list[Chunk], query: str, budget: int = DEFAULT_BUDGET, nonce: str = "rag") -> str:
    if budget <= 0 or not chunks:
        return ""
    bm = _index(chunks)
    docs, scores = bm.retrieve([_terms(query) or ["_"]], k=len(chunks), show_progress=False)
    chosen: list[Chunk] = []
    used = 0
    for idx, score in zip(docs[0], scores[0]):
        c = chunks[int(idx)]
        cost = c.tokens + 24
        if used + cost > budget:
            continue
        chosen.append(c)
        used += cost
    text = _render(chosen, nonce)
    while chosen and count_tokens([text])[0] > budget:
        chosen.pop()
        text = _render(chosen, nonce)
    return text


def _chunks_for(pack: Pack) -> list[Chunk]:
    """Chunks cached on the pack itself (never shared between packs)."""
    cached = getattr(pack, "_unbarked_chunks", None)
    if cached is None:
        cached = chunk_pack(pack)
        pack._unbarked_chunks = cached
    return cached


def _assemble(pack: Pack, head: str, tail: str, query: str, budget: int) -> str:
    preamble = RAG_PREAMBLE.replace("{nonce}", pack.nonce or "rag")
    fixed = count_tokens([preamble + head + tail])[0] + 64
    body = rag_pack(_chunks_for(pack), query, budget - fixed, pack.nonce or "rag")
    return preamble + "\n" + body + "\n\n" + head + tail


def rag_fork_input(pack: Pack, am: AuthModel, batch: list[Route], unmatched: list[str], k: int, n: int,
                   budget: int = DEFAULT_BUDGET) -> str:
    query = " ".join(prompts.route_line(r) for r in batch) + " " + " ".join(unmatched) + " " + \
        " ".join(g.name for g in am.guards) + " " + AUTHZ_TERMS
    return _assemble(pack, prompts.auth_model_text(am) + "\n\n", prompts.fork_prompt(batch, unmatched, k, n), query, budget)


def rag_refute_input(pack: Pack, am: AuthModel, findings: list[Finding], by_id: dict[str, Route],
                     budget: int = DEFAULT_BUDGET) -> str:
    query = " ".join(f.claim + " " + " ".join(prompts.route_line(by_id[r]) for r in f.route_ids if r in by_id)
                     for f in findings) + " middleware permission guard decorator " + AUTHZ_TERMS
    return _assemble(pack, prompts.auth_model_text(am) + "\n\n", prompts.refute_prompt(findings, by_id), query, budget)


def rag_single_input(pack: Pack, budget: int = DEFAULT_BUDGET) -> str:
    return _assemble(pack, "", prompts.SINGLE_TASK, AUTHZ_TERMS + " route router endpoint handler", budget)
