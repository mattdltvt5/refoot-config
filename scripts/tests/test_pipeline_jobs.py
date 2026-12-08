"""pipeline-jobs.json stays in step with .github/workflows/.

The Web Admin's Pipeline runs panel reads pipeline-jobs.json: an `active` job
turns red OVERDUE when it hasn't run for cadenceMin + graceMin, a `paused` job
is shown muted ("Paused · reason · next: edition") and is never overdue. So:

  (a) every listed job points at a workflow file that exists;
  (b) a paused job has no live (uncommented) `schedule:` trigger - if its cron
      comes back, the entry must go back to active;
  (c) an active job that runs on a schedule has one. fetch-highlights.yml is the
      one active job with no `schedule:` by design: an external scheduler
      (cron-job.org) dispatches it every ~5 min (see that workflow's `on:`).

No YAML library is installed, so `schedule:` is found line by line inside the
`on:` block, skipping commented lines.
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = ROOT / ".github" / "workflows"
JOBS_DOC = json.loads((ROOT / "pipeline-jobs.json").read_text(encoding="utf-8"))
JOBS = JOBS_DOC["jobs"]

# Active jobs triggered from outside GitHub's scheduler (no `schedule:` expected).
EXTERNALLY_DISPATCHED = {"fetch-highlights.yml"}


def has_live_schedule(workflow_text: str) -> bool:
    """True when the workflow's `on:` block has an uncommented `schedule:` key."""
    in_on = False
    for raw in workflow_text.splitlines():
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        if re.match(r"^on:\s*(#.*)?$", raw) or re.match(r'^"?on"?:\s*(#.*)?$', raw):
            in_on = True
            continue
        if in_on and re.match(r"^\S", raw):  # next top-level key ends the block
            break
        if in_on and re.match(r"^\s+schedule:", raw):
            return True
    return False


def test_schema():
    assert JOBS, "pipeline-jobs.json lists no jobs"
    for job in JOBS:
        for key in ("file", "label", "cadenceMin", "graceMin", "state"):
            assert key in job, (job.get("file"), key)
        assert job["state"] in ("active", "paused"), job
        if job["state"] == "paused":
            assert job.get("pausedReason"), job["file"]


def test_every_job_points_at_an_existing_workflow():
    missing = [j["file"] for j in JOBS if not (WORKFLOWS / j["file"]).is_file()]
    assert not missing, missing


def test_paused_jobs_have_no_live_schedule():
    live = [j["file"] for j in JOBS if j["state"] == "paused"
            and has_live_schedule((WORKFLOWS / j["file"]).read_text(encoding="utf-8"))]
    assert not live, f"paused in pipeline-jobs.json but scheduled: {live} - set state to active"


def test_active_scheduled_jobs_have_a_live_schedule():
    unscheduled = [j["file"] for j in JOBS if j["state"] == "active"
                   and j["file"] not in EXTERNALLY_DISPATCHED
                   and not has_live_schedule((WORKFLOWS / j["file"]).read_text(encoding="utf-8"))]
    assert not unscheduled, f"active but no schedule: {unscheduled} - pause them or restore the cron"


def cron_cadence_min(workflow_text: str) -> "int | None":
    """Minutes between runs of the workflow's live cron(s): 1440 for a daily
    `M H * * *`, 10080 for a weekly `M H * * D`; None when not scheduled."""
    crons = []
    for raw in workflow_text.splitlines():
        code = re.sub(r"(^|\s)#.*$", "", raw)
        m = re.search(r"-\s*cron:\s*['\"]([^'\"]+)['\"]", code)
        if m:
            crons.append(m.group(1).split())
    if not crons:
        return None
    assert len(crons) == 1, f"several crons: {crons} - extend cron_cadence_min"
    minute, hour, dom, month, dow = crons[0]
    assert minute.isdigit() and hour.isdigit() and dom == "*" and month == "*", crons[0]
    return 1440 if dow == "*" else 10080


def test_every_scheduled_workflow_is_monitored_with_its_real_cadence():
    """The Pipeline runs panel watches every workflow GitHub runs on a schedule,
    at the cadence its cron really has (plus fetch, dispatched externally)."""
    listed = {j["file"]: j for j in JOBS}
    for wf in sorted(WORKFLOWS.glob("*.yml")):
        text = wf.read_text(encoding="utf-8")
        if not has_live_schedule(text):
            continue
        assert wf.name in listed, f"{wf.name} runs on a schedule but is not in pipeline-jobs.json"
        assert listed[wf.name]["cadenceMin"] == cron_cadence_min(text), wf.name
    assert listed["fetch-highlights.yml"]["cadenceMin"] == 5   # cron-job.org dispatch


def test_copa_is_paused_until_the_next_edition():
    copa = next(j for j in JOBS if j["file"] == "sync-copa-tournament.yml")
    assert copa["state"] == "paused"
    assert copa["nextExpected"] == "Copa América 2028 (9 Jun to 9 Jul 2028)"


# The checker itself: commented crons don't count, live ones do.
def test_schedule_checker():
    off = "on:\n  # schedule:\n  #   - cron: '0 5 * * 1'\n  workflow_dispatch:\n\njobs:\n  a:\n"
    on = "on:\n  schedule:\n    - cron: '0 5 * * 1'\n  workflow_dispatch:\n\njobs:\n  a:\n"
    later = "on:\n  workflow_dispatch:\njobs:\n  schedule:\n"  # a job named schedule is not a trigger
    assert not has_live_schedule(off)
    assert has_live_schedule(on)
    assert not has_live_schedule(later)


# The admin reads the config instead of a hard-coded list, and paused rows are calm.
ADMIN = (ROOT / "admin.html").read_text(encoding="utf-8")


def test_admin_reads_pipeline_jobs_json():
    assert "MONITORED_WORKFLOWS" not in ADMIN
    assert "const PIPELINE_JOBS_FILE   = 'pipeline-jobs.json';" in ADMIN
    assert "fetch(PIPELINE_JOBS_FILE + '?_=' + Date.now(), { cache: 'no-store' })" in ADMIN
    assert "err.textContent = \"Couldn't load \" + PIPELINE_JOBS_FILE;" in ADMIN


def test_admin_paused_rows_are_never_overdue_and_muted():
    assert "if (cfg.state === 'paused') {" in ADMIN
    assert "dot = 'var(--status-paused)';" in ADMIN
    assert "--status-paused: var(--muted);" in ADMIN
    assert "console.warn('pipeline-jobs.json: unknown state" in ADMIN
