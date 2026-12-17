"""Command line: `unbarked audit`, `unbarked diff`, `unbarked bench ...`."""

from __future__ import annotations

import asyncio
import subprocess
import sys
from pathlib import Path

import typer
from rich.console import Console

from .events import Event
from .models import RunResult
from .report import diff_runs, write_reports

app = typer.Typer(add_completion=False, no_args_is_help=True, help="Find the authorization check that isn't there.")
console = Console(highlight=False)
CACHE = Path(".cache/repos")


def _print_event(e: Event) -> None:
    d = e.data
    k = e.kind
    if k == "pack":
        console.print(f"[bold]read[/] {d.get('files')} files · {d.get('total_tokens', 0):,} tokens (tier {d.get('tier')})")
    elif k == "scout":
        console.print(f"[bold]scout[/] {len(d.get('guards', []))} guards · {d.get('patterns')} route patterns · roles {d.get('roles')}")
    elif k == "inventory":
        console.print(f"[bold]inventory[/] {d.get('routes')} routes in {d.get('files')} files"
                      + (f" · {d.get('unmatched')} files to enumerate" if d.get("unmatched") else ""))
    elif k == "fork_done":
        console.print(f"  fork {d.get('k')}: " + (f"{d.get('verdicts')} verdicts, {d.get('flagged')} flagged" if d.get("ok")
                                                   else f"[red]failed[/] {d.get('error')}"))
    elif k == "refute":
        console.print(f"[bold]refute[/] kept {d.get('kept')} · refuted {d.get('refuted')}" if d.get("ok") else "[red]refute failed[/]")
    elif k == "finding":
        p = d.get("p_vuln")
        console.print(f"  #{d.get('rank')} {d.get('title')}" + (f"  [magenta]p={p:.2f}[/]" if p is not None else ""))
    elif k == "done":
        console.print(f"[bold]done[/] {d.get('status')} · ${d.get('cost_usd', 0):.3f} list price")


def _target(target: str, cache: Path) -> tuple[Path, str, str]:
    """(checkout dir, repo label, commit sha) for a GitHub URL[@ref] or a local git checkout."""
    if target.startswith("https://"):
        from .source import fetch_commit, parse_github_url, resolve_ref

        url, ref = parse_github_url(target)
        sha = resolve_ref(url, ref)
        return fetch_commit(url, sha, cache), url, sha
    path = Path(target).resolve()
    sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=path, capture_output=True, text=True, check=True).stdout.strip()
    return path, path.name, sha


@app.command()
def audit(target: str = typer.Argument(..., help="Local git checkout or https://github.com/<owner>/<repo>[@ref]"),
          out: Path = typer.Option(Path("unbarked-report"), help="Output directory"),
          single: bool = typer.Option(False, help="One request only (no forks, no Snap)"),
          snap: bool = typer.Option(True, help="Rank findings with SubQ Snap"),
          fix: bool = typer.Option(False, help="Propose patches for the top findings"),
          budget_usd: float = typer.Option(5.0, help="Hard cap on list-price spend"),
          batch_size: int = typer.Option(30, help="Routes per fork"),
          cache: Path = typer.Option(CACHE, help="Where repositories are checked out")) -> None:
    """Audit a whole repository for missing or insufficient authorization."""
    from .llm import Budget, Savant, Snap
    from .pack import pack_repo
    from .pipeline import audit as run_audit, audit_single
    from .secrets import load_key

    repo_dir, label, sha = _target(target, cache)
    pack = pack_repo(repo_dir, repo=label, commit=sha)
    if pack.over_budget:
        console.print(f"[red]{pack.total_tokens:,} tokens after trimming client UI: over the 3.3M window.[/] "
                      "Point the audit at a sub-directory (a service) instead.")
        raise typer.Exit(2)
    key = load_key()
    budget = Budget(budget_usd)
    savant = Savant(key, budget)
    if single:
        result = asyncio.run(audit_single(pack, savant=savant, on_event=_print_event))
    else:
        result = asyncio.run(run_audit(pack, savant=savant, snap=Snap(key, budget) if snap else None,
                                       on_event=_print_event, batch_size=batch_size, run_dir=out))
    paths = write_reports(result, out)
    if fix and result.auth_model:
        from .fix import propose_fix

        scout_id = next((c.response_id for c in result.calls if c.label == "scout" and c.ok), None)
        fixes_dir = out / "fixes"
        fixes_dir.mkdir(exist_ok=True)
        for f in [f for f in result.findings if not f.refuted and (f.p_vuln or 0) >= 0.5][:3]:
            fr = asyncio.run(propose_fix(f, savant=savant, scout_response_id=scout_id, repo_dir=repo_dir,
                                         auth_model=result.auth_model, routes=result.routes))
            (fixes_dir / f"{f.id}.patch").write_text(fr.diff, encoding="utf-8")
            status = "re-audit: " + (fr.recheck.status if fr.recheck else "n/a")
            console.print(f"fix {f.id}: {'applies' if fr.applies else 'does not apply'} · {status}")
    console.print(f"report: {paths['html']}")


@app.command()
def diff(base: Path, head: Path) -> None:
    """Routes flagged in HEAD's run that were not flagged in BASE's. Exit code 1 if any."""
    b = RunResult.model_validate_json(base.read_text(encoding="utf-8"))
    h = RunResult.model_validate_json(head.read_text(encoding="utf-8"))
    new = diff_runs(b, h)
    for d in new:
        console.print(f"NEW  {d['method'] or ''} {d['path'] or ''}  {d['file']}:{d['line']}  {d['violation'] or ''}".strip())
    if new:
        raise typer.Exit(1)
    console.print("no new authorization gaps")


def main() -> None:  # pragma: no cover
    app(sys.argv[1:])
