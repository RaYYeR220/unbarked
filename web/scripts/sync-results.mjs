// Copy benchmark results into public/data so the site builds statically.
//
//   node scripts/sync-results.mjs              ../results -> public/data (runs as prebuild)
//   node scripts/sync-results.mjs --fixtures   .fixtures/ -> public/data, for local preview only
//
// public/data is rebuilt from scratch every time, so a fixture preview never survives into a build.

import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { compactRun } from "./lib/runs.mjs";

const WEB = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const RESULTS = path.resolve(WEB, "..", "results");
const FIXTURES = path.join(WEB, ".fixtures");
const OUT = path.join(WEB, "public", "data");
const MAIN_ARM = "full-fork";
const KINDS = new Set(["vuln", "fixed"]);

const useFixtures = process.argv.includes("--fixtures");
const readJson = (p) => JSON.parse(fs.readFileSync(p, "utf8"));
const writeJson = (p, v) => {
  fs.mkdirSync(path.dirname(p), { recursive: true });
  fs.writeFileSync(p, JSON.stringify(v));
};

if (!useFixtures && !fs.existsSync(RESULTS) && fs.existsSync(path.join(OUT, "index.json"))) {
  // Remote builds upload only web/: keep the copy synced before the upload.
  console.log("sync-results: ../results not present, keeping existing public/data");
  process.exit(0);
}
fs.rmSync(OUT, { recursive: true, force: true });
fs.mkdirSync(OUT, { recursive: true });

const index = { source: useFixtures ? "fixtures" : "results", summary: false, scores: false, runs: {} };
const add = (arm, caseId, kind, run) => {
  writeJson(path.join(OUT, "runs", arm, caseId, `${kind}.json`), compactRun(run, { full: arm === MAIN_ARM }));
  index.runs[caseId] ??= {};
  index.runs[caseId][arm] ??= [];
  index.runs[caseId][arm].push(kind);
};

if (useFixtures) {
  // spike runs named full-<case>-vuln.json: pre-benchmark, never shipped
  if (fs.existsSync(FIXTURES)) {
    for (const f of fs.readdirSync(FIXTURES)) {
      const m = f.match(/^full-(.+)-(vuln|fixed)\.json$/);
      if (m) add(MAIN_ARM, m[1], m[2], readJson(path.join(FIXTURES, f)));
    }
  }
} else if (fs.existsSync(RESULTS)) {
  for (const arm of fs.readdirSync(RESULTS)) {
    const armDir = path.join(RESULTS, arm);
    if (!fs.statSync(armDir).isDirectory()) continue;
    for (const caseId of fs.readdirSync(armDir)) {
      const caseDir = path.join(armDir, caseId);
      if (!fs.statSync(caseDir).isDirectory()) continue;
      for (const file of fs.readdirSync(caseDir)) {
        const kind = file.replace(/\.json$/, "");
        if (!KINDS.has(kind)) continue; // repeat runs (vuln-r2.json) stay out of the site
        try {
          const doc = readJson(path.join(caseDir, file));
          add(arm, caseId, kind, doc.run ?? doc);
        } catch (e) {
          console.warn(`skipped ${arm}/${caseId}/${file}: ${e.message}`);
        }
      }
    }
  }
  for (const name of ["summary", "scores"]) {
    const src = path.join(RESULTS, `${name}.json`);
    if (fs.existsSync(src)) {
      writeJson(path.join(OUT, `${name}.json`), readJson(src));
      index[name] = true;
    }
  }
}

writeJson(path.join(OUT, "index.json"), index);
const n = Object.values(index.runs).reduce((a, arms) => a + Object.values(arms).flat().length, 0);
console.log(`public/data: ${n} runs from ${index.source}${index.summary ? ", summary" : ""}${index.scores ? ", scores" : ""}`);
