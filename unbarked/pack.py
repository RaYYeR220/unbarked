"""Turn a checked-out repository into one long-context document.

Tier 1 keeps all source code (frontend included). Tier 2, used only when tier 1
does not fit the budget, also drops client-UI code. Rules are generic: nothing
here knows which file holds a bug.
"""

from __future__ import annotations

import os
import re
import secrets
import subprocess
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from .tokens import count_tokens

DEFAULT_BUDGET = 3_300_000
MAX_FILE_BYTES = 2 * 1024 * 1024
MAX_CONFIG_BYTES = 200 * 1024

CODE_EXT = {".py", ".js", ".ts", ".mjs", ".cjs", ".tsx", ".jsx", ".go", ".rb", ".php", ".java",
            ".kt", ".rs", ".cs", ".astro", ".vue", ".svelte", ".prisma", ".graphql", ".gql"}
JSLIKE_EXT = {".js", ".ts", ".mjs", ".cjs", ".tsx", ".jsx", ".astro", ".vue", ".svelte"}
CONFIG_EXT = {".yaml", ".yml", ".toml", ".json"}
CONFIG_HINTS = ("route", "auth", "permission", "polic", "settings", "config")
LOCKFILES = {"package-lock.json", "yarn.lock", "pnpm-lock.yaml", "poetry.lock", "uv.lock",
             "cargo.lock", "gemfile.lock", "composer.lock", "pipfile.lock", "go.sum",
             "bun.lockb", "npm-shrinkwrap.json"}
TEST_DIRS = ("/test/", "/tests/", "/__tests__/", "/spec/", "/specs/", "/e2e/", "/__mocks__/")
TEST_NAME = re.compile(r"(\.test\.|\.spec\.|^conftest\.py$|^test_.*\.py$|_test\.py$|^tests\.py$|_test\.go$)")
MIGRATION_DIRS = ("/migrations/", "/alembic/versions/")
LOCALE_DIRS = ("/locale/", "/locales/", "/i18n/", "/translations/", "/l10n/")
VENDOR_DIRS = ("/vendor/", "/node_modules/", "/third_party/", "/third-party/", "/static/", "/dist/", "/build/")
PUBLIC_ASSETS = re.compile(r"^(?:(?!/src/).)*/public/")
MINIFIED_NAME = re.compile(r"([.\-]min\.(js|css)$|_compressed\.js$|\.bundle\.js$|\.worker-[\w-]+\.js$)")
SERVER_HINT = re.compile(r"(^|[/_\-.@])(api|server|trpc|routers?|routes|_?handlers?)([/_\-.]|$)")
DOC_DIRS = ("/docs/", "/doc/", "/docs_src/", "/examples/", "/example/", "/samples/", "/sample/")
FIXTURE_DIRS = ("/fixtures/", "/fixture/", "/__fixtures__/")


@dataclass
class RepoFile:
    path: str
    text: str
    tokens: int


@dataclass
class Pack:
    repo: str
    commit: str
    tier: int
    files: list[RepoFile]
    text: str
    total_tokens: int
    dropped: dict[str, int] = field(default_factory=Counter)
    over_budget: bool = False
    nonce: str = ""

    def stats(self) -> dict:
        return {"repo": self.repo, "commit": self.commit, "tier": self.tier, "files": len(self.files),
                "total_tokens": self.total_tokens, "dropped": dict(self.dropped), "over_budget": self.over_budget}


def looks_minified(text: str) -> bool:
    if len(text) < 10_000:
        return False
    return len(text) / (text.count("\n") + 1) > 300


def drop_reason(path: str, size: int, *, lang: str, is_next: bool, tier: int) -> str | None:
    """None if the file belongs in the pack, else the reason it is dropped."""
    p = "/" + path.lower()
    d, name = p.rsplit("/", 1)
    d += "/"
    ext = os.path.splitext(name)[1]

    if name in LOCKFILES:
        return "vendored"
    if ext in CONFIG_EXT:
        if not any(h in p for h in CONFIG_HINTS) or size >= MAX_CONFIG_BYTES:
            return "ext"
        if name.startswith("tsconfig") or name.startswith("."):
            return "ext"
    elif ext not in CODE_EXT:
        return "ext"
    if any(t in d for t in TEST_DIRS) or TEST_NAME.search(name):
        return "test"
    if any(m in d for m in MIGRATION_DIRS):
        return "migration"
    if any(x in d for x in LOCALE_DIRS):
        return "locale"
    if any(v in d for v in VENDOR_DIRS) or PUBLIC_ASSETS.match(d) or MINIFIED_NAME.search(name) or name.endswith(".map"):
        return "vendored"
    if any(x in d for x in DOC_DIRS):
        return "docs"
    if any(f in d for f in FIXTURE_DIRS):
        return "fixture"
    if "generated" in p:
        return "generated"
    if tier == 1 or SERVER_HINT.search(d):
        return None
    # tier 2: client-UI heuristics
    js_like = ext in JSLIKE_EXT
    if lang == "python":
        return "frontend" if js_like and "server" not in d else None
    if "/components/" in d or ("/pages/" in d and "api" not in p):
        return "frontend"
    if "/frontend/" in d or "/client/" in d or "/ui/" in d:
        return "frontend"
    if "/web/" in d and "server" not in p and "api" not in p:
        return "frontend"
    if is_next and "/app/" in d and "/api/" not in p:
        return "frontend"
    if ext in (".tsx", ".jsx", ".astro", ".vue", ".svelte"):
        return "frontend"
    return None


def _tracked(repo_dir: Path) -> list[tuple[str, bool]]:
    """(path, is_symlink) for every tracked file."""
    out = subprocess.run(["git", "ls-files", "-s", "-z"], cwd=repo_dir, capture_output=True, check=True).stdout
    items = []
    for rec in out.decode("utf-8", "replace").split("\0"):
        if not rec:
            continue
        meta, path = rec.split("\t", 1)
        items.append((path, meta.split()[0] == "120000"))
    return items


_UNSAFE_PATH = re.compile(r"[\x00-\x1f\x7f<>]")


def _wrap(path: str, text: str, nonce: str) -> str:
    """One file block. The per-pack nonce makes the boundaries unforgeable by repo content."""
    n = text.count("\n") + (0 if text.endswith("\n") or not text else 1)
    body = text if text.endswith("\n") or not text else text + "\n"
    safe = _UNSAFE_PATH.sub("_", path)
    return f"<<<FILE {nonce} path={safe} lines={n}>>>\n{body}<<<END FILE {nonce}>>>\n"


def pack_repo(repo_dir: Path, *, repo: str, commit: str, budget: int = DEFAULT_BUDGET) -> Pack:
    repo_dir = Path(repo_dir)
    dropped: Counter = Counter()
    candidates: list[tuple[str, int]] = []
    for path, is_link in _tracked(repo_dir):
        full = repo_dir / path
        if is_link or full.is_symlink():
            dropped["symlink"] += 1
            continue
        try:
            size = full.stat().st_size
        except OSError:
            dropped["missing"] += 1
            continue
        candidates.append((path, size))

    py = sum(p.endswith(".py") for p, _ in candidates)
    js = sum(os.path.splitext(p)[1] in JSLIKE_EXT for p, _ in candidates)
    lang = "python" if py >= js else "ts"
    is_next = any(re.search(r"(^|/)next\.config\.(js|mjs|ts)$", p) for p, _ in candidates)

    texts: dict[str, str] = {}
    base_drop: Counter = Counter()
    tier1: list[str] = []
    for path, size in sorted(candidates):
        reason = drop_reason(path, size, lang=lang, is_next=is_next, tier=1)
        if reason is None and size > MAX_FILE_BYTES:
            reason = "too_large"
        if reason is None:
            raw = (repo_dir / path).read_bytes()
            if b"\0" in raw[:8192]:
                reason = "binary"
            else:
                text = raw.decode("utf-8", errors="replace").replace("\r\n", "\n")
                if looks_minified(text):
                    reason = "vendored"
                else:
                    texts[path] = text
                    tier1.append(path)
        if reason:
            base_drop[reason] += 1
    dropped.update(base_drop)

    nonce = secrets.token_hex(8)
    wrapped = {p: _wrap(p, texts[p], nonce) for p in tier1}
    # count with a fixed placeholder nonce so totals don't jitter with the random one
    tok = dict(zip(tier1, count_tokens([_wrap(p, texts[p], "0" * len(nonce)) for p in tier1])))

    def build(paths: list[str], tier: int, extra: Counter) -> Pack:
        files = [RepoFile(p, texts[p], tok[p]) for p in paths]
        total = sum(f.tokens for f in files)
        return Pack(repo=repo, commit=commit, tier=tier, files=files, text="".join(wrapped[p] for p in paths),
                    total_tokens=total, dropped=dropped + extra, over_budget=total > budget, nonce=nonce)

    pack = build(tier1, 1, Counter())
    if not pack.over_budget:
        return pack
    sizes = dict(candidates)
    tier2, ui_drop = [], Counter()
    for p in tier1:
        if drop_reason(p, sizes[p], lang=lang, is_next=is_next, tier=2):
            ui_drop["frontend"] += 1
        else:
            tier2.append(p)
    return build(tier2, 2, ui_drop)


if __name__ == "__main__":  # quick size check: python -m unbarked.pack <repo_dir>
    target = Path(sys.argv[1])
    sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=target, capture_output=True, text=True).stdout.strip()
    pk = pack_repo(target, repo=target.name, commit=sha)
    print(pk.stats())
