"""SubQ clients: Savant over the Responses API (streamed SSE) and Snap over the Decisions API.

Every call is logged with tokens, latency and list-price cost, and charged to a Budget
that refuses new calls once the cap is reached.
"""

from __future__ import annotations

import asyncio
import json
import time
from dataclasses import dataclass, field
from typing import Literal

import httpx

from .models import CallLog

BASE_URL = "https://api.subq.ai/v1"
PRICES = {  # USD per 1M tokens: (input, cached input, output)
    "subq-savant-1.4": (0.10, 0.01, 0.50),
    "subq-snap-1.3": (0.04, 0.04, 0.0),
}
RATE_LIMIT_SLEEPS = (20, 40, 60)


class BudgetExceeded(RuntimeError):
    pass


class CallFailed(RuntimeError):
    pass


def call_cost(model: str, *, input_tokens: int, cached_tokens: int, output_tokens: int) -> float:
    pin, pcached, pout = PRICES.get(model, PRICES["subq-savant-1.4"])
    return ((input_tokens - cached_tokens) * pin + cached_tokens * pcached + output_tokens * pout) / 1e6


class TokenRateLimiter:
    """Client-side input-tokens-per-minute limiter (the API returns no Retry-After headers)."""

    def __init__(self, tpm: int, clock=time.monotonic, sleep=asyncio.sleep, window_s: float = 60.0):
        self.tpm, self.clock, self.sleep, self.window_s = tpm, clock, sleep, window_s
        self.entries: list[tuple[float, int]] = []

    def _used(self) -> int:
        cutoff = self.clock() - self.window_s
        self.entries = [(t, n) for t, n in self.entries if t > cutoff]
        return sum(n for _, n in self.entries)

    async def acquire(self, tokens: int) -> None:
        while True:
            used = self._used()
            if used + tokens <= self.tpm or (not self.entries):
                self.entries.append((self.clock(), tokens))
                return
            oldest = self.entries[0][0]
            await self.sleep(max(0.5, oldest + self.window_s - self.clock() + 0.1))


class Budget:
    def __init__(self, cap_usd: float):
        self.cap_usd = cap_usd
        self.spent = 0.0

    def check(self) -> None:
        if self.spent >= self.cap_usd:
            raise BudgetExceeded(f"budget ${self.cap_usd:.2f} reached (spent ${self.spent:.4f})")

    def add(self, cost: float) -> None:
        self.spent += cost
        if self.spent > self.cap_usd:
            raise BudgetExceeded(f"budget ${self.cap_usd:.2f} exceeded (spent ${self.spent:.4f})")


@dataclass
class LLMResult:
    response_id: str
    text: str
    parsed: dict | None
    log: CallLog
    raw: dict = field(default_factory=dict)


class _Transient(Exception):
    pass


class _RateLimited(Exception):
    pass


def _final_text(resp: dict) -> str:
    msgs = [o for o in resp.get("output", []) if o.get("type") == "message"]
    if not msgs:
        return ""
    return "".join(p.get("text", "") for p in msgs[-1].get("content", []) if p.get("type") == "output_text")


class _Client:
    model: str

    def __init__(self, api_key: str, budget: Budget, base_url: str, timeout_s: float):
        self.api_key = api_key
        self.budget = budget
        self.base_url = base_url.rstrip("/")
        self.timeout_s = timeout_s
        self.calls: list[CallLog] = []
        self._sleep = asyncio.sleep

    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}

    def _fail_log(self, label: str, t0: float, err: str) -> CallLog:
        log = CallLog(label=label, model=self.model, response_id=None, input_tokens=0, cached_tokens=0, output_tokens=0,
                      reasoning_tokens=0, latency_s=time.monotonic() - t0, cost_usd=0.0, ok=False, error=err[:500])
        self.calls.append(log)
        return log

    async def _with_retries(self, label: str, attempt):
        """One retry on transient failures; up to three waits on 429 (no Retry-After exists)."""
        self.budget.check()
        t0 = time.monotonic()
        transient_left, sleeps = 1, list(RATE_LIMIT_SLEEPS)
        while True:
            try:
                return await attempt()
            except _RateLimited as e:
                if not sleeps:
                    self._fail_log(label, t0, f"rate limited: {e}")
                    raise CallFailed(f"{label}: rate limited after retries: {e}") from e
                await self._sleep(sleeps.pop(0))
            except (_Transient, httpx.TimeoutException, httpx.TransportError, asyncio.TimeoutError,
                    json.JSONDecodeError, KeyError) as e:
                if transient_left <= 0:
                    self._fail_log(label, t0, f"{type(e).__name__}: {e}")
                    raise CallFailed(f"{label}: {type(e).__name__}: {e}") from e
                transient_left -= 1


class Savant(_Client):
    def __init__(self, api_key: str, budget: Budget, base_url: str = BASE_URL, model: str = "subq-savant-1.4",
                 timeout_s: float = 1900):
        super().__init__(api_key, budget, base_url, timeout_s)
        self.model = model
        self.limiter: TokenRateLimiter | None = None
        self.max_concurrency = 8
        self._sem: asyncio.Semaphore | None = None

    async def respond(self, input: str | list[dict], *, label: str, previous_response_id: str | None = None,
                      schema: dict | None = None, schema_name: str = "out", max_output_tokens: int = 48_000,
                      effort: Literal["low", "high", "max"] = "high", cache_key: str | None = None,
                      tools: list[dict] | None = None, tool_choice: str | dict | None = None,
                      est_input_tokens: int | None = None) -> LLMResult:
        body: dict = {"model": self.model, "input": input, "stream": True,
                      "max_output_tokens": max(max_output_tokens, 32_000), "reasoning": {"effort": effort}}
        if previous_response_id:
            body["previous_response_id"] = previous_response_id
        if schema is not None:
            body["text"] = {"format": {"type": "json_schema", "name": schema_name, "schema": schema, "strict": True}}
        if cache_key:
            body["prompt_cache_key"] = cache_key
        if tools:
            body["tools"] = tools
        if tool_choice is not None:
            body["tool_choice"] = tool_choice

        async def attempt() -> LLMResult:
            if self._sem is None:
                self._sem = asyncio.Semaphore(self.max_concurrency)
            async with self._sem:
                if self.limiter is not None and est_input_tokens:
                    await self.limiter.acquire(est_input_tokens)
                t0 = time.monotonic()
                resp = await asyncio.wait_for(self._stream(body), timeout=self.timeout_s)
            text = _final_text(resp)
            parsed = None
            if schema is not None and not tools:
                try:
                    parsed = json.loads(text)
                except json.JSONDecodeError as e:
                    raise _Transient(f"unparseable JSON output: {e}") from e
            u = resp.get("usage") or {}
            inp = int(u.get("input_tokens", 0))
            cached = int((u.get("input_tokens_details") or {}).get("cached_tokens", 0))
            out = int(u.get("output_tokens", 0))
            reasoning = int((u.get("output_tokens_details") or {}).get("reasoning_tokens", 0))
            cost = call_cost(self.model, input_tokens=inp, cached_tokens=cached, output_tokens=out)
            log = CallLog(label=label, model=self.model, response_id=resp.get("id"), input_tokens=inp, cached_tokens=cached,
                          output_tokens=out, reasoning_tokens=reasoning, latency_s=time.monotonic() - t0, cost_usd=cost,
                          ok=True, error=None)
            self.calls.append(log)
            self.budget.add(cost)
            return LLMResult(response_id=resp.get("id", ""), text=text, parsed=parsed, log=log, raw=resp)

        return await self._with_retries(label, attempt)

    async def _stream(self, body: dict) -> dict:
        timeout = httpx.Timeout(connect=30, read=180, write=120, pool=30)
        async with httpx.AsyncClient(timeout=timeout) as client:
            async with client.stream("POST", f"{self.base_url}/responses", headers=self._headers(), json=body) as r:
                if r.status_code == 429:
                    raise _RateLimited((await r.aread()).decode(errors="replace")[:300])
                if r.status_code >= 500:
                    raise _Transient(f"HTTP {r.status_code}")
                if r.status_code >= 400:
                    raise CallFailed(f"HTTP {r.status_code}: {(await r.aread()).decode(errors='replace')[:500]}")
                event = None
                async for line in r.aiter_lines():
                    if line.startswith("event:"):
                        event = line[6:].strip()
                    elif line.startswith("data:"):
                        data = json.loads(line[5:].strip())
                        kind = data.get("type", event)
                        if kind == "response.completed":
                            return data["response"]
                        if kind == "response.incomplete":
                            reason = (data["response"].get("incomplete_details") or {}).get("reason")
                            raise _Transient(f"incomplete response: {reason}")
                        if kind == "response.failed":
                            err = data["response"].get("error") or {}
                            raise CallFailed(f"response failed: {err.get('code')}: {err.get('message')}")
        raise _Transient("stream closed without a terminal event")


class Snap(_Client):
    def __init__(self, api_key: str, budget: Budget, base_url: str = BASE_URL, model: str = "subq-snap-1.3",
                 timeout_s: float = 120):
        super().__init__(api_key, budget, base_url, timeout_s)
        self.model = model

    async def decide(self, state: str, questions: dict, *, label: str = "snap") -> dict:
        body = {"model": self.model, "state": state, "questions": questions}

        async def attempt() -> dict:
            t0 = time.monotonic()
            async with httpx.AsyncClient(timeout=self.timeout_s) as client:
                r = await client.post(f"{self.base_url}/systemone", headers=self._headers(), json=body)
            if r.status_code == 429:
                raise _RateLimited(r.text[:300])
            if r.status_code >= 500:
                raise _Transient(f"HTTP {r.status_code}")
            if r.status_code >= 400:
                raise CallFailed(f"HTTP {r.status_code}: {r.text[:500]}")
            data = r.json()
            inp = int((data.get("usage") or {}).get("input_tokens", 0))
            cost = call_cost(self.model, input_tokens=inp, cached_tokens=0, output_tokens=0)
            self.calls.append(CallLog(label=label, model=self.model, response_id=None, input_tokens=inp, cached_tokens=0,
                                      output_tokens=0, reasoning_tokens=0, latency_s=time.monotonic() - t0, cost_usd=cost,
                                      ok=True, error=None))
            self.budget.add(cost)
            return data["answers"]

        return await self._with_retries(label, attempt)
