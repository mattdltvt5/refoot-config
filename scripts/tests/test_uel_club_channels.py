"""Europa League club channels added 2026-12-09 for ten clubs that had none, so
their matches get club highlights in GB/IE/ES/FR, where the broadcasters' clips
don't play. Titles are real ones from the channels' public pages. No API calls."""
import pytest

import highlight_alternatives as ha
import highlights_common as hc

NEW_CHANNELS = {
    "Anderlecht": "UCIr5bpTRrkwJprfaG1owIZw",
    "Omonia Nicosia": "UCKBLVSb8YM_15-L0I2CcofA",
    "SK Sturm Graz": "UCcReHK9o6bc5NT2cj4mpJKQ",
    "Viktoria Plzeň": "UCemUcP3Rwmz6d9yrW1Vn3tw",
    "NEC Nijmegen": "UClDif_C8e6wNvQBz9Na5aGQ",
    "AZ Alkmaar": "UCXuBAfEJGzrDI962POtwOdA",
    "Stade Rennais FC 1901": "UC96bdUrtQVEqx_OmKwFAgXg",
    "FC Red Bull Salzburg": "UCNXjAsLzro7bnZVWqnnkgsg",
    "GNK Dinamo Zagreb": "UC6vpARgHA0oSqtBgYcVWdHg",
    "Ararat-Armenia": "UCFzwA2WTexgusRXuBLTGPgw",
}


def test_sources_json_maps_each_club_to_its_channel():
    teams = hc.load_sources()["team_channels"]
    for team, channel in NEW_CHANNELS.items():
        assert teams[team] == channel, team


def test_their_unstamped_checks_reopen_once():
    assert set(NEW_CHANNELS) <= ha.CLUBS_CHANGED_UNSTAMPED
    match = {"home_team": "Anderlecht", "away_team": "Olympique Lyonnais",
             "alternatives": {"checks": 1}}
    assert ha.clubs_changed(match, ["UCIr5bpTRrkwJprfaG1owIZw"])


def test_recap_channels_are_rennes_and_ararat_only_among_the_new():
    new = set(NEW_CHANNELS.values()) & hc.CLUB_SCORE_RECAP_CHANNELS
    assert new == {NEW_CHANNELS["Stade Rennais FC 1901"], NEW_CHANNELS["Ararat-Armenia"]}


def _fix(home, away, day, home_goals, away_goals, home_tla="", away_tla=""):
    return {"home_team": home, "home_short": home, "home_tla": home_tla,
            "away_team": away, "away_short": away, "away_tla": away_tla,
            "date": day, "kickoff": f"{day}T17:45:00Z", "matchday": 1,
            "stage": "LEAGUE_STAGE", "status": "FINISHED",
            "score": {"fullTime": {"home": home_goals, "away": away_goals}}}


class _Quota:
    def increment(self, cap):
        pass


def _club_search(fixture, title, channel):
    """Tier 1a/1b as resolve_videos_for_fixture runs it on club uploads."""
    page = {"items": [{"snippet": {"title": title, "publishedAt": f"{fixture['date']}T22:00:00Z",
                                   "resourceId": {"videoId": "v1"}}}]}
    return hc.search_playlist("UUx", "k", fixture, "Europa League", _Quota(), 10**9,
                              requires_both_teams=True, page_cache={("UUx", ""): page},
                              score_recap=channel in hc.CLUB_SCORE_RECAP_CHANNELS)


CASES = [
    ("Anderlecht", _fix("Anderlecht", "Olympique Lyonnais", "2026-09-16", 1, 2, away_tla="LYO"),
     "HIGHLIGHTS: RSC Anderlecht - Olympique Lyonnais | 2026-2027"),
    ("Omonia Nicosia", _fix("Celje", "Omonia Nicosia", "2026-10-15", 0, 3),
     "Highlights | Celje vs OMONOIA 0-3 (UEL 2026-27 League Phase, MD 2)"),
    ("SK Sturm Graz", _fix("SK Sturm Graz", "Celje", "2026-11-05", 2, 3),
     "UEFA Europa League Highlights: SK Sturm Graz vs. NK Celje | Matchday 4"),
    ("Viktoria Plzeň", _fix("Viktoria Plzeň", "Sport Lisboa e Benfica", "2026-11-26", 4, 0),
     "SESTŘIH: 5. kolo ligové fáze Evropské Ligy - FC Viktoria Plzeň vs. SL Benfica"),
    ("NEC Nijmegen", _fix("NEC Nijmegen", "Omonia Nicosia", "2026-11-05", 3, 1),
     "N.E.C. fights back for a memorable win over Omonia Nicosia | Highlights #NECOMO"),
    ("AZ Alkmaar", _fix("AZ Alkmaar", "Hapoel Be'er Sheva", "2026-10-15", 2, 1),
     "AZ - Hapoel Beer-Sheva // Highlights"),
    ("Stade Rennais FC 1901", _fix("Juventus FC", "Stade Rennais FC 1901", "2026-10-22", 2, 2,
                                    home_tla="JUV", away_tla="REN"),
     "UEL - J3 | Rennes tient tête à la Juventus ! (2-2)"),
    ("FC Red Bull Salzburg", _fix("Celje", "FC Red Bull Salzburg", "2026-10-22", 2, 2),
     "Late equaliser: Celje v Salzburg | Highlights | Matchday 3, UEFA Europa League"),
    ("GNK Dinamo Zagreb", _fix("GNK Dinamo Zagreb", "Anderlecht", "2026-10-15", 1, 0),
     "HIGHLIGHTS | Dinamo 1:0 Anderlecht"),
    ("Ararat-Armenia", _fix("FC Red Bull Salzburg", "Ararat-Armenia", "2026-11-26", 2, 0),
     "UEFA Еuropa League | FC Salzburg vs FC Ararat-Armenia [2:0]"),
]


@pytest.mark.parametrize("club,fixture,title", CASES, ids=[c[0] for c in CASES])
def test_club_highlights_match(club, fixture, title):
    got = _club_search(fixture, title, NEW_CHANNELS[club])
    assert [v["title"] for v in got] == [title]


def test_recap_needs_the_right_score():
    fixture = _fix("Juventus FC", "Stade Rennais FC 1901", "2026-10-22", 2, 2,
                   home_tla="JUV", away_tla="REN")
    wrong = "UEL - J3 | Rennes tient tête à la Juventus ! (1-2)"
    assert _club_search(fixture, wrong, NEW_CHANNELS["Stade Rennais FC 1901"]) == []


def test_rennes_reactions_and_press_conferences_are_not_recaps():
    fixture = _fix("Juventus FC", "Stade Rennais FC 1901", "2026-10-22", 2, 2,
                   home_tla="JUV", away_tla="REN")
    for title in ("Post-match reactions | UEL - MD3 | Juventus vs. Stade Rennais F.C.",
                  "UEL - MD3 | Juventus / Stade Rennais F.C. - Pre-match press conference"):
        assert _club_search(fixture, title, NEW_CHANNELS["Stade Rennais FC 1901"]) == [], title
