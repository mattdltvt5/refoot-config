"""Club recaps that state the final score (CLUB_SCORE_RECAP_CHANNELS).

Olympique Lyonnais and Olympique de Marseille title their match recaps
"OL - Crystal Palace : Une victoire sous pression (3-2)" /
"OM 1-0 LEVSKI SOFIA : Les Olympiens enchaînent en Europa League 👏": no
highlights word, so the allowlist refused them, though they are the only clips
playing in France (OL) or everywhere for those Europa League matches (Gap
finder, 2026-12-07). From those two channels only, a title naming both teams
and stating the match's real final score counts as highlights.
"""
from unittest.mock import MagicMock, patch

import pytest

import gap_finder as G
from highlights_common import (
    CLUB_SCORE_RECAP_CHANNELS,
    channel_to_uploads,
    is_score_recap_title,
    search_playlist,
)

OL = "UCzHCZXmqIdjqRnpdp0l_T6g"
OM = "UCoKweTwEeA-D9vuSVw_Z_DQ"

_OL_PALACE = {
    "match_id": 1002594820, "date": "2026-10-15", "kickoff": "2026-10-15T19:00:00Z",
    "home_team": "Olympique Lyonnais", "home_short": "Lyon", "home_tla": "OL",
    "away_team": "Crystal Palace FC", "away_short": "Crystal Palace", "away_tla": "CRY",
    "status": "FINISHED", "score": {"fullTime": {"home": 3, "away": 2}},
}
_OM_LEVSKI = {
    "match_id": 1002594827, "date": "2026-11-26", "kickoff": "2026-11-26T20:00:00Z",
    "home_team": "Olympique de Marseille", "home_short": "Marseille", "home_tla": "OM",
    "away_team": "Levski Sofia", "away_short": "Levski Sofia", "away_tla": "LEV",
    "status": "FINISHED", "score": {"fullTime": {"home": 1, "away": 0}},
}
OL_RECAP = "OL - Crystal Palace : Une victoire sous pression (3-2)"
OM_RECAP = "OM 1-0 LEVSKI SOFIA : Les Olympiens enchaînent en Europa League 👏"


def test_both_channels_listed():
    assert {OL, OM} <= CLUB_SCORE_RECAP_CHANNELS


@pytest.mark.parametrize("title,fixture", [
    (OL_RECAP, _OL_PALACE),
    ("OL - Crystal Palace : Une victoire sous pression (2-3)", _OL_PALACE),  # either order
    (OM_RECAP, _OM_LEVSKI),
])
def test_recap_with_the_real_score_passes(title, fixture):
    assert is_score_recap_title(title, fixture)


@pytest.mark.parametrize("title,fixture", [
    ("OL - Crystal Palace : Une victoire sous pression (1-0)", _OL_PALACE),  # wrong score
    ("OL - Crystal Palace : les coulisses de la victoire (3-2)", _OL_PALACE),
    ("Immersion | OL - Crystal Palace (3-2)", _OL_PALACE),
    ("Réaction de Fonseca après OL - Crystal Palace (3-2)", _OL_PALACE),     # blocklist
    ("Conférence de presse | OL - Crystal Palace (3-2)", _OL_PALACE),
    ("OL - Crystal Palace : avant-match", _OL_PALACE),                        # no score
])
def test_other_club_videos_refused(title, fixture):
    assert not is_score_recap_title(title, fixture)


def test_a_fixture_without_a_final_score_never_passes():
    unplayed = {**_OL_PALACE, "status": "TIMED", "score": {}}
    assert not is_score_recap_title(OL_RECAP, unplayed)
    no_score = {k: v for k, v in _OL_PALACE.items() if k not in ("status", "score")}
    assert not is_score_recap_title(OL_RECAP, no_score)


# ── search_playlist: only when the caller asks (tier 1a/1b, listed channels) ──

class _Quota:
    def increment(self, cap):
        pass


def _search(title, fixture, **kw):
    item = {"snippet": {"title": title, "publishedAt": fixture["date"] + "T22:30:00Z",
                        "resourceId": {"videoId": "VID"}}}
    resp = MagicMock(status_code=200, ok=True)
    resp.json.return_value = {"items": [item], "nextPageToken": None}
    sink: list = []
    with patch("highlights_common.requests.get", return_value=resp):
        got = search_playlist("UUx", "key", fixture, "Europa League", _Quota(), 10**6,
                              requires_both_teams=True, debug_sink=sink, **kw)
    return [v["video_id"] for v in got], {r["video_id"]: r["reason"] for r in sink}


def test_search_takes_the_recap_only_with_score_recap():
    got, why = _search(OL_RECAP, _OL_PALACE)
    assert got == [] and why["VID"] == "title-filter:no-allowlist-match"
    got, _ = _search(OL_RECAP, _OL_PALACE, score_recap=True)
    assert got == ["VID"]


def test_search_with_score_recap_still_refuses_a_wrong_score():
    got, _ = _search("OL - Crystal Palace : Une victoire sous pression (1-0)", _OL_PALACE,
                     score_recap=True)
    assert got == []


# ── Gap finder: the recap is matchable, not a title-rule proposal ─────────────

def _target(fixture):
    return {"key": "uel/2026/x", "comp": "Europa League", "fixture": fixture,
            "countries": ["FR"], "have": ["old"], "alt_only": True}


def test_gap_finder_gate_passes_recaps_from_listed_channels_only():
    t = _target(_OL_PALACE)
    ol_src = {"kind": "team_channel", "label": "Olympique Lyonnais",
              "playlist_id": channel_to_uploads(OL), "window": 3}
    other = {**ol_src, "label": "Crystal Palace FC", "playlist_id": "UUsomeoneelse"}
    assert G.gate_passes(t, ol_src, "Europa League", OL_RECAP, [])
    assert not G.gate_passes(t, other, "Europa League", OL_RECAP, [])
    assert not G.gate_passes(t, ol_src, "Europa League",
                             "OL - Crystal Palace : Une victoire sous pression (1-0)", [])


def test_gap_finder_classifies_the_recap_as_matchable():
    t = _target(_OL_PALACE)
    src = {"kind": "team_channel", "label": "Olympique Lyonnais",
           "playlist_id": channel_to_uploads(OL), "window": 3}
    rec = G.classify(t, src, {"video_id": "VID", "title": OL_RECAP,
                              "published": "2026-10-15T22:30:00Z"})
    assert rec and rec["class"] == "matchable"
