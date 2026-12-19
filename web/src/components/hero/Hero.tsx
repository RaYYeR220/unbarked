import RepoScene from "./RepoScene";
import { Button } from "@/components/ui/Button";
import s from "./Hero.module.css";
import { readSummary } from "@/lib/summary";

export function Hero() {
  const found = readSummary()?.arms?.["full-fork"]?.recall ?? "N/30";
  return (
    <section className={s.hero}>
      <RepoScene slotId="hero-slot" className={s.scene} />
      <div className={s.inner}>
        <div className={`container-x ${s.grid}`}>
          <div className={s.copy} data-hero-copy>
            <h1 className={`display enter enter-1 ${s.h1}`}>
              <span className={s.line}>Find the authorization</span> <span className={s.line}>check that isn’t there.</span>
            </h1>
            <p className={`lead enter enter-2 ${s.sub}`}>
              Unbarked reads your whole backend in one long-context request to SubQ Savant, then forks auditors that
              each inherit all of it. Every route is judged against its siblings.
            </p>
            <div className={`enter enter-3 ${s.ctas}`}>
              <Button href="/run?case=open-webui-ghsa-26g9-27vm-x3q8" aux="open-webui">
                Run it live
              </Button>
              <Button href="/bench" variant="ghost">
                See the benchmark
              </Button>
            </div>
            <p className={`enter enter-4 ${s.proof}`}>
              Measured on 30 real access-control advisories
              <span className={s.dot} aria-hidden="true">
                ·
              </span>
              CodeQL <span className={s.num}>0/30</span>
              <span className={s.dot} aria-hidden="true">
                ·
              </span>
              <span className={s.numHi}>{found}</span> found
            </p>
          </div>
          <div id="hero-slot" className={s.slot} aria-hidden="true" />
        </div>
      </div>
    </section>
  );
}
