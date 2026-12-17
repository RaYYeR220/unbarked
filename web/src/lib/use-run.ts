"use client";

import { useCallback, useEffect, useReducer, useRef, useState } from "react";
import { replayEvents } from "../../scripts/lib/runs.mjs";
import type { Ledger, RunEvent, RunResult } from "./run-types";

export const WORKER = (process.env.NEXT_PUBLIC_WORKER_URL ?? "").replace(/\/$/, "");

export type ForkState = {
  k: number;
  status: "running" | "done" | "failed";
  routes: number | null;
  verdicts: number | null;
  flagged: number | null;
  cached: number | null;
  input: number | null;
  latency: number | null;
  error: string | null;
};

export type StreamFinding = { id: string; rank: number | null; title: string; p_vuln: number | null; route_ids: string[] };

export type Stage = "connecting" | "read" | "scout" | "forks" | "refute" | "rank" | "done" | "error";

export type RunState = {
  stage: Stage;
  started: number | null;
  last: number | null;
  pack: Record<string, unknown> | null;
  scout: { principals: string[]; roles: string[]; guards: string[] } | null;
  inventory: { routes: number; files: number; unmatched?: number } | null;
  forkN: number | null;
  forks: Record<number, ForkState>;
  verify: { findings: number; verified: number } | null;
  refute: { ok: boolean; refuted?: number; kept?: number; error?: string } | null;
  snaps: Record<string, number>;
  findings: StreamFinding[];
  done: { status: string; error?: string | null; ledger?: Ledger; cost_usd?: number; replay?: boolean } | null;
  error: string | null;
};

const initial: RunState = {
  stage: "connecting",
  started: null,
  last: null,
  pack: null,
  scout: null,
  inventory: null,
  forkN: null,
  forks: {},
  verify: null,
  refute: null,
  snaps: {},
  findings: [],
  done: null,
  error: null,
};

const n = (v: unknown) => (typeof v === "number" && Number.isFinite(v) ? v : null);

function reduce(s: RunState, e: RunEvent | { kind: "fail"; message: string }): RunState {
  if (e.kind === "fail") return { ...s, stage: "error", error: e.message };
  const d = e.data ?? {};
  const base = { ...s, started: s.started ?? e.t, last: e.t };
  switch (e.kind) {
    case "pack":
      return { ...base, stage: "scout", pack: d };
    case "scout":
      return {
        ...base,
        stage: "scout",
        scout: {
          principals: (d.principals as string[]) ?? [],
          roles: (d.roles as string[]) ?? [],
          guards: (d.guards as string[]) ?? [],
        },
      };
    case "inventory":
      return { ...base, stage: "forks", inventory: { routes: n(d.routes) ?? 0, files: n(d.files) ?? 0, unmatched: n(d.unmatched) ?? 0 } };
    case "fork_start": {
      const k = n(d.k) ?? 0;
      const routes = Array.isArray(d.route_ids) && d.route_ids.length ? d.route_ids.length : n(d.routes);
      const prev = s.forks[k];
      return {
        ...base,
        stage: "forks",
        forkN: n(d.n) ?? s.forkN,
        forks: {
          ...s.forks,
          [k]: {
            k,
            status: prev?.status === "done" ? "done" : "running",
            routes,
            verdicts: prev?.verdicts ?? null,
            flagged: prev?.flagged ?? null,
            cached: prev?.cached ?? null,
            input: prev?.input ?? null,
            latency: prev?.latency ?? null,
            error: null,
          },
        },
      };
    }
    case "fork_done": {
      const k = n(d.k) ?? 0;
      const prev = s.forks[k];
      return {
        ...base,
        stage: "forks",
        forkN: n(d.n) ?? s.forkN,
        forks: {
          ...s.forks,
          [k]: {
            k,
            status: d.ok === false ? "failed" : "done",
            routes: prev?.routes ?? null,
            verdicts: n(d.verdicts) ?? prev?.verdicts ?? null,
            flagged: n(d.flagged) ?? prev?.flagged ?? null,
            cached: n(d.cached_tokens),
            input: n(d.input_tokens),
            latency: n(d.latency_s),
            error: typeof d.error === "string" ? d.error : null,
          },
        },
      };
    }
    case "verify":
      return { ...base, stage: "refute", verify: { findings: n(d.findings) ?? 0, verified: n(d.verified) ?? 0 } };
    case "refute":
      return {
        ...base,
        stage: "rank",
        refute: {
          ok: d.ok !== false,
          refuted: n(d.refuted) ?? undefined,
          kept: n(d.kept) ?? undefined,
          error: typeof d.error === "string" ? d.error : undefined,
        },
      };
    case "snap":
      return typeof d.finding === "string" && n(d.p_vuln) !== null
        ? { ...base, stage: "rank", snaps: { ...s.snaps, [d.finding]: n(d.p_vuln)! } }
        : base;
    case "finding": {
      const f: StreamFinding = {
        id: String(d.id),
        rank: n(d.rank),
        title: String(d.title ?? ""),
        p_vuln: n(d.p_vuln),
        route_ids: (d.route_ids as string[]) ?? [],
      };
      return { ...base, stage: "rank", findings: [...s.findings.filter((x) => x.id !== f.id), f] };
    }
    case "done":
      return {
        ...base,
        stage: d.status === "error" ? "error" : "done",
        done: {
          status: String(d.status ?? "ok"),
          error: (d.error as string | null) ?? null,
          ledger: d.ledger as Ledger | undefined,
          cost_usd: n(d.cost_usd) ?? undefined,
          replay: Boolean(d.replay),
        },
        error: d.status === "error" ? String(d.error ?? "the run failed") : s.error,
      };
    case "error":
      return { ...base, stage: "error", error: String(d.error ?? "the run failed") };
    default:
      return base;
  }
}

/** Pause before showing each event when playing back a stored run. */
const PACE: Partial<Record<RunEvent["kind"], number>> = {
  pack: 450,
  scout: 750,
  inventory: 450,
  fork_start: 45,
  fork_done: 140,
  verify: 550,
  refute: 650,
  snap: 55,
  finding: 85,
  done: 300,
};

export type RunSource = "worker" | "static";

/** Streams one run. Mount it with key={id}: the state belongs to a single run. */
export function useRun(id: string) {
  const replay = id.startsWith("bench-");
  const [state, dispatch] = useReducer(reduce, initial);
  const [result, setResult] = useState<RunResult | null>(null);
  const [info, setInfo] = useState<{ private: boolean; source: RunSource | null; fixture: boolean }>({
    private: false,
    source: null,
    fixture: false,
  });
  const [skipped, setSkipped] = useState(false);
  const flushRef = useRef<(() => void) | null>(null);

  const skip = useCallback(() => {
    setSkipped(true);
    flushRef.current?.();
  }, []);

  useEffect(() => {
    let alive = true;
    let es: EventSource | null = null;
    let gotResult = false;
    let fast = false;
    const queue: RunEvent[] = [];
    let timer: ReturnType<typeof setTimeout> | null = null;

    const drain = () => {
      timer = null;
      if (!alive) return;
      while (queue.length) {
        dispatch(queue.shift()!);
        if (replay && !fast && queue.length) {
          timer = setTimeout(drain, PACE[queue[0].kind] ?? 80);
          return;
        }
      }
    };
    flushRef.current = () => {
      fast = true;
      if (timer) clearTimeout(timer);
      drain();
    };
    const enqueue = (ev: RunEvent) => {
      queue.push(ev);
      if (!replay || fast) return drain();
      if (!timer) timer = setTimeout(drain, PACE[ev.kind] ?? 80);
    };
    const keep = (r: RunResult) => {
      gotResult = true;
      if (alive) setResult(r);
    };
    const fail = (message: string) => {
      if (alive) dispatch({ kind: "fail", message });
    };

    async function fromStatic() {
      const caseId = id.slice("bench-".length);
      const r = await fetch(`/data/runs/full-fork/${encodeURIComponent(caseId)}/vuln.json`);
      if (!r.ok) return fail("No stored run for this case yet. The benchmark is still running.");
      const run = (await r.json()) as RunResult;
      const idx = (await fetch("/data/index.json")
        .then((x) => (x.ok ? x.json() : null))
        .catch(() => null)) as { source?: string } | null;
      if (!alive) return;
      setInfo({ private: false, source: "static", fixture: idx?.source === "fixtures" });
      keep(run);
      for (const ev of replayEvents(run, Date.now() / 1000) as RunEvent[]) enqueue(ev);
    }

    async function fromWorker() {
      const url = `${WORKER}/runs/${encodeURIComponent(id)}`;
      const r = await fetch(url);
      if (r.status === 404) return fail("This run does not exist, or it has expired.");
      if (!r.ok) throw new Error(`worker ${r.status}`);
      const m = (await r.json()) as { private: boolean; status: string; error: string | null; result: RunResult | null };
      if (!alive) return;
      setInfo({ private: m.private, source: "worker", fixture: false });
      if (m.result) keep(m.result);
      es = new EventSource(`${url}/events`);
      es.onmessage = (msg) => {
        let ev: RunEvent;
        try {
          ev = JSON.parse(msg.data) as RunEvent;
        } catch {
          return;
        }
        enqueue(ev);
        if (ev.kind === "done" || ev.kind === "error") {
          es?.close();
          es = null;
          if (!gotResult) {
            fetch(url)
              .then((x) => (x.ok ? x.json() : null))
              .then((x) => x?.result && keep(x.result as RunResult))
              .catch(() => undefined);
          }
        }
      };
      es.onerror = () => {
        // EventSource reconnects by itself; only a closed stream is final
        if (es && es.readyState === EventSource.CLOSED) fail("Lost the connection to the worker.");
      };
    }

    (async () => {
      try {
        if (WORKER) await fromWorker();
        else if (replay) await fromStatic();
        else fail("Live runs are not available on this deployment yet. Benchmark replays are.");
      } catch {
        if (replay) {
          // the worker is unreachable: play the copy shipped with the site
          try {
            await fromStatic();
            return;
          } catch {
            /* fall through */
          }
        }
        fail("Could not reach the worker.");
      }
    })();

    return () => {
      alive = false;
      flushRef.current = null;
      es?.close();
      if (timer) clearTimeout(timer);
    };
  }, [id, replay]);

  return { state, result, replay, private: info.private, source: info.source, fixture: info.fixture, skipped, skip };
}
