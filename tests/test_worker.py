import json
import time

import pytest
from fastapi.testclient import TestClient

from tests.test_models import sample_run
from worker.app import create_app
from worker.store import LocalStore


def fake_audit_factory(calls):
    async def fake_audit(url, sha, on_event):
        calls.append((url, sha))
        on_event({"kind": "pack", "data": {"total_tokens": 10}, "t": time.time()})
        on_event({"kind": "done", "data": {"status": "ok"}, "t": time.time()})
        return sample_run()
    return fake_audit


@pytest.fixture
def client(tmp_path):
    calls = []
    store = LocalStore(tmp_path)
    bench = tmp_path / "public" / "case-1"
    bench.mkdir(parents=True)
    (bench / "run.json").write_text(sample_run().model_dump_json())
    app = create_app(store=store, audit_fn=fake_audit_factory(calls), resolve=lambda url, ref: "a" * 40,
                     case_ids={"case-1"}, daily_cap=3, per_ip_cap=2, queue_cap=5)
    with TestClient(app) as c:
        c.calls = calls
        yield c


@pytest.mark.parametrize("url", ["http://github.com/a/b", "file:///etc/passwd", "https://github.com/a/b/../c",
                                 "git@github.com:a/b.git", "https://github.com/a;x/b", "https://evil.com/a/b"])
def test_rejects_bad_urls(client, url):
    r = client.post("/runs", json={"github_url": url})
    assert r.status_code == 400


def test_bench_case_replays_stored_run_without_calls(client):
    r = client.post("/runs", json={"case_id": "case-1"})
    assert r.status_code == 200 and r.json()["run_id"] == "bench-case-1" and r.json()["private"] is False
    run = client.get("/runs/bench-case-1").json()
    assert run["status"] == "done" and run["result"]["run_id"] == "r1"
    assert client.calls == []


def test_unknown_case_404(client):
    assert client.post("/runs", json={"case_id": "nope"}).status_code == 404


def test_private_run_executes_and_streams_events(client):
    r = client.post("/runs", json={"github_url": "https://github.com/o/r"}, headers={"x-forwarded-for": "1.2.3.4"})
    assert r.status_code == 200 and r.json()["private"] is True
    rid = r.json()["run_id"]
    assert len(rid) == 32
    for _ in range(50):
        st = client.get(f"/runs/{rid}").json()
        if st["status"] == "done":
            break
        time.sleep(0.05)
    assert st["status"] == "done" and client.calls == [("https://github.com/o/r", "a" * 40)]
    body = client.get(f"/runs/{rid}/events").text
    kinds = [json.loads(l[5:])["kind"] for l in body.splitlines() if l.startswith("data:")]
    assert kinds[0] == "pack" and kinds[-1] == "done"


def test_per_ip_cap(client):
    h = {"x-forwarded-for": "9.9.9.9"}
    assert client.post("/runs", json={"github_url": "https://github.com/o/a"}, headers=h).status_code == 200
    assert client.post("/runs", json={"github_url": "https://github.com/o/b"}, headers=h).status_code == 200
    assert client.post("/runs", json={"github_url": "https://github.com/o/c"}, headers=h).status_code == 429


def test_private_runs_not_listed(client):
    client.post("/runs", json={"github_url": "https://github.com/o/r"})
    listed = client.get("/cases").json()
    assert listed == [{"case_id": "case-1", "run_id": "bench-case-1"}]


async def test_concurrent_requests_cannot_exceed_per_ip_cap(tmp_path):
    import asyncio

    import httpx

    def slow_resolve(url, ref):
        time.sleep(0.2)
        return "a" * 40

    app = create_app(store=LocalStore(tmp_path), audit_fn=fake_audit_factory([]), resolve=slow_resolve,
                     case_ids=set(), daily_cap=100, per_ip_cap=2, queue_cap=50)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
            rs = await asyncio.gather(*(c.post("/runs", json={"github_url": f"https://github.com/o/r{i}"},
                                              headers={"x-forwarded-for": "5.5.5.5"}) for i in range(5)))
    assert sorted(r.status_code for r in rs) == [200, 200, 429, 429, 429]


def test_spoofed_leftmost_forwarded_for_does_not_reset_cap(client):
    ok = [client.post("/runs", json={"github_url": f"https://github.com/o/s{i}"},
                      headers={"x-forwarded-for": f"10.0.0.{i}, 7.7.7.7"}).status_code for i in range(3)]
    assert ok == [200, 200, 429]


def test_live_rerun_of_a_bench_case_audits_its_vulnerable_commit(tmp_path):
    calls = []
    app = create_app(store=LocalStore(tmp_path), audit_fn=fake_audit_factory(calls), resolve=lambda u, r: "x" * 40,
                     case_ids={"case-1"}, case_commits={"case-1": ("https://github.com/o/r", "b" * 40)},
                     daily_cap=5, per_ip_cap=5, queue_cap=5)
    with TestClient(app) as c:
        r = c.post("/runs", json={"case_id": "case-1", "live": True})
        assert r.status_code == 200 and r.json()["private"] is False and len(r.json()["run_id"]) == 32
        for _ in range(50):
            if c.get(f"/runs/{r.json()['run_id']}").json()["status"] == "done":
                break
            time.sleep(0.05)
    assert calls == [("https://github.com/o/r", "b" * 40)]


def test_oversized_repository_is_rejected_before_fetch(tmp_path):
    calls = []
    app = create_app(store=LocalStore(tmp_path), audit_fn=fake_audit_factory(calls), resolve=lambda u, r: "a" * 40,
                     case_ids=set(), repo_size_kb=lambda url: 3_000_000, max_repo_kb=1_500_000)
    with TestClient(app) as c:
        r = c.post("/runs", json={"github_url": "https://github.com/big/monorepo"})
    assert r.status_code == 413 and "too large" in r.json()["detail"] and calls == []


def test_unknown_repository_size_fails_closed_and_releases_the_slot(tmp_path):
    calls = []
    app = create_app(store=LocalStore(tmp_path), audit_fn=fake_audit_factory(calls), resolve=lambda u, r: "a" * 40,
                     case_ids=set(), repo_size_kb=lambda url: None, per_ip_cap=1)
    with TestClient(app) as c:
        h = {"x-forwarded-for": "8.8.8.8"}
        assert c.post("/runs", json={"github_url": "https://github.com/o/r"}, headers=h).status_code == 503
        assert c.post("/runs", json={"github_url": "https://github.com/o/r"}, headers=h).status_code == 503  # not 429
    assert calls == []
