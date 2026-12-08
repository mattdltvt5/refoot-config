"""Round backoff for the incremental highlights run (scripts/poll_backoff.py).

Fixtures and mocks only: no YouTube, football-data or API-Sports calls.
"""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

import highlights_common as hc
import poll_backoff as pb

NOW = datetime(2026, 12, 6, 20, 0, tzinfo=timezone.utc)
OFFSET = timedelta(minutes=hc.HIGHLIGHTS_BACKOFF["finish_offset_minutes"])
TIERS = hc.HIGHLIGHTS_BACKOFF["tiers"]
ROOT = Path(hc.__file__).resolve().parent.parent


def iso(t: datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def fx(match_id, finished_ago=None, *, kickoff=None, status="FINISHED", date=None):
    """A finished-fixture dict whose estimated full time is [finished_ago] before NOW."""
    if kickoff is None and finished_ago is not None:
        kickoff = NOW - finished_ago - OFFSET
    d = {"match_id": match_id, "home_team": "A", "away_team": "B", "status": status}
    if kickoff is not None:
        d["kickoff"] = iso(kickoff)
        d["date"] = iso(kickoff)[:10]
    if date is not None:
        d["date"] = date
    return d


def cand(comp, stem, fixtures, *, season=2026, force=False):
    return (comp, season, stem, fixtures, force, stem)


# ── Tier boundaries ───────────────────────────────────────────────────────────

@pytest.mark.parametrize("age, every", [
    (timedelta(0), 0),
    (timedelta(hours=24) - timedelta(seconds=1), 0),
    (timedelta(hours=24), 60),                       # exactly 24 h: hourly tier
    (timedelta(hours=72) - timedelta(seconds=1), 60),
    (timedelta(hours=72), 360),                      # exactly 72 h: 6-hourly
    (timedelta(days=7) - timedelta(seconds=1), 360),
    (timedelta(days=7), 1440),                       # exactly 7 d: daily
    (timedelta(days=14) - timedelta(seconds=1), 1440),
    (timedelta(hours=-1), 0),                        # clock skew: youngest tier
])
def test_tier_boundaries(age, every):
    assert pb.tier_for_age(age, TIERS)["every_minutes"] == every


@pytest.mark.parametrize("age", [timedelta(days=14), timedelta(days=40)])
def test_past_14_days_is_left_to_backfill(age):
    assert pb.tier_for_age(age, TIERS) is None


def test_default_tiers_match_the_documented_schedule():
    assert [(t["max_age_hours"], t["every_minutes"]) for t in TIERS] == [
        (24, 0), (72, 60), (168, 360), (336, 1440)]


def test_round_past_cutoff_is_never_due_and_listed_for_backfill():
    plan = pb.plan_rounds([cand("LaLiga", "gameweek-3", [fx(1, timedelta(days=20))])], {}, NOW)
    assert plan.due == [] and [r.stem for r in plan.backfill] == ["gameweek-3"]
    # Even a guard removal does not pull it back into the incremental run.
    plan = pb.plan_rounds([cand("LaLiga", "gameweek-3", [fx(1, timedelta(days=20))], force=True)],
                          {}, NOW)
    assert plan.due == [] and len(plan.backfill) == 1


@pytest.mark.parametrize("finished_ago, every, minutes_since_check, due", [
    (timedelta(hours=30), 60, 59, False),
    (timedelta(hours=30), 60, 60, True),
    (timedelta(days=4), 360, 359, False),
    (timedelta(days=4), 360, 360, True),
    (timedelta(days=10), 1440, 1439, False),
    (timedelta(days=10), 1440, 1440, True),
])
def test_throttled_tiers_wait_for_their_interval(finished_ago, every, minutes_since_check, due):
    key = pb.round_key("LaLiga", 2026, "gameweek-9")
    state = {key: {"last_checked": iso(NOW - timedelta(minutes=minutes_since_check)), "clips": 3}}
    plan = pb.plan_rounds([cand("LaLiga", "gameweek-9", [fx(1, finished_ago)])], state, NOW)
    assert (len(plan.due) == 1) is due
    if not due:
        assert plan.skipped == {pb.tier_label(every): 1}


# ── 24-hour override ──────────────────────────────────────────────────────────

def test_recent_finish_always_runs_even_if_just_checked():
    key = pb.round_key("Premier League", 2026, "gameweek-14")
    state = {key: {"last_checked": iso(NOW - timedelta(minutes=1)), "clips": 9}}
    fixtures = [fx(1, timedelta(days=9)), fx(2, timedelta(hours=3))]
    plan = pb.plan_rounds([cand("Premier League", "gameweek-14", fixtures)], state, NOW)
    assert [r.key for r in plan.due] == [key] and plan.due[0].every_minutes == 0


def test_rescheduled_match_finishing_puts_round_back_in_24h_tier():
    """A gameweek played 10 days ago with one match postponed: aged by the matches
    played (daily tier); once the rescheduled match finishes it is young again."""
    key = pb.round_key("Ligue 1", 2026, "gameweek-12")
    state = {key: {"last_checked": iso(NOW - timedelta(minutes=30)), "clips": 8}}
    played = [fx(i, timedelta(days=10)) for i in range(1, 9)]
    postponed = fx(9, kickoff=NOW + timedelta(days=3), status="POSTPONED")
    plan = pb.plan_rounds([cand("Ligue 1", "gameweek-12", played + [postponed])], state, NOW)
    assert plan.due == [] and plan.skipped == {"24h": 1}

    rescheduled = fx(9, timedelta(hours=1))
    plan = pb.plan_rounds([cand("Ligue 1", "gameweek-12", played + [rescheduled])], state, NOW)
    assert [r.key for r in plan.due] == [key] and plan.due[0].every_minutes == 0


def test_guard_removal_forces_a_throttled_round():
    key = pb.round_key("Serie A", 2026, "gameweek-13")
    state = {key: {"last_checked": iso(NOW - timedelta(minutes=5)), "clips": 7}}
    plan = pb.plan_rounds([cand("Serie A", "gameweek-13", [fx(1, timedelta(days=3, hours=1))],
                                force=True)], state, NOW)
    assert len(plan.due) == 1


# ── Missing / corrupt state: fail open ────────────────────────────────────────

def test_missing_state_file_means_every_round_is_due(tmp_path):
    state = pb.load_poll_state(tmp_path / "poll-state.json")
    assert state == {}
    plan = pb.plan_rounds([
        cand("LaLiga", "gameweek-14", [fx(1, timedelta(hours=30))]),
        cand("LaLiga", "gameweek-13", [fx(2, timedelta(days=5))]),
        cand("LaLiga", "gameweek-12", [fx(3, timedelta(days=12))]),
    ], state, NOW)
    assert len(plan.due) == 3 and plan.skipped == {}


@pytest.mark.parametrize("content", ["{not json", "[]", '{"rounds": []}', '"x"', ""])
def test_corrupt_state_file_means_every_round_is_due(tmp_path, content):
    p = tmp_path / "poll-state.json"
    p.write_text(content, encoding="utf-8")
    state = pb.load_poll_state(p)
    assert state == {}
    plan = pb.plan_rounds([cand("LaLiga", "gameweek-13", [fx(2, timedelta(days=5))])], state, NOW)
    assert len(plan.due) == 1


def test_unreadable_last_checked_counts_as_never_checked():
    key = pb.round_key("LaLiga", 2026, "gameweek-13")
    plan = pb.plan_rounds([cand("LaLiga", "gameweek-13", [fx(2, timedelta(days=5))])],
                          {key: {"last_checked": "yesterday-ish", "clips": 1}}, NOW)
    assert len(plan.due) == 1


def test_round_without_any_timestamp_is_checked():
    plan = pb.plan_rounds([cand("LaLiga", "gameweek-15", [{"match_id": 1, "home_team": "A",
                                                            "away_team": "B"}])], {}, NOW)
    assert len(plan.due) == 1 and plan.due[0].latest is None


# ── Tournament across the calendar year ───────────────────────────────────────

def test_tournament_round_in_january_is_aged_by_its_own_match_date():
    """A 2026-27 Champions League round played in late January 2027 (season key
    2026) is fresh, not 'old' because the season started in 2026."""
    now = datetime(2027, 1, 21, 12, 0, tzinfo=timezone.utc)
    fixtures = [fx(1, kickoff=datetime(2027, 1, 20, 20, 0, tzinfo=timezone.utc)),
                fx(2, kickoff=datetime(2027, 1, 21, 9, 0, tzinfo=timezone.utc))]
    plan = pb.plan_rounds([cand("Champions League", "league-stage-md7", fixtures, season=2026)],
                          {}, now)
    assert len(plan.due) == 1 and plan.due[0].every_minutes == 0
    assert plan.due[0].latest == datetime(2027, 1, 21, 11, 0, tzinfo=timezone.utc)
    assert plan.due[0].key == "Champions League/2026/league-stage-md7"


def test_date_only_match_is_aged_from_the_end_of_its_day():
    """Without a kickoff time, the match counts as ending at midnight after its
    date (errs towards checking more often, never towards dropping it)."""
    now = datetime(2027, 1, 2, 12, 0, tzinfo=timezone.utc)
    f = {"match_id": 1, "home_team": "A", "away_team": "B", "date": "2026-12-31"}
    plan = pb.plan_rounds([cand("Copa America", "group-a", [f])], {}, now)
    assert plan.due[0].latest == datetime(2027, 1, 1, tzinfo=timezone.utc)
    assert plan.due[0].every_minutes == 60      # 36 h old


def test_season_window_is_not_used(monkeypatch):
    """Ageing ignores season_for_competition entirely."""
    monkeypatch.setattr(hc, "season_for_competition",
                        lambda *a, **k: pytest.fail("season window consulted"))
    plan = pb.plan_rounds([cand("World Cup", "group-stage", [fx(1, timedelta(hours=2))])], {}, NOW)
    assert len(plan.due) == 1


# ── Ordering ──────────────────────────────────────────────────────────────────

def test_due_rounds_are_ordered_newest_finished_first():
    plan = pb.plan_rounds([
        cand("Europa League", "matchday-2", [fx(1, timedelta(days=12))]),
        cand("LaLiga", "gameweek-15", [fx(2, timedelta(hours=1))]),
        cand("Premier League", "gameweek-14", [fx(3, timedelta(days=4))]),
        cand("Bundesliga", "gameweek-13", [fx(4, timedelta(hours=20)), fx(5, timedelta(days=2))]),
        cand("Serie A", "gameweek-14", [{"match_id": 6, "home_team": "A", "away_team": "B"}]),
    ], {}, NOW)
    assert [r.stem for r in plan.due] == [
        "gameweek-14",   # Serie A: no timestamp, checked first (fail open)
        "gameweek-15", "gameweek-13", "gameweek-14", "matchday-2"]
    assert [r.comp_name for r in plan.due][:2] == ["Serie A", "LaLiga"]


# ── Config override ───────────────────────────────────────────────────────────

def test_competition_can_override_the_tiers(monkeypatch):
    cfg = dict(hc.COMPETITION_CONFIG["Europa League"])
    cfg["highlights_backoff"] = {"tiers": [{"max_age_hours": 48, "every_minutes": 0}]}
    monkeypatch.setitem(pb.COMPETITION_CONFIG, "Europa League", cfg)
    assert pb.backoff_config("Europa League")["finish_offset_minutes"] == \
        hc.HIGHLIGHTS_BACKOFF["finish_offset_minutes"]
    plan = pb.plan_rounds([cand("Europa League", "matchday-6", [fx(1, timedelta(hours=40))]),
                           cand("Europa League", "matchday-5", [fx(2, timedelta(hours=50))])],
                          {}, NOW)
    assert [r.stem for r in plan.due] == ["matchday-6"]
    assert [r.stem for r in plan.backfill] == ["matchday-5"]


def test_new_competition_needs_no_backoff_entry():
    assert pb.backoff_config("Some New Cup") == hc.HIGHLIGHTS_BACKOFF


# ── State recording / persistence ─────────────────────────────────────────────

def test_every_run_tier_rewrites_state_only_when_clips_change():
    state = {}
    pb.record_check(state, "k", 0, 0, NOW)
    assert state["k"] == {"last_checked": iso(NOW), "clips": 0}
    pb.record_check(state, "k", 0, 0, NOW + timedelta(minutes=5))
    assert state["k"]["last_checked"] == iso(NOW)           # untouched
    pb.record_check(state, "k", 2, 0, NOW + timedelta(minutes=10))
    assert state["k"] == {"last_checked": iso(NOW + timedelta(minutes=10)), "clips": 2}


def test_throttled_tier_always_records_the_check_time():
    state = {"k": {"last_checked": iso(NOW - timedelta(hours=2)), "clips": 1}}
    pb.record_check(state, "k", 1, 60, NOW)
    assert state["k"] == {"last_checked": iso(NOW), "clips": 1}


def test_save_skips_an_unchanged_file(tmp_path):
    p = tmp_path / "poll-state.json"
    rounds = {"LaLiga/2026/gameweek-14": {"last_checked": iso(NOW), "clips": 4}}
    assert pb.save_poll_state(p, rounds) is True
    first = p.read_bytes()
    assert pb.save_poll_state(p, dict(rounds)) is False
    assert p.read_bytes() == first
    assert pb.load_poll_state(p) == rounds
    assert json.loads(first)["version"] == pb.STATE_VERSION


def test_prune_keeps_pending_rounds_and_unfetched_competitions():
    state = {"LaLiga/2026/gameweek-14": {}, "LaLiga/2026/gameweek-2": {},
             "Serie A/2026/gameweek-3": {}}
    kept = pb.prune_state(state, ["LaLiga"], {"LaLiga/2026/gameweek-14"})
    assert set(kept) == {"LaLiga/2026/gameweek-14", "Serie A/2026/gameweek-3"}


def test_summary_line_reports_tiers_backfill_and_units():
    plan = pb.Plan(skipped={"24h": 2, "1h": 3, "6h": 1}, backfill=[object()] * 4)
    line = pb.summary_line(5, plan, 37, 7963)
    assert line == ("Round backoff: 5 round(s) checked, 6 skipped by tier "
                    "(1h: 3, 6h: 1, 24h: 2), 4 left to backfill; "
                    "37 unit(s) spent this run, 7963 left today")


# ── fetch_highlights.main wiring (all external calls mocked) ──────────────────

class _Quota:
    def __init__(self):
        self.units_used = 100

    @property
    def over_incremental_cap(self):
        return self.units_used >= hc.INCREMENTAL_CAP

    def remaining(self):
        return max(0, hc.INCREMENTAL_CAP - self.units_used)

    def summary(self):
        return f"fake quota: {self.units_used} units"


def _run_main(monkeypatch, tmp_path, all_highlights, state=None, found=None):
    import fetch_highlights as fh
    hl_dir = tmp_path / "highlights"
    hl_dir.mkdir()
    state_path = hl_dir / "poll-state.json"
    if state is not None:
        state_path.write_text(json.dumps({"version": 1, "rounds": state}), encoding="utf-8")
    calls = []

    def fake_resolve(fix, comp_name, *a, **k):
        calls.append((comp_name, fix["match_id"]))
        quota.units_used += 2
        return (found or {}).get(fix["match_id"], [])

    quota = _Quota()
    monkeypatch.setenv("FOOTBALL_DATA_API_KEY", "x")
    monkeypatch.setenv("YOUTUBE_API_KEY", "y")
    monkeypatch.setattr(fh, "_parse_args", lambda: type("A", (), {"debug_matching": False})())
    monkeypatch.setattr(fh, "fetch_all_fixtures", lambda key: (all_highlights, {}))
    monkeypatch.setattr(fh, "write_fixtures_artifacts", lambda a: None)
    monkeypatch.setattr(fh.build_home_index, "regenerate", lambda: None)
    monkeypatch.setattr(fh, "QuotaTracker", lambda *a, **k: quota)
    monkeypatch.setattr(fh, "load_sources", lambda: {})
    monkeypatch.setattr(fh, "apply_discovered_overrides", lambda c: c)
    monkeypatch.setattr(fh, "resolve_videos_for_fixture", fake_resolve)
    monkeypatch.setattr(fh, "fill_missing_regions", lambda *a, **k: [])
    monkeypatch.setattr(fh, "find_alternatives", lambda *a, **k: [])
    monkeypatch.setattr(fh, "generate_summary", lambda: None)
    monkeypatch.setattr(fh, "write_country_coverage", lambda: None)
    monkeypatch.setattr(fh, "HIGHLIGHTS_DIR", hl_dir)
    monkeypatch.setattr(fh, "POLL_STATE_PATH", state_path)
    monkeypatch.setattr(fh, "gw_path", lambda c, s, season: hl_dir / c / str(season) / f"{s}.json")
    monkeypatch.setattr(fh, "season_for_competition", lambda c, n=None: 2026)
    monkeypatch.setattr(fh, "datetime", type("DT", (datetime,), {
        "now": staticmethod(lambda tz=None: NOW)}))
    fh.main()
    return calls, state_path


def test_main_checks_fresh_rounds_first_and_skips_old_ones(monkeypatch, tmp_path, caplog):
    caplog.set_level("INFO")
    uel_key = "Europa League/2026/matchday-3"
    all_highlights = {
        "Europa League": {"matchday-3": [fx(31, timedelta(days=30))],          # backfill
                          "matchday-5": [fx(51, timedelta(days=9))]},          # daily
        "Premier League": {"gameweek-14": [fx(141, timedelta(days=4))]},       # 6-hourly
        "LaLiga": {"gameweek-15": [fx(564776, timedelta(hours=1))]},           # every run
    }
    state = {
        "Europa League/2026/matchday-5": {"last_checked": iso(NOW - timedelta(hours=3)), "clips": 0},
        "Premier League/2026/gameweek-14": {"last_checked": iso(NOW - timedelta(minutes=10)),
                                            "clips": 0},
        uel_key: {"last_checked": iso(NOW - timedelta(days=2)), "clips": 0},
    }
    calls, state_path = _run_main(monkeypatch, tmp_path, all_highlights, state,
                                  found={564776: [{"video_id": "WeOwVQOG8Os", "title": "t",
                                                   "tier_used": 2}]})
    assert calls == [("LaLiga", 564776)]
    saved = json.loads(state_path.read_text(encoding="utf-8"))["rounds"]
    assert saved["LaLiga/2026/gameweek-15"] == {"last_checked": iso(NOW), "clips": 1}
    assert uel_key not in saved                                  # pruned: left to backfill
    assert saved["Premier League/2026/gameweek-14"] == state["Premier League/2026/gameweek-14"]
    text = caplog.text
    assert "matchday-3 Europa League: newest finished match 30.0 d ago — left to backfill" in text
    assert ("Round backoff: 1 round(s) checked, 2 skipped by tier (6h: 1, 24h: 1), "
            "1 left to backfill; 2 unit(s) spent this run, 7898 left today") in text


def test_main_with_missing_state_checks_every_pending_round(monkeypatch, tmp_path):
    all_highlights = {
        "Premier League": {"gameweek-14": [fx(141, timedelta(days=4))]},
        "LaLiga": {"gameweek-15": [fx(564776, timedelta(hours=1))],
                   "gameweek-13": [fx(131, timedelta(hours=40))]},
    }
    calls, state_path = _run_main(monkeypatch, tmp_path, all_highlights, state=None)
    assert calls == [("LaLiga", 564776), ("LaLiga", 131), ("Premier League", 141)]
    saved = json.loads(state_path.read_text(encoding="utf-8"))["rounds"]
    assert set(saved) == {"LaLiga/2026/gameweek-15", "LaLiga/2026/gameweek-13",
                          "Premier League/2026/gameweek-14"}


def test_main_quiet_rerun_leaves_state_file_untouched(monkeypatch, tmp_path):
    """Every-run rounds with no new clips don't rewrite poll-state.json, so the
    commit gate can still skip a timestamp-only run."""
    all_highlights = {"LaLiga": {"gameweek-15": [fx(564776, timedelta(hours=1))]}}
    state = {"LaLiga/2026/gameweek-15": {"last_checked": iso(NOW - timedelta(minutes=5)),
                                         "clips": 0}}
    calls, state_path = _run_main(monkeypatch, tmp_path, all_highlights, state)
    assert calls == [("LaLiga", 564776)]
    assert json.loads(state_path.read_text(encoding="utf-8"))["rounds"] == state


# ── Workflow contract ─────────────────────────────────────────────────────────

def test_state_file_is_committed_with_the_cache_and_push_still_follows():
    wf = (ROOT / ".github" / "workflows" / "fetch-highlights.yml").read_text(encoding="utf-8")
    add_line = next(l for l in wf.splitlines() if l.strip().startswith("git add highlights/"))
    assert "highlights/" in add_line                    # covers highlights/poll-state.json
    assert hc.POLL_STATE_PATH == hc.HIGHLIGHTS_DIR / "poll-state.json"
    assert wf.index('git commit -m "chore: update highlights cache [skip ci]"') < \
        wf.index("python scripts/push_events.py --mode deliver")
