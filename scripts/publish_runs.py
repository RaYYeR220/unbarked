"""Publish finished main-arm benchmark runs to the worker's bucket so the live view can replay them.

usage: uv run python scripts/publish_runs.py [bucket]
Writes gs://<bucket>/public/<case>/run.json for every results/full-fork/<case>/vuln.json with status ok.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

RESULTS = Path(__file__).resolve().parent.parent / "results" / "full-fork"


def main(bucket: str = "unbarked-runs-9b2c196d") -> None:
    published = 0
    for f in sorted(RESULTS.glob("*/vuln.json")):
        doc = json.loads(f.read_text(encoding="utf-8"))
        run = doc["run"]
        if run.get("status") != "ok":
            continue
        for c in run.get("calls", []):
            c["response_id"] = None
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as tmp:
            json.dump(run, tmp)
        subprocess.run(["gcloud", "storage", "cp", "--quiet", tmp.name, f"gs://{bucket}/public/{f.parent.name}/run.json"],
                       check=True, capture_output=True, shell=sys.platform == "win32")
        Path(tmp.name).unlink(missing_ok=True)
        published += 1
    print(f"published {published} runs to gs://{bucket}/public/")


if __name__ == "__main__":
    main(*sys.argv[1:])
