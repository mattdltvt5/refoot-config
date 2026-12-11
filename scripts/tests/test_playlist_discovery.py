"""Tests for automatic per-season playlist discovery (playlist_discovery.py).

The matcher is fed SYNTHETIC playlist lists built from REAL titles observed in
the keyed read-only discovery run — no network / API key required. Clock is
pinned to 2026-09-01 so the "current" season is 2026/27 (edition years: WC 2026,
Euro 2024) regardless of when the suite runs.
"""

import json
import sys
import pathlib
from datetime import datetime

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from playlist_discovery import (
    select_current_season_playlist,
    current_season_tokens,
    is_competition_available,
    available_competitions,
    compute_missing_channels,
    apply_discovered_overrides,
    migrate_flat_discovered,
    merge_discovered_seasons,
    write_discovered_if_changed,
    season_leaf,
    gameweek_leaf,
    leaf_playlist_id,
)

NOW = datetime(2026, 9, 1)


def _pl(title, pid, items=50, pub="2026-08-20"):
    return {"title": title, "id": pid, "itemCount": items, "publishedAt": pub}


def _pick(comp, titles_ids, **kw):
    pls = [_pl(t, i) for t, i in titles_ids]
    return select_current_season_playlist(comp, pls, now=NOW, **kw)


# ── Season tokens ────────────────────────────────────────────────────────────

def test_season_tokens_league_three_formats():
    mode, toks = current_season_tokens("Serie A", now=NOW)
    assert mode == "season"
    assert toks == ["2026/27", "26/27", "2026-27"]

def test_season_tokens_tournament_edition_year():
    assert current_season_tokens("World Cup", now=NOW) == ("edition", ["2026"])
    assert current_season_tokens("Euro Cup", now=NOW) == ("edition", ["2024"])


# ── Core: picks current season, excludes decoys, gates by competition ─────────

CBS = [
    ("2026/27 Champions League Extended Highlights", "CUR_CL"),
    ("2025/26 Champions League Extended Highlights", "OLD_CL"),
    ("24/25 UEFA Champions League Extended Highlights", "OLD_CL2"),
    ("26/27 Serie A: Extended Highlights", "CUR_SA"),
    ("25/26 Serie A | Extended Highlights", "OLD_SA"),
    ("Champions League Highlights | Extended Highlights from EVERY UCL game", "DECOY_EVERY"),
    ("Scoreline | Match Highlights Across Multiple Leagues", "DECOY_MIX"),
    ("UCL Classic Highlights", "DECOY_CLASSIC"),
    ("Post-Match Interviews | UCL, UEL, UECL and more!", "DECOY_INT"),
]

def test_picks_current_over_prior_season():
    assert _pick("Champions League", CBS).get("id") == "CUR_CL"

def test_competition_gate_never_cross_picks():
    # Resolving Serie A on the same shared channel must pick the Serie A playlist,
    # never a Champions League one.
    assert _pick("Serie A", CBS).get("id") == "CUR_SA"

def test_excludes_every_and_multiple_leagues_decoys():
    got = _pick("Champions League", CBS)
    assert got["id"] not in {"DECOY_EVERY", "DECOY_MIX", "DECOY_CLASSIC", "DECOY_INT"}


# ── Season format variants all accepted ──────────────────────────────────────

def test_accepts_yyyy_slash_yy():
    assert _pick("Serie A", [("2026/27 Serie A Extended Highlights", "A")]).get("id") == "A"

def test_accepts_yy_slash_yy():
    assert _pick("Serie A", [("26/27 Serie A | Extended Highlights", "B")]).get("id") == "B"

def test_accepts_yyyy_dash_yy():
    assert _pick("Serie A", [("Serie A 2026-27 Extended Highlights", "C")]).get("id") == "C"


# ── Tournaments match by edition year ────────────────────────────────────────

def test_tournament_edition_year_match():
    got = _pick("World Cup", [
        ("Full Game Highlights | 2026 FIFA World Cup", "WC26"),   # 'full game' is NOT a decoy
        ("2022 FIFA World Cup Highlights", "WC22"),
    ])
    assert got.get("id") == "WC26"


# ── No-season rolling fallback (ESPN LaLiga style) ───────────────────────────

def test_rolling_no_season_fallback():
    got = _pick("LaLiga", [
        ("LALIGA Highlights | ESPN FC", "ROLL"),            # no season, has highlight term
        ("LALIGA 24/25 Highlights | ESPN FC", "OLD"),       # past season → must NOT win
    ])
    assert got.get("id") == "ROLL"

def test_no_highlight_term_still_matches_by_season():
    # Real case: "Ligue 1 2026/27" (beIN) and "UEFA Europa League 2026/27" carry
    # no highlight word — season + competition gate must still select them.
    assert _pick("Ligue 1", [("Ligue 1 2026/27", "L1")]).get("id") == "L1"


# ── No confident match → None (caller keeps last-known-good) ──────────────────

def test_no_match_returns_none():
    # Only a PAST-season playlist exists → not current, not rolling → None.
    assert _pick("Serie A", [("25/26 Serie A | Extended Highlights", "OLD")]) is None

def test_empty_returns_none():
    assert _pick("Serie A", []) is None


# ── Team playlists: single-team channel, competition-gate disabled ────────────

def test_team_playlist_no_competition_gate():
    got = _pick("Premier League", [
        ("2026/27 Match Highlights", "CUR"),   # no "premier league" in title
        ("2025/26 Highlights", "OLD"),
    ], require_competition_gate=False)
    assert got.get("id") == "CUR"


# ── Availability scoping (synthetic repo tree; no network) ────────────────────

def test_availability_signal(tmp_path):
    (tmp_path / "fixtures" / "premier-league").mkdir(parents=True)
    (tmp_path / "fixtures" / "premier-league" / "2026.json").write_text(
        json.dumps({"fixtures": [{"match_id": 1}]}), encoding="utf-8")
    (tmp_path / "tournament-groups" / "ucl").mkdir(parents=True)
    (tmp_path / "tournament-groups" / "copa-america").mkdir()
    (tmp_path / "tournament-groups" / "ucl" / "2026.json").write_text(
        json.dumps({"matches": [{"id": 1, "utcDate": "2026-03-10T20:00:00Z"}]}), encoding="utf-8")
    # Copa present but 0 dated matches → unavailable; no uel file → unavailable.
    (tmp_path / "tournament-groups" / "copa-america" / "2024.json").write_text(
        json.dumps({"matches": [{"homeTeam": {}, "score": {}}]}), encoding="utf-8")

    assert is_competition_available("Premier League", repo_root=tmp_path) is True
    assert is_competition_available("Champions League", repo_root=tmp_path) is True
    assert is_competition_available("Copa America", repo_root=tmp_path) is False
    assert is_competition_available("Europa League", repo_root=tmp_path) is False
    avail = available_competitions(repo_root=tmp_path)
    assert "Europa League" not in avail and "Copa America" not in avail
    assert {"Premier League", "Champions League"} <= avail


# ── Season-nested store: migrate / merge / write ─────────────────────────────

def test_merge_preserves_prior_seasons():
    existing = {"resolved": {"2025": {"Champions League": {"CBS": "CL25"}}},
                "team":     {"2025": {"Premier League": {"Arsenal FC": "ARS25"}}}}
    merged = merge_discovered_seasons(
        existing,
        {"2026": {"Champions League": {"CBS": "CL26"}}},   # new season this run
        {"2026": {"Premier League": {"Arsenal FC": "ARS26"}}})
    # Both seasons present; prior season untouched.
    assert merged["resolved"]["2025"]["Champions League"]["CBS"] == "CL25"
    assert merged["resolved"]["2026"]["Champions League"]["CBS"] == "CL26"
    assert merged["team"]["2025"]["Premier League"]["Arsenal FC"] == "ARS25"
    assert merged["team"]["2026"]["Premier League"]["Arsenal FC"] == "ARS26"

def test_merge_same_season_updates_leaf_keeps_others():
    existing = {"resolved": {"2026": {"Champions League": {"CBS": "OLD", "TUDN": "KEEP"}}},
                "team": {}}
    merged = merge_discovered_seasons(
        existing, {"2026": {"Champions League": {"CBS": "NEW"}}}, {})
    assert merged["resolved"]["2026"]["Champions League"]["CBS"] == "NEW"   # updated
    assert merged["resolved"]["2026"]["Champions League"]["TUDN"] == "KEEP" # preserved

def test_migrate_flat_uses_current_season_stamp():
    flat = {"current_season": 2025,
            "resolved": {"Champions League": {"CBS": "CL"}},
            "team": {"Premier League": {"Arsenal FC": "ARS"}}}
    m = migrate_flat_discovered(flat)
    assert m["resolved"] == {"2025": {"Champions League": {"CBS": "CL"}}}
    assert m["team"] == {"2025": {"Premier League": {"Arsenal FC": "ARS"}}}

def test_migrate_flat_without_stamp_is_empty_not_crash():
    m = migrate_flat_discovered({"resolved": {"Champions League": {"CBS": "CL"}}})
    assert m == {"resolved": {}, "team": {}}

def test_migrate_none_and_already_nested():
    assert migrate_flat_discovered(None) == {"resolved": {}, "team": {}}
    nested = {"resolved": {"2026": {"X": {"b": "i"}}}, "team": {}}
    assert migrate_flat_discovered(nested)["resolved"] == {"2026": {"X": {"b": "i"}}}

def test_write_discovered_is_idempotent(tmp_path):
    path = tmp_path / "discovered-playlists.json"
    base = {"current_season": 2026, "flags": [],
            "resolved": {"2026": {"Champions League": {"CBS": "CL26"}}}, "team": {}}
    assert write_discovered_if_changed(path, {**base, "generated_at": "T1",
                                              "estimated_units": 10}) is True
    bytes1 = path.read_bytes()
    # Same content, different run metadata → no rewrite, byte-identical file.
    assert write_discovered_if_changed(path, {**base, "generated_at": "T2",
                                              "estimated_units": 99}) is False
    assert path.read_bytes() == bytes1
    # Changed content → rewrite.
    changed = {**base, "resolved": {"2026": {"Champions League": {"CBS": "CL26b"}}},
               "generated_at": "T3", "estimated_units": 11}
    assert write_discovered_if_changed(path, changed) is True


# ── Season-aware override loader ─────────────────────────────────────────────

def test_apply_discovered_overrides_season_correct(tmp_path):
    # now=2026 → season_for_competition = 2026 for CL and PL.
    path = tmp_path / "discovered-playlists.json"
    from playlist_discovery import TEAM_MATCHER_VERSION
    path.write_text(json.dumps({
        "team_matcher_version": TEAM_MATCHER_VERSION,   # team overrides trusted
        "resolved": {"2026": {"Champions League": {"CBS Sport Golazo": "NEW_CL"}},
                     "2025": {"Champions League": {"CBS Sport Golazo": "OLD_CL_PRIOR"}}},
        "team":     {"2026": {"Premier League": {"Arsenal FC": "NEW_ARS"}}},
    }), encoding="utf-8")
    config = {
        "competition_playlists": {"Champions League": {"CBS Sport Golazo": ["OLD_CL"],
                                                       "TUDN USA": ["KEEP"]}},
        "team_playlists":        {"Premier League": {"Arsenal FC": "OLD_ARS",
                                                     "Chelsea FC": "KEEP2"}},
    }
    out = apply_discovered_overrides(config, path=path, now=NOW)
    # Applies the 2026 (target-season) id, NOT the 2025 one.
    assert out["competition_playlists"]["Champions League"]["CBS Sport Golazo"] == ["NEW_CL"]
    assert out["competition_playlists"]["Champions League"]["TUDN USA"] == ["KEEP"]
    assert out["team_playlists"]["Premier League"]["Arsenal FC"] == "NEW_ARS"
    assert out["team_playlists"]["Premier League"]["Chelsea FC"] == "KEEP2"

def test_apply_discovered_overrides_keeps_registry_approved_playlists(tmp_path):
    # Discovery once swapped FIFA's World Cup 2026 highlights (approved, plays
    # everywhere) for its U-17 World Cup playlist. An approved playlist stays.
    path = tmp_path / "discovered-playlists.json"
    path.write_text(json.dumps({"resolved": {"2026": {"World Cup": {"FIFA": "U17", "FOX sports": "NEW_FOX"},
                                                      "Europa League": {"TUDN USA": "ONE"}}}, "team": {}}),
                    encoding="utf-8")
    rights = tmp_path / "rights"
    rights.mkdir()
    entry = lambda comp, pls, status: {"competition": comp, "country": "US", "holder": "x", "role": "highlights",
                                       "channels": [{"channel_id": "UCx", "playlist_ids": pls}], "status": status}
    (rights / "2026.json").write_text(json.dumps({"season": 2026, "entries": [
        entry("world-cup", ["FIFA_WC"], "approved"),
        entry("world-cup", ["OLD_FOX"], "unverified"),
        entry("uel", ["ONE", "TWO"], "approved")]}), encoding="utf-8")
    config = {"competition_playlists": {"World Cup": {"FIFA": ["FIFA_WC"], "FOX sports": ["OLD_FOX"]},
                                        "Europa League": {"TUDN USA": ["ONE", "TWO", "THREE"]}},
              "team_playlists": {}}
    out = apply_discovered_overrides(config, path=path, now=NOW, rights_dir=rights)["competition_playlists"]
    assert out["World Cup"]["FIFA"] == ["FIFA_WC"]                  # approved: kept
    assert out["World Cup"]["FOX sports"] == ["NEW_FOX"]            # unverified: discovery wins
    assert out["Europa League"]["TUDN USA"] == ["ONE", "TWO", "THREE"]   # not cut to one


def test_apply_discovered_overrides_absent_season_keeps_last_known_good(tmp_path):
    # Only a PRIOR-season (2025) entry exists; target season 2026 has none →
    # no override, sources.json last-known-good retained.
    path = tmp_path / "discovered-playlists.json"
    path.write_text(json.dumps({
        "resolved": {"2025": {"Champions League": {"CBS Sport Golazo": "PRIOR"}}},
        "team": {},
    }), encoding="utf-8")
    config = {"competition_playlists": {"Champions League": {"CBS Sport Golazo": ["OLD_CL"]}},
              "team_playlists": {}}
    out = apply_discovered_overrides(config, path=path, now=NOW)
    assert out["competition_playlists"]["Champions League"]["CBS Sport Golazo"] == ["OLD_CL"]

def test_apply_discovered_overrides_old_flat_shape_compat(tmp_path):
    # Old flat file with a 2026 stamp → migrated on read → applied for season 2026.
    path = tmp_path / "discovered-playlists.json"
    path.write_text(json.dumps({
        "current_season": 2026,
        "resolved": {"Champions League": {"CBS Sport Golazo": "FLAT_CL"}},
        "team": {},
    }), encoding="utf-8")
    config = {"competition_playlists": {"Champions League": {"CBS Sport Golazo": ["OLD_CL"]}},
              "team_playlists": {}}
    out = apply_discovered_overrides(config, path=path, now=NOW)
    assert out["competition_playlists"]["Champions League"]["CBS Sport Golazo"] == ["FLAT_CL"]

def test_apply_discovered_overrides_noop_when_absent(tmp_path):
    config = {"competition_playlists": {"X": {"b": ["ID"]}}, "team_playlists": {}}
    out = apply_discovered_overrides(config, path=tmp_path / "missing.json")
    assert out["competition_playlists"]["X"]["b"] == ["ID"]


# ── Team matcher: positive highlights gate + non-first-team exclusions ────────

def _teampick(titles):
    pls = [_pl(t, f"ID{i}") for i, t in enumerate(titles)]
    r = select_current_season_playlist("Premier League", pls, now=NOW,
                                       require_competition_gate=False, team_mode=True)
    return r["id"] if r else None

def test_team_matcher_rejects_non_first_team_noise():
    # Real bad picks from the discovery run — each must resolve to None (keep LKG).
    for bad in [
        "BENCH CAM 26/27",
        "PRE-SEASON 2026/27",
        "Academy Highlights 2026/27",
        "Player Signings 26/27",
        "Women's Team Highlights 2026/27",
        "AS ROMA WOMEN | SEASON 2026-27",
        "Juventus Pre-Season 2026/27",
        "Bundesliga 2 | Highlights 2026/27",
        "Antoine Griezmann | Goals & Records 2026/27",  # individual / record
        "Saison 2026/27",                                # generic, no highlight term
    ]:
        assert _teampick([bad]) is None, f"should reject: {bad!r}"

def test_team_matcher_accepts_real_highlights_titles():
    # Season-stringed and terse (no-season) correct titles must pass.
    for good in [
        "Highlights 2026/27", "HIGHLIGHTS 26/27", "SSCN | Highlights Serie A 26/27",
        "Match Highlights 2026/27", "Extended Highlights | Chelsea FC | 2026/27",
        "Highlights", "BUTS", "RÉSUMÉ DE MATCH", "RESUMEN PARTIDOS", "Top buts",
    ]:
        assert _teampick([good]) == "ID0", f"should accept: {good!r}"

def test_team_matcher_first_team_wins_over_womens():
    # Channel with BOTH a women's and a first-team "Highlights 2026/27": the
    # women's one is excluded, so the first-team one is chosen.
    got = _teampick(["Women's Team Highlights 2026/27", "Highlights 2026/27"])
    assert got == "ID1"

def test_team_matcher_prefers_current_season_over_terse():
    # Season string is a preference: current-season pick beats a terse rolling one.
    got = _teampick(["Highlights", "HIGHLIGHTS 26/27"])
    assert got == "ID1"

def test_team_matcher_season_string_alone_is_insufficient():
    # The greedy bug: a season string with NO highlight term must NOT be adopted.
    assert _teampick(["Squad Numbers 2026/27"]) is None


# ── Missing-channel detector (pure config, no API) ───────────────────────────

def _sources(**over):
    base = {
        "teamLists": {
            "Premier League": [{"name": "Arsenal FC"}, {"name": "Coventry City FC"}],
            "LaLiga":         [{"name": "Real Madrid"}],
            "Europa League":  [{"name": "Some EL Team"}],  # unavailable → skipped
        },
        "teams": {"Arsenal FC": "UC_arsenal"},              # Coventry unmapped
        "teamPlaylists": {"Premier League": {"Arsenal FC": ""}},
        "competitions": {"Premier League": "", "LaLiga": "UC_laliga_ch"},  # LaLiga=Tier-2
        "playlists": {"Premier League": {"Premier League": ["PLxxx"]}},    # PL Tier-4 mapped
    }
    base.update(over)
    return base

_AVAIL = {"Premier League", "LaLiga"}

def test_missing_zero_when_fully_mapped():
    raw = _sources(teamLists={"Premier League": [{"name": "Arsenal FC"}]})
    assert compute_missing_channels(raw, _AVAIL) == []

def test_missing_reports_exactly_the_unmapped_team():
    raw = _sources(teamLists={"Premier League": [{"name": "Arsenal FC"},
                                                 {"name": "Coventry City FC"}]})
    got = compute_missing_channels(raw, {"Premier League"})
    assert [m["team"] for m in got] == ["Coventry City FC"]

def test_missing_name_normalization_no_false_positive():
    # Roster carries stray whitespace; must still match the "Arsenal FC" mapping.
    raw = _sources(teamLists={"Premier League": [{"name": "  Arsenal FC  "}]})
    assert compute_missing_channels(raw, {"Premier League"}) == []

def test_missing_skips_unavailable_competition():
    raw = _sources()
    got = compute_missing_channels(raw, _AVAIL)  # EL not in _AVAIL
    assert all(m["competition"] != "Europa League" for m in got)

def test_missing_covered_via_tier2_channel():
    # LaLiga has a Tier-2 competition channel → Real Madrid missing-own is covered.
    got = compute_missing_channels(_sources(), {"LaLiga"})
    assert got == [{"competition": "LaLiga", "team": "Real Madrid",
                    "covered_via_other_tier": True}]

def test_missing_actionable_when_tier4_flagged_dead():
    # PL: no Tier-2; its only Tier-4 broadcaster is flagged dead this run →
    # Coventry is NOT covered = actionable.
    flags = [{"competition": "Premier League", "source": "Premier League",
              "reason": "channel_unresolvable_reseed"}]
    got = compute_missing_channels(_sources(), {"Premier League"}, flags)
    cov = next(m for m in got if m["team"] == "Coventry City FC")
    assert cov["covered_via_other_tier"] is False

def test_missing_covered_when_tier4_present_and_not_dead():
    # Same PL setup but no dead flag → the mapped Tier-4 counts as coverage.
    got = compute_missing_channels(_sources(), {"Premier League"})
    cov = next(m for m in got if m["team"] == "Coventry City FC")
    assert cov["covered_via_other_tier"] is True


# ── Second discovery run: remaining exclusion gaps closed ────────────────────

def _comp_pick(comp, titles):
    pls = [_pl(t, f"ID{i}") for i, t in enumerate(titles)]
    r = select_current_season_playlist(comp, pls, now=NOW,
                                       require_competition_gate=True, team_mode=False)
    return r["id"] if r else None

def test_second_division_rejected_at_competition_branch():
    # CRITICAL: competition overrides ARE applied, so the top-flight Bundesliga
    # source must never resolve its own second division.
    assert _comp_pick("Bundesliga", ["Bundesliga 2 | Highlights 2026/27"]) is None
    assert _comp_pick("Bundesliga", ["2. Bundesliga | Highlights 2026/27"]) is None
    assert _comp_pick("Serie A",    ["Serie B 2026/27 Highlights"]) is None

def test_top_flight_with_year_still_passes_at_competition_branch():
    # Must NOT reject a top-flight title merely containing a year/"2".
    assert _comp_pick("Bundesliga", ["Bundesliga | Highlights 2026/27"]) == "ID0"
    assert _comp_pick("Champions League", ["2026/27 Champions League Extended Highlights"]) == "ID0"
    assert _comp_pick("Ligue 1", ["Ligue 1 2026-27"]) == "ID0"
    assert _comp_pick("LaLiga", ["2026-27 LALIGA | ESPN FC"]) == "ID0"

def test_euro_championship_not_mistaken_for_second_division():
    # "Championship" (English 2nd tier) must NOT reject Euro Cup's "European
    # Championship" — the 2nd-division check is domestic-only.
    assert _comp_pick("Euro Cup", ["UEFA European Championship 2024 Highlights"]) == "ID0"

def test_throwback_and_tribute_and_reserve_rejected():
    # The real leaks from the second run.
    assert _teampick(["Throwback Highlights"]) is None
    assert _teampick(["Antoine Griezmann, Atleti's all-time top scorer | "
                      "máximo goleador de la historia del Atlético de Madrid"]) is None
    assert _teampick(["RESÚMENES | Celta Fortuna 2026/27"]) is None
    assert _teampick(["Les résumés des matchs des équipes du Centre de Formation"]) is None

def test_first_team_and_terse_titles_still_pass():
    for good in [
        "Highlights 2026/27 | Men's First Team", "Men's First Team Highlights 2026/27",
        "FIRST TEAM HIGHLIGHTS", "Extended Highlights | Chelsea FC | 2026/27",
        "2026/27 Extended Highlights", "SSCN | Highlights Serie A 26/27",
        "SERIE A 2026/27 | HIGHLIGHTS", "HIGHLIGHTS 26/27",
        "BUTS", "RÉSUMÉ DE MATCH", "RESUMEN PARTIDOS", "Top buts", "Highlights",
    ]:
        assert _teampick([good]) == "ID0", f"should still accept: {good!r}"

def test_team_matcher_version_bumped_to_4():
    from playlist_discovery import TEAM_MATCHER_VERSION
    assert TEAM_MATCHER_VERSION == 4


# ── Root-cause fix: word-bounded positive gate + goal-compilation exclusion ───
# The recurring Atlético→Griezmann leak. Substring "gol"⊂"goleador" falsely lit
# the positive highlight gate; then the wording-specific negative list let each new
# phrasing slip. Fix = word-bound short goal tokens (root) + a goal-COUNT / ALL-
# goals-of-a-player exclusion (catches the compilation regardless of number/name).
# These use the REAL titles from the three discovery runs, not synthetic ones.

# Real Atlético/Griezmann titles observed leaking across three runs.
_GRIEZMANN_RUN12 = ("Antoine Griezmann, Atleti's all-time top scorer | "
                    "máximo goleador de la historia del Atlético de Madrid")
_GRIEZMANN_RUN3 = ("All of Griezmann's 200 goals as an Atlético de Madrid player | "
                   "Los 200 goles de Antoine Griezmann como jugador del "
                   "Atlético de Madrid")

def test_root_positive_gate_word_bounds_short_goal_tokens():
    from playlist_discovery import _has_highlight_term
    # "gol"/"goles" no longer match as a SUBSTRING inside a player-goal word →
    # a tribute title can't pass the positive gate on that false signal alone.
    assert _has_highlight_term("El goleador histórico del club") is False
    assert _has_highlight_term("Golazo histórico de Griezmann") is False
    # run 1/2 leaked ONLY because "gol"⊂"goleador" passed the positive gate; the
    # word-bounded gate now rejects it outright (belt-and-braces with the noise list).
    assert _has_highlight_term(_GRIEZMANN_RUN12) is False

def test_root_positive_gate_still_accepts_terse_and_plural_terms():
    from playlist_discovery import _has_highlight_term
    # Word-bounded short tokens still match standalone; long tokens keep substring
    # matching so plurals/inflections ("resumen"⊂"resúmenes") still light up.
    for good in ["BUTS", "Top buts", "goles", "Highlights 26/27",
                 "RÉSUMÉ DE MATCH", "RESÚMENES J5 | LALIGA EA SPORTS",
                 "Goals & Highlights 26/27",
                 "RESÚMENES Y GOLES UEFA CHAMPIONS LEAGUE 2026/27"]:
        assert _has_highlight_term(good) is True, f"should still signal: {good!r}"

def test_griezmann_all_three_run_phrasings_rejected():
    # Both real leaking titles (run 1/2 tribute wording AND run 3 goal-count
    # wording) must resolve to None (keep last-known-good) in team_mode.
    assert _teampick([_GRIEZMANN_RUN12]) is None
    assert _teampick([_GRIEZMANN_RUN3]) is None

def test_goal_compilation_exclusion_targets_player_montages_not_roundups():
    from playlist_discovery import _is_team_noise
    # Goal-COUNT / all-goals-of-a-player compilations are noise…
    for bad in [_GRIEZMANN_RUN3,
                "Los 200 goles de Antoine Griezmann",
                "All of Messi's 100 goals",
                "Todos los goles de Suárez con el Atlético",
                "Tous les buts de Mbappé au PSG"]:
        assert _is_team_noise(bad) is True, f"should be noise: {bad!r}"
    # …but legit per-matchday roundups with NO player goal-count are NOT excluded.
    for ok in ["Goals & Highlights 26/27", "Resúmenes y goles - Jornada 5",
               "RESÚMENES Y GOLES UEFA CHAMPIONS LEAGUE 2026/27",
               "Match Highlights 2026/27", "Highlights 26/27"]:
        assert _is_team_noise(ok) is False, f"should NOT be noise: {ok!r}"


# ── Interim team-override guard (version-gated consumption) ───────────────────

def test_team_overrides_ignored_without_version_stamp(tmp_path):
    # A file from the OLD greedy matcher (no team_matcher_version) → team ignored,
    # competition still applied.
    path = tmp_path / "discovered-playlists.json"
    path.write_text(json.dumps({
        "resolved": {"2026": {"Champions League": {"CBS": season_leaf("CL_NEW")}}},
        "team":     {"2026": {"Premier League": {"Arsenal FC": season_leaf("BAD_BENCH")}}},
    }), encoding="utf-8")
    config = {
        "competition_playlists": {"Champions League": {"CBS": ["CL_OLD"]}},
        "team_playlists":        {"Premier League": {"Arsenal FC": "ARS_OLD"}},
    }
    out = apply_discovered_overrides(config, path=path, now=NOW)
    assert out["competition_playlists"]["Champions League"]["CBS"] == ["CL_NEW"]  # applied
    assert out["team_playlists"]["Premier League"]["Arsenal FC"] == "ARS_OLD"     # ignored

def test_team_overrides_applied_with_current_version(tmp_path):
    from playlist_discovery import TEAM_MATCHER_VERSION
    path = tmp_path / "discovered-playlists.json"
    path.write_text(json.dumps({
        "team_matcher_version": TEAM_MATCHER_VERSION,
        "resolved": {},
        "team": {"2026": {"Premier League": {"Arsenal FC": season_leaf("ARS_GOOD")}}},
    }), encoding="utf-8")
    config = {"competition_playlists": {}, "team_playlists": {"Premier League": {"Arsenal FC": "ARS_OLD"}}}
    out = apply_discovered_overrides(config, path=path, now=NOW)
    assert out["team_playlists"]["Premier League"]["Arsenal FC"] == "ARS_GOOD"


# ── Both-shapes leaf: season playlist OR per-gameweek collection + format ─────

def test_leaf_helpers_and_id_extraction():
    assert season_leaf("PLx") == {"format": "undetermined", "playlist_id": "PLx"}
    assert gameweek_leaf({"5": "PLa"}) == {"format": "gameweek", "gameweeks": {"5": "PLa"}}
    assert leaf_playlist_id("PLstr") == "PLstr"                 # bare-string tolerated
    assert leaf_playlist_id(season_leaf("PLo")) == "PLo"        # season object
    assert leaf_playlist_id(gameweek_leaf({"5": "PLa"})) is None  # gameweek-only → no single id
    assert leaf_playlist_id(None) is None

def test_store_round_trips_both_shapes(tmp_path):
    # A store can hold, in the same season, a season-playlist leaf AND a
    # per-gameweek collection leaf, each with its format field — round-trip intact.
    path = tmp_path / "discovered-playlists.json"
    payload = {
        "generated_at": "T", "current_season": 2026, "flags": [], "estimated_units": 0,
        "resolved": {"2026": {
            "Serie A":          {"CBS": season_leaf("PLseason", fmt="season")},
            "Champions League": {"TUDN": gameweek_leaf({"1": "PLgw1", "2": "PLgw2"})},
        }},
        "team": {},
    }
    write_discovered_if_changed(path, payload)
    back = json.loads(path.read_text(encoding="utf-8"))
    sa = back["resolved"]["2026"]["Serie A"]["CBS"]
    cl = back["resolved"]["2026"]["Champions League"]["TUDN"]
    assert sa == {"format": "season", "playlist_id": "PLseason"}
    assert cl["format"] == "gameweek" and cl["gameweeks"] == {"1": "PLgw1", "2": "PLgw2"}

def test_apply_overrides_object_leaf_and_gameweek_shape(tmp_path):
    # Season-format object leaf → applied; gameweek-only leaf → NO override + no crash.
    path = tmp_path / "discovered-playlists.json"
    path.write_text(json.dumps({
        "resolved": {"2026": {
            "Serie A":          {"CBS Sport Golazo": season_leaf("SA_NEW")},
            "Champions League": {"TUDN USA": gameweek_leaf({"1": "GW1"})},
        }},
        "team": {},
    }), encoding="utf-8")
    config = {
        "competition_playlists": {
            "Serie A":          {"CBS Sport Golazo": ["SA_OLD"]},
            "Champions League": {"TUDN USA": ["CL_OLD"]},
        },
        "team_playlists": {},
    }
    out = apply_discovered_overrides(config, path=path, now=NOW)
    assert out["competition_playlists"]["Serie A"]["CBS Sport Golazo"] == ["SA_NEW"]
    # gameweek-only leaf applies no Tier-4 override → last-known-good retained.
    assert out["competition_playlists"]["Champions League"]["TUDN USA"] == ["CL_OLD"]

def test_merge_preserves_both_shape_leaves():
    existing = {"resolved": {"2025": {"Serie A": {"CBS": season_leaf("SA25")}}}, "team": {}}
    merged = merge_discovered_seasons(
        existing,
        {"2026": {"Champions League": {"TUDN": gameweek_leaf({"1": "GW1"})}}}, {})
    assert merged["resolved"]["2025"]["Serie A"]["CBS"]["playlist_id"] == "SA25"
    assert merged["resolved"]["2026"]["Champions League"]["TUDN"]["format"] == "gameweek"
