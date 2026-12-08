# Channels, aliases and coverage: how refoot-config works today

**Status:** read-only audit, written 2026-12-08 against `main` at `771ddfc34f6`. Nothing was run against YouTube, API-Sports, football-data or TheSportsDB, and no config was edited.

**Scope:** how the repo organises aliases, channels, coverage, candidates, schedules, cache output and the Web Admin, and every place it still assumes one country. It is the input to `CONFIG_ARCHITECTURE_PROPOSAL.md`.

**Starting point:** country-aware highlights are already live.
- `countries.json` gives 17 countries a status: live = US, GB, IE; testing = CA, ES, FR; hidden = DE, IT, PT, NL, BE, CH, AT, MX, BR, AR, AU.
- `LAUNCH_COUNTRIES` is live + testing, so today it is **US, GB, IE, CA, ES, FR**. FR is in testing on top of the five launch countries in the brief.
- Each cached video records where it plays (`region`).
- An alternatives pass looks for clips that play in countries a match's current clips miss.
- `reports/country-coverage.json` measures playable share per country.
- A daily Gap finder proposes fixes that a person approves.

What is single-country is mostly the *source configuration*. Channels and playlists carry no country, and the tier order was designed around US broadcasters.

Paths are relative to `refoot-config/` unless stated. Line numbers are as of the commit above.

---

## 1. Schedule overview

YouTube's quota day resets at midnight America/Los_Angeles: **08:00 UTC in winter (PST), 07:00 UTC in summer (PDT)**. `QuotaTracker` uses the same day (`QUOTA_DAY_BASIS`, `scripts/highlights_common.py:1933`). The caps are `INCREMENTAL_CAP = 8_000` and `BACKFILL_CAP = 9_500` (`highlights_common.py:106-107`), against YouTube's 10,000 units a day.

| Workflow | Triggers (UTC) | Scripts run | Reads | Writes and commits | YouTube quota | Other APIs |
|---|---|---|---|---|---|---|
| `fetch-highlights.yml` | `workflow_dispatch` only (:9), no inputs. It is dispatched about every 5 min by cron-job.org; GitHub `schedule:` was removed. `concurrency: fetch-highlights`, no cancel. | `fetch_highlights.py` (which runs `fill_missing_regions`, `find_alternatives`, `generate_summary` and `country_coverage.write_report`), then `sync_tournaments.py`, `sync_standings.py --if-recent-finish`, `build_home_index.py`, `push_events.py --mode detect`, `commit_gate.py --heartbeat-hours 3`, `push_events.py --mode deliver` | `sources.json`, `team-aliases.json`, `countries.json`, `highlights/discovered-playlists.json`, `highlights/poll-state.json`, `highlights/quota-tracker.json`, `tournament-groups/`, `fixtures/` | `highlights/ tournament-groups/ fixtures/ standings/ home-index/ results/ push-events/ reports/country-coverage.json` (:104), `[skip ci]`. A second commit writes `push-events/pending.json`. Push is `pull --rebase -X theirs`, retried 5 times. | Real tracker, 8,000 a day. `playlistItems.list` (1/page), `videos.list` (1 per 50 ids), `playlists.list` (gameweek playlist lookup). About 140 units in a typical run and about 700 in the worst case (README "Quota budget"). Regions use at most 10 units a run; alternatives 20 units a run, and only while the day is under 5,000. | football-data.org; TheSportsDB (UEL). Never API-Sports: Copa is listed and skipped. |
| `backfill-highlights.yml` | `workflow_dispatch`; inputs `season`, `competition`, `tier4_recheck`. The admin also dispatches it after a broadcaster reorder (`admin.html` `triggerTier4Recheck`). | `backfill_highlights.py` | as fetch | `highlights/` (the script commits after each competition, `[skip ci]`) | Real tracker, 9,500 a day | football-data.org |
| `backfill-copa-america.yml` | `workflow_dispatch` | `backfill_copa_america.py`, `backfill_copa_events.py` | `sources.json` | `highlights/copa-america/2024/*`, `highlights/apisports-quota-tracker.json`, `events/` | In-memory tracker, up to 9,500, **not shared** | API-Sports (cap 100/day, `apisports-quota-tracker.json`) |
| `sync-copa-tournament.yml` | `workflow_dispatch` only. The cron `0 5 * * 1` is commented out (:9-10); `pipeline-jobs.json` marks it paused until 2028. | `sync_copa_tournament.py` | | `tournament-groups/copa-america.json`, `apisports-quota-tracker.json` | 0 | API-Sports |
| `sync-standings.yml` | `0 7 * * *` (:5) = **daily 07:00**; dispatch | `sync_standings.py` | `fixtures/` | `standings/{slug}/{season}.json` (no `[skip ci]`; the GITHUB_TOKEN push starts nothing) | 0 | football-data.org, TheSportsDB (free key) |
| `sync-teams.yml` | `0 4 * * 1` (:5) = **Mondays 04:00**; dispatch | inline Python | football-data | `sources.json` `teamLists` + `_updated` | 0 | football-data.org (10 calls) |
| `discover-season-playlists.yml` | `0 6 * * 1` (:15) = **Mondays 06:00**; dispatch | `discover_season_playlists.py` | `sources.json`, `fixtures/`, `tournament-groups/` | `highlights/discovered-playlists.json` (`-X ours`) | `playlists.list`, ≤600 (`_UNIT_CEILING`), **untracked** | none |
| `detect-alias-gaps.yml` | `0 8 * * *` (:19) = **daily 08:00**; dispatch input `season` | `detect_alias_gaps.py` | cache, `sources.json`, `team-aliases.json`, `alias-rejections.json` | `highlights/alias-candidates.json` (`-X ours`) | `playlistItems.list` through the matcher. `ReadOnlyQuota` (`detect_alias_gaps.py:91`) counts in memory from 0 and is given `INCREMENTAL_CAP` (:250), so **up to 8,000 untracked** | none |
| `gap-finder.yml` | `20 8 * * *` (:18) = **daily 08:20**; dispatch input `budget`. `concurrency: gap-finder`. | `gap_finder.py` | `reports/country-coverage.json`, `countries.json`, cache, `sources.json`, rejections files, tracker (read only) | `reports/gap-finder/latest.json` | `playlistItems.list`, `videos.list`, `channels.list` (forHandle, ≤24). Budget 150; stops before the tracker's snapshot reaches 8,000. Own spend **untracked**. | none |
| `source-health-scan.yml` | `0 9 * * 1` (:16) = **Mondays 09:00**; dispatch input `budget`. `concurrency: source-health-scan`. | `source_health_scan.py` | `sources.json`, `rights/`, fixtures, tracker | `reports/source-health/{season}/` (the tracker is written but not committed) | `playlistItems.list` + `videos.list`, budget 500 (measured worst case 283) | none |
| `verify-playlist-owners.yml` | `push` touching `sources.json` (:18-20), any branch; dispatch | `verify_playlist_owners.py` | `sources.json` | `highlights/playlist-owners.json` | `playlists.list`, 1 per new id; tracker not committed | none |
| `find-channel-candidates.yml` | `workflow_dispatch`; inputs `max_searches` (default 50), `actionable_only` | `find_channel_candidates.py` | `sources.json`, `discovered-playlists.json` | `highlights/channel-candidates.json` (`-X ours`) | **`search.list`** (100/call), ≤50 calls clamped to 50% of 10,000 = ≤5,000, plus `channels.list`. **Untracked.** | none |
| `audit-no-highlight-buckets.yml` | `workflow_dispatch`; input `season` (default 2025) | `audit_no_highlight_buckets.py` | cache | artifact only | up to 8,000, untracked | none |
| `discover-playlists-readonly.yml` | `workflow_dispatch` | `discover_playlists_readonly.py` | `sources.json` | nothing | a few dozen, untracked | none |
| `pages.yml` | push to `main` on root files / `uicons/**` (:18-23); dispatch | shell | | Pages artifact | 0 | none |
| `run-tests.yml` | push / pull_request on any branch | `pytest scripts/tests/` | | none | 0 | none |

> 16 workflow files, matching `CLAUDE.md`. The README's Files table still lists `clean-highlights.yml` and `clean-wrong-fixture-videos.yml`, which no longer exist (`scripts/clean_highlights.py` remains, run by hand).

### YouTube quota day versus the crons (winter, PST)

| UTC | Job | YouTube day | Spends |
|---|---|---|---|
| Mon 06:00 | discover-season-playlists | **end of Sunday's day** | ≤600, untracked |
| 08:00 | detect-alias-gaps | start of the new day | ≤8,000, untracked |
| 08:20 | gap-finder | new day | ≤150, untracked |
| Mon 09:00 | source-health-scan | new day | ≤500, untracked |
| every ~5 min | fetch-highlights | every day | ≤8,000, tracked |

**Overlaps that can double-spend before the reset.** The tracker (`highlights/quota-tracker.json`) is shared only through git, and only fetch and backfill commit it.
1. **Daily:** detect-alias-gaps + gap-finder + fetch fall in one YouTube day, with no shared concurrency group. Fetch's 8,000 cap sees none of the others' units. The day passes 10,000 once detect-alias-gaps spends more than about 1,850 units; on Mondays, with the 500-unit health scan, that drops to about 1,350. The 2,000-unit "margin" in the README assumes no other spender.
2. **Monday 06:00 (both PST and PDT)** lands at the end of Sunday's day, after fetch may already have used 8,000: up to 8,600, unbudgeted.
3. **In summer (PDT)** `sync-standings` at 07:00 sits exactly on the reset (it spends no YouTube units), and every other job shifts an hour later in the day; there is no new overlap.
4. **Manual jobs** (`find-channel-candidates` ≤5,000, `backfill-copa-america` ≤9,500, `audit-no-highlight-buckets` ≤8,000) are untracked and can run alongside fetch.
5. **Backfill and fetch** both commit the tracker. Fetch rebases with `-X theirs`, so a conflict drops backfill's units. `highlights/backfill.lock` is never committed (`backfill_highlights.py:70-75`), so a fetch on another runner never sees it (`fetch_highlights.py:371`).
6. `pipeline-jobs.json` lists fetch-highlights, sync-standings, sync-teams and sync-copa-tournament (paused). It **leaves out** detect-alias-gaps, gap-finder, discover-season-playlists and source-health-scan, so the admin never shows those as overdue.
7. `detect-alias-gaps`, `discover-season-playlists` and `find-channel-candidates` rebase with `-X ours`. During a rebase "ours" is upstream, so on a conflict they throw away their fresh output.

---

## 2. Alias lifecycle

Aliases are the title tokens that join a YouTube title to a football-data team name. There are three layers, combined by `team_tokens()` (`scripts/highlights_common.py:964`).

| Layer | Storage | How it's made | Example |
|---|---|---|---|
| Base, hand-curated | `TEAM_TITLE_ALIASES` in code (`highlights_common.py:665`), 210 teams, keyed by exact FD `team.name`. An entry **replaces** the auto-derived set. | Hand-edited in code. Comments record where each spelling was seen ("TUDN spelling"). | `"AFC Bournemouth": ["AFC Bournemouth", "Bournemouth", "Bounemouth"],   # TUDN spelling` |
| Auto-derived fallback | none (computed) | `_auto_tokens()` (`:600`) from FD `{name, shortName, tla}`, stripping prefixes, years, org suffixes and place qualifiers. Used only when there is no base entry. | `"Bologna FC 1909"` → `bologna fc 1909`, `bologna fc`, `bologna` |
| Admin-approved additions | `team-aliases.json` (repo root) | Proposed by detectors, approved in the admin. **Appended** to the base set, never replacing it (`_team_alias_overrides`, `:941`). | `"Viktoria Plzeň": ["plzen"]`, with `"_changed": {"Viktoria Plzeň": "2026-12-07T22:37:13Z"}` |

**Structure of `team-aliases.json`:** `{ "_comment": str, "<exact FD team name>": [token, …], "_changed": {team: ISO time} }`. Non-list values are ignored. A `_changed` stamp re-opens that team's alternatives checks once. Today it holds one team.

**Rejections:** `alias-rejections.json` has the same shape (e.g. `"1. FC Union Berlin": ["1. fc"]`). Detectors never re-propose a rejected alias, and `_changed` only dates the admin's Completed view.

**Proposal sources** (both propose only):
- `scripts/detect_alias_gaps.py`, run by `detect-alias-gaps.yml` daily at 08:00 UTC. It writes `highlights/alias-candidates.json` (`generated_at, season, estimated_youtube_units, candidates{comp:{team:[…]}}, flags, note`). Today `candidates` is empty.
  - **Safety rules:** an alias must be a contiguous word sequence of the official FD name, at least 4 characters, and unique across tracked teams.
  - Nicknames and other-language forms are out of scope by design.
- `scripts/gap_finder.py` (daily at 08:20 UTC): `alias` proposals with id `alias:<team>:<alias>` in `reports/gap-finder/latest.json`, shown in the admin's Alias tab under "From the Gap finder".

**Language information:** none is stored. Neither the base dict nor `team-aliases.json` records which language or broadcaster a token comes from; only free-text code comments do ("TUDN: Estados Unidos", `highlights_common.py:934`). Several tokens are other-language forms on purpose: `"Peru": ["Peru", "Perú"]`, `"USA": [… "Estados Unidos"]`, `Cape Verde Islands` + `"Cabo Verde"`.

**Consumers:**
- `team_tokens()` → `resolve_videos_for_fixture()` (every fetch, backfill and alternatives search)
- `detect_alias_gaps.py`, `gap_finder.py`, `audit_no_highlight_buckets.py`, `debug_match.py`, `clean_highlights.py` (re-evaluating cached titles), `source_health_scan.py` (title gate)
- `highlight_alternatives.py`, which reads `_changed` to re-check
- the admin (Alias tab, Gap finder Completed view)
- **Not the Flutter app** (section 9).

---

## 3. Channel lifecycle

All YouTube sources are in **`sources.json`**. The pipeline parses them with `load_sources()` (`highlights_common.py:2082`).

| Key | Shape | Type | Tier | Count today |
|---|---|---|---|---|
| `competitions` | `{competition: "UC…"}` | Competition (league) channel; uploads read as `UU…`, plus per-gameweek playlists found on it | 2 | 10 keys, 4 set: LaLiga, Serie A, Bundesliga, Ligue 1 |
| `teams` | `{exact FD team name: "UC…"}`, **global** and not per competition | Club or national-team channel | 1a/1b | 187, all set |
| `playlists` | `{competition: {broadcaster label: ["PL…", …]}}` | Broadcaster playlists (one or several, e.g. per season) | 4 | 24 playlist ids under 14 labels |
| `teamPlaylists` | `{competition: {team: "PL…"}}` | A club's highlights playlist for one competition | 1c/1d | 59 set (PL 17, LaLiga 17, Serie A 12, Ligue 1 11, Bundesliga 2) |
| `broadcasterChannels` | `{competition: [{label, channelId, requiredTerms, countries}]}` | A broadcaster whose clips are only in its general uploads | 4 | 1: TNT Sports Football for UCL, `countries: ["GB","IE"]`, `requiredTerms: ["Champions League Highlights"]` |
| `teamLists`, `teamPalettes`, `_updated` | rosters (rebuilt weekly by sync-teams), colours | not channels | — | — |

**Fields:**
- Channels and playlists are **bare ids only**: no label, owner or country. Broadcaster labels are just the dict key.
- `broadcasterChannels` is the only source with extra fields. Its `countries` list is documentation only; the README says the clip's own region decides where it plays.
- Validation: `extract_channel_id` (`UC[A-Za-z0-9_-]{20,}`) and `extract_playlist_id` (`PL[A-Za-z0-9_-]+`; short ids such as `PLXHZm5xDlEdQ` are valid). `""` means "not configured".

**Per-gameweek playlists** are not configured. `find_gameweek_playlist()` (`:1710`) lists the competition channel's playlists (`playlists.list`, 1 unit, cached per run) and matches `COMP_GW_PLAYLIST_PATTERNS` (`:991`): LaLiga `J{n}`/`jornada {n}`, Serie A `round {n}`, Bundesliga `matchday {n}`, Ligue 1 `{n}ème journée`, PL `club highlights`.

**Season-rotating playlists:**
- `discover_season_playlists.py` (weekly) writes `highlights/discovered-playlists.json`, keyed by season: `resolved{season}{comp}{broadcaster}` and `team{season}{comp}{team}`.
- Leaves are `{format, playlist_id, gameweeks}`.
- `apply_discovered_overrides()` lays these over `sources.json` at fetch time, for the competition's own season only.
- Team overrides are gated by `TEAM_MATCHER_VERSION`.

**Owner verification:** `highlights/playlist-owners.json` (25 entries, 24 with a `channel_id`) maps each playlist id to `{competition, label, channel_id, channel_title, playlist_title, verified_at}`. `verify-playlist-owners.yml` writes it on every human push to `sources.json`. It is the only place a broadcaster playlist is linked to a channel id.

**Rights registry:** `rights/{season}.json` (2024, 2026, 2027; schema `rights/rights.schema.json`) lists `{competition slug, country, holder, role live|highlights, channels[{channel_id, playlist_ids}], status unverified|approved|rejected, valid_from/until}`. It is **documentation and checks only**. A registry channel does nothing until someone also adds it to `sources.json` (the scan raises `MISSING_SOURCE`).

**Source-scoped title filters** (applied after the global `is_highlight_title` blocklist/allowlist, `:1402`):

| Constant (`highlights_common.py`) | Applies to | Today |
|---|---|---|
| `COMP_CHANNEL_TITLE_TERMS` (:1312) | Competition channel only; loosens the allowlist | Bundesliga `bundesliga`, `matchday`; Ligue 1 `ligue 1` |
| `COMP_CHANNEL_REQUIRED_TERMS` (:1330) | Competition channel only; tightens | Bundesliga `highlights`, `\| hl \|` |
| `is_laliga_highlight_title` (:1462) | LaLiga channel only | requires `HIGHLIGHTS LALIGA` (refuses `RESUMEN LALIGA` social cuts) |
| `BROADCASTER_PLAYLIST_REQUIRED_TERMS` (:1346) | Broadcaster playlists | Europa League `highlights` |
| `broadcasterChannels[].requiredTerms` | That channel's uploads | TNT `Champions League Highlights` |
| `COMPETITION_KEYWORDS` (:294) | Club channels (1a/1b) must name the competition; also the playlist-discovery gate | e.g. UCL `champions league`, `ucl` |
| `COMP_EXCLUSION_KEYWORDS` (:314) | Club channels: other-competition words | PL `fa cup`, `carabao cup`, …; LaLiga `copa del rey`, … |
| Guards | every source | youth/reserve, live-replay words (several languages), social post, pre-kickoff, scoreline contradiction, duration 55 s to the competition max, portrait |

---

## 4. Fetch mapping

**Competition selection:**
- `fetch_highlights.py` → `fetch_all_fixtures()` uses `iter_job_providers(JOB_HIGHLIGHTS, CAP_FIXTURES, …)` (`fetch_highlights.py:233`).
- That walks `COMPETITION_CONFIG` (`highlights_common.py:166`) in order: PL, LaLiga, Serie A, Bundesliga, Ligue 1, UCL, UEL (TheSportsDB), Euro, World Cup, Copa (skipped as API-Sports, `SCHEDULED_JOBS_ONLY`).
- Each competition uses `season_for_competition()` (`:1855`).
- Rounds are ordered and throttled by the round backoff (`poll_backoff.py`, `HIGHLIGHTS_BACKOFF`). Complete rounds cost nothing (`is_gameweek_complete`).

**Source selection** is in `resolve_videos_for_fixture()` (`highlights_common.py:2849`). The mapping is **keyed by competition name, hard-coded in the tier order** and filled from `sources.json`:

| Order | Tier | Source |
|---|---|---|
| 1 | 1c | `teamPlaylists[comp][home]` |
| 2 | 1d | `teamPlaylists[comp][away]` |
| 3 | 2 | `competitions[comp]`: gameweek playlist, then uploads |
| 4 | 4 | each id in `playlists[comp]` (all broadcasters, in the admin's order), then `broadcasterChannels[comp]` uploads |
| 5 | 1a | `teams[home]` uploads |
| 6 | 1b | `teams[away]` uploads |

- It **stops at the first tier with an accepted clip**.
- Inside a tier, `prefer_unrestricted()` (`:1671`) drops region-locked clips when a clip that plays everywhere exists, and `prefer_embeddable()` drops non-embeddable ones the same way.
- There is no per-country mapping. A country affects selection only through `highlight_alternatives.py`, which re-runs the same waterfall with `accept=` to keep only clips that play in a still-uncovered `LAUNCH_COUNTRIES` country, and appends them.

**Shared channels and playlists:**
- One `page_cache` dict per run, keyed `(playlist_id, page_token)` (`highlights_common.py:2793`; `fetch_highlights.py:454`; `backfill_highlights.py:399`). It is shared across fixtures, competitions and the alternatives pass. A club uploads feed used for both PL (1a) and UCL (1a), such as Arsenal's, is fetched **once per run per page**.
- Gameweek playlist lookups are cached per `(channel_id, matchday)` in `gw_playlist_cache`.
- **Across runs nothing is cached.** Every 5-minute run that reaches a source pages it again; the round backoff limits how often that happens.
- A broadcaster that serves several competitions through **different playlists** (CBS Sports Golazo: Serie A, UCL, UEL; TUDN USA: UCL, UEL, Copa) is several separate fetches, one per playlist. TNT Sports Football is read twice per run: its UEL playlist and its uploads for UCL.

**Backfill** (`backfill_highlights.py`) uses the same providers, the same `resolve_videos_for_fixture` and a per-run `page_cache`, with `SEASON_OVERRIDE` / `COMPETITION_FILTER` / `TIER4_RECHECK`. It does **not** call `apply_discovered_overrides()` (fetch does at `fetch_highlights.py:440`), so a backfill uses only the `sources.json` playlist ids.

---

## 5. Coverage and candidates today

There are four coverage ideas, all derived from the cache:

| Concept | File | Country-aware? | Writer |
|---|---|---|---|
| Covered = at least one clip | `highlights/summary.json` (`competitions[].gameweeks[].matches[].{home, away, covered, pending}`) | **No** | `generate_summary()` at the end of every fetch |
| Playable per country | `reports/country-coverage.json` (`countries`, `playable{CC}`, `competitions{slug:{competition, season, matches, finished, playable{CC}}}`), latest season per competition only | Yes, all 17 countries | `country_coverage.py`, every fetch, only when numbers change |
| Source health / registry | `reports/source-health/{season}/latest.json` | Yes, launch countries | weekly scan |
| Gaps + proposals | `reports/gap-finder/latest.json` (`gaps[]` per competition × country; `proposals[]`) | Yes, live + testing | daily Gap finder |

Today, from `country-coverage.json` (2026-12-07): 1,023 finished matches; playable in US 1,008, CA 975, GB 933, IE 925, ES 858, FR 856. Bundesliga plays in DE/AT/CH for only 4 of 108 matches, and Serie A in IT for 58 of 140.

**Channel candidate finder** (`scripts/find_channel_candidates.py`, `find-channel-candidates.yml`):
- **Trigger:** manual `workflow_dispatch` only. `_assert_not_incremental()` refuses an import from the incremental job.
- **Cap:** `--max-searches` (default `MAX_SEARCHES = 50`), clamped to 50% of `DAILY_QUOTA = 10,000`, so at most 50 `search.list` calls (5,000 units), plus a `channels.list` enrichment per 50 ids. It writes partial results with `search_cap_reached_not_searched` flags.
- **Who it searches:** only teams with no own channel, from `missing_channels[]` in `discovered-playlists.json` (or `compute_missing_channels`), in available competitions. EL/Copa are skipped. `--actionable-only` narrows to uncovered teams.
- **Call** (`:313-314`): `part=snippet, type=channel, maxResults=5, q="{team} official"`. There is **no `regionCode` and no `relevanceLanguage`**.
- **Output:** `highlights/channel-candidates.json` `{generated_at, estimated_search_units, candidates{comp}{team}[{channelId, channelTitle, url, thumbnail, subscriberCount, verified, score, evidence}], flags[]}`. The last run was 2026-08-24, with 3 PL teams (Coventry, Hull, Ipswich).
- **To go live:** the admin's Candidates tab → **Approve** writes `sources.json` `teams[team] = UC…` through the contents API (`approveCandidate`, `admin.html` about L2626). Nothing is approved automatically.

The **Gap finder** is the second candidate source:
- It proposes `channel` (from `@handle` probes via `channels.list`, ≤24 units), `alias`, `title_rule` and `date_window` fixes, scored by how many uncovered matches **per country** they recover (using `videos.list` region on the evidence).
- `channel` proposals are applied by hand: "Open in Channels" fills the field, then Save.
- Rejections go to `gap-rejections.json` (not created yet; it doesn't exist on `main`).

---

## 6. Single-country assumptions (file:line)

**Code**
| Where | Assumption |
|---|---|
| `scripts/highlights_common.py:260` | `_LAUNCH_FALLBACK = ["US","GB","CA","IE","ES"]`, used if `countries.json` is missing |
| `scripts/highlight_alternatives.py:137` | `LEGACY_COUNTRIES = ("US","GB","CA","IE","ES")`, what checks looked for before they recorded `countries` |
| `scripts/highlights_common.py:2849` + tier order (`:3111-3219`) | One waterfall per competition, stopping at the first tier. Broadcaster playlists (tier 4, mostly US) run before club channels. A US-only clip makes a match "covered" and the waterfall stops; other countries rely on the alternatives pass. |
| `scripts/highlights_common.py:1671` `prefer_unrestricted` | "Plays everywhere" beats "plays in a country", with no per-country view. A GB-only TNT clip is dropped within a tier when a global clip exists (harmless for coverage, but it removes a choice). |
| `scripts/highlights_common.py:3359` `generate_summary` | `covered` = any clip anywhere. The admin Coverage tab shows this. |
| `scripts/find_channel_candidates.py:313-314` | `q=f"{team_name} official"` (English word), no `regionCode` / `relevanceLanguage` |
| `scripts/highlights_common.py:1346` | UEL broadcaster playlists require the English word `highlights`; a Spanish or French broadcaster's `RESUMEN` / `RÉSUMÉ` would be refused |
| `scripts/highlights_common.py:1330`, `:1462` | Bundesliga channel requires `highlights` / `\| hl \|`; LaLiga channel requires `HIGHLIGHTS LALIGA` and refuses `RESUMEN` (a deliberate source rule, but English-only) |
| `sources.json:2653` `broadcasterChannels` | TNT requires `Champions League Highlights` (English) |
| `scripts/highlights_common.py:294` `COMPETITION_KEYWORDS` | Club-channel gate: English and brand terms only for UCL/UEL (`champions league`, `ucl`), no `liga de campeones` / `ligue des champions`. World Cup has `mundial`; Copa `copa`. |
| `scripts/highlights_common.py:1513`, `:1677`; `strip_region_restricted.py:6`; `highlight_alternatives.py:6,24,31`; `fetch_highlights.py:602` | Docstrings framing region locks as "US-only broadcaster" clips |
| `admin.html` about L3591 | `rights/{season}.json` season computed in the browser (August rule), a second copy of the season rule |
| `admin.html` about L3841 | `nextFetchTimeUTC()` assumes the old `0 */4 * * *` cron (stale, not country) |

**Data**
| Where | Assumption |
|---|---|
| `sources.json:206, 221, 229, 240, 271` | Labels `ESPN US`, `Bein Sport US`, `TUDN USA` (×3); `CBS Sport Golazo` (:211, 226, 237), `Fox Soccer` (:254, 268), `FOX sports` (:279), `Telemundo` (:282) are US rights holders with no country field |
| `sources.json` `playlists` | 24 broadcaster playlists, none tagged with a country. Only `broadcasterChannels` (1 entry) has `countries`. |
| `countries.json` | Fine (multi-country), but US is first and is the default "live" country |

**Docs**
| Where | Text |
|---|---|
| `README.md:2121` | "Country: add it to `LAUNCH_COUNTRIES` in `highlights_common.py`" (stale: it is now `countries.json`) |
| `README.md:2404` | "Initially live: US, GB, IE; testing: CA, ES" (FR is testing now) |
| `README.md:2412` | heading "Alternatives pass (clips that play outside the US)" |
| `README.md:2422` | "The summer tournaments have no non-US source, so they stay out of scope". The code includes them (`highlight_alternatives.py:106`, `ALT_COMPS` ∪ `SUMMER_TOURNAMENT_COMPS`), and ITV/RTÉ/TSN Euro playlists exist |
| `README.md:2685-2690` | "Only `playlistItems.list` is used … `search.list` is never called" (videos/playlists/channels.list are used; the candidate finder uses search.list) |
| `CLAUDE.md:60`, `README.md:2324, 2342, 2924, 3081` | Fetch cadence stated as every 4 h / 30 min / 15 min; it is about every 5 min |
| `README.md:2344-2360` | Directory tree without the `{season}/` level |
| `README.md` Files table | lists `clean-highlights.yml` / `clean-wrong-fixture-videos.yml`, which don't exist |

---

## 7. Region data today

Region by **channel** is mostly absent; region by **video** is stored.

| Kind | State | Values (distinct channels) |
|---|---|---|
| Channel home country (`channels.list` `snippet.country`) | **Absent.** Never fetched or stored. | — |
| Hand-entered countries on a configured source | **Stored for 1 channel:** `broadcasterChannels` TNT Sports Football | GB 1, IE 1 |
| Rights registry (`rights/*.json`, non-rejected entries with a `channel_id`) | **Stored, but not linked to fetching** | US 2, GB 3, IE 3, CA 3, ES 2, FR 1; 9 distinct channels in all. Only 2 of them are UC ids in `sources.json` (`competitions`/`teams`/`broadcasterChannels`); the others are broadcasters configured through playlist ids. |
| Rights registry entries per country (2026.json, 70 entries; 53 unverified, 17 approved) | stored | US 11, GB 17, IE 13, CA 11, ES 10, FR 8 |
| Playlist → owner channel | **Derivable** from `highlights/playlist-owners.json` (24 of 25 with a channel id) | no country |
| Per-source measured playability | **Derivable** from `reports/source-health/{season}/latest.json` `sources[].region.playable{CC}` (10 recent passing clips per source) | measured per launch country, weekly |
| Per-video region | **Stored** in every cached video (`region`) | 4,539 cached videos: 2,087 everywhere `{}`, 1,654 `allowed`, 798 `blocked`, none unchecked |

The most common per-video values:

| Videos | Region |
|---|---|
| 522 | `blocked` AT, CH, DE, LI, LU |
| 412 | `allowed` US |
| 289 | `allowed` CA, PR, US |
| 231 | `allowed` PR, US |
| 186 | `allowed` US + territories (AS, FM, GU, …) |
| 165 | `blocked` IT |
| 112 | `allowed` GB, GG, GI, IE, IM, JE |
| 98 | `allowed` CA, NZ |
| 87 | `blocked` FR |
| 78 | `allowed` FR |

A cached video **does not record its source channel or playlist**, only `tier_used`, so the region cannot be summed per channel from the cache. Country is never inferred from title language anywhere in the code, and this audit doesn't either.

---

## 8. Cache output contract

**Highlights:** `highlights/{slug}/{season}/{stem}.json`, where stems are `gameweek-N` (leagues), `matchday-N` / knockout stems such as `round-of-16`, `final` (UCL/UEL/tournaments). Seasons on disk: leagues/UCL/UEL 2025 and 2026; `world-cup/2026`, `euro-cup/2024`, `copa-america/2024`.

```json
{
  "competition": "Champions League", "gameweek": "MD1", "stem": "matchday-1",
  "generated_at": "2026-11-23T19:41:16Z",
  "matches": [{
    "match_id": 575323, "home_team": "Club Brugge KV", "away_team": "Aston Villa FC", "date": "2026-09-08",
    "videos": [
      {"video_id": "XgqVXSOGtCw", "title": "Club Brugge vs. Aston Villa: Extended Highlights | … | CBS Sports Golazo",
       "published_at": "2026-09-08", "tier_used": 4, "region": {"allowed": ["US"]}},
      {"video_id": "qGuzPjLDOiI", "title": "… | UEFA Champions League Highlights", "published_at": "2026-09-08",
       "tier_used": 4, "region": {"allowed": ["GB","GG","GI","IE","IM","JE"]}},
      {"video_id": "oYk-00x8NxQ", "title": "CLUB BRUGGE - ASTON VILLA | HIGHLIGHTS | …", "published_at": "2026-09-09",
       "tier_used": 1, "region": {}}
    ],
    "alternatives": {"checks": 2, "last": "2026-11-23T19:26:06Z", "sources": "48af5e53cc",
                     "covered": ["US","GB","CA","IE","ES"]}
  }]
}
```

- Match keys seen across the cache: `match_id, home_team, away_team, date, videos, home_crest, away_crest, alternatives`.
- Video keys: `video_id, title, published_at, tier_used, region`.
- `alternatives` keys: `checks, last, sources` (fingerprint), `covered`, `countries` (what the check looked for), `clubs` (club channels searched).

**Fixtures:** `fixtures/{slug}/{season}.json` for the 5 leagues (2025, 2026), plus `fixtures/seasons.json` (`seasons{slug:[years]}, tournament_archives{ucl,uel}, events{}`).

```json
{"competition": "Premier League", "season": 2026, "generated_at": "2026-12-08T13:56:08Z",
 "fixtures": [{"match_id": 560542, "group": "", "matchday": 1, "sourceRound": "Gameweek 1",
   "homeTeam": {"id": 57, "name": "Arsenal FC", "shortName": "Arsenal", "tla": "ARS", "crest": "https://crests.football-data.org/57.png"},
   "awayTeam": {"id": 1076, "name": "Coventry City FC", "shortName": "Coventry City", "tla": "COV", "crest": "…"},
   "score": {"fullTime": {"home": 3, "away": 0}, "winner": "HOME_TEAM"},
   "status": "FINISHED", "utcDate": "2026-08-21T19:00:00Z", "lastUpdated": "2026-12-08T00:20:30Z"}]}
```

Fixtures and tournament records also carry `video_id` + `video_options[{video_id, region}]` when a match has a clip. `video_options` appears only when some clip is restricted (`video_options()`, `highlights_common.py:1644`).

**Tournaments:** `tournament-groups/{slug}.json` (current: `generated_at, slug, standings, matches, groupMatches`) for world-cup, euro-cup, copa-america, ucl, uel. Per-season archives exist only for `tournament-groups/ucl/{2025,2026}.json` and `uel/{2025,2026}.json`.

**Others:**
- `home-index/{YYYY-MM}.json` + `index.json` (items carry `videoId` + `videoOptions[{videoId, region}]`)
- `standings/{slug}/{season}.json`
- `results/` ledger
- `push-events/`

**Is `contentDetails.regionRestriction` stored per video?** Yes, as the compact `region`:
- `{}` = everywhere
- `{"allowed":[…]}` = only there (`[]` = nowhere, also used for deleted or private videos)
- `{"blocked":[…]}` = everywhere but there
- absent = not checked

It comes from the matcher's own `videos.list` call for new clips. Cached clips without it are filled by `scripts/video_regions.py` (`fill_missing_regions`, ≤10 units / 500 videos per fetch run, newest season first). It records the state at check time and is **not refreshed** afterwards; only the weekly scan samples current state per source. `embeddable` is used to filter but is not stored.

---

## 9. Flutter app dependencies

**Path used:** `D:/Projects/01_ReFoot/Claude_Code_ReFoot/refoot_flutter` (the live repo). The prompt's `C:\Users\mattd\AndroidStudioProjects\refoot_flutter` was not used. It was grepped read-only, with no changes and no formatting. All refoot-config reads go to `https://raw.githubusercontent.com/mattdltvt5/refoot-config/main/…`. No Cloud Function reads refoot-config.

| refoot-config file | Dart reader (file:line) | Fields read |
|---|---|---|
| `sources.json` | `lib/services/team_cache_service.dart:60, :87` | `_updated` (7-day freshness), `teamLists[comp][].{id, name, tla, crestUrl}`, `teamPalettes{id:{primary, secondary}}`. **No channel, playlist or broadcaster keys.** |
| `countries.json` | `lib/services/supported_countries.dart:37, :82-91` | `countries[].{code, name, status}`, keeping only `status == "live"` |
| `reports/country-coverage.json` | `lib/services/country_coverage.dart:60, :104-111` | `competitions{slug:{season, finished, matches, playable{CC}}}` |
| `highlights/{slug}/{season}/{stem}.json` (per round) | `lib/services/highlights_cache_service.dart:61, :115-179` | `matches[].{home_team, away_team, date, videos, home_crest, away_crest}`; `videos[].{video_id, published_at, tier_used}` (best = lowest `tier_used`, then earliest) |
| `highlights/{slug}/{season}/gameweek-N.json` | `lib/services/league_fixtures_cache_service.dart:207-232` | `matches[].{match_id, videos}`; `videos[].video_id`, `videos[].region.{allowed, blocked}` via `VideoOption.fromJson` (`lib/models/video_option.dart:51-65`, which also accepts `videoId`) |
| `fixtures/{slug}/{season}.json` | `league_fixtures_cache_service.dart:149, :261, :274`; `team_roster_service.dart:160` | `generated_at`, `fixtures[]` → `GroupMatch.fromJson` (`lib/models/group_match.dart:265-292`): `group, matchday, sourceRound, homeTeam/awayTeam.{id, name, shortName, tla, crest}, score.fullTime.{home, away}, score.winner, status, utcDate, match_id, video_id, video_options[].{video_id, region}` |
| `fixtures/seasons.json` | `lib/services/season_manifest.dart:23-37` | `seasons, tournament_archives, events` |
| `tournament-groups/{slug}.json`, `…/{slug}/{season}.json` | `team_cache_service.dart:143-145, :218-219` | `generated_at, standings, matches[].{stage, status, score.fullTime,…}, groupMatches`, `video_options` |
| `home-index/index.json`, `home-index/{YYYY-MM}.json` | `lib/services/home_index_cache_service.dart:67, :94` | `competitions[].{slug, name}, current_season, months`; `dates` → `competition, name, matches[]` (`homeScore, awayScore, status, utcDate, match_id, videoId, videoOptions`) |
| `standings/{slug}/{season}.json` | `lib/services/standings_cache_service.dart:50` | `generated_at` (2-day freshness), `standings` |
| `events/{slug}/{season}.json` | `lib/services/events_cache_service.dart:33` | `events` (the folder doesn't exist on `main`: Copa events are dormant) |
| `team-display-names.json` | `lib/services/team_names.dart:26` | `teams{id:{display}}` |
| `standings-zones.json` | `lib/services/standings_zones.dart:124` | `competitions{}.standings_zones…` |

**Never read by the app:** `team-aliases.json`, `alias-rejections.json`, `gap-rejections.json`, `rights/`, `results/`, `highlights/summary.json`, `channel-candidates.json`, `alias-candidates.json`, `discovered-playlists.json`, `playlist-owners.json`, any channel or playlist id, and the `alternatives` / `title` fields. Season rule: `SeasonDateCalculator.currentSeasonYear()` (`lib/services/season_date_calculator.dart:73-86`): August rollover in UTC for leagues/UCL/UEL; Euro/Copa cycle 2024 + 4k; World Cup 2022 + 4k.

---

## 10. Web Admin today (`admin.html`, 5,650 lines)

**Access:**
- Firebase Google sign-in with `{pat, yt}` kept in Firestore `adminSecrets/{uid}`, or a local vault: `localStorage.rf_vault`, AES-GCM-256 with a PBKDF2-SHA-256 key (210k iterations) from a passphrase that is never stored.
- No data loads until unlocked.

**Tabs** (`nav.main-tabs`, L1763). The active tab is kept only in `location.hash`; there is no other cross-tab state.

| Tab | Shows | Filters / sorting | Loads |
|---|---|---|---|
| **Coverage** (`#coverage`) | Fetch log (last run + additions); next fetch (stale 4 h assumption, L3841); Pipeline runs (one row per `pipeline-jobs.json` job, last run from the unauthenticated Actions API: OK / Running / Overdue / Failed / Paused); coverage bars per competition (Leagues / International), expandable to gameweeks and matches (covered / awaiting / missing + "Open config") | One per-competition "N missing" toggle: a CSS class `filter-missing` (show/hide), not saved. Fixed `COV_GROUPS` order. **Not country-aware.** | `highlights/summary.json`, `highlights/fetch-log.json` (raw CDN), `pipeline-jobs.json` (relative Pages copy), Actions runs API |
| **Candidates** (`#candidates`) | Per team: ranked candidates (avatar, title, subscribers, verified, score, evidence, Open on YouTube, Approve / Use this instead), flags note | Pending / Approved sub-tabs: re-render from the JS object (`setCandTab` L2392, predicate `isTeamApproved` = `teams[team]` set). Skip is session-only. Competitions and teams sorted A–Z. | `highlights/channel-candidates.json` (raw) |
| **Alias** (`#aliasgaps`) | Alias cards (team, competition, token, current tokens, up to 3 video thumbnails), Approve / Reject; plus "From the Gap finder" alias cards with a dry-run "Plays in …" check | Pending / Completed (re-render). Completed: newest first, substring search (more than 5 items), pages of 20, two-tap Undo. | `highlights/alias-candidates.json`, `reports/gap-finder/latest.json` (raw); `team-aliases.json`, `alias-rejections.json` (contents API when signed in, `readConfigJson` L2730) |
| **Countries** (`#countries`) | Table: Country, Status select (live / testing / hidden), All, one % column per competition (`playable/finished`), Registry (approved / total). Gap finder: meta line, gap table (Competition, Country, Uncovered, Fixable, Pending, Rights, No clip, Not scanned), proposal cards (recovers per country, evidence with region, Approve alias / Reject / Open in Channels / Dismiss) | Countries sorted by status then name, no filter; full-screen mode. Gap finder Pending / Completed as for Alias. | `countries.json`, `gap-rejections.json` (contents API); `reports/country-coverage.json`, `rights/{season}.json`, `reports/gap-finder/latest.json` (raw) |
| **Channels** (`#channels`) | Per competition (accordion, one open): Official Channel input; broadcaster rows (label + playlist ids; drag / touch / keyboard reorder, delete with Undo, add); team rows (Channel = global `teams[name]`, Playlist = `teamPlaylists[comp][name]`); Add team. `@handle` → UC via the YouTube `channels.list` with the admin's own key. | No filters; teams sorted A–Z | `sources.json` via the **contents API** (sha kept in `fileSha`) |

**Editing mechanism:** browser → GitHub **contents API PUT** with the user's PAT, straight to `main`, with **no `[skip ci]`**, so every edit runs `pages.yml` and `run-tests.yml`.

| Action | File | Function | Conflict handling |
|---|---|---|---|
| Channels Save | `sources.json` | `saveData` → `collectData` (spreads `...sourcesData`, so `broadcasterChannels`, `teamLists`, `teamPalettes` survive) → `writeSources` | sha from load; **no retry** (409 → toast) |
| Broadcaster reorder | — | `triggerTier4Recheck`: dispatches `backfill-highlights.yml` with `tier4_recheck` | — |
| Approve candidate | `sources.json` `teams[team]` | `approveCandidate` | fresh read, one retry |
| Approve / reject / undo alias | `team-aliases.json` / `alias-rejections.json` | `approveAlias`, `rejectAlias`, `undoAliasDecision` | `ghReadJson` → `ghWriteJson`, one retry |
| Reject / undo gap proposal | `gap-rejections.json` | `rejectGapProposal`, `undoGapRejection` | same |
| Save country statuses | `countries.json` | `saveCountryStatuses` | same |

**How filters work:** all client-side. There are re-render predicates over in-memory JS objects (Candidates, Alias, Gap finder, Completed search) and one CSS class toggle (Coverage "missing"). There are no URL parameters and no `localStorage` for selections; `localStorage` holds only the vault and the `rf_explain_*` disclosure states.

**Not editable in the admin:** `broadcasterChannels`, the rights registry, title rules, `TEAM_TITLE_ALIASES` (code), `pipeline-jobs.json`. Broadcaster rows have **no country field**.

---

## 11. Rule violations and open questions

| Rule | Status | Evidence |
|---|---|---|
| YouTube uses `playlistItems.list`, plus `videos.list` for audits | **Partly broken** | `videos.list` runs on the hot path (`fetch_video_details`, every candidate batch) as well as in audits. `playlists.list` is used by `find_gameweek_playlist` (every fetch), `discover_season_playlists`, `verify_playlist_owners`, `discover_playlists_readonly`. `channels.list` is used by the Gap finder probes, the candidate enrichment and **the admin in the browser** (`resolveChannelUrl`, user's key). Keyless watch-page scraping: `strip_region_restricted.py:64`, `prune_non_embeddable.py:56`. |
| `search.list` only in the manual, hard-capped, propose-only candidate finder | **Holds** | only `find_channel_candidates.py:73, :313`; manual; ≤50 calls; writes proposals only. But its units are not tracked against the shared day (section 1). |
| API-Sports only from scheduled jobs | **Holds in spirit, wording off** | Called only from `sync_copa_tournament.py`, `backfill_copa_america.py`, `backfill_copa_events.py`, `diagnostics/apisports_probe.py`. Today **all are manual** (the Copa cron is commented out). Never from fetch (`SCHEDULED_JOBS_ONLY` skip) or the app. |
| YouTube and API-Sports quotas tracked separately | **Holds**, with a YouTube gap | `quota-tracker.json` vs `apisports-quota-tracker.json`. Within YouTube, 9 of the 11 spending workflows don't feed the shared tracker. |
| Data per season as `{type}/{slug}/{season}.json` | **Mostly** | Follows it: `fixtures/`, `standings/`, `highlights/{slug}/{season}/{stem}.json` (one level deeper, per round), UCL/UEL tournament archives. Breaks it: current `tournament-groups/{slug}.json` (flat; WC/Euro/Copa have no per-season file); `home-index/{YYYY-MM}.json` (by month); `reports/country-coverage.json` (latest season only, history overwritten); `highlights/channel-candidates.json`, `alias-candidates.json`, `reports/gap-finder/latest.json` (single files); `rights/{season}.json` (no slug, which is reasonable for config). |
| The app reads cache only | **Mostly** | Everything from raw GitHub, except `lib/services/football_data_service.dart` calling football-data through the `/api/**` proxy (`:10, :36-115`) as a fallback for teams, group standings and knockouts (`competition_detail_screen.dart:39`, `tournament_detail_screen.dart:224, 362-363, 453, 461`). Plus `/api/country` for the viewer's country. No YouTube or API-Sports calls. |

**Channels serving several competitions or countries:**
- **CBS Sports Golazo:** Serie A, UCL, UEL; separate playlists; US.
- **TUDN USA:** UCL, UEL (3 ids), Copa; US.
- **DAZN Football:** UCL, UEL; CA/NZ-allowed clips.
- **TNT Sports Football:** UEL playlist + UCL uploads; GB/IE.
- **Fox Soccer:** Euro, Copa. **TSN:** Euro, Copa; CA.
- **Bundesliga:** the official channel `UC6UL29enLNe4mqwTfAyeNuw` is both the tier-2 competition channel and the owner of the tier-4 "Bundesliga TV" playlist (`playlist-owners.json`).
- **Orphan owner entry:** `playlist-owners.json` also holds an SBS Sport (AU) World Cup playlist, `PLNuJDkj3zBvPVhoKC6Oq8j4w7AH9l-ejG`, that is not in `sources.json`.
- **Club channels (`teams`) are global by team name**, so one club channel serves its league and UCL/UEL (and national-team channels serve WC/Euro).
- **One broadcaster, several countries:** ITV (GB, plus the Crown Dependencies), and DAZN (CA + NZ).
- **The registry lists a holder per country**, so the same channel can appear in several entries (GB and IE for TNT).

**How tournaments are keyed and scoped:**

| Competition | Kind | Season key |
|---|---|---|
| UCL (`ucl`), UEL (`uel`) | Club competitions | August season like leagues (`season_utils.current_season`); 2026 = 2026/27 |
| WC (`world-cup`, 2026), Euro (`euro-cup`, 2024), Copa (`copa-america`, 2024) | Summer tournaments (`SUMMER_TOURNAMENT_COMPS`, `highlights_common.py:1839`) | Edition year from `SUMMER_TOURNAMENT_CYCLE` (`:1848`), never cut by the August window. The Dart rule matches. |

- **Match-level date window:** `VIDEO_WINDOW_DAYS = 3` (publish within 3 days of the match), or 7 for curated playlists. This is not a season filter.
- **The Gap finder's `date_window` class** proposes widening that per-source window.
- **Scope:** UEL is TheSportsDB-sourced. Copa is API-Sports-only and paused. Euro and Copa are 2024 archives.

**Open questions:**
1. Nine YouTube jobs spend outside the shared tracker. Should every YouTube job record its spend in a single ledger, as fetch does?
2. `detect-alias-gaps` is given an 8,000-unit ceiling. Is that intended, or should it have a small fixed budget like the Gap finder's 150?
3. `pipeline-jobs.json` leaves out four scheduled jobs. Should they be monitored?
4. Should rights-registry channels feed fetching, or stay documentation? Today the same channel appears in `rights/`, `sources.json`, `playlist-owners.json` and `broadcasterChannels`, with no shared id.
5. `backfill_highlights.py` doesn't apply `discovered-playlists.json`. Is that intended?
6. Region data is captured once and never refreshed. Should the weekly scan re-check cached clips?
7. Should admin edits carry `[skip ci]`? Pages rebuilds on every config save.
8. The app's football-data proxy fallback breaks "cache only". Should it be kept as an emergency path or removed?
9. `-X ours` in three workflows discards fresh output on a conflict. Is that a bug?
