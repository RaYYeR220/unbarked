"""Scripted stand-ins for the SubQ clients (same method signatures)."""

import json

from unbarked.llm import CallFailed, LLMResult
from unbarked.models import CallLog


def log(label: str, rid: str | None = None) -> CallLog:
    return CallLog(label=label, model="fake", response_id=rid, input_tokens=100, cached_tokens=90, output_tokens=10,
                   reasoning_tokens=5, latency_s=0.01, cost_usd=0.0, ok=True, error=None)


class FakeSavant:
    def __init__(self, handler):
        self.handler = handler
        self.calls: list[CallLog] = []
        self.requests: list[dict] = []

    async def respond(self, input, *, label, previous_response_id=None, schema=None, schema_name="out",
                      max_output_tokens=48_000, effort="high", cache_key=None, tools=None, tool_choice=None, est_input_tokens=None):
        text = input if isinstance(input, str) else "\n".join(m["content"] for m in input)
        self.requests.append({"label": label, "text": text, "prev": previous_response_id, "schema_name": schema_name})
        out = self.handler(label, text, previous_response_id)
        if isinstance(out, Exception):
            raise out
        rid = f"resp_{label}"
        lg = log(label, rid)
        self.calls.append(lg)
        return LLMResult(response_id=rid, text=json.dumps(out), parsed=out, log=lg)


class FakeSnap:
    def __init__(self, p_for):
        self.p_for = p_for
        self.calls: list[CallLog] = []
        self.states: list[str] = []

    async def decide(self, state, questions, *, label="snap"):
        self.states.append(state)
        self.calls.append(log(label))
        return {"vuln": {"type": "noul", "noul": self.p_for(state)},
                "severity": {"type": "score", "score": 1.5},
                "cwe": {"type": "choice", "choice": "CWE-639", "confidence": 0.9}}


__all__ = ["FakeSavant", "FakeSnap", "CallFailed"]
