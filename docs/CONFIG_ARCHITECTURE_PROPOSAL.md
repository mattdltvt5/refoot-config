# Multi-country config architecture: proposal

**Status:** a design proposal, written 2026-12-08. Nothing in it is implemented.

**Basis:** strictly `CHANNELS_ALIASES_AUDIT.md` (cited as "audit §n"). Where the suggested target layout conflicts with what the audit found, this document follows the audit and says why.

**Countries:** ISO 3166-1 alpha-2 throughout, `GB` never `UK`. The launch set is **US, GB, CA, IE, ES**. FR is in `testing` today too (audit, intro), so the design treats "enabled" as `countries.json` live + testing: US, GB, IE, CA, ES, FR.

---

## 1. Goals and non-goals

**Goals**
1. **Multi-country coverage.** For each enabled country and competition, configure which sources give it playable highlights, and fetch each source once however many countries use it.
2. **Easy admin.** Pick a country once and see, for that country, what is covered, what is proposed and what is missing. Approving a proposal makes it live coverage in one action.
3. **Season history.** Coverage is kept per season, so last season's setup stays readable and the season rollover is an explicit step.

**What already exists and is kept:**
- `countries.json` statuses
- per-video `region` and the alternatives pass
- `country-coverage.json`
- the Gap finder and its decision files
- the rights registry
- the candidate finder's guardrails
- the round backoff

**Non-goals**
- An app-side country selector or any Flutter UI change. The app already picks a clip by the viewer's country from `region` (audit §9).
- Alias redesign beyond **language tags**. `TEAM_TITLE_ALIASES` stays in code, `team-aliases.json` keeps its shape, and `team_tokens()` keeps its rules (audit §2).
- Per-country copies of channels or aliases, a higher candidate cap, candidates written straight into coverage, client-side API calls, and any new `search.list` caller.

---

## 2. Entity model

| Entity | Scope | Why |
|---|---|---|
| **Country** | global list (`countries.json`, unchanged) | Already the single switch for live / testing / hidden. It drives `LAUNCH_COUNTRIES`, the app list and coverage measurement (audit §5). |
| **Team + aliases** | **global** | A title names a team the same way wherever it's watched. Aliases are keyed by the exact FD team name and shared by every source (audit §2). Per-country copies would drift. A language tag says *which language* a token is, never *which country* it is for. |
| **Channel** | **global** (`channels.json`, one record per `UC…` id) | A YouTube channel is one thing however many competitions or countries it serves: CBS Sports Golazo serves Serie A, UCL and UEL; TNT serves UEL and UCL in GB and IE; club channels serve league plus UCL (audit §11). Its identity, playlists, owner check and source-scoped title rules belong to the channel. |
| **Coverage** | **per country × season** (`coverage/{CC}/{season}.json`) | Which country-specific sources serve a competition in that country. Rights and source choices differ by country and change by season (registry, audit §3). |
| **Global sources** | **global**, marked on the channel | Competition channels, club channels and club playlists are fetched for every country today, and the per-video `region` decides where a clip plays (audit §4, §8). They are not repeated in each country's coverage (decision D1). |
| **Candidate** | **per country × season** for coverage proposals; global for club-channel proposals | Gap-finder proposals are scored per country already (audit §5). A club-channel candidate fills a global `teams` slot (audit §5), so it stays global. |
| **Rights entry** | per season, entries per country (`rights/{season}.json`, unchanged) | It records who holds rights, including live-only holders and to-confirm placeholders. Coverage records what is fetched. A coverage source may point to a rights entry (decision D5). |
| **Video** | in the cache, global | One clip, one `region`. Where it plays is derived from `region`, never copied per country (§6). |

---

## 3. File layout and schemas

```
refoot-config/
  countries.json                       # unchanged (code, name, status)
  sources.json                         # app-facing keys unchanged: teamLists, teamPalettes, _updated.
                                       #   Channel keys (competitions, teams, playlists, teamPlaylists,
                                       #   broadcasterChannels) are kept as a read-only mirror until phase 9
  channels.json                        # NEW: global channel registry (identity, playlists, title rules, scope)
  coverage/
    US/2026.json                       # NEW: leagues + UCL/UEL 2026/27, World Cup 2026
    US/2024.json                       #   Euro 2024, Copa America 2024 (edition year)
    GB/2026.json  IE/2026.json  CA/2026.json  ES/2026.json  FR/2026.json
  candidates/
    US/2026.json  GB/2026.json  …      # NEW: per-country coverage proposals (written by gap_finder / candidate finder)
    clubs/2026.json                    #   club-channel proposals (today's highlights/channel-candidates.json, moved)
  team-aliases.json                    # unchanged shape + optional "_lang" side map (language tags)
  alias-rejections.json                # unchanged
  gap-rejections.json                  # unchanged
  rights/{season}.json                 # unchanged
  schemas/                             # NEW: JSON Schemas for the files above (shared by validator + admin)
    channels.schema.json  coverage.schema.json  candidates.schema.json
  highlights/ fixtures/ tournament-groups/ standings/ home-index/ reports/   # cache: additive changes only (§6)
```

**Why there is no `teams/` folder.** The brief suggested one. The audit found that team data already has two homes that must stay put:
- `sources.json` `teamLists` / `teamPalettes`, which the app reads (audit §9) and `sync-teams` rebuilds weekly (audit §1);
- aliases in code plus `team-aliases.json` (audit §2).

A `teams/` folder would either duplicate those or move app-read fields, and alias redesign is a non-goal. So language tags go into `team-aliases.json` as an underscore side map, which today's loader ignores (`_team_alias_overrides`, `highlights_common.py:941`, skips non-list values). That makes them backward-compatible from day one.

### 3.1 `channels.json` (global)

```jsonc
{
  "schema_version": 1,
  "channels": {
    "<UC… id>": {
      "label": "string",                     // display name (was the broadcaster dict key in sources.json)
      "kind": "competition|club|national|broadcaster",
      "scope": "global|country",             // global = fetched for every enabled country (D1)
      "home_country": "GB|null",             // hand-entered (D4); informational, never decides playability
      "snippet_country": "GB|null",          // channels.list snippet.country, recorded by verify-playlist-owners (D4)
      "teams": ["Arsenal FC"],               // club/national: exact FD names (replaces sources.json teams[name])
      "competitions": ["premier-league"],    // competition channel: slug(s) it is the official channel of
      "uploads": {                           // optional: the channel's uploads (UU…) used as a source
        "competitions": ["ucl"], "required_terms": {"ucl": ["Champions League Highlights"]}
      },
      "playlists": {
        "<PL… id>": {"competitions": ["ucl"], "season": 2026, "format": "season|gameweek|rolling",
                     "team": "Arsenal FC|null", "verified_at": "ISO|null", "note": "string"}
      },
      "title_rules": {                        // source-scoped filters moved from code constants, by slug
        "bundesliga": {"extra_allowlist": ["bundesliga", "matchday"], "required_terms": ["highlights", "| hl |"]}
      },
      "rights_holder": "TNT Sports|null"     // ties to rights/{season}.json holder (D5)
    }
  }
}
```

Example: three real channels from the audit (§3, §11). Ids are real; `home_country` values are hand-entered proposals.

```json
{
  "schema_version": 1,
  "channels": {
    "UC4i_9WvfPRTuRWEaWyfKuFw": {
      "label": "TNT Sports Football", "kind": "broadcaster", "scope": "country",
      "home_country": "GB", "snippet_country": null, "rights_holder": "TNT Sports",
      "uploads": {"competitions": ["ucl"], "required_terms": {"ucl": ["Champions League Highlights"]}},
      "playlists": {"PLRlbVVd4wIDU": {"competitions": ["uel"], "season": 2026, "format": "season"}},
      "title_rules": {"uel": {"required_terms": ["highlights"]}}
    },
    "UCET00YnetHT7tOpu12v8jxg": {
      "label": "CBS Sports Golazo", "kind": "broadcaster", "scope": "country",
      "home_country": "US", "snippet_country": null, "rights_holder": "CBS / Paramount+",
      "playlists": {
        "PLkwBiY2Dq-oZc2BYatzkvjPA6AKkz0Nhd": {"competitions": ["serie-a"], "season": 2026, "format": "season"},
        "PLkwBiY2Dq-oaG6vHAhmcCOc3Q_-To2dlA": {"competitions": ["ucl"], "season": 2026, "format": "season"},
        "PLkwBiY2Dq-oYudAQQWU3ene4op723wpxg": {"competitions": ["uel"], "season": 2026, "format": "season"}
      }
    },
    "UC6UL29enLNe4mqwTfAyeNuw": {
      "label": "Bundesliga", "kind": "competition", "scope": "global", "home_country": "DE",
      "competitions": ["bundesliga"],
      "uploads": {"competitions": ["bundesliga"]},
      "playlists": {"PL3uJGozO1imdjz1dqUwBXABVn31cOKbiE": {"competitions": ["bundesliga"], "season": 2026, "format": "rolling", "note": "was sources.json playlists['Bundesliga']['Bundesliga TV']"}},
      "title_rules": {"bundesliga": {"extra_allowlist": ["bundesliga", "matchday"], "required_terms": ["highlights", "| hl |"]}}
    }
  }
}
```

The `title_rules` move is optional (phase 8). Until then `COMP_CHANNEL_*` and `BROADCASTER_PLAYLIST_REQUIRED_TERMS` stay in code and `title_rules` is absent.

### 3.2 `coverage/{CC}/{season}.json` (per country, per season)

```jsonc
{
  "schema_version": 1,
  "country": "GB",                 // must match the folder; in countries.json
  "season": 2026,                  // must match the file name
  "competitions": {
    "<slug>": {                    // COMPETITION_SLUG_MAP slug, and the competition's own season == this file (§4)
      "status": "covered|partial|gap|not_offered",   // what an admin asserts; measured % comes from reports
      "sources": [                 // country-specific sources only (global ones come from channels.json, D1)
        {"channel_id": "UC…", "playlist_id": "PL…|null",   // null = the channel's uploads
         "priority": 1,            // try order within this country (D2)
         "valid_from": "YYYY-MM-DD|null", "valid_until": "YYYY-MM-DD|null",
         "added_from": "candidate:<id>|migration|manual", "added_at": "ISO"}
      ],
      "notes": "string"
    }
  }
}
```

Example `coverage/GB/2026.json`, made from today's sources and their measured regions (audit §7, §8):

```json
{
  "schema_version": 1, "country": "GB", "season": 2026,
  "competitions": {
    "ucl": {"status": "covered", "sources": [
      {"channel_id": "UC4i_9WvfPRTuRWEaWyfKuFw", "playlist_id": null, "priority": 1,
       "added_from": "migration", "added_at": "2026-12-15T00:00:00Z"}]},
    "uel": {"status": "covered", "sources": [
      {"channel_id": "UC4i_9WvfPRTuRWEaWyfKuFw", "playlist_id": "PLRlbVVd4wIDU", "priority": 1,
       "added_from": "migration", "added_at": "2026-12-15T00:00:00Z"}]},
    "premier-league": {"status": "covered", "sources": [],
      "notes": "Club playlists/channels (global) cover GB: 140/140 playable (country-coverage 2026-12-07)."},
    "world-cup": {"status": "partial", "sources": [],
      "notes": "FIFA playlist PLBRLtDhTHh5o is global; no GB broadcaster source yet."}
  }
}
```

`world-cup` sits in the 2026 file because its edition is 2026 (§4). `euro-cup` and `copa-america` would go in `coverage/GB/2024.json` (ITV `PLRhC9EroPISkPzs7cPRoBxKxJ-wvMA3eU`).

### 3.3 `candidates/{CC}/{season}.json` and `candidates/clubs/{season}.json`

```jsonc
{
  "schema_version": 1, "country": "ES", "season": 2026,
  "generated_at": "ISO", "generator": "gap_finder|find_channel_candidates",
  "units_used": 0, "partial": false,
  "candidates": [
    {"id": "source:uel:UC…:PL…",            // stable, like gap-finder ids (audit §5)
     "competition": "uel", "channel_id": "UC…", "channel_title": "string", "playlist_id": "PL…|null",
     "recovers": 12, "recovers_of": 40,     // matches it would make playable in this country
     "evidence": [{"video_id": "…", "title": "…", "published": "YYYY-MM-DD", "region": {"allowed": ["ES"]}}],
     "rights_ref": "holder name|null",
     "state": "pending"}                    // pending only; approved = moved to coverage, rejected = gap-rejections.json
  ]
}
```

Example (**placeholder ids**, marked as such):

```json
{"schema_version": 1, "country": "ES", "season": 2026, "generated_at": "2026-12-20T08:31:00Z",
 "generator": "gap_finder", "units_used": 41, "partial": false,
 "candidates": [{"id": "source:uel:UCplaceholderES000000000:PLplaceholderES", "competition": "uel",
   "channel_id": "UCplaceholderES000000000", "channel_title": "<Spanish UEL rights holder: placeholder>",
   "playlist_id": "PLplaceholderES", "recovers": 9, "recovers_of": 31,
   "evidence": [{"video_id": "placeholder01", "title": "RESUMEN | … | UEFA Europa League", "published": "2026-12-11",
                 "region": {"allowed": ["ES"]}}],
   "rights_ref": null, "state": "pending"}]}
```

`candidates/clubs/{season}.json` keeps today's `channel-candidates.json` body unchanged (`candidates{comp}{team}[…]`, `flags[]`) plus `season`, so the admin's Candidates code moves only a path.

### 3.4 `team-aliases.json` language tags (additive)

```json
{
  "_comment": "…",
  "Viktoria Plzeň": ["plzen"],
  "_changed": {"Viktoria Plzeň": "2026-12-07T22:37:13Z"},
  "_lang": {"Viktoria Plzeň": {"plzen": "cs"}, "USA": {"estados unidos": "es"}}
}
```

- `_lang` maps team → normalised token → BCP-47 language. It may tag tokens from `TEAM_TITLE_ALIASES` too.
- It is used for admin display and for candidate `relevanceLanguage` (§5.4), never for matching.
- Today's loader ignores it.

---

## 4. Season keys

- **Leagues, UCL, UEL:** `2026` = 2026–27, the August-UTC rule. This matches `season_utils.current_season` / `season_for_competition` and `SeasonDateCalculator.currentSeasonYear()` (audit §9, §11).
- **Tournaments:** the edition year from `SUMMER_TOURNAMENT_CYCLE`: World Cup `2026`, Euro `2024` (next `2028`), Copa `2024` (next `2028`).
- **No date-window season filters for tournaments.** A tournament entry is selected by edition year only. The per-match publish window (`VIDEO_WINDOW_DAYS`) is unchanged and isn't a season filter.
- **One file per season year holds every competition whose own season is that year.** This follows `rights/{season}.json`, which already mixes WC 2026 with league 2026/27 entries through `resolve_season` (audit §3). So `coverage/US/2026.json` holds league 2026/27 and WC 2026, and `coverage/US/2024.json` holds Euro 2024 and Copa 2024.
  - The validator rejects a competition in a file whose year isn't that competition's season for the file's year (for example `euro-cup` in `2026.json`).
  - The cost: WC 2026 (played June–July 2026, during league season 2025) sits in the 2026 file. That matches how the cache already stores it (`highlights/world-cup/2026/`).
- The admin must compute the season through one shared definition. Today it re-implements the August rule (audit §6, `admin.html` about L3591). Proposal: `schemas/seasons.json` (cycle anchors + August rule), read by both the validator and the admin.

---

## 5. Pipeline changes

### 5.1 Fetch plan

New `scripts/fetch_plan.py` builds the same dict `load_sources()` returns today (`broadcaster_channels`, `competition_channels`, `team_channels`, `competition_playlists`, `team_playlists`; audit §4):

1. **Global sources** from `channels.json` (`scope: global`): competition channels, club channels and club playlists, exactly as today.
2. **Country sources:** the union over enabled countries (live + testing) of `coverage/{CC}/{season}.json` `sources`, for each competition's own season.
3. **De-duplication by playlist id** (or uploads id). Each source carries `countries: [..]`, the countries whose coverage lists it, and the lowest `priority` among them. TNT uploads serving GB and IE is one source with `countries: ["GB","IE"]`.
4. **Ordering:** within tier 4 by (number of countries served, descending), then priority, then today's order. A US source keeps its current position (phase 4 check).

`load_sources()` keeps its signature and return shape and calls `fetch_plan.build()`. Every consumer moves at once: fetch, backfill, alternatives, the Gap finder, the scan, discovery, detect-alias-gaps and verify-owners (audit §2, §3).

Fetching **each channel and playlist once** is already true *within a run* through `page_cache` keyed by `(playlist_id, page_token)` (audit §4). The plan's de-duplication makes it true *in config* as well: no source appears twice in the tier list. A cross-run page cache isn't proposed; the round backoff already limits repeats.

### 5.2 Where new-country sources run

The audit shows the main waterfall stops at the first tier with a clip, and that country gaps are filled by the alternatives pass (audit §4, §6).
- **Country-only sources** (sources whose `countries` excludes US) are tried **only by the alternatives pass**, with `accept=` keeping clips that play in an uncovered country. This leaves the US main waterfall unchanged and keeps the new quota inside the alternatives budget.
- Sources that serve US keep their place in the main waterfall.
- This needs one flag on each plan source (`main_waterfall: bool`). It is derived, not configured.

### 5.3 Quota impact against today's numbers

The figures below are from the audit (§1, §5) and the README.

| Item | Today | With N enabled countries |
|---|---|---|
| Main fetch cap | 8,000/day (`INCREMENTAL_CAP`), typical run ~140 units | Unchanged: US-serving sources are unchanged and country-only sources stay out of the main waterfall |
| Alternatives | ≤20 units/run, only while the day is under 5,000 | Same cap. More countries means a longer queue and slower catch-up, not more units. Raising the 20/5,000 limits is a separate, explicit decision. |
| Region fill (`video_regions.py`) | ≤10 units/run | Unchanged (one `region` per video serves every country) |
| Gap finder | 150/day | Same 150, shared across countries (round-robin by uncovered count) |
| Source health scan | 500/week budget; measured 283 for 232 first pages + 51 `videos.list` batches | About +1 unit per new source per week. 30 new sources ≈ +30 units, still under 500. |
| Candidate finder | ≤50 `search.list` = ≤5,000 per manual run | Same cap; `--country` divides it, it doesn't add to it |

**Prerequisite (phase 0).** Nine of the eleven YouTube-spending workflows don't feed the shared tracker. detect-alias-gaps can spend up to 8,000 untracked units, and the 08:00 / 08:20 UTC jobs share the day with fetch (audit §1). Before adding sources:
- every YouTube job records its units in one ledger, `highlights/quota-ledger/{YYYY-MM-DD}.json`, keyed per job and committed by each job, so a commit race can't drop units;
- every job checks the day's total before spending;
- detect-alias-gaps gets a fixed budget (proposed 300).

### 5.4 Candidate finder with a country input

- `find_channel_candidates.py --country CC [--competition slug]` (manual `workflow_dispatch`, new inputs `country`, `competition`).
- **Same call, same cap.**
  - It passes `regionCode=CC` and `relevanceLanguage` (from the language of `_lang`-tagged aliases or a `language` field in `countries.json`) on the **existing** `search.list` call.
  - The query names the competition and the word `highlights` in that language. Today's query is `"{team} official"` (audit §6).
  - The `MAX_SEARCHES`/50% clamp is unchanged, and so is the single sanctioned caller.
- **Propose-only.** It writes `candidates/{CC}/{season}.json` (or `candidates/clubs/{season}.json` for club channels) and never touches coverage or `channels.json`.
- Each candidate is enriched with `videos.list` region on its first-page clips, so "recovers in CC" is measured, not inferred from language.
- **The Gap finder stays the main per-country proposer** (it uses no `search.list`, audit §5) and writes the same candidates files.

### 5.5 Schedules

- **No new cron.**
- The Gap finder (08:20 UTC daily) loops over enabled countries within its budget.
- Add detect-alias-gaps, gap-finder, discover-season-playlists and source-health-scan to `pipeline-jobs.json` (audit §1).
- Move `discover-season-playlists` from Mon 06:00 UTC (end of Sunday's YouTube day) to Mon 08:40 UTC (after the reset), or give it ledger tracking.
- `verify-playlist-owners` also runs on pushes to `channels.json` and `coverage/**`.

---

## 6. Cache contract

**Kept exactly.** These are every field the Flutter app reads (audit §9). None is removed or renamed, and none changes type:
- **Highlights:** `matches[].{match_id, home_team, away_team, date, videos, home_crest, away_crest}`; `videos[].{video_id, published_at, tier_used, region.{allowed, blocked}}`.
- **Fixtures:** `generated_at, fixtures[]` with the `GroupMatch` fields, `video_id`, and `video_options[].{video_id, region}`.
- **Other files:** `fixtures/seasons.json`, `tournament-groups/*` (incl. `video_options`), `home-index/*` (`videoId`, `videoOptions`), `standings/*`, `events/*`, `countries.json`, `reports/country-coverage.json` (`competitions{slug}.{season, finished, matches, playable}`).
- **`sources.json`:** `_updated`, `teamLists`, `teamPalettes`.

**How a video records the countries it is valid for:** by its existing `region` (audit §8). It is not copied into a per-country list, because the app already evaluates it (`VideoOption.fromJson`) and `region_is_playable_in()` gives the same answer in Python.

**Added (optional, additive):**
- `videos[].source`: `{"channel_id": "UC…", "playlist_id": "PL…|UU…"}`, written by the matcher for new clips. Audit §7 found the cache can't attribute region to a channel, which is what the admin's per-source country view needs. Existing clips stay without it; the app ignores unknown keys.
- `videos[].region_checked_at`: ISO time of the `videos.list` read that set `region`.

**Who fills `region`:**
1. The matcher's existing `videos.list` call for new clips (no extra units).
2. `video_regions.py` for clips with no `region` (≤10 units/run).
3. **New:** the weekly source health scan re-reads `region` for cached clips of the current season older than 30 days, inside its 500-unit budget (batches of 50, 1 unit each). It updates `region` and `region_checked_at` and commits only those fields.

Today `region` is never refreshed (audit §8).

`summary.json` gains `playable{CC}` per match for the admin. It is admin-only (audit §10) and additive.

---

## 7. Web Admin information architecture

**Country switcher**
- A header select listing enabled countries, plus `All`.
- Kept in the URL (`#coverage?cc=GB`) and in `localStorage.rf_country`, so it persists across tabs and reloads. Today only the tab is kept, in `location.hash` (audit §10).
- Each tab reads the selected country.

| Tab | Contents (for the selected country) |
|---|---|
| **Overview** (new, default) | A competitions × countries grid. Each cell is **covered** (coverage source present and measured playable ≥ 90%), **proposed** (≥1 pending candidate), or **gap** (below 90%, no candidate), with the % from `country-coverage.json`. Clicking a cell opens Coverage for that competition and country. |
| **Coverage** | Coverage sources per competition: priority (drag), validity dates, measured playable %, missing matches (today's gameweek drill-down filtered by `playable{CC}`), rights holder. "Open channel" goes to Channels. |
| **Candidates** | The country's pending candidates (Gap finder + candidate finder) with evidence and region, each with **Approve** / **Reject**. Club-channel candidates stay as today under a `Clubs` filter. |
| **Channels** | The global registry: one row per channel, its playlists and competitions, kind, scope, `home_country` vs `snippet_country`, and "used by" (countries and competitions). Today's competition-first editor stays as a view. No per-country copies. |
| **Aliases** | Today's Alias tab plus a language-tag column (`_lang`). |
| **Pipeline health** | Today's Pipeline runs (all monitored jobs), the quota ledger per job per YouTube day, source-health flags for the country, Gap finder meta. |

**Approve** moves a candidate into the coverage file:
- It appends a `sources[]` entry to `coverage/{CC}/{season}.json`, with `added_from: "candidate:<id>"`.
- It adds the channel or playlist to `channels.json` if it's new.
- It removes the candidate from `candidates/{CC}/{season}.json`.
- This is one logical change across up to three files. **Reject** writes `gap-rejections.json`, as today.
- Candidates are never applied without a click.

**Editing mechanism options** (not chosen here; see D3):

| Option | How | For | Against |
|---|---|---|---|
| A. Contents API PUT, as today | One PUT per file with the PAT, straight to `main` | No new code; known sha retry pattern (audit §10) | Not atomic: Approve's 3 files are 3 commits, and a failure mid-way leaves a half-move. Channels Save has no retry. Every save rebuilds Pages. |
| B. Git Data API commit | Create blobs → tree → commit → move `refs/heads/main` (fast-forward only), same PAT | Atomic multi-file commit; one commit per action; conflict = a ref update failure, simply retried | More client code; validation still runs only after the push (`run-tests.yml`) |
| C. Branch + pull request | The admin commits to `admin/<id>` and opens a PR; tests + validator run first; the user merges | Validation before `main`; review trail; easy revert | Two steps per change; slower for a single admin; needs PR permission on the PAT |
| D. `workflow_dispatch` "apply-decision" job | The admin dispatches with inputs (candidate id, action); the job validates and commits server-side | Server-side validation and atomic commit; config logic in Python, shared with the validator | A minute-plus delay; still needs a PAT with Actions write; harder to show errors inline |

---

## 8. Validation rules

A new `scripts/validate_config.py` loads `schemas/*.json`. It runs in three places:
1. `run-tests.yml` on every push and PR (`scripts/tests/test_validate_config.py`);
2. the admin before every save (the same JSON Schemas, plus the cross-file checks re-implemented in JS from one rule list);
3. at the start of `fetch_plan.build()`. There it fails open: an invalid entry is skipped with a warning, never a crashed fetch, as `load_sources()` does today.

| Rule | Detail |
|---|---|
| Allowed country codes | `^[A-Z]{2}$`, present in `countries.json`, `UK` rejected (use `GB`). The coverage folder name must equal `country`. |
| Allowed competitions | slug in `COMPETITION_SLUG_MAP`. The season must equal `season_for_competition` for that slug (edition years for tournaments, §4). |
| References exist | every coverage `channel_id` is in `channels.json`; every `playlist_id` belongs to that channel; club `teams[]` names exist in `sources.json` `teamLists` (warning only: rosters change weekly); `rights_holder` exists in that season's registry (warning). |
| No duplicates | one entry per (competition, country, season); one source per (channel_id, playlist_id) within it; no channel id in two `channels.json` records; no playlist id under two channels. |
| Status values | coverage `covered\|partial\|gap\|not_offered`; candidate `state` `pending` only; `countries.json` `live\|testing\|hidden`; channel `kind`/`scope`/playlist `format` enums. |
| Id formats | `UC[A-Za-z0-9_-]{20,}`, `PL[A-Za-z0-9_-]+` (short ids valid, audit §3). |
| Priorities | unique positive integers per (competition, country). |
| Dates | `valid_from ≤ valid_until`, both inside the season. |
| Season rollover | from 1 July, warn when an enabled country has `coverage/{CC}/{current}.json` but no `{current+1}.json` (shown in Pipeline health). |
| Global vs country | a `scope: global` channel must not appear in a coverage `sources[]` (D1). |

---

## 9. Migration plan

Each phase is one PR in `refoot-config`. Data phases are `[skip ci]` only where they touch cache, per `CLAUDE.md`. No phase touches the Flutter app.

**The US-unchanged check used throughout:**
- **Plan equality:** `load_sources()` output (US-relevant part) at the phase's head equals the output at `main` before it, compared by a test fixture.
- **Coverage watch:** `country-coverage.json` `playable.US` doesn't drop over the next 3 days of fetch runs.

| # | Phase | Scope | Files | Rollback | US-unchanged check | README |
|---|---|---|---|---|---|---|
| 0 | Quota ledger | Every YouTube job records units in `highlights/quota-ledger/{day}.json` and checks the day's total; detect-alias-gaps budget 300; the four missing jobs in `pipeline-jobs.json`; discover-season-playlists after the reset | `highlights_common.py` (`QuotaTracker`), 9 job scripts, their workflows, `pipeline-jobs.json`, tests | Revert the PR; the tracker file is untouched | fetch's own cap logic is unchanged; plan unaffected | "Quota budget" rewritten (also fixes the stale `search.list`/`playlistItems`-only text, audit §6) |
| 1 | Schemas + validator | `schemas/`, `validate_config.py`, tests, CI step; no data | new files, `run-tests.yml` | Revert | no runtime change | new "Config validation" section |
| 2 | Data: `channels.json` + `coverage/US/{2026,2024}.json` | A generator converts `sources.json` + `playlist-owners.json` + `broadcasterChannels` into `channels.json`; every non-global source today's fetch uses goes into `coverage/US/2026.json` (leagues, UCL, UEL, WC) and `coverage/US/2024.json` (Euro, Copa), keeping order as `priority`. **No loss:** a test rebuilds the `load_sources()` dict from these files and asserts equality with today's. | `scripts/migrate_sources_to_coverage.py`, the 3 data files, test | Delete the files (nothing reads them yet) | the equality test is the check | "Coverage files" section (schema + "not yet read") |
| 3 | Split to countries | Move country-only sources from `coverage/US` into `GB/IE/CA/ES/FR` using registry + `broadcasterChannels.countries` + scan region (for example TNT → GB, IE; ITV → GB; RTÉ → IE; TSN, DAZN → CA). The **union** across files equals phase 2 (test). | `coverage/*/*.json`, test | Revert data | union equality; US file still lists every source that served US | update the section |
| 4 | Fetch reads the plan | `fetch_plan.py`; `load_sources()` builds from `channels.json` + coverage (union over enabled countries); `main_waterfall` flag (§5.2); the `sources.json` channel keys are still read as a fallback when the new files are absent or invalid | `highlights_common.py`, `fetch_plan.py`, tests | Revert; the fallback reads `sources.json` | plan equality for US sources; 3-day watch | "Fetch mapping" rewritten |
| 5 | Admin read-only | Country switcher, Overview grid, Coverage-by-country, Channels registry view, all read-only | `admin.html` (UIcons only, `test_pages_icons.py`) | Revert | no pipeline change | "Admin Panel" updated |
| 6 | Admin writes (mechanism per D3) | Coverage edit, Channels edit, Approve/Reject candidates; the Channels Save stops writing `sources.json` channel keys and **also regenerates them** as a mirror (kept for rollback) | `admin.html`, `scripts/write_sources_mirror.py` (if D3 = D) | Revert; the mirror keeps phase-4 fallback data current | plan equality after an edit round-trip test | updated |
| 7 | Per-country candidates | The Gap finder writes `candidates/{CC}/{season}.json`; `channel-candidates.json` moves to `candidates/clubs/{season}.json` (the admin reads both paths for one release) | `gap_finder.py`, workflows, admin | Revert; the old paths still read | no fetch change | "Gap finder" + "Candidates" |
| 8 | Candidate finder `--country` | `regionCode` / `relevanceLanguage` on the existing call, same cap; `_lang` tags; optional `title_rules` move from code into `channels.json` (test: same accept/reject on the fixture titles) | `find_channel_candidates.py`, workflow inputs, `team-aliases.json` (`_lang`), `highlights_common.py` | Revert | rule-equality tests on recorded titles | "Channel candidate finder" |
| 9 | Cache additions + cleanup | `videos[].source`, `region_checked_at`, scan region refresh, `summary.json` `playable{CC}`; then remove the `sources.json` channel keys, `_LAUNCH_FALLBACK`/`LEGACY_COUNTRIES` review, stale docs (audit §6) | matcher, `source_health_scan.py`, `generate_summary`, `sources.json` | Revert; restore the keys from the phase-6 mirror | app fields untouched (contract test over the §6 field list) | full doc pass |

**Phase 2 detail:**
- **Global sources stay global (D1):** `competitions` → `kind: competition, scope: global`; `teams` → `kind: club|national, scope: global`; `teamPlaylists` → playlists on the club channel with `team` (owner from `playlist-owners.json` where known; else a placeholder `UCunresolved…` record flagged by the validator).
- **Country sources:** `playlists[comp][label]` → a broadcaster channel by owner (`playlist-owners.json`, 24 of 25 resolved, audit §3); `broadcasterChannels` → `uploads` + `required_terms`.
- **Discovered playlists:** `discovered-playlists.json` overrides stay as they are (applied after the plan).

---

## 10. Decisions needed from Matthieu

**D1. `WW` versus listing countries explicitly**

| Option | How it works | Trade-offs |
|---|---|---|
| a. `WW` code in coverage | Coverage can say `WW` | Not ISO; breaks the "code in countries.json" rule; ambiguous for hidden countries; every reader special-cases it |
| b. List every country explicitly | Competition and club channels are repeated in each country's file | Explicit, but repeats global sources 6+ times, which is exactly the per-country copying ruled out; drifts |
| c. `scope: global` on the channel | Marked in `channels.json`; coverage lists country-specific sources only; where a global clip plays comes from its `region` | Matches today's behaviour (audit §4) |

**Recommendation: c.**

**D2. Several channels for one competition in one country: priority or all?**

| Option | How it works | Trade-offs |
|---|---|---|
| a. Priority, first hit wins | Stop at the first source with a clip for that country | Cheapest; one bad source blocks others until the backoff |
| b. All | Every source searched every time | Most clips, most units |
| c. All in priority order, stop per country | Stop once the match plays in that country (the alternatives `accept=` rule, audit §4) | Gives variety only where needed, at a bounded cost |

**Recommendation: c**, with `priority` as try order. The app's own choice stays `tier_used`, then date, then region (audit §9).

**D3. Admin editing mechanism** (options A–D in §7)

**Recommendation: B (Git Data API atomic commit)** for Approve and multi-file saves, with in-browser validation from the shared schemas. Keep A for single-file decisions (aliases, rejections, statuses) until B is proven. Revisit C if a second editor joins.

Separately: should admin commits carry `[skip ci]`? Today they don't, so Pages and tests run on every save (audit §10). The recommendation is to **keep CI running**, because it's the post-push validation net.

**D4. Channel home country: hand-entered or `channels.list` `snippet.country`?**

| Option | Trade-offs |
|---|---|
| a. Hand-entered only | Accurate for known broadcasters; work for each new channel |
| b. `snippet.country` | 1 unit per channel, automatic; owner-set, often blank or wrong; a home country isn't where clips play anyway |
| c. Both, as two fields | `home_country` hand-entered is authoritative for display; `snippet_country` is recorded once per new channel by `verify-playlist-owners` (1 unit, ledger-tracked) and shown as a hint when they differ. Neither decides coverage, since `region` does. |

**Recommendation: c.**

**D5. Coverage files or an extended rights registry?**

| Option | Trade-offs |
|---|---|
| a. Separate `coverage/` that references registry holders | Keeps facts (who holds rights, live-only, to-confirm) apart from operations (what is fetched) |
| b. Add `fetch: true` and `priority` to `rights/{season}.json` entries | One file per season, no duplication; mixes documentation with operational config; the schema and scan logic get harder; no per-country file to switch on and off |

**Recommendation: a**, with a validator warning when an `approved` registry channel has no coverage entry. That is today's `MISSING_SOURCE` flag, moved.

**D6. Quota ledger scope (phase 0)**

| Option | Trade-offs |
|---|---|
| a. Ledger for every YouTube job | Some code in nine jobs |
| b. Only fixed budgets per job, no ledger | Simpler; still double-counts when jobs overlap |

**Recommendation: a.** It is a prerequisite for adding countries.

**D7. The football-data proxy fallback in the app** (audit §11 breaks "cache only")

Keep it as an emergency path, or remove it in a Flutter PR. This is outside this proposal's scope, but the cache-only rule depends on it. **Recommendation:** keep it for now and log when it's used.

---

## 11. Risks

| Risk | Effect | Mitigation |
|---|---|---|
| **Quota growth per country** | Each country adds sources. Today's untracked jobs can already push a day past 10,000 (audit §1). | Phase 0 ledger first. Country-only sources only in the bounded alternatives pass (§5.2). De-duplication by playlist. Scan cost about +1 unit/source/week. The candidate cap is unchanged. Pipeline health shows units per job per day. |
| **Stale coverage at season boundaries** | On 1 August the current season flips (August UTC rule). `coverage/{CC}/{new}.json` missing means no country sources. Tournament editions flip on `SUMMER_TOURNAMENT_CYCLE`. | `fetch_plan` falls back to the previous season's file for a competition with no entry in the new one, logs it loudly and flags it in Pipeline health (the last-known-good pattern of `discovered-playlists.json`, audit §3). A validator warning from 1 July. A rollover helper copies entries as candidates (not live) for review. |
| **App breakage from cache shape changes** | The app parses the exact fields in audit §9. | Additive changes only (§6). A contract test asserts every §9 field is present with the same type on a sample of real cache files. The `sources.json` app keys are untouched. No Flutter change is needed for any phase. |
| **Paywalled current-season Europa League data** | football-data's free tier returns 403 for UEL. API-Sports' free tier covers seasons 2022–2024 only. UEL fixtures depend on TheSportsDB (free key `123` in sync-standings/backfill, audit §1). | Coverage for `uel` records sources only; fixtures stay provider-driven. Pipeline health shows the TheSportsDB round-cache age. Copa stays paused until a paid plan or 2028 (`pipeline-jobs.json`). No client-side fallback. |
| **Half-applied admin moves** | Under mechanism A, Approve spans 3 files. | D3 = B for multi-file actions; the validator catches a dangling candidate or a missing channel. |
| **Region drift** | `region` is captured once (audit §8). | Weekly re-read in the scan budget (§6). `region_checked_at` shows the age. |
| **Two sources of truth during migration** | `sources.json` channel keys vs the new files (phases 4–8). | Phase 6 regenerates the `sources.json` mirror from the new files on every admin save; the validator checks the mirror is consistent; phase 9 removes it. |
| **Inferring country from language** | It could mis-assign sources. | Forbidden by design: coverage comes from people, using measured `region` and registry evidence. Language tags only steer `relevanceLanguage`. |
