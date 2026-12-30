"""standings-zones.json: load and validate the app's standings zones.

The app reads the file directly (Standings: table markers, season chart bands
and legend). This module is the pipeline-side loader: it reports zones that
would draw wrongly, so a bad allocation edit fails CI
(scripts/tests/test_standings_zones.py) and is logged by sync_standings.py
against the table it has just written.

Shape (README "Standings zones")::

    {"version": 2, "competitions": {slug: {
        "teams": 20,
        "standings_zones": {"default": [zone, ...], "2026": [zone, ...]}}}}

zone: {"id", "label", "from", "to", "conditional", "note"?, "rules"?}. rules: [{"if",
"then", "detail"?}, ...], the note as one if / then per row; it needs a note too,
which older app versions show. Season keys are a season's start year ("2026" =
2026/27) or "default".
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ZONES_PATH = ROOT / "standings-zones.json"

ZONE_IDS = frozenset({
    "ucl", "ucl_qual", "uel", "uecl", "relegation_playoff", "relegation",
    "ko_r16", "ko_playoff", "eliminated",
})


def load(path: Path = ZONES_PATH) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _season_ok(key) -> bool:
    return key == "default" or (isinstance(key, str) and key.isdigit() and len(key) == 4
                                and 1990 <= int(key) <= 2100)


def _rules_problems(z: dict) -> list[str]:
    """What is wrong with a zone's "rules" (one if / then per row)."""
    rules = z["rules"]
    if not isinstance(rules, list) or not rules:
        return ["rules must be a non-empty list"]
    out = []
    if z.get("conditional") is not True:
        out.append("rules belong to a conditional zone")
    if not isinstance(z.get("note"), str) or not z["note"].strip():
        out.append("rules need a note too (older app versions show it)")
    for i, r in enumerate(rules):
        if not isinstance(r, dict):
            out.append(f"rules[{i}] is not an object")
            continue
        for k in ("if", "then"):
            if not isinstance(r.get(k), str) or not r[k].strip():
                out.append(f"rules[{i}] needs a '{k}' text")
        if "detail" in r and (not isinstance(r["detail"], str) or not r["detail"].strip()):
            out.append(f"rules[{i}]: detail must be text")
        if set(r) - {"if", "then", "detail"}:
            out.append(f"rules[{i}] has unknown keys {sorted(set(r) - {'if', 'then', 'detail'})}")
    return out


def problems(data: dict) -> list[str]:
    """Every problem in the file, as readable lines; [] when it is valid.

    Checks: each competition has a positive team count and a default list; season
    keys parse; each zone has a known id, a label, whole-number positions inside
    1..teams with from <= to, a boolean conditional; base (non-conditional) zones
    don't overlap within a season's list."""
    out: list[str] = []
    comps = data.get("competitions") if isinstance(data, dict) else None
    if not isinstance(comps, dict) or not comps:
        return ["no competitions object"]
    for slug, entry in comps.items():
        if not isinstance(entry, dict):
            out.append(f"{slug}: not an object")
            continue
        teams = entry.get("teams")
        if not isinstance(teams, int) or isinstance(teams, bool) or teams < 2:
            out.append(f"{slug}: teams must be a whole number >= 2 (got {teams!r})")
            teams = None
        seasons = entry.get("standings_zones")
        if not isinstance(seasons, dict):
            out.append(f"{slug}: no standings_zones object")
            continue
        if "default" not in seasons:
            out.append(f"{slug}: standings_zones has no 'default' list")
        for key, zones in seasons.items():
            where = f"{slug}/{key}"
            if not _season_ok(key):
                out.append(f"{where}: season key must be 'default' or a start year like '2026'")
            if not isinstance(zones, list):
                out.append(f"{where}: not a list")
                continue
            base: list[tuple[int, int, str]] = []
            for i, z in enumerate(zones):
                at = f"{where}[{i}]"
                if not isinstance(z, dict):
                    out.append(f"{at}: not an object")
                    continue
                if z.get("id") not in ZONE_IDS:
                    out.append(f"{at}: unknown id {z.get('id')!r}")
                if not isinstance(z.get("label"), str) or not z["label"].strip():
                    out.append(f"{at}: missing label")
                a, b = z.get("from"), z.get("to")
                if not all(isinstance(v, int) and not isinstance(v, bool) for v in (a, b)):
                    out.append(f"{at}: from/to must be whole numbers")
                    continue
                if a < 1 or a > b:
                    out.append(f"{at}: bad range {a}-{b}")
                    continue
                if teams is not None and b > teams:
                    out.append(f"{at}: {z.get('label')} {a}-{b} exceeds {teams} teams")
                if not isinstance(z.get("conditional"), bool):
                    out.append(f"{at}: conditional must be true or false")
                elif not z["conditional"]:
                    for (pa, pb, plabel) in base:
                        if a <= pb and pa <= b:
                            out.append(f"{at}: {z.get('label')} {a}-{b} overlaps {plabel} {pa}-{pb}")
                    base.append((a, b, z.get("label")))
                if "note" in z and not isinstance(z["note"], str):
                    out.append(f"{at}: note must be text")
                if "rules" in z:
                    out += [f"{at}: {p}" for p in _rules_problems(z)]
    return out


def check_table(data: dict, slug: str, season, rows: int) -> list[str]:
    """Problems between the zones for [slug] and a table of [rows] teams just
    written for [season]: a team count that differs from the config, or a season
    with no list of its own (the app falls back to 'default')."""
    entry = (data.get("competitions") or {}).get(slug)
    if not isinstance(entry, dict):
        return []
    out = []
    teams = entry.get("teams")
    if rows and isinstance(teams, int) and rows != teams:
        out.append(f"{slug} {season}: table has {rows} teams, standings-zones.json says {teams}")
    seasons = entry.get("standings_zones") or {}
    if len(seasons) > 1 and str(season) not in seasons:
        out.append(f"{slug} {season}: no zones for this season, the app uses 'default'")
    return out


def main() -> int:
    found = problems(load())
    for p in found:
        print(f"ERROR standings-zones.json: {p}")
    if not found:
        print("OK standings-zones.json is valid")
    return 1 if found else 0


if __name__ == "__main__":
    raise SystemExit(main())
