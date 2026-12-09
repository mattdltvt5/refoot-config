"""CBS Sports Golazo - Europe's Europa League playlists (US): configured as
broadcaster playlists, approved in the 2026 rights registry, and matched by the
tier-4 rules. Titles are real ones from the playlists. No API calls."""
from datetime import date

import highlight_alternatives as ha
import highlights_common as hc
import rights_registry as rr

CBS_EUROPE = "UCf8YPuOWXlpTS7RibaJlP4g"
PLAYLISTS = ["PLJrSgXxwLS0s", "PLF1A3xcj_XjauRnOMIAX0CQbMhJbbcDvN"]   # 2026/27, 2025/26
LABEL = "CBS Sports Golazo Europe"


def test_sources_json_lists_both_playlists_under_their_own_label():
    pl = hc.load_sources()["competition_playlists"]["Europa League"]
    assert pl[LABEL] == PLAYLISTS
    # Its own label: discovery replaces a label's list with ONE playlist, so
    # sharing "CBS Sport Golazo" (main channel) would drop one of them.
    assert not set(PLAYLISTS) & set(pl["CBS Sport Golazo"])


def test_rights_registry_approves_the_playlists_for_us():
    us = [e for e in rr.active_entries("uel", "US", date(2026, 12, 9))
          if e["status"] == "approved" and e["role"] == "highlights"
          and e["holder"] == "CBS / Paramount+"]
    assert len(us) == 1
    assert rr.entry_source_ids(us[0]) == {"UU" + CBS_EUROPE[2:], *PLAYLISTS}


def test_adding_the_playlists_reopens_europa_league_checks():
    cfg = hc.load_sources()
    without = {**cfg, "competition_playlists": {
        **cfg["competition_playlists"],
        "Europa League": {k: v for k, v in cfg["competition_playlists"]["Europa League"].items()
                          if k != LABEL}}}
    assert ha.sources_fingerprint(cfg, "Europa League") != \
        ha.sources_fingerprint(without, "Europa League")


class _Quota:
    def increment(self, cap):
        pass


def _fix(home, home_short, away, away_short, day, home_goals=1, away_goals=1):
    return {"date": day, "kickoff": f"{day}T19:00:00Z",
            "home_team": home, "home_short": home_short, "home_tla": "",
            "away_team": away, "away_short": away_short, "away_tla": "",
            "matchday": 1, "stage": "LEAGUE_STAGE", "status": "FINISHED",
            "score": {"fullTime": {"home": home_goals, "away": away_goals}}}


def _search(fixture, *titles):
    page = {"items": [{"snippet": {"title": t, "publishedAt": f"{fixture['date']}T22:00:00Z",
                                   "resourceId": {"videoId": f"v{i}"}}}
                      for i, t in enumerate(titles)]}
    got = hc.search_playlist("PLcbs", "k", fixture, "Europa League", _Quota(), 10**9,
                             requires_both_teams=True, date_window_days=7,
                             bypass_highlight_allowlist=True,
                             required_terms=hc.BROADCASTER_PLAYLIST_REQUIRED_TERMS["Europa League"],
                             page_cache={("PLcbs", ""): page})
    return [v["title"] for v in got]


# Matches between two clubs with no YouTube channel: CBS's are their only source.
def test_extended_highlights_match_with_cbs_spellings():
    cases = [
        (_fix("Hapoel Be'er Sheva", "Hapoel Be'er Sheva", "GNK Dinamo Zagreb", "Dinamo Zagreb",
              "2026-09-17"),
         "Hapoel Beer-Sheva vs. Dinamo Zagreb: Extended Highlights | UEL League Phase MD1 | CBS Sports"),
        (_fix("Levski Sofia", "Levski Sofia", "FC Red Bull Salzburg", "RB Salzburg", "2026-09-17"),
         "Levski Sofia vs. RB Salzburg: Extended Highlights | UEL League Phase MD1 | CBS Sports"),
        (_fix("NEC Nijmegen", "NEC", "Levski Sofia", "Levski Sofia", "2026-10-02"),
         "NEC Nijmegen vs. Levski Sofia: Extended Highlights | UEL League Phase MD 2 | CBS Sports Golazo"),
        (_fix("Lech Poznań", "Lech Poznań", "Sunderland AFC", "Sunderland", "2026-10-23"),
         "Lech Poznan vs. Sunderland: Extended Highlights | UEL League Phase MD3 | CBS Sports"),
    ]
    for fixture, title in cases:
        assert _search(fixture, title) == [title], title


def test_all_goals_round_ups_and_other_matches_are_skipped():
    fixture = _fix("Levski Sofia", "Levski Sofia", "FC Red Bull Salzburg", "RB Salzburg",
                   "2026-09-17")
    assert _search(fixture,
                   "ALL GOALS: UEL League Phase MD1 | CBS Sports Golazo",
                   "Levski Sofia vs. Jagiellonia Białystok: Extended Highlights | UEL League Phase MD 4 | CBS Sports",
                   ) == []
