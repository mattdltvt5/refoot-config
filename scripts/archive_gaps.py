#!/usr/bin/env python3
"""archive_gaps.py - weekly retry of past seasons' matches with no clip.

Scheduled by .github/workflows/archive-gaps.yml (weekly) and dispatchable by
hand. Runs the alternatives pass in archive mode (highlight_alternatives.py,
``archive=True``): every competition's last season (ARCHIVE_PAST_SEASONS; the
summer tournaments' last edition stays in the fetch's pass), only FINISHED
matches with no clip at all, and only when due() says so - once, then once more
when the competition's sources, a team's club channel or title alias, or the
title rules change. So the next alias / rule / source fix reaches the archive
without anyone running a backfill.

Searches go BACKFILL_MAX_YT_PAGES deep with one page cache for the run: a
season-old clip sits past the fetch's 10-page cap (2026-12-09: UCL 2025's
Paphos v Bayern and Inter v Slavia, in the clubs' uploads).

YouTube: playlistItems.list / videos.list only, inside ARCHIVE_BUDGET (default
1,000 units) and the job "archive-gaps" budget in quota-config.json (never the
fetch reserve). Writes only highlights/ (the workflow commits it [skip ci]).

Environment: YOUTUBE_API_KEY; optional ARCHIVE_BUDGET.
"""
import logging
import os
import sys

from highlights_common import (
    BACKFILL_CAP,
    QuotaCapReached,
    QuotaTracker,
    generate_summary,
    load_sources,
)
from highlight_alternatives import find_alternatives

# Job key in quota-config.json / quota-tracker.json (the workflow file name).
QUOTA_JOB = "archive-gaps"
DEFAULT_BUDGET = 1_000
log = logging.getLogger(__name__)


def budget_from_env() -> int:
    raw = os.environ.get("ARCHIVE_BUDGET", "").strip()
    try:
        return max(0, int(raw)) if raw else DEFAULT_BUDGET
    except ValueError:
        log.warning(f"ARCHIVE_BUDGET={raw!r} is not a number - using {DEFAULT_BUDGET}")
        return DEFAULT_BUDGET


def run(yt_key: str, quota, config: dict, budget: int) -> int:
    """One archive pass; returns the number of files written."""
    written: list = []
    try:
        written = find_alternatives(
            yt_key, quota, BACKFILL_CAP, config,
            catchup_units=budget, catchup_ceiling=budget, archive=True,
        )
    except QuotaCapReached as exc:
        log.info(f"Quota cap reached during the archive pass: {exc}")
    return len(written)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    yt_key = os.environ.get("YOUTUBE_API_KEY", "").strip()
    if not yt_key:
        log.error("YOUTUBE_API_KEY is not set")
        sys.exit(1)
    budget = budget_from_env()
    quota = QuotaTracker(job=QUOTA_JOB)
    n = run(yt_key, quota, load_sources(), budget)
    if n:
        generate_summary()
    log.info(f"Archive gaps: {n} file(s) written; {quota.summary()}.")


if __name__ == "__main__":
    main()
