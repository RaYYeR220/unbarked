"""Shared data model: what the scout, the forks, the refute pass and a whole run produce."""

from __future__ import annotations

import copy
from typing import Literal

from pydantic import BaseModel


class Evidence(BaseModel):
    file: str
    quote: str
    line_start: int | None = None
    line_end: int | None = None
    verified: bool = False


class GuardDef(BaseModel):
    name: str
    kind: Literal["decorator", "dependency", "middleware", "base_class", "helper", "policy", "other"]
    enforces: str
    evidence: list[Evidence]


class RoutePattern(BaseModel):
    regex: str
    globs: list[str]
    method_group: int | None
    path_group: int | None
    note: str


class AuthModel(BaseModel):
    principals: list[str]
    roles: list[str]
    ownership: str
    guards: list[GuardDef]
    route_patterns: list[RoutePattern]
    route_files: list[str]
    notes: str


class Route(BaseModel):
    id: str
    method: str | None
    path: str | None
    file: str
    line: int
    decl: str


class Verdict(BaseModel):
    route_id: str
    status: Literal["cleared", "flagged", "unsure"]
    invariant: str
    enforcement: list[Evidence]
    violation: str | None
    request_shape: str | None
    evidence: list[Evidence]
    siblings: list[str]


class ForkOut(BaseModel):
    verdicts: list[Verdict]
    extra_routes: list[Route]


class RefuteItem(BaseModel):
    finding_id: str
    keep: bool
    note: str
    evidence: list[Evidence]


class RefuteOut(BaseModel):
    items: list[RefuteItem]


class Finding(BaseModel):
    id: str
    route_ids: list[str]
    title: str
    cwe: str
    claim: str
    request_shape: str
    evidence: list[Evidence]
    refuted: bool
    refute_note: str
    p_vuln: float | None
    severity: float | None
    rank: int | None


class CallLog(BaseModel):
    label: str
    model: str
    response_id: str | None
    input_tokens: int
    cached_tokens: int
    output_tokens: int
    reasoning_tokens: int
    latency_s: float
    cost_usd: float
    ok: bool
    error: str | None


class Ledger(BaseModel):
    total: int
    cleared: int
    flagged: int
    unsure: int
    missing: int


class RunResult(BaseModel):
    run_id: str
    arm: str
    repo: str
    commit: str
    pack: dict
    auth_model: AuthModel | None
    routes: list[Route]
    verdicts: list[Verdict]
    findings: list[Finding]
    ledger: Ledger
    calls: list[CallLog]
    cost_usd: float
    wall_s: float
    status: Literal["ok", "partial", "error"]
    error: str | None


def _strictify(node, defs: dict) -> None:
    if isinstance(node, dict):
        node.pop("default", None)
        node.pop("title", None)
        if node.get("type") == "object" and "properties" in node:
            node["additionalProperties"] = False
            node["required"] = list(node["properties"])
        for v in list(node.values()):
            _strictify(v, defs)
    elif isinstance(node, list):
        for v in node:
            _strictify(v, defs)


def json_schema(model: type[BaseModel]) -> dict:
    """Strict JSON schema for structured outputs: every field required, no extra keys."""
    schema = copy.deepcopy(model.model_json_schema())
    _strictify(schema, schema.get("$defs", {}))
    return schema


class SingleFinding(BaseModel):
    route: str
    file: str
    title: str
    cwe: str
    claim: str
    request_shape: str
    evidence: list[Evidence]


class SingleOut(BaseModel):
    findings: list[SingleFinding]
