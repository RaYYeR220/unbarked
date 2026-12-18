import json

import httpx
import pytest
import respx

from unbarked.llm import Budget, BudgetExceeded, CallFailed, Savant, Snap, call_cost

BASE = "https://api.subq.ai/v1"


def sse(events: list[tuple[str, dict]]) -> bytes:
    out = ": keepalive\n\n"
    for name, data in events:
        out += f"event: {name}\ndata: {json.dumps(data)}\n\n"
    return out.encode()


def completed(text: str, rid: str = "resp_1", inp=1000, cached=0, out=50, reasoning=20) -> bytes:
    resp = {
        "id": rid, "status": "completed",
        "output": [
            {"type": "reasoning", "id": "rs_1", "summary": [], "encrypted_content": "x"},
            {"type": "message", "id": "msg_1", "content": [{"type": "output_text", "text": text}]},
        ],
        "usage": {"input_tokens": inp, "input_tokens_details": {"cached_tokens": cached},
                  "output_tokens": out, "output_tokens_details": {"reasoning_tokens": reasoning}},
    }
    return sse([("response.created", {"type": "response.created", "response": {"id": rid}}),
                ("response.completed", {"type": "response.completed", "response": resp})])


def ok_stream(content: bytes) -> httpx.Response:
    return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=content)


async def no_sleep(_s):
    no_sleep.calls.append(_s)


no_sleep.calls = []


def savant(cap=10.0):
    s = Savant("k", Budget(cap))
    s._sleep = no_sleep
    no_sleep.calls = []
    return s


def test_cost_math():
    assert call_cost("subq-savant-1.4", input_tokens=1_000_000, cached_tokens=900_000, output_tokens=10_000) == pytest.approx(0.024)
    assert call_cost("subq-snap-1.3", input_tokens=1_000_000, cached_tokens=0, output_tokens=0) == pytest.approx(0.04)


def test_budget_raises_when_crossing_cap():
    b = Budget(1.0)
    b.add(0.6)
    with pytest.raises(BudgetExceeded):
        b.add(0.5)


@respx.mock
async def test_respond_parses_text_usage_and_schema_body():
    route = respx.post(f"{BASE}/responses").mock(return_value=ok_stream(completed('{"a": 1}', inp=1_000_000, cached=900_000, out=10_000)))
    s = savant()
    r = await s.respond("hi", label="scout", schema={"type": "object"}, schema_name="auth", cache_key="run1",
                        previous_response_id="resp_0")
    body = json.loads(route.calls[0].request.content)
    assert body["text"]["format"] == {"type": "json_schema", "name": "auth", "schema": {"type": "object"}, "strict": True}
    assert body["previous_response_id"] == "resp_0" and body["prompt_cache_key"] == "run1" and body["stream"] is True
    assert body["max_output_tokens"] >= 32_000
    assert r.parsed == {"a": 1} and r.response_id == "resp_1"
    assert (r.log.cached_tokens, r.log.reasoning_tokens) == (900_000, 20)
    assert r.log.cost_usd == pytest.approx(0.024)
    assert s.budget.spent == pytest.approx(0.024)


@respx.mock
async def test_429_then_success_sleeps_once():
    respx.post(f"{BASE}/responses").mock(side_effect=[httpx.Response(429, json={"error": {"message": "tpm"}}), ok_stream(completed("ok"))])
    r = await savant().respond("hi", label="x")
    assert r.text == "ok" and no_sleep.calls == [20]


@respx.mock
async def test_two_timeouts_raise_call_failed():
    respx.post(f"{BASE}/responses").mock(side_effect=[httpx.ReadTimeout("t"), httpx.ReadTimeout("t")])
    s = savant()
    with pytest.raises(CallFailed):
        await s.respond("hi", label="x")
    assert len(s.calls) == 1 and s.calls[0].ok is False


@respx.mock
async def test_stream_without_terminal_event_is_an_error():
    truncated = sse([("response.created", {"type": "response.created", "response": {"id": "r"}})])
    respx.post(f"{BASE}/responses").mock(side_effect=[ok_stream(truncated), ok_stream(truncated)])
    with pytest.raises(CallFailed):
        await savant().respond("hi", label="x")


@respx.mock
async def test_failed_event_is_an_error():
    bad = sse([("response.failed", {"type": "response.failed", "response": {"id": "r", "error": {"code": "x", "message": "boom"}}})])
    respx.post(f"{BASE}/responses").mock(side_effect=[ok_stream(bad), ok_stream(bad)])
    with pytest.raises(CallFailed, match="boom"):
        await savant().respond("hi", label="x")


@respx.mock
async def test_budget_checked_before_call():
    route = respx.post(f"{BASE}/responses").mock(return_value=ok_stream(completed("ok")))
    s = savant(cap=0.0)
    with pytest.raises(BudgetExceeded):
        await s.respond("hi", label="x")
    assert route.call_count == 0


@respx.mock
async def test_snap_body_and_answers():
    route = respx.post(f"{BASE}/systemone").mock(return_value=httpx.Response(200, json={
        "model": "subq-snap-1.3", "answers": {"q": {"type": "noul", "noul": 0.8}}, "usage": {"input_tokens": 500, "output_tokens": 0}}))
    snap = Snap("k", Budget(1.0))
    ans = await snap.decide("state text", {"q": {"type": "noul", "instructions": "?", "criteria": {"true": "a", "false": "b"}}})
    body = json.loads(route.calls[0].request.content)
    assert body["model"] == "subq-snap-1.3" and body["state"] == "state text" and "q" in body["questions"]
    assert ans == {"q": {"type": "noul", "noul": 0.8}}
    assert snap.calls[0].cost_usd == pytest.approx(500 * 0.04 / 1e6)


@respx.mock
async def test_tools_and_tool_choice_passed_through():
    route = respx.post(f"{BASE}/responses").mock(return_value=ok_stream(completed("")))
    tools = [{"type": "function", "name": "grep", "parameters": {"type": "object"}}]
    r = await savant().respond([{"role": "user", "content": "x"}], label="t", tools=tools,
                               tool_choice={"type": "function", "name": "grep"})
    body = json.loads(route.calls[0].request.content)
    assert body["tools"] == tools and body["tool_choice"] == {"type": "function", "name": "grep"}
    assert r.raw["output"][1]["type"] == "message"


async def test_token_rate_limiter_waits_for_window():
    from unbarked.llm import TokenRateLimiter

    now = [0.0]
    slept = []

    async def fake_sleep(s):
        slept.append(s)
        now[0] += s

    lim = TokenRateLimiter(tpm=1000, clock=lambda: now[0], sleep=fake_sleep)
    await lim.acquire(600)
    await lim.acquire(300)
    assert slept == []
    await lim.acquire(500)  # 900 + 500 > 1000 -> wait until the first entry leaves the 60 s window
    assert slept and now[0] >= 60
    await lim.acquire(5000)  # larger than the whole budget: allowed alone once the window is empty
    assert now[0] >= 120


@respx.mock
async def test_overall_timeout_is_retried_then_fails_cleanly():
    import asyncio as aio

    respx.post(f"{BASE}/responses").mock(side_effect=[aio.TimeoutError(), aio.TimeoutError()])
    s = savant()
    with pytest.raises(CallFailed):
        await s.respond("hi", label="x")
    assert len(s.calls) == 1 and s.calls[0].ok is False
