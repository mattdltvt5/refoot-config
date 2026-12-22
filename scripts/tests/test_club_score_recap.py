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
    is_youth_reserve_title,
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


# ── Lille, Napoli, Inter (2026-12-22): real titles from their channels ────────

LILLE, NAPOLI, INTER = (
    "UCae9u1pNGzaklyZC8OKkeCQ", "UCTnCzHi0P6MH83er5OfZbzQ", "UCvXzEblUa0cfny4HAJ_ZOWw")
SLAVIA = "UCPi3_GbTljPZ6b2Laiw-Z5g"


_SHORT = {"Lille OSC": "Lille", "FK Bodø/Glimt": "Bodø/Glimt", "SSC Napoli": "Napoli",
          "FC Internazionale Milano": "Inter", "FK Shakhtar Donetsk": "Shakhtar", "Arsenal FC": "Arsenal",
          "AJ Auxerre": "Auxerre", "SK Slavia Praha": "Slavia Praha", "Racing Club de Lens": "Lens"}


def _ucl(day, home, away, hs, as_):
    return {"match_id": 1, "date": day, "kickoff": day + "T19:00:00Z",
            "home_team": home, "home_short": _SHORT[home], "home_tla": "",
            "away_team": away, "away_short": _SHORT[away], "away_tla": "", "status": "FINISHED", "score": {"fullTime": {"home": hs, "away": as_}}}


_LILLE_BODO = _ucl("2026-11-03", "Lille OSC", "FK Bodø/Glimt", 0, 0)
_NAPOLI_BODO = _ucl("2026-10-21", "SSC Napoli", "FK Bodø/Glimt", 4, 3)
_INTER_SHAKHTAR = _ucl("2026-10-20", "FC Internazionale Milano", "FK Shakhtar Donetsk", 1, 0)
_INTER_ARSENAL = _ucl("2026-12-16", "FC Internazionale Milano", "Arsenal FC", 1, 6)
_LILLE_AUXERRE = _ucl("2026-11-22", "Lille OSC", "AJ Auxerre", 1, 1)
_SLAVIA_LENS = _ucl("2026-09-09", "SK Slavia Praha", "Racing Club de Lens", 2, 3)


def _club_takes(channel, title, fixture):
    item = {"snippet": {"title": title, "publishedAt": fixture["date"] + "T22:30:00Z",
                        "resourceId": {"videoId": "VID"}}}
    resp = MagicMock(status_code=200, ok=True)
    resp.json.return_value = {"items": [item], "nextPageToken": None}
    with patch("highlights_common.requests.get", return_value=resp):
        got = search_playlist("UUx", "key", fixture, "Champions League", _Quota(), 10**6,
                              requires_both_teams=True, own_side="home",
                              score_recap=channel in CLUB_SCORE_RECAP_CHANNELS)
    return bool(got) and not is_youth_reserve_title(title)


@pytest.mark.parametrize("channel,title,fixture,expect", [
    (LILLE, "Le LOSC tenu en échec par Bodø/Glimt en Champions League (0-0) malgré un domination globale 🤝",
     _LILLE_BODO, True),
    (NAPOLI, "#UCL | #NapoliBodøGlimt 4-3 | Gli azzurri centrano la prima vittoria europea", _NAPOLI_BODO, True),
    (INTER, "CARLOS CI REGALA LA PRIMA VITTORIA EUROPEA 🖤💙 | INTER 1-0 SHAKHTAR DONETSK | UEFA CHAMPIONS LEAGUE",
     _INTER_SHAKHTAR, True),
    # Watched: not a match package.
    (SLAVIA, "NIKDO SE NETRAPTE | Slavia - RC Lens 2:3 | Liga mistrů", _SLAVIA_LENS, False),
    # The same channels' other uploads.
    (INTER, "THE EUROPEAN JOURNEY COMES TO AN END | INTER 1-6 ARSENAL | UEFA WOMEN'S CHAMPIONS LEAGUE",
     _INTER_ARSENAL, False),
    (LILLE, "2026-2027, J13, LOSC - AJ Auxerre I Partage des points face à Auxerre 🤝", _LILLE_AUXERRE, False),
    (NAPOLI, "INSIDE TRAINING | The Azzurri prepare on the eve of #NapoliBodøGlimt", _NAPOLI_BODO, False),
])
def test_lille_napoli_inter_recaps(channel, title, fixture, expect):
    assert _club_takes(channel, title, fixture) is expect
