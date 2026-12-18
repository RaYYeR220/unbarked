"""The fork harness.

scout (one read of the whole repo) -> deterministic inventory -> forks that inherit the scout's
entire context via previous_response_id -> citation check -> refute fork -> Snap ranking.
"""

from __future__ import annotations

import asyncio
import json
import re
import time
import uuid
from pathlib import Path
from typing import Callable, Literal

from . import prompts
from .citations import verify_all
from .events import Event
from .inventory import batch_routes, build_inventory
from .llm import BudgetExceeded, CallFailed
from .models import (AuthModel, CallLog, Evidence, Finding, ForkOut, Ledger, RefuteOut, Route, RunResult, SingleOut,
                     Verdict, json_schema, lenient)
from .pack import Pack

MISSING = "verdict not returned"
Context = Literal["full", "rag", "tool"]


class _Run:
    """Mutable state of one audit, persisted to run.json after every model call."""

    def __init__(self, pack: Pack, arm: str, run_id: str, run_dir: Path | None, on_event):
        self.pack, self.arm, self.run_id, self.run_dir, self.on_event = pack, arm, run_id, run_dir, on_event
        self.t0 = time.monotonic()
        self.calls: list[CallLog] = []
        self.auth_model: AuthModel | None = None
        self.scout_rid: str | None = None
        self.routes: list[Route] = []
        self.unmatched: list[str] = []
        self.unmatched_done = False
        self.verdicts: dict[str, Verdict] = {}
        self.findings: list[Finding] = []
        self.failed = False
        self.error: str | None = None
        self.lock = asyncio.Lock()
        if run_dir and (run_dir / "run.json").exists():
            prev = RunResult.model_validate_json((run_dir / "run.json").read_text(encoding="utf-8"))
            if (prev.repo, prev.commit, prev.arm) == (pack.repo, pack.commit, arm):  # never resume another target
                self._load(prev)

    def _load(self, prev: RunResult) -> None:
        self.calls = list(prev.calls)
        self.auth_model = prev.auth_model
        self.scout_rid = next((c.response_id for c in reversed(prev.calls) if c.label in ("scout", "scout-retry") and c.ok), None)
        self.routes = list(prev.routes)
        self.unmatched = list(prev.pack.get("unmatched_files", []))
        self.unmatched_done = bool(prev.pack.get("unmatched_done", False))
        self.verdicts = {v.route_id: v for v in prev.verdicts}

    def emit(self, kind: str, **data) -> None:
        if self.on_event:
            self.on_event(Event(kind, data))

    def result(self, status: str | None = None) -> RunResult:
        vs = [self.verdicts[r.id] for r in self.routes if r.id in self.verdicts]
        ledger = Ledger(total=len(self.routes), cleared=sum(v.status == "cleared" for v in vs),
                        flagged=sum(v.status == "flagged" for v in vs), unsure=sum(v.status == "unsure" for v in vs),
                        missing=sum(v.invariant == MISSING for v in vs))
        if status is None:
            status = "partial" if (self.failed or len(vs) < len(self.routes) or self.error) else "ok"
        pack = {**self.pack.stats(), "unmatched_files": self.unmatched, "unmatched_done": self.unmatched_done}
        return RunResult(run_id=self.run_id, arm=self.arm, repo=self.pack.repo, commit=self.pack.commit, pack=pack,
                         auth_model=self.auth_model, routes=self.routes, verdicts=vs, findings=self.findings,
                         ledger=ledger, calls=self.calls, cost_usd=round(sum(c.cost_usd for c in self.calls), 6),
                         wall_s=round(time.monotonic() - self.t0, 2), status=status, error=self.error)

    def save(self) -> None:
        if self.run_dir:
            self.run_dir.mkdir(parents=True, exist_ok=True)
            tmp = self.run_dir / "run.json.tmp"
            tmp.write_text(self.result().model_dump_json(indent=1), encoding="utf-8")
            tmp.replace(self.run_dir / "run.json")


def _route_label(r: Route | None, rid: str) -> str:
    if r is None:
        return rid
    return " ".join(x for x in (r.method, r.path) if x) or f"{r.file}:{r.line}"


def _first_sentence(text: str, n: int = 90) -> str:
    s = re.split(r"(?<=[.!?])\s", (text or "").strip(), maxsplit=1)[0]
    return s if len(s) <= n else s[: n - 1] + "…"


def _snippets(f: Finding, pack: Pack, max_lines: int = 60) -> list[tuple[str, str]]:
    texts = {x.path: x.text.split("\n") for x in pack.files}
    out = []
    for e in f.evidence:
        if not e.verified or e.file not in texts or e.line_start is None:
            continue
        lines = texts[e.file]
        a = max(1, e.line_start - 3)
        b = min(len(lines), (e.line_end or e.line_start) + 3, a + max_lines)
        out.append((f"{e.file}:{a}-{b}", "\n".join(lines[a - 1:b])))
    return out


async def _fork_full(run: _Run, savant, batch: list[Route], unmatched: list[str], k: int, n: int) -> ForkOut:
    r = await savant.respond([{"role": "user", "content": prompts.fork_prompt(batch, unmatched, k, n)}],
                             label=f"fork-{k}", previous_response_id=run.scout_rid, schema=json_schema(ForkOut),
                             schema_name="fork_verdicts", cache_key=run.run_id, est_input_tokens=run.pack.total_tokens)
    run.calls.append(r.log)
    return lenient(ForkOut, r.parsed)


async def _fork_short(run: _Run, savant, context: Context, batch: list[Route], unmatched: list[str], k: int, n: int) -> ForkOut:
    if context == "rag":
        from .retrieve import rag_fork_input

        text = rag_fork_input(run.pack, run.auth_model, batch, unmatched, k, n)
        r = await savant.respond([{"role": "user", "content": text}], label=f"fork-{k}", schema=json_schema(ForkOut),
                                 schema_name="fork_verdicts", cache_key=f"{run.run_id}-{k}", est_input_tokens=125_000)
        run.calls.append(r.log)
        return lenient(ForkOut, r.parsed)
    from .tools_agent import run_fork

    out, logs = await run_fork(batch, run.auth_model, run.pack, savant=savant, unmatched=unmatched, k=k, n=n)
    run.calls.extend(logs)
    return out


async def _run_batch(run: _Run, savant, context: Context, batch: list[Route], unmatched: list[str], k: int, n: int,
                     sem: asyncio.Semaphore) -> set[str]:
    """Run one fork. Returns the ids it was asked about but did not answer."""
    asked = {r.id for r in batch}
    async with sem:
        run.emit("fork_start", k=k, n=n, route_ids=sorted(asked), unmatched_files=unmatched)
        try:
            out = await (_fork_full(run, savant, batch, unmatched, k, n) if context == "full"
                         else _fork_short(run, savant, context, batch, unmatched, k, n))
        except BudgetExceeded:
            raise
        except Exception as e:  # noqa: BLE001 - a failed fork leaves its routes for a resume, never "cleared"
            async with run.lock:
                run.failed = True
                run.error = run.error or f"fork {k}: {type(e).__name__}: {str(e)[:280]}"
                run.save()
            run.emit("fork_done", k=k, ok=False, error=f"{type(e).__name__}: {str(e)[:280]}")
            return set()
    async with run.lock:
        xmap: dict[str, str] = {}
        for er in out.extra_routes:
            new_id = f"R{len(run.routes) + 1:04d}"
            xmap[er.id] = new_id
            run.routes.append(er.model_copy(update={"id": new_id}))
            asked.add(new_id)
        got = 0
        for v in out.verdicts:
            rid = xmap.get(v.route_id, v.route_id)
            if rid in asked and rid not in run.verdicts:
                run.verdicts[rid] = v.model_copy(update={"route_id": rid})
                got += 1
        if unmatched:
            run.unmatched_done = True
        run.save()
    run.emit("fork_done", k=k, ok=True, verdicts=got,
             flagged=sum(1 for v in out.verdicts if v.status == "flagged"))
    return {rid for rid in asked if rid not in run.verdicts}


async def _forks(run: _Run, savant, context: Context, max_parallel: int, batch_size: int) -> None:
    sem = asyncio.Semaphore(max_parallel)
    todo = [r for r in run.routes if r.id not in run.verdicts]
    batches = batch_routes(todo, batch_size)
    jobs: list[tuple[list[Route], list[str]]] = [(b, []) for b in batches]
    if run.unmatched and not run.unmatched_done:
        jobs.append(([], run.unmatched))
    n = len(jobs)
    results = await asyncio.gather(*(_run_batch(run, savant, context, b, u, k, n, sem)
                                     for k, (b, u) in enumerate(jobs, 1)))
    missing = sorted(set().union(*results)) if results else []
    if missing:
        by_id = {r.id: r for r in run.routes}
        again = batch_routes([by_id[i] for i in missing], batch_size)
        retry = await asyncio.gather(*(_run_batch(run, savant, context, b, [], n + k, n + len(again), sem)
                                       for k, b in enumerate(again, 1)))
        for rid in sorted(set().union(*retry)) if retry else []:
            run.verdicts[rid] = Verdict(route_id=rid, status="unsure", invariant=MISSING, enforcement=[],
                                        violation=None, request_shape=None, evidence=[], siblings=[])
        run.save()


def _build_findings(run: _Run) -> list[Finding]:
    by_id = {r.id: r for r in run.routes}
    groups: dict[tuple, Finding] = {}
    for r in run.routes:
        v = run.verdicts.get(r.id)
        if not v or v.status != "flagged":
            continue
        ev = verify_all(v.evidence, run.pack)
        first = next((e for e in ev if e.verified), None)
        key = (first.file, first.line_start) if first else ("route", r.id)
        if key in groups:
            f = groups[key]
            groups[key] = f.model_copy(update={"route_ids": f.route_ids + [r.id]})
            continue
        groups[key] = Finding(id="", route_ids=[r.id], title=f"{_route_label(by_id.get(r.id), r.id)}: {_first_sentence(v.violation or '')}",
                              cwe="", claim=v.violation or "", request_shape=v.request_shape or "", evidence=ev,
                              refuted=False, refute_note="", p_vuln=None, severity=None, rank=None)
    return [f.model_copy(update={"id": f"F{i:03d}"}) for i, f in enumerate(groups.values(), 1)]


async def _refute(run: _Run, savant, context: Context) -> None:
    live = [f for f in run.findings if not f.refuted]
    if not live:
        return
    by_id = {r.id: r for r in run.routes}
    text = prompts.refute_prompt(live, by_id)
    try:
        if context == "full":
            r = await savant.respond([{"role": "user", "content": text}], label="refute", previous_response_id=run.scout_rid,
                                     schema=json_schema(RefuteOut), schema_name="refutations", cache_key=run.run_id,
                                     est_input_tokens=run.pack.total_tokens)
        else:
            from .retrieve import rag_refute_input

            r = await savant.respond([{"role": "user", "content": rag_refute_input(run.pack, run.auth_model, live, by_id)}],
                                     label="refute", schema=json_schema(RefuteOut), schema_name="refutations",
                                     cache_key=f"{run.run_id}-refute", est_input_tokens=125_000)
    except CallFailed as e:
        run.failed = True
        run.emit("refute", ok=False, error=str(e)[:300])
        return
    run.calls.append(r.log)
    items = {i.finding_id: i for i in lenient(RefuteOut, r.parsed).items}
    out = []
    for f in run.findings:
        it = items.get(f.id)
        if it and not it.keep:
            blockers = verify_all(it.evidence, run.pack)
            if any(e.verified for e in blockers):  # a refutation counts only with a real quote
                f = f.model_copy(update={"refuted": True, "refute_note": it.note, "evidence": f.evidence + blockers})
            else:
                f = f.model_copy(update={"refute_note": f"refutation without verifiable code ignored: {it.note}"})
        elif it:
            f = f.model_copy(update={"refute_note": it.note})
        out.append(f)
    run.findings = out
    run.emit("refute", ok=True, refuted=sum(f.refuted for f in out), kept=sum(not f.refuted for f in out))


async def _snap(run: _Run, snap, max_parallel: int = 16) -> None:
    if snap is None:
        return
    by_id = {r.id: r for r in run.routes}
    sem = asyncio.Semaphore(max_parallel)
    questions = prompts.snap_questions()

    async def one(f: Finding) -> Finding:
        if f.refuted:
            return f
        async with sem:
            try:
                ans = await snap.decide(prompts.snap_state(f, by_id, _snippets(f, run.pack), run.pack.nonce or 'code'), questions, label=f"snap-{f.id}")
            except CallFailed:
                return f
        p = float(ans.get("vuln", {}).get("noul", 0.0))
        sev = ans.get("severity", {}).get("score")
        cwe = ans.get("cwe", {}).get("choice") or f.cwe
        run.emit("snap", finding=f.id, p_vuln=p)
        return f.model_copy(update={"p_vuln": p, "severity": None if sev is None else float(sev) / 2.0, "cwe": cwe})

    before = len(getattr(snap, "calls", []))
    run.findings = list(await asyncio.gather(*(one(f) for f in run.findings)))
    run.calls.extend(getattr(snap, "calls", [])[before:])


def _rank(findings: list[Finding]) -> list[Finding]:
    live = [f for f in findings if not f.refuted]
    if any(f.p_vuln is not None for f in live):
        live.sort(key=lambda f: -(f.p_vuln if f.p_vuln is not None else -1))
    ranked = [f.model_copy(update={"rank": i}) for i, f in enumerate(live, 1)]
    return ranked + [f.model_copy(update={"rank": None}) for f in findings if f.refuted]


async def audit(pack: Pack, *, savant, snap=None, context: Context = "full", reuse: RunResult | None = None,
                on_event: Callable[[Event], None] | None = None, max_parallel: int = 8, batch_size: int = 30,
                run_dir: Path | None = None, run_id: str | None = None, arm: str | None = None) -> RunResult:
    run = _Run(pack, arm or f"{context}-fork", run_id or uuid.uuid4().hex[:12], Path(run_dir) if run_dir else None, on_event)
    run.emit("pack", **pack.stats())
    try:
        if context == "full":
            if run.auth_model is None or run.scout_rid is None:
                r = await savant.respond(prompts.scout_prompt(pack.text, pack.nonce), label="scout",
                                         schema=json_schema(AuthModel), schema_name="auth_model", cache_key=run.run_id,
                                         max_output_tokens=120_000, est_input_tokens=pack.total_tokens)
                run.calls.append(r.log)
                run.auth_model, run.scout_rid = lenient(AuthModel, r.parsed), r.response_id
                if not run.auth_model.route_patterns and not run.auth_model.route_files:
                    # An all-reasoning, near-empty answer happens occasionally; one fresh attempt.
                    r = await savant.respond(prompts.scout_prompt(pack.text, pack.nonce), label="scout-retry",
                                             schema=json_schema(AuthModel), schema_name="auth_model",
                                             cache_key=run.run_id, max_output_tokens=120_000,
                                             est_input_tokens=pack.total_tokens)
                    run.calls.append(r.log)
                    run.auth_model, run.scout_rid = lenient(AuthModel, r.parsed), r.response_id
                run.save()
        else:
            if reuse is None or reuse.auth_model is None:
                raise ValueError("short-context arms reuse the full run's scout and inventory")
            run.auth_model = reuse.auth_model
        am = run.auth_model
        run.emit("scout", principals=am.principals, roles=am.roles, guards=[g.name for g in am.guards],
                 patterns=len(am.route_patterns), route_files=len(am.route_files))
        if not run.routes:
            if reuse is not None:
                run.routes = [r for r in reuse.routes if not r.id.startswith("X")]
                run.unmatched = list(reuse.pack.get("unmatched_files", []))
            else:
                run.routes, run.unmatched = build_inventory(pack, am.route_patterns, am.route_files)
        run.emit("inventory", routes=len(run.routes), files=len({r.file for r in run.routes}), unmatched=len(run.unmatched))
        if not run.routes and not run.unmatched:
            run.error = "no_routes_found"
            res = run.result(status="partial")
            run.save()
            run.emit("done", status=res.status, error=res.error)
            return res
        await _forks(run, savant, context, max_parallel, batch_size)
        run.findings = _build_findings(run)
        run.emit("verify", findings=len(run.findings),
                 verified=sum(any(e.verified for e in f.evidence) for f in run.findings))
        await _refute(run, savant, context)
        await _snap(run, snap)
        run.findings = _rank(run.findings)
        for f in run.findings:
            if not f.refuted:
                run.emit("finding", id=f.id, rank=f.rank, title=f.title, p_vuln=f.p_vuln, route_ids=f.route_ids)
    except BudgetExceeded as e:
        run.failed, run.error = True, f"BudgetExceeded: {e}"
        run.save()
        raise
    except Exception as e:  # noqa: BLE001 - record and persist whatever finished
        run.failed, run.error = True, f"{type(e).__name__}: {str(e)[:480]}"
    res = run.result()
    run.save()
    run.emit("done", status=res.status, error=res.error, ledger=res.ledger.model_dump(), cost_usd=res.cost_usd)
    return res


async def audit_single(pack: Pack, *, savant, context: Literal["full", "rag"] = "full",
                       on_event: Callable[[Event], None] | None = None, run_id: str | None = None) -> RunResult:
    run = _Run(pack, f"{context}-single", run_id or uuid.uuid4().hex[:12], None, on_event)
    run.emit("pack", **pack.stats())
    if context == "full":
        msgs = prompts.single_prompt(pack.text, pack.nonce)
    else:
        from .retrieve import rag_single_input

        msgs = [{"role": "user", "content": rag_single_input(pack)}]
    try:
        r = await savant.respond(msgs, label="single", schema=json_schema(SingleOut), schema_name="findings",
                                 cache_key=run.run_id, max_output_tokens=120_000,
                                 est_input_tokens=pack.total_tokens if context == "full" else 125_000)
        run.calls.append(r.log)
        out = lenient(SingleOut, r.parsed)
        run.findings = [Finding(id=f"F{i:03d}", route_ids=[sf.route] if sf.route else [],
                                title=sf.title or f"{sf.route}: {_first_sentence(sf.claim)}", cwe=sf.cwe, claim=sf.claim,
                                request_shape=sf.request_shape,
                                evidence=verify_all(sf.evidence or [Evidence(file=sf.file, quote="")], pack),
                                refuted=False, refute_note="", p_vuln=None, severity=None, rank=i)
                        for i, sf in enumerate(out.findings, 1)]
    except CallFailed as e:
        run.failed, run.error = True, str(e)[:500]
    res = run.result()
    run.emit("done", status=res.status, error=res.error)
    return res


def load_run(path: Path) -> RunResult:
    return RunResult.model_validate(json.loads(Path(path).read_text(encoding="utf-8")))
