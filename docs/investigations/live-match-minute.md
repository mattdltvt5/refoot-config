# Live match minute ("67'") on live match cards — investigation

Date: 2026-12-13. Read-only investigation: no production code, workflow or config was changed. The
only write is this file.

## TL;DR

- **No provider gives us a live minute today.** On our plans, football-data.org leaves the `minute` /
  `injuryTime` fields out of its responses. We checked every verbatim football-data match object the
  pipeline committed during live World Cup 2026 games (54 commits): the key never appears. API-Sports
  has `fixture.status.elapsed`, but our account is suspended, and the free tier only covers seasons
  2022 to 2024 in any case. TheSportsDB's free key has no live scores.
- **The cache stores no match-timing field beyond `utcDate` (kickoff), `status` and `lastUpdated`.**
  Knockout tournament files also carry `score.duration` and `halfTime`. No period start times exist
  anywhere.
- **The brief's "4-hour cadence" is out of date.** `fetch-highlights.yml` is dispatched every ~5 minutes
  by cron-job.org. Over Dec 5 to 13, the gap between data commits had a median of 5.0 min and a p90 of
  10.1 min. The "~4 hours" wording survived in comments in `sync_tournaments.py` and
  `fetch-highlights.yml` until PR #189 corrected them.
- **The free feed's status changes are late and patchy.** A match first shows LIVE a median 11.7 min
  after kickoff. PAUSED (half-time) shows up in only 16 of 89 domestic-league matches, a median
  ~62 min after kickoff, which is when real half-time is ending. FINISHED lands a median 127 min after
  kickoff, 10 to 30 min after the final whistle.
- **Recommendation: Option A, a client-side estimate from the cached kickoff and the device clock,
  with coarse labels where the clock can't know (`45+'`, `HT`, `90+'`, `ET`, `Pens`).** It costs 0
  API calls and 0 commits, and it keeps the app-reads-cache contract. It is accurate to about ±2 min in
  the first half and about ±5 min (typically −3 to +6) in the second, and it is shown only on cards
  that are already LIVE. Options B and C add nothing on the current plans: there is no minute to
  write, and the provider's own lag dwarfs our pipeline lag.
- **One blocker to clear first.** The Flutter design spec says *"Do not compute, estimate or fetch a
  minute"* (`refoot_flutter/docs/design/fixture-lists-spec.md` §9 and the R2-21 note). It also says
  "a row shows a minute only if a later decision adds one". Option A needs that explicit decision
  before any Flutter work.

---

## 1. What each provider receives and what the pipeline writes

Provider layer: `scripts/fixture_providers.py`. The base class `FixtureProvider` (line ~594) has
`get_fixtures`, `competition_fixtures`, `competition_full_season`, `get_standings` and
`get_tournament_groups`, each gated by `supports(capability)`. The protocol has no timing fields of its
own: each provider shapes football-data-style dicts.

There are three providers, not two. Competition → provider comes from `COMPETITION_CONFIG` in
`scripts/highlights_common.py`:

| Competition | Provider | Cache file the app reads |
|---|---|---|
| Premier League, LaLiga, Serie A, Bundesliga, Ligue 1 | `FootballDataProvider` | `fixtures/{slug}/{season}.json` + `home-index/{season}/{YYYY-MM}.json` |
| Champions League, World Cup, Euro | `FootballDataProvider` (via `sync_tournaments.py`) | `tournament-groups/{slug}/{season}.json` + home-index |
| Europa League | `TheSportsDBProvider` (football-data's free tier answers 403 for UEL) | `tournament-groups/uel/{season}.json` + home-index |
| Copa América | `ApiSportsProvider` (scheduled jobs only, paused until 2028) | `tournament-groups/copa-america/2024.json` |

### 1a. FootballDataProvider (football-data.org v4, free plan)

**What the raw `/v4/competitions/{code}/matches` response contains on our plan.** This was verified
from cached verbatim objects, which needed no API call. `sync_tournaments.py` writes knockout match
objects verbatim (`{**m, "video_id": ...}`), so `tournament-groups/ucl/2025.json` and
`tournament-groups/world-cup/2026.json` are real free-tier responses. A live copy, the World Cup final
at commit `22e6adca9b7`, 2026-07-19, has these keys:

`area, awayTeam, competition, group, homeTeam, id, lastUpdated, matchday, odds, referees, score, season, stage, status, utcDate`

Its `score` holds `winner, duration (REGULAR|EXTRA_TIME|PENALTY_SHOOTOUT), fullTime, halfTime`, plus
`regularTime / extraTime / penalties` once they apply.

Timing-related fields received: `utcDate` (scheduled kickoff), `status`, `lastUpdated` (football-data's
last change), `score.duration` and `score.halfTime`. **No `minute`, `injuryTime` or period start
time.**

**What the pipeline writes:**
- `fixtures/{slug}/{season}.json` (`FootballDataProvider._normalize_artifact`): `utcDate`, `status`
  (passed through `sanitize_status`), `status_normalized`, `lastUpdated`, and `score.fullTime` (+
  `winner` when FINISHED). `duration` and `halfTime` are **dropped** for league fixtures.
- `tournament-groups/ucl|world-cup|euro-cup/{season}.json`: knockout `matches` are verbatim, so they
  keep `duration` and `halfTime`. League-phase or group `groupMatches` are reduced to `utcDate`,
  `status`, `status_normalized`, `lastUpdated` and `score.fullTime`.
- `home-index/{season}/{YYYY-MM}.json` (flat shape, `build_home_index.py`): `utcDate`, `status`,
  `status_normalized`, `homeScore`, `awayScore`. **No `lastUpdated`, `duration` or `halfTime`.**

### 1b. ApiSportsProvider (API-Sports v3, free plan)

- Fixtures: `_normalize` reads `fixture.date` and keeps only `date[:10]`, so the kickoff *time* is
  dropped. It also reads `fixture.status.short` → `status` / `status_normalized`, plus `goals` and
  `score.*`.
- Events: `get_events` → `_normalize_events` keeps `time.elapsed` → `minute` and `time.extra` →
  `extra` per goal or card. That is the only "minute" in the codebase, and it is **per event, not a
  live clock**. It is dormant (Copa events are blocked on the suspension).
- Not read: `fixture.status.elapsed` (the live minute in API-Sports' fixture object),
  `fixture.periods.first / second` (period start times) and `fixture.timestamp`.
- Plan reality (module docstring and README "API-Sports free-tier constraint"): 100 requests/day,
  seasons 2022 to 2024 only (`_FREE_TIER_SEASON_MAX = 2024`). A 2025+ season gets a paywall error. The
  account is **suspended** (`pipeline-jobs.json` → `sync-copa-tournament.yml`: "API-Sports account
  suspended"). So API-Sports can't contribute a live minute for any current competition, whatever
  fields it has.

### 1c. TheSportsDBProvider (UEL, free key "123")

- Cached event fields (`_TSDB_EVENT_FIELDS`): `strTimestamp`, `dateEvent`, `strTime` (kickoff),
  `strStatus` (1H / HT / 2H / ET / P / FT...), `strPostponed` and scores. **No progress or minute
  field is requested or cached.**
- The module comment says: "no live scores on the free key, so statuses can arrive late".
  TheSportsDB's pricing page puts "2 min livescore" on the $9/mo tier and above only.
- Written as football-data-shaped `tournament-groups/uel/{season}.json`: `utcDate`, `status`
  (HT/BT → PAUSED, everything in play → IN_PLAY), `status_normalized`, `score` with
  `duration`/`halfTime` keys, and `lastUpdated: null`.

### 1d. Cache contents confirmed

A scan of all 49 `fixtures/`, `tournament-groups/`, `home-index/` and `results/` JSON files found
these timing-related keys: `utcDate`, `status`, `status_normalized`, `lastUpdated`, and
`score.duration` / `halfTime` / `regularTime` / `extraTime` / `penalties` (knockout and UEL only).
**There are no `minute`, `elapsed`, `injuryTime`, `extra` or period keys anywhere.** Example: LaLiga
Levante v Alavés, KO 2026-12-12T13:00Z, as committed while live:

```json
{"match_id": 564782, "status": "IN_PLAY", "status_normalized": "live",
 "utcDate": "2026-12-12T13:00:00Z", "lastUpdated": "2026-12-12T14:14:02Z",
 "score": {"fullTime": {"home": 2, "away": 0}}}
```

## 2. Provider docs vs. our plan tiers

| Provider | Live minute field (docs) | On our plan? | Evidence |
|---|---|---|---|
| football-data.org v4 | `minute`, `injuryTime` on the Match resource; no period start times | **No.** Free plan = "Scores delayed", 10 calls/min. "Live scores" start at "Free w/ Livescores" (€12/mo, 20 calls/min) | docs.football-data.org/general/v4/match.html, football-data.org/pricing. 54 live World Cup commits with verbatim objects: no `minute` / `injuryTime` key ever |
| API-Sports v3 | `fixture.status.elapsed` (+ `extra`), `fixture.periods.first/second` | **No.** Account suspended, and free covers 2022 to 2024 only | api-football.com docs returned 403 to our fetch, so the field names come from the repo (`_normalize_events` reads `time.elapsed` / `time.extra`, test fixture `scripts/tests/test_copa_events.py`) and a secondary source. Not verified first-hand this session |
| TheSportsDB | Livescores on paid tiers ("2 min livescore") | **No.** Free key, no live scores | thesportsdb.com/pricing, module comment |

Paid-tier-only: the football-data `minute` / `injuryTime`, as far as the docs and our cached free
responses show. The docs example is a finished match, so the docs don't say whether `minute` is
filled while live on paid tiers. TheSportsDB livescores are paid-tier only. Every API-Sports field is
out of reach while the account is suspended.

football-data quirks seen in the cache that matter for any minute logic:
- `EXTRA_TIME` / `PENALTY_SHOOTOUT` **never appear as `status`** (also noted in
  `STATUS_NORMALIZED` comments). During the 2026 World Cup final, extra time showed as
  `status IN_PLAY/PAUSED` with `score.duration: "EXTRA_TIME"`. The duration flickered
  `EXTRA_TIME` ↔ `REGULAR` between runs, even after FINISHED.
- During the World Cup (Jun to Aug 2026) football-data also served a raw **`"LIVE"`** status on match
  objects (last seen in the cache 2026-08-25). Since the 2026-11-04 `sanitize_status` change, an
  unknown status is published as SCHEDULED with no score. PR #189 (2026-12-14) now publishes `LIVE` as
  `IN_PLAY`. See follow-ups.

## 3. Measured behaviour of the live data we already publish

Method: replayed every `origin/main` commit touching the five league fixture files and
`tournament-groups/ucl|uel/2026.json` from 2026-12-05 to 2026-12-13 (1,836 commits). For each match,
recorded when its status or score changed in the published cache, relative to scheduled kickoff. No
API calls. Script kept outside the repo.

| | Leagues (FD, 89 matches) | UCL (FD, 18) | UEL (TheSportsDB, 18) |
|---|---|---|---|
| First LIVE in the cache (commit − KO) | median 11.7 min (6.5 to 26.6; one outlier at 107) | median 7.1 (6.6 to 11.7) | median 26.6 (16.7 to 51.7) |
| football-data `lastUpdated` of that first live copy − KO | median ~9.7 min | median 6.3 | n/a (null) |
| PAUSED ever shown | **16 of 89** | 9 of 18 | 16 of 18 |
| First PAUSED seen (commit − KO) | median ~62 min (56.6 to 76.6) | median 56.7 | median 56.5 |
| FINISHED in the cache (commit − KO) | median ~127 min (107 to 142) | median 121.9 | median 146.8 |
| Commit − football-data `lastUpdated` | median ~2.5 min, max ~18 | median 1.2 | n/a |
| Gap between data commits (all) | median 5.0, p90 10.1, p99 39.7, max 60.0 min | | |

What the measurements mean:
- The free feed updates in **batches roughly every 5 min**: `lastUpdated` values cluster at the same
  second across leagues, e.g. 14:14:02 and 14:14:03. Our pipeline then adds ~2.5 min. The scores are
  "delayed", and the *status transitions* lag far more than the scores do.
- Half-time is **not** a usable signal. Real half-time runs from about KO+47–50 to KO+62–66. PAUSED,
  when it appears at all, appears around KO+57–76 and sometimes flickers back (Levante v Alavés:
  PAUSED at +61.6, IN_PLAY at +66.5 with the same `lastUpdated`, PAUSED again at +71.4).
- The end of the match lags by 10 to 30 min. The card stays LIVE well after the final whistle, and the
  app correctly never infers the end from the clock.
- The existing app audit agrees: a game is confirmed in play 7 to 17 min after kickoff
  (`kUnderwayWindow` comment, 52 matches, 2026-11-04).

End-to-end, the app sees a cache change **~2.5 min after football-data** (median) plus up to its own
45 s poll. `FreshnessController.kInterval` = 45 s runs only while a live-window match is visible, and
its refresh reads are cache-busted with `?_=<ms>` (`lib/services/cache_bust.dart`), so the
raw.githubusercontent ~5-min CDN cache is bypassed on refresh. A first load without cache-busting can
be up to ~5 min old.

## 4. The Flutter side today (refoot_flutter, `master`)

- **Live gate:** `kLiveStatuses = {'IN_PLAY', 'PAUSED'}` (`lib/models/knockout_match.dart:67`).
  `matchCardState()` (`lib/widgets/group_match_card.dart:84`) returns `live` only for those statuses
  (interrupted and disrupted come first). `GroupMatch.stateBucketAt(now)`
  (`lib/models/group_match.dart:222`) also counts `isUnderway` (kicked off < 45 min ago, no live data
  yet) under the Live *filter*, not as a LIVE card. A past-kickoff match with no live status shows
  "Started <time>".
- **A minute slot already exists.** `GroupMatchCard.liveMinute` (`String?`) is drawn under LIVE in
  `_buildLive` with `kt.matchStatusStyle(theme).copyWith(color: cs.error)` inside a `FittedBox`. Its
  doc comment says: "The app never computes or estimates one: it is a slot for data that carries it."
  Only the component gallery and tests pass a value (`"67'"`).
- **The spec forbids it today:** `docs/design/fixture-lists-spec.md` §9 "Live minute: UI slot only.
  Do not compute, estimate or fetch a minute", and the R2-21 note "a row shows a minute only if a
  later decision adds one".
- **What a card has at render time (`GroupMatch`):** `status`, `statusNormalized`, `utcDate`
  (scheduled kickoff, UTC string), `homeScore` / `awayScore`, `winner`, `matchId` and `videoId`.
  `KnockoutMatch` also has `kickoffUtc` and reads `score.duration` only for `penaltiesResult`.
  **Not carried:** `lastUpdated`, `score.duration` (for GroupMatch), `halfTime`, the file's
  `generated_at`, and when the data was fetched. Home-index entries don't contain `lastUpdated` or
  `duration` at all.
- `GroupMatchCard` is a `StatelessWidget`. A ticking minute needs a periodic rebuild while a LIVE row
  is visible. The 45 s `FreshnessController` tick, or a similar ≤60 s ticker, is enough.
- The vocabulary test (`test/fixture_list_hardness_test.dart`, "every status a card can show is in the
  vocabulary") lists LIVE, Started, Highlight soon, TBC, times, days and the called-off labels. Its
  comment mentions "an optional minute", but no minute pattern is in `allowed`. Any minute strings
  must be added there.

## 5. Options

Two fixed rules apply to every option. The live gate stays `{IN_PLAY, PAUSED}`. `score.duration`
only shapes the label, never liveness.

### Option A: client-side estimate from cached kickoff + device clock

`t = now − utcDate` (UTC, minutes), shown **only when the card is already LIVE** (status IN_PLAY or
PAUSED), kickoff known, not time-TBC, and 0 ≤ t ≤ 180. Suggested mapping, with constants to calibrate
before shipping:

| Condition | Label |
|---|---|
| `duration == PENALTY_SHOOTOUT` | `Pens` |
| `duration == EXTRA_TIME` (IN_PLAY or PAUSED) | `ET` (no number: ET start can't be placed from the clock) |
| PAUSED and 40 ≤ t ≤ 75 | `HT` |
| PAUSED otherwise (e.g. break before extra time: WC final PAUSED at +142) | no minute (LIVE only) |
| IN_PLAY, t ≤ 45 | `⌊t⌋+1'` (1' to 45') |
| IN_PLAY, 45 < t < 49 | `45+'` |
| IN_PLAY, 49 ≤ t < 64 | `HT` (clock-inferred: the feed's PAUSED is missing in 82% of league games and late in the rest) |
| IN_PLAY, t ≥ 64 | `45 + (t − 64) + 1'`, capped: past 90 → `90+'` |

The constants assume ~4 min first-half stoppage and a 15 min break. Second-half minute = t − 19.

- **Halftime:** clock-inferred window `HT` from 49 to 64. It is wrong only when first-half stoppage
  is unusually long or short. Boundaries are ±4 min.
- **Added time:** shown as `45+'` / `90+'` with no number. The real added minutes aren't knowable
  without a provider minute.
- **Delayed kickoff:** the whole estimate shifts by the delay. A 10 min late start shows 10 min ahead
  all match. The cache has no "actual kickoff" field: `utcDate` is scheduled, and the first-LIVE
  commit at ~+12 min is too coarse to correct it.
- **Second-half restart:** placed by the constant, not observed. Error = (actual first-half stoppage
  − 4) + (actual break − 15) + kickoff delay, typically −3 to +6 min.
- **After the final whistle:** FINISHED reaches the cache 10 to 30 min late, so the card shows `90+'`
  in that gap. That is honest, and the minute never counts into "90+25".
- **Before the first LIVE:** the card says "Started <time>" for the first ~7 to 27 min, with no
  minute. The minute appears together with LIVE at around `12'`.
- **Device clock:** phones are NTP-synced, so skew is negligible. Desktops can be off by minutes: an
  optional guard is to compare with the HTTP `Date` header of the cache read the app already makes,
  which needs no extra request.

**Accuracy:** ±1 to 2 min in the first half if the kickoff was on time. ±5 min typical in the second
half (−3 to +6). Worst case ±10 to 15 min with a delayed kickoff or very long stoppages. **Freshness:**
continuous, because it is computed on the device each tick (≤60 s). It is not limited by the
pipeline, but the label only appears and disappears with the cache's LIVE and FINISHED, which lag as
measured in §3.

### Option B: the pipeline writes the provider's minute field

- **Under the cadence in the brief (4 h): useless.** A minute would be up to 4 h stale.
- **Under the real cadence (~5 min):** still nothing to write on the current plans. The free
  football-data response has no `minute` / `injuryTime` (§2), API-Sports is suspended and
  seasons-locked, and TheSportsDB free has no live scores.
- Only with a football-data livescore tier would B have data. The displayed minute would then be
  stale by the provider batch (≤5 min) + pipeline (~2.5 min) + dispatch gaps (p90 10 min) + the app
  poll (≤45 s): **±3 to 10 min** shown raw, or **±1 to 2 min** if the app interpolates
  `minute + (now − lastUpdated)`. That would need `lastUpdated`, which `GroupMatch` and home-index
  don't carry today. A tier change is a cost decision for the user, outside this investigation.
- Contract: additive fields (`minute`, `injuryTime`) in `fixtures/`, `home-index/` (+
  `GroupMatch.fromHomeIndex`) and the non-verbatim `groupMatches`. Older app versions ignore them, so
  this is contract-safe.

### Option C: a dedicated live-window GitHub Actions job

A job that runs only while a cached match is between kickoff and FINISHED, makes one call
(`/v4/matches?dateFrom=today&dateTo=today` across the subscribed competitions, or per competition),
and rewrites only the live records.

- **Scheduling:** GitHub's own `schedule:` floor is 5 min and it is unreliable under load. This repo
  already dropped it for exactly that reason: "fires unreliably (~15–25 min in practice)" in
  `fetch-highlights.yml`. A 1 to 2 min cadence would mean a second cron-job.org dispatch. Each run
  also pays ~30 to 60 s of runner start, checkout and push.
- **Rate limit:** football-data's free plan is **10 calls/min, no documented daily cap**. The fetch
  run already spends that whole budget in its burst: 8 `/matches` calls (5 leagues + CL + EC + WC) at
  `FD_SLEEP_SECONDS = 6`, then 2 CL tournament calls, then 0 to 6 standings calls. A parallel live job
  would draw 429s unless it shares a concurrency group with fetch, and sharing serializes it behind a
  2 to 4 min run. Its effective cadence on a busy afternoon is then ~3 to 5 min, about what we have
  now.
- **Freshness ceiling:** the free feed itself batches every ~5 min and its status transitions lag 10
  to 30 min (§3). C can remove at most the ~2.5 min pipeline lag. It still has **no minute** and no
  period start times.
- **Commits:** data commits already run ~200 to 270 "update highlights cache" per day on matchdays
  (Dec 12: 215, Dec 13: 195), out of 326 and 438 total commits. A live job would add one commit per
  changed run: ~12 to 20 per hour while matches are on, so **+230 to 380 commits per busy weekend**.
  Each rewrites a 250 to 310 KB fixtures file and the ~225 KB home-index month. `[skip ci]` stops
  workflow re-triggers, and `pages.yml` runs only on site changes. The push races with the 5-min fetch
  get more frequent (5-attempt `-X theirs` rebase loop, merge guard on `lastUpdated`), and the repo
  pack (269 MiB today) grows faster.
- **CDN:** refresh reads are cache-busted, so the raw.githubusercontent ~5 min cache only affects
  first loads.
- Contract: unchanged (the app still reads the cache), but there is a second writer of the same files.

### Hybrid: C refreshes status and period starts, A interpolates

There are no period start times to refresh on the current plans. The pipeline could only *infer*
anchors from status transitions: "first PAUSED seen" → half-time, "IN_PLAY after PAUSED" → second
half. Measured, those are missing in 82% of league matches and 7 to 25 min late when present, which is
**worse than the device clock**. On the current plans this hybrid is no better than A, at C's cost.

The useful hybrid is **A + the status we already publish**. The 5-min pipeline stays the authority
for LIVE / FINISHED and the score, `score.duration` picks the `ET` / `Pens` label, and the clock gives
the number. That needs zero pipeline change. If a livescore tier were ever bought, the natural upgrade
is B on the existing 5-min run, plus A interpolating from `minute` + `lastUpdated`. That still needs no
new job.

## 6. Request cost on a busy weekend

Reference weekend: **Sat 12 + Sun 13 Dec 2026**. 40 matches (21 + 19) across PL / LaLiga / Serie A /
Bundesliga / Ligue 1, in 23 kickoff slots. Matches were in progress for ~8.6 h on Saturday and
~10.4 h on Sunday (union of KO to KO+115 min windows, from `home-index/2026/2026-12.json`). There was
no UCL or UEL that weekend. Midweek UCL nights (9 matches, 2 slots) and UEL nights (18 matches,
TheSportsDB) are much lighter.

Baseline today, per day, any day: ~288 fetch dispatches × ~10 football-data calls ≈ **2,900 to 3,500
football-data calls/day**. That is 8 `/matches` + 2 CL tournament + 0 to 6 recent-finish standings
per run. Euro and World Cup tournament refreshes are skipped once complete (`edition_complete`).
Under the 10/min limit with no daily cap, so not a quota problem. TheSportsDB: ≤8 per run, active
rounds every 30 min. **API-Sports: 0** (scheduled jobs only, paused, account suspended).

| Option | Extra football-data calls / busy day | Extra API-Sports calls | Extra commits / busy weekend |
|---|---|---|---|
| A | 0 | 0 | 0 |
| B (free plan) | 0 (no field to read) | 0 | 0 |
| B (livescore tier) | 0 (same responses) | 0 | 0 (the field changes every run anyway, so maybe a few) |
| C (2-min dispatch while live) | +~260 to 310 (8.6 to 10.4 h × 30), each competing with fetch for the 10/min budget | 0 | +230 to 380 |
| C (1-min dispatch while live) | +~520 to 620 (and 429s unless serialized) | 0 | +230 to 380 (bounded by how often the feed changes) |
| Hybrid C + A | as C | 0 | as C |
| Hybrid A + published status (recommended) | 0 | 0 | 0 |

API-Sports appears as 0 everywhere because no option can use it: the account is suspended and
current seasons are paywalled on free. The API-Sports quota day is tracked in UTC
(`ApisportsQuotaTracker`), separately from YouTube's Pacific-midnight day. No option touches YouTube
quota.

## 7. Comparison

| | A: client estimate | B: provider minute via pipeline | C: live-window job | Hybrid C + A | Hybrid A + published status |
|---|---|---|---|---|---|
| Accuracy | 1st half ±1–2 min; 2nd half ±5 (−3…+6); worst ±10–15 | Free: none (no field). Livescore tier: ±1–2 with interpolation | Free: no minute; status still 10–30 min late | ≈ A (no period anchors on free) | = A, with `ET`/`Pens` from duration |
| Freshness | Continuous (device tick ≤60 s); appears with LIVE (~+12 min), stays `90+'` until FINISHED (+107…142) | Free: n/a. Tier: ±3–10 min raw at the 5-min cadence (±4 h at the brief's 4-h cadence) | ≥ provider batch (~5 min) + run; saves ≤ ~2.5 min vs now | as A | as A |
| Quota cost (busy day) | 0 | 0 extra (tier = money, not quota) | +260 to 620 football-data calls, 429 risk | as C | 0 |
| Complexity | Low: one pure function + ticker + tests | Low pipeline + medium app (new fields through 3 file shapes) | High: new workflow, dispatcher, concurrency, push races | Highest | Low |
| Contract impact | None to data contract; **amends spec §9 / R2-21** | Additive cache fields; app still reads cache | Second writer of the same cache files; commit volume | as C | None to data; amends spec §9 |

## 8. Recommendation

**Option A, as the "A + published status" hybrid.** It is the only option that delivers anything on
the current plans. It costs zero API calls and zero commits and keeps the app-reads-cache contract
untouched.

**Is A accurate enough on its own?** Yes for the first half (±1 to 2 min). Only *approximately* for
the second half (±5 min typical). It can never know added time or a late kickoff. That is acceptable
**if** the uncertain windows use coarse labels (`45+'`, `HT`, `90+'`) rather than invented precision,
and the minute is shown only on rows that are already LIVE. If the product needs an exact minute, the
only path is a football-data livescore tier feeding B on the existing 5-min run. That is a spending
decision, not something a new job or extra key can work around.

Display for the recommended option:
- **Half-time:** `HT` from the clock (KO+49 to KO+64) or from PAUSED within 40 to 75 min of kickoff.
- **Extra time:** `ET` with no number, whenever `score.duration == EXTRA_TIME` on a LIVE card. The
  label comes from duration; liveness still comes only from status. A PAUSED break outside the HT
  window shows LIVE with no minute.
- **Penalties:** `Pens` when `score.duration == PENALTY_SHOOTOUT` on a LIVE card. The existing
  "Penalties X-Y" line covers the finished case.
- **End:** never inferred. `90+'` holds until the cache says FINISHED.
- **Data gaps:** league fixtures and home-index don't publish `score.duration` today, so `ET` / `Pens`
  would only show for knockout and UEL files. League matches never go to extra time, so nothing is
  lost. For UCL league-phase `groupMatches`, the same applies.

Before any Flutter work (not done here):
1. An explicit product decision amending `fixture-lists-spec.md` §9 / R2-21 and the `liveMinute` doc
   comment ("never computes or estimates one").
2. Styling only through the theme. Reuse the existing slot's
   `KnockoutTabTheme.matchStatusStyle(theme).copyWith(color: colorScheme.error)`, `context.appWeight`
   and the `FittedBox`. No hard-coded colours, sizes or weights (DESIGN_SYSTEM.md /
   `fixture_list_hardness_test`). Check at text scale 1.3, light and dark.
3. Add the minute patterns (`^\d{1,2}'$`, `^45\+'$`, `^90\+'$`, `^HT$`, `^ET$`, `^Pens$`) to the
   vocabulary test.
4. Calibrate the 4 min / 15 min constants against a sample of public match reports before shipping.
5. Follow the release-notes and Help/assistant-sync rules for a user-visible change.

## 9. Follow-ups noticed

- **Raw `"LIVE"` status from football-data (done, PR #189).** It was served on match objects during
  the World Cup (e.g. WC final, 2026-07-19, between IN_PLAY copies) and was last seen in the cache on
  2026-08-25. Since `sanitize_status` (2026-11-04), such a copy would have been published as SCHEDULED
  with no score, so a game in progress would have read as "Started" mid-match. PR #189 maps `LIVE` →
  `IN_PLAY` in the pipeline (fixtures, knockout and home-index paths) with an info log naming the
  match. The app's live gate is unchanged.
- **Stale cadence wording (done, PR #189).** `scripts/sync_tournaments.py` (docstring) and the
  `fetch-highlights.yml` step comment said "~4 hours". They now give the real ~5 min cadence.
- **Existing contract exception.** `refoot_flutter/lib/services/football_data_service.dart` calls
  football-data through the Firebase `/api` proxy for team lists
  (`competition_detail_screen.dart`, `tournament_detail_screen.dart`). This doc does not propose using
  it for live data.

## Appendix: calls and sources

- **Provider API calls made: none.** No request went to football-data.org, API-Sports, TheSportsDB or
  YouTube. No secrets or key files were opened. The provider samples came from verbatim football-data
  objects already committed in `tournament-groups/` and its git history.
- Public pages read: docs.football-data.org (v4 match, lookup tables, overtime, policies),
  football-data.org/pricing, thesportsdb.com/free_sports_api and /pricing. api-football.com
  documentation and pricing answered 403. Two general web searches covered API-Football field names
  and GitHub cron reliability.
- Local git: `git fetch origin` in `refoot-config` to read the latest data commits. It updated only
  the remote-tracking refs; the working tree and local `main` were not changed. History was read with
  `git log` / `git cat-file` on `origin/main`.
