"""Per-season file layout ({type}/{slug}/{season}.json), now the only one.

The flat tournament-groups/{slug}.json, home-index/{YYYY-MM}.json,
home-index/index.json and reports/country-coverage.json are retired: nothing
writes or reads them, and sync_tournaments deletes any left in the tree.
Covers:
  * season keys at the 1 August boundary (leagues, UCL/UEL, home-index months)
    and tournament-year keys (World Cup / Euro / Copa);
  * the per-season-only writes of sync_tournaments, build_home_index and
    country_coverage, and the retired-file cleanup;
  * the Web Admin's read of this season's report, then last season's.
No network: every input is a local fixture written into tmp_path.
"""
import json
import re
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import pytest

import build_home_index as bhi
import country_coverage as cc
import season_paths as sp
import season_utils
import sync_tournaments as st

ROOT = Path(sp.__file__).resolve().parents[1]
UTC = timezone.utc


def _write(path: Path, obj) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def _read(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _strip(d):
    return {k: v for k, v in d.items() if k != "generated_at"}


# ── Season keys ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("month,season", [
    ("2026-07", 2025), ("2026-08", 2026), ("2026-12", 2026), ("2027-01", 2026),
    ("2027-07", 2026), ("2027-08", 2027), ("2024-06", 2023),
])
def test_league_season_of_month_rolls_over_on_1_august(month, season):
    assert sp.league_season_of_month(month) == season


def test_month_rule_matches_current_season_either_side_of_the_boundary():
    last_july = datetime(2026, 7, 31, 23, 59, 59, tzinfo=UTC)
    first_aug = datetime(2026, 8, 1, 0, 0, 0, tzinfo=UTC)
    assert season_utils.current_season(last_july) == sp.league_season_of_month("2026-07") == 2025
    assert season_utils.current_season(first_aug) == sp.league_season_of_month("2026-08") == 2026


def _matches(*dates):
    return [{"id": i, "utcDate": d} for i, d in enumerate(dates)]


def test_world_cup_is_keyed_by_tournament_year_not_league_season():
    wc = {"slug": "world-cup", "matches": _matches("2026-07-19T19:00:00Z"),
          "groupMatches": _matches("2026-06-11T19:00:00Z", "2026-06-27T19:00:00Z")}
    # June/July 2026 is league season 2025, but the World Cup is 2026.
    assert sp.league_season_of_month("2026-06") == 2025
    assert sp.tournament_season("world-cup", wc) == 2026


def test_euro_without_season_field_is_keyed_2024():
    euro = {"slug": "euro-cup", "groupMatches": _matches("2024-06-14T19:00:00Z"),
            "matches": _matches("2024-07-14T19:00:00Z")}
    assert sp.tournament_season("euro-cup", euro) == 2024


def test_payload_season_field_wins():
    # UCL carries FD's league season; its 2027 knockouts stay in 2026.
    ucl = {"slug": "ucl", "season": 2026,
           "matches": _matches("2026-09-16T19:00:00Z", "2027-05-29T19:00:00Z")}
    assert sp.tournament_season("ucl", ucl) == 2026
    # Copa's payload has the year and no dates at all.
    assert sp.tournament_season("copa-america", {"season": 2024, "matches": [{"id": 1}]}) == 2024


def test_league_season_slug_without_season_uses_first_kickoff_season():
    assert sp.tournament_season("ucl", {"matches": _matches("2026-09-16T19:00:00Z")}) == 2026
    assert sp.tournament_season("ucl", {"matches": _matches("2026-07-08T19:00:00Z",
                                                            "2027-03-01T19:00:00Z")}) == 2025


def test_unknown_season_is_none():
    assert sp.tournament_season("world-cup", {"matches": [{"id": 1}]}) is None
    assert sp.tournament_season("world-cup", {"season": True}) is None


def test_paths_follow_type_slug_season_layout(tmp_path):
    assert sp.tournament_groups_path(tmp_path, "world-cup", 2026) == \
        tmp_path / "tournament-groups" / "world-cup" / "2026.json"
    assert sp.home_index_month_path(tmp_path, "2026-07") == tmp_path / "home-index" / "2025" / "2026-07.json"
    assert sp.home_index_month_path(tmp_path, "2026-08") == tmp_path / "home-index" / "2026" / "2026-08.json"
    assert sp.home_index_manifest_path(tmp_path, 2026) == tmp_path / "home-index" / "2026" / "index.json"
    assert sp.country_coverage_path(tmp_path, 2026) == tmp_path / "reports" / "country-coverage" / "2026.json"
    assert cc.report_path(2026, tmp_path / "reports" / "country-coverage") == \
        sp.country_coverage_path(tmp_path, 2026)


def test_season_keys_agree_with_the_rights_registry_layout():
    # rights/{season}.json is keyed by the same league season (admin + scan).
    seasons = [p for p in (ROOT / "rights").glob("*.json") if p.stem.isdigit()]
    assert seasons
    for p in seasons:
        assert _read(p)["season"] == int(p.stem)
    admin = (ROOT / "admin.html").read_text(encoding="utf-8")
    assert "d.getUTCMonth() >= 7 ? d.getUTCFullYear() : d.getUTCFullYear() - 1" in admin


# ── sync_tournaments: tournament-groups/{slug}/{season}.json only ──────────────


def _wc(generated="2026-07-20T00:00:00Z", score=1):
    return {"generated_at": generated, "slug": "world-cup", "standings": [],
            "matches": [{"id": 9, "stage": "FINAL", "utcDate": "2026-07-19T19:00:00Z",
                         "status": "FINISHED", "status_normalized": "finished",
                         "score": {"fullTime": {"home": score, "away": 0}}}],
            "groupMatches": [{"match_id": 1, "utcDate": "2026-06-11T19:00:00Z",
                              "status": "FINISHED", "status_normalized": "finished"}]}


def test_world_cup_is_written_under_its_tournament_year_only(tmp_path):
    dst = st.write_tournament("world-cup", _wc(), str(tmp_path))
    assert Path(dst) == tmp_path / "tournament-groups" / "world-cup" / "2026.json"
    assert _read(Path(dst)) == _wc()
    assert not (tmp_path / "tournament-groups" / "world-cup.json").exists()


def test_every_write_lands_in_the_current_file_including_generated_at(tmp_path):
    # The app's 7-day freshness gate reads generated_at on the current
    # season's file, so a timestamp-only refresh must reach it.
    st.write_tournament("world-cup", _wc(), str(tmp_path))
    st.write_tournament("world-cup", _wc(generated="2026-07-21T00:00:00Z"), str(tmp_path))
    current = st.current_path("world-cup", str(tmp_path))
    assert _read(current)["generated_at"] == "2026-07-21T00:00:00Z"


def test_ucl_keeps_its_league_season(tmp_path):
    ucl = {"generated_at": "x", "slug": "ucl", "season": 2026,
           "matches": _matches("2027-05-29T19:00:00Z")}
    assert Path(st.write_tournament("ucl", ucl, str(tmp_path))) == \
        tmp_path / "tournament-groups" / "ucl" / "2026.json"


def test_main_leaves_unfetched_per_season_files_alone_and_drops_flat_ones(tmp_path, monkeypatch):
    tg = tmp_path / "tournament-groups"
    kept = {
        "world-cup/2026.json": _wc(),
        "euro-cup/2024.json": {"slug": "euro-cup", "groupMatches": _matches("2024-06-14T19:00:00Z")},
        "copa-america/2024.json": {"slug": "copa-america", "season": 2024, "matches": [{"id": 1}]},
    }
    for rel, obj in kept.items():
        _write(tg / rel, obj)
    for flat in ("world-cup.json", "euro-cup.json", "copa-america.json"):
        _write(tg / flat, {"stale": True})
    raw = {rel: (tg / rel).read_bytes() for rel in kept}
    monkeypatch.setattr(st, "tournament_providers", lambda api_key: [])  # nothing fetched
    monkeypatch.setattr(st, "graft_video_ids", lambda out_dir=".": None)
    st.main("unused-key", str(tmp_path))
    assert not list(tg.glob("*.json"))
    assert {rel: (tg / rel).read_bytes() for rel in kept} == raw


def test_current_file_is_the_newest_season_and_ignores_flat_files(tmp_path):
    tg = tmp_path / "tournament-groups"
    assert sp.current_tournament_file(tg, "ucl") is None
    _write(tg / "ucl.json", {"season": 2027})              # retired: never read
    _write(tg / "ucl" / "2025.json", {"season": 2025})
    _write(tg / "ucl" / "2026.json", {"season": 2026})
    _write(tg / "ucl" / "notes.json", {})                  # not a season
    assert sp.current_tournament_file(tg, "ucl") == tg / "ucl" / "2026.json"
    assert sp.tournament_slugs(tg) == ["ucl"]


def test_remove_retired_flat_files_keeps_every_per_season_file(tmp_path):
    flats = [tmp_path / "tournament-groups" / "ucl.json",
             tmp_path / "home-index" / "2026-08.json",
             tmp_path / "home-index" / "index.json",
             tmp_path / "reports" / "country-coverage.json"]
    keep = [tmp_path / "tournament-groups" / "ucl" / "2026.json",
            tmp_path / "home-index" / "2026" / "2026-08.json",
            tmp_path / "home-index" / "2026" / "index.json",
            tmp_path / "reports" / "country-coverage" / "2026.json",
            tmp_path / "reports" / "other.json"]
    for p in flats + keep:
        _write(p, {})
    assert sorted(sp.remove_retired_flat_files(tmp_path)) == sorted(flats)
    assert all(not p.exists() for p in flats)
    assert all(p.exists() for p in keep)
    assert sp.remove_retired_flat_files(tmp_path) == []   # idempotent


# ── build_home_index: home-index/{season}/... only ─────────────────────────────


def _manifest(months):
    return {"generated_at": "2026-08-02T00:00:00Z", "current_season": 2026,
            "months": sorted(months), "competitions": [{"slug": "ucl", "name": "UCL"}]}


def _month_payload(month, gen="2026-08-02T00:00:00Z"):
    return {"generated_at": gen, "month": month,
            "dates": {f"{month}-15": {"ucl": [{"match_id": 1}]}}}


def test_home_index_writes_per_season_across_the_august_boundary(tmp_path, monkeypatch):
    home = tmp_path / "home-index"
    monkeypatch.setattr(bhi, "HOME_INDEX_DIR", home)
    months = {m: _month_payload(m)["dates"] for m in ("2026-06", "2026-07", "2026-08")}
    manifest = _manifest(months)
    bhi.write_home_index(months, manifest)

    assert not list(home.glob("*.json"))          # no flat months or manifest
    assert _read(home / "2025" / "2026-06.json") == _month_payload("2026-06")
    assert _read(home / "2025" / "2026-07.json") == _month_payload("2026-07")
    assert _read(home / "2026" / "2026-08.json") == _month_payload("2026-08")
    assert _read(home / "2025" / "index.json") == {**manifest, "months": ["2026-06", "2026-07"]}
    assert _read(home / "2026" / "index.json") == {**manifest, "months": ["2026-08"]}


def test_home_index_prunes_stale_per_season_files(tmp_path, monkeypatch):
    home = tmp_path / "home-index"
    monkeypatch.setattr(bhi, "HOME_INDEX_DIR", home)
    months = {m: _month_payload(m)["dates"] for m in ("2026-07", "2026-08")}
    bhi.write_home_index(months, _manifest(months))
    only_aug = {"2026-08": months["2026-08"]}
    bhi.write_home_index(only_aug, _manifest(only_aug))
    assert not (home / "2025" / "2026-07.json").exists()
    assert not (home / "2025" / "index.json").exists()
    assert (home / "2026" / "2026-08.json").exists()


def test_home_index_rerun_is_diff_free(tmp_path, monkeypatch):
    home = tmp_path / "home-index"
    monkeypatch.setattr(bhi, "HOME_INDEX_DIR", home)
    months = {"2026-08": _month_payload("2026-08")["dates"]}
    bhi.write_home_index(months, _manifest(months))
    snap = {p: p.read_bytes() for p in home.rglob("*.json")}
    later = {**_manifest(months), "generated_at": "2026-08-03T00:00:00Z"}
    bhi.write_home_index(months, later)
    assert {p: p.read_bytes() for p in home.rglob("*.json")} == snap


def test_season_manifest_lists_tournament_archives_by_year(tmp_path, monkeypatch):
    tg = tmp_path / "tournament-groups"
    _write(tg / "world-cup" / "2026.json", {})
    _write(tg / "ucl" / "2025.json", {})
    _write(tg / "ucl" / "2026.json", {})
    assert bhi._years_by_slug(tg) == {"ucl": [2026, 2025], "world-cup": [2026]}


# ── country_coverage: reports/country-coverage/{season}.json only ──────────────


def _coverage_inputs(tmp_path):
    countries = _write(tmp_path / "countries.json",
                       {"countries": [{"code": "US", "name": "US", "status": "live"}]})
    hl = tmp_path / "highlights"
    hl.mkdir()
    return countries, hl, tmp_path / "reports" / "country-coverage"


def test_coverage_writes_the_season_report_only(tmp_path):
    countries, hl, report_dir = _coverage_inputs(tmp_path)
    t = datetime(2026, 11, 23, 12, tzinfo=UTC)
    assert cc.write_report(countries, hl, report_dir, t) is True
    assert _read(report_dir / "2026.json")["generated_at"] == "2026-11-23T12:00:00Z"
    assert not (tmp_path / "reports" / "country-coverage.json").exists()
    assert cc.latest_report_path(report_dir) == report_dir / "2026.json"


def test_coverage_season_key_rolls_over_on_1_august(tmp_path):
    countries, hl, report_dir = _coverage_inputs(tmp_path)
    assert cc.write_report(countries, hl, report_dir, datetime(2026, 7, 31, 23, 59, tzinfo=UTC))
    assert (report_dir / "2025.json").exists()
    # Same numbers on 1 August: the new season has no report yet, so it is written.
    assert cc.write_report(countries, hl, report_dir, datetime(2026, 8, 1, 0, 5, tzinfo=UTC)) is True
    assert _strip(_read(report_dir / "2026.json")) == _strip(_read(report_dir / "2025.json"))
    assert cc.write_report(countries, hl, report_dir, datetime(2026, 8, 1, 1, 0, tzinfo=UTC)) is False


def test_fetch_workflow_commits_per_season_files_and_drops_the_flat_report():
    wf = (ROOT / ".github" / "workflows" / "fetch-highlights.yml").read_text(encoding="utf-8")
    assert "if [ -d reports/country-coverage ]; then git add reports/country-coverage/; fi" in wf
    assert "git rm -q --cached --ignore-unmatch reports/country-coverage.json" in wf
    # tournament-groups/ and home-index/ are added whole, so the season
    # folders and the flat files' deletions are both staged.
    assert re.search(r"git add highlights/ tournament-groups/ .*home-index/", wf)


def test_migration_script_is_gone():
    assert not (ROOT / "scripts" / "migrate_per_season_files.py").exists()


# ── Web Admin: this season, then the last one ──────────────────────────────────

ADMIN = (ROOT / "admin.html").read_text(encoding="utf-8")


def _js_function(name: str) -> str:
    start = ADMIN.index(f"function {name}(")
    i = ADMIN.index("{", start)
    depth = 0
    while True:
        depth += ADMIN[i] == "{"
        depth -= ADMIN[i] == "}"
        i += 1
        if depth == 0:
            prefix = "async " if ADMIN[start - 6:start] == "async " else ""
            return prefix + ADMIN[start:i]


def test_admin_reads_this_seasons_report_then_last_seasons():
    body = _js_function("loadCountries")
    assert re.search(r"fetchFirstOk\(\[base \+ countryReportSeasonFile\(season\) \+ bust,\s*"
                     r"base \+ countryReportSeasonFile\(season - 1\) \+ bust\]\)", body)
    assert "const season = leagueSeasonOf(new Date());" in body
    assert "COUNTRY_REPORT_FILE" not in ADMIN
    assert "'reports/country-coverage.json'" not in ADMIN   # no fetch of the flat file


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_admin_fallback_and_season_values():
    script = "\n".join(_js_function(n) for n in
                       ("countryReportSeasonFile", "leagueSeasonOf", "fetchFirstOk")) + """
const seen = [];
const fake = (status) => async (url) => { seen.push(url); return { ok: status[url] === 200, url }; };
(async () => {
  const both = await fetchFirstOk(['a', 'b'], fake({ a: 200, b: 200 }));
  const fallback = await fetchFirstOk(['a', 'b'], fake({ a: 404, b: 200 }));
  const none = await fetchFirstOk(['a', 'b'], fake({}));
  const thrown = await fetchFirstOk(['a', 'b'], async (u) => { if (u === 'a') throw new Error('x'); return { ok: true, url: u }; });
  console.log(JSON.stringify({
    both: both.url, fallback: fallback.url, none: none.ok, thrown: thrown.url, seen,
    jul: leagueSeasonOf(new Date(Date.UTC(2026, 6, 31, 23, 59))),
    aug: leagueSeasonOf(new Date(Date.UTC(2026, 7, 1, 0, 0))),
    file: countryReportSeasonFile(2026),
  }));
})();
"""
    out = json.loads(subprocess.run(["node", "-e", script], capture_output=True, text=True,
                                    check=True).stdout)
    assert out["both"] == "a"            # this season wins, last season not fetched
    assert out["fallback"] == "b"        # no report yet (1 August) -> last season's
    assert out["none"] is False
    assert out["thrown"] == "b"
    assert out["seen"][:3] == ["a", "a", "b"]
    assert (out["jul"], out["aug"]) == (2025, 2026)
    assert out["file"] == "reports/country-coverage/2026.json"
