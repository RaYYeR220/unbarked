"""Fetch exactly one commit of a repository, with git hardened against untrusted input."""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

_SAFE_DIR = re.compile(r"[^A-Za-z0-9_.-]+")


def _git_env() -> dict[str, str]:
    env = dict(os.environ)
    env.update(GIT_TERMINAL_PROMPT="0", GIT_LFS_SKIP_SMUDGE="1", GIT_CONFIG_NOSYSTEM="1")
    return env


def _hardening(allow_file: bool, hooks_dir: Path) -> list[str]:
    flags = [
        "-c", "protocol.allow=never",
        "-c", "protocol.https.allow=always",
        "-c", f"core.hooksPath={hooks_dir.as_posix()}",
        "-c", "core.symlinks=false",
        "-c", "core.autocrlf=false",
        "-c", "submodule.recurse=false",
        "-c", "advice.detachedHead=false",
    ]
    if allow_file:
        flags += ["-c", "protocol.file.allow=always"]
    return flags


def repo_dirname(repo_url: str) -> str:
    tail = repo_url.rstrip("/").removesuffix(".git").split("/")[-2:]
    return _SAFE_DIR.sub("_", "__".join(tail)) or "repo"


def fetch_commit(repo_url: str, commit: str, cache_dir: Path, *, allow_file: bool = False) -> Path:
    """Shallow-fetch `commit` of `repo_url` into `cache_dir/<owner>__<repo>` and check it out.

    Reuses the directory across commits of the same repo. Never runs hooks,
    never fetches submodules or LFS objects, checks symlinks out as plain files.
    """
    if not re.fullmatch(r"[0-9a-f]{7,40}", commit):
        raise ValueError(f"commit must be a hex sha, got {commit!r}")
    cache_dir = Path(cache_dir)
    hooks_dir = cache_dir / ".no-hooks"
    hooks_dir.mkdir(parents=True, exist_ok=True)
    dest = cache_dir / repo_dirname(repo_url)
    flags = _hardening(allow_file, hooks_dir)
    env = _git_env()

    def git(*args: str) -> str:
        r = subprocess.run(["git", *flags, *args], cwd=dest, env=env, capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"git {' '.join(args[:2])} failed: {r.stderr.strip()[:500]}")
        return r.stdout.strip()

    if not (dest / ".git").exists():
        dest.mkdir(parents=True, exist_ok=True)
        git("init", "-q")
        git("remote", "add", "origin", repo_url)
    git("fetch", "-q", "--depth", "1", "--filter=blob:none", "origin", commit)
    git("checkout", "-q", "-f", "FETCH_HEAD")
    git("clean", "-q", "-fdx")
    return dest
