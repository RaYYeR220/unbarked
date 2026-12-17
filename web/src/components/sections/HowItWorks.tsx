import Image, { type StaticImageData } from "next/image";
import type { ReactNode } from "react";
import { fmt, hero } from "@/components/hero/scene/data";
import read from "@/assets/steps/read.webp";
import scout from "@/assets/steps/scout.webp";
import fork from "@/assets/steps/fork.webp";
import refute from "@/assets/steps/refute.webp";
import s from "./HowItWorks.module.css";

type Step = { verb: string; body: ReactNode; fact: ReactNode; still?: StaticImageData; alt?: string; artefact?: ReactNode };

const SNAP_QUESTIONS: [string, string, string][] = [
  ["vuln", "yes / no", "Can a lower-privileged caller perform this action on an object they are not entitled to?"],
  ["severity", "score", "Low, Medium or High if the claim holds"],
  ["cwe", "choice", "CWE-639, 862, 863, 285 or 284"],
];

const steps: Step[] = [
  {
    verb: "Read once",
    body: "The whole backend goes to Savant in one request: every router, model, middleware and helper. No chunking, no retrieval.",
    fact: (
      <>
        open-webui: <span className="tnum">{fmt(hero.totalTokens)}</span> tokens in{" "}
        <span className="tnum">{hero.fileCount}</span> files
      </>
    ),
    still: read,
    alt: "The open-webui repository as one volume of points, layered by directory",
  },
  {
    verb: "Scout",
    body: "Savant maps the authorization model: who the principals are, what each guard checks, and the patterns that declare routes. Code then lists every route with its file and line.",
    fact: (
      <>
        <span className="tnum">{hero.routeCount}</span> routes in <span className="tnum">{hero.familyCount}</span>{" "}
        families, each with the guard in front of it
      </>
    ),
    still: scout,
    alt: "A scan plane crosses the volume and the guard call sites light up",
  },
  {
    verb: "Fork",
    body: "Routes are batched by file. Each batch goes to a fork that branches from the scout’s response, so every fork starts with the whole repository in context, served from the prefix cache.",
    fact: (
      <>
        <span className="tnum">{hero.forks.length}</span> forks of up to 30 routes; each one reads all{" "}
        <span className="tnum">{fmt(hero.totalTokens)}</span> tokens
      </>
    ),
    still: fork,
    alt: "Nineteen outline copies of the volume, each with its own batch of route files lit",
  },
  {
    verb: "Refute",
    body: "Every flagged route goes back with one question: does a check anywhere else block it? A quoted check clears the route. Each quote is resolved to real lines before it counts.",
    fact: (
      <>
        For <span className="mono">files.py:{hero.finding.line}</span> nothing does:{" "}
        <a className="link-u" href={hero.advisoryUrl} target="_blank" rel="noreferrer">
          {hero.advisory}
        </a>
      </>
    ),
    still: refute,
    alt: "A trace runs from the finding through four places where a guard could hide",
  },
  {
    verb: "Rank with Snap",
    body: "Snap, SubQ’s decision model, reads only the claim and the verified code and answers three typed questions with calibrated probabilities, so a reviewer knows where to start.",
    fact: <>Probabilities land with the benchmark run</>,
    artefact: (
      <div className={s.snap}>
        {SNAP_QUESTIONS.map(([k, type, q]) => (
          <div key={k} className={s.snapRow}>
            <span className="mono">{k}</span>
            <span className={s.snapType}>{type}</span>
            <span className={s.snapQ}>{q}</span>
            <span className={`${s.snapA} mono`}>—</span>
          </div>
        ))}
      </div>
    ),
  },
  {
    verb: "Patch",
    body: "For the top findings Savant writes a minimal patch with the whole repository in view, and every route that shares the broken check is audited again on the patched code.",
    fact: <>The {hero.finding.affectedRoutes.length} routes that share this check</>,
    artefact: (
      <ul className={s.routes}>
        {hero.finding.affectedRoutes.map((r) => {
          const [m, p] = r.split(" ");
          return (
            <li key={r} className="mono">
              <span className={s.routeM}>{m}</span>
              {p}
            </li>
          );
        })}
      </ul>
    ),
  },
];

export function HowItWorks() {
  return (
    <section id="how" className={s.section}>
      <div className="container-x">
        <header className={s.head}>
          <h2 className="h2">How it works</h2>
          <p className="lead">
            One long-context read, then a harness of forks that each keep all of it. The animation above draws this
            sequence over the real open-webui commit behind {hero.advisory}: its files, its routes and the branch the
            advisory fixed.
          </p>
        </header>
        <ol className={s.steps}>
          {steps.map((st, i) => (
            <li key={st.verb} className={s.step}>
              <span className={`${s.num} mono`}>{String(i + 1).padStart(2, "0")}</span>
              <div className={s.text}>
                <h3 className="h3">{st.verb}</h3>
                <p className={s.body}>{st.body}</p>
                <p className={s.fact}>{st.fact}</p>
              </div>
              <div className={s.visual}>
                {st.still ? (
                  <Image src={st.still} alt={st.alt ?? ""} sizes="(min-width: 1024px) 420px, 100vw" className={s.img} />
                ) : (
                  st.artefact
                )}
              </div>
            </li>
          ))}
        </ol>
      </div>
    </section>
  );
}
