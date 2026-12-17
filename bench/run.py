"""Run the arms over BAC-Bench commits. Resumable: complete results are never re-run."""

from __future__ import annotations

import json
import uuid
from pathlib import Path

from unbarked.models import Ledger, RunResult
from unbarked.pack import DEFAULT_BUDGET, pack_repo
from unbarked.pipeline import audit, audit_single
from unbarked.source import fetch_commit

from .cases import Case

ARMS = ["full-fork", "full-single", "rag-fork", "tool-fork", "rag-single"]
# The paper's run-to-run subset (instances below 100 routes).
LE100 = {"payload-puck-ghsa-65w6-pf7x-5g85", "git-proxy-ghsa-39p2-8hq9-fwj6", "aegra-aegra-ghsa-m98r-6667-4wq7",
         "actualbudget-actual-qmjj-p7m9-wjrv", "frangoteam-FUXA-ghsa-8ghr-w65f-j3qr", "parse-server-ghsa-5f92-jrq3-28rc",
         "rallly-ghsa-4j32-25f9-qgfm", "khoj-ghsa-6whj-7qmg-86qj"}


class Busy(RuntimeError):
    """Another process has claimed this case/commit."""


def _claim(lock: Path, stale_s: float = 4 * 3600) -> None:
    import os
    import time

    lock.parent.mkdir(parents=True, exist_ok=True)
    try:
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        if time.time() - lock.stat().st_mtime < stale_s:
            raise Busy(str(lock)) from None
        lock.unlink(missing_ok=True)
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    os.write(fd, str(os.getpid()).encode())
    os.close(fd)


def result_path(results: Path, arm: str, case_id: str, kind: str, rep: int | None = None) -> Path:
    return Path(results) / arm / case_id / (f"{kind}-r{rep}.json" if rep else f"{kind}.json")


def load_result(path: Path) -> RunResult | None:
    if not path.exists():
        return None
    return RunResult.model_validate(json.loads(path.read_text(encoding="utf-8"))["run"])


def _write(path: Path, case: Case, kind: str, run: RunResult) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"case": case.public(), "kind": kind, "run": run.model_dump()}, indent=1), encoding="utf-8")
    tmp.replace(path)


def _out_of_window(arm: str, case: Case, sha: str, pack) -> RunResult:
    return RunResult(run_id=uuid.uuid4().hex[:12], arm=arm, repo=case.repo, commit=sha, pack=pack.stats(), auth_model=None,
                     routes=[], verdicts=[], findings=[], ledger=Ledger(total=0, cleared=0, flagged=0, unsure=0, missing=0),
                     calls=[], cost_usd=0.0, wall_s=0.0, status="error", error="out_of_window")


async def run_case(arm: str, case: Case, kind: str, *, savant, snap, results: Path, runs: Path, cache: Path,
                   rep: int | None = None, allow_file: bool = False, pack_budget: int = DEFAULT_BUDGET,
                   on_event=None) -> RunResult:
    path = result_path(results, arm, case.id, kind, rep)
    done = load_result(path)
    if done is not None and (done.status == "ok" or done.error == "out_of_window"):
        return done
    lock = Path(runs) / arm / case.id / (kind + (f"-r{rep}" if rep else "") + ".lock")
    _claim(lock)
    try:
        return await _run_claimed(arm, case, kind, path, savant=savant, snap=snap, results=results, runs=runs,
                                  cache=cache, rep=rep, allow_file=allow_file, pack_budget=pack_budget, on_event=on_event)
    finally:
        lock.unlink(missing_ok=True)


async def _run_claimed(arm: str, case: Case, kind: str, path: Path, *, savant, snap, results: Path, runs: Path,
                       cache: Path, rep: int | None, allow_file: bool, pack_budget: int, on_event) -> RunResult:
    sha = case.vulnerable_commit if kind == "vuln" else case.fixed_commit
    repo_dir = fetch_commit(case.repo, sha, Path(cache), allow_file=allow_file)
    pack = pack_repo(repo_dir, repo=case.repo, commit=sha, budget=pack_budget)
    if pack.over_budget:
        run = _out_of_window(arm, case, sha, pack)
        _write(path, case, kind, run)
        return run
    run_id = f"{case.id}-{kind}" + (f"-r{rep}" if rep else "")
    run_dir = Path(runs) / arm / case.id / (kind + (f"-r{rep}" if rep else ""))
    if arm == "full-fork":
        run = await audit(pack, savant=savant, snap=snap, run_dir=run_dir, run_id=run_id, arm=arm, on_event=on_event)
    elif arm == "full-single":
        run = await audit_single(pack, savant=savant, context="full", run_id=run_id, on_event=on_event)
    elif arm == "rag-single":
        run = await audit_single(pack, savant=savant, context="rag", run_id=run_id, on_event=on_event)
    elif arm in ("rag-fork", "tool-fork"):
        base = load_result(result_path(results, "full-fork", case.id, kind))
        if base is None or base.auth_model is None:
            raise RuntimeError(f"{arm} reuses full-fork's scout and inventory; run full-fork on {case.id}/{kind} first")
        run = await audit(pack, savant=savant, snap=snap, context="rag" if arm == "rag-fork" else "tool", reuse=base,
                          run_dir=run_dir, run_id=run_id, arm=arm, on_event=on_event)
    else:
        raise ValueError(f"unknown arm {arm}")
    _write(path, case, kind, run)
    return run
