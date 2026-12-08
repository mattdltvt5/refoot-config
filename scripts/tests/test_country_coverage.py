"""countries.json + reports/country-coverage.json (Web Admin Countries tab;
the app offers only status "live")."""
import json
from datetime import datetime, timezone
from pathlib import Path

import country_coverage as cc
import highlights_common as hc

ROOT = Path(cc.__file__).resolve().parents[1]


def _write(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj), encoding="utf-8")


def test_repo_countries_json_is_valid():
    raw = json.loads((ROOT / "countries.json").read_text(encoding="utf-8"))
    codes = [c["code"] for c in raw["countries"]]
    assert len(codes) == len(set(codes))
    assert "UK" not in codes
    for c in raw["countries"]:
        assert len(c["code"]) == 2 and c["code"].isupper() and c["name"]
        assert c["status"] in cc.STATUSES, c
    # Any country can be switched off in the Web Admin; the app needs one live
    # (with none it keeps its built-in US/GB/IE list).
    assert any(c["status"] == "live" for c in raw["countries"])


def test_launch_countries_are_the_live_and_testing_ones():
    """The alternatives pass and the rights registry work on LAUNCH_COUNTRIES,
    read from countries.json: whatever is live or being tested."""
    worked_on = [c["code"] for c in cc.load_countries() if c["status"] in ("live", "testing")]
    assert hc.load_launch_countries() == worked_on


def test_load_launch_countries_falls_back(tmp_path):
    p = tmp_path / "countries.json"
    assert hc.load_launch_countries(p) == ["US", "GB", "CA", "IE", "ES"]      # missing
    p.write_text("{not json", encoding="utf-8")
    assert hc.load_launch_countries(p) == ["US", "GB", "CA", "IE", "ES"]      # malformed
    _write(p, {"countries": [{"code": "fr", "status": "testing"}, {"code": "US", "status": "live"},
                             {"code": "DE", "status": "hidden"}, {"code": "FR", "status": "live"},
                             {"code": "XYZ", "status": "live"}]})
    assert hc.load_launch_countries(p) == ["FR", "US"]                         # order kept, dupes dropped
    _write(p, {"countries": [{"code": "DE", "status": "hidden"}]})
    assert hc.load_launch_countries(p) == ["US", "GB", "CA", "IE", "ES"]      # none worked on


def test_load_countries_drops_bad_entries(tmp_path):
    p = tmp_path / "countries.json"
    _write(p, {"countries": [{"code": "us", "name": "United States", "status": "live"},
                             {"code": "XYZ", "status": "live"}, {"code": "FR", "status": "maybe"},
                             {"code": "DE", "status": "hidden"}]})
    assert [(c["code"], c["status"]) for c in cc.load_countries(p)] == [("US", "live"), ("DE", "hidden")]


def _cache(tmp_path):
    hl = tmp_path / "highlights"
    _write(hl / "serie-a" / "2025" / "gameweek-1.json", {"matches": [
        {"match_id": 9, "videos": [{"video_id": "old", "region": {"allowed": []}}]}]})   # older season: ignored
    _write(hl / "serie-a" / "2026" / "gameweek-1.json", {"matches": [
        {"match_id": 1, "videos": [{"video_id": "a", "region": {"allowed": ["US"]}}]},
        {"match_id": 2, "videos": [{"video_id": "b", "region": {"allowed": ["US"]}},
                                   {"video_id": "c", "region": {"blocked": ["IT"]}}]},
        {"match_id": 3, "videos": [{"video_id": "d"}]},                                   # no region: everywhere
        {"match_id": 4, "videos": []},                                                    # no highlight: not counted
    ]})
    return hl


def test_build_counts_matches_with_a_playable_clip(tmp_path):
    body = cc.build(["US", "GB", "IT"], _cache(tmp_path))
    sa = body["competitions"]["serie-a"]
    assert (sa["season"], sa["matches"]) == (2026, 3)
    assert sa["playable"] == {"US": 3, "GB": 2, "IT": 1}
    assert body["matches"] == 3 and body["playable"] == {"US": 3, "GB": 2, "IT": 1}


def test_build_counts_finished_matches_without_a_clip(tmp_path):
    hl = _cache(tmp_path)
    fx = tmp_path / "fixtures"
    _write(fx / "serie-a" / "2026.json", {"fixtures": [
        {"match_id": i, "status": "FINISHED"} for i in (1, 2, 3, 4, 6)] + [
        {"match_id": 7, "status": "TIMED"}]})
    body = cc.build(["US", "GB"], hl, fx, tmp_path / "tournament-groups")
    sa = body["competitions"]["serie-a"]
    assert (sa["matches"], sa["finished"]) == (3, 5)          # 4 and 6 played, no clip
    assert body["finished"] == 5 and body["playable"] == {"US": 3, "GB": 2}
    # No fixture data: no "finished" for that competition, the total uses matches.
    body = cc.build(["US"], hl, tmp_path / "none", tmp_path / "none")
    assert "finished" not in body["competitions"]["serie-a"] and body["finished"] == 3


def test_admin_divides_by_finished():
    admin = (ROOT / "admin.html").read_text(encoding="utf-8")
    assert "comps[s].finished || comps[s].matches" in admin
    # All: finished_by_country (no_source pairs left out), older reports finished.
    assert "rep.finished || rep.matches || 0" in admin and "finished_by_country" in admin


def test_write_report_only_when_numbers_change(tmp_path):
    hl = _cache(tmp_path)
    countries = tmp_path / "countries.json"
    _write(countries, {"countries": [{"code": "US", "name": "US", "status": "live"},
                                     {"code": "GB", "name": "GB", "status": "live"}]})
    report_dir = tmp_path / "reports" / "country-coverage"
    report = report_dir / "2026.json"   # November 2026 -> the 2026 season
    t1 = datetime(2026, 11, 23, 12, tzinfo=timezone.utc)
    assert cc.write_report(countries, hl, report_dir, t1) is True
    first = json.loads(report.read_text(encoding="utf-8"))
    assert first["generated_at"] == "2026-11-23T12:00:00Z"
    assert cc.write_report(countries, hl, report_dir, datetime(2026, 11, 23, 13, tzinfo=timezone.utc)) is False
    assert json.loads(report.read_text(encoding="utf-8"))["generated_at"] == "2026-11-23T12:00:00Z"
    _write(hl / "serie-a" / "2026" / "gameweek-2.json", {"matches": [{"match_id": 5, "videos": [{"video_id": "e"}]}]})
    assert cc.write_report(countries, hl, report_dir, t1) is True
    # Per-season only: the retired flat report is never written.
    assert not (tmp_path / "reports" / "country-coverage.json").exists()


def test_fetch_run_writes_the_report_and_workflow_commits_it():
    src = (ROOT / "scripts" / "fetch_highlights.py").read_text(encoding="utf-8")
    assert "write_country_coverage()" in src
    wf = (ROOT / ".github" / "workflows" / "fetch-highlights.yml").read_text(encoding="utf-8")
    assert "git add reports/country-coverage/" in wf
    # The retired flat report is unstaged once the pipeline deletes it.
    assert "git rm -q --cached --ignore-unmatch reports/country-coverage.json" in wf


def test_admin_countries_tab_wired():
    admin = (ROOT / "admin.html").read_text(encoding="utf-8")
    assert 'id="tab-countries"' in admin and 'id="panel-countries"' in admin
    assert "const COUNTRIES_FILE        = 'countries.json';" in admin
    assert "loadCountries()," in admin      # one of loadAll()'s initial section loads
    assert "withSpin(e.currentTarget, loadCountries)" in admin
    assert "ghWriteJson(COUNTRIES_FILE" in admin


def _copa_rows(n):
    """Rebuilt Copa America 2024 rows: no utcDate (as tournament-groups/copa-america.json)."""
    return [{"match_id": i, "status": "FINISHED", "group": "GROUP_A",
             "homeTeam": {"name": "A"}, "awayTeam": {"name": "B"}} for i in range(1, n + 1)]


def test_undated_tournament_rows_count_when_the_file_names_its_season(tmp_path):
    """Copa America's rebuilt rows carry no utcDate: the per-season file name
    is the edition, so they all count and a match with no clip at all
    (Ecuador-Venezuela) stays in every country's denominator."""
    tg = tmp_path / "tournament-groups"
    _write(tg / "copa-america" / "2024.json", {"slug": "copa-america", "groupMatches": _copa_rows(3)})
    assert cc.finished_ids("copa-america", 2024, tmp_path / "fixtures", tg) == {"1", "2", "3"}
    assert cc.finished_ids("copa-america", 2028, tmp_path / "fixtures", tg) is None


def test_committed_copa_file_counts_all_32_matches():
    ids = cc.finished_ids("copa-america", 2024)
    assert ids is not None and len(ids) == 32
    assert "1146302" in ids                      # Ecuador-Venezuela: no clip anywhere


# ── rights registry no_source: n/a, left out of All ───────────────────────────


def _no_source(tmp_path, pairs, season=2026):
    rights = tmp_path / "rights"
    _write(rights / f"{season}.json", {"season": season, "entries": [], "no_source": [
        {"competition": slug, "country": c, "checked": "2026-12-04", "notes": "none found"}
        for slug, c in pairs]})
    return rights


def test_no_source_pairs_are_excluded_from_the_country_totals(tmp_path):
    hl = _cache(tmp_path)
    _write(hl / "laliga" / "2026" / "gameweek-1.json", {"matches": [
        {"match_id": 21, "videos": [{"video_id": "x", "region": {"allowed": ["US", "GB"]}}]},
        {"match_id": 22, "videos": [{"video_id": "y", "region": {"allowed": ["US"]}}]}]})
    rights = _no_source(tmp_path, [("laliga", "GB")])
    body = cc.build(["US", "GB", "IT"], hl, tmp_path / "none", tmp_path / "none", rights)
    la, sa = body["competitions"]["laliga"], body["competitions"]["serie-a"]
    assert la["excluded"] == ["GB"] and "excluded" not in sa
    assert la["playable"] == {"US": 2, "GB": 1, "IT": 0}         # per competition: unchanged
    assert body["finished"] == 5                                  # every competition
    assert body["finished_by_country"] == {"US": 5, "GB": 3, "IT": 5}
    assert body["playable"] == {"US": 5, "GB": 2, "IT": 1}        # GB's La Liga clip not counted


def test_no_source_reads_the_competitions_own_season(tmp_path):
    hl = _cache(tmp_path)
    body = cc.build(["GB"], hl, tmp_path / "none", tmp_path / "none",
                    _no_source(tmp_path, [("serie-a", "GB")], season=2025))
    assert "excluded" not in body["competitions"]["serie-a"]     # Serie A shows 2026


def test_no_source_loader_skips_malformed_items(tmp_path):
    import rights_registry as rr
    _write(tmp_path / "2024.json", {"season": 2024, "entries": [], "no_source": [
        {"competition": "copa-america", "country": "gb", "checked": "2026-12-04", "notes": "n"},
        {"competition": "copa-america", "country": "UK", "notes": "n"},
        {"country": "FR"}, "junk"]})
    assert rr.no_source_pairs(2024, tmp_path) == {("copa-america", "GB"): "n"}
    assert rr.no_source_pairs(2030, tmp_path) == {}


def test_repo_marks_copa_without_a_source_where_the_registry_found_none():
    import rights_registry as rr
    pairs = rr.no_source_pairs(2024)
    assert {("copa-america", c) for c in ("GB", "IE", "ES", "FR")} <= set(pairs)
    assert ("copa-america", "CA") not in pairs and ("copa-america", "US") not in pairs
    # Every marked pair has a rejected registry entry for the same pair.
    rejected = {(e["competition"], e["country"]) for e in rr.load_registry(2024)
                if e["status"] == "rejected"}
    assert set(pairs) <= rejected
