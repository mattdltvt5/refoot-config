# refoot-config

Data pipeline and remote configuration for **ReFoot**, the Flutter web app (`refoot-highlights-app.web.app`): GitHub Actions write the highlights, fixtures, standings and Home index JSON the app reads from `raw.githubusercontent.com`. (The original Android app is retired.)

## Recent changes

### Standings zones: each condition as its own rule (2026-12-30)

- Every "possible" place in `standings-zones.json` now also has `rules`: one `{"if", "then", "detail"?}` per
  condition. The app's explanation panel shows one rule per row. `note` stays, because older app versions show it.
- `scripts/standings_zones.py` checks the shape; `scripts/tests/test_standings_zones.py` checks that every conditional
  zone has rules. Schema: "Standings zones" below.

### Web Admin: second pass over every page after the component swap (2026-12-22)

- **Password fields**: the focus ring is whole again. The show / hide button beside the field covered its right edge.
- **Candidates**: "Open on YouTube" is a pill like the button under it; the "Approved" badge keeps its own size (it
  stretched into a green block that looked like a button) and sits at the right of the card's head on desktop.
- **Coverage country picker**: the "N countries not shown" note lines up with the countries above it.
- No browser-default control was found on any page or state.

### Lille, Napoli and Inter score recaps count as highlights (2026-12-22)

- **`CLUB_SCORE_RECAP_CHANNELS`** (`highlights_common.py`) adds Lille OSC, SSC Napoli and Inter. Their Champions League
  recaps carry no highlights word but state the final score ("#UCL | #NapoliBodøGlimt 4-3 | ..."), and they play in
  France. One of each was watched and confirmed. Slavia Praha's recap was watched too and isn't a match package, so
  Slavia stays out.
- **Still a list, not a rule for every club**: on the 283 real titles of `club_channel_titles_2026_12.json` the general
  rule would wrongly take 44 (press conferences, interviews, single goals, full-match replays).
- **`TITLE_RULES_VERSION`** Champions League 3 re-opens its uncovered matches once. The Gap finder reads the same list.
- Tests: `scripts/tests/test_club_score_recap.py`.

### Champions / Europa League: four more club channels, late uploads (2026-12-22)

Started from France (Champions League 84 of 108 matches, Europa League 79 of 108). No broadcaster posts UEFA highlights
that play in France, so coverage there comes from club channels; the rules below hold for every club and country.

- **`sources.json` `teams`**: official channels for FK Shakhtar Donetsk ("Shakhtar vs Fenerbahçe. Highlights of the
  Champions League match"), ŠK Slovan Bratislava ("ZOSTRIH | PSG – ŠK Slovan Bratislava 6:1"), Fenerbahçe SK
  ("Maç Özeti: ...") and LASK Linz ("Highlights | LASK - Slovan Bratislava | MD4 | UCL").
- **`scripts/highlights_common.py`**:
  - Club uploads count up to 5 days after a Champions / Europa League match (`UEFA_CLUB_UPLOADS_WINDOW_DAYS`, was 3):
    Slavia, Crystal Palace, Plzeň and Omonia posted theirs on day 4. In every cached season the same two clubs never
    meet again within 6 days. Domestic leagues keep 3 days (a cup tie can fall in the same week).
  - "zostrih" (Slovak for highlights) joins the title allowlist.
  - Age groups are spotted in other spellings, whole words only: "O19", "K19", "Sub-19", "U-16". PSV's
    "HIGHLIGHTS | FC Porto O19 - PSV O19" was cached for the senior game: the only hit in 5,043 cached clips, now removed
    with `strip_youth_reserve.py`. Basketball, handball, volleyball and Turkish women's titles are refused too
    (Fenerbahçe's channel covers every sport).
- **`scripts/highlight_alternatives.py`**: `TITLE_RULES_VERSION` re-opens the uncovered Champions League and Europa
  League matches once.
- **`scripts/gap_finder.py`**: uses the same window.
- **Checked from a French connection:** 119 cached clips France should get (all 84 Champions League, 35 Europa League)
  all play; 99 cached clips marked as blocked in France are all blocked.
- **Not covered:**
  - No highlights on the official channels of AEK, Viking, Bodø/Glimt, Lens, Ferencváros, OFI, Sabah, FC Porto,
    Beşiktaş, Lillestrøm or Celje (recent uploads read 2026-12-22). Levski's titles are Cyrillic only.
  - Club recaps with a score and no highlights word (Lille, Napoli, Inter, Slavia) need someone to watch one first:
    the title alone can't tell a match package from a feature.
- Tests: `scripts/tests/test_uefa_club_uploads.py`. `test_club_opponent_only.py` no longer reads the live
  `team-aliases.json` (it failed since the "de zagreb" alias was approved on 2026-12-17).

### Web Admin: no browser-default components left (2026-12-22)

- **Countries status** opens the admin's own menu (`openMenu`, same look as the Coverage country picker) instead of the
  browser's dropdown list. Mouse, touch and keyboard (arrows, Home / End, Enter, Escape); works in full screen.
- **Add team** suggestions are the admin's own list (`wireSuggest`) instead of a `<datalist>`: accents are ignored
  ("munch" finds FC Bayern München), arrows + Enter or a tap fill the field.
- **Hints** (`setTip` / `data-tip`, one `#tip` element) replace every `title` tooltip: hover, keyboard focus or long
  press. Icon buttons that relied on `title` for their name now have an `aria-label`.
- **"Forget stored credentials"** asks in the admin's own dialog (`confirmDialog`) instead of the browser's confirm box.
- **Fields**: the Completed search box has its own clear button; every sign-in field has the show / hide eye that
  Settings had; the browser's versions of both, its autofill colour and its field font are off.
- **Scrollbars** are slim and grey, page included.
- Left to the browser: the question when you leave with unsaved changes. No page is allowed to restyle it.
- `scripts/tests/test_admin_no_native_controls.py` fails on a new native control in any page here. The new parts are in
  `gallery.html`; the rule is in CLAUDE.md ("UI components").

### Every bot push is retried (2026-12-22)

- The weekly season-playlists job lost its results on 2026-12-21: the ~5-minute highlights run moved `main` between its
  pull and its push, and it tried only once. Eight workflows had that single try; they now re-pull and retry up to 5
  times, like the standings sync: both backfills, alias gaps, season playlists, channel candidates, gap finder, source
  health scan and playlist owners.
- `archive-gaps.yml` already retried, but ended green when all 5 tries failed. It now fails.
- `scripts/tests/test_workflow_push_race.py` fails on any `git push` outside a retry loop.

### football-data's raw `LIVE` status is published as `IN_PLAY` (2026-12-13)

- During the 2026 World Cup football-data.org sometimes sent a raw **`"LIVE"`** status on match objects, between
  `IN_PLAY` copies of the same game (last seen in the cache on 2026-08-25). Since the 2026-11-05 change below, an
  undocumented status is published as `SCHEDULED` with no score, so such a copy would have shown a game in play
  as "Started".
- Status normalization in `sanitize_status` (`fixture_providers.py`) is now: **`LIVE` → `IN_PLAY`** with its
  score (`status_normalized` `live`; `FD_STATUS_ALIASES`, one info log line with the match id each time), the
  documented statuses unchanged, **anything else unknown → `SCHEDULED`** with no score, as before. `LIVE` never
  becomes `PAUSED`: it says nothing about half-time.
- Applies to every cache shape: `fixtures/{slug}/{season}.json` (`_normalize_artifact`),
  `tournament-groups/` `groupMatches` and the verbatim knockout `matches` (only `status` changes; the rest of the
  football-data object stays verbatim), and `home-index/` (`build_home_index.normalize_match` maps an older cache
  copy still holding `LIVE` the same way).
- The app's live gate stays `{IN_PLAY, PAUSED}`; nothing changes in refoot_flutter. A scan of the cache on
  2026-12-13 found no `"status": "LIVE"` left, so no data file was rewritten.
- Tests: `scripts/tests/test_fd_live_alias.py`.

### Flat cache paths retired: per-season files only (2026-12-08)

- **The pipeline no longer writes or reads the four flat caches.** Only the per-season files remain:

  | Retired flat path | Per-season path (now the only one) |
  |---|---|
  | `tournament-groups/{slug}.json` | `tournament-groups/{slug}/{season}.json` |
  | `home-index/{YYYY-MM}.json` | `home-index/{season}/{YYYY-MM}.json` |
  | `home-index/index.json` | `home-index/{season}/index.json` |
  | `reports/country-coverage.json` | `reports/country-coverage/{season}.json` |

- **Season keys are unchanged** (`scripts/season_paths.py`): league season with the 1 August UTC rollover;
  tournament year for the World Cup, Euro and Copa. The "current" tournament file is the newest
  `tournament-groups/{slug}/{season}.json`.
- **Writers.**
  - `sync_tournaments.py` writes the fetched payload straight to its season file. A payload with no season
    and no kickoff yet goes under the edition being fetched.
  - `sync_copa_tournament.py` and `repair_copa_tournament.py` write `copa-america/2024.json`.
  - `build_home_index.py` writes only the season folders.
  - `country_coverage.py` writes only `reports/country-coverage/{season}.json`.
- **Readers moved to the current per-season file:**
  - the video-id graft, the Home index and `detect_alias_gaps`;
  - playlist discovery, the fixture providers' known teams and the alternatives pass;
  - `highlights_common`, `sync_standings`, the source health scan and `push_events`;
  - `gap_finder`, which reads the newest coverage report.
  - `highlight_alternatives` now counts every row of a tournament's season file, dated or not.
- **Old files are removed by the pipeline.** `sync_tournaments.py` deletes any flat file left in the tree
  on its next run (`season_paths.remove_retired_flat_files`). `fetch-highlights.yml` stages the deletions:
  `tournament-groups/` and `home-index/` are added whole, and `git rm --cached` drops
  `reports/country-coverage.json`. Nothing is deleted by hand, so there are no conflicts with the 5-minute
  data commits.
- **Web Admin:** the Countries tab reads this season's report, then last season's (the 1 August window
  before the first run of a new season). The flat fallback is gone.
- **Removed:** `scripts/migrate_per_season_files.py`, the one-off seeding script.
- **Merge order:** merge this only once installed apps run the per-season build (refoot_flutter #300,
  deployed 2026-12-08). Older builds read the flat paths and would lose Home months and the tournament cache.
- **Files:** `scripts/season_paths.py`, `scripts/sync_tournaments.py`, `scripts/sync_copa_tournament.py`,
  `scripts/repair_copa_tournament.py`, `scripts/build_home_index.py`, `scripts/country_coverage.py`,
  `scripts/gap_finder.py`, `scripts/detect_alias_gaps.py`, `scripts/fixture_providers.py`,
  `scripts/highlight_alternatives.py`, `scripts/highlights_common.py`, `scripts/playlist_discovery.py`,
  `scripts/source_health_scan.py`, `scripts/sync_standings.py`, `scripts/push_events.py`, `admin.html`,
  `.github/workflows/fetch-highlights.yml`, `.github/workflows/sync-copa-tournament.yml`, and tests.

### Weekly retry of last season's gaps (2026-12-09)

- **`archive-gaps.yml`** (new, Tuesday 10:30 UTC; `scripts/archive_gaps.py`) runs the alternatives pass in archive
  mode (`find_alternatives(archive=True)`): every competition's last season (`ARCHIVE_PAST_SEASONS = 1`; the summer
  tournaments keep their last edition in the fetch's pass), only FINISHED matches with no clip at all, under the same
  `due()` rules - once, then once more after a source, club channel, title alias or title rule changes. Searched
  `BACKFILL_MAX_YT_PAGES` deep with one page cache for the run. Budget: `ARCHIVE_BUDGET` (default 1,000) and job
  `archive-gaps` in `quota-config.json`; commits `highlights/` with [skip ci].
- The fetch's catch-up now leaves those past-season gaps to it (a deep search per match doesn't fit its 20-unit
  catch-up); matches with clips that miss countries stay with the fetch. UCL / Europa League past seasons were never
  retried at all (`ALT_CURRENT_SEASON_ONLY`).
- Same `youtube-quota` group as fetch and backfill; fetch's gate now waits for `archive-gaps.yml` runs too.
- Why: UCL 2025's last three gaps (2026-12-09) needed a manual backfill: a "Villareal" alias added after the last
  backfill, and Bayern's / Inter's clips past the 10-page cap. First run: Europa League 2025's 89 no-clip matches
  (mostly no source in 2025/26) are searched once.

### Deep backfill paging + scorer-list titles (2026-12-09)

- **Backfill reads deeper**: `BACKFILL_MAX_YT_PAGES = 60` (3,000 items) instead of `MAX_YT_PAGES = 10` (500), for
  every playlist the backfill searches (`search_playlist(max_pages=...)`, threaded by `resolve_videos_for_fixture`).
  An old match's clip sits past item 500 once its source posts 500 newer videos: Leeds' "Brighton & Hove Albion 3-0
  Leeds United" in their uploads, ESPN's "Alaves vs. Sevilla" at item 524 of 1,415. Past page 10 a page stops the
  search once its own dates show the fixture is behind it (newest-first or oldest-first), and the run's
  `page_cache` shares deep pages across fixtures. Fetch runs keep the 10-page cap.
- **Title rule**: the blocklist substring `"goals |"` (June, for "Real Madrid 2-0 Oviedo | GOALS | LaLiga") also
  blocked highlights whose scorer list ends before a pipe: "HIGHLIGHTS! Arsenal 1-1 Man City | Haaland & Martinelli
  Goals | Premier League" (Man City / Burnley / Spurs style). It is now a pattern: a pipe-separated part that is just
  "GOALS" / "ALL GOALS". Measured on 4,515 cached titles + the 283-pair corpus: the 3 cached "GOALS |" compilations
  stay blocked, no new block; the corpus is unchanged.
- Found by the 2025 backfills: Alavés v Sevilla, Arsenal v Man City, Brighton v Leeds were the only matches left
  without clips. Alavés' own clip says "0-1" for a 1-2 result (the score check refuses it), so that match's only
  correct clip is ESPN's (US only).

### Clips that show a different game (2026-12-09)

- **`scripts/highlights_common.py`**: `names_other_club(title, fixture, comp)` spots a title that writes out another
  club's fixture (a scoreline or "A vs B", at most one of the match's teams, another club of the same competition):
  "ROMA 0-1 INTER" cached for Sassuolo 0-1 Roma, "Chelsea 1-1 Arsenal" for Leeds 1-1 Chelsea. The score check
  missed them because the scores agree.
  - `other_match_guard` (in `EXISTING_RECORD_GUARDS`) drops such cached clips; `search_playlist` refuses them when
    only one team is named (team playlists, opponent-only club titles), so a re-search can't take them back.
  - Clubs come from the competition's own roster (`teamLists` + every cached season), so beIN's "| USA" is no club.
  - Measured on all 4,582 cached clips: 14 wrong-game clips (8 LaLiga 2025, 5 Premier League / ESPN, 1 Serie A 2025),
    no false alarm; the 283-pair club-title corpus is unchanged.
- **`scripts/gap_finder.py`**: learns no alias from another club's fixture.
- Tests: `scripts/tests/test_other_match_guard.py`.

### Club channels: one title rule for every club (2026-12-09)

Started from "Leverkusen's UEL clips aren't cached", fixed as a general rule, measured on 283 real title/fixture
pairs from 116 club channels (public RSS feeds): +12 real highlights packages, 1 wrong youth clip dropped, nothing
else changed.

- **`scripts/highlights_common.py`**:
  - Every club's own channel (tier 1a/1b) may name only the opponent ("4–0 at Lech Poznan | Highlights",
    Strasbourg "Racing-FC Lorient (0-2) : le résumé du match") when the title states the real final score and passes
    the normal title gate (`search_playlist(own_side=...)`, `states_final_score`). No per-channel list.
  - Title gates fold stylised Unicode first (`fold_title`, NFKC): Paris FC "𝐥𝐞 𝐫𝐞́𝐬𝐮𝐦𝐞́" reads as "le résumé".
  - Allowlist: whole-word "HL" (Genoa, Lecce) and "match recap" (FC Bayern).
  - Youth / women's markers widened (under 17/19/20, Primavera, juvenil, women, femenino, ...) and checked on cached
    clips too (`youth_reserve_guard` in `EXISTING_RECORD_GUARDS`).
- **`scripts/highlight_alternatives.py`**: `CLUB_TITLE_RULES_VERSION` (stored per check as `club_rules`) re-opens once
  every match with a club channel from the last 60 days (59 uncovered today) - one version, not per-team timestamps.
- **`scripts/gap_finder.py`**: classifies an opponent-only clip on the missing side's own channel as matchable.
- **Harness**: `CLAUDE.md` "Coverage fixes: general first"; `scripts/tests/test_club_title_corpus.py` +
  `scripts/tests/fixtures/club_channel_titles_2026_12.json` (the real-title corpus every rule change must pass).
- Tests: `scripts/tests/test_club_opponent_only.py`, `test_club_title_corpus.py`.

### Europa League: official channels for ten more clubs (2026-12-09)

- **`sources.json` `teams`**: club channels for Anderlecht, Omonia Nicosia, SK Sturm Graz, Viktoria Plzeň,
  NEC Nijmegen, AZ Alkmaar, Stade Rennais FC 1901, FC Red Bull Salzburg, GNK Dinamo Zagreb and Ararat-Armenia.
  - Before this, 20 of the 36 UEL clubs had no channel, and almost every uncovered match was between two of them.
    GB/IE had 52 of 90 played matches uncovered, ES 59 and FR 56.
  - I found each channel by its UEL highlights on the public YouTube pages (no API calls) and took the ID from the
    channel page.
  - Offline, 32 of 39 sampled titles pass the club tier (both teams + allowlist), e.g. "HIGHLIGHTS: RSC Anderlecht
    - Olympique Lyonnais", "SESTŘIH: … FC Viktoria Plzeň vs. SL Benfica", "AZ - Hapoel Beer-Sheva // Highlights".
- **`CLUB_SCORE_RECAP_CHANNELS`** (`highlights_common.py`): adds Stade Rennais and FC Ararat-Armenia. Their recaps
  carry no highlights word but always state the score ("Rennes tient tête à la Juventus ! (2-2)", "FC Salzburg vs
  FC Ararat-Armenia [2:0]"). That brings the sample to 38 of 39.
- **`CLUBS_CHANGED_UNSTAMPED`** (`highlight_alternatives.py`): lists the ten clubs, so their checks recorded before
  club stamps re-open once.
  - The 67 UEL records that already carry a stamp re-open by themselves.
  - Rennes' channel also serves Ligue 1.
- **Not covered:**
  - No official channel with UEL highlights was found for Beşiktaş, Ferencváros, Lech, Jagiellonia, Celje, Hapoel
    Be'er Sheva, OFI, Torreense or Lillestrøm.
  - Levski posts Cyrillic titles only.
  - Leverkusen's channel does post UEL highlights, but none were cached; that needs its own look.
  - Region availability is read by the pipeline.
- Tests: `scripts/tests/test_uel_club_channels.py`.

### Web Admin: ReFoot Config icon + the ReFoot app's launch spinner (2026-12-09)

- **Launch screen matches the ReFoot app's spinner.** It's copied from `refoot_flutter/web/index.html` `#splash`
  (light theme), which is plain HTML/CSS.
  - Background: white `#FFFFFF`, so it continues from the white Android splash.
  - Mark and logo: a 92px round logo in a 120px mark.
  - Ring: r=54 with a 4px stroke. The arc is `#2196F3` with a round cap, on a `rgba(33,150,243,.14)` track.
  - Motion: the Material indeterminate arc grows and chases (`sb-dash`, 1.4s ease-in-out) while the ring turns
    (1.4s linear). The fade is 420ms ease.
  - Reduced motion: a slow steady arc, as in the app.
- **`launch-spinner.svg`** (new): the ring as a file, shown with an `<img>`. Admin pages allow no inline SVG
  (`test_pages_icons.py`). The logo and ring are preloaded.
- **No gray page behind it:** `body.is-loading` is white, and the page under it stays `visibility: hidden` until
  `finishLaunch()`. The hide logic is unchanged.
- **The ReFoot Config icon is used everywhere.** It's `refoot-admin-icon-192.png`, the icon in `site.webmanifest`
  and the Android splash. It replaces the ReFoot app logo (`refoot-logo-96/192.png`, no longer referenced) on the
  launch screen and in the top bar. The favicon and `apple-touch-icon` already used it.
- **Name "ReFoot Config":** the top-bar wordmark (was "ReFoot"), the page `<title>` (was "ReFoot Channel Admin"),
  `apple-mobile-web-app-title`, the sign-in card, and `site.webmanifest` `name`/`short_name` (both were "ReFoot
  Admin").
  - An installed home-screen app may need reinstalling before the new label shows.
  - The password-manager username field keeps "ReFoot Admin", so saved passwords still match.
- Tests: `scripts/tests/test_admin_launch_config_icon.py`.

### Match status: `status_normalized` on every fixture (2026-12-09)

- Every cached fixture now carries **`status_normalized`**, one app-facing state from the provider's **original**
  code (table: [Match status](#match-status-status_normalized)). It is worked out **before** `sanitize_status`,
  so the original code isn't lost:
  - TheSportsDB's `ABD` / `INT`, published as `SUSPENDED`, keep `abandoned` / `interrupted`.
  - football-data's `SCHEDULED` (always a 00:00 UTC placeholder) reads `time_tbc`.
  - an unreadable code (published as `SCHEDULED`) reads `unknown`, logged once per run.
- `status`, `sanitize_status` and every score are unchanged; older app versions read them.
- `fixture_providers.normalize_status(provider, raw_code)` and `tsdb_status_normalized(event)` set it in each
  provider's write path:
  - football-data: `_normalize_artifact`, `sync_tournaments.build_group_matches` and the knockout passthrough;
  - TheSportsDB: its `strStatus`, in `season_matches`;
  - API-Sports: the provider and `sync_copa_tournament.py`.
- `stamp_status_normalized` runs just before each fixtures / tournament-groups write. The merge, stale-live
  finalizer and results ledger can change `status` after the build (a suspended match later FINISHED); a value
  that no longer fits is worked out again from `status`.
- `build_home_index.py` carries the field into the Home index.
- `tsdb_score` keeps the score under `SUSPENDED` (TheSportsDB `ABD` / `INT` / `SUSP`), so the app can show the score
  when play stopped (never as a result); older app versions ignore a score next to `SUSPENDED`.
- Web Admin: `summary.json` match rows carry the fixture's `status_normalized` as `status`; the Coverage rows show
  its label as plain text when it isn't `finished` (e.g. "Awarded"). Coverage counts don't read it.
- One-off `scripts/backfill_status_normalized.py` filled in the existing cache, with no API calls. UEL reads
  `strStatus` from `highlights/thesportsdb-rounds.json` by event id.
- Highlight matching still reads only FINISHED fixtures, and the match_id merge is unchanged (no duplicates).
- Tests: `scripts/tests/test_status_normalized.py`.

### Europa League: CBS Sports Golazo - Europe playlists (2026-12-09)

- **`sources.json`**: two new Europa League broadcaster playlists under a new label, `CBS Sports Golazo Europe`.
  - `PLJrSgXxwLS0s` (2026/27) and `PLF1A3xcj_XjauRnOMIAX0CQbMhJbbcDvN` (2025/26), on `@CBSSportsGolazoEurope`.
  - They hold "A vs. B: Extended Highlights | UEL League Phase MDn" for every played match. Offline, all 89
    titles on the page pass the tier-4 rules against the 2026 fixtures (including "Beer-Sheva", "RB Salzburg",
    "Lech Poznan").
  - It has its own label because discovery replaces a label's list with one playlist.
  - Only the playlists are configured: the channel's uploads also carry EFL, SPFL and UECL.
- **`rights/2026.json`**: a US · CBS / Paramount+ · highlights entry, approved. Region availability isn't known
  yet (probably US only); the pipeline reads it from `videos.list`.
- The Europa League sources fingerprint changes, so the alternatives pass re-opens every UEL match once. The
  audit's 8 no-clip matches are all in the playlist.
- `discover_playlists_readonly.py`: the label is in `_MULTI_COMP_LABELS`.
- Tests: `scripts/tests/test_uel_cbs_europe.py`.

### Coverage-gaps audit report (2026-12-09)

- **`docs/coverage_gaps_2026-12-09.md`**: a read-only audit of why Copa América 2024, Euro 2024 and Europa
  League 2026 have the lowest Countries-tab coverage.
  - It documents the coverage formula.
  - Every uncovered match is bucketed: no clip anywhere, or region-only.
  - It also checks season windows and UEL fixture counts.
- **Main finding:** the "All" filter averages 11 hidden countries that were never researched.
  - Copa: 15% under All, 100% under Live + Testing.
  - Euro: 23% → 75%. Europa League: 40% → 50%.
  - Copa and Euro have clips for every match, all locked to single markets.
  - The UEL has 8 matches with no clip, between small clubs without channels.
- Its Euro France finding was fixed by #179.

### Euro 2024 France marked no-source (2026-12-09)

- **`rights/2024.json` gains a `no_source` row for euro-cup / FR.** France's two Euro 2024 candidates had already
  been checked and `rejected` on 2026-12-04, but no matching `no_source` row was ever added.
  - beIN SPORTS France has only half-time summaries and daily round-ups; TF1 has no Euro playlists.
  - Without the row, France was the one checked country still counting against the Euro total (ES already
    had its row).
- **Effect on the Countries tab:** Euro 2024 France shows n/a instead of 0% and is left out of France's All share.
  - Euro total: 23% → 25% (All), 75% → 94% (Live + Testing).
  - France's All share: 860/1000 → 860/949.
  - The Gap finder stops searching Euro France.
- **The app is unaffected:** it hides finished tournaments per country from the per-competition numbers, which
  ignore `excluded`.

### Web Admin launch screen (2026-12-09)

- **On load or refresh, the Web Admin now shows a full-screen launch screen**, the same as the ReFoot app's
  splash: the round ReFoot logo (`refoot-logo-192.png`, the header's mark) with a spinning ring around it.
  - It's static markup and CSS (`#launch-screen`, `body.is-loading`), so it's there from first paint.
  - The admin page stays hidden behind it.
  - Reduced motion slows the ring to one turn every 3 s.
- **It hides (`finishLaunch()`, a 250 ms fade) at the first of:**
  - a signed-in admin's first data load has settled: `loadAll()` returns `Promise.allSettled` over the section
    loads (coverage, candidates, alias gaps, countries, Gap finder, fetch log, pipeline runs). The page then
    appears fully drawn, without "Initialising…" or "Loading …" placeholders;
  - sign-in needs the user (any sign-in pane): the launch screen fades into the sign-in modal;
  - 10 s have passed (`LAUNCH_SAFETY_MS`). A slow section then shows its own state, and if sign-in still hasn't
    resolved, "Checking your sign-in…" shows.
- **Timing:** it stays up at least 700 ms (as the app's splash), so it never just flashes.
- **Nothing loads earlier than before:** data still loads only after sign-in (`afterUnlock()`).
  Feedback for things you start later (Reload, refresh buttons, Save) is unchanged.
- **Replaces** the previous change's 400 ms / 3 s "Checking…" timer and its `refootAdmin.wasSignedIn` hint.
  Both are removed: the launch screen covers that wait. A stale key left in `localStorage` is ignored.

### Web Admin: no "Checking your sign-in…" flash on refresh (2026-12-09)

- **A signed-in admin who refreshes goes straight into the admin view.** `admin.html` no longer opens the
  "Checking your sign-in…" pane as soon as it boots.
  - **How it works:** a `localStorage` hint, `refootAdmin.wasSignedIn = "1"`, is set whenever Firebase's
    `onAuthStateChanged` reports a user. It's cleared when the listener reports no user, and on sign-out.
  - **With the hint**, no modal shows while Firebase restores the session. "Checking…" appears only if that
    takes more than 3 s (`CHECKING_DELAY_HINT_MS`, e.g. offline).
  - **Without the hint** (first visit, private window, blocked storage), "Checking…" appears only if
    sign-in hasn't resolved after 400 ms (`CHECKING_DELAY_MS`), so fast resolves don't flash.
  - The listener cancels the timer the moment it fires, so the modal can't pop up after the page has loaded.
  - With no user, or a stale hint, the sign-in pane shows as before.
- **The hint is a display hint only, never proof of sign-in.** Admin data and actions still start only from
  `afterUnlock()`, after the listener confirms the user and loads their credentials, exactly as before.

### Lyon and Marseille recaps count as highlights (2026-12-09)

- **Club recaps that state the final score are accepted** from the channels in
  `CLUB_SCORE_RECAP_CHANNELS` (`scripts/highlights_common.py`): Olympique Lyonnais
  ("OL - Crystal Palace : Une victoire sous pression (3-2)") and Olympique de Marseille
  ("OM 1-0 LEVSKI SOFIA : …"). These titles have no highlights word, so the allowlist used to refuse them.
  - The title must name both teams and state a score that matches the FINISHED result (`is_score_recap_title`).
  - The blocklist still wins, and `SCORE_RECAP_NOT_TERMS` keeps out behind-the-scenes videos
    ("coulisses", "immersion", "vestiaire" …).
  - It applies to those two channels' uploads only (tier 1a/1b).
- **Gaps it closes:** the Gap finder's 2026-12-07 run found these recaps for 5 Europa League matches.
  - Lyon's recaps play in France; Anderlecht–OL and OM–Levski play everywhere.
  - That's +5 FR and +2 GB/IE/ES; it may also cover OM–PSG (Ligue 1) in France.
- **Re-checks:** `TITLE_RULES_VERSION` moves to Europa League 2 and Ligue 1 2, so matches still missing a
  country are checked once more. The Gap finder now treats these recaps as matchable instead of proposing
  a title rule.

### Kick-off notification events (2026-12-08)

- **`scripts/push_events.py` emits a new `kickoff` event**, keyed `{id}:kickoff` (one per match). It fires
  when a match shows live (IN_PLAY or PAUSED), within 30 min of its scheduled kickoff (`KICKOFF_WINDOW`),
  and still goalless.
  - If the first live sighting already has a goal, it gets the goal alert only.
  - An unsent kickoff event expires after 15 min (`PENDING_MAX_AGE`).
  - It carries the same fields as every event, including `short_display`.
- **Delay:** football-data's live-status lag plus up to one run (~5 min).
  - The UEL (TheSportsDB, no live statuses) never produces one.
- `refoot_flutter` #303 adds the kind to the Cloud Function and an opt-in Kick-off toggle in the app.
  - Deploy order: Functions first, then merge this.
  - Until Functions knows `kickoff`, it counts those events as invalid and skips them.
- `privacy.html` lists kick-off among the notification choices, in step with `refoot_flutter/web/privacy.html`.

### Notification short names read per-season standings (2026-12-08)

- **`push_events.standings_short_names()` reads `tournament-groups/{slug}/{season}.json` first**, newest season
  first, then the flat `tournament-groups/{slug}.json` while it still exists. Before, it read only the flat
  files, which #155 retires. Once those were gone, UCL/UEL `short_display` would have quietly fallen back to
  full names ("Manchester City FC").
- A new test covers per-season-only files and newest-season precedence. No change to events or triggers.

### Enriched notification events (2026-12-08)

- **`scripts/push_events.py` events carry more data, for later notification copy.** The change only adds
  fields. The Cloud Function (`refoot_flutter/functions/push.js`) doesn't read them yet, so every
  notification's title and body is unchanged. No trigger, window, cadence or event type changed.
- **On every event, each team (`home` / `away`) gains `short_display`**: a short name, always set when the
  team has a name. Sources in order, all local cached files:
  1. the home index's `shortName`, when it differs from the full name and has no number;
  2. the `shortName` in the standings tables of `tournament-groups/{slug}/{season}.json` (newest first, then
     the flat `{slug}.json`; same rule). UCL and UEL
     match entries have no short name, but their standings do: "Man City", "Barça";
  3. the curated name in `team-display-names.json`;
  4. the full name.

  The home index doesn't have standings, so (2) reads the same `tournament-groups` files the home index
  builds its tournament matches from.
- **Goal and goal-ruled-out events gain four integer fields**: `home_before`, `home_after`, `away_before` and
  `away_after`.
  - "Before" is the previous run's committed home index and "after" is this run's.
  - A missing score (no previous state, or the match hadn't kicked off) counts as 0. A 0 is always a real 0.
  - For a goal ruled out, "after" is below "before". Nothing is clamped.
- **`competition`** (the slug, e.g. `ucl`, `uel`) was already on every event and is unchanged. A later
  change can map it to a label, e.g. to add the missing Europa League name.
- Existing fields (`score`, `scorer`, `goals`, `home/away.name`, `short`, `official`) are untouched. A trace
  of the UCL Barcelona v Man City goal, ruled-out, final and highlights events, plus a Premier League goal, gave
  identical `notificationFor` output with and without the new fields.

### Audit reports moved to `docs/` (2026-12-08)

- **The four audit reports from 2026-12-08 are now committed under `docs/`.** Before, they sat uncommitted
  at the repo root. The text is unchanged except for one cross-reference.
  - `docs/CHANNELS_ALIASES_AUDIT.md`: how channels, playlists, aliases and team names are configured and matched.
  - `docs/CONFIG_ARCHITECTURE_PROPOSAL.md`: the proposed country-first config and Web Admin. It's a design
    still awaiting decisions, not a plan of record.
  - `docs/COPA_COVERAGE_AUDIT.md`: Copa América coverage per country, the coverage formula and what the Gap
    finder's Dismiss does.
  - `docs/UEL_US_COVERAGE_AUDIT.md`: the Europa League's US gaps and a semi-automatic gap-finding process.
- They describe the data as of 2026-12-08. Several of their fixes have shipped since (#159-#171); the PRs
  and the entries below record what changed.
- README mentions now point at `docs/`. Older notes in `rights/2024.json` and one code comment still name
  the files without a path.

### Coverage tab: no-source pairs are n/a for a single country too (2026-12-08)

- **Before:** #170 made the Countries tab and the All countries grid show **n/a** for a competition the
  rights registry lists under `no_source` for a country (report `excluded`), e.g. Copa América in GB.
  The Coverage tab's **Coverage for [country]** view (#158) missed it, so it showed a red **0/32** with
  **32 missing**.
- **Now** that row shows a muted **n/a**, with no "missing" button and a grey bar. Its tooltip gives the
  count and says the pair is left out of All. The match rows still list each match.
- **Grid legend:** adds an **n/a** key, which shared the grey of **No data** before; n/a cells are italic.
- **Unchanged:** the numbers and the formula.

### No-source pairs: n/a in the Countries tab, out of All, skipped by the Gap finder (2026-12-08)

Fix 4 of `docs/COPA_COVERAGE_AUDIT.md`. Copa América 2024 at 0% in GB, IE, ES and FR pulled their All share down
although the registry already records that no source exists there.

- **`rights/{season}.json` gains an optional `no_source` list**, for pairs checked and found to have no
  highlight source at all: `{competition, country, checked, notes}` (schema `noSource`). It sits beside
  `entries`, so the health scan and the matcher are unchanged. Remove a pair when a source turns up.
  - `rights/2024.json` marks Copa América GB/IE/ES/FR and Euro 2024 ES. Each has a rejected entry whose
    notes say no source was found. Euro FR is not marked: its notes don't rule out every broadcaster.
- **`country_coverage.py`:**
  - Each competition lists such countries in `excluded`, read from the rights file of the competition's
    own season.
  - Top-level `playable` leaves those pairs out, and the new `finished_by_country` is each country's
    denominator for All.
  - Per-competition `playable` / `finished` are unchanged, so the app still hides Copa in those countries.
- **Effect on All today:** GB 91% → 94% (933/992), IE 90% → 93%, ES 84% → 91% (858/941), FR 84% → 86%.
  US and CA are unchanged.
- **Web Admin:** excluded cells show **n/a**, in the Countries table and the Coverage grid. All, and the
  total row, use `finished_by_country`, and older reports fall back to `finished`.
- **Gap finder:** `collect_targets` skips a competition's excluded countries, so it stops spending
  searches on them.

### Docs: per-season coverage copy naming; Gap finder time in the admin (2026-12-08)

Fixes 1 and 13 of `docs/COPA_COVERAGE_AUDIT.md`. No behaviour change.

- **`reports/country-coverage/{season}.json` is named after the run's league season**, not after the
  editions it counts. `country_coverage.py` saves it as `current_season(now)` (start year, rolls over on
  1 August UTC), but each competition inside it is counted for its own latest season, the newest year folder under
  `highlights/{slug}/` (its row's `season`). For the World Cup, Euro and Copa that is their latest edition (Copa América
  2024 and Euro 2024 are inside `2026.json`). Read a competition's edition from its row, not the file name.
- **The Gap finder's empty state in the Web Admin said "runs daily at 08:20 UTC".** The job moved to
  09:00 UTC with the shared quota tracker (see the cron table below); the text now says 09:00 UTC. Older
  entries below that say 08:20 describe the schedule at that time.

### Europa League in the alias-gap detector; ASCII channel-handle guesses (2026-12-08)

README entries for #159 and #160, which were merged without one. Both came out of the Europa League US
audit (`docs/UEL_US_COVERAGE_AUDIT.md`).

- **`detect_alias_gaps.py` now scans the Europa League** (#159). `TOURNAMENTS` lacked `uel`, so a UEL match
  with no clip was never checked for a team-name alias gap. A test now checks that every tournament slug
  maps to its `COMPETITION_SLUG_MAP` name.
  - **Recovers:** nothing today. None of the 15 US UEL gaps is an alias problem; their rights holders never
    published those matches.
  - **Adds:** the 8 UEL matches with no clip at all to each daily run, at most about 70 units per run within
    the job's 500.
  - **Proposals:** they still need approval in the Alias tab.
- **Gap finder channel guesses are ASCII** (#160). `handle_guesses()` kept letters that Unicode
  decomposition can't strip, so Jagiellonia Białystok was probed as `@jagielloniabiałystok`, a handle that
  can't exist. It now spells out ł, ø, đ, ð, ħ, ı, ŀ, ß, æ, œ and þ, and drops any other non-ASCII letter.
  - ASCII names keep the same guesses.
  - Tests cover Białystok, Lillestrøm, Beşiktaş, Ferencváros and Đorđe.
  - The quota budget is unchanged.

### Alternatives pass: accept before the region preference, page past refused clips (2026-12-08)

- **What was lost:** 4 Copa América matches had no clip in Canada (found by `docs/COPA_COVERAGE_AUDIT.md`),
  and Euro 2024 shows the same pattern. TSN's Canada-only highlights existed and passed the title check,
  but the filters threw them away:
  - **Filter order** (1189120 Argentina v Canada, 1189122 Peru v Canada, 1189124 Canada v Chile): in
    `resolve_videos_for_fixture`, the region preference ran before `accept`. It kept only TSN's
    interviews, which play everywhere, and dropped the Canada-only "FULL HIGHLIGHTS". `accept` then
    refused the interviews, so the broadcaster tier returned nothing. Now `accept` runs first, and the
    region preference only chooses among clips that would be taken.
  - **Page stop** (1146311 Uruguay v Bolivia, inferred): `search_playlist` stops at the first page with
    any candidate. When `accept` refused everything on it (a "GAME IN 25" clip), later pages were never
    read. In alternatives mode, `_try` now searches again past the refused candidates
    (`search_playlist(exclude_ids=...)`). It stops when a round finds nothing new, or after
    `MAX_YT_PAGES` rounds.
- **Quota:** pages already fetched in the run come from `page_cache`. An extra round costs at most one
  `videos.list` unit, plus any further playlist pages, all within the alternatives pass's existing
  budget. The normal fetch (no `accept`) is unchanged.
- **Every match gets one re-check:** `ACCEPT_VERSION` is now 3 (part of the sources fingerprint), so the
  alternatives pass looks at every checked match once more, spread over runs by its budget as with
  version 2, and these 4 matches re-open.
- **Not changed:** what counts as a highlight. "MATCH IN 25" / "GAME IN 25" condensed matches are still
  refused (`TITLE_ALLOWLIST`); whether they should count is a product call (audit section 3).
### Web Admin: Coverage per country + All countries grid (2026-12-08)

- **Why only one view before:** the Coverage tab wasn't hard-coded to the US. It counted a match as
  covered when it had *any* clip, wherever that clip plays, because `highlights/summary.json` had no
  per-country data and the tab had no country selector. `reports/country-coverage.json` already had
  every country's numbers per competition, but only the Countries tab used them.
- **Coverage for [country]:** a picker under the status filter, shown on the Coverage tab only. It lists
  each country the status filter shows, with its round flag, plus the selected country even when the
  filter would hide it (a note says how many are left out, with **Show all**). The default is the US.
  The choice is saved in `localStorage` (`refootAdmin.coverageCountry`), so it holds across tabs and
  reloads. A stored country that leaves `countries.json` falls back to the US.
  - **Competition rows** show that country's numbers from `reports/country-coverage.json`, with the
    same formula as the Countries tab (and `docs/COPA_COVERAGE_AUDIT.md` section 1): matches with at least one
    clip whose cached `region` plays there ÷ finished matches. A country the report doesn't have yet
    shows **no data**, never 0%. Bar colours use the Countries tab's bands: green 90%+, orange 60-89%,
    red under 60%.
  - **Match rows:** a match counts as covered only when one of its clips plays in that country. Until the
    first fetch run after this change rewrites `summary.json`, a note says the rows still show a clip in
    any country.
  - **Country report updated …** (the report's `generated_at`) is shown next to the picker. Hover it for
    the match list's time.
- **All countries:** a grid with competitions as rows (plus an All competitions row) and the
  status-filtered countries as columns. Each cell shows the percentage in the same colour bands, or
  grey **no data**. Tap a cell to open that country's view with that competition's match rows expanded.
  On phones the grid scrolls sideways while the competition column stays in place.
- **`summary.json` per-country fields** (`highlights_common.generate_summary`, cache only, no API):
  - top-level `countries`: every code in `countries.json`, any status;
  - per covered match, `not_in`: the countries where none of its clips plays, omitted when empty, from
    the same `region_is_playable_in` as the report.

  An uncovered match carries no list, because it plays nowhere. Nothing else reads these fields (the
  Flutter app doesn't read `summary.json`).
- **New countries appear on their own:** add the country to `countries.json` (and its `flags/{code}.svg`).
  The next fetch run measures it in both files, and the picker and grid list it with no code change.
- **Not shown separately:** a competition with no rights holder in a country. Nothing in the config
  records that yet (see `docs/COPA_COVERAGE_AUDIT.md`), so it shows as a normal low percentage.

### Web Admin: country flags, status filter, Channels in the Coverage style (2026-12-08)

- **Status filter (top of every tab): All / Live / Testing / Hidden.** Multi-select; the default is
  **Live + Testing**. The choice is saved in `localStorage` (`refootAdmin.statusFilter`), so it holds across
  tabs and reloads. Picking All, or clearing every chip, shows all statuses.
  - **Countries:** only countries with a selected status are listed. The totals row is labelled with the
    filter (e.g. "Live + Testing (6)") and pools the shown countries' matches; the per-country numbers are
    unchanged.
  - **Gap finder:** gaps and proposals for countries outside the filter are left out.
  - **Never silent:** whenever something is left out, a note says how many ("11 countries not shown,
    showing Live + Testing") with a one-click **Show all**. A country with an unsaved status change always
    stays in view.
  - **Not filtered:** anything without a country status: competitions, channels, broadcasters, aliases,
    candidates and Coverage. A country missing from `countries.json`, or with no status, is always shown.
- **Round flags, stored locally in `flags/{code}.svg`** (lower-case ISO code; the UK is `gb.svg`). They are the
  same circle_flags art as the app (MIT, see `flags/LICENSE`), drawn with the channel avatars' round
  style. `pages.yml` publishes `flags/`. No emoji flags and no external images; a code without a file shows a
  neutral round placeholder with the code.
  - **Adding a country:** add it to `countries.json`, then copy its SVG from circle_flags
    (`assets/svg/{code}.svg`) to `flags/{code}.svg`. `test_admin_flags_status_filter.py` fails if a country
    has no flag file.
- **Channels now match Coverage:** the black competition headers are white with a hairline border, the
  competition names are no longer upper-case, the team counts are neutral chips, and the white-only
  competition icons are inverted so they stay visible. The unused `--surface-dark-bg` token is gone; the
  `--on-dark-*` ramp stays for the blue header and toasts.
- **Phones (≤600px):** text is at least 14px (`--font-small` is 14px under 1024px; only the small upper-case section
  labels stay at 12px), flags and competition icons are 28px
  (`--flag-size`), and tap targets are at least 44px (`--tap-min`). These rules sit in one final
  `@media (max-width: 600px)` block, so they win over the base rules above them.
- **Shared styles:** flags (`.ctry-flag`), code chips (`.cc-chip`), filter chips (`.sf-chip`) and the
  filter note (`.ctry-filter-note`, `.link-btn`) use only the existing tokens.
- **No dark mode:** the admin has no dark theme, so it was checked in light only.

### Per-season tournament files keep the flat file's `generated_at` (2026-12-08)

- **`tournament-groups/{slug}/{season}.json` is now an exact copy of `tournament-groups/{slug}.json`,
  `generated_at` included.** At first it skipped timestamp-only rewrites, so its stamp lagged the flat
  file's (`uel/2026.json` was 17.5 hours behind on 2026-12-08).
- **Why it matters:** the app treats a current-season tournament file older than 7 days as stale and goes to
  the live API. Once the app reads the per-season file, a lagging stamp would turn UCL/UEL "stale" during a
  quiet stretch such as the winter break, while the flat file still reads fresh.
- **No extra commits:** `commit_gate` skips runs whose only changes are timestamps, and the flat file
  changes in the same runs anyway. Past seasons' files stop changing once the flat file moves on, as before.
- The Home index and country-coverage copies already carried the flat file's stamp; they are unchanged.
- **Files:** `scripts/sync_tournaments.py` (`archive_season`), `scripts/tests/test_sync_tournaments.py`,
  `scripts/tests/test_per_season_files.py`.

### Region and embed clean-ups read the YouTube API, not watch pages (2026-12-08)

- **`scripts/strip_region_restricted.py`** (drops geo-locked clips when the match has a global one) now
  reads `contentDetails.regionRestriction` from `videos.list` (`part=contentDetails`). Before, it scraped
  each watch page's `regionsAllowed` meta tag.
- **`scripts/prune_non_embeddable.py`** (drops embed-disabled clips when the match has an embeddable one)
  now reads `status.embeddable` and `status.privacyStatus` from `videos.list` (`part=status`). Before, it
  probed oEmbed.
- How they ask: 50 ids per call (1 unit), through the shared quota tracker, as jobs
  `strip-region-restricted` and `prune-non-embeddable` (100 units each in `quota-config.json`).
- Over budget, they stop cleanly and leave the remaining clips alone.
- Shared helper: **`scripts/video_status.py`**. Each video comes back in one of three states:
  - found;
  - **missing**, when the batch worked but the video wasn't returned. It counts as removed: locked for the
    region pass, not embeddable for the embed pass;
  - **unknown**, when its batch failed or the budget ran out.
- A match with any clip in an unknown state is skipped, so an API error or a budget stop never removes,
  restricts or prunes a clip.
- Region rule = the pipeline's (`region_is_restricted`):
  - an `allowed` list is locked, and an **empty** one plays nowhere;
  - a non-empty `blocked` list is locked;
  - no restriction, or an empty `blocked` list, is global.
- The output lines and the highlight file format are unchanged. Three counters are added at the end:
  removed, unknown and skipped.
- Neither script runs in a workflow. Run them locally with `YOUTUBE_API_KEY`, `--dry-run` first, then
  commit the units with `python scripts/quota_sync.py`.
- No script reads YouTube watch pages or oEmbed any more, and `test_video_status_cleanups.py` guards that.

### Web Admin: correct next-fetch time, every scheduled job monitored, docs match the pipeline (2026-12-08)

- **Next fetch** (Fetch log card): the time comes from the latest `fetch-highlights` run plus its cadence in
  `pipeline-jobs.json` (5 minutes, the cron-job.org dispatch). It shows "running now" or "due now" when that
  applies. Before, it assumed a GitHub cron every 4 hours, which hasn't existed since the external
  dispatcher took over.
- **Pipeline runs** now also monitors the four scheduled YouTube jobs, with the cadence their crons really
  have:
  - `detect-alias-gaps` and `gap-finder`: daily, 3 h grace;
  - `discover-season-playlists` and `source-health-scan`: weekly, 1 day grace.

  `test_pipeline_jobs.py` now fails if any workflow with a live `schedule:` is missing from
  `pipeline-jobs.json`, or is listed with the wrong cadence.
- **Docs fixed** (README + `CLAUDE.md`):
  - fetch runs every ~5 minutes, not every 4 hours;
  - adding a country is a `countries.json` edit (the admin's Countries tab), not a code change;
  - `search.list` is used only by the capped, propose-only candidate finder;
  - the two retired clean-up workflows are gone from the docs;
  - the YouTube quota resets at midnight Pacific.
- **Not changed:** the admin's channel-URL lookup still calls `channels.list` from the browser, with the
  key you enter at sign-in. It is an interactive lookup, so the options for moving it are in the PR, not
  built here. No YouTube key is in `admin.html` or was ever committed.

### Per-season files for tournament groups, the Home index and country coverage (2026-12-08)

- **Three more caches follow the `{type}/{slug}/{season}.json` layout**, next to their flat files:

  | Flat path (**deprecated**, still written as is) | Per-season path (new) | Season key |
  |---|---|---|
  | `tournament-groups/{slug}.json` | `tournament-groups/{slug}/{season}.json` | UCL/UEL: league season. World Cup / Euro / Copa: tournament year |
  | `home-index/{YYYY-MM}.json` | `home-index/{season}/{YYYY-MM}.json` | league season of the month |
  | `home-index/index.json` | `home-index/{season}/index.json` (only that season's `months`) | league season |
  | `reports/country-coverage.json` | `reports/country-coverage/{season}.json` | league season of the run |

- **Season keys.** The league season is its start year and rolls over on 1 August UTC, the same rule as
  `season_utils.current_season`, `rights/{season}.json` and the app's `SeasonDateCalculator`: July 2026 is
  2025, August 2026 is 2026. The World Cup, Euro and Copa are keyed by tournament year (World Cup 2026 is
  `2026`, though it is played in league season 2025). The rules live in one place, `scripts/season_paths.py`.
- **Dual-write.** Each writer keeps writing the flat path with exactly the content it always had, and writes
  the per-season copy next to it. The app and the Web Admin read the flat paths until they switch. **Don't
  remove the flat paths** until the app has moved (see the follow-up list in the PR).
  - `sync_tournaments.py` writes the per-season file for **every** `tournament-groups/*.json`, not only the
    tournaments fetched this run, so Copa (its own job, paused) and the World Cup / Euro get one too. A file
    without a `season` field is keyed by its first kickoff's year.
  - `build_home_index.py` files each month under its league season and prunes stale per-season files the
    way it prunes the flat ones.
  - `country_coverage.py` keeps the per-season copy equal to the flat report, and creates it once even when
    the numbers did not change (the first run, or the first run of a new season).
  - All three skip writes when nothing changed, so there's no extra commit churn. (The tournament copy
    first skipped timestamp-only changes too; it now copies `generated_at` as well, see above.)
- **Web Admin:** the Countries tab reads `reports/country-coverage/{season}.json` first and falls back to
  the flat report.
- **`fetch-highlights.yml`** also commits `reports/country-coverage/`. `tournament-groups/` and `home-index/`
  were already added whole.
- **Seeding the copies (one-off, optional):** `scripts/migrate_per_season_files.py` copies today's flat files
  into their per-season paths, with no API calls. The writers create the same files on their next run anyway.
  Run it on a branch, never on main:

  ```
  python scripts/migrate_per_season_files.py           # dry run: prints the plan, writes nothing
  python scripts/migrate_per_season_files.py --apply   # writes the copies (flat files untouched)
  git add tournament-groups/ home-index/ reports/country-coverage/
  git commit -m "chore: seed per-season files [skip ci]"   # then open a PR
  ```

  On today's data, it writes 31 files: `world-cup/2026`, `euro-cup/2024` and `copa-america/2024`; 24 month
  files under `home-index/2023|2025|2026/` plus three season manifests; and `reports/country-coverage/2026.json`.
  `ucl/2026` and `uel/2026` are already up to date.
- **`fixtures/seasons.json` `tournament_archives`** now also lists `world-cup`, `euro-cup` and
  `copa-america`. The shape is unchanged. The app lists only years before its current one, and each of these
  is the current edition, so no season selector changes today.
- **Files:** `scripts/season_paths.py` (new), `scripts/migrate_per_season_files.py` (new),
  `scripts/sync_tournaments.py`, `scripts/build_home_index.py`, `scripts/country_coverage.py`, `admin.html`,
  `.github/workflows/fetch-highlights.yml`, `scripts/tests/test_per_season_files.py` (new).

### One shared YouTube quota tracker, per-job budgets, schedules clear of the reset (2026-12-08)

- **Every YouTube-spending script records its units in `highlights/quota-tracker.json`**, by quota day, job
  (the workflow) and method, through one module: `scripts/youtube_quota.py`. Before, only fetch and the
  main backfill wrote it; the other nine jobs spent units nobody else could see.
- **The quota day is YouTube's**: midnight `America/Los_Angeles`, so 08:00 UTC in winter (PST) and 07:00 UTC
  in summer (PDT). It is never UTC midnight.
- **Budgets are in `quota-config.json`**: the daily limit (10,000), a budget per job and a **fetch reserve**
  (6,000). No job but fetch may spend into the part of the reserve fetch hasn't used yet. Each call is checked
  **before** it is made. Over budget, the job saves its checkpoint, logs the units used and left, and exits
  green.
- **Tracker writes no longer race.** Scripts write only this runner's units, to `highlights/.quota-run.json`
  (git-ignored). Each workflow's last step, `scripts/quota_sync.py`, re-reads the tracker on main, **adds** the
  units and commits them `[skip ci]` as `github-actions[bot]`. It retries 5 times with backoff and fails
  loudly if every attempt fails. The backfill also syncs after each competition.
- **`highlights/backfill.lock` is gone** (it was never committed, so a fetch on another runner never saw it).
  Fetch and backfill now share the `youtube-quota` concurrency group instead. While a backfill is queued or
  running, fetch runs without YouTube outside the group: scores, standings and alerts carry on, and the 5-minute
  dispatches can't replace the backfill's pending slot.
- **Low-priority schedules moved off the reset** (see [Quota budget](#quota-budget)):

  | Job | Old | New |
  |---|---|---|
  | `detect-alias-gaps` | 08:00 | 08:30 |
  | `gap-finder` | 08:20 | 09:00 |
  | `discover-season-playlists` (Mondays) | 06:00 | 09:30 |
  | `source-health-scan` (Mondays) | 09:00 | 10:00 |

  The 08:00 slot was right at the PST reset, and Monday 06:00 fell late in Sunday's quota day.
- Unchanged: what is fetched, how titles match, and the cache output. API-Sports calls and their own tracker
  are unchanged too.
- **Files:** `scripts/youtube_quota.py`, `scripts/quota_sync.py`, `quota-config.json`, every YouTube script
  and workflow, `scripts/tests/test_youtube_quota.py`.

### Web Admin: audit round 4 - Countries cards, touch reorder, Undo, shortcuts, full-width Countries (2026-12-08)

- **Countries under 1024px is a card per country**: name + status pill on top, then every column as a labelled
  value (`data-label`), so nothing scrolls sideways and the column names can't scroll out of view (they did after
  #148 removed the table's own scroll box). Full screen keeps the table.
- **Broadcaster reorder works on touch and keyboard**: drag the grip with a finger (pointer events; the page scrolls
  near the edges), or focus it and press the up / down arrow keys. The grip is a 44px target on touch screens. Mouse
  keeps HTML5 drag and drop.
- **Deleting a broadcaster offers Undo** in the toast; it puts the row back where it was.
- **Leaving with unsaved country statuses asks first**, like unsaved Channels edits already did.
- **Pipeline runs**: one row per job on phones/tablets: dot + name, its status underneath.
- **Small print one step up on touch screens**: Coverage times, pipeline details, section labels, evidence lines
  (11px -> `--font-small` / `--font-xs`).
- **Desktop shortcuts**: Ctrl / Cmd+S saves what's unsaved (Channels first, else country statuses); `/` focuses the
  open tab's search box.
- **Desktop Countries uses the full width** (`--content-max-wide`, 1600px) and its column names wrap, so all 14
  columns fit at 1440px. The table keeps its own scroll box on desktop, so its headers stay pinned.

### Web Admin: mobile pass - status pills, bottom tab bar, Save bar, one scroll at a time (2026-12-07)

- **Countries status** is a coloured pill (Live green, Testing blue, Hidden grey) with a visible border and a
  chevron; an unsaved change gets a halo. It's still a native select, so a phone opens its own picker.
- **Control borders**: text inputs and selects use `--control-border` (#8C8C8C, 3.4:1 on white) instead of
  `--border` (1.3:1), meeting WCAG 1.4.11 for controls.
- **One scroll at a time** under 1024px: the Countries table scrolls sideways only; the page scrolls it up and down
  (full screen keeps its own box).
- **Phone (<= 600px) bottom tab bar**: the five sections sit at the bottom as icon-over-label tabs within thumb reach,
  with their badges; no sideways scrolling.
- **Save bar** (under 1024px): while there are unsaved Channels edits or country statuses, a bar above the tab bar
  says so and saves ("Save to GitHub" / "Save statuses"), pressing the real button. Toast and Back to top sit above it.
- **Tabs remember their scroll position**; a section you haven't visited starts at the top.
- **Channel / playlist ID inputs** don't autocapitalise, autocorrect or spell-check on a phone keyboard.
- **Back to top** button once you're two screens down (phone / tablet).

### Web Admin: audit round 3 - unique team rows, readable phone headers, AA contrast, labels (2026-12-07)

- **Team rows** had per-team ids (`dot-<team>`, `inp-<team>`), duplicated for every team in two competitions (88
  clashes), so approving a channel candidate updated only the first copy. Rows are matched by `data-team` now: every
  copy updates (green dot when that row has a playlist, else yellow).
- **Contrast (WCAG AA):** palette tokens one shade darker - `--blue` #1976D2, `--blue-dark` #1565C0, `--green`
  #2E7D32, `--red` #D32F2F, `--muted` #666666, `--warning-strong` #B45309 (orange text; `--yellow` stays for dots and
  fills). Fixes white-on-blue tabs / pills / badges, green / orange / red counts and percentages, grey notes on the page
  background. `theme-color` and `site.webmanifest` follow the blue.
- **Phone (<= 600px) competition headers** keep the name: two rows (chevron, flag, name, team count; then the official
  channel and Open) instead of a bare flag. Team lists start with a key (Channel / Playlist / Open on YouTube); the
  chip words stay for screen readers.
- **Tap targets / text:** Add broadcaster / Add team rows and Pipeline runs log links are 44px on phones; Coverage
  section and gameweek headers 10px -> 11px.
- **Labels:** the header "GitHub" button is now **Save** (aria-label "Save to GitHub"); Reload and every YouTube play
  button have labels.
- **Countries table:** the country column stays pinned while scrolling sideways; a soft shadow marks more columns.

### Web Admin: no status-stripe sliver at the Add broadcaster corner (2026-12-07)

- Channels: a competition block draws its status (green / yellow / red) as a 4px inset stripe down its left edge,
  normally hidden behind its opaque rows. "Add broadcaster" (and "Add team") inherited the general 4px button radius,
  so a sliver of the stripe showed at their top-left corner. Both full-width rows now have square corners.

### Web Admin: tab-bar fades, run links, Completed search, folded explainers, local times (2026-12-07)

- **Phone tab bar:** a side with tabs off-screen gets a fade (sticky pseudo-elements in the bar's own white,
  toggled by `updateTabFades` on scroll / resize). Not a mask, which made the bar see-through before.
- **Pipeline runs:** "Failed" (and an overdue row's "last: failure") links to that run's GitHub Actions page
  (`run.html_url`, github.com only), in a new tab.
- **Completed views:** over 5 decisions, a search box (title, detail, state). The newest 20 show first, then
  "Show 20 more (N left)". The query and page survive a redraw (an Undo).
- **Explainers:** the Alias, Gap finder and Countries paragraphs fold under "How this works" (44px on phones),
  closed by default. Each remembers being opened (`localStorage` `rf_explain_<panel>`).
- **Times:** every "HH:MM UTC" also shows your own time when your zone isn't UTC ("23:56 UTC · 18:56 local", the
  weekday added when the local date differs): last fetch, next fetch, Pipeline runs, Gap finder and Countries reports.

### Web Admin: audit fixes - paused-job text, Undo in the toast, inline Add team (2026-12-07)

- **Pipeline runs:** a paused job's "(last run ..., failed)" used `--font-small` (13px, 14px in the phone touch layer),
  bigger than the 11px panel it sits in. It now inherits the row's size and stays muted.
- **Undo in the toast:** approving or rejecting an alias (Alias tab or Gap finder) and rejecting / dismissing a Gap
  finder proposal shows an **Undo** button in the confirmation toast. One tap runs the same Undo as the Completed view
  (`undoAliasDecision` / `undoGapRejection`) and reports back in the toast. A toast with an action is tappable (44px
  button), wraps instead of running off a phone screen, stays 6 s (longer under the pointer); plain toasts are
  unchanged. Toasts are now announced to screen readers (`role="status"`, `aria-live="polite"`).
- **Channels → Add team:** the browser `prompt()` / `alert()` became an inline form in the list: a name field that
  suggests every team name from the synced rosters, Add / Cancel, Enter / Escape, and a message under it (empty
  name, already in this list, or "Not in any synced roster" as a spelling hint). No `prompt()` / `alert()` is left.

### Web Admin: icons centred on their text (2026-12-07)

- Every UIcons icon sat 1-2px above the middle of its text (most visible: the check / cross in the Approved and
  Rejected pills). A UIcons glyph has no descent, so in a normal line it rides above the capitals. Every `fi-br-` `<i>`
  is now an inline-flex box (`:where(...)`, zero specificity), exactly the glyph's 1em, so the flex rows it sits in
  centre it: badges, buttons, chips, card headers, icon-only buttons (the expand chevron was 5px off). In plain
  inline text it still sits on the baseline. The Pipeline runs heading and the broadcaster drag handle became flex
  rows too. Checked across all five tabs by measuring each glyph's centre against its text: all within 0.5px.

### Web Admin: Undo for Gap finder decisions (2026-12-07)

- A rejected or dismissed proposal in the Gap finder's **Completed** view has the same two-tap **Undo** as alias
  decisions. It takes the proposal id out of `gap-rejections.json` (commit "Undo gap proposal rejection: ...").
  If today's report still lists it (rejected this session), it's back in Pending at once; otherwise
  `scripts/gap_finder.py` may propose it again on its next daily run, since it only skips rejected ids.
- An approved channel is approved because it's in `sources.json`, so its **Undo in Channels** commits nothing: it opens
  the Channels editor with that team's channel field cleared (every list the team is in) and marked unsaved. The
  editor's Save removes it.
- An id undone this session stays undone if a reload reads a stale CDN copy of `gap-rejections.json`.

### Web Admin: Undo for completed alias decisions (2026-12-07)

- Each alias decision in the Alias tab's **Completed** view has an **Undo** button. The first tap arms it ("Tap again
  to undo", danger outline, disarms after 4 s); the second commits, so a stray tap on a phone does nothing.
- Undo takes the short form out of `team-aliases.json` (an approval) or `alias-rejections.json` (a rejection) via
  the same commit path as Approve / Reject (commit "Undo alias approval: Team → …"), and from this session's lists so
  a reload can't bring it back. The proposal shows in Pending again while a report still lists it; the detectors may
  propose it again on their next run. `team-aliases.json` `_changed` is left alone; a rejection's `_changed` entry
  goes once the team has none left.
- Gap finder (non-alias) decisions have no Undo yet. Guarded in `scripts/tests/test_admin_completed_views.py`.

### Web Admin: bigger, easier-to-tap controls on phones (2026-12-07)

- Below 1024px (phones and tablets) every control is at least `--tap-min` (44px): channel / playlist /
  broadcaster inputs (were 28px), field chips (24px), the YouTube Open / play buttons (24px), delete ✕ buttons
  (23px), refresh / Go to (40px), Skip / Clear / Clear log and the Pending / Approved / Completed pills (36px),
  summaries (22px) and the Countries status selects.
- Text inputs use `--input-font` (16px), so iOS Safari no longer zooms the page when you tap one. Text tokens
  step up (`--font-base` 16px, `--font-small` 14px) and neighbouring buttons get `--touch-gap` between them.
- Measured at 360px: 66 of 67 visible controls reach 44px (the exception: video-title text links, which sit
  beside the full-width thumbnail that opens the same video). No horizontal page scroll. Desktop (>= 1024) is
  unchanged. The gallery shows the layer at phone width. Guarded by `scripts/tests/test_admin_touch_layer.py`.

### Web Admin: Completed view for Alias and Gap finder decisions (2026-12-07)

- The Alias tab and the Gap finder (Countries tab) have a **Pending / Completed** switch, like Candidates'
  Pending / Approved, with counts. Decided proposals used to disappear after a reload.
- **Completed** lists every decision, newest first, read from the decision files rather than today's reports:
  approved aliases (`team-aliases.json`, date from `_changed`), rejected aliases (`alias-rejections.json`), and
  rejected Gap finder proposals (`gap-rejections.json`, `rejected_at`), plus channel proposals already in
  `sources.json`. It's read-only (no undo).
- Rejecting an alias now also writes `_changed` (team → when) to `alias-rejections.json`. Older rejections show
  "date not recorded". Both detectors ignore the map (not a list).
- **Pending** lists undecided proposals only (an approved alias or channel used to linger there). A card you
  just decided keeps its badge in place until the list redraws (Refresh, switching view, reload).
- Guarded by `scripts/tests/test_admin_completed_views.py`.

### Web Admin: Pipeline runs read pipeline-jobs.json; Copa tournament shows Paused (2026-12-07)

- The jobs the Pipeline runs panel monitors moved from the hard-coded `MONITORED_WORKFLOWS` list in `admin.html`
  to `pipeline-jobs.json` (repo root, served next to the admin). Each job has `file`, `label`, `cadenceMin`,
  `graceMin`, `state` (`active` / `paused`) and optional `pausedReason` / `nextExpected`.
- A `paused` job is never OVERDUE: its row has a muted dot (`--status-paused`) and reads
  "Paused · reason · next: edition", with the newest run as muted secondary info ("last run 2026-10-05, failed").
  Copa tournament is paused (its cron has been off since #47: API-Sports account suspended, Copa 2024 complete),
  next: Copa América 2028 (9 Jun to 9 Jul 2028). The other jobs behave as before.
- If `pipeline-jobs.json` can't be loaded, the panel shows "Couldn't load pipeline-jobs.json". An unknown `state`
  is treated as `active`, with a console warning.
- `scripts/tests/test_pipeline_jobs.py` keeps it honest: every listed workflow exists, a paused job has no live
  `schedule:`, an active scheduled job has one.

### Standings, team-roster and Copa syncs re-pull before they push (2026-12-07)

- Standings sync failed on 2026-12-07 20:36 UTC: its bare `git push` was rejected ("fetch first") because
  the ~5-minute highlights run had committed to `main` in between. `sync-standings.yml`, `sync-teams.yml` and
  `sync-copa-tournament.yml` (paused, manual only) now push the way `fetch-highlights.yml` does: up to 5 tries
  of `git pull --rebase --autostash -X theirs origin main && git push`, aborting the rebase between tries and
  preferring this run's freshly generated files on a conflict. Never a force-push. Commit messages unchanged.
- `scripts/tests/test_workflow_push_race.py` fails on any workflow step that runs `git push` without a
  `git pull --rebase` before it in the same step.

### Web Admin: Coverage "N missing" filter is a real tap target (2026-12-07)

- The "N missing" filter on Coverage league rows was a 10px-text, ~16px-tall button. It is now a chip the size of
  the app's SelectionChip (`--chip-height`, `--font-small`, `--radius-chip`), with an invisible hit area that reaches
  `--tap-min`; the "N awaiting" chip beside it is the same size.
- With both chips a phone row would squeeze the league name to nothing, so the row wraps like the Channels team
  rows: the name keeps at least `--row-name-min` (renamed from `--team-name-min`, now shared by both) and the
  chips and bar move below it, right-aligned. Desktop rows stay on one 48px line.
  Guarded by `scripts/tests/test_admin_coverage_chips.py`.

### Web Admin: Channels team names stay readable on phones (2026-12-07)

- Opening a team's channel or playlist input no longer squeezes the team name to nothing on a phone. The row
  now wraps: the name keeps at least `--team-name-min` (a new token, 3 × `--space-6`) and the chips, input and
  play buttons move to their own right-aligned line, where the input shrinks to fit. Closed rows and desktop
  are unchanged. Guarded by `scripts/tests/test_admin_team_row_wrap.py`.

### Web Admin: count badges on Candidates, Alias and Countries (2026-12-07)

- The Candidates, Alias and Countries tabs show how many proposals are left to review, as a badge (hidden at 0;
  inverted on the selected tab; at the row's end in the desktop sidebar). The count is also in the tab's
  accessible name ("Alias, 1 to review").
- What counts (`updateTabCounts` in `admin.html`): Candidates = channel candidates neither approved nor skipped
  (the same number as its Pending pill); Alias = every alias proposal the tab lists, minus approved and
  rejected (a team + short form both jobs propose counts once); Countries = Gap finder proposals other than
  aliases, minus approved and rejected / dismissed. Counts update after each load and each decision.

### Every alias proposal is in the Alias tab (2026-12-07)

- Two daily jobs propose aliases: `detect_alias_gaps.py` (`highlights/alias-candidates.json`, 08:00 UTC) and the
  country-aware `gap_finder.py` (`reports/gap-finder/latest.json`, 08:20 UTC). The Gap finder's `kind: "alias"`
  proposals used to show only in Countries -> Gap finder, so a gap the detector misses (e.g. a match that already
  has a clip in one country, or a Europa League team) never reached the Alias tab.
- The admin's Alias tab now lists both, under "From the Gap finder · country gaps" for the second. A team + short
  form both jobs propose shows once, as the Gap finder card (countries it fixes + dry-run checks). Rejected ones
  stay hidden; nothing is auto-adopted.
- The Gap finder no longer lists alias proposals; it links to the Alias tab with how many are open. Either tab
  redraws the other after it loads and after an alias is approved or rejected.

### Alias Gaps cards show the videos (2026-12-07)

- Each Alias Gaps card now shows up to **3 videos** that revealed the gap, each with its **thumbnail** and quoted
  title (both open the video on YouTube) and, when the proposal has them, the uploader and the date it was added;
  then "+N more videos" when the detector saw more. Proposals written before `schema_version: 2` show the
  thumbnail and title only.
- The block is the Gap finder's, extracted as `videoBlock(ev, meta)` in `admin.html` (`.video-block`,
  `.video-thumb`, `.video-title`); the Gap finder's alias checklist is built on it. The thumbnail URL is derived
  from the video id - no API call.

### Alias Gaps proposals keep each video's id, date and channel (2026-12-07)

- `highlights/alias-candidates.json` is now **`schema_version: 2`**: each `evidence[]` item (and each flag's
  `video`) is an object `{video_id, title, published, channel, channel_id}` instead of the v1 `"videoId | title"`
  string. `published` is the date the clip was added to the playlist (`YYYY-MM-DD`); `channel` is its uploader.
  Evidence is listed newest first.
- Nothing extra is fetched: the matcher's debug records (`search_playlist` in `scripts/highlights_common.py`) now
  carry the playlist item's `publishedAt` and `videoOwnerChannelTitle` / `videoOwnerChannelId`, which
  `detect_alias_gaps.py` (`evidence_record`) keeps. A field the item didn't carry is an empty string. The
  thumbnail is not stored (it follows from the video id).
- The admin's Alias Gaps card reads both shapes (`aliasEvidence` in `admin.html`), so the file written before
  this change still shows. Showing the video itself on the card is a separate change.

### Web Admin: Reject matches Approve; proposal card actions sit inside the card (2026-12-07)

- Reject (Alias Gaps and Gap finder; Dismiss too) was a 26px box (12px text, 6px radius) beside a 44px pill. It
  is now the **danger outline** variant of the primary button: same height, padding, radius, font size and
  weight, outlined and labelled in `--danger`.
- Button shape comes from new tokens `--btn-h`, `--btn-pad-x`, `--btn-radius`, `--btn-font`, `--btn-weight`,
  `--btn-border-w` (the primary buttons keep their values).
- Alias Gaps cards put their actions in `.cand-card-foot` (shared with the Gap finder's footer) and inset their
  note and quoted titles like a Gap finder card (`--card-pad-x`), so Approve no longer sits on the card's edge.

### Web Admin: Coverage league rows are 48px tap targets (2026-12-07)

- Coverage league rows were 33px tall. New token `--row-min-h` (48px, Material's list row) sets their minimum
  height; padding drops to `--space-1` so a wrapped name still has room.

### Web Admin: one disclosure arrow everywhere (2026-12-07)

- Coverage rows, Channels competition headers and the Gap finder's `<details>` summary drew three different
  arrows (10px, 12px, and the browser's own triangle). They are now one component, `.chev`
  (`<span class="chev"><i class="fi-br-angle-right"></i></span>`), sized and coloured by `--chev-box`,
  `--chev-size`, `--chev-color` (`--on-dark-50` on the black comp header), `--chev-rotate-open` and
  `--motion-fast`. It turns on `.open` or inside an open `<details>`; no animation with reduced motion.
- `<summary>` hides the browser marker in both engines (`::marker` and `::-webkit-details-marker`).

### Web Admin: nothing widens the page on a phone (2026-12-07)

- The Countries tab was 446px wide at 360-430px: the Gap finder meta line (generated date · units · partial)
  couldn't wrap (`.cand-head-meta { white-space: nowrap }`). Section-head meta now wraps inside its head.
- Coverage names, the competition-header channel input and the team-row channel / playlist inputs can shrink to
  their row instead of being clipped at its edge; team rows grow (`min-height`) when their chips wrap.
- Wide tables keep scrolling inside their own box; desktop is unchanged.

### Standings zones: 2025/26 resolved, 2026/27 checked against the 2027/28 access list (2026-12-07)

- 2025/26 tables have no "possible" places any more: every cup cascade is settled from the real 2025/26 cup
  winners and the clubs that entered the 2026/27 UEFA competitions (6 places confirmed, 4 LaLiga places void).
- 2026/27 blocks checked against UEFA's initial 2027/28 access list (Circular Letter No. 54): no zone changes.
  The four Performance Spot notes now say the Europa League and Conference League places also move down one.
- Pinned allocations updated in `scripts/tests/test_standings_zones.py`. Record and sources: "Standings zones" below.

### Standings zones per season, with Europa / Conference League and "possible" places (2026-12-06)

- `standings-zones.json` v2: per competition `teams` + `standings_zones` keyed by season start year with a
  `default`; zones have `id`, `label`, `from`, `to`, `conditional`, `note`. Filled for 2025/26 and 2026/27 from
  UEFA's access list (Europa League and Conference League places were missing; '25/26 Premier League and LaLiga
  had five Champions League places). Details: "Standings zones" below.
- `scripts/standings_zones.py` validates it (CI test + `sync_standings.py` logs problems per table written).
- The app (refoot_flutter) reads the new shape; older app builds show no zones until they update.

### Incremental highlights: round backoff so fresh matches get the quota (2026-12-06)

- **Problem.** On 2026-12-05 the 8,000-unit daily cap ran out at 19:21:46 UTC, 4 minutes before Villarreal vs Real
  Sociedad (`match_id` 564776) finished. Its highlight only reached the cache at 08:06 UTC the next day, after the
  midnight-Pacific reset (12h41m after full time). Every 5-minute run had re-searched old rounds whose clips never
  arrive (Europa League matchdays 2-5, Premier League gameweek-14), each reporting "No changes", for about 75
  units a run.
- **Fix.** `scripts/poll_backoff.py`: incomplete rounds are re-checked every run only while their newest finished
  match is under 24 h old, then hourly (to 72 h), every 6 h (to 7 d), daily (to 14 d), and after that never:
  they're left to the manual backfill. Due rounds run newest first. Last-check times live in
  `highlights/poll-state.json`, committed with the cache. Details: [Round backoff](#round-backoff-incremental-run).
- **Unchanged.** The cron-job.org 5-minute cadence, `INCREMENTAL_CAP`, the quota reset, `playlistItems.list`-only
  searching, no API-Sports calls in the incremental run, complete rounds skipped, and the push deliver step after
  the cache commit. No quota is reserved for recent matches yet (next PR).

### Web Admin: installed app's launch splash uses the 1024px icon (2026-12-05)

The splash stayed blurry after #120 and a reinstall: the earlier sizing assumed Android's 240 dp system splash,
but a WebAPK's launch screen is drawn by Chrome. From Chromium's source:
- `ShortcutInfo::UpdateBestSplashIcon` (components/webapps/browser/android/shortcut_info.cc) tries **maskable**
  icons first, with ideal size `webapp_splash_image_size_ideal` = **128 dp** x DPR (common_dimens.xml): 336-512 px
  on phones.
- `ManifestIconSelector::FindBestMatchingIcon` takes the smallest icon at or above that ideal size, so it always
  picked `refoot-admin-maskable-512.png` and never the 1024.
- `SplashLayout` shows a maskable icon as an adaptive bitmap (`Icon.createWithAdaptiveBitmap`) in a view of up to
  128 dp. Only the centre 72/108 (2/3) of the bitmap shows: **341 source px stretched over 128 dp x DPR = 336-512
  device px, up to 1.5x upscaled**. That is the blur.

Fix: the manifest no longer lists a 512 maskable icon (the file is deleted; the generator stops writing it). The
maskable icons on offer are 192 and 1024, so for every ideal size from 193 to 1024 px the selector takes the
1024. Its centre 683 px fills the 128 dp splash with no upscaling up to DPR 5.3. The launcher icon (ideal 83 dp x
DPR, at most 332 px) also takes the 1024 and is downscaled. The 512 `any` icon stays (installability needs one
of at least 144 px). Icon URLs are bumped to `?v=4`. An installed app needs removing and re-adding to rebuild
its WebAPK with the new splash icon.

### Web Admin: 1024px icons for the installed app's launch splash (2026-12-05)

Measured every asset that draws the grey admin mark (all rasters; no page `<img>` shows it - the large logo on
"Checking your sign-in..." is Android's own launch splash, built from the manifest icons):

| Where it shows | Display size | DPR | Pixels needed | Largest native before | Verdict |
|---|---|---|---|---|---|
| Browser tab favicon | 16 CSS px | 2-3 | 32-48 | 32 (+192) | OK |
| iOS home screen (`apple-touch-icon`) | 60 pt | 3 | 180 | 180 | OK |
| Android launcher icon (adaptive, 108 dp) | 108 dp | up to 4 | 432 | 512 maskable | OK |
| Android 12+ launch splash (icon layer 240 dp, 160 dp circle visible) | 240 dp | 2.625-3.5 | 630-840 | 512 maskable | **Too small** (upscaled 1.2-1.6x) |

New `refoot-admin-icon-1024.png` (`any`) and `refoot-admin-maskable-1024.png` (`maskable`), 1024x1024, built by
`scripts/make_admin_icon.py` from the same 2048px work image (downscaled, never upscaled), cover the splash up to
DPR 4.2. They are listed in `site.webmanifest` beside the 192/512 icons. No page refers to the old 181px
`refoot-admin-icon-source.png`; the generator only samples its colours. The installed app picks the new icons up
when Chrome next refreshes it from the manifest (usually within a day) or after it is removed and re-added.

### Web Admin: candidate cards fit on phones, light section heads, matching header icons (2026-12-05)

- **Candidate cards.** On a phone, long unbreakable strings (`teams["FC Schalke 04"] = UC...`, channel ids) ran
  off the card's right edge, the channel id sat under "Open on YouTube", and the team name wrapped one word per
  line. The card head and each candidate row now wrap: the team name takes the free width, the Approved badge and
  `teams[...]` mapping drop to their own line (long tokens break), the channel id has its own monospace line
  (ellipsis if it can't fit; full id in the tooltip and copied whole), and below 520px the row's actions
  (Open on YouTube, Approved / Use this instead) get their own row under the info. Checked at 320/375px and
  desktop on both tabs: no element extends past its card.
- **Section heads.** The black band behind Candidates, Alias, Countries and Gap finder clashed with the light page.
  They are now light cards like the section bodies (white, card radius + elevation, dark label, blue icon, muted
  date); Pending / Approved chips are outlined. Countries keeps its full-screen and refresh buttons, now grouped
  at the right (`.cand-head-actions`) with the "updated ... UTC" line below on phones.
- **Header icons.** Save and reload drew 14px glyphs next to the 22px lock and settings: the glyph is the icon's
  `::before`, where an older `.btn-ghost` rule beat the size set in #117. On phones all four are now 22px on one
  centre line, and save / reload are bare icons like lock / settings (no pill fill). Save's dimmed
  nothing-to-save state is unchanged.

### Web Admin: installed-app icon and launch splash no longer cut to a circle (2026-12-05)

- **What was wrong.** The big blurry grey logo on the installed admin's loading screen is Android's own launch
  splash, built (like the launcher icon) from the manifest icons saved when the app was installed. The manifest
  marked the full-bleed square icon `"purpose": "any maskable"`, so Android cropped it to a circle and cut off the
  wrench and the centre circle. The files themselves are crisp (`refoot-admin-icon-512.png` is 512x512, rebuilt
  from 2048px in #113); `refoot-admin-icon-180/192/32.png` are 180/192/32px, and `refoot-admin-icon-source.png`
  (181px, the old original) is referenced by no page - the generator only samples its colours.
- **Fix.** New `refoot-admin-maskable-192.png` / `-512.png`: the same design at 66% size, every element (wrench,
  band, stem, centre circle) inside the 80% maskable safe zone, the quadrants and band extended to the edges and
  the centre circle drawn whole below the stem instead of running off the edge. `site.webmanifest` now lists the
  full-bleed icons as `"any"` and the new ones as `"maskable"`; every icon URL moved to `?v=3`.
- **Reproducible.** `scripts/make_admin_icon.py` rebuilds all six PNGs from the app's 1024px mark and the UIcons
  wrench glyph (nothing upscaled); rerunning it leaves the existing four byte-identical.
- **When it shows.** An installed app keeps its saved icon and splash until Chrome notices the changed manifest
  (usually within a day of opening it) or the app is removed and added to the home screen again.
### Web Admin: clean tab edges, bigger header icons, auto-refresh on return, full-screen Countries (2026-12-05)

- **Clean tab edges.** The scrolling tab row's edge fade was a CSS mask: its see-through edges let the content
  scrolling under the sticky bar (e.g. a black section band) show as a dark smear. The fade (CSS + its scroll
  listener) is gone; the row still scrolls and keeps the selected tab in view.
- **Header icons.** On phones the save and reload buttons are 44px circles with 22px glyphs, like lock and
  settings (18px glyphs where their labels show).
- **Auto-refresh on return.** The data already reloads on open (after unlocking, `loadAll`). An installed app
  resumed from the background kept stale data, so coming back to the page (visibility / back-forward cache)
  more than a minute after the last load runs the Reload button's own handler (`withSpin(reload-btn, loadAll)`):
  the same sources.json + cached JSON reads, never a workflow or a YouTube / football-data call. Skipped while
  locked, mid-load, or with unsaved edits; the workflow-status timer is started once however often it runs.
- **Full-screen Countries table.** A button on the Countries band opens the section full screen (Fullscreen API)
  and asks for landscape (`screen.orientation.lock`, ignored where refused); where full screen isn't granted
  within a second, a full-window overlay is used instead. In full screen the table fills what the band and Save
  leave, with tighter rows (landscape phone: ~7 columns x 5 countries); the same button, Esc or back exits.

### Gap finder: alias proposals show the clip and a dry run before approving (2026-12-05)

- Every missing highlight in a live/testing country is already examined automatically by the daily gap finder
  (08:20 UTC): a clip in a match's window that names one team but spells the other differently becomes an
  alias proposal in the admin's Countries tab -> Gap finder. Each alias proposal's evidence now carries the
  matcher's **dry run with the alias added** (`verify_alias` in `scripts/gap_finder.py`, stored as
  `evidence[].verified`): both teams named and which match it pairs with, title gate, days after the match vs the
  source's window, score agreement, published after kick-off.
- The Gap finder card shows, for each alias clip, its **thumbnail** (opens the video on YouTube), title, source
  and region, and a **"with this alias" checklist** (ticks / crosses), including the missing countries it would
  play in - so an alias can be checked to load the right video before **Approve alias** writes
  `team-aliases.json` (whose `_changed` stamp makes the next alternatives check re-search that team's matches).

### Aliases for every remaining competition (2026-12-05)

- Checked every team of the Premier League, LaLiga, Serie A, Ligue 1, World Cup, Euro 2024 and Copa America 2024
  against 3,871 titles from their sources (club playlists, league channels' uploads, broadcaster playlists;
  read-only probe, 87 units) plus the cache, using each fixture's real short name / TLA. Added only forms the
  titles actually use: **"Palace"** (Crystal Palace), **"R. Racing Club" / "Racing Santander"** (new entry),
  **"TéFéCé"** (Toulouse), beIN's **"Paris Saint German"**, TUDN's **"Brasil"** and **"Estados Unidos"**,
  Telemundo's **"Turquía"**, ITV's **"Portgual"** and RTÉ's **"Netherland"**. The last two fill Euro 2024 gaps
  (GB Portugal-Slovenia, IE Netherlands-Austria): `TITLE_RULES_VERSION["Euro Cup"] = 1` re-checks Euro matches.
- Not added: Man City's own "City" (a banned generic word), Nice's "Le Gym" (too generic). The rest were player
  spotlights, U21 / women's games, press conferences and full replays.
- Found: Fulham's club playlist in `sources.json` returns 404 (deleted or private); Fulham still has full coverage
  from other sources. Left as is for a decision.

### Bundesliga aliases: SV 07 Elversberg (2026-12-05)

- Checked every Bundesliga team's title tokens against 966 titles (the Bundesliga channel's uploads and its
  Bundesliga TV playlist, read-only probe of 16 units, plus the cache). Only **SV 07 Elversberg** had no entry:
  its sole token was the full "sv 07 elversberg", while the channel writes "SV Elversberg". Its matches still got
  highlights through football-data's shortName ("Elversberg"), but fixtures without one (alternatives
  fixtures rebuilt from a cached record, the gap finder) could not match. Added `SV Elversberg` / `Elversberg`.
  The other one-team titles were LIVE streams or other matches the same day. No re-check needed: every
  live/testing country already plays all Bundesliga matches.

### Web Admin: "Open config" works, crisp app icon, bigger UI (2026-12-05)

- **"Open config" works.** The Coverage tab's "Open config" on a missing match calls `gotoComp`, which opens that
  competition's block in the **Channels** editor - but it never switched to the Channels tab, so from Coverage it
  opened a block inside a hidden panel and nothing visible happened. `gotoComp` now switches to Channels first
  (as the Gap finder's channel approval already did), expands the competition and scrolls it just below the
  sticky header and tab bar; if the editor hasn't loaded yet it says so instead of doing nothing.
- **Crisp admin icon.** The grey wrench-over-pitch icon (favicon, Apple touch icon, and the installed app's icon
  and launch splash via `site.webmanifest`) came only from a 181px source; the 192/512px files were upscales. It is
  rebuilt from vector-quality sources: the app's 1024px mark (`refoot_flutter/assets/icon/app_icon.png`) recoloured
  region by region with the admin palette, plus a solid wrench from the admin's own UIcons font
  (`fi-br-wrench-alt`), drawn at 2048px and downscaled to `refoot-admin-icon-32/180/192/512.png` (same names;
  links carry `?v=2` so cached copies refresh). The in-app loading screen is a spinner, not this icon.
- **Bigger, pill-true tabs and UI.** A tapped tab flashed the browser's rectangular tap highlight over the pill:
  tap highlights are off and focus rings follow each control's radius, with a pill-shaped pressed state. Top tabs
  are 44px pills at 15px text; when they don't fit (phones), the row scrolls sideways instead of shrinking, with
  edge fades and the selected tab scrolled into view (`revealActiveTab` / `updateTabFades`). New `:root` touch
  tokens (`--font-base` 15px, `--tap-min` 44px, `--control-h` 40px, `--icon-size` 22px, ...) enlarge body text,
  header icon buttons, refresh buttons, section pills, primary buttons, selects and the Countries table; checked
  at 360px (no page overflow) and desktop.

### AC Milan's "milan" no longer matches "Inter Milan" (2026-12-05)

- AC Milan's short token "milan" also matched Inter's own forms ("Inter Milan", "Internazionale Milano"), so an
  Inter clip could pair with an AC Milan fixture when the opponent and dates lined up (none had: all 75 cached AC
  Milan clips checked). `_TOKEN_NOT_AFTER` makes "milan" skip an occurrence right after "inter" /
  "internazionale" (space or hyphen); "Inter vs Milan", "AC Milan" and "Inter Milan vs AC Milan" still match.
  The guard test now uses the matcher itself, so the old "milan" exception is gone (only "barcelona" in
  "Espanyol de Barcelona" remains). Only removes wrong matches, so no re-check is needed.

### Champions League aliases + whole-word "villa" / "lech" (2026-12-05)

- Checked every Champions League team's title tokens against 1,098 UCL titles (CBS, TUDN and DAZN playlists,
  TNT's uploads and the cache; read-only probe, 20 units). Added DAZN's **"Villareal"** and bare **"Glimt"**
  (DAZN writes "Bødo / Glimt", "Bødo/Glimt"). `TITLE_RULES_VERSION["Champions League"] = 1` re-checks UCL matches
  once.
- **"villa" and "lech" now match only as whole words** (`_WHOLE_WORD_TOKENS`): Aston Villa's "villa" matched inside
  "Villarreal" and Lech Poznan's "lech" inside "Anderlecht", each pair in the same competition, so one club's clip
  could pair with the other's fixture (none had yet). `test_no_token_hides_inside_another_clubs_name` fails on any
  new token found inside another club's name in the same competition (two known exceptions: "barcelona" in
  "Espanyol de Barcelona", "milan" in "Internazionale Milano").

### Europa League team aliases from real TUDN / DAZN titles (2026-12-05)

- Checked every Europa League team's title tokens against the 862 UEL titles seen (TUDN, TNT and DAZN playlist
  dumps plus the cache), looking for titles in a match's window that name only one of its teams. Added:
  bare **"AZ"** (whole word), **"Union"** (Union Saint-Gilloise), **"Dinamo"** (Dinamo Zagreb), an explicit
  **Omonia Nicosia** entry, and the broadcasters' misspellings "Bounemouth", "Beskitas", "Sazlburg", "Omonoi"
  and "Ferencvaro". `TITLE_RULES_VERSION["Europa League"] = 1` re-checks UEL matches once. On the titles seen,
  this fills 4 more gaps: US Ararat-AZ and Dinamo Zagreb-NEC (TUDN), CA Omonia-Benfica and Plzen-Union (DAZN).
- Not added: bare "Olympique" (TUDN, Lyon) - both Lyon and Marseille play the Europa League.

### Web Admin: app look, crisp logo, refresh spin fixed (2026-12-04)

- **Refresh icons spin in place.** Every `withSpin` refresh button (header Reload, Gap finder, each section)
  used to rotate the `<i>`, whose box is as wide as the glyph but as tall as the line, so the arrows drifted
  sideways. The glyph itself (`.fi-br-refresh::before`) now turns in a square 1em box about its centre with a
  `refresh-spin` keyframe animation, for as long as the load runs; reduced motion still pulses.
- **Crisp logo.** The header used `refoot-admin-icon-192.png`, itself an upscale of a 181px source (no larger
  copy of that admin variant exists). It now shows the app's own mark, `refoot-logo-96.png` /
  `refoot-logo-192.png`, downscaled from `refoot_flutter/assets/icon/app_icon_hq.webp` (1359px) and picked by
  `srcset` with explicit 36x36 sizing, round like the app's header. Favicon / home-screen icons unchanged.
- **Looks like the app.** `admin.html` `:root` gains tokens hand-ported from the Flutter app's `ThemeData` /
  `KnockoutTabTheme` (`--radius-card` 10px, `--radius-chip` 18px, `--chip-height` 36px, `--chip-border` 1.5px,
  `--section-band-h` 44px, `--gap-within` / `--gap-between`, `--shadow-card`; the accent was already the app's
  #2196F3). An "app alignment" layer at the end of the stylesheet uses them: the top tab bar, the settings drawer
  tabs and Pending / Approved are pill chips (filled blue when active, sentence case; all five top tabs still
  fit on one line at 360px); section heads are the app's black header band; cards and the sign-in modal take
  the 10px radius and card shadow; buttons are pills (Save statuses in the accent blue), with no uppercase.

### Gap finder: daily proposals for country-coverage gaps, approved in the Web Admin (2026-12-04)

- **New job** `scripts/gap_finder.py` (`.github/workflows/gap-finder.yml`, daily 08:20 UTC + manual): for
  every match with no clip that plays in a live/testing country, it reads the sources the matcher uses and
  lists **near-misses** (clips naming one or both teams within 14 days), then proposes what would recover
  them: a **title alias** (one team's name is spelled differently, e.g. "Cabo Verde"), a **club channel**
  (`channels.list?forHandle` probes for clubs without one), a **title rule** (the blocklist or allowlist
  refuses a highlight title), or a **date window** (a source adds clips late). Read-only: it writes only
  `reports/gap-finder/latest.json`. See [Gap finder](#gap-finder).
- **Web Admin → Countries → Gap finder** lists the proposals with the matches each recovers per country and
  the clips that show it. Approve an alias in one click (`team-aliases.json`, same path as Alias Gaps); a
  channel opens a prefilled Channels edit; title rules and windows are code changes. Reject / Dismiss records
  it (`gap-rejections.json`; aliases in `alias-rejections.json`) and it is never proposed again.
- **Approvals re-open the checks they can fix.** An alias approved in the admin now records when
  (`team-aliases.json` `_changed`), and the alternatives pass treats it like `ALIASES_CHANGED`. A match with
  no clip at all is also re-searched once when one of its teams' club channels or aliases changes (before,
  only a source change re-opened it).
- **Dry run** (offline, cached clips served as playlist pages, the 2026-12-04 aliases rolled back): it
  re-proposed "cabo verde" for Cape Verde Islands (4 World Cup matches, all five gap countries) and "slavia"
  for SK Slavia Praha (1 UCL match, ES/FR). "feyenoord" was correctly not proposed: the Europa League roster
  tracks the same club as "Feyenoord", so a bare word would be ambiguous.
  **Files:** `scripts/gap_finder.py`, `.github/workflows/gap-finder.yml`, `admin.html`,
  `scripts/highlight_alternatives.py`, `scripts/tests/test_gap_finder.py`.

### Web Admin: Countries table columns no longer pinned (2026-12-04)

- Pinning Country + Status to the left took most of a phone's width, so the percentages scrolled through a
  narrow strip. All columns now scroll freely; the header row stays pinned and the table keeps its
  screen-height scroll area, so both scrollbars stay in reach. **Files:** `admin.html`.

### Coverage gap sweep: DAZN Europa League for Canada, no-clip matches re-searched (2026-12-04)

- A read-only probe (122 units, no `search.list`) dumped every playlist where a live/testing gap remained and
  looked for new sources:
  - **Europa League, CA:** DAZN Football's 2026-27 playlist and its "2025/26 Full Match Highlights" playlist
    (which also holds 2026/27 matches) carry full highlights, CA/NZ only: added as sources (rights entry
    approved). They fill 27 of Canada's 67 gaps on the cached matches.
  - **Matches with no clip at all** (12 UEL, Ecuador-Venezuela, 2 PL 2025) were never searched again: the
    alternatives pass skipped them. A FINISHED match with no clip now gets one catch-up search once it is past
    the recent window (and one more when its sources change).
  - **Euro 2024 GB:** ITV's "HIGLIGHTS - Austria v Turkey" misspelling joins the title allowlist.
  - Already queued, filling as the catch-up runs: TSN's clips for Canada's 4 Copa and 2 Euro gaps.
  - **No source:** Copa America 2024 for GB/IE/ES/FR (the official channel posts recaps and goal reels, not
    match highlights; recorded as rejected in `rights/2024.json`) - the app hides it there. Champions League
    CA (DAZN lacks 8 small-club matches), World Cup (FIFA lacks Tunisia-Japan, England-DR Congo), Europa
    League GB/IE/US (TNT and TUDN post only part of the matches).

### Europa League in Spain and France: Sparta and Celtic channels (2026-12-04)

- No broadcaster posts UEL highlights playable in ES/FR, so their coverage (23/90) comes from club channels,
  and only 14 of the 36 UEL clubs had one. A read-only probe (`channels.list forHandle`, uploads,
  `videos.list`; 28 units, no `search.list`) checked the other 22 and the configured clubs with gaps.
- Added: AC Sparta Praha (posts a "SESTŘIH" of each match, playable everywhere) and Celtic FC ("Match
  Highlights | Torreense v Celtic"). "sestřih" (Czech for highlights) joins the title allowlist.
  Both teams are in `CLUBS_CHANGED_UNSTAMPED`, so their 9 uncovered matches are re-checked once.
  Expected: ES/FR Europa League 23/90 -> about 28/90.
- Not added: the other clubs' uploads hold post-match shows (Benfica "Pós-jogo", Beşiktaş "Maç Sonu"),
  behind-the-scenes (Lech "KULISY"), previews and shorts, not match highlights; Anderlecht, Dinamo Zagreb,
  Sturm Graz, Rennes and Salzburg weren't found by handle.

### Ligue 1: the league channel's French clips pair for France (2026-12-04)

- The Ligue 1 channel posts each match twice: an English clip blocked in France and a French one playable
  only there. 67 French clips were paired; 7 matches had only the English one. A read-only probe of the
  4th/6th/9th/12th journée playlists (13 units) showed why:
  - "face au Mans" / "au Mans": Le Mans FC had no alias entry (only "Le Mans"); now also "au Mans", "du Mans".
  - "face au SCO": Angers SCO now also matches a whole-word "SCO".
  - "1ÈRE VICTOIRE de la saison": the French throwback block "de la saison" now applies only when a season
    year follows ("de la saison 2012/13"); "but(s) de la saison" compilations stay blocked.
  - Not fixable from titles: Angers-Lens and Lille-Lens ("Derby du Nord") name one club; Marseille-PSG has no
    French clip in its journée playlist.
- `TITLE_RULES_VERSION` (per competition, in that competition's alternatives fingerprint) re-checks Ligue 1's
  matches once. Expected: France Ligue 1 101/108 -> 105/108.

### Country coverage: Copa America counts all 32 matches (2026-12-04)

- `tournament-groups/copa-america.json` (rebuilt offline by `repair_copa_tournament.py`) has no `utcDate` on
  its rows, so the summer-tournament edition filter in `_raw_fixtures()` dropped all of them and the coverage
  denominator fell back to matches with a clip (31): Ecuador-Venezuela, with no clip anywhere, counted for no
  country. The file now records `"season": 2024` (written by the repair script, and by
  `sync_copa_tournament.py` when it runs again), which `_raw_fixtures()` already honours. Copa now reads
  US 31/32 and CA 27/32 (from 31/31 and 27/31).
- The alternatives pass now builds Copa fixtures from those rows (real scores and knockout stages); a row
  without a date takes the cached record's date, so the clip-posting window still applies.

### Alternatives: one-time re-check after an alias change (2026-12-04)

- An alias added to `TEAM_TITLE_ALIASES` didn't re-open already-checked matches, so the "Cabo Verde" alias
  (FIFA's World Cup 2026 titles) would never have reached Cape Verde's 4 matches. `ALIASES_CHANGED` in
  `highlight_alternatives.py` maps a team to when its alias changed; its matches last checked before then are
  checked once more (the re-check moves `last` past it). Replayed on the cache: exactly those 4 open up. They
  sit in the catch-up queue (20 units per run, newest first), which costs about 3 units per match.

### Web Admin: phone tab bar + pinned Countries columns (2026-12-04)

- **Tab bar at narrow widths:** the five tabs (Coverage, Candidates, Alias, Countries, Channels) needed ~377px
  at 360px wide, so the first and last were cropped and the page scrolled sideways. Gap, tab padding and
  bar padding now `clamp()` between spacing tokens (`--space-1` at the floor) and letter-spacing drops to 0
  at 360px, so all five fit on one line (~333 of 360px; ~414 of 430). No scrolling fallback was needed;
  `justify-content: safe center` keeps the first tab from being cropped if a larger text size ever overflows.
  The desktop sidebar is unchanged.
- **Countries table:** its own scroll area, capped at the screen height below the sticky header + tab bar
  and above Save (`--ctry-chrome`, measured in JS), so both scrollbars are in reach. The header row pins to
  the top; Country and Status pin to the left (Status at the measured Country width, `--ctry-col1`,
  re-measured on render, resize, orientation change and when the tab is first shown), with an edge shadow
  once scrolled sideways. `.ctry-table` is used only by the Countries tab. **Files:** `admin.html`.

### UCL in Spain and France: club channels fixed (2026-12-04)

- No YouTube source carries UCL match highlights licensed for Spain or France (checked with `videos.list`
  region data: Movistar Plus none, CANAL+ Sport only PSG goal reels and reactions, UEFA only single moments).
  ES/FR UCL coverage comes from club channels that post worldwide, so the gaps were club gaps.
- Nine `sources.json` `teams` values were pasted channel URLs, which `load_sources()` skips: Atletico de Madrid,
  Leganes, Alaves, Girona, Mallorca, Valladolid, Las Palmas, Parma and Saint-Etienne had never been searched.
  They are now channel IDs, Feyenoord gets its channel, and `test_team_channels_are_bare_channel_ids` fails on
  a URL. Slavia Praha's titles say just "Slavia" (alias added).
- The alternatives pass records the two teams' channels per check (`clubs`); a club channel added or fixed
  re-opens that match once (records from before: the teams in `CLUBS_CHANGED_UNSTAMPED`). 8 UCL matches
  re-open; a matcher replay with the real config finds clips that play everywhere for 6 of the 25 ES/FR gaps.

### Country coverage: countries.json drives the pipeline, France in testing, three gap fixes (2026-12-03)

- `LAUNCH_COUNTRIES` (`highlights_common.load_launch_countries`) is read from `countries.json`: live +
  testing, falling back to US/GB/CA/IE/ES. Switching a status in the Web Admin's Countries tab now changes
  what the alternatives pass and the rights checks work on, with no code change (tests pin their own list
  in `conftest.py`). France moves hidden -> testing; `rights/2026.json` gains its entries.
- Alternatives: each check records the countries it looked for (`countries`); a country joining re-opens
  one check per match it can't play (`new_countries`). `ACCEPT_VERSION` (in the sources fingerprint)
  re-opens every check once because of the next fix.
- `make_accept` no longer re-checks club / competition clips (tiers 1-2) against the generic
  highlight-title allowlist - that refused every Ligue 1 channel clip ("LORIENT - RENNES (1-1) | Week 11"
  blocked in France, and its French "11ème journée" twin that plays only in France). Broadcaster clips
  (tier 4) are still checked. The matcher now passes `tier_used` to `accept`.
- `apply_discovered_overrides` keeps a broadcaster's playlists when the rights registry approved one of
  them for that season (`approved_playlists`): discovery had replaced FIFA's World Cup 2026 highlights
  (plays everywhere) with its U-17 World Cup playlist, and cut TUDN's approved Europa League playlists to one.
- `reports/country-coverage.json` adds `finished` (matches played, from the fixture data) per competition
  and in total; the admin divides by it, so matches with no clip at all count as gaps.

### Short team names match only as whole words (2026-11-29)

`highlights_common.title_has_token`: a team token of 3 characters or fewer (OL, OM, PSG, NEC, YB, AEK,
BVB, ...) now matches a title only as a whole word; longer tokens keep plain substring matching. As
substrings, "ol" (Lyon) sat inside "Solid", "Olympiacos" and "goals", and "om" (Marseille) inside
"Comeback", "Roma" and "Omonia", so a Lyon or Marseille fixture could take another match's clip when
the other team also appeared (a TNT title "Solid Draw | Besiktas 2-2 Crystal Palace" was offered for
Lyon v Crystal Palace and only the scoreline guard refused it; TUDN titles carry no score). Used by
`search_playlist` and `debug_match.py`. Measured on the cache: 2 of 4,028 cached clips matched only
that way (a "#HACPSG" player clip and a TUDN "Olympique vs Lillestrøm" title); cached clips are kept.

### Europa League switched on (2026-11-29)

The Europa League entry in `COMPETITION_CONFIG` loses `enabled: False`, so every run now fetches it from
TheSportsDB and writes `standings/uel.json` (+ `standings/uel/{season}.json`), `tournament-groups/uel.json`
(+ the season archive), `highlights/uel/{season}/` and its matches in `home-index/`, together with the
round cache `highlights/thesportsdb-rounds.json`. Filling the season takes two runs (8 TheSportsDB
requests per run at most); after that a run needs 1-3. Only the current season (2026/27) is fetched.
The app's Europa League screens and the `/tsdblogo` badge proxy ship in refoot_flutter at the same time.

- Tests: `scripts/tests/conftest.py` keeps every test away from TheSportsDB (the round cache goes to a
  temporary folder; a real thesportsdb.com request fails the test). A job-level test would otherwise
  now reach it and write the cache into the repo.

### Europa League highlight sources: TUDN (US), TNT Sports (GB/IE) (2026-11-29)

Highlight sources for the (still dormant) Europa League, so it has clips the day it is switched on.
Nothing changes in production until then: no job runs the Europa League while `enabled` is false.

- **`sources.json` playlists:** TUDN USA's two 2026/27 playlists ("UEFA Europa League 2026/27",
  "Resúmenes UEFA Europa League 2026/27"; US/PR only) ahead of its 2025/26 one, then TNT Sports
  Football's "UEL & UECL Match Highlights 2026/27" (GB/IE only). All embeddable. The rights registry
  (`rights/2026.json`) records both as approved highlights sources.
- **`BROADCASTER_PLAYLIST_REQUIRED_TERMS`** (`highlights_common`): Europa League broadcaster playlists
  need "highlights" in the title. TUDN's playlists also carry single-goal clips naming both teams
  ("¡GOLAZO DE PULISIC! - Olympiacos vs AC Milan | UEFA Europa League"), which the curated-playlist
  allowlist bypass would otherwise accept. Applied at search time, to cached clips (`title_gate_guard`,
  tier 4) and in the weekly source-health scan. "mini resumen" (TUDN's shorts, some titled
  "... - Game Highlights") joins the title blocklist; no cached clip carries it.
- **Title spellings** in `TEAM_TITLE_ALIASES`: TUDN's Spanish names (Marsella, Friburgo, Bolonia,
  Estrella Roja) and typos (Fenecvaros, Fenerbache, FSCB, Nothingham, Ultrecht, Torrense, Sounderland),
  plus keys for TheSportsDB-only clubs (Lillestrøm, NEC Nijmegen / N.E.C, Hapoel Be'er Sheva, Ararat,
  AZ / Alkmaar, Crvena Zvezda, Utrecht, Torreense). The keys are the names the TheSportsDB provider
  already gives these clubs, so none is renamed.
- **Alternatives pass** covers the Europa League (current season only): a match whose TUDN clip plays
  only in the US gets TNT Sports' clip for GB/IE.
- **Measured offline** against the real playlists and fixtures (2026-11-29): 2026/27 league phase so
  far, 54 of 90 played matches have a US clip and 25 a GB/IE clip (67 have at least one); 2025/26 (TUDN
  only), 75 of 189. CA has no source (DAZN Football's clips, 96% coverage, are CA/NZ-only and Canada
  isn't a live country).

### TheSportsDB provider for the Europa League, dormant (2026-11-28)

`fixture_providers.TheSportsDBProvider` (registered as `thesportsdb`) supplies the Europa League,
which football-data's free tier refuses (403). The Europa League entry in `COMPETITION_CONFIG` now
uses it, with `enabled: false`: **no job requests it or writes `uel` files yet.** It is switched on
together with its highlight sources and the app's Europa League screens. Until then football-data is
no longer asked for the Europa League either (one wasted 403 request per run).

- **Key:** the free public key `123`, no account. Setting a `THESPORTSDB_API_KEY` secret switches to a
  personal premium key (the workflow passes it; empty = free key). The free key may not ship inside an
  app-store app; the pipeline and web app are fine.
- **Output is football-data-shaped,** so the job scripts, highlights matcher and app read it unchanged:
  league phase = `LEAGUE_STAGE` + matchday; knockout rounds (TheSportsDB codes 32/16/125/150/200 →
  `PLAYOFFS`, `LAST_16`, `QUARTER_FINALS`, `SEMI_FINALS`, `FINAL`) with matchday = leg, numbered by
  kickoff order within each tie; statuses mapped to football-data's (FT/AET/PEN → FINISHED, NS → TIMED,
  1H/2H/ET/P → IN_PLAY, HT/BT → PAUSED, …); a shootout's `fullTime` includes the penalties, as
  football-data's does. The league table is computed from the results (TheSportsDB's table endpoint is
  empty for UEFA club competitions).
- **Qualifiers** reuse the league-phase round numbers, so events before the season's 1 September
  (`tsdb_season_start`) are dropped.
- **Team identity:** a club that is also in our football-data data (league fixtures, Champions League)
  gets its football-data id, names and crest, so favourites and team pages carry over (2026-27: 12 of
  36 clubs, e.g. Aston Villa, Juventus, Lyon). The others keep a TheSportsDB id moved past
  `TSDB_ID_OFFSET` (1,000,000,000, never a football-data id) and TheSportsDB's badge; the badge host
  sends no CORS header, so the app needs a proxy for them. Match ids use the same offset.
- **Requests:** one `eventsround.php` request returns a whole round. Rounds are cached in
  `highlights/thesportsdb-rounds.json` and requested again only while they can change: a round settled
  over 3 days ago never; an active round (kickoff in the last 3 days or next 24 h) every 30 min; future
  or undrawn rounds daily. The free key refused bursts of ~10-13 requests even at 4 s spacing, so
  requests are 4 s apart, a 429 is retried once after 65 s, a failed retry stops TheSportsDB requests
  for that run, and a run makes at most 8. A failed round keeps its cached events; the first fill of a
  season (13 rounds) spreads over two runs.
- Dry run against the live API (scratch folder only): 2025-26 = 189 matches, all finished, 144 league +
  16 play-off + 16 R16 + 8 QF + 4 SF + the final (Freiburg 0-3 Aston Villa); 2026-27 so far = 144
  league matches, 90 played.

Tests: `scripts/tests/test_thesportsdb_provider.py` (HTTP mocked); `test_provider_registry.py`
updated for the dormant entry.

### Finished tournament editions are no longer re-requested; one retry on HTTP 429 (2026-11-28)

`sync_tournaments.py` runs right after `fetch_highlights.py`'s burst of football-data requests. Every run
spent calls on Euro 2024 (answered 404) and World Cup 2026 (often 429), though both caches were complete
editions that can no longer change, and both files had not refreshed since 29 Aug.

- `edition_complete()`: a summer tournament (`SUMMER_TOURNAMENT_COMPS`) whose cached matches are all
  FINISHED, whose last kickoff is over 30 days old (`EDITION_DONE_AFTER`) and whose edition year is still
  `season_for_competition()`'s is kept as is with one log line and no request. When
  `season_for_competition()` moves to the next edition (Euro 2028, World Cup 2030) the refresh resumes.
  The Champions League (a season competition) is never skipped.
- `fixture_providers._fd_get_json()`: the football-data standings/matches fetches (tournament and
  standings jobs) retry once after `FD_RATE_LIMIT_BACKOFF_SECONDS` (60 s, as `fd_get` does) on HTTP 429.
  A second 429 or any other error raises as before, so the cache is kept.

Tests: `scripts/tests/test_tournament_rate_limits.py` (HTTP mocked).

### Pipeline jobs read the competition config and go through a provider registry (2026-11-27)

The four job scripts no longer name football-data.org or a competition list themselves.
`fetch_highlights.py`, `backfill_highlights.py`, `sync_standings.py` and `sync_tournaments.py`
loop over `COMPETITION_CONFIG` (`scripts/highlights_common.py`) and get each competition's data
from its configured provider through `fixture_providers.iter_job_providers()`. Nothing the
pipeline writes changed: the same competitions per script, the same paths and shapes, the
Europa League still logged and skipped after football-data's 403, and API-Sports (Copa
América) still reached only from its own scheduled jobs. See
[Competitions and data providers](#competitions-and-data-providers). Pinned by
`scripts/tests/test_provider_registry.py` (all HTTP mocked).

### Social posts and pre-kickoff clips refused (2026-11-26)

PSG v Roma (UCL matchday 5) showed "Who is the best player to have played for both PSG & Roma?! 👀 | #UCL", a
73-second DAZN Football social short, instead of highlights. DAZN's UCL highlights playlist (a tier-4 source)
mixes social posts in with the highlights packages. Curated playlists skip the title allowlist, and the short
named both teams. It was added at 17:11 UTC, almost three hours **before** kick-off, and passed the date-only
window. Once a match had a clip, nothing re-searched it, so the real "PSG vs Roma | UEFA Champions League
Highlights" (added 22:39) was never picked up.

- **Pre-kickoff guard (every source):** fixtures now carry `kickoff` (the full `utcDate`; `fixture_providers`,
  `highlight_alternatives`). `search_playlist` refuses a playlist item added before kick-off
  (`published_before_kickoff`; debug reason `published-before-kickoff`). Fixtures without a kickoff time keep
  the date-only window.
- **Social posts:** `looks_like_social_post(title)` means emoji, no allowlist word, and no fixture written
  out (no scoreline, no "A vs B"). A curated playlist's allowlist bypass no longer covers such a title
  (`title-filter:social-post`). Club playlist titles like "VALENCIA 0 vs 5 FC BARCELONA | LALIGA 🔵🔴" are kept.
  Across all 3,847 cached clips it matches only the PSG short and a Le Havre player clip.
- **Cached entries:** `title_gate_guard` returns `title_gate_social_post`, so the next fetch drops the PSG
  short and re-searches the match.

Tests: `scripts/tests/test_social_post_guard.py`.

### Live-stream replays blocked in Spanish, French, Italian and Portuguese too (2026-11-22)

The post-merge check of #69 found one replay still cached: LaLiga matchday 2's
"🚨 DIRECTO | Real Betis - Real Sociedad ⚽💚 | VÍVELO CON NOSOTROS" (W5b-NsLYzng). It is a 4h21m live stream
from the Betis club channel. The live-replay rule only knew the English "LIVE". The 1800 s duration limit
applies only to new candidates, and the re-check of cached entries uses titles only.

- **`LIVE_STREAM_WORDS`** (config, in `highlights_common.py`) lists the live-stream word per language:
  `live` (en/de/nl), `directo` / `en directo` / `en vivo` (es), `en direct` (fr), `diretta` / `in diretta`
  (it), `ao vivo` (pt). `TITLE_BLOCKLIST_PATTERNS` is built from it. Adding a language is a one-word edit.
- **Same narrow rules as before:**
  - A live word counts when it is next to 🔴 **or** 🚨 (either order).
  - It also counts as the title's leading word(s).
  - The bare single words "directo" / "diretta" only count as a leading word when a separator (`|`, `:`,
    `-`) or the end of the title follows.
  - The 🚨 emoji alone is not a marker: cached highlights use it ("FIRST HALF DRAMA 🚨 | ... Highlights").
  - Ordinary uses still pass: "¡Directo a la escuadra!" (straight into the top corner), "gol directo de
    córner", "en directo" mid-title.
- `title_gate_guard` picks the new patterns up automatically, so the next fetch drops the cached Betis entry
  and re-searches the match.

Dry run on the committed cache (no API, no writes): **1** newly dropped entry, the Betis stream. Every other
current-season file is unchanged. The 7 2025 entries noted under #69 are unchanged, and only a 2025 backfill
touches them. Tests: `scripts/tests/test_replay_filter.py`.

### Rights registry + weekly source health scan (2026-11-21)

Highlight rights change every season, and sometimes mid-season. Sources break without anyone noticing: 16 of
18 Bundesliga team playlists are empty, the Bundesliga channel moved from "| HL |" to "| Highlights |" titles,
and full-match replays were accepted until #69. This adds:

- **`rights/{season}.json`**: a hand-edited registry of who holds live and highlight rights per competition
  and launch country, with optional mid-season date ranges. It is seeded for 2026 and 2027, with every entry
  `unverified` and no channels. See [Rights registry](#rights-registry).
- **`LAUNCH_COUNTRIES = ["US", "GB", "CA", "IE", "ES"]`** in `highlights_common.py`.
- **`scripts/source_health_scan.py`** + **`source-health-scan.yml`**: a weekly (Mon 09:00 UTC) read-only scan
  of every configured source. It checks for empty, stale, unreachable and title-drift sources, highlight
  coverage, per-country region availability, registry findings and proposals. It writes
  `reports/source-health/{season}/latest.json`, inside a 500-unit budget. It proposes only, never editing
  `sources.json`, the cache or the registry. See [Source health scan](#source-health-scan).
- `fetch_video_details` now also returns the raw `region_restriction`, so per-country checks can use
  `region_is_playable_in()`.

Dry run (real config, YouTube mocked to return empty pages): the report is written with the expected
structure. Registry findings for 2026 are 32 `UNVERIFIED` plus `NO_HOLDER` for the three to-confirm pairs
(Premier League, Bundesliga and Europa League in IE). A full source pass costs 232 `playlistItems` units,
because club channels shared between competitions are fetched once. Tests: `test_rights_registry.py`,
`test_source_health_scan.py`. `jsonschema` was added to `requirements-dev.txt` (tests only).

### Bundesliga full-match / live replays no longer accepted as highlights (2026-11-21)

An audit found 54 of 93 cached Bundesliga 2026/27 entries were the Bundesliga channel's full-match or live
replays ("SV Elversberg vs. Sport-Club Freiburg | Matchday 10 - Bundesliga 2026/27",
"LIVE 🔴 Hamburger SV vs. ... | Matchday 9 - ..."), not highlights. They are geo-locked to a few countries
(e.g. only Myanmar, or only Ireland), mostly non-embeddable, and don't play in the US. The channel's real
cuts ("... | Highlights | Matchday 9 – Bundesliga 2026/27") play in the US. Changes in
`scripts/highlights_common.py`:

- **Required title terms for the competition channel (config).** `COMP_CHANNEL_REQUIRED_TERMS`
  (`{competition: [terms]}`) is an AND gate: at least one term must appear in the hashtag-stripped title. It
  applies even when a GW playlist's own title bypasses the allowlist. It is passed **only** to the tier-2
  competition-channel source (2a GW playlist + 2b uploads), never to club channels, team playlists or
  broadcaster playlists. `"Bundesliga": ["highlights", "| hl |"]` (the channel's short marker, as in
  "... | HL | MD 11 – Bundesliga"). It is a separate mapping from `COMP_CHANNEL_TITLE_TERMS` because that one
  *loosens* the allowlist (any term may match), while this one *tightens* it. Adding a competition is a
  one-line config entry. Debug reason: `title-filter:missing-required-term`.
- **Live-replay block (every source).** `TITLE_BLOCKLIST_PATTERNS` holds regex blocklist entries, checked
  with `TITLE_BLOCKLIST` (blocklist always wins). It rejects "LIVE" next to the 🔴 emoji (either order) and
  a leading "LIVE" token. (Extended to other languages and to 🚨 on 2026-11-22: see `LIVE_STREAM_WORDS`
  above.) "live" elsewhere in a title (Liverpool, "lively", "live-stark") is not affected,
  and no allowlist term in the 11 languages conflicts. `title_block_reason(title)` returns the matching term
  or pattern.
- **`MAX_VIDEO_DURATION_SECONDS = 1800`**, enforced in the tier filter next to the 55 s minimum (debug
  reason `too-long:Ns`). Override it per competition with `MAX_VIDEO_DURATION_OVERRIDES` (read via
  `max_video_duration(comp)`). Extended highlights (15-25 min) pass. Live streams still in progress report
  0 s and are already rejected by the minimum.
- **Region semantics fixed.** Only an absent `regionRestriction` means playable everywhere. A present
  `allowed` list means only those countries, so an **empty `allowed` list means playable nowhere**
  (previously treated as everywhere). `blocked` means everywhere except those (an empty list means
  everywhere). Helpers: `region_is_playable_in(region, country)`, `region_is_restricted(region)`,
  `region_is_playable_nowhere(region)`. `fetch_video_details` now also reports `is_playable_nowhere`.
  `prefer_unrestricted` always drops a playable-nowhere clip, even when it is the only candidate, so the
  next tier gets tried. Region-locked clips are still kept when no global one exists.
- **Re-check of cached entries.** New existing-record guard `title_gate_guard` (in
  `EXISTING_RECORD_GUARDS`, so it runs in `fetch_highlights.py`, `backfill_highlights.py` and
  `backfill_copa_america.py`). It re-applies the current blocklist (all sources) and the required terms
  (`tier_used == 2` only) to the **cached title**. A failing video is removed, and a match left empty is
  matched again by the normal flow. No API calls. The allowlist is not re-checked, because curated playlists
  may have bypassed it. An entry with no stored title is left alone. Each drop is logged and listed in
  `fetch-log.json` `rejections` (`reason: title_gate_blocked` / `title_gate_missing_required_term`,
  match_id, video_id, title). Guards now take `(video, fixture, comp_name)`; `comp_name` comes from the
  gameweek file's `competition`.

Dry run on the committed cache (no API, no writes): **54** Bundesliga 2026 entries would be dropped (49
missing a required term, 5 LIVE), matching the audit. Every other current-season file is unchanged. Seven
2025 entries would also fail. They are only touched by an explicit 2025 backfill:

- 4 genuine Bundesliga highlights in the 2025 caps format without "Highlights"/"HL".
- 3 PL/UCL titles caught by the existing `"goals |"` blocklist term.

Tests: `scripts/tests/test_replay_filter.py`.

### Unknown match statuses are published as SCHEDULED without a score (2026-11-05)

Rayo Vallecano v Athletic Club (LaLiga, 564698) was abandoned at 0-0 on 10 Oct and re-scheduled for 9 Dec.
football-data.org then sent it with status `"2026-10-10 12:00:00Z"` (later `"2026-12-09 19:00:00Z"`) and the
old 0-0; the pipeline copied the status verbatim and the app showed a played 0-0 for a December game.
`fixture_providers.FD_STATUSES` lists every status football-data.org documents; `sanitize_status` publishes
anything else as `SCHEDULED` with no score (with a warning). Applied to the league fixtures artifact
(`_normalize_artifact`) and the FD tournament files (`build_group_matches` and the knockout passthrough in
`sync_tournaments.py`). Documented statuses - CANCELLED, AWARDED, etc. - pass unchanged; how the app shows
them is the app's job (refoot_flutter). The merge takes the sanitized record over the cached phantom (the
cached one has no FINISHED status to protect). Tests: `test_status_sanitize.py`.

### Dead Premier League broadcaster playlist removed (2026-11-01)

`sources.json` `playlists["Premier League"]` held one tier-4 playlist, `PLQ_voP4Q3cfetksvjNLOrMr3h8xtViMuP`,
which YouTube answers with 404 - every PL fixture that reached tier 4 spent a call on it for nothing.
Weekly playlist discovery couldn't replace it (flag `channel_unresolvable_reseed`, no 2026 PL resolution), so
it was the live fallback every run. It is now `"Premier League": {}` (the key stays, per the schema test).
PL highlights still come from the team playlists (1c/1d), the PL channel (tier 2) and club uploads (1a/1b).
The stale flag in `highlights/discovered-playlists.json` drops on the next weekly discovery run.

### Highlights whose title score contradicts the result are rejected (2026-11-01)

Spurs v Palace (2-0) showed a 2025 "Classic" clip titled "Spurs 1-3 Crystal Palace": nothing compared a
title's stated score with the match result. New in `scripts/highlights_common.py`:

- `extract_title_scorelines(title)` reads "2-0", "2 – 0", "2:0" (each side 0-15) and skips year/season
  ranges ("2026/27", "2025-26"), dates, kick-off times ("17:30", "8:15 pm"), counters ("Matchday 1 - 2"),
  comeback scores ("From 3-0 To Chaos") and penalty / aggregate tallies ("(4-2 pens)", "(4-3 agg)", "i.E.",
  "t.a.b.", "dcr", ...).
- `acceptable_scores(fixture)` is None unless the match is FINISHED with a score; otherwise the 90-minute,
  after-extra-time and final scores in both orders, never a shootout tally. football-data stores a shootout's
  `fullTime` WITH the shootout goals (1-1 + pens 3-4 = 4-5), so `fullTime - penalties` is used there;
  API-Sports scores are normalised to the same shape (`fixture_providers._apisports_score`).
- `scoreline_contradicts(title, fixture)` is True only when the title states a scoreline and none of them is
  acceptable. A title without a score is never rejected.

Where it runs:

- **New candidates** - in `search_playlist`, the one acceptance point for every tier. The fixtures now carry
  `status` + `score` (not written to the highlights files).
- **Cached videos** - `EXISTING_RECORD_GUARDS` (checks taking a cached video + its fixture, returning a
  reason or None) run via `apply_existing_record_guards` before a gameweek counts as complete and before cached
  videos are reused, in `fetch_highlights.py`, `backfill_highlights.py` and `backfill_copa_america.py`. A
  rejected video is removed; a match left empty is searched again by the normal flow. No API calls of their own.
  (The backfill tier-4 re-check mode rebuilds fixtures without a score, so the guard is a no-op there.)
- Every rejection is logged and listed in `highlights/fetch-log.json` under `rejections`
  (`reason: scoreline_mismatch`, match_id, video_id, title, title scorelines, cached score).
- `sync_tournaments.py`'s video_id graft now CLEARS a tournament `video_id` when the match's highlights record
  has no videos left (it used to only add), so a removed UCL/WC/Euro/Copa clip leaves the tournament file and
  the Home index. League games drop out of the Home index directly on its next rebuild.

Dry run on the committed cache: 5 current-season records removed (Spurs v Palace, Liverpool v Fulham,
Valencia v Athletic [Liga F], Man Utd v Sabah [academy], Le Mans v Brest [title "(0-2)", result 2-2]) and 24
from 2025 (only touched by a 2025 backfill). Tests: `scripts/tests/test_scoreline_guard.py`.

### Older-copy check runs first, finished matches included (2026-10-26)

Follow-up to the live guard (#55). After it, every run made a data commit: football-data.org served two
cached snapshots of the same finished matches in turn (`lastUpdated` 2026-10-26T10:20:30Z vs
2026-10-25T00:20:24Z), and the "never take an older copy" rule ran only AFTER the finished-match rule, which
accepts any incoming FINISHED - so finished records flipped between the two copies each run. The rule now
runs first, for every status: an incoming record older than the cached one is always rejected, while a newer
FINISHED (a score correction) still lands. Tests: `test_live_guard.py` (alternating snapshots settle on the
newest).

### No more timestamp-only "push retry queue" commits (2026-10-26)

The commit gate (`scripts/commit_gate.py`, 2026-10-07) skips a run whose only changes are timestamps - but it
`exit 0`'d with those files still staged, and the notification step then ran `git add push-events/pending.json`
+ `git diff --cached --quiet` over the WHOLE index, so it committed them as "chore: push retry queue" on nearly
every run (156 commits on 2026-10-24, 368 from 23 Oct 22:00Z to 26 Oct; found by the 2026-10-26 audit). In
`.github/workflows/fetch-highlights.yml`:

- the gate's skip path now runs `git reset -q` (unstage) before exiting;
- the retry step checks and commits only `push-events/pending.json`
  (`git diff --cached --quiet -- push-events/pending.json`, `git commit ... -- push-events/pending.json`), and
  pulls with `--autostash` because a skipped run leaves its timestamp-only edits unstaged in the tree.

A "push retry queue" commit now appears only when a notification send actually failed. Also corrected the
`fetch_highlights.py` docstring ("every 4 hours" -> every ~5 minutes, dispatched by cron-job.org).

### Live guard: a game under way never goes back to "not started" (2026-10-26)

On 2026-10-24 football-data.org alternated `IN_PLAY`-with-score and `TIMED`-with-no-score copies of the same
match every few minutes (3-6 flips per game), and left Valencia v Villarreal, Rayo v Elche, Atletico v
Deportivo and Napoli v Roma at `TIMED/null` for up to 10 h after they ended (it finalised them only at
2026-10-25T00:20Z, `lastUpdated`). The merge only protected scored FINISHED records, so the app showed live
games as not started. Read-only audit: 2026-10-26 (one FD request per competition per run; no rows dropped;
the app faithfully rendered the cache).

`scripts/fixture_providers.py` (`merge_preserve_finished`, shared by the league fixtures and the
tournament files via `merge_fixtures_preserving_finished` / `preserve_finished`):

1. **Never take an older copy** - league fixtures and tournament `groupMatches` now carry football-data.org's
   `lastUpdated` (knockouts already did, verbatim); an incoming record older than the cached one is rejected.
2. **Hold a live record** - a cached `IN_PLAY/PAUSED` record with a score is kept when the incoming one is
   scoreless and neither live, FINISHED nor terminal-unplayed, once the (incoming) kickoff has passed and for
   at most `HOLD_LIVE_FOR` (24 h). A new live score (incl. a disallowed goal), FINISHED, a postponement or a
   kickoff moved later still flow.
3. **Finalise only what upstream still says is live** - `coerce_stale_live_to_finished` (league write path)
   and `finalize_stale_live` (tournaments) now run on the incoming data BEFORE the merge, so a held live copy
   is never turned into a final score (Valencia's last live copy was 1-1; the final was 1-2). Upstream records
   still `IN_PLAY` 4 h after kickoff are finalised as before. A held game shows its last live score until
   football-data.org sends the result.

Logs: "held N live record(s)" (leagues), "kept N result(s) / live record(s)" (tournaments). Tests:
`scripts/tests/test_live_guard.py` (hold rules, `lastUpdated`, the 2026-10-24 Valencia and Rayo sequences
replayed, held copies never finalised on either write path).

### Push: publish, then notify (2026-10-14)

**Problem:** tonight every Champions League goal notification arrived 3-5 minutes before the app could show that
score.
- `fetch_highlights.py` built `home-index/` before `sync_tournaments.py` refreshed the tournament scores.
- `push_events.py` then announced from a fresher in-memory index, and the commit published the stale file.
- And notifications were sent before the push, so a slow push widened the gap.

**Now (`fetch-highlights.yml`):**
1. **Rebuild Home index from the fresh scores:** `build_home_index.py` runs again after the tournament and standings
   syncs.
2. **Detect** (`push_events.py --mode detect`, before the commit): it records events in the ledger and log, and writes
   this run's events to the uncommitted `push-events/.outbox-run.json` (gitignored).
3. **Commit and push** the data.
4. **Send** (`--mode deliver`, only if the push succeeded): it sends the run outbox plus the retry queue
   (`pending.json`, with the same expiry rules).
   - If a send fails, the events go into `pending.json`, which is committed in a small extra commit (rare).
   - If the push fails, the ledger wasn't pushed either, so the next run re-detects the events.

`--mode send` (detect and send at once) still exists. Tests: `test_detect_*`, `test_a_failed_deliver_*`.

### Push: goal counts + delivery receipts in the privacy policy (2026-10-14)

Goal events now carry `goals`: `{home, away}` goals since the previous state. Several goals can land between two
5-minute checks: Man City v PSG went 0-0 → 0-2 between the 19:20 and 19:25 runs. The Cloud Function
(refoot_flutter #161) turns it into "⚽ 2 goals for PSG!".

`privacy.html` (kept identical to the app's copy) adds the delivery receipts: on every push the device reports
which notification arrived, when, whether ReFoot was open, and an anonymous device code; these are deleted after
30 days. Tests: `GoalCountTests`.

### Push: goal events say who scored, with short names (2026-10-11)

`scripts/push_events.py` goal events now carry `scorer`: `home`, `away`, or `both` when each side scored between
two checks. It comes from the score change since the previous state.

Each team gets `short`:
- football-data's `shortName` ("Leverkusen", "Mainz");
- or, when that still has a number in it ("1. FC Köln"), the curated display name.

The Cloud Function (refoot_flutter #157, deployed first) builds "⚽ Leverkusen score!" with the body
"Mainz 2-4 Leverkusen · Bundesliga". Player names and minutes aren't in our feed. Tests: `GoalScorerTests`.

### Standings zones: `standings-zones.json` (per season since 2026-12-06)

The app's Standings use one zone list per competition and season: a coloured marker beside each table row, the
season chart's bands and legend, and the team-picker shortcuts. The Table and Season views read the same list, so
they always agree. `standings-zones.json` (repo root) holds the lists, keyed by season start year (`"2026"` =
2026/27) with a `default` fallback:

```json
{ "version": 2, "competitions": { "premier-league": {
  "teams": 20,
  "standings_zones": {
    "default": [ ...base zones only... ],
    "2026": [
      {"id": "ucl", "label": "Champions League", "from": 1, "to": 4, "conditional": false},
      {"id": "ucl", "label": "Champions League", "from": 5, "to": 5, "conditional": true,
       "note": "If England earns a European Performance Spot ...",
       "rules": [{"if": "If England earns a European Performance Spot", "detail": "For the top two countries ...",
                  "then": "5th place gets a Champions League place"}, ...]},
      {"id": "uel", "label": "Europa League", "from": 5, "to": 5, "conditional": false},
      {"id": "uel", "label": "Europa League", "from": 6, "to": 6, "conditional": true, "note": "If the FA Cup winner ..."},
      {"id": "uecl", "label": "Conference League", "from": 7, "to": 7, "conditional": true, "note": "If the EFL Cup winner ..."},
      {"id": "relegation", "label": "Relegation", "from": 18, "to": 20, "conditional": false} ] } } } }
```

- **`id`** picks the colour (the app's `StandingsZoneColors` theme extension): `ucl`, `ucl_qual`, `uel`, `uecl`,
  `relegation_playoff`, `relegation`, and for a league phase `ko_r16`, `ko_playoff`, `eliminated`. Positions are
  inclusive.
- **`conditional: true`** marks a place that league position alone doesn't settle: a European Performance Spot
  (EPS: the two associations with the best club coefficients that season get one more Champions League place;
  if the team in that place also wins the Champions League or Europa League, it drops one place), or a domestic
  cup winner that already qualifies through the league, so its place passes down the table. `note` says which;
  the app shows it lighter, as "(possible)", and explains it on tap. `rules` is the same explanation as one row
  per condition: `if` (shown in bold), an optional `detail` (smaller, under it) and `then` (what happens). The app
  shows `rules` when they are there and `note` otherwise; app versions before 2026-12-30 read only `note`, so edit
  both together. A conditional zone may sit on a base zone's
  place (Premier League 5th: base Europa League, possible Champions League); base zones never overlap.
- **`teams`**: the competition's table size (18 for the Bundesliga and Ligue 1). The app sizes the chart from the
  table itself; the pipeline checks the two agree.
- **Season lookup.** The app uses the selected season's list, else `default` (and logs the fallback). `default`
  holds base zones only, so a season nobody has filled in never shows an undecided place, and a past season never
  gets a newer season's allocation. UCL / UEL have only `default`: their zones don't depend on a domestic season
  window. A UEL season without data simply has no table to mark.
- **Validation.** `scripts/standings_zones.py` (`python scripts/standings_zones.py` prints every problem):
  overlapping base zones, a zone past `teams`, a season key that isn't `default` or a start year, unknown ids,
  bad ranges. `scripts/tests/test_standings_zones.py` fails CI on any problem and pins the allocations below.
  `sync_standings.py` logs (never fails on) problems for each table it writes, including a table whose team count
  differs from `teams` and a season that has no list of its own.
- **Reaches the app** from `raw.githubusercontent.com` like `sources.json` (cached on the device, refreshed at
  launch): an edit here needs no app release and no Hosting redeploy.

Allocations (2025/26 resolved from what happened, 2026/27 checked against the 2027/28 access list; record below):

| Season | Premier League | LaLiga | Serie A | Bundesliga | Ligue 1 |
|---|---|---|---|---|---|
| 2025/26 (final) | UCL 1-5, UEL 6-7, UECL 8, rel. 18-20 | UCL 1-5, UEL 6, UECL 7, rel. 18-20 | UCL 1-4, UEL 5-6, UECL 7, rel. 18-20 | as Serie A, rel. play-off 16, rel. 17-18 | UCL 1-3, UCL qualifying 4, UEL 5-6, UECL 7, rel. play-off 16, rel. 17-18 |
| 2026/27 | UCL 1-4, UEL 5, rel. 18-20; possible UCL 5 (EPS), UEL 6, UECL 7 | UCL 1-4, UEL 5, UECL 6, rel. 18-20; possible UCL 5 (EPS), UEL 6, UECL 7 | as LaLiga | as LaLiga, rel. play-off 16, rel. 17-18 | UCL 1-3, UCL qualifying 4, UEL 5, UECL 6, rel. play-off 16, rel. 17-18; possible UCL league phase at 4th (EPS), UEL 6, UECL 7 |

UCL / UEL league phase: round of 16 1-8, knockout play-offs 9-24, eliminated 25-36.

**Verification record (2026-12-07).**

- **2026/27 blocks, checked against the initial 2027/28 access list.** Re-check after UEFA's July circular letter,
  which can rebalance places.
  - **Official source:** UEFA Circular Letter No. 54 (9 Sep 2026), enclosure 2 "2027-28 access list"
    (editorial.uefa.com, linked from uefa.com → Documents → Circular letters).
    - Associations 1-4 (England, Italy, Spain, Germany): Champions League league phase for the champion and 2nd-4th.
      Europa League league phase for the cup winner and 5th. Conference League play-off round for 6th.
    - Association 5 (France): league phase for the champion, 2nd and 3rd; 4th enters the League Path third
      qualifying round. Then the same Europa League and Conference League places as associations 1-4.
    - Two Performance Spots go to the best two 2026/27 associations.
    - Result: matches every 2026/27 block, so no zone changes.
  - **Encyclopedic cross-checks:** Wikipedia "2027–28 UEFA Champions League" (association ranking: England,
    Italy, Spain, Germany, France 1-5), "UEFA coefficient", and the 2026–27 season pages of each league for its
    domestic rules and relegation places.
    - Premier League 18-20, LaLiga 18-20, Serie A 18-20 (a play-off only on a points tie for 17th).
    - Bundesliga and Ligue 1: play-off 16, relegated 17-18.
    - The Bundesliga and Premier League pages describe the DFB-Pokal / FA Cup cascades and the Performance Spot move-down.
  - **Premier League Conference League (7th, possible).** The EFL Cup winner's place is a UEFA special
    permission and isn't on the access list. The 2026–27 Premier League page doesn't mention it either. The zone
    stays conditional; re-check after UEFA's July circular letter.
  - The four Performance Spot notes (Premier League, LaLiga, Serie A, Bundesliga) now say that the Europa League
    and Conference League places also move down one. The schema can't express that move-down, so it stays in the note.
- **2025/26: fully resolved.** The sources were the Wikipedia 2026 final pages for each cup, the 2026–27 UCL, UEL
  and UECL team lists, and the cached final `standings/{slug}/2025.json` and UCL / UEL finals.
  - FA Cup and EFL Cup: Man City (2nd), so the places passed to 7th (Europa League) and 8th (Conference League).
  - Copa del Rey: Real Sociedad (10th), outside the European places, so LaLiga's possible 7th and 8th were removed.
  - Coppa Italia: Inter (1st). DFB-Pokal: Bayern (1st). Coupe de France: Lens (2nd). In each of those leagues
    the places passed to 6th (Europa League) and 7th (Conference League), which replaces the old guaranteed
    Conference League 6th.
  - The UCL winner (PSG, 1st in Ligue 1) and the UEL winner (Aston Villa, 4th in the Premier League) had already
    qualified through their leagues. UEFA's rebalancing went to clubs from other associations, so no position
    changed.
  - Every 2025/26 zone matches the positions that actually entered 2026/27.
- **Entries that league positions can't show.** These have no zone on purpose: a zone on the club's finishing
  place would be wrong for that place in other seasons.
  - Cup winners from outside the European places, e.g. Real Sociedad (10th) in the 2026/27 Europa League as
    Copa del Rey winners.
  - Title holders, e.g. Crystal Palace in the 2026/27 Europa League as Conference League winners.

**Each summer** (once UEFA publishes the next access list, and before the August season boundary):

1. Add the new season's key (e.g. `"2027"`) to every league, starting from the previous season's list.
2. Set the base places from the access list (association ranking: places per association, EPS winners).
3. Mark undecided places `conditional` with a `note`: the new season's EPS for associations still in contention,
   and the domestic cup cascades.
4. Optionally, once the old season has finished, edit that season's list to the real outcome (an EPS that was
   won becomes a base place; one that was lost is removed). No live coefficient or cup data is read.
5. Run `python -m pytest scripts/tests/test_standings_zones.py` (update its pinned allocations), and commit as
   a normal config commit (not `[skip ci]`).

### Team display names: `team-display-names.json` (2026-10-10)

Official football-data names such as "TSG 1899 Hoffenheim", "1. FSV Mainz 05" and "SV 07 Elversberg" read badly next
to a scoreline and in notifications. `team-display-names.json` (repo root) is the **single source of truth** for a
cleaner name to show:

```json
{ "teams": { "2": { "name": "TSG 1899 Hoffenheim", "display": "TSG Hoffenheim" } } }
```

- **Keyed by football-data team id** (as a string). Ids are stable when names change. `name` is the official name, for
  reference only.
- **Read by both sides, so they can't drift:**
  - the Flutter app fetches it from raw GitHub (like `sources.json`) and shows `display` everywhere a team name appears;
  - `scripts/push_events.py` uses it for notification text (`home/away.name`; the official name goes in `official`).
- **Additive:** the official name stays in every data file and is still what search, alias matching and highlight
  matching use. Joins use ids and `match_id`, so nothing else changes. No data files are regenerated.
- **Curated, never derived:** list only teams deliberately. Never strip digits by rule; FC Schalke 04 is intentionally
  absent. Unlisted teams show their official name.
- **To add a team:** add `"<id>": {"name": "<official>", "display": "<short>"}` and commit. The team id is in any
  fixtures/standings team object. The app picks it up on its next load. `test_push_events.py` checks the file is well
  formed (numeric keys, non-empty, display differs from name, Schalke absent).

### Privacy policy: in-app account deletion (2026-10-08)

`privacy.html` §5 (Data retention) and §6 (Your rights and choices) now describe the app's new **Delete account** action:
- Signed-in users open the menu, tap Delete account under their name and confirm with Google. That deletes the sign-in account and the favourites/preferences saved to it, and clears them from that device.
- Copies on other devices stay there until removed.
- Hosting-provider technical data follows those providers' retention schedules.
- Email requests remain an alternative.

"Last updated" is now October 8, 2026. The file is byte-identical to `refoot_flutter/web/privacy.html` (served at `/privacy`), which ships in the same change as the feature.

### Actions usage cut: no timestamp-only commits, Pages built only for site changes (2026-10-07)

Measured over the last 1,000 runs (about 42 h): **Fetch highlights cache** ran every 5 min (496 runs, about 1.5 min each). Each run then committed even when nothing changed (about 286 commits a day): every run rewrites its run timestamps (`generated_at`, `last_run`, `last_updated`) in about 14 files. Each of those pushes then triggered a legacy **GitHub Pages build** (500 runs, about 1 min each). Together that was roughly 1,000 runner-minutes a day. It's free because the repo is public, but it was pure waste.
- **Fix 1: commit gate (`scripts/commit_gate.py`).** The fetch workflow's commit step now asks the gate first. If the only changes are those timestamp keys (at any depth, plus `_updated`), it **skips** the commit. Any real change commits as before: a score, fixture, video, quota count, or a new or deleted file. A **heartbeat** commit still happens once the data's timestamps at `HEAD` are **3 h** old, because the app rejects stale caches (league fixtures after **6 h**, standings after 2 days, tournaments after 7 days). Side effect: the admin's "Last fetch" line (from `highlights/fetch-log.json`) can lag by up to 3 h on quiet days. The workflow-run status panel still shows the live runs. Tests: `scripts/tests/test_commit_gate.py`.
- **Fix 2: Pages via Actions (`.github/workflows/pages.yml`).** Pages source switched from "deploy from branch" (a rebuild on every push) to "GitHub Actions". The new workflow runs only when a root-level file, `uicons/**` or the workflow itself changes. Data folders never match the root-level `'*'` filter, so data commits no longer trigger it. It publishes the root-level files and `uicons/` to the same URL (`mattdltvt5.github.io/refoot-config/…`). The data folders aren't published: the admin reads data from raw.githubusercontent.com / the API. The bare site root no longer renders README.md (nothing links to it).
- **Remaining cost** is the fetch run itself (about 430 min a day at a 5-min cadence). That interval is set in cron-job.org.

### Tournament caches archived per season; UCL 2025/26 restored (2026-10-06)

`tournament-groups/{slug}.json` only ever holds the **current** season. When football-data rolled the Champions League over to 2026/27 (commit `e3526d9141`, 2026-08-29 12:46), the next `sync_tournaments.py` run overwrote the 2025/26 file: its 29 knockout matches with highlight links were lost from `main`, and the app had no way to reach past UCL seasons anyway.
- **Archive:** `sync_tournaments.py` now records the payload's season (`season_of()`: FD's `filters.season`, else the first match's `season.startDate`) as a top-level `"season"` and, after the video_id graft, copies each FD tournament file to **`tournament-groups/{slug}/{season}.json`** (`archive_season()`). It only writes when the content (ignoring `generated_at`) changed, so no extra commit churn. A rollover now just starts a new archive; the previous season's file stays put. `graft_video_ids` still globs only `tournament-groups/*.json`, so the archive folders aren't mistaken for slugs. The workflow already `git add`s all of `tournament-groups/`.
- **Backfill:** `tournament-groups/ucl/2025.json` restored from the last good version (`fbb69d7980`, 2026-08-29 12:42) plus `"season": 2025`. It has 29 knockout matches (Round of 16 → final, all FINISHED, all with `video_id`). The **league phase isn't in it**: the `groupMatches` projection only started on 2026-09-09, after the rollover. Standings come from the existing `standings/ucl/2025.json`.
- **App side** (refoot_flutter): the UCL screen gets the season selector, listing archived seasons, and loads past knockouts from `tournament-groups/ucl/{season}.json`.
- **World Cup / Euro Cup** were never lost: their files are intact, but football-data no longer serves either tournament, so `generated_at` stopped moving and the app's 7-day staleness check rejected them. That is fixed in the app (a finished edition is valid at any age).
- **Files:** `scripts/sync_tournaments.py`, `scripts/tests/test_sync_tournaments.py` (+9 tests), `tournament-groups/ucl/2025.json`.

### Admin: desktop sidebar layout (≥ 1024px) (2026-10-05)

On wide windows `admin.html` showed its phone layout stretched: a blue header bar, a centred row of four underline tabs, and a narrow 720px column. Desktop now follows the same pattern as the Sobremesa app and the ReFoot Flutter app's desktop layout. **Phone/tablet layout is unchanged:** every rule is inside `@media (min-width: 1024px)`, and the new markup bits are hidden below it.
- **Left sidebar** (`clamp(232px, 20vw, 300px)`), built from the existing elements rather than duplicates:
  - the header's **logo + "ReFoot"** sits at its top;
  - the four section tabs (`.main-tabs`) become a **vertical list with icons** (Coverage `fi-br-chart-pie-alt`, Candidates `fi-br-list-check`, Alias `fi-br-link`, Channels `fi-br-tv-music`), with the active one shown as a blue-tinted pill;
  - the existing **Settings** button is pinned at its bottom with a "Settings" label, opening the same credentials/debug panel.
- **Header** becomes a plain bar aligned with the content: the **current section's name** as the page title (kept in sync by `activateTab`), with GitHub / Reload / lock restyled for the light background.
- **Content column** widened from 720 to **960px** and centred.
- The tab controller, URL hashes (`#coverage` / `#candidates` / `#aliasgaps` / `#channels`) and the panels are unchanged. Existing tokens are reused (`--blue`, `--blue-bg`, `--bg`, `--bg-subtle`, `--border`, `--text`, `--muted`, `--space-*`, `--radius-md`).
- **Gotcha:** the logo and Settings are fixed-position *children of the header*, so the header gets `z-index: 105` on desktop to paint above the sidebar list.

**Files:** `admin.html`.

### Privacy/Terms: neutral document header (dropped the blue hero) (2026-09-21)

`privacy.html` and `terms.html` replaced their full-width blue hero banner with a **neutral document header** — white background, small blue "ReFoot" wordmark, normal-size dark title, the "Last updated" line beneath, and a thin bottom border (no colored band). This avoids the double-blue stacking under the app's Chrome Custom Tab toolbar (which already carries the brand + title). Added `<meta name="theme-color" content="#2196F3">` to both so the Custom Tab toolbar picks up a deliberate ReFoot blue. **Policy/terms wording, dates, and section structure are unchanged** — header/`<head>` styling only. **Files:** `privacy.html`, `terms.html`.

### Public legal pages: `privacy.html` + `terms.html` (2026-09-20)

Added two self-contained static pages served by GitHub Pages alongside `admin.html`:

- **Privacy Policy** — https://mattdltvt5.github.io/refoot-config/privacy.html
- **Terms of Service** — https://mattdltvt5.github.io/refoot-config/terms.html

Purpose: they are the reachable **"Application privacy policy link"** and **"Application terms of service link"** for the **Google OAuth consent screen branding** submission (so the Google sign-in screen shows the ReFoot name instead of the raw `firebaseapp.com` domain), and they double as the app's user-facing legal pages. Content: a free, non-commercial highlights aggregator with no analytics and on-device-only preferences; contact `refoot.highlights.app@gmail.com`. Each page follows the established web-surface pattern — **inline CSS/markup, no build step, no external fetches** — and its `:root` uses **`admin.html`'s real design tokens** (`--blue`, `--text`, `--muted`, `--bg`, `--border`, `--blue-bg`, `--white`, `--warning-soft`) so all three surfaces share one palette. (`admin.html` is light-only — no OS/toggle dark mode — so these match it.) **Files:** `privacy.html`, `terms.html`.

### `teamPalettes`: every league and UEFA club (2026-12-02)

Added the 119 clubs that had no palette, so every team in the five leagues and the Champions League / Europa League tables now has one (220 total). The app's season chart draws each team's line in its club colour, and the clubs also become choosable for App colours. Hand-picked kit colours; a few smaller UEFA clubs are best guesses (see the PR). Pure data edit.

### Curated team/nation color palettes in `sources.json` (`teamPalettes`) (2026-09-18)

Added a new top-level **`teamPalettes`** map to `sources.json` — curated brand colors for the app's upcoming
team-color theming (tap a favourite → the app repaints its *accent* tokens). Keyed by the stringified
football-data team id; value `{ "primary": "#RRGGBB", "secondary"?: "#RRGGBB" }` (raw hand-picked hexes only —
the app does all per-brightness clamping / on-color derivation). **Pure data edit; no writer/sync code changed.**

Placed as a **top-level sibling of `teamLists`, not inside it**, on purpose: `sync-teams.yml` rebuilds each
`teamLists[comp]` from the football-data API every week and would wipe any field added inside those records —
but it leaves sibling top-level keys untouched, so `teamPalettes` is clobber-safe. Seeded v1: **all 20 Premier
League clubs**, a representative sample across **LaLiga / Serie A / Bundesliga / Ligue 1**, **all 24 Euro Cup
nations**, and **36 World Cup nations** (Euro nations via shared FD ids + prominent others). **Copa América
excluded** (API-Sports ids don't join FD ids). Remaining non-PL clubs and smaller WC nations are pending — each
is a one-line data edit. Full field docs under **`sources.json` schema → `teamPalettes`** below. **Files:**
`sources.json`, `README.md`.

### Web Admin: responsive Candidates/Alias header (2026-09-15)

The `.cand-head` header (shared by the Channel Candidates and Alias Gaps panels) crammed its title, Pending/Approved toggle, generated-date, and refresh into one row, so on narrow widths the title wrapped mid-phrase. It now `flex-wrap`s with the title and date each kept on one line (`white-space: nowrap`); a `@media (max-width: 520px)` rule reorders it into two tidy rows (title + refresh on top, toggle + date below). Desktop keeps its original single row. Layout-only on existing selectors; the Pending/Approved sub-toggle is unchanged. **Files:** `admin.html`.

### Web Admin: responsive tab bar + "ALIAS" rename (2026-09-14)

The top tab bar (`.main-tabs`) is now fully responsive: gap, horizontal padding, and font-size use `clamp()` so all four tabs fit on one line at any width (verified ~360 / 768 / desktop) with no cropping, no label wrapping (`white-space: nowrap`), and no horizontal page scroll. At desktop widths the clamps hit their max, so the original look is unchanged. The **"ALIAS GAPS" tab is renamed to "ALIAS"**; its id/`#aliasgaps` hash and panel mapping are unchanged, so existing links and the tab controller still resolve. Layout-only change on existing selectors (no new token system). **Files:** `admin.html`.

### Coverage: grace window for just-finished fixtures (2026-09-13)

A fixture that only just kicked off/finished no longer shows as **missing** in the Web Admin coverage - it needs time for highlights to publish and for the fetch to catch up. `generate_summary()` now tags an uncovered fixture as **`pending`** while it is within `EST_MATCH_DURATION_HOURS + HIGHLIGHT_GRACE_HOURS` (2 + **12** = 14h) of kickoff, using the kickoff time from `fixtures/` / `tournament-groups/`. The admin renders `pending` as a neutral **"awaiting"** state (grey clock, an "N awaiting" chip) and **excludes it from the "N missing" count** and the missing-filter; once the window passes with still no highlight, it becomes a real red "missing". Tunable via the two constants in `highlights_common.py`. **Files:** `scripts/highlights_common.py`, `admin.html`, `scripts/tests/test_highlight_grace.py`.

### Alias-gap automation: scheduled detection + one-click approve (2026-09-13)

Turned "a missing highlight caused by a team-title alias gap" into a surfaced, one-click fix, keeping the human-in-the-loop guard that prevents wrong joins:

- **Scheduled detection.** `detect-alias-gaps.yml` now runs **daily at 08:00 UTC** (after `sync-standings`), not just on demand. It defaults to the **current season** (`SEASON_OVERRIDE` still wins for manual runs) and commits fresh proposals to `highlights/alias-candidates.json`. Still read-only / never auto-adopts.
- **Admin "Alias Gaps" panel.** A new top-level tab in `admin.html` reads `alias-candidates.json` and shows each proposal (team, proposed token, occurrences, evidence titles). **Approve** appends the token to **`team-aliases.json`** via the same BYO-PAT commit path the channel-approve flow uses (no code edit). Ambiguous proposals are shown read-only under "flagged for manual review". **Reject** (added 2026-11-23) records a wrong or too-broad proposal (e.g. `1. fc` for Union Berlin, which matches every "1. FC" club) in **`alias-rejections.json`** (repo root, same commit path): the admin hides it, and `detect_alias_gaps.py` (`load_rejections` / `is_rejected`) never proposes that team + short form again.
- **Data-driven alias overrides.** New `team-aliases.json` (repo root) maps an exact FD team name to extra title tokens. `team_tokens()` in `highlights_common.py` **appends** these to a team's base tokens (never replaces), so an approved short form only ever makes more titles joinable. Absent/empty file = zero behaviour change. The pipeline picks up an approved override on the next fetch; the collision-guard tests cover the merge. **Files:** `scripts/highlights_common.py`, `scripts/detect_alias_gaps.py`, `.github/workflows/detect-alias-gaps.yml`, `admin.html`, `team-aliases.json`, `scripts/tests/test_alias_collisions.py`.

### Web Admin: tabbed section navigation (2026-09-13)

`admin.html` no longer stacks its sections in one long scroll. A horizontal **tab bar sits
directly below the fixed header** with one tab per major section - **Coverage** (Highlights
Coverage: Pipeline runs, coverage bars, Last saved/Last fetch/Next timing), **Candidates**
(Channel Candidates, including its own inner Pending/Approved toggle), and **Channels** (the
competitions/channel editor). Exactly one section is visible at a time; the first tab is active
on load. The active tab is mirrored into the URL hash (e.g. `#candidates`), so a browser refresh
returns you to the same tab. This is a presentation/navigation-only change - no data-fetch,
coverage-computation, pipeline-polling, or BYO-PAT commit logic was touched, the fixed header
stays outside the tab system, and `admin.html` remains self-contained (vanilla JS, no new
dependencies). **Files:** `admin.html`.

### Web Admin: dev component gallery (2026-08-31)

Added **`gallery.html`** — a dev-only preview of the admin's shared roles/components (buttons, inputs, chips,
tabs, badges, dots, empty-states, toast, banners, the competition card) in both the light and `.surface-dark`
surfaces. It is **not linked from `admin.html`**; open it directly at `/gallery.html`. It **fetches
`admin.html`'s `<style>` at load** and injects it, so the gallery always reflects the real, current admin CSS —
no copied stylesheet, no drift — and `admin.html` itself is untouched. Completes the design-system sequence
(audit → tokens → dark-surface twins → button roles → tabs/inputs/empty-state roles → gallery).

### Web Admin: two-surface design-token layer (2026-08-31)

Introduced a CSS custom-property token layer into `admin.html`'s inline `<style>` and replaced the hardcoded
color / radius / spacing literals in the rule bodies with `var()` references — the first step toward a shared
Web-Admin stylesheet. The companion inventory that justifies it, **`DESIGN_AUDIT.md`** (now `docs/DESIGN_AUDIT.md`), lands in the same change.

- **Two surfaces.** A *light* surface (default) keeps the existing 12 `:root` tokens (names unchanged) and adds
  canonical semantic colors (`--accent`/`--success`/`--danger`/`--warning`), surface tints, a 3-step radius
  scale (`--radius-sm|md|pill`), a 4px spacing scale (`--space-1…6`), and elevation/overlay/accent-alpha tokens.
  A named *dark* ramp (`--surface-dark-bg`, `--on-dark`, `--on-dark-08 … --on-dark-88`) replaces the 17 ad-hoc
  `rgba(255,255,255,α)` values and backs the existing `-dark` twin classes.
- **Deliberate consolidation only.** Former also-ran greens/reds/blues (`#388E3C`/`#2E7D32`, `#D32F2F`/`#C62828`/
  `#cc0000`, `#1565C0`) now resolve to their canonical semantic token, off-scale radii snap to the scale, and the
  stray greys (`#BDBDBD`, tint one-offs) fold into the ramp. Spacing swaps are value-preserving. Everything else
  renders identically.
- **Scope.** `<style>` values only — no markup, JavaScript, class names, or call sites changed; no `.surface-dark`
  scope and no twin-class collapse yet (those, plus reducing the 21 button treatments and a component gallery,
  are later steps). Off-scale one-off paddings (e.g. button `9px 22px`) are intentionally left for the
  component-consolidation step. Served directly via GitHub Pages — no build/deploy step.

### Fix: matches stuck "live" long after kickoff (FINISHED→IN_PLAY reversion) (2026-08-30)

A regression let already-played matches show as **LIVE** in the app hours after kickoff (e.g. on
2026-08-30, four matches were still `IN_PLAY` in `home-index` at 01:00 UTC the next day). Root cause: the
FINISHED-preservation guard and the results-ledger self-heal both gated on **score presence**, so they only
caught the `FINISHED→TIMED/null` (scoreless) flicker. This regression is `FINISHED→IN_PLAY/PAUSED` where
football-data.org **keeps the final score** but flips the status back to in-play — which slipped through both
(a resolved score was present), and for matches never previously recorded FINISHED, nothing corrected them.

Three changes in `scripts/fixture_providers.py` (applied on the fixtures write path in
`fetch_highlights.py`, then carried into `home-index` unchanged):

1. **Terminality guard** — `merge_preserve_finished` now treats a scored FINISHED as terminal: only an
   incoming FINISHED (score correction) or a terminal non-played status (POSTPONED/CANCELLED/SUSPENDED/
   AWARDED) may replace it. A stale `IN_PLAY/PAUSED` that still carries the score no longer clobbers it.
2. **Ledger heals any non-terminal status** — `apply_results_ledger` re-asserts a recorded FINISHED whenever
   the current record is neither FINISHED nor terminal-unplayed (previously only when it was scoreless), so a
   stale in-play-with-score is healed too.
3. **Stale-live finalize** — new `coerce_stale_live_to_finished`: any `IN_PLAY/PAUSED` record whose kickoff
   is older than `STALE_LIVE_AFTER` (4h — longer than any real match incl. ET/pens/stoppage) is coerced to
   FINISHED (keeping its score). This is the FD-independent guarantee that a match can't display live forever,
   and it heals matches the pipeline never observed as FINISHED. Coerced results flow into the durable ledger.

Tests: `scripts/tests/test_fixtures_finished_merge.py` (terminality vs scored in-play; `coerce_stale_live_to_finished`
threshold/score/kickoff cases) and `scripts/tests/test_results_ledger.py` (heal over stale in-play-with-score).

### Admin Channel Candidates: Pending/Approved tab toggle (2026-08-30)
The **Channel Candidates** panel in `admin.html` now has a segmented **Pending / Approved** toggle in
its header, defaulting to **Pending** so only teams that still need a channel are shown; already-approved
teams are tucked behind the **Approved** tab. Each segment shows a live count (e.g. `Pending (12)` /
`Approved (10)`).

Approval state is read from **`sources.json`** — a team is "approved" once `sourcesData.teams[team]`
holds a valid channel id. This is the *same* predicate the card reconciliation uses (added previously),
now factored into a single shared helper (`teamApprovedChannel` / `isTeamApproved`) called by both the
card rendering and the tab filter, so the two can never disagree. Because the state comes from
`sources.json`, the split **persists across refresh** with no extra storage.

Behaviour: the Pending tab lists teams with no channel yet; the Approved tab lists teams that have one,
each with the green approved treatment and the ability to switch channel via **Use this instead**.
Approving a team in Pending re-renders immediately, so it **moves to Approved live** (and both counts
update) with no reload. Empty states render per tab (*"No pending approvals — all caught up"* /
*"No approved channels yet"*). The tab filter composes on top of the existing competition grouping and
per-session skip filter; the search-for-candidates workflow and the human-approval-before-adoption flow
are unchanged. **Files:** `admin.html`.
### Durable results ledger — self-healing recovery of finished scores (2026-08-30)
Builds on the FINISHED-preservation guard below to make an upstream
`FINISHED→TIMED/null` reversion **self-healing** and, crucially, **recoverable**. The guard stops a
good result from being *overwritten*, but it cannot restore a score that was already lost (nulled
before the guard shipped, or a from-scratch cache rebuild) — it has no FD-independent memory of the
result. The ledger fixes that.

**What it is.** `results/{slug}/{season}.json` — an append-only, football-data-independent record of
every final score the pipeline has ever observed, keyed by `match_id`. Once a match is seen `FINISHED`
with a resolved score it is written here and **never downgraded**. Invariant: *finished once → finished
forever, with the score we recorded.*

**How the fixtures write works now** (`write_fixtures_artifacts()`, three layers, all keyed by
`match_id`, all five leagues):
1. **Overwrite guard** — merge incoming against the on-disk cache (`merge_fixtures_preserving_finished`)
   so a scored `FINISHED` is never clobbered by a scoreless incoming record.
2. **Ledger update** — record/refresh every `FINISHED`+score into `results/{slug}/{season}.json`
   (`update_results_ledger`). A `FINISHED` with a *different* score updates it; a terminal non-played
   status (`POSTPONED`/`CANCELLED`/`SUSPENDED`/`AWARDED`) clears the entry so a genuine postponement is
   honoured; a real **0-0** counts as a resolved score (`is not None`, never truthiness).
3. **Self-heal overlay** — re-assert any ledgered `FINISHED` onto the outgoing fixtures
   (`apply_results_ledger`) whenever the current payload lacks a resolved score and isn't a terminal
   correction. Fresh crests/kickoff times still flow through; only `status`+`score` are re-asserted.

So if football-data.org serves an already-played match as `TIMED`/`PAUSED`/null, the real score is
restored automatically on the very next run — no manual restore, ever. `home-index/` (the Home
date-strip feed) rebuilds from the healed fixtures, so scores and highlights reappear in the app.

**Recovery of already-lost results.** `scripts/seed_results_ledger.py` reconstructs the ledger from git
history — it folds every recent revision of `fixtures/{slug}/{season}.json` through the same
`update_results_ledger` rules (oldest→newest: latest `FINISHED` score wins, later terminal status
clears, `TIMED` never downgrades). This distils the good scores that were committed while healthy back
into the ledger; the overlay then re-asserts them on the next run. Idempotent and re-runnable:
`python scripts/seed_results_ledger.py [--depth N] [--dry-run]`.

Season/competition-code resolution is unchanged. Pipeline-only — no Firebase redeploy. **Files:**
`scripts/fixture_providers.py`, `scripts/fetch_highlights.py`, `scripts/highlights_common.py`
(`RESULTS_DIR`), `scripts/seed_results_ledger.py`, `scripts/tests/test_results_ledger.py`, and the
seeded `results/{slug}/2026.json` for the five domestic leagues.

### FINISHED-preservation merge guard on the fixtures write path (2026-08-30)
The fixtures cache is now protected by a **score-presence invariant** so a transient upstream data
glitch can no longer erase already-played results. football-data.org intermittently re-serves an
already-played match as `status:"TIMED"` with a **null score**; because `write_fixtures_artifacts()`
overwrites `fixtures/{slug}/{season}.json` on every ~5-minute run, an unguarded write mirrored that
regression straight into the cache — and the app renders a null score as *not started*, hiding **both**
the score and the still-cached highlight. The regression hit all five domestic leagues at once (one
job) and flickered every few minutes.

**The invariant.** For a given `match_id`, if the **cached** record is `FINISHED` with a **non-null**
full-time score, an incoming record that lacks a resolved outcome is **rejected** — the cache is kept.
The incoming record is accepted only when it carries a **non-null score** (real re-write / correction,
and normal `TIMED → FINISHED` progression) **or** a **terminal non-played status** —
`POSTPONED` / `CANCELLED` / `SUSPENDED` / `AWARDED` — a genuine forward correction (postponement /
abandonment). It is a score-presence rule, **not** a status-rank ordering; status is consulted only to
let the terminal corrections through. A real **0-0** counts as a resolved score (checked with
`is not None`, never truthiness), so a legitimate goalless FINISHED is preserved too. Pairing is
**strictly by `match_id`** (stable across the regression) — never by team name or list position — and
the merge operates within a single `{slug}/{season}` file; new fixtures with no cached counterpart are
written unchanged. Applied for **every league the job writes**, not just the Premier League.

Season/competition-code resolution is unchanged (confirmed correct: `season_for_competition` →
`current_season()`; FD code + `?season=` untouched) — the bug was purely the unconditional overwrite.
Pipeline-only, so **no Firebase redeploy**. Implemented as pure functions
(`merge_preserve_finished` / `merge_fixtures_preserving_finished` +
`TERMINAL_UNPLAYED_STATUSES`) in `scripts/fixture_providers.py`, applied in
`fetch_highlights.py::write_fixtures_artifacts()` (reads the on-disk cache via `load_json_file` before
each atomic write and logs how many results it preserved). **Files:** `scripts/fixture_providers.py`,
`scripts/fetch_highlights.py`, `scripts/tests/test_fixtures_finished_merge.py`.

### home-index team objects now carry the FD team id (2026-08-24)
Each `homeTeam`/`awayTeam` in `home-index/{YYYY-MM}.json` now includes the football-data.org
**numeric team `id`** alongside the existing `name`/`shortName`/`tla`/`crest` (additive — no field
renamed or removed; the client still renders from name/crest). This is the prerequisite for
**favorite-team filtering** on the home screen: the FD id is the stable cross-competition join key
(same id for a club in its domestic league and in UCL/UEL — e.g. Real Madrid `86`, verified equal in
`home-index` and `fixtures/laliga/2026.json`), so the client can filter cached home fixtures by a
favorited team id with no fan-out or live calls. Emitted `null`-safe: a fixture missing a team id (or
a partially-populated side) yields `"id": null` and never crashes the build. Change is in
`build_home_index.py::_team()`; the in-range `home-index/*` files were regenerated by running the
builder (per-season fixture files, which already carried the id, are untouched). Scope: home-index is
club/football-data; the FD↔API-Sports id-space mismatch (national teams / Copa) is out of scope here.
See `docs/favorite-teams-feasibility.md`.

### Le Mans FC crest fix: flutter_svg-incompatible SVG → colour PNG (2026-08-24)
Le Mans FC (Ligue 1) rendered as a solid black silhouette. football-data.org has no hosted crest for
Le Mans (id 535), so it hotlinks a Wikipedia SVG whose 14 paths take their fills ONLY from a `<style>`
block (class-based + gradient `url()` refs) with zero inline `fill=` attributes. **flutter_svg 2.3.0
cannot resolve style-block/gradient fills**, so every path defaults to black. That FD crest flows
verbatim into fixtures, standings, the roster (`teamLists`), and the derived `home-index`, so the
silhouette appeared everywhere Le Mans is shown. The TeamCrest widget is correct — this is a
data-layer fix (no Flutter/flutter_svg change). A small **per-FD-id override map**
(`highlights_common.CREST_OVERRIDES`, applied via `override_crest(id, crest)`) maps Le Mans (535) to
Wikimedia's **server-rendered colour PNG** of the same crest (`…/thumb/…/330px-…svg.png`) — verified
HTTP 200, real colours, not a silhouette, and loaded by the app as a raster (bypassing flutter_svg).
The override is applied at every FD-crest ingestion point — `fixture_providers.py` (fixtures →
home-index), `sync_standings.py` (standings), and `sync-teams.yml` (roster) — so it survives future
resyncs. **Not a global sweep** — only known-broken ids; extend `CREST_OVERRIDES` as needed. Only Le
Mans's crest URL changed; every other crest is untouched. Juventus (renders correctly) was not
touched. **Files:** `scripts/highlights_common.py`, `scripts/fixture_providers.py`,
`scripts/sync_standings.py`, `.github/workflows/sync-teams.yml` (+ `test_crest_override.py`),
`sources.json`, `fixtures/ligue-1/2026.json`, `standings/ligue-1/2026.json`, `home-index/*`.

### National-team crest normalization: padded PNG → flag-CDN SVG (2026-08-24)
Some football-data.org national-team crests are 200×200 `.png` files with the flag letterboxed and
transparent top/bottom padding; `BoxFit.cover` renders those bands as white stripes in the app
(Argentina, Jordan, Uzbekistan, South Korea in the World Cup). This is fixed at the **data layer** —
the Flutter `TeamCrest` widget is correct and untouched. `sync_tournaments.py` now normalizes crests
for **national-team tournaments only** (`NATIONAL_TOURNAMENT_SLUGS = {world-cup, euro-cup}` — never
clubs/UCL): if a national team's crest is a `.png`, it's swapped for an edge-to-edge flag-CDN SVG
(`https://flagcdn.com/<iso2>.svg`) via a small, extensible `_COUNTRY_ISO2` name→code map; already-`.svg`
crests are left untouched. A single uniform code path covers group matches, knockout matches, and
standings. **Safe fallback:** a national `.png` crest with no ISO2 mapping keeps its existing crest
(never a broken/empty URL) and is reported so the map can be extended. All four substituted flags were
verified HTTP 200 and edge-to-edge before committing. `tournament-groups/world-cup.json` and the WC
months of `home-index/` were regenerated (only the four teams' crest URLs changed); Euro groups and
all club crests are unchanged. Changing a crest **image URL** is contract-neutral — the no-live-calls
rule governs fixture/highlight data, not static image assets. **Files:** `scripts/sync_tournaments.py`
(+ `test_sync_tournaments.py`), `tournament-groups/world-cup.json`, `home-index/2026-06|07.json`.

### Automatic per-season playlist discovery (2026-08-23)
Broadcaster/team highlight playlists rotate every season (`2025/26 Champions League Extended
Highlights` → `2026/27 …`), and the rotating IDs were hardcoded in `sources.json` — so someone
had to hand-update them each season or highlights silently went stale. This resolves the
**current-season playlist within an already-known channel automatically** by matching real
playlist names. (It does *not* find unknown channels — that needs the forbidden `search.list`;
channels stay the human-seeded input, only the playlist is re-discovered.)

- **Matcher** (`scripts/playlist_discovery.py`, `select_current_season_playlist`): prioritized,
  grounded in real observed titles — (1) exclude **decoys** (rolling "EVERY…", "Multiple
  Leagues"/"Scoreline", classic/best-of, full-match replays, interviews/reactions,
  off-competition); (2) **competition-gate** (reuses `COMPETITION_KEYWORDS`; mandatory on
  multi-comp broadcaster channels like CBS Golazo/TUDN/Fox, skipped for single-team channels);
  (3) prefer the title carrying the **current season** — accepts `YYYY/YY`, `YY/YY`, `YYYY-YY`,
  and tournament **edition year** (season computed from the existing `current_season` /
  `season_for_competition`, not reimplemented); (4) **no-season rolling fallback** for
  legitimately rolling sources (e.g. `LALIGA Highlights | ESPN FC`) — a survivor with no season
  string and a multilingual highlight term (reuses `TITLE_ALLOWLIST`). Highlight terms are a
  preference/fallback signal, **not** a hard gate (real playlists like `Ligue 1 2026/27` and
  `UEFA Europa League 2025/26` carry no highlight word).
- **Availability scoping** (`available_competitions`): discovery runs only for competitions that
  actually have fixtures to attach highlights to — domestic leagues with a `fixtures/{slug}` file,
  and tournaments whose `tournament-groups/{slug}.json` has ≥1 **dated** match (utcDate+id, the
  same notion the home-index uses). Today that **skips Europa League** (no fixtures file) **and
  Copa América** (0 dated matches); both auto-include if they gain fixtures — no code change.
- **Orchestrator + workflow** (`scripts/discover_season_playlists.py`,
  `.github/workflows/discover-season-playlists.yml`, weekly + manual): for each available
  competition's mapped Tier-4/Tier-1c-d playlist it resolves the owning channel
  (`fetch_playlist_owner`), lists that channel's playlists (`playlists.list`), runs the matcher,
  and writes confident matches to **`highlights/discovered-playlists.json`**. `playlists.list`
  only — never `search.list`; quota is trivial (cached per channel, ≤5 pages/channel, a hard
  ~600-unit ceiling). The data write is committed `[skip ci]` by `github-actions[bot]`.
- **Season-keyed additive store**: `discovered-playlists.json` nests resolutions by season —
  `resolved: { "<season>": { comp: { broadcaster: leaf } } }` and `team: { "<season>": { comp: {
  team: leaf } } }`, each competition keyed by its OWN season (`season_for_competition`, so
  tournament editions land under their edition year). Every run **loads-and-merges** the existing
  file (deep-merge that only adds/updates leaves, never deletes) so **prior seasons — and any
  same-season entry the current run didn't re-resolve — are preserved**; it never does the old
  empty-init full-overwrite. Writes are content-driven (generated_at/estimated_units excluded from
  the diff) so an unchanged re-run is byte-identical (no noisy `[skip ci]` commits). An old
  flat-shaped file is migrated on read/write by nesting it under its own `current_season` stamp
  (missing/corrupt → treated as empty; no crash).
- **Leaf holds BOTH source formats + a reserved `format` field**: each source leaf can represent
  EITHER a single season playlist OR a per-gameweek collection —
  `{"format": "season"|"gameweek"|"undetermined", "playlist_id": "PL…", "gameweeks": {"5": "PL…"}}`
  — so no reshape is needed when format detection lands. Discovery currently writes the
  single-playlist shape with `format:"undetermined"` (the season-vs-gameweek **detection** that
  would set it is a deliberate follow-up — see below). `apply_discovered_overrides` tolerates a
  bare-string leaf (the pre-reshape / migrated shape) and the object leaf, applies `playlist_id`
  for season-format, and for a gameweek-only leaf applies **no** Tier-4 override (per-gameweek
  fetching stays with the existing Tier-2 `find_gameweek_playlist`) — it never crashes on the
  gameweek shape.
- **Format detection + scheduling is a deferred follow-up (not in this change).** Inferring a
  source's format from playlist titles (season playlist present → resolve-once; only gameweek
  playlists → weekly) and differentiating the schedule is substantial, overlaps the existing
  per-fixture `find_gameweek_playlist` (regression risk), and has real edge cases (a channel with
  BOTH a season playlist and gameweek playlists; a first run that finds neither; ambiguous
  "Jornada 5 … 2026/27" titles). The store now **reserves** the format field + both-shapes leaf so
  that logic drops in without another reshape; until then `format` stays `"undetermined"` and
  discovery runs weekly for every source (quota is trivial, so no correctness cost).
- **Team matcher is strict (Tier-1c/1d)** — the first discovery run picked wrong team playlists
  (bench cam, pre-season, academy, women's, second division, signings, player-tribute) because a
  season string alone passed. The team branch (`select_current_season_playlist(..., team_mode=True)`)
  now requires a **positive first-team highlights/match term** (multilingual `TITLE_ALLOWLIST`;
  a season string is a preference, not a requirement, so terse titles like `BUTS` / `RÉSUMÉ DE MATCH`
  / `RESUMEN PARTIDOS` still pass) **and** applies a **non-first-team exclusion** (`_is_team_noise`:
  bench cam, pre/friendly, academy/youth/U16-23, women/femenino/féminin/Frauen/femminile, reserves/
  Castilla/B-team, `2. Bundesliga`/Serie B/Segunda/Ligue 2/Championship, signings/transfers,
  record/tribute/best-goals, press/post-match/tour/journey). When a channel has both a women's and a
  first-team "Highlights 2026/27", the women's is excluded so the first-team wins. No confident
  first-team match → keep last-known-good + flag. The **competition (Tier-4) matcher is unchanged**.
- **Second-run exclusion refinements** (closing the remaining leaks): (1) **second division at the
  COMPETITION branch** — `_SECOND_DIV_RE` (`2. Bundesliga`/`Bundesliga 2`/`2 Bundesliga`/`Serie B`/
  `Segunda`/`Ligue 2`/`Championship`) now runs on both branches for **domestic leagues only**, so
  Bundesliga TV can't resolve `Bundesliga 2 | Highlights 2026/27` while top-flight `Bundesliga |
  Highlights 2026/27` still passes (it targets the division token, not any "2"/year); domestic-only
  scoping keeps Euro Cup's "European Championship" safe. (2) **throwback/archive** (throwback,
  archive, retro, vintage, on-this-day, flashback) added to the shared decoy list. (3)
  **individual-player tribute/record** — the Griezmann leak slipped because the exclusion listed
  `record`/`tribute`/`best goals` but not the real phrasing; now keys on the record/tribute signal
  multilingually (`top scorer`, `all-time`, `máximo goleador`, `goleador de la historia`, `homenaje`,
  `leyenda`, `hall of fame`, `most goals`). (4) **reserve/youth** — added `Fortuna` (Celta reserve)
  and `Centre de Formation`/`Centro de Formación`. Men's/first-team + terse titles still pass.
  **`TEAM_MATCHER_VERSION` bumped 2→3** so the committed team section (from the v2 run, which still
  had these leaks) stays gated off until a fresh run regenerates it. Competition overrides aren't
  version-gated, so the committed bad `Bundesliga 2` competition override was **quarantined** (that
  one entry removed from `discovered-playlists.json`, other comp resolutions like UCL kept live) —
  re-running discovery regenerates the whole file cleanly.
- **Root fix for the recurring Griezmann leak — word-bounded positive gate + goal-compilation
  exclusion** (`TEAM_MATCHER_VERSION` bumped 3→4): Atlético leaked to a Griezmann tribute on three
  consecutive runs (different wording each time) because the fix kept chasing the *negative* list.
  The real cause was the **positive** highlight-term gate: it matched short goal tokens as
  **substrings**, so `gol` ⊂ `goleador` and `goles` inside a montage title falsely signalled
  "highlights", after which only the wording-specific negative list could save it. Two changes:
  (a) `_has_highlight_term` now matches **short latin goal tokens** (`gol`, `goles`, `gols`, `buts`,
  `tore`, `resum`, `ozet`) as **whole words** (`\b…\b`) instead of substrings — terse legit titles
  (`BUTS`, `Top buts`, standalone `goles`) still pass, but `goleador`/`golazo` no longer light the
  gate. Long/non-latin terms keep substring matching so plurals still hit (`resumen` ⊂ `resúmenes`).
  (b) a **goal-compilation exclusion** — `_GOAL_COMPILATION_RE` (`\b\d+\s+(goles|goals|buts|gols|
  tore)\b`, i.e. a player goal *count* like "200 goles"/"200 goals") plus bare all-goals phrases
  (`todos los goles`, `tous les buts`, `all goals`, `alle Tore`) — catches the ALL/EVERY/COUNT-of-a-
  player's-goals montage regardless of the name or number. It deliberately does **not** fire on legit
  per-matchday roundups: `Goals & Highlights 26/27`, `Resúmenes y goles`, and TUDN's
  `RESÚMENES Y GOLES UEFA CHAMPIONS LEAGUE` (no count before the goal word) all still pass. Both real
  leaking titles — run 1/2 (`all-time top scorer | máximo goleador de la historia`) and run 3
  (`All of Griezmann's 200 goals | Los 200 goles de Antoine Griezmann`) — are now rejected, verified
  in tests against the **actual** log titles (not synthetic). The committed team section (v3) is
  gated off by the v4 bump, so Atlético's stale override no longer applies — re-run discovery to
  regenerate a clean v4-stamped file, at which point Atlético resolves to a real highlights playlist
  or cleanly flags + keeps last-known-good.
- **Interim team-override guard**: team overrides are versioned (`TEAM_MATCHER_VERSION`) and
  `apply_discovered_overrides` applies them **only** from a file stamped with the current version.
  The already-committed `discovered-playlists.json` from the old greedy run has no stamp, so its
  bad team entries are **ignored** (teams fall back to sources.json last-known-good) while its
  **correct competition overrides stay active**. Re-running the discovery workflow with the fixed
  matcher writes a stamped file, re-activating good team overrides. (User-triggered — not
  auto-dispatched.)
- **Fetch integration**: `fetch_highlights.py` applies `apply_discovered_overrides(config)` after
  `load_sources()`. The override is **season-aware** — per competition it looks up the resolution
  under the season it is processing (`season_for_competition(comp)`, the same season the fetch uses
  to pick fixtures; an explicit `season=` is accepted for a backfill). An entry is applied only for
  that competition's target season; absent → the sources.json last-known-good ID stays (a different
  season's ID is never cross-applied). No-op until the weekly job has run; the per-gameweek Tier-2
  discovery (`find_gameweek_playlist`) and the availability scoping are unchanged. Per-season
  highlight OUTPUT (`highlights/{slug}/{season}/…`) is not touched by discovery.
- **Standing "missing channel" detector** (`compute_missing_channels`, runs every discovery run —
  no new schedule): pure config set-difference (NO API, NO `search.list`, no writes to sources.json)
  that reports, per **available** competition, which roster teams (`teamLists`) have **no own mapped
  channel** — a club channel (`teams[name]`) or competition-scoped team playlist
  (`teamPlaylists[comp][name]`). Names match on the shared full-name key (the identical `name` used
  by all three structures), whitespace-trimmed — no fuzzy matching, so no false "missing" from
  format differences. Each entry carries `covered_via_other_tier`: whether the competition still has
  a Tier-2 competition channel or a Tier-4 broadcaster playlist **not flagged dead this run** — so
  the report separates "missing own channel but covered" from the **actionable** set (no own channel
  AND no working tier). EL/Copa are skipped (unavailable). Output is both **loud logs** (per-comp
  summary + an ACTIONABLE warning) and a machine-readable **`missing_channels`** array in
  `discovered-playlists.json`. It only SURFACES the gap — it never fetches or adds channels
  (approving/adding a channel needs `search.list` + a human, a separate future feature). Example
  today: PL's newly-promoted Coventry/Hull/Ipswich are flagged actionable (no own channel, PL has no
  Tier-2 and its Tier-4 is dead); league/UCL missing-own teams show `covered_via_other_tier: true`.
- **Channel candidate finder** (`scripts/find_channel_candidates.py` + `find-channel-candidates.yml`)
  — the **SINGLE sanctioned `search.list` caller** in the whole pipeline. `search.list` is FORBIDDEN
  everywhere else (100 units/call vs 1 for `playlistItems.list`/`playlists.list`, and it returns a
  ranked guess full of fan/re-uploader/pirate channels). It is allowed here *only* because finding an
  **unknown** channel is the one thing the cheap list calls can't do (they need a known id), and it
  runs under strict guardrails:
    - **Off-season, MANUAL only** — `workflow_dispatch` is the sole trigger (no `schedule:`); it is
      **never** imported by `fetch_highlights` (the 5-minute incremental) or `discover_season_playlists`
      (an `_assert_not_incremental()` guard trips if it ever is).
    - **Flagged teams only** — searches only the missing-own teams from the detector's
      `missing_channels[]` (falls back to `compute_missing_channels`), scoped to **available**
      competitions (EL/Copa skipped); never a sweep, never already-mapped teams. `--actionable-only`
      narrows to uncovered teams; default is **all** missing-own (own channels everywhere).
    - **Hard cap + quota estimate** — at most `--max-searches` (default 50) `search.list` calls,
      additionally clamped to 50 % of the daily quota (≤ 50 searches = ≤ 5 000 units). It prints the
      pre-run estimate and, if the cap/quota would be exceeded, **aborts cleanly and writes partial
      results** (unsearched teams recorded in `flags[]` as `search_cap_reached_not_searched`).
    - **Proposes, never adopts** — writes **only** `highlights/channel-candidates.json`
      (github-actions[bot], `[skip ci]`, atomic, no force-push); it **never** touches `sources.json`
      and **never** auto-picks. Candidates are **ranked** by club-name token match, subscriber count,
      verification, and fan/re-uploader down-ranks, each with an **`evidence`** string that surfaces
      *why* (including why a likely fake was down-ranked — the ambiguity is shown, not hidden). Teams
      with no plausible candidate (best score < 0.30) go to `flags[]`. Report shape:
      `{generated_at, estimated_search_units, candidates:{<comp>:{<exact team key>:[{channelId,
      channelTitle, url, thumbnail, subscriberCount, verified, score, evidence}]}}, flags[]}`, keyed
      by the **exact `teamLists`/`teams` name** so a later Approve writes back cleanly. **Approval
      happens in the admin** (a human confirms a candidate before it ever reaches `sources.json`) —
      that UI is the next build; this job only produces the proposals. Tests:
      `scripts/tests/test_find_channel_candidates.py` (8) — official-over-lookalike ranking, cap
      enforcement + partial write, schema/exact-keying, no-candidate→flags, scope
      (mapped/unavailable excluded), and the incremental-import guard.
- **Fallback + flags**: on **no confident/verified match** (or a dead/private mapped playlist, like
  the current PL broadcaster ID), the pipeline **keeps the last-known-good sources.json ID and
  records a loud, machine-readable flag** in `discovered-playlists.json` (`flags[]`) + the log —
  never a silent switch to a decoy, never a blank.
- **Tests**: `scripts/tests/test_playlist_discovery.py` (17) feed synthetic lists built from the
  real titles — current-over-prior, decoy exclusion, competition-gate cross-pick guard, all three
  season formats + edition year, rolling fallback, no-highlight-term-by-season, no-match→None,
  availability scoping (EL/Copa skipped), and the override loader. No API key required.

### Read-only playlist-discovery diagnostic (2026-08-23)
`scripts/discover_playlists_readonly.py` + `.github/workflows/discover-playlists-readonly.yml`
— a **one-off, manually-triggered, READ-ONLY** diagnostic that lists the real playlists on the
YouTube channels mapped in `sources.json`, to gather actual playlist-name data for designing
the future auto-discovery matcher. It resolves each mapped playlist's owning channel
(`fetch_playlist_owner`, reused from `highlights_common.py`), then lists that channel's
playlists (`playlists.list?part=snippet,contentDetails`), printing title / id / itemCount /
created-date. Focused sections confirm the **Europa League** mapped playlist's state (and whether
a newer season playlist exists on that channel), resolve the **Premier League** broadcaster
playlist's owning channel (candidate Tier-2 seed) and look for a "Club Highlights" playlist,
dump the **multi-comp broadcaster** channels (CBS Golazo / TUDN / Fox) so competition naming is
visible, and confirm the truncated **World Cup / Telemundo** id.

**It writes NOTHING** — no repo files, no `playlist-owners.json`, no `quota-tracker.json`, no
commit; the workflow has **no `contents: write`** and only a `workflow_dispatch` trigger.
`playlists.list` only — never `search.list`. Quota: a few dozen units, estimated at the end of
the log. **To run:** Actions tab → "Discover playlists (read-only diagnostic)" → Run workflow,
then copy the log. Standalone — not wired into any scheduled pipeline.

### Cross-competition, date-indexed Home artifact (`home-index/`) (2026-08-23)
The data backbone for the new cross-competition **Home** screen (backlog #8). For any
date, it lists the competitions that have games that day (in canonical order) and their
matches with every field a Home match card needs — so the client does **zero** extra
fetching per match.

**Derive-only — no new API calls.** `scripts/build_home_index.py` reads data the
pipeline has *already* cached and writes a new derived artifact. It reads
`fixtures/{slug}/{season}.json` (5 domestic leagues), `highlights/{slug}/{season}/*.json`
(to join `match_id → video_id`, since domestic fixtures carry no `video_id`), and
`tournament-groups/{slug}/{season}.json` (UCL/UEL/Euro/WC/Copa, the current edition, `video_id` embedded). No
football-data, API-Sports, or YouTube calls.

**File layout — scalable, per-month (no monolithic file):**
- `home-index/{season}/{YYYY-MM}.json` (league season of the month) → `{ generated_at, month, dates: { "YYYY-MM-DD": [ { competition: slug, name, matches: [ … ] } ] } }`
- `home-index/{season}/index.json` → manifest `{ generated_at, current_season, months: […], competitions: [{slug,name}] }` (that season's `months` only)

A client loads only the month(s) it needs; a `404` on a month or the absence of a date
means "no games" (empty day). Competitions with no games on a date are omitted.

**Per-match schema** (all home-card fields): `match_id`, `homeTeam{name,shortName,tla,crest}`,
`awayTeam{…}`, `homeScore`, `awayScore`, `status` (**raw token**, e.g.
`TIMED`/`IN_PLAY`/`PAUSED`/`FINISHED` — never collapsed or renamed), `utcDate`, and
`videoId` (omitted when none), plus `videoOptions: [{videoId, region}]` when any of the match's clips is
geo-locked (every candidate with its `region`, so the app can pick one that plays in the viewer's country;
tournament-groups carries the same as `video_options`). **No server-side "live" flag** — the client owns the strict
`{IN_PLAY, PAUSED}` gate.

**UTC bucketing (documented limitation).** Matches bucket by their **UTC** calendar date
(`utcDate[:10]`); the pipeline can't know a client's timezone. The full `utcDate` is kept
on every match, and the client labels Today/Tomorrow in local time (shipped previously).
A match near the local/UTC midnight boundary can therefore appear under an adjacent local
date for some users — a known phase-1 limitation, not a bug.

**Season boundary.** All present season files per league are loaded, so any date near the
UTC August boundary is covered from whichever season file holds it. The canonical August
rule stays in `season_utils.current_season()` (reused, not reimplemented).

**Faithful to data.** A match is indexed only if it has both a match id **and** a
`utcDate`. Undated matches are skipped (never given a fabricated date).

**Group-stage `utcDate` fix (2026-08-24).** The FD tournaments' group matches were undated
because `sync_tournaments.py::build_group_matches()` hand-projected the group dict and
**omitted `utcDate`** (knockout matches, spread `{**m}` verbatim, kept it). The date was
present on the same FD `/matches` objects all along — a pure extraction gap, no new fetch/tier
issue (this is football-data.org, not Copa's paywalled API-Sports path). Adding one line —
`"utcDate": m.get("utcDate")` (null-safe: an unscheduled fixture stays off Home, no crash) —
makes **Euro 2024 (36) + WC 2026 (72) = 108 group matches** carry `utcDate`; `match_id` and
`video_id` were already present on 100 %, and `normalize_match` already reads `utcDate`, so
**no consumer change** is needed — the 108 bucket onto Home **with their highlights attached**
once the artifacts regenerate. (Copa remains undated/paywalled and out of scope.) Takes effect
after the next `sync_tournaments` run rewrites the group artifacts and the home-index rebuilds.

**Cadence & hygiene.** Regenerated inside the existing fixtures write path
(`fetch_highlights.py::main()`, right after `write_fixtures_artifacts()`) — **no new cron**.
Writes are content-driven (a month is rewritten only when its data changes; `generated_at`
is bumped only then), so re-runs are diff-free; stale month files are removed. The
`fetch-highlights.yml` `git add` now includes `home-index/` (commit keeps `[skip ci]`,
`github-actions[bot]` identity, rebase-retry push, never force-push).

**Tests added:** `scripts/tests/test_home_index.py` — 19 tests (UTC bucketing incl. offset
conversion, raw-status passthrough, video_id join/embed, skip-undated, canonical order,
per-month layout, presence/absence, idempotency, stale removal).

### Copa América per-match events (goals & cards) backfill (2026-08-23)
Copa América 2024 match events — goal scorer + minute, **regular vs extra-time
(prórroga)**, and yellow/red cards with recipient — are now backfilled from API-Sports
`/fixtures/events` into **`events/copa-america/{season}.json`** (keyed by `match_id`) for a
Flutter match-detail view (feature #5). Copa 2024 is complete, so this is a **one-time**
fetch (~1 call/fixture, well under the 100/day free-tier cap), run via the manual
`backfill-copa-america.yml`. **API-Sports only** (no football-data). Per the availability
audit, Copa is the *only* competition where per-match event data is obtainable — FD's
current tier returns no event timelines for the club leagues.

Per-match event schema: `[{kind: goal|card, minute, extra, phase: regular|extra, team,
player, detail: Normal Goal|Penalty|Own Goal|Yellow Card|Red Card}]`. (Penalty-shootout
aggregate stays on the match's `penaltiesResult`, not per-event.)

**Files:** `scripts/fixture_providers.py` (`ApiSportsProvider.get_events` /
`_normalize_events`), `scripts/backfill_copa_events.py` (new),
`.github/workflows/backfill-copa-america.yml` (events step + `git add events/`),
`scripts/tests/test_copa_events.py` (new). App-side match-detail view is a separate change.

### League standings refreshed on the ~5-min loop, event-driven (2026-08-23)
Domestic league standings (`standings/{slug}/{season}.json`) previously refreshed only
once daily via `sync-standings.yml` (`0 7 * * *`), so the app's standings table lagged a
completed match by up to ~24 h even though match scores (fixtures) refresh every ~5 min.
Standings now also refresh inside the ~5-min `fetch-highlights.yml` loop, **event-driven**:
a new `sync_standings.py --if-recent-finish` step refreshes a league's standings only when
its fixtures artifact shows a match `FINISHED` within `RECENT_FINISH_HOURS` (4 h) — reading
the fixtures just written that run, so **0 extra football-data calls on quiet cycles** and
only ~1 call per league for a few cycles after a final whistle (well within FD's 600/hr cap).
Result: match-finish → standings-updated drops from ~24 h to ~one 5-min cycle.

`sync-standings.yml` still runs daily as a **full backstop** (and covers UCL, which has no
domestic fixtures artifact). football-data only — no API-Sports. The fetch workflow’s
`git add` now includes `standings/` (commit keeps `[skip ci]`).

**Files changed:** `scripts/sync_standings.py` (`had_recent_finish`, `main_recent`,
`--if-recent-finish`), `.github/workflows/fetch-highlights.yml` (standings step + `git add
standings/`), `scripts/tests/test_sync_standings.py` (smart-skip tests).

### Admin: pipeline run-status panel (2026-08-23)
The Web Admin surfaces the health of the pipeline's recurring GitHub Actions
workflows — current state (OK / Failed / Running / Queued / **OVERDUE**), last-run
time, and how long ago — and detects a run that **failed to fire** (newest run older
than the workflow's cadence + a grace margin). Reads the GitHub Actions REST API
client-side and **unauthenticated** (public repo; **no token in the admin JS**). See
[Admin Panel — Pipeline run status](#admin-panel--pipeline-run-status).

### Group-stage highlights grafted onto group matches (2026-07-06)

Group-stage matches in every `tournament-groups/*.json` now carry `video_id` (the matched YouTube ID) and `match_id` (the FD/API-Sports fixture ID), mirroring the existing knockout graft. Three surfaces — Euro Cup, World Cup, and Copa América group stages — are covered by the same generic code path.

**Confirmed: group fixtures were already being matched.** `stage_to_file_stem()` maps `GROUP_STAGE` → `matchday-{N}`, so `highlights/{slug}/{season}/matchday-1.json` etc. have been written by the highlights pipeline all along. The highlights data was present; the tournament cache just wasn't carrying the reference.

**What changed:**
- `build_group_matches()` now emits `match_id` (FD fixture ID) on each group match; `build_tournament_data()` wraps each group match with `video_id` from `existing_video_ids` — same pattern as knockout matches.
- `read_existing_video_ids()` now also reads group-match `video_id` values from the existing file, so a matched highlight survives an FD cache rebuild without the graft needing to re-run.
- `graft_video_ids()` now loops over `groupMatches[]` in addition to `matches[]`, looking up `matchday-{N}.json` files in the per-season highlights directory for each slug.
- Fixed a latent bug introduced by the per-season restructure: `_lookup_video_id` and Copa's `_lookup_copa_video_id` were reading from the old flat `highlights/{slug}/{stem}.json` path; both now correctly read `highlights/{slug}/{season}/{stem}.json`.
- `_read_video_from_stem()` — shared helper extracted to avoid duplicating the file-read logic between knockout and group lookups.
- `normalize_group()` in `sync_copa_tournament.py` now emits `match_id` (API-Sports fixture ID) and `video_id: null` on each group match; `graft_video_ids()` (which already covers Copa) grafts the Copa group matches on each 4-hour run.

**No new API calls.** The graft reads only local highlights files — the same `matchday-N.json` files already written by the incremental highlights pipeline.

**Files changed:** `scripts/sync_tournaments.py`, `scripts/sync_copa_tournament.py`  
**Tests added/updated:** 10 new tests in `test_sync_tournaments.py` (group-match graft, null-when-unmatched, non-regression, existing video_id preservation via round-trip); 3 new + 1 updated in `test_sync_copa_tournament.py` (match_id field, video_id field, Copa lookup path fix)  
**Total Python tests:** 248 passing

### League fixtures carry match_id (2026-07-06)

A FINISHED fixture in `fixtures/{slug}/{season}.json` also keeps football-data.org's `score.winner` (`HOME_TEAM` / `AWAY_TEAM` / `DRAW`; 2026-12-02, `finished_winner` in `scripts/fixture_providers.py`), carried through the results ledger too. The app's `resultForTeam` (team page W / D / L badges and Form) prefers it to the goals. Unfinished matches and unknown values never carry it; existing files pick it up on the next league sync (an equal-`lastUpdated` copy replaces the cached record).

Each fixture in `fixtures/{slug}/{season}.json` now carries `"match_id"` — the Football-Data.org fixture ID (`m["id"]`). This is the same integer the highlights artifact (`highlights/{slug}/{season}/gameweek-N.json`) already stores as `match_id`. The app can now join a gameweek fixture to its highlight with an integer equality check (`fixture.matchId == highlight.matchId`) rather than a three-field string comparison, mirroring the knockout pattern where the match object carries its highlight reference directly.

**Why:** The audit confirmed that `_normalize_artifact()` had `m["id"]` in scope but omitted it from the output dict. Adding it is a pure mapping addition — no new API calls, no new workflow, no change to which fixtures are written or when. A match with a missing FD `id` field emits `match_id: null` (treated by the app as not-joinable, no play button) rather than crashing the artifact.

**Files changed:** `scripts/fixture_providers.py`  
**Tests added:** three new assertions in `scripts/tests/test_league_fixtures.py` — `match_id` equals FD id, value is identical to the highlights-path `_normalize` output for the same match (cross-artifact join is sound), missing id emits null without crashing  
**Total Python tests:** 237 passing

### Per-season file restructure (2026-07-06)

Restructured all three data stores to per-season file paths — `{type}/{slug}/{season}.json` for fixtures and standings, `highlights/{slug}/{season}/{stem}.json` for highlights — so prior seasons are preserved when the new season starts in August.

**Why:** with flat paths (`standings/premier-league.json`) the pipeline overwrites last season's data at the season rollover, which would break the app during the transition window. Per-season paths mean the current season's file is written without touching previous seasons.

**Pipeline changes:**
- `write_fixtures_artifacts()` now writes `fixtures/{slug}/{season}.json` (e.g. `fixtures/premier-league/2025.json`)
- `write_standings()` now writes `standings/{slug}/{season}.json`; `season` is passed from `main()`
- `gw_path()` now accepts a `season: int` parameter and writes to `highlights/{slug}/{season}/{stem}.json`
- `generate_summary()` scans `highlights/{slug}/{season}/` using `season_for_competition(comp_name)` to determine the right season directory
- Both `gw_path` callers (`fetch_highlights.py`, `backfill_highlights.py`) pass the season already in scope

**App changes:**
- `SeasonDateCalculator.currentSeasonYear(slug, now)` — new static method; August threshold for domestic/UCL/UEL slugs, cycle formula for summer tournaments (mirrors `season_for_competition()` in Python); all three cache services use it
- `LeagueFixturesCacheService` — updated URL to `fixtures/{slug}/{season}.json`; `_staleMinutes` increased from 30 → 360 to match the ~4-hour pipeline cadence
- `StandingsCacheService` — updated URL to `standings/{slug}/{season}.json`
- `HighlightsCacheService` — updated URL to `highlights/{slug}/{season}/{stem}.json`; added `now` injection for clock control in tests

**Migration (data already in place):**  
Existing standings and highlights files were COPIED (not moved) to their per-season paths. Old flat paths remain until the app is verified against the new paths. Fixtures were NOT copied — the remote file had a stale `season: 2026` from before the threshold fix; the pipeline writes the correct `fixtures/{slug}/2025.json` on its next run.

**Files changed:** `scripts/fetch_highlights.py`, `scripts/sync_standings.py`, `scripts/highlights_common.py`, `scripts/backfill_highlights.py`, `lib/services/season_date_calculator.dart`, `lib/services/league_fixtures_cache_service.dart`, `lib/services/standings_cache_service.dart`, `lib/services/highlights_cache_service.dart`  
**Tests added:** `scripts/tests/test_per_season_paths.py` — 11 Python tests (per-season write paths, prior-season preservation, fixtures+standings agreement); `test/season_date_calculator_test.dart` — 14 Dart tests (August boundary, cycle logic for summer tournaments); per-season URL assertions added to `test/standings_cache_service_test.dart`, `test/highlights_cache_test.dart`, `test/gameweeks_tab_test.dart`  
**Total Python tests:** 253 passing · **Total Dart tests:** 220 passing

### Season-selection consolidation (2026-07-06)

Fixed a season-boundary bug that caused the Gameweeks tab to show the upcoming (2026-27) season while the Standings tab correctly showed the previous (2025-26) season.

**Root cause:** two separate `current_season()` implementations with different thresholds. `sync_standings.py` used August (month ≥ 8 → new season), which is correct. `highlights_common.py` used July (month ≥ 7), which returned 2026 in July 2026 and caused the fixtures pipeline to query the registered-but-not-started 2026-27 season instead of the completed 2025-26 season.

**Fix:** extracted a single canonical `current_season(now=None)` into `scripts/season_utils.py` (stdlib-only, no external deps). Both `sync_standings.py` and `highlights_common.py` now import from it — neither defines its own implementation. The August boundary rule is the same as the app's `SeasonDateCalculator._leagueSeasonStart` (Dart); the rule and its location are cross-referenced in both files. No backfill is needed: the next pipeline run calls `get_full_season(code, comp, 2025)`, which fetches the completed 2025-26 season from FD, and overwrites the artifact.

**The canonical rule:** `month < 8` → previous season year; `month ≥ 8` → current year. This keeps fixtures and standings on the same season from now through July 31; both roll to the new season on August 1.

**Files changed:** `scripts/season_utils.py` (new), `scripts/highlights_common.py`, `scripts/sync_standings.py`, `lib/services/season_date_calculator.dart` (comment only)  
**Tests added:** `scripts/tests/test_season_utils.py` — 31 tests covering the August boundary, all 5 domestic leagues + UCL/UEL, summer tournaments unchanged, and a consolidation identity check (`sync_standings.current_season is season_utils.current_season`)  
**Total Python tests:** 222 passing

### League fixtures artifact (2026-07-05)

Added a dedicated `fixtures/{slug}.json` artifact for all five domestic leagues (Premier League, LaLiga, Serie A, Bundesliga, Ligue 1). Each file carries every fixture for the current season — scheduled, in-play, and finished — with score, status, gameweek, and team crest URLs in a shape that `GroupMatch.fromJson` consumes unchanged.

**How it works:**
- `FootballDataProvider` now fetches all match statuses (no `status=FINISHED` filter) and caches the raw FD response per `(code, season)`.
- `get_fixtures()` (highlights path) filters to `FINISHED` only — unchanged behaviour for `is_gameweek_complete()`.
- `get_full_season()` (artifact path) uses the cached response to produce a flat list of GroupMatch-compatible dicts; zero extra FD calls.
- `fetch_highlights.py` calls `write_fixtures_artifacts()` before the YouTube quota guard, so artifacts stay current even when the YouTube daily budget is spent.
- The `fetch-highlights.yml` workflow's `git add` step now includes `fixtures/`.

**Files changed:** `scripts/fixture_providers.py`, `scripts/fetch_highlights.py`, `scripts/highlights_common.py`, `.github/workflows/fetch-highlights.yml`  
**Tests added:** `scripts/tests/test_league_fixtures.py` — 33 tests covering artifact shape, highlights-path FINISHED filter, no-double-fetch cache, and `DOMESTIC_LEAGUE_COMPS` membership  
**Total Python tests:** 192 passing

## Competitions and data providers

**Competition config.** `COMPETITION_CONFIG` in `scripts/highlights_common.py` lists every
competition the pipeline knows, in processing order. Each entry has:

| Field | Meaning |
|---|---|
| `slug` | Output folder (`highlights/{slug}/…`, `standings/{slug}/…`, `tournament-groups/{slug}.json`); must match `COMPETITION_SLUG_MAP` |
| `provider` | Data source: `footballdata` (football-data.org), `apisports` (API-Sports) or `thesportsdb` (TheSportsDB) |
| `jobs` | The jobs it takes part in: `highlights` (fetch + backfill), `standings` (sync_standings), `tournament_groups` (sync_tournaments) |
| `enabled` | Optional, default `true`; `false` skips the competition in every job |
| `job_order` | Optional `{job: rank}`: ranked entries run first in that job, by rank, the rest after in table order. The tournament job uses it to run Euro → World Cup → Champions League, so the UCL requests come last, after the pauses free football-data's 10 req/min limit (run first, they got HTTP 429 every run) |
| `fd_code` / `fd_id` | football-data.org code (highlights fixtures) and numeric id (standings, tournament groups) |
| `tsdb_league_id` | TheSportsDB league id (Europa League 4481); optional `tsdb_league_rounds` (default 8), `tsdb_knockout_rounds` (`{round code: stage}`), `tsdb_season_start` (`"MM-DD"`, default `"09-01"`) |

API-Sports competitions keep their provider settings (league id, season, round maps) in
`APISPORTS_COMPETITIONS` (`scripts/fixture_providers.py`).

**Provider registry.** `fixture_providers.PROVIDERS` maps each `provider` value to a
`FixtureProvider` subclass; `get_provider(name, config)` returns the instance (one per run, so
`FootballDataProvider` shares its raw-response cache). An unknown value raises
`UnknownProviderError` naming the competition and the value.

**Capabilities.** A provider declares what it offers in `CAPABILITIES`, checked with
`supports(capability)` (the base class supports nothing and raises `NotImplementedError`):

| Capability | Method | Used by |
|---|---|---|
| `fixtures` | `competition_fixtures(name, cfg, season)` → `{file_stem: [fixture]}` (finished matches) | fetch_highlights, backfill_highlights |
| `full_season` | `competition_full_season(name, cfg, season)` → GroupMatch dicts, all statuses | fetch_highlights (`fixtures/{slug}/{season}.json`, domestic leagues) |
| `standings` | `get_standings(name, cfg, season)` → standings payload | sync_standings |
| `tournament_groups` | `get_tournament_groups(name, cfg, season)` → `(standings, matches)` payloads | sync_tournaments |

`FootballDataProvider` offers all four (the raw urllib fetches are `fd_fetch_standings` /
`fd_fetch_matches`). `ApiSportsProvider` offers `fixtures` and is `SCHEDULED_JOBS_ONLY`.
`TheSportsDBProvider` offers `fixtures`, `standings` (computed from results) and
`tournament_groups`, all built from one cached set of rounds.

**How a job picks its competitions.** `iter_job_providers(job, capability, config)` yields
every enabled competition in that job, in config order, and skips with one log line (never an
error):
- a `SCHEDULED_JOBS_ONLY` provider (API-Sports) — checked before the provider is built, so the
  generic jobs, including the incremental fetch-highlights run, never construct or call it;
- a provider without the capability the job needs.

Per job today: highlights = the 8 football-data competitions + the Europa League (TheSportsDB,
after the Champions League; Copa América is listed and skipped as API-Sports); standings = the 5
domestic leagues + Champions League + Europa League; tournament groups = Euro, World Cup,
Champions League (in that order, via `job_order`), then the Europa League.

**Adding a competition that uses a new provider:**
1. Write a `FixtureProvider` subclass in `scripts/fixture_providers.py`: set `CAPABILITIES`,
   implement `from_config(config)` and the methods for those capabilities, returning the same
   shapes as `FootballDataProvider` (fixture dicts with `match_id`, `home_team`, `home_short`,
   `home_tla`, `away_*`, `date`, `kickoff`, `matchday`, `stage`, `status`, `score`, keyed by the
   existing file stems). Set `SCHEDULED_JOBS_ONLY = True` if it must never run in the
   incremental workflow.
2. Register it in `PROVIDERS` under a new name.
3. Add the competition to `COMPETITION_CONFIG` with that `provider`, its `slug` (also in
   `COMPETITION_SLUG_MAP`) and its `jobs`, plus any provider-specific fields the class reads.
4. Add tests with mocked HTTP. The four job scripts need no change.

## Match status (`status_normalized`)

Each fixture keeps its provider `status` (sanitized by `sanitize_status`; older app versions read it) and adds
`status_normalized`, worked out by `fixture_providers.normalize_status(provider, raw_code)` from the provider's
original code **before** `sanitize_status` runs. The app (refoot_flutter `MatchStatus`) reads it, falling back
to `status` through the same table when it is missing.

| `status_normalized` | football-data | TheSportsDB `strStatus` | API-Sports `status.short` | App card |
|---|---|---|---|---|
| `time_tbc` | `SCHEDULED` | `TBD`, `Time to be defined` | `TBD` | date only, "Time TBC", dashes |
| `not_started` | `TIMED` | `NS`, `Not Started`, empty | `NS` | kickoff time |
| `live` | `IN_PLAY`, `PAUSED`, `LIVE` (published as `IN_PLAY`) | `1H` `HT` `2H` `ET` `BT` `P` `LIVE` | same | live |
| `interrupted` | - | `INT` | `INT` | "Interrupted", current score, live style |
| `finished` | `FINISHED` | `FT` `AET` `PEN` `AP`, `Match Finished` | `FT` `AET` `PEN` | result |
| `suspended` | `SUSPENDED` | `SUSP` | `SUSP` | "Suspended", score so far, warning tone |
| `postponed` | `POSTPONED` | `PST`, `Postponed`, or `strPostponed` = yes | `PST` | "Postponed", dashes, muted |
| `cancelled` | `CANCELLED` | `CANC`, `Cancelled` | `CANC` | "Cancelled", dashes (a leftover score ignored), muted |
| `abandoned` | - | `ABD`, `Abandoned` | `ABD` | "Abandoned", score when play stopped, never styled as final, muted |
| `awarded` | `AWARDED` | `AWD`, `WO` | `AWD`, `WO` | "Awarded" chip; the score unless 0-0, else dashes |
| `unknown` | anything else | anything else | anything else | "Status unavailable", dashes, muted |
| `null` | `EXTRA_TIME`, `PENALTY_SHOOTOUT` (never seen) | - | - | existing handling (not live) |

There is no "Delayed" state. Copa América rows use API-Sports codes, with `FINISHED` for a played match. Before
each cache write, `stamp_status_normalized` keeps a value that still fits `status` (`abandoned` /
`interrupted` under `SUSPENDED`, `unknown` under `SCHEDULED`) and works out any other from `status`. A
suspended or interrupted match that later finishes, or is postponed, awarded or cancelled, follows the latest cache.

## Files

| File | Purpose |
|---|---|
| `sources.json` | YouTube channel/playlist IDs for all tiers (read by the app at runtime) |
| `admin.html` | Browser-based admin panel for managing `sources.json` |
| `pipeline-jobs.json` | Jobs the admin's Pipeline runs panel monitors: cadence, grace, `active` / `paused` (+ reason, next expected) |
| `uicons/` | Flaticon UIcons Bold Rounded webfont (used by the admin panel) |
| `highlights/` | Pre-built video metadata written by the fetch-highlights Action (`{slug}/{season}/{stem}.json`) |
| `fixtures/` | Per-league fixture artifacts (`{slug}/{season}.json`) — all match statuses, GroupMatch shape, written by the incremental run (every 5 minutes via cron-job.org `workflow_dispatch`) |
| `home-index/` | Cross-competition, date-indexed Home artifact — per-month files `{season}/{YYYY-MM}.json` (league season of the month) + a `{season}/index.json` manifest per season; derived from `fixtures/`, `highlights/`, `tournament-groups/` (no new API calls); regenerated with the fixtures write |
| `tournament-groups/` | Tournament caches: `{slug}/{season}.json` (league season for UCL/UEL, tournament year for World Cup / Euro / Copa); the newest season is the current edition |
| `reports/country-coverage/` | Per-country playable share (Web Admin Countries tab), one `{season}.json` per league season |
| `standings/` | Pre-built standings cache (`{slug}/{season}.json`) — written daily by sync-standings |
| `scripts/season_utils.py` | Canonical `current_season(now=None)` — the shared August-boundary rule used by both the standings and fixtures pipelines |
| `scripts/season_paths.py` | Per-season paths and season keys (league season, tournament year), the current tournament file, and the clean-up of the retired flat paths |
| `scripts/highlights_common.py` | Shared utilities, title filter constants, `is_highlight_title()`, `_normalize()`, `team_tokens()`, `DOMESTIC_LEAGUE_COMPS`, `TEAM_TITLE_ALIASES`, and `season_for_competition()` |
| `scripts/fixture_providers.py` | Pluggable fixture provider layer — `FixtureProvider` capability model, `PROVIDERS` registry + `get_provider()` / `iter_job_providers()`, `FootballDataProvider` (all-status fetch with `_raw_cache`, `get_fixtures()`, `get_full_season()`, `get_standings()`, `get_tournament_groups()`), `ApiSportsProvider`, `TheSportsDBProvider` (round cache `highlights/thesportsdb-rounds.json`, `TsdbTeamIndex` football-data team matching, `compute_league_table()`), and `APISPORTS_COMPETITIONS` config registry |
| `scripts/fetch_highlights.py` | Incremental update script (every 5 minutes via cron-job.org `workflow_dispatch`; rounds back off by age, see [Round backoff](#round-backoff-incremental-run)) |
| `scripts/poll_backoff.py` | Round backoff for the incremental run: tiers, `highlights/poll-state.json`, newest-first ordering |
| `scripts/backfill_highlights.py` | Full-season backfill script (manual trigger only) |
| `scripts/backfill_copa_america.py` | Copa America 2024 backfill script — fetches fixtures from API-Sports, finds highlights on YouTube (manual trigger only) |
| `scripts/clean_highlights.py` | Manual LaLiga tier-2 clean-up: re-applies the title gate to cached videos (run locally; no workflow) |
| `scripts/debug_match.py` | Dry-run diagnostic — tests the fixture↔title matcher over cached data without hitting the YouTube API |
| `diagnostics/apisports_probe.py` | **Manual-only** API-Sports probe — verifies season coverage and captures round-string formats; see [Diagnostics](#diagnostics) |
| `.github/workflows/fetch-highlights.yml` | GitHub Action that runs the incremental script (every 5 minutes via cron-job.org `workflow_dispatch`; no GitHub `schedule:`) |
| `.github/workflows/backfill-highlights.yml` | GitHub Action for the manual backfill (workflow_dispatch only) |
| `.github/workflows/backfill-copa-america.yml` | GitHub Action for the Copa America backfill (workflow_dispatch only) |
| `rights/{season}.json` + `rights/rights.schema.json` | Rights registry (config, hand-edited): broadcasters holding live/highlight rights per competition, country and season |
| `scripts/rights_registry.py` | `load_registry(season)`, `active_entries(competition, country, on_date)`, `resolve_season(competition, on_date)` |
| `scripts/source_health_scan.py` | Weekly read-only source health scan → `reports/source-health/{season}/` |
| `reports/source-health/{season}/` | Scan output: `latest.json` + dated copies (last 8), committed by `source-health-scan.yml` |
| `.github/workflows/source-health-scan.yml` | Weekly scan (Mondays 10:00 UTC) + `workflow_dispatch`; commits only the report files and its quota units |
| `scripts/youtube_quota.py` | The shared YouTube quota tracker: Pacific quota day, units per job and method, check-before-call (job budget, daily limit, fetch reserve) |
| `scripts/quota_sync.py` | Last step of every YouTube workflow: adds this run's units to `highlights/quota-tracker.json` on main (`[skip ci]`, 5 retries) |
| `scripts/video_status.py` | `videos.list` in batches of 50 through the quota tracker; each id found / missing (removed) / unknown (failed or budget) |
| `scripts/strip_region_restricted.py` | Manual clean-up: drop geo-locked clips where the match has a global one (`videos.list` `contentDetails`) |
| `scripts/prune_non_embeddable.py` | Manual clean-up: drop embed-disabled, private or removed clips where the match has an embeddable one (`videos.list` `status`) |
| `quota-config.json` | YouTube daily limit, fetch reserve, per-job budgets and unit costs |

## Admin Panel

Open the admin panel at:
**https://mattdltvt5.github.io/refoot-config/admin.html**

Requirements:
- GitHub Personal Access Token with **Contents: Read & Write** on this repo

The admin panel uses the [UIcons Bold Rounded](https://www.flaticon.com/uicons) icon set, hosted locally in `uicons/` so it works without an internet connection to Flaticon.

### Tabbed navigation

Below the fixed header (ReFoot logo, GitHub, Reload, lock, settings) is a tab bar that splits the
panel into one section per tab:

- **Coverage** - the Highlights Coverage dashboard (Pipeline run status, Leagues/International
  coverage bars, and the Last saved / Last fetch / Next timing line).
- **Candidates** - the Channel Candidates review-and-approve panel (with its own Pending/Approved
  sub-toggle, described below).
- **Channels** - the competitions/team channel editor.

Only one section shows at a time (no long cross-section scroll). The active tab is stored in the
URL hash (e.g. `.../admin.html#candidates`), so a page refresh reopens the tab you were on; an
absent or unknown hash falls back to the first tab.

### Channel Candidates (review & approve)

The admin has a **Channel Candidates** panel that reads `highlights/channel-candidates.json`
(the finder's output — see *Channel candidate finder* above) over `raw.githubusercontent.com`
(public, no auth to VIEW). For each team missing an own channel it shows the finder's **ranked**
candidate channels — avatar, title, subscriber count, verified badge, the **`evidence`** string (why
it ranked there, including likely-fake down-ranks), score, and an **Open on YouTube** link so you can
eyeball the channel before deciding. Human-in-the-loop is the point:

- **Approve** writes the chosen channel into `sources.json` under `teams["<exact team name>"]` via the
  admin's **existing BYO-PAT commit path** (`fetchSources` → set the value → `writeSources` PUT with
  the captured `sha` for optimistic concurrency; commit message `Approve channel: <team> → <id>`). It
  reuses your runtime GitHub PAT from `localStorage` — **no token is baked into the page**; if none is
  set it prompts exactly as the editor does. On the next detector run that team clears its
  missing-channel flag, and playlist discovery resolves the season playlist *within* the approved
  channel (approve is channel-level; playlist-level approval is out of scope).
- **None of these / skip** dismisses a team for the session and **writes nothing**.
- Nothing is auto-approved and nothing is written on load — every write is one explicit Approve click.
  If the candidates file is absent/empty the panel says so and names the `find-channel-candidates.yml`
  workflow to run.

## sources.json schema

```json
{
  "_updated": "YYYY-MM-DD",
  "competitions": {
    "Competition Name": "UCxxxxxxxx"
  },
  "teams": {
    "Exact Team Name": "UCxxxxxxxx"
  },
  "playlists": {
    "Competition Name": {
      "Broadcaster Name": ["PLxxxxxxxx", "PLyyyyyyyy"]
    }
  },
  "teamPlaylists": {
    "Competition Name": {
      "Exact Team Name": "PLxxxxxxxx"
    }
  },
  "teamLists": {
    "Competition Name": [
      { "name": "Team A", "id": 57, "tla": "TLA", "crestUrl": "https://…" }
    ]
  },
  "teamPalettes": {
    "57": { "primary": "#RRGGBB", "secondary": "#RRGGBB" }
  }
}
```

- Competition names must exactly match the keys of `COMPETITION_SLUG_MAP` in `scripts/highlights_common.py` (name → output slug)
- Team names must exactly match football-data.org `team.name` values
- Empty string `""` means "not configured" — the app falls through to the next tier
- `playlists` and `teamPlaylists` are Tier 4 fallbacks; `competitions` and `teams` are Tier 2 / Tier 1
- `playlists` supports multiple playlist IDs per broadcaster (e.g. one per game week); the app queries them all
- `broadcasterChannels` (optional): `{competition: [{label, channelId, requiredTerms, countries}]}`, for a
  broadcaster whose highlights sit only in its general uploads. The matcher reads that channel's uploads
  after the curated `playlists` (still tier 4), requiring both teams, the normal title allowlist and one of
  `requiredTerms` (case-insensitive), so the broadcaster's other competitions stay out. `countries` is
  documentation (the clip's own region decides where it plays). Example: TNT Sports Football's UCL
  highlights, GB/IE only, `requiredTerms: ["Champions League Highlights"]` (its "Champions League Match
  Highlights" playlist holds reactions, not highlights). The weekly source health scan checks these too
  (`kind: broadcaster_channel`). admin.html keeps the key when it saves but doesn't edit it.
- `teamLists` is auto-populated weekly by the `sync-teams.yml` GitHub Action (football-data.org) — **it fully
  rebuilds each competition's list from the API every run, so extra fields added inside a `teamLists` record do
  NOT survive.** Curated per-team data must live outside `teamLists` (see `teamPalettes`).
- `teams` channel IDs are auto-populated weekly by the `sync-channels.yml` GitHub Action (Wikidata)

### `teamPalettes` — curated team/nation brand colors (clobber-safe)

Curated brand colors for the app's team-color theming (a favourite repaints the app's *accent* tokens; the app
computes per-brightness clamping + derived on-colors — the pipeline stores only raw hand-picked hexes).

- **Shape:** a flat top-level map keyed by the **stringified football-data numeric team id** (the same stable id
  used in `teamLists`, standings/fixtures rows, and the tournament caches). Value: `{ "primary": "#RRGGBB",
  "secondary": "#RRGGBB" }` — `primary` required, `secondary` optional (omit when a team has no clear second
  brand color).
- **Why a top-level sibling, not inside `teamLists`:** `sync-teams.yml` reassigns `teamLists[comp]` (and
  `_updated`) wholesale each week but leaves every other top-level key untouched, so a sibling map is
  **clobber-safe** — a pure data edit no sync overwrites. It is hand/admin-curated only.
- **Join / consumption:** the app resolves a favourite team/nation by its FD id → `teamPalettes["<id>"]`. Ids are
  currently consistent across `teamLists` and the generated tournament caches (e.g. Germany 759, Spain 760 in both
  Euro and World Cup), so one entry themes a nation wherever it is favourited; if a future FD id split appears,
  add a second id key pointing at the same palette.
- **Seed coverage (v1):** **Premier League — all 20 clubs**; **LaLiga / Serie A / Bundesliga / Ligue 1 — a
  representative sample (~8–10 clubs each)**; **Euro Cup — all 24 nations**; **World Cup — 36 nations** (the 24
  Euro nations via shared ids + ~23 prominent others). Remaining clubs in the four non-PL leagues and the smaller
  World Cup nations (e.g. Bosnia-Herzegovina, Cape Verde, Congo DR, Curaçao, Haiti, Iraq, Ivory Coast, Jordan,
  New Zealand, Panama, Uzbekistan, Algeria) are **pending** — adding one is a single data-edit line here.
- **Copa América — excluded (v1):** it has no `teamLists` entry and its `tournament-groups/copa-america.json`
  uses API-Sports ids (Argentina 26), not FD ids (Argentina 762), so it can't join by FD id until an
  API-Sports→FD reconciliation map exists. Do **not** add Copa palettes here yet.

## Rights registry

**Purpose.** It records which broadcasters hold **live** or **highlights** rights for each competition,
launch country and season, so the tracked sources can follow rights changes. It also lets the weekly scan
flag sources that are missing or out of date. It is **config**, edited by people. The pipeline only reads it
and never adds a source automatically.

**Layout.** One file per season at `rights/{season}.json`, validated against `rights/rights.schema.json`
(enforced by `scripts/tests/test_rights_registry.py`). It sits at the repo root with the other hand-edited
config (`sources.json`, `team-aliases.json`). Splitting by season mirrors `fixtures/{slug}/{season}.json`.

```json
{
  "season": 2026,
  "notes": "free text",
  "entries": [
    {
      "competition": "bundesliga",          // slug from COMPETITION_SLUG_MAP
      "country": "US",                      // ISO 3166-1 alpha-2 — GB, never UK
      "holder": "USA Sports",               // null = pair still to confirm (no holder guessed)
      "role": "live",                       // live | highlights — a live holder is NOT assumed to post highlights
      "channels": [                         // empty allowed
        {"channel_id": "UC…", "playlist_ids": ["PL…"], "note": "…"}
      ],
      "status": "unverified",               // unverified | approved | rejected
      "valid_from": "2027-01-15",           // optional, inclusive (mid-season changes)
      "valid_until": "2027-05-31",          // optional, inclusive
      "notes": "…", "source_url": "https://…"   // optional
    }
  ]
}
```

**Seasons and date ranges.**
- `resolve_season(competition, on_date)` reuses `highlights_common.season_for_competition`; there is no
  second season rule.
- Leagues, UCL and UEL use the August threshold (`season_utils.current_season`, the same rule as the Dart
  `SeasonDateCalculator.currentSeasonYear()`): 31 July 2027 resolves to 2026, and 1 August 2027 to 2027.
- Tournaments (World Cup, Euro Cup, Copa America) use the edition year from `SUMMER_TOURNAMENT_CYCLE`. They are
  never cut by the August window.
- `active_entries(competition, country, on_date)` reads the governing season's file. It returns the entries
  for that competition and country whose `[valid_from, valid_until]` range contains the date. An entry without
  dates covers its whole season, and outside its range an entry is inactive. `rejected` entries are never
  active. To-confirm placeholders (`holder: null`) are returned too: `holders()` filters them out, and the scan
  reports them as `NO_HOLDER`.
- A missing or unreadable season file returns `[]` with a warning and never fails a run. A malformed entry is
  skipped with a warning.

**Adding things** (registry or config edits only, no code):
- **Season:** add `rights/{year}.json`. Placeholders for unknown pairs (`holder: null`, a "To confirm" note)
  keep the gaps visible.
- **Country:** add it to `countries.json` (the Web Admin's Countries tab: `testing` to work on it, `live` to
  offer it; `LAUNCH_COUNTRIES` is read from that file), then add its entries here.
- **Competition:** use its `COMPETITION_SLUG_MAP` slug in entries. The scan checks every competition in
  `sources.json`. Registry checks run only for competitions that have at least one entry in that season's
  file.
- **Approving a holder's channel:** fill `channels`, then set `status: approved`. The next scan lists its
  recent passing uploads as `proposals[]` and raises `MISSING_SOURCE` until a person adds the source to
  `sources.json`.

## Gap finder

`scripts/gap_finder.py` runs from `.github/workflows/gap-finder.yml` daily at 09:00 UTC (1 h after the PST
quota reset, 30 min after `detect-alias-gaps`) and on `workflow_dispatch` (optional `budget` input). It **proposes only**: it
never edits `sources.json`, `team-aliases.json`, the rights registry or the highlights cache, and commits only
`reports/gap-finder/latest.json` (`[skip ci]`).

- **Targets:** for each live/testing country (`countries.json`) and competition below 100% in
  `reports/country-coverage.json`, the finished matches with no clip that plays there (same logic as
  `country_coverage.py`).
- **Sources:** the matcher's own, per match: club playlists, the competition channel's uploads, broadcaster
  playlists and `broadcasterChannels` uploads, both clubs' channel uploads. `playlistItems.list` pages are
  shared across matches; uploads stop paging before the oldest match. Never-scanned / least recently scanned
  sources first, then the ones serving most matches.
- **Near-miss classes:** `alias` (one team matches; the other's spelling is a word of its name, its TLA or a
  close spelling, widened by a similar neighbour or a leading article: "cabo verde", "au mans"; a single word
  another tracked team has is refused), `title_rule` (both teams match, the title reads as highlights - an
  allowlist word or a scoreline - but the source's gate refuses it), `date_window` (added after the
  source's window), `matchable` (would match: `pending` if it plays in the country, else region-blocked).
  `videos.list` gives each near-miss's region, so a proposal counts a match as recovered only where its clip
  plays; clips under 55 s, over the competition's maximum or portrait are dropped.
- **Probes:** up to 6 clubs without a channel per run, 3 `@handle` guesses each (`channels.list`, 1 unit), at
  most 24 units; a channel whose title names the club gets its first 2 uploads pages scanned. A club is
  probed again after 30 days (`probes` in the report).
- **Budget:** `--budget` (default 150 units, `GAP_BUDGET` env), and the shared tracker's limits for job
  `gap-finder` (`quota-config.json`; never the fetch reserve). Its units are committed by the workflow's
  Record YouTube quota step. Out of budget = `partial: true`
  + `stop_reason` (`scan_budget`, `daily_quota`, `youtube_403`, `no_api_key`).
- **Carry-forward:** near-misses from earlier runs whose source wasn't scanned this run are re-classified under
  today's rules for 21 days, so proposals stay put while the budget rotates through sources (and vanish
  once the fix is in: the clip then matches, or is cached).

**`reports/gap-finder/latest.json`:** `generated_at`, `countries`, `budget`, `units_used`, `partial`,
`stop_reason`, `targets` (uncovered matches), `proposals[]` (`id`, `kind` alias / channel / title_rule /
date_window, `summary`, `hint`, kind fields - `team` + `alias` + `current_tokens`; `team` + `channel_id` +
`channel_title` + `handle` + `subscribers`; `rule`; `playlist_id` + `window_days` + `max_days_late` -,
`matches[]` with `uncovered` and `recovers` countries, `recovers` per country, `recovers_total`, `evidence[]`
with `video_id`, `title`, `published`, `source`, `region`), `gaps[]` per competition and country
(`uncovered`, `recoverable`, `pending`, `region_blocked`, `no_candidate`, `not_scanned`), `channels_found`,
`sources_scanned` (playlist → last day), `unreachable`, `probes`, `near_misses` (the carry-forward state).

**Decisions:** proposal ids are stable (`alias:<team>:<alias>`, `channel:<team>:<channelId>`,
`title:blocked:<term>`, `title:allowlist:<word or playlist>`, `title:required:<comp>:<source>`,
`window:<playlist>`). `gap-rejections.json` (`{id: {rejected_at, summary}}`) and `alias-rejections.json` are
never proposed again.

## Source health scan

`scripts/source_health_scan.py` runs from `.github/workflows/source-health-scan.yml`, on Mondays at 09:00 UTC
(after YouTube's quota reset at midnight Pacific time) and on `workflow_dispatch` (optional `budget` input).
- It is **read-only** towards `sources.json`, the highlights cache, fixtures and the registry. The workflow
  commits only `reports/source-health/` (`[skip ci]`, as `github-actions[bot]`) and never runs fetch or
  backfill.
- YouTube calls are `playlistItems.list` (first page, up to 50 items) and `videos.list` only. It never calls
  `search.list`, `playlists.list`, `channels.list` or API-Sports. A channel is read through its uploads
  playlist (UC→UU).

**What it checks**, per competition in `sources.json`, for its current season:

| Flag | Where | Meaning |
|---|---|---|
| `EMPTY` | source | First page has no items |
| `STALE` | source | No upload in `--stale-days` (default 14). Suppressed (`stale_suppressed`) when the competition had no finished fixtures in that window (breaks, off-season), when there is no fixture data, or for a long non-uploads playlist whose first page isn't newest-first |
| `UNREACHABLE` | source | The API answered with an error (e.g. 404: playlist gone) |
| `TITLE_DRIFT` | source | ≥3 recent uploads (last 14 days) but none passes the matcher's current, source-scoped title gate. Up to 5 `drift_samples` with the failing reason |
| `LOW_COVERAGE` | coverage | Finished fixtures in the last 14 days (outside the post-full-time grace window) with a cached highlight, below `--coverage-min-ratio` (default 0.8) |
| `MISSING_SOURCE` | registry | An `approved` registry channel or playlist that is not configured for the competition |
| `OUTDATED_SOURCE` | registry | A configured source linked by ID to a registry holder (this or last season) that no currently active entry lists |
| `UNVERIFIED` | registry | Active entries in a launch country are still `unverified` |
| `NO_HOLDER` | registry | A launch country with no active entry that names a holder |

The title gate is the same one the matcher uses, scoped by source. The competition channel gets
`is_highlight_title` plus `COMP_CHANNEL_TITLE_TERMS`, `COMP_CHANNEL_REQUIRED_TERMS` and the LaLiga tier-2
gate. Broadcaster and team playlists are curated, so they get the blocklist only. Club channels get the full
allowlist plus `COMP_EXCLUSION_KEYWORDS`. The youth/reserve filter applies to every source.

**Region.** Up to 10 recent passing items per source go to `videos.list` through `fetch_video_details`, in
batches of 50. For each launch country the scan counts how many are playable, using the matcher's rules: a
missing restriction means everywhere, and `allowed: []` means nowhere. It also counts how many are embeddable
and how many exceed `max_video_duration(comp)`. The results reflect the uploader's settings at scan time, so
read them with `generated_at`.

**Quota.**
- The scan has its own budget (`SCAN_BUDGET_UNITS = 500`, `--budget`). It also stops before the shared
  tracker refuses a call (job `source-health-scan` in `quota-config.json`, the daily limit, the fetch reserve).
- Both limits are checked **before** every call. When either is too low, the scan stops, sets `partial: true`
  and lists everything not checked in `skipped[]`.
- A full worst-case pass (every configured source returns a full first page, plus all the `videos.list`
  region batches) measured **283 units** with the current config: 232 first pages and 51 batches. The 500
  default leaves room for new sources and proposal fetches. `test_full_pass_with_full_pages_completes_under_default_budget`
  checks the pass finishes with `partial: false` and at least 100 units to spare.
- Units are recorded in `quota_used` and in the shared tracker under job `source-health-scan`; the
  workflow's Record YouTube quota step commits them to `highlights/quota-tracker.json`.
- Without `YOUTUBE_API_KEY`, every source is skipped (`partial: true`). Coverage and registry findings are
  still written.

**Report** (`schema_version: 1`) is written to `reports/source-health/{report_season}/latest.json`, with a
dated copy at `{YYYY-MM-DD}.json`; the last 8 dated copies are kept. `report_season` is the club season. Each
competition also carries its own `season`, which is the edition year for tournaments.

```json
{
  "schema_version": 1,
  "generated_at": "2026-11-23T09:00:12Z",
  "report_season": 2026,
  "launch_countries": ["US", "GB", "CA", "IE", "ES"],
  "partial": false, "stop_reason": null,          // scan_budget | daily_quota | youtube_403
  "quota_used": 241, "quota_budget": 500,
  "settings": {"stale_days": 14, "recent_days": 14, "coverage_min_ratio": 0.8, …},
  "summary": {"EMPTY": 16, "STALE": 0, …, "NO_HOLDER": 3, "proposals": 0},
  "skipped": [{"competition": "…", "source": "…", "playlist_id": "…", "reason": "scan_budget"}],
  "competitions": {
    "Bundesliga": {
      "slug": "bundesliga", "season": 2026,
      "fixtures_finished_in_stale_window": 15,
      "sources": [{
        "kind": "competition_channel|broadcaster_playlist|team_playlist|team_channel",
        "tier": 2, "label": "Bundesliga", "playlist_id": "UU…", "channel_id": "UC…",
        "checked": true, "http_status": 200, "item_count": 50, "has_more": true,
        "newest_upload": "2026-11-22", "recent_uploads": 31, "recent_passing": 9,
        "flags": [], "stale_suppressed": "…", "drift_samples": [{"title": "…", "reason": "…"}],
        "region": {"checked": 9, "not_checked": 0, "embeddable": 9, "over_max_duration": 0,
                   "playable": {"US": 9, "GB": 9, "CA": 9, "IE": 9, "ES": 9}}
      }],
      "coverage": {"window_days": 14, "fixtures_known": true, "finished": 15, "awaiting": 0,
                   "eligible": 15, "with_highlight": 14, "ratio": 0.933, "min_ratio": 0.8,
                   "flags": [], "missing_match_ids": [565860]},
      "region": {"US": {"checked": 40, "playable": 38, "playable_and_embeddable": 37}, …},
      "registry_findings": [{"flag": "UNVERIFIED", "country": "US",
                             "holders": [{"holder": "USA Sports", "role": "live"}]},
                            {"flag": "NO_HOLDER", "country": "IE", "note": "To confirm: …"}],
      "proposals": [{"source_id": "PL…", "holder": "…", "role": "highlights", "country": "GB",
                     "recent_passing": 4, "samples": [{"video_id": "…", "title": "…", "published": "…"}]}]
    }
  }
}
```

## Highlights Cache

The highlights pipeline has **two operating modes** for football-data.org competitions plus a separate Copa America backfill path:

| Mode | Script | Trigger | Fixture source | Budget |
|---|---|---|---|---|
| **Incremental** | `fetch_highlights.py` | Every 5 min via external scheduler (cron-job.org → `workflow_dispatch`; GitHub's own `schedule:` cron was removed as unreliable) | football-data.org | 8,000 YouTube units/day |
| **Backfill** | `backfill_highlights.py` | Manual only (`workflow_dispatch`) | football-data.org | 4,000 YouTube units/day (`quota-config.json`) |
| **Copa America backfill** | `backfill_copa_america.py` | Manual only (`workflow_dispatch`) | API-Sports free tier | 4,000 YouTube units/day (`quota-config.json`) |

### Round backoff (incremental run)

The incremental run is dispatched every 5 minutes via cron-job.org `workflow_dispatch` (no GitHub cron). Complete rounds (every match has a clip) are
skipped with no API calls, as before. An **incomplete** round (gameweek / matchday / knockout stem) is re-searched
by the age of its most recent FINISHED match, measured from that match's own kickoff + 120 min (estimated full
time), never from a season date window:

| Newest finished match | Checked |
|---|---|
| under 24 h | every run |
| 24 h to 72 h | at most once per 60 min |
| 72 h to 7 d | at most once per 6 h |
| 7 d to 14 d | at most once per 24 h |
| 14 d or older | never by the incremental run: logged "left to backfill", handled only by `backfill_highlights.py` |

- Boundaries belong to the older tier (exactly 24 h is hourly, exactly 14 d is backfill).
- A newly finished match (a rescheduled one included) makes its round young again. Postponed or cancelled records
  are ignored when ageing a round. A round where a guard just removed a cached clip is checked at once, unless it
  is past 14 days.
- Due rounds are processed **newest finished first**, so if the daily cap is hit mid-run the freshest matches
  were already searched.
- Tiers live in `HIGHLIGHTS_BACKOFF` (`scripts/highlights_common.py`). A `COMPETITION_CONFIG` entry can override
  them with `"highlights_backoff"`. A new competition inherits the defaults, with no code change.
- **`highlights/poll-state.json`** records `{"rounds": {"{competition}/{season}/{stem}": {"last_checked",
  "clips"}}}`. It is written by the run and committed in the same `[skip ci]` cache commit, by
  `github-actions[bot]`. Every-run rounds only rewrite their entry when their clip count changes, so a quiet run
  leaves the file unchanged and the commit gate still skips timestamp-only commits. A missing or unreadable file
  means every round counts as never checked (fail open).
- Each run logs one line: `Round backoff: N round(s) checked, M skipped by tier (1h: a, 6h: b, 24h: c), K left to
  backfill; X unit(s) spent this run, Y left today`.

Every YouTube script, the Copa America backfill included, records its units in the shared tracker
`highlights/quota-tracker.json` (see [Quota budget](#quota-budget)). API-Sports calls are tracked separately
in `highlights/apisports-quota-tracker.json`, unchanged.

#### Fixture provider architecture

`scripts/fixture_providers.py` implements a pluggable provider layer:

- **`FootballDataProvider`** — wraps football-data.org fetch + normalize logic.  Used by both the incremental and main-backfill scripts for all competitions in `COMPETITION_CODE_MAP`.
- **`ApiSportsProvider`** — fetches from the [API-Sports](https://www.api-sports.io/) free tier (100 req/day).  Used only by `backfill_copa_america.py`.
- **`APISPORTS_COMPETITIONS`** — config-driven registry.  Adding a new API-Sports competition is a one-entry change with no code modification needed.

> **API-Sports free-tier constraint:** seasons 2022–2024 only.  Querying season 2025+ returns a paywall error.  The free tier is a **historical backfill source only** — it cannot cover the current season.  Live coverage requires a paid plan.  Canonical league IDs are pinned in the config (Copa America = id 9) to avoid accidentally selecting women's or youth variants.

#### Copa America 2024

Copa America is intentionally **not** in `COMPETITION_CODE_MAP`, so the scheduled 30-minute fetch Action never touches it.  To populate Copa America data, trigger the dedicated Action manually:

**Actions tab → Backfill Copa America highlights → Run workflow**

The workflow (`backfill-copa-america.yml`) uses `permissions: contents: write` and `persist-credentials: true` — the same push mechanism as the other backfill workflows — so the commit and push happen automatically inside CI.  No manual `git push` is needed.

This fetches all 32 Copa America 2024 fixtures from API-Sports and searches YouTube for highlights using the same tier-waterfall logic as the main backfill.  Fixture data is written to `highlights/copa-america/matchday-{1,2,3}.json`, `quarter-final.json`, `semi-final.json`, `third-place.json`, and `final.json`.

**Required secrets** (Settings → Secrets and variables → Actions):
- `APISPORTS_API_KEY` — API-Sports API key (free tier, 100 req/day)
- `YOUTUBE_API_KEY` — YouTube Data API v3 key (shared with the other workflows)

The workflow is **manual-only** (`workflow_dispatch`).  It has no `schedule:` trigger and is never invoked by the 5-minute incremental run.  This is intentional — running it on a schedule would burn API-Sports free-tier quota and violate the standing rule that the scheduled job is API-Sports-free.

### First-time setup

Before the incremental job can cover the full season, trigger the backfill once manually from the **Actions** tab → **Backfill highlights cache** → **Run workflow**. It will fetch all finished fixtures for the current season. If the daily cap is hit, re-trigger the next day — it resumes exactly where it stopped.

The incremental job runs automatically every ~5 minutes (cron-job.org dispatch) and keeps new results flowing once the backfill is complete.

### Directory structure

```
highlights/
  premier-league/
    gameweek-36.json
    gameweek-37.json
  laliga/
    gameweek-36.json
  serie-a/
  bundesliga/
  ligue-1/
  ucl/
    matchday-8.json   ← UCL and UEL use "matchday" not "gameweek"
  uel/
    matchday-12.json
```

### Gameweek file schema

```json
{
  "competition": "Premier League",
  "gameweek": 36,
  "generated_at": "2026-05-07T03:00:00Z",
  "matches": [
    {
      "match_id": 12345,
      "home_team": "Arsenal FC",
      "away_team": "Chelsea FC",
      "date": "2026-05-04",
      "videos": [
        {
          "video_id": "dQw4w9WgXcQ",
          "title": "Arsenal vs Chelsea | Highlights",
          "published_at": "2026-05-04",
          "tier_used": 2,
          "region": {"blocked": ["US"]}
        }
      ]
    }
  ]
}
```

- `video_id` only — never a full URL; reconstruct as `https://www.youtube.com/watch?v={video_id}`
- `tier_used` indicates which tier produced the video (1, 2, or 4)
- `region` is where the clip plays, from YouTube's `contentDetails.regionRestriction`: `{}` = everywhere,
  `{"allowed": [...]}` = only those countries (`[]` = nowhere, also used for a deleted or private video),
  `{"blocked": [...]}` = everywhere except those. Absent = not checked yet. New matches get it from the
  matcher's existing `videos.list` call (no extra quota); `scripts/video_regions.py` fills it in for cached
  videos at up to 10 units (500 videos) per fetch run, newest season first. The app uses it to pick a clip
  that plays in the viewer's country. It records availability when checked; uploaders can change it later.
- `generated_at` is always UTC; updated on every write

### Countries (which countries the app offers)

`countries.json` (repo root) lists the countries for country-aware highlights with a status:
**live** = offered in the app's Highlights country list; **testing** = worked on (sources, the alternatives
pass) but not offered yet; **hidden** = measured only. Live + testing must equal `LAUNCH_COUNTRIES`
(`test_country_coverage.py`). Live since 2026-12-22: US, GB, IE, CA, ES, FR; the rest are hidden.

`scripts/country_coverage.py` runs at the end of every fetch run (local files only, no API calls) and writes
`reports/country-coverage/{season}.json`: for each competition's latest season, how many matches with highlights have
at least one clip playable in each listed country (from the per-video `region`). It writes only when the
numbers change. The admin's **Countries** tab shows that table next to each country's status and its
rights-registry entries (approved / total), and saves status changes to `countries.json`.

### Alternatives pass (clips that play outside the US)

The tier order stops at the first source with a clip, and a covered match is never searched again. For
Serie A, Ligue 1 and LaLiga that first clip is often a US broadcaster's (CBS Sports Golazo, beIN Sports US,
ESPN US) that only plays in the US and its territories, while the competition and club channels publish
clips that play almost everywhere. `scripts/highlight_alternatives.py` runs at the end of each fetch run:

- **Which matches:** current-season domestic league and Champions League matches (`ALT_COMPS`; UCL fixtures
  from `tournament-groups/ucl.json`) whose clips leave some `LAUNCH_COUNTRIES` country uncovered (a clip
  without `region` counts as playable). UCL's GB/IE clips come from TNT Sports Football (`broadcasterChannels`).
  The summer tournaments have no non-US source, so they stay out of scope.
- **How:** `resolve_videos_for_fixture(..., accept=...)` keeps only new clips that play in a still-uncovered
  country; a tier whose clips are all refused counts as empty. Broadcaster playlists are searched too: a
  US-only clip is refused for a match missing GB/IE/ES but taken for one missing the US (e.g. a LaLiga
  channel clip that blocks the US, Canada and Spain). `skip_broadcasters` stays available but unused.
  Found clips are appended, so the existing first clip stays and the app opens whichever plays where the
  viewer is.
- **When:** recent matches (within 7 days) are re-checked 2, 4, 8, 16, 32 and 64 hours after the previous
  check; older matches get one catch-up check, newest first, within 20 units per run and only while the
  day's `units_used` is below 5,000. Each match records `alternatives: {"checks": n, "last": ISO}`.
- **Last season too:** the catch-up also covers the previous season (`ALT_PAST_SEASONS = 1`), after the current
  one, except the Champions League (`ALT_CURRENT_SEASON_ONLY`): its only non-US source, TNT's uploads, can't be
  reached a season back (32 UCL 2025 matches checked on 2026-11-23, none gained a clip). Matches the fixture data doesn't list (the UCL 2025 archive holds only knockouts) are searched with a
  fixture built from the cached record (team names, date, matchday from the file name). Older matches cost
  more, about 10-20 units each, because uploads are paged further back, and early-season ones can miss
  when `MAX_YT_PAGES` doesn't reach their date. Measured 2026-11-22: 6 late-season matches, all fully
  covered, for 60 units; an August Ligue 1 match found nothing within 20 units.
- **Measured** on 2026-11-22 (a capped run on a copy of the cache): 18 matches checked for 80 units,
  11 of them then played in all five launch countries.

### Tier priority order

The script tries sources in this order and stops at the **first tier that yields at least one accepted video** for the fixture:

| Priority | Tier | Source |
|---|---|---|
| 1st | 1c | `teamPlaylists[competition][home_team]` — competition-scoped team playlist |
| 2nd | 1d | `teamPlaylists[competition][away_team]` — competition-scoped team playlist |
| 3rd | 2  | `competitions[competition]` channel → uploads playlist (`UC→UU`) |
| 4th | 4  | `playlists[competition]` — all broadcaster playlist IDs (flattened) |
| 5th | 1a | `teams[home_team]` channel → uploads playlist (requires competition keyword in title) |
| 6th | 1b | `teams[away_team]` channel → uploads playlist (requires competition keyword in title) |

A video is accepted when **all** of the following are true:
- `publishedAt` is within 3 days of the fixture date (club channels in the Champions and Europa League: 5 days; curated playlists: 7)
- If the source is a club channel uploads playlist (Tiers 1a/1b): the title contains a competition keyword
- The title matches **at least one candidate token** for the home team **or** (for tier 2/4) **both** the home and away team.  Candidates are derived from the FD `{name, shortName, tla}` triplet with NFKD diacritic normalisation (e.g. `"Barça"` → `"barca"`) and the title is normalised the same way before comparison.  TLAs shorter than 4 characters are excluded from the auto-derived set.  `TEAM_TITLE_ALIASES` provides explicit override tokens for teams whose YouTube title form cannot be derived from the FD fields (e.g. `"LOSC"` for Lille OSC, `"Stade Rennais"` for Stade Rennais FC 1901).
- The title passes the multilingual highlight title filter (see [Title filter](#title-filter) below)

### Title filter

All tiers pass through `is_highlight_title()` in `highlights_common.py`. The function checks a **blocklist first** — if any term matches, the video is rejected immediately, regardless of allowlist matches. Only videos that survive the blocklist and contain at least one allowlist term are accepted.

#### Evaluation order

1. **Blocklist checked first — always wins.** A blocked video can never be saved by an allowlist match.
2. **Allowlist checked second.** At least one term must match for the video to be accepted.

#### Languages covered

English, Spanish, French, German, Italian, Portuguese, Arabic, Czech, Slovak, Dutch, Turkish, Japanese, Korean.

#### Blocklist (reject if any term matches)

| Language | Terms |
|---|---|
| English | `press conference`, `presser`, `interview`, `reaction`, `training`, `preview`, `analysis`, `tactical`, `watch along`, `live stream`, … |
| Spanish | `rueda de prensa`, `entrevista`, `previo`, `análisis`, `reacción` |
| French | `conférence de presse`, `avant-match`, `après-match`, `analyse`, `réaction`, `entraînement` |
| German | `pressekonferenz`, `vorschau`, `reaktion`, `training einheit` |
| Italian | `conferenza stampa`, `intervista`, `anteprima`, `analisi`, `reazione`, `allenamento` |
| Portuguese | `coletiva de imprensa`, `pré-jogo`, `pós-jogo`, `análise`, `treino` |
| Arabic | `مؤتمر صحفي`, `مقابلة`, `تحليل`, `تدريب`, `معاينة` |
| Dutch | `persconferentie`, `vooruitblik` |
| Turkish | `basın toplantısı`, `röportaj`, `önizleme`, `analiz`, `antrenman` |

> Shared terms: `interview` / `entrevista` (Spanish + Portuguese), `analyse` (French / German / Dutch), `training` (English / Dutch) are listed once and cover all relevant languages.

#### Allowlist (at least one term must match)

| Language | Terms |
|---|---|
| English | `highlight`, `highlights`, `extended highlights`, `match highlights`, `full match`, `goals` |
| French | `résumé`, `buts` |
| Spanish | `resumen`, `goles`, `mejores momentos` |
| German | `zusammenfassung`, `tore`, `spielzusammenfassung` |
| Italian | `sintesi`, `gol` |
| Portuguese | `melhores momentos`, `gols`, `resumo` |
| Arabic | `ملخص`, `أهداف` |
| Czech | `sestřih` |
| Slovak | `zostrih` |
| Dutch | `samenvatting`, `doelpunten` |
| Turkish | `özet`, `goller`, `maç özeti` |
| Japanese | `ハイライト`, `ゴール` |
| Korean | `하이라이트`, `골` |

> `"gol"` is a substring — it intentionally matches `goles`, `gols`, `goal`, and `goals`.

#### Edge case: `"Match Highlights Preview"`

The word `"preview"` is in the blocklist, `"highlights"` is in the allowlist. Because the **blocklist is checked first**, this title is **rejected**. The filter never reaches the allowlist if any blocklist term matched.

#### LaLiga competition-channel strict gate (tier 2 only)

Videos from the **LaLiga official channel** (tier 2 — both per-matchday playlists and the uploads feed) are subject to a second, stricter filter beyond `is_highlight_title()`.  `is_laliga_highlight_title()` requires the title to contain **`HIGHLIGHTS LALIGA`** (case-insensitive, whitespace-normalised).

**Why this exists:** The LaLiga channel publishes two types of highlight content:
- `VILLARREAL CF 5 - 1 ATLÉTICO DE MADRID | HIGHLIGHTS LALIGA EA SPORTS` ✅ accepted
- `FC BARCELONA 2 - 1 GIRONA FC | RESUMEN LALIGA EA SPORTS` ❌ rejected

`RESUMEN` passes the global Spanish allowlist (it means "highlights") but the LaLiga channel's RESUMEN format produces shorter, vertically-cropped social edits rather than full broadcast highlight packages.  Adding `resumen` to the global blocklist would break legitimate Spanish-language videos from team channels and broadcasters — so the gate is scoped to the source, not the language.

**Scope is by source, not by competition:**
- Tier 2 (LaLiga competition channel): `is_laliga_highlight_title()` required in addition to `is_highlight_title()`
- Tier 1 (team channels / team playlists): unchanged — `is_highlight_title()` only
- Tier 4 (broadcaster playlists): unchanged — `is_highlight_title()` only

**Durability:** The `HIGHLIGHTS LALIGA` marker is sponsor-agnostic.  The EA SPORTS suffix may change between seasons; the check deliberately omits it.

### False-positive cleanup

If a filter update causes previously accepted videos to become false positives, run the script locally:
`python scripts/clean_highlights.py`, then commit the changed `highlights/` files with `[skip ci]`. (Its
`clean-highlights.yml` workflow was retired on 2026-06-07.)

The script (`scripts/clean_highlights.py`) applies the **source-scoped LaLiga gate**:
1. Iterates all LaLiga `gameweek-*.json` files
2. For each video whose `tier_used == 2` (LaLiga competition channel): removes it if the title does not contain `HIGHLIGHTS LALIGA`
3. Videos with `tier_used == 1` or `tier_used == 4` are **never removed** by this pass, regardless of title
4. Prints a per-gameweek audit log — removed video IDs + titles, non-LaLiga-channel count, fixtures that became empty
5. Regenerates `highlights/summary.json`

Safe to re-run at any time. Fixtures that lose all videos stay in the JSON as empty `videos: []` — the app shows them as "Highlight not available yet".

### Wrong-fixture video cleanup (retired)

`scripts/clean_wrong_fixture_videos.py` and its `clean-wrong-fixture-videos.yml` workflow were a one-time
fix for videos stored against the wrong fixture (a "Rennais vs Nantes" recap on "PSG vs Nantes"). Both were
removed on 2026-06-07 (`dabf228`): the live pipeline (`search_playlist()`) requires both team names for tier 2
and tier 4 sources, so the historical data was cleaned once and new data can't get that way.

### Team name matching and diacritic normalisation

`team_tokens()` in `highlights_common.py` resolves the candidate set for each team in two steps:

1. **Override path** (`TEAM_TITLE_ALIASES`): explicit token list for every known team across all five competitions.  An entry **replaces** the auto-derived set entirely and is the expected path for all current teams.  96 teams are mapped — see `highlights_common.py` for the full dict.
   - Cape Verde Islands also matches `"Cabo Verde"`, FIFA's official name in its World Cup 2026 highlight titles (2026-12-04).

2. **Auto-derivation fallback** (`_auto_tokens()`): for teams with **no entry** (newly promoted / relegated clubs).  Derives candidates from the FD `{name, shortName, tla}` triplet plus progressively stripped variants:
   - Strip `"1. FC/FSV"` numeric prefix
   - Strip trailing year numbers (`1909`, `1846`, `05` …)
   - Strip trailing org suffixes (`FC`, `AFC`, `SC`, `SV`, `Calcio`, `Balompié` …)
   - Strip trailing geographic qualifiers (`de Madrid`, `de Vigo`, `de Fútbol` …)

   Examples: `"Leicester City FC"` → `["leicester city fc", "leicester city"]`; `"Bologna FC 1909"` → `["bologna fc 1909", "bologna fc", "bologna"]`; `"Rayo Vallecano de Madrid"` → `["rayo vallecano de madrid", "rayo", "rayo vallecano"]`.

Both paths normalise through `_normalize()` (NFKD + drop combining marks + casefold), and the video title is normalised the same way before comparison.

**Hard collision guards** baked into the alias entries:
- `"FC Barcelona"` maps to `["FC Barcelona", "Barça", "Barca"]` — NOT bare `"Barcelona"`, which is a substring of `"RCD Espanyol de Barcelona"`
- `"Real Madrid CF"` maps to `["Real Madrid CF", "Real Madrid"]` — NOT bare `"Madrid"`, shared with Atlético and Rayo
- `"Paris FC"` maps only to `["Paris FC"]` — bare `"Paris"` would absorb PSG videos in the broad uploads tier

**Adding/updating entries:** use the exact FD `team.name` value (same string as `home_team`/`away_team` in the JSON files).  Newly promoted teams that are not yet in the map are handled automatically by `_auto_tokens()` — only add an explicit entry if the auto-derivation produces tokens that don't appear in actual broadcast titles.

**Diagnostics:** `python scripts/debug_match.py` tests the matcher over all cached Ligue 1 data with zero YouTube API calls.  Shows per-fixture root-cause analysis and a regression summary.

### Matching diagnostics (`REFOOT_DEBUG_MATCHING`)

When a fixture repeatedly shows "No highlights" and the root cause is unclear, enable the matching debugger:

```bash
# Via environment variable (works with any runner):
REFOOT_DEBUG_MATCHING=1 python scripts/fetch_highlights.py

# Via CLI flag:
python scripts/fetch_highlights.py --debug-matching
```

**What it emits** (only for fixtures that end up with no highlights):

```
=== DEBUG MATCH FAILURE  LaLiga / gameweek-14 / 2025-11-30
  fixture: 'RC Celta de Vigo'  vs  'RCD Espanyol de Barcelona'
  accent-probe home: 'RC Celta de Vigo'  →  'rc celta de vigo'  (no diacritic change)
  accent-probe away: 'RCD Espanyol de Barcelona'  →  'rcd espanyol de barcelona'  (no diacritic change)
  home tokens: ['celta', 'celta de vigo', 'celta vigo', 'rc celta', 'rc celta de vigo']
  away tokens: ['espanyol', 'espanyol de barcelona', 'rcd espanyol', 'rcd espanyol de barcelona']
  [Tier 2 / PLxxx] — 5 candidate(s)
    [abc123]  cross-match-guard:away-missing (need one of ['espanyol', ...])
      title: 'CELTA 2-1 GETAFE | RESUMEN LALIGA EA SPORTS'
      norm:  'celta 2-1 getafe | resumen laliga ea sports'
    [def456]  too-short:63s
      title: 'CELTA vs ESPANYOL | #Shorts'
===
```

**Rejection reasons:**

| Code | Meaning |
|---|---|
| `outside-date-window (YYYY-MM-DD)` | Video published outside the source's window (3, 5 or 7 days) |
| `no-comp-keyword` | Tier 1c/1d competition filter: no competition keyword in title |
| `cross-match-guard:home-missing` | `requires_both_teams=True` but home team tokens absent |
| `cross-match-guard:away-missing` | `requires_both_teams=True` but away team tokens absent |
| `no-token-overlap` | Tier 1a/1b: neither team found in title |
| `title-filter:blocked:<term>` | Global blocklist matched first (e.g. `'press conference'`) |
| `title-filter:no-allowlist-match` | No allowlist term found after hashtag strip |
| `title-filter:missing-required-term` | Tier 2 only: title lacks every `COMP_CHANNEL_REQUIRED_TERMS` term for this competition |
| `laliga-gate:no-highlights-laliga` | Passed all other filters but title lacks `HIGHLIGHTS LALIGA` (tier 2 only) |
| `too-short:<N>s` | Quality filter: clip shorter than 120 s |
| `too-long:<N>s` | Quality filter: longer than `max_video_duration(comp)` (default 1800 s) |
| `portrait-video` | Quality filter: vertical/portrait aspect ratio |
| `playable-nowhere` | Region: empty `regionRestriction.allowed` list - plays in no country |

**Accent probe:** The `accent-probe` lines show what `_normalize()` does to each team name.  This pinpoints diacritic bugs:
- `'Deportivo Alavés'` → `'deportivo alaves'` (ÿ/é/á stripped by NFKD combining-mark removal)
- `'Köln'` → `'koln'` (ö = o + combining umlaut, stripped)
- `'FC København'` → `'fc københavn'` (ø has no NFKD decomposition — survives as-is)

When a team whose name contains ø or ß doesn't match broadcast titles that use the ASCII transliteration, the fix is a `TEAM_TITLE_ALIASES` entry, not a change to `_normalize()`.

**Properties:**
- **Quota-neutral**: reuses already-fetched playlist items in memory; makes zero new YouTube API calls.
- **Output-only gate**: no accept/reject thresholds, token sets, or quota tracking are modified.
- **Normal runs unaffected**: without the flag, behavior is byte-identical to before.

### Smart-skip logic

Before making any YouTube API calls for a gameweek, the script loads the existing JSON file. If every fixture from the current run already has at least one video in its `videos` array, the entire gameweek is skipped with:

```
INFO: gameweek {N} for {competition} is complete, skipping
```

This makes repeated runs idempotent — no YouTube quota is consumed for complete gameweeks.

### Missing match alerts

After processing all fixtures in a gameweek, any match with zero videos produces a visible warning in the Action log:

```
WARNING: No highlights found — {competition} GW{N}: {home} vs {away} ({date})
```

### Merge behaviour

Files are **never overwritten** — new runs always merge:
- If a `match_id` is new: the full match object is appended
- If a `match_id` already exists: only new `video_id`s are appended, no duplicates
- If nothing changed: no file is written and no git commit is made

Writes are atomic (temp file + rename) to avoid corrupted JSON if the Action is interrupted.

### Concurrent-run push resilience

The `Commit and push if changed` step is self-healing against concurrent runs. If
another run pushes a competing data commit while this one is committing, a plain
`git pull --rebase` would conflict on the regenerated JSON and fail the run. The step
instead retries pull-rebase-push up to 5 times, re-pulling fresh each attempt and, on
conflict, preferring this run's freshly generated data (`-X theirs`) — regenerated
files are deterministic outputs, so last-write-wins is acceptable. It never
force-pushes and keeps `[skip ci]` on the commit. Together with the `concurrency:`
guard (`youtube-quota`, shared with the backfill), overlapping runs serialize and recover instead of going red.

### Quota budget

The fetch uses `playlistItems.list` (**1 unit per page**) plus `videos.list` (1 unit per 50 clips) for the
quality and region checks. `search.list` (100 units/call) is used **only** by the manual, propose-only
candidate finder (`find_channel_candidates.py`, at most 50 searches a run). No other job calls it.

| Scenario | Units |
|---|---|
| Typical incremental run (7 competitions × 10 matches × 2 pages average) | ~140 units |
| Worst case per run (all tiers tried, 10 pages each) | ~700 units |
| Complete gameweeks skipped | 0 units |

**Page savings** (`search_playlist`), neither of which changes which videos match:
- **Uploads early stop:** channel uploads playlists (`UU…`) list newest first, so paging stops once a page
  reaches videos more than a day (`UPLOADS_EARLY_STOP_MARGIN`) older than the fixture. Curated `PL…`
  playlists can be in any order and still page up to `MAX_YT_PAGES`. Before this, an unmatched fixture
  read both club uploads feeds to 10 pages on every run: 22 units per Premier League fixture every
  5 minutes, roughly 80% of the 8,000 cap on 2026-11-21.
- **Per-run page cache:** `fetch_highlights.py` and `backfill_highlights.py` pass one `page_cache` dict per
  run, so a page that several fixtures need (competition channel, matchday and broadcaster playlists) is
  fetched once.

YouTube Data API free quota: **10,000 units/day**. The day is YouTube's: it resets at **midnight US Pacific
time** (07:00 UTC in summer, 08:00 UTC in winter), and `QuotaTracker` uses the same day
(`youtube_quota_day()`, `day_basis: "America/Los_Angeles"` in the tracker file). Until 2026-11 the tracker
reset at UTC midnight, 7-8 hours early, so the fetch could spend up to twice its cap in one YouTube day and
then hit 403 on every run until the real reset.

#### One shared tracker (`scripts/youtube_quota.py`)

Every YouTube-spending script imports `youtube_quota.QuotaTracker(job=QUOTA_JOB)`. The job key is the
workflow name. Every request is checked first and recorded after it:

- `check(method)`, **before** the call, raises `QuotaCapReached` if the call would break any of these:
  - the job's budget;
  - the daily limit;
  - for any job but fetch, the **fetch reserve**: the part of `fetch_reserve` fetch hasn't spent today
    stays free, so others may take the day to at most `daily_limit - (fetch_reserve - fetch's units)`.
- `increment(method=...)`, **after** the call, records the units under the Pacific day, job and method. It
  raises `QuotaCapReached` when the job has nothing left, so the caller stops as it always has.
- Costs per call: `playlistItems.list`, `videos.list`, `channels.list` and `playlists.list` cost 1 unit;
  `search.list` costs 100 (`find_channel_candidates.py` only, with its cap unchanged).
- A job missing from `quota-config.json` is refused, and so is every job when the file is missing.

On a budget stop every job writes its checkpoint or partial report, logs `quota.summary()` (job units /
budget, all jobs / daily limit, this run, left) and exits 0.

#### Budgets (`quota-config.json`)

| Key | Value | Why |
|---|---|---|
| `daily_limit` | 10,000 | YouTube's default project quota |
| `fetch_reserve` | 6,000 | Fetch's own peak days hit 8,000 (2026-11-29, 12-04 to 12-06); on most days it uses 150 to 6,800 |
| `fetch-highlights` | 8,000 | The old `INCREMENTAL_CAP`; unchanged |
| `backfill-highlights` / `backfill-copa-america` | 4,000 each | `10,000 - reserve`: a backfill resumes from its checkpoint the next day instead of starving the live fetch (was 9,500) |
| `find-channel-candidates` | 5,050 | 50 searches x 100 + enrichment; the reserve stops it sooner in season, so run it off-season as before |
| `audit-no-highlight-buckets` | 2,000 | Manual diagnostic |
| `discover-season-playlists` | 600 | Its own `_UNIT_CEILING` |
| `detect-alias-gaps` / `source-health-scan` | 500 each | Their measured passes (source health worst case 283) |
| `discover-playlists-readonly` | 200 | One-off diagnostic (a few dozen units) |
| `gap-finder` | 150 | Its `--budget` default |
| `verify-playlist-owners` | 50 | 1 unit per new playlist ID (typically 1 to 3) |
| `strip-region-restricted` / `prune-non-embeddable` | 100 each | Manual clean-ups: 1 unit per 50 clips; a full pass over today's cache is ~52 calls |

Fetch's units are its own: other jobs spending doesn't lower its 8,000, only the daily limit does. A pre-v2
tracker's units (no per-job breakdown) are kept as job `unattributed`, method `unknown`, and count toward fetch
(nearly all of them were fetch's). So on the switch-over day fetch stops where it always did.

#### The tracker file and how it is updated

`highlights/quota-tracker.json` (schema 2):
- `date`, `day_basis`, `units_used` and `last_updated` keep their meaning: the latest quota day's total;
- `jobs`: `{job: {units, methods: {method: units}}}` for that day;
- `history`: the same for the previous 14 days.

No script writes this file. Instead:
1. A script records its units in `highlights/.quota-run.json`, git-ignored. A second script in the same job
   (for example a later step) reads it and counts those units too.
2. The workflow's last step, **Record YouTube quota** (`python scripts/quota_sync.py`), runs with
   `if: always()` whenever that file exists. It:
   - fetches main;
   - reads the tracker there;
   - **adds** this runner's units (per day, job and method; never overwrites);
   - commits only that file on top of main (plumbing on a private index, so the job's working tree is
     untouched), with `[skip ci]`, as `github-actions[bot]`;
   - pushes.
3. If main moved, the push is rejected and it starts again from the fetch: 5 attempts, backoff 2, 4, 8, 16 s
   plus jitter. If every attempt fails, the step fails (red) and the units stay on the runner.

The backfill also calls `quota_sync.sync()` after each competition, so a long run shows its units as it goes.
`python scripts/quota_sync.py --dry-run` prints the merged tracker without committing.

#### Schedules and the quota day

YouTube's day starts at midnight Pacific: **08:00 UTC (PST) / 07:00 UTC (PDT)**. A scheduled low-priority job
starts at least 30 minutes into the new day in both (a cron can't follow DST), and not in the last hours of
the previous day. Starts are 30 or more minutes apart:

| Workflow | Cron (UTC) | Into the quota day (PST / PDT) |
|---|---|---|
| `detect-alias-gaps.yml` | `30 8 * * *` (was `0 8 * * *`) | 0:30 / 1:30 |
| `gap-finder.yml` | `0 9 * * *` (was `20 8 * * *`) | 1:00 / 2:00 |
| `discover-season-playlists.yml` | `30 9 * * 1` (was `0 6 * * 1`, late on Sunday's day) | 1:30 / 2:30 |
| `source-health-scan.yml` | `0 10 * * 1` (was `0 9 * * 1`) | 2:00 / 3:00 |

Fetch runs every 5 minutes and is the job the reserve protects. The other YouTube workflows are manual or
push-triggered. `sync-standings` (07:00) and `sync-teams` (Mondays 04:00) make no YouTube calls.
`test_youtube_quota.py` checks every live YouTube cron against both resets.

#### Fetch and backfill never overlap (`youtube-quota` group)

`backfill-highlights.yml` and `fetch-highlights.yml` (its `fetch` job) share
`concurrency: group: youtube-quota, cancel-in-progress: false`. This replaces `highlights/backfill.lock`, which
was never committed, so a fetch on another runner never saw it.

A group holds one running and **one pending** run, and a newer arrival replaces (cancels) the pending one.
Fetch is dispatched every 5 minutes, so a backfill waiting behind a fetch would be replaced by the next fetch
and dropped. To prevent that, fetch starts with a **gate** job outside any group:
- it lists `backfill-highlights` runs (`gh run list`, `actions: read`);
- if one is queued or in progress, the fetch job runs in `fetch-highlights-no-youtube` instead, with an empty
  `YOUTUBE_API_KEY`. Scores, standings, the Home index and alerts carry on, and no unit is spent;
- if the API call fails, it fails open (a normal fetch).

**Residual race:** a fetch whose gate ran in the few seconds before a backfill was dispatched can still join
the group after it and replace it. The backfill run then shows as cancelled before it started. If a manual
backfill shows **cancelled** without having run, dispatch it again.

The other YouTube workflows don't join the group:
- they would sit pending behind the near-constant fetch, and the next fetch would cancel them;
- the tracker's per-job budgets and the fetch reserve already keep their spending from starving fetch.

#### Runtime state files

| File | Purpose |
|---|---|
| `highlights/quota-tracker.json` | Shared YouTube units per Pacific quota day, job and method (14 days of history); committed only by `quota_sync.py` |
| `highlights/.quota-run.json` | This runner's not-yet-committed units (git-ignored; cleared by `quota_sync.py`) |
| `quota-config.json` | Daily limit, fetch reserve, per-job budgets, unit costs |
| `highlights/backfill-progress.json` | Checkpoints backfill position (competition + gameweek); resets when the season changes |

The backfill workflow checkout step uses `persist-credentials: true` so the Python script can push commits. Git identity (`github-actions[bot]`) is configured by the script itself at startup — GitHub Actions runners have no default identity and any commit attempted without it would fail with `fatal: empty ident name`.

#### Backfill commit cadence

The backfill script commits to git after **every competition completes**, not just at the end. This means:
- A `chore: backfill {competition} complete [skip ci]` commit appears after each competition
- If the process is killed mid-run, all completed competitions are already in git
- Re-triggering always resumes from the correct competition and gameweek

A YouTube HTTP 403 (quota exhaustion detected by YouTube itself) is treated identically to the internal cap — the checkpoint and all written files are committed and the script exits 0 (green run in GitHub Actions).

### Required secrets

| Secret | Used by |
|---|---|
| `FOOTBALL_DATA_API_KEY` | Fixture fetch from football-data.org |
| `YOUTUBE_API_KEY` | YouTube `playlistItems.list` calls |

## Testing

### Running the tests

**Python test suite** (pure-function + mocked-HTTP + config schema):
```bash
# From the repo root
pip install -r requirements-dev.txt
pytest scripts/tests/ -v
```

**Fast subset only** (pre-commit / quick iteration — no network, no file I/O):
```bash
pytest scripts/tests/test_pure_functions.py -x --no-header -q
```

### Cross-repo season-boundary contract

`scripts/tests/test_season_boundary_contract.py` pins the canonical August-1 **UTC**
season rule as explicit `UTC timestamp → season integer` cases. The **identical** table
also lives in the app repo at `refoot_flutter/test/season_boundary_contract_test.dart`.
The two are a cross-repo contract with no shared code: `current_season()` here and
`SeasonDateCalculator.currentSeasonYear()` there must both satisfy it. If you change one
table you MUST change the other — a mismatch is the drift this guard catches, and it
turns one repo's CI red.

### Pre-commit hook

Runs the no-network pure-function tests automatically before every local commit.

Install (Unix / Git Bash on Windows):
```bash
cp .githooks/pre-commit .git/hooks/pre-commit
chmod +x .git/hooks/pre-commit   # Unix only; not needed in Git Bash on Windows
```

After installation the hook runs `test_pure_functions.py` on every `git commit`.
If `pytest` is not installed it warns and exits 0 (never hard-blocks a commit).

### CI gate

`.github/workflows/run-tests.yml` runs the full Python suite on every push and
pull request.  It carries **no API keys**, so any accidental live call to
YouTube, football-data.org, or API-Sports fails immediately with a
missing-key/auth error — quota is never burned by tests.

The auto-commit produced by `fetch-highlights.yml` carries `[skip ci]` in its
message.  GitHub Actions skips all workflows for commits that contain `[skip ci]`
— this workflow is therefore **never triggered by data-only commits**.  Do NOT
remove `[skip ci]` from the fetch-highlights auto-commit.

### Where fixtures live

| Repo | Path | Purpose |
|---|---|---|
| `refoot-config` | `scripts/tests/fixtures/` | Python test snapshot files (future use) |
| `refoot_flutter` | `test/fixtures/` | Flutter test JSON fixtures |

### API-isolation rules

- **No live API calls in any test.** Python tests patch `requests.get` via
  `unittest.mock.patch("highlights_common.requests.get", ...)`.  Flutter tests
  inject `MockClient` via the `svgHttpClient` / `http.Client?` constructor param.
- **No API keys in CI.** The `run-tests.yml` workflow intentionally omits
  `YOUTUBE_API_KEY`, `FOOTBALL_DATA_API_KEY`, and `APISPORTS_API_KEY`.
- **Fixtures are snapshots.** Python fixtures in `scripts/tests/fixtures/` and
  Flutter fixtures in `test/fixtures/` are in-repo copies, never read from the
  live `highlights/` directory.

### PR-review policy

Any change to matcher logic (`_normalize`, `team_tokens`, `TEAM_TITLE_ALIASES`),
title-filter logic (`is_highlight_title`, `TITLE_BLOCKLIST`, `TITLE_ALLOWLIST`),
or normalization must include a corresponding test in the same commit.

## Playlist owner verification

Each PL-prefixed playlist ID in `sources.json` is verified against the YouTube
API to confirm that the playlist's owning channel matches the broadcaster label
it is filed under.  A correct-length, plausible-title ID whose owner is a
different broadcaster is caught at this layer.

### How it works

| Concept | Detail |
|---|---|
| Trigger | Push to `sources.json` or `workflow_dispatch` |
| Workflow | `.github/workflows/verify-playlist-owners.yml` |
| Script | `scripts/verify_playlist_owners.py` (entry point) |
| Core logic | `verify_playlist_owners()` in `highlights_common.py` |
| Cache | `highlights/playlist-owners.json` — one entry per playlist ID |
| API call | `playlists.list?part=snippet` (1 quota unit per new ID) |
| Quota | Shared tracker, job `verify-playlist-owners` (budget 50); over budget, the remaining new IDs stay unverified for the next run |

**On-change gating** (with seeded-entry exception):
- IDs with a resolved `channel_id` in `playlist-owners.json` are not re-fetched.
  The label-vs-owner comparison re-runs on every invocation so a re-label in
  `sources.json` is caught without a re-fetch.
- IDs with `channel_id = null` (manually seeded, not yet API-verified) are
  treated as new — they are fetched even though they appear in the cache.  This
  ensures a hand-asserted owner is confirmed by a real API call before being trusted.

**Failure modes** (non-zero exit):
- Owner mismatch — correct-length ID filed under the wrong broadcaster label.
  Owner comparison uses `channel_title` (the channel's own name), never
  `playlist_title` — a playlist titled "FIFA World Cup 2026™ Match Highlights"
  but owned by "SBS Sport" filed under "FIFA" is correctly flagged.
- Unresolvable ID — playlist is private, deleted, or the API returns no items
- Uncached or seeded (`channel_id = null`) ID with no `YOUTUBE_API_KEY`

**Quota**: `playlists.list?part=snippet` costs 1 unit — identical to
`playlistItems.list`.  `playlistItems.list` cannot return the playlist owner
(only the item uploader); `playlists.list` is therefore both the correct and the
most efficient endpoint for owner verification.  Each call is checked and
recorded through the shared tracker (`scripts/youtube_quota.py`) like every
other YouTube API call.

### Owner-matching tolerance

Label and channel-title comparisons strip common qualifier words (`Sport`,
`Sports`, `TV`, `US`, `Deportes`) and lowercase before comparing token sets.
`"CBS Sport Golazo"` matches `"CBS Sports"` (same org); `"FIFA"` does not match
`"SBS Sport"` (different entity).  Tolerance applies to **owner names only** —
a playlist title containing "FIFA" never satisfies a "FIFA" broadcaster label if
the owning channel is a different entity.

## Known TODOs

### World Cup broadcaster playlist IDs

**SBS Sport** (`PLNuJDkj3zBvPVhoKC6Oq8j4w7AH9l-ejG`) — active source, correctly
filed under `"SBS Sport"`.  The playlist title ("FIFA World Cup 2026™ Match
Highlights") is the title SBS Sport chose for their playlist; it is NOT the
channel's name.  Owner verification compares against `channel_title` ("SBS Sport"),
not `playlist_title`, so the "FIFA" tokens in the title do not satisfy a "FIFA"
broadcaster label.  The guard's `highlights/playlist-owners.json` cache was
seeded with `channel_id = null`; the verify-playlist-owners workflow will
resolve the real `channel_id` on its next run triggered by this push.

**FIFA-official** — `sources.json → playlists["World Cup"]["FIFA"]` is `[]`.
The FIFA-official YouTube channel playlist for the 2026 World Cup tournament
highlights has not been confirmed.  Do not commit unverified IDs.

**Telemundo** — `sources.json → playlists["World Cup"]["Telemundo"]` is `[]`.
The previous 13-character value (`PLXHZm5xDlEdQ`) failed the format check and
was silently skipped.  A qualifying playlist (`PLXEMPXZ3PY1i3lX_C0Tul361dLtGE1SrT`)
was found but covers only qualifying matches, not the main tournament.  Do not
commit unverified IDs.

FOX Sports (`PLSoN6Th-EepMUaxmTobuR_SBwVkdkxdfO`) and SBS Sport
(`PLNuJDkj3zBvPVhoKC6Oq8j4w7AH9l-ejG`) are active and cover World Cup
highlights in the meantime.

## Tournament-groups cache

Euro Cup, World Cup, Champions League, and Copa América each write a JSON file to
`tournament-groups/{slug}.json`.  The Flutter app reads these files via
`TeamCacheService.fetchTournamentData()` to populate the Groups and Knockout tabs.

> **Deprecated flat path.** `tournament-groups/{slug}.json` is still written exactly as before, and every
> run also writes `tournament-groups/{slug}/{season}.json` for each slug (league season for UCL/UEL,
> tournament year for World Cup / Euro / Copa; see `scripts/season_paths.py`). The app reads the flat file
> for the current season and the per-season file for past ones; new readers should use the per-season path.

### Writers

`fetch-highlights.yml` is the **single refresher of the FD tournament cache** — on
its **~5-minute** cadence it rebuilds the *whole* match write (standings + knockout
**scores + status** + group fixtures) and grafts `video_id`s, all via
`scripts/sync_tournaments.py`.  `sync-teams.yml` is now purely weekly roster /
TeamLists work (`sources.json`) and **no longer writes `tournament-groups/`**.

> **Why this changed.**  Previously the FD tournament cache — including knockout
> **scores and status** — was written only by the weekly `sync-teams.yml`
> (Mondays 04:00 UTC), while `fetch-highlights.yml` grafted just the `video_id`s
> every 4 hours.  So during a live tournament a game that finished mid-week
> showed **no score for up to a week** (fresh video link, stale scoreline).  The
> full score/status write now runs on the frequent cadence, so a finished game
> populates its score **within one highlights cycle** instead of on the next
> Monday.

> **Cadence: every ~5 minutes today** (cron-job.org `workflow_dispatch`; was 15 min → 30 min → 4 h
> `0 */4 * * *`). The budget note below was written at 15 min; at 5 min the FD calls are ~4,300/day, still
> under the free tier's 10 req/min with no daily cap.  Budget
> analysis cleared it against both APIs: **football-data.org** (free tier —
> 10 req/min, **no daily cap**) is respected by the in-run `FD_SLEEP_SECONDS=6`
> throttle regardless of cadence (15 FD calls/run over ~90 s; ~1,440 calls/day
> at 15 min — still no daily cap concern on the free tier), and **YouTube** stays
> far under its 8,000 units/day cap (steady-state ≈ near-zero via smart-skip —
> ~7 units/day observed).  A run takes ~1–3 min under normal load.
> _(If the FD key is ever moved to a metered/paid plan, re-check ~1,440 calls/day
> against that plan's daily cap.)_
>
> **Concurrency guard (`cancel-in-progress: false`).**  A `concurrency:` block
> (group `youtube-quota` since 2026-12-08, shared with the backfill; was `fetch-highlights`) prevents
> overlapping runs by construction — if a run is in progress when the next dispatch fires, the new run queues rather than
> cancelling the active one.  At most one queued run exists at a time (later
> triggers replace the pending slot, not the active one), so the FD 10-req/min
> guarantee is never broken by two concurrent runs and no commit is interrupted
> mid-write.  Skip/queue was chosen over cancel-in-progress to preserve an
> in-flight tournament-groups write.

| Slug | What is written | Pipeline | Schedule |
|---|---|---|---|
| `euro-cup` | Full structure (standings + knockout scores/status + group fixtures) + `video_id` graft | `fetch-highlights.yml` → `scripts/sync_tournaments.py` (FD `/standings` + `/matches`) | **Every ~5 minutes** |
| `world-cup` | Full structure (standings + knockout scores/status + group fixtures) + `video_id` graft | `fetch-highlights.yml` → `scripts/sync_tournaments.py` (FD `/standings` + `/matches`) | **Every ~5 minutes** |
| `ucl` | Full structure (standings + knockout scores/status + group fixtures) + `video_id` graft | `fetch-highlights.yml` → `scripts/sync_tournaments.py` (FD `/standings` + `/matches`) | **Every ~5 minutes** |
| `copa-america` | Full structure (standings + fixtures + scores) | `scripts/sync_copa_tournament.py` (API-Sports `/fixtures`) | Monday 05:00 UTC |
| `copa-america` | `video_id` graft only (scores untouched) | `fetch-highlights.yml` → `sync_tournaments.py` (local reads, no API calls) | Every ~5 minutes |
| _(roster / TeamLists in `sources.json` — not `tournament-groups/`)_ | Team lists | `sync-teams.yml` (FD `/teams`) | Monday 04:00 UTC |

`sync_tournaments.py` makes only football-data.org calls (2 per FD tournament —
`/standings` + `/matches` — × 3 = 6 calls/run, throttled to the free-tier
10 req/min limit).  It adds **no** YouTube or API-Sports quota: these are the same
FD calls the weekly roster job used to make, simply moved to the frequent cadence.
Copa América's **scores** stay owned by its own weekly API-Sports job — the
frequent path never calls API-Sports and never forces FD fields onto Copa's
schema; it only grafts Copa's `video_id`s from the local highlights cache.

### Top-level shape

```json
{
  "generated_at": "2026-07-01T13:07:43Z",
  "slug": "copa-america",
  "standings":    [...],
  "matches":      [...],
  "groupMatches": [...]
}
```

### `standings` — aggregated group table

One entry per group (`type: "TOTAL"`).  Consumed by the Groups tab standings table.

```json
{
  "group": "GROUP_A",
  "type":  "TOTAL",
  "table": [
    {
      "position": 1,
      "team": { "id": 26, "name": "Argentina", "tla": "ARG", "crest": "https://…" },
      "playedGames": 3, "won": 3, "draw": 0, "lost": 0,
      "goalsFor": 7, "goalsAgainst": 1, "goalDifference": 6,
      "points": 9, "form": "WWW"
    }
  ]
}
```

### `matches` — knockout-stage fixtures

One entry per knockout match.  Consumed by the Flutter app's Knockout tab, which renders matches grouped by stage with a horizontally scrollable stage tab strip (All · Round of 16 · Quarter-finals · Semi-finals · 3rd Place · Final — only tabs for stages present in the data are shown).  Each stage tab carries a colour-coded status dot (green = complete, orange = in progress, red = not started) derived from match scores; the dot colours are defined in `KnockoutTabTheme` (a Flutter `ThemeExtension`) so they live in the theme, not in the widget.  The selected stage resets to "All" when the user navigates away and back.

```json
{
  "id":    1010,
  "stage": "QUARTER_FINALS",
  "homeTeam": { "id": 26, "name": "Argentina", "tla": "", "crest": "https://…" },
  "awayTeam": { "id": 2382, "name": "Ecuador", "tla": "", "crest": "https://…" },
  "score": {
    "fullTime":  { "home": 1, "away": 1 },
    "penalties": { "home": 4, "away": 2 }
  },
  "video_id": "abc123XYZ"
}
```

**`id`** — source match ID (FD fixture ID for Euro/WC/UCL; API-Sports fixture ID for Copa América). Used by the pipeline to look up the corresponding highlight entry.

**`video_id`** — YouTube video ID embedded at sync time by cross-referencing the match `id` against the corresponding `highlights/{slug}/{stem}.json` file. `null` when no highlight has been found yet.  The Flutter app renders a "Highlights" affordance on finished ties that carry a non-null `video_id`; tapping it navigates to `MatchHighlightScreen`.  Ties with `video_id: null` show "No highlights yet."

The entire knockout write — **scores, status, and `video_id`s** — is refreshed
inside `fetch-highlights.yml` (via `scripts/sync_tournaments.py`) on every ~5-minute
run, so both a finished game's scoreline and its matched video become visible in
the app within one highlights cycle.  `sync_tournaments.py` preserves any
`video_id`s already on disk while rebuilding from FD, then re-grafts them from the
freshly-written highlights — a rebuild never wipes highlight links.

#### Freshness & live fallback

The Flutter app treats the pre-built cache as stale after 7 days
(`TeamCacheService._staleDays = 7`) and then falls back to a live football-data.org
call (`FootballDataService.getKnockoutMatches`).  Because the tournament cache now
refreshes every ~30 minutes, it never reaches that 7-day window under normal
operation — the freshness check remains only as a safety net.  As defence in
depth, the live fallback's stage filter now includes `LAST_32`, so even if it ever
fires it returns Round-of-32 ties rather than silently dropping them (the cache
path already included `LAST_32`; the two are now aligned).

#### Rejected alternatives

- **Daily roster cron** — running `sync-teams.yml` daily would invoke the full football-data.org roster sequence 7× per week for no roster benefit; team lists change on a transfer/season cadence, not a daily one.  (The tournament *scores* moved to the frequent cadence; the *roster* stays weekly.)
- **Separate `tournament-refresh` workflow triggered via `workflow_run`** — adds a cross-workflow dependency and a second failure surface.  The tournament refresh is instead consolidated **inside** the existing `fetch-highlights.yml` run: it reuses that job's football-data.org access for the score/status rebuild and reads local highlights files for the `video_id` graft, so no new workflow and no `workflow_run` chain are introduced.

Penalty-shootout score handling: Football-Data.org sets `score.fullTime` to the
penalty tally when `score.duration == "PENALTY_SHOOTOUT"`; the regulation result
lives in `score.regularTime`.  The Flutter `KnockoutMatch.fromJson()` checks
`duration` and reads `regularTime` for the headline score in that case.
Copa América (API-Sports) always places the regulation result in `score.fullTime`,
so no special handling is needed there.

### `groupMatches` — group-stage fixtures

One entry per group-stage fixture.  Consumed by the Flutter app's group detail screen (`GroupStandingsScreen`), which renders them below the standings table grouped by matchday with a view-local matchday filter chip.
Competitions without a group stage (e.g. UCL from the 2024-25 league-phase format)
emit `groupMatches: []`.

```json
{
  "group":       "GROUP_A",
  "matchday":    1,
  "sourceRound": "Group Stage - 1",
  "homeTeam": { "id": 26, "name": "Argentina", "tla": "", "crest": "https://…" },
  "awayTeam": { "id": 5529, "name": "Canada",   "tla": "", "crest": "https://…" },
  "score": {
    "fullTime": { "home": 2, "away": 0 }
  },
  "status": "FT"
}
```

**Matchday normalisation rule** — both pipelines produce an integer `matchday`:

| Source | Raw value | Normalised to |
|---|---|---|
| Football-Data.org (Euro, WC, UCL) | integer `matchday` field on the match object | stored directly as integer |
| API-Sports (Copa América) | string `league.round` = `"Group Stage - N"` | `N` extracted via regex |

**`sourceRound`** preserves the raw API value for traceability:
- FD: `"Matchday N"` (derived from the integer)
- API-Sports: verbatim round string (e.g. `"Group Stage - 1"`)

**`status`** values differ by source: FD uses `"FINISHED"` / `"SCHEDULED"`;
API-Sports uses `"FT"` / `"NS"`.  The app handles both.

### API-Sports quota — hard invariants

1. `scripts/sync_copa_tournament.py` is the **only** source of API-Sports tournament calls — exactly 2 calls per run (standings + fixtures).
2. The 30-minute incremental highlights workflow **never** triggers API-Sports.
3. The Flutter app **never** calls API-Sports directly.

Copa 2024 is in the free-tier window (seasons 2022–2024).  A future edition outside
that window is a separate paid-plan decision.

## Diagnostics

Diagnostic scripts live in `diagnostics/` and are **manual-only** — they are never
wired into any GitHub Actions workflow and must always be committed with `[skip ci]`.

### `diagnostics/apisports_probe.py` — API-Sports season/round probe

Verifies whether Copa America and UEFA Europa League target seasons are available on
the [API-Sports](https://www.api-sports.io/) free tier (100 req/day) and captures the
exact `league.round` strings the API returns — the strings that the pipeline's Round/Stage
filter normalization will later key off.

> **Free-tier limitation:** The API-Sports free plan only covers seasons **2022–2024**.
> Querying 2025 or later returns a paywall error (`"Free plans do not have access to this
> season"`).  This makes the free tier a **historical backfill source only** — it cannot
> cover the current season.  Live/current-season coverage requires a paid plan.
> Canonical league IDs are pinned in the script (Copa America = id 9, Europa League = id 3)
> to avoid accidentally selecting women's or youth variants.

**Prerequisites**

```bash
pip install requests   # already present in the pipeline venv
export APISPORTS_API_KEY=<your-key>   # never hardcode
```

**Run**

```bash
python diagnostics/apisports_probe.py
```

**What it does (read-only, ~5 API calls)**

1. Calls `/status` and aborts early if fewer than 10 daily calls remain.
2. Searches `/leagues?search=copa+america` and `/leagues?search=europa+league`,
   printing every matched league with its full seasons table (year, start/end dates,
   `fixtures.events` coverage flag) so you can verify the canonical IDs.
3. Resolves the canonical entry for each competition (pinned ID first, name-filter
   fallback) and selects the newest season with year ≤ 2024 and `fixtures.events = True`.
   Seasons > 2024 are never queried — a `SeasonLockedError` is caught and logged if one
   somehow slips through.
4. Reports fixture count, explicit `NOT COVERED` if the API returns 0 results, and
   the complete ordered list of distinct `league.round` strings.
5. Writes `diagnostics/apisports_probe_report.md` with identical content.

**Throttling:** 7 s sleep between calls — safely under the 10 req/min free-tier cap.

**No side effects:** does not modify `fetch_highlights.py`, `backfill_highlights.py`,
`highlights_common.py`, any competition config, or `quota-tracker.json`.

## Admin Panel — Pipeline run status

The admin status dashboard includes a **Pipeline runs** panel reporting the health of
the recurring GitHub Actions workflows. `refoot-config` is a **public** repo, so the
panel reads the GitHub Actions REST API **client-side and unauthenticated** — there is
**no GitHub token anywhere in the admin JS**:

```
GET https://api.github.com/repos/mattdltvt5/refoot-config/actions/workflows/{file}/runs?per_page=1
```

Per workflow it shows a colored status dot + state:

- **OK** (green) — last run succeeded, with how long ago + UTC time.
- **Failed** (red) — last run conclusion was failure / timed_out / startup_failure.
- **Running / Queued** (blue / yellow) — a run is in progress or queued.
- **OVERDUE** (red badge) — the newest run is older than the workflow's expected cadence
  **plus a grace margin** (for runner scheduling jitter). This catches a run that never
  fired — not a stale “last known good” readout.
- **Paused** (muted dot) — the job is deliberately off (`state: "paused"` in `pipeline-jobs.json`):
  "Paused · reason · next: edition", plus the newest run's date and result as muted secondary info.
  Never OVERDUE.

Monitored workflows and overdue thresholds:

| Workflow | Cadence | Grace | Flagged OVERDUE after |
|---|---|---|---|
| `fetch-highlights.yml` | ~5 min (external cron via `workflow_dispatch`) | 15 min | 20 min |
| `sync-standings.yml` | daily (07:00 UTC) | 3 h | 27 h |
| `sync-teams.yml` | weekly (Mon 04:00 UTC) | 1 day | 8 days |
| `sync-copa-tournament.yml` | **paused** (cron off since #47; was weekly Mon 05:00 UTC) | 1 day | never (paused) |

Because `fetch-highlights` is triggered by the external cron-job.org dispatcher (not a
GitHub `schedule:` cron), its OVERDUE state doubles as a **dead-dispatcher alarm**. The
unauthenticated API limit (60/hr per IP) is handled: one request per workflow on load, a
manual refresh button, the last good response cached, “age” re-rendered every 60 s
without re-fetching, and a clear note on a 403. Config lives in `pipeline-jobs.json` (repo root), re-read on
every load and Refresh.

**Pausing or resuming a job** is a config edit only (merging it to `main` redeploys the admin):

- Pause: comment out the workflow's `schedule:`, and in `pipeline-jobs.json` set `"state": "paused"` with a
  `pausedReason` and, if known, `nextExpected` (e.g. the next edition of a seasonal tournament).
- Resume: uncomment the `schedule:` and set `"state": "active"` (`pausedReason` / `nextExpected` are ignored).
- `scripts/tests/test_pipeline_jobs.py` fails if the two disagree, or if a listed workflow file is missing.
  `fetch-highlights.yml` is the one active job without `schedule:` (an external cron dispatches it).
- Every workflow with a live `schedule:` must be listed, with `cadenceMin` matching its cron (daily 1440,
  weekly 10080); the test checks this too.
- The Fetch log card's **Next:** time is the latest fetch run's start + its `cadenceMin` (`renderNextFetch()`).
  It replaced an older "next in 4h" line that assumed a GitHub cron.

## Admin Panel — Highlights Coverage dashboard

The coverage panel at the top of the admin page shows highlights coverage **for one country at a time** (the **Coverage for** picker, default US; or **All countries**, a competitions × countries grid). The per-competition numbers come from `reports/country-coverage.json` (playable there ÷ finished, the same for every country); the match rows come from `highlights/summary.json`, whose per-match `not_in` lists the countries none of its clips plays in. Competitions are displayed in two labelled groups that mirror the section separators in the Leagues panel below:

| Group | Competitions |
|---|---|
| **LEAGUES** | Premier League, LaLiga, Serie A, Bundesliga, Ligue 1 |
| **INTERNATIONAL** | Champions League, Europa League, Euro Cup, Copa America, World Cup |

Each row shows:
- A competition icon (Champions League uses `filter: invert(1)` via `.coverage-icon` to render its white-on-transparent PNG as dark/black on the light card background — the dark Leagues panel is unaffected)
- A progress bar: **green** = 90%+, **orange** = 60-89%, **red** = under 60%, **grey** = no data yet
- A covered/total fraction for the selected country (e.g. `8/10`), or **no data** when the report doesn't measure that country yet
- A GW or MD badge for the most recent gameweek/matchday in the data

Competitions that have no data in `summary.json` yet (Euro Cup, Copa America, World Cup) render with a grey bar and `0/0` until the backfill workflow writes their files.

## Admin Panel — coverage counters

The three stat cards at the top show **X/Y ratios**:

| Card | Numerator (X) | Denominator (Y) |
|---|---|---|
| **Own Channel** | Competitions with an official channel ID filled | Total competitions |
| **Fallback Only** | Broadcaster rows with at least one playlist filled | Total broadcaster rows |
| **No Coverage** | Competitions with no official channel AND no broadcaster playlists | Total competitions |

Counters update live as you edit fields or add/remove broadcaster rows.

## Mobile behaviour

On narrow screens (≤ ~380 px):

- **Competition header** hides the name label entirely and replaces the badge chip with a plain integer (e.g. `20`) — the flag, count, Official Channel pill, and play button fit cleanly in one row
- **Competition titles** truncate with `…` on desktop/tablet when space is tight — the flag, team-count badge, Official Channel pill, and play button stay on the same row and are never clipped
- **Team names** truncate with `…` (e.g. `Club Atlético de Ma…`) — the Channel pill, Playlist pill, and play icon always remain visible
- **Team row chips** swap "Channel" / "Playlist" text labels for compact icons (`fi-br-channel` / `fi-br-list`) on mobile to free up horizontal space
- **Team semaphore dot**: 🟢 green = channel *and* playlist filled; 🟡 orange = exactly one filled; 🔴 red = neither filled. Updates live on every keystroke
- **Accordion competition list**: only one competition can be expanded at a time — opening a new one automatically collapses the previously open one
- Hovering (desktop) or long-pressing (mobile) a truncated name shows the full text in the admin's own hint (`setTip`)
