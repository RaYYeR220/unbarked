"""Propose a patch for a finding, check it applies, and re-audit the route on the patched code."""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel

from . import prompts
from .llm import CallFailed
from .models import AuthModel, CallLog, Finding, ForkOut, Route, Verdict, json_schema
from .pack import pack_repo

FIX_TASK = """TASK (fix {fid}): write the smallest patch that closes this finding, reusing the application's existing guards and conventions.

Finding: {title}
Claim: {claim}
Routes: {routes}

Return JSON with:
- diff: a unified diff (git apply format, `--- a/path` / `+++ b/path`, repo-relative paths, correct hunk headers) that changes only what is needed;
- explanation: two sentences on what the patch enforces;
- test_sketch: the regression test a maintainer should add (request as a lower-privileged caller -> expected denial).
"""


class FixOut(BaseModel):
    diff: str
    explanation: str
    test_sketch: str


@dataclass
class FixResult:
    diff: str
    explanation: str
    test_sketch: str
    applies: bool
    recheck: Verdict | None
    logs: list[CallLog]


def _git(repo: Path, hooks: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    """git with hooks pointed at a private, empty, per-call directory."""
    return subprocess.run(["git", "-c", f"core.hooksPath={hooks.as_posix()}", *args],
                          cwd=repo, capture_output=True, text=True, check=check)


async def propose_fix(finding: Finding, *, savant, scout_response_id: str, repo_dir: Path, auth_model: AuthModel,
                      routes: list[Route]) -> FixResult:
    by_id = {r.id: r for r in routes}
    rlines = "; ".join(prompts.route_line(by_id[r]) for r in finding.route_ids if r in by_id)
    task = FIX_TASK.format(fid=finding.id, title=finding.title, claim=finding.claim, routes=rlines)
    r = await savant.respond([{"role": "user", "content": task}], label=f"fix-{finding.id}",
                             previous_response_id=scout_response_id, schema=json_schema(FixOut), schema_name="patch")
    out = FixOut.model_validate(r.parsed)
    logs = [r.log]
    repo_dir = Path(repo_dir)
    work = Path(tempfile.mkdtemp(prefix="unbarked-fix-"))
    hooks = work / "no-hooks"
    hooks.mkdir()
    patch = work / "fix.patch"
    patch.write_text(out.diff if out.diff.endswith("\n") else out.diff + "\n", encoding="utf-8", newline="\n")
    applies = _git(repo_dir, hooks, "apply", "--check", str(patch), check=False).returncode == 0
    recheck = None
    if applies:
        tree = work / "tree"
        try:
            _git(repo_dir, hooks, "worktree", "add", "-q", "--detach", str(tree), "HEAD")
            _git(tree, hooks, "apply", str(patch))
            _git(tree, hooks, "-c", "user.name=unbarked", "-c", "user.email=unbarked@localhost", "commit", "-q", "--no-verify", "-am", "candidate fix")
            patched = pack_repo(tree, repo=str(repo_dir), commit="patched")
            batch = [by_id[x] for x in finding.route_ids if x in by_id]
            text = (prompts.prefix_text(patched.text, patched.nonce) + "\n\n" + prompts.auth_model_text(auth_model)
                    + "\n\n" + prompts.fork_prompt(batch, [], 1, 1))
            rr = await savant.respond([{"role": "user", "content": text}], label=f"recheck-{finding.id}",
                                      schema=json_schema(ForkOut), schema_name="fork_verdicts")
            logs.append(rr.log)
            fo = ForkOut.model_validate(rr.parsed)
            recheck = next((v for v in fo.verdicts if v.route_id in finding.route_ids), None)
        except (CallFailed, subprocess.CalledProcessError):
            recheck = None
        finally:
            _git(repo_dir, hooks, "worktree", "remove", "--force", str(tree), check=False)
    shutil.rmtree(work, ignore_errors=True)
    return FixResult(diff=out.diff, explanation=out.explanation, test_sketch=out.test_sketch, applies=applies,
                     recheck=recheck, logs=logs)
