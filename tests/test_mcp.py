import asyncio

from tests.test_models import sample_run
from unbarked import mcp_server


def test_tools_registered():
    tools = asyncio.run(mcp_server.mcp.list_tools())
    assert {t.name for t in tools} == {"audit_repo", "explain_route", "ask_authz"}


def test_explain_route_reads_stored_run(tmp_path, monkeypatch):
    run = sample_run()
    d = tmp_path / "runs" / "r1"
    d.mkdir(parents=True)
    (d / "run.json").write_text(run.model_dump_json())
    monkeypatch.setattr(mcp_server, "RUNS", tmp_path / "runs")
    text = mcp_server.explain_route("r1", "GET /f/{id}")
    assert "flagged" in text and "no owner check" in text and "R0001" in text
    assert "not found" in mcp_server.explain_route("r1", "POST /nope")
