import { ARMS, PUBLISHED, type Summary } from "@/lib/summary";
import { site } from "@/lib/site";
import s from "./BenchTable.module.css";

const cost = (v?: number) => (typeof v === "number" ? `$${v.toFixed(2)}` : null);

function Cell({ v }: { v: string | number | null | undefined }) {
  return v === null || v === undefined || v === "" ? <span className={s.empty}>–</span> : <>{v}</>;
}

/** The results table: our arms from summary.json, then the baselines published with BAC-Bench. */
export function BenchTable({ summary }: { summary: Summary | null }) {
  const published = summary?.published?.length ? summary.published : PUBLISHED;
  const total = summary?.n_cases ?? 30;
  return (
    <figure className={s.bench}>
      <figcaption className={s.benchHead}>
        <div>
          <h3 className="h3">BAC-Bench: {total} real access-control advisories</h3>
          <p className={s.benchSub}>
            Each case is a disclosed missing or wrong authorization check in a real repository, with the vulnerable and the
            fixed commit. Paired recall counts a case only if the finding appears on the vulnerable commit and not on the
            fixed one.{" "}
            <a className="link-u" href={site.paper} target="_blank" rel="noreferrer">
              Paper
            </a>
          </p>
        </div>
        {!summary && (
          <p className={s.pending}>
            <span className={s.pulse} aria-hidden="true" />
            Benchmark running — results land here
          </p>
        )}
      </figcaption>

      <div className={s.tableWrap}>
        <table className={s.table}>
          <thead>
            <tr>
              <th scope="col">Approach</th>
              <th scope="col" className={s.opt}>
                Context
              </th>
              <th scope="col" className={s.n}>
                Recall
              </th>
              <th scope="col" className={s.n}>
                Paired
              </th>
              <th scope="col" className={`${s.n} ${s.opt}`}>
                Held out
              </th>
              <th scope="col" className={`${s.n} ${s.opt}`}>
                True finding in top 3
              </th>
              <th scope="col" className={`${s.n} ${s.opt}`}>
                Cost
              </th>
            </tr>
          </thead>
          <tbody>
            {ARMS.map((arm, i) => {
              const r = summary?.arms?.[arm.id];
              return (
                <tr key={arm.id} className={i === 0 ? s.ours : undefined}>
                  <th scope="row">{arm.label}</th>
                  <td className={`${s.ctx} ${s.opt}`}>{arm.context}</td>
                  <td className={s.n}>
                    <Cell v={r?.recall} />
                  </td>
                  <td className={s.n}>
                    <Cell v={r?.paired} />
                  </td>
                  <td className={`${s.n} ${s.opt}`}>
                    <Cell v={r?.held_out_recall} />
                  </td>
                  <td className={`${s.n} ${s.opt}`}>
                    <Cell v={r?.true_rank_top3} />
                  </td>
                  <td className={`${s.n} ${s.opt}`}>
                    <Cell v={cost(r?.cost_usd)} />
                  </td>
                </tr>
              );
            })}
            <tr className={s.divider} aria-hidden="true">
              <td colSpan={7} />
            </tr>
            {published.map((p) => (
              <tr key={p.tool} className={s.published}>
                <th scope="row">
                  {p.tool.replace(/ \(paper\)$/, "")}
                  {p.note ? <span className={s.note}>{p.note}</span> : null}
                </th>
                <td className={`${s.ctx} ${s.opt}`}>published</td>
                <td className={s.n}>{p.recall}</td>
                <td className={s.n}>{p.paired}</td>
                <td className={`${s.n} ${s.opt}`}>
                  <Cell v={null} />
                </td>
                <td className={`${s.n} ${s.opt}`}>
                  <Cell v={null} />
                </td>
                <td className={`${s.n} ${s.opt}`}>
                  <Cell v={null} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </figure>
  );
}
