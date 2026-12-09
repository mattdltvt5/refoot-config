"""A clip whose title writes out another club's fixture shows a different game.

The score check (scoreline_guard) misses it when the scores happen to agree:
"ROMA 0-1 INTER" was cached for Sassuolo 0-1 Roma, "Chelsea 1-1 Arsenal" for
Leeds 1-1 Chelsea. A scan of all 4,582 cached clips (2026-12-09) found 14 such
clips (8 LaLiga, 4 Premier League, 1 Serie A, 1 ESPN FC "Real Madrid vs.
Levante" for Levante v Rayo) and no false alarm. names_other_club is the one
rule; other_match_guard applies it to cached clips, search_playlist to new
candidates naming only one team.
"""
from unittest.mock import MagicMock, patch

import pytest

from highlights_common import (
    COMPETITION_SLUG_MAP,
    EXISTING_RECORD_GUARDS,
    names_other_club,
    other_match_guard,
    search_playlist,
)


def _fx(home, away, hs=None, as_=None, date="2025-10-19"):
    fx = {"match_id": 1, "date": date, "kickoff": date + "T13:00:00Z",
          "home_team": home, "home_short": home, "home_tla": "",
          "away_team": away, "away_short": away, "away_tla": ""}
    if hs is not None:
        fx.update(status="FINISHED", score={"fullTime": {"home": hs, "away": as_}})
    return fx


SASSUOLO_ROMA = _fx("US Sassuolo Calcio", "AS Roma", 0, 1)
LEEDS_CHELSEA = _fx("Leeds United FC", "Chelsea FC", 1, 1)


def test_guard_is_registered():
    assert other_match_guard in EXISTING_RECORD_GUARDS


@pytest.mark.parametrize("title,fixture,comp,other", [
    ("ROMA 0-1 INTER | SERIE A HIGHLIGHTS 2025-26", SASSUOLO_ROMA, "Serie A",
     "FC Internazionale Milano"),
    ("Chelsea 1-1 Arsenal | HIGHLIGHTS - Extended | Premier League 2025/26", LEEDS_CHELSEA,
     "Premier League", "Arsenal FC"),
    ("STILL PERFECT 🙌 Real Madrid vs. Levante | LALIGA Highlights | ESPN FC",
     _fx("Levante UD", "Rayo Vallecano de Madrid"), "LaLiga", "Real Madrid CF"),
])
def test_another_clubs_fixture_is_flagged(title, fixture, comp, other):
    assert names_other_club(title, fixture, comp) == other
    assert other_match_guard({"title": title}, fixture, comp) == "other_match"


@pytest.mark.parametrize("title,fixture,comp", [
    # both teams named: the normal case, whatever else the title mentions
    ("Sassuolo 0-1 Roma | Highlights | ahead of Inter", SASSUOLO_ROMA, "Serie A"),
    # no fixture written out (no scoreline, no "vs"): nothing to contradict
    ("Roma win in Reggio Emilia, Inter next | Highlights", SASSUOLO_ROMA, "Serie A"),
    # beIN's "| USA" is no club of Ligue 1
    ("PSG vs Troyes | EXTENDED HIGHLIGHTS Ligue 1 | beIN SPORTS USA | USA",
     _fx("Paris Saint-Germain FC", "ES Troyes AC"), "Ligue 1"),
    # another club's token inside a named fixture team ("city" in "hull city")
    ("Hull City 1-1 | Premier League Highlights", _fx("Hull City AFC", "Nottingham Forest FC"),
     "Premier League"),
])
def test_legitimate_titles_pass(title, fixture, comp):
    assert names_other_club(title, fixture, comp) is None


def test_unknown_competition_knows_no_other_club():
    assert names_other_club("ROMA 0-1 INTER", SASSUOLO_ROMA, "Nowhere League") is None


class _Quota:
    def increment(self, cap):
        pass


def test_search_refuses_another_clubs_fixture_in_a_team_playlist():
    item = {"snippet": {"title": "ROMA 0-1 INTER | SERIE A HIGHLIGHTS 2025-26",
                        "publishedAt": "2025-10-19T20:00:00Z", "resourceId": {"videoId": "VID"}}}
    resp = MagicMock(status_code=200, ok=True)
    resp.json.return_value = {"items": [item], "nextPageToken": None}
    sink: list = []
    with patch("highlights_common.requests.get", return_value=resp):
        got = search_playlist("PLroma", "key", SASSUOLO_ROMA, "Serie A", _Quota(), 10**6,
                              debug_sink=sink)
    assert got == [] and sink[0]["reason"].startswith("cross-match:other-club")


def test_corpus_competitions_use_pipeline_names():
    import json
    from pathlib import Path
    corpus = json.loads((Path(__file__).parent / "fixtures" /
                         "club_channel_titles_2026_12.json").read_text("utf-8"))
    assert {f["comp"] for f in corpus["fixtures"].values()} <= set(COMPETITION_SLUG_MAP)


def test_gap_finder_learns_no_alias_from_another_clubs_fixture():
    import gap_finder as G
    target = {"key": "serie-a/2025/1", "comp": "Serie A", "fixture": SASSUOLO_ROMA,
              "countries": ["GB"], "have": [], "alt_only": False}
    src = {"kind": "team_channel", "label": "AS Roma", "playlist_id": "UUroma", "window": 3}
    item = {"video_id": "VID", "title": "ROMA 0-1 INTER | SERIE A HIGHLIGHTS 2025-26",
            "published": "2025-10-19T20:00:00Z"}
    assert G.classify(target, src, item) is None
