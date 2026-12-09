"""The shared YouTube quota tracker (scripts/youtube_quota.py + quota_sync.py).

Pins: the Pacific quota day in PST and PDT, per-job/per-method recording,
budget refusal, the fetch reserve, the additive merge of two runners (also
through a real push race on a temp git remote), the legacy tracker carried
over, quota-config.json itself, and the workflow wiring (concurrency group,
the Record step, schedules clear of the reset).
"""
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import quota_sync  # noqa: E402
import youtube_quota as yq  # noqa: E402
from youtube_quota import QuotaCapReached, QuotaTracker  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
WORKFLOWS = REPO / ".github" / "workflows"

CONFIG = {
    "daily_limit": 10000,
    "fetch_job": "fetch-highlights",
    "fetch_reserve": 6000,
    "jobs": {"fetch-highlights": 8000, "backfill-highlights": 4000, "gap-finder": 150,
             "find-channel-candidates": 5050},
    "unit_costs": dict(yq.DEFAULT_UNIT_COSTS),
}


def utc(*a):
    return datetime(*a, tzinfo=timezone.utc)


def tracker(tmp_path, job, now, *, base=None, run="run.json", config=CONFIG):
    tp = tmp_path / "quota-tracker.json"
    if base is not None:
        tp.write_text(json.dumps(base), encoding="utf-8")
    return QuotaTracker(now, job=job, config=config, tracker_path=tp, run_path=tmp_path / run)


def v2(day, jobs):
    """A v2 tracker whose current day holds {job: {method: units}}."""
    return yq.days_to_tracker({day: jobs}, now=utc(2026, 12, 8, 12))


# ── Pacific quota day ──────────────────────────────────────────────────────────

@pytest.mark.parametrize("instant, day", [
    # PST (UTC-8): the day turns at 08:00 UTC.
    (utc(2026, 12, 8, 7, 59, 59), "2026-12-07"),
    (utc(2026, 12, 8, 8, 0), "2026-12-08"),
    # PDT (UTC-7): the day turns at 07:00 UTC.
    (utc(2026, 7, 15, 6, 59, 59), "2026-07-14"),
    (utc(2026, 7, 15, 7, 0), "2026-07-15"),
    # UTC midnight is NOT a boundary.
    (utc(2026, 12, 8, 0, 0), "2026-12-07"),
    (utc(2026, 7, 15, 0, 0), "2026-07-14"),
])
def test_units_are_recorded_under_the_pacific_day(tmp_path, instant, day):
    q = tracker(tmp_path, "gap-finder", instant)
    q.check("channels.list")
    q.increment(method="channels.list")
    assert yq.load_run_days(tmp_path / "run.json") == {day: {"gap-finder": {"channels.list": 1}}}


def test_naive_datetime_is_read_as_utc():
    assert yq.youtube_quota_day(datetime(2026, 12, 8, 7, 59)) == "2026-12-07"


# ── Recording by job and method ─────────────────────────────────────────────────

def test_records_per_job_and_method_with_unit_costs(tmp_path):
    q = tracker(tmp_path, "find-channel-candidates", utc(2026, 12, 8, 12))
    q.increment(method="search.list")
    q.increment(method="channels.list")
    q.increment(method="search.list")
    assert q.job_units == 201 and q.run_units == 201
    assert yq.load_run_days(tmp_path / "run.json") == {
        "2026-12-08": {"find-channel-candidates": {"search.list": 200, "channels.list": 1}}}


def test_unknown_method_is_an_error(tmp_path):
    with pytest.raises(ValueError):
        tracker(tmp_path, "gap-finder", utc(2026, 12, 8, 12)).cost("search.insert")


def test_scripts_never_write_the_tracked_file(tmp_path):
    base = v2("2026-12-08", {"fetch-highlights": {"playlistItems.list": 10}})
    q = tracker(tmp_path, "fetch-highlights", utc(2026, 12, 8, 12), base=base)
    before = (tmp_path / "quota-tracker.json").read_bytes()
    q.increment(method="videos.list")
    assert (tmp_path / "quota-tracker.json").read_bytes() == before
    assert q.units_used == 11


def test_second_process_on_the_same_runner_counts_the_first(tmp_path):
    now = utc(2026, 12, 8, 12)
    a = tracker(tmp_path, "fetch-highlights", now)
    for _ in range(3):
        a.increment()
    b = tracker(tmp_path, "fetch-highlights", now)        # same run file
    assert b.job_units == 3
    b.increment(method="videos.list")
    assert yq.load_run_days(tmp_path / "run.json")["2026-12-08"]["fetch-highlights"] == {
        "playlistItems.list": 3, "videos.list": 1}


# ── Budget refusal ───────────────────────────────────────────────────────────────

def test_job_budget_refuses_the_call_that_would_exceed_it(tmp_path):
    base = v2("2026-12-08", {"gap-finder": {"playlistItems.list": 149}})
    q = tracker(tmp_path, "gap-finder", utc(2026, 12, 8, 12), base=base)
    assert q.can_spend("playlistItems.list")
    q.check("playlistItems.list")                  # 149 + 1 = 150: allowed
    with pytest.raises(QuotaCapReached):
        q.increment(method="playlistItems.list")   # recorded, then nothing left -> stop
    assert q.job_units == 150
    assert not q.can_spend("playlistItems.list")
    with pytest.raises(QuotaCapReached, match="gap-finder budget"):
        q.check("playlistItems.list")
    assert q.remaining() == 0 and q.over_incremental_cap


def test_search_is_refused_when_its_100_units_do_not_fit(tmp_path):
    base = v2("2026-12-08", {"find-channel-candidates": {"search.list": 5000}})
    no_reserve = {**CONFIG, "fetch_reserve": 0}
    q = tracker(tmp_path, "find-channel-candidates", utc(2026, 12, 8, 12), base=base,
                config=no_reserve)
    assert q.can_spend("channels.list")                 # 5001 <= 5050
    with pytest.raises(QuotaCapReached):
        q.check("search.list")                           # 5100 > 5050


def test_unknown_job_is_refused(tmp_path):
    q = tracker(tmp_path, "some-new-job", utc(2026, 12, 8, 12))
    with pytest.raises(QuotaCapReached, match="no budget"):
        q.check("playlistItems.list")


def test_daily_limit_binds_every_job_including_fetch(tmp_path):
    base = v2("2026-12-08", {"fetch-highlights": {"playlistItems.list": 7000},
                             "backfill-highlights": {"playlistItems.list": 3000}})
    q = tracker(tmp_path, "fetch-highlights", utc(2026, 12, 8, 12), base=base)
    with pytest.raises(QuotaCapReached, match="daily limit"):
        q.check("playlistItems.list")


def test_legacy_cap_argument_still_stops_on_job_units(tmp_path):
    q = tracker(tmp_path, "fetch-highlights", utc(2026, 12, 8, 12))
    q.increment(2)
    with pytest.raises(QuotaCapReached, match="cap reached"):
        q.increment(2)


def test_other_jobs_spending_does_not_eat_fetch_budget(tmp_path):
    base = v2("2026-12-08", {"backfill-highlights": {"playlistItems.list": 1500}})
    q = tracker(tmp_path, "fetch-highlights", utc(2026, 12, 8, 12), base=base)
    assert q.remaining() == 8000     # its own budget; daily limit leaves 8500


# ── Fetch reserve ─────────────────────────────────────────────────────────────────

def test_reserve_is_held_for_fetch_against_every_other_job(tmp_path):
    # Fetch has used 1000 of its 6000 reserve -> 5000 still held: others may take
    # the day to 10000 - 5000 = 5000 units in all.
    base = v2("2026-12-08", {"fetch-highlights": {"playlistItems.list": 1000},
                             "backfill-highlights": {"playlistItems.list": 3999}})
    big_backfill = {**CONFIG, "jobs": {**CONFIG["jobs"], "backfill-highlights": 9000}}
    q = tracker(tmp_path, "backfill-highlights", utc(2026, 12, 8, 12), base=base,
                config=big_backfill)
    q.check("playlistItems.list")                     # total 5000: allowed
    with pytest.raises(QuotaCapReached):
        q.increment(method="playlistItems.list")      # reserve reached -> stop
    with pytest.raises(QuotaCapReached, match="fetch reserve"):
        q.check("playlistItems.list")
    assert q.job_units == 4000                        # 3999 + 1


def test_reserve_shrinks_as_fetch_spends_it(tmp_path):
    base = v2("2026-12-08", {"fetch-highlights": {"playlistItems.list": 6000}})
    q = tracker(tmp_path, "gap-finder", utc(2026, 12, 8, 12), base=base)
    assert q.can_spend("playlistItems.list")          # reserve used up by fetch itself
    assert q.remaining() == 150


def test_fetch_itself_may_use_the_reserve(tmp_path):
    base = v2("2026-12-08", {"backfill-highlights": {"playlistItems.list": 4000}})
    f = tracker(tmp_path, "fetch-highlights", utc(2026, 12, 8, 12), base=base)
    g = tracker(tmp_path, "gap-finder", utc(2026, 12, 8, 12), base=base, run="g.json")
    assert f.can_spend("playlistItems.list") and f.remaining() == 6000
    assert not g.can_spend("playlistItems.list")      # 4001 > 10000 - 6000


def test_reserve_resets_with_the_pacific_day(tmp_path):
    base = v2("2026-12-07", {"fetch-highlights": {"playlistItems.list": 100},
                             "backfill-highlights": {"playlistItems.list": 4000}})
    late = tracker(tmp_path, "gap-finder", utc(2026, 12, 8, 7, 59), base=base)
    assert not late.can_spend("playlistItems.list")   # still 2026-12-07 (PST)
    early = tracker(tmp_path, "gap-finder", utc(2026, 12, 8, 8, 0), base=base, run="r2.json")
    assert early.can_spend("playlistItems.list") and early.units_used == 0


# ── Additive merge ─────────────────────────────────────────────────────────────

def test_two_runs_from_the_same_base_both_keep_their_units(tmp_path):
    base = v2("2026-12-08", {"fetch-highlights": {"playlistItems.list": 500}})
    run_a = {"2026-12-08": {"fetch-highlights": {"playlistItems.list": 40, "videos.list": 2}}}
    run_b = {"2026-12-08": {"gap-finder": {"channels.list": 7}},
             "2026-12-07": {"gap-finder": {"playlistItems.list": 3}}}
    after_a = yq.merge_tracker(base, run_a, now=utc(2026, 12, 8, 12))
    after_both = yq.merge_tracker(after_a, run_b, now=utc(2026, 12, 8, 12))
    assert after_both["date"] == "2026-12-08"
    assert after_both["units_used"] == 549
    assert after_both["jobs"] == {
        "fetch-highlights": {"units": 542, "methods": {"playlistItems.list": 540, "videos.list": 2}},
        "gap-finder": {"units": 7, "methods": {"channels.list": 7}},
    }
    assert after_both["history"]["2026-12-07"]["units_used"] == 3
    # Order does not matter.
    other = yq.merge_tracker(yq.merge_tracker(base, run_b, now=utc(2026, 12, 8, 12)), run_a,
                             now=utc(2026, 12, 8, 12))
    assert {k: v for k, v in other.items() if k != "last_updated"} == \
           {k: v for k, v in after_both.items() if k != "last_updated"}


def test_legacy_tracker_units_are_kept_as_unattributed(tmp_path):
    legacy = {"date": "2026-12-08", "day_basis": "America/Los_Angeles",
              "units_used": 6200, "last_updated": "2026-12-08T15:00:00Z"}
    merged = yq.merge_tracker(legacy, {"2026-12-08": {"gap-finder": {"channels.list": 1}}},
                              now=utc(2026, 12, 8, 16))
    assert merged["schema_version"] == 2 and merged["units_used"] == 6201
    assert merged["jobs"]["unattributed"] == {"units": 6200, "methods": {"unknown": 6200}}


def test_legacy_units_count_toward_fetch_so_it_stops_where_it_did(tmp_path):
    legacy = {"date": "2026-12-08", "day_basis": "America/Los_Angeles",
              "units_used": 8000, "last_updated": "2026-12-08T15:00:00Z"}
    f = tracker(tmp_path, "fetch-highlights", utc(2026, 12, 8, 16), base=legacy)
    assert f.job_units == 8000 and f.over_incremental_cap


def test_history_keeps_two_weeks():
    days = {f"2026-11-{d:02d}": {"fetch-highlights": {"playlistItems.list": d}} for d in range(1, 31)}
    t = yq.days_to_tracker(days, now=utc(2026, 11, 30, 12))
    assert t["date"] == "2026-11-30" and len(t["history"]) == yq.HISTORY_DAYS
    assert yq.tracker_days(t)["2026-11-29"] == {"fetch-highlights": {"playlistItems.list": 29}}


# ── quota_sync against a real (temp) git remote ─────────────────────────────────

def git(cwd, *args):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
                          cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def remote(tmp_path):
    bare = tmp_path / "remote.git"
    git(tmp_path, "init", "--bare", "-b", "main", str(bare))
    seed = tmp_path / "seed"
    git(tmp_path, "clone", str(bare), str(seed))
    (seed / "highlights").mkdir()
    base = v2(yq.youtube_quota_day(), {"fetch-highlights": {"playlistItems.list": 100}})
    (seed / "highlights" / "quota-tracker.json").write_text(yq.dumps_tracker(base), encoding="utf-8")
    (seed / "other.txt").write_text("data\n", encoding="utf-8")
    git(seed, "add", ".")
    git(seed, "commit", "-m", "seed")
    git(seed, "push", "origin", "HEAD:main")
    return bare


def runner(tmp_path, bare, name, job, units):
    clone = tmp_path / name
    git(tmp_path, "clone", str(bare), str(clone))
    run_path = clone / "highlights" / ".quota-run.json"
    yq.save_run_days({yq.youtube_quota_day(): {job: {"playlistItems.list": units}}}, run_path)
    return clone, run_path


def remote_tracker(tmp_path, bare):
    check = tmp_path / "check"
    if check.exists():
        git(check, "pull", "--quiet")
    else:
        git(tmp_path, "clone", str(bare), str(check))
    return json.loads((check / "highlights" / "quota-tracker.json").read_text(encoding="utf-8")), check


def test_sync_adds_units_and_commits_as_the_bot_with_skip_ci(tmp_path, remote):
    clone, run_path = runner(tmp_path, remote, "a", "gap-finder", 12)
    (clone / "other.txt").write_text("local edit\n", encoding="utf-8")   # working tree untouched
    merged = quota_sync.sync(clone, run_path=run_path, sleep=lambda s: None)
    assert merged["units_used"] == 112
    assert not run_path.exists()
    assert (clone / "other.txt").read_text(encoding="utf-8") == "local edit\n"
    t, check = remote_tracker(tmp_path, remote)
    assert t["jobs"]["gap-finder"]["units"] == 12 and t["units_used"] == 112
    author = git(check, "log", "-1", "--format=%an <%ae>|%s")
    assert author.startswith("github-actions[bot] <github-actions[bot]@users.noreply.github.com>|")
    assert author.endswith("[skip ci]") and "gap-finder: 12 units" in author
    assert git(check, "show", "--stat", "--format=", "HEAD").count("|") == 1   # only the tracker


def test_concurrent_syncs_keep_both_runs_units(tmp_path, remote, monkeypatch):
    a, run_a = runner(tmp_path, remote, "a", "fetch-highlights", 30)
    b, run_b = runner(tmp_path, remote, "b", "gap-finder", 5)
    real_git = quota_sync._git
    state = {"raced": False}

    def racing_git(args, **kw):
        # B has fetched and built its commit; A lands first -> B's push is rejected.
        if args[0] == "push" and kw.get("cwd") == b and not state["raced"]:
            state["raced"] = True
            monkeypatch.setattr(quota_sync, "_git", real_git)
            quota_sync.sync(a, run_path=run_a, sleep=lambda s: None)
            monkeypatch.setattr(quota_sync, "_git", racing_git)
        return real_git(args, **kw)

    monkeypatch.setattr(quota_sync, "_git", racing_git)
    sleeps = []
    merged = quota_sync.sync(b, run_path=run_b, sleep=sleeps.append)
    assert state["raced"] and len(sleeps) == 1            # one rejected push, then retried
    assert merged["units_used"] == 135
    t, _ = remote_tracker(tmp_path, remote)
    assert t["jobs"]["fetch-highlights"]["units"] == 130
    assert t["jobs"]["gap-finder"]["units"] == 5 and t["units_used"] == 135


def test_sync_fails_loudly_after_five_attempts_and_keeps_the_run_file(tmp_path, remote, monkeypatch):
    clone, run_path = runner(tmp_path, remote, "a", "gap-finder", 3)
    real_git = quota_sync._git

    def rejecting(args, **kw):
        if args[0] == "push":
            return subprocess.CompletedProcess(args, 1, b"", b"rejected (fetch first)")
        return real_git(args, **kw)

    monkeypatch.setattr(quota_sync, "_git", rejecting)
    sleeps = []
    with pytest.raises(quota_sync.SyncFailed):
        quota_sync.sync(clone, run_path=run_path, sleep=sleeps.append)
    assert len(sleeps) == 4 and sleeps[0] >= 2 and sleeps[-1] >= 16   # backoff
    assert run_path.exists()                                          # nothing lost
    monkeypatch.setattr(quota_sync, "QUOTA_RUN_PATH", run_path, raising=False)
    monkeypatch.setattr(yq, "QUOTA_RUN_PATH", run_path)
    monkeypatch.setattr(yq, "REPO_ROOT", clone)
    monkeypatch.setattr(quota_sync.time, "sleep", lambda s: None)
    assert quota_sync.main([]) == 1


def test_sync_with_nothing_recorded_commits_nothing(tmp_path, remote):
    clone = tmp_path / "a"
    git(tmp_path, "clone", str(remote), str(clone))
    head = git(clone, "ls-remote", "origin", "main")
    assert quota_sync.sync(clone, run_path=clone / "highlights" / ".quota-run.json") is None
    assert git(clone, "ls-remote", "origin", "main") == head


# ── quota-config.json ────────────────────────────────────────────────────────────

SCRIPT_JOBS = {
    "fetch_highlights.py": "fetch-highlights",
    "backfill_highlights.py": "backfill-highlights",
    "backfill_copa_america.py": "backfill-copa-america",
    "detect_alias_gaps.py": "detect-alias-gaps",
    "gap_finder.py": "gap-finder",
    "source_health_scan.py": "source-health-scan",
    "discover_season_playlists.py": "discover-season-playlists",
    "verify_playlist_owners.py": "verify-playlist-owners",
    "find_channel_candidates.py": "find-channel-candidates",
    "audit_no_highlight_buckets.py": "audit-no-highlight-buckets",
    "discover_playlists_readonly.py": "discover-playlists-readonly",
    "strip_region_restricted.py": "strip-region-restricted",
    "prune_non_embeddable.py": "prune-non-embeddable",
    "archive_gaps.py": "archive-gaps",
}


def test_config_is_sane_and_budgets_every_youtube_job():
    raw = json.loads((REPO / "quota-config.json").read_text(encoding="utf-8"))
    cfg = yq.load_config(REPO / "quota-config.json")
    assert cfg["daily_limit"] == 10000            # YouTube's default project quota
    assert cfg["fetch_job"] == "fetch-highlights"
    assert 0 < cfg["fetch_reserve"] <= cfg["jobs"]["fetch-highlights"] <= cfg["daily_limit"]
    assert set(cfg["jobs"]) == set(SCRIPT_JOBS.values())
    assert set(raw["jobs"]) == set(cfg["jobs"])   # nothing dropped as malformed
    assert cfg["unit_costs"] == {"playlistItems.list": 1, "videos.list": 1, "channels.list": 1,
                                 "playlists.list": 1, "search.list": 100}
    for job, budget in cfg["jobs"].items():
        assert budget <= cfg["daily_limit"], job


def test_every_youtube_script_declares_its_job():
    for script, job in SCRIPT_JOBS.items():
        text = (REPO / "scripts" / script).read_text(encoding="utf-8")
        assert re.search(rf'^QUOTA_JOB\s*=\s*"{job}"', text, re.M), script
        assert "QuotaTracker(job=QUOTA_JOB)" in text, script


def test_search_cap_unchanged():
    text = (REPO / "scripts" / "find_channel_candidates.py").read_text(encoding="utf-8")
    assert re.search(r"^MAX_SEARCHES\s*=\s*50\b", text, re.M)
    assert re.search(r"^QUOTA_SAFE_FRACTION\s*=\s*0\.5\b", text, re.M)
    assert re.search(r"^SEARCH_UNIT_COST\s*=\s*100\b", text, re.M)


# ── Workflows ─────────────────────────────────────────────────────────────────────

YOUTUBE_WORKFLOWS = [
    "fetch-highlights.yml", "backfill-highlights.yml", "backfill-copa-america.yml",
    "detect-alias-gaps.yml", "gap-finder.yml", "source-health-scan.yml",
    "verify-playlist-owners.yml", "discover-season-playlists.yml",
    "find-channel-candidates.yml", "audit-no-highlight-buckets.yml",
    "discover-playlists-readonly.yml", "archive-gaps.yml",
]


def wf(name):
    return (WORKFLOWS / name).read_text(encoding="utf-8")


def test_every_youtube_workflow_records_its_quota_last():
    for name in YOUTUBE_WORKFLOWS:
        text = wf(name)
        assert "YOUTUBE_API_KEY" in text, name
        step = text.rsplit("- name: Record YouTube quota", 1)
        assert len(step) == 2, f"{name}: no Record YouTube quota step"
        assert "if: always() && hashFiles('highlights/.quota-run.json') != ''" in step[1], name
        assert "run: python scripts/quota_sync.py" in step[1], name
        assert "- name:" not in step[1], f"{name}: Record YouTube quota must be the last step"
        assert "contents: write" in text, name
        assert "persist-credentials: false" not in text, name


def test_no_other_workflow_uses_the_youtube_key():
    for path in WORKFLOWS.glob("*.yml"):
        if path.name not in YOUTUBE_WORKFLOWS:
            assert "secrets.YOUTUBE_API_KEY" not in path.read_text(encoding="utf-8"), path.name


def test_fetch_and_backfill_share_the_youtube_quota_group():
    backfill = wf("backfill-highlights.yml")
    assert re.search(r"concurrency:\s*\n\s*group: youtube-quota\s*\n\s*cancel-in-progress: false", backfill)
    fetch = wf("fetch-highlights.yml")
    assert "'youtube-quota'" in fetch and "cancel-in-progress: false" in fetch
    archive = wf("archive-gaps.yml")
    assert re.search(r"concurrency:\s*\n\s*group: youtube-quota\s*\n\s*cancel-in-progress: false", archive)
    # The gate keeps fetch out of the group (and off YouTube) while a backfill or
    # an archive-gaps run waits.
    assert "for workflow in backfill-highlights.yml archive-gaps.yml; do" in fetch
    assert '--workflow "$workflow"' in fetch
    assert "fetch-highlights-no-youtube" in fetch
    assert "needs.gate.outputs.youtube != 'false' && secrets.YOUTUBE_API_KEY || ''" in fetch
    for path in WORKFLOWS.glob("*.yml"):
        if path.name not in ("fetch-highlights.yml", "backfill-highlights.yml", "archive-gaps.yml"):
            assert "youtube-quota" not in path.read_text(encoding="utf-8"), path.name


def test_the_lock_file_is_gone():
    for script in ("fetch_highlights.py", "backfill_highlights.py", "highlights_common.py"):
        text = (REPO / "scripts" / script).read_text(encoding="utf-8")
        assert "BACKFILL_LOCK_PATH" not in text, script


def live_crons(text):
    out = []
    for line in text.splitlines():
        code = re.sub(r"(^|\s)#.*$", "", line)
        m = re.search(r"-\s*cron:\s*['\"]([^'\"]+)['\"]", code)
        if m:
            out.append(m.group(1))
    return out


@pytest.mark.parametrize("reset_utc_hour", [8, 7], ids=["PST", "PDT"])
def test_youtube_schedules_start_well_after_the_reset_and_not_at_the_day_end(reset_utc_hour):
    """Quota day = midnight Pacific = 08:00 UTC (PST) / 07:00 UTC (PDT). A scheduled
    YouTube job must start >= 30 min into the new day and >= 3 h before its end."""
    for name in YOUTUBE_WORKFLOWS:
        for cron in live_crons(wf(name)):
            minute, hour = cron.split()[:2]
            start = int(hour) * 60 + int(minute)
            into_day = (start - reset_utc_hour * 60) % 1440
            assert into_day >= 30, f"{name} {cron}: {into_day} min after the reset"
            assert 1440 - into_day >= 180, f"{name} {cron}: {1440 - into_day} min before the day ends"


def test_low_priority_schedules_are_spaced_out():
    starts = {}
    for name in YOUTUBE_WORKFLOWS:
        for cron in live_crons(wf(name)):
            minute, hour, _, _, dow = cron.split()
            starts[name] = (int(hour) * 60 + int(minute), dow)
    assert starts == {
        "detect-alias-gaps.yml": (8 * 60 + 30, "*"),
        "gap-finder.yml": (9 * 60, "*"),
        "discover-season-playlists.yml": (9 * 60 + 30, "1"),
        "source-health-scan.yml": (10 * 60, "1"),
        "archive-gaps.yml": (10 * 60 + 30, "2"),
    }
    times = sorted(t for t, _ in starts.values())
    assert all(b - a >= 30 for a, b in zip(times, times[1:]))


# ── Budget stops are clean ───────────────────────────────────────────────────────

def test_owner_check_budget_stop_leaves_ids_unverified_not_failed(tmp_path):
    import highlights_common as hc
    sources = tmp_path / "sources.json"
    pid = "PL" + "a" * 32
    sources.write_text(json.dumps({"playlists": {"Premier League": {"NBC Sports": [pid]}}}),
                       encoding="utf-8")
    owners = tmp_path / "playlist-owners.json"
    spent = v2(yq.youtube_quota_day(), {"verify-playlist-owners": {"playlists.list": 50}})
    q = tracker(tmp_path, "verify-playlist-owners", None, base=spent,
                config={**CONFIG, "jobs": {"verify-playlist-owners": 50}})

    class NoHttp:
        def get(self, *a, **k):
            raise AssertionError("no YouTube call may be made over budget")

    errors = hc.verify_playlist_owners("key", quota=q, session=NoHttp(),
                                       sources_path=sources, owners_path=owners)
    assert errors == []                       # not reported as a broken playlist
    assert not owners.exists()                # nothing recorded: the next run retries it
