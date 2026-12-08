"""Copa America 2024's fixture rows carry no date: tournament-groups/copa-america
was rebuilt offline by repair_copa_tournament.py (API-Sports is suspended), so
every row has utcDate "". Everything that counts Copa matches - coverage's
``finished``, the alternatives pass, the gap finder - reads them through
highlight_alternatives._raw_fixtures, which keeps a summer tournament's rows by
the file's ``season`` or, without one, by the row's utcDate year. Undated rows in
a file that lost its ``season`` would be dropped without an error (coverage
falls back to counting matches with a clip), so these tests pin that all 32
are read, whatever the reading rule becomes.
"""
import json
from pathlib import Path

import country_coverage as cc
import highlight_alternatives as ha

ROOT = Path(cc.__file__).resolve().parents[1]
GROUPS = ROOT / "tournament-groups"
FIXTURES = ROOT / "fixtures"
COPA_FILE = GROUPS / "copa-america" / "2024.json"
COPA_HIGHLIGHTS = ROOT / "highlights" / "copa-america" / "2024"


def _copa_rows() -> list[dict]:
    data = json.loads(COPA_FILE.read_text(encoding="utf-8"))
    return list(data.get("groupMatches") or []) + list(data.get("matches") or [])


def _cached_match_ids() -> set[str]:
    ids = set()
    for path in COPA_HIGHLIGHTS.glob("*.json"):
        for m in json.loads(path.read_text(encoding="utf-8")).get("matches", []):
            ids.add(str(m["match_id"]))
    return ids


def test_copa_2024_file_is_keyed_to_its_edition():
    data = json.loads(COPA_FILE.read_text(encoding="utf-8"))
    rows = _copa_rows()
    assert len(rows) == 32                                   # 24 group + 8 knockout
    if any(not r.get("utcDate") for r in rows):
        # Undated rows are read by the file's season only: losing it drops them all.
        assert data.get("season") == 2024


def test_every_copa_2024_row_is_read_and_finished():
    idx = ha.fixture_index("copa-america", 2024, FIXTURES, GROUPS)
    assert len(idx) == 32
    assert {str(k) for k in idx} == _cached_match_ids()      # every cached match joins a row
    assert {f["status"] for f in idx.values()} == {"FINISHED"}


def test_copa_coverage_counts_all_32_finished():
    assert cc.finished_ids("copa-america", 2024, FIXTURES, GROUPS) == _cached_match_ids()


def test_undated_rows_of_an_edition_file_are_kept(tmp_path):
    """A season-keyed archive file keeps its undated rows (the alternatives pass then
    takes the cached record's date, see test_undated_fixture_rows_take_the_records_date)."""
    groups = tmp_path / "tournament-groups"
    (groups / "copa-america").mkdir(parents=True)
    row = {"match_id": 9, "group": "GROUP_A", "matchday": 1, "status": "FINISHED",
           "homeTeam": {"name": "Argentina"}, "awayTeam": {"name": "Canada"},
           "score": {"fullTime": {"home": 2, "away": 0}}}
    (groups / "copa-america" / "2024.json").write_text(json.dumps(
        {"slug": "copa-america", "season": 2024, "groupMatches": [row], "matches": []}), encoding="utf-8")
    assert [f["match_id"] for f in ha._raw_fixtures("copa-america", 2024, tmp_path / "fixtures", groups)] == [9]
    assert cc.finished_ids("copa-america", 2024, tmp_path / "fixtures", groups) == {"9"}
