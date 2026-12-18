"""Live-run worker: one audit at a time, progress over SSE, benchmark cases replayed from stored runs.

Visitor runs on arbitrary GitHub repositories are private: an unguessable id, never listed, never
replayed to anyone else, stored under private/ (deleted after 7 days by a bucket lifecycle rule).
"""

from __future__ import annotations

import asyncio
import json
import os
import time
import uuid
from collections import defaultdict
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Awaitable, Callable

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from unbarked.models import RunResult
from unbarked.source import parse_github_url

AuditFn = Callable[[str, str, Callable[[dict], None]], Awaitable[RunResult]]


class RunRequest(BaseModel):
    case_id: str | None = None
    github_url: str | None = None
    live: bool = False


@dataclass
class Job:
    run_id: str
    private: bool
    url: str | None = None
    sha: str | None = None
    status: str = "queued"
    events: list[dict] = field(default_factory=list)
    result: dict | None = None
    error: str | None = None
    changed: asyncio.Event = field(default_factory=asyncio.Event)

    def push(self, ev: dict) -> None:
        self.events.append(ev)
        self.changed.set()


def replay_events(run: RunResult) -> list[dict]:
    """Synthesize the event stream of a stored run, so the live view can play it back."""
    t = time.time()
    ev = [{"kind": "pack", "data": run.pack, "t": t}]
    if run.auth_model:
        ev.append({"kind": "scout", "data": {"principals": run.auth_model.principals, "roles": run.auth_model.roles,
                                             "guards": [g.name for g in run.auth_model.guards]}, "t": t})
    ev.append({"kind": "inventory", "data": {"routes": len(run.routes), "files": len({r.file for r in run.routes})}, "t": t})
    forks = [c for c in run.calls if c.label.startswith("fork-")]
    for i, c in enumerate(forks, 1):
        ev.append({"kind": "fork_done", "data": {"k": i, "n": len(forks), "ok": c.ok, "latency_s": c.latency_s,
                                                 "cached_tokens": c.cached_tokens, "input_tokens": c.input_tokens}, "t": t})
    ev.append({"kind": "refute", "data": {"ok": True, "refuted": sum(f.refuted for f in run.findings),
                                          "kept": sum(not f.refuted for f in run.findings)}, "t": t})
    for f in run.findings:
        if not f.refuted:
            ev.append({"kind": "finding", "data": {"id": f.id, "rank": f.rank, "title": f.title, "p_vuln": f.p_vuln,
                                                   "route_ids": f.route_ids}, "t": t})
    ev.append({"kind": "done", "data": {"status": run.status, "ledger": run.ledger.model_dump(), "cost_usd": run.cost_usd,
                                        "replay": True}, "t": t})
    return ev


def create_app(*, store, audit_fn: AuditFn, resolve: Callable[[str, str | None], str], case_ids: set[str],
               daily_cap: int = 20, per_ip_cap: int = 2, queue_cap: int = 5, origins: list[str] | None = None,
               case_commits: dict[str, tuple[str, str]] | None = None,
               repo_size_kb: Callable[[str], int | None] | None = None, max_repo_kb: int = 1_500_000) -> FastAPI:
    jobs: dict[str, Job] = {}
    queue: asyncio.Queue[Job] = asyncio.Queue()
    counts = {"day": time.strftime("%Y-%m-%d"), "total": 0, "ip": defaultdict(int), "reserved": 0}

    async def worker_loop() -> None:
        while True:
            job = await queue.get()
            job.status = "running"
            job.changed.set()
            try:
                run = await audit_fn(job.url, job.sha, job.push)
                job.result = run.model_dump()
                job.status = "done"
                store.write(f"private/{job.run_id}/run.json", run.model_dump_json())
            except Exception as e:  # surfaced to the visitor, never silently "clean"
                job.status, job.error = "error", f"{type(e).__name__}: {str(e)[:300]}"
                job.push({"kind": "error", "data": {"error": job.error}, "t": time.time()})
            job.changed.set()
            queue.task_done()

    @asynccontextmanager
    async def lifespan(_app):
        task = asyncio.create_task(worker_loop())
        yield
        task.cancel()

    app = FastAPI(title="Unbarked worker", lifespan=lifespan)
    app.add_middleware(CORSMiddleware, allow_origins=origins or ["*"], allow_methods=["GET", "POST"], allow_headers=["*"])

    def _bench_job(case_id: str) -> Job:
        rid = f"bench-{case_id}"
        if rid not in jobs:
            text = store.read(f"public/{case_id}/run.json")
            if text is None:
                raise HTTPException(404, "no stored run for this case yet")
            run = RunResult.model_validate_json(text)
            job = Job(run_id=rid, private=False, status="done", events=replay_events(run), result=run.model_dump())
            jobs[rid] = job
        return jobs[rid]

    @app.get("/health")
    def health() -> dict:
        return {"ok": True, "queued": queue.qsize()}

    @app.get("/cases")
    def cases() -> list[dict]:
        return [{"case_id": c, "run_id": f"bench-{c}"} for c in sorted(case_ids)]

    @app.post("/runs")
    async def create_run(req: RunRequest, request: Request) -> dict:
        live_case = None
        if req.case_id:
            if req.case_id not in case_ids:
                raise HTTPException(404, "unknown case")
            if not req.live:
                return {"run_id": _bench_job(req.case_id).run_id, "private": False}
            live_case = (case_commits or {}).get(req.case_id)
            if live_case is None:
                raise HTTPException(404, "no commit known for this case")
        elif not req.github_url:
            raise HTTPException(400, "case_id or github_url required")
        if live_case:
            url, ref = live_case
        else:
            try:
                url, ref = parse_github_url(req.github_url)
            except ValueError as e:
                raise HTTPException(400, str(e)) from e
        today = time.strftime("%Y-%m-%d")
        if counts["day"] != today:
            counts.update(day=today, total=0, ip=defaultdict(int), reserved=counts["reserved"])
        # Cloud Run's front end appends the real client address last; earlier entries are client-supplied.
        xff = request.headers.get("x-forwarded-for")
        ip = xff.split(",")[-1].strip() if xff else (request.client.host if request.client else "?")
        # Reserve the slot synchronously (no await between check and increment), roll back on failure.
        if counts["total"] >= daily_cap or counts["ip"][ip] >= per_ip_cap:
            raise HTTPException(429, "daily live-run limit reached; benchmark cases stay available")
        if queue.qsize() + counts["reserved"] >= queue_cap:
            raise HTTPException(503, "queue full, try again in a few minutes")
        counts["total"] += 1
        counts["ip"][ip] += 1
        counts["reserved"] += 1
        try:
            if not live_case and repo_size_kb is not None:
                size = await asyncio.to_thread(repo_size_kb, url)
                if size is None:  # fail closed: never fetch a repository of unknown size
                    raise HTTPException(503, "could not check the repository size right now; try again in a minute")
                if size > max_repo_kb:
                    raise HTTPException(413, f"repository too large to audit live ({size // 1024} MB); "
                                             "run the CLI on a sub-directory")
            sha = ref if live_case else await asyncio.to_thread(resolve, url, ref)
        except HTTPException:
            counts["total"] -= 1
            counts["ip"][ip] -= 1
            raise
        except (ValueError, RuntimeError) as e:
            counts["total"] -= 1
            counts["ip"][ip] -= 1
            raise HTTPException(400, f"cannot resolve that repository/ref: {e}") from e
        finally:
            counts["reserved"] -= 1
        job = Job(run_id=uuid.uuid4().hex, private=live_case is None, url=url, sha=sha)
        jobs[job.run_id] = job
        await queue.put(job)
        return {"run_id": job.run_id, "private": job.private, "position": queue.qsize()}

    def _get(run_id: str) -> Job:
        if run_id.startswith("bench-"):
            return _bench_job(run_id.removeprefix("bench-"))
        job = jobs.get(run_id)
        if job is None:
            text = store.read(f"private/{run_id}/run.json") if len(run_id) == 32 and run_id.isalnum() else None
            if text is None:
                raise HTTPException(404, "unknown run")
            run = RunResult.model_validate_json(text)
            job = Job(run_id=run_id, private=True, status="done", events=replay_events(run), result=run.model_dump())
            jobs[run_id] = job
        return job

    @app.get("/runs/{run_id}")
    def get_run(run_id: str) -> dict:
        job = _get(run_id)
        return {"run_id": job.run_id, "status": job.status, "private": job.private, "error": job.error,
                "events": len(job.events), "result": job.result}

    @app.get("/runs/{run_id}/events")
    async def events(run_id: str) -> StreamingResponse:
        job = _get(run_id)

        async def gen():
            i = 0
            while True:
                while i < len(job.events):
                    yield f"data: {json.dumps(job.events[i])}\n\n"
                    i += 1
                if job.status in ("done", "error"):
                    return
                job.changed.clear()
                try:
                    await asyncio.wait_for(job.changed.wait(), timeout=15)
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"

        return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})

    return app


def production_app() -> FastAPI:  # pragma: no cover - wired on Cloud Run
    from bench.cases import load_cases
    from unbarked.events import Event
    from unbarked.llm import Budget, Savant, Snap
    from unbarked.pack import pack_repo
    from unbarked.pipeline import audit
    from unbarked.secrets import load_key
    from unbarked.source import fetch_commit, resolve_ref

    from .store import GCSStore

    key = load_key()

    def github_size_kb(url: str) -> int | None:
        import httpx

        owner_repo = url.removeprefix("https://github.com/")
        try:
            headers = {"Accept": "application/vnd.github+json"}
            if os.environ.get("GITHUB_TOKEN"):
                headers["Authorization"] = f"Bearer {os.environ['GITHUB_TOKEN']}"
            r = httpx.get(f"https://api.github.com/repos/{owner_repo}", timeout=15, headers=headers, follow_redirects=True)
            data = r.json() if r.status_code == 200 else {}
            if data.get("private") or data.get("visibility", "public") != "public":
                return None  # same answer as "not found": public repositories only
            return int(data.get("size")) if data else None
        except (httpx.HTTPError, ValueError, TypeError):
            return None

    async def run_audit(url: str, sha: str, on_event) -> RunResult:
        import shutil

        repo_dir = await asyncio.to_thread(fetch_commit, url, sha, "/tmp/repos")
        try:
            pack = await asyncio.to_thread(pack_repo, repo_dir, repo=url, commit=sha)
        finally:
            await asyncio.to_thread(shutil.rmtree, repo_dir, True)  # /tmp is RAM on Cloud Run
        if pack.over_budget:
            raise ValueError(f"{pack.total_tokens:,} tokens: larger than the 3.3M-token window")
        budget = Budget(float(os.environ.get("RUN_BUDGET_USD", "2")))
        return await audit(pack, savant=Savant(key, budget), snap=Snap(key, budget),
                           on_event=lambda e: on_event(e.to_dict() if isinstance(e, Event) else e))

    return create_app(store=GCSStore(os.environ.get("RUNS_BUCKET", "unbarked-runs")), audit_fn=run_audit,
                      resolve=resolve_ref, case_ids={c.id for c in load_cases()},
                      case_commits={c.id: (c.repo, c.vulnerable_commit) for c in load_cases()},
                      repo_size_kb=github_size_kb,
                      origins=os.environ.get("WEB_ORIGINS", "*").split(","))
