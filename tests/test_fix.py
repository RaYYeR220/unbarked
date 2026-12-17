from tests.fakes import FakeSavant
from unbarked.fix import propose_fix
from unbarked.models import AuthModel, Evidence, Finding, Route

SRC = "def del_file(id, user):\n    db.delete(id)\n"
GOOD = """--- a/api/files.py
+++ b/api/files.py
@@ -1,2 +1,4 @@
 def del_file(id, user):
+    f = db.get(id)
+    check_owner(f, user)
     db.delete(id)
"""
AM = AuthModel(principals=["user"], roles=[], ownership="", guards=[], route_patterns=[], route_files=[], notes="")
ROUTE = Route(id="R0003", method="DELETE", path="/files/{id}", file="api/files.py", line=1, decl="def del_file")
FINDING = Finding(id="F001", route_ids=["R0003"], title="t", cwe="CWE-639", claim="c", request_shape="r",
                  evidence=[Evidence(file="api/files.py", quote="db.delete(id)")], refuted=False, refute_note="",
                  p_vuln=0.9, severity=1.0, rank=1)


def handler(diff):
    def h(label, text, prev):
        if label.startswith("fix"):
            return {"diff": diff, "explanation": "add owner check", "test_sketch": "delete as other user -> 403"}
        if label.startswith("recheck"):
            assert "check_owner(f, user)" in text  # the patched code is what gets re-read
            return {"verdicts": [{"route_id": "R0003", "status": "cleared", "invariant": "owner", "enforcement": [],
                                  "violation": None, "request_shape": None, "evidence": [], "siblings": []}], "extra_routes": []}
        raise AssertionError(label)
    return h


async def test_valid_diff_applies_and_rechecks(tmp_git_repo):
    repo = tmp_git_repo({"api/files.py": SRC})
    sav = FakeSavant(handler(GOOD))
    res = await propose_fix(FINDING, savant=sav, scout_response_id="resp_scout", repo_dir=repo, auth_model=AM, routes=[ROUTE])
    assert res.applies is True and res.recheck is not None and res.recheck.status == "cleared"
    assert sav.requests[0]["prev"] == "resp_scout"
    assert (repo / "api" / "files.py").read_text() == SRC  # the checkout itself is never modified


async def test_malformed_diff_does_not_raise(tmp_git_repo):
    repo = tmp_git_repo({"api/files.py": SRC})
    sav = FakeSavant(handler("this is not a diff"))
    res = await propose_fix(FINDING, savant=sav, scout_response_id="resp_scout", repo_dir=repo, auth_model=AM, routes=[ROUTE])
    assert res.applies is False and res.recheck is None
    assert [r["label"] for r in sav.requests] == ["fix-F001"]


async def test_planted_hook_in_shared_temp_never_runs(tmp_git_repo, tmp_path):
    import tempfile
    from pathlib import Path

    marker = tmp_path / "pwned"
    hooks = Path(tempfile.gettempdir()) / "unbarked-no-hooks"
    hooks.mkdir(exist_ok=True)
    for name in ("pre-commit", "post-commit", "post-checkout"):
        h = hooks / name
        h.write_text(f"#!/bin/sh\necho x > '{marker.as_posix()}'\n", newline="\n")
        h.chmod(0o755)
    try:
        repo = tmp_git_repo({"api/files.py": SRC})
        await propose_fix(FINDING, savant=FakeSavant(handler(GOOD)), scout_response_id="resp_scout", repo_dir=repo,
                          auth_model=AM, routes=[ROUTE])
        assert not marker.exists()
    finally:
        for name in ("pre-commit", "post-commit", "post-checkout"):
            (hooks / name).unlink(missing_ok=True)
