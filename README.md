# Unbarked

**Find the authorization check that isn't there.**

In Open WebUI, sharing a chat quietly shared every file attached to it, with read, write and delete rights for anyone who could reach the file id ([GHSA-26g9-27vm-x3q8](https://github.com/open-webui/open-webui/security/advisories/GHSA-26g9-27vm-x3q8)). Nothing in the eight affected routes looked wrong on its own. The bug was a check that every sibling route relied on and this branch never made.

Missing checks don't leave a line to grep for. To say "this route is unprotected", you have to know every middleware, dependency, base class and policy helper in the application, and how the route's siblings are guarded. Unbarked reads the whole codebase in one long-context request to **SubQ Savant**, maps every route and the guard in front of it, and reports the routes whose authorization is missing or weaker than their siblings', each with verified code citations, a calibrated probability and a proposed patch.

**On BAC-Bench (30 real broken-access-control advisories from 2025–26, each with a vulnerable and a fixed commit), Unbarked found 21 of 30 and stayed silent on the fix for 17, reading each whole backend (median 861K tokens, up to 3.26M) for a median $0.46 per audit at list price. The same harness given a 128K retrieved slice instead of the whole repository found 18 and stayed silent on 12. CodeQL and Semgrep found none; the paper's route-by-route agent scaffold found 19 at a median $44 per repository.** Forks read 99% of their input from the prefix cache.

<!-- results:start -->
| | Recall (vulnerable commit) | Paired (silent on fix) | Held-out recall | Findings / case | True bug in top 3 | List-price cost |
|---|---|---|---|---|---|---|
| **Unbarked** (whole repo in context, forks + refute + Snap) | 21/30 | 17/30 (27 checkable) | 19/27 | 28.9 | 7 | $24.59 |
| Same harness, 128K retrieved context (BM25) | 18/30 | 12/30 (22 checkable) | 16/27 | 24.5 | 8 | $20.16 |
| Savant, whole repo, one request | 14/30 | 14/30 (28 checkable) | 13/27 | 8.3 | 10 | $6.04 |
| Savant, 128K retrieved context, one request | 12/30 | 10/30 (28 checkable) | 11/27 | 4.5 | 12 | $1.34 |
| CodeQL (paper) | 0/30 | 0/30 | | | | |
| Semgrep (paper) | 0/30 | 0/30 | | | | |
| Plain LLM agent, 200 turns (paper) | 3/30 | 3/30 | | | | |
| Absentia (paper) | 19/30 | 17/30 | | | | |
<!-- results:end -->

## How Savant is used

Savant does all the long-context work. Every request below sees the **entire** repository: 0.1M to 1.8M tokens for the benchmark apps, up to 3.3M per request.

| Step | Model | What it sees | What it returns |
|---|---|---|---|
| **Scout** | Savant | the whole repository, once | the authorization model: principals, roles, ownership, every guard with a quote, and the regexes that find every route declaration |
| **Inventory** | (code) | the scout's patterns | every route with file and line: the coverage ledger |
| **Forks** | Savant ×K | the whole repository, inherited from the scout through `previous_response_id`, served from the prefix cache | one verdict per route (cleared / flagged / unsure), judged against sibling routes on the same resource |
| **Refute** | Savant | the whole repository, inherited | for each flagged route, a quoted check elsewhere that blocks it, or nothing |
| **Verify** | (code) | the repository files | every quote resolved to real lines; unverifiable evidence is marked as such |
| **Rank** | Snap | the claim and the verified code only | a calibrated probability, severity and CWE for each surviving finding |
| **Fix** | Savant | the whole repository, inherited | a minimal patch; the route is re-audited on the patched code |

Forks are the point of the harness. A typical sub-agent starts with a short brief and a few files; each Unbarked fork starts with the whole application. Branching from one `previous_response_id` gives every fork the scout's full conversation without re-uploading the repository, and the shared prefix is billed at the cached rate ($0.01 per million tokens), so twenty whole-repository readers cost about as much as one.

Why not retrieval: a retriever needs something to match. A missing ownership check has no text; the evidence is the absence of a line that sibling routes have, somewhere else in the codebase. The benchmark below runs the same harness with a 128K retrieved context instead of the whole repository to measure exactly that.

## Quick start

```bash
uv tool install git+https://github.com/RaYYeR220/unbarked
export SUBQ_API_KEY=...            # console.subq.ai
unbarked audit https://github.com/open-webui/open-webui@4d2f18981051205016bd24d39521e25a33581225
# -> unbarked-report/report.html, findings.sarif, run.json
```

Local checkouts work too (`unbarked audit .`). `--single` runs one request with no forks; `--fix` proposes patches for the top findings; `--budget-usd` caps spend.

### Pull-request gate

```yaml
# .github/workflows/unbarked.yml
on: pull_request
permissions: { contents: read, pull-requests: write, security-events: write }
jobs:
  authz:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: RaYYeR220/unbarked/action@v0.1.0
        with:
          subq-api-key: ${{ secrets.SUBQ_API_KEY }}
```

The Action audits the base and head commits (the base run is cached by commit), comments with routes the change leaves unguarded, uploads SARIF to code scanning, and fails the check on a new gap.

### For coding agents (MCP)

```json
{ "mcpServers": { "unbarked": {
    "command": "uvx",
    "args": ["--from", "git+https://github.com/RaYYeR220/unbarked", "python", "-m", "unbarked.mcp_server"],
    "env": { "SUBQ_API_KEY": "..." } } } }
```

Tools: `audit_repo`, `explain_route`, `ask_authz` (one question about who may do what, answered with the whole repository in view).

## Reproduce the benchmark

```bash
uv sync
uv run unbarked bench run --arms full-fork,full-single,rag-fork,tool-fork,rag-single
uv run unbarked bench score          # gate + blind judge, writes results/summary.json
uv run python scripts/render_results.py
```

Cases are fetched at a pinned commit of the BAC-Bench data ([Absentia, arXiv 2610.00977](https://arxiv.org/abs/2610.00977)); the authors' answer key is used for scoring and never stored in this repository. Scoring follows the paper: a deterministic location gate, then a blind judge (Claude Sonnet 4.6, as in the paper) that reads only the finding and the advisory. Paired recall requires flagging the vulnerable commit and staying silent on the fixed one. See [JUDGES.md](JUDGES.md) for a five-minute review path and [CLAIMS.md](CLAIMS.md) for what each number does and does not show.

## Honest limits

- Repositories larger than the window (over 3.3M tokens after dropping tests, vendored code and client UI) are not audited; in the benchmark they count as misses.
- Savant runs at a fixed temperature of 1, so runs differ; the benchmark reports repeat runs on the small-repository subset.
- Findings outside the 30 disclosed advisories are not triaged or claimed as vulnerabilities.
- Repository content is untrusted input to the model. File boundaries use a per-run nonce and the prompts treat code as data, but a hostile repository can still try to argue its way past an audit.

## License

MIT
