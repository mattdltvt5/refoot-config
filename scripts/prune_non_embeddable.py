#!/usr/bin/env python3
"""
prune_non_embeddable.py — remove embedding-disabled clips from already-linked
highlights when an embeddable alternative exists for the same match.

Why: many linked clips are public but have embedding disabled by the uploader.
They play on youtube.com but cannot load in the app's YouTube IFrame player
(error 101/150 → a "Video unavailable" card; the app now shows a "Watch on
YouTube" fallback for them). The pipeline was picking such a clip even when the
SAME match also had an embeddable upload. `highlights_common.prefer_embeddable`
now avoids that for NEW resolutions; this one-off pass applies the same rule to
EXISTING data so the app immediately picks the embeddable clip.

Rule (mirrors prefer_embeddable): per match, if there is ≥1 embeddable AND ≥1
non-embeddable clip, drop the non-embeddable one(s). If ALL clips are
non-embeddable, KEEP them — a clip that still plays on youtube.com (via the
app fallback) beats no highlight, and dropping would only empty the match.

Embeddability comes from the YouTube Data API: videos.list part=status, 50 ids
per call (1 unit each):
  - status.embeddable true and not private -> embeddable
  - status.embeddable false                -> not embeddable
  - status.privacyStatus "private"         -> not embeddable (it loads nowhere)
  - not returned by the API                -> removed: not embeddable
These are the decisions the old oEmbed probe made (200 / 401 / 404). A clip
whose status is unknown (its batch failed, or the job's quota budget ran out
first) makes its whole match be skipped: an API error or a budget stop never
prunes a clip.

Quota: job "prune-non-embeddable" in quota-config.json, through the shared
tracker (scripts/youtube_quota.py). Units land in highlights/.quota-run.json;
after a run commit them with `python scripts/quota_sync.py`.
Needs YOUTUBE_API_KEY. Run with --dry-run first to audit without writing.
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
    utc_now_iso,
    write_json_atomic,
)
from video_status import MISSING, UNKNOWN, Found, fetch_video_status
from youtube_quota import QuotaTracker

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
log = logging.getLogger(__name__)

QUOTA_JOB = "prune-non-embeddable"
PART = "status"
FIELDS = "items(id,status/embeddable,status/privacyStatus)"


def is_embeddable(state) -> "bool | None":
    """True = embeddable, False = not (disabled, private or removed), None = unknown."""
    if state is UNKNOWN:
        return None
    if state is MISSING:
        return False
    assert isinstance(state, Found)
    status = state.item.get("status", {})
    if status.get("privacyStatus") == "private":
        return False
    # embeddable absent = unknown metadata: default True, as the pipeline does.
    return bool(status.get("embeddable", True))


def data_files() -> list[Path]:
    """All per-season highlight JSON files (highlights/{slug}/{season}/{stem}.json),
    excluding the top-level summary.json."""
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


def prune_file(data: dict, states: dict, rel, stats: dict) -> bool:
    """Apply the rule to one file's matches in place. True when it changed."""
    file_changed = False
    for match in data.get("matches", []):
        videos = match.get("videos", []) or []
        if len(videos) < 2:
            continue  # a single clip is never dropped (see rule)

        flags = []
        for v in videos:
            vid = v.get("video_id", "")
            flags.append(True if not vid else is_embeddable(states.get(vid, UNKNOWN)))
        if any(f is None for f in flags):
            stats["skipped_unknown"] += 1
            continue  # never act on an unknown status

        has_embeddable = any(flags)
        has_blocked = not all(flags)
        if not (has_embeddable and has_blocked):
            continue  # all-good or all-blocked → leave untouched

        kept = [v for v, ok in zip(videos, flags) if ok]
        removed = [v for v, ok in zip(videos, flags) if not ok]

        home = match.get("home_team", "?")
        away = match.get("away_team", "?")
        date = match.get("date", "?")
        print(f"\n{rel} — {home} vs {away} ({date}):")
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
    # Old oEmbed politeness delay; accepted so old command lines still work.
    ap.add_argument("--sleep", type=float, default=0.0, help=argparse.SUPPRESS)
    args = ap.parse_args(argv)

    # Match/title text and the summary glyphs may be non-ASCII; force UTF-8 so a
    # cp1252 console (Windows) doesn't crash on an accented name or a symbol.
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

    if not HIGHLIGHTS_DIR.exists():
        log.error(f"Highlights directory not found: {HIGHLIGHTS_DIR}")
        return 1

    files = data_files()
    if not files:
        log.info("No highlight data files found — nothing to do.")
        return 0
    api_key = os.environ.get("YOUTUBE_API_KEY", "").strip()
    if not api_key:
        log.error("YOUTUBE_API_KEY is not set - cannot read embeddability")
        return 1

    quota = quota or QuotaTracker(job=QUOTA_JOB)
    ids = candidate_ids(files)

    print("=" * 72)
    print("Prune embedding-disabled clips (videos.list status, shared quota tracker)")
    print("Rule: drop non-embeddable clips only when the match keeps >=1 embeddable")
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
        if prune_file(data, report.states, path.relative_to(HIGHLIGHTS_DIR), stats):
            changed_files.append(path)  # would-change, for the dry-run tally
            if not args.dry_run:
                data["generated_at"] = utc_now_iso()
                write_json_atomic(path, data)

    print()
    print("=" * 72)
    print("Summary")
    print("=" * 72)
    print(f"  Unique videos probed (videos.list): {len(ids)}")
    print(f"  Non-embeddable clips removed:    {stats['removed']}")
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
