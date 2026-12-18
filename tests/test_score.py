from bench.cases import Case
from bench.score import CaseScore, location_gate, norm_route, score_case, summarize
from tests.test_models import sample_run
from unbarked.models import Evidence, Finding, Route

CASE = Case(id="x-ghsa-1", repo="https://github.com/o/r", language="python", framework="fastapi",
            vulnerable_commit="a" * 40, fixed_commit="b" * 40, advisory_url="https://github.com/advisories/GHSA-1",
            fix_url="https://github.com/o/r/commit/b", affected_routes=["DELETE /api/v1/files/{id}", "GET /api/v1/files/{id}/content"],
            root_files=["app/acl.py"], root_symbols=["has_access"], invariant="owner only", violation="shared chat grants all",
            expected_cwes=["CWE-639"], match_keywords=["file"], match_criteria="cross-user file access", sink_files=["app/files.py"],
            sink_locations=[])


def finding(fid, files=(), routes=(), refuted=False, rank=1):
    ev = [Evidence(file=f, quote="q", line_start=1, line_end=1, verified=True) for f in files]
    return Finding(id=fid, route_ids=list(routes), title="t", cwe="CWE-639", claim="c", request_shape="r", evidence=ev,
                   refuted=refuted, refute_note="", p_vuln=0.5, severity=None, rank=rank)


def run_of(findings, routes=()):
    return sample_run().model_copy(update={"findings": findings, "routes": list(routes)})


def test_norm_route_variants():
    assert norm_route("DELETE /api/v1/files/{id}/") == norm_route("delete /api/v1/files/:file_id") == "DELETE /api/v1/files/{}"
    assert norm_route("GET /x/<int:pk>/y") == norm_route("GET /x/[slug]/y") == "GET /x/{}/y"


def test_gate_by_file():
    assert location_gate(finding("F1", files=["app/acl.py"]), run_of([]), CASE)
    assert not location_gate(finding("F1", files=["app/other.py"]), run_of([]), CASE)


def test_gate_by_route_including_suffix_with_literal_segment():
    r = Route(id="R0001", method="GET", path="/{id}/content", file="app/routers/files.py", line=1, decl="")
    assert location_gate(finding("F1", routes=["R0001"]), run_of([], [r]), CASE)
    r2 = Route(id="R0002", method="DELETE", path="/{id}", file="app/routers/x.py", line=1, decl="")
    assert not location_gate(finding("F2", routes=["R0002"]), run_of([], [r2]), CASE)
    assert location_gate(finding("F3", routes=["DELETE /api/v1/files/{file_id}"]), run_of([]), CASE)  # single-arm route string


def judge_matches(ids):
    return lambda f, case: f.id in ids


def test_paired_requires_silence_on_fixed():
    vuln = run_of([finding("F1", files=["app/acl.py"], rank=2), finding("F2", files=["app/acl.py"], rank=1)])
    fixed_silent = run_of([finding("F9", files=["app/other.py"])])
    s = score_case(vuln, fixed_silent, CASE, judge=judge_matches({"F1", "F2"}))
    assert s.detected and s.paired and s.true_rank == 1 and s.n_findings == 2
    fixed_loud = run_of([finding("F1", files=["app/acl.py"])])
    s2 = score_case(vuln, fixed_loud, CASE, judge=judge_matches({"F1", "F2"}))
    assert s2.detected and not s2.paired


def test_refuted_findings_do_not_count():
    vuln = run_of([finding("F1", files=["app/acl.py"], refuted=True)])
    assert not score_case(vuln, None, CASE, judge=judge_matches({"F1"})).detected


def test_out_of_window_counts_as_miss_in_recall_but_not_in_window():
    oow = sample_run().model_copy(update={"status": "error", "error": "out_of_window", "findings": []})
    s_oow = score_case(oow, None, CASE, judge=judge_matches(set()))
    assert not s_oow.in_window and not s_oow.detected
    hit = score_case(run_of([finding("F1", files=["app/acl.py"])]), run_of([]), CASE, judge=judge_matches({"F1"}))
    cases = [CASE, CASE.model_copy(update={"id": "y-ghsa-2"})]
    summ = summarize({"full-fork": {"x-ghsa-1": hit, "y-ghsa-2": s_oow}}, cases, dev_ids={"zzz"})
    row = summ["arms"]["full-fork"]
    assert row["recall"] == "1/2" and row["paired"] == "1/2" and row["in_window_recall"] == "1/1"
    assert any(p["tool"] == "Absentia (paper)" and p["recall"] == "19/30" for p in summ["published"])


def test_public_view_hides_answer_key_prose():
    pub = CASE.public()
    assert not {"invariant", "violation", "match_criteria", "match_keywords"} & set(pub)
    assert pub["advisory_url"] and pub["affected_routes"]


def test_score_all_reads_result_files(tmp_path):
    import json

    from bench.score import score_all

    vuln = run_of([finding("F1", files=["app/acl.py"])])
    for kind, run in (("vuln", vuln), ("fixed", run_of([]))):
        p = tmp_path / "full-fork" / CASE.id / f"{kind}.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({"case": CASE.public(), "kind": kind, "run": run.model_dump()}))
    summary = score_all(tmp_path, [CASE], judge=judge_matches({"F1"}), dev_ids=set())
    assert summary["arms"]["full-fork"]["recall"] == "1/1" and summary["arms"]["full-fork"]["paired"] == "1/1"
    assert (tmp_path / "summary.json").exists()


def test_paired_needs_a_completed_fixed_run():
    vuln = run_of([finding("F1", files=["app/acl.py"])])
    for bad in (run_of([]).model_copy(update={"status": "partial", "error": "no_routes_found"}),
                run_of([]).model_copy(update={"status": "partial", "error": None}),
                run_of([]).model_copy(update={"status": "error", "error": "out_of_window"})):
        s = score_case(vuln, bad, CASE, judge=judge_matches({"F1"}))
        assert s.detected and not s.paired and s.paired_evaluable is False
    ok = score_case(vuln, run_of([]), CASE, judge=judge_matches({"F1"}))
    assert ok.paired and ok.paired_evaluable


def test_summary_reports_paired_evaluable_count():
    vuln = run_of([finding("F1", files=["app/acl.py"])])
    s1 = score_case(vuln, run_of([]), CASE, judge=judge_matches({"F1"}))
    s2 = score_case(vuln, run_of([]).model_copy(update={"status": "partial"}), CASE, judge=judge_matches({"F1"}))
    cases = [CASE, CASE.model_copy(update={"id": "y-ghsa-2"})]
    row = summarize({"a": {"x-ghsa-1": s1, "y-ghsa-2": s2}}, cases, dev_ids=set())["arms"]["a"]
    assert row["paired"] == "1/2" and row["paired_evaluable"] == 1


def test_judge_cache_with_a_corrupt_line_still_loads(tmp_path):
    from bench.score import claude_judge

    cache = tmp_path / "judge.jsonl"
    cache.write_text('{"key": "k1", "case": "x", "match": true, "rationale": "r", "model": "m"}\n'
                     'garbage half line", "model": "m"}\n', encoding="utf-8")
    judge = claude_judge(cache)
    assert callable(judge)
