"""Render results/summary.json into the README's results table. Numbers are never typed by hand."""

from __future__ import annotations

import json
import sys
from pathlib import Path

START, END = "<!-- results:start -->", "<!-- results:end -->"
ARM_NAMES = {
    "full-fork": "**Unbarked** (whole repo in context, forks + refute + Snap)",
    "rag-fork": "Same harness, 128K retrieved context (BM25)",
    "full-single": "Savant, whole repo, one request",
    "rag-single": "Savant, 128K retrieved context, one request",
}


def render_table(summary: dict) -> str:
    rows = ["| | Recall (vulnerable commit) | Paired (silent on fix) | Held-out recall | Findings / case | True bug in top 3 | List-price cost |",
            "|---|---|---|---|---|---|---|"]
    order = [a for a in ARM_NAMES if a in summary["arms"]] + [a for a in summary["arms"] if a not in ARM_NAMES]
    for arm in order:
        s = summary["arms"][arm]
        paired = s["paired"] + (f" ({s['paired_evaluable']} checkable)" if "paired_evaluable" in s else "")
        rows.append(f"| {ARM_NAMES.get(arm, arm)} | {s['recall']} | {paired} | {s.get('held_out_recall', '')} | "
                    f"{s.get('mean_findings', '')} | {s.get('true_rank_top3', '')} | ${s.get('cost_usd', 0):.2f} |")
    for p in summary.get("published", []):
        rows.append(f"| {p['tool']} | {p['recall']} | {p['paired']} | | | | |")
    return "\n".join(rows)


def replace_block(text: str, table: str) -> str:
    head, _, rest = text.partition(START)
    _, _, tail = rest.partition(END)
    return f"{head}{START}\n{table}\n{END}{tail}"


def main(summary_path: str = "results/summary.json", readme: str = "README.md") -> None:
    summary = json.loads(Path(summary_path).read_text(encoding="utf-8"))
    p = Path(readme)
    p.write_text(replace_block(p.read_text(encoding="utf-8"), render_table(summary)), encoding="utf-8")


if __name__ == "__main__":
    main(*sys.argv[1:])
