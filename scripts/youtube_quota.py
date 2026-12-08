"""Shared YouTube Data API quota tracking for every job that spends units.

One quota pool (one API key) is shared by the incremental fetch, the backfills
and the diagnostic / discovery jobs. This module is the only place that counts
it. Every YouTube call goes through a ``QuotaTracker``:

    quota = QuotaTracker(job="gap-finder")
    quota.check("playlistItems.list")          # before the call: refuses (raises
                                                # QuotaCapReached) if it would break
                                                # this job's budget or the fetch reserve
    resp = requests.get(...)
    quota.increment(method="playlistItems.list")  # after the call: records the units

**The quota day** is YouTube's: it resets at midnight America/Los_Angeles
(08:00 UTC in winter / PST, 07:00 UTC in summer / PDT), never at UTC midnight.

**Files**
  * ``highlights/quota-tracker.json`` (committed): the day's units per job and per
    API method, plus a short history. Scripts only READ it; it is written only by
    ``scripts/quota_sync.py``, which adds this run's units to the copy on
    ``origin/main`` and pushes a ``[skip ci]`` commit (retrying on a race), so two
    runners never overwrite each other's units.
  * ``highlights/.quota-run.json`` (git-ignored): the units THIS runner has spent,
    by day / job / method. Every process of a job appends to it; quota_sync.py
    commits it and clears it.
  * ``quota-config.json`` (repo root, config): the daily limit, the reserve kept for
    the incremental fetch, every job's budget and the unit cost of each method.

**Rules** for a call of ``cost`` units by job J on day D (``check``):
  1. J's units today + cost <= J's budget;
  2. all jobs' units today + cost <= daily_limit;
  3. unless J is the fetch job: all jobs' units today + cost
     <= daily_limit - (fetch_reserve - fetch's units today, if positive),
     i.e. no other job eats into what is left of the fetch reserve.
A job not listed in the config has no budget, so every call is refused.

Pure standard library; it must not import highlights_common (which re-exports
it). Windows Python ships no tz database, so the Pacific offset is computed from
the US DST rule directly.
"""
from __future__ import annotations

import json
import logging
import os
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

log = logging.getLogger(__name__)

REPO_ROOT = Path(__file__).resolve().parent.parent
QUOTA_TRACKER_PATH = REPO_ROOT / "highlights" / "quota-tracker.json"
QUOTA_RUN_PATH = REPO_ROOT / "highlights" / ".quota-run.json"
QUOTA_CONFIG_PATH = REPO_ROOT / "quota-config.json"

QUOTA_DAY_BASIS = "America/Los_Angeles"
TRACKER_SCHEMA_VERSION = 2
HISTORY_DAYS = 14          # past quota days kept in the tracker's "history"
LEGACY_JOB = "unattributed"  # units recorded before per-job tracking existed
LEGACY_METHOD = "unknown"

# YouTube Data API v3 list-method costs. quota-config.json "unit_costs" overrides.
DEFAULT_UNIT_COSTS = {
    "playlistItems.list": 1,
    "videos.list": 1,
    "channels.list": 1,
    "playlists.list": 1,
    "search.list": 100,
}


class QuotaCapReached(Exception):
    """Daily YouTube unit cap hit - save state and exit cleanly (exit 0)."""


# ── Pacific quota day ─────────────────────────────────────────────────────────


def _nth_sunday(year: int, month: int, n: int) -> int:
    """Day of the month of the n-th Sunday (n >= 1)."""
    first = datetime(year, month, 1).weekday()  # Monday = 0 ... Sunday = 6
    return 1 + (6 - first) % 7 + 7 * (n - 1)


def pacific_utc_offset(now: datetime) -> timedelta:
    """UTC offset of US Pacific time at the aware instant `now`.

    US rule (since 2007): PDT (-7h) from the second Sunday of March 02:00 PST
    (10:00 UTC) until the first Sunday of November 02:00 PDT (09:00 UTC);
    PST (-8h) otherwise.
    """
    now = now.astimezone(timezone.utc)
    y = now.year
    dst_start = datetime(y, 3, _nth_sunday(y, 3, 2), 10, tzinfo=timezone.utc)
    dst_end = datetime(y, 11, _nth_sunday(y, 11, 1), 9, tzinfo=timezone.utc)
    return timedelta(hours=-7) if dst_start <= now < dst_end else timedelta(hours=-8)


def youtube_quota_day(now: datetime | None = None) -> str:
    """The YouTube quota day (US Pacific calendar date) at `now`, YYYY-MM-DD."""
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    return (now.astimezone(timezone.utc) + pacific_utc_offset(now)).strftime("%Y-%m-%d")


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ── File helpers (local copies: no highlights_common import) ─────────────────


def _load_json(path: Path) -> dict | None:
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else None
    except FileNotFoundError:
        return None
    except (json.JSONDecodeError, OSError) as exc:
        log.warning(f"Could not read {path}: {exc}")
        return None


def _write_json_atomic(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp.json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(dumps_tracker(data))
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def dumps_tracker(data: dict) -> str:
    """The tracker's on-disk form (2-space JSON + newline, like the other cache files)."""
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


# ── Config ────────────────────────────────────────────────────────────────────


def load_config(path: Path | None = None) -> dict:
    """quota-config.json, normalised. Missing or malformed -> every job refused
    except none: a fail-safe config with no budgets (logged loudly)."""
    raw = _load_json(path or QUOTA_CONFIG_PATH)
    if raw is None:
        log.error("quota-config.json missing or unreadable - every YouTube call will be refused")
        raw = {}
    costs = dict(DEFAULT_UNIT_COSTS)
    costs.update({k: int(v) for k, v in (raw.get("unit_costs") or {}).items()
                  if isinstance(v, (int, float)) and not isinstance(v, bool)})
    jobs = {}
    for name, val in (raw.get("jobs") or {}).items():
        budget = val.get("budget") if isinstance(val, dict) else val
        if isinstance(budget, (int, float)) and not isinstance(budget, bool) and budget >= 0:
            jobs[name] = int(budget)
    return {
        "daily_limit": int(raw.get("daily_limit") or 0),
        "fetch_job": str(raw.get("fetch_job") or "fetch-highlights"),
        "fetch_reserve": int(raw.get("fetch_reserve") or 0),
        "jobs": jobs,
        "unit_costs": costs,
    }


# ── Day / job / method maps ───────────────────────────────────────────────────
#
# A "days map" is {day: {job: {method: units}}}; trackers and run files are
# converted to and from it so merging is plain addition.


def _add(days: dict, day: str, job: str, method: str, units: int) -> None:
    if units:
        m = days.setdefault(day, {}).setdefault(job, {})
        m[method] = m.get(method, 0) + int(units)


def _jobs_block_to_methods(jobs: dict) -> dict:
    out: dict = {}
    for job, rec in (jobs or {}).items():
        if not isinstance(rec, dict):
            continue
        methods = rec.get("methods")
        if isinstance(methods, dict) and methods:
            out[job] = {m: int(u) for m, u in methods.items() if isinstance(u, (int, float))}
        elif isinstance(rec.get("units"), (int, float)) and rec["units"]:
            out[job] = {LEGACY_METHOD: int(rec["units"])}
    return out


def _stored_day(data: dict) -> str | None:
    """The Pacific quota day a tracker's top-level count belongs to.

    Files written before the Pacific switch hold a UTC date; for those, the
    Pacific day of `last_updated` decides (units since the last Pacific midnight
    are kept, a count from the previous Pacific day is not carried over).
    """
    if data.get("day_basis") == QUOTA_DAY_BASIS:
        return data.get("date")
    try:
        last = datetime.fromisoformat(str(data["last_updated"]).replace("Z", "+00:00"))
    except (KeyError, ValueError):
        return None
    if last.tzinfo is None:
        last = last.replace(tzinfo=timezone.utc)
    return youtube_quota_day(last)


def tracker_days(data: dict | None) -> dict:
    """A tracker file (any version) as a days map. A count without a per-job
    breakdown (the pre-v2 file) is kept under the "unattributed" job."""
    days: dict = {}
    if not data:
        return days
    for day, rec in (data.get("history") or {}).items():
        if isinstance(rec, dict):
            for job, methods in _jobs_block_to_methods(rec.get("jobs")).items():
                for m, u in methods.items():
                    _add(days, day, job, m, u)
    day = _stored_day(data)
    if day:
        per_job = _jobs_block_to_methods(data.get("jobs"))
        attributed = sum(sum(m.values()) for m in per_job.values())
        legacy = int(data.get("units_used") or 0) - attributed
        for job, methods in per_job.items():
            for m, u in methods.items():
                _add(days, day, job, m, u)
        if legacy > 0:
            _add(days, day, LEGACY_JOB, LEGACY_METHOD, legacy)
    return days


def merge_days(*maps: dict) -> dict:
    """Sum of days maps (the additive merge of two runs' units)."""
    out: dict = {}
    for days in maps:
        for day, jobs in (days or {}).items():
            for job, methods in (jobs or {}).items():
                for m, u in (methods or {}).items():
                    _add(out, day, job, m, int(u))
    return out


def _jobs_block(jobs: dict) -> dict:
    return {
        job: {"units": sum(methods.values()), "methods": dict(sorted(methods.items()))}
        for job, methods in sorted(jobs.items())
    }


def days_to_tracker(days: dict, now: datetime | None = None) -> dict:
    """A days map as the v2 tracker file: the latest day at the top level (with
    the v1 keys date / day_basis / units_used / last_updated unchanged in
    meaning), earlier days under "history" (last HISTORY_DAYS days)."""
    today = youtube_quota_day(now)
    current = max([today, *days.keys()])
    cur_jobs = days.get(current, {})
    history = {}
    for day in sorted(days, reverse=True):
        if day >= current:
            continue
        if len(history) >= HISTORY_DAYS:
            break
        jobs = days[day]
        history[day] = {
            "units_used": sum(sum(m.values()) for m in jobs.values()),
            "jobs": _jobs_block(jobs),
        }
    return {
        "schema_version": TRACKER_SCHEMA_VERSION,
        "date": current,
        "day_basis": QUOTA_DAY_BASIS,
        "units_used": sum(sum(m.values()) for m in cur_jobs.values()),
        "last_updated": utc_now_iso(),
        "jobs": _jobs_block(cur_jobs),
        "history": dict(sorted(history.items(), reverse=True)),
    }


def merge_tracker(tracker: dict | None, run_days: dict, now: datetime | None = None) -> dict:
    """Add a run's units (days map) to a tracker file's content: never overwrites."""
    return days_to_tracker(merge_days(tracker_days(tracker), run_days), now)


def load_run_days(path: Path | None = None) -> dict:
    data = _load_json(path or QUOTA_RUN_PATH) or {}
    return merge_days(data.get("days") or {})


def save_run_days(days: dict, path: Path | None = None) -> None:
    _write_json_atomic(path or QUOTA_RUN_PATH, {
        "_comment": "This runner's YouTube units, not yet committed. Written by "
                    "youtube_quota.QuotaTracker; committed into quota-tracker.json "
                    "and cleared by scripts/quota_sync.py. Git-ignored.",
        "days": days,
    })


# ── Tracker ───────────────────────────────────────────────────────────────────


class QuotaTracker:
    """Counts one job's YouTube units against the shared quota day.

    ``units_used`` is the day's total across ALL jobs (committed tracker + this
    runner's unsynced units); ``job_units`` is this job's share of it.
    """

    def __init__(
        self,
        now: datetime | None = None,
        *,
        job: str | None = None,
        config: dict | None = None,
        tracker_path: Path | None = None,
        run_path: Path | None = None,
    ) -> None:
        self.job = job or os.environ.get("QUOTA_JOB") or LEGACY_JOB
        self.config = config if config is not None else load_config()
        self._now = now  # fixed clock (tests); None = real time per call
        self._tracker_path = tracker_path or QUOTA_TRACKER_PATH
        self._run_path = run_path or QUOTA_RUN_PATH
        self._base = tracker_days(_load_json(self._tracker_path))   # committed units
        self._prior = load_run_days(self._run_path)                 # earlier processes, same runner
        self._run: dict = {}                                        # this process
        self.date = self._day()
        if self.job not in self.config["jobs"]:
            log.error(f"Quota: job {self.job!r} has no budget in quota-config.json - "
                      "every YouTube call will be refused")

    # -- clock / totals -------------------------------------------------------

    def _day(self) -> str:
        return youtube_quota_day(self._now)

    def _today(self) -> dict:
        return merge_days(self._base, self._prior, self._run).get(self._day(), {})

    @property
    def units_used(self) -> int:
        """All jobs' units on the current quota day."""
        return sum(sum(m.values()) for m in self._today().values())

    @property
    def job_units(self) -> int:
        """This job's units on the current quota day."""
        return self.units_for(self.job)

    def units_for(self, job: str) -> int:
        """A job's units today. The fetch job also counts the "unattributed"
        units of a pre-v2 tracker (before per-job tracking nearly all units were
        fetch's), so on the switch-over day fetch stops where it always did."""
        today = self._today()
        units = sum(today.get(job, {}).values())
        if job == self.config["fetch_job"] and job != LEGACY_JOB:
            units += sum(today.get(LEGACY_JOB, {}).values())
        return units

    @property
    def run_units(self) -> int:
        """Units this process recorded (any day)."""
        return sum(sum(sum(m.values()) for m in jobs.values()) for jobs in self._run.values())

    @property
    def budget(self) -> int:
        return self.config["jobs"].get(self.job, 0)

    def cost(self, method: str) -> int:
        try:
            return int(self.config["unit_costs"][method])
        except KeyError:
            raise ValueError(f"unknown YouTube method {method!r}") from None

    # -- the check --------------------------------------------------------------

    def remaining(self) -> int:
        """Units this job may still spend now (0 = stop)."""
        cfg = self.config
        total = self.units_used
        left = min(self.budget - self.job_units, cfg["daily_limit"] - total)
        if self.job != cfg["fetch_job"]:
            reserve_left = max(0, cfg["fetch_reserve"] - self.units_for(cfg["fetch_job"]))
            left = min(left, cfg["daily_limit"] - reserve_left - total)
        return max(0, left)

    def refusal(self, method: str = "playlistItems.list", cost: int | None = None) -> str | None:
        """Why a call would be refused, or None when it may go ahead."""
        cost = self.cost(method) if cost is None else cost
        cfg = self.config
        total = self.units_used
        if self.job not in cfg["jobs"]:
            return f"job {self.job!r} has no budget in quota-config.json"
        if self.job_units + cost > self.budget:
            return (f"{self.job} budget: {self.job_units}+{cost} > {self.budget} units")
        if total + cost > cfg["daily_limit"]:
            return f"daily limit: {total}+{cost} > {cfg['daily_limit']} units"
        if self.job != cfg["fetch_job"]:
            reserve_left = max(0, cfg["fetch_reserve"] - self.units_for(cfg["fetch_job"]))
            ceiling = cfg["daily_limit"] - reserve_left
            if total + cost > ceiling:
                return (f"fetch reserve: {total}+{cost} > {ceiling} units "
                        f"({reserve_left} still held for {cfg['fetch_job']})")
        return None

    def can_spend(self, method: str = "playlistItems.list", cost: int | None = None) -> bool:
        return self.refusal(method, cost) is None

    def check(self, method: str = "playlistItems.list", cost: int | None = None) -> None:
        """Call BEFORE a YouTube request: raises QuotaCapReached when it would
        break this job's budget, the daily limit or the fetch reserve."""
        why = self.refusal(method, cost)
        if why:
            raise QuotaCapReached(f"quota refused {method}: {why}")

    # -- recording ----------------------------------------------------------------

    def increment(self, cap: int | None = None, *, method: str = "playlistItems.list",
                  cost: int | None = None) -> None:
        """Record a call's units (after the request). Raises QuotaCapReached once
        the job has nothing left (or this job's units reach ``cap``, the
        caller's own legacy ceiling), so the caller stops as before."""
        cost = self.cost(method) if cost is None else cost
        _add(self._run, self._day(), self.job, method, cost)
        self._persist()
        if self.remaining() <= 0:
            raise QuotaCapReached(f"{self.summary()} - quota stop")
        if cap is not None and self.job_units >= cap:
            raise QuotaCapReached(f"{self.job_units}/{cap} units - cap reached")

    def _persist(self) -> None:
        try:
            save_run_days(merge_days(self._prior, self._run), self._run_path)
        except OSError as exc:  # recording must never crash a run
            log.warning(f"Quota: could not write {self._run_path}: {exc}")

    @property
    def over_incremental_cap(self) -> bool:
        """True when this job may spend nothing more today (name kept for callers)."""
        return self.remaining() <= 0

    def summary(self) -> str:
        return (f"Quota [{self.job}] day {self._day()}: {self.job_units}/{self.budget} job units, "
                f"{self.units_used}/{self.config['daily_limit']} all jobs, "
                f"{self.run_units} this run, {self.remaining()} left for this job")

    def rebase(self, tracker: dict) -> None:
        """After quota_sync committed this runner's units: the committed tracker
        now holds them, so count from it and start a fresh run record."""
        self._base = tracker_days(tracker)
        self._prior = {}
        self._run = {}


# ── Helpers for call sites that may get a test double ─────────────────────────


def quota_check(quota, method: str) -> None:
    """quota.check(method) when the tracker supports it (test doubles may not)."""
    check = getattr(quota, "check", None)
    if callable(check):
        check(method)


def quota_record(quota, cap, method: str) -> None:
    """quota.increment for the real tracker (with the method); test doubles get
    the old ``increment(cap)`` call. Wrappers that forward the method (the scan's
    ScanQuota) set ``accepts_method = True``."""
    if isinstance(quota, QuotaTracker) or getattr(quota, "accepts_method", False):
        quota.increment(cap, method=method)
    else:
        quota.increment(cap)
