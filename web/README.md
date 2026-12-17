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

## Benchmark table

`src/components/sections/WhyOneRequest.tsx` reads `src/data/summary.json` at build time (the file written by
`unbarked bench score`). Until it exists, the table shows the published BAC-Bench baselines and a
"Benchmark running" note.
