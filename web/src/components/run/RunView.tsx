"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import casesJson from "@/data/cases.json";
import type { CaseFacts, Ledger, RunResult } from "@/lib/run-types";
import { WORKER, useRun, type ForkState, type RunState } from "@/lib/use-run";
import { commitUrl, duration, num, pct, plural, repoName, shortSha, tokens, usd } from "@/lib/format";
import { FindingList } from "./FindingList";
import { RunReport } from "./RunReport";
import a from "@/components/app/app.module.css";
import s from "./RunView.module.css";

const cases = casesJson as CaseFacts[];

const STAGES = [
  { id: "read", label: "Read" },
  { id: "scout", label: "Scout" },
  { id: "forks", label: "Forks" },
  { id: "refute", label: "Refute" },
  { id: "rank", label: "Rank" },
] as const;

const ORDER = ["connecting", "read", "scout", "forks", "refute", "rank", "done"];

function stageState(st: RunState, id: (typeof STAGES)[number]["id"]): "done" | "active" | "todo" {
  const finished = st.stage === "done";
  const reached = {
    read: Boolean(st.pack),
    scout: Boolean(st.inventory),
    forks: Boolean(st.verify) || Boolean(st.refute),
    refute: Boolean(st.refute),
    rank: finished,
  }[id];
  if (reached) return "done";
  const cur = st.stage === "error" ? null : st.stage === "connecting" ? "read" : st.stage;
  if (cur === id) return "active";
  if (cur && ORDER.indexOf(cur) > ORDER.indexOf(id)) return "done";
  return "todo";
}

function forkTotals(forks: Record<number, ForkState>) {
  const list = Object.values(forks);
  return {
    done: list.filter((f) => f.status !== "running").length,
    failed: list.filter((f) => f.status === "failed").length,
    judged: list.reduce((x, f) => x + (f.verdicts ?? 0), 0),
    flagged: list.reduce((x, f) => x + (f.flagged ?? 0), 0),
    hasCounts: list.some((f) => f.verdicts !== null),
    cached: list.reduce((x, f) => x + (f.cached ?? 0), 0),
    input: list.reduce((x, f) => x + (f.input ?? 0), 0),
  };
}

function Elapsed({ since, until }: { since: number | null; until: number | null }) {
  const [now, setNow] = useState(() => Date.now() / 1000);
  useEffect(() => {
    if (until) return;
    const t = setInterval(() => setNow(Date.now() / 1000), 1000);
    return () => clearInterval(t);
  }, [until]);
  if (!since) return null;
  return <span className="tnum">{duration((until ?? now) - since)}</span>;
}

function StageRail({ st, result }: { st: RunState; result: RunResult | null }) {
  const t = forkTotals(st.forks);
  const n = st.forkN ?? Object.keys(st.forks).length;
  const pack = (st.pack ?? result?.pack ?? {}) as { total_tokens?: number; files?: number };
  const kept = st.refute?.kept ?? result?.findings.filter((f) => !f.refuted).length;
  const ranked = Object.keys(st.snaps).length || st.findings.filter((f) => f.p_vuln !== null).length;
  const metric: Record<(typeof STAGES)[number]["id"], string> = {
    read: pack.total_tokens ? `${num(pack.total_tokens)} tokens · ${num(pack.files ?? 0)} files` : "Packing the repository",
    scout: st.scout
      ? `${plural(st.scout.guards.length, "guard")} · ${st.inventory ? plural(st.inventory.routes, "route") : "mapping routes"}`
      : "Mapping the authorization model",
    forks: n ? `${t.done}/${n} forks${t.failed ? ` · ${t.failed} failed` : ""}` : "Waiting for the route inventory",
    refute: st.refute
      ? st.refute.ok
        ? `${st.refute.kept ?? 0} kept · ${st.refute.refuted ?? 0} refuted`
        : "Refute pass failed"
      : st.verify
        ? `${st.verify.verified}/${st.verify.findings} with verified quotes`
        : "Looking for blocking checks",
    rank: st.stage === "done" ? `${kept ?? 0} ranked by Snap` : ranked ? `${ranked} scored by Snap` : "Calibrated probability per finding",
  };
  return (
    <ol className={s.rail}>
      {STAGES.map((stg, i) => {
        const state = st.stage === "error" && stageState(st, stg.id) !== "done" ? "todo" : stageState(st, stg.id);
        return (
          <li key={stg.id} className={s.stage} data-state={state}>
            <span className={s.stageBar} aria-hidden="true" />
            <span className={s.stageHead}>
              <span className={`${s.stageNum} mono`}>{i + 1}</span>
              {stg.label}
            </span>
            <span className={s.stageMetric}>{metric[stg.id]}</span>
          </li>
        );
      })}
    </ol>
  );
}

function ForkGrid({ st, result }: { st: RunState; result: RunResult | null }) {
  const n = st.forkN ?? Object.keys(st.forks).length;
  if (!n) {
    return <p className={a.empty}>Forks start once the scout has listed every route. Each one inherits the scout’s whole context.</p>;
  }
  const sums = result?.forks ?? null;
  return (
    <ol className={s.forks}>
      {Array.from({ length: n }, (_, i) => {
        const k = i + 1;
        const f = st.forks[k];
        const sum = sums?.[i];
        const share = f?.input ? (f.cached ?? 0) / f.input : null;
        const status: ForkState["status"] | "queued" = f?.status ?? "queued";
        const routes = f?.routes ?? sum?.routes ?? null;
        const flagged = f?.flagged ?? sum?.flagged ?? null;
        const verdicts = f?.verdicts ?? (sum ? sum.cleared + sum.flagged + sum.unsure : null);
        return (
          <li key={k} className={s.fork} data-status={status}>
            <span className={s.forkHead}>
              <span className="mono">Fork {String(k).padStart(2, "0")}</span>
              <span className={s.forkStatus}>{status === "running" ? "reading" : status}</span>
            </span>
            <span className={s.forkBody}>
              {verdicts !== null ? (
                <>
                  <span className="tnum">
                    {verdicts}
                    {routes ? `/${routes}` : ""} judged
                  </span>
                  <span className={`tnum ${flagged ? s.forkFlag : ""}`}>{flagged ?? 0} flagged</span>
                </>
              ) : routes ? (
                <span className="tnum">{plural(routes, "route")}</span>
              ) : f?.latency ? (
                <span className="tnum">{duration(f.latency)}</span>
              ) : (
                <span className={s.forkDim}>{f ? "judging routes" : "queued"}</span>
              )}
            </span>
            <span className={a.bar} title={share !== null ? `${pct(share)} of input served from the prefix cache` : undefined}>
              <span className={a.barFill} style={{ width: share !== null ? `${share * 100}%` : "0%" }} />
            </span>
            <span className={s.forkCache}>{share !== null ? `${pct(share)} cached` : status === "running" ? "inheriting context" : " "}</span>
          </li>
        );
      })}
    </ol>
  );
}

function LedgerPanel({ st, result }: { st: RunState; result: RunResult | null }) {
  const ledger: Ledger | null = st.done?.ledger ?? (st.stage === "done" ? (result?.ledger ?? null) : null);
  const t = forkTotals(st.forks);
  const total = ledger?.total ?? st.inventory?.routes ?? result?.ledger.total ?? 0;
  const rows: { k: string; v: number | null; s: string }[] = ledger
    ? [
        { k: "Cleared", v: ledger.cleared, s: "cleared" },
        { k: "Flagged", v: ledger.flagged, s: "flagged" },
        { k: "Unsure", v: ledger.unsure, s: "unsure" },
        { k: "Not answered", v: ledger.missing, s: "missing" },
      ]
    : [
        { k: "Judged so far", v: t.hasCounts ? t.judged : null, s: "cleared" },
        { k: "Flagged so far", v: t.hasCounts ? t.flagged : null, s: "flagged" },
      ];
  return (
    <section className={a.panel}>
      <header className={a.panelHead}>
        <h2 className={a.panelTitle}>Coverage ledger</h2>
        <span className={a.panelNote}>every route gets a verdict</span>
      </header>
      <div className={a.panelBody}>
        <p className={s.big}>
          <span className="tnum">{total ? num(total) : "–"}</span>
          <span className={s.bigUnit}>routes</span>
        </p>
        <ul className={s.ledger}>
          {rows.map((r) => (
            <li key={r.k}>
              <span className={a.chip} data-s={r.s}>
                {r.k}
              </span>
              <span className={`${a.bar} ${r.s === "flagged" ? a.barEmber : ""}`}>
                <span className={a.barFill} style={{ width: total && r.v ? `${(r.v / total) * 100}%` : "0%" }} />
              </span>
              <span className={`${s.ledgerVal} tnum`}>{r.v === null ? "–" : num(r.v)}</span>
            </li>
          ))}
        </ul>
        {!ledger && !t.hasCounts && st.stage !== "connecting" ? <p className={s.note}>Counts arrive with each fork.</p> : null}
      </div>
    </section>
  );
}

function UsagePanel({ st, result }: { st: RunState; result: RunResult | null }) {
  const calls = result && st.stage === "done" ? result.calls : null;
  const t = forkTotals(st.forks);
  const input = calls ? calls.reduce((x, c) => x + c.input_tokens, 0) : t.input;
  const cached = calls ? calls.reduce((x, c) => x + c.cached_tokens, 0) : t.cached;
  const cost = st.done?.cost_usd ?? (calls ? result?.cost_usd : null);
  const rows: [string, string][] = [
    ["Requests", calls ? num(calls.length) : Object.keys(st.forks).length ? `${t.done} forks back` : "–"],
    ["Tokens read", input ? tokens(input) : "–"],
    ["From the prefix cache", input ? pct(cached / input) : "–"],
    ["Cost at list price", cost !== null && cost !== undefined ? usd(cost) : "–"],
  ];
  return (
    <section className={a.panel}>
      <header className={a.panelHead}>
        <h2 className={a.panelTitle}>Context</h2>
        <span className={a.panelNote}>forks reuse the scout’s read</span>
      </header>
      <dl className={s.usage}>
        {rows.map(([k, v]) => (
          <div key={k}>
            <dt>{k}</dt>
            <dd className="tnum">{v}</dd>
          </div>
        ))}
      </dl>
    </section>
  );
}

export function RunView({ id }: { id: string }) {
  const router = useRouter();
  const { state: st, result, replay, private: isPrivate, source, fixture, skipped, skip } = useRun(id);
  const caseId = replay ? id.slice("bench-".length) : null;
  const facts = caseId ? (cases.find((c) => c.id === caseId) ?? null) : null;
  const repo = result?.repo ?? (st.pack?.repo as string | undefined) ?? facts?.repo ?? "";
  const commit = result?.commit ?? (st.pack?.commit as string | undefined) ?? facts?.vulnerable_commit ?? "";
  const finished = st.stage === "done";
  const [rerun, setRerun] = useState<{ busy: boolean; error: string | null }>({ busy: false, error: null });

  async function rerunLive() {
    if (!facts || !WORKER) return;
    setRerun({ busy: true, error: null });
    try {
      const r = await fetch(`${WORKER}/runs`, {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ github_url: `${facts.repo}@${facts.vulnerable_commit}` }),
      });
      const body = (await r.json().catch(() => ({}))) as { run_id?: string; detail?: string };
      if (!r.ok || !body.run_id) throw new Error(body.detail ?? `The worker answered ${r.status}.`);
      router.push(`/run/${body.run_id}`);
    } catch (e) {
      setRerun({ busy: false, error: e instanceof Error ? e.message : "Could not start the run." });
    }
  }

  const pill = st.stage === "error" ? (
    <span className={`${a.pill} ${a.pillError}`}>
      <span className={a.pillDot} />
      Stopped
    </span>
  ) : replay ? (
    <span className={a.pill}>
      <span className={a.pillDot} />
      Replay of a stored run
    </span>
  ) : finished ? (
    <span className={a.pill}>
      <span className={a.pillDot} />
      Finished in <Elapsed since={st.started} until={st.last} />
    </span>
  ) : (
    <span className={`${a.pill} ${a.pillLive}`}>
      <span className={a.pillDot} />
      Live <Elapsed since={st.started} until={null} />
    </span>
  );

  return (
    <div className={`container-x ${a.page}`}>
      <nav className={a.crumbs} aria-label="Breadcrumb">
        <Link href="/run">Run it live</Link>
        <span className={a.crumbSep}>/</span>
        {facts ? <Link href={`/bench/${facts.id}`}>{facts.ghsa}</Link> : <span>{isPrivate ? "Private run" : "Run"}</span>}
      </nav>
      <div className={a.headRow}>
        <div>
          <h1 className={a.title}>{repo ? repoName(repo) : st.stage === "error" ? "Run unavailable" : "Connecting"}</h1>
          <p className={a.meta}>
            {commit && repo ? (
              <a className="mono" href={commitUrl(repo, commit)} target="_blank" rel="noreferrer">
                {shortSha(commit)}
              </a>
            ) : null}
            {result?.arm ? <span>{result.arm === "full-fork" ? "Whole repository, forked" : result.arm}</span> : null}
            {facts ? (
              <a href={facts.advisory_url} target="_blank" rel="noreferrer">
                {facts.ghsa}
              </a>
            ) : null}
            {finished && result ? <span>Wall time {duration(result.wall_s)}</span> : null}
          </p>
        </div>
        <div className={a.headActions}>
          {pill}
          {replay && !finished && st.stage !== "error" && !skipped ? (
            <button type="button" className={a.textBtn} onClick={skip}>
              Show the result
            </button>
          ) : null}
          {replay && facts && WORKER ? (
            <button type="button" className={a.textBtn} onClick={rerunLive} disabled={rerun.busy}>
              {rerun.busy ? "Starting" : "Re-run live"}
            </button>
          ) : null}
        </div>
      </div>

      {isPrivate ? (
        <p className={`${a.notice} ${s.topNotice}`}>
          <span className={a.noticeMark} />
          Private to this link. Results are deleted after 7 days.
        </p>
      ) : null}
      {replay && source === "static" ? (
        <p className={`${a.notice} ${fixture ? a.noticeEmber : ""} ${s.topNotice}`}>
          <span className={a.noticeMark} />
          {fixture
            ? "Local preview of a pre-benchmark spike run. Not a benchmark result."
            : "Played back from the benchmark run stored with this site."}
        </p>
      ) : null}
      {rerun.error ? (
        <p className={`${a.notice} ${a.noticeEmber} ${s.topNotice}`}>
          <span className={a.noticeMark} />
          {rerun.error}
        </p>
      ) : null}
      {st.error ? (
        <p className={`${a.notice} ${a.noticeEmber} ${s.topNotice}`}>
          <span className={a.noticeMark} />
          {st.error}
        </p>
      ) : null}

      <StageRail st={st} result={result} />

      <div className={s.grid}>
        <section className={`${a.panel} ${s.forkPanel}`}>
          <header className={a.panelHead}>
            <h2 className={a.panelTitle}>Forks</h2>
            <span className={a.panelNote}>
              {st.forkN ? `${forkTotals(st.forks).done}/${st.forkN} back · up to 30 routes each` : "each one inherits the whole repository"}
            </span>
          </header>
          <div className={a.panelBody}>
            <ForkGrid st={st} result={result} />
          </div>
        </section>
        <div className={s.side}>
          <LedgerPanel st={st} result={result} />
          <UsagePanel st={st} result={result} />
        </div>
      </div>

      <section className={`${a.panel} ${a.section}`}>
        <header className={a.panelHead}>
          <h2 className={a.panelTitle}>Findings</h2>
          <span className={a.panelNote}>ranked by Snap p(vulnerable)</span>
        </header>
        <FindingList
          repo={repo}
          commit={commit}
          findings={finished && result ? result.findings : null}
          stream={st.findings}
          snaps={st.snaps}
          routes={result?.routes}
          emptyText={
            finished
              ? "No route is weaker than its siblings in this run."
              : st.stage === "error"
                ? "The run stopped before ranking findings."
                : "Findings appear after the refute pass and Snap."
          }
        />
      </section>

      {finished && result ? <RunReport result={result} /> : null}
    </div>
  );
}
