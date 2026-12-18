import json
import subprocess

from bench.cases import Case
from bench.run import run_case
from scripts.render_results import render_table, replace_block
from tests.fakes import FakeSavant, FakeSnap
from tests.test_pipeline import FILES, default_handler


def make_case(tmp_git_repo, head_sha) -> Case:
    origin = tmp_git_repo(FILES, name="origin")
    subprocess.run(["git", "config", "uploadpack.allowAnySHA1InWant", "true"], cwd=origin, check=True)
    sha = head_sha(origin)
    return Case(id="o-ghsa-1", repo=origin.as_uri(), language="python", framework="fastapi", vulnerable_commit=sha,
                fixed_commit=sha, advisory_url="https://github.com/advisories/GHSA-x", fix_url="https://x",
                affected_routes=["DELETE /files/{id}"], root_files=["api/files.py"], invariant="secret prose")


async def test_run_case_writes_results_and_skips_existing(tmp_git_repo, head_sha, tmp_path):
    case = make_case(tmp_git_repo, head_sha)
    sav = FakeSavant(default_handler())
    kw = dict(savant=sav, snap=FakeSnap(lambda s: 0.8), results=tmp_path / "results", runs=tmp_path / "runs",
              cache=tmp_path / "cache", allow_file=True)
    out = await run_case("full-fork", case, "vuln", **kw)
    path = tmp_path / "results" / "full-fork" / "o-ghsa-1" / "vuln.json"
    data = json.loads(path.read_text())
    assert data["kind"] == "vuln" and data["case"]["id"] == "o-ghsa-1" and "invariant" not in data["case"]
    assert data["run"]["status"] == "ok" and out.findings
    n = len(sav.requests)
    await run_case("full-fork", case, "vuln", **kw)
    assert len(sav.requests) == n  # complete results are not re-run


async def test_out_of_window_makes_no_calls(tmp_git_repo, head_sha, tmp_path):
    case = make_case(tmp_git_repo, head_sha)
    sav = FakeSavant(default_handler())
    out = await run_case("full-fork", case, "vuln", savant=sav, snap=None, results=tmp_path / "r", runs=tmp_path / "x",
                         cache=tmp_path / "c", allow_file=True, pack_budget=5)
    assert out.status == "error" and out.error == "out_of_window" and sav.requests == []


async def test_short_arm_reuses_full_run(tmp_git_repo, head_sha, tmp_path):
    case = make_case(tmp_git_repo, head_sha)
    kw = dict(snap=None, results=tmp_path / "results", runs=tmp_path / "runs", cache=tmp_path / "cache", allow_file=True)
    await run_case("full-fork", case, "vuln", savant=FakeSavant(default_handler()), **kw)
    sav = FakeSavant(default_handler())
    out = await run_case("rag-fork", case, "vuln", savant=sav, **kw)
    assert "scout" not in [r["label"] for r in sav.requests] and out.ledger.total == 3


def test_render_table_and_replace_block():
    summary = {"arms": {"full-fork": {"recall": "21/30", "paired": "20/30", "paired_evaluable": 26, "held_out_recall": "19/27",
                                      "mean_findings": 4.2, "true_rank_top3": 15, "cost_usd": 12.3}},
               "published": [{"tool": "Absentia (paper)", "recall": "19/30", "paired": "17/30"}]}
    table = render_table(summary)
    assert "21/30" in table and "Absentia (paper)" in table and table.count("\n|") >= 3
    assert "20/30 (26 checkable)" in table
    readme = "intro\n<!-- results:start -->\nold\n<!-- results:end -->\nend\n"
    out = replace_block(readme, table)
    assert "old" not in out and "21/30" in out and out.startswith("intro") and out.endswith("end\n")


async def test_case_claimed_by_another_process_is_skipped(tmp_git_repo, head_sha, tmp_path):
    from bench.run import Busy

    case = make_case(tmp_git_repo, head_sha)
    lock = tmp_path / "runs" / "full-fork" / case.id / "vuln.lock"
    lock.parent.mkdir(parents=True)
    lock.write_text("12345")
    sav = FakeSavant(default_handler())
    import pytest

    with pytest.raises(Busy):
        await run_case("full-fork", case, "vuln", savant=sav, snap=None, results=tmp_path / "results",
                       runs=tmp_path / "runs", cache=tmp_path / "cache", allow_file=True)
    assert sav.requests == []
    assert lock.exists()  # someone else's claim is left alone


async def test_claim_released_after_run(tmp_git_repo, head_sha, tmp_path):
    case = make_case(tmp_git_repo, head_sha)
    await run_case("full-fork", case, "vuln", savant=FakeSavant(default_handler()), snap=None,
                   results=tmp_path / "results", runs=tmp_path / "runs", cache=tmp_path / "cache", allow_file=True)
    assert not (tmp_path / "runs" / "full-fork" / case.id / "vuln.lock").exists()
