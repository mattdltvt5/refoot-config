# Copa América coverage audit (read-only, 2026-12-08)

**Scope.** Why most countries show 0% for Copa América in the Web Admin's Countries tab, every missing
Copa match placed in one bucket, and the Gap finder explained. Nothing was edited, triggered, committed
or fetched from YouTube or API-Sports.

**Data audited.** `origin/main` at `48645fe` (the latest highlights-cache commit). The local `main`
checkout is 21 commits behind (it stops at #149), so I extracted a snapshot with `git archive` into a
scratch folder outside the repo and read that. Inputs:
- the coverage report: `reports/country-coverage.json` (generated 2026-12-07T22:11:14Z) and its copy
  `reports/country-coverage/2026.json` (identical);
- the cached Copa records: `highlights/copa-america/2024/*.json`;
- the Copa fixtures: `tournament-groups/copa-america(.json|/2024.json)`;
- the Gap finder report: `reports/gap-finder/latest.json` (generated 2026-12-07T21:57:48Z). Its
  `near_misses` hold the region of every Copa clip the finder saw in a Copa source but that the matcher
  didn't link;
- config: `rights/2024.json`, `sources.json`, `countries.json`, `quota-config.json`;
- code: `scripts/` and `admin.html`;
- git history: every commit that touched `highlights/copa-america/`.

The only code I ran was pure local functions (`is_highlight_title`, `team_tokens`, `fixture_index`,
`region_is_playable_in`), against the scratch snapshot.

**Headline.** Copa has 32 matches and every one has at least one clip. Every clip plays only in the
US and its territories (Fox Soccer, TUDN USA) or only in Canada (TSN). For the 15 countries other than
the US and Canada, the 0% is a correct measurement of a rights gap: the registry lists no approved
Copa source for them, and none was found when GB, IE, ES and FR were checked on 2026-12-04. It is
also a reporting problem:
- the "All" column counts Copa for everyone;
- nothing can mark a competition as "no rights holder" in a country;
- the admin's Registry column reads the wrong season's registry for tournaments;
- the Gap finder calls 3 matches "Pending" that the pipeline will never take.

Separately, 4 Canada gaps are a real pipeline bug: TSN's CA highlights exist and pass the title gate,
but a filter-order problem drops them. Euro 2024 shows the same pattern (section 4.6). The World Cup
does not.

---

## 1 Coverage formula

**Code:** `scripts/country_coverage.py` `build()`, run by every fetch. It writes
`reports/country-coverage.json` (deprecated flat path) plus an identical copy at
`reports/country-coverage/{season}.json`. It writes only when the numbers change.

**Countries measured.** Every country in `countries.json` with status live, testing or hidden: all
17 (US, GB, IE, CA, ES, FR, DE, IT, PT, NL, BE, CH, AT, MX, BR, AR, AU).

**Per competition.** For each slug in `COMPETITION_SLUG_MAP`, only the latest season folder is read
(`_latest_season_dir`: the highest numeric folder under `highlights/{slug}/`; Copa: `2024`).
- `matches`: cached match records with at least one video.
- `playable[cc]`: matches with at least one video where `region_is_playable_in(video.region, cc)` is
  true. The cached per-video `region` decides:
  - `None` (no region recorded) or `{}`: plays everywhere;
  - `{"allowed":[…]}`: plays only in those countries;
  - `{"blocked":[…]}`: plays everywhere except those countries.

  Nothing else counts: not embeddability, not the Watch-on-YouTube fallback, and not the rights
  registry.
- `finished`: the size of (FINISHED match IDs from the fixture data, via
  `highlight_alternatives._raw_fixtures`) ∪ (IDs of matches with a clip). A finished match with no
  clip therefore counts against every country. The key is absent when no fixture data is found.

**Per-competition percentage** (`admin.html` `renderCountries()`): `round(100 × playable[cc] /
(finished || matches))`. It shows "-" when the denominator is 0. Colours: ≥ 90 good, ≥ 60 mid,
otherwise bad.

**"All" for a country:** `round(100 × Σ playable[cc] / Σ finished)` over every competition in the
report. This is a pooled, match-weighted ratio, not an average of the competition percentages:
32 Copa matches weigh 32 of 1,023. Every competition is included for every country. Nothing in
`country_coverage.py` or `admin.html` reads `rights/`, so no competition can be excluded for a
country.

**What the admin loads.** It loads `reports/country-coverage/{leagueSeason}.json` first
(`leagueSeasonOf(now)` = 2026), then the flat file. The Registry column comes from
`rights/{leagueSeason}.json` = `rights/2026.json` (see 4.4).

## 2 Copa per-country table

Copa América 2024: 32 matches, 32 FINISHED, 32 with at least one clip (60 clips in all). Clip
`region` values as cached:
- 31 × `{"allowed":["AS","FM","GU","MH","MP","PR","PW","UM","US","VI"]}`: Fox Soccer;
- 1 × `{"allowed":["PR","US"]}`: TUDN USA;
- 28 × `{"allowed":["CA"]}`: TSN.

| Country | Status | Copa playable / 32 | Copa % | "All" today | "All" without Copa | "All" without Copa & Euro |
|---|---|---|---|---|---|---|
| US | live | 32 | 100% | 1008/1023 = 99% | 98% | 98% |
| GB | live | 0 | 0% | 933/1023 = 91% | 94% | 94% |
| IE | live | 0 | 0% | 925/1023 = 90% | 93% | 94% |
| CA | testing | 28 | 88% | 975/1023 = 95% | 96% | 96% |
| ES | testing | 0 | 0% | 858/1023 = 84% | 87% | 91% |
| FR | testing | 0 | 0% | 856/1023 = 84% | 86% | 91% |
| DE | hidden | 0 | 0% | 754/1023 = 74% | 76% | 80% |
| IT | hidden | 0 | 0% | 776/1023 = 76% | 78% | 83% |
| PT | hidden | 0 | 0% | 857/1023 = 84% | 86% | 91% |
| NL | hidden | 0 | 0% | 857/1023 = 84% | 86% | 91% |
| BE | hidden | 0 | 0% | 858/1023 = 84% | 87% | 91% |
| CH | hidden | 0 | 0% | 753/1023 = 74% | 76% | 80% |
| AT | hidden | 0 | 0% | 753/1023 = 74% | 76% | 80% |
| MX | hidden | 0 | 0% | 855/1023 = 84% | 86% | 91% |
| BR | hidden | 0 | 0% | 855/1023 = 84% | 86% | 91% |
| AR | hidden | 0 | 0% | 855/1023 = 84% | 86% | 91% |
| AU | hidden | 0 | 0% | 855/1023 = 84% | 86% | 91% |

Missing Copa matches: 0 (US) + 4 (CA) + 32 × 15 (all others) = **484 match × country gaps**.

## 3 Bucket counts per country, with 3 examples each

**How the buckets were assigned.** For each Copa match and country with no playable cached clip:
1. If a clip the matcher saw in a Copa source (Gap finder `near_misses`, with its videos.list
   `region`) plays there and reads as highlights (`is_highlight_title`), but a pipeline filter dropped
   it, the gap is **matched-but-filtered**.
2. If a clip naming only one team (a spelling the tokens miss) plays there, it is
   **no-title-match**.
3. Otherwise it is **truly-absent**: no source mapped for that country, or the mapped sources have
   no highlight video for that match that plays there.

Each gap falls in exactly one bucket. Git history of `highlights/copa-america/` (52 commits) shows
**no Copa clip was ever removed**: only additions (the June 2026 backfill, the 2026-11-24 TSN
alternatives, the 2026-12-06 Ecuador v Venezuela clips). So `strip_region_restricted`,
`prune_non_embeddable` and `clean_highlights` filtered nothing in Copa. "Filtered" below always means
"found by the search, then refused before linking".

| Country | Missing | truly-absent | no-title-match | matched-but-filtered |
|---|---|---|---|---|
| US | 0 | 0 | 0 | 0 |
| CA | 4 | 0 | 0 | 4 |
| GB, IE, ES, FR | 32 each | 31 each | 0 | 1 each |
| DE, IT, PT, NL, BE, CH, AT, MX, BR, AR, AU | 32 each | 31 each | 0 | 1 each |
| **Total (484)** | 484 | 465 | 0 | 19 |

### truly-absent (465)

**Why.** No Copa source is mapped for these countries:
- `rights/2024.json`: GB, IE, ES and FR each have one entry, CONMEBOL's Copa América channel, status
  `rejected` ("film, recaps, team goal reels and votes, not per-match highlights (2 of 32 matches
  pair)… No GB broadcaster… found"). The 11 hidden countries have no Copa entry at all. Neither do
  the US sources, Fox and TUDN, although they are configured in `sources.json`.
- `sources.json` `playlists["Copa America"]` has only Fox Soccer, TUDN USA and TSN. Their cached
  clips are US+territories-, PR/US- and CA-only.
- `competitions["Copa America"]` is `""` (no competition channel), and there is no
  `broadcasterChannels` entry for Copa.

**Two special cases.** For 1189120 (Argentina v Canada) and 1189122 (Peru v Canada), the only clips
that play outside the US and Canada are TSN interviews with region `{}`: "Should Canada be happy with
the result against Argentina?" and "Canada focused on 'next task mentality'…". These aren't
highlights, so the gaps are truly-absent. The Gap finder counts them as "Pending" (see 4.5).

Examples (the 31 matches are the same set in every one of these 15 countries):
- **GB:** 1234030 Argentina v Colombia (final, 2024-07-15); 1146304 USA v Bolivia (2024-06-23);
  1219957 Argentina v Ecuador (QF, 2024-07-05).
- **IE:** 1227537 Argentina v Canada (SF, 2024-07-10); 1146301 Peru v Chile (2024-06-22);
  1146318 Brazil v Colombia (2024-07-03).
- **ES:** 1222460 Uruguay v Brazil (QF, 2024-07-07); 1146313 Argentina v Peru (2024-06-30);
  1146302 Ecuador v Venezuela (2024-06-22).
- **FR:** 1234029 Canada v Uruguay (3rd place, 2024-07-14); 1146312 Paraguay v Brazil (2024-06-29);
  1189120 Argentina v Canada (2024-06-21; only interviews play there).
- **Hidden (DE … AU):** 1227538 Uruguay v Colombia (SF, 2024-07-11); 1146310 Panama v USA
  (2024-06-28); 1189122 Peru v Canada (2024-06-26; only an interview plays there).
- **CA, US:** none.

### no-title-match (0)

No country has one. In the fetched Copa sources the Gap finder saw no clip naming only one team: all
70 Copa near-misses name both teams (class `matchable`), and none is `alias`. I checked API-Sports
team names and title spellings:
- Copa team names come from API-Sports, rebuilt offline by `repair_copa_tournament.py`: Argentina,
  Bolivia, Brazil, Canada, Chile, Colombia, Costa Rica, Ecuador, Jamaica, Mexico, Panama, Paraguay,
  Peru, **USA**, Uruguay, Venezuela.
- `team_tokens` already covers:
  - USA → `united states`, `usa`, `estados unidos` (so "Selección de Estados Unidos" matches too);
  - Brazil → `brazil`, `brasil`;
  - accented forms through normalisation: Perú, México, Panamá, Canadá.
- Every TUDN Spanish title matches: "Estados Unidos vs Bolivia", "Paraguay vs Brasil", "Panamá vs
  Estados Unidos", "Canadá vs Chile".
- Forms **not** covered: `EE.UU.`, `EEUU`, `USMNT`, nicknames (La Albiceleste, El Tri, La
  Vinotinto) and a bare "Seleção". No cached or near-miss Copa title uses any of them, so they cost
  0 matches today.

Examples: none (bucket empty in every country).

### matched-but-filtered (19)

**The filter is `is_highlight_title()`,** applied by the alternatives pass's `make_accept()` to
tier-4 (broadcaster playlist) clips. Filter order in `resolve_videos_for_fixture._try` makes it bite
harder than it should. I reconstructed this from the code and the cached clip regions. A
`debug_match.py` run would confirm it but needs the live API, so I didn't do one.

- **CA (4).** TSN's CA-only "FULL HIGHLIGHTS" clip exists, passes `is_highlight_title`, and wasn't
  linked:
  - **1189120 Argentina v Canada** (2024-06-21) and **1189122 Peru v Canada** (2024-06-26). The
    tier-4 search (allowlist bypassed for curated playlists) returns TSN's CA "Full Highlights"
    together with TSN interviews whose region is `{}` (plays everywhere).
    `prefer_unrestricted()` runs **before** `accept`, so it keeps only the unrestricted interviews
    and drops the CA highlight. `make_accept` then refuses the interviews (`is_highlight_title`
    false: no allowlist word), so the tier yields nothing.
  - **1189124 Canada v Chile** (2024-06-30). Same mechanism; the unrestricted clip is "MATCH IN 25:
    Canada vs. Chile" (region `{}`).
  - **1146311 Uruguay v Bolivia** (2024-06-28). There is no unrestricted clip here, so the likely
    cause is the page stop. `search_playlist` stops after the first page with any candidate, and
    TSN's "GAME IN 25: Uruguay vs. Bolivia" (CA, later upload) most likely sits on an earlier page
    than "Uruguay vs. Bolivia FULL HIGHLIGHTS". `make_accept` refuses the "GAME IN 25" clip via
    `is_highlight_title`, and the next page is never read. This is inferred: the page layout isn't
    cached. Contrast 1189121 Brazil v Costa Rica: "GAME IN 25" and "Full Highlights" (both CA)
    were found together and the highlight was linked.

  All 4 have `alternatives.checks = 2` and `last` = 2026-12-05/06. They are past the catch-up, so
  nothing re-opens them on its own.
- **Every other non-US country (1 each).** **1189124 Canada v Chile** (2024-06-30): TSN's "MATCH IN
  25: Canada vs. Chile" has region `{}`, so it plays in GB, IE, ES, FR and every hidden country, and
  the Gap finder rated its duration "ok". `make_accept` refuses it through `is_highlight_title` ("match
  in 25" isn't in `TITLE_ALLOWLIST`). Whether a 25-minute condensed match should count is a product
  call.

  Examples by country:
  - GB, IE, ES, FR: 1189124 Canada v Chile, the only one in each;
  - hidden countries: the same match;
  - CA: 1189120, 1189122, 1189124 (plus 1146311);
  - US: none.

No other filter applies to Copa:
- region restriction: no clip was linked and then stripped;
- embeddable: no prune removals;
- season or date window: see section 4;
- `match_id` join: fixture IDs equal record IDs, 32 = 32, none orphaned.

## 4 Season and filter checks

### 4.1 Season and date-window filters on Copa

| Where | Filter | Effect on Copa |
|---|---|---|
| `country_coverage.build` | latest season folder only (`highlights/copa-america/2024`) | none: all 32 records read |
| `_raw_fixtures` (coverage `finished`, gap finder, alternatives) | Tournament file **with** `season`: `tg.season == season`. **Without** `season`: rows kept only if `utcDate[:4] == season` | Copa's file has `"season": 2024`, so all 32 rows are kept although **every row is undated** (`utcDate` = "", rebuilt by `repair_copa_tournament.py`). Latent silent discard: if the `season` key were ever dropped, the year filter would discard all 32 undated rows without an error (`finished` falls back to `matches`; alternatives and the gap finder fall back to `fixture_from_record`). Euro and World Cup have no `season` key but dated rows, so they're fine |
| `_candidates` (alternatives) | `season_for_competition("Copa America")` = 2024 (cycle anchor 2024, period 4); current edition only (`ALT_CURRENT_SEASON_ONLY`) | Reaches 2024 today. It jumps to 2028 on 2028-01-01, months before Copa 2028 is played. From then the 2024 records are no longer checked, while coverage keeps reporting 2024 until a `2028/` folder exists |
| Matcher, tier 4 (`_CURATED_PLAYLIST_WINDOW` = 7 days, per clip) | clip published 0–7 days after the match date | Undated fixtures get the record's `date` (`_candidates`, `collect_targets`). Every Copa near-miss was published the same day, so nothing was lost to the window |
| `published_before_kickoff` guard | needs `kickoff` | **Disabled for Copa**: `kickoff` is "" on every row. Harmless today: no preview was linked |
| Gap finder `classify` | `NEAR_MISS_DAYS` = 14 after the match date | none lost |

**Conclusion.** No season or date window silently drops Copa matches or clips today. Two latent
risks: the undated rows depend on the `season` key, and the Jan-2028 edition jump.

### 4.2 Copa keyed `2024` consistently?

| File | Key | Consistent? |
|---|---|---|
| `fixtures/` | no `copa-america` folder (tournaments live in `tournament-groups/`); `fixtures/seasons.json` `tournament_archives.copa-america = [2024]` | yes |
| `tournament-groups/copa-america.json` and `tournament-groups/copa-america/2024.json` | byte-identical, `"season": 2024`, 24 group + 8 knockout rows | yes |
| `highlights/copa-america/2024/*.json` | 7 stage files, 32 matches | yes |
| `reports/country-coverage.json` | `competitions.copa-america.season = 2024` | yes |
| `reports/country-coverage/2026.json` (#153 per-season copy) | identical content (`season: 2024` inside) | **file name is the run's league season** (`current_season(now)` = 2026), not Copa's edition. By design (one file per run season), but it means the "2026" coverage file holds Copa 2024 |
| `rights/2024.json` | Copa and Euro entries | yes, but the admin's Registry column reads `rights/2026.json` (see 4.4) |
| `reports/gap-finder/latest.json` | target keys `copa-america/2024/<id>` | yes |
| `home-index/2024-06.json`, `2024-07.json` | 0 Copa entries | the known exclusion of undated tournament matches; not a key mismatch |

### 4.3 Does the alternatives / gap-filling pass reach Copa?

**Yes, and its budget isn't the cause.** All 32 Copa records carry `alternatives` bookkeeping:
- 31 matches have `checks: 2` and 1 has `checks: 1`;
- `last` is 2026-12-05 or 2026-12-06;
- `countries` = the 6 launch countries;
- `sources` = `848251cf59` (current).

The 2026-11-24 run added 28 TSN clips; 2026-12-06 added Ecuador v Venezuela. These matches are now
settled. `due()` re-opens one only when:
- the competition's sources or fingerprint change (`ACCEPT_VERSION`, `TITLE_RULES_VERSION`);
- a launch country joins;
- a club channel or title alias changes;
- coverage is lost.

The pass never looks for GB/IE/ES/FR sources it doesn't have. It re-runs only the configured
sources, and for Copa none plays there. The Gap finder scanned all three Copa playlists (`not_scanned`
0 for Copa) despite stopping on `scan_budget` (139/150 units).

### 4.4 Admin rendering issues found

- **Registry column.** `loadCountries()` fetches `rights/{leagueSeasonOf(now)}.json` =
  `rights/2026.json`. Copa's and Euro's entries live in `rights/2024.json`, so the admin never shows
  that Copa for GB/IE/ES/FR was checked and rejected, or that CA's TSN is approved.
- **Gap finder empty state** says "runs daily at 08:20 UTC". The workflow cron is `0 9 * * *`
  (09:00 UTC).

### 4.5 Gap finder "Pending" overstates Copa (and Euro)

For Copa, GB/IE/ES/FR each show `pending 3, region_blocked 28, no_candidate 1`. The 3 "Pending"
matches are 1189120, 1189122 and 1189124: interviews and "MATCH IN 25", region `{}`.
- The finder's `classify()` uses `source_health_scan.title_passes("broadcaster_playlist", …)`, which
  skips the allowlist.
- The alternatives pass's `make_accept()` requires `is_highlight_title()` for tier-4 clips.

So "the next alternatives check should take it" (the admin's note) is false. These clips will never
be taken, and the matches are already past their catch-up check.

### 4.6 World Cup and Euro

- **Euro 2024 shows the same pattern.** Euro 2024: 51 matches.
  - US 51, GB 49, IE 41, CA 49, everyone else **0%**.
  - ES and FR registry entries are `rejected`: RTVE (private and non-embeddable clips), beIN France
    (half-time and round-up clips only), TF1 (no playlist). The hidden countries have no entries.
  - Buckets:
    - ES, FR and each hidden country: 50 truly-absent + 1 matched-but-filtered-like;
    - IE: 9 truly-absent + 1 filtered;
    - GB: 2 truly-absent;
    - CA: 2 matched-but-filtered.
  - Filtered cases:
    - 428747 Germany v Scotland: only `{}` TSN interviews play outside the source countries
      (truly-absent-like), and CA loses TSN's "Full Highlights" to the same
      `prefer_unrestricted` → `make_accept` order;
    - 495403 England v Switzerland: CA, same symptom;
    - IE 428780 Spain v France: RTÉ's "Yamal makes history as Spain book final berth | Spain 2-1
      France | Euro 2024", IE-only, refused by `is_highlight_title` (no allowlist word).
- **World Cup 2026 does not.** 104 matches.
  - 102/104 for every country except the US (104).
  - The 2 gaps are 537360 Tunisia v Japan (2026-06-21) and 537426 England v DR Congo (2026-07-01).
    Only a Fox US-territories clip is cached for each.
  - The Gap finder marks both "Not scanned": the FIFA and RTVE sources weren't reached within this
    run's budget. That is a budget or rotation gap, not a rights gap.

## 5 Real gap or reporting problem?

**Both, in different places:**
- **Real rights gap (465 of 484 country × match gaps).** For the 15 countries other than the US and
  Canada, no Copa América 2024 highlights source is known. The registry says the 2026-12-04 search
  found none for GB/IE/ES/FR, and none was researched for the hidden 11. Every cached clip is US- or
  CA-locked as found. The 0% is a correct measurement of "a clip plays there"; no pipeline change
  fixes it.
- **Real pipeline bug (CA 4; Euro CA 2; 1 match in every other country).** Filter order and page-stop
  in the alternatives pass (section 3), plus the "MATCH IN 25" allowlist question.
- **Reporting problems:**
  1. **A country with no rights holder still shows 0%** for the competition and pulls its "All"
     down. For GB, the "All" figure would be 94% instead of 91% without Copa; for ES, 87% instead of
     84% (and 91% without Copa and Euro; see the table in section 2).
  2. **There is no way to mark "no rights holder".** The registry schema's statuses are `unverified`,
     `approved` and `rejected`. A `rejected` entry rejects a *source* ("CONMEBOL's channel isn't
     per-match highlights"), not "nobody holds rights". The schema has no "holder: none" form
     (`holder: null` means "to confirm"). And `country_coverage.py`, `admin.html` and
     `gap_finder.py` don't read the registry at all, so even a marked pair would still count.
  3. **The admin's Registry column reads the wrong season** for tournaments (4.4).
  4. **The Gap finder re-lists the Copa gaps every day** (28 "Rights" + 3 false "Pending" per country)
     and has nothing to dismiss: gap rows aren't proposals.

**What the user sees.** The Flutter app already handles this side. `refoot_flutter`
`lib/services/country_coverage.dart` `CountryCoverage.hides()` hides a *finished* summer tournament
from a viewer's competition lists when under 50% (`hideBelow = 0.5`) of its matches play in their
country. GB, IE, ES and FR users don't see Copa América (or Euro 2024 in ES/FR); US and CA users do.
The 0% is therefore an admin-reporting problem, not a user-facing one. (The app reads the flat
deprecated report path.)

## 6 Gap finder and Dismiss explained

### What it is, in plain words

Every day the Gap finder looks for highlights ReFoot is missing in each country the app offers or
tests (US, GB, IE, CA, ES, FR). It looks at every finished match that has no highlight playing in one
of those countries. Then it re-reads the YouTube playlists and channels ReFoot already uses for that
match, looking for a video that is probably the missing highlight but wasn't picked up. When it finds
one, it says why and proposes a fix.

There are four kinds of proposal:
- **Alias:** a team is spelt differently in the video title, e.g. "Cabo Verde" for Cape Verde
  Islands. Fix: teach ReFoot the spelling.
- **Title rule:** the video is a highlight, but a title rule rejects it, e.g. a blocked word or a
  missing "highlights" word. Fix: a code change for a developer.
- **Date window:** the channel posted the highlight later than ReFoot waits for.
- **Channel:** a club has no YouTube channel in ReFoot. The finder guessed one (e.g. `@clubname`) and
  found highlights on it. Fix: add the channel.

It only suggests. It never changes the sources, the aliases, the rights list or the highlights
itself. A person decides in the Web Admin: Countries tab → Gap finder.

It also prints a summary table per competition and country:
- **Fixable:** a proposal would recover the match.
- **Pending:** a matching video that plays there was found.
- **Rights:** the videos found don't play there.
- **No clip:** nothing in the scanned sources names the match.
- **Not scanned:** the budget didn't reach the match's sources.

### Schedule, inputs, quota, output

- **Schedule:** daily at 09:00 UTC (`.github/workflows/gap-finder.yml`, cron `0 9 * * *`), about
  1–2 h after YouTube's quota day starts (midnight Pacific). It can also be run by hand. The admin
  text "08:20 UTC" is out of date.
- **Inputs (all read-only):**
  - `countries.json` (live and testing countries only; hidden countries aren't searched);
  - `reports/country-coverage.json` (which competitions are under 100%);
  - the cached highlights;
  - `fixtures/` and `tournament-groups/`;
  - `sources.json` (with discovered-playlist overrides);
  - `team-aliases.json`, `alias-rejections.json` and `gap-rejections.json`;
  - its own previous report (it carries findings forward for up to 21 days, so proposals don't
    flicker while the budget rotates through sources).
- **YouTube quota:** at most **150 units per run** (`--budget`, and `gap-finder: 150` in
  `quota-config.json`). It stays inside the shared daily limit and never touches the fetch's reserve.
  It never uses `search.list`. Costs are:
  - 1 unit per page of a playlist (`playlistItems.list`);
  - 1 unit per 50 videos to learn where they play (`videos.list`);
  - up to 24 units on channel guesses (`channels.list`).

  When the budget runs out it stops and marks the report "partial". The last run used 139 of 150
  units and stopped on `scan_budget`: 62 of 88 sources were scanned or carried over.
- **Output:** one file, `reports/gap-finder/latest.json`, committed with `[skip ci]`; its quota units
  go into `highlights/quota-tracker.json`. Current report: 168 uncovered matches, 8 proposals (all
  Europa League title rules), 28 gap rows. **There is no Copa proposal at all**: every Copa clip it
  found names both teams and passes its title check, so Copa appears only in the summary table.

### What Dismiss / Reject writes

Each pending proposal card has one red button. It writes to a file in the repo through the GitHub
API, using the admin's token, as a commit:

| Proposal kind | Button | File | What is written |
|---|---|---|---|
| Alias | **Reject** | `alias-rejections.json` | The alias string is appended to the list under the team's name (`"<Team>": ["<alias>", …]`). `_changed["<Team>"]` is set to the time, used only to date the Completed view |
| Title rule, Date window | **Dismiss** | `gap-rejections.json` | Key = the proposal id, value `{ "rejected_at": "<ISO time>", "summary": "<card summary>" }`. Ids look like `title:allowlist:<playlist>`, `title:blocked:<term>`, `title:required:<comp>:<source>` or `window:<playlist>` |
| Channel | **Reject** | `gap-rejections.json` | Same shape, id `channel:<Team>:<channel id>` |

The file is created with a `_comment` on first use. `gap-rejections.json` doesn't exist on `main`
yet: no non-alias proposal has been dismissed so far.

The button's tooltip ("never propose this again") is accurate. Dismiss isn't a snooze; it's a
permanent "no" until undone.

### Does a dismissed gap still count? Can it be undone? Can it come back?

- **It still counts in the percentages.** Nothing that computes coverage reads either rejection
  file. Dismissing changes no percentage, in the admin or the app. The match stays uncovered, and
  the summary row in the Gap finder table stays. Those rows can't be dismissed at all; only proposals
  can.
- **It can be undone.** The Gap finder's **Completed** view lists every decision with an **Undo**
  button. For a dismissed or rejected proposal, Undo deletes its key from `gap-rejections.json`; for
  an alias, Undo takes the alias out of `alias-rejections.json`. The card is back in Pending at once
  if today's report still lists it. Otherwise it comes back on the next run that finds it again.
- **The same proposal never comes back on its own.** `gap_finder.py` skips any id in
  `gap-rejections.json` and any alias already rejected for that team.
- **A related one can.** Rejection is per proposal id, not per match. A *different* fix for the same
  match can still be proposed: another blocked term, another source's date window, or another channel
  id for the same club. And a rejected id is global: dismissing `title:blocked:mini resumen` stops
  that rule's proposal for every competition and country, not just the one on the card.

## 7 Recommended fixes per bucket, smallest first

None of these were made.

### truly-absent (465) and the reporting problems

1. **Fix the stale admin text:** "runs daily at 08:20 UTC" → 09:00 UTC (`admin.html`
   `renderGapFinder`).
2. **Registry column per competition's own season:** use `rights/{edition}.json` for tournaments
   (Copa and Euro → 2024, World Cup → 2026; same rule as `season_for_competition`), or load both
   years. Then Copa's "rejected / approved" research is visible next to the 0%.
3. **Complete `rights/2024.json` for the US:** add Fox Soccer and TUDN USA Copa entries (they're
   configured in `sources.json` but absent from the registry). Hand-edited config; a person decides
   the status.
4. **Add a "no rights holder" marker to the registry:** e.g. `status: "no_holder"`, or `role:
   "none"`, with notes on what was searched. Then:
   - have `country_coverage.py` read it and emit `excluded: [cc]` per competition;
   - leave excluded pairs out of that country's "All", and show them as "n/a" rather than 0% in the
     admin;
   - skip them as Gap finder targets (saves budget for scannable gaps).

   The app's `CountryCoverage.hides()` must still hide an excluded tournament: treat "excluded" as
   share 0, not null. Schema, test and admin changes are needed. Who may set "no holder" (after which
   search) is the user's call.
5. **Optional, a person's research:** look for Copa 2024 highlight sources for MX/BR/AR (hidden,
   Spanish/Portuguese markets) and AU. Otherwise mark them no-holder. Don't assume rights.

### matched-but-filtered (19)

6. **Make the Gap finder's "matchable" match the alternatives pass.** In `classify()`, require
   `is_highlight_title()` (full allowlist) for `broadcaster_playlist` clips, as `make_accept` does.
   The three Copa "Pending" (and similar Euro ones) then show under "No clip" or "Rights" instead of
   promising a fix that never comes. Small, testable.
7. **Run `accept` before `prefer_unrestricted`** in `resolve_videos_for_fixture._try`, or pass only
   accepted candidates to it. Then an unrestricted interview can't knock out a region-locked real
   highlight. Recovers CA 1189120, 1189122 and 1189124 (and Euro CA 428747). Bump `ACCEPT_VERSION`
   so settled matches are re-checked once (≈1 unit per playlist page per match, within catch-up). The
   main fetch (no `accept`) is unaffected.
8. **Don't stop paging when `accept` refused everything.** In alternatives mode, `search_playlist`
   stops at the first page with a raw candidate. Pass `accept` down, or continue to the next page when
   the tier came back empty after `accept`. Likely recovers CA 1146311 (inferred: confirm with one
   `debug_match.py` run when quota allows).
9. **Product decision:** should "GAME IN 25" / "MATCH IN 25" (TSN condensed matches) count as
   highlights? If yes, add the phrases to `TITLE_ALLOWLIST` and bump `TITLE_RULES_VERSION["Copa
   America"]`. That recovers 1189124 in all 15 non-US/CA countries. If not, nothing to do.
   Independent of 7 and 8.

### no-title-match (0)

10. **None needed.** Optional hardening, zero matches recovered today: add `ee.uu.` / `eeuu` /
    `usmnt` title aliases for "USA" before a Spanish-language Copa or World Cup source that uses them
    is added.

### Season and keying (latent, no matches lost today)

11. **Pin the undated-row case with a test.** `_raw_fixtures` must keep Copa's 32 undated rows; a
    test that fails if `tournament-groups/copa-america/2024.json` loses its `season` key. Or have the
    repair script write the real `utcDate` and `kickoff`, which also re-enables the before-kickoff
    guard for Copa.
12. **Fix the Jan-2028 edition jump.** `season_for_competition("Copa America")` moves to 2028 on
    2028-01-01. Step to a new edition only once its folder or fixtures exist (or from June), so the
    2024 archive keeps its alternatives checks until 2028 has data.
13. **Name the per-season coverage copy honestly (doc only).** README: `reports/country-coverage/2026.json`
    is "the coverage as measured in league season 2026", including tournaments of other editions.
