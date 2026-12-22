"""A club's own channel may name only the opponent (search_playlist own_side).

Clubs often title highlights from their own side: Bayer 04 Leverkusen's
"4–0 at Lech Poznan | Highlights", Strasbourg's "Racing-FC Lorient (0-2) : le
résumé du match" ("Racing" is no Strasbourg token). Tier 1 club uploads
required both team names, so none were taken. Now, for EVERY club channel on
its own side (tier 1a home / 1b away), a title naming just the opponent counts
when it states the real final score and passes the normal title gate. This is
one rule for all clubs, not a list of channels.

Also here: stylised Unicode folded before the title gates, the "HL" whole-word
label, and the alternatives pass re-opening club matches once per rule version.
"""
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

import pytest

import highlight_alternatives as A
from highlights_common import fold_title, is_highlight_title, search_playlist


def _fx(match_id, date, home, away, hs, as_):
    return {"match_id": match_id, "date": date, "kickoff": date + "T16:45:00Z",
            "home_team": home, "home_short": home, "home_tla": "",
            "away_team": away, "away_short": away, "away_tla": "",
            "status": "FINISHED", "score": {"fullTime": {"home": hs, "away": as_}}}


LEV = "Bayer 04 Leverkusen"
CELJE = _fx(1002594839, "2026-09-16", LEV, "Celje", 2, 0)
LECH = _fx(1002594860, "2026-10-15", "Lech Poznań", LEV, 0, 4)
OFI = _fx(1002594933, "2026-10-22", "OFI", LEV, 0, 2)
ZAGREB = _fx(1002594908, "2026-11-26", "GNK Dinamo Zagreb", LEV, 0, 2)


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
    return "home" if fixture["home_team"] == LEV else "away"


@pytest.mark.parametrize("title,fixture", [
    ("4–0 at Lech Poznan | Highlights: Schick brace, Tillman and Maza score | Europa League",
     LECH),
    ("2–0 win at OFI Crete | Highlights | Hofmann's brace secures 3rd win in Europa League",
     OFI),
    ("Tillman & Quansah secure the 2-0 win vs. Dinamo Zagreb | Highlights", ZAGREB),
])
def test_real_leverkusen_titles_taken_on_its_own_side(title, fixture):
    got, _ = _search(title, fixture, own_side=_side(fixture))
    assert got == ["VID"]


def test_opponent_only_still_needs_a_highlights_word():
    # No highlights word: the general rule refuses it (club-wide, a bare
    # score title is as often an interview or a tunnel cam, see the corpus).
    got, why = _search("Bayer 04 kick off Europa League campaign with 2-0 win against Celje",
                       CELJE, own_side="home")
    assert got == [] and why["VID"] == "title-filter:no-allowlist-match"


def test_without_own_side_both_teams_still_required():
    got, why = _search("4–0 at Lech Poznan | Highlights | Europa League", LECH)
    assert got == [] and why["VID"].startswith("cross-match-guard:away-missing")


def test_only_the_missing_sides_own_channel_gets_the_pass():
    got, _ = _search("4–0 at Lech Poznan | Highlights | Europa League", LECH, own_side="home")
    assert got == []


@pytest.mark.parametrize("title", [
    "Tillman & Quansah secure the 3-1 win vs. Dinamo Zagreb | Highlights",   # wrong score
    "Dinamo Zagreb | Highlights",                                             # no score
])
def test_opponent_only_needs_the_real_final_score(title):
    got, why = _search(title, ZAGREB, own_side="away")
    assert got == [] and why["VID"] == "opponent-only:no-final-score"


def test_opponent_only_press_conference_still_blocked():
    got, why = _search("2-0 at Dinamo Zagreb | Press conference | Highlights", ZAGREB,
                       own_side="away")
    assert got == [] and why["VID"].startswith("title-filter:blocked")


def test_neither_team_named_is_refused():
    got, _ = _search("2-0 win | Highlights | Europa League", ZAGREB, own_side="away")
    assert got == []


# ── title gates: stylised Unicode, whole-word "HL" ────────────────────────────

def test_stylised_unicode_is_folded():
    assert fold_title("Paris FC-Le Mans FC (0-0) : 𝐥𝐞 𝐫𝐞́𝐬𝐮𝐦𝐞́ ⏪").startswith("paris fc-le mans fc (0-0) : le résumé")
    assert is_highlight_title("Paris FC-Le Mans FC (0-0) : 𝐥𝐞 𝐫𝐞́𝐬𝐮𝐦𝐞́ ⏪")
    assert not is_highlight_title("🗣️ 𝐏𝐚𝐭𝐫𝐢𝐜𝐤 𝐕𝐢𝐝𝐞𝐢𝐫𝐚 𝐢𝐧𝐭𝐞𝐫𝐯𝐢𝐞𝐰 Paris FC-Le Mans FC (0-0)")


@pytest.mark.parametrize("title,ok", [
    ("HL | INTER 4-0 GENOA | SERIE A ENILIVE 2026/27", True),
    ("Napoli-Lecce 0-1 | HL Serie A Enilive 2026/27", True),
    ("Dahl and Kohl 2-1", False),
    ("Lecce 2-1 #hl", False),
])
def test_hl_is_a_whole_word_label(title, ok):
    assert is_highlight_title(title) is ok


# ── alternatives: one re-open per club-rules version, recent matches only ─────

NOW = datetime(2026, 12, 9, 18, tzinfo=timezone.utc)


def _match(date, **state):
    return {**ZAGREB, "date": date, "videos": [{"video_id": "x", "region": {"allowed": ["US"]}}],
            "alternatives": {"checks": 1, "last": "2026-12-01T00:00:00Z", **state}}


def test_club_rules_reopen_recent_club_matches_once():
    clubs = ["UCSMZmPVql528Cph9WPvt0GA"]
    recent = _match((NOW - timedelta(days=13)).date().isoformat())
    assert A.club_rules_changed(recent, clubs, NOW)
    done = _match(recent["date"], club_rules=A.CLUB_TITLE_RULES_VERSION)
    assert not A.club_rules_changed(done, clubs, NOW)
    old = _match((NOW - timedelta(days=A.CLUB_RULES_REOPEN_DAYS + 1)).date().isoformat())
    assert not A.club_rules_changed(old, clubs, NOW)
    assert not A.club_rules_changed(recent, [], NOW)          # no club channel: nothing to redo


def test_due_uses_the_club_rules_version(monkeypatch):
    # An alias approved in the Web Admin for one of the teams re-opens the match too.
    monkeypatch.setattr(A, "_admin_alias_changes", lambda path: {})
    clubs = ["UCSMZmPVql528Cph9WPvt0GA"]
    m = _match((NOW - timedelta(days=13)).date().isoformat(), clubs=clubs)
    assert A.due(m, NOW, clubs=clubs)
    m["alternatives"]["club_rules"] = A.CLUB_TITLE_RULES_VERSION
    assert not A.due(m, NOW, clubs=clubs)


# ── Gap finder: classifies the same clips as matchable ────────────────────────

def test_gap_finder_sees_opponent_only_clips_on_the_clubs_own_channel():
    import gap_finder as G
    from highlights_common import channel_to_uploads
    target = {"key": "uel/2026/1002594860", "comp": "Europa League", "fixture": LECH,
              "countries": ["GB"], "have": ["old"], "alt_only": True}
    own = {"kind": "team_channel", "label": LEV,
           "playlist_id": channel_to_uploads("UCSMZmPVql528Cph9WPvt0GA"), "window": 3}
    item = {"video_id": "VID", "published": "2026-10-15T22:30:00Z",
            "title": "4–0 at Lech Poznan | Highlights: Schick brace, Tillman and Maza score | Europa League"}
    rec = G.classify(target, own, item)
    assert rec and rec["class"] == "matchable"
    wrong = G.classify(target, own, {**item, "title": "1–0 at Lech Poznan | Highlights | Europa League"})
    assert wrong is None                                   # scoreline contradicts the result
    other = {**own, "label": "Lech Poznań"}
    rec = G.classify(target, other, item)
    assert not rec or rec["class"] != "matchable"          # only the missing side's own channel
