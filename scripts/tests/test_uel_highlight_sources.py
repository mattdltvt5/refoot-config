"""Europa League highlight sources (PR 3 of the Europa League work): TUDN's
2026/27 playlists for the US and TNT Sports' for GB/IE, the "highlights" title
rule for Europa League broadcaster playlists, and the title spellings those
broadcasters use. Titles below are real ones from the playlists. No API calls."""
import json
from datetime import date

import fixture_providers as fp
import highlight_alternatives as ha
import highlights_common as hc
import rights_registry as rr
import source_health_scan as scan


def _mkparent(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


TUDN = "UCSo19KhHogXxu3sFsOpqrcQ"
TNT = "UC4i_9WvfPRTuRWEaWyfKuFw"
TUDN_PLAYLISTS = ["PLbjpW6CPW-cY", "PLcE9NeEBOTA8"]
TNT_PLAYLIST = "PLRlbVVd4wIDU"


# ── sources.json + rights registry ───────────────────────────────────────────

def test_real_sources_json_lists_the_uel_playlists_tudn_first():
    pl = hc.load_sources()["competition_playlists"]["Europa League"]
    assert pl["TUDN USA"][:2] == TUDN_PLAYLISTS
    assert "PLKl0099ohpvEo_T-iaq1lFbPDxVq2txdy" in pl["TUDN USA"]   # 2025/26 kept
    assert pl["TNT Sports Football"] == [TNT_PLAYLIST]
    order = list(pl)
    assert order.index("TUDN USA") < order.index("TNT Sports Football")


def test_rights_registry_approves_tudn_us_and_tnt_gb_ie():
    when = date(2026, 11, 29)

    def approved(cc):
        return [e for e in rr.active_entries("uel", cc, when)
                if e["status"] == "approved" and e["role"] == "highlights"]

    us = approved("US")
    assert [e["holder"] for e in us] == ["TUDN", "CBS / Paramount+"]   # CBS: test_uel_cbs_europe.py
    assert rr.entry_source_ids(us[0]) == {"UU" + TUDN[2:], *TUDN_PLAYLISTS}
    for cc in ("GB", "IE"):
        got = approved(cc)
        assert [e["holder"] for e in got] == ["TNT Sports"]
        assert rr.entry_source_ids(got[0]) == {"UU" + TNT[2:], TNT_PLAYLIST}


# ── "highlights" required for Europa League broadcaster playlists ────────────

def test_uel_playlists_require_highlights_other_competitions_unchanged():
    assert hc.BROADCASTER_PLAYLIST_REQUIRED_TERMS == {"Europa League": ["highlights"]}


FIX = {"date": "2026-11-26", "kickoff": "2026-11-26T17:45:00Z",
       "home_team": "PAE Olympiakos SFP", "home_short": "Olympiakos", "home_tla": "",
       "away_team": "AC Milan", "away_short": "Milan", "away_tla": "MIL",
       "matchday": 5, "stage": "LEAGUE_STAGE", "status": "FINISHED",
       "score": {"fullTime": {"home": 2, "away": 4}}}


def _page(*titles):
    return {"items": [{"snippet": {"title": t, "publishedAt": "2026-11-26T20:00:00Z",
                                   "resourceId": {"videoId": f"v{i}"}}}
                      for i, t in enumerate(titles)]}


TUDN_TITLES = [
    "¡GRITO DE GOL! Maignan hace autogol - Olympiacos vs AC Milan | UEFA Europa League - J5 2026-27",
    "MINI RESUMEN - Olympiacos vs AC Milan | UEFA Europa League",
    "¡Milan liquida el partido! - Olympiacos vs AC Milan | UEFA Europa League - J5 Fase de Liga 2026-27",
    "HIGHLIGHTS - Olympiacos vs AC Milan | UEFA Europa League - Jornada 5 Fase de Liga 2026-27 | TUDN",
]


class _Quota:
    def increment(self, cap):
        pass


def _search(required_terms):
    cache = {("PLx", ""): _page(*TUDN_TITLES)}
    got = hc.search_playlist("PLx", "k", FIX, "Europa League", _Quota(), 10**9,
                             requires_both_teams=True, date_window_days=7,
                             bypass_highlight_allowlist=True, required_terms=required_terms,
                             page_cache=cache)
    return [v["title"] for v in got]


def test_required_term_keeps_only_the_highlights_package():
    assert len(_search(())) == 3   # the bypass lets the goal clips in (MINI RESUMEN is blocklisted)
    assert _search(["highlights"]) == [TUDN_TITLES[3]]


def test_matcher_passes_the_term_to_uel_broadcaster_playlists_only(monkeypatch):
    calls = []

    def fake_search(playlist_id, *a, required_terms=(), **k):
        calls.append((playlist_id, tuple(required_terms)))
        return []

    monkeypatch.setattr(hc, "search_playlist", fake_search)
    monkeypatch.setattr(hc, "find_gameweek_playlist", lambda *a, **k: None)
    cfg = {"team_playlists": {}, "competition_channels": {}, "team_channels": {},
           "broadcaster_channels": {},
           "competition_playlists": {"Europa League": {"TUDN USA": ["PLtudn"]},
                                     "Champions League": {"CBS": ["PLcbs"]}}}
    hc.resolve_videos_for_fixture(FIX, "Europa League", cfg, "k", object(), 10**9)
    hc.resolve_videos_for_fixture(FIX, "Champions League", cfg, "k", object(), 10**9)
    assert calls == [("PLtudn", ("highlights",)), ("PLcbs", ())]


def test_mini_resumen_shorts_are_blocked_even_when_titled_highlights():
    title = "MINI RESUMEN: Bournemouth vs. Milan - Game Highlights"
    assert hc.title_block_reason(title)
    assert not hc.is_highlight_title(title, required_terms=["highlights"])


def test_cached_uel_broadcaster_clip_without_highlights_is_dropped():
    short = {"title": TUDN_TITLES[2], "tier_used": 4}
    package = {"title": TUDN_TITLES[3], "tier_used": 4}
    assert hc.title_gate_guard(short, FIX, "Europa League") == "title_gate_missing_required_term"
    assert hc.title_gate_guard(package, FIX, "Europa League") is None
    assert hc.title_gate_guard(short, FIX, "Champions League") is None


def test_weekly_scan_applies_the_same_rule():
    assert not scan.title_passes("broadcaster_playlist", "Europa League", TUDN_TITLES[2])
    assert scan._fail_reason("broadcaster_playlist", "Europa League", TUDN_TITLES[2]) \
        == "missing-required-term"
    assert scan.title_passes("broadcaster_playlist", "Europa League", TUDN_TITLES[3])
    assert scan.title_passes("broadcaster_playlist", "Champions League", TUDN_TITLES[2])
    assert scan.title_passes("team_playlist", "Europa League", TUDN_TITLES[2])


# ── team spellings ────────────────────────────────────────────────────────────

def _hit(team, title, short="", tla=""):
    norm = hc._normalize(title)
    return any(tok in norm for tok in hc.team_tokens(team, short or team, tla))


SPELLINGS = [
    ("Lillestrøm", "HIGHLIGHTS - Lillestrom vs  Torreense | UEFA Europa League - Fase de Liga"),
    ("NEC Nijmegen", "HIGHLIGHTS - Juventus vs NEC | UEFA Europa League - Fase de Liga"),
    ("NEC Nijmegen", "HIGHLIGHTS - Dinamo vs N.E.C. | UEFA Europa League - Jornada 3"),
    ("Hapoel Be'er Sheva", "HIGHLIGHTS - H Beer Sheva vs Dinamo Zagreb | UEFA Europa League"),
    ("GNK Dinamo Zagreb", "HIGHLIGHTS - GNK Dinamo vs Bayer Leverkusen | UEFA Europa League"),
    ("Olympique de Marseille", "HIGHLIGHTS - Bayer Leverkusen vs Marsella | UEFA Europa League"),
    ("Ararat-Armenia", "SUPER EXTENDED HIGHLIGHTS - Salzburg vs Ararat| UEFA Europa League"),
    ("AZ Alkmaar", "Le Fée Seals Historic Win! | Sunderland 1-0 Alkmaar | UEFA Europa League Highlights"),
    ("Torreense", "HIGHLIGHTS - SC Torrense vs Sounderland AFC | UEFA Europa League - Jornada 2"),
    ("Sunderland AFC", "HIGHLIGHTS - SC Torrense vs Sounderland AFC | UEFA Europa League - Jornada 2"),
    # 2025/26 (TUDN's previous playlist)
    ("Crvena Zvezda", "HIGHLIGHTS - Estrella Roja vs Lille | UEFA Europa League - Playoffs-Vuelta"),
    ("SC Freiburg", "HIGHLIGHTS - Friburgo vs Genk | UEFA Europa League - Octavos de Final"),
    ("Bologna FC 1909", "HIGHLIGHTS - Aston Villa vs Bolonia | UEFA Europa League - Cuartos de Final"),
    ("Utrecht", "HIGHLIGHTS - Celtic vs Ultrecht | UEFA Europa League - Jornada 8 2025-26"),
    ("FCSB", "HIGHLIGHTS  - FSCB vs Feyenoord | UEFA Europa League - Jornada 6 2025"),
    ("Fenerbahçe SK", "HIGHLIGHTS - FCSB vs Fenerbache | UEFA Europa League - Jornada 8 2025-26"),
    ("Ferencváros TC", "HIGHLIGHTS - Fenecvaros vs Rangers | UEFA Europa League - Jornada 6 2025-26"),
    ("Nottingham Forest FC", "HIGHLIGHTS - Nothingham vs Porto | UEFA Europa League - Cuartos de Final"),
    ("Nottingham Forest FC", "HIGHLIGHTS - Notthingham Forest vs Fenerbahçe | UEFA Europa League"),
]


def test_broadcaster_spellings_match_the_fixture_names():
    missed = [(team, title) for team, title in SPELLINGS if not _hit(team, title)]
    assert missed == []


def test_new_alias_keys_stay_the_thesportsdb_fixture_names():
    """The TheSportsDB provider names unmatched clubs by their title-alias key, so
    adding aliases must not rename them (or pull them onto a football-data team)."""
    idx = fp.TsdbTeamIndex([])
    for tsdb_name, canonical in [("Lillestrøm", "Lillestrøm"), ("Lillestrom", "Lillestrøm"),
                                 ("NEC Nijmegen", "NEC Nijmegen"), ("AZ Alkmaar", "AZ Alkmaar"),
                                 ("Ararat-Armenia", "Ararat-Armenia"), ("Torreense", "Torreense"),
                                 ("Hapoel Be'er Sheva", "Hapoel Be'er Sheva"),
                                 ("Crvena Zvezda", "Crvena Zvezda"), ("Utrecht", "Utrecht")]:
        assert idx.canonical_name(tsdb_name) == canonical, tsdb_name


# ── alternatives pass ─────────────────────────────────────────────────────────

def test_alternatives_cover_the_europa_league_current_season_only():
    assert "Europa League" in ha.ALT_COMPS
    assert "Europa League" in ha.ALT_CURRENT_SEASON_ONLY


def test_fixture_index_reads_uel_from_tournament_groups(tmp_path):
    groups = tmp_path / "tournament-groups"
    groups.mkdir()
    _mkparent(groups / "uel" / "2026.json").write_text(json.dumps({"season": 2026, "groupMatches": [{
        "id": 1002594881, "utcDate": "2026-11-26T17:45:00Z", "group": None,
        "matchday": 5, "status": "FINISHED",
        "homeTeam": {"name": "PAE Olympiakos SFP", "tla": ""},
        "awayTeam": {"name": "AC Milan", "tla": "MIL"},
        "score": {"fullTime": {"home": 2, "away": 4}}}]}), encoding="utf-8")
    f = ha.fixture_index("uel", 2026, tmp_path / "fixtures", groups)[1002594881]
    assert (f["home_short"], f["away_short"], f["date"], f["matchday"]) == \
        ("PAE Olympiakos SFP", "AC Milan", "2026-11-26", 5)
