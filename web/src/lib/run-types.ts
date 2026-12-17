// Mirrors unbarked/models.py (RunResult and friends) and the worker's event stream.

export type Evidence = {
  file: string;
  quote: string;
  line_start: number | null;
  line_end: number | null;
  verified: boolean;
};

export type GuardDef = {
  name: string;
  kind: "decorator" | "dependency" | "middleware" | "base_class" | "helper" | "policy" | "other";
  enforces: string;
  evidence: Evidence[];
};

export type AuthModel = {
  principals: string[];
  roles: string[];
  ownership: string;
  guards: GuardDef[];
  /** full runs carry the lists; compacted runs carry counts */
  route_files: string[] | number;
  route_patterns: unknown[] | number;
  notes?: string;
};

export type Route = { id: string; method: string | null; path: string | null; file: string; line: number; decl?: string };

export type VerdictStatus = "cleared" | "flagged" | "unsure";

export type Verdict = {
  route_id: string;
  status: VerdictStatus;
  invariant?: string;
  violation?: string | null;
  request_shape?: string | null;
  evidence?: Evidence[];
  enforcement?: Evidence[];
  siblings?: string[];
};

export type Finding = {
  id: string;
  route_ids: string[];
  title: string;
  cwe: string;
  claim: string;
  request_shape: string;
  evidence: Evidence[];
  refuted: boolean;
  refute_note: string;
  p_vuln: number | null;
  severity: number | null;
  rank: number | null;
};

export type CallLog = {
  label: string;
  model: string;
  response_id?: string | null;
  input_tokens: number;
  cached_tokens: number;
  output_tokens: number;
  reasoning_tokens: number;
  latency_s: number;
  cost_usd: number;
  ok: boolean;
  error: string | null;
};

export type Ledger = { total: number; cleared: number; flagged: number; unsure: number; missing: number };

export type PackStats = {
  repo?: string;
  commit?: string;
  tier?: number;
  files?: number;
  total_tokens?: number;
  dropped?: Record<string, number>;
  over_budget?: boolean;
  unmatched_files?: string[];
};

export type ForkSummary = { k: number; routes: number; cleared: number; flagged: number; unsure: number };

export type RunResult = {
  run_id: string;
  arm: string;
  repo: string;
  commit: string;
  pack: PackStats;
  auth_model: AuthModel | null;
  routes: Route[];
  verdicts: Verdict[];
  findings: Finding[];
  ledger: Ledger;
  calls: CallLog[];
  cost_usd: number;
  wall_s: number;
  status: "ok" | "partial" | "error";
  error: string | null;
  /** added by sync-results for the main arm, when the fork batches can be reconstructed */
  forks?: ForkSummary[] | null;
};

export type EventKind =
  | "pack"
  | "scout"
  | "inventory"
  | "fork_start"
  | "fork_done"
  | "refute"
  | "verify"
  | "snap"
  | "finding"
  | "done"
  | "error";

export type RunEvent = { kind: EventKind; data: Record<string, unknown>; t: number };

export type CaseFacts = {
  id: string;
  repo: string;
  language: string;
  framework: string;
  vulnerable_commit: string;
  fixed_commit: string;
  advisory_url: string;
  fix_url: string;
  affected_routes: string[];
  root_files: string[];
  expected_cwes: string[];
  ghsa: string;
  code_tokens: number | null;
  dev: boolean;
};

export type CaseScore = {
  detected: boolean;
  paired: boolean;
  in_window: boolean;
  n_findings: number;
  true_rank: number | null;
  matched_finding_ids: string[];
  cost_usd: number;
  wall_s: number;
};

export type DataIndex = {
  source: "results" | "fixtures";
  summary: boolean;
  scores: boolean;
  runs: Record<string, Record<string, string[]>>;
};
