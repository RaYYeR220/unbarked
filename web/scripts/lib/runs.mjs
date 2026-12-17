// Shared by sync-results.mjs and mock-worker.mjs: compacting stored runs and synthesizing their event stream.

const MAX_PER_BATCH = 30;

/** The engine's batch_routes: group by file (sorted), at most 30 routes per fork, a file split only if it alone is larger. */
export function batchRoutes(routes, maxPerBatch = MAX_PER_BATCH) {
  const byFile = new Map();
  for (const r of routes) {
    if (!byFile.has(r.file)) byFile.set(r.file, []);
    byFile.get(r.file).push(r);
  }
  const batches = [];
  let cur = [];
  for (const file of [...byFile.keys()].sort()) {
    const rs = byFile.get(file);
    if (rs.length > maxPerBatch) {
      if (cur.length) {
        batches.push(cur);
        cur = [];
      }
      for (let i = 0; i < rs.length; i += maxPerBatch) batches.push(rs.slice(i, i + maxPerBatch));
      continue;
    }
    if (cur.length + rs.length > maxPerBatch) {
      batches.push(cur);
      cur = [];
    }
    cur.push(...rs);
  }
  if (cur.length) batches.push(cur);
  return batches;
}

/** Fork calls in fork order ("fork-1", "fork-2", ...). */
export function forkCalls(run) {
  return run.calls
    .filter((c) => /^fork-\d+$/.test(c.label))
    .sort((a, b) => Number(a.label.slice(5)) - Number(b.label.slice(5)));
}

/**
 * Per-fork route counts and verdicts, reconstructed with the engine's batching. Only returned when the
 * reconstruction lines up with the forks the run actually made (no retries, no split batches).
 */
export function forkSummaries(run) {
  const calls = forkCalls(run);
  if (!calls.length || !run.verdicts?.length) return null;
  const batches = batchRoutes(run.routes);
  if (batches.length !== calls.length) return null;
  const status = new Map(run.verdicts.map((v) => [v.route_id, v.status]));
  return batches.map((b, i) => {
    const s = { k: i + 1, routes: b.length, cleared: 0, flagged: 0, unsure: 0 };
    for (const r of b) {
      const st = status.get(r.id);
      if (st === "cleared" || st === "flagged" || st === "unsure") s[st] += 1;
    }
    return s;
  });
}

const stripCall = (c) => {
  const out = { ...c };
  delete out.response_id; // conversation handles stay private
  return out;
};

/**
 * A stored run, compacted for the static site. The main arm keeps its whole coverage ledger
 * (routes and verdict statuses); other arms keep findings, their routes and the ledger counts.
 */
export function compactRun(run, { full }) {
  const referenced = new Set(run.findings.flatMap((f) => f.route_ids));
  const routes = run.routes
    .filter((r) => full || referenced.has(r.id))
    .map((r) => ({ ...r, decl: r.path ? undefined : (r.decl ?? "").trim().slice(0, 140) }));
  const am = run.auth_model
    ? {
        principals: run.auth_model.principals,
        roles: run.auth_model.roles,
        ownership: run.auth_model.ownership,
        guards: run.auth_model.guards,
        route_files: run.auth_model.route_files?.length ?? 0,
        route_patterns: run.auth_model.route_patterns?.length ?? 0,
      }
    : null;
  return {
    run_id: run.run_id,
    arm: run.arm,
    repo: run.repo,
    commit: run.commit,
    pack: run.pack,
    auth_model: full ? am : null,
    routes,
    verdicts: full ? run.verdicts.map((v) => ({ route_id: v.route_id, status: v.status })) : [],
    findings: run.findings,
    ledger: run.ledger,
    calls: run.calls.map(stripCall),
    cost_usd: run.cost_usd,
    wall_s: run.wall_s,
    status: run.status,
    error: run.error,
    forks: full ? forkSummaries(run) : null,
  };
}

/** The worker's replay_events, plus fork_start and per-fork counts when they can be reconstructed. */
export function replayEvents(run, t = Date.now() / 1000) {
  const ev = [{ kind: "pack", data: run.pack, t }];
  if (run.auth_model) {
    ev.push({
      kind: "scout",
      data: { principals: run.auth_model.principals, roles: run.auth_model.roles, guards: run.auth_model.guards.map((g) => g.name) },
      t,
    });
  }
  ev.push({ kind: "inventory", data: { routes: run.routes.length, files: new Set(run.routes.map((r) => r.file)).size }, t });
  const calls = forkCalls(run);
  const sums = run.forks ?? forkSummaries(run);
  calls.forEach((c, i) => {
    const s = sums?.[i];
    ev.push({ kind: "fork_start", data: { k: i + 1, n: calls.length, routes: s?.routes ?? null }, t });
  });
  calls.forEach((c, i) => {
    const s = sums?.[i];
    ev.push({
      kind: "fork_done",
      data: {
        k: i + 1,
        n: calls.length,
        ok: c.ok,
        latency_s: c.latency_s,
        cached_tokens: c.cached_tokens,
        input_tokens: c.input_tokens,
        ...(s ? { verdicts: s.cleared + s.flagged + s.unsure, flagged: s.flagged } : {}),
      },
      t,
    });
  });
  ev.push({
    kind: "verify",
    data: { findings: run.findings.length, verified: run.findings.filter((f) => f.evidence.some((e) => e.verified)).length },
    t,
  });
  ev.push({
    kind: "refute",
    data: { ok: true, refuted: run.findings.filter((f) => f.refuted).length, kept: run.findings.filter((f) => !f.refuted).length },
    t,
  });
  for (const f of run.findings) if (!f.refuted && f.p_vuln != null) ev.push({ kind: "snap", data: { finding: f.id, p_vuln: f.p_vuln }, t });
  for (const f of run.findings) {
    if (!f.refuted) ev.push({ kind: "finding", data: { id: f.id, rank: f.rank, title: f.title, p_vuln: f.p_vuln, route_ids: f.route_ids }, t });
  }
  ev.push({ kind: "done", data: { status: run.status, error: run.error, ledger: run.ledger, cost_usd: run.cost_usd, replay: true }, t });
  return ev;
}
