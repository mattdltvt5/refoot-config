"""Batch video status from the YouTube Data API (videos.list), for the one-off
clean-up passes (strip_region_restricted.py, prune_non_embeddable.py).

Each video comes back in one of three states:

- ``Found(item)``: the API returned it; ``item`` is the raw videos.list item
  (only the parts asked for).
- ``MISSING``: its batch succeeded but the API did not return it, so the video
  was removed (or the id is invalid).
- ``UNKNOWN``: its batch failed (network error, HTTP error) or was never sent
  because the job's quota budget ran out. Callers must not act on it: an API
  error or a budget stop never removes, restricts or prunes anything.

Every call goes through the shared quota tracker (scripts/youtube_quota.py):
checked before, recorded after (1 unit per batch of up to 50 ids). A
QuotaCapReached stops the remaining batches; they are UNKNOWN.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

import requests

from youtube_quota import QuotaCapReached

YT_VIDEOS = "https://www.googleapis.com/youtube/v3/videos"
BATCH = 50

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Found:
    item: dict


class _State:
    def __init__(self, name: str):
        self.name = name

    def __repr__(self) -> str:
        return self.name


MISSING = _State("MISSING")
UNKNOWN = _State("UNKNOWN")


@dataclass
class StatusReport:
    states: dict            # video_id -> Found | MISSING | UNKNOWN
    batches_ok: int = 0
    batches_failed: int = 0
    budget_stop: str | None = None   # why the budget stopped the run, if it did

    def count(self, state) -> int:
        if state is Found:
            return sum(isinstance(s, Found) for s in self.states.values())
        return sum(s is state for s in self.states.values())


def fetch_video_status(video_ids, api_key: str, quota, *, part: str, fields: str,
                       session: "requests.Session | None" = None) -> StatusReport:
    """videos.list for ``video_ids`` in batches of 50 (order kept, duplicates
    dropped). ``part``/``fields`` are passed through. Never raises for API
    trouble: failures become UNKNOWN."""
    http = session or requests.Session()
    ids = list(dict.fromkeys(v for v in video_ids if v))
    report = StatusReport(states={v: UNKNOWN for v in ids})
    for start in range(0, len(ids), BATCH):
        batch = ids[start:start + BATCH]
        try:
            quota.check("videos.list")
        except QuotaCapReached as exc:
            report.budget_stop = str(exc)
            log.warning(f"Quota budget reached - {len(ids) - start} video(s) left unchecked: {exc}")
            break
        try:
            resp = http.get(YT_VIDEOS, params={"part": part, "id": ",".join(batch),
                                               "key": api_key, "fields": fields},
                            timeout=15)
        except requests.RequestException as exc:
            report.batches_failed += 1
            log.warning(f"videos.list network error ({len(batch)} ids left unknown): {exc}")
            continue
        try:
            # A response came back: YouTube charged the unit.
            quota.increment(method="videos.list")
        except QuotaCapReached as exc:
            report.budget_stop = str(exc)   # this batch is still used; no more are sent
        if resp.status_code != 200:
            report.batches_failed += 1
            log.warning(f"videos.list HTTP {resp.status_code} ({len(batch)} ids left unknown)")
            if resp.status_code == 403:      # quotaExceeded / forbidden: stop for the day
                report.budget_stop = report.budget_stop or "YouTube HTTP 403 on videos.list"
                break
            continue
        try:
            items = resp.json().get("items", [])
        except ValueError:
            report.batches_failed += 1
            log.warning("videos.list returned invalid JSON (batch left unknown)")
            continue
        report.batches_ok += 1
        returned = {it.get("id"): it for it in items if it.get("id")}
        for vid in batch:
            report.states[vid] = Found(returned[vid]) if vid in returned else MISSING
        if report.budget_stop:
            break
    return report
