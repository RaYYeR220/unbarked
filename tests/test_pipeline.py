import json

import pytest

from tests.fakes import CallFailed, FakeSavant, FakeSnap
from unbarked.pack import Pack, RepoFile
from unbarked.pipeline import audit, audit_single

FILES = {
    "api/files.py": (
        'from fastapi import APIRouter\nrouter = APIRouter()\n\n'
        '@router.get("/files/{id}")\ndef get_file(id, user):\n    f = db.get(id)\n    check_owner(f, user)\n    return f\n\n'
        '@router.put("/files/{id}")\ndef put_file(id, user):\n    f = db.get(id)\n    check_owner(f, user)\n    return f.save()\n\n'
        '@router.delete("/files/{id}")\ndef del_file(id, user):\n    db.delete(id)\n'
    ),
    "api/auth.py": "def check_owner(f, user):\n    if f.owner_id != user.id:\n        raise Forbidden()\n",
}

SCOUT = {
    "principals": ["user"], "roles": [], "ownership": "files have owner_id",
    "guards": [{"name": "check_owner", "kind": "helper", "enforces": "owner only",
                "evidence": [{"file": "api/auth.py", "quote": "if f.owner_id != user.id:", "line_start": None, "line_end": None, "verified": False}]}],
    "route_patterns": [{"regex": r'@router\.(get|put|delete)\("([^"]+)"', "globs": ["**/*.py"], "method_group": 1, "path_group": 2, "note": ""}],
    "route_files": ["api/files.py"], "notes": "",
}


def ev(file, quote):
    return {"file": file, "quote": quote, "line_start": None, "line_end": None, "verified": False}


def verdict(rid, status, quote=None):
    flagged = status == "flagged"
    return {"route_id": rid, "status": status, "invariant": "owner only",
            "enforcement": [] if flagged else [ev("api/files.py", "check_owner(f, user)")],
            "violation": "no owner check" if flagged else None,
            "request_shape": f"{rid} with another user's id" if flagged else None,
            "evidence": [ev("api/files.py", quote or "db.delete(id)")] if flagged else [], "siblings": []}


def make_pack() -> Pack:
    fs = [RepoFile(p, t, 10) for p, t in sorted(FILES.items())]
    return Pack(repo="o/r", commit="abc1234", tier=1, files=fs, text="<<<FILE n path=api/files.py>>>", total_tokens=20, nonce="n")


def ids_in(text: str) -> list[str]:
    return [r for r in ("R0001", "R0002", "R0003") if r in text.split("Routes:")[-1]]


def default_handler(flag=("R0003",), refute_drop=(), fail_once=None, omit=(), refute_quote="check_owner(f, user)"):
    state = {"failed": False}

    def h(label, text, prev):
        if label == "scout":
            return SCOUT
        if label.startswith("fork"):
            ids = ids_in(text)
            if fail_once and fail_once in ids and not state["failed"]:
                state["failed"] = True
                return CallFailed("boom")
            return {"verdicts": [verdict(i, "flagged" if i in flag else "cleared",
                                         "return f.save()" if i == "R0002" else None)
                                 for i in ids if i not in omit], "extra_routes": []}
        if label == "refute":
            fids = [line.split()[0] for line in text.split("Findings:")[-1].strip().splitlines() if line.startswith("F")]
            return {"items": [{"finding_id": f, "keep": f not in refute_drop, "note": "",
                               "evidence": [ev("api/files.py", refute_quote)] if f in refute_drop and refute_quote else []}
                              for f in fids]}
        raise AssertionError(label)

    return h


async def test_full_flow_ranks_by_p():
    sav = FakeSavant(default_handler(flag=("R0002", "R0003")))
    snap = FakeSnap(lambda s: 0.9 if "DELETE" in s else 0.4)
    run = await audit(make_pack(), savant=sav, snap=snap)
    assert run.status == "ok"
    assert (run.ledger.total, run.ledger.flagged, run.ledger.cleared) == (3, 2, 1)
    top = run.findings[0]
    assert top.route_ids == ["R0003"] and top.rank == 1 and top.p_vuln == pytest.approx(0.9) and top.cwe == "CWE-639"
    assert run.findings[1].rank == 2
    assert top.evidence[0].verified and top.evidence[0].line_start == 18


async def test_forks_use_previous_response_id():
    sav = FakeSavant(default_handler())
    await audit(make_pack(), savant=sav, snap=None, batch_size=1)
    forks = [r for r in sav.requests if r["label"].startswith("fork")]
    assert len(forks) == 3 and all(r["prev"] == "resp_scout" for r in forks)


async def test_missing_ids_requeued_then_unsure():
    sav = FakeSavant(default_handler(omit=("R0003",)))
    run = await audit(make_pack(), savant=sav, snap=None)
    forks = [r for r in sav.requests if r["label"].startswith("fork")]
    assert len(forks) == 2
    assert run.ledger.unsure == 1 and run.ledger.missing == 1
    assert next(v for v in run.verdicts if v.route_id == "R0003").status == "unsure"


async def test_foreign_ids_ignored():
    def h(label, text, prev):
        out = default_handler()(label, text, prev)
        if label.startswith("fork"):
            out["verdicts"].append(verdict("R9999", "flagged"))
        return out

    run = await audit(make_pack(), savant=FakeSavant(h), snap=None)
    assert run.ledger.total == 3
    assert all(v.route_id != "R9999" for v in run.verdicts)


async def test_zero_routes_reports_no_routes_not_clean():
    def h(label, text, prev):
        return {**SCOUT, "route_patterns": [], "route_files": []} if label.startswith("scout") else AssertionError(label)

    sav = FakeSavant(h)
    run = await audit(make_pack(), savant=sav, snap=None)
    assert run.status == "partial" and run.error == "no_routes_found"
    assert [r["label"] for r in sav.requests] == ["scout", "scout-retry"]


async def test_resume_skips_scout(tmp_path):
    sav1 = FakeSavant(default_handler(fail_once="R0003"))
    run1 = await audit(make_pack(), savant=sav1, snap=None, batch_size=1, run_dir=tmp_path, run_id="r1")
    assert run1.status == "partial"
    assert json.loads((tmp_path / "run.json").read_text())["status"] == "partial"
    sav2 = FakeSavant(default_handler())
    run2 = await audit(make_pack(), savant=sav2, snap=None, batch_size=1, run_dir=tmp_path, run_id="r1")
    labels = [r["label"] for r in sav2.requests]
    assert "scout" not in labels and sum(l.startswith("fork") for l in labels) == 1
    assert run2.status == "ok" and run2.ledger.flagged == 1 and run2.ledger.missing == 0


async def test_refuted_finding_not_sent_to_snap():
    sav = FakeSavant(default_handler(flag=("R0002", "R0003"), refute_drop=("F001",)))
    snap = FakeSnap(lambda s: 0.7)
    run = await audit(make_pack(), savant=sav, snap=snap)
    refuted = [f for f in run.findings if f.refuted]
    assert len(refuted) == 1 and refuted[0].rank is None and len(snap.states) == 1


async def test_events_emitted_in_order():
    seen = []
    await audit(make_pack(), savant=FakeSavant(default_handler()), snap=FakeSnap(lambda s: 0.8), on_event=lambda e: seen.append(e.kind))
    assert seen[0] == "pack" and seen[1] == "scout" and seen[-1] == "done"
    assert {"inventory", "fork_start", "fork_done", "refute", "snap", "finding"} <= set(seen)


async def test_audit_single_returns_ranked_findings():
    out = {"findings": [{"route": "DELETE /files/{id}", "file": "api/files.py", "title": "IDOR delete", "cwe": "CWE-639",
                         "claim": "any user deletes any file", "request_shape": "DELETE /files/7",
                         "evidence": [ev("api/files.py", "db.delete(id)")]}]}
    sav = FakeSavant(lambda label, text, prev: out)
    run = await audit_single(make_pack(), savant=sav)
    assert run.arm == "full-single" and len(sav.requests) == 1
    assert run.findings[0].rank == 1 and run.findings[0].evidence[0].verified


async def test_refutation_without_verifiable_quote_is_ignored():
    sav = FakeSavant(default_handler(flag=("R0003",), refute_drop=("F001",), refute_quote="check_permission(user)"))
    run = await audit(make_pack(), savant=sav, snap=None)
    assert not run.findings[0].refuted and "ignored" in run.findings[0].refute_note


async def test_empty_scout_is_retried_once():
    calls = {"scout": 0}

    def h(label, text, prev):
        if label.startswith("scout"):
            calls["scout"] += 1
            return {} if calls["scout"] == 1 else SCOUT
        return default_handler()(label, text, prev)

    sav = FakeSavant(h)
    run = await audit(make_pack(), savant=sav, snap=None)
    assert calls["scout"] == 2 and run.ledger.total == 3 and run.status == "ok"
    forks = [r for r in sav.requests if r["label"].startswith("fork")]
    assert forks and all(r["prev"] == "resp_scout-retry" for r in forks)


async def test_unexpected_error_marks_run_partial_and_saves(tmp_path):
    def h(label, text, prev):
        if label.startswith("fork"):
            return KeyError("answers")
        return default_handler()(label, text, prev)

    run = await audit(make_pack(), savant=FakeSavant(h), snap=None, run_dir=tmp_path, run_id="r9")
    assert run.status == "partial" and "KeyError" in (run.error or "")
    assert json.loads((tmp_path / "run.json").read_text())["status"] == "partial"


async def test_budget_exceeded_still_propagates_after_saving(tmp_path):
    from unbarked.llm import BudgetExceeded

    def h(label, text, prev):
        if label.startswith("fork"):
            return BudgetExceeded("cap")
        return default_handler()(label, text, prev)

    with pytest.raises(BudgetExceeded):
        await audit(make_pack(), savant=FakeSavant(h), snap=None, run_dir=tmp_path, run_id="r10")
    assert json.loads((tmp_path / "run.json").read_text())["status"] == "partial"


async def test_run_dir_of_another_commit_is_not_resumed(tmp_path):
    await audit(make_pack(), savant=FakeSavant(default_handler()), snap=None, run_dir=tmp_path, run_id="r1")
    other = make_pack()
    other.commit = "def5678"
    sav = FakeSavant(default_handler())
    run = await audit(other, savant=sav, snap=None, run_dir=tmp_path, run_id="r2")
    assert "scout" in [r["label"] for r in sav.requests]
    assert run.commit == "def5678" and run.ledger.total == 3
