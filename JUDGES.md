# Review Unbarked in five minutes

1. **Watch it work (1 min).** Open the live site, press **Run it live** and pick any benchmark case. The page replays a stored run event by event: the whole-repository read, the route inventory, the forks, the refute pass and the ranked findings. Every finding links to the verified lines of code it cites. Press **Re-run live** to start a fresh audit on our key, or paste a public GitHub URL to audit your own repository (private result, deleted after 7 days).

2. **Check the headline number (2 min).** `results/summary.json` holds the benchmark summary the README table is rendered from. Each case's raw run is in `results/<arm>/<case>/<vuln|fixed>.json`, including every model call with its token counts, cached tokens, latency and list-price cost. `results/scores.json` has the gate-and-judge verdict per case; `results/judge_cache.jsonl` has the judge's one-line rationale for every finding it read.

3. **See that long context is the variable (1 min).** In the results table, compare **Unbarked** (forks that inherit the whole repository) with **Same harness, 128K retrieved context**. Prompts, harness, model, refute pass and scoring are identical; only what each fork can see changes.

4. **Verify one finding by hand (1 min).** Pick a detected case, open the cited file at the vulnerable commit on GitHub, then open the fix commit: the upstream patch adds the check that the finding says is missing.

5. **Reproduce.** `uv sync && uv run unbarked bench run --cases <case-id>` reruns any case (the model runs at a fixed temperature, so expect small differences); `uv run unbarked bench score` rescores everything.

What each number does and does not show: [CLAIMS.md](CLAIMS.md).
