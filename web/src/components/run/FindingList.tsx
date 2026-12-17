"use client";

import { useState } from "react";
import type { Evidence, Finding, Route } from "@/lib/run-types";
import type { StreamFinding } from "@/lib/use-run";
import { blobUrl, lines } from "@/lib/format";
import a from "@/components/app/app.module.css";
import s from "./FindingList.module.css";

type Props = {
  repo: string;
  commit: string;
  findings: Finding[] | null;
  stream?: StreamFinding[];
  snaps?: Record<string, number>;
  routes?: Route[];
  /** finding ids the benchmark judge matched to the advisory */
  matched?: string[];
  emptyText?: string;
};

const SEVERITY = ["Low", "Medium", "High"];

export function EvidenceBlock({ ev, repo, commit }: { ev: Evidence; repo: string; commit: string }) {
  const span = lines(ev.line_start, ev.line_end);
  return (
    <figure className={s.ev}>
      <figcaption className={s.evHead}>
        <a className={`${s.evFile} mono`} href={blobUrl(repo, commit, ev.file, ev.line_start, ev.line_end)} target="_blank" rel="noreferrer">
          {ev.file}
        </a>
        {ev.verified ? (
          <span className={`${a.badge} ${a.badgeOk}`}>quote verified{span ? ` · ${span}` : ""}</span>
        ) : (
          <span className={`${a.badge} ${a.badgeWarn}`}>quote not found in the file</span>
        )}
      </figcaption>
      {ev.quote ? (
        <pre className={s.quote}>
          <code>{ev.quote}</code>
        </pre>
      ) : null}
    </figure>
  );
}

function PBar({ p }: { p: number | null | undefined }) {
  if (p === null || p === undefined) return <span className={s.pNone}>p pending</span>;
  return (
    <span className={s.p}>
      <span className={`${a.bar} ${a.barEmber} ${s.pBar}`}>
        <span className={a.barFill} style={{ width: `${Math.max(2, p * 100)}%` }} />
      </span>
      <span className={`${s.pVal} mono`}>{p.toFixed(2)}</span>
    </span>
  );
}

function RouteLine({ id, routes, repo, commit }: { id: string; routes?: Route[]; repo: string; commit: string }) {
  const r = routes?.find((x) => x.id === id);
  if (!r) return <li className="mono">{id}</li>;
  return (
    <li>
      <span className={`${s.rMethod} mono`}>{r.method ?? "ANY"}</span>
      <span className="mono">{r.path ?? r.decl ?? r.id}</span>
      <a className={`${s.rLoc} mono`} href={blobUrl(repo, commit, r.file, r.line)} target="_blank" rel="noreferrer">
        {r.file}:{r.line}
      </a>
    </li>
  );
}

export function FindingList({ repo, commit, findings, stream = [], snaps = {}, routes, matched = [], emptyText }: Props) {
  const full = findings ?? [];
  const live = full.filter((f) => !f.refuted);
  const refuted = full.filter((f) => f.refuted);
  // while streaming, show what has arrived; once the result is in, show it in full
  const rows: { id: string; rank: number | null; title: string; p: number | null; f: Finding | null }[] = findings
    ? live.map((f) => ({ id: f.id, rank: f.rank, title: f.title, p: f.p_vuln, f }))
    : stream.map((x) => ({ id: x.id, rank: x.rank, title: x.title, p: x.p_vuln ?? snaps[x.id] ?? null, f: null }));
  rows.sort((x, y) => (y.p ?? -1) - (x.p ?? -1) || (x.rank ?? 999) - (y.rank ?? 999));

  const [open, setOpen] = useState<string | null>(() => (matched.length ? matched[0] : null));
  const [showRefuted, setShowRefuted] = useState(false);

  if (!rows.length && !refuted.length) {
    return <p className={a.empty}>{emptyText ?? "No findings yet."}</p>;
  }

  const renderRow = (row: (typeof rows)[number], i: number, dim = false) => {
    const isOpen = open === row.id;
    const isMatch = matched.includes(row.id);
    return (
      <li key={row.id} className={`${s.row} ${dim ? s.rowDim : ""}`} data-open={isOpen}>
        <button
          type="button"
          className={s.rowHead}
          aria-expanded={isOpen}
          disabled={!row.f}
          onClick={() => setOpen(isOpen ? null : row.id)}
        >
          <span className={`${s.rank} mono`}>{dim ? "–" : String(i + 1).padStart(2, "0")}</span>
          <span className={s.rowTitle}>
            {row.title}
            {isMatch ? <span className={`${a.badge} ${a.badgeEmber} ${s.match}`}>matches the advisory</span> : null}
          </span>
          <span className={`${s.cwe} mono`}>{row.f?.cwe ?? ""}</span>
          {dim ? <span className={s.pNone}>refuted</span> : <PBar p={row.p} />}
          <span className={s.chev} aria-hidden="true" />
        </button>
        {isOpen && row.f ? (
          <div className={s.body}>
            <p className={s.claim}>{row.f.claim}</p>
            <dl className={s.facts}>
              {row.f.request_shape ? (
                <>
                  <dt>Request</dt>
                  <dd className="mono">{row.f.request_shape}</dd>
                </>
              ) : null}
              {row.f.route_ids.length ? (
                <>
                  <dt>Routes</dt>
                  <dd>
                    <ul className={s.routes}>
                      {row.f.route_ids.map((id) => (
                        <RouteLine key={id} id={id} routes={routes} repo={repo} commit={commit} />
                      ))}
                    </ul>
                  </dd>
                </>
              ) : null}
              <dt>{row.f.refuted ? "Refuted" : "Refute"}</dt>
              <dd className={s.refute}>{row.f.refute_note || (row.f.refuted ? "A blocking check was quoted." : "No blocking check was found.")}</dd>
              <dt>Snap</dt>
              <dd className={s.snap}>
                <span>
                  p(vulnerable) <span className="mono">{row.f.p_vuln === null ? "–" : row.f.p_vuln.toFixed(3)}</span>
                </span>
                <span>
                  severity <span className="mono">{row.f.severity === null ? "–" : (SEVERITY[Math.round(row.f.severity * 2)] ?? "–")}</span>
                </span>
                <span>
                  <span className="mono">{row.f.cwe}</span>
                </span>
              </dd>
            </dl>
            <div className={s.evs}>
              {row.f.evidence.map((ev, k) => (
                <EvidenceBlock key={k} ev={ev} repo={repo} commit={commit} />
              ))}
            </div>
          </div>
        ) : null}
      </li>
    );
  };

  return (
    <div>
      <ol className={s.list}>{rows.map((r, i) => renderRow(r, i))}</ol>
      {refuted.length ? (
        <div className={s.refutedWrap}>
          <button type="button" className={a.textBtn} aria-pressed={showRefuted} onClick={() => setShowRefuted((v) => !v)}>
            {showRefuted ? "Hide" : "Show"} {refuted.length} refuted
          </button>
          {showRefuted ? (
            <ol className={s.list}>{refuted.map((f, i) => renderRow({ id: f.id, rank: f.rank, title: f.title, p: f.p_vuln, f }, i, true))}</ol>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
