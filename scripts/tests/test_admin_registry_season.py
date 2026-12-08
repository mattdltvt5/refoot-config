"""Web Admin Countries tab: the Registry column reads each competition's own
rights season. Tournaments live in their edition year's file (Copa America and
Euro 2024 in rights/2024.json), so reading only rights/<league season>.json hid
their entries - e.g. Copa's rejected GB/IE/ES/FR checks and Canada's approved TSN.
"""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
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


def test_load_countries_fetches_each_report_season():
    body = _js_function("loadCountries")
    assert "registrySeasons(countryReport, season)" in body
    assert "rightsForReport(bySeason, countryReport, season)" in body
    # The old single read of the league season's file is gone.
    assert not re.search(r"fetch\(base \+ 'rights/' \+ season \+ '\.json'", body)


def test_registry_tooltip_names_the_season():
    assert "e.competition + ' ' + e.season + ': '" in _js_function("renderCountries")


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_registry_seasons_and_entries():
    script = _js_function("registrySeasons") + "\n" + _js_function("rightsForReport") + """
const report = { competitions: {
  'premier-league': { competition: 'Premier League', season: 2026 },
  'copa-america': { competition: 'Copa America', season: 2024 },
  'euro-cup': { competition: 'Euro Cup', season: 2024 },
  'world-cup': { competition: 'World Cup', season: 2026 },
} };
const files = {
  2024: [
    { competition: 'copa-america', country: 'CA', holder: 'TSN', status: 'approved' },
    { competition: 'copa-america', country: 'GB', holder: 'CONMEBOL', status: 'rejected' },
    { competition: 'euro-cup', country: 'GB', holder: 'ITV', status: 'approved' },
    { competition: 'premier-league', country: 'GB', holder: 'Sky', status: 'approved' },   // last-but-one season
  ],
  2026: [
    { competition: 'premier-league', country: 'GB', holder: 'Sky Sports', status: 'unverified' },
    { competition: 'world-cup', country: 'GB', holder: 'FIFA', status: 'approved' },
    { competition: 'copa-america', country: 'GB', holder: 'Someone', status: 'approved' },  // not the edition shown
    { competition: 'ligue-1', country: 'FR', holder: 'Ligue 1+', status: 'unverified' },     // no report column
  ],
};
console.log(JSON.stringify({
  seasons: registrySeasons(report, 2026),
  none: registrySeasons(null, 2026),
  entries: rightsForReport(files, report, 2026).map(e => e.competition + '/' + e.country + '/' + e.season),
  empty: rightsForReport({}, report, 2026),
}));
"""
    out = json.loads(subprocess.run(["node", "-e", script], capture_output=True, text=True,
                                    check=True).stdout)
    assert out["seasons"] == [2024, 2026]
    assert out["none"] == [2026]
    assert sorted(out["entries"]) == sorted([
        "copa-america/CA/2024", "copa-america/GB/2024", "euro-cup/GB/2024",
        "premier-league/GB/2026", "world-cup/GB/2026", "ligue-1/FR/2026",
    ])
    assert out["empty"] == []


def test_countries_tab_shows_no_source_as_na():
    body = _js_function("renderCountries")
    assert "covExcluded(comps[s], c.code) ? naSpan()" in body
    assert "covAllDenominator(countryReport, c.code)" in body
    assert "num.na" in ADMIN and "na: covExcluded(r, cc)" in _js_function("covReportCell")


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_all_share_uses_finished_by_country():
    script = _js_function("covExcluded") + chr(10) + _js_function("covAllDenominator") + """
const rep = { finished: 1024, finished_by_country: { GB: 992, US: 1024 } };
console.log(JSON.stringify({
  gb: covAllDenominator(rep, 'GB'), it: covAllDenominator(rep, 'IT'),
  old: covAllDenominator({ finished: 10 }, 'GB'), none: covAllDenominator(null, 'GB'),
  ex: covExcluded({ excluded: ['GB'] }, 'GB'), notEx: covExcluded({}, 'GB'),
}));
"""
    out = json.loads(subprocess.run(["node", "-e", script], capture_output=True, text=True,
                                    check=True).stdout)
    assert out == {"gb": 992, "it": 1024, "old": 10, "none": 0, "ex": True, "notEx": False}
