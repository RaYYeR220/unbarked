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
