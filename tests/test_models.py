from unbarked.models import (
    AuthModel, CallLog, Evidence, Finding, ForkOut, GuardDef, Ledger, RefuteItem, RefuteOut, Route,
    RoutePattern, RunResult, Verdict, json_schema,
)

EV = Evidence(file="a.py", quote="if user.is_admin:")


def sample_run() -> RunResult:
    am = AuthModel(principals=["user"], roles=["admin"], ownership="files belong to owner_id",
                   guards=[GuardDef(name="require_user", kind="dependency", enforces="logged in", evidence=[EV])],
                   route_patterns=[RoutePattern(regex=r"@router\.(get|post)\(\"([^\"]+)\"", globs=["**/*.py"],
                                                method_group=1, path_group=2, note="fastapi")],
                   route_files=["a.py"], notes="")
    route = Route(id="R0001", method="GET", path="/f/{id}", file="a.py", line=3, decl='@router.get("/f/{id}")')
    v = Verdict(route_id="R0001", status="flagged", invariant="owner only", enforcement=[], violation="no owner check",
                request_shape="GET /f/<other user's id>", evidence=[EV], siblings=["R0002"])
    f = Finding(id="F001", route_ids=["R0001"], title="IDOR on files", cwe="CWE-639", claim="x", request_shape="y",
                evidence=[EV], refuted=False, refute_note="", p_vuln=0.9, severity=0.8, rank=1)
    call = CallLog(label="scout", model="subq-savant-1.4", response_id="resp_1", input_tokens=10, cached_tokens=0,
                   output_tokens=5, reasoning_tokens=2, latency_s=1.0, cost_usd=0.0, ok=True, error=None)
    return RunResult(run_id="r1", arm="full-fork", repo="o/r", commit="abc1234", pack={"tier": 1}, auth_model=am,
                     routes=[route], verdicts=[v], findings=[f], ledger=Ledger(total=1, cleared=0, flagged=1, unsure=0, missing=0),
                     calls=[call], cost_usd=0.0, wall_s=1.0, status="ok", error=None)


def test_round_trip():
    run = sample_run()
    assert RunResult.model_validate_json(run.model_dump_json()) == run
    fo = ForkOut(verdicts=run.verdicts, extra_routes=run.routes)
    assert ForkOut.model_validate_json(fo.model_dump_json()) == fo
    ro = RefuteOut(items=[RefuteItem(finding_id="F001", keep=True, note="", evidence=[EV])])
    assert RefuteOut.model_validate_json(ro.model_dump_json()) == ro


def _walk(schema: dict, defs: dict):
    if "$ref" in schema:
        yield from _walk(defs[schema["$ref"].split("/")[-1]], defs)
        return
    if schema.get("type") == "object":
        yield schema
        for sub in schema.get("properties", {}).values():
            yield from _walk(sub, defs)
    for key in ("items",):
        if key in schema:
            yield from _walk(schema[key], defs)
    for key in ("anyOf",):
        for sub in schema.get(key, []):
            yield from _walk(sub, defs)


def test_strict_schema():
    for model in (AuthModel, ForkOut, RefuteOut):
        s = json_schema(model)
        defs = s.get("$defs", {})
        objs = list(_walk(s, defs))
        assert objs
        for o in objs:
            assert o.get("additionalProperties") is False
            assert set(o.get("required", [])) == set(o.get("properties", {}))
        assert "default" not in str(s)


def test_lenient_fills_missing_fields_recursively():
    from unbarked.models import SingleOut, lenient

    data = {"findings": [{"route": "DELETE /a/:id", "claim": "x", "evidence": [{"quote": "db.delete(id)"}]}]}
    out = lenient(SingleOut, data)
    f = out.findings[0]
    assert (f.title, f.cwe, f.file, f.request_shape) == ("", "", "", "")
    assert f.evidence[0].file == "" and f.evidence[0].verified is False


def test_lenient_handles_nulls_and_wrong_scalar_types():
    from unbarked.models import ForkOut, lenient

    data = {"verdicts": [{"route_id": "R0001", "status": "flagged", "invariant": None, "enforcement": None,
                          "violation": "v", "request_shape": None, "evidence": [], "siblings": None}]}
    out = lenient(ForkOut, data)
    v = out.verdicts[0]
    assert v.invariant == "" and v.enforcement == [] and v.siblings == [] and out.extra_routes == []


def test_lenient_bad_enum_becomes_unsure():
    from unbarked.models import ForkOut, lenient

    out = lenient(ForkOut, {"verdicts": [{"route_id": "R1", "status": "maybe"}], "extra_routes": []})
    assert out.verdicts[0].status == "unsure"


def test_lenient_unwraps_single_key_envelope():
    from unbarked.models import AuthModel, lenient

    inner = {"principals": ["user"], "roles": ["admin"], "ownership": "o", "guards": [], "route_patterns": [],
             "route_files": ["a.py"], "notes": ""}
    assert lenient(AuthModel, {"auth_model": inner}).route_files == ["a.py"]
    assert lenient(AuthModel, {"result": {"authorization_model": inner}}).roles == ["admin"]
