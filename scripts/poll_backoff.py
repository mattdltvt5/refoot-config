"""Round backoff for the incremental highlights run (fetch_highlights.py).

The run is dispatched every 5 minutes. Without backoff it re-searched every
incomplete round on every run, including old rounds whose clips never arrive:
on 2026-12-05 those re-checks spent the 8,000-unit daily cap by 19:21 UTC and a
LaLiga highlight uploaded that evening was only found after the 08:00 UTC reset.

Here a round is checked on every run while its newest finished match is under
24 hours old, then progressively less often (tiers in
highlights_common.HIGHLIGHTS_BACKOFF, overridable per competition), and never
once it is older than the last tier: that is left to the backfill workflow.
Due rounds are processed newest first, so if the cap is hit mid-run the
freshest matches were already searched.

Age comes from each match's own kickoff (plus an estimated match length),
never from a season date window: a tournament round played across New Year is
aged like any other.

State: highlights/poll-state.json, ``{"rounds": {key: {"last_checked", "clips"}}}``
keyed ``"{competition}/{season}/{stem}"``. Committed with the cache. A missing or
unreadable file means every round counts as never checked (fail open: a clip is
never missed because of lost state). Rounds in the every-run tier only update
their entry when their clip count changes, so a quiet run leaves the file
byte-identical and the commit gate can still skip timestamp-only commits.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

from highlights_common import COMPETITION_CONFIG, HIGHLIGHTS_BACKOFF, write_json_atomic

log = logging.getLogger(__name__)

STATE_VERSION = 1


# ── Config ────────────────────────────────────────────────────────────────────

def backoff_config(comp_name: str) -> dict:
    """HIGHLIGHTS_BACKOFF with the competition's "highlights_backoff" overrides."""
    override = (COMPETITION_CONFIG.get(comp_name) or {}).get("highlights_backoff") or {}
    return {**HIGHLIGHTS_BACKOFF, **override}


def tier_label(every_minutes: int) -> str:
    """"every run", "1h", "6h", "24h", "90m"."""
    if every_minutes <= 0:
        return "every run"
    if every_minutes % 60 == 0:
        return f"{every_minutes // 60}h"
    return f"{every_minutes}m"


# ── Age ───────────────────────────────────────────────────────────────────────

def _parse_utc(value) -> datetime | None:
    if not value or not isinstance(value, str):
        return None
    try:
        t = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def match_finish(fixture: dict, finish_offset: timedelta) -> datetime | None:
    """Estimated full time of one match, from its own timestamp: kickoff (or
    utcDate) + finish_offset. With only a calendar date, the END of that day
    (errs towards younger, i.e. checked more often). None if it has neither."""
    kickoff = _parse_utc(fixture.get("kickoff")) or _parse_utc(fixture.get("utcDate"))
    if kickoff is not None:
        return kickoff + finish_offset
    date = fixture.get("date")
    if isinstance(date, str) and len(date) >= 10:
        try:
            day = datetime.strptime(date[:10], "%Y-%m-%d").replace(tzinfo=timezone.utc)
        except ValueError:
            return None
        return day + timedelta(days=1)
    return None


def latest_finish(fixtures: list[dict], finish_offset: timedelta) -> datetime | None:
    """The round's most recent FINISHED match's estimated full time.

    The incremental run's fixtures are finished matches already; a record that
    says otherwise (postponed, cancelled) is ignored, so a round with a match
    moved to a later date is aged by the matches actually played - and the day
    the rescheduled match finishes, it becomes the newest and the round is
    young again. Records without a status count as finished."""
    times = [
        t for t in (
            match_finish(f, finish_offset)
            for f in fixtures
            if f.get("status") in (None, "", "FINISHED")
        )
        if t is not None
    ]
    return max(times) if times else None


def tier_for_age(age: timedelta, tiers: list[dict]) -> dict | None:
    """The first tier with age < max_age_hours; None past the last (backfill).
    Boundaries belong to the older tier: exactly 24 h is hourly, exactly 14 d is
    backfill. A negative age (clock skew) is the youngest tier."""
    for tier in tiers:
        if age < timedelta(hours=tier["max_age_hours"]):
            return tier
    return None


# ── State ─────────────────────────────────────────────────────────────────────

def round_key(comp_name: str, season, stem: str) -> str:
    return f"{comp_name}/{season}/{stem}"


def load_poll_state(path: Path) -> dict:
    """{key: entry}; {} (every round never checked) if missing or unreadable."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        rounds = data.get("rounds")
        if not isinstance(rounds, dict):
            raise ValueError("no rounds object")
        return {k: v for k, v in rounds.items() if isinstance(v, dict)}
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, AttributeError) as e:
        log.warning(f"poll-state unreadable ({e}) - checking every round this run")
        return {}


def save_poll_state(path: Path, rounds: dict) -> bool:
    """Write the state if it differs from the file. True when written."""
    payload = {"version": STATE_VERSION,
               "rounds": {k: rounds[k] for k in sorted(rounds)}}
    try:
        if json.loads(Path(path).read_text(encoding="utf-8")) == payload:
            return False
    except (OSError, ValueError):
        pass
    write_json_atomic(Path(path), payload)
    return True


def is_due(entry: dict | None, every_minutes: int, now: datetime) -> bool:
    """Every-run tier, never checked, or last check at least every_minutes ago.
    An unreadable timestamp counts as never checked."""
    if every_minutes <= 0 or not entry:
        return True
    last = _parse_utc(entry.get("last_checked"))
    if last is None:
        return True
    return now - last >= timedelta(minutes=every_minutes)


def record_check(rounds: dict, key: str, clips: int, every_minutes: int,
                 now: datetime) -> None:
    """Note that [key] was searched now and holds [clips] videos.

    Throttled tiers always record the time (that is what spaces their checks).
    The every-run tier records only a new round or a changed clip count: its
    time isn't needed until it ages into a throttled tier (then a stale time
    just means one prompt check), and rewriting it every run would make every
    run a data commit."""
    entry = rounds.get(key)
    if every_minutes <= 0 and entry and entry.get("clips") == clips:
        return
    rounds[key] = {
        "last_checked": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "clips": clips,
    }


# ── Planning ──────────────────────────────────────────────────────────────────

@dataclass
class RoundPlan:
    key: str
    comp_name: str
    stem: str
    latest: datetime | None
    every_minutes: int
    payload: object = None     # caller's data for the round, returned untouched


@dataclass
class Plan:
    due: list = field(default_factory=list)              # RoundPlan, newest first
    skipped: dict = field(default_factory=dict)          # tier label -> count
    backfill: list = field(default_factory=list)         # RoundPlan left to backfill
    keep_keys: set = field(default_factory=set)          # state keys still in play


def plan_rounds(candidates, state: dict, now: datetime) -> Plan:
    """Split incomplete rounds into due (newest finished first), skipped by tier,
    and left to backfill.

    candidates: iterable of (comp_name, season, stem, fixtures, force, payload).
    force=True makes a round due whatever its tier (e.g. a guard just removed a
    cached video), unless it is past the backfill cutoff."""
    plan = Plan()
    for comp_name, season, stem, fixtures, force, payload in candidates:
        cfg = backoff_config(comp_name)
        offset = timedelta(minutes=cfg.get("finish_offset_minutes", 0))
        latest = latest_finish(fixtures, offset)
        key = round_key(comp_name, season, stem)
        if latest is None:
            # No usable timestamp: fail open, check it like a fresh round.
            rp = RoundPlan(key, comp_name, stem, None, 0, payload)
            plan.due.append(rp)
            plan.keep_keys.add(key)
            continue
        tier = tier_for_age(now - latest, cfg["tiers"])
        if tier is None:
            plan.backfill.append(RoundPlan(key, comp_name, stem, latest, -1, payload))
            continue
        every = int(tier.get("every_minutes", 0))
        rp = RoundPlan(key, comp_name, stem, latest, every, payload)
        plan.keep_keys.add(key)
        if force or is_due(state.get(key), every, now):
            plan.due.append(rp)
        else:
            label = tier_label(every)
            plan.skipped[label] = plan.skipped.get(label, 0) + 1
    far_future = datetime.max.replace(tzinfo=timezone.utc)
    plan.due.sort(key=lambda r: r.latest or far_future, reverse=True)
    return plan


def prune_state(state: dict, comps_seen, keep_keys: set) -> dict:
    """Drop entries for rounds of a competition fetched this run that are no
    longer pending (complete, or left to backfill). Competitions missing from
    this run (a provider error) keep theirs."""
    seen = set(comps_seen)
    return {
        k: v for k, v in state.items()
        if k in keep_keys or k.split("/", 1)[0] not in seen
    }


def summary_line(checked: int, plan: Plan, units_run: int, units_left: int) -> str:
    skipped_total = sum(plan.skipped.values())
    order = sorted(plan.skipped, key=lambda l: (len(l), l))
    by_tier = ", ".join(f"{l}: {plan.skipped[l]}" for l in order) or "none"
    return (
        f"Round backoff: {checked} round(s) checked, "
        f"{skipped_total} skipped by tier ({by_tier}), "
        f"{len(plan.backfill)} left to backfill; "
        f"{units_run} unit(s) spent this run, {units_left} left today"
    )
