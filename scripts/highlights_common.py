#!/usr/bin/env python3
"""
highlights_common.py

Shared utilities for fetch_highlights.py and backfill_highlights.py.
"""

import functools
import json
import logging
import os
import re
import sys
import tempfile
import time
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

from season_utils import current_season  # canonical August-threshold rule

# ── Logging ───────────────────────────────────────────────────────────────────

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
log = logging.getLogger(__name__)

# ── Paths ─────────────────────────────────────────────────────────────────────

REPO_ROOT              = Path(__file__).resolve().parent.parent
SOURCES_JSON           = REPO_ROOT / "sources.json"
# Admin-approved title-alias overrides (FD team name -> extra title tokens).
# Written by the admin "Alias Gaps" panel (mirrors the channel-approve flow);
# merged additively by team_tokens(). Absent/empty = no effect.
TEAM_ALIASES_JSON      = REPO_ROOT / "team-aliases.json"
# A finished fixture with no highlight yet is "awaiting" (not "missing") for this
# long after estimated full-time, giving the fetch pipeline time to catch up.
# Surfaced as a per-match `pending` flag in summary.json; the admin renders those
# as "awaiting" and excludes them from the "N missing" count.
HIGHLIGHT_GRACE_HOURS    = 12
EST_MATCH_DURATION_HOURS = 2    # kickoff + this ≈ full-time; the grace clock starts here
HIGHLIGHTS_DIR         = REPO_ROOT / "highlights"
FIXTURES_DIR           = REPO_ROOT / "fixtures"
RESULTS_DIR            = REPO_ROOT / "results"   # durable results ledger (self-healing)
QUOTA_TRACKER_PATH     = HIGHLIGHTS_DIR / "quota-tracker.json"
POLL_STATE_PATH        = HIGHLIGHTS_DIR / "poll-state.json"
PLAYLIST_OWNERS_PATH   = HIGHLIGHTS_DIR / "playlist-owners.json"
BACKFILL_PROGRESS_PATH = HIGHLIGHTS_DIR / "backfill-progress.json"

# ── API endpoints ─────────────────────────────────────────────────────────────

FD_BASE     = "https://api.football-data.org/v4"
YT_PLAYLIST  = "https://www.googleapis.com/youtube/v3/playlistItems"
YT_VIDEOS    = "https://www.googleapis.com/youtube/v3/videos"
YT_PLAYLISTS = "https://www.googleapis.com/youtube/v3/playlists"
MIN_VIDEO_DURATION_SECONDS = 55    # reject clips shorter than 55s (Shorts, social clips)
# Reject anything longer than this: full-match and live-stream replays run 90+
# minutes, while extended highlights packages run up to ~25 minutes.
MAX_VIDEO_DURATION_SECONDS = 1800
# Per-competition override of MAX_VIDEO_DURATION_SECONDS: {comp_name: seconds}.
# Add an entry here (config, not code) if a competition's official cut runs longer.
MAX_VIDEO_DURATION_OVERRIDES: dict[str, int] = {}


def max_video_duration(comp_name: str) -> int:
    """Maximum accepted highlight duration (seconds) for [comp_name]."""
    return MAX_VIDEO_DURATION_OVERRIDES.get(comp_name, MAX_VIDEO_DURATION_SECONDS)

# ── Manual crest overrides (per football-data team id) ──────────────────────────
#
# For teams whose football-data crest is broken IN THE APP, map the FD team id to a
# verified-renderable replacement, applied wherever crests are ingested from FD
# (fixtures, standings, rosters). NOT a global sweep — only known-broken crests.
#
# Le Mans FC (535): FD has no hosted crest, so it hotlinks a Wikipedia SVG whose 14
# paths take their fills ONLY from a <style> block (class-based + gradient url()
# refs), with zero inline fill= attributes. flutter_svg 2.3.0 can't resolve
# style-block/gradient fills, so every path defaults to black → solid black
# silhouette. Replacement is Wikimedia's server-rendered COLOUR PNG of the same
# crest (verified HTTP 200, real colours, not a silhouette) — a raster the app
# loads via Image, bypassing flutter_svg entirely.
CREST_OVERRIDES = {
    535: "https://upload.wikimedia.org/wikipedia/en/thumb/5/57/Le_Mans_FC_logo.svg/330px-Le_Mans_FC_logo.svg.png",
}


def override_crest(team_id, crest):
    """Return the override crest for a football-data team id, else the given crest."""
    return CREST_OVERRIDES.get(team_id, crest)

# ── Tuning constants ──────────────────────────────────────────────────────────

VIDEO_WINDOW_DAYS = 3    # accept videos published up to N days after fixture date
                         # (was 5 — reduced to avoid catching the next fixture's
                         # highlights when two matches are played within 5 days)
# Club channels (tier 1a / 1b) in the UEFA competitions: clubs add their highlights
# up to 5 days late (Slavia, Crystal Palace, Plzeň, Omonia: day 4; Slovan: day 4-5;
# Gap finder, 2026-12-22). Both teams must be named, and in every cached Champions /
# Europa League season the same two clubs never meet again within 6 days, so 5 days
# can't reach the return leg. Domestic leagues keep VIDEO_WINDOW_DAYS: a cup tie
# between the same clubs can fall in the same week.
UEFA_CLUB_UPLOADS_WINDOW_DAYS = 5
MAX_YT_PAGES      = 10  # cap per playlist (50 items/page → max 500 items, 10 units)
# Channel uploads playlists (UU…) list newest first, so once a page reaches
# videos older than the fixture, later pages can't match. Stop there, with a
# day's margin for ordering slop. Without this an unmatched fixture paged both
# club uploads feeds to MAX_YT_PAGES on every run: 22 units per Premier League
# fixture every 5 minutes on 2026-11-21, roughly 80% of the 8,000 daily cap.
UPLOADS_EARLY_STOP_MARGIN = timedelta(days=1)
# Backfill / re-search depth: an old match's clip sits deeper than MAX_YT_PAGES
# once its source has posted 500 newer videos (2026-12-09: Leeds' 3-0 at
# Brighton in their uploads, ESPN's Alaves v Sevilla at item 524 of 1,415).
# backfill_highlights.py pages up to this many; past MAX_YT_PAGES a page stops
# the search as soon as its dates show the fixture is behind it (either order),
# and the run's page_cache shares deep pages across fixtures.
BACKFILL_MAX_YT_PAGES = 60  # 3,000 items
FD_SLEEP_SECONDS  = 6   # pause between football-data.org requests (10 req/min free tier)
INCREMENTAL_CAP   = 8_000  # max YouTube units/day for incremental runs
BACKFILL_CAP      = 9_500  # max YouTube units/day for backfill runs

# ── Competition maps ──────────────────────────────────────────────────────────

# ── Competition config (single source of truth for the pipeline jobs) ────────
#
# Every competition the pipeline knows, keyed by its sources.json name, in the
# order the jobs process them. Each entry names its data provider (resolved by
# fixture_providers.get_provider) and the jobs it takes part in:
#
#   provider  "footballdata" (football-data.org) or "apisports" (API-Sports;
#             scheduled jobs only - never reached from the incremental run).
#   jobs      "highlights"        fetch_highlights.py / backfill_highlights.py
#             "standings"         sync_standings.py  -> standings/{slug}/{season}.json
#             "tournament_groups" sync_tournaments.py -> tournament-groups/{slug}/{season}.json
#   enabled   optional, default True; False keeps the entry but skips every job.
#   job_order optional {job: rank}: within that job, ranked entries run first in
#             rank order, the rest after them in table order. Used where request
#             order matters for football-data's 10 req/min limit (see below).
#   fd_code / fd_id   football-data.org competition code (matches path in the
#             highlights jobs) and numeric id (standings / tournament jobs).
#   tsdb_*    TheSportsDB settings (tsdb_league_id, ...; see
#             fixture_providers.TheSportsDBProvider).
#             API-Sports competitions keep their provider settings in
#             fixture_providers.APISPORTS_COMPETITIONS.
#
# Adding a competition = one entry here (+ a provider class registered in
# fixture_providers.PROVIDERS if it needs a new data source). The four job
# scripts read this table and never name a competition or provider themselves.
PROVIDER_FOOTBALLDATA = "footballdata"
PROVIDER_APISPORTS    = "apisports"
PROVIDER_THESPORTSDB  = "thesportsdb"

JOB_HIGHLIGHTS        = "highlights"
JOB_STANDINGS         = "standings"
JOB_TOURNAMENT_GROUPS = "tournament_groups"

# ── Incremental round backoff (scripts/poll_backoff.py) ──────────────────────
#
# How often the 5-minute incremental run re-checks an incomplete round
# (gameweek / matchday / knockout stem) for missing clips, by the age of the
# round's most recent FINISHED match. Age = now - (that match's own kickoff +
# finish_offset_minutes, an estimate of full time); never a season date window,
# so a tournament spanning two calendar years is aged by its own matches.
#
#   tiers   checked in order; the first with age < max_age_hours applies and the
#           round is re-checked at most once per every_minutes (0 = every run).
#           Older than the last tier's max_age_hours: never in the incremental
#           run - left to the manual backfill workflow.
#
# Competitions inherit this; a COMPETITION_CONFIG entry may override any key
# with "highlights_backoff": {...} (e.g. its own "tiers" list).
# Last-check times persist in highlights/poll-state.json (POLL_STATE_PATH).
HIGHLIGHTS_BACKOFF: dict = {
    "finish_offset_minutes": 120,
    "tiers": [
        {"max_age_hours": 24,      "every_minutes": 0},      # 0-24 h: every run
        {"max_age_hours": 72,      "every_minutes": 60},     # 24-72 h: hourly
        {"max_age_hours": 7 * 24,  "every_minutes": 360},    # 72 h-7 d: every 6 h
        {"max_age_hours": 14 * 24, "every_minutes": 1440},   # 7-14 d: daily
    ],                                                       # > 14 d: backfill only
}

COMPETITION_CONFIG: dict[str, dict] = {
    "Premier League":   {"slug": "premier-league", "provider": PROVIDER_FOOTBALLDATA,
                         "fd_code": "PL",  "fd_id": 2021,
                         "jobs": [JOB_HIGHLIGHTS, JOB_STANDINGS]},
    "LaLiga":           {"slug": "laliga", "provider": PROVIDER_FOOTBALLDATA,
                         "fd_code": "PD",  "fd_id": 2014,
                         "jobs": [JOB_HIGHLIGHTS, JOB_STANDINGS]},
    "Serie A":          {"slug": "serie-a", "provider": PROVIDER_FOOTBALLDATA,
                         "fd_code": "SA",  "fd_id": 2019,
                         "jobs": [JOB_HIGHLIGHTS, JOB_STANDINGS]},
    "Bundesliga":       {"slug": "bundesliga", "provider": PROVIDER_FOOTBALLDATA,
                         "fd_code": "BL1", "fd_id": 2002,
                         "jobs": [JOB_HIGHLIGHTS, JOB_STANDINGS]},
    "Ligue 1":          {"slug": "ligue-1", "provider": PROVIDER_FOOTBALLDATA,
                         "fd_code": "FL1", "fd_id": 2015,
                         "jobs": [JOB_HIGHLIGHTS, JOB_STANDINGS]},
    # Tournament job order Euro -> World Cup -> Champions League (job_order):
    # sync_tournaments runs right after fetch_highlights' football-data burst, so
    # the first tournament requests can hit HTTP 429. The UCL cache is the one
    # that changes all season, so it goes last, after the pauses free the limit
    # (running it first made it 429 on every run - 2026-11-28).
    "Champions League": {"slug": "ucl", "provider": PROVIDER_FOOTBALLDATA,
                         "fd_code": "CL",  "fd_id": 2001,
                         "jobs": [JOB_HIGHLIGHTS, JOB_STANDINGS, JOB_TOURNAMENT_GROUPS],
                         "job_order": {JOB_TOURNAMENT_GROUPS: 2}},
    # TheSportsDB (football-data's free tier answers 403 for the Europa League).
    # Switched on 2026-11-29 with its highlight sources (TUDN US, TNT Sports GB/IE)
    # and the app's Europa League screens.
    "Europa League":    {"slug": "uel", "provider": PROVIDER_THESPORTSDB,
                         "tsdb_league_id": 4481,
                         "jobs": [JOB_HIGHLIGHTS, JOB_STANDINGS, JOB_TOURNAMENT_GROUPS]},
    "Euro Cup":         {"slug": "euro-cup", "provider": PROVIDER_FOOTBALLDATA,
                         "fd_code": "EC",  "fd_id": 2018,
                         "jobs": [JOB_HIGHLIGHTS, JOB_TOURNAMENT_GROUPS],
                         "job_order": {JOB_TOURNAMENT_GROUPS: 0}},
    "World Cup":        {"slug": "world-cup", "provider": PROVIDER_FOOTBALLDATA,
                         "fd_code": "WC",  "fd_id": 2000,
                         "jobs": [JOB_HIGHLIGHTS, JOB_TOURNAMENT_GROUPS],
                         "job_order": {JOB_TOURNAMENT_GROUPS: 1}},
    # API-Sports: its fixtures/scores come from the scheduled Copa jobs
    # (sync_copa_tournament.py, backfill_copa_america.py). The highlights jobs
    # list it so the skip is explicit and logged; they never call API-Sports.
    "Copa America":     {"slug": "copa-america", "provider": PROVIDER_APISPORTS,
                         "jobs": [JOB_HIGHLIGHTS]},
}


def competitions_for_job(job: str) -> list[tuple[str, dict]]:
    """(name, config) for every enabled competition taking part in [job]: entries
    with a job_order rank for [job] first (by rank), then the rest in
    COMPETITION_CONFIG order."""
    members = [
        (i, name, cfg) for i, (name, cfg) in enumerate(COMPETITION_CONFIG.items())
        if cfg.get("enabled", True) and job in cfg.get("jobs", ())
    ]

    def key(member):
        i, _, cfg = member
        rank = (cfg.get("job_order") or {}).get(job)
        return (0, rank, i) if rank is not None else (1, 0, i)

    return [(name, cfg) for _, name, cfg in sorted(members, key=key)]


# football-data.org competition code → key used in sources.json (derived from
# COMPETITION_CONFIG; kept for callers outside the four job scripts).
COMPETITION_CODE_MAP: dict[str, str] = {
    cfg["fd_code"]: name for name, cfg in COMPETITION_CONFIG.items()
    if cfg["provider"] == PROVIDER_FOOTBALLDATA and "fd_code" in cfg
}

# sources.json competition name → output directory slug
COMPETITION_SLUG_MAP: dict[str, str] = {
    "Premier League":   "premier-league",
    "LaLiga":           "laliga",
    "Serie A":          "serie-a",
    "Bundesliga":       "bundesliga",
    "Ligue 1":          "ligue-1",
    "Champions League": "ucl",
    "Europa League":    "uel",
    "Euro Cup":         "euro-cup",
    "World Cup":        "world-cup",
    "Copa America":     "copa-america",
}

# Launch countries (ISO 3166-1 alpha-2; "GB", never "UK"): the ones countries.json
# marks "live" (offered in the app) or "testing" (worked on, not offered yet). Drives
# the alternatives pass (highlight_alternatives.py), the rights registry checks and
# per-country region availability in source_health_scan.py. Switching a country's
# status in the Web Admin's Countries tab changes this list on the next run.
_LAUNCH_FALLBACK = ["US", "GB", "CA", "IE", "ES"]


def load_launch_countries(path: "Path | None" = None) -> list[str]:
    """live + testing codes from countries.json, in file order; the fallback when
    the file is missing, malformed or lists none."""
    try:
        raw = json.loads((path or REPO_ROOT / "countries.json").read_text(encoding="utf-8"))
        codes = [str(c.get("code", "")).upper() for c in raw.get("countries") or []
                 if c.get("status") in ("live", "testing")]
        codes = [c for i, c in enumerate(codes) if len(c) == 2 and c not in codes[:i]]
    except (OSError, ValueError, AttributeError):
        codes = []
    return codes or list(_LAUNCH_FALLBACK)


LAUNCH_COUNTRIES: list[str] = load_launch_countries()

# UCL/UEL use "matchday-N.json"; domestic leagues use "gameweek-N.json"
UCL_UEL: set[str] = {"Champions League", "Europa League"}


def club_uploads_window(comp_name: str) -> int:
    """Days after the match a club channel's upload still counts for it."""
    return UEFA_CLUB_UPLOADS_WINDOW_DAYS if comp_name in UCL_UEL else VIDEO_WINDOW_DAYS

# The five domestic leagues that get a dedicated fixtures/{slug}.json artifact.
# Excludes UCL, UEL, and summer tournaments (those use tournament-groups/ files).
DOMESTIC_LEAGUE_COMPS: set[str] = {
    "Premier League", "LaLiga", "Serie A", "Bundesliga", "Ligue 1",
}

# Competitions with two-legged knockout rounds
TWO_LEGGED_COMPS: set[str] = {"Champions League", "Europa League"}

# Competitions that use stage-aware file naming (knockout rounds)
STAGE_AWARE_COMPS: set[str] = {"Champions League", "Europa League", "Euro Cup", "World Cup", "Copa America"}

# Keywords confirming a video belongs to the competition (used for club-channel tiers 1a/1b)
COMPETITION_KEYWORDS: dict[str, list[str]] = {
    "Premier League":   ["premier league", "epl"],
    "LaLiga":           ["laliga", "la liga"],
    "Serie A":          ["serie a"],
    "Bundesliga":       ["bundesliga"],
    "Ligue 1":          ["ligue 1"],
    "Champions League": ["champions league", "ucl"],
    "Europa League":    ["europa league", "uel"],
    "Euro Cup":         ["euro", "euros", "euro cup", "european championship"],
    "World Cup":        ["world cup", "fifa world cup", "mundial"],
    "Copa America":     ["copa america", "conmebol copa america", "copa"],
}

# Terms that indicate a video belongs to a DIFFERENT competition than the target.
# Used by Tier 1a/1b (team channel uploads) as an exclusion filter so creative/viral
# titles without competition names (e.g. "Buendía's 95′ WINNER! | Villa 2-1 Arsenal")
# are accepted while cup and European knockout content is rejected.
# All entries must be pre-normalised: lowercase, accent-free (NFKD-stripped).
# Deliberately omit bare "final"/"finale"/"semi" — too common as adjectives in titles.
# Bare "leg"/"legs" also omitted — standard football vocabulary ("leg tackle" etc.).
COMP_EXCLUSION_KEYWORDS: dict[str, tuple[str, ...]] = {
    "Premier League": (
        # Named competitions
        "fa cup", "carabao cup", "league cup", "champions league", "ucl",
        "europa league", "uel", "conference league", "uecl",
        "community shield", "fa community shield",
        # Knockout-round format indicators
        "quarter-final", "quarter final", "semi-final", "semi final",
        "first leg", "second leg", "1st leg", "2nd leg",
        "round of 16", "round of 32", "round of 8",
        # Generic cup word
        "cup",
    ),
    "LaLiga": (
        # Named competitions
        "copa del rey", "supercopa", "champions league", "ucl",
        "europa league", "uel", "conference league", "uecl",
        # Knockout-round format indicators (Spanish + universal)
        "cuartos de final", "semifinal",
        "partido de ida", "partido de vuelta",
        "quarter-final", "quarter final", "semi-final", "semi final",
        "first leg", "second leg", "1st leg", "2nd leg",
        "round of 16", "round of 32",
        # Generic cup word (Spanish)
        "copa",
    ),
    "Bundesliga": (
        # Named competitions
        "dfb-pokal", "dfb pokal", "supercup", "champions league", "ucl",
        "europa league", "uel", "conference league", "uecl",
        # Knockout-round format indicators (German + universal)
        "viertelfinale", "halbfinale", "hinspiel", "ruckspiel",
        "quarter-final", "quarter final", "semi-final", "semi final",
        "first leg", "second leg", "1st leg", "2nd leg",
        "round of 16", "round of 32",
        # Generic cup word (German)
        "pokal",
    ),
    "Serie A": (
        # Named competitions
        "coppa italia", "supercoppa", "champions league", "ucl",
        "europa league", "uel", "conference league", "uecl",
        # Knockout-round format indicators (Italian + universal)
        # bare "finale" omitted — used as adjective: "gol al minuto finale"
        "quarti di finale", "semifinale",
        "gara di andata", "gara di ritorno",
        "quarter-final", "quarter final", "semi-final", "semi final",
        "first leg", "second leg", "1st leg", "2nd leg",
        "round of 16", "round of 32",
        # Generic cup word (Italian)
        "coppa",
    ),
    "Ligue 1": (
        # Named competitions
        "coupe de france", "coupe de la ligue", "trophee des champions",
        "champions league", "ucl", "europa league", "uel",
        "conference league", "uecl",
        # Knockout-round format indicators (French + universal)
        # bare "finale" omitted — used as adjective in French too
        "quart de finale", "quarts de finale", "demi-finale", "demi finale",
        "match aller", "match retour",
        "quarter-final", "quarter final", "semi-final", "semi final",
        "first leg", "second leg", "1st leg", "2nd leg",
        "round of 16", "round of 32",
        # Generic cup word (French)
        "coupe",
    ),
}

# ── Title normalisation ───────────────────────────────────────────────────────

# TLAs shorter than this are excluded from auto-derived candidates to prevent
# two- and three-letter codes ("OL", "OM", "FCB") from substring-matching
# unrelated words in titles.  Explicit TEAM_TITLE_ALIASES entries bypass this.
_MIN_TLA_LEN: int = 4

# Minimum length for any auto-derived token (prevents very short stripped forms).
_MIN_AUTO_TOKEN_LEN: int = 4


def _normalize(s: str) -> str:
    """NFKD decompose, drop combining marks, then casefold.

    "Barça" → "barca", "Atlético" → "atletico", "Bayern München" → "bayern munchen".
    Produces a plain-ASCII-friendly string safe for substring matching without
    false-negative diacritic mismatches.
    """
    return "".join(
        c for c in unicodedata.normalize("NFKD", s)
        if unicodedata.category(c) != "Mn"
    ).casefold()


# Team tokens this short (after _normalize) match only as a whole word: as a
# substring, "ol" (Lyon) is inside "Solid", "Olympiacos" and "goals", and "om"
# (Marseille) inside "Comeback", "Roma" and "Omonia". Longer tokens keep plain
# substring matching (it is what lets "real madrid" match "realmadrid" hashtags
# and partial forms like "atletico" match "atletico de madrid").
_SHORT_TOKEN_MAX_LEN: int = 3

# Longer tokens that must also match only as a whole word, because they sit inside
# another club's name in the same competition: "villa" (Aston Villa) inside
# "Villarreal" (both in the Champions League), "lech" (Lech Poznan) inside
# "Anderlecht" (both in the Europa League). test_alias_collisions guards new ones.
_WHOLE_WORD_TOKENS: frozenset = frozenset({"villa", "lech"})

# Tokens that don't count right after one of these words, because there they name
# another club: AC Milan's "milan" in "Inter Milan" / "Internazionale Milano"
# (Inter's own forms). "Inter vs Milan" and "AC Milan" still match.
_TOKEN_NOT_AFTER: dict = {"milan": ("inter", "internazionale")}


def title_has_token(norm_title: str, token: str) -> bool:
    """True when the _normalize()d [token] appears in the _normalize()d
    [norm_title]: as a substring, or - for a token of _SHORT_TOKEN_MAX_LEN
    characters or fewer - as a whole word (not touching a letter or digit, so
    "PSG", "#PSG" and "(OM)" match but "Solid" doesn't contain "ol")."""
    if not token:
        return False
    not_after = _TOKEN_NOT_AFTER.get(token)
    if not_after:
        # Every occurrence preceded by one of those words (space or hyphen
        # between) belongs to the other club; any other occurrence counts.
        lead = r"(?:%s)[\s-]+$" % "|".join(map(re.escape, not_after))
        return any(not re.search(lead, norm_title[:m.start()])
                   for m in re.finditer(re.escape(token), norm_title))
    if len(token) > _SHORT_TOKEN_MAX_LEN and token not in _WHOLE_WORD_TOKENS:
        return token in norm_title
    return re.search(r"(?<![^\W_])" + re.escape(token) + r"(?![^\W_])", norm_title) is not None


# Titles for YOUTH / RESERVE / ACADEMY fixtures — never the senior competition,
# even when they name both senior clubs (e.g. "Leeds United U21 2-2 Brighton U21",
# "Fulham 1-2 Nottingham Forest B-Team", "Monaco 3-5 Man City - Youth League").
# These slip past the both-teams and competition-keyword gates ("Premier League 2"
# contains "Premier League"), so they are filtered by these markers on EVERY tier.
# Kept deliberately specific — age groups, B-team, reserves, and youth-competition
# names — to avoid excluding a senior clip (e.g. "Premier League 2025/26" is NOT
# matched; "academy" is omitted as a senior title may mention an academy product).
_YOUTH_RESERVE_KWS: tuple[str, ...] = (
    "u-17", "u17", "under 17", "under-17",
    "u-18", "u18", "under 18", "under-18",
    "u-19", "u19", "under 19", "under-19",
    "u-20", "u20", "under 20", "under-20",
    "u-21", "u21", "under 21", "under-21",
    "u-23", "u23", "under 23", "under-23",
    "b-team", "b team",
    "reserves", "reserve team",
    "youth league", "youth cup", "youth highlights", "youth match",
    # Youth leagues by name: Italy's Primavera (Fiorentina "UNDER 20 | Highlights |
    # Fiorentina-Cagliari 3-1 | PRIMAVERA 1" has the senior game's score), Spain's
    # juvenil sides.
    "primavera", "juvenil",
    # Basketball / handball / volleyball sides of multi-sport clubs share the club
    # names and post to the same channel (Fenerbahçe v Real Madrid is also a
    # EuroLeague fixture, and "86-79" is no football score the score check reads).
    "euroleague", "euroliga", "basketbol", "basketball", "baloncesto",
    "handball", "hentbol", "voleybol", "volleyball",
    # Women's sides share the club names (Leeds "Thornaby Women 0-4 Leeds United
    # Women", Atlético "Atlético de Madrid Femenino 1-0 Tenerife", Paris FC's
    # Arkema Première Ligue); ReFoot covers men's competitions only.
    "women", "femenino", "femenina", "feminine", "femminile", "frauen", "arkema",
    "kadın", "kadin",        # Turkish ("KADIN" lowercases to "kadin")
)
# Age-group labels in other spellings, whole words only: Dutch "O19" (PSV's
# "HIGHLIGHTS | FC Porto O19 - PSV O19" was cached for the senior game), Greek
# "K19", Spanish / Portuguese "Sub-19", and the ages the list above leaves out
# ("U16", "U-15").
_AGE_GROUP_RE = re.compile(r"(?<!\w)(?:u|o|k|κ|sub|onder|under)[ -]?(?:1[3-9]|2[0-3])(?!\w)")


def is_youth_reserve_title(title: str) -> bool:
    """True if [title] is for a youth/reserve/academy fixture (see _YOUTH_RESERVE_KWS).

    Pure + substring-based on the normalised title, so it is unit-testable without
    the YouTube API. Used to drop such clips before they can be linked to a senior
    fixture that shares both club names.
    """
    nt = _normalize(title)
    return any(kw in nt for kw in _YOUTH_RESERVE_KWS) or _AGE_GROUP_RE.search(nt) is not None


# ── Smart auto-alias derivation (fallback for teams not in TEAM_TITLE_ALIASES) ─
#
# Newly promoted / relegated teams that have no explicit entry still get a
# reasonable candidate set by progressively stripping common suffixes, year
# numbers, and geographic qualifiers from the FD full name.
#
# Examples (FD name → additional auto-derived candidates):
#   "Bologna FC 1909"           → "Bologna FC", "Bologna"
#   "1. FC Heidenheim 1846"     → "Heidenheim 1846", "Heidenheim"
#   "Parma Calcio 1913"         → "Parma Calcio", "Parma"
#   "Rayo Vallecano de Madrid"  → "Rayo Vallecano"
#   "Real Sociedad de Fútbol"   → "Real Sociedad"
#   "Stade Rennais FC 1901"     → "Stade Rennais 1901", "Stade Rennais"

# Remove "1. FC/FSV/SV …" prefixes common in German football.
_RE_NUM_PREFIX = re.compile(r"^1\.\s+(?:F[CS]?V?\.?\s*)?", re.IGNORECASE)

# Remove trailing organisational suffixes (can appear multiple times, e.g. "AFC").
_RE_ORG_SUFFIX = re.compile(
    r"(?:\s+(?:"
    r"F\.?C\.?|A\.?F\.?C\.?|S\.?C\.?|S\.?V\.?|A\.?C\.?|B\.?C\.?|"
    r"S\.?S\.?|U\.?S\.?|U\.?D\.?|C\.?F\.?|"
    r"Calcio|Balompi[eé]|Football\s+Club"
    r"))+\s*$",
    re.IGNORECASE,
)

# Remove trailing year-like numbers (four-digit years or short suffixes like "29").
_RE_YEAR_SUFFIX = re.compile(r"\s+\b(?:1[89]\d{2}|20\d{2}|\d{1,2})\b\s*$")

# Remove trailing geographic preposition + one or two words ("de Madrid", "de Vigo",
# "de Fútbol", "von Bremen", "van Amsterdam").
_RE_GEO_SUFFIX = re.compile(
    r"\s+\b(?:de\s+la\b|de\b|del\b|von\b|van\b|of\b)\s+\S+(?:\s+\S+)?\s*$",
    re.IGNORECASE,
)


# Generic football words that must NEVER become a standalone alias even when
# they happen to be unique among currently-tracked teams — they are club-type or
# qualifier words ("Ipswich Town" → never bare "Town"), not distinctive names.
# (Distinctive short forms like "Villa"/"Forest" live in TEAM_TITLE_ALIASES.)
_GENERIC_TEAM_WORDS: frozenset = frozenset({
    # leading qualifiers
    "real", "club", "deportivo", "sporting", "racing", "inter", "athletic",
    "atletico", "borussia", "bayer", "olympique", "stade",
    # trailing club-type words
    "town", "city", "united", "rovers", "wanderers", "county", "albion",
    "hotspur", "athletic", "palace",
})

# Leading organisational abbreviations skipped when finding the first meaningful
# word of a club name ("AFC Bournemouth" → "bournemouth", "RCD Mallorca" →
# "mallorca", "ŠK Slovan Bratislava" → "slovan"). These are pure org markers, not
# distinctive names — the caller still requires the resulting word to be ≥4 chars,
# non-generic, AND unique across tracked teams, so an over-broad prefix can only
# ever fail those gates, never produce a wrong token. Includes common non-English
# European prefixes (Greek PAE, Slavic/Nordic SK/FK/NK, Italian/French AS/SSC/OGC,
# Belgian RSC/KAA, German BSC, Croatian GNK/HNK).
_LEADING_ORG_ABBREVS: frozenset = frozenset({
    "fc", "afc", "cf", "sc", "ac", "rc", "rcd", "ca", "ud", "ss", "us",
    "sv", "vfb", "vfl", "tsg", "fsv", "cd", "sd",
    "pae", "sk", "fk", "nk", "gnk", "hnk", "bsc", "as", "ssc", "ogc",
    "rsc", "kaa",
})


@functools.lru_cache(maxsize=1)
def _team_word_index() -> dict:
    """word → set of tracked-team FD names that can already match that word.

    Gates the auto-derived leading-word alias: a word is only safe as a
    standalone token when exactly ONE team can match it (so "ipswich" qualifies,
    but "manchester"/"madrid"/"united"/"town" — shared by ≥2 clubs — do not).

    A team "can match" a word if it is a word of the team's FD name (from
    sources.json teamLists) OR a word of any of its TEAM_TITLE_ALIASES tokens.
    Including alias words is what makes the gate collision-proof against manually
    curated short forms, not just raw FD names. Built once and cached; a
    sources.json load failure degrades to alias-word data only (never raises).
    """
    index: dict = {}

    def add(name: str, text: str) -> None:
        for word in set(_normalize(text).split()):
            index.setdefault(word, set()).add(name)

    # (a) every manual alias token, split into words, keyed by its team.
    for team_name, aliases in TEAM_TITLE_ALIASES.items():
        for alias in aliases:
            add(team_name, alias)

    # (b) every FD name from the tracked roster.
    try:
        with open(SOURCES_JSON, encoding="utf-8") as f:
            raw = json.load(f)
    except (OSError, ValueError):
        return index
    for teams in (raw.get("teamLists") or {}).values():
        for team in teams or []:
            name = team.get("name") if isinstance(team, dict) else None
            if name:
                add(name, name)
    return index


def _leading_alias_word(team_name: str) -> "str | None":
    """First meaningful word of [team_name] eligible as a standalone alias, else None.

    Skips a leading org abbreviation, requires length ≥ _MIN_AUTO_TOKEN_LEN, and
    rejects generic club-name prefixes. Uniqueness is enforced by the caller via
    _team_word_index(); this only screens the word's own shape.
    """
    words = _normalize(_RE_NUM_PREFIX.sub("", team_name)).split()
    while words and words[0] in _LEADING_ORG_ABBREVS:
        words = words[1:]
    if not words:
        return None
    w = words[0]
    if len(w) < _MIN_AUTO_TOKEN_LEN or w in _GENERIC_TEAM_WORDS:
        return None
    return w


def _auto_tokens(team_name: str, short_name: str, tla: str = "") -> list[str]:
    """Derive matching tokens for a team without a TEAM_TITLE_ALIASES entry.

    Returns the normalised FD name + shortName as the base, then adds
    progressively stripped variants so that promoted teams work without a manual
    alias entry.  Tokens shorter than _MIN_AUTO_TOKEN_LEN are discarded.
    """
    seen: set[str] = set()
    result: list[str] = []

    def _add(raw: str) -> None:
        n = _normalize(raw.strip())
        if n and n not in seen:
            seen.add(n)
            result.append(n)

    _add(team_name)
    _add(short_name)

    # Progressive stripping: num-prefix → year → org-suffix → year again → geo
    s = _RE_NUM_PREFIX.sub("", team_name).strip()
    _add(s)
    prev = None
    while s != prev:
        prev = s
        s = _RE_YEAR_SUFFIX.sub("", s).strip()
        _add(s)
        s = _RE_ORG_SUFFIX.sub("", s).strip()
        _add(s)
    s = _RE_GEO_SUFFIX.sub("", s).strip()
    _add(s)

    # Uniqueness-gated leading-word alias: broadcasters routinely shorten a club
    # to the leading proper-noun of its name ("Ipswich" for "Ipswich Town FC").
    # Add it only when that word belongs to exactly one tracked team, so
    # ambiguous words ("Manchester", "Madrid", "United", "Town") are never added.
    lead = _leading_alias_word(team_name)
    if lead and _team_word_index().get(lead, set()) <= {team_name}:
        _add(lead)

    if tla and len(tla) >= _MIN_TLA_LEN:
        _add(tla)

    filtered = [t for t in result if len(t) >= _MIN_AUTO_TOKEN_LEN]
    return filtered or [_normalize(short_name) or _normalize(team_name)]


# ── Team title alias map ──────────────────────────────────────────────────────
#
# Explicit token sets for every known team across all tracked competitions.
# An entry REPLACES the _auto_tokens() set entirely for that team.
#
# Rules:
#   - Key  = exact FD team.name (same string as home_team/away_team in JSON)
#   - Value = all title forms a broadcaster might use; any one is sufficient
#   - For newly promoted/relegated clubs, _auto_tokens() is an adequate fallback
#   - For national teams, ALWAYS add an explicit entry here.  _auto_tokens()
#     produces only one token (TLAs are 3 chars, filtered by _MIN_TLA_LEN) and
#     cannot derive alternate-language name forms (e.g. "Turkey" vs "Türkiye").
#   - Paris FC MUST NOT include bare "Paris" — it would absorb PSG videos
#   - FC Barcelona includes bare "Barcelona" intentionally — broadcast short-form
#     titles like "Barcelona 3-2 Atletico" require it; tier-4 false-positive risk
#     with Espanyol is low because broadcasters use "Espanyol", not the full city name
#   - Real Madrid MUST NOT include bare "Madrid" — shared with Atlético/Rayo

TEAM_TITLE_ALIASES: dict[str, list[str]] = {
    # ── Premier League ───────────────────────────────────────────────────────
    "AFC Bournemouth":             ["AFC Bournemouth", "Bournemouth",
                                    "Bounemouth"],   # TUDN spelling
    "Arsenal FC":                  ["Arsenal FC", "Arsenal"],
    "Aston Villa FC":              ["Aston Villa FC", "Aston Villa", "AVFC", "Villa"],
    "Brentford FC":                ["Brentford FC", "Brentford"],
    "Brighton & Hove Albion FC":   ["Brighton & Hove Albion FC", "Brighton & Hove Albion", "Brighton"],
    "Burnley FC":                  ["Burnley FC", "Burnley"],
    "Chelsea FC":                  ["Chelsea FC", "Chelsea"],
    "Crystal Palace FC":           ["Crystal Palace FC", "Crystal Palace",
                                    "Palace"],   # club channels: "Man Utd v Palace", "FULHAM 1-2 PALACE"
    "Everton FC":                  ["Everton FC", "Everton"],
    "Fulham FC":                   ["Fulham FC", "Fulham"],
    "Ipswich Town FC":             ["Ipswich Town FC", "Ipswich Town", "Ipswich"],
    "Leeds United FC":             ["Leeds United FC", "Leeds United", "Leeds"],
    "Liverpool FC":                ["Liverpool FC", "Liverpool"],
    "Manchester City FC":          ["Manchester City FC", "Manchester City", "Man City"],
    "Manchester United FC":        ["Manchester United FC", "Manchester United", "Man United", "Man Utd"],
    "Newcastle United FC":         ["Newcastle United FC", "Newcastle United", "Newcastle"],
    "Nottingham Forest FC":        ["Nottingham Forest FC", "Nottingham Forest", "Nottm Forest", "Nott'm Forest",
                                    "Nottingham", "Nothingham", "Notthingham"],   # last two: TUDN spellings
    "Sunderland AFC":              ["Sunderland AFC", "Sunderland", "Sounderland"],   # TUDN spelling
    "Tottenham Hotspur FC":        ["Tottenham Hotspur FC", "Tottenham Hotspur", "Tottenham", "Spurs"],
    "West Ham United FC":          ["West Ham United FC", "West Ham United", "West Ham"],
    "Wolverhampton Wanderers FC":  ["Wolverhampton Wanderers FC", "Wolverhampton Wanderers", "Wolverhampton", "Wolves"],

    # ── LaLiga ───────────────────────────────────────────────────────────────
    "Athletic Club":               ["Athletic Club", "Athletic Bilbao", "Athletic"],
    "CA Osasuna":                  ["CA Osasuna", "Osasuna"],
    "Club Atlético de Madrid":     ["Club Atlético de Madrid", "Club Atletico de Madrid",
                                    "Atlético de Madrid", "Atletico de Madrid",
                                    "Atlético Madrid", "Atletico Madrid",
                                    "Atlético", "Atletico", "Atleti"],
    "Deportivo Alavés":            ["Deportivo Alavés", "Deportivo Alaves", "Alavés", "Alaves"],
    "Elche CF":                    ["Elche CF", "Elche"],
    "FC Barcelona":                ["FC Barcelona", "Barcelona", "Barça", "Barca"],
    "Getafe CF":                   ["Getafe CF", "Getafe"],
    "Girona FC":                   ["Girona FC", "Girona"],
    "Levante UD":                  ["Levante UD", "Levante"],
    "RC Celta de Vigo":            ["RC Celta de Vigo", "Celta de Vigo", "RC Celta", "Celta Vigo", "Celta"],
    "RCD Espanyol de Barcelona":   ["RCD Espanyol de Barcelona", "Espanyol de Barcelona", "RCD Espanyol", "Espanyol"],
    "RCD Mallorca":                ["RCD Mallorca", "Mallorca"],
    "Rayo Vallecano de Madrid":    ["Rayo Vallecano de Madrid", "Rayo Vallecano", "Rayo"],
    "Real Betis Balompié":         ["Real Betis Balompié", "Real Betis Balompie", "Real Betis", "Betis"],
    "Real Racing Club de Santander": ["Real Racing Club de Santander", "Real Racing Club",
                                      "R. Racing Club", "Racing Santander"],   # LaLiga channel: "R. RACING CLUB"
    "Real Madrid CF":              ["Real Madrid CF", "Real Madrid"],    # NOT bare "Madrid"
    "Real Oviedo":                 ["Real Oviedo", "Oviedo"],
    "Real Sociedad de Fútbol":     ["Real Sociedad de Fútbol", "Real Sociedad de Futbol", "Real Sociedad"],
    "Sevilla FC":                  ["Sevilla FC", "Sevilla"],
    "Valencia CF":                 ["Valencia CF", "Valencia"],
    "Villarreal CF":               ["Villarreal CF", "Villarreal",
                                    "Villareal"],   # DAZN spelling

    # ── Serie A ──────────────────────────────────────────────────────────────
    "AC Milan":                    ["AC Milan", "Milan"],
    "AC Pisa 1909":                ["AC Pisa 1909", "AC Pisa", "Pisa"],
    "ACF Fiorentina":              ["ACF Fiorentina", "Fiorentina"],
    "AS Roma":                     ["AS Roma", "Roma"],
    "Atalanta BC":                 ["Atalanta BC", "Atalanta"],
    "Bologna FC 1909":             ["Bologna FC 1909", "Bologna FC", "Bologna", "Bolonia"],   # Spanish (TUDN)
    "Cagliari Calcio":             ["Cagliari Calcio", "Cagliari"],
    "Como 1907":                   ["Como 1907", "Como"],
    "FC Internazionale Milano":    ["FC Internazionale Milano", "Internazionale Milano",
                                    "Inter Milan", "Internazionale", "Inter"],
    "Genoa CFC":                   ["Genoa CFC", "Genoa"],
    "Hellas Verona FC":            ["Hellas Verona FC", "Hellas Verona", "Verona"],
    "Juventus FC":                 ["Juventus FC", "Juventus", "Juve"],
    "Parma Calcio 1913":           ["Parma Calcio 1913", "Parma Calcio", "Parma"],
    "SS Lazio":                    ["SS Lazio", "Lazio"],
    "SSC Napoli":                  ["SSC Napoli", "Napoli"],
    "Torino FC":                   ["Torino FC", "Torino"],
    "US Cremonese":                ["US Cremonese", "Cremonese"],
    "US Lecce":                    ["US Lecce", "Lecce"],
    "US Sassuolo Calcio":          ["US Sassuolo Calcio", "Sassuolo Calcio", "Sassuolo"],
    "Udinese Calcio":              ["Udinese Calcio", "Udinese"],

    # ── Bundesliga ───────────────────────────────────────────────────────────
    "1. FC Heidenheim 1846":       ["1. FC Heidenheim 1846", "FC Heidenheim", "Heidenheim"],
    "1. FC Köln":                  ["1. FC Köln", "1. FC Koln", "FC Köln", "FC Koln", "Köln", "Koln", "Cologne"],
    "1. FC Union Berlin":          ["1. FC Union Berlin", "FC Union Berlin", "Union Berlin"],
    "1. FSV Mainz 05":             ["1. FSV Mainz 05", "FSV Mainz 05", "Mainz 05", "Mainz"],
    "Bayer 04 Leverkusen":         ["Bayer 04 Leverkusen", "Bayer Leverkusen", "Leverkusen"],
    "Borussia Dortmund":           ["Borussia Dortmund", "BVB", "Dortmund"],
    "Borussia Mönchengladbach":    ["Borussia Mönchengladbach", "Borussia Monchengladbach",
                                    "Mönchengladbach", "Monchengladbach", "Gladbach"],
    "Eintracht Frankfurt":         ["Eintracht Frankfurt", "Frankfurt"],
    "FC Augsburg":                 ["FC Augsburg", "Augsburg"],
    "FC Bayern München":           ["FC Bayern München", "FC Bayern Munich",
                                    "Bayern München", "Bayern Munich", "Bayern"],
    "FC St. Pauli 1910":           ["FC St. Pauli 1910", "FC St. Pauli", "St. Pauli"],
    "Hamburger SV":                ["Hamburger SV", "HSV", "Hamburg"],
    "RB Leipzig":                  ["RB Leipzig", "Leipzig"],
    "SC Freiburg":                 ["SC Freiburg", "Freiburg", "Friburgo"],   # Spanish (TUDN)
    "SV 07 Elversberg":            ["SV 07 Elversberg", "SV Elversberg", "Elversberg"],   # Bundesliga channel: "SV Elversberg"
    "SV Werder Bremen":            ["SV Werder Bremen", "Werder Bremen", "Werder"],
    "TSG 1899 Hoffenheim":         ["TSG 1899 Hoffenheim", "TSG Hoffenheim", "1899 Hoffenheim", "Hoffenheim"],
    "VfB Stuttgart":               ["VfB Stuttgart", "Stuttgart"],
    "VfL Wolfsburg":               ["VfL Wolfsburg", "Wolfsburg"],

    # ── Ligue 1 ──────────────────────────────────────────────────────────────
    "AJ Auxerre":                  ["AJ Auxerre", "Auxerre", "AJA"],
    "AS Monaco FC":                ["AS Monaco", "Monaco", "ASM"],
    "Angers SCO":                  ["Angers SCO", "Angers", "SCO Angers", "SCO"],   # LFP French: "face au SCO"
    "FC Lorient":                  ["FC Lorient", "Lorient"],
    "FC Metz":                     ["FC Metz", "Metz"],
    "FC Nantes":                   ["FC Nantes", "Nantes"],
    "Le Havre AC":                 ["Le Havre AC", "Le Havre", "Havre AC", "HAC"],
    "Le Mans FC":                  ["Le Mans FC", "Le Mans", "au Mans", "du Mans"],   # LFP French: "face au Mans"
    "Lille OSC":                   ["LOSC", "Lille LOSC", "Lille OSC", "Lille"],
    "OGC Nice":                    ["OGC Nice", "Nice"],
    "Olympique Lyonnais":          ["Olympique Lyonnais", "Lyon", "OL"],
    "Olympique de Marseille":      ["Olympique de Marseille", "Olympique Marseille", "Marseille", "OM",
                                    "Marsella"],   # Spanish (TUDN)
    "Paris FC":                    ["Paris FC", "PFC"],   # must NOT include bare "Paris" — see above
    "Paris Saint-Germain FC":      ["Paris Saint-Germain", "Paris Saint Germain", "PSG", "Paris SG",
                                    "Paris Saint German"],   # beIN USA spelling
    "RC Strasbourg Alsace":        ["RC Strasbourg Alsace", "RC Strasbourg", "Strasbourg", "RCSA"],
    "Racing Club de Lens":         ["Racing Club de Lens", "RC Lens", "Lens", "RCL"],
    "Stade Brestois 29":           ["Stade Brestois", "Stade Brest", "Brestois", "Brest", "SB29"],
    "Stade Rennais FC 1901":       ["Stade Rennais", "Rennais", "Rennes", "Stade Rennes", "SRFC"],
    "Stade de Reims":              ["Stade de Reims", "Reims"],
    "Toulouse FC":                 ["Toulouse FC", "Toulouse", "TFC",
                                    "TéFéCé"],   # the club's own name for itself
    "AS Saint-Étienne":            ["AS Saint-Étienne", "AS Saint-Etienne", "Saint-Étienne",
                                    "Saint-Etienne", "ASSE"],
    "Montpellier HSC":             ["Montpellier HSC", "Montpellier", "MHSC"],

    # ── Champions League / Europa League clubs ───────────────────────────────
    "AC Sparta Praha":             ["AC Sparta Praha", "Sparta Praha", "Sparta Prague", "Sparta"],
    "AFC Ajax":                    ["AFC Ajax", "Ajax"],
    "BSC Young Boys":              ["BSC Young Boys", "Young Boys", "YB"],
    "Beşiktaş JK":                 ["Beşiktaş JK", "Beşiktaş", "Besiktas",
                                    "Beskitas"],   # DAZN spelling
    "Celtic FC":                   ["Celtic FC", "Celtic", "Glasgow Celtic"],
    "Club Brugge KV":              ["Club Brugge KV", "Club Brugge", "Brugge"],
    "FC København":                ["FC København", "FC Kobenhavn", "Copenhagen", "FC Copenhagen"],
    "FC Porto":                    ["FC Porto", "Porto"],
    "FC Red Bull Salzburg":        ["FC Red Bull Salzburg", "Red Bull Salzburg", "RB Salzburg", "Salzburg",
                                    "Sazlburg"],   # TUDN spelling
    "FCSB":                        ["FCSB", "Steaua Bucharest", "Steaua", "FSCB"],   # FSCB: TUDN spelling
    "FK Bodø/Glimt":               ["FK Bodø/Glimt", "FK Bodo/Glimt", "Bodø/Glimt",
                                    "Bodo/Glimt", "Bodo Glimt",
                                    "Glimt"],   # DAZN: "Bødo / Glimt", "Bødo/Glimt"
    "FK Kairat":                   ["FK Kairat", "Kairat", "Kairat Almaty"],
    "Fenerbahçe SK":               ["Fenerbahçe SK", "Fenerbahçe", "Fenerbahce", "Fenerbache"],   # last: TUDN spelling
    "Ferencváros TC":              ["Ferencváros TC", "Ferencváros", "Ferencvaros", "Fradi",
                                    "Fenecvaros",    # TUDN spelling
                                    "Ferencvaro"],   # DAZN: "Milan vs Ferencváro" (cut short)
    "Feyenoord":                   ["Feyenoord"],
    "Feyenoord Rotterdam":         ["Feyenoord Rotterdam", "Feyenoord"],   # UCL fixture name
    "GNK Dinamo Zagreb":           ["GNK Dinamo Zagreb", "Dinamo Zagreb", "GNK Dinamo",
                                    "Dinamo"],   # TUDN: "Dinamo vs N.E.C."; the only Dinamo in UCL/UEL
    "Galatasaray SK":              ["Galatasaray SK", "Galatasaray"],
    "Malmö FF":                    ["Malmö FF", "Malmo FF", "Malmö", "Malmo"],
    "PAE AEK":                     ["PAE AEK", "AEK Athens", "AEK"],
    "PAE Olympiakos SFP":          ["PAE Olympiakos SFP", "Olympiakos", "Olympiacos"],
    "PSV":                         ["PSV", "PSV Eindhoven"],
    "Paphos FC":                   ["Paphos FC", "Pafos FC", "Pafos"],
    "Qarabağ Ağdam FK":            ["Qarabağ Ağdam FK", "Qarabağ FK", "Qarabağ", "Qarabag"],
    "Rangers FC":                  ["Rangers FC", "Rangers", "Glasgow Rangers"],
    "Royale Union Saint-Gilloise": ["Royale Union Saint-Gilloise", "Union Saint-Gilloise",
                                    "Union SG", "Union St. Gilloise", "Union Saint Gilloise",
                                    "Union"],   # TUDN / DAZN: "Viktoria Plzen vs Union"
    "SC Braga":                    ["SC Braga", "Sporting de Braga", "Braga"],
    "SK Slavia Praha":             ["SK Slavia Praha", "Slavia Praha", "Slavia Prague", "Slavia"],
    "SK Sturm Graz":               ["SK Sturm Graz", "Sturm Graz", "Sturm"],
    "ŠK Slovan Bratislava":        ["ŠK Slovan Bratislava", "Slovan Bratislava", "Slovan"],
    "FK Shakhtar Donetsk":         ["FK Shakhtar Donetsk", "Shakhtar Donetsk", "Shakhtar"],
    "Sport Lisboa e Benfica":      ["Sport Lisboa e Benfica", "SL Benfica", "Benfica"],
    "Sporting Clube de Portugal":  ["Sporting Clube de Portugal", "Sporting CP", "Sporting"],
    # Europa League clubs known only to TheSportsDB (keys = the fixture names it
    # produces); extra forms are how TUDN / TNT Sports title them.
    "AZ Alkmaar":                  ["AZ Alkmaar", "Alkmaar",
                                    "AZ"],   # TUDN: "Ararat-Armenia vs AZ" (2 letters: whole word only)
    "Omonia Nicosia":              ["Omonia Nicosia", "AC Omonia", "Omonia",
                                    "Omonoi"],   # DAZN spelling
    "Ararat-Armenia":              ["Ararat-Armenia", "Ararat Armenia", "Ararat"],
    "Crvena Zvezda":               ["Crvena Zvezda", "Crvena", "Red Star Belgrade", "Estrella Roja"],
    "Hapoel Be'er Sheva":          ["Hapoel Be'er Sheva", "Hapoel Beer Sheva", "Hapoel", "Be'er Sheva",
                                    "Beer Sheva", "Beer-Sheva"],
    "Lillestrøm":                  ["Lillestrøm", "Lillestrom"],
    "NEC Nijmegen":                ["NEC Nijmegen", "N.E.C", "NEC"],
    "Torreense":                   ["Torreense", "Torrense"],   # second: TUDN spelling
    "Utrecht":                     ["Utrecht", "FC Utrecht", "Ultrecht"],   # last: TUDN spelling

    # ── LaLiga additional ────────────────────────────────────────────────────
    "CD Leganés":                  ["CD Leganés", "CD Leganes", "Leganés", "Leganes"],
    "Real Valladolid CF":          ["Real Valladolid CF", "Real Valladolid", "Valladolid"],
    "UD Las Palmas":               ["UD Las Palmas", "Las Palmas"],

    # ── Euro Cup national teams ──────────────────────────────────────────────
    "Albania":                     ["Albania"],
    "Austria":                     ["Austria", "Österreich"],
    "Belgium":                     ["Belgium"],
    "Croatia":                     ["Croatia", "Hrvatska"],
    "Czechia":                     ["Czechia", "Czech Republic"],
    "Denmark":                     ["Denmark"],
    "England":                     ["England"],
    "France":                      ["France"],
    "Georgia":                     ["Georgia"],
    "Germany":                     ["Germany"],
    "Hungary":                     ["Hungary"],
    "Italy":                       ["Italy"],
    "Netherlands":                 ["Netherlands", "Holland",
                                    "Netherland"],   # RTÉ: "Netherland 2-3 Austria"
    "Poland":                      ["Poland"],
    "Portugal":                    ["Portugal",
                                    "Portgual"],   # ITV: "Portgual v Slovenia"
    "Romania":                     ["Romania"],
    "Scotland":                    ["Scotland"],
    "Serbia":                      ["Serbia"],
    "Slovakia":                    ["Slovakia"],
    "Slovenia":                    ["Slovenia"],
    "Spain":                       ["Spain"],
    "Switzerland":                 ["Switzerland"],
    "Türkiye":                     ["Turkey", "Türkiye", "Turquía"],
    "Turkey":                      ["Turkey", "Türkiye", "Turquía"],   # FD returns English form; covers both title spellings; Telemundo: "Turquía"
    "Ukraine":                     ["Ukraine"],

    # ── World Cup national teams (additional) ────────────────────────────────
    "Algeria":                     ["Algeria"],
    "Argentina":                   ["Argentina"],
    "Australia":                   ["Australia"],
    "Bosnia-Herzegovina":          ["Bosnia-Herzegovina", "Bosnia Herzegovina",
                                    "Bosnia & Herzegovina", "Bosnia"],
    "Brazil":                      ["Brazil", "Brasil"],   # TUDN / Telemundo: "Brasil"
    "Canada":                      ["Canada"],
    "Cape Verde Islands":          ["Cape Verde Islands", "Cape Verde", "Cabo Verde"],   # FIFA: official "Cabo Verde"
    "Colombia":                    ["Colombia"],
    "Congo DR":                    ["Congo DR", "DR Congo"],
    "Curaçao":                     ["Curaçao", "Curacao"],
    "Ecuador":                     ["Ecuador"],
    "Egypt":                       ["Egypt"],
    "Ghana":                       ["Ghana"],
    "Haiti":                       ["Haiti"],
    "Iran":                        ["Iran"],
    "Iraq":                        ["Iraq"],
    "Ivory Coast":                 ["Ivory Coast", "Côte d'Ivoire", "Cote d'Ivoire"],
    "Japan":                       ["Japan"],
    "Jordan":                      ["Jordan"],
    "Mexico":                      ["Mexico", "México"],
    "Morocco":                     ["Morocco"],
    "New Zealand":                 ["New Zealand"],
    "Norway":                      ["Norway"],
    "Panama":                      ["Panama"],
    "Paraguay":                    ["Paraguay"],
    "Qatar":                       ["Qatar"],
    "Saudi Arabia":                ["Saudi Arabia"],
    "Senegal":                     ["Senegal"],
    "South Africa":                ["South Africa"],
    "South Korea":                 ["South Korea", "Korea Republic"],
    "Sweden":                      ["Sweden"],
    "Tunisia":                     ["Tunisia"],
    "United States":               ["United States", "USA", "Estados Unidos",
                                    "EE.UU", "EE. UU", "EEUU", "USMNT"],
    "Uruguay":                     ["Uruguay"],
    "Uzbekistan":                  ["Uzbekistan"],

    # ── Copa America national teams (additional) ─────────────────────────────
    # Teams already present above (via Euro Cup / World Cup sections):
    #   Argentina, Brazil, Canada, Colombia, Ecuador, Mexico, Panama, Paraguay,
    #   United States, Uruguay.
    # The six below are Copa America-only participants not covered above.
    "Bolivia":                     ["Bolivia"],
    "Chile":                       ["Chile"],
    "Costa Rica":                  ["Costa Rica"],
    "Jamaica":                     ["Jamaica"],
    "Peru":                        ["Peru", "Perú"],
    "USA":                         ["United States", "USA",
                                    "Estados Unidos",    # API-Sports returns "USA"; TUDN: "Estados Unidos"
                                    # Spanish-language short forms ("EE.UU.", "EE. UU.", "EEUU") and
                                    # the English "USMNT" (COPA_COVERAGE_AUDIT.md fix 10).
                                    "EE.UU", "EE. UU", "EEUU", "USMNT"],
    "Venezuela":                   ["Venezuela"],
}


@functools.lru_cache(maxsize=1)
def _team_alias_overrides() -> dict:
    """Admin-approved alias overrides from team-aliases.json.

    Shape: { "<exact FD team.name>": ["Extra Token", ...] }. These are ADDED to
    whatever team_tokens() would otherwise return (they never replace the base
    set), so an approved short form can only make more titles joinable, never
    fewer. Missing/invalid file degrades to {} and never raises. Cached once;
    the pipeline is a short-lived process so staleness is a non-issue.
    """
    try:
        with open(TEAM_ALIASES_JSON, encoding="utf-8") as f:
            raw = json.load(f)
    except (OSError, ValueError):
        return {}
    if not isinstance(raw, dict):
        return {}
    out: dict = {}
    for name, toks in raw.items():
        if isinstance(name, str) and isinstance(toks, list):
            out[name] = [t for t in toks if isinstance(t, str) and t.strip()]
    return out


def team_tokens(team_name: str, short_name: str, tla: str = "") -> list[str]:
    """Return normalised candidate strings to search for in a YouTube title.

    Base path — if the team has an entry in TEAM_TITLE_ALIASES (keyed by the
    exact FD team.name), use those strings normalised (they replace the
    auto-derived set); otherwise call _auto_tokens() which derives candidates
    from the FD {name, shortName, tla} triplet plus progressively stripped
    variants (handles newly promoted/relegated teams with no explicit entry).

    Override path — any admin-approved tokens for this team (team-aliases.json)
    are then APPENDED, deduped. They only ever add coverage.

    Any one candidate appearing as a substring of the normalised title is a hit.
    """
    override = TEAM_TITLE_ALIASES.get(team_name)
    tokens = [_normalize(a) for a in override] if override \
        else _auto_tokens(team_name, short_name, tla)
    for extra in _team_alias_overrides().get(team_name, []):
        n = _normalize(extra)
        if n and n not in tokens:
            tokens.append(n)
    return tokens


# Regex patterns used to auto-discover per-gameweek playlists from competition channels.
# {n} is replaced with the actual matchday number before compiling (case-insensitive).
# Patterns are tried in order; first match wins.
COMP_GW_PLAYLIST_PATTERNS: dict[str, list[str]] = {
    # Season-wide highlights playlists (no {n} — team-name matching within the playlist)
    "Premier League":   [r"\bclub\s+highlights\b"],
    # Per-GW playlists (use {n} substituted with matchday number)
    # LaLiga channel per-GW playlists: "RESÚMENES J38 | LALIGA EA SPORTS 2025/26"
    "LaLiga":           [r"\bj\s*{n}\b", r"\bjornada\s*{n}\b"],
    "Serie A":          [r"\bround\s*{n}\b"],
    "Bundesliga":       [r"\bmatchday\s*{n}\b"],
    "Ligue 1":          [r"\b{n}(?:ère|ème)\s+journ[eé]e\b"],
}

# Ordered list of all expected file stems per competition
COMPETITION_FILE_STEMS: dict[str, list[str]] = {
    "Premier League":   [f"gameweek-{i}" for i in range(1, 39)],
    "LaLiga":           [f"gameweek-{i}" for i in range(1, 39)],
    "Serie A":          [f"gameweek-{i}" for i in range(1, 39)],
    "Bundesliga":       [f"gameweek-{i}" for i in range(1, 35)],
    "Ligue 1":          [f"gameweek-{i}" for i in range(1, 35)],
    "Champions League": (
        [f"matchday-{i}" for i in range(1, 9)]
        + ["playoff-leg-1", "playoff-leg-2",
           "round-of-16-leg-1", "round-of-16-leg-2",
           "quarter-final-leg-1", "quarter-final-leg-2",
           "semi-final-leg-1", "semi-final-leg-2",
           "final"]
    ),
    "Europa League":    (
        [f"matchday-{i}" for i in range(1, 9)]
        + ["playoff-leg-1", "playoff-leg-2",
           "round-of-16-leg-1", "round-of-16-leg-2",
           "quarter-final-leg-1", "quarter-final-leg-2",
           "semi-final-leg-1", "semi-final-leg-2",
           "final"]
    ),
    "Euro Cup":         (
        [f"matchday-{i}" for i in range(1, 4)]
        + ["round-of-16", "quarter-final", "semi-final", "final"]
    ),
    "World Cup":        (
        [f"matchday-{i}" for i in range(1, 4)]
        + ["round-of-32", "round-of-16", "quarter-final", "semi-final", "third-place", "final"]
    ),
    "Copa America":     (
        [f"matchday-{i}" for i in range(1, 4)]
        + ["quarter-final", "semi-final", "third-place", "final"]
    ),
}

# Display label for each file stem
FILE_STEM_LABEL: dict[str, str] = {
    **{f"gameweek-{i}": f"GW{i}" for i in range(1, 39)},
    **{f"matchday-{i}": f"MD{i}" for i in range(1, 9)},
    "playoff-leg-1":      "PO L1",
    "playoff-leg-2":      "PO L2",
    "round-of-16-leg-1":  "R16 L1",
    "round-of-16-leg-2":  "R16 L2",
    "round-of-32":        "R32",
    "round-of-16":        "R16",
    "quarter-final-leg-1": "QF L1",
    "quarter-final-leg-2": "QF L2",
    "quarter-final":      "QF",
    "semi-final-leg-1":   "SF L1",
    "semi-final-leg-2":   "SF L2",
    "semi-final":         "SF",
    "third-place":        "3rd Place",
    "final":              "Final",
}

# ── Title filter ─────────────────────────────────────────────────────────────
#
# TITLE_BLOCKLIST is checked FIRST — any match immediately rejects the video.
# TITLE_ALLOWLIST is checked second — at least one term must match to accept.
# Both checks are case-insensitive substring matches.

TITLE_BLOCKLIST: list[str] = [

    # ── English ──
    "press conference", "presser", "pre-match press", "post-match press",
    "interview", "speaks to", "talks to", "media day",
    "reaction", "reacts", "fan reaction", "player reaction",
    "training", "training session", "open training",
    "preview", "prediction", "preview show", "match preview",
    "analysis", "tactical", "breakdown",
    "watch along", "live stream", "matchday live",
    "top 10", "best goals", "best of the season", "season review",
    "all goals of the week",
    # Goals-compilation pipe label ("Real Madrid 2-0 Oviedo | GOALS | LaLiga") is a
    # pattern (TITLE_BLOCKLIST_PATTERNS): a bare "goals |" substring also caught
    # scorer lists in real highlights ("Arsenal 1-1 Man City | Haaland & Martinelli
    # Goals | Premier League", Man City / Burnley / Spurs style).
    "#shorts",               # YouTube Shorts — social clips, not highlight packages

    # ── Single-goal clips (all languages) ──────────────────────────────────────
    # Format: "The goal by [player name]" — a moment clip, not a highlights package.
    "el gol de",             # Spanish
    "le but de",             # French
    "il gol di",             # Italian
    "o gol de",              # Portuguese (Brazilian)
    "o golo de",             # Portuguese (European)
    "das tor von",           # German
    "tor von",               # German (short form)
    "the goal by",           # English

    # ── Single-goal "golazo" clips ──────────────────────────────────────────────
    # "Golazo by [player]" / "Golazo de [player]" = one spectacular goal clip.
    # Note: "CBS Sports Golazo" is a channel name and does NOT follow this pattern.
    "golazo by ",            # English:  "Golazo by Noslin"
    "golazo de ",            # Spanish:  "Golazo de Kebbal"

    # ── Milestone / anniversary clips ───────────────────────────────────────────
    # "[N] goals for [player]" or "first goal for [club]" = career milestone, not a match recap.
    "100 goals for",         # English milestone e.g. "100 Goals for Bruno"
    "every angle",           # English: "Goals from EVERY Angle" = single-goal multi-cam replay
    "primer gol",            # Spanish: "Primer gol de Raúl García" = first goal milestone
    "primers gol",           # Catalan: same pattern
    "primo gol di",          # Italian: "Primo gol di Vardy" = first goal milestone
    "primeiro gol",          # Portuguese: same pattern

    # ── Club vlog / behind-the-scenes series ────────────────────────────────────
    "un dia de partit",      # Catalan: FC Barcelona's matchday vlog series ("A Match Day")
    "un día de partido",     # Spanish equivalent

    # ── Historical season clips (all languages) ─────────────────────────────
    # Format: "de la temporada 2012/13" — throwback clip from a past season,
    # published by club channels with current competition hashtags.
    "de la temporada",       # Spanish:    "de la temporada 2012/13"
    # French "de la saison" is a pattern (TITLE_BLOCKLIST_PATTERNS): LFP's match
    # titles say "1ÈRE VICTOIRE de la saison", which is a recap, not a throwback.
    "but de la saison",      # French goal-of-the-season compilations
    "buts de la saison",
    "della stagione",        # Italian:    "della stagione 2012/13"
    "da temporada",          # Portuguese: "da temporada 2012/13"
    "der saison",            # German:     "der saison 2012/13"

    # ── Spanish ──
    "rueda de prensa",       # press conference
    "entrevista",            # interview
    "previo",                # preview
    "análisis",              # analysis
    "análisis táctico",      # tactical analysis
    "previa",                # preview
    "reacción",              # reaction
    "mini resumen",          # TUDN's one-minute shorts ("MINI RESUMEN: A vs. B - Game Highlights")

    # ── French ──
    "conférence de presse",  # press conference
    "avant-match",           # pre-match
    "après-match",           # post-match
    "analyse",               # analysis
    "réaction",              # reaction
    "entraînement",          # training

    # ── German ──
    "pressekonferenz",       # press conference
    "vorschau",              # preview
    "training einheit",      # training session
    "reaktion",              # reaction

    # ── Italian ──
    "conferenza stampa",     # press conference
    "ci sta mancando",       # post-match manager quote ("we're missing the goal") — interview snippet
    "intervista",            # interview
    "anteprima",             # preview
    "analisi",               # analysis
    "reazione",              # reaction
    "allenamento",           # training

    # ── Portuguese ──
    "coletiva de imprensa",  # press conference
    "pré-jogo",              # pre-match
    "pós-jogo",              # post-match
    "análise",               # analysis
    "treino",                # training

    # ── Arabic ──
    "مؤتمر صحفي",            # press conference
    "مقابلة",                # interview
    "تحليل",                 # analysis
    "تدريب",                 # training
    "معاينة",                # preview

    # ── Dutch ──
    "persconferentie",       # press conference
    "vooruitblik",           # preview

    # ── Turkish ──
    "basın toplantısı",      # press conference
    "röportaj",              # interview
    "önizleme",              # preview
    "analiz",                # analysis
    "antrenman",             # training
]

# Regex blocklist entries for markers a substring can't express narrowly.
# Checked together with TITLE_BLOCKLIST (blocklist always wins), on the raw
# lowercase title, for every source.
#
# Live-stream / full-match replays: channels stream matches live and keep the
# VOD ("LIVE 🔴 FC Bayern München vs. 1. FC Union Berlin | Matchday 4",
# "🚨 DIRECTO | Real Betis - Real Sociedad ⚽💚 | VÍVELO CON NOSOTROS").
# LIVE_STREAM_WORDS holds the live-stream word per language (English/German/
# Dutch "live", Spanish, French, Italian, Portuguese). Matched narrowly so the
# words elsewhere in a title never fire ("Liverpool", "what a lively game",
# "Serie A Enilive", "¡Directo a la escuadra!" = straight into the top corner):
#   - next to the red-circle 🔴 or siren 🚨 emoji (either order) — the emoji
#     alone is NOT a marker ("FIRST HALF DRAMA 🚨 | ... Highlights");
#   - as the title's leading word(s); the bare single words "directo" /
#     "diretta" only when a separator (| : -) or the end follows.
# Adding a language is a one-word config change to LIVE_STREAM_WORDS.
LIVE_STREAM_WORDS: list[str] = [
    "live",                                   # en / de / nl
    "en directo", "en vivo", "directo",       # es
    "en direct",                              # fr
    "in diretta", "diretta",                  # it
    "ao vivo",                                # pt
]
# Bare single words too common in ordinary titles to block as a leading word
# unless a separator follows.
_LIVE_WORDS_NEED_SEPARATOR: frozenset = frozenset({"directo", "diretta"})

_LIVE_ALT = "|".join(re.escape(w) for w in sorted(LIVE_STREAM_WORDS, key=len, reverse=True))
_LIVE_LEAD_ALT = "|".join(
    re.escape(w) for w in sorted(LIVE_STREAM_WORDS, key=len, reverse=True)
    if w not in _LIVE_WORDS_NEED_SEPARATOR
)
_LIVE_SEP_ALT = "|".join(re.escape(w) for w in sorted(_LIVE_WORDS_NEED_SEPARATOR))
_LIVE_EMOJI = "[🔴🚨]"
_LIVE_GAP = r"[\s️:|\-–—]*"   # spaces, emoji variation selector, separators

TITLE_BLOCKLIST_PATTERNS: list["re.Pattern[str]"] = [
    # word then emoji: "LIVE 🔴 …", "DIRECTO 🔴 …"
    re.compile(rf"\b(?:{_LIVE_ALT}){_LIVE_GAP}{_LIVE_EMOJI}"),
    # emoji then word: "🔴 LIVE …", "🚨 DIRECTO | …", "🔴EN VIVO …"
    re.compile(rf"{_LIVE_EMOJI}{_LIVE_GAP}(?:{_LIVE_ALT})\b"),
    # leading word(s): "LIVE | …", "EN DIRECTO: …", "AO VIVO - …"
    re.compile(rf"^\W*(?:{_LIVE_LEAD_ALT})\b"),
    # leading bare "DIRECTO |" / "DIRETTA:" (separator or end required)
    re.compile(rf"^\W*(?:{_LIVE_SEP_ALT})\s*(?:[|:\-–—]|$)"),
    # Historical season clip, French: "de la saison 2012/13" (a season year follows).
    re.compile(r"de la saison \d{2,4}"),
    # Goals-compilation label: a whole pipe-separated part that is just "GOALS"
    # ("2-0 Oviedo | GOALS | LaLiga", "ALL GOALS | ..."). A part naming scorers
    # ("Haaland & Martinelli Goals") is a highlights package and passes.
    re.compile(r"(?:^|\|)\s*(?:all (?:the )?)?goals\s*(?:\||$)"),
]


def fold_title(title: str) -> str:
    """[title] lowercased after NFKC folding, so stylised Unicode letters
    (Paris FC: "𝐥𝐞 𝐫𝐞́𝐬𝐮𝐦𝐞́", full-width "ＨＩＧＨＬＩＧＨＴＳ") read as the plain
    words the title gates look for. Accents stay (NFKC composes them)."""
    return unicodedata.normalize("NFKC", title).lower()


def title_block_reason(title: str) -> "str | None":
    """The blocklist entry (term or pattern) that rejects [title], else None."""
    lower = fold_title(title)
    for term in TITLE_BLOCKLIST:
        if term in lower:
            return term
    for pattern in TITLE_BLOCKLIST_PATTERNS:
        if pattern.search(lower):
            return pattern.pattern
    return None

# "entrevista" covers Spanish + Portuguese; "analyse" covers French/German/Dutch;
# "interview"/"training"/"analyse" appear in multiple languages — one entry handles all.
# These shared terms are listed once in TITLE_BLOCKLIST above.

TITLE_ALLOWLIST: list[str] = [

    # ── English ──
    "highlight", "highlights",
    "higlights",             # ITV's Euro 2024 misspelling: "HIGLIGHTS - Austria v Turkey"
    "extended highlights",
    "match highlights",
    "match recap",           # FC Bayern: "FC Bayern vs. Slavia Praha 3-5 | Champions League Match Recap"
    # "full match" intentionally excluded: bare "FULL MATCH | ..." titles are
    # full 90-min replays (e.g. FC Barcelona's channel), not highlight packages.
    # "Full Match Highlights" still passes because "highlights" is in the list.
    # "goals" intentionally excluded: covered by "gol" substring below, and
    # a bare "| GOALS |" label is blocked by TITLE_BLOCKLIST_PATTERNS.

    # ── French ──
    "résumé",                # summary/highlights
    "buts",                  # goals

    # ── Spanish / Catalan ──
    "resumen",               # summary/highlights
    "resum",                 # Catalan summary (RCD Espanyol: "⚽ RESUM J{N} | …")
    "goles",                 # goals
    "mejores momentos",      # best moments

    # ── German ──
    "zusammenfassung",       # summary/highlights
    "tore",                  # goals
    "spielzusammenfassung",  # match summary

    # ── Italian ──
    "sintesi",               # summary/highlights
    "gol",                   # goals (also Spanish/Portuguese; substring matches goles/gols/goal/goals)

    # ── Portuguese ──
    "melhores momentos",     # best moments / highlights
    "gols",                  # goals
    "resumo",                # summary/highlights

    # ── Arabic ──
    "ملخص",                  # summary/highlights
    "أهداف",                 # goals

    # ── Czech ──
    "sestřih",               # highlights (AC Sparta Praha: "Sparta 1:1 Lillestrøm | … | SESTŘIH")

    # ── Slovak ──
    "zostrih",               # highlights (Slovan: "ZOSTRIH | PSG – ŠK Slovan Bratislava 6:1")

    # ── Dutch ──
    "samenvatting",          # summary/highlights
    "doelpunten",            # goals

    # ── Turkish ──
    "özet",                  # summary/highlights
    "goller",                # goals
    "maç özeti",             # match summary

    # ── Japanese ──
    "ハイライト",              # highlights
    "ゴール",                 # goals

    # ── Korean ──
    "하이라이트",              # highlights
    "골",                    # goals
]

# Per-competition allowlist extensions applied ONLY to official competition channel
# searches (tier 2).  These terms are competition-branded and too broad for club-channel
# tier 1 searches, where a non-highlight video could legitimately mention the competition
# name.  Entries here are sponsor-agnostic and survive rebranding between seasons.
COMP_CHANNEL_TITLE_TERMS: dict[str, list[str]] = {
    # "| HL | MD 4 – Bundesliga", "| Highlights | Matchday 21 – Bundesliga 2025/26",
    # and bare "| Matchday 19" titles that lack "Bundesliga" or "Highlights".
    # NOTE: COMP_CHANNEL_REQUIRED_TERMS["Bundesliga"] below additionally requires
    # "highlights" / "| hl |", so these terms alone no longer admit a title (the
    # bare "A vs. B | Matchday N" format is the channel's full-match replay).
    "Bundesliga": ["bundesliga", "matchday"],
    # "| Week N - Ligue 1 McDonald's 25/26" — survives future sponsor changes
    "Ligue 1":    ["ligue 1"],
}

# Per-competition REQUIRED title terms for the official competition channel
# source (tier 2a GW playlist + 2b uploads) ONLY.  Where COMP_CHANNEL_TITLE_TERMS
# loosens the allowlist (any term may match), this tightens it: at least one of
# these terms must appear in the hashtag-stripped title, even when the GW
# playlist's own title would otherwise bypass the allowlist.  Club channels,
# team playlists and broadcaster playlists are never checked against it.
# Case-insensitive substring match.
COMP_CHANNEL_REQUIRED_TERMS: dict[str, list[str]] = {
    # The Bundesliga channel also uploads full-match / live replays titled
    # "A vs. B | Matchday N - Bundesliga 2026/27" (geo-locked, mostly
    # non-embeddable). Its highlights cuts always carry "| Highlights |" or the
    # short "| HL |" marker ("... | HL | MD 11 – Bundesliga").
    "Bundesliga": ["highlights", "| hl |"],
}

# Per-competition REQUIRED title terms for configured broadcaster PLAYLISTS
# (tier 4, sources.json playlists). Those playlists skip the title allowlist
# (they're curated highlights playlists), which is fine when they hold only
# highlights. TUDN's Europa League playlists also carry "MINI RESUMEN" shorts and
# single-goal clips that name both teams ("¡GOLAZO DE PULISIC! - Olympiacos vs
# AC Milan | UEFA Europa League - J5"); its packages are always titled
# "HIGHLIGHTS - A vs B" / "SUPER EXTENDED HIGHLIGHTS - ...", and TNT Sports'
# "... | UEFA Europa League Highlights". Case-insensitive substring match.
BROADCASTER_PLAYLIST_REQUIRED_TERMS: dict[str, list[str]] = {
    "Europa League": ["highlights"],
}


def has_required_term(title: str, required_terms: "list[str] | tuple[str, ...]") -> bool:
    """True when [required_terms] is empty or any term appears in the
    hashtag-stripped, lowercase [title]."""
    if not required_terms:
        return True
    lower_no_tags = re.sub(r"#\S+", "", fold_title(title))
    return any(term in lower_no_tags for term in required_terms)


# Emoji / pictographs: social-post titles ("Who is the best player to have
# played for both PSG & Roma?! 👀 | #UCL") carry them; highlights packages that
# use one ("⚽ HIGHLIGHTS ...") also name the package, so they pass the allowlist.
_EMOJI_RE = re.compile("[\U0001F000-\U0001FAFF☀-➿⬀-⯿️]")
# The fixture written out: a scoreline ("3-3", "2 : 1") or "A vs B" / "A v B".
_FIXTURE_SHAPE_RE = re.compile(r"\b\d{1,2}\s*[-–:]\s*\d{1,2}\b|\b(?:vs?|versus)\b")


def looks_like_social_post(title: str) -> bool:
    """True for a social clip (quiz, reaction, hype short) rather than a
    highlights package: the title carries emoji, has no highlights word and
    doesn't write the fixture out (no scoreline, no "A vs B"). Broadcasters
    mix these into their curated highlights playlists (DAZN Football's UCL
    playlist: "Who is the best player to have played for both PSG & Roma?! 👀"),
    so the playlist-level allowlist bypass must not cover them. Club playlist
    titles like "VALENCIA 0 vs 5 FC BARCELONA | LALIGA 🔵🔴" are kept."""
    if not _EMOJI_RE.search(title):
        return False
    lower_no_tags = re.sub(r"#\S+", "", fold_title(title))
    if any(term in lower_no_tags for term in TITLE_ALLOWLIST) or TITLE_ALLOWLIST_WORDS_RE.search(lower_no_tags):
        return False
    return not _FIXTURE_SHAPE_RE.search(lower_no_tags)


# Club channels (sources.json ``teams`` channel IDs) whose match recaps carry no
# highlights word but always state the final score: Olympique Lyonnais
# ("OL - Crystal Palace : Une victoire sous pression (3-2)") and Olympique de
# Marseille ("OM 1-0 LEVSKI SOFIA : Les Olympiens enchaînent en Europa League").
# Their Europa League recaps play in France (OL) or everywhere, where no
# broadcaster clip does (Gap finder, 2026-12-07). Club uploads only (tier 1a/1b).
# 2026-12-09: Stade Rennais ("UEL - J3 | Rennes tient tête à la Juventus ! (2-2)",
# Ligue 1 "J12 | Le SRFC s'incline à Toulouse (3-2)") and FC Ararat-Armenia
# ("UEFA Europa League | FC Salzburg vs FC Ararat-Armenia [2:0]").
# 2026-12-22: Lille, Napoli and Inter, whose Champions League recaps play in France.
# Matthieu watched one of each and confirmed it shows the match; Slavia Praha's
# ("NIKDO SE NETRAPTE | Slavia - RC Lens 2:3 | Liga mistrů") does not, so it stays
# out. Why this is a list: taking score recaps from every club channel would wrongly
# take 44 of the 283 titles in club_channel_titles_2026_12.json (press conferences,
# interviews, single goals, full-match replays).
CLUB_SCORE_RECAP_CHANNELS: frozenset[str] = frozenset({
    "UCzHCZXmqIdjqRnpdp0l_T6g",   # Olympique Lyonnais
    "UCoKweTwEeA-D9vuSVw_Z_DQ",   # Olympique de Marseille
    "UC96bdUrtQVEqx_OmKwFAgXg",   # Stade Rennais F.C.
    "UCFzwA2WTexgusRXuBLTGPgw",   # FC Ararat-Armenia
    "UCae9u1pNGzaklyZC8OKkeCQ",   # Lille OSC
    "UCTnCzHi0P6MH83er5OfZbzQ",   # SSC Napoli
    "UCvXzEblUa0cfny4HAJ_ZOWw",   # FC Internazionale Milano
})
# Recap-shaped titles that aren't the match package (only checked by the recap
# rule; the main blocklist still applies first).
SCORE_RECAP_NOT_TERMS: tuple[str, ...] = (
    "coulisses", "immersion", "vestiaire", "bord terrain", "bord du terrain",
    "behind the scenes", "unique angle", "tunnel", "inside", "en tribune",
)


def is_score_recap_title(title: str, fixture: dict) -> bool:
    """True when a club recap title (CLUB_SCORE_RECAP_CHANNELS) states this
    fixture's final score: not blocked, not a social post, none of
    SCORE_RECAP_NOT_TERMS, and at least one stated scoreline is an acceptable
    score for the FINISHED fixture (so a fixture without a score never passes).
    The caller has already required both team names."""
    if not title or title_block_reason(title) or looks_like_social_post(title):
        return False
    lower = fold_title(title)
    if any(term in lower for term in SCORE_RECAP_NOT_TERMS):
        return False
    accepted = acceptable_scores(fixture)
    if not accepted:
        return False
    return any(s in accepted for s in extract_title_scorelines(title))


def states_final_score(title: str, fixture: dict) -> bool:
    """True when [title] states this FINISHED fixture's final score (either
    order; a fixture without a score never passes)."""
    accepted = acceptable_scores(fixture)
    return bool(accepted) and any(s in accepted for s in extract_title_scorelines(title))


def published_before_kickoff(published_at: str, kickoff: str) -> bool:
    """True when the ISO [published_at] (a playlist item's time added, or a
    video's upload time) is earlier than the ISO [kickoff]: such a clip can't
    show the match. Unparseable or missing values are False (no guard)."""
    if not published_at or not kickoff or len(published_at) <= 10 or len(kickoff) <= 10:
        return False
    try:
        pub = datetime.fromisoformat(published_at.replace("Z", "+00:00"))
        ko = datetime.fromisoformat(kickoff.replace("Z", "+00:00"))
    except ValueError:
        return False
    if pub.tzinfo is None:
        pub = pub.replace(tzinfo=timezone.utc)
    if ko.tzinfo is None:
        ko = ko.replace(tzinfo=timezone.utc)
    return pub < ko


# Allowlist terms too short for substring matching: whole words only. "HL" is
# Genoa's and Lecce's highlights label ("HL | INTER 4-0 GENOA | SERIE A",
# "Napoli-Lecce 0-1 | HL Serie A Enilive"), 2026-12-09.
TITLE_ALLOWLIST_WORDS: tuple[str, ...] = ("hl",)
TITLE_ALLOWLIST_WORDS_RE = re.compile(
    r"(?<![\w])(?:" + "|".join(map(re.escape, TITLE_ALLOWLIST_WORDS)) + r")(?![\w])")


def is_highlight_title(
    title: str,
    extra_allowlist: "list[str] | tuple[str, ...]" = (),
    require_allowlist: bool = True,
    required_terms: "list[str] | tuple[str, ...]" = (),
) -> bool:
    """
    Return True only when the video title passes both filters:

    1. Blocklist (checked first — always wins): if any blocklist term is found
       in the raw lowercase title the video is rejected immediately, regardless
       of allowlist matches.
    2. Allowlist: at least one allowlist term must appear in the title **with
       hashtags stripped out**.  Stripping prevents hashtag-only passes such as
       ``#LaLigaHighlights`` matching the allowlist term ``"highlights"`` — a
       common pattern on social/Shorts clips that are not highlight packages.
       Skipped when ``require_allowlist=False`` (caller knows the playlist title
       already signals this is a highlights playlist).

    ``extra_allowlist`` is an optional per-source extension (e.g. competition-name
    terms for official competition channel searches) that is checked after the main
    allowlist without affecting other search tiers.

    ``required_terms`` is an optional per-source AND gate (see
    COMP_CHANNEL_REQUIRED_TERMS): when given, at least one term must appear in
    the hashtag-stripped title.  It is checked even when ``require_allowlist``
    is False.

    Both checks are case-insensitive (stylised Unicode folded, fold_title) and
    cover 13 languages: English, Spanish, French, German, Italian, Portuguese,
    Arabic, Czech, Slovak, Dutch, Turkish, Japanese, Korean.
    """
    lower = fold_title(title)

    # Step 1 — blocklist on the raw title (hashtags included so "#shorts" fires)
    blocked_by = title_block_reason(title)
    if blocked_by:
        log.debug(f"Title blocked ({blocked_by!r}): {title!r}")
        return False

    # Step 1b — per-source required terms (tightening gate)
    if not has_required_term(title, required_terms):
        log.debug(f"Title missing required term {list(required_terms)!r}: {title!r}")
        return False

    if not require_allowlist:
        return True

    # Step 2 — allowlist on the hashtag-stripped title.
    # Removes every #word token so that "#LaLigaHighlights" does NOT satisfy
    # the "highlights" allowlist entry.  A genuine highlights title always has
    # the keyword in the non-hashtag body (e.g. "HIGHLIGHTS | LALIGA EA SPORTS").
    lower_no_tags = re.sub(r"#\S+", "", lower).strip()
    for term in (*TITLE_ALLOWLIST, *extra_allowlist):
        if term in lower_no_tags:
            return True
    if TITLE_ALLOWLIST_WORDS_RE.search(lower_no_tags):
        return True

    log.debug(f"Title failed allowlist: {title!r}")
    return False


def is_laliga_highlight_title(title: str) -> bool:
    """
    Gate for videos discovered via the LaLiga competition channel (tier 2).

    Returns True when the title contains either:
    - 'highlights laliga'  — e.g. "HIGHLIGHTS LALIGA EA SPORTS"
    - 'resumen laliga'     — e.g. "TEAM A 2 - 1 TEAM B | RESUMEN LALIGA EA SPORTS"

    Both are the official LaLiga match-highlights title formats.  Sponsor suffixes
    (e.g. 'EA SPORTS') are ignored — the check is durable across season rebranding.

    Applied exclusively to tier-2 LaLiga results in resolve_videos_for_fixture() and
    in clean_highlights.py.  Team-channel (tier 1) and broadcaster-playlist (tier 4)
    LaLiga videos are never evaluated against this function.
    """
    normalised = " ".join(title.lower().split())
    return "highlights laliga" in normalised or "resumen laliga" in normalised


# ── Video quality helpers ─────────────────────────────────────────────────────


def _parse_iso8601_duration(duration: str) -> int:
    """Parse an ISO 8601 duration string (e.g. 'PT4M13S') to total seconds."""
    m = re.match(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", duration or "")
    if not m:
        return 0
    return int(m.group(1) or 0) * 3600 + int(m.group(2) or 0) * 60 + int(m.group(3) or 0)


def fetch_video_details(
    video_ids: list[str],
    yt_key: str,
    quota: "QuotaTracker",
    cap: int,
) -> dict[str, dict]:
    """
    Fetch duration, thumbnail orientation, and embeddability for up to 50 video
    IDs in one API call.

    Returns {video_id: {"duration_seconds": int, "is_portrait": bool,
    "is_embeddable": bool, "is_region_restricted": bool}}.
    Videos missing from the response are omitted — callers should treat absent
    entries as "unknown, do not filter".
    ``is_embeddable`` reflects status.embeddable: a clip whose owner disabled
    embedding plays on youtube.com but cannot load in the app's IFrame player
    (YouTube error 101/150 → a dead "Video unavailable" card), so callers
    prefer embeddable clips. Absent status defaults to True (don't penalise
    missing metadata, consistent with the duration/portrait filters).
    ``is_region_restricted`` reflects contentDetails.regionRestriction: True when
    the clip carries an ``allowed`` list (even an empty one) or a non-empty
    ``blocked`` list (e.g. US-only broadcaster highlights), so it will NOT play
    for some viewers. Callers prefer globally-available clips. Only an absent
    regionRestriction object means global. ``is_playable_nowhere`` is True for
    a present-but-empty ``allowed`` list. See region_is_restricted().
    Costs 1 quota unit regardless of the number of IDs (up to the 50-ID batch limit).
    Raises QuotaCapReached on HTTP 403.
    """
    if not video_ids:
        return {}
    quota_check(quota, "videos.list")  # refuses before the call (shared budget)
    try:
        resp = requests.get(
            YT_VIDEOS,
            params={
                "part":   "contentDetails,snippet,status",
                "id":     ",".join(video_ids[:50]),
                "key":    yt_key,
                "fields": "items(id,contentDetails/duration,"
                          "contentDetails/regionRestriction,"
                          "snippet/thumbnails,status/embeddable)",
            },
            timeout=15,
        )
    except requests.RequestException as exc:
        log.warning(f"Network error fetching video details: {exc}")
        return {}

    if resp.status_code == 403:
        raise QuotaCapReached("YouTube 403 on videos.list — quota exhausted")
    if not resp.ok:
        log.warning(f"YouTube videos.list HTTP {resp.status_code} — skipping quality filter")
        return {}

    quota_record(quota, cap, "videos.list")

    out: dict[str, dict] = {}
    for item in resp.json().get("items", []):
        vid_id   = item.get("id", "")
        duration = _parse_iso8601_duration(
            item.get("contentDetails", {}).get("duration", "")
        )
        thumbs   = item.get("snippet", {}).get("thumbnails", {})
        portrait = False
        for size in ("maxres", "standard", "high", "medium", "default"):
            t = thumbs.get(size, {})
            w, h = t.get("width", 0), t.get("height", 0)
            if w > 0 and h > 0:
                portrait = h > w
                break
        # status.embeddable is absent only when the status part is unavailable;
        # default True so an unknown never gets penalised (see docstring).
        embeddable = item.get("status", {}).get("embeddable", True)
        # regionRestriction carries an "allowed" or "blocked" country list when
        # the clip is geo-locked; its absence means the clip plays worldwide.
        region = item.get("contentDetails", {}).get("regionRestriction")
        if vid_id:
            out[vid_id] = {
                "duration_seconds":     duration,
                "is_portrait":          portrait,
                "is_embeddable":        embeddable,
                "is_region_restricted": region_is_restricted(region),
                "is_playable_nowhere":  region_is_playable_nowhere(region),
                # Raw contentDetails.regionRestriction (None = everywhere), for
                # per-country checks via region_is_playable_in().
                "region_restriction":   region,
            }
    return out


def prefer_embeddable(
    videos: list[dict],
    details: dict[str, dict],
) -> tuple[list[dict], list[dict]]:
    """Split quality-passed candidates into (kept, dropped) by embeddability.

    A clip whose owner disabled embedding cannot load in the app's IFrame player
    (it shows a "Watch on YouTube" fallback instead), so when a batch contains at
    least one embeddable clip we keep ONLY the embeddable ones and drop the rest.
    When every candidate is non-embeddable we keep them all — a non-embeddable
    clip that still plays on youtube.com beats no highlight at all, and the app's
    fallback keeps it reachable. A video absent from [details] has unknown status
    and is treated as embeddable (never penalise missing metadata, matching the
    duration/portrait filters).

    Pure so it can be unit-tested without the YouTube API.
    """
    def _ok(v: dict) -> bool:
        return details.get(v["video_id"], {}).get("is_embeddable", True)

    embeddable = [v for v in videos if _ok(v)]
    if not embeddable:
        return videos, []
    dropped = [v for v in videos if not _ok(v)]
    return embeddable, dropped


# ── Region availability (contentDetails.regionRestriction) ────────────────────
#
# Semantics (YouTube Data API):
#   - regionRestriction absent      → playable everywhere
#   - {"allowed": [..]}             → playable ONLY in the listed countries;
#                                     an EMPTY allowed list = playable nowhere
#   - {"blocked": [..]}             → playable everywhere except the listed
#                                     countries; an empty blocked list = everywhere
# "allowed" takes precedence if both keys are ever present.


def region_is_playable_in(region: "dict | None", country: str) -> bool:
    """True when a clip with this regionRestriction plays in [country] (ISO alpha-2)."""
    if region is None:
        return True
    cc = country.upper()
    if "allowed" in region:
        return cc in (region.get("allowed") or [])
    return cc not in (region.get("blocked") or [])


def compact_region(region: "dict | None") -> dict:
    """contentDetails.regionRestriction -> the cache's compact per-video ``region``.

    ``{}`` plays everywhere; ``{"allowed": [...]}`` only there ([] = nowhere);
    ``{"blocked": [...]}`` everywhere but there. Codes upper-case and sorted so
    the JSON stays diff-stable. See scripts/video_regions.py.
    """
    if not region:
        return {}
    if "allowed" in region:
        return {"allowed": sorted({c.upper() for c in (region.get("allowed") or [])})}
    blocked = sorted({c.upper() for c in (region.get("blocked") or [])})
    return {"blocked": blocked} if blocked else {}


def video_options(videos: "list[dict] | None") -> "list[dict] | None":
    """Every candidate's (video_id, region), for files that publish only one
    video per match (home-index, tournament-groups), so the app can pick one
    that plays in the viewer's country. None when no candidate is restricted:
    then the first video plays everywhere and the single id is enough (keeps
    those files small). A video without ``region`` (not checked yet) counts as
    unrestricted.
    """
    vids = [v for v in (videos or []) if v.get("video_id")]
    if not any(v.get("region") for v in vids):
        return None
    return [{"video_id": v["video_id"], "region": v.get("region") or {}} for v in vids]


def region_is_restricted(region: "dict | None") -> bool:
    """True when the clip is unavailable in at least one country (any allowed
    list, including an empty one, or a non-empty blocked list)."""
    if region is None:
        return False
    return "allowed" in region or bool(region.get("blocked"))


def region_is_playable_nowhere(region: "dict | None") -> bool:
    """True for a present-but-empty allowed list (the clip plays in no country)."""
    return region is not None and "allowed" in region and not region.get("allowed")


def prefer_unrestricted(
    videos: list[dict],
    details: dict[str, dict],
) -> tuple[list[dict], list[dict]]:
    """Split quality-passed candidates into (kept, dropped) by region availability.

    A geo-locked clip (e.g. a US-only broadcaster upload) does not play for
    viewers outside its allowed region — in the app it is a silent black box that
    YouTube doesn't even flag, so no "Watch on YouTube" fallback fires. When a
    batch contains at least one globally-available clip we keep ONLY those and drop
    the region-locked ones. When EVERY candidate is region-locked we keep them all
    (a locked clip that plays for some viewers beats no highlight). A video absent
    from [details] has unknown status and is treated as unrestricted (never
    penalise missing metadata, matching the embeddability/quality filters).

    Region availability is the more severe block (a locked clip is dead with no
    fallback), so callers apply this BEFORE the embeddability preference.

    A clip that plays NOWHERE (empty ``allowed`` list) is always dropped, even
    when it is the only candidate: it plays for no viewer, so it is worse than
    no highlight and must not block a later source from being tried.

    Pure so it can be unit-tested without the YouTube API.
    """
    def _nowhere(v: dict) -> bool:
        return details.get(v["video_id"], {}).get("is_playable_nowhere", False)

    def _global(v: dict) -> bool:
        return not details.get(v["video_id"], {}).get("is_region_restricted", False)

    nowhere  = [v for v in videos if _nowhere(v)]
    playable = [v for v in videos if not _nowhere(v)]
    unrestricted = [v for v in playable if _global(v)]
    if not unrestricted:
        return playable, nowhere
    dropped = nowhere + [v for v in playable if not _global(v)]
    return unrestricted, dropped


def find_gameweek_playlist(
    channel_id: str,
    matchday: int | None,
    stage: str,
    comp_name: str,
    *,
    yt_key: str,
    quota: "QuotaTracker",
    cap: int,
    cache: dict,
) -> "tuple[str, str] | None":
    """
    Discover the per-gameweek playlist published by a competition's official channel.

    Calls ``playlists.list`` (1 unit) and matches playlist titles against
    ``COMP_GW_PLAYLIST_PATTERNS``.  Results (including None) are stored in
    ``cache`` so multiple fixtures sharing the same playlist avoid redundant
    API calls:

    - Per-GW patterns (containing ``{n}``): keyed by ``(channel_id, matchday)``
      so all fixtures in the same gameweek share one call.
    - Season-wide patterns (no ``{n}``, e.g. LaLiga Highlights, PL Club
      Highlights): keyed by ``(channel_id, None)`` so every fixture in the
      competition shares a single call — the playlist is the same regardless
      of matchday.

    Returns ``(playlist_id, playlist_title)`` on first title match, or None when:
      - ``matchday`` is None (knockout fixtures; matchday = leg number, not GW)
      - The competition has no defined patterns
      - The stage is a knockout stage for a STAGE_AWARE_COMP (to avoid
        conflating "leg 1" with "Matchday 1")
      - No playlist title matches the pattern
    """
    # For knockout-stage competitions, matchday is the leg number (1/2),
    # which would incorrectly match "Matchday 1" / "Matchday 2" playlists.
    if matchday is None:
        return None
    if comp_name in STAGE_AWARE_COMPS and stage not in ("LEAGUE_STAGE", "GROUP_STAGE"):
        return None
    if comp_name not in COMP_GW_PLAYLIST_PATTERNS:
        return None

    comp_patterns = COMP_GW_PLAYLIST_PATTERNS[comp_name]
    matchday_specific = any("{n}" in p for p in comp_patterns)
    cache_key = (channel_id, matchday if matchday_specific else None)
    if cache_key in cache:
        return cache[cache_key]

    patterns = [
        re.compile(p.replace("{n}", re.escape(str(matchday))), re.IGNORECASE)
        for p in comp_patterns
    ]

    # Channels may have >50 playlists (multiple seasons + bonus content), so
    # paginate until we find a match or exhaust the channel's playlist list.
    # Each page costs 1 quota unit; cap at 5 pages (250 playlists) to stay lean.
    _MAX_PAGES   = 5
    found        = None
    found_title  = ""
    page_token   = ""

    for _ in range(_MAX_PAGES):
        params: dict = {
            "part":       "snippet",
            "channelId":  channel_id,
            "maxResults": 50,
            "key":        yt_key,
        }
        if page_token:
            params["pageToken"] = page_token

        quota_check(quota, "playlists.list")
        try:
            resp = requests.get(YT_PLAYLISTS, params=params, timeout=15)
        except requests.RequestException as exc:
            log.warning(f"Network error fetching playlists for channel {channel_id}: {exc}")
            break

        if resp.status_code == 403:
            raise QuotaCapReached("YouTube 403 on playlists.list — quota exhausted")
        if not resp.ok:
            log.warning(
                f"YouTube playlists.list HTTP {resp.status_code} for {channel_id} — skipping"
            )
            break

        quota_record(quota, cap, "playlists.list")
        data = resp.json()

        for item in data.get("items", []):
            title = item.get("snippet", {}).get("title", "")
            pl_id = item.get("id", "")
            if pl_id and any(pat.search(title) for pat in patterns):
                found       = pl_id
                found_title = title
                log.info(
                    f"  Discovered GW playlist for {comp_name} MD{matchday}: "
                    f"{title!r} → {pl_id}"
                )
                break

        if found:
            break

        page_token = data.get("nextPageToken", "")
        if not page_token:
            break

    if not found:
        log.debug(
            f"No GW playlist found for {comp_name} MD{matchday} on channel {channel_id}"
        )

    cache[cache_key] = (found, found_title) if found else None
    return (found, found_title) if found else None


# ── Exception ─────────────────────────────────────────────────────────────────


# QuotaCapReached is defined in youtube_quota.py (re-exported below).


# ── Season / time helpers ─────────────────────────────────────────────────────

# Competitions that run in the calendar year (June-July) rather than the
# August-July domestic football season.  For these, the season year equals
# the calendar year of the tournament (e.g. WC 2026 → season=2026), even
# when current_season() would otherwise return year-1 (e.g. in May/June).
SUMMER_TOURNAMENT_COMPS: set[str] = {"World Cup", "Euro Cup", "Copa America"}

# Each summer tournament has a known anchor year and a recurrence period.
# season_for_competition uses these to find the most recent edition year that
# is <= today, so the app always shows the latest completed tournament while
# correctly stepping forward when a new edition year arrives.
#
# To register a new edition: update anchor_year to the next scheduled year
# once it is confirmed (the period handles all future editions automatically).
SUMMER_TOURNAMENT_CYCLE: dict[str, tuple[int, int]] = {
    "World Cup":    (2022, 4),   # 2022, 2026, 2030 …
    "Euro Cup":     (2024, 4),   # 2020, 2024, 2028 …
    "Copa America": (2024, 4),   # 2021, 2024, 2028 …
}


def season_for_competition(comp_name: str, now=None) -> int:
    """Return the football-data.org season year to query for a given competition.

    Domestic leagues and UCL/UEL delegate to current_season() from season_utils
    (the canonical August-threshold rule).  Summer tournaments use
    SUMMER_TOURNAMENT_CYCLE to return the most recent edition year <= today.

    now is injectable for unit tests; defaults to UTC today.
    """
    if comp_name not in SUMMER_TOURNAMENT_COMPS:
        return current_season(now)
    if now is None:
        now = datetime.now(timezone.utc)
    cycle = SUMMER_TOURNAMENT_CYCLE.get(comp_name)
    if cycle is None:
        return now.year
    anchor, period = cycle
    current_year = now.year
    completed = (current_year - anchor) // period
    return anchor + completed * period


def utc_now_iso() -> str:
    """Return current UTC time as an ISO-8601 string with 'Z' suffix."""
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


# ── File I/O helpers ──────────────────────────────────────────────────────────


def write_json_atomic(path: Path, data: dict) -> None:
    """Atomic write: write to a sibling temp file, then os.replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp.json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
            f.write("\n")
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


# Backward-compat aliases kept for any callers using the old names
write_gw_file = write_json_atomic


def load_json_file(path: Path) -> dict | None:
    """Load a JSON file; return None on missing file or parse error."""
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return None
    except (json.JSONDecodeError, OSError) as exc:
        log.warning(f"Could not read {path}: {exc}")
        return None


load_gw_file = load_json_file  # backward-compat alias


# ── Quota tracker ─────────────────────────────────────────────────────────────
#
# One shared tracker for every YouTube-spending job lives in youtube_quota.py
# (Pacific quota day, per-job budgets from quota-config.json, the fetch reserve,
# per-method counts). Re-exported here so existing imports keep working.
from youtube_quota import (  # noqa: E402
    QUOTA_DAY_BASIS,
    QUOTA_RUN_PATH,
    QuotaCapReached,
    QuotaTracker,
    _nth_sunday,
    pacific_utc_offset,
    quota_check,
    quota_record,
    youtube_quota_day,
)


# ── football-data.org helper ──────────────────────────────────────────────────


def fd_get(url: str, fd_key: str, params: dict | None = None) -> requests.Response:
    """
    GET from football-data.org. Backs off 60 s and retries once on 429.
    Exits non-zero if rate-limited a second time in a row.
    """
    headers = {"X-Auth-Token": fd_key}
    resp = requests.get(url, headers=headers, params=params or {}, timeout=15)
    if resp.status_code == 429:
        log.warning("football-data.org rate-limited — backing off 60 s")
        time.sleep(60)
        resp = requests.get(url, headers=headers, params=params or {}, timeout=15)
        if resp.status_code == 429:
            log.error("football-data.org rate-limited again — aborting")
            sys.exit(1)
    return resp


# ── ID helpers ────────────────────────────────────────────────────────────────


def extract_channel_id(value: str) -> str | None:
    """
    Return a clean UC... channel ID, or None if the value is a full YouTube
    URL, an empty string, or otherwise not a bare channel ID.
    """
    if not value or not isinstance(value, str):
        return None
    v = value.strip()
    return v if re.fullmatch(r"UC[A-Za-z0-9_\-]{20,}", v) else None


def extract_playlist_id(value: str) -> str | None:
    """Return a clean PL... playlist ID, or None if invalid.

    Accepts any PL-prefixed ID whose body consists solely of alphanumeric,
    underscore, or dash characters.  Length is intentionally unconstrained:
    YouTube serves real playlists at IDs shorter than the common 34-char form
    (e.g. PLXHZm5xDlEdQ at 13 chars).  Resolution + owner verification in
    verify_playlist_owners() is the authoritative validity check; character
    count is not.
    """
    if not value or not isinstance(value, str):
        return None
    v = value.strip()
    return v if re.fullmatch(r"PL[A-Za-z0-9_\-]+", v) else None


def channel_to_uploads(channel_id: str) -> str:
    """Convert UC... channel ID to its uploads playlist (replace UC prefix with UU)."""
    return "UU" + channel_id[2:] if channel_id.startswith("UC") else channel_id


# ── Config loading ────────────────────────────────────────────────────────────


def load_sources() -> dict:
    """
    Parse sources.json into four lookup dicts.
    Silently skips entries containing full URLs instead of bare channel/playlist IDs.
    """
    with open(SOURCES_JSON, encoding="utf-8") as f:
        raw = json.load(f)

    # Tier 2: official competition channel IDs
    competition_channels: dict[str, str] = {}
    for comp, val in raw.get("competitions", {}).items():
        cid = extract_channel_id(val)
        if cid:
            competition_channels[comp] = cid

    # Tier 1a/1b: official club channel IDs
    team_channels: dict[str, str] = {}
    for team, val in raw.get("teams", {}).items():
        cid = extract_channel_id(val)
        if cid:
            team_channels[team] = cid

    # Tier 4: broadcaster playlists  —  {competition: {broadcaster: [PLxxx, ...]}}
    competition_playlists: dict[str, dict[str, list[str]]] = {}
    for comp, broadcasters in raw.get("playlists", {}).items():
        if not isinstance(broadcasters, dict):
            continue
        bmap: dict[str, list[str]] = {}
        for bcast, ids in broadcasters.items():
            if isinstance(ids, list):
                clean = []
                for i in ids:
                    p = extract_playlist_id(i)
                    if p:
                        clean.append(p)
                    elif isinstance(i, str) and i.startswith("PL"):
                        log.warning(
                            "sources.json: playlist ID %r for %s/%s is invalid "
                            "(PL IDs must match PL[A-Za-z0-9_-]{20,}); skipping",
                            i, comp, bcast,
                        )
            elif isinstance(ids, str):
                p = extract_playlist_id(ids)
                if not p and isinstance(ids, str) and ids.startswith("PL"):
                    log.warning(
                        "sources.json: playlist ID %r for %s/%s is invalid; skipping",
                        ids, comp, bcast,
                    )
                clean = [p] if p else []
            else:
                clean = []
            if clean:
                bmap[bcast] = clean
        if bmap:
            competition_playlists[comp] = bmap

    # Tier 1c/1d: competition-scoped team playlists  —  {competition: {team: PLxxx}}
    team_playlists: dict[str, dict[str, str]] = {}
    for comp, teams in raw.get("teamPlaylists", {}).items():
        if not isinstance(teams, dict):
            continue
        tmap: dict[str, str] = {}
        for team, pid in teams.items():
            p = extract_playlist_id(pid)
            if p:
                tmap[team] = p
        if tmap:
            team_playlists[comp] = tmap

    log.info(
        f"Config loaded: {len(competition_channels)} competition channels, "
        f"{len(team_channels)} team channels, "
        f"{len(competition_playlists)} competitions with broadcaster playlists, "
        f"{len(team_playlists)} competitions with team playlists"
    )
    # Broadcaster channel uploads  —  {competition: [{label, channel_id,
    # required_terms, countries}]}. For broadcasters whose highlights sit only in
    # their general uploads (e.g. TNT Sports Football's UCL highlights, GB/IE), so a
    # required title phrase keeps their other competitions out. Tier 4, after the
    # curated broadcaster playlists.
    broadcaster_channels: dict[str, list[dict]] = {}
    for comp, entries in (raw.get("broadcasterChannels") or {}).items():
        for e in entries or []:
            cid = extract_channel_id((e or {}).get("channelId", ""))
            terms = [t.strip().lower() for t in (e.get("requiredTerms") or []) if t and t.strip()]
            if not cid or not terms:
                log.warning(f"broadcasterChannels[{comp!r}]: skipping entry without a "
                            f"channelId or requiredTerms: {e!r}")
                continue
            broadcaster_channels.setdefault(comp, []).append({
                "label": e.get("label") or cid,
                "channel_id": cid,
                "required_terms": terms,
                "countries": [c.upper() for c in (e.get("countries") or [])],
            })

    return {
        "broadcaster_channels": broadcaster_channels,
        "competition_channels":  competition_channels,
        "team_channels":         team_channels,
        "competition_playlists": competition_playlists,
        "team_playlists":        team_playlists,
    }


# ── Stage → file stem mapping ─────────────────────────────────────────────────


def stage_to_file_stem(stage: str, matchday: int | None, comp_name: str) -> str | None:
    """
    Convert a football-data.org stage string to a file stem.

    For non-STAGE_AWARE_COMPS (domestic leagues): returns "gameweek-{matchday}".
    For STAGE_AWARE_COMPS (UCL/UEL/Euro Cup/World Cup): maps the stage string.

    Returns None if the stage is unrecognised (caller should skip the fixture).
    """
    if comp_name not in STAGE_AWARE_COMPS:
        if matchday is None:
            return None
        return f"gameweek-{matchday}"

    two_legged = comp_name in TWO_LEGGED_COMPS

    if stage in ("LEAGUE_STAGE", "GROUP_STAGE"):
        if matchday is None:
            return None
        return f"matchday-{matchday}"
    elif stage == "PLAYOFFS":
        if matchday is None:
            return None
        return f"playoff-leg-{matchday}"
    elif stage == "LAST_32":
        return "round-of-32"
    elif stage == "LAST_16":
        if two_legged:
            if matchday is None:
                return None
            return f"round-of-16-leg-{matchday}"
        return "round-of-16"
    elif stage == "QUARTER_FINALS":
        if two_legged:
            if matchday is None:
                return None
            return f"quarter-final-leg-{matchday}"
        return "quarter-final"
    elif stage == "SEMI_FINALS":
        if two_legged:
            if matchday is None:
                return None
            return f"semi-final-leg-{matchday}"
        return "semi-final"
    elif stage == "THIRD_PLACE":
        return "third-place"
    elif stage == "FINAL":
        return "final"
    else:
        log.debug(f"Unrecognised stage {stage!r} for {comp_name} — skipping")
        return None


# ── Gameweek file helpers ─────────────────────────────────────────────────────


def gw_filename(comp_name: str, stem: str) -> str:
    return f"{stem}.json"


def gw_path(comp_name: str, stem: str, season: int) -> Path:
    return HIGHLIGHTS_DIR / COMPETITION_SLUG_MAP[comp_name] / str(season) / f"{stem}.json"


def is_same_tournament_edition(
    existing: dict | None,
    fixtures: list[dict],
    comp_name: str,
) -> bool:
    """
    Return True when the existing file belongs to the same tournament edition
    as the incoming fixtures.

    Only meaningful for non-annual summer tournaments (World Cup, Euro Cup).
    For these competitions the same file path (e.g. ``matchday-1.json``) is
    reused across editions, so we must detect when new-edition fixtures would
    otherwise be merged into old-edition data.

    Detection strategy: compare the calendar year of the first fixture date in
    the existing file against the calendar year of the first incoming fixture.
    A mismatch means a new tournament edition has started and the old file
    should be treated as empty (``merge_into_gw`` will overwrite it).

    For domestic leagues and UCL/UEL this always returns True (no-op).
    """
    if comp_name not in SUMMER_TOURNAMENT_COMPS:
        return True
    if existing is None or not fixtures:
        return True
    existing_matches = existing.get("matches", [])
    if not existing_matches:
        return True
    existing_year = existing_matches[0].get("date", "")[:4]
    new_year      = fixtures[0].get("date", "")[:4]
    if existing_year != new_year:
        log.info(
            f"{comp_name}: existing file is from {existing_year}, "
            f"incoming fixtures are from {new_year} — treating as new edition"
        )
        return False
    return True


def is_gameweek_complete(existing: dict | None, fixtures: list[dict]) -> bool:
    """Return True if every fixture already has at least one video in the existing file."""
    if existing is None:
        return False
    by_id: dict[int, dict] = {m["match_id"]: m for m in existing.get("matches", [])}
    for fix in fixtures:
        match = by_id.get(fix["match_id"])
        if match is None or not match.get("videos"):
            return False
    return True


# ── Scoreline guard ───────────────────────────────────────────────────────────
#
# A video whose title states a score that contradicts the match's final result
# is a different game: an archive "Classic", a women's or academy side, an
# earlier meeting.  The guard acts ONLY on a contradiction — a title without a
# scoreline, or a match with no final score, is never rejected.

# Highest goal count either side may show for a pair to count as a scoreline.
_MAX_TITLE_GOALS = 15

# "2-0", "2 – 0", "2:0".  Digit runs are taken whole, so "2025-26" is a 4-digit
# number (skipped) and never reads as "5-26".
_SCORELINE_RE = re.compile(r"(?<!\d)(\d+)[ \t]*([-–—:])[ \t]*(\d+)(?!\d)")

# Penalty-shootout / aggregate markers.  A pair inside brackets holding one, or
# directly next to one, is a shootout or two-leg tally, not the match score.
_QUALIFIER = (
    r"(?<![a-z])(?:"
    r"on\s+penalties|penalt(?:y|ies)|penaltis|penales|penáltis|pénaltis|pens?|pso|p\."
    r"|rigori|d\.?c\.?r\.?|tirs\s+au\s+but|t\.a\.b\.?|tab|i\.\s?e\.?|n\.\s?e\.?"
    r"|elfmeter\w*|on\s+aggregate|aggregate|aggregato|agg\.?|global|cumulé|cumule"
    r"|insgesamt|gesamt|totale|totaal"
    r")(?![a-z])"
)
_QUALIFIER_RE        = re.compile(_QUALIFIER, re.IGNORECASE)
_QUALIFIER_AFTER_RE  = re.compile(r"[\s.,;:)\]]*" + _QUALIFIER, re.IGNORECASE)
_QUALIFIER_BEFORE_RE = re.compile(_QUALIFIER + r"[\s.,;:(\[]*\Z", re.IGNORECASE)
_BRACKETS_RE         = re.compile(r"[(\[{][^()\[\]{}]*[)\]}]")

# Kick-off times: "17:30", "15:00h", "3:00 pm", "8:00 CET".
_CLOCK_SUFFIX_RE = re.compile(
    r"\s*(?:h|hrs?|am|pm|a\.m\.|p\.m\.|utc|gmt|bst|cet|cest)(?![a-z])", re.IGNORECASE
)
# Numbers that label something other than goals: "Matchday 1 - 2", "Top 10 - 3",
# "Season 10-11".
_COUNTER_BEFORE_RE = re.compile(
    r"(?<![a-z])(?:matchday|md|gw|gameweek|week|wk|round|jornada|journée|journee"
    r"|spieltag|giornata|rodada|fecha|leg|part|ep|episode|top|no\.|nr\.?|season"
    r"|temporada|saison|stagione)\s*\.?\s*\Z|#\s*\Z",
    re.IGNORECASE,
)
# Intermediate scores in comeback titles: "From 3-0 To Chaos", "Win After 1-3
# Down!", "Come Back From 0-2!".
_NARRATIVE_BEFORE_RE = re.compile(r"(?<![a-z])(?:from|after|trailing|despite)\s*\Z", re.IGNORECASE)
_NARRATIVE_AFTER_RE  = re.compile(r"\s*(?:down|deficit|lead|up)(?![a-z])", re.IGNORECASE)


def extract_title_scorelines(title: str) -> list[tuple[int, int]]:
    """
    Return the (left, right) scorelines stated in a video title, in order.

    Bounded tightly so only a real match score is read:
      - separators "-", "–", "—", ":" with optional spaces; each side 0-15,
        no zero-padded numbers ("09", "00");
      - 3+ digit numbers and year/season ranges ("2026/27", "2025-26") skipped;
      - pairs chained to another number (dates like "31-10-2026") skipped;
      - clock times skipped: a ":" pair whose second number has two digits
        >= 16, or any pair followed by h / am / pm / UTC / CET …;
      - penalty-shootout and aggregate tallies skipped: pairs inside brackets
        holding a marker ("(4-2 pens)", "(4-3 agg)") or directly next to one
        ("4-3 on aggregate", "agg. 4-3");
      - counters skipped ("Matchday 1 - 2", "Season 10-11");
      - comeback scores skipped ("From 3-0 To Chaos", "After 1-3 Down").
    """
    if not title:
        return []
    qualified_spans = [
        b.span() for b in _BRACKETS_RE.finditer(title) if _QUALIFIER_RE.search(b.group())
    ]
    out: list[tuple[int, int]] = []
    for m in _SCORELINE_RE.finditer(title):
        left, sep, right = m.group(1), m.group(2), m.group(3)
        if len(left) > 2 or len(right) > 2:
            continue
        if (len(left) == 2 and left[0] == "0") or (len(right) == 2 and right[0] == "0"):
            continue
        a, b = int(left), int(right)
        if a > _MAX_TITLE_GOALS or b > _MAX_TITLE_GOALS:
            continue
        before, after = title[:m.start()], title[m.end():]
        if re.search(r"\d[ \t]*[-–—:/.][ \t]*\Z", before) or re.match(r"[ \t]*[-–—:/.][ \t]*\d", after):
            continue
        if sep == ":" and len(right) == 2 and b >= 16:
            continue
        if _CLOCK_SUFFIX_RE.match(after):
            continue
        if any(s <= m.start() and m.end() <= e for s, e in qualified_spans):
            continue
        if _QUALIFIER_AFTER_RE.match(after) or _QUALIFIER_BEFORE_RE.search(before):
            continue
        if _COUNTER_BEFORE_RE.search(before):
            continue
        if _NARRATIVE_BEFORE_RE.search(before) or _NARRATIVE_AFTER_RE.match(after):
            continue
        out.append((a, b))
    return out


def _score_pair(score: dict, key: str) -> "tuple[int, int] | None":
    v = score.get(key) or {}
    h, a = v.get("home"), v.get("away")
    if isinstance(h, int) and isinstance(a, int):
        return (h, a)
    return None


def acceptable_scores(fixture: dict) -> "set[tuple[int, int]] | None":
    """
    Every score a correct highlight title may state for this fixture, in both
    orders (titles list the home side first or second).  None when the match
    is not FINISHED or has no score — the guard then never rejects.

    Score fields (football-data.org shape; API-Sports is normalised to it):
      - regularTime: score after 90 minutes (knockouts only);
      - regularTime + extraTime: score after extra time;
      - fullTime as stored.  For football-data shootouts (duration
        PENALTY_SHOOTOUT) fullTime INCLUDES the shootout goals (1-1 + pens
        3-4 is stored as 4-5), so fullTime - penalties is used instead.
    A penalty-shootout tally is never acceptable on its own.
    """
    if fixture.get("status") != "FINISHED":
        return None
    score = fixture.get("score") or {}
    full  = _score_pair(score, "fullTime")
    reg   = _score_pair(score, "regularTime")
    et    = _score_pair(score, "extraTime")
    pens  = _score_pair(score, "penalties")

    found: set[tuple[int, int]] = set()
    if reg:
        found.add(reg)
        if et:
            found.add((reg[0] + et[0], reg[1] + et[1]))
    if full:
        if pens:
            net = (full[0] - pens[0], full[1] - pens[1])
            includes_pens = score.get("duration") == "PENALTY_SHOOTOUT" or (
                reg is not None
                and net == (reg[0] + (et[0] if et else 0), reg[1] + (et[1] if et else 0))
            )
            if includes_pens:
                found.add(net)
            else:
                # Provider semantics unknown: accept both readings rather than
                # risk rejecting a correct title.
                found.add(full)
                if net[0] >= 0 and net[1] >= 0:
                    found.add(net)
        else:
            found.add(full)
    if not found:
        return None
    return found | {(b, a) for a, b in found}


def scoreline_contradicts(title: str, fixture: dict) -> bool:
    """
    True only when the fixture has a final score, the title states at least one
    scoreline, and none of the title's scorelines is an acceptable score.
    """
    accepted = acceptable_scores(fixture)
    if accepted is None:
        return False
    stated = extract_title_scorelines(title)
    if not stated:
        return False
    return not any(s in accepted for s in stated)


# Guard rejections from this run (candidates refused in search_playlist and
# cached videos removed by apply_existing_record_guards), for fetch-log.json.
GUARD_REJECTIONS: list[dict] = []


def _record_guard_rejection(fixture: dict, video: dict, reason: str, action: str) -> dict:
    accepted = acceptable_scores(fixture) or set()
    entry = {
        "reason":           reason,
        "action":           action,
        "match_id":         fixture.get("match_id"),
        "video_id":         video.get("video_id"),
        "title":            video.get("title", ""),
        "title_scorelines": [list(s) for s in extract_title_scorelines(video.get("title", ""))],
        "cached_score":     (fixture.get("score") or {}).get("fullTime"),
        "accepted_scores":  sorted(list(s) for s in accepted),
    }
    GUARD_REJECTIONS.append(entry)
    if reason == "scoreline_mismatch":
        log.warning(
            f"{reason}: {action} {entry['video_id']} for match {entry['match_id']} "
            f"— title {entry['title']!r} states {entry['title_scorelines']}, "
            f"cached score {entry['cached_score']}"
        )
    else:
        log.warning(
            f"{reason}: {action} {entry['video_id']} for match {entry['match_id']} "
            f"— title {entry['title']!r}"
        )
    return entry


@functools.lru_cache(maxsize=16)
def _known_teams(comp_name: str) -> frozenset:
    """The clubs of [comp_name] ReFoot knows: its sources.json teamLists entry
    and every team in its cached highlights (all seasons, so relegated and
    promoted clubs count). Per competition, so a club title's "| USA" (beIN
    SPORTS USA) never reads as the national team. Local files only."""
    names: set = set()
    raw = load_json_file(SOURCES_JSON)
    if isinstance(raw, dict):
        teams = (raw.get("teamLists") or {}).get(comp_name) or []
        names.update(t["name"] for t in teams if isinstance(t, dict) and t.get("name"))
    slug = COMPETITION_SLUG_MAP.get(comp_name)
    for path in (HIGHLIGHTS_DIR.glob(f"{slug}/*/*.json") if slug else ()):
        data = load_json_file(path)
        for m in (data.get("matches") or []) if isinstance(data, dict) else []:
            names.update(m.get(k) for k in ("home_team", "away_team") if isinstance(m.get(k), str))
    names.discard("")
    return frozenset(names)


def names_other_club(title: str, fixture: dict, comp_name: str) -> "str | None":
    """The club a title writes out a fixture for, when that fixture isn't this
    one: the title has a fixture shape (a scoreline or "A vs B"), names at most
    one of [fixture]'s teams, and names another club of [comp_name] (_known_teams).
    "ROMA 0-1 INTER" for Sassuolo v Roma -> "FC Internazionale Milano". A
    token of the other club that sits inside a named fixture team's token
    ("city" in "hull city") doesn't count. None when both teams are named."""
    if not title or not _FIXTURE_SHAPE_RE.search(fold_title(title)):
        return None
    norm = _normalize(title)
    home, away = fixture.get("home_team", ""), fixture.get("away_team", "")
    hit = [t for name, short, tla in ((home, fixture.get("home_short") or home, fixture.get("home_tla", "")),
                                      (away, fixture.get("away_short") or away, fixture.get("away_tla", "")))
           for t in team_tokens(name, short, tla) if title_has_token(norm, t)]
    home_hit = any(title_has_token(norm, t) for t in team_tokens(home, fixture.get("home_short") or home,
                                                                  fixture.get("home_tla", "")))
    away_hit = any(title_has_token(norm, t) for t in team_tokens(away, fixture.get("away_short") or away,
                                                                  fixture.get("away_tla", "")))
    if home_hit and away_hit:
        return None
    for other in sorted(_known_teams(comp_name) - {home, away}):
        for tok in team_tokens(other, other, ""):
            if title_has_token(norm, tok) and not any(tok in h for h in hit):
                return other
    return None


def other_match_guard(video: dict, fixture: dict, comp_name: str = "") -> "str | None":
    """Existing-record guard: a cached clip whose title writes out another
    club's fixture (names_other_club) shows a different game; dropped so the
    match is searched again."""
    return "other_match" if names_other_club(video.get("title") or "", fixture, comp_name) else None


def scoreline_guard(video: dict, fixture: dict, comp_name: str = "") -> "str | None":
    """Existing-record guard: 'scoreline_mismatch' when the cached video's title
    contradicts the fixture's final score, else None."""
    if scoreline_contradicts(video.get("title", ""), fixture):
        return "scoreline_mismatch"
    return None


def title_gate_guard(video: dict, fixture: dict, comp_name: str = "") -> "str | None":
    """Existing-record guard: re-applies the CURRENT title gates to a cached
    video so a clip accepted under older, looser rules is dropped and its match
    re-searched.  Uses only the cached title — no API calls.

    - Blocklist (terms + patterns) applies to every source, as at search time.
    - COMP_CHANNEL_REQUIRED_TERMS applies only to competition-channel entries
      (``tier_used == 2``), exactly as at search time; likewise
      BROADCASTER_PLAYLIST_REQUIRED_TERMS to broadcaster entries (``tier_used == 4``).
    - The allowlist is NOT re-checked: curated playlists may legitimately have
      bypassed it, and the cached entry doesn't record whether they did. A
      social post (looks_like_social_post) is dropped, as the bypass no
      longer covers it.

    A missing or empty stored title leaves the entry alone (None).
    """
    title = video.get("title")
    if not title:
        return None
    if title_block_reason(title):
        return "title_gate_blocked"
    if video.get("tier_used") == 2 and not has_required_term(
        title, COMP_CHANNEL_REQUIRED_TERMS.get(comp_name, ())
    ):
        return "title_gate_missing_required_term"
    if video.get("tier_used") == 4 and not has_required_term(
        title, BROADCASTER_PLAYLIST_REQUIRED_TERMS.get(comp_name, ())
    ):
        return "title_gate_missing_required_term"
    # A social post (emoji, no highlights word) only ever got in through a
    # curated playlist's allowlist bypass, which no longer covers it.
    if looks_like_social_post(title):
        return "title_gate_social_post"
    return None


def youth_reserve_guard(video: dict, fixture: dict, comp_name: str = "") -> "str | None":
    """Existing-record guard: a cached youth / reserve / women's clip
    (is_youth_reserve_title) is dropped, so a widened marker list cleans the
    cache the same way it filters new searches."""
    return "youth_reserve" if is_youth_reserve_title(video.get("title") or "") else None


# Checks re-run on every cached video before it is reused.  Each takes
# (cached video entry, fixture, competition name) and returns a rejection
# reason or None.
EXISTING_RECORD_GUARDS = [scoreline_guard, title_gate_guard, youth_reserve_guard, other_match_guard]


def apply_existing_record_guards(
    existing: dict | None,
    fixtures: list[dict],
    guards: "list | None" = None,
) -> list[dict]:
    """
    Remove cached videos that fail an existing-record guard, IN PLACE on
    ``existing`` (a gameweek file's data).  A match left with no videos is then
    re-searched by the normal flow.  Local data only — no API calls.

    Returns one log entry per removed video (empty when nothing changed).
    """
    if not existing:
        return []
    guards = EXISTING_RECORD_GUARDS if guards is None else guards
    comp_name = existing.get("competition", "")
    fix_by_id = {f["match_id"]: f for f in fixtures}
    removed: list[dict] = []
    for match in existing.get("matches", []):
        fix = fix_by_id.get(match.get("match_id"))
        videos = match.get("videos") or []
        if fix is None or not videos:
            continue
        kept = []
        for video in videos:
            reason = next((r for g in guards if (r := g(video, fix, comp_name))), None)
            if reason:
                removed.append(_record_guard_rejection(fix, video, reason, "removed_cached"))
            else:
                kept.append(video)
        if len(kept) != len(videos):
            match["videos"] = kept
    return removed


# ── YouTube playlist search ───────────────────────────────────────────────────


def search_playlist(
    playlist_id: str,
    yt_key: str,
    fixture: dict,
    comp_name: str,
    quota: QuotaTracker,
    cap: int,
    requires_competition_filter: bool = False,
    requires_both_teams: bool = False,
    extra_allowlist: "list[str] | tuple[str, ...]" = (),
    debug_sink: "list | None" = None,
    date_window_days: int = VIDEO_WINDOW_DAYS,
    bypass_highlight_allowlist: bool = False,
    required_terms: "list[str] | tuple[str, ...]" = (),
    page_cache: "dict | None" = None,
    exclude_ids: "frozenset[str] | set[str]" = frozenset(),
    score_recap: bool = False,
    own_side: "str | None" = None,
    max_pages: int = MAX_YT_PAGES,
) -> list[dict]:
    """
    Search a playlist for videos matching the given fixture.

    Acceptance criteria (ALL must be true):
      1. published_at is in [fixture_date, fixture_date + VIDEO_WINDOW_DAYS]
      2. If requires_competition_filter: title contains a competition keyword
      3. If requires_both_teams: title contains home_short AND away_short
         Otherwise: title contains home_short OR away_short
      4. is_highlight_title() passes (blocklist always; allowlist skipped when
         bypass_highlight_allowlist=True, i.e. the playlist title already signals
         this is a highlights playlist so the per-video title need not repeat it).

    ``requires_both_teams`` should be True for broad channels (tier 2 competition
    channel, tier 4 broadcaster playlists) which publish every fixture in the league.
    Without it, a "Rennais vs Nantes" video would pass for a "PSG vs Nantes" fixture
    because "nantes" (away_short) appears in both titles.  Team-scoped sources
    (tiers 1a–1d) leave it False because the channel/playlist is already restricted
    to one club, so only the opponent needs to appear in the title.

    Pagination capped at ``max_pages`` (default MAX_YT_PAGES; the backfill passes
    BACKFILL_MAX_YT_PAGES); stops after the first page with an accepted video.
    Past MAX_YT_PAGES a page also stops the search once its dates show the
    fixture is behind it: newest-first and older than the fixture, or
    oldest-first and newer than the date window.
    Channel uploads playlists (``UU…``, newest first) also stop once a page reaches
    items older than the fixture date minus UPLOADS_EARLY_STOP_MARGIN.
    ``page_cache`` (one dict per run, shared across fixtures) memoises fetched pages
    by (playlist_id, page_token): a page another fixture already fetched this run
    costs no quota and no request.
    ``own_side`` ("home" / "away"): the playlist is that team's own club channel
    (tier 1a / 1b). Clubs often title their highlights from their own side and
    name only the opponent ("4–0 at Lech Poznan | Highlights"). With
    requires_both_teams, a title missing that side's name but naming the
    opponent is kept only if it states the real final score
    (states_final_score); it then needs the title gate like any other title.
    ``exclude_ids``: videos to skip as if absent (alternatives mode: candidates
    an earlier round refused), so the search pages on past them.
    Calls quota.increment(cap) per page fetched — raises QuotaCapReached if cap hit.
    Raises QuotaCapReached on HTTP 403 (YouTube's own quota exhaustion) so callers can
    save state and exit cleanly rather than crashing with a non-zero exit code.
    """
    fixture_date = datetime.strptime(fixture["date"], "%Y-%m-%d").replace(tzinfo=timezone.utc)
    window_end   = fixture_date + timedelta(days=date_window_days)
    home_tokens  = team_tokens(
        fixture.get("home_team", ""), fixture["home_short"], fixture.get("home_tla", "")
    )
    away_tokens  = team_tokens(
        fixture.get("away_team", ""), fixture["away_short"], fixture.get("away_tla", "")
    )
    keywords     = COMPETITION_KEYWORDS.get(comp_name, [])

    accepted:      list[dict] = []
    seen_ids:      set[str]   = set()
    page_token:    str        = ""
    pages_fetched: int        = 0

    # ── Debug helper: no-op when debug_sink is None ───────────────────────────
    # Caps collection at 30 records per search_playlist() call so UCL playlists
    # with hundreds of items don't bloat the sink.  The display cap in
    # _emit_debug_block() (fetch_highlights.py) is a separate, lower limit.
    _sink_start          = len(debug_sink) if debug_sink is not None else 0
    _MAX_DEBUG_RECS: int = 30
    # The playlist item being matched: its publish time and owner channel ride
    # along on every debug record (read-only detectors show them to a person).
    _item_meta: dict = {}

    def _rec(v_id: str, raw_title: str, norm: str, why: str) -> None:
        if debug_sink is not None and (len(debug_sink) - _sink_start) < _MAX_DEBUG_RECS:
            debug_sink.append({
                "video_id":    v_id,
                "title":       raw_title,
                "norm_title":  norm,
                "reason":      why,
                "playlist_id": playlist_id,
                "tier":        None,  # patched by _try() after the call returns
                "published":   _item_meta.get("published", ""),
                "channel":     _item_meta.get("channel", ""),
                "channel_id":  _item_meta.get("channel_id", ""),
            })

    newest_first = playlist_id.startswith("UU")
    early_stop_before = fixture_date - UPLOADS_EARLY_STOP_MARGIN

    def _scan_page(data: dict) -> bool:
        """Match one page's items into ``accepted``; True = stop paginating."""
        oldest: "datetime | None" = None
        newest: "datetime | None" = None
        first:  "datetime | None" = None
        last:   "datetime | None" = None
        for item in data.get("items", []):
            snippet  = item.get("snippet", {})
            title    = snippet.get("title", "")
            video_id = snippet.get("resourceId", {}).get("videoId", "")
            pub_str  = snippet.get("publishedAt", "")

            if not video_id or not pub_str or video_id in seen_ids or video_id in exclude_ids:
                continue
            _item_meta.update(published=pub_str,
                              channel=snippet.get("videoOwnerChannelTitle", ""),
                              channel_id=snippet.get("videoOwnerChannelId", ""))

            pub_str_date = pub_str[:10]
            try:
                pub_date = datetime.strptime(pub_str_date, "%Y-%m-%d").replace(
                    tzinfo=timezone.utc
                )
            except ValueError:
                continue
            if oldest is None or pub_date < oldest:
                oldest = pub_date
            if newest is None or pub_date > newest:
                newest = pub_date
            if first is None:
                first = pub_date
            last = pub_date

            # Normalise up front so every debug record sees the same form
            # the matcher actually compares against.
            norm_title = _normalize(title)

            if pub_date < fixture_date or pub_date > window_end:
                _rec(video_id, title, norm_title, f"outside-date-window ({pub_str_date})")
                continue

            # Added before kick-off: a preview / promo, never this match's
            # highlights (same-day clips pass the date-only window above).
            if published_before_kickoff(pub_str, fixture.get("kickoff", "")):
                _rec(video_id, title, norm_title, f"published-before-kickoff ({pub_str})")
                continue

            if requires_competition_filter and not any(
                kw in norm_title for kw in keywords
            ):
                _rec(video_id, title, norm_title, "no-comp-keyword")
                continue

            home_hit = any(title_has_token(norm_title, tok) for tok in home_tokens)
            away_hit = any(title_has_token(norm_title, tok) for tok in away_tokens)

            # On a club's own channel (own_side) the club's own name may be
            # missing when the opponent's is there and the title states the
            # real final score; the title gate below still applies.
            opponent_only = bool(requires_both_teams and (
                (own_side == "home" and not home_hit and away_hit)
                or (own_side == "away" and not away_hit and home_hit)
            ))
            if opponent_only:
                if not states_final_score(title, fixture):
                    _rec(video_id, title, norm_title, "opponent-only:no-final-score")
                    continue
            elif requires_both_teams:
                # Report which team is missing to distinguish cross-match-guard
                # failures from genuine token mismatches (diacritics, aliases).
                if not home_hit:
                    _rec(video_id, title, norm_title,
                         f"cross-match-guard:home-missing "
                         f"(need one of {sorted(home_tokens)!r})")
                    continue
                if not away_hit:
                    _rec(video_id, title, norm_title,
                         f"cross-match-guard:away-missing "
                         f"(need one of {sorted(away_tokens)!r})")
                    continue
            else:
                if not home_hit and not away_hit:
                    _rec(video_id, title, norm_title, "no-token-overlap")
                    continue

            # One team named (team playlists, opponent-only club titles): a title
            # that writes out another club's fixture is a different game
            # ("ROMA 0-1 INTER" in Roma's playlist, for Sassuolo v Roma).
            if not (home_hit and away_hit):
                other = names_other_club(title, fixture, comp_name)
                if other:
                    _rec(video_id, title, norm_title, f"cross-match:other-club ({other})")
                    continue

            # Reject press conferences, interviews, previews, training clips, etc.
            # Blocklist always wins; allowlist is skipped when bypass_highlight_allowlist
            # is True (the playlist title already implies these are highlight videos).
            # A curated playlist's bypass doesn't cover social posts mixed into it.
            if bypass_highlight_allowlist and looks_like_social_post(title):
                _rec(video_id, title, norm_title, "title-filter:social-post")
                continue
            if not is_highlight_title(
                title, extra_allowlist,
                require_allowlist=not bypass_highlight_allowlist,
                required_terms=required_terms,
            ) and not (score_recap and is_score_recap_title(title, fixture)):
                blocked_by = title_block_reason(title)
                if blocked_by:
                    reason = f"title-filter:blocked:{blocked_by!r}"
                elif not has_required_term(title, required_terms):
                    reason = "title-filter:missing-required-term"
                else:
                    reason = "title-filter:no-allowlist-match"
                _rec(video_id, title, norm_title, reason)
                continue

            # Reject a title whose stated score contradicts the final result
            # (archive "Classic", women's / academy side, earlier meeting).
            if scoreline_contradicts(title, fixture):
                _record_guard_rejection(
                    fixture, {"video_id": video_id, "title": title},
                    "scoreline_mismatch", "rejected_candidate",
                )
                _rec(video_id, title, norm_title,
                     f"scoreline_mismatch {extract_title_scorelines(title)}")
                continue

            seen_ids.add(video_id)
            _rec(video_id, title, norm_title, "passed-search-filter")
            accepted.append({
                "video_id":     video_id,
                "title":        title,
                "published_at": pub_str_date,
            })
        if accepted:
            return True
        # Newest-first uploads: this page already reaches before the fixture.
        if newest_first and oldest is not None and oldest < early_stop_before:
            return True
        # Deep pages (backfill only): stop once the page's own order shows the
        # fixture is behind it, whatever kind of playlist this is.
        if pages_fetched > MAX_YT_PAGES and first is not None and last is not None:
            if first >= last and oldest < early_stop_before:
                return True
            if first < last and newest > window_end + UPLOADS_EARLY_STOP_MARGIN:
                return True
        return False

    while pages_fetched < max_pages:
        cache_key = (playlist_id, page_token)
        if page_cache is not None and cache_key in page_cache:
            data = page_cache[cache_key]
            pages_fetched += 1
        else:
            params: dict = {
                "part":       "snippet",
                "playlistId": playlist_id,
                "key":        yt_key,
                "maxResults": 50,
            }
            if page_token:
                params["pageToken"] = page_token

            quota_check(quota, "playlistItems.list")
            try:
                resp = requests.get(YT_PLAYLIST, params=params, timeout=15)
            except requests.RequestException as exc:
                log.warning(f"Network error searching playlist {playlist_id}: {exc}")
                return accepted

            if resp.status_code == 403:
                log.warning(
                    f"YouTube API quota exhausted (403) on playlist {playlist_id} "
                    "— saving checkpoint and exiting cleanly"
                )
                raise QuotaCapReached(
                    f"YouTube returned HTTP 403 on playlist {playlist_id} — quota exhausted"
                )
            if resp.status_code == 404:
                log.warning(f"Playlist {playlist_id} not found (404) — skipping")
                return accepted
            if not resp.ok:
                log.warning(
                    f"YouTube API HTTP {resp.status_code} on playlist {playlist_id} — skipping"
                )
                return accepted

            data = resp.json()
            quota_record(quota, cap, "playlistItems.list")  # raises QuotaCapReached at the job's limit
            pages_fetched += 1
            if page_cache is not None:
                page_cache[cache_key] = data

        if _scan_page(data):
            break

        page_token = data.get("nextPageToken", "")
        if not page_token:
            break

    return accepted


# ── Tier resolution ───────────────────────────────────────────────────────────


def resolve_videos_for_fixture(
    fixture: dict,
    comp_name: str,
    config: dict,
    yt_key: str,
    quota: QuotaTracker,
    cap: int,
    gw_playlist_cache: dict | None = None,
    debug_sink: "list | None" = None,
    page_cache: "dict | None" = None,
    skip_broadcasters: bool = False,
    accept=None,
    max_pages: int = MAX_YT_PAGES,
) -> list[dict]:
    """
    Try each tier in priority order, stopping at the first that yields ≥1 video.
    Raises QuotaCapReached (propagated from search_playlist) if cap is hit.

    Alternatives mode (scripts/highlight_alternatives.py): ``skip_broadcasters``
    skips tier 4, and ``accept(video) -> bool`` keeps only clips that add
    something (e.g. play in a country the match's current clips don't); a tier
    whose clips are all refused counts as empty, so the search moves on.

    ``page_cache``: pass one dict per run (like ``gw_playlist_cache``) so playlist
    pages shared by several fixtures are fetched once; see search_playlist().
    ``max_pages``: paging depth per playlist (backfill: BACKFILL_MAX_YT_PAGES).

    Tier order: 1c → 1d → 2 → 4 → 1a → 1b
    """
    if gw_playlist_cache is None:
        gw_playlist_cache = {}

    team_pl = config["team_playlists"]
    comp_ch = config["competition_channels"]
    comp_pl = config["competition_playlists"]
    team_ch = config["team_channels"]
    home    = fixture["home_team"]
    away    = fixture["away_team"]

    # The raw candidates of the last _try_once search (alternatives mode re-searches
    # past them when every one is refused; see _try).
    last_candidates: list[str] = []

    def _try_once(
        playlist_id: str,
        tier: int,
        comp_filter: bool = False,
        both_teams: bool = False,
        extra_allowlist: "list[str] | tuple[str, ...]" = (),
        date_window: int = VIDEO_WINDOW_DAYS,
        comp_exclusion_kws: "tuple[str, ...] | list[str]" = (),
        highlight_playlist: bool = False,
        required_terms: "list[str] | tuple[str, ...]" = (),
        exclude_ids: "frozenset[str]" = frozenset(),
        score_recap: bool = False,
        own_side: "str | None" = None,
    ) -> list[dict] | None:
        last_candidates.clear()
        if not playlist_id:
            return None
        # Track where this call starts in the shared sink so we can retroactively
        # tag the tier number on all records that search_playlist() appends.
        _sink_start = len(debug_sink) if debug_sink is not None else 0
        search_kw = {"exclude_ids": exclude_ids} if exclude_ids else {}
        if score_recap:
            search_kw["score_recap"] = True
        if own_side:
            search_kw["own_side"] = own_side
        if max_pages != MAX_YT_PAGES:
            search_kw["max_pages"] = max_pages
        vids = search_playlist(
            playlist_id, yt_key, fixture, comp_name, quota, cap,
            requires_competition_filter=comp_filter,
            requires_both_teams=both_teams,
            extra_allowlist=extra_allowlist,
            debug_sink=debug_sink,
            date_window_days=date_window,
            bypass_highlight_allowlist=highlight_playlist,
            required_terms=required_terms,
            page_cache=page_cache,
            **search_kw,
        )
        if debug_sink is not None:
            for rec in debug_sink[_sink_start:]:
                rec["tier"] = tier
        if not vids:
            return None
        last_candidates.extend(v["video_id"] for v in vids)

        # Competition-exclusion filter: drop videos that belong to a different
        # competition (cups, knockout rounds) when an exclusion list is provided.
        if comp_exclusion_kws:
            kept = []
            for v in vids:
                nt = _normalize(v["title"])
                hit = next((kw for kw in comp_exclusion_kws if kw in nt), None)
                if hit:
                    if debug_sink is not None:
                        debug_sink.append({
                            "video_id":    v["video_id"],
                            "title":       v["title"],
                            "norm_title":  nt,
                            "reason":      f"comp-exclusion:{hit}",
                            "playlist_id": playlist_id,
                            "tier":        tier,
                        })
                    log.info(
                        f"  Exclusion: cross-competition keyword {hit!r} in title: "
                        f"{v['title']!r}"
                    )
                else:
                    kept.append(v)
            vids = kept
        if not vids:
            return None

        # Youth / reserve / academy filter: drop clips for a DIFFERENT (youth or
        # reserve) fixture that name both senior clubs — e.g. "... U21 ...",
        # "... B-Team ...", "Youth League". Title-only (no API cost), applied on
        # every tier so no source can leak one in.
        kept_senior = []
        for v in vids:
            if is_youth_reserve_title(v["title"]):
                if debug_sink is not None:
                    debug_sink.append({
                        "video_id":    v["video_id"],
                        "title":       v["title"],
                        "norm_title":  _normalize(v["title"]),
                        "reason":      "youth-reserve",
                        "playlist_id": playlist_id,
                        "tier":        tier,
                    })
                log.info(
                    f"  Youth/reserve: skipping non-senior clip: {v['title']!r}")
            else:
                kept_senior.append(v)
        vids = kept_senior
        if not vids:
            return None

        # Quality filter: reject clips that are too short or filmed in portrait mode.
        # Costs 1 quota unit per batch (up to 50 IDs); only called when candidates exist.
        details = fetch_video_details([v["video_id"] for v in vids], yt_key, quota, cap)
        filtered = []
        for v in vids:
            d = details.get(v["video_id"])
            if d is not None:
                if d["duration_seconds"] < MIN_VIDEO_DURATION_SECONDS:
                    if debug_sink is not None:
                        debug_sink.append({
                            "video_id":    v["video_id"],
                            "title":       v["title"],
                            "norm_title":  _normalize(v["title"]),
                            "reason":      f"too-short:{d['duration_seconds']}s",
                            "playlist_id": playlist_id,
                            "tier":        tier,
                        })
                    log.info(
                        f"  Quality: skipping short clip "
                        f"({d['duration_seconds']}s < {MIN_VIDEO_DURATION_SECONDS}s): "
                        f"{v['title']!r}"
                    )
                    continue
                max_dur = max_video_duration(comp_name)
                if d["duration_seconds"] > max_dur:
                    if debug_sink is not None:
                        debug_sink.append({
                            "video_id":    v["video_id"],
                            "title":       v["title"],
                            "norm_title":  _normalize(v["title"]),
                            "reason":      f"too-long:{d['duration_seconds']}s",
                            "playlist_id": playlist_id,
                            "tier":        tier,
                        })
                    log.info(
                        f"  Quality: skipping over-long video (full-match/live replay?) "
                        f"({d['duration_seconds']}s > {max_dur}s): {v['title']!r}"
                    )
                    continue
                if d["is_portrait"]:
                    if debug_sink is not None:
                        debug_sink.append({
                            "video_id":    v["video_id"],
                            "title":       v["title"],
                            "norm_title":  _normalize(v["title"]),
                            "reason":      "portrait-video",
                            "playlist_id": playlist_id,
                            "tier":        tier,
                        })
                    log.info(
                        f"  Quality: skipping portrait/vertical video: {v['title']!r}"
                    )
                    continue
            filtered.append(v)

        # Alternatives mode: keep only clips that add something (accept) BEFORE the
        # region preference, so a clip accept refuses can't knock out one it would
        # take - e.g. TSN's Copa America playlist mixes interviews that play
        # everywhere with its Canada-only "FULL HIGHLIGHTS": preferring the
        # unrestricted interview, then refusing it, lost the Canada clip.
        if accept is not None:
            filtered = [
                v for v in filtered
                if accept({**v, "tier_used": tier,
                           **({"region": compact_region(details[v["video_id"]].get("region_restriction"))}
                              if v["video_id"] in details else {})})
            ]
            if not filtered:
                return None

        # Region preference (applied FIRST — a geo-locked clip is a silent black
        # box with no fallback, the most severe block): when this batch has any
        # globally-available clip, drop the region-locked ones. If every clip is
        # region-locked, keep them (better than no highlight). Uses the details
        # already fetched above.
        kept, dropped = prefer_unrestricted(filtered, details)
        for v in dropped:
            nowhere = details.get(v["video_id"], {}).get("is_playable_nowhere", False)
            if debug_sink is not None:
                debug_sink.append({
                    "video_id":    v["video_id"],
                    "title":       v["title"],
                    "norm_title":  _normalize(v["title"]),
                    "reason":      "playable-nowhere" if nowhere else "region-restricted",
                    "playlist_id": playlist_id,
                    "tier":        tier,
                })
            log.info(
                f"  Region: skipping clip playable in no country: {v['title']!r}"
                if nowhere else
                f"  Region: skipping geo-locked clip "
                f"(a globally-available candidate exists): {v['title']!r}"
            )
        filtered = kept
        if not filtered:
            return None

        # Embeddability preference: when this batch has any embeddable clip, drop
        # the non-embeddable ones so the app never picks a clip that can't load in
        # its IFrame player. If every clip is non-embeddable, keep them (a clip
        # that still plays on youtube.com — via the app's "Watch on YouTube"
        # fallback — beats no highlight). Uses the details already fetched above.
        kept, dropped = prefer_embeddable(filtered, details)
        for v in dropped:
            if debug_sink is not None:
                debug_sink.append({
                    "video_id":    v["video_id"],
                    "title":       v["title"],
                    "norm_title":  _normalize(v["title"]),
                    "reason":      "not-embeddable",
                    "playlist_id": playlist_id,
                    "tier":        tier,
                })
            log.info(
                f"  Embed: skipping embedding-disabled clip "
                f"(an embeddable candidate exists): {v['title']!r}"
            )
        filtered = kept

        # Store each clip's region so the app can pick one that plays in the
        # viewer's country (from the details fetched above; no extra quota).
        return [
            {**v, "tier_used": tier,
             **({"region": compact_region(details[v["video_id"]].get("region_restriction"))}
                if v["video_id"] in details else {})}
            for v in filtered
        ] if filtered else None

    def _try(playlist_id: str, tier: int, **kw) -> list[dict] | None:
        """_try_once; in alternatives mode (accept), a search whose candidates are
        all dropped (by accept or an earlier filter) is repeated past them, so a
        refused clip on an earlier page can't hide an acceptable one on a later
        page (search_playlist stops at the first page with a candidate). Pages
        come from page_cache; each extra round costs one videos.list unit.
        Stops when a round finds nothing new, or after MAX_YT_PAGES rounds."""
        if accept is None:
            return _try_once(playlist_id, tier, **kw)
        refused: set[str] = set()
        for _ in range(MAX_YT_PAGES):
            result = _try_once(playlist_id, tier, exclude_ids=frozenset(refused), **kw)
            new = set(last_candidates) - refused
            if result or not new:
                return result
            refused |= new
        return None

    # publishedAt in playlistItems.list = date item was added to the playlist, not
    # video publication date.  Applies to all curated playlists: tier 1c/1d team
    # playlists, tier 2a GW playlists, and tier 4 broadcaster playlists.  Clubs and
    # broadcasters routinely add videos several days after upload, so a 3-day window
    # misses them permanently on subsequent recheck runs.
    _CURATED_PLAYLIST_WINDOW = 7

    # Tier 1c — home team competition-scoped playlist
    # requires_both_teams=True (no comp_filter): the playlist is already scoped to
    # this competition by its entry in teamPlaylists[comp_name], so requiring a
    # competition keyword in the title is redundant and blocks clubs (e.g. Paris FC)
    # whose titles use "résumé + opponent" format without naming the competition.
    # Requiring BOTH team names is at least as strict a cross-fixture guard, and
    # also protects against cross-competition false positives: a Europa League clip
    # that slipped into a LaLiga playlist would still need the *LaLiga* opponent in
    # its title to pass — which it won't have.
    # highlight_playlist=True: these playlists are curated by clubs specifically for
    # competition highlights, so the per-video title need not also say "highlights".
    result = _try(team_pl.get(comp_name, {}).get(home, ""), tier=1, both_teams=True, date_window=_CURATED_PLAYLIST_WINDOW, highlight_playlist=True)
    if result:
        return result

    # Tier 1d — away team competition-scoped playlist (same reasoning as 1c)
    result = _try(team_pl.get(comp_name, {}).get(away, ""), tier=1, both_teams=True, date_window=_CURATED_PLAYLIST_WINDOW, highlight_playlist=True)
    if result:
        return result

    # Tier 2 — official competition channel
    # 2a: try the per-gameweek playlist first (curated; far less likely to contain
    #     vertical social clips or wrong-fixture videos than the broad uploads feed).
    # 2b: fall back to the channel uploads playlist if no GW playlist is found.
    # comp_extra extends the title allowlist with competition-branded terms (e.g.
    # "bundesliga", "ligue 1") that are too broad for club-channel tier 1 searches
    # but safe here because tier 2 always uses requires_both_teams=True.
    ch = comp_ch.get(comp_name, "")
    if ch:
        comp_extra = COMP_CHANNEL_TITLE_TERMS.get(comp_name, ())
        # Source-scoped AND gate (tier 2 only — never passed to other tiers).
        comp_required = COMP_CHANNEL_REQUIRED_TERMS.get(comp_name, ())
        gw_pl_result = find_gameweek_playlist(
            ch,
            fixture.get("matchday"),
            fixture.get("stage", ""),
            comp_name,
            yt_key=yt_key,
            quota=quota,
            cap=cap,
            cache=gw_playlist_cache,
        )
        if gw_pl_result:
            gw_pl, gw_pl_title = gw_pl_result
            result = _try(gw_pl, tier=2, both_teams=True, extra_allowlist=comp_extra, date_window=_CURATED_PLAYLIST_WINDOW, highlight_playlist="highlight" in gw_pl_title.lower(), required_terms=comp_required)
            # LaLiga channel strict gate: only 'HIGHLIGHTS LALIGA' titles accepted from
            # this source.  'RESUMEN LALIGA EA SPORTS' passes is_highlight_title() via
            # the Spanish 'resumen' allowlist term but is rejected here because it is
            # the competition channel's own social/summary reel, not the broadcast cut.
            if result and comp_name == "LaLiga":
                if debug_sink is not None:
                    for v in result:
                        if not is_laliga_highlight_title(v["title"]):
                            debug_sink.append({
                                "video_id":    v["video_id"],
                                "title":       v["title"],
                                "norm_title":  _normalize(v["title"]),
                                "reason":      "laliga-gate:no-highlights-laliga",
                                "playlist_id": gw_pl,
                                "tier":        2,
                            })
                result = [v for v in result if is_laliga_highlight_title(v["title"])] or None
            if result:
                return result
        # Tier 2b: broad channel uploads (original fallback)
        uploads_pl = channel_to_uploads(ch)
        result = _try(uploads_pl, tier=2, both_teams=True, extra_allowlist=comp_extra, required_terms=comp_required)
        if result and comp_name == "LaLiga":
            if debug_sink is not None:
                for v in result:
                    if not is_laliga_highlight_title(v["title"]):
                        debug_sink.append({
                            "video_id":    v["video_id"],
                            "title":       v["title"],
                            "norm_title":  _normalize(v["title"]),
                            "reason":      "laliga-gate:no-highlights-laliga",
                            "playlist_id": uploads_pl,
                            "tier":        2,
                        })
            result = [v for v in result if is_laliga_highlight_title(v["title"])] or None
        if result:
            return result

    # Tier 4 — broadcaster playlists (same rationale as Tier 2a: curated PL…
    # playlists, requires_both_teams=True guards cross-fixture false positives).
    # highlight_playlist=True: these are explicitly configured broadcaster highlights
    # playlists, so the per-video title need not also contain "highlights".
    for _broadcaster, pl_ids in ({} if skip_broadcasters else comp_pl.get(comp_name, {})).items():
        for pl_id in pl_ids:
            result = _try(pl_id, tier=4, both_teams=True, date_window=_CURATED_PLAYLIST_WINDOW, highlight_playlist=True,
                          required_terms=BROADCASTER_PLAYLIST_REQUIRED_TERMS.get(comp_name, ()))
            if result:
                return result

    # Tier 4 (channel uploads) — broadcasters whose highlights live only in their
    # general uploads (sources.json broadcasterChannels). Multi-competition feeds,
    # so: both teams, the full title allowlist, and the entry's required phrase
    # (e.g. "champions league highlights").
    for bc in ([] if skip_broadcasters else config.get("broadcaster_channels", {}).get(comp_name, [])):
        result = _try(channel_to_uploads(bc["channel_id"]), tier=4, both_teams=True,
                      required_terms=bc["required_terms"])
        if result:
            return result

    # Tier 1a — home team club channel uploads.
    # Channel uploads contain ALL competitions, so we require both team names
    # (catches creative/viral titles without competition names) and exclude
    # known cup / knockout terms for this competition.
    _excl = COMP_EXCLUSION_KEYWORDS.get(comp_name, ())
    ch = team_ch.get(home, "")
    if ch:
        result = _try(channel_to_uploads(ch), tier=1, both_teams=True,
                      comp_exclusion_kws=_excl,
                      date_window=club_uploads_window(comp_name),
                      score_recap=ch in CLUB_SCORE_RECAP_CHANNELS,
                      own_side="home")
        if result:
            return result

    # Tier 1b — away team club channel uploads (same reasoning as 1a)
    ch = team_ch.get(away, "")
    if ch:
        result = _try(channel_to_uploads(ch), tier=1, both_teams=True,
                      comp_exclusion_kws=_excl,
                      date_window=club_uploads_window(comp_name),
                      score_recap=ch in CLUB_SCORE_RECAP_CHANNELS,
                      own_side="away")
        if result:
            return result

    return []


# ── Merge helper ──────────────────────────────────────────────────────────────


def merge_into_gw(
    existing: dict | None,
    comp_name: str,
    stem: str,
    enriched_fixtures: list[dict],
) -> tuple[dict, bool]:
    """
    Merge enriched_fixtures into existing gameweek data (or create from scratch).

    Rules:
      - New match_id → append full match object
      - Existing match_id → append only video_ids not already present
      - generated_at updated only when something changed

    Returns (merged_data, changed: bool).
    """
    label = FILE_STEM_LABEL.get(stem, stem)
    if existing is None:
        existing = {
            "competition":  comp_name,
            "gameweek":     label,
            "stem":         stem,
            "generated_at": "",
            "matches":      [],
        }

    by_id: dict[int, dict] = {m["match_id"]: m for m in existing.get("matches", [])}
    changed = False

    for fix in enriched_fixtures:
        mid        = fix["match_id"]
        new_videos = fix.get("videos", [])

        if mid not in by_id:
            entry = {
                "match_id":  mid,
                "home_team": fix["home_team"],
                "away_team": fix["away_team"],
                "date":      fix["date"],
                "videos":    new_videos[:],
            }
            # Include crest URLs when provided (API-Sports competitions).
            if fix.get("home_crest"):
                entry["home_crest"] = fix["home_crest"]
            if fix.get("away_crest"):
                entry["away_crest"] = fix["away_crest"]
            by_id[mid] = entry
            changed = True
        else:
            existing_match = by_id[mid]
            # Back-fill crest URLs when newly available (e.g. after pipeline update).
            for crest_field in ("home_crest", "away_crest"):
                new_val = fix.get(crest_field, "")
                if new_val and not existing_match.get(crest_field):
                    existing_match[crest_field] = new_val
                    changed = True
            existing_vid_ids  = {v["video_id"] for v in existing_match.get("videos", [])}
            # Also deduplicate by normalised title: channels sometimes publish the
            # same highlight twice with different video IDs but identical titles
            # (e.g. LaLiga GW35 Levante vs Osasuna RESUMEN uploaded twice).
            existing_titles   = {v["title"].strip().lower() for v in existing_match.get("videos", [])}
            for vid in new_videos:
                if vid["video_id"] in existing_vid_ids:
                    continue
                if vid["title"].strip().lower() in existing_titles:
                    log.debug(
                        f"Skipping duplicate title for match {mid}: {vid['title']!r}"
                    )
                    continue
                existing_match.setdefault("videos", []).append(vid)
                existing_vid_ids.add(vid["video_id"])
                existing_titles.add(vid["title"].strip().lower())
                changed = True

    existing["matches"] = list(by_id.values())
    if changed:
        existing["generated_at"] = utc_now_iso()

    return existing, changed


# ── Summary generation ────────────────────────────────────────────────────────


def _within_highlight_grace(kickoff_iso, now=None) -> bool:
    """True if `now` is still within a fixture's post-full-time grace window.

    i.e. now < kickoff + EST_MATCH_DURATION_HOURS + HIGHLIGHT_GRACE_HOURS. Used to
    mark a just-finished, not-yet-covered fixture as 'awaiting' rather than
    'missing'. Bad/empty kickoff → False (treat as not-pending). `now` injectable
    for tests; defaults to UTC now.
    """
    if not kickoff_iso:
        return False
    try:
        kdt = datetime.fromisoformat(str(kickoff_iso).replace("Z", "+00:00"))
    except (ValueError, TypeError):
        return False
    if kdt.tzinfo is None:
        kdt = kdt.replace(tzinfo=timezone.utc)
    if now is None:
        now = datetime.now(timezone.utc)
    return now < kdt + timedelta(hours=EST_MATCH_DURATION_HOURS + HIGHLIGHT_GRACE_HOURS)


def _fixture_records(slug: str, season: int):
    """Every fixture record in fixtures/{slug}/{season}.json and
    tournament-groups/{slug}/{season}.json. Missing files yield nothing."""
    fx = FIXTURES_DIR / slug / f"{season}.json"
    if fx.exists():
        yield from (load_json_file(fx) or {}).get("fixtures", []) or []
    tg = REPO_ROOT / "tournament-groups" / slug / f"{season}.json"
    if tg.exists():
        data = load_json_file(tg) or {}
        for key in ("groupMatches", "matches"):
            yield from data.get(key, []) or []


def _kickoff_map(slug: str, season: int) -> dict:
    """match_id -> kickoff utcDate (ISO str), from fixtures/ and tournament-groups/.

    Used only to decide whether an uncovered fixture is still within its
    post-full-time grace window. Missing files degrade to {}.
    """
    out: dict = {}
    for m in _fixture_records(slug, season):
        mid, ko = m.get("match_id"), m.get("utcDate")
        if mid is not None and ko:
            out[mid] = ko
    return out


def _status_normalized_map(slug: str, season: int) -> dict:
    """match_id -> status_normalized (fixture_providers.normalize_status), for the
    admin's Coverage match rows. Records without one are left out."""
    return {
        m["match_id"]: m["status_normalized"]
        for m in _fixture_records(slug, season)
        if m.get("match_id") is not None and m.get("status_normalized")
    }


def generate_summary() -> None:
    """
    Scan all existing gameweek/matchday files and write highlights/summary.json.
    Includes all gameweeks for every competition found on disk.

    Schema:
        {
          "generated_at": "...",
          "competitions": [
            {
              "competition": "Premier League",
              "slug": "premier-league",
              "gameweeks": [
                {
                  "gameweek": 36,
                  "total": 10,
                  "covered": 8,
                  "matches": [
                    {"match_id": 1, "home": "...", "away": "...",
                     "date": "...", "covered": true, "not_in": ["IT"]}
                  ]
                }
              ]
            }
          ],
          "countries": ["US", "GB", ...]
        }

    ``countries`` = every country in countries.json (any status), so the Web
    Admin's Coverage tab can show one country at a time. ``not_in`` (covered
    matches only, omitted when empty) = those countries where none of the
    match's clips plays, from the cached per-video ``region``
    (``region_is_playable_in``, the same test as reports/country-coverage/{season}.json).
    An uncovered match plays nowhere, so it carries no list. Cache only, no API.
    """
    competitions: list[dict] = []
    _now = datetime.now(timezone.utc)
    countries = _summary_countries()

    for comp_name, slug in COMPETITION_SLUG_MAP.items():
        season   = season_for_competition(comp_name)
        comp_dir = HIGHLIGHTS_DIR / slug / str(season)
        if not comp_dir.exists():
            continue

        kickoff = _kickoff_map(slug, season)
        normalized = _status_normalized_map(slug, season)
        stems = COMPETITION_FILE_STEMS.get(comp_name, [])

        gameweeks: list[dict] = []
        for stem in stems:
            f = comp_dir / f"{stem}.json"
            if not f.exists():
                continue
            data = load_json_file(f)
            if not data:
                continue
            matches_data = data.get("matches", [])
            gameweeks.append({
                "gameweek": FILE_STEM_LABEL.get(stem, stem),
                "stem":     stem,
                "total":    len(matches_data),
                "covered":  sum(1 for m in matches_data if m.get("videos")),
                "matches": [
                    {
                        "match_id": m["match_id"],
                        "home":     m["home_team"],
                        "away":     m["away_team"],
                        "date":     m.get("date", ""),
                        "covered":  bool(m.get("videos")),
                        # The fixture's status_normalized, shown as plain text in
                        # the admin's Coverage rows; counts don't read it.
                        **({"status": st} if (st := normalized.get(m["match_id"])) else {}),
                        **({"not_in": not_in}
                           if (not_in := _not_playable_in(m.get("videos"), countries)) else {}),
                        # `pending` = finished < grace window ago; the admin shows
                        # these as "awaiting", not "missing". Omitted when False.
                        **({"pending": True}
                           if not m.get("videos")
                           and _within_highlight_grace(kickoff.get(m["match_id"]), _now)
                           else {}),
                    }
                    for m in matches_data
                ],
            })

        if gameweeks:
            competitions.append({
                "competition": comp_name,
                "slug":        slug,
                "gameweeks":   gameweeks,
            })

    write_json_atomic(
        HIGHLIGHTS_DIR / "summary.json",
        {
            "generated_at": utc_now_iso(),
            "competitions": competitions,
            "countries":    countries,
        },
    )


def _summary_countries() -> list[str]:
    """countries.json's codes (live, testing, hidden), in file order; [] when
    the file is missing or unreadable (the summary then carries no per-country
    data and the admin says so)."""
    try:
        from country_coverage import load_countries
        return [c["code"] for c in load_countries()]
    except Exception as exc:  # never let the summary fail over countries.json
        log.warning(f"summary.json: countries.json unreadable ({exc}); no per-country data")
        return []


def _not_playable_in(videos: "list | None", countries: list[str]) -> list[str]:
    """Countries where none of [videos] plays. [] when there are no videos (an
    uncovered match is implicitly missing everywhere) or every country can play
    one of them."""
    if not videos:
        return []
    return [cc for cc in countries
            if not any(region_is_playable_in(v.get("region"), cc) for v in videos)]


# ── Playlist owner verification ───────────────────────────────────────────────

# Words stripped when normalising broadcaster/channel names for fuzzy matching.
_OWNER_STOPWORDS: frozenset[str] = frozenset({
    "sport", "sports", "tv", "us", "usa", "the", "en", "vivo",
    "deportes", "fc", "sc",
})


def _owner_tokens(name: str) -> frozenset[str]:
    """Return lowercase content words from a broadcaster or channel name."""
    return frozenset(
        w for w in re.split(r"[\W_]+", name.lower())
        if w and w not in _OWNER_STOPWORDS
    )


def labels_match(label: str, channel_title: str) -> bool:
    """
    Return True if the sources.json broadcaster label and the YouTube
    channel_title refer to the same entity.

    Comparison is tolerant of qualifier words ('Sport', 'TV', 'US') and
    capitalisation.  Catches genuine wrong-owner cases (e.g. 'FIFA' vs
    'SBS Sport') while accepting 'CBS Sport Golazo' vs 'CBS Sports'.

    Strategy: strip common qualifier words, lowercase, split into tokens;
    match if the smaller token-set is wholly contained in the larger.
    """
    lt = _owner_tokens(label)
    ct = _owner_tokens(channel_title)
    if not lt or not ct:
        return False
    smaller, larger = (lt, ct) if len(lt) <= len(ct) else (ct, lt)
    return smaller.issubset(larger)


def fetch_playlist_owner(
    playlist_id: str,
    api_key: str,
    *,
    session: "requests.Session | None" = None,
    quota: "QuotaTracker | None" = None,
    quota_cap: int = BACKFILL_CAP,
) -> "dict | None":
    """
    Fetch playlist ownership metadata via playlists.list?part=snippet.

    Returns {"channel_id": str, "channel_title": str, "playlist_title": str}
    or None if the playlist is private, deleted, or otherwise unresolvable.

    Quota cost: 1 unit per call — identical to playlistItems.list.  playlistItems.list
    cannot return the PLAYLIST owner (only the item uploader); playlists.list is
    therefore the correct and most efficient endpoint for owner verification.
    Cost is counted against *quota* the same way all other YouTube calls are.

    Increment fires after a 200 OK (raise_for_status passes).  HTTP 4xx/5xx
    throws before the increment, consistent with the rest of the codebase.
    """
    http: requests.Session = session if session is not None else requests.Session()
    if quota is not None:
        quota_check(quota, "playlists.list")
    resp = http.get(
        YT_PLAYLISTS,
        params={"part": "snippet", "id": playlist_id, "key": api_key, "maxResults": 1},
        timeout=30,
    )
    resp.raise_for_status()
    # Count 1 unit against the shared daily budget (same cost as playlistItems.list).
    if quota is not None:
        quota_record(quota, quota_cap, "playlists.list")
    items = resp.json().get("items", [])
    if not items:
        return None  # private, deleted, or bad ID
    sn = items[0]["snippet"]
    # channel_title is the owning channel's name — NOT the playlist title (sn["title"]).
    # The two differ: e.g. playlist title "FIFA World Cup 2026™ Match Highlights" vs
    # channel_title "SBS Sport".  Owner verification must key on channel_title only.
    return {
        "channel_id":     sn["channelId"],
        "channel_title":  sn["channelTitle"],   # the OWNER — used for label comparison
        "playlist_title": sn["title"],           # for audit; never used in label comparison
    }


def verify_playlist_owners(
    api_key: str,
    *,
    quota: "QuotaTracker | None" = None,
    quota_cap: int = BACKFILL_CAP,
    session: "requests.Session | None" = None,
    sources_path: "Path | None" = None,
    owners_path: "Path | None" = None,
) -> list[str]:
    """
    For every PL-prefixed playlist ID in sources.json, verify that the
    YouTube channel owning it matches the broadcaster label it is filed under.

    **On-change gating**: IDs that already have a resolved channel_id in
    playlist-owners.json are not re-fetched (quota saved); the label-vs-owner
    check re-runs on every call so a re-label in sources.json is caught
    without a re-fetch.

    **Seeded entries**: entries with channel_id = null (manually asserted,
    not API-verified) are treated the same as new IDs — they are fetched and
    the real channel_id is recorded.  Owner matching keys on the fetched
    channel_title (the channel's own name), never on the playlist title.

    Quota: each new-ID or seeded-entry fetch costs 1 unit (playlists.list
    ?part=snippet), counted against *quota* the same as playlistItems.list.

    Returns a (possibly empty) list of human-readable error strings for:
    - owner mismatches (right ID / wrong broadcaster label)
    - unresolvable IDs (private, deleted, network error)
    - uncached/seeded IDs when *api_key* is empty

    An empty return list means all IDs passed.
    """
    sp: Path = sources_path or SOURCES_JSON
    op: Path = owners_path  or PLAYLIST_OWNERS_PATH

    with open(sp, encoding="utf-8") as f:
        raw = json.load(f)

    cache: dict = load_json_file(op) or {}
    errors: list[str] = []
    new_entries: dict = {}
    budget_stop = False   # the job's quota budget ran out: leave the rest unverified

    for comp, broadcasters in raw.get("playlists", {}).items():
        if not isinstance(broadcasters, dict):
            continue
        for label, ids in broadcasters.items():
            items_list = ids if isinstance(ids, list) else ([ids] if isinstance(ids, str) else [])
            for pid in items_list:
                p = extract_playlist_id(pid) if isinstance(pid, str) else None
                if not p:
                    continue  # already caught by format guard

                if p in cache:
                    entry = cache[p]
                    cid = entry.get("channel_id")
                    ct  = entry.get("channel_title")

                    if entry.get("error"):
                        # Previously recorded as unresolvable — keep flagging.
                        errors.append(
                            f"{comp}/{label}: {p!r} previously failed to resolve — "
                            "update playlist-owners.json or replace the ID"
                        )
                        continue

                    if cid is not None:
                        # API-verified entry: skip re-fetch, re-check label only.
                        # Comparison is against channel_title (the owner's channel
                        # name), never against playlist_title.
                        if not labels_match(label, ct or ""):
                            errors.append(
                                f"{comp}/{label}: {p!r} is owned by {ct!r} — "
                                "label mismatch (re-file under the correct broadcaster)"
                            )
                        continue

                    # channel_id is None: manually seeded without API verification.
                    # Do not trust the asserted owner — fall through to fetch.
                    log.info(
                        "verify_playlist_owners: %s has no channel_id "
                        "(manually seeded) — fetching to verify",
                        p,
                    )

                # New ID or seeded-but-unverified — must fetch.
                if budget_stop:
                    continue
                if not api_key:
                    errors.append(
                        f"{comp}/{label}: {p!r} is not yet verified and "
                        "YOUTUBE_API_KEY is not set — run verify-playlist-owners "
                        "workflow after adding a new ID"
                    )
                    continue

                log.info(
                    "verify_playlist_owners: fetching owner for %s (%s / %s)",
                    p, comp, label,
                )
                try:
                    info = fetch_playlist_owner(
                        p, api_key, session=session, quota=quota, quota_cap=quota_cap,
                    )
                except QuotaCapReached as exc:
                    # Not a playlist problem: record nothing, so the next run
                    # fetches this ID (and any after it) again.
                    log.warning(
                        "verify_playlist_owners: quota budget reached (%s) — "
                        "%s and any later new IDs left unverified for the next run",
                        exc, p,
                    )
                    budget_stop = True
                    continue
                except Exception as exc:
                    errors.append(f"{comp}/{label}: {p!r} fetch failed — {exc}")
                    new_entries[p] = {
                        "competition": comp, "label": label,
                        "channel_id": None, "channel_title": None,
                        "playlist_title": None,
                        "verified_at": utc_now_iso(), "error": str(exc),
                    }
                    continue

                if info is None:
                    errors.append(
                        f"{comp}/{label}: {p!r} did not resolve — "
                        "playlist may be private or deleted"
                    )
                    new_entries[p] = {
                        "competition": comp, "label": label,
                        "channel_id": None, "channel_title": None,
                        "playlist_title": None,
                        "verified_at": utc_now_iso(), "error": "unresolvable",
                    }
                    continue

                new_entries[p] = {
                    "competition":    comp,
                    "label":          label,
                    "channel_id":     info["channel_id"],
                    "channel_title":  info["channel_title"],
                    "playlist_title": info["playlist_title"],
                    "verified_at":    utc_now_iso(),
                }
                if not labels_match(label, info["channel_title"]):
                    errors.append(
                        f"{comp}/{label}: {p!r} is owned by "
                        f"{info['channel_title']!r} (channel {info['channel_id']!r}) — "
                        "label mismatch (re-file under the correct broadcaster)"
                    )
                    log.warning(
                        "verify_playlist_owners: owner mismatch — %s filed under %r "
                        "but owned by %r",
                        p, label, info["channel_title"],
                    )

    if new_entries:
        cache.update(new_entries)
        write_json_atomic(op, cache)
        log.info(
            "verify_playlist_owners: wrote %d new entr%s to %s",
            len(new_entries),
            "y" if len(new_entries) == 1 else "ies",
            op.name,
        )

    return errors
    log.info(f"Written summary.json ({len(competitions)} competition(s))")
