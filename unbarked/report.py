"""Run outputs: run.json, SARIF 2.1.0 for code scanning, a self-contained HTML report, and run diffs."""

from __future__ import annotations

import json
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from . import __version__
from .models import RunResult

CWE_NAMES = {
    "CWE-639": "Authorization bypass through user-controlled key (IDOR)",
    "CWE-862": "Missing authorization",
    "CWE-863": "Incorrect authorization",
    "CWE-285": "Improper authorization",
    "CWE-284": "Improper access control",
}
TEMPLATES = Path(__file__).parent / "templates"


def _route_label(r) -> str:
    return " ".join(x for x in (r.method, r.path) if x) or f"{r.file}:{r.line}"


def to_sarif(run: RunResult) -> dict:
    routes = {r.id: r for r in run.routes}
    live = [f for f in run.findings if not f.refuted]
    rule_ids = sorted({f.cwe or "CWE-285" for f in live})
    rules = [{"id": rid, "name": CWE_NAMES.get(rid, rid), "shortDescription": {"text": CWE_NAMES.get(rid, rid)},
              "helpUri": f"https://cwe.mitre.org/data/definitions/{rid.split('-')[-1]}.html"} for rid in rule_ids]
    results = []
    for f in live:
        ev = next((e for e in f.evidence if e.verified and e.line_start), None)
        if ev:
            uri, start, end = ev.file, ev.line_start, ev.line_end or ev.line_start
        else:
            r = next((routes[x] for x in f.route_ids if x in routes), None)
            uri, start, end = (r.file, r.line, r.line) if r else (f.evidence[0].file if f.evidence else "", 1, 1)
        results.append({
            "ruleId": f.cwe or "CWE-285",
            "level": "error" if (f.p_vuln or 0) >= 0.7 else "warning",
            "message": {"text": f"{f.title}. {f.claim}".strip()},
            "locations": [{"physicalLocation": {"artifactLocation": {"uri": uri},
                                                "region": {"startLine": start, "endLine": end}}}],
            "properties": {"p_vuln": f.p_vuln, "rank": f.rank,
                           "routes": [_route_label(routes[x]) if x in routes else x for x in f.route_ids],
                           "request": f.request_shape},
        })
    return {"version": "2.1.0", "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
            "runs": [{"tool": {"driver": {"name": "Unbarked", "version": __version__,
                                          "informationUri": "https://github.com/RaYYeR220/unbarked", "rules": rules}},
                      "results": results}]}


def to_html(run: RunResult) -> str:
    env = Environment(loader=FileSystemLoader(TEMPLATES), autoescape=select_autoescape(["html", "j2"]))
    routes = {r.id: _route_label(r) for r in run.routes}
    verdicts = {v.route_id: v.status for v in run.verdicts}
    findings = sorted(run.findings, key=lambda f: (f.refuted, f.rank or 10**6))
    repo_short = "/".join(run.repo.rstrip("/").split("/")[-2:])
    return env.get_template("report.html.j2").render(run=run, findings=findings, live=[f for f in findings if not f.refuted],
                                                     routes=routes, verdicts=verdicts, repo_short=repo_short)


def write_reports(run: RunResult, out_dir: Path) -> dict[str, Path]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = {"json": out_dir / "run.json", "sarif": out_dir / "findings.sarif", "html": out_dir / "report.html"}
    paths["json"].write_text(run.model_dump_json(indent=1), encoding="utf-8")
    paths["sarif"].write_text(json.dumps(to_sarif(run), indent=1), encoding="utf-8")
    paths["html"].write_text(to_html(run), encoding="utf-8")
    return paths


def diff_runs(base: RunResult, head: RunResult, *, refuted_only: bool = False) -> list[dict]:
    """Routes flagged on head that were not flagged on base (new routes or regressions).

    By default only routes whose finding survived the refute pass; with refuted_only=True, the new
    routes a quoted check elsewhere was said to block (listed for review, never silently dropped).
    """

    def flagged(run: RunResult, want_refuted: bool = False) -> dict[tuple, dict]:
        st = {v.route_id: v for v in run.verdicts}
        live = {rid for f in run.findings if not f.refuted for rid in f.route_ids}
        refuted = {rid for f in run.findings if f.refuted for rid in f.route_ids} - live
        out = {}
        for r in run.routes:
            v = st.get(r.id)
            if v and v.status == "flagged" and ((r.id in refuted) == want_refuted):
                out[(r.method or "", r.path or "", r.file)] = {"method": r.method, "path": r.path, "file": r.file,
                                                               "line": r.line, "violation": v.violation}
        return out

    # A route live on head counts as new unless it was live on base too; a base refutation never hides it
    # (the change may have removed the very check that refuted it).
    before = {**flagged(base), **flagged(base, True)} if refuted_only else flagged(base)
    return [d for k, d in flagged(head, refuted_only).items() if k not in before]
