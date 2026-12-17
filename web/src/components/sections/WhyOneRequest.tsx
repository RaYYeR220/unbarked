import { ARMS, PUBLISHED, readSummary } from "@/lib/summary";
import { site } from "@/lib/site";
import s from "./WhyOneRequest.module.css";

const ARGUMENT = [
  {
    lead: "Retrieval needs something to match.",
    rest: "The evidence for a missing check is a line that every sibling route has and this one doesn’t. There is no chunk to retrieve.",
  },
  {
    lead: "Absence is a claim about the whole program.",
    rest: "To call a route unguarded you must rule out every middleware, dependency, base class and policy helper in the backend, at once.",
  },
  {
    lead: "So Unbarked never chunks.",
    rest: "Savant reads all of it in one request, and every fork inherits that read from the prefix cache instead of a brief and a few files.",
  },
];

const cost = (v?: number) => (typeof v === "number" ? `$${v.toFixed(2)}` : null);

function Cell({ v }: { v: string | number | null | undefined }) {
  return v === null || v === undefined || v === "" ? <span className={s.empty}>–</span> : <>{v}</>;
}

export function WhyOneRequest() {
  const summary = readSummary();
  const published = summary?.published?.length ? summary.published : PUBLISHED;
  const total = summary?.n_cases ?? 30;

  return (
    <section id="benchmark" className={s.section}>
      <div className="container-x">
        <div className={s.grid}>
          <header className={s.head}>
            <h2 className="h2">A missing check leaves nothing to retrieve.</h2>
          </header>
          <ol className={s.argument}>
            {ARGUMENT.map((a) => (
              <li key={a.lead}>
                <strong>{a.lead}</strong> {a.rest}
              </li>
            ))}
          </ol>
        </div>

        <figure className={s.bench}>
          <figcaption className={s.benchHead}>
            <div>
              <h3 className="h3">BAC-Bench: {total} real access-control advisories</h3>
              <p className={s.benchSub}>
                Each case is a disclosed missing or wrong authorization check in a real repository, with the vulnerable and
                the fixed commit. Paired recall counts a case only if the finding appears on the vulnerable commit and
                not on the fixed one.{" "}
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
      </div>
    </section>
  );
}
