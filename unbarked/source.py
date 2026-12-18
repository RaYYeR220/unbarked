"""Fetch exactly one commit of a repository, with git hardened against untrusted input."""

from __future__ import annotations

import os
import re
import subprocess
import tempfile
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


class _dir_lock:
    """Cross-process lock via an exclusively created lock file (stale after 30 minutes)."""

    def __init__(self, path: Path, stale_s: float = 1800, poll_s: float = 0.5):
        self.path, self.stale_s, self.poll_s = Path(path), stale_s, poll_s

    def __enter__(self):
        import time

        self.path.parent.mkdir(parents=True, exist_ok=True)
        while True:
            try:
                fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(fd, str(os.getpid()).encode())
                os.close(fd)
                return self
            except FileExistsError:
                try:
                    if time.time() - self.path.stat().st_mtime > self.stale_s:
                        self.path.unlink(missing_ok=True)
                        continue
                except FileNotFoundError:
                    continue
                time.sleep(self.poll_s)

    def __exit__(self, *exc):
        self.path.unlink(missing_ok=True)
        return False


def repo_dirname(repo_url: str) -> str:
    tail = repo_url.rstrip("/").removesuffix(".git").split("/")[-2:]
    return _SAFE_DIR.sub("_", "__".join(tail)) or "repo"


def fetch_commit(repo_url: str, commit: str, cache_dir: Path, *, allow_file: bool = False) -> Path:
    """Shallow-fetch `commit` of `repo_url` into `cache_dir/<owner>__<repo>@<sha12>` and check it out.

    One directory per commit, so parallel runs never share a checkout. Never runs hooks,
    never fetches submodules or LFS objects, checks symlinks out as plain files.
    """
    if not re.fullmatch(r"[0-9a-f]{7,40}", commit):
        raise ValueError(f"commit must be a hex sha, got {commit!r}")
    cache_dir = Path(cache_dir)
    hooks_dir = cache_dir / ".no-hooks"
    hooks_dir.mkdir(parents=True, exist_ok=True)
    dest = cache_dir / f"{repo_dirname(repo_url)}@{commit[:12]}"  # one checkout per commit: safe across processes
    flags = _hardening(allow_file, hooks_dir)
    env = _git_env()

    def git(*args: str) -> str:
        r = subprocess.run(["git", *flags, *args], cwd=dest, env=env, capture_output=True, text=True, timeout=900)
        if r.returncode != 0:
            raise RuntimeError(f"git {' '.join(args[:2])} failed: {r.stderr.strip()[:500]}")
        return r.stdout.strip()

    done_marker = dest / ".git" / "unbarked-ready"
    if done_marker.exists() and done_marker.read_text().strip() == commit:
        return dest
    with _dir_lock(cache_dir / f".{dest.name}.lock"):
        if done_marker.exists() and done_marker.read_text().strip() == commit:
            return dest
        if not (dest / ".git").exists():
            dest.mkdir(parents=True, exist_ok=True)
            git("init", "-q")
            git("remote", "add", "origin", repo_url)
        git("fetch", "-q", "--depth", "1", "--filter=blob:none", "origin", commit)
        git("checkout", "-q", "-f", "FETCH_HEAD")
        git("clean", "-q", "-fdx")
        done_marker.write_text(commit)
    return dest


_GH = re.compile(r"https://github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?(?:@([A-Za-z0-9_.][A-Za-z0-9_./-]*))?")


def parse_github_url(url: str) -> tuple[str, str | None]:
    """Accept only https://github.com/<owner>/<repo>[.git][@ref]. Returns (canonical url, ref or None)."""
    m = _GH.fullmatch(url.strip())
    if not m:
        raise ValueError("expected https://github.com/<owner>/<repo>[@ref]")
    owner, repo, ref = m.groups()
    if owner in {".", ".."} or repo in {".", ".."} or ".." in (ref or "") or (ref or "").startswith("-"):
        raise ValueError("invalid owner, repo or ref")
    return f"https://github.com/{owner}/{repo}", ref


def resolve_ref(repo_url: str, ref: str | None, *, allow_file: bool = False) -> str:
    """Turn a branch/tag (or None = default branch) into a commit sha with `git ls-remote`.

    Matches ref names exactly, in a fixed order (peeled tag, tag, branch); ambiguous input is rejected.
    """
    if ref and re.fullmatch(r"[0-9a-f]{40}", ref):
        return ref
    wanted = ["HEAD"] if not ref else [f"refs/tags/{ref}^{{}}", f"refs/tags/{ref}", f"refs/heads/{ref}"]
    with tempfile.TemporaryDirectory() as hooks:
        flags = _hardening(allow_file, Path(hooks))
        patterns = ["HEAD"] if not ref else [f"refs/tags/{ref}", f"refs/tags/{ref}^{{}}", f"refs/heads/{ref}"]
        r = subprocess.run(["git", *flags, "ls-remote", "--", repo_url, *patterns],
                           env=_git_env(), capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"git ls-remote failed: {r.stderr.strip()[:300]}")
    found = {name: sha for sha, name in (ln.split("\t", 1) for ln in r.stdout.splitlines() if "\t" in ln)}
    if ref and f"refs/tags/{ref}" in found and f"refs/heads/{ref}" in found:
        raise ValueError(f"ref {ref!r} is both a tag and a branch; pass a commit sha")
    for name in wanted:
        if name in found:
            return found[name]
    raise ValueError(f"ref {ref or 'HEAD'!r} not found in {repo_url}")
