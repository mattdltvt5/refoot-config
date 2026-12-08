"""Coverage per country: summary.json's per-match `not_in` (countries none of a
match's clips plays in) + `countries`, the report's edge cases, and the Web
Admin's Coverage-for picker / All countries grid wiring."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import country_coverage as cc  # noqa: E402
import highlights_common as hc  # noqa: E402

ADMIN = (ROOT / "admin.html").read_text(encoding="utf-8")
COUNTRIES = ["US", "GB", "IT", "DE"]


def test_not_in_lists_countries_no_clip_plays_in():
    # Plays in some countries and not others.
    assert hc._not_playable_in([{"region": {"allowed": ["US", "GB"]}}], COUNTRIES) == ["IT", "DE"]
    assert hc._not_playable_in([{"region": {"blocked": ["IT"]}}], COUNTRIES) == ["IT"]
    # Two clips: a country counts if either plays there.
    assert hc._not_playable_in([{"region": {"allowed": ["US"]}},
                                {"region": {"allowed": ["IT"]}}], COUNTRIES) == ["GB", "DE"]


def test_not_in_no_region_restriction_plays_everywhere():
    assert hc._not_playable_in([{"video_id": "a"}], COUNTRIES) == []
    assert hc._not_playable_in([{"region": None}], COUNTRIES) == []
    assert hc._not_playable_in([{"region": {}}], COUNTRIES) == []


def test_not_in_empty_allowed_plays_nowhere():
    assert hc._not_playable_in([{"region": {"allowed": []}}], COUNTRIES) == COUNTRIES


def test_not_in_uncovered_match_has_no_list():
    assert hc._not_playable_in([], COUNTRIES) == []
    assert hc._not_playable_in(None, COUNTRIES) == []


def _write(p, data):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data), encoding="utf-8")


def test_generate_summary_writes_countries_and_not_in(tmp_path, monkeypatch):
    season = hc.season_for_competition("Serie A")
    _write(tmp_path / "serie-a" / str(season) / "gameweek-1.json", {"matches": [
        {"match_id": 1, "home_team": "A", "away_team": "B", "videos": [{"region": {"allowed": ["US"]}}]},
        {"match_id": 2, "home_team": "C", "away_team": "D", "videos": [{"video_id": "x"}]},
        {"match_id": 3, "home_team": "E", "away_team": "F", "videos": [{"region": {"allowed": []}}]},
        {"match_id": 4, "home_team": "G", "away_team": "H", "videos": []},
    ]})
    out = {}
    monkeypatch.setattr(hc, "HIGHLIGHTS_DIR", tmp_path)
    monkeypatch.setattr(hc, "_summary_countries", lambda: COUNTRIES)
    monkeypatch.setattr(hc, "write_json_atomic", lambda p, d: out.update(d))
    hc.generate_summary()
    assert out["countries"] == COUNTRIES
    sa = next(c for c in out["competitions"] if c["slug"] == "serie-a")
    ms = {m["match_id"]: m for m in sa["gameweeks"][0]["matches"]}
    assert ms[1]["not_in"] == ["GB", "IT", "DE"]
    assert "not_in" not in ms[2]                      # no restriction: plays everywhere
    assert ms[3]["not_in"] == COUNTRIES               # allowed [] = nowhere
    assert "not_in" not in ms[4] and ms[4]["covered"] is False


def test_summary_countries_follow_countries_json():
    codes = [c["code"] for c in cc.load_countries()]
    assert hc._summary_countries() == codes
    assert "GB" in codes and "UK" not in codes


def test_report_country_with_no_playable_clips_is_zero_not_missing(tmp_path):
    hl = tmp_path / "highlights"
    _write(hl / "serie-a" / "2026" / "gameweek-1.json", {"matches": [
        {"match_id": 1, "videos": [{"video_id": "a", "region": {"allowed": ["US"]}}]},
        {"match_id": 2, "videos": [{"video_id": "b", "region": {"allowed": []}}]},   # plays nowhere
    ]})
    body = cc.build(["US", "AU"], hl, tmp_path / "none", tmp_path / "none")
    sa = body["competitions"]["serie-a"]
    assert sa["matches"] == 2
    assert sa["playable"] == {"US": 1, "AU": 0}       # AU measured, 0 - the admin shows 0%, not "no data"


def test_admin_coverage_country_picker_wired():
    assert 'id="cov-country-bar"' in ADMIN and 'id="cov-country-btn"' in ADMIN
    assert "COV_COUNTRY_KEY = 'refootAdmin.coverageCountry'" in ADMIN
    picker = ADMIN[ADMIN.index("let covCountry = "):ADMIN.index("let covSummary")]
    assert "return 'US'" in picker and "localStorage" in picker
    # Countries come from countries.json, never a hard-coded list.
    bar = ADMIN[ADMIN.index("function renderCovCountryBar"):ADMIN.index("function openCovCountryMenu")]
    assert "covCountryList()" in bar and "countryShown(" in bar and "filterNote(" in bar
    assert "countryFlag(" in bar
    assert "'UK'" not in ADMIN


def test_admin_coverage_uses_report_formula_and_no_data():
    cell = ADMIN[ADMIN.index("function covReportCell"):ADMIN.index("function covReportTotal")]
    assert "r.finished || r.matches" in cell
    assert "return null" in cell                     # no data, never 0%
    cov = ADMIN[ADMIN.index("function renderCoverage("):ADMIN.index("function gotoComp(")]
    assert "covReportCell(compName, cc)" in cov
    assert "(m.not_in || []).includes(cc)" in cov
    assert "'no data'" in cov


def test_admin_all_countries_grid():
    grid = ADMIN[ADMIN.index("function renderCoverageGrid"):ADMIN.index("function renderCoverage(")]
    assert "countryShown(" in grid                    # respects the status filter
    assert "setCovCountry(cc, compName" in grid      # a cell opens the country's view
    assert "'no data'" in grid and "pctClass(" in grid
    assert ".cov-grid .cov-grid-comp {" in ADMIN
    sticky = ADMIN[ADMIN.index(".cov-grid .cov-grid-comp {"):]
    assert "position: sticky" in sticky[:sticky.index("}")]
    assert ".cov-grid-wrap { overflow-x: auto;" in ADMIN


def test_admin_single_country_view_shows_no_source_as_na():
    """A no_source pair (report `excluded`) is n/a in the Coverage tab's
    one-country view too, as in the grid and the Countries tab - never a red
    "N missing"."""
    cov = ADMIN[ADMIN.index("function renderCoverage("):ADMIN.index("function gotoComp(")]
    assert "const na = !!(rep && rep.na);" in cov
    assert "na ? 'n/a'" in cov
    assert "missingCount > 0 && total > 0 && !na" in cov
    assert "noData || na ? '' : pctClass(pct)" in cov
    grid = ADMIN[ADMIN.index("function renderCoverageGrid"):ADMIN.index("function renderCoverage(")]
    assert '<span class="na">n/a' in grid
