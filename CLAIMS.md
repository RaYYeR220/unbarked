# What we claim, and how to check it

Every public statement about Unbarked, with the evidence behind it. Tiers:
**REPRODUCIBLE**: a command in this repository regenerates it from scratch.
**VERIFIED-LIVE**: you can see it happen on the live site or API.
**RECORDED**: measured once and stored in `results/`; rerunning gives a similar but not identical number (the model runs at a fixed temperature of 1).
**NOT CLAIMED**: things we do not claim, listed so nobody reads them into the numbers.

## Benchmark

| Claim | Tier | Evidence |
|---|---|---|
| Recall and paired recall per approach on all 30 BAC-Bench advisories (README table) | RECORDED → REPRODUCIBLE | `results/summary.json` is rendered into the README by `scripts/render_results.py`; `uv run unbarked bench run` and `uv run unbarked bench score` regenerate it |
| Out-of-window cases count as misses | REPRODUCIBLE | mlflow and n8n exceed 3.3M tokens after dropping tests, vendored code and client UI; their runs are `status: error, error: out_of_window` with no model call |
| Prompts were developed on three cases only | REPRODUCIBLE | `bench/SPLIT.md`; prompts frozen at git tag `prompts-frozen`; "held-out recall" excludes the three cases |
| Scoring follows the paper's protocol | REPRODUCIBLE | `bench/score.py`: deterministic location gate (implicated files or affected routes), then a blind judge that reads only the finding and the advisory, never the source and never the approach's name |
| The judge's verdicts | RECORDED | `results/judge_cache.jsonl`, one line per finding read, with its one-sentence rationale and the judge model id. The judge is Claude Sonnet 4.6, the same adjudicator model the paper used |
| Cost per run | RECORDED | every model call in `results/<arm>/<case>/<kind>.json` → `calls[]` has input, cached, output and reasoning tokens, latency and list-price cost ($0.10/M input, $0.01/M cached, $0.50/M output) |
| Forks reuse the scout's context from the prefix cache | RECORDED | in every main-approach run, `calls[]` for `fork-*` show `cached_tokens` close to `input_tokens` |
| The baselines differ from the main approach only in what each fork sees | REPRODUCIBLE | `unbarked/pipeline.py` `audit(context=...)`: the retrieval approach reuses the main run's scout and route inventory, runs the same forks, refute pass and ranking, and replaces only each fork's input with a 128K BM25 selection (`unbarked/retrieve.py`) |
| Published comparison rows (CodeQL, Semgrep, plain agent, Absentia) | quoted | Table 2 of the paper ([arXiv 2610.00977](https://arxiv.org/abs/2610.00977)); not rerun here |

## Product

| Claim | Tier | Evidence |
|---|---|---|
| Every finding's quotes are checked against the real file lines | REPRODUCIBLE | `unbarked/citations.py`: every quoted line must match consecutive lines of the cited file (whitespace-normalized; only the first and last line may be truncated; gaps only where the quote says `...`); one-line quotes shorter than 10 characters never verify. Findings show "quote verified · Lx–Ly" only when this holds |
| A refutation drops a finding only with quoted blocking code | REPRODUCIBLE | `unbarked/pipeline.py` `_refute` |
| Live runs and replays | VERIFIED-LIVE | https://unbarked.vercel.app/run (benchmark cases replay stored runs; "Re-run live" audits the vulnerable commit again) |
| Visitor runs on other repositories are private and deleted after 7 days | VERIFIED-LIVE | unguessable run ids, never listed; storage bucket lifecycle rule on `private/` |
| GitHub Action, SARIF, MCP server | REPRODUCIBLE | `action/action.yml`, `unbarked/report.py`, `unbarked/mcp_server.py`; tests in `tests/` |

## Run details worth knowing

- Two model ids appear in `calls[].model`: `subq-savant-1.4` and `subq-savant-latest`. The alias pointed to `subq-savant-1.4` (the only Savant version available in December 2026). Some runs used the alias because it has its own concurrency pool; it is the same model.
- A few runs ended `partial`: a fork call failed after retries, or the scout ran out of output room. Their completed forks still count for recall. Paired credit requires a completed (`ok`) audit of the fixed commit; `paired_evaluable` in `results/summary.json` says for how many cases that holds. Runs that failed outright were rerun with the same frozen prompts.
- A bug we found and fixed during the benchmark: quote verification and the retrieval index were cached by the Python object id of the repository pack, and ids can be reused after a pack is freed. Runs before the fix could check quotes against the previous case's code. The retrieval approach was rerun from scratch after the fix. For runs recorded before it, every stored quote was re-checked against the correct commit with the current verifier (`python -m bench.reverify`; runs carry `pack.reverified: true`). The refute and ranking decisions those runs made at the time were not recomputed.
- Snap probabilities rank findings within a run. On this benchmark the disclosed bug is not always near the top: see `true_rank_top1/3/5` in `results/summary.json`.

## Not claimed

- That findings outside the 30 disclosed advisories are vulnerabilities. Unbarked reports other gaps in these applications; they are not triaged and we did not report them to maintainers.
- A precision number. Like the paper, we measure recall on disclosed advisories and silence on their fixed commits; we did not hand-verify every other finding.
- That results would be identical on a rerun (fixed temperature of 1).
- Anything about languages or frameworks outside the benchmark (Python, TypeScript, JavaScript web backends).
- A tool-using 128K agent baseline: the harness supports it (`tool-fork`), but it was not run for this release.
