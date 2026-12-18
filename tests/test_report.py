import json

from typer.testing import CliRunner

from tests.test_models import sample_run
from unbarked.cli import app
from unbarked.models import Evidence, Finding, Route, Verdict
from unbarked.report import diff_runs, write_reports


def run_with_findings():
    run = sample_run()
    ev = Evidence(file="api/files.py", quote="db.delete(id)", line_start=18, line_end=18, verified=True)
    f1 = run.findings[0].model_copy(update={"evidence": [ev], "title": "DELETE /files/{id}: no owner check", "p_vuln": 0.91})
    f2 = Finding(id="F002", route_ids=["R0001"], title="Refuted one", cwe="CWE-862", claim="x", request_shape="y",
                 evidence=[], refuted=True, refute_note="global middleware", p_vuln=None, severity=None, rank=None)
    return run.model_copy(update={"findings": [f1, f2]})


def test_sarif_required_keys(tmp_path):
    paths = write_reports(run_with_findings(), tmp_path)
    sarif = json.loads(paths["sarif"].read_text())
    assert sarif["version"] == "2.1.0"
    r0 = sarif["runs"][0]
    assert r0["tool"]["driver"]["name"] == "Unbarked" and r0["tool"]["driver"]["rules"][0]["id"] == "CWE-639"
    assert len(r0["results"]) == 1  # refuted findings are not reported
    res = r0["results"][0]
    assert res["ruleId"] == "CWE-639" and res["level"] == "error"
    loc = res["locations"][0]["physicalLocation"]
    assert loc["artifactLocation"]["uri"] == "api/files.py" and loc["region"]["startLine"] == 18
    assert res["properties"]["p_vuln"] == 0.91


def test_html_contains_findings_and_ledger(tmp_path):
    html = write_reports(run_with_findings(), tmp_path)["html"].read_text(encoding="utf-8")
    assert "DELETE /files/{id}: no owner check" in html and "Refuted one" in html and "db.delete(id)" in html
    assert (tmp_path / "run.json").exists()


def _flag(run, rid, method, path, status):
    r = Route(id=rid, method=method, path=path, file="api/files.py", line=1, decl="")
    v = Verdict(route_id=rid, status=status, invariant="", enforcement=[], violation=None, request_shape=None,
                evidence=[], siblings=[])
    return run.model_copy(update={"routes": run.routes + [r], "verdicts": run.verdicts + [v]})


def test_diff_reports_new_flagged_routes_only():
    base = sample_run()  # R0001 GET /f/{id} flagged
    base = _flag(base, "R0002", "DELETE", "/files/{id}", "cleared")
    head = sample_run()
    head = _flag(head, "R0007", "DELETE", "/files/{id}", "flagged")
    head = _flag(head, "R0008", "POST", "/new", "flagged")
    new = diff_runs(base, head)
    assert sorted((d["method"], d["path"]) for d in new) == [("DELETE", "/files/{id}"), ("POST", "/new")]


def test_cli_diff_exit_code(tmp_path):
    base, head = tmp_path / "base.json", tmp_path / "head.json"
    base.write_text(sample_run().model_dump_json())
    head.write_text(_flag(sample_run(), "R0009", "PUT", "/x", "flagged").model_dump_json())
    res = CliRunner().invoke(app, ["diff", str(base), str(head)])
    assert res.exit_code == 1 and "PUT /x" in res.output
    res2 = CliRunner().invoke(app, ["diff", str(base), str(base)])
    assert res2.exit_code == 0


def test_cli_diff_markdown_for_pr_comment(tmp_path):
    base, head = tmp_path / "base.json", tmp_path / "head.json"
    base.write_text(sample_run().model_dump_json())
    head.write_text(_flag(sample_run(), "R0009", "PUT", "/x", "flagged").model_dump_json())
    res = CliRunner().invoke(app, ["diff", str(base), str(head), "--markdown"])
    assert res.exit_code == 1
    assert res.output.startswith("### Unbarked") and "| `PUT /x` |" in res.output


def test_markdown_cells_are_escaped(tmp_path):
    base, head = tmp_path / "base.json", tmp_path / "head.json"
    base.write_text(sample_run().model_dump_json())
    run = _flag(sample_run(), "R0010", "GET", "/x`|y\n## injected", "flagged")
    v = run.verdicts[-1].model_copy(update={"violation": "ping @octocat | see ```evil``` \r\n- [x] done" + "a" * 500})
    run = run.model_copy(update={"verdicts": run.verdicts[:-1] + [v]})
    head.write_text(run.model_dump_json())
    out = CliRunner().invoke(app, ["diff", str(base), str(head), "--markdown"]).output
    row = next(l for l in out.splitlines() if "/x" in l)
    assert row.count("|") == 4 and "`|" not in row and "```" not in row and "@octocat" not in row
    assert "## injected" not in out.split(row)[1] and len(row) < 600


def test_diff_ignores_refuted_findings():
    base = sample_run()
    head = _flag(sample_run(), "R0011", "DELETE", "/gone", "flagged")
    refuted = Finding(id="F9", route_ids=["R0011"], title="t", cwe="", claim="", request_shape="", evidence=[],
                      refuted=True, refute_note="middleware", p_vuln=None, severity=None, rank=None)
    head = head.model_copy(update={"findings": head.findings + [refuted]})
    assert [d["path"] for d in diff_runs(base, head)] == []


def test_cli_diff_partial_head_exits_2(tmp_path):
    base, head = tmp_path / "b.json", tmp_path / "h.json"
    base.write_text(sample_run().model_dump_json())
    head.write_text(sample_run().model_copy(update={"status": "partial", "error": "no_routes_found"}).model_dump_json())
    res = CliRunner().invoke(app, ["diff", str(base), str(head), "--markdown"])
    assert res.exit_code == 2 and "incomplete" in res.output


def test_partial_head_with_new_flags_still_fails_1(tmp_path):
    base, head = tmp_path / "b.json", tmp_path / "h.json"
    base.write_text(sample_run().model_dump_json())
    h = _flag(sample_run(), "R0012", "PUT", "/p", "flagged").model_copy(update={"status": "partial"})
    head.write_text(h.model_dump_json())
    res = CliRunner().invoke(app, ["diff", str(base), str(head), "--markdown"])
    assert res.exit_code == 1 and "PUT /p" in res.output and "incomplete" in res.output


def test_refuted_new_routes_are_listed_for_review(tmp_path):
    base, head = tmp_path / "b.json", tmp_path / "h.json"
    base.write_text(sample_run().model_dump_json())
    h = _flag(sample_run(), "R0011", "DELETE", "/gone", "flagged")
    refuted = Finding(id="F9", route_ids=["R0011"], title="t", cwe="", claim="", request_shape="", evidence=[],
                      refuted=True, refute_note="global middleware", p_vuln=None, severity=None, rank=None)
    head.write_text(h.model_copy(update={"findings": h.findings + [refuted]}).model_dump_json())
    res = CliRunner().invoke(app, ["diff", str(base), str(head), "--markdown"])
    assert res.exit_code == 0 and "DELETE /gone" in res.output and "refuted" in res.output.lower()


def test_route_refuted_on_base_but_live_on_head_is_reported():
    def with_finding(run, rid, refuted):
        f = Finding(id="F7", route_ids=[rid], title="t", cwe="", claim="", request_shape="", evidence=[],
                    refuted=refuted, refute_note="", p_vuln=None, severity=None, rank=None)
        return run.model_copy(update={"findings": run.findings + [f]})

    base = with_finding(_flag(sample_run(), "R0020", "DELETE", "/x/{id}", "flagged"), "R0020", True)
    head = with_finding(_flag(sample_run(), "R0020", "DELETE", "/x/{id}", "flagged"), "R0020", False)
    assert [(d["method"], d["path"]) for d in diff_runs(base, head)] == [("DELETE", "/x/{id}")]
