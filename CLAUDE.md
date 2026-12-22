# ReFoot Config — Claude instructions

## Icon usage (ENFORCED)

**Always use the UIcons Bold Rounded icon font for every icon in the Web Admin (`admin.html`) and any app UI in this repo.**

The font is loaded via:
```html
<link rel="stylesheet" href="uicons/css/uicons-bold-rounded.css">
```

Usage:
```html
<i class="fi-br-{icon-name}"></i>
```

**Never use:**
- Unicode symbols / emoji as icons (e.g. `✓`, `✗`, `×`, `→`, `▶`, `⚙`, `📋`)
- Inline SVG icons
- Any external icon CDN (Font Awesome, Material Icons, etc.)
- Plain text characters standing in for icons

Two exceptions, both enforced by `scripts/tests/test_pages_icons.py` (it fails on any other symbol,
emoji, icon entity, non-`fi-br-` class, class missing from the font, or inline SVG):
- `→` in **prose** (breadcrumbs like "Settings → Pages", toast and commit messages), never as a button or icon.
- Google's sign-in mark: an inline `<svg data-brand="google">`, which Google's branding guidelines require.

Refresh buttons go through `withSpin(btn, loadFn)` in `admin.html`: the button's `fi-br-refresh` icon spins
(reduced motion: pulses) and the button is disabled until the load finishes.

**Before adding any new icon**, search the available set first:
```bash
grep -o "fi-br-[a-z-]*" uicons/css/uicons-bold-rounded.css | sort -u | grep <keyword>
```

Common icons already in use in this project:

| Purpose | Class |
|---|---|
| Expand/collapse chevron | `fi-br-angle-right` |
| Delete / close | `fi-br-cross` |
| Delete (small, inline) | `fi-br-cross-small` |
| Confirm / covered | `fi-br-check` |
| Film / highlights | `fi-br-film` |
| Channel | `fi-br-channel` |
| Playlist | `fi-br-list` |
| Play button | `fi-br-play` |

## UI components (ENFORCED)

**The Web Admin never shows a browser-default control.** Use its own components (previewed in `gallery.html`):

| Instead of | Use |
|---|---|
| `<select>` | a button that calls `openMenu(btn, label, options, value, onPick)` |
| `<datalist>` | `wireSuggest(input, names, onPick)` |
| `title` tooltip | `setTip(el, text)` (`setTip(el, text, true)` for an icon with no text), or `data-tip` + `aria-label` in HTML |
| `confirm()` / `alert()` / `prompt()` | `await confirmDialog(title, text, okLabel)` / `toast()` / an inline form |

Checkbox, radio, date, number, range, colour and file inputs need an own-styled component first. Only exception: the
leave-page question (`beforeunload`), which browsers don't let a page restyle.
`scripts/tests/test_admin_no_native_controls.py` checks every root page.

## Repository overview

- `sources.json` — YouTube channel/playlist IDs, team lists and team colours (`teamPalettes`); read by the pipeline scripts, and by the ReFoot Flutter web app at runtime (teams + palettes). The old Android app is retired.
- `admin.html` — browser-based admin panel for managing `sources.json`
- `pipeline-jobs.json` — jobs the admin's Pipeline runs panel monitors (`file`, `label`, `cadenceMin`, `graceMin`, `state` active/paused, optional `pausedReason` / `nextExpected`). Pausing or resuming a job is an edit here only (a paused job shows muted, never OVERDUE); keep it in step with the workflow's `schedule:` - `scripts/tests/test_pipeline_jobs.py` checks
- `team-aliases.json` / `alias-rejections.json` — admin-approved and admin-rejected title-alias proposals (Alias Gaps panel + Gap finder); the detectors never re-propose a rejected one. `team-aliases.json` `_changed` (team → when approved) re-opens that team's alternatives checks once; `alias-rejections.json` `_changed` (team → when rejected) only dates the admin's Completed view. Both files (and `gap-rejections.json`) feed the Alias tab's / Gap finder's Completed view
- `gap-rejections.json` — Gap finder proposals (channel / title rule / date window) rejected in the admin's Countries tab; `scripts/gap_finder.py` never proposes them again
- `countries.json` — countries for country-aware highlights: `live` (offered in the app's Highlights country list), `testing` (worked on, not offered), `hidden` (measured only). Edited in the admin's Countries tab: switching a status there is all it takes - the app offers only `live` ones, and `LAUNCH_COUNTRIES` (what the alternatives pass and rights checks work on) is read from it as live + testing, so a country joining re-opens one alternatives check per match it can't play (tests pin their own list). Coverage per country: `reports/country-coverage.json`, rebuilt by every fetch run (`scripts/country_coverage.py`)
- `uicons/` — Flaticon UIcons Bold Rounded webfont (local, no CDN dependency)
- `highlights/` — pre-built video metadata written by GitHub Actions
- `scripts/highlights_common.py` — shared utilities for both highlight scripts
- `scripts/fetch_highlights.py` — incremental update (every ~5 minutes: cron-job.org dispatches `fetch-highlights.yml`; no GitHub `schedule:`)
- `scripts/backfill_highlights.py` — full-season backfill (manual `workflow_dispatch` only)
- `rights/{season}.json` — rights registry (config, hand-edited; schema `rights/rights.schema.json`); read by `scripts/rights_registry.py` and the weekly `scripts/source_health_scan.py`, which writes `reports/source-health/{season}/` and never edits config or cache
- `.github/workflows/` — 17 workflows; check each file's `on:` for its trigger. Main ones:
  - `fetch-highlights.yml` (scheduled main run: highlights, `sync_tournaments`, `sync_standings`, `build_home_index`, `push_events` goal/result alerts, `commit_gate`)
  - `backfill-highlights.yml` / `backfill-copa-america.yml` (manual backfills)
  - `archive-gaps.yml` (weekly, `scripts/archive_gaps.py`): retries last season's matches with no clip, at backfill
    depth, once and again after a source / alias / title-rule change (the fetch's catch-up leaves them out). Shares
    the `youtube-quota` group; fetch's gate waits for it like for a backfill
  - `sync-standings.yml` (league tables), `sync-teams.yml` (team lists), `sync-copa-tournament.yml` (Copa América)
  - `run-tests.yml` (pytest, `scripts/tests`), `pages.yml` (admin + legal pages on GitHub Pages)
  - diagnostics / discovery: `audit-no-highlight-buckets.yml`, `detect-alias-gaps.yml`, `discover-playlists-readonly.yml`, `discover-season-playlists.yml`, `find-channel-candidates.yml`, `verify-playlist-owners.yml`, `source-health-scan.yml` (weekly, read-only; commits only `reports/source-health/`), `gap-finder.yml` (daily, read-only proposals for country-coverage gaps; commits only `reports/gap-finder/latest.json`; approved in the admin's Countries tab)

## Coverage fixes: general first (ENFORCED)

A report like "no clips for team X / league Y / country Z" is a symptom. Fix the cause at the widest level that is
safe, so every team, channel, league and country with the same cause is fixed too. No data surgery: never hand-edit
`highlights/` records or add one-off lists to make a single case pass.

1. **Name the pattern, not the case.** What class of title, source, team or country fails, and why? (Leverkusen,
   2026-12-09: "club channels title their highlights naming only the opponent", not "Leverkusen's four clips".)
2. **Measure it everywhere before changing a rule.** Run the change against real titles from every club channel:
   `scripts/tests/fixtures/club_channel_titles_2026_12.json` (283 real title/fixture pairs, 116 channels, guarded by
   `test_club_title_corpus.py`). To add fresh titles, read the channels' public RSS feeds in the browser (no API
   quota). Report what the rule gains AND what it would wrongly take elsewhere.
3. **Prefer a rule over a list.** A per-channel / per-team / per-country constant (like `CLUB_SCORE_RECAP_CHANNELS`)
   is allowed only when the measurement shows the general rule is unsafe. Its comment must say so, with the evidence.
   Title vocabulary (allowlist / blocklist / youth markers / Unicode folding) applies to every source.
4. **Fix the cache with the same rule.** Last season's gaps are retried by the weekly `archive-gaps.yml`, so a rule
   fix reaches them without a manual backfill. A guard in `EXISTING_RECORD_GUARDS` or a rule-driven pass
   (`strip_youth_reserve.py`, `--dry-run` first) cleans existing records; re-opening goes through a version
   (`TITLE_RULES_VERSION` per competition, `CLUB_TITLE_RULES_VERSION` for club channels), not per-team timestamps.
5. **Teach the detectors.** `gap_finder.py` must classify what the matcher now takes the same way (reuse the matcher's
   helpers), so the next team with the same pattern shows up as matchable or as a proposal, unasked.
6. **Say what is left.** List the cases the general fix doesn't cover and why (rights, no source, per-channel style).

## SEO (GitHub Pages)

`pages.yml` publishes every root-level file. This is an internal tool: nothing here belongs in search, and
nothing is tracked. Rules (search details in `refoot_flutter/SEO.md`), enforced by `scripts/tests/test_pages_seo.py`:

- **Every** root `*.html` carries `<meta name="robots" content="noindex, nofollow">` - including a new page.
- `robots.txt` (root) has `User-agent: *` / `Disallow: /`. It's served at `/refoot-config/robots.txt` (a project
  site can't publish at the domain root, the only place crawlers read it), so the meta tag does the real work.
- `privacy.html` / `terms.html` are copies of `refoot_flutter/web/` - identical except the SEO comment + robots
  meta block - with their canonical on `https://refoot-highlights-app.web.app/privacy|terms` (edit both copies together).
- **No Google Analytics / Google tag code**: no googletagmanager.com scripts, `gtag()` / `dataLayer`, Consent Mode,
  Firebase Analytics (`getAnalytics`, `logEvent`, `firebase/analytics`) or `measurementId` in the Firebase config.

## Git / commit rules

- Always commit with `[skip ci]` in the message for any commit that touches `highlights/` or other data files, to prevent the fetch-highlights Action from re-triggering and burning YouTube quota
- **YouTube quota resets at midnight Pacific** (`America/Los_Angeles`: 08:00 UTC in winter, 07:00 UTC in summer), never at UTC midnight. Every YouTube call goes through `scripts/youtube_quota.py` with a job budget in `quota-config.json`; schedule YouTube jobs at 08:30 UTC or later. `search.list` is used only by the capped, propose-only `find_channel_candidates.py`.
- Adding a country is a `countries.json` edit (Web Admin → Countries tab), not a code change.
- Never force-push to `main`
- Use `gh` CLI (at `D:\4_Programs\gh.exe`) for GitHub operations

### Firebase deployment (Flutter app changes)

The Flutter web app is served by Firebase Hosting at `refoot-highlights-app.web.app`.
Source changes are NOT visible to the user until the web build is rebuilt and redeployed.

- After completing any change that affects the deployed Flutter web app, redeploy to Firebase Hosting as the final step, so the change is visible in the live app. Do not end the task with an undeployed Flutter change.
- If you cannot safely auto-deploy for any reason (build failure, uncertainty about the command, or anything ambiguous), explicitly ask whether to redeploy before finishing — never silently skip it.
- Deploy recipe (in `refoot_flutter`): build from the deploy worktree `D:/Projects/01_ReFoot/_wt_deploy_flutter` checked out (detached) at `origin/master`, run `bash tool/build_web.sh` (it stamps the version/build shown in Menu → About ReFoot; a plain `flutter build web` doesn't), then `npx.cmd firebase deploy --only hosting` (`npx.cmd` on Windows: PowerShell blocks the `.ps1` shim). Check `npx.cmd firebase use` says `refoot-highlights-app` first. A new web plugin needs `flutter clean; flutter pub get` before the build. Verify by comparing the md5 of `build/web/main.dart.js` with the live `https://refoot-highlights-app.web.app/main.dart.js`.
- Do NOT deploy if the build fails — report the failure instead of pushing a broken build live.
- Do NOT redeploy Firebase for `refoot-config` pipeline or data-only changes. Those reach the app via the GitHub push to `raw.githubusercontent.com`, not Firebase. Firebase redeploy applies only to Flutter app source changes.
