#!/usr/bin/env python3
"""READ-ONLY detector for team-title ALIAS GAPS (Layer 2).

Finds FINISHED fixtures with no joined highlight where a candidate video is a
genuine highlight of the correct match, correctly dated, that passes
`is_highlight_title` — but is rejected solely because one team's name in the
title is a short form the token set doesn't cover (the `cross-match-guard:
*-missing` signal). For each, it PROPOSES a safe alias and writes them to
highlights/alias-candidates.json for a human to approve in the admin — exactly
like find_channel_candidates.py does for channels. It NEVER edits sources.json
or TEAM_TITLE_ALIASES and never auto-adopts.

Safety of a proposal:
  * The alias must be a contiguous word-subsequence of the missing team's
    official FD name that appears in the title (so it can propose "Ipswich" for
    "Ipswich Town FC" but can NEVER invent a nickname like "Tractor Boys").
  * length >= 4.
  * A single-word alias must be UNIQUE across all tracked teams (same collision
    gate Layer 1 uses) — ambiguous words are surfaced under `flags`, not proposed.
Only videos where the missing team's official name literally appears in the
title are considered. A safe, unique word becomes a proposal; a word that is
part of the name but ambiguous/generic is surfaced under `flags` for a human.
Videos whose title doesn't contain the missing team's name at all are dropped
(they are a different opponent's match, not an alias gap). Fixtures the live
matcher already resolves are skipped entirely (a stale cache, not a gap). Pure
nicknames / alt-language forms are therefore out of scope for this detector by
design — they need manual discovery.

READ-ONLY: playlistItems.list only (via the pipeline matcher), with its units
recorded in the shared tracker under its own budget (youtube_quota.QuotaTracker,
job "detect-alias-gaps"), no cache writes, no adoption. The only file it
writes is its own proposals file (+ an optional report via REPORT_OUT).
"""
import json, glob, os, io, sys
from datetime import datetime, timezone
from pathlib import Path

try:                                    # UTF-8 stdout so the report prints on Windows too
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

REPO = Path(__file__).resolve().parents[1]
# SEASON_OVERRIDE wins when set (manual runs); otherwise use the current season
# so the scheduled daily run always scans the live campaign (computed after the
# season_utils import below).
_SEASON_ENV = os.environ.get("SEASON_OVERRIDE", "").strip()
DOMESTIC = {
    "premier-league": "Premier League", "laliga": "LaLiga", "serie-a": "Serie A",
    "bundesliga": "Bundesliga", "ligue-1": "Ligue 1",
}
# Tournaments (tournament-groups/{slug}/{season}.json). Scanned in addition to
# the domestic leagues so tournament clubs (e.g. UCL small clubs like PAE AEK,
# ŠK Slovan Bratislava) get the same alias-gap coverage. Undated matches are
# skipped in the gather (the matcher needs a kickoff date). The Europa League
# (TheSportsDB fixtures, same tournament-groups shape) was missing until
# 2026-12-08, so its alias gaps were never looked for.
TOURNAMENTS = {
    "ucl": "Champions League", "uel": "Europa League", "euro-cup": "Euro Cup",
    "world-cup": "World Cup", "copa-america": "Copa America",
}
sys.path.insert(0, str(REPO / "scripts"))

from highlights_common import (          # noqa: E402
    load_sources, resolve_videos_for_fixture, QuotaTracker, QuotaCapReached,
    INCREMENTAL_CAP, team_tokens, _normalize, _team_word_index,
    _GENERIC_TEAM_WORDS,
)
from playlist_discovery import apply_discovered_overrides  # noqa: E402
from season_utils import current_season  # noqa: E402
from season_paths import current_tournament_file  # noqa: E402

SEASON = int(_SEASON_ENV) if _SEASON_ENV else current_season()

CANDIDATES_PATH = REPO / "highlights" / "alias-candidates.json"
REJECTIONS_PATH = REPO / "alias-rejections.json"


def load_rejections(path=REJECTIONS_PATH) -> dict[str, set[str]]:
    """{FD team name: {rejected short forms, lower-case}} from the admin's
    alias-rejections.json; {} when missing or unreadable. Non-list values
    (the _comment) are ignored."""
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {team: {str(a).strip().lower() for a in vals}
            for team, vals in (raw or {}).items() if isinstance(vals, list)}


def is_rejected(rejections: dict[str, set[str]], team: str, alias: str) -> bool:
    return str(alias).strip().lower() in rejections.get(team, set())


# Job key in quota-config.json / quota-tracker.json (the workflow file name).
# Units go to the shared tracker with this job's budget (scripts/youtube_quota.py);
# the workflow's last step commits them (scripts/quota_sync.py).
QUOTA_JOB = "detect-alias-gaps"


def jload(p):
    with io.open(p, "r", encoding="utf-8") as f:
        return json.load(f)


def highlight_have(slug):
    have = {}
    for p in glob.glob(str(REPO / "highlights" / slug / str(SEASON) / "*.json")):
        for m in jload(p).get("matches", []):
            mid = m.get("match_id")
            if mid is not None:
                have[mid] = have.get(mid, False) or bool(m.get("videos"))
    return have


def to_fix(f):
    h, a = f.get("homeTeam") or {}, f.get("awayTeam") or {}
    return {
        "match_id": f.get("match_id"),
        "home_team": h.get("name", ""), "home_short": h.get("shortName", ""),
        "home_tla": h.get("tla", ""),
        "away_team": a.get("name", ""), "away_short": a.get("shortName", ""),
        "away_tla": a.get("tla", ""),
        "date": (f.get("utcDate") or "")[:10], "matchday": f.get("matchday"),
    }


def to_fix_tournament(m):
    """tournament-groups match → provider `fix` dict. Tournament entries carry no
    shortName, so home_short/away_short are empty (team_tokens handles it)."""
    h, a = m.get("homeTeam") or {}, m.get("awayTeam") or {}
    return {
        "match_id": m.get("match_id"),
        "home_team": h.get("name", ""), "home_short": "", "home_tla": h.get("tla", ""),
        "away_team": a.get("name", ""), "away_short": "", "away_tla": a.get("tla", ""),
        "date": (m.get("utcDate") or "")[:10], "matchday": m.get("matchday"),
    }


def tournament_no_hl():
    """(comp_name, slug, fix) for PLAYED tournament matches lacking a video_id.
    Undated matches (e.g. current Copa América) are skipped — the matcher needs a
    kickoff date for its window."""
    out = []
    for slug, comp in TOURNAMENTS.items():
        p = current_tournament_file(REPO / "tournament-groups", slug)
        if p is None:
            continue
        d = jload(p)
        for m in (d.get("matches") or []) + (d.get("groupMatches") or []):
            played = (m.get("status") == "FINISHED") or \
                     ((m.get("score") or {}).get("fullTime", {}).get("home") is not None)
            if played and not m.get("video_id") and (m.get("utcDate") or ""):
                out.append((comp, slug, to_fix_tournament(m)))
    return out


def is_alias_miss(reasons):
    """True iff EVERY sink record for a candidate is a cross-match team miss —
    i.e. it cleared date-window, comp-keyword and is_highlight_title, and only
    the team token failed."""
    return bool(reasons) and all(r.startswith("cross-match-guard:") for r in reasons)


def propose_alias(missing_fd_name, title, current_tokens):
    """Longest contiguous word-subsequence of the missing team's FD name that
    appears in the title but isn't already a token. Returns (alias, is_multi) or
    (None, False)."""
    nt = _normalize(title)
    words = _normalize(missing_fd_name).split()
    for size in range(len(words), 0, -1):
        for i in range(0, len(words) - size + 1):
            gram = " ".join(words[i:i + size])
            if len(gram) < 4 or gram in current_tokens or gram not in nt:
                continue
            if size == 1 and gram in _GENERIC_TEAM_WORDS:
                continue          # never propose a bare generic club-type word
            return gram, size > 1
    return None, False


# alias-candidates.json schema. 2: each evidence item (and each flag's video) is
# an object instead of the v1 "videoId | title" string.
SCHEMA_VERSION = 2


def evidence_record(video_id, rec):
    """One evidence item from a matcher debug record: the video id, its title,
    the date it was added to the playlist and the uploading channel. Everything
    comes from the playlist item already fetched - no extra API call. Fields the
    item didn't carry are empty strings."""
    return {
        "video_id":   video_id or "",
        "title":      rec.get("title", ""),
        "published":  (rec.get("published") or "")[:10],
        "channel":    rec.get("channel", ""),
        "channel_id": rec.get("channel_id", ""),
    }


def evidence_sorted(evs):
    """Newest first, then by video id (stable output between runs)."""
    return sorted(evs, key=lambda e: (e.get("published", ""), e["video_id"]), reverse=True)


def evidence_line(ev):
    """Report line for one evidence item."""
    extra = " · ".join(x for x in (ev.get("channel"), ev.get("published")) if x)
    return f"{ev['video_id']} | {ev['title']}" + (f" ({extra})" if extra else "")


def unique_alias(alias, missing_fd_name):
    """Single-word alias must belong to exactly one tracked team."""
    return _team_word_index().get(alias, set()) <= {missing_fd_name}


def main():
    # ---- gather NO-HIGHLIGHT fixtures ------------------------------------
    no_hl = []   # (comp, slug, fix)
    for slug, comp in DOMESTIC.items():
        fp = REPO / "fixtures" / slug / f"{SEASON}.json"
        if not fp.exists():
            continue
        finished = [f for f in jload(fp).get("fixtures", []) if f.get("status") == "FINISHED"]
        have = highlight_have(slug)
        for f in finished:
            if not have.get(f.get("match_id"), False):
                no_hl.append((comp, slug, to_fix(f)))

    # Tournament clubs (UCL/Euro/WC/Copa) get the same coverage.
    no_hl += tournament_no_hl()

    # ---- run the matcher, detect alias gaps ------------------------------
    yt_key = os.environ.get("YOUTUBE_API_KEY")
    candidates: dict = {}   # comp -> team -> [ {alias, evidence, occurrences} ]
    flags: list = []        # ambiguous / non-official-name short forms
    quota_used = 0
    quota_note = ""
    if yt_key and no_hl:
        quota = QuotaTracker(job=QUOTA_JOB)
        gw_cache: dict = {}
        config = apply_discovered_overrides(load_sources())
        rejections = load_rejections()  # admin-rejected (team, alias) pairs: never re-proposed
        agg: dict = {}         # comp -> team -> {alias -> {video_id -> evidence_record}}
        seen_flag = set()
        try:
            for comp, slug, fix in no_hl:
                sink = []
                try:
                    videos = resolve_videos_for_fixture(fix, comp, config, yt_key, quota,
                                                        INCREMENTAL_CAP, gw_playlist_cache=gw_cache,
                                                        debug_sink=sink)
                except QuotaCapReached:
                    raise
                except Exception as e:                       # noqa: BLE001
                    # A tournament comp the matcher can't fully resolve shouldn't
                    # abort the whole scan — skip it and keep going.
                    print(f"  skip {comp} match {fix.get('match_id')}: {e}", file=sys.stderr)
                    continue
                if videos:
                    # The live matcher now resolves this fixture (cache is just
                    # stale) — it is no longer a gap, so skip it entirely.
                    continue
                by_vid = {}
                for rec in sink:
                    v = rec.get("video_id")
                    by_vid.setdefault(v, {"title": rec.get("title", ""), "reasons": [],
                                          "ev": evidence_record(v, rec)})
                    by_vid[v]["reasons"].append(rec.get("reason", ""))
                for vid, info in by_vid.items():
                    if not is_alias_miss(info["reasons"]):
                        continue
                    side = "home" if any("home-missing" in r for r in info["reasons"]) else "away"
                    fd_name = fix[f"{side}_team"]
                    cur = set(team_tokens(fd_name, fix[f"{side}_short"], fix[f"{side}_tla"]))
                    alias, is_multi = propose_alias(fd_name, info["title"], cur)
                    ev = info["ev"]
                    if alias is not None and is_rejected(rejections, fd_name, alias):
                        continue  # a person rejected this in the admin
                    if alias is None:
                        # The missing team's name doesn't appear in the title at
                        # all → this video is about a different opponent, not an
                        # alias gap for this team. Drop it (avoids false flags).
                        continue
                    if is_multi or unique_alias(alias, fd_name):
                        agg.setdefault(comp, {}).setdefault(fd_name, {}) \
                           .setdefault(alias, {})[vid] = ev
                    else:
                        key = (fd_name, alias)
                        if key not in seen_flag:
                            seen_flag.add(key)
                            flags.append({"competition": comp, "team": fd_name,
                                          "video": ev, "proposed": alias,
                                          "reason": "ambiguous single-word "
                                                    "(collides with another team)"})
        except QuotaCapReached as e:
            quota_note = f"Stopped early — quota cap reached: {e}. Results are partial."
        quota_used = quota.run_units
        print(quota.summary(), file=sys.stderr)
        for comp, teams in agg.items():
            for team, aliases in teams.items():
                rows = []
                for alias, evs in sorted(aliases.items(), key=lambda kv: -len(kv[1])):
                    evl = evidence_sorted(evs.values())
                    rows.append({
                        "alias": alias,
                        "occurrences": len(evl),
                        "current_tokens": team_tokens(team, "", ""),
                        "evidence": evl[:5],
                    })
                candidates.setdefault(comp, {})[team] = rows

    # ---- write proposals file (mirror channel-candidates.json) -----------
    payload = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "season": SEASON,
        "estimated_youtube_units": quota_used,
        "candidates": candidates,
        "flags": flags,
        "note": quota_note or ("blocked: no YOUTUBE_API_KEY" if not yt_key else ""),
    }
    with io.open(CANDIDATES_PATH, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)
        f.write("\n")

    # ---- human-readable report -------------------------------------------
    out = [f"# Alias-gap detector — season {SEASON}\n",
           f"**Read-only. YouTube units: {quota_used}.** "
           f"Proposals -> `highlights/alias-candidates.json` (approve in the admin; "
           f"nothing auto-adopted).\n"]
    if not yt_key:
        out.append("BLOCKED: `YOUTUBE_API_KEY` not set — steps needing "
                   "`playlistItems.list` cannot run. Proposals empty.")
    elif not candidates and not flags:
        out.append("No alias gaps detected — every no-highlight fixture failed for "
                   "reasons other than a team-token short form (or there are none).")
    else:
        n = sum(len(rows) for teams in candidates.values() for rows in teams.values())
        out.append(f"## {n} safe proposal(s)\n")
        for comp, teams in sorted(candidates.items()):
            for team, rows in sorted(teams.items()):
                for r in rows:
                    out.append(f"- **{comp} · {team}** -> add alias `{r['alias']}` "
                               f"({r['occurrences']} video(s)); current: {r['current_tokens']}")
                    for e in r["evidence"]:
                        out.append(f"    - {evidence_line(e)}")
        if flags:
            out.append(f"\n## {len(flags)} flag(s) needing manual judgement\n")
            for fl in flags:
                out.append(f"- **{fl['competition']} · {fl['team']}** — {fl['reason']}"
                           + (f" (proposed `{fl['proposed']}`)" if fl['proposed'] else "")
                           + f"\n    - {evidence_line(fl['video'])}")
        if quota_note:
            out.append(f"\n> {quota_note}")

    report = "\n".join(out)
    report_out = os.environ.get("REPORT_OUT") or str(REPO / f"alias_gaps_{SEASON}.md")
    with io.open(report_out, "w", encoding="utf-8") as f:
        f.write(report)
    print(report)
    print(f"\n[proposals written to {CANDIDATES_PATH}]")
    print(f"[report written to {report_out}]")
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with io.open(summary, "a", encoding="utf-8") as f:
            f.write(report + "\n")


if __name__ == "__main__":
    main()
