"""Web Admin "Next:" fetch time follows the real fetch schedule.

fetch-highlights.yml has no GitHub cron: cron-job.org dispatches it every
cadenceMin minutes (pipeline-jobs.json). The admin used to compute the next run
from a stale "0 */4 * * *" cron. nextFetchTime() is pure, so it is pulled out of
admin.html and run under node when node is installed.
"""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
ADMIN = (ROOT / "admin.html").read_text(encoding="utf-8")


def js_function(name: str) -> str:
    start = ADMIN.index(f"function {name}(")
    depth, i = 0, ADMIN.index("{", start)
    while True:
        c = ADMIN[i]
        depth += c == "{"
        depth -= c == "}"
        i += 1
        if depth == 0:
            return ADMIN[start:i]


def test_no_four_hour_assumption_left():
    assert "*/4" not in ADMIN
    assert "/ 4) + 1) * 4)" not in ADMIN
    assert "nextFetchTimeUTC" not in ADMIN


def test_next_fetch_reads_the_cadence_from_pipeline_jobs():
    body = js_function("renderNextFetch")
    assert "cadenceMin" in body and "FETCH_WORKFLOW_FILE" in body
    assert "const FETCH_WORKFLOW_FILE = 'fetch-highlights.yml';" in ADMIN
    jobs = json.loads((ROOT / "pipeline-jobs.json").read_text(encoding="utf-8"))["jobs"]
    assert next(j for j in jobs if j["file"] == "fetch-highlights.yml")["cadenceMin"] == 5
    # Re-rendered once the run data arrives.
    assert re.search(r"renderWorkflowStatus\(\);\s*renderNextFetch\(\);\s*\}", ADMIN)


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_next_fetch_time_values():
    script = js_function("nextFetchTime") + """
const MIN = 60000, now = Date.UTC(2026, 11, 8, 15, 2, 30);
const out = {
  afterRun: nextFetchTime(now, Date.UTC(2026, 11, 8, 15, 0, 0), 5) - now,
  overdue:  nextFetchTime(now, Date.UTC(2026, 11, 8, 14, 50, 0), 5) - now,
  noRun:    nextFetchTime(now, null, 5) - now,
  noRunNaN: nextFetchTime(now, NaN, 5) - now,
  noCadence: nextFetchTime(now, Date.UTC(2026, 11, 8, 15, 0, 0), null),
  zero:     nextFetchTime(now, null, 0),
};
console.log(JSON.stringify(out));
"""
    res = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True)
    out = json.loads(res.stdout)
    assert out["afterRun"] == 150_000          # 15:05:00 - 15:02:30
    assert out["overdue"] < 0                  # last run 14:50 -> due since 14:55
    assert out["noRun"] == 150_000             # next 5-min boundary
    assert out["noRunNaN"] == 150_000
    assert out["noCadence"] is None and out["zero"] is None
