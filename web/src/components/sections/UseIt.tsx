"use client";

import { useState } from "react";
import s from "./UseIt.module.css";

const SNIPPETS = [
  {
    id: "cli",
    title: "Audit a repository",
    body: "One command. Writes an HTML report, SARIF and the full run.",
    file: "terminal",
    code: `uv tool install git+https://github.com/RaYYeR220/unbarked
export SUBQ_API_KEY=...            # console.subq.ai
unbarked audit https://github.com/owner/repo
# -> unbarked-report/report.html, findings.sarif, run.json`,
  },
  {
    id: "action",
    title: "Gate every pull request",
    body: "Audits the base and the head, comments with routes the change leaves unguarded, and fails the check on a new gap.",
    file: ".github/workflows/unbarked.yml",
    code: `on: pull_request
permissions: { contents: read, pull-requests: write, security-events: write }
jobs:
  authz:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: RaYYeR220/unbarked/action@v0.1.0
        with:
          subq-api-key: \${{ secrets.SUBQ_API_KEY }}`,
  },
  {
    id: "mcp",
    title: "Ask from your coding agent",
    body: "An MCP server with audit_repo, explain_route and ask_authz, each answered with the whole repository in view.",
    file: "mcp config",
    code: `{ "mcpServers": { "unbarked": {
    "command": "uvx",
    "args": ["--from", "git+https://github.com/RaYYeR220/unbarked", "python", "-m", "unbarked.mcp_server"],
    "env": { "SUBQ_API_KEY": "..." } } } }`,
  },
];

export function UseIt() {
  const [active, setActive] = useState(0);
  const [copied, setCopied] = useState<string | null>(null);
  const snip = SNIPPETS[active];

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(snip.code);
      setCopied(snip.id);
      window.setTimeout(() => setCopied((c) => (c === snip.id ? null : c)), 1600);
    } catch {
      setCopied(null);
    }
  };

  return (
    <section id="use" className={s.section}>
      <div className="container-x">
        <header className={s.head}>
          <h2 className="h2">Use it where the code is</h2>
          <p className="lead">From a terminal, on every pull request, or inside the agent that is writing the code.</p>
        </header>
        <div className={s.grid}>
          <div className={s.tabs} role="tablist" aria-label="Ways to run Unbarked">
            {SNIPPETS.map((sn, i) => (
              <button
                key={sn.id}
                role="tab"
                id={`tab-${sn.id}`}
                aria-selected={i === active}
                aria-controls={`panel-${sn.id}`}
                tabIndex={i === active ? 0 : -1}
                className={s.tab}
                onClick={() => setActive(i)}
                onKeyDown={(e) => {
                  if (e.key === "ArrowDown" || e.key === "ArrowRight") {
                    e.preventDefault();
                    const n = (i + 1) % SNIPPETS.length;
                    setActive(n);
                    document.getElementById(`tab-${SNIPPETS[n].id}`)?.focus();
                  }
                  if (e.key === "ArrowUp" || e.key === "ArrowLeft") {
                    e.preventDefault();
                    const n = (i + SNIPPETS.length - 1) % SNIPPETS.length;
                    setActive(n);
                    document.getElementById(`tab-${SNIPPETS[n].id}`)?.focus();
                  }
                }}
              >
                <span className={s.tabTitle}>{sn.title}</span>
                <span className={s.tabBody}>{sn.body}</span>
              </button>
            ))}
          </div>
          <div className={s.panel} role="tabpanel" id={`panel-${snip.id}`} aria-labelledby={`tab-${snip.id}`}>
            <div className={s.panelBar}>
              <span className="mono">{snip.file}</span>
              <button type="button" className={s.copy} onClick={copy}>
                {copied === snip.id ? "Copied" : "Copy"}
              </button>
            </div>
            <pre className={s.code}>
              <code>{snip.code}</code>
            </pre>
          </div>
        </div>
      </div>
    </section>
  );
}
