"""status_normalized: one app-facing state per fixture, from the provider's
ORIGINAL code, worked out before sanitize_status (whose output is unchanged).

2026-12-09 audit: every football-data SCHEDULED fixture sits at a 00:00 UTC
placeholder (time_tbc); TheSportsDB ABD / INT were published only as SUSPENDED;
Rayo v Athletic (564698) is CANCELLED with a leftover 0-0; Nantes v Toulouse
(542704) is AWARDED 0-0.
"""
import logging

import pytest

import fixture_providers as fp
from fixture_providers import (
    FootballDataProvider,
    STATUS_NORMALIZED_VALUES,
    normalize_status,
    sanitize_status,
    stamp_all,
    stamp_status_normalized,
    tsdb_status,
    tsdb_status_normalized,
)
from highlights_common import PROVIDER_APISPORTS, PROVIDER_FOOTBALLDATA, PROVIDER_THESPORTSDB
from sync_tournaments import build_group_matches, build_tournament_data

FD_TABLE = {
    "SCHEDULED": "time_tbc", "TIMED": "not_started",
    "IN_PLAY": "live", "PAUSED": "live", "LIVE": "live",
    "FINISHED": "finished", "SUSPENDED": "suspended", "POSTPONED": "postponed",
    "CANCELLED": "cancelled", "AWARDED": "awarded",
}
APISPORTS_TABLE = {
    "TBD": "time_tbc", "NS": "not_started",
    "1H": "live", "HT": "live", "2H": "live", "ET": "live", "BT": "live", "P": "live",
    "LIVE": "live", "INT": "interrupted",
    "FT": "finished", "AET": "finished", "PEN": "finished",
    "SUSP": "suspended", "PST": "postponed", "CANC": "cancelled", "ABD": "abandoned",
    "AWD": "awarded", "WO": "awarded",
}
TSDB_TABLE = {
    **APISPORTS_TABLE,
    "": "not_started", "Not Started": "not_started", "Time to be defined": "time_tbc",
    "AP": "finished", "Match Finished": "finished",
    "Postponed": "postponed", "Cancelled": "cancelled", "Abandoned": "abandoned",
}


@pytest.fixture(autouse=True)
def _fresh_unknown_log():
    fp._unknown_logged.clear()
    yield
    fp._unknown_logged.clear()


@pytest.mark.parametrize("code,want", sorted(FD_TABLE.items()))
def test_football_data_codes(code, want):
    assert normalize_status(PROVIDER_FOOTBALLDATA, code) == want


@pytest.mark.parametrize("code,want", sorted(APISPORTS_TABLE.items()))
def test_apisports_codes(code, want):
    assert normalize_status(PROVIDER_APISPORTS, code) == want


@pytest.mark.parametrize("code,want", sorted(TSDB_TABLE.items()))
def test_thesportsdb_codes(code, want):
    assert normalize_status(PROVIDER_THESPORTSDB, code) == want


def test_extra_time_and_shootout_stay_unset():
    # Never seen in the cache; the app keeps its existing handling (not live).
    assert normalize_status(PROVIDER_FOOTBALLDATA, "EXTRA_TIME") is None
    assert normalize_status(PROVIDER_FOOTBALLDATA, "PENALTY_SHOOTOUT") is None


def test_every_value_is_in_the_vocabulary():
    for table in (FD_TABLE, APISPORTS_TABLE, TSDB_TABLE):
        assert set(table.values()) <= STATUS_NORMALIZED_VALUES
    assert "unknown" in STATUS_NORMALIZED_VALUES
    assert "delayed" not in STATUS_NORMALIZED_VALUES


@pytest.mark.parametrize("provider,code", [
    (PROVIDER_FOOTBALLDATA, "2026-10-10 12:00:00Z"),
    (PROVIDER_FOOTBALLDATA, "finished"),
    (PROVIDER_FOOTBALLDATA, ""),
    (PROVIDER_FOOTBALLDATA, None),
    (PROVIDER_APISPORTS, "XYZ"),
    (PROVIDER_THESPORTSDB, "Delayed"),
])
def test_unrecognized_codes_are_unknown(provider, code):
    assert normalize_status(provider, code) == "unknown"


def test_unknown_is_logged_once_per_run(caplog):
    with caplog.at_level(logging.WARNING):
        for _ in range(3):
            normalize_status(PROVIDER_FOOTBALLDATA, "WEIRD")
        normalize_status(PROVIDER_FOOTBALLDATA, "ODD")
    lines = [r.getMessage() for r in caplog.records if "status_normalized" in r.getMessage()]
    assert len(lines) == 2
    assert sum("WEIRD" in m for m in lines) == 1


def test_tsdb_event_reads_str_status_and_postponed_flag():
    assert tsdb_status_normalized({"strStatus": "ABD"}) == "abandoned"
    assert tsdb_status_normalized({"strStatus": "INT"}) == "interrupted"
    assert tsdb_status_normalized({"strStatus": "NS", "strPostponed": "yes"}) == "postponed"
    assert tsdb_status_normalized({"strStatus": None}) == "not_started"
    # `status` is unchanged: both still read SUSPENDED.
    assert tsdb_status({"strStatus": "ABD"}) == "SUSPENDED"
    assert tsdb_status({"strStatus": "INT"}) == "SUSPENDED"


def _fd(status, mid, home=0, away=0, matchday=9, utc="2026-12-09T19:00:00Z"):
    return {
        "id": mid, "matchday": matchday, "utcDate": utc, "status": status,
        "homeTeam": {"id": 1, "name": "A"}, "awayTeam": {"id": 2, "name": "B"},
        "score": {"fullTime": {"home": home, "away": away}},
    }


def test_football_data_artifact_writes_both_fields():
    rows = FootballDataProvider("test-key")._normalize_artifact([
        _fd("CANCELLED", 564698),
        _fd("AWARDED", 542704),
        _fd("SCHEDULED", 1, None, None, utc="2027-05-23T00:00:00Z"),
        _fd("2026-10-10 12:00:00Z", 2),
    ], "Primera Division", 2026)
    by_id = {r["match_id"]: r for r in rows}
    assert by_id[564698]["status"] == "CANCELLED"
    assert by_id[564698]["status_normalized"] == "cancelled"
    assert by_id[542704]["status_normalized"] == "awarded"
    assert by_id[1]["status_normalized"] == "time_tbc"
    # sanitize_status still publishes the unreadable one as SCHEDULED...
    assert by_id[2]["status"] == "SCHEDULED"
    assert by_id[2]["score"]["fullTime"] == {"home": None, "away": None} \
        or by_id[2]["score"].get("fullTime") is None
    # ...but status_normalized keeps the truth.
    assert by_id[2]["status_normalized"] == "unknown"


def test_sanitize_status_is_unchanged():
    assert sanitize_status("SUSPENDED", {"home": 1, "away": 0}) == ("SUSPENDED", {"home": 1, "away": 0})
    assert sanitize_status("bogus", {"home": 1, "away": 0}) == ("SCHEDULED", {"home": None, "away": None})


def test_tournament_group_and_knockout_rows():
    payload = {"matches": [
        {**_fd("SUSPENDED", 10, 1, 1, matchday=3), "stage": "LEAGUE_STAGE", "group": None},
        # TheSportsDB-built match: its own value wins over SUSPENDED.
        {**_fd("SUSPENDED", 11, 2, 0, matchday=3), "stage": "LEAGUE_STAGE", "group": None,
         "status_normalized": "abandoned"},
        {**_fd("POSTPONED", 12, None, None, matchday=None), "stage": "LAST_16"},
    ]}
    gm = {m["match_id"]: m for m in build_group_matches(payload)}
    assert gm[10]["status_normalized"] == "suspended"
    assert gm[11]["status"] == "SUSPENDED"
    assert gm[11]["status_normalized"] == "abandoned"
    data = build_tournament_data("uel", {"standings": []}, payload)
    ko = data["matches"][0]
    assert ko["status"] == "POSTPONED" and ko["status_normalized"] == "postponed"


def test_stamp_keeps_a_value_that_fits_and_fixes_one_that_does_not():
    keep = [
        {"status": "SUSPENDED", "status_normalized": "abandoned"},
        {"status": "SUSPENDED", "status_normalized": "interrupted"},
        {"status": "SCHEDULED", "status_normalized": "unknown"},
        {"status": "TIMED", "status_normalized": "not_started"},
    ]
    before = [dict(r) for r in keep]
    stamp_all(keep)
    assert keep == before
    # A suspended match the results ledger re-asserted FINISHED follows the status.
    r = stamp_status_normalized({"status": "FINISHED", "status_normalized": "suspended"})
    assert r["status_normalized"] == "finished"
    # Abandoned, later awarded.
    r = stamp_status_normalized({"status": "AWARDED", "status_normalized": "abandoned"})
    assert r["status_normalized"] == "awarded"
    # A record from before the field existed.
    assert stamp_status_normalized({"status": "POSTPONED"})["status_normalized"] == "postponed"


def test_stamp_copa_vocabulary():
    assert stamp_status_normalized({"status": "FINISHED"}, PROVIDER_APISPORTS)["status_normalized"] == "finished"
    assert stamp_status_normalized({"status": "NS"}, PROVIDER_APISPORTS)["status_normalized"] == "not_started"
    assert stamp_status_normalized({"status": ""}, PROVIDER_APISPORTS)["status_normalized"] is None


def test_backfill_reads_tsdb_str_status_and_leaves_status_alone(tmp_path):
    import json
    from backfill_status_normalized import backfill
    from fixture_providers import TSDB_ID_OFFSET
    (tmp_path / "fixtures" / "laliga").mkdir(parents=True)
    (tmp_path / "tournament-groups" / "uel").mkdir(parents=True)
    (tmp_path / "highlights").mkdir()
    fx = {"fixtures": [
        {"match_id": 564698, "status": "CANCELLED", "score": {"fullTime": {"home": 0, "away": 0}}},
        {"match_id": 1, "status": "SCHEDULED", "score": {"fullTime": {"home": None, "away": None}}},
    ]}
    (tmp_path / "fixtures" / "laliga" / "2026.json").write_text(json.dumps(fx, indent=2) + "\n")
    tg = {"matches": [], "groupMatches": [
        {"match_id": TSDB_ID_OFFSET + 7, "status": "SUSPENDED"},
        {"match_id": TSDB_ID_OFFSET + 8, "status": "SUSPENDED"},
        {"match_id": TSDB_ID_OFFSET + 9, "status": "FINISHED"},
    ]}
    (tmp_path / "tournament-groups" / "uel.json").write_text(json.dumps(tg, indent=2) + "\n")
    rounds = {"4481": {"2026": {"1": {"events": [
        {"idEvent": "7", "strStatus": "ABD"}, {"idEvent": "8", "strStatus": "INT"},
    ]}}}}
    (tmp_path / "highlights" / "thesportsdb-rounds.json").write_text(json.dumps(rounds))
    report = backfill(tmp_path)
    assert sum(report.values()) == 5
    out = json.loads((tmp_path / "fixtures" / "laliga" / "2026.json").read_text())
    assert [r["status_normalized"] for r in out["fixtures"]] == ["cancelled", "time_tbc"]
    assert out["fixtures"][0]["status"] == "CANCELLED"
    assert out["fixtures"][0]["score"]["fullTime"] == {"home": 0, "away": 0}
    uel = json.loads((tmp_path / "tournament-groups" / "uel.json").read_text())
    assert [(r["status"], r["status_normalized"]) for r in uel["groupMatches"]] == [
        ("SUSPENDED", "abandoned"), ("SUSPENDED", "interrupted"), ("FINISHED", "finished")]
    # Idempotent.
    assert sum(backfill(tmp_path).values()) == 0


def test_summary_rows_carry_status_normalized(tmp_path, monkeypatch):
    import json
    import highlights_common as hc
    (tmp_path / "fixtures" / "ligue-1").mkdir(parents=True)
    (tmp_path / "fixtures" / "ligue-1" / "2025.json").write_text(json.dumps({"fixtures": [
        {"match_id": 542704, "status": "AWARDED", "status_normalized": "awarded"},
        {"match_id": 2, "status": "FINISHED"},
    ]}))
    monkeypatch.setattr(hc, "FIXTURES_DIR", tmp_path / "fixtures")
    monkeypatch.setattr(hc, "REPO_ROOT", tmp_path)
    assert hc._status_normalized_map("ligue-1", 2025) == {542704: "awarded"}


def test_admin_labels_cover_every_value():
    import pathlib
    import re
    html = (pathlib.Path(__file__).resolve().parents[2] / "admin.html").read_text(encoding="utf-8")
    block = re.search(r"const STATUS_NORMALIZED_LABELS = \{(.*?)\};", html, re.S).group(1)
    assert set(re.findall(r"(\w+):", block)) == set(STATUS_NORMALIZED_VALUES)


def test_tsdb_suspended_keeps_the_score_when_play_stopped():
    from fixture_providers import tsdb_score
    for raw in ("ABD", "INT", "SUSP"):
        ev = {"strStatus": raw, "intHomeScore": "2", "intAwayScore": "0"}
        s = tsdb_score(ev, tsdb_status(ev))
        assert s["fullTime"] == {"home": 2, "away": 0}, raw
        assert s["winner"] is None, raw          # not a result
