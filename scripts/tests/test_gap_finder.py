"""gap_finder.py - no network (fake YouTube client, fake quota tracker).

Covers alias proposals (and that a clip of another opponent proposes nothing),
title-rule / date-window / region classification, the channel probe, the budget
stop (partial), rejections, carrying near-misses forward, and that the quota
tracker is read but never written.
"""
import json
from datetime import datetime, timezone

import pytest

import gap_finder as g
import highlight_alternatives as ha
import highlights_common as hc
from source_health_scan import ScanQuota


def _mkparent(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


NOW = datetime(2026, 6, 30, 9, 0, tzinfo=timezone.utc)
PL_FIFA = "PL" + "f" * 30
SPARTA_CH = "UC" + "s" * 22


class FakeTracker:
    def __init__(self, units_used=0):
        self.units_used = units_used

    def increment(self, cap):
        self.units_used += 1


class FakeClient:
    """playlistItems / videos / channels only: there is no search method to call."""

    def __init__(self, pages=None, details=None, handles=None):
        self.pages = pages or {}
        self.details = details or {}
        self.handles = handles or {}
        self.page_calls, self.detail_calls, self.handle_calls = [], [], []

    def playlist_page(self, pid, token=""):
        self.page_calls.append((pid, token))
        return self.pages.get((pid, token), {"status": "ok", "http": 200, "items": [], "next": ""})

    def video_details(self, ids, quota, cap):
        self.detail_calls.append(list(ids))
        quota.increment(cap)
        return {i: self.details[i] for i in ids if i in self.details}

    def channel_for_handle(self, handle):
        self.handle_calls.append(handle)
        return self.handles.get(handle)


def page(items, nxt=""):
    return {"status": "ok", "http": 200, "items": items, "next": nxt}


def item(vid, title, published):
    return {"video_id": vid, "title": title, "published": published}


def detail(region=None, seconds=300):
    return {"duration_seconds": seconds, "is_portrait": False, "is_embeddable": True,
            "is_region_restricted": bool(region), "is_playable_nowhere": False,
            "region_restriction": region}


def wc_match(mid, day, home, away, score=(1, 0)):
    return {"match_id": mid, "utcDate": f"{day}T16:00:00Z", "group": "GROUP_A", "matchday": 1,
            "status": "FINISHED", "homeTeam": {"name": home, "tla": ""}, "awayTeam": {"name": away, "tla": ""},
            "score": {"fullTime": {"home": score[0], "away": score[1]}}}


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """A World Cup with four finished matches; FIFA's playlist is the source."""
    # Cape Verde without its "Cabo Verde" alias (as before 2026-12-04).
    monkeypatch.setitem(hc.TEAM_TITLE_ALIASES, "Cape Verde Islands", ["Cape Verde Islands", "Cape Verde"])
    tg = tmp_path / "tournament-groups"
    tg.mkdir()
    _mkparent(tg / "world-cup" / "2026.json").write_text(json.dumps({"matches": [], "groupMatches": [
        wc_match(1, "2026-06-15", "Spain", "Cape Verde Islands", (3, 0)),
        wc_match(2, "2026-06-16", "France", "Senegal", (2, 1)),
        wc_match(3, "2026-06-17", "Brazil", "Morocco"),
        wc_match(4, "2026-06-18", "Argentina", "Algeria", (2, 0)),
    ]}), encoding="utf-8")
    hl = tmp_path / "highlights" / "world-cup" / "2026"
    hl.mkdir(parents=True)
    us_only = {"allowed": ["US"]}
    (hl / "group-a.json").write_text(json.dumps({"matches": [
        {"match_id": 1, "home_team": "Spain", "away_team": "Cape Verde Islands", "date": "2026-06-15",
         "videos": [{"video_id": "fox1", "title": "Spain vs Cape Verde Highlights", "region": us_only}]},
        {"match_id": 3, "home_team": "Brazil", "away_team": "Morocco", "date": "2026-06-17",
         "videos": [{"video_id": "fifa3", "title": "Brazil v Morocco | Highlights", "region": {}}]},
        {"match_id": 4, "home_team": "Argentina", "away_team": "Algeria", "date": "2026-06-18",
         "videos": [{"video_id": "fox4", "title": "Argentina vs Algeria Highlights", "region": us_only}]},
    ]}), encoding="utf-8")
    coverage = {"competitions": {"world-cup": {
        "competition": "World Cup", "season": 2026, "matches": 3, "finished": 4,
        "playable": {"US": 4, "GB": 1, "FR": 1}}}}
    config = {"competition_playlists": {"World Cup": {"FIFA": [PL_FIFA]}},
              "competition_channels": {}, "team_channels": {}, "team_playlists": {},
              "broadcaster_channels": {}}
    return {"root": tmp_path / "highlights", "groups": tg, "fixtures": tmp_path / "fixtures",
            "coverage": coverage, "config": config}


def run(repo, client, budget=150, **kw):
    kw.setdefault("rejections", set())
    kw.setdefault("alias_rejections", {})
    return g.run(client=client, quota=ScanQuota(FakeTracker(), budget, 8000), now=NOW,
                 countries=["US", "GB", "FR"], coverage=repo["coverage"], config=repo["config"],
                 root=repo["root"], fixtures_dir=repo["fixtures"], groups_dir=repo["groups"], **kw)


FIFA_ITEMS = [
    item("cv1", "Spain v Cabo Verde | FIFA World Cup 2026 | Match Highlights", "2026-06-16T10:00:00Z"),
    item("pc2", "Post-match press conference | France v Senegal", "2026-06-16T22:00:00Z"),
    item("late2", "France v Senegal | Extended Highlights", "2026-06-26T10:00:00Z"),
    item("ar4", "Argentina 2-0 Algeria | Highlights", "2026-06-19T10:00:00Z"),
    item("other", "Spain v Uruguay | Highlights", "2026-06-20T10:00:00Z"),
]
FIFA_DETAILS = {"cv1": detail(), "late2": detail(), "ar4": detail({"allowed": ["US", "MX"]}),
                "pc2": detail(), "other": detail()}


# ── propose_alias / title helpers ─────────────────────────────────────────────


def test_alias_widens_to_the_similar_neighbour_and_articles():
    cv = hc.team_tokens("Cape Verde Islands", "", "")
    assert g.propose_alias("Spain v Cabo Verde | Highlights", "Cape Verde Islands", "", "",
                           ["cape verde islands", "cape verde"], hc.team_tokens("Spain", "", "")) == "cabo verde"
    assert cv  # tokens exist
    assert g.propose_alias("Victoire face au Mans ! | résumé", "Le Mans FC", "Le Mans", "",
                           ["le mans fc", "le mans"], ["lorient"]) == "au mans"


def test_alias_never_from_another_opponent_or_an_existing_token():
    assert g.propose_alias("Spain v Uruguay | Highlights", "Cape Verde Islands", "", "",
                           ["cape verde"], ["spain"]) is None
    assert g.propose_alias("Spain v Cape Verde | Highlights", "Cape Verde Islands", "", "",
                           ["cape verde"], ["spain"]) is None


def test_alias_refuses_a_word_another_team_has(monkeypatch):
    monkeypatch.setattr(g, "_team_word_index", lambda: {"madrid": {"Real Madrid CF", "Club Atlético de Madrid"}})
    assert g.propose_alias("Getafe v Madrid | Highlights", "Real Madrid CF", "", "",
                           ["real madrid"], ["getafe"]) is None


def test_allowlist_suggestion_spots_a_misspelt_highlight_word(monkeypatch):
    monkeypatch.setattr(g, "TITLE_ALLOWLIST", [t for t in hc.TITLE_ALLOWLIST if t != "higlights"])
    assert g.allowlist_suggestion("HIGLIGHTS - Austria v Turkey") == "higlights"
    assert g.allowlist_suggestion("Austria v Turkey | Full match") is None


def test_handle_guesses_and_channel_name_check():
    assert g.handle_guesses("AC Sparta Praha") == ["@spartapraha", "@spartaprahafc", "@acspartapraha"]
    assert g.handle_guesses("Celtic FC")[:2] == ["@celtic", "@celticfc"]


@pytest.mark.parametrize("team, first", [
    ("Jagiellonia Białystok", "@jagielloniabialystok"),
    ("Lillestrøm", "@lillestrom"),
    ("Beşiktaş JK", "@besiktasjk"),
    ("Ferencváros TC", "@ferencvarostc"),
    ("FK Đorđe", "@dorde"),
])
def test_handle_guesses_are_ascii(team, first):
    guesses = g.handle_guesses(team)
    assert guesses[0] == first
    assert all(h.isascii() for h in guesses)
    assert g.channel_names_team("AC Sparta Praha", "AC Sparta Praha")
    assert not g.channel_names_team("Sparkle TV", "AC Sparta Praha")


# ── targets ───────────────────────────────────────────────────────────────────


def test_targets_are_finished_matches_with_no_clip_playing_in_a_gap_country(repo):
    targets, cached = g.collect_targets(["US", "GB", "FR"], repo["coverage"], repo["root"],
                                        repo["fixtures"], repo["groups"])
    by = {t["fixture"]["match_id"]: t for t in targets}
    assert sorted(by) == [1, 2, 4]                       # 3 plays everywhere
    assert by[1]["countries"] == ["GB", "FR"]            # US is at 100%: never a target country
    assert by[2]["have"] == []                           # no clip at all
    assert cached == {"fox1", "fifa3", "fox4"}


# ── a full run ────────────────────────────────────────────────────────────────


def test_run_proposes_alias_and_window_and_counts_region_blocks(repo):
    client = FakeClient(pages={(PL_FIFA, ""): page(FIFA_ITEMS)}, details=FIFA_DETAILS)
    r = run(repo, client)
    assert not r["partial"] and r["units_used"] == 2       # one page + one videos.list
    props = {p["id"]: p for p in r["proposals"]}
    alias = props["alias:Cape Verde Islands:cabo verde"]
    assert alias["kind"] == "alias" and alias["recovers"] == {"GB": 1, "FR": 1}
    assert alias["evidence"][0]["video_id"] == "cv1" and alias["evidence"][0]["region"] == {}
    window = props[f"window:{PL_FIFA}"]
    assert window["max_days_late"] == 10 and window["recovers_total"] == 1
    # A press conference is rightly refused: no title-rule proposal for it.
    assert not [p for p in r["proposals"] if p["kind"] == "title_rule"]
    gaps = {g_["country"]: g_ for g_ in r["gaps"]}
    assert gaps["GB"]["uncovered"] == 3 and gaps["GB"]["recoverable"] == 2
    assert gaps["GB"]["region_blocked"] == 1             # Argentina's clip plays only in US/MX
    assert all(call[0] == PL_FIFA for call in client.page_calls)


def test_title_rule_proposal_for_a_highlight_title_the_blocklist_refuses(repo, monkeypatch):
    monkeypatch.setattr(hc, "TITLE_BLOCKLIST", hc.TITLE_BLOCKLIST + ["extended"])
    items = [item("ext2", "France 2-1 Senegal | Extended Highlights", "2026-06-17T10:00:00Z")]
    r = run(repo, FakeClient(pages={(PL_FIFA, ""): page(items)}, details={"ext2": detail()}))
    rule = next(p for p in r["proposals"] if p["kind"] == "title_rule")
    assert rule["id"] == "title:blocked:extended" and rule["recovers"] == {"GB": 1, "FR": 1}


def test_allowlist_misspelling_becomes_a_title_rule(repo, monkeypatch):
    allow = [t for t in hc.TITLE_ALLOWLIST if t != "higlights"]
    monkeypatch.setattr(hc, "TITLE_ALLOWLIST", allow)
    monkeypatch.setattr(g, "TITLE_ALLOWLIST", allow)
    # A broadcaster channel's uploads apply the allowlist (curated playlists skip it).
    repo["config"]["competition_playlists"] = {}
    repo["config"]["broadcaster_channels"] = {"World Cup": [
        {"label": "ITV", "channel_id": "UC" + "i" * 22, "required_terms": ["v"], "countries": ["GB"]}]}
    items = [item("itv2", "HIGLIGHTS - France v Senegal", "2026-06-16T22:00:00Z")]
    r = run(repo, FakeClient(pages={("UU" + "i" * 22, ""): page(items)}, details={"itv2": detail()}))
    rule = next(p for p in r["proposals"] if p["kind"] == "title_rule")
    assert rule["id"] == "title:allowlist:higlights"


def test_alternatives_only_matches_have_a_clip_or_are_past_the_fetch_window():
    t = lambda date, have: {"comp": "World Cup", "have": have, "fixture": {"date": date}}
    assert g.alternatives_only(t("2026-06-25", ["fox"]), NOW)        # has a clip: fetch keeps it
    assert not g.alternatives_only(t("2026-06-25", []), NOW)         # no clip, 5 days: fetch still searches
    assert g.alternatives_only(t("2026-06-16", []), NOW)             # 14 days: backfill / alternatives only


def test_pending_needs_a_title_the_alternatives_pass_would_take(repo):
    """Copa 2024: TSN's playlist mixes interviews that play everywhere with its
    Canada-only highlights. The curated-playlist gate takes any title, but the
    alternatives pass (the only one that fills a match that has a clip) refuses a
    broadcaster clip that doesn't read as highlights - so it isn't "Pending"."""
    interview = [item("int4", "Should Argentina be happy after beating Algeria?", "2026-06-19T10:00:00Z")]
    r = run(repo, FakeClient(pages={(PL_FIFA, ""): page(interview)}, details={"int4": detail()}))
    gaps = {g_["country"]: g_ for g_ in r["gaps"]}
    assert gaps["GB"]["pending"] == 0 and gaps["FR"]["pending"] == 0
    assert not [n for n in r["near_misses"] if n["video_id"] == "int4"]
    assert not [p for p in r["proposals"] if p["kind"] == "title_rule"]   # rightly refused

    highlights = [item("hl4", "Argentina 2-0 Algeria | Highlights", "2026-06-19T10:00:00Z")]
    r = run(repo, FakeClient(pages={(PL_FIFA, ""): page(highlights)}, details={"hl4": detail()}))
    gaps = {g_["country"]: g_ for g_ in r["gaps"]}
    assert gaps["GB"]["pending"] == 1 and gaps["FR"]["pending"] == 1


def test_a_scoreline_title_the_alternatives_pass_refuses_is_a_title_rule(repo):
    """RTÉ's Euro 2024 "Yamal makes history ... | Spain 2-1 France" names the score
    but no highlight word: refused by the alternatives pass, worth a rule review."""
    items = [item("rte4", "Messi makes history as Argentina beat Algeria | Argentina 2-0 Algeria",
                  "2026-06-19T10:00:00Z")]
    r = run(repo, FakeClient(pages={(PL_FIFA, ""): page(items)}, details={"rte4": detail()}))
    rule = next(p for p in r["proposals"] if p["kind"] == "title_rule")
    assert rule["id"] == f"title:allowlist:{PL_FIFA}" and rule["recovers"] == {"GB": 1, "FR": 1}
    assert {g_["country"]: g_ for g_ in r["gaps"]}["GB"]["pending"] == 0


def test_recent_match_without_a_clip_keeps_the_playlist_gate(repo):
    """Within the fetch's back-off window a match with no clip is still searched by
    the fetch, whose curated-playlist gate skips the allowlist: still Pending."""
    soon = datetime(2026, 6, 20, 9, 0, tzinfo=timezone.utc)
    items = [item("int2", "Should France be happy after beating Senegal?", "2026-06-16T22:00:00Z")]
    r = g.run(client=FakeClient(pages={(PL_FIFA, ""): page(items)}, details={"int2": detail()}),
              quota=ScanQuota(FakeTracker(), 150, 8000), now=soon, countries=["US", "GB", "FR"],
              coverage=repo["coverage"], config=repo["config"], root=repo["root"],
              fixtures_dir=repo["fixtures"], groups_dir=repo["groups"],
              rejections=set(), alias_rejections={})
    assert [n["class"] for n in r["near_misses"] if n["video_id"] == "int2"] == ["matchable"]
    assert {g_["country"]: g_ for g_ in r["gaps"]}["GB"]["pending"] == 1


def test_rejections_are_never_proposed_again(repo):
    client = FakeClient(pages={(PL_FIFA, ""): page(FIFA_ITEMS)}, details=FIFA_DETAILS)
    r = run(repo, client, rejections={f"window:{PL_FIFA}"},
            alias_rejections={"Cape Verde Islands": {"cabo verde"}})
    assert r["proposals"] == []


def test_budget_stop_marks_the_report_partial(repo):
    client = FakeClient(pages={(PL_FIFA, ""): page(FIFA_ITEMS)}, details=FIFA_DETAILS)
    r = run(repo, client, budget=3)        # 1 page would leave less than the details reserve
    assert r["partial"] and r["stop_reason"] == "scan_budget"
    assert client.page_calls == [] and r["units_used"] == 0


def test_shared_daily_cap_stops_the_run(repo):
    client = FakeClient(pages={(PL_FIFA, ""): page(FIFA_ITEMS)}, details=FIFA_DETAILS)
    r = g.run(client=client, quota=ScanQuota(FakeTracker(7999), 150, 8000), now=NOW,
              countries=["US", "GB", "FR"], coverage=repo["coverage"], config=repo["config"],
              root=repo["root"], fixtures_dir=repo["fixtures"], groups_dir=repo["groups"],
              rejections=set(), alias_rejections={})
    assert r["partial"] and r["stop_reason"] == "daily_quota" and client.page_calls == []


def test_near_misses_carry_forward_when_their_source_is_not_scanned(repo):
    first = run(repo, FakeClient(pages={(PL_FIFA, ""): page(FIFA_ITEMS)}, details=FIFA_DETAILS))
    again = run(repo, None, previous=first)               # no key: nothing scanned this time
    assert again["stop_reason"] == "no_api_key"
    assert {p["id"] for p in again["proposals"]} == {p["id"] for p in first["proposals"]}
    # Once the alias exists, the carried clip matches: no alias proposal any more.
    hc.TEAM_TITLE_ALIASES["Cape Verde Islands"].append("Cabo Verde")
    later = run(repo, None, previous=first)
    assert not [p for p in later["proposals"] if p["kind"] == "alias"]


def test_channel_probe_proposes_a_club_channel(tmp_path):
    tg = tmp_path / "tournament-groups"
    tg.mkdir()
    _mkparent(tg / "uel" / "2026.json").write_text(json.dumps({"season": 2026, "matches": [], "groupMatches": [
        {"match_id": 9, "utcDate": "2026-10-23T16:45:00Z", "group": "LEAGUE_PHASE", "matchday": 3,
         "status": "FINISHED", "homeTeam": {"name": "AC Sparta Praha", "tla": "SPA"},
         "awayTeam": {"name": "Celtic FC", "tla": "CEL"}, "score": {"fullTime": {"home": 2, "away": 1}}}]}),
        encoding="utf-8")
    (tmp_path / "highlights" / "uel" / "2026").mkdir(parents=True)
    coverage = {"competitions": {"uel": {"competition": "Europa League", "season": 2026, "matches": 0,
                                         "finished": 1, "playable": {"GB": 0}}}}
    config = {"competition_playlists": {}, "competition_channels": {}, "team_playlists": {},
              "broadcaster_channels": {}, "team_channels": {"Celtic FC": "UC" + "c" * 22}}
    client = FakeClient(
        pages={("UU" + "s" * 22, ""): page([item("sp9", "Sparta 2:1 Celtic | SESTŘIH", "2026-10-24T09:00:00Z")])},
        details={"sp9": detail()},
        handles={"@spartaprahafc": {"channel_id": SPARTA_CH, "title": "AC Sparta Praha",
                                    "handle": "@acspartapraha", "subscribers": 120000}})
    r = g.run(client=client, quota=ScanQuota(FakeTracker(), 150, 8000),
              now=datetime(2026, 11, 1, tzinfo=timezone.utc), countries=["GB"], coverage=coverage,
              config=config, root=tmp_path / "highlights", fixtures_dir=tmp_path / "fixtures",
              groups_dir=tg, rejections=set(), alias_rejections={})
    assert client.handle_calls == ["@spartapraha", "@spartaprahafc"]
    prop = next(p for p in r["proposals"] if p["kind"] == "channel")
    assert prop["id"] == f"channel:AC Sparta Praha:{SPARTA_CH}" and prop["recovers"] == {"GB": 1}
    assert r["probes"]["AC Sparta Praha"]["found"] == SPARTA_CH
    assert "Celtic FC" not in r["probes"]                  # it has a channel
    # Probed recently: not probed again.
    client2 = FakeClient()
    g.run(client=client2, quota=ScanQuota(FakeTracker(), 150, 8000),
          now=datetime(2026, 11, 2, tzinfo=timezone.utc), countries=["GB"], coverage=coverage,
          config=config, root=tmp_path / "highlights", fixtures_dir=tmp_path / "fixtures",
          groups_dir=tg, previous=r, rejections=set(), alias_rejections={})
    assert client2.handle_calls == []


def test_shared_tracker_records_gap_finder_units_without_writing_the_tracker(tmp_path, monkeypatch):
    import youtube_quota as yq
    path = tmp_path / "quota-tracker.json"
    body = json.dumps({"date": hc.youtube_quota_day(), "day_basis": hc.QUOTA_DAY_BASIS,
                       "units_used": 42, "last_updated": "2026-06-30T08:00:00Z"})
    path.write_text(body, encoding="utf-8")
    t = yq.QuotaTracker(job=g.QUOTA_JOB, tracker_path=path, run_path=tmp_path / "run.json")
    assert t.units_used == 42
    quota = ScanQuota(t, 150, g.DAILY_CEILING)
    quota.increment(g.DAILY_CEILING, method="channels.list")
    assert (t.units_used, t.job_units, quota.used) == (43, 1, 1)
    assert path.read_text(encoding="utf-8") == body          # tracked file untouched
    day = hc.youtube_quota_day()
    assert yq.load_run_days(tmp_path / "run.json") == {day: {"gap-finder": {"channels.list": 1}}}


def test_rejection_files_parse(tmp_path):
    p = tmp_path / "gap-rejections.json"
    p.write_text(json.dumps({"_comment": "x", "title:blocked:extended": {"rejected_at": "2026-12-04T00:00:00Z"}}),
                 encoding="utf-8")
    assert g.load_rejections(p) == {"title:blocked:extended"}
    a = tmp_path / "alias-rejections.json"
    a.write_text(json.dumps({"_comment": "x", "Eintracht Frankfurt": ["Eintracht"]}), encoding="utf-8")
    assert g.load_alias_rejections(a) == {"Eintracht Frankfurt": {"eintracht"}}
    assert g.load_rejections(tmp_path / "missing.json") == set()


# ── alternatives: an approval re-opens the matches it can fix ─────────────────


def test_admin_alias_approval_reopens_a_no_clip_match(tmp_path, monkeypatch):
    aliases = tmp_path / "team-aliases.json"
    aliases.write_text(json.dumps({"Le Mans FC": ["au Mans"],
                                   "_changed": {"Le Mans FC": "2026-12-05T10:00:00Z"}}), encoding="utf-8")
    monkeypatch.setattr(ha, "TEAM_ALIASES_JSON", aliases)
    now = datetime(2026, 12, 6, tzinfo=timezone.utc)
    rec = {"checks": 1, "last": "2026-12-01T00:00:00Z", "sources": "fp", "clubs": []}
    m = {"match_id": 1, "home_team": "FC Lorient", "away_team": "Le Mans FC", "date": "2026-11-01",
         "videos": [], "alternatives": dict(rec)}
    other = {**m, "away_team": "Stade Rennais FC 1901"}
    assert ha.due(m, now, "Ligue 1", "fp", [])
    assert not ha.due(other, now, "Ligue 1", "fp", [])
    m["alternatives"] = {**rec, "checks": 2, "last": "2026-12-05T12:00:00Z"}
    assert not ha.due(m, now, "Ligue 1", "fp", [])


def test_club_channel_added_reopens_a_no_clip_match():
    now = datetime(2026, 12, 6, tzinfo=timezone.utc)
    m = {"match_id": 1, "home_team": "AC Sparta Praha", "away_team": "Celtic FC", "date": "2026-10-23",
         "videos": [], "alternatives": {"checks": 1, "last": "2026-11-01T00:00:00Z", "sources": "fp",
                                        "clubs": ["UCcel"],
                                        "club_rules": ha.CLUB_TITLE_RULES_VERSION}}
    assert ha.due(m, now, "Europa League", "fp", ["UCcel", "UCspa"])
    assert not ha.due(m, now, "Europa League", "fp", ["UCcel"])


def test_alias_evidence_carries_the_dry_run(repo):
    """Each alias proposal's clip comes with what the matcher would check with the
    alias added - shown in the admin before approving."""
    r = run(repo, FakeClient(pages={(PL_FIFA, ""): page(FIFA_ITEMS)}, details=FIFA_DETAILS))
    alias = next(p for p in r["proposals"] if p["kind"] == "alias")
    v = alias["evidence"][0]["verified"]
    assert "Cape Verde Islands" in v["pairs_with"] and v["match_date"]
    assert v["both_teams"] and v["title_ok"] and v["in_window"] and v["score_ok"] and v["after_kickoff"]
    assert v["days_after"] is not None and v["days_after"] <= v["window"]
    # Only alias evidence carries it.
    window = next(p for p in r["proposals"] if p["kind"] == "date_window")
    assert all("verified" not in e for e in window["evidence"])


def test_no_source_countries_are_not_searched(repo):
    coverage = json.loads(json.dumps(repo["coverage"]))
    coverage["competitions"]["world-cup"]["excluded"] = ["GB"]
    targets, _ = g.collect_targets(["US", "GB", "FR"], coverage, repo["root"],
                                   repo["fixtures"], repo["groups"])
    assert all("GB" not in t["countries"] for t in targets)
    assert {t["fixture"]["match_id"] for t in targets} == {1, 2, 4}   # FR still searched
