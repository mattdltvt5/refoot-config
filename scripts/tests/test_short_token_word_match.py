"""Short team tokens (3 characters or fewer: OL, OM, PSG, NEC, YB...) match a
title only as a whole word. As substrings, "ol" (Lyon) sat inside "Solid" and
"Olympiacos" and "om" (Marseille) inside "Comeback", "Roma" and "Omonia", so a
match of Lyon or Marseille could take another fixture's clip. Measured on the
cache (2026-11-29): 2 of 4,028 cached clips matched only that way. No API calls."""
import highlights_common as hc

n = hc._normalize


def hit(title, token):
    return hc.title_has_token(n(title), n(token))


def test_short_tokens_need_a_whole_word():
    assert not hit("Solid Draw For The Eagles | Besiktas 2-2 Crystal Palace", "OL")
    assert not hit("HIGHLIGHTS - Olympiacos vs AC Milan", "OL")
    assert not hit("Remarkable Comeback! | Olympiacos 2-4 AC Milan", "OM")
    assert not hit("Roma vs Bologna | Omonia", "OM")
    assert not hit("HIGHLIGHTS - Necaxa vs Pachuca | Liga MX", "NEC")


def test_short_tokens_still_match_as_words_hashtags_and_punctuation():
    assert hit("PSG 2-1 OM | Ligue 1", "OM")
    assert hit("PSG-OM : le résumé", "PSG")
    assert hit("PSG-OM : le résumé", "OM")
    assert hit("#PSG #OL", "OL")
    assert hit("Résumé (OL) Lyon", "OL")
    assert hit("HIGHLIGHTS - Juventus vs NEC | UEFA Europa League", "NEC")
    assert hit("ol", "ol")


def test_longer_tokens_keep_substring_matching():
    assert hit("#RealMadridAtleti highlights", "realmadrid")
    assert hit("Atletico de Madrid 2-1", "atletico")
    assert hit("HIGHLIGHTS - Dinamo vs N.E.C. | UEFA Europa League", "N.E.C")
    assert not hc.title_has_token("anything", "")


class _Quota:
    def increment(self, cap):
        pass


def test_matcher_no_longer_pairs_lyon_with_another_fixtures_clip():
    fix = {"date": "2026-10-15", "kickoff": "2026-10-15T16:45:00Z",
           "home_team": "Olympique Lyonnais", "home_short": "Lyon", "home_tla": "OL",
           "away_team": "Crystal Palace FC", "away_short": "Crystal Palace", "away_tla": "CRY",
           "matchday": 2, "stage": "LEAGUE_STAGE", "status": "FINISHED",
           "score": {"fullTime": {"home": 3, "away": 2}}}
    titles = ["Solid Draw For The Eagles | Besiktas 2-2 Crystal Palace | UEFA Europa League Highlights",
              "Heartbreak In France! | Lyon 3-2 Crystal Palace | UEFA Europa League Highlights"]
    page = {"items": [{"snippet": {"title": t, "publishedAt": "2026-10-15T20:00:00Z",
                                   "resourceId": {"videoId": f"v{i}"}}}
                      for i, t in enumerate(titles)]}
    sink = []
    got = hc.search_playlist("PLx", "k", fix, "Europa League", _Quota(), 10**9,
                             requires_both_teams=True, date_window_days=7,
                             bypass_highlight_allowlist=True, page_cache={("PLx", ""): page},
                             debug_sink=sink)
    assert [v["title"] for v in got] == [titles[1]]
    assert any(r["video_id"] == "v0" and "home-missing" in r["reason"] for r in sink)
