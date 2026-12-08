"""Country coverage report: for each country in countries.json, how many matches
in each competition's latest season have at least one highlight clip that plays
there (from the cached per-video `region`, see video_regions.py).

Per competition: ``matches`` = matches with at least one clip, ``finished`` =
matches played (from the fixture data, so matches with no clip at all count
against every country; absent when no fixture data is found), ``playable`` =
matches with a clip that plays in each country. The Web Admin divides
``playable`` by ``finished`` when present. ``excluded`` (only when non-empty)
lists the countries rights/{season}.json marks ``no_source`` for that
competition and season: no highlight source exists there at all.

Totals: ``finished`` and ``matches`` count every competition; ``playable`` and
``finished_by_country`` leave out each country's excluded competitions, so a
country's All share is playable[cc] / finished_by_country[cc]. Per-competition
numbers are unchanged by ``excluded`` (the app's hiding rule reads them).

Read-only toward the cache; no API calls. Writes reports/country-coverage.json
(DEPRECATED flat path, still written as is), but only when the numbers change
(generated_at alone never triggers a write), and an identical copy at
reports/country-coverage/{season}.json, keyed by the league season the run falls
in (August rollover, the same key as rights/{season}.json).
The Web Admin's Countries tab shows it next to each country's status and its
rights-registry entries; countries.json's statuses decide which countries the
app offers (status "live").
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path

from highlights_common import (
    COMPETITION_SLUG_MAP,
    HIGHLIGHTS_DIR,
    REPO_ROOT,
    load_json_file,
    region_is_playable_in,
    write_json_atomic,
)
from rights_registry import RIGHTS_DIR, no_source_pairs
from season_utils import current_season

log = logging.getLogger(__name__)

FIXTURES_DIR = REPO_ROOT / "fixtures"
TOURNAMENT_GROUPS_DIR = REPO_ROOT / "tournament-groups"

COUNTRIES_JSON = REPO_ROOT / "countries.json"
REPORT_PATH = REPO_ROOT / "reports" / "country-coverage.json"
STATUSES = ("live", "testing", "hidden")


def load_countries(path: Path = COUNTRIES_JSON) -> list[dict]:
    """countries.json's list: [{code, name, status}], codes upper-case."""
    data = load_json_file(path) or {}
    out = []
    for c in data.get("countries") or []:
        code = str(c.get("code", "")).upper()
        if len(code) == 2 and c.get("status") in STATUSES:
            out.append({"code": code, "name": c.get("name") or code, "status": c["status"]})
    return out


def _latest_season_dir(slug_dir: Path) -> "Path | None":
    seasons = [p for p in slug_dir.iterdir() if p.is_dir() and p.name.isdigit()] if slug_dir.is_dir() else []
    return max(seasons, key=lambda p: int(p.name)) if seasons else None


def finished_ids(slug: str, season: int, fixtures_dir: Path = FIXTURES_DIR,
                 groups_dir: Path = TOURNAMENT_GROUPS_DIR) -> "set[str] | None":
    """IDs of the season's FINISHED matches, from the fixture data the
    alternatives pass reads; None when there is none."""
    from highlight_alternatives import _raw_fixtures
    rows = _raw_fixtures(slug, season, fixtures_dir, groups_dir)
    if not rows:
        return None
    return {str(f.get("match_id")) for f in rows
            if f.get("status") == "FINISHED" and f.get("match_id") is not None}


def build(countries: list[str], root: Path = HIGHLIGHTS_DIR,
          fixtures_dir: Path = FIXTURES_DIR, groups_dir: Path = TOURNAMENT_GROUPS_DIR,
          rights_dir: Path = RIGHTS_DIR) -> dict:
    """The report body (without generated_at)."""
    comps: dict[str, dict] = {}
    no_source: dict[int, dict] = {}
    for comp_name, slug in COMPETITION_SLUG_MAP.items():
        season_dir = _latest_season_dir(root / slug)
        if season_dir is None or slug in comps:
            continue
        matches = 0
        with_clip: set[str] = set()
        playable = {cc: 0 for cc in countries}
        for path in sorted(season_dir.glob("*.json")):
            data = load_json_file(path)
            if not isinstance(data, dict):
                continue
            for m in data.get("matches", []):
                vids = m.get("videos") or []
                if not vids:
                    continue
                matches += 1
                with_clip.add(str(m.get("match_id")))
                for cc in countries:
                    if any(region_is_playable_in(v.get("region") or None, cc) for v in vids):
                        playable[cc] += 1
        if matches:
            entry = {"competition": comp_name, "season": int(season_dir.name),
                     "matches": matches, "playable": playable}
            done = finished_ids(slug, int(season_dir.name), fixtures_dir, groups_dir)
            if done is not None:
                # Clips of matches the fixture data doesn't list still count.
                entry["finished"] = len(done | with_clip)
            season = int(season_dir.name)
            if season not in no_source:
                no_source[season] = no_source_pairs(season, rights_dir)
            excluded = [cc for cc in countries if (slug, cc) in no_source[season]]
            if excluded:
                entry["excluded"] = excluded
            comps[slug] = entry
    total = sum(c["matches"] for c in comps.values())
    finished = sum(c.get("finished", c["matches"]) for c in comps.values())

    def counted(cc):
        return [c for c in comps.values() if cc not in c.get("excluded", [])]
    totals = {cc: sum(c["playable"][cc] for c in counted(cc)) for cc in countries}
    by_country = {cc: sum(c.get("finished", c["matches"]) for c in counted(cc)) for cc in countries}
    return {"countries": countries, "matches": total, "finished": finished,
            "playable": totals, "finished_by_country": by_country, "competitions": comps}


def season_report_path(report_path: Path, season: int) -> Path:
    """reports/country-coverage.json -> reports/country-coverage/{season}.json."""
    return report_path.parent / report_path.stem / f"{season}.json"


def _mirror(payload: dict, path: Path) -> None:
    """Write payload to path unless the file already holds exactly it."""
    if load_json_file(path) != payload:
        path.parent.mkdir(parents=True, exist_ok=True)
        write_json_atomic(path, payload)


def write_report(countries_path: Path = COUNTRIES_JSON, root: Path = HIGHLIGHTS_DIR,
                 report_path: Path = REPORT_PATH, now: "datetime | None" = None,
                 rights_dir: Path = RIGHTS_DIR) -> bool:
    """Rebuild the report; write it only when the numbers changed. True if written.

    Dual-write: the per-season copy (season_report_path) always ends up equal
    to the flat report, byte for byte in content; a run whose numbers did not
    change still creates it once (first run, or the first run of a new season).
    """
    codes = [c["code"] for c in load_countries(countries_path)]
    if not codes:
        return False
    now = now or datetime.now(timezone.utc)
    season_path = season_report_path(report_path, current_season(now))
    body = build(codes, root, rights_dir=rights_dir)
    old = load_json_file(report_path) or {}
    if {k: v for k, v in old.items() if k != "generated_at"} == body:
        _mirror(old, season_path)
        return False
    stamp = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    report_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"generated_at": stamp, **body}
    write_json_atomic(report_path, payload)
    _mirror(payload, season_path)
    log.info(f"Country coverage: wrote {report_path.name} ({body['matches']} matches, {len(codes)} countries)")
    return True


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    write_report()
