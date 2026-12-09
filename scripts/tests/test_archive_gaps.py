"""Archive mode: past seasons' matches with no clip (archive_gaps.py).

The fetch's catch-up leaves them out (a season-old clip is past its 10-page
cap and a deep search per match doesn't fit its budget); the weekly archive-gaps
job retries them with the same due() rules, at BACKFILL_MAX_YT_PAGES.
"""
import json
from datetime import datetime, timezone

import highlights_common as hc
import highlight_alternatives as ha
import archive_gaps

NOW = datetime(2026, 12, 9, 12, tzinfo=timezone.utc)
CLIP = {"video_id": "c", "title": "A v B | Highlights", "region": {"allowed": ["US"]}}


def _write(root, slug, season, stem, matches):
    d = root / "highlights" / slug / str(season)
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{stem}.json").write_text(json.dumps({"matches": matches}), encoding="utf-8")


def _m(mid, date, videos=()):
    return {"match_id": mid, "home_team": "Villarreal CF", "away_team": "Juventus FC",
            "date": date, "videos": list(videos)}


def _setup(tmp_path, monkeypatch):
    monkeypatch.setattr(ha, "ALT_COMPS", {"Champions League", "Serie A", "Euro Cup"})
    monkeypatch.setattr(ha, "season_for_competition", lambda comp, now=None: 2026)
    _write(tmp_path, "ucl", 2025, "matchday-2", [_m(1, "2025-10-01"), _m(2, "2025-10-01", [CLIP])])
    _write(tmp_path, "ucl", 2026, "matchday-1", [_m(3, "2026-09-16")])
    _write(tmp_path, "serie-a", 2025, "gameweek-5", [_m(4, "2025-09-21"), _m(5, "2025-09-21", [CLIP])])
    _write(tmp_path, "serie-a", 2026, "gameweek-5", [_m(6, "2026-09-20")])
    _write(tmp_path, "euro-cup", 2024, "final", [_m(7, "2024-07-14")])


def _ids(items):
    return sorted(it[3]["match_id"] for it in items)


def _cands(tmp_path, archive):
    return ha._candidates(tmp_path / "highlights", tmp_path / "fixtures", NOW,
                          tmp_path / "tournament-groups", archive=archive)


def test_archive_mode_takes_only_past_seasons_gaps(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    recent, catchup = _cands(tmp_path, archive=True)
    assert recent == []
    # UCL 2025 (no fixture data: built from the record) and Serie A 2025 gaps; not
    # matches with a clip, not this season, not the summer tournaments.
    assert _ids(catchup) == [1, 4]
    assert catchup[0][4]["home_short"] == "Villarreal CF"


def test_fetch_catchup_leaves_past_seasons_gaps_to_archive_mode(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    _, catchup = _cands(tmp_path, archive=False)
    assert 4 not in _ids(catchup)          # Serie A 2025 gap: archive mode's
    assert 5 in _ids(catchup)              # a clip that misses countries: still the fetch's
    assert 1 not in _ids(catchup) and 2 not in _ids(catchup)   # UCL: current season only


def test_archive_seasons():
    assert ha.archive_seasons("Champions League", NOW) == [2026 - 1] or \
        ha.archive_seasons("Champions League", NOW) == [hc.season_for_competition("Champions League", NOW) - 1]
    assert ha.archive_seasons("Euro Cup", NOW) == []


def test_archive_pass_searches_deep_and_stamps_once(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    pages = []

    def fake_resolve(fixture, comp, config, yt_key, quota, cap, max_pages=hc.MAX_YT_PAGES, **kw):
        pages.append((fixture["match_id"], max_pages))
        return []

    monkeypatch.setattr(ha, "resolve_videos_for_fixture", fake_resolve)
    monkeypatch.setattr(ha, "sources_fingerprint", lambda config, comp: "fp")

    class Q:
        job_units = 0
        units_used = 0

    kw = dict(root=tmp_path / "highlights", fixtures_dir=tmp_path / "fixtures",
              groups_dir=tmp_path / "tournament-groups", archive=True,
              catchup_units=1000, catchup_ceiling=1000, now=NOW)
    ha.find_alternatives("k", Q(), 10**9, {}, **kw)
    assert sorted(pages) == [(1, hc.BACKFILL_MAX_YT_PAGES), (4, hc.BACKFILL_MAX_YT_PAGES)]
    pages.clear()
    ha.find_alternatives("k", Q(), 10**9, {}, **kw)
    assert pages == []                     # checked once: due again only after a change


def test_archive_gaps_runs_the_pass_in_archive_mode(monkeypatch):
    seen = {}

    def fake(yt_key, quota, cap, config, **kw):
        seen.update(kw)
        return ["a.json"]

    monkeypatch.setattr(archive_gaps, "find_alternatives", fake)
    assert archive_gaps.run("k", object(), {}, 700) == 1
    assert seen == {"catchup_units": 700, "catchup_ceiling": 700, "archive": True}


def test_budget_from_env(monkeypatch):
    monkeypatch.delenv("ARCHIVE_BUDGET", raising=False)
    assert archive_gaps.budget_from_env() == archive_gaps.DEFAULT_BUDGET
    monkeypatch.setenv("ARCHIVE_BUDGET", "250")
    assert archive_gaps.budget_from_env() == 250
    monkeypatch.setenv("ARCHIVE_BUDGET", "lots")
    assert archive_gaps.budget_from_env() == archive_gaps.DEFAULT_BUDGET
