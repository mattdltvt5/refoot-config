#!/usr/bin/env python3
"""Rebuild tournament-groups/{slug}.json for football-data.org tournaments.

Owns the FULL tournament cache for the FD-sourced tournaments (Euro Cup, World
Cup, Champions League): standings, knockout `matches`, and group-stage /
UCL-UEL league-phase `groupMatches` — plus the matched YouTube `video_id` graft.

Cadence: runs every ~4 hours inside fetch-highlights.yml (the single tournament
-cache refresher), immediately after fetch_highlights.py writes highlights/.
This keeps knockout SCORES and STATUS fresh on the ~4-hour cadence instead of
the old weekly roster cron — a game that finishes now populates its score
within one highlights cycle rather than up to a week later.

Verbatim FD passthrough: knockout match objects are written unchanged
(`{**m, "video_id": ...}`) so the exact score.fullTime / status / stage shape
the Flutter app already parses is preserved.  Scores are never transformed —
an unplayed (TIMED) game keeps its null score, a finished game keeps its real
one, including penalty-shootout / extra-time cases.

API isolation:
    football-data.org ONLY.  This script makes NO API-Sports calls.  Copa
    América's scores are owned by scripts/sync_copa_tournament.py (weekly,
    API-Sports) — this script only GRAFTS video_ids into copa-america.json
    from the local highlights cache (a local read, no API call) and never
    rewrites Copa's scores or forces FD fields onto its schema.

FD quota: 2 calls per tournament (standings + matches) × 3 tournaments = 6
    calls/run, throttled at FD_SLEEP_SECONDS between requests to respect the
    free-tier 10 req/min limit.  These are the same calls the weekly roster job
    used to make; they add no YouTube or API-Sports quota.
"""

import json
import os
import pathlib
import sys
import time
import urllib.error
from datetime import datetime, timedelta, timezone

from highlights_common import (
    FD_SLEEP_SECONDS, JOB_TOURNAMENT_GROUPS, SUMMER_TOURNAMENT_COMPS,
    season_for_competition, video_options, COMPETITION_SLUG_MAP,
)
from season_paths import tournament_groups_path, tournament_season
from fixture_providers import (
    CAP_TOURNAMENT_GROUPS, coerce_stale_live_to_finished, iter_job_providers,
    preserve_finished, sanitize_status, normalize_status, stamp_all,
)
from highlights_common import PROVIDER_FOOTBALLDATA


def _status_normalized(m):
    """status_normalized for a provider match: the provider's own value when it
    set one (TheSportsDB reads its strStatus), else football-data's raw status
    - always before sanitize_status runs."""
    if "status_normalized" in m:
        return m["status_normalized"]
    return normalize_status(PROVIDER_FOOTBALLDATA, m.get("status", ""))

# The tournaments whose full cache this script rebuilds are COMPETITION_CONFIG's
# "tournament_groups" job (highlights_common), each fetched through its provider's
# get_tournament_groups(). Copa América is not in that job: it is an API-Sports
# competition owned by scripts/sync_copa_tournament.py. Adding a tournament is a
# config entry (kept generic — no WC-only special-casing).

# Stage values football-data.org uses for knockout rounds. LAST_32 is included
# so Round-of-32 fixtures (48-team World Cup) flow through like any other round.
KNOCKOUT_STAGES = {
    "LAST_32", "LAST_16", "QUARTER_FINALS", "SEMI_FINALS", "THIRD_PLACE", "FINAL",
}

# Reverse of COMPETITION_SLUG_MAP — used in graft_video_ids() to resolve
# a tournament-groups slug back to a competition name for season lookup.
_SLUG_TO_COMP_NAME: dict = {v: k for k, v in COMPETITION_SLUG_MAP.items()}

# ── National-team crest normalization (padded-PNG → edge-to-edge flag SVG) ──────
#
# football-data.org serves some national-team crests as 200×200 .png files with
# the flag letterboxed and transparent top/bottom padding; BoxFit.cover then
# renders those bands as white stripes in the app. The fix is at the DATA layer:
# for NATIONAL-team tournaments only, swap a padded .png crest for an edge-to-edge
# flag-CDN SVG by ISO-3166 alpha-2 code. Already-.svg crests are left untouched,
# and any unmapped .png keeps its existing crest (never a broken/empty URL) and is
# reported so its country code can be added here. Club crests (UCL) are NEVER
# touched. This is a single uniform code path — no per-team hardcoding.
NATIONAL_TOURNAMENT_SLUGS = {"world-cup", "euro-cup"}

FLAG_CDN = "https://flagcdn.com/{iso2}.svg"

# football-data team name → ISO-3166 alpha-2. Extend as future tournaments add
# national teams whose FD crest is a padded .png.
_COUNTRY_ISO2 = {
    "Argentina":   "ar",
    "Jordan":      "jo",
    "Uzbekistan":  "uz",
    "South Korea": "kr",
}

# National teams with a padded .png crest but no ISO2 mapping — reported after a
# run so they can be added to _COUNTRY_ISO2 (their crest is left unchanged).
_unmapped_png_crests: set = set()


def normalize_national_crest(name: str, crest: str) -> str:
    """Return an edge-to-edge flag-CDN SVG for a national team whose crest is a
    padded football-data .png; otherwise return the crest unchanged.

    Only rewrites .png crests (the padded case). Already-.svg crests, empty
    crests, and teams missing from _COUNTRY_ISO2 are returned as-is; unmapped
    .png teams are recorded in _unmapped_png_crests for later mapping. Never
    emits an empty/broken URL.
    """
    c = (crest or "").strip()
    if not c.lower().endswith(".png"):
        return crest  # already edge-to-edge (.svg) or empty — leave untouched
    iso2 = _COUNTRY_ISO2.get((name or "").strip())
    if not iso2:
        _unmapped_png_crests.add((name or "").strip())
        return crest  # keep the existing FD crest; never break a crest
    return FLAG_CDN.format(iso2=iso2)


def _identity_crest(name: str, crest: str) -> str:
    return crest


# ── Providers (the raw fetches live in fixture_providers) ───────────────────────


def tournament_providers(api_key):
    """(comp_name, comp_cfg, provider) for every competition in the
    tournament_groups job whose provider can supply tournament groups; the others
    are skipped with one line (never an error)."""
    return list(iter_job_providers(
        JOB_TOURNAMENT_GROUPS, CAP_TOURNAMENT_GROUPS, {"fd_key": api_key},
        report=lambda line: print(line, file=sys.stderr)))


# ── Cache construction (pure functions) ────────────────────────────────────────


def build_group_matches(matches_payload, normalize_crest=_identity_crest):
    """Re-project group-stage fixtures into the `groupMatches` array shape.

    Group matches are those with a non-null "group" field that are NOT in a
    knockout stage.  Score is copied faithfully via score.fullTime and the FD
    status is carried through unchanged (a TIMED group game stays null).

    UCL/UEL "league phase" (Swiss-model) games carry NO FD group (group=None)
    and stage=="LEAGUE_STAGE".  They are projected here under a synthetic
    "LEAGUE_PHASE" group so they get a match_id + utcDate and flow into the Home
    date index and the matchday-keyed video_id graft — without them the whole
    UCL league phase was dropped (neither knockout nor group).  Other group=None
    fixtures (qualifying rounds) are still skipped.

    ``normalize_crest(name, crest) -> crest`` rewrites national-team padded-PNG
    crests to flag-CDN SVGs (identity for club tournaments).
    """
    group_matches = []
    for m in matches_payload.get("matches", []):
        if m.get("stage") in KNOCKOUT_STAGES:
            continue
        raw_group = m.get("group")
        if raw_group:
            group_key = raw_group.upper().replace(" ", "_")  # "Group A" → "GROUP_A"
        elif m.get("stage") == "LEAGUE_STAGE":
            group_key = "LEAGUE_PHASE"  # Swiss league phase: no FD group
        else:
            continue  # qualifying / no group → skip
        matchday = m.get("matchday")
        if not matchday:
            continue
        ht    = m.get("homeTeam", {}) or {}
        at    = m.get("awayTeam", {}) or {}
        score = m.get("score", {}) or {}
        ft    = score.get("fullTime", {}) or {}
        normalized = _status_normalized(m)
        status, ft = sanitize_status(m.get("status", ""), ft, m.get("id"))
        group_matches.append({
            "match_id":    m.get("id"),
            # utcDate is present on every FD /matches object (knockout siblings carry
            # it verbatim); copy it here so group games get a date and appear on the
            # date-driven Home feed. Null-safe: an unscheduled fixture with no date
            # yields None, which normalize_match treats as "don't place on Home".
            "utcDate":     m.get("utcDate"),
            "group":       group_key,
            "matchday":    matchday,
            "sourceRound": f"Matchday {matchday}",
            "homeTeam": {
                "id":    ht.get("id"),
                "name":  ht.get("name", ""),
                "tla":   ht.get("tla", ""),
                "crest": normalize_crest(ht.get("name", ""), ht.get("crest", "")),
            },
            "awayTeam": {
                "id":    at.get("id"),
                "name":  at.get("name", ""),
                "tla":   at.get("tla", ""),
                "crest": normalize_crest(at.get("name", ""), at.get("crest", "")),
            },
            "score": {
                "fullTime": {"home": ft.get("home"), "away": ft.get("away")},
            },
            "status": status,
            "status_normalized": normalized,
            # football-data.org's own "last changed" time: the merge never
            # replaces a record with an older copy of it.
            "lastUpdated": m.get("lastUpdated"),
        })
    return group_matches


def season_of(matches_payload):
    """Start year of the season a football-data /matches payload covers.

    FD echoes it in ``filters.season``; otherwise read it off the first match's
    ``season.startDate`` (e.g. "2025-09-16" → 2025). None when neither exists.
    """
    raw = (matches_payload.get("filters") or {}).get("season")
    if raw is None:
        for m in matches_payload.get("matches", []):
            start = (m.get("season") or {}).get("startDate") or ""
            if len(start) >= 4:
                raw = start[:4]
                break
    try:
        return int(raw) if raw is not None else None
    except (TypeError, ValueError):
        return None


def build_tournament_data(slug, standings_payload, matches_payload,
                          existing_video_ids=None):
    """Build the full tournament-groups dict for one competition.

    Knockout `matches` are a VERBATIM FD passthrough: every FD match object is
    spread unchanged and only a video_id field is grafted on top, so
    score.fullTime, score.duration, score.winner, and top-level status keep the
    exact shape the Flutter app parses.  No score is transformed.
    """
    existing_video_ids = existing_video_ids or {}
    # National-team tournaments (WC/Euro) get padded-PNG → flag-SVG crest
    # normalization; club tournaments (UCL) keep FD crests verbatim.
    is_national = slug in NATIONAL_TOURNAMENT_SLUGS
    ncrest = normalize_national_crest if is_national else _identity_crest

    def _knockout(m):
        base = {**m, "video_id": existing_video_ids.get(m.get("id")),
                "status_normalized": _status_normalized(m)}
        # The passthrough stays verbatim except an unreadable status (see
        # fixture_providers.FD_STATUSES), which can't carry a result.
        score = base.get("score") or {}
        status, ft = sanitize_status(base.get("status", ""), score.get("fullTime") or {},
                                     base.get("id"))
        if status != base.get("status"):
            base["status"] = status
            base["score"] = {**score, "fullTime": ft}
        if not is_national:
            return base
        for side in ("homeTeam", "awayTeam"):
            t = base.get(side)
            if isinstance(t, dict):
                base[side] = {**t, "crest": ncrest(t.get("name", ""), t.get("crest", ""))}
        return base

    def _standings():
        rows = [s for s in standings_payload.get("standings", [])
                if s.get("type") == "TOTAL"]
        if not is_national:
            return rows
        out = []
        for s in rows:
            table = []
            for row in s.get("table", []) or []:
                tm = row.get("team")
                if isinstance(tm, dict):
                    row = {**row, "team": {**tm,
                            "crest": ncrest(tm.get("name", ""), tm.get("crest", ""))}}
                table.append(row)
            out.append({**s, "table": table})
        return out

    data = {
        "generated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "slug": slug,
        "standings": _standings(),
        "matches": [
            _knockout(m)
            for m in matches_payload.get("matches", [])
            if m.get("stage") in KNOCKOUT_STAGES
        ],
        "groupMatches": [
            {**gm, "video_id": existing_video_ids.get(gm.get("match_id"))}
            for gm in build_group_matches(matches_payload, normalize_crest=ncrest)
        ],
    }
    season = season_of(matches_payload)
    if season is not None:
        data["season"] = season  # drives the per-season archive (archive_season)
    return data


def read_existing_video_ids(path):
    """Return {match_id: video_id} for already-resolved video_ids on disk.

    Preserving these across a rebuild means the frequent tournament refresh
    never wipes a matched highlight link even before the graft step re-runs.
    """
    result = {}
    p = pathlib.Path(path)
    if not p.exists():
        return result
    try:
        prev = json.loads(p.read_text(encoding="utf-8"))
        for m in prev.get("matches", []):
            if m.get("video_id") is not None:
                result[m.get("id")] = m["video_id"]
        for gm in prev.get("groupMatches", []):
            if gm.get("video_id") is not None and gm.get("match_id") is not None:
                result[gm.get("match_id")] = gm["video_id"]
    except Exception:
        pass
    return result


def read_existing(path):
    """The tournament file already on disk, or {} when missing/unreadable."""
    p = pathlib.Path(path)
    if not p.exists():
        return {}
    try:
        return json.loads(p.read_text(encoding="utf-8")) or {}
    except Exception:
        return {}


# A summer tournament whose cached edition has been over this long is left
# alone until its next edition (see edition_complete).
EDITION_DONE_AFTER = timedelta(days=30)


def edition_complete(comp_name, existing, now=None):
    """The year of a summer tournament's cached edition when that edition is
    over and is still the current one, else None.

    Over = every cached match is FINISHED and the last kickoff is more than
    EDITION_DONE_AFTER ago. Current = that kickoff's year equals
    season_for_competition(comp_name), the edition the pipeline is on. Such a
    file can no longer change, and football-data answers its requests 404
    (Euro) or 429 (they arrive right after the fixtures burst), so refreshing it
    only spends the 10 req/min budget the Champions League needs. When
    season_for_competition moves to the next edition the years differ and the
    refresh resumes. Season competitions (Champions League) are never skipped.
    """
    if comp_name not in SUMMER_TOURNAMENT_COMPS or not existing:
        return None
    matches = (existing.get("groupMatches") or []) + (existing.get("matches") or [])
    if not matches or any(m.get("status") != "FINISHED" for m in matches):
        return None
    kickoffs = []
    for m in matches:
        try:
            kickoffs.append(datetime.fromisoformat(
                (m.get("utcDate") or "").replace("Z", "+00:00")))
        except ValueError:
            return None
    last = max(kickoffs)
    now = now or datetime.now(timezone.utc)
    if now - last <= EDITION_DONE_AFTER:
        return None
    if last.year != season_for_competition(comp_name, now):
        return None
    return last.year


def finalize_stale_live(data, now=None):
    """Mark FINISHED any scored match still IN_PLAY/PAUSED 4 h after kickoff.

    football-data.org sometimes never advances a played match to FINISHED; the
    league fixtures already finalize those (coerce_stale_live_to_finished), and
    tournaments now do too, for knockout `matches` and `groupMatches`. Returns
    how many records were finalized.
    """
    n = 0
    for key in ("matches", "groupMatches"):
        before = data.get(key, [])
        after = coerce_stale_live_to_finished(before, now)
        n += sum(a is not b for a, b in zip(after, before))
        data[key] = after
    return n


def write_tournament(slug, data, out_dir="."):
    """Write tournament-groups/{slug}.json atomically and return the path."""
    os.makedirs(os.path.join(out_dir, "tournament-groups"), exist_ok=True)
    path = os.path.join(out_dir, "tournament-groups", f"{slug}.json")
    tmp  = path + ".tmp"
    # The merge / stale-live finalizer may have changed a status since the
    # build: keep status_normalized in step with it.
    for key in ("matches", "groupMatches"):
        stamp_all(data.get(key), PROVIDER_FOOTBALLDATA)
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")
    os.replace(tmp, path)
    return path


# ── video_id graft (from the local highlights cache — no API calls) ────────────


def _stage_stem(stage, matchday):
    """Map an FD knockout stage (+ leg matchday) to a highlights file stem."""
    fixed = {"LAST_32": "round-of-32", "THIRD_PLACE": "third-place", "FINAL": "final"}
    if stage in fixed:
        return fixed[stage]
    legged = {"LAST_16": "round-of-16", "QUARTER_FINALS": "quarter-final",
              "SEMI_FINALS": "semi-final"}
    if stage in legged:
        base = legged[stage]
        if matchday in (1, 2):
            return f"{base}-leg-{matchday}"
        return base
    return None


def _read_videos_from_stem(slug, stem, match_id, season, out_dir="."):
    """Return the match's videos (dicts with video_id, region, ...) in
    highlights/{slug}/{season}/{stem}.json, [] when the match is listed with no
    videos (e.g. a guard removed them), or None when the file or match isn't there."""
    if match_id is None:
        return None
    p = pathlib.Path(out_dir) / "highlights" / slug / str(season) / f"{stem}.json"
    if not p.exists():
        return None
    try:
        data  = json.loads(p.read_text(encoding="utf-8"))
        items = data if isinstance(data, list) else data.get("matches", [])
        for e in items:
            if e.get("match_id") == match_id:
                return [v for v in e.get("videos") or [] if v.get("video_id")]
    except Exception:
        pass
    return None


def _graft(m, vids):
    """Set m["video_id"] (and m["video_options"]) from the highlights cache.

    ``vids`` holds the cache's video dicts (bare id strings are accepted too).
    A match listed there with no videos is cleared, so a removed video doesn't
    linger here and on Home. ``video_options`` lists every candidate's region
    when one is geo-locked, so the app can pick one that plays in the viewer's
    country; it is absent otherwise. Returns True when m changed."""
    if vids is None:
        return False
    vids = [{"video_id": v} if isinstance(v, str) else v for v in vids]
    vid = vids[0]["video_id"] if vids else None
    opts = video_options(vids)
    changed = False
    if vid != m.get("video_id"):
        m["video_id"] = vid
        changed = True
    if opts != m.get("video_options"):
        if opts is None:
            m.pop("video_options", None)
        else:
            m["video_options"] = opts
        changed = True
    return changed


def _lookup_video_ids(slug, stage, matchday, match_id, season, out_dir="."):
    """A knockout match's video_ids in highlights/ (see _read_videos_from_stem)."""
    stem = _stage_stem(stage, matchday)
    if not stem:
        return None
    return _read_videos_from_stem(slug, stem, match_id, season, out_dir)


def _lookup_group_video_ids(slug, matchday, match_id, season, out_dir="."):
    """A group match's video_ids in highlights/ (see _read_videos_from_stem)."""
    if matchday is None:
        return None
    return _read_videos_from_stem(slug, f"matchday-{matchday}", match_id, season, out_dir)


def graft_video_ids(out_dir="."):
    """Graft matched video_ids into EVERY tournament-groups/*.json.

    Generic across all slugs — including copa-america, whose scores come from
    its own scheduled API-Sports job but whose video_ids are refreshed here.
    Reads only local files (highlights/), makes no API calls.
    Grafts both knockout matches (matches[]) and group-stage matches (groupMatches[]).
    """
    tg_dir = pathlib.Path(out_dir) / "tournament-groups"
    if not tg_dir.exists():
        print("No tournament-groups/ directory — nothing to graft.")
        return
    for tg_path in sorted(tg_dir.glob("*.json")):
        slug = tg_path.stem
        comp_name = _SLUG_TO_COMP_NAME.get(slug)
        if comp_name is None:
            print(f"  {slug}: unknown slug — skipping video_id graft", file=sys.stderr)
            continue
        season = season_for_competition(comp_name)
        try:
            tg = json.loads(tg_path.read_text(encoding="utf-8"))
        except Exception as e:
            print(f"  {slug}: parse error — {e}", file=sys.stderr)
            continue

        changed = False
        for m in tg.get("matches", []):
            if m.get("stage") not in KNOCKOUT_STAGES:
                continue
            vids = _lookup_video_ids(
                slug, m.get("stage"), m.get("matchday"), m.get("id"), season, out_dir
            )
            changed |= _graft(m, vids)

        for gm in tg.get("groupMatches", []):
            vids = _lookup_group_video_ids(
                slug, gm.get("matchday"), gm.get("match_id"), season, out_dir
            )
            changed |= _graft(gm, vids)

        if changed:
            tg_path.write_text(
                json.dumps(tg, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
            print(f"✓ {slug}: updated tournament-groups video IDs")
        else:
            print(f"  {slug}: no new video IDs")


# ── Per-season archive ─────────────────────────────────────────────────────────


def archive_season(slug, out_dir="."):
    """Copy tournament-groups/{slug}.json to tournament-groups/{slug}/{season}.json.

    The per-season path is the file's new home (season_paths); {slug}.json stays
    written with exactly the content it always had (DEPRECATED - the app still
    reads it for the current season). The season key is the payload's own
    ``season`` (UCL/UEL: league season), else the tournament year read off its
    kickoffs (World Cup/Euro: season_paths.tournament_season).

    {slug}.json always holds the CURRENT season, so a season rollover used to
    overwrite the previous one (UCL 2025/26 knockouts were lost that way on
    2026-08-29). Archiving every run keeps each season's last state; once FD
    moves on, that season's archive simply stops changing and the app reads it
    for past seasons. Returns the archive path, or None when nothing changed.

    The copy is EXACT, generated_at included: the app's 7-day freshness gate
    reads generated_at on the current season's file, so a copy that kept an
    older stamp (skipping timestamp-only rewrites, as this did at first) would
    read as stale during a quiet stretch (the UCL/UEL winter break) while
    {slug}.json reads as fresh. It adds no commits of its own: commit_gate
    skips a run whose only changes are timestamps, and {slug}.json changes in
    the same runs anyway.
    """
    src = pathlib.Path(out_dir) / "tournament-groups" / f"{slug}.json"
    try:
        data = json.loads(src.read_text(encoding="utf-8"))
    except Exception:
        return None
    season = tournament_season(slug, data)
    if season is None:
        return None
    dst = tournament_groups_path(out_dir, slug, season)
    if dst.exists():
        try:
            prev = json.loads(dst.read_text(encoding="utf-8"))
            if prev == data:
                return None
        except Exception:
            pass
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n",
                   encoding="utf-8")
    return str(dst)


def archive_slugs(out_dir="."):
    """Slugs of every flat tournament-groups/{slug}.json, sorted."""
    tg_dir = pathlib.Path(out_dir) / "tournament-groups"
    return sorted(p.stem for p in tg_dir.glob("*.json")) if tg_dir.is_dir() else []


# ── Orchestration ──────────────────────────────────────────────────────────────


def main(api_key, out_dir="."):
    tournaments = tournament_providers(api_key)
    # 1) Rebuild the tournament caches (scores + status + all provider fields).
    fetched = 0
    for comp_name, comp_cfg, provider in tournaments:
        slug = comp_cfg["slug"]
        existing_path = os.path.join(out_dir, "tournament-groups", f"{slug}.json")
        done = edition_complete(comp_name, read_existing(existing_path))
        if done:
            print(f"· {comp_name}: {done} edition complete - kept as is, no request "
                  f"until the next edition")
            continue
        if fetched:
            time.sleep(FD_SLEEP_SECONDS)
        fetched += 1
        try:
            standings_payload, matches_payload = provider.get_tournament_groups(
                comp_name, comp_cfg)
        except urllib.error.HTTPError as e:
            print(f"✗ {comp_name}: HTTP {e.code} — keeping existing cache",
                  file=sys.stderr)
            continue
        except Exception as e:
            print(f"✗ {comp_name}: {e} — keeping existing cache", file=sys.stderr)
            continue

        existing_video_ids = read_existing_video_ids(existing_path)
        data = build_tournament_data(
            slug, standings_payload, matches_payload, existing_video_ids
        )
        # Finalize what the API ITSELF still serves live long after kickoff,
        # BEFORE the merge: a live record held from disk is an old copy whose
        # score may be out of date, so it is never turned into a final score.
        stuck = finalize_stale_live(data)
        if stuck:
            print(f"⚠ {comp_name}: finalized {stuck} match(es) left live long after "
                  f"kickoff", file=sys.stderr)
        kept = preserve_finished(data, read_existing(existing_path))
        if kept:
            print(f"⚠ {comp_name}: kept {kept} result(s) / live record(s) the API "
                  f"re-served older or as unplayed", file=sys.stderr)
        path = write_tournament(slug, data, out_dir)
        print(f"✓ {comp_name}: {path} written ({len(data['matches'])} knockout matches)")

    # 2) Graft matched video_ids into every tournament cache (incl. Copa) from
    #    the freshly-written local highlights.  No API calls.
    graft_video_ids(out_dir)

    # 3) Write each tournament's per-season file (after the graft, so it carries
    #    the latest video_ids). EVERY tournament-groups/{slug}.json, not only the
    #    ones fetched this run: Copa (own job, paused) and a finished edition
    #    kept as is still get their tournament-groups/{slug}/{season}.json.
    for slug in archive_slugs(out_dir):
        archived = archive_season(slug, out_dir)
        if archived:
            print(f"✓ {slug}: wrote {archived}")

    # 4) Report national teams with padded-PNG crests we couldn't map to a country
    #    code (their crest was left unchanged) so _COUNTRY_ISO2 can be extended.
    if _unmapped_png_crests:
        print(f"⚠ national teams with unmapped padded-PNG crests (kept FD crest; "
              f"add to _COUNTRY_ISO2): {sorted(_unmapped_png_crests)}", file=sys.stderr)


if __name__ == "__main__":
    api_key = os.environ.get("FOOTBALL_DATA_API_KEY", "")
    if not api_key:
        print("ERROR: FOOTBALL_DATA_API_KEY not set", file=sys.stderr)
        sys.exit(1)
    main(api_key)
