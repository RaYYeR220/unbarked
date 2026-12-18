import type { Metadata } from "next";
import Link from "next/link";
import { Nav } from "@/components/sections/Nav";
import { BenchTable } from "@/components/bench/BenchTable";
import { cases, loadIndex, MAIN_ARM, OUTCOME_LABEL, outcomeFor, readSummary, type Outcome } from "@/lib/bench-data";
import { repoName, tokens } from "@/lib/format";
import a from "@/components/app/app.module.css";
import s from "./bench.module.css";

export const metadata: Metadata = { title: "Benchmark" };

const GRID_ARMS = [
  { id: MAIN_ARM, label: "Unbarked", sub: "whole repo, forked" },
  { id: "rag-fork", label: "Retrieved", sub: "128K, forked" },
  { id: "full-single", label: "One request", sub: "whole repo" },
];

const LEGEND: Outcome[] = ["found", "missed", "out_of_window", "not_scored", "pending"];

export default function BenchPage() {
  const summary = readSummary();
  const index = loadIndex();
  const rows = cases.map((c) => ({ c, out: GRID_ARMS.map((arm) => outcomeFor(c.id, arm.id, summary, index)) }));
  const found = rows.filter((r) => r.out[0].outcome === "found").length;
  const scored = rows.filter((r) => r.out[0].score).length;

  return (
    <>
      <Nav />
      <main className={`container-x ${a.page}`}>
        <h1 className={a.title}>BAC-Bench results</h1>
        <p className={a.lede}>
          Unbarked and the short-context baselines on 30 disclosed access-control advisories, scored with the paper’s
          protocol: a location gate, then a blind judge that reads only the finding and the advisory.
        </p>
        {index.source === "fixtures" ? (
          <p className={`${a.notice} ${a.noticeEmber} ${s.notice}`}>
            <span className={a.noticeMark} />
            Local preview with pre-benchmark spike runs. These are not benchmark results.
          </p>
        ) : null}

        <div className={s.table}>
          <BenchTable summary={summary} />
        </div>

        <section className={`${a.panel} ${s.cases}`}>
          <header className={a.panelHead}>
            <div>
              <h2 className={a.panelTitle}>Every case</h2>
              <p className={a.panelNote}>
                {scored ? `Unbarked found ${found} of ${scored} scored so far` : "Outcomes appear as each case is scored"}
              </p>
            </div>
            <ul className={s.legend} aria-label="Legend">
              {LEGEND.map((o) => (
                <li key={o} className={a.chip} data-s={o}>
                  {OUTCOME_LABEL[o]}
                </li>
              ))}
            </ul>
          </header>
          <div className={a.tableWrap}>
            <table className={`${a.table} ${s.grid}`}>
              <thead>
                <tr>
                  <th scope="col">Advisory</th>
                  <th scope="col" className={s.opt}>
                    Stack
                  </th>
                  <th scope="col" className={`${a.num} ${s.opt}`}>
                    Size
                  </th>
                  {GRID_ARMS.map((arm, i) => (
                    <th key={arm.id} scope="col" className={i ? s.opt : undefined}>
                      {arm.label}
                      <span className={s.armSub}>{arm.sub}</span>
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {rows.map(({ c, out }) => (
                  <tr key={c.id}>
                    <th scope="row">
                      <Link href={`/bench/${c.id}`} className={s.caseLink}>
                        <span className="mono">{c.ghsa}</span>
                        <span className={s.caseRepo}>
                          {repoName(c.repo)}
                          {c.dev ? <span className={s.dev} title="Prompts were developed on this case">dev</span> : null}
                        </span>
                      </Link>
                    </th>
                    <td className={`${a.dim} ${s.opt}`}>{c.framework}</td>
                    <td className={`${a.num} ${a.dim} ${s.opt}`}>{c.code_tokens ? `≈${tokens(c.code_tokens)}` : "–"}</td>
                    {out.map((o, i) => (
                      <td key={GRID_ARMS[i].id} className={i ? s.opt : undefined}>
                        <span className={a.chip} data-s={o.outcome}>
                          {OUTCOME_LABEL[o.outcome]}
                          {o.score?.detected && o.score.true_rank ? <span className={s.rank}>#{o.score.true_rank}</span> : null}
                        </span>
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      </main>
    </>
  );
}
