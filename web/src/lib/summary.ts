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

/**
 * Reads the scored summary at build time: public/data/summary.json (synced from ../results by
 * `npm run prebuild`), else src/data/summary.json. Null until the benchmark has been scored.
 */
export function readSummary(): Summary | null {
  const ok = (v: unknown): v is Summary => Boolean(v && typeof v === "object" && (v as Summary).arms);
  try {
    const v = JSON.parse(fs.readFileSync(path.join(process.cwd(), "public", "data", "summary.json"), "utf8"));
    if (ok(v)) return v;
  } catch {
    // not synced yet
  }
  try {
    const v = JSON.parse(fs.readFileSync(path.join(process.cwd(), "src", "data", "summary.json"), "utf8"));
    if (ok(v)) return v;
  } catch {
    // not there either
  }
  return null;
}
