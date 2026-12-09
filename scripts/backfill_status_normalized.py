"""One-off: add status_normalized to every fixture already in the cache.

New writes get it from the provider's original code (fixture_providers
.normalize_status); this fills in the records written before that existed:

  fixtures/{slug}/{season}.json            fixtures[]            football-data codes
  tournament-groups/{slug}.json + {slug}/{season}.json
                                           matches[] + groupMatches[]
      UEL (TheSportsDB): read from strStatus in highlights/thesportsdb-rounds.json,
      matched by event id (match_id - TSDB_ID_OFFSET), so an ABD / INT match
      published as SUSPENDED reads abandoned / interrupted; events not in that
      cache (UEL 2025) fall back to `status`.
      Copa América: API-Sports short codes.
      Everything else: football-data codes.

Only status_normalized is added; `status`, scores and every other field are left
exactly as they are. A football-data record whose raw code was unreadable was
already published as SCHEDULED, so it reads time_tbc here; the next fetch
writes "unknown" from the raw code if the provider still sends it.

No API calls. Run from the repo root, then rebuild the Home index
(python scripts/build_home_index.py) and commit the data with [skip ci].
    python scripts/backfill_status_normalized.py [--dry-run]
"""
import argparse
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from fixture_providers import (  # noqa: E402
    TSDB_ID_OFFSET,
    stamp_status_normalized,
    tsdb_status_normalized,
)
from highlights_common import PROVIDER_APISPORTS, PROVIDER_FOOTBALLDATA  # noqa: E402

TSDB_SLUGS = {"uel"}
APISPORTS_SLUGS = {"copa-america"}


def tsdb_events(root: pathlib.Path) -> dict:
    """{event id (int): TheSportsDB event} from the local rounds cache."""
    p = root / "highlights" / "thesportsdb-rounds.json"
    if not p.exists():
        return {}
    out = {}
    for seasons in json.loads(p.read_text(encoding="utf-8")).values():
        for rounds in seasons.values():
            for rnd in rounds.values():
                for e in rnd.get("events") or []:
                    try:
                        out[int(e.get("idEvent"))] = e
                    except (TypeError, ValueError):
                        pass
    return out


def stamp_records(records, vocabulary, events=None) -> int:
    """Stamp every record; returns how many changed."""
    changed = 0
    for r in records or []:
        if not isinstance(r, dict):
            continue
        before = r.get("status_normalized", object())
        if events is not None:
            mid = r.get("match_id", r.get("id"))
            ev = events.get(mid - TSDB_ID_OFFSET) if isinstance(mid, int) else None
            if ev is not None and "status_normalized" not in r:
                r["status_normalized"] = tsdb_status_normalized(ev)
        stamp_status_normalized(r, vocabulary)
        if r.get("status_normalized") != before:
            changed += 1
    return changed


def _rewrite(path: pathlib.Path, data, dry_run: bool):
    if dry_run:
        return
    raw = path.read_bytes()
    nl = "\r\n" if b"\r\n" in raw else "\n"
    text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    path.write_bytes(text.replace("\n", nl).encode("utf-8"))


def backfill(root: pathlib.Path, dry_run: bool = False) -> dict:
    events = tsdb_events(root)
    report = {}
    for path in sorted((root / "fixtures").glob("*/*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        n = stamp_records(data.get("fixtures"), PROVIDER_FOOTBALLDATA)
        report[str(path.relative_to(root))] = n
        if n:
            _rewrite(path, data, dry_run)
    tg = root / "tournament-groups"
    for path in sorted(list(tg.glob("*.json")) + list(tg.glob("*/*.json"))):
        slug = path.stem if path.parent == tg else path.parent.name
        vocab = PROVIDER_APISPORTS if slug in APISPORTS_SLUGS else PROVIDER_FOOTBALLDATA
        ev = events if slug in TSDB_SLUGS else None
        data = json.loads(path.read_text(encoding="utf-8"))
        n = sum(stamp_records(data.get(k), vocab, ev) for k in ("matches", "groupMatches"))
        report[str(path.relative_to(root))] = n
        if n:
            _rewrite(path, data, dry_run)
    return report


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--root", default=".")
    args = ap.parse_args()
    report = backfill(pathlib.Path(args.root), args.dry_run)
    for f, n in report.items():
        print(f"{f}: {n} record(s) stamped")
    print(f"total: {sum(report.values())}" + (" (dry run)" if args.dry_run else ""))


if __name__ == "__main__":
    main()
