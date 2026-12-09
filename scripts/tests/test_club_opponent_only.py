"""Club channels that name only the opponent (CLUB_OPPONENT_ONLY_CHANNELS).

Bayer 04 Leverkusen titles its Europa League highlights from its own side:
"4–0 at Lech Poznan | Highlights: ...", "Tillman & Quansah secure the 2-0 win
vs. Dinamo Zagreb | Highlights". Tier 1 club uploads require both team names, so
none was taken, though those clips play in GB/IE/ES/FR where no broadcaster clip
does (2026-12-09). From a listed channel only, on its own side (tier 1a home /
1b away), a title naming just the opponent counts when it states the real final
score.
"""
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import pytest

import highlight_alternatives as A
from highlights_common import CLUB_OPPONENT_ONLY_CHANNELS, search_playlist

LEV = "UCSMZmPVql528Cph9WPvt0GA"
_LEV = {"home_short": "Leverkusen", "home_tla": "B04"}


def _fx(match_id, date, home, away, hs, as_, lev_home):
    base = {"match_id": match_id, "date": date, "kickoff": date + "T16:45:00Z",
            "status": "FINISHED", "score": {"fullTime": {"home": hs, "away": as_}}}
    lev = {"team": "Bayer 04 Leverkusen", "short": "Leverkusen", "tla": "B04"}
    opp = {"team": away if lev_home else home, "short": away if lev_home else home,
           "tla": "OPP"}
    h, a = (lev, opp) if lev_home else (opp, lev)
    for side, t in (("home", h), ("away", a)):
        base[f"{side}_team"], base[f"{side}_short"], base[f"{side}_tla"] = (
            t["team"], t["short"], t["tla"])
    return base


CELJE = _fx(1002594839, "2026-09-16", "Bayer 04 Leverkusen", "Celje", 2, 0, True)
LECH = _fx(1002594860, "2026-10-15", "Lech Poznan", "Bayer 04 Leverkusen", 0, 4, False)
OFI = _fx(1002594933, "2026-10-22", "OFI Crete", "Bayer 04 Leverkusen", 0, 2, False)
ZAGREB = _fx(1002594908, "2026-11-26", "Dinamo Zagreb", "Bayer 04 Leverkusen", 0, 2, False)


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


def _side(fixture):
    return "home" if fixture["home_team"] == "Bayer 04 Leverkusen" else "away"


def test_leverkusen_listed():
    assert LEV in CLUB_OPPONENT_ONLY_CHANNELS


@pytest.mark.parametrize("title,fixture", [
    ("Bayer 04 kick off Europa League campaign with 2-0 win against Celje", CELJE),
    ("4–0 at Lech Poznan | Highlights: Schick brace, Tillman and Maza score | Europa League",
     LECH),
    ("2–0 win at OFI Crete | Highlights | Hofmann's brace secures 3rd win in Europa League",
     OFI),
    ("Tillman & Quansah secure the 2-0 win vs. Dinamo Zagreb | Highlights", ZAGREB),
])
def test_real_titles_taken_on_the_clubs_own_side(title, fixture):
    got, _ = _search(title, fixture, own_side=_side(fixture))
    assert got == ["VID"]


def test_without_own_side_both_teams_still_required():
    got, why = _search("4–0 at Lech Poznan | Highlights: Schick brace | Europa League", LECH)
    assert got == [] and why["VID"].startswith("cross-match-guard:away-missing")


def test_wrong_own_side_still_requires_both_teams():
    # Leverkusen is away: the home side's (Lech's) channel gets no such pass.
    got, _ = _search("4–0 at Lech Poznan | Highlights | Europa League", LECH, own_side="home")
    assert got == []


@pytest.mark.parametrize("title,fixture", [
    ("2-0 win in Zagreb | Press conference with Martinez | Europa League, MD 5 (re-live)",
     ZAGREB),
    ("Tillman & Quansah secure the 3-1 win vs. Dinamo Zagreb | Highlights", ZAGREB),
    ("Dinamo Zagreb | Highlights", ZAGREB),                         # no score
    ("Interview: Tillman after the 2-0 at Dinamo Zagreb", ZAGREB),
])
def test_opponent_only_needs_a_true_final_score_and_no_blocked_word(title, fixture):
    got, _ = _search(title, fixture, own_side=_side(fixture))
    assert got == []


def test_neither_team_named_is_refused():
    got, _ = _search("2-0 win | Highlights | Europa League", ZAGREB, own_side="away")
    assert got == []


def test_club_rule_change_reopens_leverkusen_matches_once():
    when = A._parse(A.CLUB_RULES_CHANGED["Bayer 04 Leverkusen"])
    before = (when.replace(year=when.year - 1)).isoformat().replace("+00:00", "Z")
    after = datetime(when.year + 1, 1, 1, tzinfo=timezone.utc).isoformat().replace(
        "+00:00", "Z")
    assert A.aliases_changed({**ZAGREB, "alternatives": {"last": before}})
    assert not A.aliases_changed({**ZAGREB, "alternatives": {"last": after}})
    other = {**ZAGREB, "away_team": "Somebody Else", "alternatives": {"last": before}}
    assert not A.aliases_changed(other)
