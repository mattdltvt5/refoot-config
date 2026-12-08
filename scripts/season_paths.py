"""Per-season file paths: the {type}/{slug}/{season}.json layout (stdlib only).

Every derived cache lives at a per-season path. The flat paths that came
before (tournament-groups/{slug}.json, home-index/{YYYY-MM}.json,
home-index/index.json, reports/country-coverage.json) are RETIRED: nothing
writes or reads them any more, and the writers delete any left over
(flat_files, remove_retired_flat_files). The app switched to these paths in
refoot_flutter #300; the dual-write that bridged the switch was refoot-config
#153.

Season keys (one rule each, so every file agrees with rights/{season}.json and
the app's SeasonDateCalculator.currentSeasonYear()):

* Leagues, UCL, UEL - the league season, keyed by its START year, rolling over
  on 1 August UTC (season_utils.current_season): July 2026 -> 2025,
  August 2026 -> 2026.
* Summer tournaments (World Cup, Euro, Copa America) - the TOURNAMENT YEAR:
  World Cup 2026 -> 2026, Euro 2024 -> 2024. Never the league season the
  tournament happens to fall in (WC 2026 is played in league season 2025).

Layouts:
    tournament-groups/{slug}/{season}.json   (tournament_groups_path)
    home-index/{season}/{YYYY-MM}.json       (home_index_month_path)
    home-index/{season}/index.json           (home_index_manifest_path)
    reports/country-coverage/{season}.json   (country_coverage_path)
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from season_utils import current_season

# tournament-groups slugs keyed by tournament year rather than league season.
TOURNAMENT_YEAR_SLUGS = frozenset({"world-cup", "euro-cup", "copa-america"})


def league_season_of_month(month: str) -> int:
    """League season a YYYY-MM month belongs to: August starts a new season."""
    year, mon = int(month[:4]), int(month[5:7])
    return current_season(datetime(year, mon, 1, tzinfo=timezone.utc))


def _kickoff_months(data: dict) -> list[str]:
    """Sorted YYYY-MM of every dated match in a tournament-groups payload."""
    months = []
    for key in ("matches", "groupMatches"):
        for m in data.get(key) or []:
            raw = (m.get("utcDate") or m.get("date") or "")[:7]
            if len(raw) == 7 and raw[:4].isdigit() and raw[5:].isdigit():
                months.append(raw)
    return sorted(months)


def tournament_season(slug: str, data: dict) -> int | None:
    """Season key of a tournament-groups payload, or None if unknown.

    The payload's own ``season`` field wins (UCL/UEL: the FD league season;
    Copa: the tournament year). Without one (World Cup, Euro), a summer
    tournament is keyed by the year it kicks off in, and a league-season
    competition by the league season of its first kickoff.
    """
    season = data.get("season")
    if isinstance(season, int) and not isinstance(season, bool):
        return season
    months = _kickoff_months(data)
    if not months:
        return None
    if slug in TOURNAMENT_YEAR_SLUGS:
        return int(months[0][:4])
    return league_season_of_month(months[0])


def tournament_groups_path(root: Path, slug: str, season: int) -> Path:
    return Path(root) / "tournament-groups" / slug / f"{season}.json"


def current_tournament_file(groups_dir: Path, slug: str) -> "Path | None":
    """The newest tournament-groups/{slug}/{season}.json in [groups_dir], or None.

    The current season / edition: what the flat {slug}.json always held, as
    the pipeline only ever moves a tournament forward (UCL 2026 -> 2027, World
    Cup 2026 -> 2030). [groups_dir] is the tournament-groups folder itself.
    """
    years = [p for p in (Path(groups_dir) / slug).glob("*.json") if p.stem.isdigit()]
    return max(years, key=lambda p: int(p.stem)) if years else None


def tournament_slugs(groups_dir: Path) -> list:
    """Slugs with at least one per-season file in [groups_dir], sorted."""
    root = Path(groups_dir)
    if not root.is_dir():
        return []
    return sorted(d.name for d in root.iterdir()
                  if d.is_dir() and any(p.stem.isdigit() for p in d.glob("*.json")))


def home_index_season_dir(root: Path, season: int) -> Path:
    return Path(root) / "home-index" / str(season)


def home_index_month_path(root: Path, month: str) -> Path:
    return home_index_season_dir(root, league_season_of_month(month)) / f"{month}.json"


def home_index_manifest_path(root: Path, season: int) -> Path:
    return home_index_season_dir(root, season) / "index.json"


def country_coverage_path(root: Path, season: int) -> Path:
    return Path(root) / "reports" / "country-coverage" / f"{season}.json"


def flat_files(root: Path) -> list:
    """Retired flat files still present under [root] (a repo checkout)."""
    root = Path(root)
    found = list((root / "tournament-groups").glob("*.json"))
    found += list((root / "home-index").glob("*.json"))
    report = root / "reports" / "country-coverage.json"
    if report.exists():
        found.append(report)
    return sorted(found)


def remove_retired_flat_files(root: Path) -> list:
    """Delete the retired flat files under [root]; returns what was removed.

    The writers call this so the first run after the switch removes them (the
    fetch workflow's `git add` then commits the deletions); afterwards it finds
    nothing. Only ever touches the four flat layouts, never a season folder.
    """
    removed = flat_files(root)
    for p in removed:
        p.unlink()
    return removed
