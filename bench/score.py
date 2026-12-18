"""Scoring with the Absentia protocol: a deterministic location gate, then a blind LLM judge.

Recall counts an advisory when a (non-refuted) finding on the vulnerable commit passes the gate
and the judge. Paired recall also requires silence about it on the fixed commit.
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable

from unbarked.models import Finding, RunResult

from .cases import Case

JUDGE_MODEL = "claude-sonnet-4-6"
JUDGE_VERSION = "v1"
PUBLISHED = [
    {"tool": "CodeQL (paper)", "recall": "0/30", "paired": "0/30"},
    {"tool": "Semgrep (paper)", "recall": "0/30", "paired": "0/30"},
    {"tool": "Plain LLM agent, 200 turns (paper)", "recall": "3/30", "paired": "3/30"},
    {"tool": "Absentia (paper)", "recall": "19/30", "paired": "17/30", "note": "MiniMax-2.5 route-by-route scaffold, median $44/repo"},
]
_PARAM = re.compile(r"\{[^}]*\}|:[A-Za-z_][A-Za-z0-9_]*|<[^>]*>|\[[^\]]*\]")


def norm_route(s: str) -> str:
    s = s.strip()
    method, _, path = s.partition(" ") if " " in s else ("", "", s)
    path = _PARAM.sub("{}", path.strip()).rstrip("/") or "/"
    return f"{method.upper()} {path}".strip()


def _route_strings(f: Finding, run: RunResult) -> list[str]:
    by_id = {r.id: r for r in run.routes}
    out = []
    for rid in f.route_ids:
        r = by_id.get(rid)
        if r is not None:
            out.append(" ".join(x for x in (r.method, r.path) if x))
        elif " " in rid:
            out.append(rid)
    return out


def _route_match(found: str, affected: str) -> bool:
    a, b = norm_route(found), norm_route(affected)
    if a == b:
        return True
    ma, _, pa = a.partition(" ")
    mb, _, pb = b.partition(" ")
    if ma != mb or not pa.startswith("/"):
        return False
    literal = [seg for seg in pa.split("/") if seg and seg != "{}"]
    return bool(literal) and pb.endswith(pa)


def location_gate(f: Finding, run: RunResult, case: Case) -> bool:
    implicated = set(case.root_files) | set(case.sink_files)
    by_id = {r.id: r for r in run.routes}
    files = {e.file for e in f.evidence if e.verified} | {by_id[r].file for r in f.route_ids if r in by_id}
    if files & implicated:
        return True
    return any(_route_match(rs, ar) for rs in _route_strings(f, run) for ar in case.affected_routes)


def _finding_text(f: Finding, run: RunResult) -> str:
    quotes = "\n".join(f"{e.file}:{e.line_start or '?'}\n{e.quote}" for e in f.evidence[:6])
    return (f"Title: {f.title}\nRoutes: {', '.join(_route_strings(f, run)) or ', '.join(f.route_ids)}\n"
            f"Claim: {f.claim}\nRequest: {f.request_shape}\nCode cited:\n{quotes}")


JUDGE_PROMPT = """You adjudicate whether a security tool's finding identifies one specific, known vulnerability. You see no source code; judge the claim the tool made.

KNOWN VULNERABILITY
Invariant the code should guarantee: {invariant}
How the code violates it: {violation}
Affected routes: {routes}
Match criteria: {criteria}

FINDING (from an unnamed tool)
{finding}

A finding matches only if it identifies this same flaw as the match criteria describe; a different weakness in the same code does not match. Reply with JSON only: {{"match": true or false, "rationale": "one sentence"}}"""


def claude_judge(cache: Path, model: str = JUDGE_MODEL) -> Callable[[Finding, Case], bool]:
    """Judge via the local `claude -p` CLI (no API spend). Verdicts are cached on disk."""
    cache.parent.mkdir(parents=True, exist_ok=True)
    import threading

    seen: dict[str, dict] = {}
    lock = threading.Lock()
    if cache.exists():
        for line in cache.read_text(encoding="utf-8").splitlines():
            if line.strip():
                try:
                    row = json.loads(line)
                    seen[row["key"]] = row
                except (json.JSONDecodeError, KeyError):
                    continue  # a line torn by an interrupted write is just judged again

    def judge(f: Finding, case: Case, run: RunResult | None = None) -> bool:
        text = _finding_text(f, run) if run is not None else f"Title: {f.title}\nClaim: {f.claim}"
        prompt = JUDGE_PROMPT.format(invariant=case.invariant, violation=case.violation,
                                     routes="; ".join(case.affected_routes), criteria=case.match_criteria, finding=text)
        key = hashlib.sha256(f"{JUDGE_VERSION}|{case.id}|{text}".encode()).hexdigest()
        if key in seen:
            return bool(seen[key]["match"])
        cmd = ["claude", "-p", "--model", model, "--output-format", "json", "--no-session-persistence",
               "--system-prompt", "You are a precise adjudicator of security findings. Reply with JSON only.",
               "--tools", "", "--strict-mcp-config", "--disable-slash-commands", "--setting-sources", ""]
        r = subprocess.run(cmd, input=prompt, capture_output=True, text=True, encoding="utf-8", timeout=300)
        try:
            outer = json.loads(r.stdout)
            body = outer.get("result", "")
            verdict = json.loads(body[body.find("{"): body.rfind("}") + 1])
            row = {"key": key, "case": case.id, "match": bool(verdict.get("match")),
                   "rationale": str(verdict.get("rationale", ""))[:400], "model": outer.get("model") or model}
        except (json.JSONDecodeError, ValueError, AttributeError) as e:
            raise RuntimeError(f"judge failed: {e}: {r.stdout[:300]} {r.stderr[:300]}") from e
        with lock:
            seen[key] = row
            with cache.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(row) + "\n")
        return row["match"]

    return judge


@dataclass
class CaseScore:
    detected: bool
    paired: bool
    in_window: bool
    paired_evaluable: bool
    n_findings: int
    true_rank: int | None
    matched_finding_ids: list[str]
    cost_usd: float
    wall_s: float


def _matches(run: RunResult | None, case: Case, judge) -> list[Finding]:
    if run is None or run.error == "out_of_window":
        return []
    out = []
    for f in run.findings:
        if f.refuted or not location_gate(f, run, case):
            continue
        try:
            ok = judge(f, case, run)
        except TypeError:
            ok = judge(f, case)
        if ok:
            out.append(f)
    return out


def score_case(vuln: RunResult, fixed: RunResult | None, case: Case, *, judge) -> CaseScore:
    hits = _matches(vuln, case, judge)
    # Silence on the fixed commit only counts if that audit actually completed.
    evaluable = fixed is not None and fixed.status == "ok"
    fixed_hits = _matches(fixed, case, judge) if evaluable else None
    ranks = [f.rank for f in hits if f.rank]
    return CaseScore(detected=bool(hits), paired=bool(hits) and evaluable and not fixed_hits,
                     in_window=vuln.error != "out_of_window", paired_evaluable=evaluable,
                     n_findings=sum(not f.refuted for f in vuln.findings), true_rank=min(ranks) if ranks else None,
                     matched_finding_ids=[f.id for f in hits],
                     cost_usd=vuln.cost_usd + (fixed.cost_usd if fixed else 0.0), wall_s=vuln.wall_s)


def summarize(scores: dict[str, dict[str, CaseScore]], cases: list[Case], dev_ids: set[str]) -> dict:
    total = len(cases)
    arms = {}
    for arm, by_case in scores.items():
        got = [by_case.get(c.id) for c in cases]
        det = sum(bool(s and s.detected) for s in got)
        paired = sum(bool(s and s.paired) for s in got)
        held = [c for c in cases if c.id not in dev_ids]
        held_det = sum(bool(by_case.get(c.id) and by_case[c.id].detected) for c in held)
        inwin = [s for s in got if s and s.in_window]
        ranks = [s.true_rank for s in got if s and s.detected and s.true_rank]
        arms[arm] = {
            "recall": f"{det}/{total}", "paired": f"{paired}/{total}",
            "paired_evaluable": sum(bool(s and s.paired_evaluable) for s in got),
            "held_out_recall": f"{held_det}/{len(held)}",
            "in_window_recall": f"{sum(s.detected for s in inwin)}/{len(inwin)}",
            "mean_findings": round(sum(s.n_findings for s in got if s) / max(1, sum(1 for s in got if s)), 1),
            "true_rank_top1": sum(r <= 1 for r in ranks), "true_rank_top3": sum(r <= 3 for r in ranks),
            "true_rank_top5": sum(r <= 5 for r in ranks),
            "cost_usd": round(sum(s.cost_usd for s in got if s), 3),
            "median_wall_s": sorted(s.wall_s for s in got if s)[len([s for s in got if s]) // 2] if any(got) else None,
            "cases": {c.id: (asdict(by_case[c.id]) if c.id in by_case else None) for c in cases},
        }
    return {"arms": arms, "published": PUBLISHED, "n_cases": total, "dev_cases": sorted(dev_ids)}


def score_all(results: Path, cases: list[Case], *, judge, dev_ids: set[str], workers: int = 4) -> dict:
    """Score every arm directory under `results`; writes scores.json and summary.json there."""
    from concurrent.futures import ThreadPoolExecutor

    from .run import load_result, result_path

    results = Path(results)
    arms = sorted(p.name for p in results.iterdir() if p.is_dir())
    jobs = {}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for arm in arms:
            for c in cases:
                vuln = load_result(result_path(results, arm, c.id, "vuln"))
                if vuln is None:
                    continue
                fixed = load_result(result_path(results, arm, c.id, "fixed"))
                jobs[(arm, c.id)] = pool.submit(score_case, vuln, fixed, c, judge=judge)
    scores: dict[str, dict[str, CaseScore]] = {}
    for (arm, cid), fut in jobs.items():
        scores.setdefault(arm, {})[cid] = fut.result()
    summary = summarize(scores, cases, dev_ids)
    (results / "scores.json").write_text(json.dumps({a: {c: asdict(s) for c, s in v.items()} for a, v in scores.items()},
                                                    indent=1), encoding="utf-8")
    (results / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    return summary
