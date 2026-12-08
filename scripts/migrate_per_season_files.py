"""One-off: copy today's flat cache files into their per-season locations.

The pipeline now dual-writes every derived cache (season_paths.py): the flat
path the app and the Web Admin read today, plus a per-season copy. The writers
create the per-season copies on their next run anyway; this script seeds them
at once, from the files as they are, without any API call.

Copies (the flat files are never modified or removed):
    tournament-groups/{slug}.json      -> tournament-groups/{slug}/{season}.json
    home-index/{YYYY-MM}.json          -> home-index/{season}/{YYYY-MM}.json
    home-index/index.json              -> home-index/{season}/index.json
                                          (months cut to that season's)
    reports/country-coverage.json      -> reports/country-coverage/{season}.json

Season keys follow season_paths: league season with the 1 August UTC rollover,
tournament year for the World Cup / Euro / Copa. An existing per-season file is
left alone unless its content (ignoring generated_at) differs - the same rule
the writers use - so a run after the pipeline has already written them is a
no-op. Straight copies keep the source's exact bytes.

Usage (dry run by default - prints the plan, writes nothing):
    python scripts/migrate_per_season_files.py
    python scripts/migrate_per_season_files.py --apply      # write the copies
    python scripts/migrate_per_season_files.py --root DIR   # another checkout

Run it on a branch, review `git status`, commit with [skip ci] and open a PR;
never against main directly.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

from season_paths import (
    country_coverage_path,
    home_index_manifest_path,
    home_index_month_path,
    league_season_of_month,
    tournament_groups_path,
    tournament_season,
)
from season_utils import current_season

REPO_ROOT = Path(__file__).resolve().parent.parent

# (destination, payload, source, exact): exact = copy the source's bytes as is.
Copy = tuple[Path, dict, Path, bool]


def _load(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _strip(d):
    return {k: v for k, v in d.items() if k != "generated_at"} if isinstance(d, dict) else d


def plan(root: Path, now: datetime | None = None) -> list[Copy]:
    """Every copy still needed (an up-to-date per-season file is skipped)."""
    root = Path(root)
    out: list[Copy] = []

    def want(dst: Path, payload: dict, src: Path, exact: bool = True) -> None:
        if _strip(_load(dst)) != _strip(payload):
            out.append((dst, payload, src, exact))

    tg = root / "tournament-groups"
    for src in sorted(tg.glob("*.json")) if tg.is_dir() else []:
        data = _load(src)
        if not isinstance(data, dict):
            continue
        season = tournament_season(src.stem, data)
        if season is None:
            print(f"  skip {src.relative_to(root).as_posix()}: no season or dated match",
                  file=sys.stderr)
            continue
        want(tournament_groups_path(root, src.stem, season), data, src)

    home = root / "home-index"
    months: dict[int, list[str]] = {}
    for src in sorted(home.glob("????-??.json")) if home.is_dir() else []:
        data = _load(src)
        if not isinstance(data, dict):
            continue
        months.setdefault(league_season_of_month(src.stem), []).append(src.stem)
        want(home_index_month_path(root, src.stem), data, src)
    manifest = _load(home / "index.json")
    if isinstance(manifest, dict):
        for season, season_months in sorted(months.items()):
            want(home_index_manifest_path(root, season),
                 {**manifest, "months": sorted(season_months)}, home / "index.json",
                 exact=False)

    report_src = root / "reports" / "country-coverage.json"
    report = _load(report_src)
    if isinstance(report, dict):
        season = current_season(now or datetime.now(timezone.utc))
        want(country_coverage_path(root, season), report, report_src)
    return out


def apply(copies: list[Copy]) -> None:
    for dst, payload, src, exact in copies:
        dst.parent.mkdir(parents=True, exist_ok=True)
        tmp = dst.with_suffix(dst.suffix + ".tmp")
        if exact:
            shutil.copyfile(src, tmp)
        else:
            tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                           encoding="utf-8")
        tmp.replace(dst)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", type=Path, default=REPO_ROOT, help="repo checkout")
    ap.add_argument("--apply", action="store_true", help="write the copies")
    args = ap.parse_args(argv)
    root = args.root.resolve()
    copies = plan(root)
    for dst, _, src, _ in copies:
        print(f"{'copy' if args.apply else 'would copy'} "
              f"{src.relative_to(root).as_posix()} -> {dst.relative_to(root).as_posix()}")
    if args.apply:
        apply(copies)
    print(f"{len(copies)} file(s) {'written' if args.apply else 'to write (dry run)'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
