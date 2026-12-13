"""football-data.org's raw "LIVE" status is a game in play: published as IN_PLAY.

During the 2026 World Cup football-data served "LIVE" on match objects between
IN_PLAY copies of the same game (WC final, 2026-07-19; last seen in the cache
2026-08-25). Since sanitize_status (2026-11-04) an undocumented status is
published as SCHEDULED with no score, so such a copy would have shown a game in
play as "Started". FD_STATUS_ALIASES maps it to IN_PLAY / live with its score, on
every cache shape: league fixtures, tournament groupMatches, verbatim knockout
matches, and the Home index. The app's live gate ({IN_PLAY, PAUSED}) is unchanged.
"""
import logging

import pytest

import build_home_index as bhi
import fixture_providers as fp
from fixture_providers import (
    FD_STATUS_ALIASES,
    FootballDataProvider,
    canonical_status,
    sanitize_status,
    stamp_all,
)
from highlights_common import PROVIDER_FOOTBALLDATA
from sync_tournaments import build_group_matches, build_tournament_data


@pytest.fixture(autouse=True)
def _fresh_unknown_log():
    fp._unknown_logged.clear()
    yield
    fp._unknown_logged.clear()


def _fd(status, mid, home=1, away=0, **extra):
    return {
        "id": mid, "matchday": 3, "utcDate": "2026-07-19T19:00:00Z", "status": status,
        "homeTeam": {"id": 1, "name": "Home FC"}, "awayTeam": {"id": 2, "name": "Away FC"},
        "score": {"winner": "HOME_TEAM", "duration": "REGULAR",
                  "fullTime": {"home": home, "away": away},
                  "halfTime": {"home": home, "away": away}},
        "lastUpdated": "2026-07-19T19:40:00Z",
        **extra,
    }


# ── sanitize_status ────────────────────────────────────────────────────────────

def test_live_alias_is_in_play_and_never_paused():
    assert FD_STATUS_ALIASES == {"LIVE": "IN_PLAY"}


def test_raw_live_becomes_in_play_with_its_score():
    assert sanitize_status("LIVE", {"home": 2, "away": 1}, 99) == (
        "IN_PLAY", {"home": 2, "away": 1})


def test_raw_live_logs_one_info_line_with_the_match_id(caplog):
    with caplog.at_level(logging.INFO, logger="fixture_providers"):
        sanitize_status("LIVE", {"home": 0, "away": 0}, 537327)
    lines = [r for r in caplog.records if "published as IN_PLAY" in r.getMessage()]
    assert len(lines) == 1
    assert lines[0].levelno == logging.INFO
    assert "537327" in lines[0].getMessage() and "'LIVE'" in lines[0].getMessage()


def test_no_log_line_for_other_statuses(caplog):
    with caplog.at_level(logging.INFO, logger="fixture_providers"):
        for s in ("IN_PLAY", "PAUSED", "FINISHED", "TIMED"):
            sanitize_status(s, {"home": 0, "away": 0}, 1)
    assert not [r for r in caplog.records if "published as" in r.getMessage()]


@pytest.mark.parametrize("bad", ["2026-10-10 12:00:00Z", "", None, "live", "LIVE_NOW", "finished"])
def test_unknown_statuses_still_become_scheduled(bad):
    assert sanitize_status(bad, {"home": 1, "away": 1}) == (
        "SCHEDULED", {"home": None, "away": None})


@pytest.mark.parametrize("ok", ["IN_PLAY", "PAUSED", "FINISHED"])
def test_documented_live_and_finished_statuses_are_unchanged(ok):
    assert sanitize_status(ok, {"home": 3, "away": 2}) == (ok, {"home": 3, "away": 2})


def test_canonical_status_leaves_everything_else_alone():
    for s in ("IN_PLAY", "PAUSED", "FINISHED", "SCHEDULED", "", None, "FT", "live"):
        assert canonical_status(s) == s
    assert canonical_status("LIVE") == "IN_PLAY"


# ── fixtures/{slug}/{season}.json ──────────────────────────────────────────────

def test_league_fixtures_artifact():
    rows = FootballDataProvider("test-key")._normalize_artifact([
        _fd("LIVE", 1, 2, 1),
        _fd("IN_PLAY", 2, 1, 1),
        _fd("PAUSED", 3, 0, 0),
        _fd("FINISHED", 4, 3, 0),
        _fd("2026-10-10 12:00:00Z", 5, 0, 0),
    ], "Premier League", 2026)
    stamp_all(rows, PROVIDER_FOOTBALLDATA)       # as write_fixtures_artifacts does
    by_id = {r["match_id"]: r for r in rows}
    assert by_id[1]["status"] == "IN_PLAY"
    assert by_id[1]["status_normalized"] == "live"
    assert by_id[1]["score"]["fullTime"] == {"home": 2, "away": 1}
    assert (by_id[2]["status"], by_id[2]["status_normalized"]) == ("IN_PLAY", "live")
    assert (by_id[3]["status"], by_id[3]["status_normalized"]) == ("PAUSED", "live")
    assert by_id[3]["score"]["fullTime"] == {"home": 0, "away": 0}
    assert (by_id[4]["status"], by_id[4]["status_normalized"]) == ("FINISHED", "finished")
    assert by_id[4]["score"]["fullTime"] == {"home": 3, "away": 0}
    assert by_id[5]["status"] == "SCHEDULED"
    assert by_id[5]["score"]["fullTime"] == {"home": None, "away": None}
    assert by_id[5]["status_normalized"] == "unknown"


# ── tournament-groups/{slug}/{season}.json ─────────────────────────────────────

def test_tournament_group_matches():
    rows = build_group_matches({"matches": [
        _fd("LIVE", 10, 1, 0, stage="LEAGUE_STAGE", group=None),
        _fd("PAUSED", 11, 0, 2, stage="LEAGUE_STAGE", group=None),
    ]})
    by_id = {r["match_id"]: r for r in rows}
    assert (by_id[10]["status"], by_id[10]["status_normalized"]) == ("IN_PLAY", "live")
    assert by_id[10]["score"]["fullTime"] == {"home": 1, "away": 0}
    assert (by_id[11]["status"], by_id[11]["status_normalized"]) == ("PAUSED", "live")


def test_knockout_passthrough_changes_status_only():
    raw = _fd("LIVE", 20, 1, 0, stage="FINAL", group=None,
              referees=[{"id": 1, "name": "Ref"}], odds={"msg": "n/a"})
    data = build_tournament_data("world-cup", {}, {"matches": [raw]})
    ko = data["matches"][0]
    assert ko["status"] == "IN_PLAY"
    assert ko["status_normalized"] == "live"
    # Everything else is the football-data object, verbatim.
    assert ko["score"] == raw["score"]
    for key in ("id", "utcDate", "stage", "group", "lastUpdated", "referees", "odds",
                "matchday"):
        assert ko[key] == raw[key]
    assert set(ko) == set(raw) | {"video_id", "status_normalized"}
    assert raw["status"] == "LIVE"               # the input object is not mutated


@pytest.mark.parametrize("ok,want", [("IN_PLAY", "live"), ("PAUSED", "live"),
                                     ("FINISHED", "finished")])
def test_knockout_documented_statuses_unchanged(ok, want):
    raw = _fd(ok, 21, 2, 2, stage="SEMI_FINALS", group=None)
    ko = build_tournament_data("ucl", {}, {"matches": [raw]})["matches"][0]
    assert ko["status"] == ok and ko["status_normalized"] == want
    assert ko["score"] == raw["score"]


def test_knockout_unknown_status_still_scheduled():
    raw = _fd("1999-01-01", 22, 1, 1, stage="LAST_16", group=None)
    ko = build_tournament_data("ucl", {}, {"matches": [raw]})["matches"][0]
    assert ko["status"] == "SCHEDULED"
    assert ko["score"]["fullTime"] == {"home": None, "away": None}


# ── home-index/{season}/{YYYY-MM}.json ─────────────────────────────────────────

def _cached(status, normalized=None, home=1, away=0):
    rec = {"match_id": 30, "utcDate": "2026-07-19T19:00:00Z", "status": status,
           "homeTeam": {"id": 1, "name": "Home FC"}, "awayTeam": {"id": 2, "name": "Away FC"},
           "score": {"fullTime": {"home": home, "away": away}}}
    if normalized is not None:
        rec["status_normalized"] = normalized
    return rec


def test_home_index_publishes_a_cached_live_copy_as_in_play():
    # An older cache copy still holding the raw alias (no status_normalized, or
    # "unknown" from before the alias existed).
    for normalized in (None, "unknown"):
        m = bhi.normalize_match(_cached("LIVE", normalized, 2, 1), None)
        assert m["status"] == "IN_PLAY"
        assert m["status_normalized"] == "live"
        assert (m["homeScore"], m["awayScore"]) == (2, 1)


def test_home_index_reads_the_sanitized_status_unchanged():
    for status, normalized in (("IN_PLAY", "live"), ("PAUSED", "live"),
                               ("FINISHED", "finished"), ("SCHEDULED", "unknown")):
        m = bhi.normalize_match(_cached(status, normalized), None)
        assert m["status"] == status
        assert m["status_normalized"] == normalized


def test_home_index_end_to_end_from_a_league_fixture():
    row = FootballDataProvider("test-key")._normalize_artifact(
        [_fd("LIVE", 31, 4, 2)], "Premier League", 2026)[0]
    m = bhi.normalize_match(row, None)
    assert (m["status"], m["status_normalized"]) == ("IN_PLAY", "live")
    assert (m["homeScore"], m["awayScore"]) == (4, 2)
