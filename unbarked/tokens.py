"""Token counting with a Qwen-family tokenizer (Savant's lineage), cached locally."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from tokenizers import Tokenizer

TOKENIZER_ID = "Qwen/Qwen2.5-7B-Instruct"
CACHE = Path(__file__).resolve().parent.parent / ".cache" / "tokenizer.json"


@lru_cache(maxsize=1)
def _tokenizer() -> Tokenizer:
    if CACHE.exists():
        return Tokenizer.from_file(str(CACHE))
    tok = Tokenizer.from_pretrained(TOKENIZER_ID)
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    tok.save(str(CACHE))
    return tok


def count_tokens(texts: list[str]) -> list[int]:
    """Token count per text (no special tokens)."""
    if not texts:
        return []
    encs = _tokenizer().encode_batch(texts, add_special_tokens=False)
    return [len(e.ids) for e in encs]
