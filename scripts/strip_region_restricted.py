#!/usr/bin/env python3
"""
strip_region_restricted.py — drop geo-locked clips from already-linked highlights
when a globally-available alternative exists for the same match.

A geo-locked clip (e.g. a US-only broadcaster upload like CBS Sports Golazo) does
not play for viewers outside its allowed region — in the app it is a silent black
box that YouTube doesn't even flag, so no "Watch on YouTube" fallback fires. The
fetch pipeline now prefers globally-available clips (highlights_common.
prefer_unrestricted); this one-off pass applies the same rule to EXISTING data.

Rule (mirrors prefer_unrestricted): per match, if there is ≥1 global AND ≥1
region-locked clip, drop the region-locked one(s). If a match has ONLY
region-locked clips, it is LEFT untouched (removing its only clip would strand
in-region viewers who can watch it, and no global alternative is present to swap
in — a future backfill with the region-aware pipeline is the path there).

Region availability comes from the YouTube Data API: videos.list
part=contentDetails, 50 ids per call (1 unit each), read from
contentDetails.regionRestriction with the pipeline's rule
(highlights_common.region_is_restricted):
  - no regionRestriction            -> global
  - {"allowed": [...]}              -> locked (an EMPTY list plays nowhere)
  - {"blocked": [non-empty]}        -> locked; an empty blocked list is global
  - not returned by the API         -> removed: plays nowhere, counted as locked
A clip whose status is unknown (its batch failed, or the job's quota budget ran
out first) makes its whole match be skipped: an API error or a budget stop never
removes a clip.

Quota: job "strip-region-restricted" in quota-config.json, through the shared
tracker (scripts/youtube_quota.py). Units land in highlights/.quota-run.json;
after a run commit them with `python scripts/quota_sync.py`.
Needs YOUTUBE_API_KEY. Run with --dry-run to audit without writing.
"""

import argparse
import logging
import os
import sys
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).parent))
from highlights_common import (
    HIGHLIGHTS_DIR,
    generate_summary,
    load_json_file,
    region_is_restricted,
    utc_now_iso,
    write_json_atomic,
)
from video_status import MISSING, UNKNOWN, Found, fetch_video_status
from youtube_quota import QuotaTracker

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
log = logging.getLogger(__name__)

QUOTA_JOB = "strip-region-restricted"
PART = "contentDetails"
FIELDS = "items(id,contentDetails/regionRestriction)"


def is_locked(state) -> "bool | None":
    """True = geo-locked or removed, False = global, None = unknown (don't act)."""
    if state is UNKNOWN:
        return None
    if state is MISSING:
        return True
    assert isinstance(state, Found)
    return region_is_restricted(state.item.get("contentDetails", {}).get("regionRestriction"))


def data_files() -> list[Path]:
    return sorted(
        p for p in HIGHLIGHTS_DIR.glob("*/*/*.json") if p.name != "summary.json"
    )


def candidate_ids(files) -> list[str]:
    """Video ids of every match with ≥2 clips (a single clip is never dropped)."""
    ids: list[str] = []
    for path in files:
        data = load_json_file(path)
        if not data or "matches" not in data:
            continue
        for match in data.get("matches", []):
            videos = match.get("videos", []) or []
            if len(videos) >= 2:
                ids.extend(v.get("video_id", "") for v in videos if v.get("video_id"))
    return list(dict.fromkeys(ids))


def strip_file(data: dict, states: dict, rel, stats: dict) -> bool:
    """Apply the rule to one file's matches in place. True when it changed."""
    file_changed = False
    for match in data.get("matches", []):
        videos = match.get("videos", []) or []
        if len(videos) < 2:
            continue  # a single clip is never dropped (see rule)

        flags = []
        for v in videos:
            vid = v.get("video_id", "")
            flags.append(False if not vid else is_locked(states.get(vid, UNKNOWN)))
        if any(f is None for f in flags):
            stats["skipped_unknown"] += 1
            continue  # never act on an unknown status

        has_global = not all(flags)
        has_locked = any(flags)
        if not (has_global and has_locked):
            continue

        kept = [v for v, locked in zip(videos, flags) if not locked]
        removed = [v for v, locked in zip(videos, flags) if locked]
        home = match.get("home_team", "?")
        away = match.get("away_team", "?")
        print(f"\n{rel} — {home} vs {away} ({match.get('date', '?')}):")
        for v in removed:
            print(f"  REMOVE  [{v.get('video_id')}]  \"{v.get('title', '')}\"")
        for v in kept:
            print(f"  keep    [{v.get('video_id')}]  \"{v.get('title', '')}\"")
        match["videos"] = kept
        file_changed = True
        stats["removed"] += len(removed)
    return file_changed


def main(argv=None, *, session: "requests.Session | None" = None,
         quota: "QuotaTracker | None" = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dry-run", action="store_true",
                    help="Audit only; do not write any files.")
    # Old watch-page politeness delay; accepted so old command lines still work.
    ap.add_argument("--sleep", type=float, default=0.0, help=argparse.SUPPRESS)
    args = ap.parse_args(argv)

    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

    if not HIGHLIGHTS_DIR.exists():
        log.error(f"Highlights directory not found: {HIGHLIGHTS_DIR}")
        return 1
    api_key = os.environ.get("YOUTUBE_API_KEY", "").strip()
    if not api_key:
        log.error("YOUTUBE_API_KEY is not set - cannot read region restrictions")
        return 1

    quota = quota or QuotaTracker(job=QUOTA_JOB)
    files = data_files()
    ids = candidate_ids(files)

    print("=" * 72)
    print("Strip geo-locked clips where a global alternative exists (videos.list)")
    print("Rule: drop region-locked clips only when the match keeps >=1 global")
    print(f"Mode: {'DRY RUN (no writes)' if args.dry_run else 'APPLY'}")
    print("=" * 72)

    report = fetch_video_status(ids, api_key, quota, part=PART, fields=FIELDS,
                                session=session)
    stats = {"removed": 0, "skipped_unknown": 0}
    changed_files: list[Path] = []

    for path in files:
        data = load_json_file(path)
        if not data or "matches" not in data:
            continue
        if strip_file(data, report.states, path.relative_to(HIGHLIGHTS_DIR), stats):
            changed_files.append(path)
            if not args.dry_run:
                data["generated_at"] = utc_now_iso()
                write_json_atomic(path, data)

    print()
    print("=" * 72)
    print("Summary")
    print("=" * 72)
    print(f"  Unique videos probed:            {len(ids)}")
    print(f"  Geo-locked clips removed:        {stats['removed']}")
    print(f"  Files {'that would change' if args.dry_run else 'rewritten'}:       "
          f"{len(changed_files)}")
    print(f"  Not returned (removed):          {report.count(MISSING)}")
    print(f"  Status unknown (API/budget):     {report.count(UNKNOWN)}")
    print(f"  Matches skipped (unknown):       {stats['skipped_unknown']}")
    print("=" * 72)
    if report.budget_stop:
        log.warning(f"Stopped early: {report.budget_stop}")
    log.info(quota.summary())

    if changed_files and not args.dry_run:
        generate_summary()
        log.info(f"summary.json regenerated ({len(changed_files)} file(s) changed)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
