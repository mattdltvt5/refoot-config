"""Alternatives pass: matches whose clips don't play in a launch country get a
clip that does, from any configured source that adds a country. No API calls: the matcher is
patched or its HTTP layer mocked."""
import json
from datetime import datetime, timedelta, timezone

import highlights_common as hc
import highlight_alternatives as ha


def _mkparent(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


NOW = datetime(2026, 11, 22, 12, tzinfo=timezone.utc)
US_ONLY = {"allowed": ["PR", "US"]}
GLOBAL = {}


def vid(i, region=US_ONLY, title=None):
    v = {"video_id": i, "title": title or f"clip {i} | Highlights", "published_at": "2026-11-21", "tier_used": 4}
    if region is not None:
        v["region"] = region
    return v


# ── coverage + scheduling ─────────────────────────────────────────────────────

def test_uncovered_and_needs():
    assert ha.uncovered([vid("a")]) == ["GB", "CA", "IE", "ES"]
    assert ha.uncovered([vid("a"), vid("b", GLOBAL)]) == []
    assert ha.uncovered([vid("a", None)]) == []             # unknown = playable
    assert ha.uncovered([vid("a", {"allowed": []})]) == hc.LAUNCH_COUNTRIES
    assert ha.needs_alternatives({"videos": [vid("a")]})
    assert not ha.needs_alternatives({"videos": []})
    assert not ha.needs_alternatives({"videos": [vid("a", {"blocked": ["DE"]})]})


def _m(date, **state):
    m = {"match_id": 1, "date": date, "videos": [vid("a")]}
    if state:
        m["alternatives"] = state
    return m


def test_recent_backoff_2_4_8_hours_then_stop():
    iso = lambda dt: dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    assert ha.due(_m("2026-11-21"), NOW)
    last = NOW - timedelta(hours=1, minutes=59)
    assert not ha.due(_m("2026-11-21", checks=1, last=iso(last)), NOW)
    assert ha.due(_m("2026-11-21", checks=1, last=iso(NOW - timedelta(hours=2))), NOW)
    assert not ha.due(_m("2026-11-21", checks=2, last=iso(NOW - timedelta(hours=3))), NOW)
    assert ha.due(_m("2026-11-21", checks=3, last=iso(NOW - timedelta(hours=8))), NOW)
    assert not ha.due(_m("2026-11-21", checks=6, last=iso(NOW - timedelta(days=30))), NOW)


def test_older_matches_are_checked_once():
    assert ha.due(_m("2026-10-01"), NOW)
    assert not ha.due(_m("2026-10-01", checks=1, last="2026-11-01T00:00:00Z"), NOW)


def test_covered_or_empty_matches_never_due():
    m = _m("2026-11-21")
    m["videos"].append(vid("g", GLOBAL))
    assert not ha.due(m, NOW)
    assert not ha.due({"match_id": 2, "date": "2026-11-21", "videos": []}, NOW)


def test_accept_only_new_clips_that_add_a_country():
    accept = ha.make_accept([vid("a", US_ONLY, "Same Title | Highlights")])
    assert accept(vid("g", GLOBAL))
    assert accept(vid("gb", {"allowed": ["GB"]}))
    assert not accept(vid("us2", {"allowed": ["US"]}))       # adds nothing
    assert not accept(vid("a", GLOBAL))                     # already listed
    assert not accept(vid("x", GLOBAL, "same title | highlights"))   # duplicate title
    assert not accept(vid("t", GLOBAL, "FULL EURO2024 TROPHY PRESENTATION | SPAIN VS. ENGLAND"))
    assert not accept(vid("n", None))                       # can't show it helps


def test_accept_title_check_is_for_broadcaster_clips_only():
    """Ligue 1's channel posts each match twice: English (blocked in France) and
    French (France only). Neither title reads as highlights to the generic
    check, but the matcher already passed them for their tier."""
    hc.LAUNCH_COUNTRIES.append("FR")
    accept = ha.make_accept([vid("l1", {"blocked": ["FR"]}, "LORIENT - RENNES (1-1) | Week 11")])
    fr = vid("fr", {"allowed": ["FR"]}, "Talbi IMITE Dia, Lorient FRUSTRE Rennes | 11ème journée - Ligue 1 McDonald's 26/27")
    assert accept({**fr, "tier_used": 2})
    assert not accept({**fr, "tier_used": 4})                # a broadcaster's: must read as highlights
    assert not accept({k: v for k, v in fr.items() if k != "tier_used"})   # unknown tier: checked


# ── matcher alternatives mode ─────────────────────────────────────────────────

FIX = {"date": "2026-11-21", "home_team": "Arsenal FC", "home_short": "Arsenal", "home_tla": "ARS",
       "away_team": "Chelsea FC", "away_short": "Chelsea", "away_tla": "CHE"}


def _config():
    return {"team_playlists": {}, "competition_channels": {"Premier League": "UCcomp"},
            "competition_playlists": {"Premier League": {"B": ["PLbroadcaster"]}},
            "team_channels": {"Arsenal FC": "UChome"}}


def test_skip_broadcasters_and_accept_move_past_refused_tiers(monkeypatch):
    searched = []

    def fake_search(playlist_id, *a, **k):
        searched.append(playlist_id)
        if playlist_id in k.get("exclude_ids", ()):
            return []                                # refused last round: nothing new
        return [{"video_id": playlist_id, "title": "Arsenal v Chelsea | Highlights",
                 "published_at": "2026-11-21"}]

    regions = {"UUcomp": {"allowed": ["US"]}, "UUhome": None}
    monkeypatch.setattr(hc, "search_playlist", fake_search)
    monkeypatch.setattr(hc, "find_gameweek_playlist", lambda *a, **k: None)
    monkeypatch.setattr(hc, "fetch_video_details", lambda ids, *a: {
        i: {"duration_seconds": 300, "is_portrait": False, "is_embeddable": True,
            "is_region_restricted": regions[i] is not None, "is_playable_nowhere": False,
            "region_restriction": regions[i]} for i in ids})
    got = hc.resolve_videos_for_fixture(
        FIX, "Premier League", _config(), "k", object(), 10**9,
        skip_broadcasters=True, accept=ha.make_accept([vid("old", US_ONLY)]))
    assert "PLbroadcaster" not in searched
    # US-only comp clip refused → searched once more past it (nothing new) → next tier
    assert list(dict.fromkeys(searched)) == ["UUcomp", "UUhome"]
    assert [v["video_id"] for v in got] == ["UUhome"] and got[0]["region"] == {}


def test_default_mode_unchanged(monkeypatch):
    searched = []
    monkeypatch.setattr(hc, "search_playlist", lambda pl, *a, **k: searched.append(pl) or [])
    monkeypatch.setattr(hc, "find_gameweek_playlist", lambda *a, **k: None)
    hc.resolve_videos_for_fixture(FIX, "Premier League", _config(), "k", object(), 10**9)
    assert searched == ["UUcomp", "PLbroadcaster", "UUhome"]


# ── the pass over cache files ─────────────────────────────────────────────────

class _Quota:
    def __init__(self, used=0):
        self.units_used = used

    def increment(self, cap):
        self.units_used += 1


def _setup(tmp_path, matches, fixtures):
    hl = tmp_path / "highlights" / "serie-a" / "2026"
    hl.mkdir(parents=True)
    p = hl / "gameweek-12.json"
    p.write_text(json.dumps({"generated_at": "old", "matches": matches}), encoding="utf-8")
    fx = tmp_path / "fixtures" / "serie-a"
    fx.mkdir(parents=True)
    (fx / "2026.json").write_text(json.dumps({"fixtures": fixtures}), encoding="utf-8")
    return p


def _fx(mid, date):
    return {"match_id": mid, "matchday": 12, "status": "FINISHED", "utcDate": f"{date}T14:00:00Z",
            "homeTeam": {"name": "SS Lazio", "shortName": "Lazio", "tla": "LAZ"},
            "awayTeam": {"name": "US Lecce", "shortName": "Lecce", "tla": "LEC"},
            "score": {"fullTime": {"home": 2, "away": 0}}}


def _only_serie_a(monkeypatch):
    monkeypatch.setattr(ha, "DOMESTIC_LEAGUE_COMPS", {"Serie A"})
    monkeypatch.setattr(ha, "season_for_competition", lambda comp, now=None: 2026)


def test_pass_appends_found_clip_and_books_the_check(tmp_path, monkeypatch):
    _only_serie_a(monkeypatch)
    p = _setup(tmp_path,
               [{"match_id": 1, "date": "2026-11-21", "home_team": "SS Lazio", "away_team": "US Lecce",
                 "videos": [vid("cbs")]},
                {"match_id": 2, "date": "2026-11-21", "videos": [vid("ok", GLOBAL)]}],
               [_fx(1, "2026-11-21"), _fx(2, "2026-11-21")])
    calls = []

    def fake_resolve(fixture, comp, config, key, quota, cap, **kw):
        calls.append((fixture["match_id"], kw.get("skip_broadcasters", False)))
        cand = vid("seriea", GLOBAL, "Lazio-Lecce | Highlights")
        return [cand] if kw["accept"](cand) else []

    monkeypatch.setattr(ha, "resolve_videos_for_fixture", fake_resolve)
    written = ha.find_alternatives("k", _Quota(), 10**9, {}, now=NOW,
                                   root=tmp_path / "highlights", fixtures_dir=tmp_path / "fixtures")
    assert written == [p] and calls == [(1, False)]
    m = json.loads(p.read_text())["matches"][0]
    assert [v["video_id"] for v in m["videos"]] == ["cbs", "seriea"]   # existing stays first
    assert m["alternatives"] == {"checks": 1, "last": "2026-11-22T12:00:00Z",
                                 "sources": ha.sources_fingerprint({}, "Serie A"),
                                 "covered": hc.LAUNCH_COUNTRIES,
                                 "countries": hc.LAUNCH_COUNTRIES,
                                 "clubs": [],
                                 "club_rules": ha.CLUB_TITLE_RULES_VERSION}
    assert ha.uncovered(m["videos"]) == []
    # Covered now: never checked again.
    assert ha.find_alternatives("k", _Quota(), 10**9, {}, now=NOW + timedelta(days=1),
                                root=tmp_path / "highlights", fixtures_dir=tmp_path / "fixtures") == []


def test_nothing_found_still_books_and_backs_off(tmp_path, monkeypatch):
    _only_serie_a(monkeypatch)
    p = _setup(tmp_path, [{"match_id": 1, "date": "2026-11-21", "videos": [vid("cbs")]}],
               [_fx(1, "2026-11-21")])
    monkeypatch.setattr(ha, "resolve_videos_for_fixture", lambda *a, **k: [])
    ha.find_alternatives("k", _Quota(), 10**9, {}, now=NOW, root=tmp_path / "highlights",
                         fixtures_dir=tmp_path / "fixtures")
    data = json.loads(p.read_text())
    assert data["generated_at"] == "old"                  # bookkeeping isn't new content
    assert data["matches"][0]["alternatives"]["checks"] == 1
    assert ha.find_alternatives("k", _Quota(), 10**9, {}, now=NOW + timedelta(hours=1),
                                root=tmp_path / "highlights", fixtures_dir=tmp_path / "fixtures") == []


def test_catchup_budget_and_ceiling(tmp_path, monkeypatch):
    _only_serie_a(monkeypatch)
    old = [{"match_id": i, "date": f"2026-10-{i:02d}", "videos": [vid(f"c{i}")]} for i in range(1, 11)]
    _setup(tmp_path, old, [_fx(i, f"2026-10-{i:02d}") for i in range(1, 11)])
    order = []

    def spend(fixture, comp, config, key, quota, cap, **kw):
        order.append(fixture["match_id"])
        quota.units_used += 4
        return []

    monkeypatch.setattr(ha, "resolve_videos_for_fixture", spend)
    kw = dict(root=tmp_path / "highlights", fixtures_dir=tmp_path / "fixtures", now=NOW)
    ha.find_alternatives("k", _Quota(), 10**9, {}, catchup_units=10, **kw)
    assert order == [10, 9, 8]                            # newest first, stops at the budget
    order.clear()
    ha.find_alternatives("k", _Quota(used=6000), 10**9, {}, catchup_ceiling=5000, **kw)
    assert order == []                                    # busy day: no catch-up


def test_quota_cap_midway_writes_what_was_found(tmp_path, monkeypatch):
    _only_serie_a(monkeypatch)
    p = _setup(tmp_path, [{"match_id": 1, "date": "2026-11-21", "videos": [vid("a")]},
                          {"match_id": 2, "date": "2026-11-21", "videos": [vid("b")]}],
               [_fx(1, "2026-11-21"), _fx(2, "2026-11-21")])
    seq = iter([[vid("g", GLOBAL, "found")], hc.QuotaCapReached("cap")])

    def fake(*a, **k):
        r = next(seq)
        if isinstance(r, Exception):
            raise r
        return r

    monkeypatch.setattr(ha, "resolve_videos_for_fixture", fake)
    try:
        ha.find_alternatives("k", _Quota(), 10**9, {}, now=NOW, root=tmp_path / "highlights",
                             fixtures_dir=tmp_path / "fixtures")
        raise AssertionError("expected QuotaCapReached")
    except hc.QuotaCapReached:
        pass
    m = json.loads(p.read_text())["matches"]
    assert [v["video_id"] for v in m[0]["videos"]] == ["a", "g"]


def test_broadcaster_clip_taken_only_when_it_adds_a_missing_country(monkeypatch):
    """A match missing the US (channel clip blocks US/CA/ES) takes the US
    broadcaster's clip; a match missing only GB/IE/ES refuses it and moves on."""
    regions = {"UUcomp": {"blocked": ["CA", "ES", "US"]},
               "PLbroadcaster": {"allowed": ["PR", "US"]},
               "UUhome": None}
    searched = []

    def fake_search(playlist_id, *a, **k):
        searched.append(playlist_id)
        if playlist_id in k.get("exclude_ids", ()):
            return []
        return [{"video_id": playlist_id, "title": f"Arsenal v Chelsea | Highlights {playlist_id}",
                 "published_at": "2026-11-21"}]

    monkeypatch.setattr(hc, "search_playlist", fake_search)
    monkeypatch.setattr(hc, "find_gameweek_playlist", lambda *a, **k: None)
    monkeypatch.setattr(hc, "fetch_video_details", lambda ids, *a: {
        i: {"duration_seconds": 300, "is_portrait": False, "is_embeddable": True,
            "is_region_restricted": regions[i] is not None, "is_playable_nowhere": False,
            "region_restriction": regions[i]} for i in ids})

    missing_us = [vid("laliga", {"blocked": ["CA", "ES", "US"]})]
    got = hc.resolve_videos_for_fixture(FIX, "Premier League", _config(), "k", object(), 10**9,
                                        accept=ha.make_accept(missing_us))
    assert [v["video_id"] for v in got] == ["PLbroadcaster"]
    assert ha.uncovered(missing_us + got) == ["CA", "ES"]

    searched.clear()
    regions["UUcomp"] = {"allowed": ["US"]}    # now every clip before the club's is US-only
    missing_gb = [vid("cbs", US_ONLY)]
    got = hc.resolve_videos_for_fixture(FIX, "Premier League", _config(), "k", object(), 10**9,
                                        accept=ha.make_accept(missing_gb))
    assert list(dict.fromkeys(searched)) == ["UUcomp", "PLbroadcaster", "UUhome"]   # US-only clips refused
    assert [v["video_id"] for v in got] == ["UUhome"]


COPA_FIX = {"date": "2024-06-21", "home_team": "Argentina", "home_short": "Argentina", "home_tla": "",
            "away_team": "Canada", "away_short": "Canada", "away_tla": ""}
CA_ONLY = {"allowed": ["CA"]}


def _copa_config():
    return {"team_playlists": {}, "competition_channels": {},
            "competition_playlists": {"Copa America": {"TSN": ["PLtsn"]}}, "team_channels": {}}


def _details(regions, calls=None):
    def fake(ids, *a):
        if calls is not None:
            calls.append(list(ids))
        return {i: {"duration_seconds": 300, "is_portrait": False, "is_embeddable": True,
                    "is_region_restricted": bool(regions[i]), "is_playable_nowhere": False,
                    "region_restriction": regions[i] or None} for i in ids}
    return fake


def test_accept_runs_before_the_region_preference(monkeypatch):
    """Copa 2024 Argentina v Canada: TSN's playlist returns an interview that plays
    everywhere with its Canada-only highlights. Preferring the unrestricted
    interview first, then refusing it (no highlight word), lost the CA clip."""
    regions = {"interview": GLOBAL, "full": CA_ONLY}
    monkeypatch.setattr(hc, "search_playlist", lambda pl, *a, **k: [
        {"video_id": "interview", "title": "Should Canada be happy with the result against Argentina?",
         "published_at": "2024-06-21"},
        {"video_id": "full", "title": "Argentina vs. Canada Full Highlights | Copa America 2024",
         "published_at": "2024-06-21"},
    ])
    monkeypatch.setattr(hc, "find_gameweek_playlist", lambda *a, **k: None)
    monkeypatch.setattr(hc, "fetch_video_details", _details(regions))
    fox = [vid("fox", US_ONLY, "Argentina vs. Canada Highlights | 2024 Copa América")]
    got = hc.resolve_videos_for_fixture(COPA_FIX, "Copa America", _copa_config(), "k", object(), 10**9,
                                        accept=ha.make_accept(fox))
    assert [v["video_id"] for v in got] == ["full"] and got[0]["region"] == CA_ONLY

    # The main fetch (no accept) is unchanged: the clip that plays everywhere wins.
    got = hc.resolve_videos_for_fixture(COPA_FIX, "Copa America", _copa_config(), "k", object(), 10**9)
    assert [v["video_id"] for v in got] == ["interview"]


def test_refused_candidates_do_not_hide_a_later_page(monkeypatch):
    """Copa 2024 Uruguay v Bolivia: search_playlist stops at the first page with a
    candidate; when accept refuses all of them ("GAME IN 25", no highlight word),
    the tier searches again past them and finds the highlights further on."""
    regions = {"game25": CA_ONLY, "full": CA_ONLY}
    excludes = []

    def fake_search(pl, *a, **k):
        excludes.append(set(k.get("exclude_ids", ())))
        if "game25" not in k.get("exclude_ids", ()):
            return [{"video_id": "game25", "title": "GAME IN 25: Argentina vs. Canada | Copa America",
                     "published_at": "2024-06-21"}]
        return [{"video_id": "full", "title": "Argentina vs. Canada FULL HIGHLIGHTS | Copa America",
                 "published_at": "2024-06-21"}]

    calls = []
    monkeypatch.setattr(hc, "search_playlist", fake_search)
    monkeypatch.setattr(hc, "find_gameweek_playlist", lambda *a, **k: None)
    monkeypatch.setattr(hc, "fetch_video_details", _details(regions, calls))
    fox = [vid("fox", US_ONLY, "Argentina vs. Canada Highlights | 2024 Copa América")]
    got = hc.resolve_videos_for_fixture(COPA_FIX, "Copa America", _copa_config(), "k", object(), 10**9,
                                        accept=ha.make_accept(fox))
    assert [v["video_id"] for v in got] == ["full"]
    assert excludes == [set(), {"game25"}]
    assert calls == [["game25"], ["full"]]          # one videos.list per round


def test_search_playlist_pages_on_past_excluded_ids():
    """exclude_ids: skipped as if absent, so the search reads the next page (from
    the run's page cache here: no request, no quota)."""
    def item(vid_id, title):
        return {"snippet": {"title": title, "publishedAt": "2024-06-21T03:00:00Z",
                            "resourceId": {"videoId": vid_id}}}
    cache = {
        ("PLtsn", ""): {"items": [item("game25", "GAME IN 25: Argentina vs. Canada")],
                        "nextPageToken": "p2"},
        ("PLtsn", "p2"): {"items": [item("full", "Argentina vs. Canada FULL HIGHLIGHTS")]},
    }
    kw = dict(requires_both_teams=True, bypass_highlight_allowlist=True, page_cache=cache)
    first = hc.search_playlist("PLtsn", "k", COPA_FIX, "Copa America", object(), 10**9, **kw)
    assert [v["video_id"] for v in first] == ["game25"]          # stops at page 1
    later = hc.search_playlist("PLtsn", "k", COPA_FIX, "Copa America", object(), 10**9,
                               exclude_ids={"game25"}, **kw)
    assert [v["video_id"] for v in later] == ["full"]


def test_fixture_index_matches_the_matchers_shape(tmp_path):
    fx = tmp_path / "serie-a"
    fx.mkdir()
    (fx / "2026.json").write_text(json.dumps({"fixtures": [_fx(7, "2026-11-21")]}))
    f = ha.fixture_index("serie-a", 2026, tmp_path)[7]
    assert (f["home_short"], f["away_tla"], f["date"], f["matchday"]) == ("Lazio", "LEC", "2026-11-21", 12)
    assert f["score"]["fullTime"] == {"home": 2, "away": 0}


def test_fetch_run_calls_pass_after_region_fill():
    from pathlib import Path
    src = (Path(hc.__file__).parent / "fetch_highlights.py").read_text(encoding="utf-8")
    assert src.index("find_alternatives(") > src.index("fill_missing_regions(yt_key")


# ── last season + records without fixture data ────────────────────────────────

def test_fixture_from_record_builds_a_matcher_fixture(tmp_path):
    p = tmp_path / "matchday-3.json"
    f = ha.fixture_from_record({"match_id": 5, "home_team": "Arsenal FC", "away_team": "SSC Napoli",
                                "date": "2025-10-01", "videos": []}, p)
    assert (f["home_short"], f["away_short"], f["matchday"], f["stage"], f["score"]) == \
        ("Arsenal FC", "SSC Napoli", 3, "LEAGUE_STAGE", {})
    assert ha.fixture_from_record({"match_id": 6, "home_team": "A", "date": "2025-10-01"}, p) is None
    g = ha.fixture_from_record({"match_id": 7, "home_team": "A", "away_team": "B", "date": "2025-10-01"},
                               tmp_path / "final.json")
    assert g["matchday"] is None and g["stage"] == "REGULAR_SEASON"


def test_catchup_includes_last_season_after_this_one(tmp_path, monkeypatch):
    monkeypatch.setattr(ha, "ALT_COMPS", {"Serie A"})
    monkeypatch.setattr(ha, "season_for_competition", lambda comp, now=None: 2026)
    root = tmp_path / "highlights" / "serie-a"
    for season, date, mid in [(2026, "2026-10-04", 1), (2025, "2026-05-24", 2), (2024, "2025-05-25", 3)]:
        (root / str(season)).mkdir(parents=True)
        (root / str(season) / "gameweek-38.json").write_text(json.dumps({"matches": [
            {"match_id": mid, "home_team": "SS Lazio", "away_team": "US Lecce", "date": date,
             "videos": [vid(f"c{mid}")]}]}), encoding="utf-8")
    recent, catchup = ha._candidates(tmp_path / "highlights", tmp_path / "fixtures", NOW,
                                     tmp_path / "tournament-groups")
    assert recent == []
    assert [it[3]["match_id"] for it in catchup] == [1, 2]     # 2024 is out of range
    assert catchup[1][4]["home_short"] == "SS Lazio"           # built from the record


def test_ucl_is_current_season_only(tmp_path, monkeypatch):
    monkeypatch.setattr(ha, "ALT_COMPS", {"Champions League", "Serie A"})
    monkeypatch.setattr(ha, "season_for_competition", lambda comp, now=None: 2026)
    for slug, season, mid in [("ucl", 2026, 1), ("ucl", 2025, 2), ("serie-a", 2025, 3)]:
        d = tmp_path / "highlights" / slug / str(season)
        d.mkdir(parents=True, exist_ok=True)
        (d / "matchday-1.json").write_text(json.dumps({"matches": [
            {"match_id": mid, "home_team": "A", "away_team": "B", "date": f"{season}-10-01",
             "videos": [vid(f"c{mid}")]}]}), encoding="utf-8")
    _, catchup = ha._candidates(tmp_path / "highlights", tmp_path / "fixtures", NOW,
                                tmp_path / "tournament-groups")
    assert sorted(it[3]["match_id"] for it in catchup) == [1, 3]   # UCL 2025 skipped


def test_ucl_archive_season_is_read(tmp_path):
    arch = tmp_path / "tournament-groups" / "ucl"
    arch.mkdir(parents=True)
    (arch / "2025.json").write_text(json.dumps({"season": 2025, "groupMatches": [], "matches": [
        {"id": 77, "utcDate": "2026-05-30T16:00:00Z", "stage": "FINAL",
         "homeTeam": {"name": "Paris Saint-Germain FC", "tla": "PSG"},
         "awayTeam": {"name": "Arsenal FC", "tla": "ARS"}}]}))
    idx = ha.fixture_index("ucl", 2025, tmp_path / "fixtures", tmp_path / "tournament-groups")
    assert idx[77]["stage"] == "FINAL" and idx[77]["home_tla"] == "PSG"


# ── new sources re-open checked matches (2026-11-23) ──────────────────────────

def _cfg(playlists=None, broadcasters=None):
    return {"competition_channels": {"Champions League": ""},
            "competition_playlists": {"Champions League": playlists or {"CBS": ["PLcbs0000000"]}},
            "broadcaster_channels": {"Champions League": broadcasters or []}}


def test_fingerprint_changes_only_with_the_competitions_sources():
    a = ha.sources_fingerprint(_cfg(), "Champions League")
    assert a == ha.sources_fingerprint(_cfg(), "Champions League")
    b = ha.sources_fingerprint(_cfg({"CBS": ["PLcbs0000000"], "DAZN": ["PLRnudrgaT-tc"]}), "Champions League")
    assert a != b
    # Another competition's config doesn't move it.
    other = {**_cfg(), "competition_playlists": {**_cfg()["competition_playlists"], "Serie A": {"X": ["PLx"]}}}
    assert ha.sources_fingerprint(other, "Champions League") == a


def test_checked_match_is_due_again_after_a_source_is_added():
    old = ha.sources_fingerprint(_cfg(), "Champions League")
    new = ha.sources_fingerprint(_cfg({"CBS": ["PLcbs0000000"], "DAZN": ["PLRnudrgaT-tc"]}), "Champions League")
    m = _m("2026-10-01", checks=1, last="2026-11-01T00:00:00Z")
    m["alternatives"]["sources"] = old
    assert not ha.due(m, NOW, "Champions League", old)
    assert ha.due(m, NOW, "Champions League", new)


def test_unstamped_records_recheck_only_listed_competitions():
    m = _m("2026-10-01", checks=1, last="2026-11-01T00:00:00Z")      # no "sources"
    assert ha.due(m, NOW, "Champions League", "abc")                  # UCL sources changed
    assert not ha.due(m, NOW, "Serie A", "abc")                       # unchanged: no re-check
    assert not ha.due(m, NOW)                                         # no fingerprint: old rule


def test_deleted_clip_title_does_not_block_its_reupload():
    dead = vid("old", {"allowed": []}, "Freiburg Turn It Around Late! | Highlights")
    accept = ha.make_accept([dead])
    assert accept(vid("new", {"blocked": ["DE"]}, "Freiburg Turn It Around Late! | Highlights"))
    live = vid("cbs", US_ONLY, "Same Title | Highlights")
    assert not ha.make_accept([live])(vid("dup", GLOBAL, "Same Title | Highlights"))


def test_tournament_fixtures_read_from_groups_file_without_season(tmp_path):
    groups = tmp_path / "tournament-groups"
    groups.mkdir()
    _mkparent(groups / "world-cup" / "2026.json").write_text(json.dumps({"slug": "world-cup", "groupMatches": [
        {"match_id": 5, "utcDate": "2026-06-11T19:00:00Z", "group": "GROUP_A", "matchday": 1,
         "homeTeam": {"name": "Mexico", "tla": "MEX"}, "awayTeam": {"name": "South Africa", "tla": "RSA"},
         "score": {"fullTime": {"home": 2, "away": 0}}}], "matches": []}), encoding="utf-8")
    idx = ha.fixture_index("world-cup", 2026, tmp_path / "fixtures", groups)
    assert idx[5]["home_tla"] == "MEX" and idx[5]["score"]["fullTime"]["home"] == 2
    assert ha.fixture_index("world-cup", 2022, tmp_path / "fixtures", groups) == {}


def test_feyenoord_rotterdam_matches_plain_feyenoord_titles():
    toks = hc.team_tokens("Feyenoord Rotterdam", "Feyenoord Rotterdam", "")
    assert "feyenoord" in toks


def test_keeps_searching_while_a_country_is_uncovered(tmp_path, monkeypatch):
    """The matcher stops at the first source with an accepted clip (DAZN's CA
    clip); a second round finds TNT's GB/IE one, a third ES."""
    _only_serie_a(monkeypatch)
    p = _setup(tmp_path, [{"match_id": 1, "date": "2026-10-01", "home_team": "SS Lazio",
                           "away_team": "US Lecce", "videos": [vid("cbs")]}], [_fx(1, "2026-10-01")])
    pool = [vid("dazn", {"allowed": ["CA", "NZ"]}), vid("tnt", {"allowed": ["GB", "IE"]}),
            vid("es", {"allowed": ["ES"]})]
    rounds = []

    def fake_resolve(fixture, comp, config, key, quota, cap, **kw):
        rounds.append(1)
        for c in pool:                       # first accepted source wins, like the matcher
            if kw["accept"](c):
                return [c]
        return []

    monkeypatch.setattr(ha, "resolve_videos_for_fixture", fake_resolve)
    ha.find_alternatives("k", _Quota(), 10**9, {}, now=NOW,
                         root=tmp_path / "highlights", fixtures_dir=tmp_path / "fixtures")
    m = json.loads(p.read_text())["matches"][0]
    assert [v["video_id"] for v in m["videos"]] == ["cbs", "dazn", "tnt", "es"]
    assert len(rounds) == ha.ALT_MAX_ROUNDS and ha.uncovered(m["videos"]) == []


def test_lost_coverage_reopens_the_check():
    dead = {"match_id": 1, "date": "2026-10-01", "videos": [vid("old", {"allowed": []})],
            "alternatives": {"checks": 1, "last": "2026-11-01T00:00:00Z"}}
    assert ha.due(dead, NOW, "Bundesliga", "fp")                       # legacy: nothing plays
    dead["alternatives"].update(sources="fp", covered=[])
    assert not ha.due(dead, NOW, "Bundesliga", "fp")                   # checked as dead: done
    m = {"match_id": 2, "date": "2026-10-01", "videos": [vid("a", {"allowed": ["CA"]})],
         "alternatives": {"checks": 1, "last": "2026-11-01T00:00:00Z", "sources": "fp",
                          "covered": ["US", "CA"]}}                    # US clip has gone
    assert ha.due(m, NOW, "Serie A", "fp")
    m["alternatives"]["covered"] = ["CA"]
    assert not ha.due(m, NOW, "Serie A", "fp")


def test_new_launch_country_reopens_the_check_once():
    """FR joins (countries.json: hidden -> testing): a match checked for the
    legacy five countries is due once more if it can't play in France."""
    blocked_fr = {"match_id": 3, "date": "2026-10-01",
                  "videos": [vid("l1", {"blocked": ["FR"]})],
                  "alternatives": {"checks": 1, "last": "2026-11-01T00:00:00Z", "sources": "fp",
                                   "covered": ["US", "GB", "CA", "IE", "ES"]}}
    assert not ha.due(blocked_fr, NOW, "Ligue 1", "fp")            # FR not worked on yet
    hc.LAUNCH_COUNTRIES.append("FR")
    assert ha.due(blocked_fr, NOW, "Ligue 1", "fp")                # legacy record: looked for 5
    blocked_fr["alternatives"]["countries"] = list(hc.LAUNCH_COUNTRIES)
    assert not ha.due(blocked_fr, NOW, "Ligue 1", "fp")            # checked for FR: done
    plays_fr = {"match_id": 4, "date": "2026-10-01", "videos": [vid("g", GLOBAL), vid("a")],
                "alternatives": {"checks": 1, "last": "2026-11-01T00:00:00Z", "sources": "fp"}}
    assert not ha.due(plays_fr, NOW, "Ligue 1", "fp")              # FR already plays


def test_check_records_the_countries_it_looked_for(tmp_path, monkeypatch):
    hc.LAUNCH_COUNTRIES.append("FR")
    p = _setup(tmp_path, [{"match_id": 1, "home_team": "Lazio", "away_team": "Lecce",
                           "date": "2026-11-21", "videos": [vid("cbs")]}], [_fx(1, "2026-11-21")])
    _only_serie_a(monkeypatch)
    monkeypatch.setattr(ha, "resolve_videos_for_fixture", lambda *a, **kw: [])
    ha.find_alternatives("k", _Quota(), 10**9, {}, now=NOW,
                         root=tmp_path / "highlights", fixtures_dir=tmp_path / "fixtures")
    state = json.loads(p.read_text())["matches"][0]["alternatives"]
    assert state["countries"] == ["US", "GB", "CA", "IE", "ES", "FR"]


def test_club_channel_change_reopens_the_check_once():
    """A club channel added for one of the teams: the match is searched once more
    (club sources aren't in the competition fingerprint)."""
    m = {"match_id": 5, "home_team": "Feyenoord Rotterdam", "away_team": "Como 1907",
         "date": "2026-10-14", "videos": [vid("us", {"allowed": ["US"]})],
         "alternatives": {"checks": 1, "last": "2026-11-01T00:00:00Z", "sources": "fp",
                          "countries": list(hc.LAUNCH_COUNTRIES), "clubs": ["UCcomo"],
                          "club_rules": ha.CLUB_TITLE_RULES_VERSION}}
    channels = {"Como 1907": "UCcomo"}
    assert not ha.due(m, NOW, "Champions League", "fp", ha.club_channels(channels, m))
    channels["Feyenoord Rotterdam"] = "UCfeye"
    assert ha.club_channels(channels, m) == ["UCcomo", "UCfeye"]
    assert ha.due(m, NOW, "Champions League", "fp", ha.club_channels(channels, m))
    m["alternatives"]["clubs"] = ["UCfeye", "UCcomo"]                 # order doesn't matter
    assert not ha.due(m, NOW, "Champions League", "fp", ha.club_channels(channels, m))
    assert not ha.due(m, NOW, "Champions League", "fp", None)        # club changes ignored


def test_unstamped_records_reopen_only_for_the_fixed_clubs():
    rec = {"checks": 1, "last": "2026-11-01T00:00:00Z", "sources": "fp",
           "countries": list(hc.LAUNCH_COUNTRIES), "club_rules": ha.CLUB_TITLE_RULES_VERSION}
    fixed = {"match_id": 6, "home_team": "VfB Stuttgart", "away_team": "Club Atlético de Madrid",
             "date": "2026-10-20", "videos": [vid("us", {"allowed": ["US"]})], "alternatives": dict(rec)}
    other = {**fixed, "match_id": 7, "away_team": "SSC Napoli", "alternatives": dict(rec)}
    assert ha.due(fixed, NOW, "Champions League", "fp", ["UCatm"])
    assert not ha.due(other, NOW, "Champions League", "fp", ["UCnap"])


def test_alias_change_reopens_the_teams_matches_once():
    """A title alias added for a team (ALIASES_CHANGED): its matches checked before
    then are due once more; the re-check's newer ``last`` closes it again."""
    rec = {"checks": 2, "last": "2026-12-04T08:06:15Z", "sources": "fp",
           "countries": list(hc.LAUNCH_COUNTRIES), "clubs": []}
    cv = {"match_id": 537369, "home_team": "Spain", "away_team": "Cape Verde Islands",
          "date": "2026-06-15", "videos": [vid("fox", {"allowed": ["US"]})], "alternatives": dict(rec)}
    other = {**cv, "match_id": 1, "away_team": "Japan", "alternatives": dict(rec)}
    assert ha.due(cv, NOW, "World Cup", "fp", [])
    assert not ha.due(other, NOW, "World Cup", "fp", [])
    cv["alternatives"] = {**rec, "checks": 3, "last": "2026-12-05T00:00:00Z"}
    assert not ha.due(cv, NOW, "World Cup", "fp", [])


def test_undated_fixture_rows_take_the_records_date(tmp_path, monkeypatch):
    """Copa America 2024's rebuilt rows have no utcDate: the matcher fixture keeps
    the cached record's date so the clip-posting window still applies."""
    monkeypatch.setattr(ha, "ALT_COMPS", {"Copa America"})
    monkeypatch.setattr(ha, "season_for_competition", lambda comp, now=None: 2024)
    tg = tmp_path / "tournament-groups"
    tg.mkdir()
    _mkparent(tg / "copa-america" / "2024.json").write_text(json.dumps({"season": 2024, "matches": [], "groupMatches": [
        {"match_id": 9, "group": "GROUP_A", "matchday": 1, "status": "FINISHED",
         "homeTeam": {"name": "Argentina"}, "awayTeam": {"name": "Canada"},
         "score": {"fullTime": {"home": 2, "away": 0}}}]}), encoding="utf-8")
    d = tmp_path / "highlights" / "copa-america" / "2024"
    d.mkdir(parents=True)
    (d / "matchday-1.json").write_text(json.dumps({"matches": [
        {"match_id": 9, "home_team": "Argentina", "away_team": "Canada", "date": "2024-06-21",
         "videos": [vid("fox", {"allowed": ["US"]})]}]}), encoding="utf-8")
    _, catchup = ha._candidates(tmp_path / "highlights", tmp_path / "fixtures", NOW, tg)
    assert [it[4]["date"] for it in catchup] == ["2024-06-21"]
    assert catchup[0][4]["score"] == {"fullTime": {"home": 2, "away": 0}}   # from the fixture row


def test_title_rules_version_moves_only_its_competitions_fingerprint(monkeypatch):
    """TITLE_RULES_VERSION is part of the fingerprint of its competition only, so
    bumping Ligue 1's re-opens Ligue 1 checks (sources_changed) and nothing else."""
    cfg = {"competition_channels": {"Ligue 1": "UCl1", "Serie A": "UCsa"}}
    monkeypatch.setattr(ha, "TITLE_RULES_VERSION", {})
    l1, sa = ha.sources_fingerprint(cfg, "Ligue 1"), ha.sources_fingerprint(cfg, "Serie A")
    monkeypatch.setattr(ha, "TITLE_RULES_VERSION", {"Ligue 1": 1})
    assert ha.sources_fingerprint(cfg, "Ligue 1") != l1
    assert ha.sources_fingerprint(cfg, "Serie A") == sa
    m = {"match_id": 1, "home_team": "A", "away_team": "B", "date": "2026-09-13",
         "videos": [vid("en", {"allowed": ["US"]})],
         "alternatives": {"checks": 1, "last": "2026-11-01T00:00:00Z", "sources": l1,
                          "countries": list(hc.LAUNCH_COUNTRIES), "clubs": []}}
    assert ha.due(m, NOW, "Ligue 1", ha.sources_fingerprint(cfg, "Ligue 1"), [])
    assert not ha.due(m, NOW, "Ligue 1", l1, [])


def test_finished_match_without_any_clip_gets_one_catch_up_search(tmp_path, monkeypatch):
    """A match the fetch found no clip for is searched once it is past the recent
    window - but only when the fixture data says it was played."""
    monkeypatch.setattr(ha, "ALT_COMPS", {"Europa League"})
    monkeypatch.setattr(ha, "season_for_competition", lambda comp, now=None: 2026)
    old = {"match_id": 1, "home_team": "NEC Nijmegen", "away_team": "Levski Sofia",
           "date": "2026-10-15", "videos": []}
    now = datetime(2026, 12, 4, tzinfo=timezone.utc)
    assert ha.due(old, now, "Europa League", "fp", [])
    assert not ha.due({**old, "date": "2026-12-01"}, now, "Europa League", "fp", [])     # recent
    assert not ha.due({**old, "alternatives": {"checks": 1, "sources": "fp"}}, now, "Europa League", "fp", [])
    assert ha.due({**old, "alternatives": {"checks": 1, "sources": "old"}}, now, "Europa League", "fp", [])

    tg = tmp_path / "tournament-groups"
    tg.mkdir()
    rows = [{"match_id": 1, "status": "FINISHED", "utcDate": "2026-10-15T16:45:00Z",
             "homeTeam": {"name": "NEC Nijmegen"}, "awayTeam": {"name": "Levski Sofia"}},
            {"match_id": 2, "status": "POSTPONED", "utcDate": "2026-10-15T16:45:00Z",
             "homeTeam": {"name": "A"}, "awayTeam": {"name": "B"}}]
    _mkparent(tg / "uel" / "2026.json").write_text(json.dumps({"season": 2026, "groupMatches": rows, "matches": []}), encoding="utf-8")
    d = tmp_path / "highlights" / "uel" / "2026"
    d.mkdir(parents=True)
    (d / "matchday-2.json").write_text(json.dumps({"matches": [
        old, {**old, "match_id": 2, "home_team": "A", "away_team": "B"},
        {**old, "match_id": 3, "home_team": "C", "away_team": "D"}]}), encoding="utf-8")   # 3: no fixture
    _, catchup = ha._candidates(tmp_path / "highlights", tmp_path / "fixtures", now, tg)
    assert [it[3]["match_id"] for it in catchup] == [1]


def test_summer_tournament_keeps_last_edition_until_the_next_has_clips(tmp_path):
    """Copa America moves to 2028 on 2028-01-01, months before any 2028 clip:
    the pass keeps checking 2024 until highlights/copa-america/2028/ exists."""
    root = tmp_path / "copa-america"
    (root / "2024").mkdir(parents=True)
    march_2028 = datetime(2028, 3, 1, tzinfo=timezone.utc)
    assert ha.alt_seasons("Copa America", root, march_2028) == [2024]
    (root / "2028").mkdir()
    assert ha.alt_seasons("Copa America", root, march_2028) == [2028]
    assert ha.alt_seasons("Copa America", root, datetime(2026, 12, 8, tzinfo=timezone.utc)) == [2024]


def test_league_seasons_are_unchanged(tmp_path, monkeypatch):
    monkeypatch.setattr(ha, "season_for_competition", lambda comp, now=None: 2026)
    assert ha.alt_seasons("Serie A", tmp_path / "serie-a", NOW) == [2026, 2025]
    assert ha.alt_seasons("Champions League", tmp_path / "ucl", NOW) == [2026]


def test_candidates_read_the_last_copa_edition_in_the_next_edition_year(tmp_path, monkeypatch):
    monkeypatch.setattr(ha, "ALT_COMPS", {"Copa America"})
    tg = tmp_path / "tournament-groups" / "copa-america"
    tg.mkdir(parents=True)
    (tg / "2024.json").write_text(json.dumps({"season": 2024, "matches": [], "groupMatches": [
        {"match_id": 9, "status": "FINISHED", "utcDate": "",
         "homeTeam": {"name": "Argentina"}, "awayTeam": {"name": "Canada"},
         "score": {"fullTime": {"home": 2, "away": 0}}}]}), encoding="utf-8")
    d = tmp_path / "highlights" / "copa-america" / "2024"
    d.mkdir(parents=True)
    (d / "matchday-1.json").write_text(json.dumps({"matches": [
        {"match_id": 9, "home_team": "Argentina", "away_team": "Canada", "date": "2024-06-21",
         "videos": [vid("fox", {"allowed": ["US"]})]}]}), encoding="utf-8")
    now = datetime(2028, 3, 1, tzinfo=timezone.utc)
    _, catchup = ha._candidates(tmp_path / "highlights", tmp_path / "fixtures", now,
                                tmp_path / "tournament-groups")
    assert [it[3]["match_id"] for it in catchup] == [9]
