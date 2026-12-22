"""Champions / Europa League clips from club channels (2026-12-22): four more
clubs, uploads up to 5 days late, the Slovak highlights word, and age-group /
other-sport titles refused. Titles are real ones from the channels' public pages
or the Gap finder report unless a comment says otherwise. No API calls."""
import pytest

import gap_finder as gf
import highlight_alternatives as ha
import highlights_common as hc

NEW_CHANNELS = {
    "FK Shakhtar Donetsk": "UCmPCqUih--EyT2oxUn72MtA",
    "ŠK Slovan Bratislava": "UC7ldMqVVX6CD6NMZaqsihTw",
    "Fenerbahçe SK": "UCgqlho3-8a6FmDqQm7Q6gJw",
    "LASK Linz": "UC989Kq_d33oi_wwR5NsRZLw",
}


def _fix(home, away, day, hg, ag):
    return {"match_id": 1, "home_team": home, "home_short": home, "home_tla": "",
            "away_team": away, "away_short": away, "away_tla": "",
            "date": day, "kickoff": f"{day}T17:45:00Z", "matchday": 1,
            "stage": "LEAGUE_STAGE", "status": "FINISHED",
            "score": {"fullTime": {"home": hg, "away": ag}}}


class _Quota:
    def increment(self, cap):
        pass


def _club(monkeypatch, comp, fixture, side, title, published):
    """The matcher end to end, with one club channel holding one upload."""
    team = fixture[f"{side}_team"]
    page = {"items": [{"snippet": {"title": title, "publishedAt": f"{published}T21:00:00Z",
                                   "resourceId": {"videoId": "v1"}}}]}
    monkeypatch.setattr(hc, "fetch_video_details", lambda ids, *a, **k: {
        i: {"duration_seconds": 120, "is_portrait": False, "embeddable": True,
            "region_restriction": None} for i in ids})
    config = {"team_playlists": {}, "competition_channels": {}, "competition_playlists": {},
              "team_channels": {team: "UCclub"}}
    return bool(hc.resolve_videos_for_fixture(
        fixture, comp, config, "k", _Quota(), 10**9, page_cache={("UUclub", ""): page}))


def test_sources_json_maps_each_club_to_its_channel():
    teams = hc.load_sources()["team_channels"]
    for team, channel in NEW_CHANNELS.items():
        assert teams[team] == channel, team


def test_a_new_club_channel_reopens_that_clubs_checks():
    match = {"home_team": "PSV", "away_team": "FK Shakhtar Donetsk",
             "alternatives": {"checks": 5, "clubs": ["UC_2ynsXrRrKP8zYrU7Hc06A"]}}
    clubs = ha.club_channels(hc.load_sources()["team_channels"], match)
    assert NEW_CHANNELS["FK Shakhtar Donetsk"] in clubs
    assert ha.clubs_changed(match, clubs)


@pytest.mark.parametrize("fixture,side,title,published", [
    (_fix("FK Shakhtar Donetsk", "Fenerbahçe SK", "2026-11-25", 0, 1), "home",
     "Shakhtar vs Fenerbahçe. Highlights of the Champions League match (25/11/2026)", "2026-11-26"),
    (_fix("ŠK Slovan Bratislava", "FK Shakhtar Donetsk", "2026-12-09", 0, 3), "away",
     "Slovan 0-3 Shakhtar. A winning night in Bratislava! Goals and highlights of the match (09/12/2026)",
     "2026-12-11"),
    (_fix("FK Shakhtar Donetsk", "Fenerbahçe SK", "2026-11-25", 0, 1), "away",
     "Maç Özeti: Shakhtar Donetsk 0-1 Fenerbahçe | UEFA Şampiyonlar Ligi 5. hafta", "2026-11-27"),
    (_fix("LASK Linz", "ŠK Slovan Bratislava", "2026-11-03", 4, 0), "home",
     "Highlights | LASK - Slovan Bratislava | MD4 | UCL", "2026-11-04"),
    (_fix("ŠK Slovan Bratislava", "VfB Stuttgart", "2026-10-14", 0, 3), "home",
     "ZOSTRIH | ŠK Slovan Bratislava – VfB Stuttgart 0:3", "2026-10-17"),
    # Day 4 after the match.
    (_fix("Sabah FK", "SK Slavia Praha", "2026-10-13", 2, 0), "away",
     "#UCL HIGHLIGHTS | Sabah - Slavia 2:0 | 2. kolo ligové fáze Ligy mistrů", "2026-10-17"),
])
def test_real_highlights_are_taken(monkeypatch, fixture, side, title, published):
    assert _club(monkeypatch, "Champions League", fixture, side, title, published)


@pytest.mark.parametrize("fixture,side,title,published", [
    (_fix("ŠK Slovan Bratislava", "VfB Stuttgart", "2026-10-14", 0, 3), "home",
     "REVIEW | ŠK Slovan - VfB Stuttgart | 0:3 | Mustafić", "2026-10-14"),
    (_fix("ŠK Slovan Bratislava", "FK Shakhtar Donetsk", "2026-12-09", 0, 3), "home",
     "ZOSTRIH | ŠK Slovan Bratislava U19 – FC Shakhtar Donetsk 4:4", "2026-12-10"),
    (_fix("LASK Linz", "Fenerbahçe SK", "2026-12-09", 2, 2), "away",
     "Teknik Direktörümüz Emre Belözoğlu'nun maç sonu basın toplantısı | LASK Linz 2-2 Fenerbahçe",
     "2026-12-09"),
    (_fix("FC Porto", "PSV", "2026-10-20", 0, 1), "away",
     "HIGHLIGHTS | FC Porto O19 - PSV O19", "2026-10-22"),
    # Made up: a EuroLeague game between two clubs that also met at football.
    (_fix("Fenerbahçe SK", "Real Madrid CF", "2026-10-20", 1, 1), "home",
     "Maç Özeti: Fenerbahçe Beko 86-79 Real Madrid | EuroLeague", "2026-10-22"),
])
def test_other_clips_are_refused(monkeypatch, fixture, side, title, published):
    assert not _club(monkeypatch, "Champions League", fixture, side, title, published)


def test_window_is_wider_only_in_the_uefa_club_competitions(monkeypatch):
    for comp in ("Champions League", "Europa League"):
        assert hc.club_uploads_window(comp) == 5
    # Two legs are at least 6 days apart: the first leg's window never reaches the second.
    assert hc.UEFA_CLUB_UPLOADS_WINDOW_DAYS < 6
    assert hc.club_uploads_window("Ligue 1") == hc.VIDEO_WINDOW_DAYS == 3
    fx = _fix("FC Internazionale Milano", "SSC Napoli", "2026-10-13", 2, 0)
    title = "HIGHLIGHTS | INTER 2-0 NAPOLI"
    assert _club(monkeypatch, "Champions League", fx, "home", title, "2026-10-18")
    assert not _club(monkeypatch, "Champions League", fx, "home", title, "2026-10-19")
    assert not _club(monkeypatch, "Serie A", fx, "home", title, "2026-10-17")


def test_gap_finder_uses_the_same_window():
    fx = _fix("Sabah FK", "SK Slavia Praha", "2026-10-13", 2, 0)
    config = {"team_channels": {"SK Slavia Praha": "UCs"}}
    [source] = gf.sources_for({"comp": "Champions League", "fixture": fx}, config)
    assert source["window"] == hc.club_uploads_window("Champions League")
    [source] = gf.sources_for({"comp": "Serie A", "fixture": fx}, config)
    assert source["window"] == hc.VIDEO_WINDOW_DAYS


@pytest.mark.parametrize("title", [
    "HIGHLIGHTS | FC Porto O19 - PSV O19", "Super League K19: AEK - ΟΦΗ 2-0",
    "Benfica Sub-19 2-1 Porto Sub-19 | Resumo", "U-16 PRO League. Shakhtar vs. Kolos. Match Highlights",
    "Onder 21: Ajax - PSV | Samenvatting", "KADIN | Fenerbahçe 3-0 Galatasaray | Özet",
])
def test_age_group_and_womens_titles(title):
    assert hc.is_youth_reserve_title(title)


@pytest.mark.parametrize("title", [
    "Resumen | Real Madrid 2-1 Inter | 20/10/2026", "HIGHLIGHTS | Porto 0-1 PSV | UCL 2026-27",
    "Schalke 04 2-0 Mainz 05 | Highlights", "Kane's 20th goal | Bayern 5-0 Bodø/Glimt | Highlights",
])
def test_senior_titles_are_not_age_groups(title):
    assert not hc.is_youth_reserve_title(title)
