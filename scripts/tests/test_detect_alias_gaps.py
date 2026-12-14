"""Unit tests for the alias-gap detector's pure decision logic.

No network, no API key — imports detect_alias_gaps (import-safe: its runnable
body is under main()).
"""
from detect_alias_gaps import (
    is_alias_miss, propose_alias, unique_alias, to_fix_tournament, TOURNAMENTS,
)


# ── tournament coverage (UCL/Euro/WC/Copa) ────────────────────────────────────

def test_tournaments_include_ucl():
    assert TOURNAMENTS.get("ucl") == "Champions League"


def test_tournaments_include_uel():
    assert TOURNAMENTS.get("uel") == "Europa League"


def test_tournament_names_match_competition_slug_map():
    # Each slug must map to the competition name the matcher and sources.json use.
    from highlights_common import COMPETITION_SLUG_MAP
    for slug, comp in TOURNAMENTS.items():
        assert COMPETITION_SLUG_MAP.get(comp) == slug


def test_to_fix_tournament_shape():
    m = {
        "match_id": 575332, "utcDate": "2026-09-09T19:00:00Z", "matchday": 1,
        "homeTeam": {"id": 524, "name": "Paris Saint-Germain FC", "tla": "PSG"},
        "awayTeam": {"id": 7509, "name": "ŠK Slovan Bratislava", "tla": "SBA"},
    }
    fix = to_fix_tournament(m)
    assert fix["match_id"] == 575332
    assert fix["home_team"] == "Paris Saint-Germain FC" and fix["home_tla"] == "PSG"
    assert fix["away_team"] == "ŠK Slovan Bratislava" and fix["away_tla"] == "SBA"
    assert fix["home_short"] == "" and fix["away_short"] == ""   # no shortName in tournament data
    assert fix["date"] == "2026-09-09" and fix["matchday"] == 1


# ── is_alias_miss: only a pure cross-match team miss counts ───────────────────

def test_is_alias_miss_true_for_pure_cross_match():
    assert is_alias_miss(["cross-match-guard:away-missing (need one of ['ipswich town'])"])


def test_is_alias_miss_false_when_any_other_reason():
    # date-window rejection means it wasn't purely a token miss
    assert not is_alias_miss([
        "cross-match-guard:away-missing (...)",
        "outside-date-window (2026-09-07)",
    ])


def test_is_alias_miss_false_for_empty():
    assert not is_alias_miss([])


# ── propose_alias: only a word-subsequence of the official name ───────────────

def test_propose_alias_extracts_official_short_form():
    alias, is_multi = propose_alias(
        "Ipswich Town FC", "A Bruno Hat-Trick! | Man Utd 5-2 Ipswich | Highlights",
        current_tokens={"ipswich town fc", "ipswich town"})
    assert alias == "ipswich" and is_multi is False


def test_propose_alias_skips_already_covered_token():
    # If 'ipswich' is already a token (Layer 1), nothing new is proposed.
    alias, _ = propose_alias(
        "Ipswich Town FC", "Man Utd 5-2 Ipswich | Highlights",
        current_tokens={"ipswich town fc", "ipswich town", "ipswich"})
    assert alias is None


def test_propose_alias_refuses_nickname_not_in_official_name():
    # 'Tractor Boys' is not part of the FD name → cannot be proposed.
    alias, _ = propose_alias(
        "Ipswich Town FC", "COME ON, TRACTOR BOYS! Town win",
        current_tokens={"ipswich town fc", "ipswich town"})
    assert alias is None


# ── unique_alias: the collision gate ──────────────────────────────────────────

def test_unique_alias_accepts_unique_word():
    assert unique_alias("ipswich", "Ipswich Town FC")


def test_unique_alias_rejects_shared_word():
    # 'manchester' belongs to City + United → not safe as a bare alias.
    assert not unique_alias("manchester", "Manchester United FC")


# ── admin rejections (alias-rejections.json) ─────────────────────────────────

import detect_alias_gaps as dag  # noqa: E402

def test_load_rejections_normalises_and_ignores_non_lists(tmp_path):
    p = tmp_path / "alias-rejections.json"
    p.write_text('{"_comment": "x", "1. FC Union Berlin": ["1. FC", " 1. fc "], '
                 '"Eintracht Frankfurt": ["eintracht"]}', encoding="utf-8")
    rej = dag.load_rejections(p)
    assert rej == {"1. FC Union Berlin": {"1. fc"}, "Eintracht Frankfurt": {"eintracht"}}
    assert dag.is_rejected(rej, "1. FC Union Berlin", "1. Fc")
    assert not dag.is_rejected(rej, "1. FC Union Berlin", "union")
    assert not dag.is_rejected(rej, "FC Augsburg", "1. fc")


def test_load_rejections_missing_or_broken_is_empty(tmp_path):
    assert dag.load_rejections(tmp_path / "nope.json") == {}
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    assert dag.load_rejections(bad) == {}


def test_loaders_skip_the_changed_map(tmp_path):
    import json
    import gap_finder
    f = tmp_path / "alias-rejections.json"
    f.write_text(json.dumps({
        "_comment": "x",
        "1. FC K\u00f6ln": ["1. fc"],
        "_changed": {"1. FC K\u00f6ln": "2026-12-13T15:01:45Z"},
    }), encoding="utf-8")
    want = {"1. FC K\u00f6ln": {"1. fc"}}
    assert dag.load_rejections(f) == want
    assert gap_finder.load_alias_rejections(f) == want


def test_repo_rejections_file_is_valid_and_main_uses_it():
    import json
    from pathlib import Path
    from datetime import datetime
    raw = json.loads((Path(dag.__file__).resolve().parents[1] / "alias-rejections.json").read_text(encoding="utf-8"))
    assert "_comment" in raw
    # Every team key holds its rejected short forms; the underscore keys are
    # metadata the loaders skip (they read list values only).
    assert all(isinstance(v, list) for k, v in raw.items() if not k.startswith("_"))
    assert set(k for k in raw if k.startswith("_")) <= {"_comment", "_changed"}
    # _changed: team -> when the admin last rejected one of its aliases (ISO UTC),
    # written by admin.html rejectAlias for the Completed view (2026-12-13).
    changed = raw.get("_changed", {})
    assert isinstance(changed, dict)
    for team, when in changed.items():
        assert isinstance(team, str) and not team.startswith("_")
        assert isinstance(when, str)
        datetime.fromisoformat(when.replace("Z", "+00:00"))
    # The loader never takes metadata for a team.
    assert not any(k.startswith("_") for k in dag.load_rejections())
    src = Path(dag.__file__).read_text(encoding="utf-8")
    assert "rejections = load_rejections()" in src
    assert "is_rejected(rejections, fd_name, alias)" in src


def test_admin_has_reject_wired_to_the_rejections_file():
    from pathlib import Path
    admin = (Path(dag.__file__).resolve().parents[1] / "admin.html").read_text(encoding="utf-8")
    assert "const ALIAS_REJECT_FILE   = 'alias-rejections.json';" in admin
    assert "rejectAlias(team, row.alias, card, rej)" in admin
    assert "if (aliasRejected(team, row.alias)) return;" in admin


def test_admin_reads_decision_files_fresh_not_from_the_cdn():
    """raw.githubusercontent.com can serve a copy up to ~5 min old, so a
    just-rejected alias reappeared on reload. Decision files go through
    readConfigJson (GitHub contents API when signed in), and this session's
    decisions are merged into every reload."""
    from pathlib import Path
    admin = (Path(dag.__file__).resolve().parents[1] / "admin.html").read_text(encoding="utf-8")
    assert "async function readConfigJson(path)" in admin
    for f in ("ALIAS_OVERRIDE_FILE", "ALIAS_REJECT_FILE", "COUNTRIES_FILE"):
        assert f"readConfigJson({f})" in admin, f
        assert f"fetch(base + {f}" not in admin, f
    assert "mergeLists(lists(rejRaw), aliasSessionRejected)" in admin
    assert "mergeLists(lists(ovrRaw), aliasSessionApproved)" in admin


# ── schema_version 2: structured evidence (video id, title, date, channel) ──

def test_evidence_record_from_debug_record():
    rec = {"title": "Union Berlin 2-1 Mainz | Highlights", "reason": "cross-match-guard:home-missing",
           "published": "2026-11-29T18:04:11Z", "channel": "Bundesliga", "channel_id": "UCxyz"}
    assert dag.evidence_record("abc123", rec) == {
        "video_id": "abc123", "title": "Union Berlin 2-1 Mainz | Highlights",
        "published": "2026-11-29", "channel": "Bundesliga", "channel_id": "UCxyz"}


def test_evidence_record_missing_fields_are_empty_not_looked_up():
    # Older debug records (or items without owner info) give empty strings;
    # nothing is fetched to fill them in.
    assert dag.evidence_record("v1", {"title": "T"}) == {
        "video_id": "v1", "title": "T", "published": "", "channel": "", "channel_id": ""}


def test_evidence_sorted_newest_first_then_id():
    evs = [{"video_id": "b", "published": "2026-11-01"}, {"video_id": "a", "published": "2026-11-20"},
           {"video_id": "c", "published": "2026-11-20"}]
    assert [e["video_id"] for e in dag.evidence_sorted(evs)] == ["c", "a", "b"]


def test_evidence_line_for_the_report():
    ev = {"video_id": "v1", "title": "T", "published": "2026-11-29", "channel": "Bundesliga"}
    assert dag.evidence_line(ev) == "v1 | T (Bundesliga · 2026-11-29)"
    assert dag.evidence_line({"video_id": "v1", "title": "T"}) == "v1 | T"


def test_payload_declares_schema_version_2():
    from pathlib import Path
    assert dag.SCHEMA_VERSION == 2
    src = Path(dag.__file__).read_text(encoding="utf-8")
    assert '"schema_version": SCHEMA_VERSION,' in src


def test_search_playlist_debug_records_carry_date_and_channel():
    """The playlist item already holds publishedAt + its owner channel; the
    debug record keeps them so the detector needs no extra API call."""
    from unittest.mock import MagicMock, patch
    import highlights_common as H

    class _Quota:
        def increment(self, cap):
            pass

    fix = {"match_id": 1, "date": "2026-11-29", "kickoff": "2026-11-29T14:30:00Z",
           "home_team": "1. FC Union Berlin", "home_short": "Union Berlin", "home_tla": "FCU",
           "away_team": "1. FSV Mainz 05", "away_short": "Mainz", "away_tla": "M05"}
    item = {"snippet": {"title": "Totally unrelated upload", "publishedAt": "2026-11-29T18:04:11Z",
                        "resourceId": {"videoId": "vid1"},
                        "videoOwnerChannelTitle": "Bundesliga", "videoOwnerChannelId": "UCbl"}}
    resp = MagicMock(status_code=200, ok=True)
    resp.json.return_value = {"items": [item], "nextPageToken": None}
    sink: list = []
    with patch("highlights_common.requests.get", return_value=resp):
        H.search_playlist("PLx", "key", fix, "Bundesliga", _Quota(), 10**6, debug_sink=sink)
    assert sink, "expected a debug record for the rejected item"
    r = sink[0]
    assert (r["published"], r["channel"], r["channel_id"]) == ("2026-11-29T18:04:11Z", "Bundesliga", "UCbl")


def test_admin_reads_v1_and_v2_evidence():
    import re, shutil, subprocess
    from pathlib import Path
    import pytest
    admin = (Path(dag.__file__).resolve().parents[1] / "admin.html").read_text(encoding="utf-8")
    assert "(row.evidence || []).map(aliasEvidence)" in admin
    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed")
    fn = re.search(r"function aliasEvidence\(ev\) \{[\s\S]*?\n\}", admin).group(0)
    js = fn + """
const a = aliasEvidence('vid1 | Union Berlin | Highlights');
const b = aliasEvidence({video_id: 'vid2', title: 'T', published: '2026-11-29', channel: 'Bundesliga'});
console.log(JSON.stringify([a, b]));"""
    out = subprocess.run([node, "-e", js], capture_output=True, text=True, check=True).stdout
    import json
    a, b = json.loads(out)
    assert a == {"video_id": "vid1", "title": "Union Berlin | Highlights", "published": "", "channel": ""}
    assert b == {"video_id": "vid2", "title": "T", "published": "2026-11-29", "channel": "Bundesliga"}


def test_alias_card_shows_videos_with_the_shared_block():
    """Alias Gaps cards show up to 3 videos with the Gap finder's video block
    (thumbnail + title + meta), then '+N more'."""
    from pathlib import Path
    admin = (Path(dag.__file__).resolve().parents[1] / "admin.html").read_text(encoding="utf-8")
    assert "function videoBlock(ev, meta)" in admin
    assert "const ALIAS_VIDEOS_SHOWN = 3;" in admin
    assert "card.appendChild(videoBlock(ev, meta).box);" in admin
    assert "const { box, body } = videoBlock(ev," in admin   # Gap finder builds on the same block
    assert "'+' + more + ' more video'" in admin
