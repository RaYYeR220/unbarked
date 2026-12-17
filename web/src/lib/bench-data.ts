import fs from "node:fs";
import path from "node:path";
import casesJson from "@/data/cases.json";
import type { CaseFacts, CaseScore, DataIndex, RunResult } from "./run-types";
import { readSummary, type Summary } from "./summary";

const DATA = path.join(process.cwd(), "public", "data");

function readJson<T>(rel: string): T | null {
  try {
    return JSON.parse(fs.readFileSync(path.join(DATA, rel), "utf8")) as T;
  } catch {
    return null;
  }
}

export const cases = casesJson as CaseFacts[];
export const caseById = (id: string) => cases.find((c) => c.id === id) ?? null;

export const MAIN_ARM = "full-fork";

export function loadIndex(): DataIndex {
  return readJson<DataIndex>("index.json") ?? { source: "results", summary: false, scores: false, runs: {} };
}

export function loadRun(arm: string, caseId: string, kind: "vuln" | "fixed"): RunResult | null {
  if (!/^[a-z0-9-]+$/i.test(arm) || !/^[A-Za-z0-9-]+$/.test(caseId)) return null;
  return readJson<RunResult>(`runs/${arm}/${caseId}/${kind}.json`);
}

export type Outcome = "found" | "missed" | "out_of_window" | "not_scored" | "pending";

export const OUTCOME_LABEL: Record<Outcome, string> = {
  found: "Found",
  missed: "Missed",
  out_of_window: "Out of window",
  not_scored: "Run, not scored",
  pending: "Pending",
};

/** Per-case result for one arm: from the scored summary when it exists, else from what has run. */
export function outcomeFor(
  caseId: string,
  arm: string,
  summary: Summary | null,
  index: DataIndex,
): { outcome: Outcome; score: CaseScore | null } {
  const sc = (summary?.arms?.[arm] as { cases?: Record<string, CaseScore | null> } | undefined)?.cases?.[caseId] ?? null;
  if (sc) return { outcome: !sc.in_window ? "out_of_window" : sc.detected ? "found" : "missed", score: sc };
  const kinds = index.runs[caseId]?.[arm] ?? [];
  if (!kinds.includes("vuln")) return { outcome: "pending", score: null };
  const run = loadRun(arm, caseId, "vuln");
  if (run?.error === "out_of_window") return { outcome: "out_of_window", score: null };
  return { outcome: "not_scored", score: null };
}

export { readSummary };
export type { Summary };
