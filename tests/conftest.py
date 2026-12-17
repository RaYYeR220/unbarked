import subprocess
from pathlib import Path

import pytest


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def tmp_git_repo(tmp_path):
    """Build a throwaway git repo with one commit. Returns the repo path."""

    def make(files: dict[str, str | bytes], name: str = "repo") -> Path:
        repo = tmp_path / name
        repo.mkdir()
        for rel, content in files.items():
            p = repo / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(content, bytes):
                p.write_bytes(content)
            else:
                p.write_text(content, encoding="utf-8", newline="")
        _git(repo, "init", "-q", "-b", "main")
        _git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "add", "-A")
        _git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "-c", "core.autocrlf=false", "commit", "-q", "-m", "init")
        return repo

    return make


@pytest.fixture
def head_sha():
    def get(repo: Path) -> str:
        return _git(repo, "rev-parse", "HEAD")

    return get
