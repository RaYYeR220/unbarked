"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { useMemo, useState } from "react";
import casesJson from "@/data/cases.json";
import type { CaseFacts } from "@/lib/run-types";
import { WORKER } from "@/lib/use-run";
import { repoName, shortSha, tokens } from "@/lib/format";
import a from "@/components/app/app.module.css";
import s from "./RunPicker.module.css";

const cases = casesJson as CaseFacts[];

// same rule as unbarked/source.py parse_github_url
const GH = /^https:\/\/github\.com\/([A-Za-z0-9_.-]+)\/([A-Za-z0-9_.-]+?)(?:\.git)?(?:@([A-Za-z0-9_.][A-Za-z0-9_./-]*))?$/;

export function validateGithubUrl(raw: string): string | null {
  const m = raw.trim().match(GH);
  if (!m) return "Use https://github.com/owner/repo, optionally with @branch, @tag or @commit.";
  const [, owner, repo, ref] = m;
  if ([".", ".."].includes(owner) || [".", ".."].includes(repo) || (ref ?? "").includes("..") || (ref ?? "").startsWith("-")) {
    return "That owner, repository or ref is not valid.";
  }
  return null;
}

async function startRun(body: Record<string, unknown>): Promise<string> {
  const r = await fetch(`${WORKER}/runs`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(body),
  });
  const out = (await r.json().catch(() => ({}))) as { run_id?: string; detail?: string };
  if (!r.ok || !out.run_id) throw new Error(out.detail ?? `The worker answered ${r.status}.`);
  return out.run_id;
}

export function RunPicker({ stored }: { stored: string[] }) {
  const router = useRouter();
  const params = useSearchParams();
  const pre = params.get("case");
  const [selected, setSelected] = useState<string>(cases.some((c) => c.id === pre) ? pre! : cases[0].id);
  const [query, setQuery] = useState("");
  const [url, setUrl] = useState("");
  const [touched, setTouched] = useState(false);
  const [busy, setBusy] = useState<null | "case" | "live" | "url">(null);
  const [error, setError] = useState<string | null>(null);

  const shown = useMemo(() => {
    const q = query.trim().toLowerCase();
    return q ? cases.filter((c) => [c.id, c.ghsa, c.repo, c.framework, c.language].some((x) => x.toLowerCase().includes(q))) : cases;
  }, [query]);
  const c = cases.find((x) => x.id === selected)!;
  const hasStored = stored.includes(c.id);
  const urlError = touched ? validateGithubUrl(url) : null;

  async function go(kind: "case" | "live" | "url") {
    setError(null);
    if (kind === "url") {
      setTouched(true);
      if (validateGithubUrl(url)) return;
    }
    if (!WORKER) {
      if (kind === "case" && hasStored) return router.push(`/run/bench-${c.id}`);
      return setError("Live runs are not open on this deployment yet. Stored benchmark runs can be played back.");
    }
    setBusy(kind);
    try {
      const body =
        kind === "case" ? { case_id: c.id } : kind === "live" ? { github_url: `${c.repo}@${c.vulnerable_commit}` } : { github_url: url.trim() };
      router.push(`/run/${await startRun(body)}`);
    } catch (e) {
      if (kind === "case" && hasStored) return router.push(`/run/bench-${c.id}`);
      setError(e instanceof Error ? e.message : "Could not start the run.");
      setBusy(null);
    }
  }

  return (
    <div className={s.layout}>
      <section className={`${a.panel} ${s.cases}`}>
        <header className={a.panelHead}>
          <h2 className={a.panelTitle}>BAC-Bench cases</h2>
          <input
            className={s.search}
            type="search"
            placeholder="Filter by repository, GHSA or framework"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            aria-label="Filter cases"
          />
        </header>
        <div className={s.listHead} aria-hidden="true">
          <span>Advisory</span>
          <span>Repository</span>
          <span>Stack</span>
          <span className={s.right}>Size</span>
          <span className={s.right}>Stored run</span>
        </div>
        <div role="radiogroup" aria-label="Benchmark case" className={s.list}>
          {shown.map((x) => (
            <button
              key={x.id}
              type="button"
              role="radio"
              aria-checked={x.id === selected}
              className={s.case}
              onClick={() => setSelected(x.id)}
            >
              <span className={`${s.ghsa} mono`}>{x.ghsa}</span>
              <span className={s.repo}>{repoName(x.repo)}</span>
              <span className={s.stack}>
                {x.framework} · {x.language}
              </span>
              <span className={`${s.size} tnum`}>{x.code_tokens ? `≈${tokens(x.code_tokens)}` : "–"}</span>
              <span className={s.stored}>{stored.includes(x.id) ? <span className={a.chip} data-s="not_scored">ready</span> : <span className={a.chip} data-s="pending">pending</span>}</span>
            </button>
          ))}
          {!shown.length ? <p className={a.empty}>No case matches that filter.</p> : null}
        </div>
      </section>

      <aside className={s.side}>
        <section className={a.panel}>
          <header className={a.panelHead}>
            <h2 className={a.panelTitle}>{c.ghsa}</h2>
            <a className={s.adv} href={c.advisory_url} target="_blank" rel="noreferrer">
              Advisory
            </a>
          </header>
          <div className={a.panelBody}>
            <p className={s.selRepo}>{repoName(c.repo)}</p>
            <dl className={s.facts}>
              <dt>Stack</dt>
              <dd>
                {c.framework}, {c.language}
              </dd>
              <dt>Commit</dt>
              <dd>
                <span className="mono">{shortSha(c.vulnerable_commit)}</span>, before the fix
              </dd>
              <dt>Affected</dt>
              <dd>
                {c.affected_routes.length} route{c.affected_routes.length === 1 ? "" : "s"}
                {c.expected_cwes.length ? `, ${c.expected_cwes.join(", ")}` : ""}
              </dd>
              <dt>Size</dt>
              <dd className="tnum">{c.code_tokens ? `≈${tokens(c.code_tokens)} tokens of code` : "not measured"}</dd>
            </dl>
            <p className={s.disclosed}>Disclosed and fixed upstream: safe to audit in the open.</p>
            <div className={s.actions}>
              <button type="button" className="btn btn-primary" onClick={() => go("case")} disabled={busy !== null || (!WORKER && !hasStored)}>
                <span className="btn-seg">{busy === "case" ? "Opening" : "Play the stored run"}</span>
              </button>
              {WORKER ? (
                <button type="button" className="btn btn-ghost" onClick={() => go("live")} disabled={busy !== null}>
                  <span className="btn-seg">{busy === "live" ? "Starting" : "Run it live"}</span>
                </button>
              ) : null}
            </div>
            {!WORKER && !hasStored ? <p className={s.hint}>No stored run for this case yet. The benchmark is still running.</p> : null}
          </div>
        </section>

        <section className={a.panel}>
          <header className={a.panelHead}>
            <h2 className={a.panelTitle}>Your repository</h2>
            <span className={a.panelNote}>public GitHub only</span>
          </header>
          <form
            className={a.panelBody}
            onSubmit={(e) => {
              e.preventDefault();
              go("url");
            }}
            noValidate
          >
            <label className={s.label} htmlFor="repo-url">
              Repository URL
            </label>
            <input
              id="repo-url"
              className={s.input}
              type="url"
              inputMode="url"
              autoComplete="off"
              spellCheck={false}
              placeholder="https://github.com/owner/repo@main"
              value={url}
              onChange={(e) => setUrl(e.target.value)}
              onBlur={() => url && setTouched(true)}
              aria-invalid={Boolean(urlError)}
              aria-describedby="repo-url-help"
            />
            <p id="repo-url-help" className={urlError ? s.fieldError : s.fieldHelp}>
              {urlError ?? "Default branch unless you add @branch, @tag or @commit."}
            </p>
            <p className={`${a.notice} ${s.banner}`}>
              <span className={a.noticeMark} />
              Audit code you own or are authorized to review. Results are private to this link and deleted after 7 days.
            </p>
            <button type="submit" className={`btn btn-primary ${s.submit}`} disabled={busy !== null}>
              <span className="btn-seg">{busy === "url" ? "Starting" : "Audit this repository"}</span>
            </button>
          </form>
        </section>

        {error ? (
          <p className={`${a.notice} ${a.noticeEmber}`}>
            <span className={a.noticeMark} />
            {error}
          </p>
        ) : null}
      </aside>
    </div>
  );
}
