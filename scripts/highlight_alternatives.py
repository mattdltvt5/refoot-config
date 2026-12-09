"""Alternatives pass: give matches whose clips don't play in some launch
country a second clip that does, from the sources already configured.

Why: the matcher stops at the first source with a clip, and a covered match is
never searched again. For Serie A, Ligue 1 and LaLiga the first clip is often a
US broadcaster's (CBS Sports Golazo, beIN Sports US, ESPN US) that plays only
in the US, while the competition and club channels - tried earlier or never -
publish clips that play almost everywhere. On 2026-11-22, 878 matches had no
clip playable in GB/IE (877 in ES, 624 in CA, 13 in the US).

What it does, for current-season domestic league, Champions League, Europa
League and summer-tournament matches (ALT_COMPS). Country sources beyond the
competition and club channels: UCL - TNT Sports Football's uploads (GB/IE, a
broadcasterChannels source) and DAZN Football's season playlist (CA); Europa
League - TNT Sports Football's season playlist (GB/IE; TUDN's, US, comes first);
World Cup - FIFA's Match
Highlights playlist (everywhere); Euro 2024 - ITV (GB), RTE (IE), TSN (CA);
Copa America 2024 - TSN (CA). See rights/{season}.json.

  * A match "needs alternatives" when some LAUNCH_COUNTRIES country can play
    none of its clips (a clip without ``region`` counts as playable).
  * It re-runs the matcher accepting only clips that play in a still-uncovered
    country (and aren't already listed). Every source is searched, broadcaster
    playlists included: a US broadcaster's clip is refused for a match missing
    GB/IE/ES (it adds nothing) but taken for one missing the US - e.g. a LaLiga
    channel clip that blocks the US, Canada and Spain, where ESPN US's covers
    the US. Found clips are APPENDED - the existing first clip stays,
    and the app opens whichever plays where the viewer is.
  * Recent matches (fixture within ALT_RECENT_DAYS) are re-checked with
    backoff - 2, 4, 8, 16, 32, 64 hours after the previous check - because
    club and competition channels often upload after the US broadcaster.
  * Older matches get ONE catch-up check, newest first, within
    ALT_CATCHUP_UNITS_PER_RUN and only while the day's quota is below
    ALT_CATCHUP_CEILING, so match days keep their budget. The catch-up also
    covers the previous ALT_PAST_SEASONS season(s), after the current one
    (domestic leagues only: UCL and the tournaments are current edition only).
  * Adding a source re-opens the check: each check records a fingerprint of
    the competition's sources (``sources``), and a match checked against other
    sources is due once more. Records from before fingerprints count as checked
    against today's sources, except for the competitions in
    SOURCES_CHANGED_UNSTAMPED (their sources changed when fingerprints began).
  * A match missing from the fixture data (e.g. the UCL 2025 archive holds
    only knockouts) is searched with a fixture built from its own record:
    team names, date and the matchday from the file name.
  * Each check searches up to ALT_MAX_ROUNDS times while a country is still
    uncovered (the matcher stops at the first source with a clip).
  * A clip that stops playing (deleted, re-restricted) re-opens the check: a
    country covered at the last check (``covered``) that no longer is.
  * A country joining LAUNCH_COUNTRIES (countries.json: hidden -> testing) re-opens
    the check once for every match it can't play: each check records the countries
    it looked for (``countries``; records from before then looked for
    LEGACY_COUNTRIES).
  * A club channel added or fixed for one of the two teams re-opens that match's
    check once: each check records the two teams' channels (``clubs``; club
    sources are left out of the competition fingerprint, which would re-open
    every match). Records from before then count as checked against today's
    channels, except for matches of the teams in CLUBS_CHANGED_UNSTAMPED.
  * A title alias added for a team (TEAM_TITLE_ALIASES) re-opens that team's
    matches once: ALIASES_CHANGED maps the team to when its alias changed, and a
    match whose last check is older is due again (the re-check moves ``last``
    past it, so once). Aliases approved in the Web Admin (team-aliases.json)
    record their time under its ``_changed`` key and count the same way.
  * The club-channel title rules changing (CLUB_TITLE_RULES_VERSION, recorded
    per check as ``club_rules``) re-opens once every match with a club channel
    played in the last CLUB_RULES_REOPEN_DAYS (older uploads are past the
    matcher's page cap anyway). One rule for every club, not a list of teams.
  * A competition's title rules changing (TITLE_RULES_VERSION, in its
    fingerprint) re-opens its matches once, the same way.
  * A FINISHED match with no clip at all (the fetch found none) gets one
    catch-up search past the recent window, and one more when its
    competition's sources change, or a club channel or title alias of one of
    its teams does (gap_finder.py proposals approved in the Web Admin).
  * Past seasons' matches with no clip at all (every competition but the
    summer tournaments, ARCHIVE_PAST_SEASONS back) are left to the weekly
    archive-gaps job (scripts/archive_gaps.py, ``archive=True``): same due()
    rules, searched at backfill depth (BACKFILL_MAX_YT_PAGES) with one page
    cache for the run. A season-old clip sits past the fetch's 10-page cap
    (2026-12-09: UCL 2025's Paphos v Bayern / Inter v Slavia in the clubs'
    uploads, a "Villareal" alias added after the last backfill), and a deep
    search per match would not fit the fetch's catch-up budget.
  * Bookkeeping per match: ``alternatives: {"checks": n, "last": ISO,
    "sources": fingerprint, "covered": [countries], "countries": [looked for],
    "clubs": [the teams' channel IDs]}``.

Never touches a match with full coverage, or a past season's match without
clips outside archive mode.
"""
from __future__ import annotations

import functools
import hashlib
import json
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path

from highlights_common import (
    COMPETITION_SLUG_MAP,
    DOMESTIC_LEAGUE_COMPS,
    FIXTURES_DIR,
    HIGHLIGHTS_DIR,
    REPO_ROOT,
    LAUNCH_COUNTRIES,
    BACKFILL_MAX_YT_PAGES,
    MAX_YT_PAGES,
    QuotaCapReached,
    SUMMER_TOURNAMENT_COMPS,
    SUMMER_TOURNAMENT_CYCLE,
    TEAM_ALIASES_JSON,
    is_highlight_title,
    load_json_file,
    region_is_playable_in,
    resolve_videos_for_fixture,
    season_for_competition,
    utc_now_iso,
    write_json_atomic,
)

log = logging.getLogger(__name__)

ALT_COMPS = (set(DOMESTIC_LEAGUE_COMPS) | {"Champions League", "Europa League"}
             | set(SUMMER_TOURNAMENT_COMPS))
TOURNAMENT_GROUPS_DIR = REPO_ROOT / "tournament-groups"
ALT_PAST_SEASONS = 1                 # catch-up also covers last season
# Not worth a past-season check: UCL's only non-US source is TNT Sports Football's
# uploads, which the 10-page uploads search can't reach a season back. Measured
# 2026-11-23: 32 UCL 2025 matches checked, none gained a TNT clip.
# Europa League: TNT Sports' playlist starts with 2026/27; 2025/26 had no GB source.
ALT_CURRENT_SEASON_ONLY = {"Champions League", "Europa League"} | set(SUMMER_TOURNAMENT_COMPS)
# Archive mode (archive_gaps.py): past seasons whose no-clip matches are retried,
# for every competition but the summer tournaments (their last edition stays in
# the normal pass, see alt_seasons).
ARCHIVE_PAST_SEASONS = 1
# Unstamped records (checked before source fingerprints existed) of these
# competitions are re-checked once: their sources changed on 2026-11-23 (UCL:
# DAZN Football for Canada; "Feyenoord Rotterdam" titles now match).
SOURCES_CHANGED_UNSTAMPED = {"Champions League"}
# Bumped when make_accept's rules change, so every checked match is looked at once
# more (it is part of sources_fingerprint). 2: club / competition clips no longer
# re-checked against the generic highlight-title allowlist (2026-12-03). 3: accept
# runs before the region preference, and a tier whose candidates are all refused
# searches on past them (TSN's Copa America / Euro Canada clips lost to interviews
# that play everywhere, or to a refused clip on an earlier page), 2026-12-08.
ACCEPT_VERSION = 3
# Per-competition version of the title rules (aliases, blocklist) its matches are
# matched with, part of that competition's sources_fingerprint only: bumping one
# re-checks that competition's matches once, whenever a run gets to them.
# Ligue 1 1: LFP's French titles - "face au Mans", "face au SCO" (aliases) and
# "1ÈRE VICTOIRE de la saison" (no longer blocked without a season year), 2026-12-04.
# Europa League 1: TUDN / DAZN title forms - bare "AZ", "Union", "Dinamo" and
# their misspellings ("Bounemouth", "Beskitas", "Sazlburg", "Omonoi", "Ferencvaro"),
# 2026-12-05.
# Champions League 1: DAZN "Villareal" / "Bødo / Glimt"; "villa" no longer
# matches inside "Villarreal" (whole word), 2026-12-05. ("lech" no longer matching
# inside "Anderlecht" only removes wrong matches, so the Europa League needs no bump.)
# Euro Cup 1: ITV "Portgual v Slovenia" and RTÉ "Netherland 2-3 Austria" (GB / IE gaps), 2026-12-05.
# Europa League 2 / Ligue 1 2: Lyon and Marseille club recaps that state the
# final score count as highlights (CLUB_SCORE_RECAP_CHANNELS), 2026-12-09.
TITLE_RULES_VERSION: dict[str, int] = {"Ligue 1": 2, "Europa League": 2, "Champions League": 1, "Euro Cup": 1}
# What checks looked for before they recorded ``countries`` (2026-12-03).
LEGACY_COUNTRIES = ("US", "GB", "CA", "IE", "ES")
# Teams whose sources.json channel was added or fixed when ``clubs`` began
# (2026-12-04): a pasted channel URL was skipped by load_sources(), so these
# clubs' uploads had never been searched (Atletico de Madrid's worldwide UCL
# highlights among them); Feyenoord had no channel. Slavia Praha: its channel's
# titles say just "Slavia" (alias added the same day).
CLUBS_CHANGED_UNSTAMPED = frozenset({
    "CD Leganés", "Club Atlético de Madrid", "Deportivo Alavés", "Girona FC", "RCD Mallorca",
    "Real Valladolid CF", "UD Las Palmas", "Parma Calcio 1913", "AS Saint-Étienne",
    "Feyenoord Rotterdam", "SK Slavia Praha",
    # 2026-12-04, Europa League: channels added (Sparta's "SESTŘIH" highlights,
    # Celtic's "Match Highlights"), both playable everywhere.
    "AC Sparta Praha", "Celtic FC",
    # 2026-12-09, Europa League: official channels added for ten clubs that had
    # none (their highlights found on the public channel pages). Rennes' also
    # serves Ligue 1.
    "Anderlecht", "Omonia Nicosia", "SK Sturm Graz", "Viktoria Plzeň", "NEC Nijmegen",
    "AZ Alkmaar", "Stade Rennais FC 1901", "FC Red Bull Salzburg", "GNK Dinamo Zagreb",
    "Ararat-Armenia",
})
# Teams whose TEAM_TITLE_ALIASES gained a form, with when: their matches checked
# before then are checked once more. Cape Verde Islands: FIFA's World Cup 2026
# titles say "Cabo Verde" (2026-12-04), so its 4 matches missed the FIFA clip
# that plays in GB/IE/CA/ES/FR.
ALIASES_CHANGED: dict[str, str] = {
    "Cape Verde Islands": "2026-12-04T14:00:00Z",
}
# Version of the club-channel (tier 1) title rules; bump it when they change.
# 1: a club's own channel may name only the opponent when the title states the
# real final score (Leverkusen "4–0 at Lech Poznan | Highlights"), and stylised
# Unicode titles are folded (Paris FC "𝐥𝐞 𝐫𝐞́𝐬𝐮𝐦𝐞́"), 2026-12-09.
CLUB_TITLE_RULES_VERSION = 1
CLUB_RULES_REOPEN_DAYS = 60
ALT_RECENT_DAYS = 7
ALT_MAX_RECENT_CHECKS = 6            # 2+4+8+16+32+64 h ~= 5 days of re-checks
ALT_CATCHUP_UNITS_PER_RUN = 20
ALT_MAX_ROUNDS = 3                   # searches per check while a country is uncovered
ALT_CATCHUP_CEILING = 5_000          # catch-up only while units_used is below this


def plays(region: "dict | None", country: str) -> bool:
    """A cached clip's ``region`` (absent/{} = everywhere) plays in [country]."""
    return region_is_playable_in(region or None, country)


def uncovered(videos: list[dict]) -> list[str]:
    """Launch countries where none of [videos] plays."""
    return [cc for cc in LAUNCH_COUNTRIES
            if not any(plays(v.get("region"), cc) for v in videos)]


def needs_alternatives(match: dict) -> bool:
    vids = match.get("videos") or []
    return bool(vids) and bool(uncovered(vids))


def _parse(iso: "str | None") -> "datetime | None":
    if not iso:
        return None
    try:
        dt = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def is_recent(match: dict, now: datetime) -> bool:
    try:
        day = datetime.strptime(match.get("date", ""), "%Y-%m-%d").replace(tzinfo=timezone.utc)
    except ValueError:
        return False
    return now - day <= timedelta(days=ALT_RECENT_DAYS)


def sources_fingerprint(config: dict, comp: str) -> str:
    """Short, stable fingerprint of a competition's sources: its channel, its
    broadcaster playlists and broadcaster channel feeds (club sources are left
    out - they change often and rarely add a country)."""
    body = {
        "accept": ACCEPT_VERSION,
        "channel": (config.get("competition_channels") or {}).get(comp, ""),
        "playlists": {k: sorted(v) for k, v in
                      sorted(((config.get("competition_playlists") or {}).get(comp) or {}).items())},
        "broadcasters": sorted((e.get("channel_id", ""), tuple(e.get("required_terms") or ()))
                               for e in (config.get("broadcaster_channels") or {}).get(comp, [])),
    }
    if comp in TITLE_RULES_VERSION:          # only then, so other fingerprints don't move
        body["title_rules"] = TITLE_RULES_VERSION[comp]
    return hashlib.sha1(json.dumps(body, sort_keys=True).encode("utf-8")).hexdigest()[:10]


def sources_changed(state: dict, comp: "str | None", fingerprint: "str | None") -> bool:
    """Whether the last check used other sources than [fingerprint]."""
    if fingerprint is None:
        return False
    if "sources" in state:
        return state["sources"] != fingerprint
    return comp in SOURCES_CHANGED_UNSTAMPED


def covered(videos: list[dict]) -> list[str]:
    """Launch countries where at least one of [videos] plays."""
    gaps = set(uncovered(videos))
    return [cc for cc in LAUNCH_COUNTRIES if cc not in gaps]


def lost_coverage(match: dict) -> bool:
    """A country covered at the last check isn't any more (a clip was deleted or
    re-restricted). Records from before ``covered`` was kept: only when no clip
    plays anywhere."""
    state = match.get("alternatives") or {}
    now_covered = set(covered(match.get("videos") or []))
    if "covered" in state:
        return bool(set(state["covered"]) - now_covered)
    return not now_covered


def new_countries(match: dict) -> bool:
    """A country this match can't play in wasn't looked for at the last check
    (it joined LAUNCH_COUNTRIES since)."""
    state = match.get("alternatives") or {}
    looked = set(state.get("countries") or LEGACY_COUNTRIES)
    return bool(set(uncovered(match.get("videos") or [])) - looked)


def club_channels(team_channels: dict, match: dict) -> list[str]:
    """The channel IDs the matcher searches for this match's two clubs."""
    return sorted({team_channels[t] for t in (match.get("home_team"), match.get("away_team"))
                   if t and team_channels.get(t)})


def clubs_changed(match: dict, clubs: "list[str] | None") -> bool:
    """Whether the last check searched other club channels than [clubs]."""
    if clubs is None:
        return False
    state = match.get("alternatives") or {}
    if "clubs" in state:
        return sorted(state["clubs"]) != clubs
    return bool({match.get("home_team"), match.get("away_team")} & CLUBS_CHANGED_UNSTAMPED)


@functools.lru_cache(maxsize=4)
def _admin_alias_changes(path: str) -> dict[str, str]:
    """team -> when the Web Admin last approved a title alias for it
    (team-aliases.json ``_changed``); {} when missing or malformed."""
    raw = load_json_file(Path(path))
    changed = raw.get("_changed") if isinstance(raw, dict) else None
    if not isinstance(changed, dict):
        return {}
    return {k: v for k, v in changed.items() if isinstance(k, str) and isinstance(v, str)}


def aliases_changed(match: dict) -> bool:
    """Whether a team's title alias changed after this match's last check
    (ALIASES_CHANGED, or an alias approved in the Web Admin)."""
    last = _parse((match.get("alternatives") or {}).get("last"))
    admin = _admin_alias_changes(str(TEAM_ALIASES_JSON))
    for team in (match.get("home_team"), match.get("away_team")):
        for when in (ALIASES_CHANGED.get(team or ""), admin.get(team or "")):
            changed = _parse(when)
            if changed and (last is None or last < changed):
                return True
    return False


def club_rules_changed(match: dict, clubs: "list[str] | None", now: datetime) -> bool:
    """Whether the club-channel title rules changed since this match's last
    check (CLUB_TITLE_RULES_VERSION): only for a match with a club channel,
    played in the last CLUB_RULES_REOPEN_DAYS."""
    if not clubs:
        return False
    state = match.get("alternatives") or {}
    if int(state.get("club_rules", 0)) >= CLUB_TITLE_RULES_VERSION:
        return False
    try:
        day = datetime.strptime(match.get("date", ""), "%Y-%m-%d").replace(tzinfo=timezone.utc)
    except ValueError:
        return False
    return now - day <= timedelta(days=CLUB_RULES_REOPEN_DAYS)


def due(match: dict, now: datetime, comp: "str | None" = None,
        fingerprint: "str | None" = None, clubs: "list[str] | None" = None) -> bool:
    """Whether to check this match for alternatives now (see module doc).
    [clubs]: club_channels() for the match under today's config."""
    state = match.get("alternatives") or {}
    checks = int(state.get("checks", 0))
    if not (match.get("videos") or []):
        # No clip at all: the fetch found none and nothing else looks again, so
        # one catch-up search once the match is past the recent window, and one
        # more when the competition's sources change, or one of its teams' club
        # channel or title aliases does (_candidates also requires a FINISHED
        # fixture).
        if is_recent(match, now):
            return False
        return (checks == 0 or sources_changed(state, comp, fingerprint)
                or ("clubs" in state and clubs_changed(match, clubs)) or aliases_changed(match)
                or (checks > 0 and club_rules_changed(match, clubs, now)))
    if not needs_alternatives(match):
        return False
    if checks and sources_changed(state, comp, fingerprint):
        return True                              # new sources: one more check
    if checks and lost_coverage(match):
        return True                              # a clip stopped playing: look again
    if checks and new_countries(match):
        return True                              # a country joined: look for it once
    if checks and clubs_changed(match, clubs):
        return True                              # a club channel was added: once
    if checks and aliases_changed(match):
        return True                              # a team alias was added: once
    if checks and club_rules_changed(match, clubs, now):
        return True                              # club title rules changed: once
    if not is_recent(match, now):
        return checks == 0                       # catch-up: once
    if checks >= ALT_MAX_RECENT_CHECKS:
        return False
    last = _parse(state.get("last"))
    return last is None or now - last >= timedelta(hours=2 ** checks)


def make_accept(videos: list[dict]):
    """accept(video) for the matcher: a new clip that plays in a still-uncovered
    launch country (a candidate without region info is refused - it can't be
    shown to help - and so is a broadcaster clip whose title doesn't read as
    highlights)."""
    need = uncovered(videos)
    ids = {v.get("video_id") for v in videos}
    # Same-title guard against re-listing a clip, but only for clips that still
    # play somewhere: a deleted clip (region {"allowed": []}) re-uploaded under
    # its old title is exactly the replacement we want.
    titles = {(v.get("title") or "").strip().lower() for v in videos
              if any(plays(v.get("region"), cc) for cc in LAUNCH_COUNTRIES)}

    def accept(video: dict) -> bool:
        if video.get("video_id") in ids:
            return False
        if (video.get("title") or "").strip().lower() in titles:
            return False
        if "region" not in video:
            return False
        # Broadcaster playlists (tier 4) skip the matcher's highlight-title
        # allowlist, and some mix in other clips (TSN's Euro 2024 playlist: "FULL
        # EURO2024 TROPHY PRESENTATION | SPAIN VS. ENGLAND"): such a clip must read
        # as highlights. Club and competition clips already passed the matcher's
        # own title rules for their tier - re-checking without that tier's extra
        # terms refused every Ligue 1 channel clip ("LORIENT - RENNES (1-1) | Week
        # 11 - Ligue 1 McDonald's 26/27", and its French "11ème journée" version
        # that plays only in France).
        if video.get("tier_used", 4) == 4 and not is_highlight_title(video.get("title") or ""):
            return False
        return any(plays(video["region"], cc) for cc in need)
    return accept


def _raw_fixtures(slug: str, season: int, fixtures_dir: Path, groups_dir: Path) -> list[dict]:
    """Domestic: fixtures/{slug}/{season}.json. UCL: tournament-groups/{slug}.json
    (league phase groupMatches + knockout matches), when it is that season's.
    Summer tournaments: tournament-groups/{slug}.json has no ``season``; its
    matches dated in [season] (the edition year) are that edition's."""
    data = load_json_file(fixtures_dir / slug / f"{season}.json")
    if isinstance(data, dict) and data.get("fixtures"):
        return data["fixtures"]
    for tg in (load_json_file(groups_dir / f"{slug}.json"),
               load_json_file(groups_dir / slug / f"{season}.json")):   # season archive
        if not isinstance(tg, dict):
            continue
        rows = list(tg.get("groupMatches") or []) + list(tg.get("matches") or [])
        if tg.get("season") is None and "season" not in tg:
            rows = [f for f in rows if str(f.get("utcDate") or "")[:4] == str(season)]
            if not rows:
                continue
        elif tg.get("season") != season:
            continue
        return [{**f, "match_id": f.get("match_id", f.get("id"))} for f in rows]
    return []


def fixture_from_record(match: dict, path: Path) -> "dict | None":
    """A matcher fixture built from a cached match record, for matches the
    fixture data doesn't list. No TLA, short name = full name (team_tokens adds
    the aliases), no score (so no scoreline check)."""
    home, away, date = match.get("home_team"), match.get("away_team"), match.get("date")
    if not (home and away and date and match.get("match_id") is not None):
        return None
    stem = path.stem
    md = int(stem.rsplit("-", 1)[1]) if stem.rsplit("-", 1)[-1].isdigit() else None
    return {
        "match_id": match["match_id"], "home_team": home, "home_short": home, "home_tla": "",
        "away_team": away, "away_short": away, "away_tla": "", "date": date,
        "matchday": md, "stage": "LEAGUE_STAGE" if stem.startswith("matchday-") else "REGULAR_SEASON",
        "status": "FINISHED", "score": {},
    }


def fixture_index(slug: str, season: int, fixtures_dir: Path = FIXTURES_DIR,
                  groups_dir: "Path | None" = None) -> dict[int, dict]:
    """match_id -> the matcher's fixture dict (see _raw_fixtures for sources)."""
    groups_dir = TOURNAMENT_GROUPS_DIR if groups_dir is None else groups_dir
    out: dict[int, dict] = {}
    for f in _raw_fixtures(slug, season, fixtures_dir, groups_dir):
        h, a = f.get("homeTeam") or {}, f.get("awayTeam") or {}
        mid = f.get("match_id")
        if mid is None:
            continue
        out[mid] = {
            "match_id":   mid,
            "home_team":  h.get("name", ""),
            "home_short": h.get("shortName") or h.get("name", ""),
            "home_tla":   h.get("tla", ""),
            "away_team":  a.get("name", ""),
            "away_short": a.get("shortName") or a.get("name", ""),
            "away_tla":   a.get("tla", ""),
            "date":       (f.get("utcDate") or "")[:10],
            "kickoff":    f.get("utcDate") or "",
            "matchday":   f.get("matchday"),
            "stage":      f.get("stage") or ("LEAGUE_STAGE" if f.get("group") else "REGULAR_SEASON"),
            "status":     f.get("status"),
            "score":      f.get("score") or {},
        }
    return out


def alt_seasons(comp: str, slug_dir: Path, now: datetime) -> list[int]:
    """Seasons of [comp] the pass checks, newest first: the current season, plus
    ALT_PAST_SEASONS more unless ALT_CURRENT_SEASON_ONLY. A summer tournament
    keeps its last edition until the next one has highlights: on 1 January of
    an edition year season_for_competition moves on (Copa America 2028 from
    2028-01-01), months before that edition's first clip, and without this the
    pass would stop checking the 2024 matches that still miss countries."""
    current = season_for_competition(comp, now)
    past = 0 if comp in ALT_CURRENT_SEASON_ONLY else ALT_PAST_SEASONS
    seasons = list(range(current, current - past - 1, -1))
    cycle = SUMMER_TOURNAMENT_CYCLE.get(comp)
    if cycle and not (slug_dir / str(current)).is_dir():
        seasons = [current - cycle[1]]
    return seasons


def archive_seasons(comp: str, now: datetime) -> list[int]:
    """Past seasons of [comp] archive mode retries, newest first (none for the
    summer tournaments)."""
    if comp in SUMMER_TOURNAMENT_COMPS:
        return []
    current = season_for_competition(comp, now)
    return list(range(current - 1, current - ARCHIVE_PAST_SEASONS - 1, -1))


def _candidates(root: Path, fixtures_dir: Path, now: datetime, groups_dir: "Path | None" = None,
                fingerprints: "dict[str, str] | None" = None,
                team_channels: "dict[str, str] | None" = None,
                archive: bool = False):
    """(comp, path, data, match, fixture) for every due match, recent first,
    then catch-up newest first. [fingerprints]: comp -> sources_fingerprint;
    [team_channels]: the config's club channels (None: club changes ignored).
    [archive]: only past seasons' matches with no clip (archive_seasons);
    otherwise those are left out."""
    recent, catchup = [], []
    fingerprints = fingerprints or {}
    for comp in sorted(ALT_COMPS):
        slug = COMPETITION_SLUG_MAP.get(comp)
        if not slug:
            continue
        fp = fingerprints.get(comp)
        past = set(archive_seasons(comp, now))
        seasons = sorted(past, reverse=True) if archive else alt_seasons(comp, root / slug, now)
        for season in seasons:
            season_dir = root / slug / str(season)
            if not season_dir.is_dir():
                continue
            fx = fixture_index(slug, season, fixtures_dir, groups_dir)
            for path in sorted(season_dir.glob("*.json")):
                data = load_json_file(path)
                if not isinstance(data, dict):
                    continue
                for match in data.get("matches", []):
                    no_clip = not (match.get("videos") or [])
                    if archive and not no_clip:
                        continue        # archive mode: gaps only
                    if not archive and no_clip and season in past:
                        continue        # a past season's gap: archive mode's
                    clubs = None if team_channels is None else club_channels(team_channels, match)
                    if not due(match, now, comp, fp, clubs):
                        continue
                    known = fx.get(match.get("match_id"))
                    fixture = known or fixture_from_record(match, path)
                    if fixture is None:
                        continue
                    if no_clip and not (known and known.get("status") == "FINISHED") and not (
                            archive and known is None):
                        # No clip: only a match the fixture data says was played. A
                        # past season's record the fixture data no longer lists (the
                        # UCL 2025 archive holds only knockouts) was written for a
                        # finished match.
                        continue
                    if not fixture.get("date") and match.get("date"):
                        # Undated fixture rows (Copa America 2024's rebuilt file):
                        # the cached record's date keeps the clip window working.
                        fixture = {**fixture, "date": match["date"]}
                    item = (comp, path, data, match, fixture)
                    (recent if is_recent(match, now) else catchup).append(item)
    catchup.sort(key=lambda it: it[3].get("date", ""), reverse=True)
    return recent, catchup


def find_alternatives(
    yt_key: str,
    quota,
    cap: int,
    config: dict,
    gw_playlist_cache: "dict | None" = None,
    page_cache: "dict | None" = None,
    now: "datetime | None" = None,
    root: Path = HIGHLIGHTS_DIR,
    fixtures_dir: Path = FIXTURES_DIR,
    groups_dir: "Path | None" = None,
    catchup_units: int = ALT_CATCHUP_UNITS_PER_RUN,
    catchup_ceiling: int = ALT_CATCHUP_CEILING,
    archive: bool = False,
) -> list[Path]:
    """Run the pass; returns the files written. QuotaCapReached propagates after
    what was found so far is written. [archive]: past seasons' no-clip matches
    only, searched at BACKFILL_MAX_YT_PAGES (archive_gaps.py)."""
    now = now or datetime.now(timezone.utc)
    gw_playlist_cache = {} if gw_playlist_cache is None else gw_playlist_cache
    page_cache = {} if page_cache is None else page_cache
    fingerprints = {comp: sources_fingerprint(config, comp) for comp in ALT_COMPS}
    team_channels = config.get("team_channels") or {}
    recent, catchup = _candidates(root, fixtures_dir, now, groups_dir, fingerprints, team_channels,
                                  archive=archive)
    max_pages = BACKFILL_MAX_YT_PAGES if archive else MAX_YT_PAGES
    touched: dict[Path, dict] = {}
    found = 0
    stamp = now.strftime("%Y-%m-%dT%H:%M:%SZ")

    def check(comp, path, data, match, fixture):
        """The matcher stops at the first source with an accepted clip, so search
        again while a country is still uncovered (e.g. DAZN's CA clip first,
        then TNT's GB/IE one): each round refuses what was already added."""
        nonlocal found
        state = match.get("alternatives") or {}
        touched[path] = data
        added = 0
        try:
            for _ in range(ALT_MAX_ROUNDS):
                vids = match.get("videos") or []
                extra = resolve_videos_for_fixture(
                    fixture, comp, config, yt_key, quota, cap,
                    gw_playlist_cache=gw_playlist_cache, page_cache=page_cache,
                    accept=make_accept(vids), max_pages=max_pages,
                )
                if not extra:
                    break
                match["videos"] = vids + extra
                added += len(extra)
                if not uncovered(match["videos"]):
                    break
        finally:
            match["alternatives"] = {"checks": int(state.get("checks", 0)) + 1, "last": stamp,
                                     "sources": fingerprints.get(comp),
                                     "covered": covered(match.get("videos") or []),
                                     "countries": list(LAUNCH_COUNTRIES),
                                     "clubs": club_channels(team_channels, match),
                                     "club_rules": CLUB_TITLE_RULES_VERSION}
            if added:
                found += added
                data["generated_at"] = utc_now_iso()
                log.info(f"  Alternatives: +{added} for {fixture['home_team']} vs "
                         f"{fixture['away_team']} now plays in {covered(match['videos'])}")

    try:
        for item in recent:
            check(*item)
        # The fetch's own units (job_units): other jobs' spending is guarded by
        # the shared tracker's reserve, so it must not change this pacing.
        def used() -> int:
            return getattr(quota, "job_units", quota.units_used)
        start = used()
        for item in catchup:
            if used() - start >= catchup_units or used() >= catchup_ceiling:
                break
            check(*item)
    finally:
        for path, data in touched.items():
            write_json_atomic(path, data)
        if touched:
            log.info(f"Alternatives: checked {len(recent)} recent + catch-up; "
                     f"{found} clip(s) added; {len(touched)} file(s) written")
    return list(touched)
