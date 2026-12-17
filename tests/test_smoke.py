import re
import subprocess


def test_fixture_repo(tmp_git_repo):
    repo = tmp_git_repo({"app/main.py": "print('hi')\n", "README.md": "# x\n"})
    assert (repo / "app" / "main.py").read_text() == "print('hi')\n"
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True).stdout.strip()
    assert re.fullmatch(r"[0-9a-f]{40}", head)
