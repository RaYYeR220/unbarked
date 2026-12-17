import { BenchTable } from "@/components/bench/BenchTable";
import { readSummary } from "@/lib/summary";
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

export function WhyOneRequest() {
  const summary = readSummary();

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

        <div className={s.bench}>
          <BenchTable summary={summary} />
        </div>
      </div>
    </section>
  );
}
