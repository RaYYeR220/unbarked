# Unbarked web

The site for Unbarked: the landing page, and (next) the live run and the benchmark explorer.

```bash
npm install
npm run dev -- -p 3100
npm run build
```

## The hero

`src/components/hero/RepoScene.tsx` draws the open-webui repository at the vulnerable commit behind
GHSA-26g9-27vm-x3q8 as one volume of points (one point per 8 tokens, 761,310 tokens in 251 files, layered by
directory in pack order) and replays the pipeline over it in a 16.5 s loop: read once, scout, fork, finding,
refute. Every file, route, fork batch and quoted line comes from `src/data/hero.json`.

- `?t=<seconds>` freezes the loop at that moment (used for stills and the video).
- `?bare=1` hides the caption and the finding card.
- `prefers-reduced-motion` shows a single composed frame of the finding.

## Data

- `src/data/cases.json`: the public facts of the 30 BAC-Bench cases (`Case.public()` in `bench/cases.py`, plus a
  size estimate).
- `npm run prebuild` (`scripts/sync-results.mjs`) copies `../results/summary.json`, `scores.json` and a compact
  copy of every `results/<arm>/<case>/<vuln|fixed>.json` into `public/data/`, without the conversation ids. The
  main arm keeps its whole coverage ledger; the other arms keep their findings. `/bench`, `/bench/[case]` and
  the landing table read it at build time; until `summary.json` exists they show "Benchmark running".
- `public/data/` is generated and ignored by git.

## Live runs

`/run/[id]` talks to the worker (`worker/app.py`) at `NEXT_PUBLIC_WORKER_URL`: `GET /runs/{id}` and the
`/runs/{id}/events` stream. Without a worker, `bench-<case>` runs are played back from `public/data/`.

For local work without the worker:

```bash
npm run mock-worker                # http://localhost:8787, replays runs from .fixtures/
echo NEXT_PUBLIC_WORKER_URL=http://localhost:8787 > .env.local
npm run data:fixtures              # optional: fill public/data from .fixtures/ to preview /bench
```

`.fixtures/` holds full RunResult files named `full-<case>-vuln.json`; it is ignored by git, and the next
`npm run build` rebuilds `public/data/` from `../results` only.
