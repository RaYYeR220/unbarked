import subprocess

import pytest

from unbarked.source import parse_github_url, resolve_ref


@pytest.mark.parametrize("url,expected", [
    ("https://github.com/open-webui/open-webui", ("https://github.com/open-webui/open-webui", None)),
    ("https://github.com/a/b.git", ("https://github.com/a/b", None)),
    ("https://github.com/a/b@v1.2.3", ("https://github.com/a/b", "v1.2.3")),
    ("https://github.com/a_b/c.d@4d2f18981051205016bd24d39521e25a33581225",
     ("https://github.com/a_b/c.d", "4d2f18981051205016bd24d39521e25a33581225")),
])
def test_parse_github_url_accepts(url, expected):
    assert parse_github_url(url) == expected


@pytest.mark.parametrize("url", [
    "http://github.com/a/b", "file:///etc/passwd", "git@github.com:a/b.git", "https://github.com/a/b/../c",
    "https://gitlab.com/a/b", "https://github.com/a;rm/b", "https://github.com/a/b@--upload-pack=x",
    "https://github.com/a", "https://github.com/a/b/tree/main", "https://github.com/../b",
])
def test_parse_github_url_rejects(url):
    with pytest.raises(ValueError):
        parse_github_url(url)


def test_resolve_ref_local(tmp_git_repo, head_sha):
    repo = tmp_git_repo({"a.py": "x = 1\n"})
    sha = head_sha(repo)
    assert resolve_ref(repo.as_uri(), "main", allow_file=True) == sha
    assert resolve_ref(repo.as_uri(), None, allow_file=True) == sha
    assert resolve_ref(repo.as_uri(), sha, allow_file=True) == sha
