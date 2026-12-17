"use client";

import { useMemo, useState } from "react";
import type { RunResult, VerdictStatus } from "@/lib/run-types";
import { blobUrl, duration, num, pct, usd } from "@/lib/format";
import { EvidenceBlock } from "./FindingList";
import a from "@/components/app/app.module.css";
import s from "./RunReport.module.css";

const FILTERS: { id: "all" | VerdictStatus; label: string }[] = [
  { id: "all", label: "All" },
  { id: "flagged", label: "Flagged" },
  { id: "unsure", label: "Unsure" },
  { id: "cleared", label: "Cleared" },
];

function Coverage({ result }: { result: RunResult }) {
  const status = useMemo(() => new Map(result.verdicts.map((v) => [v.route_id, v.status])), [result]);
  const [filter, setFilter] = useState<"all" | VerdictStatus>("flagged");
  const [limit, setLimit] = useState(60);
  const rows = result.routes.filter((r) => filter === "all" || status.get(r.id) === filter);
  const count = (f: "all" | VerdictStatus) => (f === "all" ? result.routes.length : result.routes.filter((r) => status.get(r.id) === f).length);
  return (
    <section className={`${a.panel} ${a.section}`}>
      <header className={a.panelHead}>
        <h2 className={a.panelTitle}>Every route and its verdict</h2>
        <div className={s.filters} role="group" aria-label="Filter routes">
          {FILTERS.map((f) => (
            <button
              key={f.id}
              type="button"
              className={a.textBtn}
              aria-pressed={filter === f.id}
              onClick={() => {
                setFilter(f.id);
                setLimit(60);
              }}
            >
              {f.label} <span className="tnum">{num(count(f.id))}</span>
            </button>
          ))}
        </div>
      </header>
      {rows.length ? (
        <div className={a.tableWrap}>
          <table className={a.table}>
            <thead>
              <tr>
                <th scope="col">Route</th>
                <th scope="col">Declared at</th>
                <th scope="col">Verdict</th>
              </tr>
            </thead>
            <tbody>
              {rows.slice(0, limit).map((r) => {
                const st = status.get(r.id) ?? "missing";
                return (
                  <tr key={r.id}>
                    <td>
                      <span className={`${s.method} mono`}>{r.method ?? "ANY"}</span>
                      {r.path ? <span className="mono">{r.path}</span> : <span className={`${s.decl} mono`}>{r.decl || r.id}</span>}
                    </td>
                    <td>
                      <a className={`${s.loc} mono`} href={blobUrl(result.repo, result.commit, r.file, r.line)} target="_blank" rel="noreferrer">
                        {r.file}:{r.line}
                      </a>
                    </td>
                    <td>
                      <span className={a.chip} data-s={st}>
                        {st === "missing" ? "not answered" : st}
                      </span>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      ) : (
        <p className={a.empty}>No routes with this verdict.</p>
      )}
      {rows.length > limit ? (
        <div className={s.more}>
          <button type="button" className={a.textBtn} onClick={() => setLimit((l) => l + 200)}>
            Show {Math.min(200, rows.length - limit)} more of {num(rows.length - limit)}
          </button>
        </div>
      ) : null}
    </section>
  );
}

export function RunReport({ result }: { result: RunResult }) {
  const am = result.auth_model;
  const input = result.calls.reduce((x, c) => x + c.input_tokens, 0);
  const cached = result.calls.reduce((x, c) => x + c.cached_tokens, 0);
  const [guard, setGuard] = useState<number | null>(null);
  return (
    <>
      {am ? (
        <section className={`${a.panel} ${a.section}`}>
          <header className={a.panelHead}>
            <h2 className={a.panelTitle}>Authorization model</h2>
            <span className={a.panelNote}>written by the scout from the whole repository</span>
          </header>
          <div className={s.model}>
            <dl className={s.modelFacts}>
              <dt>Principals</dt>
              <dd>{am.principals.join(", ") || "–"}</dd>
              <dt>Roles</dt>
              <dd>{am.roles.join(", ") || "–"}</dd>
              <dt>Ownership</dt>
              <dd>{am.ownership || "–"}</dd>
            </dl>
            <ul className={s.guards}>
              {!am.guards.length ? (
                <li className={s.noGuards}>The scout found no guard definitions in this repository.</li>
              ) : null}
              {am.guards.map((g, i) => (
                <li key={`${g.name}-${i}`} data-open={guard === i}>
                  <button type="button" className={s.guardHead} aria-expanded={guard === i} onClick={() => setGuard(guard === i ? null : i)}>
                    <span className="mono">{g.name}</span>
                    <span className={s.guardKind}>{g.kind.replace("_", " ")}</span>
                    <span className={s.guardWhat}>{g.enforces}</span>
                    <span className={s.guardEv}>
                      {g.evidence.filter((e) => e.verified).length}/{g.evidence.length} verified
                    </span>
                  </button>
                  {guard === i ? (
                    <div className={s.guardBody}>
                      {g.evidence.map((ev, k) => (
                        <EvidenceBlock key={k} ev={ev} repo={result.repo} commit={result.commit} />
                      ))}
                    </div>
                  ) : null}
                </li>
              ))}
            </ul>
          </div>
        </section>
      ) : null}

      <section className={`${a.panel} ${a.section}`}>
        <header className={a.panelHead}>
          <h2 className={a.panelTitle}>Requests</h2>
          <span className={a.panelNote}>
            {num(result.calls.length)} requests · {pct(input ? cached / input : 0)} of input from the prefix cache · {usd(result.cost_usd)} at list
            price · {duration(result.wall_s)}
          </span>
        </header>
        <div className={a.tableWrap}>
          <table className={a.table}>
            <thead>
              <tr>
                <th scope="col">Request</th>
                <th scope="col">Model</th>
                <th scope="col" className={a.num}>
                  Input
                </th>
                <th scope="col" className={a.num}>
                  Cached
                </th>
                <th scope="col" className={a.num}>
                  Output
                </th>
                <th scope="col" className={a.num}>
                  Time
                </th>
                <th scope="col" className={a.num}>
                  Cost
                </th>
              </tr>
            </thead>
            <tbody>
              {result.calls.map((c, i) => (
                <tr key={`${c.label}-${i}`}>
                  <td>
                    <span className="mono">{c.label}</span>
                    {!c.ok ? <span className={`${a.badge} ${a.badgeWarn} ${s.failed}`}>failed</span> : null}
                  </td>
                  <td className={a.dim}>
                    <span className="mono">{c.model}</span>
                  </td>
                  <td className={a.num}>{num(c.input_tokens)}</td>
                  <td className={a.num}>{c.input_tokens ? pct(c.cached_tokens / c.input_tokens) : "–"}</td>
                  <td className={a.num}>{num(c.output_tokens)}</td>
                  <td className={a.num}>{duration(c.latency_s)}</td>
                  <td className={a.num}>{usd(c.cost_usd)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {result.verdicts.length && result.routes.length ? <Coverage result={result} /> : null}
    </>
  );
}
