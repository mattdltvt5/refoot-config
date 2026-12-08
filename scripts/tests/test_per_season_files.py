"""Per-season file layout ({type}/{slug}/{season}.json) and its dual-writes.

Every writer of a flat derived cache now also writes the per-season copy, and
the flat (deprecated) path keeps exactly the content it always had: the Flutter
app and the Web Admin read it until they switch. Covers:
  * season keys at the 1 August boundary (leagues, UCL/UEL, home-index months)
    and tournament-year keys (World Cup / Euro / Copa);
  * the dual-writes of sync_tournaments, build_home_index and country_coverage;
  * the one-off migration script (on a temp tree, never the repo);
  * the Web Admin's per-season read with its flat fallback.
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
import migrate_per_season_files as mig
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
    assert cc.season_report_path(tmp_path / "reports" / "country-coverage.json", 2026) == \
        sp.country_coverage_path(tmp_path, 2026)


def test_season_keys_agree_with_the_rights_registry_layout():
    # rights/{season}.json is keyed by the same league season (admin + scan).
    seasons = [p for p in (ROOT / "rights").glob("*.json") if p.stem.isdigit()]
    assert seasons
    for p in seasons:
        assert _read(p)["season"] == int(p.stem)
    admin = (ROOT / "admin.html").read_text(encoding="utf-8")
    assert "d.getUTCMonth() >= 7 ? d.getUTCFullYear() : d.getUTCFullYear() - 1" in admin


# ── sync_tournaments: tournament-groups/{slug}/{season}.json ───────────────────


def _wc(generated="2026-07-20T00:00:00Z", score=1):
    return {"generated_at": generated, "slug": "world-cup", "standings": [],
            "matches": [{"id": 9, "stage": "FINAL", "utcDate": "2026-07-19T19:00:00Z",
                         "score": {"fullTime": {"home": score, "away": 0}}}],
            "groupMatches": [{"match_id": 1, "utcDate": "2026-06-11T19:00:00Z"}]}


def test_archive_dual_writes_world_cup_under_its_tournament_year(tmp_path):
    flat = _write(tmp_path / "tournament-groups" / "world-cup.json", _wc())
    before = flat.read_bytes()
    dst = st.archive_season("world-cup", str(tmp_path))
    assert Path(dst) == tmp_path / "tournament-groups" / "world-cup" / "2026.json"
    assert flat.read_bytes() == before          # old path untouched
    assert _read(Path(dst)) == _read(flat)      # identical content


def test_archive_follows_every_change_including_generated_at(tmp_path):
    flat = tmp_path / "tournament-groups" / "world-cup.json"
    _write(flat, _wc())
    st.archive_season("world-cup", str(tmp_path))
    assert st.archive_season("world-cup", str(tmp_path)) is None  # nothing changed
    # A timestamp-only change is copied too: the app's 7-day freshness gate
    # reads generated_at on the current season's file.
    _write(flat, _wc(generated="2026-07-21T00:00:00Z"))
    dst = Path(st.archive_season("world-cup", str(tmp_path)))
    assert dst.read_bytes() == flat.read_bytes()
    _write(flat, _wc(generated="2026-07-22T00:00:00Z", score=2))
    assert Path(st.archive_season("world-cup", str(tmp_path))).read_bytes() == flat.read_bytes()


def test_archive_ucl_keeps_its_league_season(tmp_path):
    ucl = {"generated_at": "x", "slug": "ucl", "season": 2026,
           "matches": _matches("2027-05-29T19:00:00Z")}
    _write(tmp_path / "tournament-groups" / "ucl.json", ucl)
    assert Path(st.archive_season("ucl", str(tmp_path))) == \
        tmp_path / "tournament-groups" / "ucl" / "2026.json"


def test_main_dual_writes_every_flat_file_even_unfetched_ones(tmp_path, monkeypatch):
    tg = tmp_path / "tournament-groups"
    _write(tg / "world-cup.json", _wc())
    _write(tg / "euro-cup.json", {"slug": "euro-cup", "groupMatches": _matches("2024-06-14T19:00:00Z")})
    _write(tg / "copa-america.json", {"slug": "copa-america", "season": 2024, "matches": [{"id": 1}]})
    flats = {p.name: p.read_bytes() for p in tg.glob("*.json")}
    monkeypatch.setattr(st, "tournament_providers", lambda api_key: [])  # nothing fetched
    monkeypatch.setattr(st, "graft_video_ids", lambda out_dir=".": None)
    st.main("unused-key", str(tmp_path))
    assert {p.relative_to(tg).as_posix() for p in tg.rglob("*/*.json")} == {
        "world-cup/2026.json", "euro-cup/2024.json", "copa-america/2024.json"}
    for name, raw in flats.items():
        assert (tg / name).read_bytes() == raw
        slug = name[:-5]
        (archived,) = (tg / slug).glob("*.json")
        assert _read(archived) == json.loads(raw)


def test_graft_still_reads_only_the_flat_files(tmp_path):
    # The graft rewrites the flat files; the per-season copy is refreshed after
    # it (step 3), so a per-season folder must never be mistaken for a slug.
    assert st.archive_slugs(str(tmp_path)) == []
    _write(tmp_path / "tournament-groups" / "ucl.json", {"season": 2026})
    _write(tmp_path / "tournament-groups" / "ucl" / "2025.json", {"season": 2025})
    assert st.archive_slugs(str(tmp_path)) == ["ucl"]


# ── build_home_index: home-index/{season}/... ──────────────────────────────────


def _manifest(months):
    return {"generated_at": "2026-08-02T00:00:00Z", "current_season": 2026,
            "months": sorted(months), "competitions": [{"slug": "ucl", "name": "UCL"}]}


def _month_payload(month, gen="2026-08-02T00:00:00Z"):
    return {"generated_at": gen, "month": month,
            "dates": {f"{month}-15": {"ucl": [{"match_id": 1}]}}}


def test_home_index_dual_writes_across_the_august_boundary(tmp_path, monkeypatch):
    home = tmp_path / "home-index"
    monkeypatch.setattr(bhi, "HOME_INDEX_DIR", home)
    months = {m: _month_payload(m)["dates"] for m in ("2026-06", "2026-07", "2026-08")}
    manifest = _manifest(months)
    bhi.write_home_index(months, manifest)

    # Flat (deprecated) files: exactly what they always were.
    assert _read(home / "index.json") == manifest
    for m in months:
        assert _read(home / f"{m}.json") == _month_payload(m)
    # Per-season copies: identical month files under their league season.
    assert _read(home / "2025" / "2026-07.json") == _read(home / "2026-07.json")
    assert _read(home / "2025" / "2026-06.json") == _read(home / "2026-06.json")
    assert _read(home / "2026" / "2026-08.json") == _read(home / "2026-08.json")
    assert _read(home / "2025" / "index.json") == {**manifest, "months": ["2026-06", "2026-07"]}
    assert _read(home / "2026" / "index.json") == {**manifest, "months": ["2026-08"]}


def test_home_index_prunes_stale_per_season_files(tmp_path, monkeypatch):
    home = tmp_path / "home-index"
    monkeypatch.setattr(bhi, "HOME_INDEX_DIR", home)
    months = {m: _month_payload(m)["dates"] for m in ("2026-07", "2026-08")}
    bhi.write_home_index(months, _manifest(months))
    only_aug = {"2026-08": months["2026-08"]}
    bhi.write_home_index(only_aug, _manifest(only_aug))
    assert not (home / "2026-07.json").exists()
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


def test_home_index_copies_take_the_flat_files_stamp(tmp_path, monkeypatch):
    # An unchanged flat file keeps its old generated_at; a per-season copy
    # written later (first run after the switch) must equal it byte for byte.
    home = tmp_path / "home-index"
    monkeypatch.setattr(bhi, "HOME_INDEX_DIR", home)
    months = {"2026-07": _month_payload("2026-07")["dates"]}
    bhi.write_home_index(months, _manifest(months))
    shutil.rmtree(home / "2025")
    later = {**_manifest(months), "generated_at": "2026-12-08T00:00:00Z"}
    bhi.write_home_index(months, later)
    assert (home / "2025" / "2026-07.json").read_bytes() == (home / "2026-07.json").read_bytes()
    assert _read(home / "2025" / "index.json")["generated_at"] == _read(home / "index.json")["generated_at"]


def test_season_manifest_lists_new_tournament_archives_by_year(tmp_path, monkeypatch):
    tg = tmp_path / "tournament-groups"
    _write(tg / "world-cup" / "2026.json", {})
    _write(tg / "ucl" / "2025.json", {})
    _write(tg / "ucl" / "2026.json", {})
    assert bhi._years_by_slug(tg) == {"ucl": [2026, 2025], "world-cup": [2026]}


# ── country_coverage: reports/country-coverage/{season}.json ───────────────────


def _coverage_inputs(tmp_path):
    countries = _write(tmp_path / "countries.json",
                       {"countries": [{"code": "US", "name": "US", "status": "live"}]})
    hl = tmp_path / "highlights"
    hl.mkdir()
    return countries, hl, tmp_path / "reports" / "country-coverage.json"


def test_coverage_dual_writes_an_identical_per_season_copy(tmp_path):
    countries, hl, report = _coverage_inputs(tmp_path)
    t = datetime(2026, 11, 23, 12, tzinfo=UTC)
    assert cc.write_report(countries, hl, report, t) is True
    copy = tmp_path / "reports" / "country-coverage" / "2026.json"
    assert _read(copy) == _read(report)
    assert _read(report)["generated_at"] == "2026-11-23T12:00:00Z"


def test_coverage_season_key_rolls_over_on_1_august(tmp_path):
    countries, hl, report = _coverage_inputs(tmp_path)
    cc.write_report(countries, hl, report, datetime(2026, 7, 31, 23, 59, tzinfo=UTC))
    flat = report.read_bytes()
    assert (tmp_path / "reports" / "country-coverage" / "2025.json").exists()
    # Same numbers on 1 August: the flat file is not rewritten (False), but the
    # new season's copy is created, identical to it.
    assert cc.write_report(countries, hl, report, datetime(2026, 8, 1, 0, 5, tzinfo=UTC)) is False
    assert report.read_bytes() == flat
    assert _read(tmp_path / "reports" / "country-coverage" / "2026.json") == json.loads(flat)


def test_fetch_workflow_commits_the_per_season_report():
    wf = (ROOT / ".github" / "workflows" / "fetch-highlights.yml").read_text(encoding="utf-8")
    assert "reports/country-coverage.json" in wf
    assert "if [ -d reports/country-coverage ]; then git add reports/country-coverage/; fi" in wf
    # tournament-groups/ and home-index/ are added whole, so their season
    # folders are committed with them.
    assert re.search(r"git add highlights/ tournament-groups/ .*home-index/", wf)


# ── One-off migration (temp tree only) ─────────────────────────────────────────


def _repo_tree(tmp_path):
    root = tmp_path / "repo"
    _write(root / "tournament-groups" / "world-cup.json", _wc())
    _write(root / "tournament-groups" / "ucl.json", {"slug": "ucl", "season": 2026, "matches": []})
    _write(root / "tournament-groups" / "ucl" / "2026.json", {"slug": "ucl", "season": 2026, "matches": []})
    for m in ("2026-07", "2026-08"):
        _write(root / "home-index" / f"{m}.json", _month_payload(m))
    _write(root / "home-index" / "index.json", _manifest(["2026-07", "2026-08"]))
    _write(root / "reports" / "country-coverage.json", {"generated_at": "g", "matches": 3})
    return root


def test_migration_dry_run_writes_nothing(tmp_path, capsys):
    root = _repo_tree(tmp_path)
    before = sorted(p.relative_to(root) for p in root.rglob("*"))
    assert mig.main(["--root", str(root)]) == 0
    out = capsys.readouterr().out
    assert "would copy tournament-groups/world-cup.json -> tournament-groups/world-cup/2026.json" in out
    assert "ucl/2026.json" not in out  # already up to date
    assert sorted(p.relative_to(root) for p in root.rglob("*")) == before


def test_migration_apply_copies_bytes_and_is_idempotent(tmp_path, capsys):
    root = _repo_tree(tmp_path)
    flats = {p: p.read_bytes() for p in root.glob("*/*.json")}
    now = datetime(2026, 12, 8, tzinfo=UTC)
    mig.apply(mig.plan(root, now))
    for p, raw in flats.items():
        assert p.read_bytes() == raw  # flat files never touched
    assert (root / "tournament-groups" / "world-cup" / "2026.json").read_bytes() == \
        flats[root / "tournament-groups" / "world-cup.json"]
    assert (root / "home-index" / "2025" / "2026-07.json").read_bytes() == \
        flats[root / "home-index" / "2026-07.json"]
    assert _read(root / "home-index" / "2025" / "index.json")["months"] == ["2026-07"]
    assert _read(root / "home-index" / "2026" / "index.json")["months"] == ["2026-08"]
    assert _read(root / "reports" / "country-coverage" / "2026.json") == {"generated_at": "g", "matches": 3}
    assert mig.plan(root, now) == []


def test_migration_matches_what_the_writers_produce(tmp_path, monkeypatch):
    # Seeding with the script, then running the writer, changes nothing.
    root = _repo_tree(tmp_path)
    mig.apply(mig.plan(root, datetime(2026, 12, 8, tzinfo=UTC)))
    snap = {p: p.read_bytes() for p in root.rglob("*.json")}
    assert st.archive_season("world-cup", str(root)) is None
    monkeypatch.setattr(bhi, "HOME_INDEX_DIR", root / "home-index")
    months = {m: _month_payload(m)["dates"] for m in ("2026-07", "2026-08")}
    bhi.write_home_index(months, _manifest(months))
    assert {p: p.read_bytes() for p in root.rglob("*.json")} == snap


# ── Web Admin: per-season first, flat fallback ─────────────────────────────────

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


def test_admin_reads_per_season_report_before_the_flat_one():
    body = _js_function("loadCountries")
    assert re.search(r"fetchFirstOk\(\[base \+ countryReportSeasonFile\(season\) \+ bust,\s*"
                     r"base \+ COUNTRY_REPORT_FILE \+ bust\]\)", body)
    assert "const season = leagueSeasonOf(new Date());" in body
    assert "const COUNTRY_REPORT_FILE   = 'reports/country-coverage.json';" in ADMIN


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
    assert out["both"] == "a"            # per-season wins, flat not even fetched
    assert out["fallback"] == "b"        # missing per-season -> flat path
    assert out["none"] is False
    assert out["thrown"] == "b"
    assert out["seen"][:3] == ["a", "a", "b"]
    assert (out["jul"], out["aug"]) == (2025, 2026)
    assert out["file"] == "reports/country-coverage/2026.json"
