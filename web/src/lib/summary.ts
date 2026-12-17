import fs from "node:fs";
import path from "node:path";

export type ArmSummary = {
  recall: string;
  paired: string;
  held_out_recall?: string;
  in_window_recall?: string;
  mean_findings?: number;
  true_rank_top1?: number;
  true_rank_top3?: number;
  true_rank_top5?: number;
  cost_usd?: number;
  median_wall_s?: number | null;
};

export type PublishedRow = { tool: string; recall: string; paired: string; note?: string };

export type Summary = {
  arms: Record<string, ArmSummary>;
  published: PublishedRow[];
  n_cases?: number;
};

/** Baselines published with BAC-Bench (arXiv 2610.00977), as copied into bench/score.py. */
export const PUBLISHED: PublishedRow[] = [
  { tool: "CodeQL (paper)", recall: "0/30", paired: "0/30" },
  { tool: "Semgrep (paper)", recall: "0/30", paired: "0/30" },
  { tool: "Plain LLM agent, 200 turns (paper)", recall: "3/30", paired: "3/30" },
  {
    tool: "Absentia (paper)",
    recall: "19/30",
    paired: "17/30",
    note: "MiniMax-2.5 route-by-route scaffold, median $44/repo",
  },
];

/** The arms of our run, in the order they are reported. */
export const ARMS: { id: string; label: string; context: string }[] = [
  { id: "full-fork", label: "Unbarked: whole repo, forked", context: "whole repo" },
  { id: "full-single", label: "Whole repo, one request", context: "whole repo" },
  { id: "rag-fork", label: "Retrieved context, forked", context: "128K" },
  { id: "tool-fork", label: "Grep-and-read agent, forked", context: "128K" },
  { id: "rag-single", label: "Retrieved context, one request", context: "128K" },
];

/** Reads src/data/summary.json at build time; null until the benchmark has run. */
export function readSummary(): Summary | null {
  try {
    const raw = fs.readFileSync(path.join(process.cwd(), "src", "data", "summary.json"), "utf8");
    const parsed = JSON.parse(raw) as Summary;
    return parsed && typeof parsed === "object" && parsed.arms ? parsed : null;
  } catch {
    return null;
  }
}
