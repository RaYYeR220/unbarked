import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";
import { notFound } from "next/navigation";
import { Nav } from "@/components/sections/Nav";
import { Button } from "@/components/ui/Button";
import { FindingList } from "@/components/run/FindingList";
import { caseById, cases, loadIndex, loadRun, MAIN_ARM, OUTCOME_LABEL, outcomeFor, readSummary } from "@/lib/bench-data";
import { ARMS } from "@/lib/summary";
import { blobUrl, commitUrl, duration, num, repoName, shortSha, tokens, usd } from "@/lib/format";
import a from "@/components/app/app.module.css";
import s from "../bench.module.css";

type Params = { case: string };

export function generateStaticParams(): Params[] {
  return cases.map((c) => ({ case: c.id }));
}

export async function generateMetadata({ params }: { params: Promise<Params> }): Promise<Metadata> {
  const c = caseById((await params).case);
  return { title: c ? `${c.ghsa} · ${repoName(c.repo)}` : "Benchmark case" };
}

export default function BenchCasePage({ params }: { params: Promise<Params> }) {
  return (
    <>
      <Nav />
      <Suspense fallback={<main className={`container-x ${a.page}`} />}>
        <CaseBody params={params} />
      </Suspense>
    </>
  );
}

async function CaseBody({ params }: { params: Promise<Params> }) {
  const c = caseById((await params).case);
  if (!c) notFound();
  const summary = readSummary();
  const index = loadIndex();
  const run = loadRun(MAIN_ARM, c.id, "vuln");
  const fixedRun = loadRun(MAIN_ARM, c.id, "fixed");
  const main = outcomeFor(c.id, MAIN_ARM, summary, index);
  const arms = ARMS.map((arm) => ({
    arm,
    ...outcomeFor(c.id, arm.id, summary, index),
    vuln: loadRun(arm.id, c.id, "vuln"),
    fixed: loadRun(arm.id, c.id, "fixed"),
  }));

  return (
    <>
      <main className={`container-x ${a.page}`}>
        <nav className={a.crumbs} aria-label="Breadcrumb">
          <Link href="/bench">Benchmark</Link>
          <span className={a.crumbSep}>/</span>
          <span>{c.ghsa}</span>
        </nav>
        <div className={a.headRow}>
          <div>
            <h1 className={a.title}>{repoName(c.repo)}</h1>
            <p className={a.meta}>
              <a href={c.advisory_url} target="_blank" rel="noreferrer">
                {c.ghsa}
              </a>
              <span>
                {c.framework}, {c.language}
              </span>
              {c.expected_cwes.length ? <span className="mono">{c.expected_cwes.join(", ")}</span> : null}
              {c.dev ? <span>Development case: prompts were tuned on it</span> : null}
            </p>
          </div>
          <div className={a.headActions}>
            <span className={a.chip} data-s={main.outcome}>
              Unbarked: {OUTCOME_LABEL[main.outcome].toLowerCase()}
            </span>
            {run ? (
              <Button href={`/run/bench-${c.id}`} className={s.replay}>
                Replay this run
              </Button>
            ) : null}
          </div>
        </div>
        {index.source === "fixtures" ? (
          <p className={`${a.notice} ${a.noticeEmber} ${s.notice}`}>
            <span className={a.noticeMark} />
            Local preview with a pre-benchmark spike run. Not a benchmark result.
          </p>
        ) : null}

        <div className={s.caseGrid}>
          <section className={a.panel}>
            <header className={a.panelHead}>
              <h2 className={a.panelTitle}>Disclosed facts</h2>
              <span className={a.panelNote}>from the advisory and its fix</span>
            </header>
            <dl className={`${a.panelBody} ${s.facts}`}>
              <dt>Vulnerable</dt>
              <dd>
                <a className="mono" href={commitUrl(c.repo, c.vulnerable_commit)} target="_blank" rel="noreferrer">
                  {shortSha(c.vulnerable_commit)}
                </a>
              </dd>
              <dt>Fixed</dt>
              <dd>
                <a className="mono" href={c.fix_url} target="_blank" rel="noreferrer">
                  {shortSha(c.fixed_commit)}
                </a>
              </dd>
              <dt>Affected routes</dt>
              <dd>
                <ul className={s.monoList}>
                  {c.affected_routes.map((r) => {
                    const [m, ...p] = r.split(" ");
                    const hasMethod = p.length > 0;
                    return (
                      <li key={r}>
                        {hasMethod ? <span className={s.method}>{m}</span> : null}
                        {hasMethod ? p.join(" ") : r}
                      </li>
                    );
                  })}
                </ul>
              </dd>
              <dt>Root files</dt>
              <dd>
                <ul className={s.monoList}>
                  {c.root_files.map((f) => (
                    <li key={f}>
                      <a href={blobUrl(c.repo, c.vulnerable_commit, f)} target="_blank" rel="noreferrer">
                        {f}
                      </a>
                    </li>
                  ))}
                </ul>
              </dd>
              <dt>Size</dt>
              <dd className="tnum">
                {run?.pack.total_tokens
                  ? `${num(run.pack.total_tokens)} tokens in ${num(run.pack.files ?? 0)} files, one request`
                  : c.code_tokens
                    ? `≈${tokens(c.code_tokens)} tokens of code`
                    : "not measured"}
              </dd>
            </dl>
          </section>

          <section className={a.panel}>
            <header className={a.panelHead}>
              <h2 className={a.panelTitle}>Outcome by approach</h2>
              <span className={a.panelNote}>vulnerable commit, then the fix</span>
            </header>
            <div className={a.tableWrap}>
              <table className={a.table}>
                <thead>
                  <tr>
                    <th scope="col">Approach</th>
                    <th scope="col">Vulnerable commit</th>
                    <th scope="col">Fixed commit</th>
                    <th scope="col" className={a.num}>
                      Cost
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {arms.map(({ arm, outcome, score, vuln, fixed }) => (
                    <tr key={arm.id}>
                      <th scope="row">
                        {arm.label}
                        <span className={s.armSub}>{arm.context}</span>
                      </th>
                      <td>
                        <span className={a.chip} data-s={outcome}>
                          {OUTCOME_LABEL[outcome]}
                          {score?.detected && score.true_rank ? <span className={s.rank}>rank {score.true_rank}</span> : null}
                        </span>
                      </td>
                      <td className={a.dim}>
                        {score?.detected
                          ? score.paired
                            ? "Silent after the fix"
                            : "Still reported after the fix"
                          : fixed
                            ? `${fixed.findings.filter((f) => !f.refuted).length} findings`
                            : "–"}
                      </td>
                      <td className={a.num}>{score ? usd(score.cost_usd) : vuln ? usd(vuln.cost_usd) : "–"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        </div>

        <section className={`${a.panel} ${a.section}`}>
          <header className={`${a.panelHead} ${s.runHead}`}>
            <div>
              <h2 className={a.panelTitle}>Unbarked findings on the vulnerable commit</h2>
              {run ? (
                <p className={s.runStats}>
                  <span>{num(run.ledger.total)} routes judged</span>
                  <span>{num(run.ledger.flagged)} flagged</span>
                  <span>{run.findings.filter((f) => !f.refuted).length} findings after refute</span>
                  <span>{usd(run.cost_usd)} at list price</span>
                  <span>{duration(run.wall_s)}</span>
                </p>
              ) : null}
            </div>
            {fixedRun ? (
              <span className={a.panelNote}>
                {fixedRun.findings.filter((f) => !f.refuted).length} findings on the fixed commit
              </span>
            ) : null}
          </header>
          {run ? (
            <FindingList
              repo={run.repo}
              commit={run.commit}
              findings={run.findings}
              routes={run.routes}
              matched={main.score?.matched_finding_ids ?? []}
            />
          ) : (
            <p className={a.empty}>This case has not run yet. The benchmark is running; its findings land here.</p>
          )}
        </section>
      </main>
    </>
  );
}
