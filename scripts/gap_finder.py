#!/usr/bin/env python3
"""gap_finder.py - daily, READ-ONLY finder of fixes for country-coverage gaps.

The alternatives pass (highlight_alternatives.py) re-checks matches against the
sources and rules ReFoot already has; it can't discover NEW fixes. This job looks
for them and PROPOSES them for a person to approve in the Web Admin (Countries tab
-> Gap finder). It never edits sources.json, aliases, the rights registry or the
highlights cache.

1. Targets: for each live/testing country (countries.json) x competition below
   100% in reports/country-coverage/{season}.json, the finished matches (same logic as
   country_coverage.py: highlight_alternatives._raw_fixtures + the cached match
   records) with no clip that plays there (region_is_playable_in).
2. Sources: per target, every source the matcher reads for it - the club
   playlists, the competition channel's uploads, the broadcaster playlists and
   broadcasterChannels uploads, and both clubs' channel uploads (per-matchday
   playlists need playlists.list, so the uploads stand in for them).
   playlistItems.list only (pages shared across targets, one per (playlist,
   pageToken) like highlights_common's page cache); uploads feeds stop paging
   once a page reaches before the oldest target date. Sources not scanned
   recently go first, then the ones serving most targets.
3. Near-misses: clips published within NEAR_MISS_DAYS of a target that name
   one or both teams and that the matcher didn't take, classified as
     * alias       - one team matches, the other's name is spelled differently
                     ("Cabo Verde", "face au Mans"): proposes a title alias;
     * title_rule  - both teams match but the title gate refuses it (blocklist
                     term, allowlist miss, missing required term): a rule change
                     for a person to review (code change, not one-click);
     * date_window - both teams + title OK, but added after the source's window;
     * matchable   - would match: region-blocked in the country (no fix: rights),
                     or it plays there and the next alternatives check should
                     pick it up (``pending``). "Would match" is judged by the
                     gate of the pass that can still take it (gate_passes): for
                     a match only the alternatives pass fills, a broadcaster-
                     playlist clip must also read as highlights (make_accept).
   videos.list (1 unit per 50 clips) gives each near-miss's region, so a
   proposal only counts a match as recovered in countries where the clip plays.
4. Probes (optional): clubs of target matches with no channel in sources.json,
   most targets first, get up to PROBE_HANDLES_PER_TEAM channels.list?forHandle
   guesses (1 unit each); a found channel whose title names the club, with
   near-misses in its first uploads page, becomes a "channel" proposal (the admin
   opens a prefilled Channels edit). A club is probed again after PROBE_RECHECK_DAYS.

Never search.list. Budget: --budget units per run (default BUDGET_UNITS), and
within the shared tracker's limits for job "gap-finder" (its quota-config.json
budget, the daily limit, never the fetch reserve; units committed by the
workflow's quota_sync step). When either runs out it stops and marks the report ``partial``. Near-misses found by
earlier runs whose sources weren't scanned this run are carried forward (and
re-classified under today's rules) for up to CARRY_DAYS, so proposals don't
flicker while the budget rotates through sources.

Rejected proposals: gap-rejections.json (alias ones: alias-rejections.json, the
Alias Gaps panel's store) - never proposed again.

Output: reports/gap-finder/latest.json only (schema in README.md "Gap finder").

Usage: python scripts/gap_finder.py [--budget N] [--no-probe] [--out PATH]
"""
from __future__ import annotations

import argparse
import difflib
import json
import logging
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).parent))
from highlights_common import (  # noqa: E402
    BROADCASTER_PLAYLIST_REQUIRED_TERMS,
    CLUB_SCORE_RECAP_CHANNELS,
    COMP_CHANNEL_REQUIRED_TERMS,
    COMP_EXCLUSION_KEYWORDS,
    COMPETITION_SLUG_MAP,
    FIXTURES_DIR,
    HIGHLIGHTS_DIR,
    INCREMENTAL_CAP,
    MAX_YT_PAGES,
    MIN_VIDEO_DURATION_SECONDS,
    QUOTA_TRACKER_PATH,
    REPO_ROOT,
    SUMMER_TOURNAMENT_COMPS,
    TITLE_ALLOWLIST,
    UPLOADS_EARLY_STOP_MARGIN,
    VIDEO_WINDOW_DAYS,
    YT_PLAYLIST,
    QuotaCapReached,
    QuotaTracker,
    _GENERIC_TEAM_WORDS,
    _LEADING_ORG_ABBREVS,
    _normalize,
    _team_word_index,
    channel_to_uploads,
    club_uploads_window,
    compact_region,
    extract_title_scorelines,
    fetch_video_details,
    has_required_term,
    is_highlight_title,
    is_score_recap_title,
    is_youth_reserve_title,
    load_json_file,
    load_sources,
    max_video_duration,
    names_other_club,
    published_before_kickoff,
    states_final_score,
    region_is_playable_in,
    scoreline_contradicts,
    team_tokens,
    title_block_reason,
    title_has_token,
    write_json_atomic,
)
from highlight_alternatives import (  # noqa: E402
    TOURNAMENT_GROUPS_DIR,
    fixture_from_record,
    fixture_index,
)
from country_coverage import COUNTRIES_JSON, latest_report_path, load_countries  # noqa: E402
from playlist_discovery import apply_discovered_overrides  # noqa: E402
from source_health_scan import ScanQuota, title_passes  # noqa: E402
from poll_backoff import backoff_config  # noqa: E402

log = logging.getLogger("gap_finder")

BUDGET_UNITS = 150            # this job's own YouTube budget per run (--budget)
DETAILS_RESERVE = 6           # units kept back for videos.list on what the pages found
PROBE_UNITS = 24              # at most this many units on channel probes per run
PROBE_TEAMS = 6               # clubs probed per run
PROBE_HANDLES_PER_TEAM = 3
PROBE_RECHECK_DAYS = 30
PROBE_PAGES = 2               # uploads pages read from a found channel
NEAR_MISS_DAYS = 14           # clips added up to this many days after the match
CURATED_WINDOW_DAYS = 7       # the matcher's window for curated playlists
CARRY_DAYS = 21               # carried-forward near-misses expire after this
EVIDENCE_PER_PROPOSAL = 6
DAILY_CEILING = INCREMENTAL_CAP

OUT_PATH = REPO_ROOT / "reports" / "gap-finder" / "latest.json"
REJECTIONS_PATH = REPO_ROOT / "gap-rejections.json"
ALIAS_REJECTIONS_PATH = REPO_ROOT / "alias-rejections.json"
YT_CHANNELS = "https://www.googleapis.com/youtube/v3/channels"

# Words that may lead a team's name in a title ("face au Mans", "du SCO").
_ARTICLES = frozenset({"au", "aux", "du", "le", "la", "les", "de", "del", "della",
                       "di", "da", "do", "al", "el", "los", "der", "den"})
_WORD_RE = re.compile(r"[^\W_]+")


# ── Quota ──────────────────────────────────────────────────────────────────────
#
# Units go to the shared tracker under this job (budget in quota-config.json;
# never the fetch reserve - scripts/youtube_quota.py). The script writes only
# highlights/.quota-run.json; the workflow's last step commits the units
# (scripts/quota_sync.py).
QUOTA_JOB = "gap-finder"


# ── YouTube client (playlistItems.list, videos.list, channels.list only) ─────


class YouTubeClient:
    def __init__(self, api_key: str, session: "requests.Session | None" = None) -> None:
        self.api_key = api_key
        self.session = session or requests.Session()

    def playlist_page(self, playlist_id: str, page_token: str = "") -> dict:
        """One page (<=50 items). {"status": ok|not_found|error, "http", "items":
        [{video_id, title, published (playlist publishedAt, ISO)}], "next": token}.
        Raises QuotaCapReached on HTTP 403."""
        params = {"part": "snippet", "playlistId": playlist_id, "maxResults": 50,
                  "key": self.api_key}
        if page_token:
            params["pageToken"] = page_token
        try:
            resp = self.session.get(YT_PLAYLIST, params=params, timeout=15)
        except requests.RequestException as exc:
            log.warning(f"network error on playlist {playlist_id}: {exc}")
            return {"status": "error", "http": None, "items": [], "next": ""}
        if resp.status_code == 403:
            raise QuotaCapReached(f"YouTube 403 on playlist {playlist_id}")
        if resp.status_code == 404:
            return {"status": "not_found", "http": 404, "items": [], "next": ""}
        if not resp.ok:
            return {"status": "error", "http": resp.status_code, "items": [], "next": ""}
        data = resp.json()
        items = []
        for it in data.get("items", []):
            sn = it.get("snippet", {})
            vid = sn.get("resourceId", {}).get("videoId")
            if vid:
                items.append({"video_id": vid, "title": sn.get("title", ""),
                              "published": sn.get("publishedAt", "")})
        return {"status": "ok", "http": 200, "items": items,
                "next": data.get("nextPageToken", "")}

    def video_details(self, video_ids: list[str], quota, cap: int) -> dict:
        return fetch_video_details(video_ids, self.api_key, quota, cap)

    def channel_for_handle(self, handle: str) -> "dict | None":
        """channels.list?forHandle (1 unit): {channel_id, title, handle,
        subscribers} or None. Raises QuotaCapReached on 403."""
        try:
            resp = self.session.get(YT_CHANNELS, params={
                "part": "snippet,statistics", "forHandle": handle, "key": self.api_key,
            }, timeout=15)
        except requests.RequestException as exc:
            log.warning(f"network error on handle {handle}: {exc}")
            return None
        if resp.status_code == 403:
            raise QuotaCapReached(f"YouTube 403 on channels.list {handle}")
        if not resp.ok:
            return None
        items = resp.json().get("items") or []
        if not items:
            return None
        it = items[0]
        stats = it.get("statistics") or {}
        subs = None if stats.get("hiddenSubscriberCount") else stats.get("subscriberCount")
        return {"channel_id": it.get("id"), "title": (it.get("snippet") or {}).get("title", ""),
                "handle": (it.get("snippet") or {}).get("customUrl") or handle,
                "subscribers": int(subs) if subs not in (None, "") else None}


# ── Small helpers ─────────────────────────────────────────────────────────────


def _date(iso: str) -> "datetime | None":
    try:
        return datetime.strptime(str(iso)[:10], "%Y-%m-%d").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _parse_iso(iso: "str | None") -> "datetime | None":
    if not iso:
        return None
    try:
        dt = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _stamp(now: datetime) -> str:
    return now.strftime("%Y-%m-%dT%H:%M:%SZ")


def load_rejections(path: Path = REJECTIONS_PATH) -> set[str]:
    """Proposal ids a person rejected in the admin (gap-rejections.json keys;
    the _comment and other non-dict values are ignored)."""
    raw = load_json_file(path) or {}
    return {k for k, v in raw.items() if isinstance(v, dict)} if isinstance(raw, dict) else set()


def load_alias_rejections(path: Path = ALIAS_REJECTIONS_PATH) -> dict[str, set[str]]:
    raw = load_json_file(path) or {}
    return {team: {str(a).strip().lower() for a in vals}
            for team, vals in (raw.items() if isinstance(raw, dict) else [])
            if isinstance(vals, list)}


def _team_words(*names: str) -> set[str]:
    out = set()
    for n in names:
        for w in _WORD_RE.findall(_normalize(n or "")):
            if len(w) >= 3 and w not in _LEADING_ORG_ABBREVS and w not in _GENERIC_TEAM_WORDS:
                out.add(w)
    return out


def _ratio(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, a, b).ratio()


def propose_alias(title: str, team: str, short: str, tla: str,
                  current_tokens: list[str], other_tokens: list[str]) -> "str | None":
    """A title form of [team] the tokens miss, or None.

    Only from words that ARE [team]'s (a word of its name/short name, its TLA, or
    a close spelling, ratio >= 0.8) - so a clip of another opponent proposes
    nothing - widened by a neighbouring similar word ("verde" -> "cabo verde",
    ratio >= 0.5 to a name word) or a leading article ("mans" -> "au mans"). A
    single word another tracked team also has is refused (ambiguous)."""
    nt = _normalize(title)
    if any(title_has_token(nt, t) for t in current_tokens):
        return None                                   # already matches: not an alias gap
    words = _WORD_RE.findall(nt)
    names = _team_words(team, short)
    tla_l = (tla or "").lower() if len(tla or "") >= 3 else ""
    other = set(other_tokens)

    def belongs(w: str) -> bool:
        return w in names or (tla_l and w == tla_l) or (
            len(w) >= 4 and any(_ratio(w, n) >= 0.8 for n in names))

    def similar(w: str) -> bool:
        return (len(w) >= 3 and w not in other and not any(title_has_token(w, t) for t in other)
                and any(_ratio(w, n) >= 0.5 for n in names))

    idx = [i for i, w in enumerate(words) if belongs(w)]
    if not idx:
        return None
    i0 = i1 = idx[0]
    while i1 + 1 < len(words) and belongs(words[i1 + 1]):
        i1 += 1
    if i0 > 0 and similar(words[i0 - 1]):
        i0 -= 1
    if i1 + 1 < len(words) and similar(words[i1 + 1]):
        i1 += 1
    span = words[i0:i1 + 1]
    if len(span) == 1 and i0 > 0 and words[i0 - 1] in _ARTICLES:
        span = [words[i0 - 1]] + span
    alias = " ".join(span)
    if not title_has_token(nt, alias):                # words split by punctuation
        alias = words[idx[0]]
    if len(alias) < 3 or alias in current_tokens or alias in other:
        return None
    if " " not in alias and _team_word_index().get(alias, set()) - {team}:
        return None                                   # another team has this word
    return alias


def allowlist_suggestion(title: str) -> "str | None":
    """A title word that looks like a misspelt single-word allowlist term
    ("higlights" -> "highlights"), or None."""
    singles = [t for t in TITLE_ALLOWLIST if " " not in t and len(t) >= 5]
    lower = re.sub(r"#\S+", "", title.lower())
    for w in _WORD_RE.findall(lower):
        if len(w) < 5 or w in singles:
            continue
        if difflib.get_close_matches(w, singles, n=1, cutoff=0.8):
            return w
    return None


# ── Targets ───────────────────────────────────────────────────────────────────


def match_key(slug: str, season: int, match_id) -> str:
    return f"{slug}/{season}/{match_id}"


def collect_targets(countries: list[str], coverage: dict, root: Path = HIGHLIGHTS_DIR,
                    fixtures_dir: Path = FIXTURES_DIR,
                    groups_dir: Path = TOURNAMENT_GROUPS_DIR) -> tuple[list[dict], set]:
    """(targets, cached video ids). A target: a finished match of a competition
    below 100% for some country in [countries], with no clip playing there.
    Countries the report marks ``excluded`` for a competition (rights registry
    ``no_source``: no highlight source exists) are not searched."""
    targets: list[dict] = []
    cached_ids: set[str] = set()
    comps = (coverage or {}).get("competitions") or {}
    for slug, entry in sorted(comps.items()):
        season = int(entry.get("season") or 0)
        finished_n = entry.get("finished", entry.get("matches", 0))
        excluded = set(entry.get("excluded") or [])
        below = [cc for cc in countries if cc not in excluded
                 and (entry.get("playable") or {}).get(cc, 0) < finished_n]
        if not below:
            continue
        comp = entry.get("competition") or next(
            (c for c, s in COMPETITION_SLUG_MAP.items() if s == slug), slug)
        fx = {str(k): v for k, v in fixture_index(slug, season, fixtures_dir, groups_dir).items()}
        records: dict[str, tuple[dict, Path]] = {}
        for path in sorted((root / slug / str(season)).glob("*.json")):
            data = load_json_file(path)
            for m in (data or {}).get("matches", []) if isinstance(data, dict) else []:
                if m.get("match_id") is None:
                    continue
                records[str(m["match_id"])] = (m, path)
                cached_ids.update(v.get("video_id") for v in m.get("videos") or [] if v.get("video_id"))
        done = {mid for mid, f in fx.items() if f.get("status") == "FINISHED"}
        done |= {mid for mid, (m, _) in records.items() if m.get("videos")}
        for mid in sorted(done):
            rec, path = records.get(mid, ({}, None))
            vids = rec.get("videos") or []
            missing = [cc for cc in below
                       if not any(region_is_playable_in(v.get("region") or None, cc) for v in vids)]
            if not missing:
                continue
            fixture = fx.get(mid) or (fixture_from_record(rec, path) if path else None)
            if not fixture:
                continue
            if not fixture.get("date") and rec.get("date"):
                fixture = {**fixture, "date": rec["date"]}
            if not _date(fixture.get("date", "")):
                continue
            targets.append({
                "key": match_key(slug, season, fixture["match_id"]),
                "comp": comp, "slug": slug, "season": season,
                "fixture": fixture, "countries": missing,
                "have": sorted(v.get("video_id") for v in vids if v.get("video_id")),
            })
    return targets, cached_ids


def sources_for(target: dict, config: dict) -> list[dict]:
    """Every source the matcher reads for this target (see module doc)."""
    comp, fx = target["comp"], target["fixture"]
    out: list[dict] = []
    tp = (config.get("team_playlists") or {}).get(comp, {})
    for team in (fx["home_team"], fx["away_team"]):
        if tp.get(team):
            out.append({"kind": "team_playlist", "label": team, "playlist_id": tp[team],
                        "window": CURATED_WINDOW_DAYS})
    ch = (config.get("competition_channels") or {}).get(comp)
    if ch:
        out.append({"kind": "competition_channel", "label": comp,
                    "playlist_id": channel_to_uploads(ch), "window": VIDEO_WINDOW_DAYS})
    for bcast, ids in ((config.get("competition_playlists") or {}).get(comp) or {}).items():
        for pid in ids:
            out.append({"kind": "broadcaster_playlist", "label": bcast, "playlist_id": pid,
                        "window": CURATED_WINDOW_DAYS})
    for bc in (config.get("broadcaster_channels") or {}).get(comp, []):
        out.append({"kind": "broadcaster_channel", "label": bc["label"],
                    "playlist_id": channel_to_uploads(bc["channel_id"]),
                    "window": VIDEO_WINDOW_DAYS, "required_terms": bc["required_terms"]})
    tc = config.get("team_channels") or {}
    for team in (fx["home_team"], fx["away_team"]):
        if tc.get(team):
            out.append({"kind": "team_channel", "label": team,
                        "playlist_id": channel_to_uploads(tc[team]), "window": club_uploads_window(comp)})
    seen, uniq = set(), []
    for s in out:
        if s["playlist_id"] not in seen:
            seen.add(s["playlist_id"])
            uniq.append(s)
    return uniq


# ── Classification ────────────────────────────────────────────────────────────


def reads_as_highlights(title: str) -> bool:
    """The title says highlights (an allowlist word outside hashtags) or states a
    scoreline: only then is a refused title worth a rule proposal (a "Post-match
    press conference | Spain v Cabo Verde" is rightly refused)."""
    lower = re.sub(r"#\S+", "", title.lower())
    return any(t in lower for t in TITLE_ALLOWLIST) or bool(extract_title_scorelines(title))


def _fail_reason(kind: str, comp: str, title: str, required: list[str]) -> "str | None":
    """Why the source's title gate refuses [title]: blocked:<term>,
    required:<terms>, allowlist:<word>, allowlist; None when the gate is right
    to (another competition, or a title that doesn't read as highlights)."""
    word = allowlist_suggestion(title)
    if not word and not reads_as_highlights(title):
        return None
    blocked = title_block_reason(title)
    if blocked:
        return f"blocked:{blocked}"
    if kind == "team_channel":
        norm = _normalize(title)
        if any(kw in norm for kw in COMP_EXCLUSION_KEYWORDS.get(comp, ())):
            return None                       # a cup / other-competition clip
    if required and not has_required_term(title, required):
        return "required:" + "|".join(required)
    return f"allowlist:{word}" if word else "allowlist"


def alternatives_only(target: dict, now: datetime) -> bool:
    """Whether only the alternatives pass can still add a clip to this match: it
    has a clip already (the fetch keeps a match with clips as it is), or it is
    past the fetch's last back-off tier (poll_backoff: 14 days by default), after
    which only the alternatives catch-up searches it."""
    if target.get("have"):
        return True
    tiers = backoff_config(target["comp"]).get("tiers") or []
    day = _date(target["fixture"].get("date", ""))
    if not tiers or day is None:
        return True
    return now - day >= timedelta(hours=tiers[-1]["max_age_hours"])


_RECAP_UPLOADS = frozenset(channel_to_uploads(c) for c in CLUB_SCORE_RECAP_CHANNELS)


def gate_passes(target: dict, source: dict, comp: str, title: str, required: list[str]) -> bool:
    """The title gate the pass that would take this clip applies. The matcher's
    curated broadcaster playlists skip the highlight-word allowlist, but the
    alternatives pass's make_accept() refuses a broadcaster (tier 4) clip whose
    title doesn't read as highlights - so for a match only it can still fill, an
    interview or a "GAME IN 25" condensed match in TSN's Copa playlist is no
    "Pending" clip (it never would be taken)."""
    if not title_passes(source["kind"], comp, title, required):
        # Club recaps stating the final score (CLUB_SCORE_RECAP_CHANNELS).
        if not (source["kind"] == "team_channel"
                and source.get("playlist_id") in _RECAP_UPLOADS
                and is_score_recap_title(title, target["fixture"])
                and not any(kw in _normalize(title)
                            for kw in COMP_EXCLUSION_KEYWORDS.get(comp, ()))):
            return False
    if (source["kind"] == "broadcaster_playlist" and target.get("alt_only")
            and not is_highlight_title(title)):
        return False
    return True


def _required_terms(source: dict, comp: str) -> list[str]:
    if source["kind"] == "broadcaster_channel":
        return list(source.get("required_terms") or [])
    if source["kind"] == "competition_channel":
        return list(COMP_CHANNEL_REQUIRED_TERMS.get(comp, ()))
    if source["kind"] == "broadcaster_playlist":
        return list(BROADCASTER_PLAYLIST_REQUIRED_TERMS.get(comp, ()))
    return []


def classify(target: dict, source: dict, item: dict) -> "dict | None":
    """A near-miss record for [item] seen in [source] for [target], or None when
    it isn't one (another match, a preview, too late, already matched...)."""
    fx, comp = target["fixture"], target["comp"]
    title = item.get("title") or ""
    day = _date(fx["date"])
    pub = _date(item.get("published", ""))
    if not title or day is None or pub is None or pub < day or pub > day + timedelta(days=NEAR_MISS_DAYS):
        return None
    if published_before_kickoff(item.get("published", ""), fx.get("kickoff", "")):
        return None
    if is_youth_reserve_title(title) or scoreline_contradicts(title, fx):
        return None
    norm = _normalize(title)
    home_tok = team_tokens(fx["home_team"], fx.get("home_short", ""), fx.get("home_tla", ""))
    away_tok = team_tokens(fx["away_team"], fx.get("away_short", ""), fx.get("away_tla", ""))
    home_hit = any(title_has_token(norm, t) for t in home_tok)
    away_hit = any(title_has_token(norm, t) for t in away_tok)
    if not (home_hit or away_hit):
        return None
    required = _required_terms(source, comp)
    gate_ok = gate_passes(target, source, comp, title, required)
    late_days = (pub - day).days
    in_window = late_days <= source.get("window", VIDEO_WINDOW_DAYS)
    rec = {"key": target["key"], "video_id": item["video_id"], "title": title,
           "published": item.get("published", ""),
           "source": {k: source[k] for k in ("kind", "label", "playlist_id", "window", "required_terms")
                      if k in source}}
    if home_hit and away_hit:
        if gate_ok and in_window:
            return {**rec, "class": "matchable"}
        if gate_ok:
            return {**rec, "class": "date_window", "days_late": late_days}
        if in_window:
            reason = _fail_reason(source["kind"], comp, title, required)
            return {**rec, "class": "title_rule", "reason": reason} if reason else None
        return None
    if not (gate_ok and in_window):
        return None
    if names_other_club(title, fx, comp):
        return None                       # another club's fixture: no alias to learn
    side = "away" if home_hit else "home"
    # The missing side's own channel naming only the opponent, with the real
    # final score: the matcher takes it (search_playlist own_side).
    if (source["kind"] == "team_channel" and source.get("label") == fx[f"{side}_team"]
            and states_final_score(title, fx)):
        return {**rec, "class": "matchable"}
    other = home_tok if side == "away" else away_tok
    alias = propose_alias(title, fx[f"{side}_team"], fx.get(f"{side}_short", ""),
                          fx.get(f"{side}_tla", ""), away_tok if side == "away" else home_tok, other)
    if not alias:
        return None
    return {**rec, "class": "alias", "team": fx[f"{side}_team"], "alias": alias,
            "verified": verify_alias(fx, comp, source, title, item.get("published", ""), side, alias,
                                     home_tok, away_tok, required, title_ok=gate_ok)}


def verify_alias(fx: dict, comp: str, source: dict, title: str, published: str, side: str, alias: str,
                 home_tok: list[str], away_tok: list[str], required: list[str],
                 title_ok: "bool | None" = None) -> dict:
    """Dry run of the matcher's checks for this clip with [alias] added to the
    [side] team's tokens: what the admin shows before approving ("with this
    alias, this clip pairs with Home vs Away"). Region / plays-in is per country,
    from the clip's ``region``."""
    norm = _normalize(title)
    toks = {"home": list(home_tok), "away": list(away_tok)}
    toks[side] = toks[side] + [alias]
    day, pub = _date(fx["date"]), _date(published)
    window = source.get("window", VIDEO_WINDOW_DAYS)
    days_after = (pub - day).days if day and pub else None
    return {
        "pairs_with": f'{fx["home_team"]} vs {fx["away_team"]}',
        "match_date": fx["date"],
        "both_teams": all(any(title_has_token(norm, t) for t in toks[s]) for s in ("home", "away")),
        "title_ok": bool(title_passes(source["kind"], comp, title, required)
                         if title_ok is None else title_ok),
        "days_after": days_after,
        "window": window,
        "in_window": days_after is not None and 0 <= days_after <= window,
        "score_ok": not scoreline_contradicts(title, fx),
        "after_kickoff": not published_before_kickoff(published, fx.get("kickoff", "")),
    }


# ── Scan ──────────────────────────────────────────────────────────────────────


class _Stop(Exception):
    pass


def run(*, client, quota: ScanQuota, now: "datetime | None" = None,
        countries: "list[str] | None" = None, coverage: "dict | None" = None,
        config: "dict | None" = None, previous: "dict | None" = None,
        rejections: "set[str] | None" = None,
        alias_rejections: "dict[str, set[str]] | None" = None,
        root: Path = HIGHLIGHTS_DIR, fixtures_dir: Path = FIXTURES_DIR,
        groups_dir: Path = TOURNAMENT_GROUPS_DIR, probe: bool = True) -> dict:
    """Build the report. Pure apart from the injected client/quota and reading
    repo files; never writes anything."""
    now = now or datetime.now(timezone.utc)
    today = now.strftime("%Y-%m-%d")
    if countries is None:
        countries = [c["code"] for c in load_countries(COUNTRIES_JSON)
                     if c["status"] in ("live", "testing")]
    if coverage is None:
        latest = latest_report_path()
        coverage = (load_json_file(latest) if latest else None) or {}
    config = config if config is not None else apply_discovered_overrides(load_sources())
    previous = previous or {}
    rejections = load_rejections() if rejections is None else rejections
    alias_rejections = load_alias_rejections() if alias_rejections is None else alias_rejections

    targets, cached_ids = collect_targets(countries, coverage, root, fixtures_dir, groups_dir)
    for t in targets:
        t["alt_only"] = alternatives_only(t, now)
    by_key = {t["key"]: t for t in targets}
    stop_reason: "str | None" = None

    def can_spend(reserve: int = 0) -> bool:
        nonlocal stop_reason
        if client is None:
            stop_reason = stop_reason or "no_api_key"
            return False
        if quota.used + 1 + reserve > quota.budget:
            stop_reason = stop_reason or "scan_budget"
            return False
        if not quota.can_spend(1):
            stop_reason = stop_reason or quota.why_not()
            return False
        return True

    # ---- plan the playlists ---------------------------------------------------
    plan: dict[str, dict] = {}
    for t in targets:
        t["pids"] = []
        for s in sources_for(t, config):
            p = plan.setdefault(s["playlist_id"], {"source": s, "targets": []})
            p["targets"].append(t)
            t["pids"].append(s["playlist_id"])

    # Clubs to probe for a channel (decided first, so the scan leaves them units).
    probes = dict(previous.get("probes") or {})
    need: dict[str, list[dict]] = {}
    todo: list[str] = []
    if probe and client is not None:
        tc = config.get("team_channels") or {}
        for t in targets:
            if t["comp"] in SUMMER_TOURNAMENT_COMPS:
                continue                       # national teams: no club channel
            for team in (t["fixture"]["home_team"], t["fixture"]["away_team"]):
                if team and not tc.get(team):
                    need.setdefault(team, []).append(t)
        recheck = timedelta(days=PROBE_RECHECK_DAYS)
        todo = [team for team in sorted(need, key=lambda x: (-len(need[x]), x))
                if not ((when := _parse_iso((probes.get(team) or {}).get("checked")))
                        and now - when < recheck)][:PROBE_TEAMS]
    probe_reserve = min(PROBE_UNITS, len(todo) * (PROBE_HANDLES_PER_TEAM + PROBE_PAGES))
    last_scanned = (previous.get("sources_scanned") or {})
    order = sorted(plan.items(), key=lambda kv: (last_scanned.get(kv[0], ""), -len(kv[1]["targets"]), kv[0]))

    page_cache: dict[tuple[str, str], dict] = {}
    scanned: dict[str, str] = {}
    unreachable: list[dict] = []
    near: list[dict] = []

    def fetch(pid: str, token: str, reserve: int) -> "dict | None":
        nonlocal stop_reason
        if (pid, token) in page_cache:
            return page_cache[(pid, token)]
        if not can_spend(reserve):
            raise _Stop()
        try:
            page = client.playlist_page(pid, token)
        except QuotaCapReached:
            stop_reason = "youtube_403"
            raise _Stop()
        if page.get("http") is not None:
            quota.increment(DAILY_CEILING, method="playlistItems.list")
        page_cache[(pid, token)] = page
        return page

    def scan(pid: str, source: dict, tlist: list[dict], reserve: int,
             max_pages: int = MAX_YT_PAGES) -> None:
        oldest_needed = min(_date(t["fixture"]["date"]) for t in tlist) - UPLOADS_EARLY_STOP_MARGIN
        newest_first = pid.startswith("UU")
        token, pages = "", 0
        items: list[dict] = []
        while pages < max_pages:
            page = fetch(pid, token, reserve)
            pages += 1
            if page["status"] != "ok":
                unreachable.append({"playlist_id": pid, "label": source["label"],
                                    "status": page["status"], "http": page.get("http")})
                break
            items.extend(page["items"])
            dates = [d for d in (_date(i.get("published", "")) for i in page["items"]) if d]
            token = page.get("next") or ""
            if not token or (newest_first and dates and min(dates) < oldest_needed):
                break
        scanned[pid] = today
        for t in tlist:
            have = set(t["have"]) | cached_ids
            for it in items:
                if it["video_id"] in have:
                    continue
                rec = classify(t, source, it)
                if rec:
                    near.append({**rec, "seen": today})

    try:
        for pid, p in order:
            scan(pid, p["source"], p["targets"], DETAILS_RESERVE + probe_reserve)
    except _Stop:
        pass

    # ---- channel probes ---------------------------------------------------------
    channel_found: list[dict] = []
    if todo:
        start = quota.used
        try:
            for team in todo:
                tried: list[str] = []
                hit = None
                for handle in handle_guesses(team):
                    if quota.used - start >= PROBE_UNITS or not can_spend(DETAILS_RESERVE):
                        raise _Stop()
                    tried.append(handle)
                    try:
                        found = client.channel_for_handle(handle)
                    except QuotaCapReached:
                        stop_reason = "youtube_403"
                        raise _Stop()
                    quota.increment(DAILY_CEILING, method="channels.list")
                    if found and found.get("channel_id") and channel_names_team(found["title"], team):
                        hit = found
                        break
                probes[team] = {"checked": _stamp(now), "handles": tried,
                                "found": hit["channel_id"] if hit else None}
                if not hit:
                    continue
                src = {"kind": "team_channel", "label": team,
                       "playlist_id": channel_to_uploads(hit["channel_id"]),
                       "window": max(club_uploads_window(t["comp"]) for t in need[team])}
                before = len(near)
                scan(src["playlist_id"], src, need[team], DETAILS_RESERVE, PROBE_PAGES)
                for rec in near[before:]:
                    rec["probe"] = {"team": team, **hit}
                channel_found.append({"team": team, **hit,
                                      "competitions": sorted({t["comp"] for t in need[team]})})
        except _Stop:
            pass

    # ---- carry forward + re-classify ------------------------------------------
    cutoff = now - timedelta(days=CARRY_DAYS)
    fresh_ids = {(r["key"], r["video_id"]) for r in near}
    for old in previous.get("near_misses") or []:
        pid = (old.get("source") or {}).get("playlist_id")
        if pid in scanned or (old["key"], old["video_id"]) in fresh_ids or old["key"] not in by_key:
            continue
        seen = _date(old.get("seen", ""))
        if seen is None or seen < cutoff or old["video_id"] in cached_ids                 or old["video_id"] in by_key[old["key"]]["have"]:
            continue
        rec = classify(by_key[old["key"]], old["source"], old)
        if rec:
            near.append({**rec, "seen": old["seen"],
                         **({"region": old["region"]} if "region" in old else {}),
                         **({"quality": old["quality"]} if "quality" in old else {}),
                         **({"probe": old["probe"]} if "probe" in old else {})})
            fresh_ids.add((rec["key"], rec["video_id"]))

    # ---- regions (videos.list) -------------------------------------------------
    todo_ids = sorted({r["video_id"] for r in near if "region" not in r})
    details: dict[str, dict] = {}
    for i in range(0, len(todo_ids), 50):
        if not can_spend():
            break
        try:
            details.update(client.video_details(todo_ids[i:i + 50], quota, DAILY_CEILING))
        except QuotaCapReached:
            stop_reason = "youtube_403"
            break
    for r in near:
        d = details.get(r["video_id"])
        if d is None:
            continue
        r["region"] = compact_region(d.get("region_restriction"))
        comp = by_key[r["key"]]["comp"]
        r["quality"] = ("short" if d["duration_seconds"] < MIN_VIDEO_DURATION_SECONDS
                        else "long" if d["duration_seconds"] > max_video_duration(comp)
                        else "portrait" if d["is_portrait"] else "ok")

    looked = set(scanned) | {pid for pid, day in last_scanned.items()
                             if (d := _date(day)) and d >= cutoff}
    report = build_report(targets, near, countries, rejections, alias_rejections, channel_found,
                          config, looked)
    return {
        "schema_version": 1,
        "generated_at": _stamp(now),
        "countries": countries,
        "budget": quota.budget,
        "units_used": quota.used,
        "partial": stop_reason is not None,
        "stop_reason": stop_reason,
        **report,
        "sources_planned": len(plan),
        "sources_scanned": {**{k: v for k, v in last_scanned.items() if k in plan}, **scanned},
        "unreachable": unreachable,
        "probes": probes,
        "near_misses": sorted(near, key=lambda r: (r["key"], r["video_id"])),
    }


# Letters NFKD can't decompose, so _normalize keeps them ("Białystok",
# "Lillestrøm"). YouTube handles are ASCII, so a guess keeping them can never
# exist: spell them out the way clubs do in their handles.
_HANDLE_TRANSLIT = str.maketrans({
    "ł": "l", "ø": "o", "đ": "d", "ð": "d", "ħ": "h", "ı": "i", "ŀ": "l",
    "ß": "ss", "æ": "ae", "œ": "oe", "þ": "th",
})


def handle_guesses(team: str) -> list[str]:
    """Up to PROBE_HANDLES_PER_TEAM @handle guesses for a club's name, ASCII
    only (accents dropped, ł/ø/ß... transliterated, other letters skipped)."""
    ascii_name = _normalize(team).translate(_HANDLE_TRANSLIT).encode("ascii", "ignore").decode()
    words = _WORD_RE.findall(ascii_name)
    core = [w for w in words if w not in _LEADING_ORG_ABBREVS and not w.isdigit()]
    out = []
    for g in ("".join(core), "".join(core) + "fc", "".join(words), (core[0] if core else "") + "official"):
        if len(g) >= 4 and g not in out:
            out.append(g)
    return ["@" + g for g in out[:PROBE_HANDLES_PER_TEAM]]


def channel_names_team(channel_title: str, team: str) -> bool:
    """The channel's title shares a distinctive word with the club's name."""
    words = set(_WORD_RE.findall(_normalize(channel_title)))
    return bool(words & _team_words(team))


# ── Proposals ─────────────────────────────────────────────────────────────────


def _plays(r: dict, cc: str) -> "bool | None":
    if "region" not in r:
        return None
    return region_is_playable_in(r["region"] or None, cc)


def build_report(targets: list[dict], near: list[dict], countries: list[str],
                 rejections: set[str], alias_rejections: dict[str, set[str]],
                 channel_found: list[dict], config: dict,
                 looked: "set[str] | None" = None) -> dict:
    by_key = {t["key"]: t for t in targets}
    proposals: dict[str, dict] = {}
    current_channels = config.get("team_channels") or {}

    def add(pid: str, base: dict, r: dict) -> None:
        if pid in rejections:
            return
        p = proposals.setdefault(pid, {"id": pid, **base, "matches": {}, "evidence": []})
        t = by_key[r["key"]]
        m = p["matches"].setdefault(r["key"], {
            "key": r["key"], "competition": t["comp"], "date": t["fixture"]["date"],
            "home": t["fixture"]["home_team"], "away": t["fixture"]["away_team"],
            "uncovered": t["countries"], "recovers": []})
        for cc in t["countries"]:
            if _plays(r, cc) and cc not in m["recovers"]:
                m["recovers"].append(cc)
        if all(e["video_id"] != r["video_id"] for e in p["evidence"]):
            p["evidence"].append({"video_id": r["video_id"], "title": r["title"],
                                  "published": r["published"][:10], "key": r["key"],
                                  "source": r["source"]["label"], "source_kind": r["source"]["kind"],
                                  "playlist_id": r["source"]["playlist_id"],
                                  "region": r.get("region"),
                                  **({"verified": r["verified"]} if r.get("verified") else {})})

    pending: dict[str, set] = {}
    blocked: dict[str, set] = {}
    for r in near:
        if r.get("quality") not in (None, "ok"):
            continue
        t = by_key[r["key"]]
        if r.get("probe"):
            pr = r["probe"]
            if current_channels.get(pr["team"]):
                continue                        # configured since
            if r["class"] in ("matchable", "alias", "title_rule"):
                add(f"channel:{pr['team']}:{pr['channel_id']}", {
                    "kind": "channel", "team": pr["team"], "competition": t["comp"],
                    "channel_id": pr["channel_id"], "channel_title": pr.get("title"),
                    "handle": pr.get("handle"), "subscribers": pr.get("subscribers"),
                    "summary": f"Add {pr['team']}'s channel {pr.get('title')} ({pr.get('handle')})",
                }, r)
            continue
        cls = r["class"]
        if cls == "alias":
            if r["alias"] in alias_rejections.get(r["team"], set()):
                continue
            add(f"alias:{r['team']}:{r['alias']}", {
                "kind": "alias", "team": r["team"], "alias": r["alias"], "competition": t["comp"],
                "current_tokens": team_tokens(r["team"], "", ""),
                "summary": f"Add title alias \"{r['alias']}\" for {r['team']}",
            }, r)
        elif cls == "title_rule":
            reason = r["reason"]
            kind, _, term = reason.partition(":")
            if kind == "blocked":
                pid = f"title:blocked:{term}"
                summ = f"Blocklist term \"{term}\" refuses highlights"
                hint = "Narrow or drop this TITLE_BLOCKLIST entry (scripts/highlights_common.py), then bump TITLE_RULES_VERSION."
            elif kind == "required":
                pid = f"title:required:{t['comp']}:{r['source']['label']}"
                summ = f"{r['source']['label']} highlights lack the required term ({term.replace('|', ', ')})"
                hint = "Widen the source's required terms (COMP_CHANNEL / BROADCASTER_PLAYLIST_REQUIRED_TERMS or broadcasterChannels requiredTerms)."
            elif term:
                pid = f"title:allowlist:{term}"
                summ = f"Allowlist misses \"{term}\" (looks like a misspelt highlight word)"
                hint = "Add this spelling to TITLE_ALLOWLIST (scripts/highlights_common.py), then bump TITLE_RULES_VERSION."
            else:
                pid = f"title:allowlist:{r['source']['playlist_id']}"
                summ = f"{r['source']['label']} titles carry no allowlist word"
                hint = "Review the titles: add a TITLE_ALLOWLIST term or a per-competition COMP_CHANNEL_TITLE_TERMS entry."
            add(pid, {"kind": "title_rule", "rule": reason, "competition": t["comp"],
                      "summary": summ, "hint": hint}, r)
        elif cls == "date_window":
            p = r["source"]["playlist_id"]
            add(f"window:{p}", {"kind": "date_window", "competition": t["comp"],
                                "source": r["source"]["label"], "playlist_id": p,
                                "window_days": r["source"]["window"],
                                "summary": f"{r['source']['label']} adds highlights after its "
                                           f"{r['source']['window']}-day window",
                                "hint": "Clips are added late: consider a longer window for this source."}, r)
            pr = proposals.get(f"window:{p}")
            if pr is not None:
                pr["max_days_late"] = max(pr.get("max_days_late", 0), r.get("days_late", 0))
        elif cls == "matchable":
            for cc in t["countries"]:
                ok = _plays(r, cc)
                if ok:
                    pending.setdefault(cc, set()).add(r["key"])
                elif ok is False:
                    blocked.setdefault(cc, set()).add(r["key"])

    out = []
    for p in proposals.values():
        matches = sorted(p["matches"].values(), key=lambda m: (m["date"], m["key"]), reverse=True)
        rec: dict[str, int] = {}
        for m in matches:
            for cc in m["recovers"]:
                rec[cc] = rec.get(cc, 0) + 1
        p["matches"] = matches
        p["recovers"] = {cc: rec[cc] for cc in countries if cc in rec}
        p["recovers_total"] = sum(1 for m in matches if m["recovers"])
        p["evidence"] = p["evidence"][:EVIDENCE_PER_PROPOSAL]
        out.append(p)
    kind_rank = {"alias": 0, "channel": 1, "title_rule": 2, "date_window": 3}
    out.sort(key=lambda p: (-p["recovers_total"], -len(p["matches"]), kind_rank[p["kind"]], p["id"]))

    # Per competition x country: where the gaps stand.
    recoverable: dict[tuple, set] = {}
    for p in out:
        for m in p["matches"]:
            for cc in m["recovers"]:
                recoverable.setdefault((m["competition"], cc), set()).add(m["key"])
    seen_keys = {r["key"] for r in near}
    rows = []
    for comp in sorted({t["comp"] for t in targets}):
        for cc in countries:
            keys = {t["key"] for t in targets if t["comp"] == comp and cc in t["countries"]}
            if not keys:
                continue
            rec = recoverable.get((comp, cc), set()) & keys
            pend = pending.get(cc, set()) & keys - rec
            blk = blocked.get(cc, set()) & keys - rec - pend
            unscanned = {k for k in keys - seen_keys
                         if looked is not None and any(p not in looked for p in by_key[k].get("pids", []))}
            rows.append({"competition": comp, "country": cc, "uncovered": len(keys),
                         "recoverable": len(rec), "pending": len(pend), "region_blocked": len(blk),
                         "no_candidate": len(keys - seen_keys - unscanned),
                         "not_scanned": len(unscanned)})
    return {"targets": len(targets), "proposals": out, "gaps": rows,
            "channels_found": channel_found}


# ── CLI ───────────────────────────────────────────────────────────────────────


def main(argv: "list[str] | None" = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--budget", type=int, default=int(os.environ.get("GAP_BUDGET") or BUDGET_UNITS))
    ap.add_argument("--no-probe", action="store_true", help="skip channels.list handle probes")
    ap.add_argument("--out", type=Path, default=OUT_PATH)
    args = ap.parse_args(argv)

    key = os.environ.get("YOUTUBE_API_KEY")
    client = YouTubeClient(key) if key else None
    tracker = QuotaTracker(job=QUOTA_JOB)
    log.info(tracker.summary())
    quota = ScanQuota(tracker, args.budget, DAILY_CEILING)
    report = run(client=client, quota=quota, previous=load_json_file(args.out) or {},
                 probe=not args.no_probe)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    write_json_atomic(args.out, report)
    log.info(f"Gap finder: {report['targets']} uncovered match(es), {len(report['proposals'])} "
             f"proposal(s), {report['units_used']}/{report['budget']} units"
             + (f", partial ({report['stop_reason']})" if report["partial"] else ""))
    log.info(tracker.summary())
    for p in report["proposals"][:15]:
        log.info(f"  [{p['kind']}] {p['summary']} - recovers {p['recovers_total']} match(es) {p['recovers']}")
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write(f"## Gap finder\n\n{report['targets']} uncovered matches, "
                    f"{len(report['proposals'])} proposals, {report['units_used']} units"
                    f"{' (partial: ' + str(report['stop_reason']) + ')' if report['partial'] else ''}.\n\n")
            for p in report["proposals"][:30]:
                f.write(f"- **{p['kind']}** {p['summary']} - recovers {p['recovers_total']} {p['recovers']}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
