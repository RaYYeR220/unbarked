"""MCP server (stdio, MCP Python SDK 2.x) so coding agents can ask about a repository's authorization model.

Tools:
- audit_repo(target): full audit of a local checkout or GitHub URL; returns a markdown summary.
- explain_route(run_id, route): the stored verdict for one route ("METHOD /path").
- ask_authz(target, question): one long-context question about the authorization model, answered with the whole repo in view.
"""

from __future__ import annotations

from pathlib import Path

from mcp.server.mcpserver import MCPServer

from .models import RunResult

RUNS = Path(".unbarked-runs")
mcp = MCPServer("unbarked")


def _load(run_id: str) -> RunResult:
    return RunResult.model_validate_json((RUNS / run_id / "run.json").read_text(encoding="utf-8"))


@mcp.tool()
async def audit_repo(target: str) -> str:
    """Audit a whole repository (local path or https://github.com/<owner>/<repo>[@ref]) for missing or insufficient
    authorization. Returns ranked findings with verified code citations and the run id."""
    from .cli import CACHE, _target
    from .llm import Budget, Savant, Snap
    from .pack import pack_repo
    from .pipeline import audit
    from .secrets import load_key

    repo_dir, label, sha = _target(target, CACHE)
    pack = pack_repo(repo_dir, repo=label, commit=sha)
    if pack.over_budget:
        return f"{pack.total_tokens:,} tokens: larger than the 3.3M-token window. Audit a sub-directory instead."
    key = load_key()
    budget = Budget(5.0)
    import uuid

    run_id = f"{sha[:12]}-{uuid.uuid4().hex[:6]}"  # the working tree may differ from the commit: never resume
    run = await audit(pack, savant=Savant(key, budget), snap=Snap(key, budget), run_dir=RUNS / run_id, run_id=run_id)
    lines = [f"run_id: {run.run_id} · {run.ledger.total} routes · {run.ledger.flagged} flagged · status {run.status}"]
    for f in run.findings:
        if f.refuted:
            continue
        loc = next((f"{e.file}:{e.line_start}" for e in f.evidence if e.verified), "")
        p = f" p={f.p_vuln:.2f}" if f.p_vuln is not None else ""
        lines.append(f"{f.rank}. {f.title}{p} {loc}\n   {f.claim}")
    return "\n".join(lines)


@mcp.tool()
def explain_route(run_id: str, route: str) -> str:
    """Explain the stored verdict for one route, given as "METHOD /path", from an earlier audit_repo run."""
    run = _load(run_id)
    method, _, path = route.strip().partition(" ")
    verdicts = {v.route_id: v for v in run.verdicts}
    for r in run.routes:
        if (r.method or "").upper() == method.upper() and (r.path or "") == path.strip():
            v = verdicts.get(r.id)
            if v is None:
                return f"{r.id} {route}: no verdict recorded"
            parts = [f"{r.id} {route} ({r.file}:{r.line}): {v.status}", f"invariant: {v.invariant}"]
            if v.violation:
                parts.append(f"violation: {v.violation}")
            if v.request_shape:
                parts.append(f"request: {v.request_shape}")
            parts += [f"{e.file}:{e.line_start or '?'}  {e.quote}" for e in (v.evidence or v.enforcement)[:4]]
            return "\n".join(parts)
    return f"route {route!r} not found in run {run_id}"


@mcp.tool()
async def ask_authz(target: str, question: str) -> str:
    """Ask one question about who may do what in a repository; answered with the whole codebase in context."""
    from .cli import CACHE, _target
    from .llm import Budget, Savant
    from .pack import pack_repo
    from .prompts import prefix_text
    from .secrets import load_key

    repo_dir, label, sha = _target(target, CACHE)
    pack = pack_repo(repo_dir, repo=label, commit=sha)
    if pack.over_budget:
        return "repository larger than the 3.3M-token window"
    msg = prefix_text(pack.text, pack.nonce) + f"\n\nQUESTION: {question}\nAnswer precisely, citing file paths and verbatim code."
    r = await Savant(load_key(), Budget(2.0)).respond([{"role": "user", "content": msg}], label="ask",
                                                      cache_key=f"ask-{sha[:12]}", est_input_tokens=pack.total_tokens)
    return r.text


def main() -> None:  # pragma: no cover
    mcp.run()


if __name__ == "__main__":  # pragma: no cover
    main()
