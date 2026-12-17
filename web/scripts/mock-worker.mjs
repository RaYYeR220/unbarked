// A local stand-in for the worker API (worker/app.py) that replays stored runs from .fixtures/.
//
//   node scripts/mock-worker.mjs [port]      then NEXT_PUBLIC_WORKER_URL=http://localhost:8787
//
// POST /runs {case_id} returns the stored run as bench-<case>; POST /runs {github_url} starts a
// "live" run that streams a stored run's events with realistic pacing.

import crypto from "node:crypto";
import fs from "node:fs";
import http from "node:http";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { batchRoutes, forkCalls, replayEvents } from "./lib/runs.mjs";

const WEB = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const PORT = Number(process.argv[2] ?? 8787);
const GH = /^https:\/\/github\.com\/([A-Za-z0-9_.-]+)\/([A-Za-z0-9_.-]+?)(?:\.git)?(?:@([A-Za-z0-9_./-]+))?$/;

const fixtures = new Map();
for (const f of fs.existsSync(path.join(WEB, ".fixtures")) ? fs.readdirSync(path.join(WEB, ".fixtures")) : []) {
  const m = f.match(/^full-(.+)-vuln\.json$/);
  if (m) fixtures.set(m[1], JSON.parse(fs.readFileSync(path.join(WEB, ".fixtures", f), "utf8")));
}

/** jobs: run_id -> { status, private, events, result, error, listeners } */
const jobs = new Map();

const benchJob = (caseId) => {
  const id = `bench-${caseId}`;
  if (!jobs.has(id)) {
    const run = fixtures.get(caseId);
    if (!run) return null;
    jobs.set(id, { run_id: id, status: "done", private: false, events: replayEvents(run), result: run, error: null, listeners: new Set() });
  }
  return jobs.get(id);
};

function push(job, ev) {
  job.events.push(ev);
  for (const l of job.listeners) l();
}

/** Stream a stored run as if it were happening now, compressed to about half a minute. */
function startLive(job, run) {
  const now = () => Date.now() / 1000;
  const at = (s, fn) => setTimeout(fn, s * 1000);
  job.status = "running";
  const calls = forkCalls(run);
  const batches = batchRoutes(run.routes);
  const n = calls.length;
  const status = new Map(run.verdicts.map((v) => [v.route_id, v.status]));
  at(0.4, () => push(job, { kind: "pack", data: run.pack, t: now() }));
  at(4.5, () =>
    push(job, {
      kind: "scout",
      data: {
        principals: run.auth_model?.principals ?? [],
        roles: run.auth_model?.roles ?? [],
        guards: run.auth_model?.guards.map((g) => g.name) ?? [],
        patterns: run.auth_model?.route_patterns.length ?? 0,
        route_files: run.auth_model?.route_files.length ?? 0,
      },
      t: now(),
    }),
  );
  at(5.2, () => push(job, { kind: "inventory", data: { routes: run.routes.length, files: new Set(run.routes.map((r) => r.file)).size, unmatched: 0 }, t: now() }));
  let t = 5.6;
  let end = t;
  calls.forEach((c, i) => {
    const k = i + 1;
    const lane = i % 8; // eight forks in flight
    const start = t + Math.floor(i / 8) * 7 + lane * 0.18;
    const done = start + 4 + (c.latency_s / 120) * 3 + (k % 3) * 0.7;
    end = Math.max(end, done);
    const b = batches.length === n ? batches[i] : null;
    const ids = b ? b.map((r) => r.id) : [];
    at(start, () => push(job, { kind: "fork_start", data: { k, n, route_ids: ids, unmatched_files: [] }, t: now() }));
    at(done, () =>
      push(job, {
        kind: "fork_done",
        data: {
          k,
          ok: c.ok,
          verdicts: b ? b.filter((r) => status.has(r.id)).length : undefined,
          flagged: b ? b.filter((r) => status.get(r.id) === "flagged").length : undefined,
          cached_tokens: c.cached_tokens,
          input_tokens: c.input_tokens,
          latency_s: c.latency_s,
        },
        t: now(),
      }),
    );
  });
  t = end + 0.6;
  at(t, () =>
    push(job, {
      kind: "verify",
      data: { findings: run.findings.length, verified: run.findings.filter((f) => f.evidence.some((e) => e.verified)).length },
      t: now(),
    }),
  );
  t += 4;
  at(t, () =>
    push(job, { kind: "refute", data: { ok: true, refuted: run.findings.filter((f) => f.refuted).length, kept: run.findings.filter((f) => !f.refuted).length }, t: now() }),
  );
  const kept = run.findings.filter((f) => !f.refuted);
  kept.forEach((f, i) => at(t + 0.5 + i * 0.25, () => push(job, { kind: "snap", data: { finding: f.id, p_vuln: f.p_vuln }, t: now() })));
  t += 0.8 + kept.length * 0.25;
  kept.forEach((f, i) =>
    at(t + i * 0.12, () => push(job, { kind: "finding", data: { id: f.id, rank: f.rank, title: f.title, p_vuln: f.p_vuln, route_ids: f.route_ids }, t: now() })),
  );
  t += kept.length * 0.12 + 0.5;
  at(t, () => {
    job.result = run;
    job.status = "done";
    push(job, { kind: "done", data: { status: run.status, error: run.error, ledger: run.ledger, cost_usd: run.cost_usd }, t: now() });
  });
}

const send = (res, code, body) => {
  res.writeHead(code, { "content-type": "application/json", "access-control-allow-origin": "*" });
  res.end(JSON.stringify(body));
};

const server = http.createServer((req, res) => {
  const url = new URL(req.url, `http://localhost:${PORT}`);
  if (req.method === "OPTIONS") {
    res.writeHead(204, {
      "access-control-allow-origin": "*",
      "access-control-allow-methods": "GET, POST",
      "access-control-allow-headers": "content-type",
    });
    return res.end();
  }
  if (req.method === "GET" && url.pathname === "/health") return send(res, 200, { ok: true, queued: 0 });
  if (req.method === "GET" && url.pathname === "/cases") {
    return send(res, 200, [...fixtures.keys()].sort().map((c) => ({ case_id: c, run_id: `bench-${c}` })));
  }
  if (req.method === "POST" && url.pathname === "/runs") {
    let raw = "";
    req.on("data", (d) => (raw += d));
    req.on("end", () => {
      let body = {};
      try {
        body = JSON.parse(raw || "{}");
      } catch {
        return send(res, 400, { detail: "invalid JSON" });
      }
      if (body.case_id) {
        const job = benchJob(body.case_id);
        return job ? send(res, 200, { run_id: job.run_id, private: false }) : send(res, 404, { detail: "no stored run for this case yet" });
      }
      const m = typeof body.github_url === "string" ? body.github_url.trim().match(GH) : null;
      if (!m) return send(res, 400, { detail: "expected https://github.com/<owner>/<repo>[@ref]" });
      const wanted = `https://github.com/${m[1]}/${m[2]}`.toLowerCase();
      const run = [...fixtures.values()].find((r) => r.repo.toLowerCase() === wanted) ?? fixtures.get("payload-puck-ghsa-65w6-pf7x-5g85") ?? [...fixtures.values()][0];
      if (!run) return send(res, 503, { detail: "no fixtures to replay" });
      const id = crypto.randomBytes(16).toString("hex");
      const job = { run_id: id, status: "queued", private: true, events: [], result: null, error: null, listeners: new Set() };
      jobs.set(id, job);
      startLive(job, run);
      return send(res, 200, { run_id: id, private: true, position: 1 });
    });
    return;
  }
  const m = url.pathname.match(/^\/runs\/([A-Za-z0-9_.-]+)(\/events)?$/);
  if (req.method === "GET" && m) {
    const id = m[1];
    const job = id.startsWith("bench-") ? benchJob(id.slice(6)) : jobs.get(id);
    if (!job) return send(res, 404, { detail: "unknown run" });
    if (!m[2]) {
      return send(res, 200, { run_id: job.run_id, status: job.status, private: job.private, error: job.error, events: job.events.length, result: job.result });
    }
    res.writeHead(200, { "content-type": "text/event-stream", "cache-control": "no-cache", "access-control-allow-origin": "*" });
    let i = 0;
    const flush = () => {
      while (i < job.events.length) res.write(`data: ${JSON.stringify(job.events[i++])}\n\n`);
      if (job.status === "done" || job.status === "error") {
        job.listeners.delete(flush);
        clearInterval(keep);
        res.end();
      }
    };
    const keep = setInterval(() => res.write(": keepalive\n\n"), 15000);
    job.listeners.add(flush);
    req.on("close", () => {
      job.listeners.delete(flush);
      clearInterval(keep);
    });
    return flush();
  }
  send(res, 404, { detail: "not found" });
});

server.listen(PORT, () => console.log(`mock worker on http://localhost:${PORT} with ${fixtures.size} stored runs`));
