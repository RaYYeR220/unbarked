import Link from "next/link";
import { Wordmark } from "@/components/ui/Wordmark";
import { Button } from "@/components/ui/Button";
import { site } from "@/lib/site";

export function Footer() {
  return (
    <footer className="hairline-t">
      <div className="container-x">
        <div className="flex flex-col gap-10 py-20 md:flex-row md:items-end md:justify-between">
          <div className="max-w-[34rem]">
            <p className="h2">Point it at your backend.</p>
            <div className="mt-8 flex flex-wrap gap-3">
              <Button href="/run?case=open-webui-ghsa-26g9-27vm-x3q8" aux="open-webui">
                Run it live
              </Button>
              <Button href={site.github} variant="ghost">
                Read the code
              </Button>
            </div>
          </div>
        </div>
        <div className="flex flex-col gap-6 border-t border-[var(--line)] py-8 text-[0.875rem] text-ink-3 md:flex-row md:items-center md:justify-between">
          <div className="flex items-center gap-4">
            <Link href="/" aria-label="Unbarked home" className="rounded-[2px]">
              <Wordmark />
            </Link>
            <span>Built on SubQ Savant + Snap</span>
          </div>
          <nav className="flex flex-wrap gap-x-6 gap-y-2" aria-label="Footer">
            <a className="link" href={site.github} target="_blank" rel="noreferrer">
              GitHub
            </a>
            <a className="link" href={site.paper} target="_blank" rel="noreferrer">
              BAC-Bench paper
            </a>
            <a className="link" href={site.docs} target="_blank" rel="noreferrer">
              Docs
            </a>
            <span className="text-ink-4">MIT license</span>
          </nav>
        </div>
      </div>
    </footer>
  );
}
