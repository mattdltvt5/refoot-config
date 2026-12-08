#!/usr/bin/env python3
"""Detect push-notification events for favourite teams and send them.

Runs at the end of every ~5-minute fetch-highlights run, after all artifacts
have been rewritten and before the commit. It compares the match state the
pipeline just built (``build_home_index.build_index()`` in memory - leagues
plus UCL / World Cup / Euro) with the state committed at ``HEAD``
(``home-index/{season}/{YYYY-MM}.json``) and turns the differences into events:

  * ``kickoff``    - a match is live (IN_PLAY / PAUSED) within KICKOFF_WINDOW
                     of its scheduled kickoff and still goalless. Needs a live
                     status, so sources without one (TheSportsDB: UEL) never
                     produce it.
  * ``goal``       - a match's total score went up (live, or just finished).
  * ``disallowed`` - a match's total score went DOWN (VAR / data correction).
  * ``final``      - FINISHED with the same score for FINAL_SETTLE (15 min).
                     Final scores are sometimes corrected 5-15 minutes after
                     the whistle (e.g. 2-0 -> 1-0): replaying 19-20 Sep 2026,
                     3 of 43 results changed within ~10 min of full time. The
                     first time a final score is seen is recorded in the ledger
                     (an internal ``{id}:ft:{h}-{a}`` mark); a correction
                     restarts the wait.
  * ``highlights`` - a highlight video was attached to the match.

Every event has a stable ``key``; keys already in ``push-events/ledger.json``
are never emitted again (a failed push, a lagging artifact or a score flicker
can't produce duplicates). Only recent matches are considered, so a backfill
of old data can't flood users.

Each team in an event also carries ``short_display`` (a short name for later
notification copy), and goal / disallowed events carry ``home_before``,
``home_after``, ``away_before``, ``away_after`` (ints). The Cloud Function
doesn't read these yet; see README "Enriched notification events".

Every detected event is appended to ``push-events/events-{YYYY-MM}.jsonl``
with timing data.

``--mode log``: record only, nothing is sent.

``--mode send``: also POST the events to the ``pushEvents`` Cloud Function
(refoot_flutter functions/index.js) with ``Authorization: Bearer
$PUSH_EVENTS_SECRET``; the function sends one FCM notification per event to
the subscribers of both teams (and never sends an event twice). If the post
fails, the events wait in ``push-events/pending.json`` and are retried on the
next runs until they're too old to be useful (PENDING_MAX_AGE). Without the
secret in the environment, send mode falls back to log mode.

Never fails the pipeline: any error is logged and the script exits 0.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from season_paths import league_season_of_month  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
EVENTS_DIR = ROOT / "push-events"
LEDGER_PATH = EVENTS_DIR / "ledger.json"
PENDING_PATH = EVENTS_DIR / "pending.json"

PUSH_EVENTS_URL = os.environ.get(
    "PUSH_EVENTS_URL",
    "https://us-central1-refoot-highlights-app.cloudfunctions.net/pushEvents",
)
SECRET_ENV = "PUSH_EVENTS_SECRET"
# Events per POST (the function accepts up to 200).
SEND_CHUNK = 100
# An unsent event is dropped once it's this stale: a goal alert an hour late is
# noise, a highlights alert a few hours late is still useful.
PENDING_MAX_AGE = {
    "kickoff": timedelta(minutes=15),
    "goal": timedelta(minutes=30),
    "disallowed": timedelta(minutes=30),
    "final": timedelta(hours=2),
    "highlights": timedelta(hours=12),
}

LIVE = frozenset({"IN_PLAY", "PAUSED"})
FINISHED = "FINISHED"

# Only matches that kicked off within these windows produce events.
GOAL_WINDOW = timedelta(hours=6)        # goals / corrections / final result
# A kickoff alert only while the start is news: the first live sighting can lag
# the scheduled time (data delay, a late start), but not by more than this.
KICKOFF_WINDOW = timedelta(minutes=30)
HIGHLIGHTS_WINDOW = timedelta(hours=72)  # clips can arrive many hours later
# How long a final score must stay unchanged before the result is announced.
FINAL_SETTLE = timedelta(minutes=15)
# Ledger keys older than this are pruned (well past every window).
LEDGER_TTL = timedelta(days=4)

log = logging.getLogger("push_events")


# ── Pure core ───────────────────────────────────────────────────────────────────


def flatten(months: dict) -> dict[int, dict]:
    """{match_id: match (+ 'competition')} from a home-index month map.

    Accepts both the in-memory ``build_index()`` shape
    ``{ym: {date: [groups]}}`` and the file shape ``{ym: {'dates': {...}}}``.
    """
    out: dict[int, dict] = {}
    for month in months.values():
        dates = month.get("dates", month) if isinstance(month, dict) else {}
        for groups in dates.values():
            if not isinstance(groups, list):
                continue
            for g in groups:
                for m in g.get("matches", []):
                    mid = m.get("match_id")
                    if mid is not None:
                        out[mid] = {**m, "competition": g.get("competition")}
    return out


def _parse(utc: str | None) -> datetime | None:
    if not utc:
        return None
    try:
        return datetime.fromisoformat(utc.replace("Z", "+00:00"))
    except ValueError:
        return None


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _total(m: dict | None) -> int | None:
    if not m:
        return None
    h, a = m.get("homeScore"), m.get("awayScore")
    if h is None or a is None:
        return None
    return h + a


DISPLAY_NAMES_FILE = ROOT / "team-display-names.json"
_display_names: dict[str, str] | None = None


def display_names() -> dict[str, str]:
    """{team id: display name} from team-display-names.json - the curated list
    the app reads too, so notifications and match cards never drift. Missing or
    malformed file: no mapping (official names are used)."""
    global _display_names
    if _display_names is None:
        try:
            teams = json.loads(DISPLAY_NAMES_FILE.read_text(encoding="utf-8")).get("teams", {})
            _display_names = {str(k): v["display"] for k, v in teams.items()
                              if isinstance(v, dict) and isinstance(v.get("display"), str)
                              and v["display"].strip()}
        except (OSError, ValueError, AttributeError):
            _display_names = {}
    return _display_names


def _team(t: dict | None) -> dict:
    """A team for the notification payload: `name` is what to show (the
    curated display name, else the official one); `official` keeps the official
    name. Matching is by `id`, never by name."""
    t = t or {}
    official = t.get("name")
    out = {"id": t.get("id"), "name": display_names().get(str(t.get("id")), official)}
    if out["name"] != official:
        out["official"] = official
    # `short` fits a lock screen ("Leverkusen"): football-data's shortName,
    # unless that still carries a number (e.g. "1. FC Köln") - then the curated
    # display name, else nothing (the server falls back to `name`).
    short = t.get("shortName")
    if short and not any(ch.isdigit() for ch in short):
        out["short"] = short
    elif out["name"] != official:
        out["short"] = out["name"]
    return out


TOURNAMENT_GROUPS_DIR = ROOT / "tournament-groups"
_standings_short: dict[str, str] | None = None


def standings_short_names() -> dict[str, str]:
    """{team id: shortName} from the standings tables of the cached
    tournament-groups files (UCL / UEL / World Cup / Euro / Copa), the same
    files build_home_index reads the tournament matches from. Their match
    entries carry no shortName (so the home index falls back to the full
    name), but the standings do ("Man City"). Reads the per-season files
    ``{slug}/{season}.json``, newest season first, then the flat
    ``{slug}.json`` while it still exists, so the lookup keeps working once
    the flat paths are retired. Local files only; a missing or malformed file
    adds nothing."""
    global _standings_short
    if _standings_short is None:
        out: dict[str, str] = {}
        per_season = sorted(TOURNAMENT_GROUPS_DIR.glob("*/*.json"),
                            key=lambda q: (q.stem, q.parent.name), reverse=True)
        for path in per_season + sorted(TOURNAMENT_GROUPS_DIR.glob("*.json")):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            for group in (data.get("standings") or []) if isinstance(data, dict) else []:
                for row in (group.get("table") or []) if isinstance(group, dict) else []:
                    team = row.get("team") if isinstance(row, dict) else None
                    if not isinstance(team, dict) or team.get("id") is None:
                        continue
                    short = team.get("shortName")
                    if isinstance(short, str) and short.strip():
                        out.setdefault(str(team["id"]), short.strip())
        _standings_short = out
    return _standings_short


def _usable_short(short: object, official: object) -> str | None:
    """A short name worth showing: non-empty, not just the official name again,
    and without a number (e.g. "1. FC Köln" reads badly on a lock screen)."""
    if not isinstance(short, str) or not short.strip():
        return None
    short = short.strip()
    if short == official or any(ch.isdigit() for ch in short):
        return None
    return short


def _short_display(t: dict | None) -> str | None:
    """`short_display` for a team: the home index's shortName, else the
    standings' shortName (UCL / UEL teams), else the curated display name, else
    the official name. Always set when the team has a name. Not read by the
    Cloud Function yet (it still shows `short` / `name`)."""
    t = t or {}
    official = t.get("name")
    return (_usable_short(t.get("shortName"), official)
            or _usable_short(standings_short_names().get(str(t.get("id"))), official)
            or display_names().get(str(t.get("id")))
            or official)


def _int_score(v: object) -> int:
    """A score as an int; a missing score (before kickoff, or no previous
    state) is 0-0. 0 stays 0 - never treated as missing."""
    return 0 if v is None else int(v)


def _score_change(m: dict, p: dict | None) -> dict:
    """Both teams' scores before (the previous run's committed state) and after
    (this run). For a goal ruled out, `after` is below `before`: no clamping."""
    p = p or {}
    return {"home_before": _int_score(p.get("homeScore")),
            "home_after": _int_score(m.get("homeScore")),
            "away_before": _int_score(p.get("awayScore")),
            "away_after": _int_score(m.get("awayScore"))}


def _goals(m: dict, p: dict | None) -> dict:
    """Goals per side since the previous state (several can land between two
    5-minute checks): {'home': n, 'away': n}."""
    p = p or {}
    return {"home": max(0, (m.get("homeScore") or 0) - (p.get("homeScore") or 0)),
            "away": max(0, (m.get("awayScore") or 0) - (p.get("awayScore") or 0))}


def _scorer(m: dict, p: dict | None) -> str | None:
    """Which side scored since the previous state: 'home', 'away', 'both'
    (each scored between two checks), or None."""
    p = p or {}
    dh = (m.get("homeScore") or 0) - (p.get("homeScore") or 0)
    da = (m.get("awayScore") or 0) - (p.get("awayScore") or 0)
    if dh > 0 and da > 0:
        return "both"
    if dh > 0:
        return "home"
    if da > 0:
        return "away"
    return None


def _event(kind: str, key: str, m: dict, now: datetime) -> dict:
    ko = _parse(m.get("utcDate"))
    ev = {
        "key": key,
        "type": kind,
        "match_id": m.get("match_id"),
        "competition": m.get("competition"),
        "home": {**_team(m.get("homeTeam")), "short_display": _short_display(m.get("homeTeam"))},
        "away": {**_team(m.get("awayTeam")), "short_display": _short_display(m.get("awayTeam"))},
        "score": [m.get("homeScore"), m.get("awayScore")],
        "status": m.get("status"),
        "kickoff": m.get("utcDate"),
        "detected_at": _iso(now),
        # Minutes since kickoff - for measuring latency on a real matchday.
        "minutes_after_kickoff": round((now - ko).total_seconds() / 60) if ko else None,
    }
    if kind == "highlights":
        ev["video_id"] = m.get("videoId")
    return ev


def detect(prev: dict[int, dict], curr: dict[int, dict], now: datetime,
           ledger: dict[str, str]) -> tuple[list[dict], dict[str, str]]:
    """Events between two flattened states, plus internal ledger marks (when a
    final score was first seen). Pure: ``ledger`` is only read."""
    events: list[dict] = []
    marks: dict[str, str] = {}
    for mid, m in curr.items():
        ko = _parse(m.get("utcDate"))
        if ko is None or ko > now:
            continue
        age = now - ko
        p = prev.get(mid)
        status = m.get("status")
        h, a = m.get("homeScore"), m.get("awayScore")

        def emit(kind: str, key: str, **extra) -> None:
            if key not in ledger:
                events.append({**_event(kind, key, m, now), **extra})

        # Kickoff: live, recent and goalless (a first sighting that already has
        # a goal gets the goal alert instead). One per match (ledger key).
        if status in LIVE and age <= KICKOFF_WINDOW and not _total(m):
            emit("kickoff", f"{mid}:kickoff")

        if age <= GOAL_WINDOW:
            t_now, t_prev = _total(m), _total(p)
            if t_now is not None and (status in LIVE or status == FINISHED):
                if t_now > (t_prev or 0):
                    emit("goal", f"{mid}:goal:{h}-{a}", scorer=_scorer(m, p), goals=_goals(m, p),
                         **_score_change(m, p))
                elif t_prev is not None and t_now < t_prev:
                    emit("disallowed", f"{mid}:disallowed:{h}-{a}", **_score_change(m, p))
            # Final: once this final score has been seen unchanged for
            # FINAL_SETTLE (a correction gives a new mark and restarts the wait).
            if status == FINISHED and h is not None and a is not None:
                mark = f"{mid}:ft:{h}-{a}"
                seen = _parse(ledger.get(mark))
                if seen is None:
                    marks[mark] = _iso(now)
                elif now - seen >= FINAL_SETTLE:
                    emit("final", f"{mid}:final")

        if age <= HIGHLIGHTS_WINDOW and m.get("videoId") and not (p or {}).get("videoId"):
            emit("highlights", f"{mid}:highlights")
    events.sort(key=lambda e: (e["kickoff"] or "", e["match_id"] or 0, e["type"]))
    return events, marks


def update_ledger(ledger: dict[str, str], events: list[dict], now: datetime,
                  marks: dict[str, str] | None = None) -> dict[str, str]:
    """Add the events' keys and marks; drop keys older than LEDGER_TTL."""
    out = {k: v for k, v in ledger.items()
           if (_parse(v) or now) > now - LEDGER_TTL}
    out.update(marks or {})
    for e in events:
        out[e["key"]] = e["detected_at"]
    return dict(sorted(out.items()))


# ── I/O ───────────────────────────────────────────────────────────────────────


def _git_show(path: str) -> str | None:
    r = subprocess.run(["git", "show", f"HEAD:{path}"], cwd=ROOT,
                       capture_output=True, text=True, encoding="utf-8")
    return r.stdout if r.returncode == 0 else None


def months_around(now: datetime) -> list[str]:
    """The index months a recent-match window can touch (previous + current)."""
    first = now.replace(day=1)
    prev = (first - timedelta(days=1)).replace(day=1)
    return [prev.strftime("%Y-%m"), now.strftime("%Y-%m")]


def load_head_state(months: list[str]) -> dict[int, dict]:
    out: dict[str, dict] = {}
    for ym in months:
        text = _git_show(f"home-index/{league_season_of_month(ym)}/{ym}.json")
        if text:
            try:
                out[ym] = json.loads(text)
            except ValueError:
                log.warning("HEAD home-index/%s/%s.json unreadable",
                            league_season_of_month(ym), ym)
    return flatten(out)


def load_current_state(months: list[str]) -> dict[int, dict]:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import build_home_index  # noqa: E402  (pipeline module)

    built, _ = build_home_index.build_index()
    return flatten({ym: built[ym] for ym in months if ym in built})


def load_ledger() -> dict[str, str]:
    try:
        return json.loads(LEDGER_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def write_outputs(events: list[dict], ledger: dict[str, str], now: datetime) -> None:
    EVENTS_DIR.mkdir(exist_ok=True)
    if events:
        path = EVENTS_DIR / f"events-{now.strftime('%Y-%m')}.jsonl"
        with path.open("a", encoding="utf-8") as f:
            for e in events:
                f.write(json.dumps(e, ensure_ascii=False) + "\n")
    new = json.dumps(ledger, indent=1, ensure_ascii=False) + "\n"
    old = LEDGER_PATH.read_text(encoding="utf-8") if LEDGER_PATH.exists() else None
    if new != old:
        LEDGER_PATH.write_text(new, encoding="utf-8")


def prune_pending(pending: list[dict], now: datetime) -> list[dict]:
    """Drop unsent events that are too old to be worth sending."""
    out = []
    for e in pending:
        at = _parse(e.get("detected_at"))
        limit = PENDING_MAX_AGE.get(e.get("type"), timedelta(minutes=30))
        if at is not None and now - at <= limit:
            out.append(e)
    return out


def post_events(events: list[dict], url: str, secret: str, http=None) -> dict:
    """POST events to the pushEvents function in chunks. Raises on any failure.
    Returns the summed {sent, duplicate, invalid}."""
    if http is None:
        import requests as http  # noqa: PLC0415 (pipeline dependency)
    total = {"sent": 0, "duplicate": 0, "invalid": 0}
    for i in range(0, len(events), SEND_CHUNK):
        r = http.post(
            url,
            json={"events": events[i:i + SEND_CHUNK]},
            headers={"Authorization": f"Bearer {secret}"},
            timeout=30,
        )
        if r.status_code != 200:
            raise RuntimeError(f"pushEvents HTTP {r.status_code}: {r.text[:200]}")
        for k, v in r.json().items():
            total[k] = total.get(k, 0) + v
    return total


def load_pending() -> list[dict]:
    try:
        data = json.loads(PENDING_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def write_pending(pending: list[dict]) -> None:
    EVENTS_DIR.mkdir(exist_ok=True)
    new = json.dumps(pending, indent=1, ensure_ascii=False) + "\n"
    old = PENDING_PATH.read_text(encoding="utf-8") if PENDING_PATH.exists() else None
    if new != old:
        PENDING_PATH.write_text(new, encoding="utf-8")


def deliver(events: list[dict], now: datetime, secret: str, http=None) -> list[dict]:
    """Send this run's events plus any still-fresh unsent ones; return what's
    left unsent (empty on success)."""
    outbox = prune_pending(load_pending(), now) + events
    if not outbox:
        return []
    try:
        result = post_events(outbox, PUSH_EVENTS_URL, secret, http=http)
        log.info("sent %d event(s) to pushEvents: %s", len(outbox), result)
        return []
    except Exception as exc:  # keep them for the next run
        log.warning("pushEvents failed (%s); %d event(s) kept for retry", exc, len(outbox))
        return outbox


# This run's detected events, between the detect step (before the commit)
# and the deliver step (after the push). Deliberately NOT committed
# (.gitignore): only events that failed to send are kept, in pending.json.
RUN_OUTBOX_PATH = EVENTS_DIR / ".outbox-run.json"


def _dedupe(events: list[dict]) -> list[dict]:
    out, seen = [], set()
    for e in events:
        if e.get("key") in seen:
            continue
        seen.add(e.get("key"))
        out.append(e)
    return out


def write_run_outbox(events: list[dict]) -> None:
    EVENTS_DIR.mkdir(exist_ok=True)
    RUN_OUTBOX_PATH.write_text(json.dumps(events, ensure_ascii=False) + "\n", encoding="utf-8")


def load_run_outbox() -> list[dict]:
    try:
        data = json.loads(RUN_OUTBOX_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def deliver_pending(now: datetime, secret: str, http=None) -> list[dict]:
    """Send earlier unsent events (pending.json) plus this run's (the run
    outbox), after the data is pushed; return what's left unsent."""
    outbox = _dedupe(prune_pending(load_pending(), now) + prune_pending(load_run_outbox(), now))
    RUN_OUTBOX_PATH.unlink(missing_ok=True)
    if not outbox:
        log.info("outbox empty - nothing to send")
        return []
    try:
        result = post_events(outbox, PUSH_EVENTS_URL, secret, http=http)
        log.info("sent %d event(s) to pushEvents: %s", len(outbox), result)
        return []
    except Exception as exc:  # keep them for the next run
        log.warning("pushEvents failed (%s); %d event(s) kept for retry", exc, len(outbox))
        return outbox


def run(mode: str, now: datetime | None = None, http=None) -> list[dict]:
    """Modes:
      log     - detect and record events, send nothing;
      detect  - detect, record and QUEUE them in the outbox (before the data is
                committed), send nothing;
      deliver - send the outbox (after the data is pushed, so the app already
                shows the score a notification announces); no detection;
      send    - detect and send at once (the old single step).
    """
    now = now or datetime.now(timezone.utc)
    secret = os.environ.get(SECRET_ENV, "")
    if mode == "deliver":
        if not secret:
            log.warning("%s not set - nothing sent; events kept for retry", SECRET_ENV)
            write_pending(_dedupe(prune_pending(load_pending(), now) + load_run_outbox()))
            RUN_OUTBOX_PATH.unlink(missing_ok=True)
            return []
        write_pending(deliver_pending(now, secret, http=http))
        return []
    months = months_around(now)
    prev = load_head_state(months)
    curr = load_current_state(months)
    ledger = load_ledger()
    events, marks = detect(prev, curr, now, ledger)
    for e in events:
        log.info("[%s] %s %s %s-%s %s (%s, +%s min)", mode, e["type"].upper(),
                 e["home"]["name"], *e["score"], e["away"]["name"],
                 e["competition"], e["minutes_after_kickoff"])
    if mode == "send" and not secret:
        log.warning("%s not set - falling back to log mode", SECRET_ENV)
        mode = "log"
    log.info("%d push event(s) detected (%s mode)", len(events), mode)
    # Record detection first, so a failed send can never re-detect (and later
    # double-send) the same events; unsent ones go through the outbox instead.
    write_outputs(events, update_ledger(ledger, events, now, marks), now)
    if mode == "send":
        write_pending(deliver(events, now, secret, http=http))
    elif mode == "detect":
        write_run_outbox(events)
    return events


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--mode", choices=["log", "detect", "deliver", "send"], default="log",
                    help="log: record only; detect: record + queue; deliver: send the "
                         "queue; send: detect and send at once")
    args = ap.parse_args(argv)
    try:
        run(args.mode)
    except Exception:  # never break the data pipeline
        log.exception("push event detection failed (ignored)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
