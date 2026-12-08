# Europa League: US coverage audit (read-only, 2026-12-08)

**Scope.** Why some Europa League (UEL) 2026/27 matches have no highlight that plays in the US, every
missing match placed in exactly one bucket, what the existing gap tools did about them, and a
semi-automatic process for finding such gaps in any competition and country. Nothing was edited,
triggered or committed, and nothing was fetched from YouTube, football-data, TheSportsDB or API-Sports.

**Data audited.** `origin/main` at `96ca42b` (2026-12-08, the latest highlights-cache commit). The local
`main` checkout stops at `771ddfc` (#149) and is 25 commits behind, so I extracted `origin/main` with
`git archive` into a scratch folder outside the repo and read that. (`git fetch` updated the remote ref
only; the working tree is untouched.) Inputs:
- fixtures: `tournament-groups/uel/2026.json` (identical to `tournament-groups/uel.json`) and the
  provider's round cache `highlights/thesportsdb-rounds.json`;
- cached highlights: `highlights/uel/2026/matchday-1..5.json` (and `highlights/uel/2025/` for context);
- coverage: `reports/country-coverage.json` (generated 2026-12-07T22:11:14Z);
- Gap finder: `reports/gap-finder/latest.json` (2026-12-07T21:57:48Z) and its two earlier versions in git
  (2026-12-05, 2026-12-06);
- Source health scan: `reports/source-health/2026/latest.json` (2026-12-07) and the two earlier weekly
  reports;
- config: `sources.json`, `highlights/discovered-playlists.json`, `highlights/playlist-owners.json`,
  `rights/2026.json`, `countries.json`, `quota-config.json`, `team-aliases.json`,
  `alias-rejections.json`;
- proposal files: `highlights/alias-candidates.json`, `highlights/channel-candidates.json`;
- the shared quota tracker `highlights/quota-tracker.json`, read only (its current value and its git
  history);
- code: `scripts/` (mainly `gap_finder.py`, `detect_alias_gaps.py`, `highlight_alternatives.py`,
  `highlights_common.py`, `country_coverage.py`, `find_channel_candidates.py`) and `admin.html`.

The only code I ran was pure local functions against the scratch snapshot: `region_is_playable_in`,
`team_tokens`, `_team_word_index`, and `gap_finder.collect_targets` / `sources_for` (which read files
only).

**Coverage definition and bucket method.** This report reuses the method of `COPA_COVERAGE_AUDIT.md`
(now `docs/COPA_COVERAGE_AUDIT.md`), so the two reports are comparable:
- A match is **covered in the US** when at least one cached clip has a `region` for which
  `region_is_playable_in(region, "US")` is true. `None` or `{}` means the clip plays everywhere.
  Embeddability, the Watch-on-YouTube fallback and the rights registry don't count.
- The denominator is `finished`, as `scripts/country_coverage.py` `build()` computes it: the FINISHED
  fixture IDs plus the IDs of matches with a clip.
- Buckets, in this order:
  1. **matched-but-filtered:** a clip that plays in the US and reads as highlights was found in a
     configured source, but a pipeline filter dropped it.
  2. **no-title-match:** a US-playable clip naming only one team (a spelling the tokens miss) exists in
     a fetched source.
  3. **truly-absent:** neither of the above. The mapped US sources have nothing for the match, or no
     US source is mapped.
- The evidence for "found in a source" is the Gap finder's `near_misses`. They hold every clip it saw
  in a configured source within 14 days of a target match that names one or both teams and wasn't
  linked, with its videos.list `region`.

**Headline.**
- **75 of 90 finished UEL matches (83%)** have a US-playable clip. TUDN USA covers 66; club channels'
  region-free clips cover 9 more.
- **All 15 US gaps are truly-absent.**
  - **Alias:** fixes 0. No near-miss in any US-playable source names only one team, and none would pair
    with an alias.
  - **Filters:** 0 gaps. No US-playable highlight was found and then filtered out.
  - **Rights holders:** the US rights holders' YouTube channels never published these 15 matches. TUDN
    USA's three UEL playlists and CBS Sports Golazo's UEL playlist hold no clip naming either team, and
    the Gap finder read all four on 2026-12-05.
  - **Other countries:** 7 of the 15 have highlights, but only for GB/IE (TNT Sports) or CA/NZ (DAZN).
    For the other 8, no cached source in any country has a highlight.
  - **Club channels (could fill):** up to **4** gaps, unverified. AC Milan, Crystal Palace and Celtic
    already post region-free UEL highlights that ReFoot links, but only from matchday 3 onwards (one
    Celtic clip is a near-miss). The matchday-1 and -2 clips are most likely beyond the 10-page reach
    of the channels' uploads feeds. This is inferred, not proven from the cache: see section 5.
- **No missing match is a fixture-data problem.** All 90 finished fixtures are dated, scored and joined
  to a cached record (90 = 90, no orphans).
- **The existing tools couldn't have found or fixed these gaps:**
  - `detect-alias-gaps` doesn't scan UEL at all: `TOURNAMENTS` in `scripts/detect_alias_gaps.py` lacks
    `uel`.
  - The off-season channel candidate finder excludes EL by design.
  - The Gap finder lists all 15 correctly: 11 "No clip", 3 "Not scanned", and 1 with only a social
    post. But it can't reach old uploads on high-volume club channels, and it has no way to say "this
    holder simply didn't publish".

---

## 1 Fixture and source mapping

### 1.1 Fixtures

**Provider.** UEL fixtures come from **TheSportsDB** (`TheSportsDBProvider` in
`scripts/fixture_providers.py`). The `COMPETITION_CONFIG["Europa League"]` entry in
`scripts/highlights_common.py` sets `provider: PROVIDER_THESPORTSDB`, `tsdb_league_id: 4481`, and jobs
highlights, standings and tournament groups. Its comment says it was switched on **2026-11-29**.

The earlier notes still hold for the other providers:
- football-data's free tier answers 403 for the Europa League;
- API-Sports' free plan covers 2022–2024 only (EL is "parked" in `ApiSportsProvider`).

TheSportsDB is the provider added afterwards.

**Season.** The current season is **2026** (2026/27), league phase only so far.

| File | What it holds |
|---|---|
| `tournament-groups/uel/2026.json` | Generated 2026-12-08T18:36Z, `season: 2026`, 144 `groupMatches` (36 clubs × 8 ÷ 2), `matches` empty (no knockouts yet), 1 standings table. The Web Admin and the app read this file |
| `tournament-groups/uel.json` | Byte-identical copy (the flat legacy path) |
| `highlights/thesportsdb-rounds.json` → `"4481"."2026"` | Raw provider rounds: MD1–5 (18 events each, all `FT`) refreshed 2026-11-29T22:25Z; MD6–8 (`NS`) refreshed 2026-12-07T22:36Z. Knockout rounds (16/32/125/150/200) are empty |
| `highlights/uel/2026/matchday-1.json` … `matchday-5.json` | Cached highlight records, 18 per file, 90 in all |
| `highlights/uel/2025/*.json` and `tournament-groups/uel/2025.json` | The 2025/26 archive (189 records, US 100/189). Not audited further |

Status counts: MD1–MD5 18 × `FINISHED` each (**90 finished**), MD6–MD8 18 × `TIMED` each (54
scheduled; MD6 is on 2026-12-10).

### 1.2 US sources mapped to UEL

`sources.json`:
- `competitions["Europa League"]` is `""`: there's no competition channel;
- `broadcasterChannels` has no UEL entry;
- the four US playlists below (with `highlights/discovered-playlists.json` overrides) are all the US
  sources.

| Source | Channel | Playlist ID | Playlist title (`highlights/playlist-owners.json`) | In `rights/2026.json`? |
|---|---|---|---|---|
| TUDN USA | `UCSo19KhHogXxu3sFsOpqrcQ` | `PLbjpW6CPW-cY` | UEFA Europa League 2026/27 | yes: US · TUDN · highlights · **approved** (2026-11-29) |
| TUDN USA | same | `PLcE9NeEBOTA8` | Resúmenes UEFA Europa League 2026/27 | yes (same entry) |
| TUDN USA | same | `PLKl0099ohpvEo_T-iaq1lFbPDxVq2txdy` | UEFA Europa League 2025/26 (also holds early 2026/27 uploads) | **no**: configured in `sources.json` but not listed in the registry entry |
| CBS Sport Golazo | `UCET00YnetHT7tOpu12v8jxg` | `PLkwBiY2Dq-oYudAQQWU3ene4op723wpxg` | Europa League: Extended Highlights \| CBS Sports Golazo | **no**: the registry has only "CBS / Paramount+ · live · unverified", with no channels |

**Title gate for these playlists.** Tier-4 broadcaster playlists skip the title allowlist, but
`BROADCASTER_PLAYLIST_REQUIRED_TERMS["Europa League"] = ["highlights"]`. A UEL playlist clip must say
"highlights", which keeps TUDN's MINI RESUMEN shorts and goal clips out.

**Other UEL sources (not US).**
- TNT Sports Football `PLRlbVVd4wIDU`: GB/IE, approved.
- DAZN Football `PLXhdA6kkbl90` and `PLY1Gs5nP686dk0Avx-LSiwZQPDgROldsK`: CA/NZ, approved 2026-12-04.
- Club channels from `sources.json` `teams`: **16 of the 36 UEL clubs have one** (Milan, Sparta,
  Bournemouth, Leverkusen, Celtic, Palace, Juventus, Lyon, Marseille, Olympiakos, Celta, Real
  Sociedad, Union SG, Benfica, Sunderland, Hoffenheim; see section 5 for the ones that matter).
  Rennes has only a Ligue 1 team playlist and no channel ID.

**Source health (`reports/source-health/2026/latest.json`, 2026-12-07).**
- **TUDN `PLbjpW6CPW-cY`:** newest upload 11-26; 42 recent uploads, 18 passing; region sample 10/10
  US-only.
- **TUDN `PLcE9NeEBOTA8`:** 34 items, 10/10 passing.
- **TUDN `PLKl…txdy`:** newest upload 10-22.
- **CBS `PLkwBiY2…`:** newest upload **2026-11-05**, 0 recent uploads.
- **Registry findings:**
  - "CBS / Paramount+" is `UNVERIFIED`;
  - TUDN's uploads feed `UUSo19KhHogXxu3sFsOpqrcQ` is flagged `MISSING_SOURCE`, with a proposal whose
    samples are mostly Liga MX.

## 2 UEL US table

**Totals.**
- **Finished matches:** 90 (MD1–MD5).
- **US-covered: 75 = 83.3%.** That's 75/90 by the `country_coverage.py` formula; the admin rounds it to 83%. It matches `reports/country-coverage.json`: `uel.playable.US = 75`, `finished = 90`.
  - 66 have a TUDN USA clip (`allowed: PR/US`);
  - 9 more have only a club channel's region-free clip (`{}`): Sunderland v AZ, Hoffenheim v Lyon, Lillestrøm v Real Sociedad, Beşiktaş v Palace, Sparta v Bournemouth, AZ v Juventus, Celta v Union SG, Sunderland v Dinamo Zagreb, Juventus v Omonia.
- **Missing: 15 = 16.7%.**

Per matchday (US covered/finished): MD1 15/18, MD2 13/18, MD3 16/18, MD4 15/18, MD5 16/18.

**Other countries, for context** (same formula): GB 37, IE 37, CA 57, ES 30, FR 30 of 90. Not audited here.

Clip labels:
- **TUDN:** region `PR/US`, from the TUDN playlists;
- **TNT:** GB/IE;
- **DAZN:** CA/NZ;
- **club channel:** a tier-1 clip from a club's channel;
- **everywhere:** region `{}`.

| MD | Date | Match ID | Home | Away | Score | US | US-playable clips | Other clips |
|---|---|---|---|---|---|---|---|---|
| 1 | 2026-09-16 | 1002594942 | Omonia Nicosia | RC Celta de Vigo | 1-0 | yes | TUDN (PR/US), club channel (everywhere) | - |
| 1 | 2026-09-16 | 1002594946 | Ararat-Armenia | AC Sparta Praha | 1-4 | yes | TUDN (PR/US), club channel (everywhere) | DAZN (CA/NZ) |
| 1 | 2026-09-16 | 1002594839 | Bayer 04 Leverkusen | Celje | 2-0 | yes | TUDN (PR/US) | DAZN (CA/NZ) |
| 1 | 2026-09-16 | 1002594868 | AC Milan | Sport Lisboa e Benfica | 0-2 | **missing** | - | DAZN (CA/NZ), TNT (GB/IE) |
| 1 | 2026-09-16 | 1002594889 | PAE Olympiakos SFP | Jagiellonia Białystok | 2-1 | yes | TUDN (PR/US) | DAZN (CA/NZ) |
| 1 | 2026-09-16 | 1002594892 | Anderlecht | Olympique Lyonnais | 1-2 | yes | TUDN (PR/US) | DAZN (CA/NZ) |
| 1 | 2026-09-16 | 1002594898 | Hapoel Be'er Sheva | GNK Dinamo Zagreb | 0-0 | yes | TUDN (PR/US) | DAZN (CA/NZ) |
| 1 | 2026-09-16 | 1002594917 | SK Sturm Graz | Stade Rennais FC 1901 | 0-0 | yes | TUDN (PR/US) | DAZN (CA/NZ) |
| 1 | 2026-09-16 | 1002594928 | Sunderland AFC | AZ Alkmaar | 1-0 | yes | club channel (everywhere) | TNT (GB/IE) |
| 1 | 2026-09-17 | 1002594923 | Levski Sofia | FC Red Bull Salzburg | 0-1 | yes | TUDN (PR/US) | DAZN (CA/NZ) |
| 1 | 2026-09-17 | 1002594932 | OFI | TSG 1899 Hoffenheim | 2-0 | yes | TUDN (PR/US) | DAZN (CA/NZ) |
| 1 | 2026-09-17 | 1002594817 | Crystal Palace FC | Lech Poznań | 4-0 | **missing** | - | DAZN (CA/NZ), TNT (GB/IE) |
| 1 | 2026-09-17 | 1002594851 | Celtic FC | Ferencváros TC | 1-3 | **missing** | - | DAZN (CA/NZ), TNT (GB/IE) |
| 1 | 2026-09-17 | 1002594855 | Lillestrøm | Torreense | 1-2 | yes | TUDN (PR/US) | DAZN (CA/NZ) |
| 1 | 2026-09-17 | 1002594873 | Juventus FC | NEC Nijmegen | 5-0 | yes | TUDN (PR/US) | DAZN (CA/NZ) |
| 1 | 2026-09-17 | 1002594880 | Real Sociedad de Fútbol | AFC Bournemouth | 1-2 | yes | TUDN (PR/US), club channel (everywhere) | TNT (GB/IE) |
| 1 | 2026-09-17 | 1002594885 | Beşiktaş JK | Olympique de Marseille | 4-1 | yes | TUDN (PR/US) | DAZN (CA/NZ) |
| 1 | 2026-09-17 | 1002594903 | Viktoria Plzeň | Royale Union Saint-Gilloise | 0-3 | yes | TUDN (PR/US) | DAZN (CA/NZ) |
| 2 | 2026-10-15 | 1002594820 | Olympique Lyonnais | Crystal Palace FC | 3-2 | yes | TUDN (PR/US) | DAZN (CA/NZ), TNT (GB/IE) |
| 2 | 2026-10-15 | 1002594841 | AZ Alkmaar | Hapoel Be'er Sheva | 2-1 | yes | TUDN (PR/US) | - |
| 2 | 2026-10-15 | 1002594860 | Lech Poznań | Bayer 04 Leverkusen | 0-4 | yes | TUDN (PR/US) | - |
| 2 | 2026-10-15 | 1002594905 | FC Red Bull Salzburg | AC Milan | 0-4 | yes | TUDN (PR/US) | DAZN (CA/NZ) |
| 2 | 2026-10-15 | 1002594915 | AC Sparta Praha | Lillestrøm | 1-1 | yes | TUDN (PR/US), club channel (everywhere) | - |
| 2 | 2026-10-15 | 1002594938 | Royale Union Saint-Gilloise | Real Sociedad de Fútbol | 1-1 | yes | TUDN (PR/US), club channel (everywhere) | - |
| 2 | 2026-10-15 | 1002594951 | Celje | Omonia Nicosia | 0-3 | yes | TUDN (PR/US) | - |
| 2 | 2026-10-15 | 1002594954 | Torreense | Sunderland AFC | 1-2 | yes | TUDN (PR/US), club channel (everywhere) | TNT (GB/IE) |
| 2 | 2026-10-15 | 1002594815 | AFC Bournemouth | SK Sturm Graz | 3-0 | **missing** | - | TNT (GB/IE) |
| 2 | 2026-10-15 | 1002594825 | Olympique de Marseille | PAE Olympiakos SFP | 0-1 | yes | TUDN (PR/US) | - |
| 2 | 2026-10-15 | 1002594830 | Stade Rennais FC 1901 | OFI | 2-1 | yes | TUDN (PR/US) | - |
| 2 | 2026-10-15 | 1002594833 | TSG 1899 Hoffenheim | Beşiktaş JK | 2-3 | **missing** | - | - |
| 2 | 2026-10-15 | 1002594845 | Sport Lisboa e Benfica | Celtic FC | 4-1 | **missing** | - | TNT (GB/IE) |
| 2 | 2026-10-15 | 1002594859 | Jagiellonia Białystok | Ararat-Armenia | 3-1 | yes | TUDN (PR/US) | - |
| 2 | 2026-10-15 | 1002594866 | NEC Nijmegen | Levski Sofia | 1-1 | **missing** | - | - |
| 2 | 2026-10-15 | 1002594878 | RC Celta de Vigo | Juventus FC | 1-2 | yes | TUDN (PR/US), club channel (ES/FR/IE/US), club channel (everywhere) | - |
| 2 | 2026-10-15 | 1002594910 | GNK Dinamo Zagreb | Anderlecht | 1-0 | yes | TUDN (PR/US) | - |
| 2 | 2026-10-15 | 1002594925 | Ferencváros TC | Viktoria Plzeň | 2-1 | **missing** | - | - |
| 3 | 2026-10-22 | 1002594862 | Lech Poznań | Sunderland AFC | 1-1 | yes | TUDN (PR/US), club channel (everywhere) | TNT (GB/IE) |
| 3 | 2026-10-22 | 1002594872 | Juventus FC | Stade Rennais FC 1901 | 2-2 | yes | TUDN (PR/US), club channel (everywhere) | - |
| 3 | 2026-10-22 | 1002594909 | GNK Dinamo Zagreb | NEC Nijmegen | 2-4 | yes | TUDN (PR/US) | - |
| 3 | 2026-10-22 | 1002594916 | SK Sturm Graz | Olympique de Marseille | 1-0 | yes | TUDN (PR/US) | DAZN (CA/NZ) |
| 3 | 2026-10-22 | 1002594927 | Ferencváros TC | Torreense | 4-1 | yes | TUDN (PR/US) | - |
| 3 | 2026-10-22 | 1002594933 | OFI | Bayer 04 Leverkusen | 0-2 | yes | TUDN (PR/US) | DAZN (CA/NZ) |
| 3 | 2026-10-22 | 1002594939 | Royale Union Saint-Gilloise | Hapoel Be'er Sheva | 4-0 | yes | TUDN (PR/US), club channel (everywhere) | - |
| 3 | 2026-10-22 | 1002594944 | Ararat-Armenia | AZ Alkmaar | 0-4 | yes | TUDN (PR/US) | - |
| 3 | 2026-10-22 | 1002594812 | AFC Bournemouth | AC Milan | 3-0 | yes | TUDN (PR/US), club channel (everywhere) | TNT (GB/IE) |
| 3 | 2026-10-22 | 1002594832 | TSG 1899 Hoffenheim | Olympique Lyonnais | 3-0 | yes | club channel (everywhere) | - |
| 3 | 2026-10-22 | 1002594849 | Celtic FC | RC Celta de Vigo | 1-2 | yes | TUDN (PR/US), club channel (everywhere) | TNT (GB/IE) |
| 3 | 2026-10-22 | 1002594853 | Lillestrøm | Real Sociedad de Fútbol | 0-6 | yes | club channel (everywhere) | - |
| 3 | 2026-10-22 | 1002594858 | Jagiellonia Białystok | Anderlecht | 0-3 | **missing** | - | - |
| 3 | 2026-10-22 | 1002594884 | Beşiktaş JK | Crystal Palace FC | 2-2 | yes | club channel (everywhere) | TNT (GB/IE) |
| 3 | 2026-10-22 | 1002594891 | PAE Olympiakos SFP | AC Sparta Praha | 1-0 | yes | TUDN (PR/US), club channel (everywhere) | - |
| 3 | 2026-10-22 | 1002594902 | Viktoria Plzeň | Levski Sofia | 1-2 | yes | TUDN (PR/US) | - |
| 3 | 2026-10-22 | 1002594940 | Omonia Nicosia | Sport Lisboa e Benfica | 1-4 | **missing** | - | DAZN (CA/NZ) |
| 3 | 2026-10-22 | 1002594950 | Celje | FC Red Bull Salzburg | 2-2 | yes | TUDN (PR/US) | - |
| 4 | 2026-11-04 | 1002594828 | Stade Rennais FC 1901 | PAE Olympiakos SFP | 0-0 | yes | TUDN (PR/US) | - |
| 4 | 2026-11-05 | 1002594816 | Crystal Palace FC | TSG 1899 Hoffenheim | 1-1 | yes | TUDN (PR/US), club channel (everywhere) | TNT (GB/IE) |
| 4 | 2026-11-05 | 1002594854 | Lillestrøm | Viktoria Plzeň | 0-1 | yes | TUDN (PR/US) | - |
| 4 | 2026-11-05 | 1002594867 | NEC Nijmegen | Omonia Nicosia | 3-1 | yes | TUDN (PR/US) | - |
| 4 | 2026-11-05 | 1002594869 | AC Milan | Ferencváros TC | 0-2 | yes | TUDN (PR/US), club channel (everywhere) | TNT (GB/IE) |
| 4 | 2026-11-05 | 1002594881 | Real Sociedad de Fútbol | Olympique Lyonnais | 1-1 | yes | TUDN (PR/US) | DAZN (CA/NZ) |
| 4 | 2026-11-05 | 1002594894 | Anderlecht | FC Red Bull Salzburg | 2-0 | yes | TUDN (PR/US) | DAZN (CA/NZ) |
| 4 | 2026-11-05 | 1002594912 | AC Sparta Praha | AFC Bournemouth | 1-3 | yes | club channel (everywhere) | DAZN (CA/NZ), TNT (GB/IE) |
| 4 | 2026-11-05 | 1002594921 | Levski Sofia | Jagiellonia Białystok | 1-0 | **missing** | - | - |
| 4 | 2026-11-05 | 1002594836 | Bayer 04 Leverkusen | Olympique de Marseille | 0-1 | yes | TUDN (PR/US) | DAZN (CA/NZ) |
| 4 | 2026-11-05 | 1002594840 | AZ Alkmaar | Juventus FC | 1-2 | yes | club channel (everywhere) | TNT (GB/IE) |
| 4 | 2026-11-05 | 1002594846 | Sport Lisboa e Benfica | Lech Poznań | 3-1 | **missing** | - | DAZN (CA/NZ) |
| 4 | 2026-11-05 | 1002594850 | Celtic FC | Beşiktaş JK | 3-2 | yes | TUDN (PR/US) | DAZN (CA/NZ), TNT (GB/IE) |
| 4 | 2026-11-05 | 1002594879 | RC Celta de Vigo | Royale Union Saint-Gilloise | 1-2 | yes | club channel (everywhere) | - |
| 4 | 2026-11-05 | 1002594899 | Hapoel Be'er Sheva | OFI | 0-2 | yes | TUDN (PR/US) | - |
| 4 | 2026-11-05 | 1002594919 | SK Sturm Graz | Celje | 2-3 | **missing** | - | - |
| 4 | 2026-11-05 | 1002594930 | Sunderland AFC | GNK Dinamo Zagreb | 0-2 | yes | club channel (everywhere) | TNT (GB/IE) |
| 4 | 2026-11-05 | 1002594955 | Torreense | Ararat-Armenia | 3-2 | yes | TUDN (PR/US) | - |
| 5 | 2026-11-26 | 1002594827 | Olympique de Marseille | Levski Sofia | 1-0 | yes | TUDN (PR/US) | DAZN (CA/NZ) |
| 5 | 2026-11-26 | 1002594876 | RC Celta de Vigo | AFC Bournemouth | 1-2 | yes | TUDN (PR/US), club channel (everywhere) | TNT (GB/IE) |
| 5 | 2026-11-26 | 1002594886 | Beşiktaş JK | Hapoel Be'er Sheva | 2-1 | yes | TUDN (PR/US) | - |
| 5 | 2026-11-26 | 1002594890 | PAE Olympiakos SFP | AC Milan | 2-4 | yes | TUDN (PR/US), club channel (everywhere) | TNT (GB/IE) |
| 5 | 2026-11-26 | 1002594900 | Viktoria Plzeň | Sport Lisboa e Benfica | 4-0 | yes | TUDN (PR/US) | - |
| 5 | 2026-11-26 | 1002594907 | FC Red Bull Salzburg | Ararat-Armenia | 2-0 | yes | TUDN (PR/US) | - |
| 5 | 2026-11-26 | 1002594908 | GNK Dinamo Zagreb | Bayer 04 Leverkusen | 0-2 | yes | TUDN (PR/US) | DAZN (CA/NZ) |
| 5 | 2026-11-26 | 1002594937 | Royale Union Saint-Gilloise | Lech Poznań | 2-2 | yes | TUDN (PR/US), club channel (everywhere) | - |
| 5 | 2026-11-26 | 1002594818 | Crystal Palace FC | Real Sociedad de Fútbol | 2-1 | yes | TUDN (PR/US), club channel (everywhere) | TNT (GB/IE) |
| 5 | 2026-11-26 | 1002594822 | Olympique Lyonnais | Lillestrøm | 0-0 | yes | TUDN (PR/US) | DAZN (CA/NZ) |
| 5 | 2026-11-26 | 1002594834 | TSG 1899 Hoffenheim | SK Sturm Graz | 3-1 | yes | TUDN (PR/US) | - |
| 5 | 2026-11-26 | 1002594864 | NEC Nijmegen | Stade Rennais FC 1901 | 3-1 | **missing** | - | - |
| 5 | 2026-11-26 | 1002594875 | Juventus FC | Omonia Nicosia | 4-1 | yes | club channel (everywhere) | TNT (GB/IE) |
| 5 | 2026-11-26 | 1002594914 | AC Sparta Praha | AZ Alkmaar | 2-4 | yes | TUDN (PR/US) | - |
| 5 | 2026-11-26 | 1002594926 | Ferencváros TC | Celje | 0-0 | yes | TUDN (PR/US) | - |
| 5 | 2026-11-26 | 1002594929 | Sunderland AFC | Jagiellonia Białystok | 1-1 | yes | TUDN (PR/US), club channel (everywhere) | TNT (GB/IE) |
| 5 | 2026-11-26 | 1002594935 | OFI | Anderlecht | 1-3 | **missing** | - | - |
| 5 | 2026-11-26 | 1002594952 | Torreense | Celtic FC | 1-2 | yes | TUDN (PR/US), club channel (everywhere) | TNT (GB/IE) |

**Scheduled (54, not yet played; not counted):**

- MD6 (2026-12-10): Olympique de Marseille v RC Celta de Vigo; Stade Rennais FC 1901 v GNK Dinamo Zagreb; AZ Alkmaar v SK Sturm Graz; Jagiellonia Białystok v Crystal Palace FC; Anderlecht v TSG 1899 Hoffenheim; Hapoel Be'er Sheva v Juventus FC; Omonia Nicosia v Celtic FC; Ararat-Armenia v NEC Nijmegen; Celje v PAE Olympiakos SFP; AFC Bournemouth v Viktoria Plzeň; Olympique Lyonnais v Royale Union Saint-Gilloise; Bayer 04 Leverkusen v Beşiktaş JK; Sport Lisboa e Benfica v OFI; Lech Poznań v Ferencváros TC; AC Milan v Sunderland AFC; Real Sociedad de Fútbol v Torreense; FC Red Bull Salzburg v AC Sparta Praha; Levski Sofia v Lillestrøm
- MD7 (2027-01-21): Lillestrøm v AFC Bournemouth; Jagiellonia Białystok v Olympique Lyonnais; NEC Nijmegen v Sport Lisboa e Benfica; Real Sociedad de Fútbol v Viktoria Plzeň; Beşiktaş JK v Royale Union Saint-Gilloise; PAE Olympiakos SFP v TSG 1899 Hoffenheim; SK Sturm Graz v OFI; Ferencváros TC v Juventus FC; Ararat-Armenia v Celje; Crystal Palace FC v AC Sparta Praha; Stade Rennais FC 1901 v Omonia Nicosia; Bayer 04 Leverkusen v FC Red Bull Salzburg; AZ Alkmaar v GNK Dinamo Zagreb; Celtic FC v Olympique de Marseille; Lech Poznań v Torreense; Anderlecht v Sunderland AFC; Hapoel Be'er Sheva v RC Celta de Vigo; Levski Sofia v AC Milan
- MD8 (2027-01-28): AFC Bournemouth v Hapoel Be'er Sheva; Olympique Lyonnais v Bayer 04 Leverkusen; Olympique de Marseille v Anderlecht; TSG 1899 Hoffenheim v Ferencváros TC; Sport Lisboa e Benfica v AZ Alkmaar; AC Milan v Ararat-Armenia; Juventus FC v Real Sociedad de Fútbol; RC Celta de Vigo v Lillestrøm; Viktoria Plzeň v Jagiellonia Białystok; FC Red Bull Salzburg v Crystal Palace FC; GNK Dinamo Zagreb v SK Sturm Graz; AC Sparta Praha v Stade Rennais FC 1901; Sunderland AFC v Levski Sofia; OFI v Lech Poznań; Royale Union Saint-Gilloise v Celtic FC; Omonia Nicosia v Beşiktaş JK; Celje v NEC Nijmegen; Torreense v PAE Olympiakos SFP

## 3 Bucket counts with examples

| Bucket | US gaps | Alias would fix | Matches |
|---|---|---|---|
| no-title-match | **0** | – | – |
| matched-but-filtered | **0** | – | – |
| truly-absent: the US source has nothing for the match | **15** | 0 | all 15 below |
| truly-absent: no US source mapped | 0 | – | – |
| **Total** | **15** | **0** | |

The 15 truly-absent gaps split three ways. This partition explains the cause; each match is still in
exactly one bucket.

| Group | Count | What it means |
|---|---|---|
| **A** Registry club channel very likely has it | 4 | A club already in `sources.json` posts region-free UEL highlights (linked for later matchdays), but nothing was found for MD1/MD2 (section 5) |
| **B** Clips exist, but only for other countries | 3 | TNT (GB/IE) or DAZN (CA/NZ) only; no US-playable source known |
| **C** No video anywhere | 8 | No highlight in any cached or scanned source, for any country |

**Missing US matches.** "Other clips" are cached clips that don't play in the US. For "Gap finder 12-07",
see section 4.

| # | Match ID | MD | Match | Group | Other clips | Gap finder 12-07 | Why it is truly-absent |
|---|---|---|---|---|---|---|---|
| 1 | 1002594868 | 1 | AC Milan 0-2 Benfica | A | TNT GB/IE, DAZN CA/NZ | not scanned (Milan uploads) | No TUDN/CBS clip names either team. Milan's channel posts `{}` UEL highlights (MD3–5 linked) but its uploads feed hasn't been read yet |
| 2 | 1002594817 | 1 | Crystal Palace 4-0 Lech Poznań | A | TNT, DAZN | not scanned (Palace uploads) | Same; Palace's channel posts `{}` UEL highlights (MD3–5 linked) |
| 3 | 1002594851 | 1 | Celtic 1-3 Ferencváros | A | TNT, DAZN | no clip | Celtic's channel posts `{}` "Match Highlights" (MD5 linked, MD4 near-miss) but nothing for MD1 within reach |
| 4 | 1002594845 | 2 | Benfica 4-1 Celtic | A | TNT | no clip | Same Celtic reach issue; Benfica's channel (scanned 12-06) has nothing |
| 5 | 1002594815 | 2 | Bournemouth 3-0 Sturm Graz | B | TNT | not scanned (Bournemouth uploads) | No US source; no cached UEL clip has ever come from Bournemouth's channel |
| 6 | 1002594940 | 3 | Omonia 1-4 Benfica | B | DAZN ("Omonoi vs Benfica", matched by the existing `omonoi` alias) | no clip | No US source; Benfica's channel has nothing |
| 7 | 1002594846 | 4 | Benfica 3-1 Lech Poznań | B | DAZN | no clip | Same |
| 8 | 1002594833 | 2 | Hoffenheim 2-3 Beşiktaş | C | none | near-miss, not counted | Only a social post: Hoffenheim's "Danke für Euren Support 💙🤍 … #Hoffenheim #Besiktas #EuropaLeague" (`{}`, under the duration minimum, so `quality: short`). Rightly refused, not a highlight |
| 9 | 1002594866 | 2 | NEC 1-1 Levski Sofia | C | none | no clip | Neither club has a registry channel; probes found both channels (section 4) |
| 10 | 1002594925 | 2 | Ferencváros 2-1 Viktoria Plzeň | C | none | no clip | No channels; re-checked 2026-12-07 22:56 after the `plzen` alias was approved, still nothing |
| 11 | 1002594858 | 3 | Jagiellonia 0-3 Anderlecht | C | none | no clip | No channels; probes found none |
| 12 | 1002594921 | 4 | Levski Sofia 1-0 Jagiellonia | C | none | no clip | No registry channels |
| 13 | 1002594919 | 4 | Sturm Graz 2-3 Celje | C | none | no clip | No channels; probes found none |
| 14 | 1002594864 | 5 | NEC 3-1 Rennes | C | none | no clip | No registry channel for either club. Rennes has only a Ligue 1 team playlist. Also in source health's `missing_match_ids` |
| 15 | 1002594935 | 5 | OFI 1-3 Anderlecht | C | none | no clip | No registry channels; also in source health's `missing_match_ids` |

### no-title-match (0)

The Gap finder records any clip within 14 days of a target that names **one or both** teams, from any
configured source. For the 15 US targets:
- no clip from TUDN or CBS names either team;
- the only other one-team clip is Hoffenheim's social post.

So no "Spurs / Man Utd"-style miss is hiding in a fetched US source. The non-US clips for these matches
all matched: TNT's "Celtic 1-3 Ferencváros", DAZN's "Omonoi vs Benfica" (alias `omonoi` already
there), "Benfica vs Lech Poznań".

**Watch-list of spellings for UEL 2026/27** (current tokens from `team_tokens`):
- **Covered:**
  - `olympiakos` / `olympiacos`;
  - `besiktas` / `beskitas`;
  - `ferencvaros` / `fradi`;
  - `n.e.c`;
  - `be'er sheva` / `beer-sheva`;
  - `plzen` (approved 12-07);
  - `sazlburg`, `torrense`, `omonoi`;
  - accented forms through normalisation (Lillestrøm → `lillestrom`).
- **Not covered, 0 matches affected today:**
  - Greek `Omonoia`;
  - `SLB`;
  - `Jagiellonia Bialystok` in full: the full-name token keeps the `ł`, which normalisation doesn't
    strip, but the `jagiellonia` token already matches;
  - `Spurs`, `Man Utd`, `Betis` and `Fenerbahçe`: those clubs aren't in UEL 2026/27.

The bucket can't see one case: a title in which **both** names use unknown forms. No TUDN title for
the 75 covered matches does that, so this risk is low.

### matched-but-filtered (0)

No US-playable clip was found and then dropped.

| Filter | Checked | Result for the 15 |
|---|---|---|
| `is_highlight_title()` / `required` "highlights" | The UEL title-rule proposals (`title:blocked:mini resumen`, `title:blocked:#shorts`, `title:required:Europa League:TUDN USA`, `title:allowlist:*`) | Their matches are all US-covered already. None of the 15 appears in them |
| region | | TNT/DAZN clips are region-locked by the rights holders, not filtered by the pipeline. They count as "the US source has nothing" |
| embeddable / prune | | No UEL clip removed |
| season / date window | `_raw_fixtures` reads `tournament-groups/uel/2026.json` (`season: 2026`, dated rows); NEAR_MISS 14 days; curated window 7 days | Nothing dropped |
| scoreline / social-post / pre-kickoff guards | | Not triggered for a US-playable clip. The Hoffenheim post isn't a highlight |
| `match_id` join | 90 fixtures FINISHED = 90 records, 0 orphans | none |

### truly-absent (15)

Examples:
- **A:** 1002594868 Milan v Benfica, 1002594817 Palace v Lech.
- **B:** 1002594940 Omonia v Benfica.
- **C:** 1002594866 NEC v Levski, 1002594919 Sturm v Celje, 1002594935 OFI v Anderlecht.

**The pattern.** TUDN publishes highlights of 66 of 90 matches (73%). Club channels' region-free clips
lift the US to 83%. Every miss is a match TUDN didn't publish: three with smaller-club pairings on a
busy night, and Benfica's four, none of which TUDN covered. CBS Sports Golazo, the English-language
rights holder, publishes UEL clips only rarely: no clip for any of the 168 Gap finder targets, newest
playlist upload 2026-11-05. **This is a rights-holder publishing gap, not a bug.**

### Fixture-data problems (reported separately)

None of the 15 gaps comes from fixture data: all have `utcDate`, `FINISHED` and a score, and they join
to their records. Three observations, none costing a match today:
- **Synthetic team IDs.** 27 of 36 clubs have TheSportsDB-derived IDs (`1000xxxxxx`) and empty `tla`
  (192 team slots). Only clubs also known to football-data (Milan 98, Palace 354, …) keep FD IDs. So
  `team_tokens` gets no TLA for most UEL clubs, and Benfica has a different ID here than in the UCL
  files.
- **Probe handles keep non-ASCII letters.** Jagiellonia's guesses `@jagielloniabiałystok…` keep the
  `ł` (`gap_finder.handle_guesses`), so they can't match a real handle.
- **The fixture timestamps are correct.** Kick-off times match TheSportsDB's `strTimestamp` on all 144
  rows. The pre-kickoff guard works for UEL, unlike Copa's undated rows.

## 4 What the existing tools did

### detect-alias-gaps: never looked at UEL

- **Workflow:** `.github/workflows/detect-alias-gaps.yml`, daily at 08:30 UTC.
- **Script:** `scripts/detect_alias_gaps.py` scans `DOMESTIC` (the five leagues) plus
  `TOURNAMENTS = {ucl, euro-cup, world-cup, copa-america}`. **`uel` isn't in the list**, so no UEL
  fixture is ever considered.
- **Scope even if it were added:**
  - it handles only matches with **no clip at all** (`not video_id`), not per-country gaps, so 8 of
    the 15 would be in scope;
  - it proposes only words from the official name (no nicknames or other-language forms);
  - it reads the flat `tournament-groups/{slug}.json`.
- **Last output:** `highlights/alias-candidates.json`, 2026-12-07T21:39:40Z: 0 units, 0 candidates,
  0 flags.
- **Result:** no suggestion, and no admin entry under **Alias Gaps** (`renderAliasGaps`).

### gap-finder: listed all 15 correctly, proposed nothing for them

The workflow is `.github/workflows/gap-finder.yml` (cron `0 9 * * *`); the script is
`scripts/gap_finder.py` and the report is `reports/gap-finder/latest.json`. The admin shows it under
**Countries → Gap finder** (`renderGapFinder`).

Its Europa League × US summary row in each run:

| Run | Units / budget | Stop | Uncovered | No clip | Not scanned | Other |
|---|---|---|---|---|---|---|
| 2026-12-05 17:17Z | 144 / 150 | `scan_budget` | 15 | 7 | 8 | 0 |
| 2026-12-06 17:14Z | 139 / 150 | `scan_budget` | 15 | 9 | 6 | 0 |
| 2026-12-07 21:57Z | 139 / 150 | `scan_budget` | 15 | 11 | 3 | 1 (Hoffenheim post, seen but `short`, so not counted) |

- **What it read:**
  - all four US playlists and the TNT/DAZN playlists on 2026-12-05;
  - Benfica's uploads on 12-06;
  - Celtic's and Hoffenheim's uploads on 12-07.
  Its TUDN near-misses span September to November in all three TUDN playlists, so it reached
  matchday 1.
- **What it hasn't read yet:** Milan's (`UUKcx1uK38H4AOkmfv4ywlrg`), Palace's
  (`UUWB9N0012fG6bGyj486Qxmg`) and Bournemouth's (`UUeOCuVSSweaEj6oVtJZEKQw`) uploads. These are the 3
  "Not scanned" gaps. The 150-unit budget rotates through 88–122 planned sources, never-scanned ones
  first.
- **Proposals:** none of the 8 current proposals touches a US gap. All are UEL title rules or one alias,
  for GB/IE/CA/ES/FR:
  - **Lyon channel allowlist:** recovers FR 3, GB/IE/ES 1;
  - **`mini resumen` blocklist:** recovers 1: Lillestrøm v Plzeň, whose TUDN MINI RESUMEN is `{}`;
  - **Celtic allowlist:** ES/FR 1;
  - **Marseille allowlist:** GB/IE/ES/FR 1;
  - **`gones` allowlist:** FR 1;
  - **`#shorts` blocklist:** 0;
  - **TUDN required term:** 0;
  - **`alias:Viktoria Plzeň:plzen`:** 0 recovered. Approved in the admin 2026-12-07 22:37:13Z
    (`team-aliases.json` `_changed`). It re-opened Ferencváros v Plzeň (re-checked 22:56, no gain).
- **Channel probes (12-05):**
  - **Found:** Levski (`UCSbzHLujwwTcJTIctlYl3ug` "LEVSKI", 11 subscribers), NEC
    (`UC6ZHQZAAVd-nf3EjbfIm7Og` "NEC OFFICIAL", 641) and OFI (`UCPe9NEhUi2aauZcgKy49ETA` "OFI 1925
    official", 0). They were listed in that day's `channels_found`, but the probe reads only
    `PROBE_PAGES = 2` upload pages and saw no near-miss, so no channel proposal was made.
  - **Not found:** Anderlecht, Celje, Salzburg, Sturm, Plzeň, Ararat, Beşiktaş, Ferencváros, Dinamo,
    Hapoel, Jagiellonia, Rennes, AZ.
- **Dismissals:**
  - `gap-rejections.json` doesn't exist on `origin/main`: **nothing has been dismissed**.
  - `alias-rejections.json` holds only `1. FC Union Berlin: ["1. fc"]` and `Eintracht Frankfurt:
    ["eintracht"]`: no UEL rejection.

### Quota: no job stopped before reaching UEL

- **The shared tracker** `highlights/quota-tracker.json` stores only the current Pacific day's total:
  `2026-12-08`, 31 units at 15:01Z. It keeps no per-job split. The daily maxima in its git history:
  - **8,000** (the fetch's `INCREMENTAL_CAP`) on 11-21, 11-22, 11-29, 12-04, 12-05 and 12-06;
  - 336 on 12-07.

  Under `quota-config.json` (daily limit 10,000, fetch reserve 6,000), other jobs still had about
  2,000 units on those days.
- **Per job, from each job's own report:**
  - **Gap finder:** stopped on its **own** 150-unit budget (`scan_budget`) in all three runs, never on
    the daily limit. That is why the three uploads feeds above are still unscanned.
  - **Source health:** 275 / 500, not partial.
  - **detect-alias-gaps:** 0 units.
  - **Alternatives pass** (inside the fetch): **reached all 15**. Each has `alternatives.sources =
    c4e8850582` (the current UEL fingerprint) and `last` 2026-12-05, or 2026-12-07 for Ferencváros v
    Plzeň. Checks: 4 for the TNT/DAZN-covered ones, 1 for the no-clip ones. Their `clubs` lists show
    that Milan's, Palace's, Celtic's, Benfica's, Bournemouth's and Hoffenheim's channels were searched.

### Why each gap remained

- **Group C (8):** nothing to find. TUDN and CBS posted nothing, and no club channel in the registry or
  found by probes showed a highlight. Nothing can fix them until a publisher appears.
- **Group B (3):** the only clips are GB/IE- or CA/NZ-locked. No US publisher exists for them, and no
  tool has a fix.
- **Group A (4):** both the alternatives pass and the Gap finder read club uploads feeds newest-first,
  capped at `MAX_YT_PAGES = 10` pages (500 uploads), stopping early at the oldest target date. UEL was
  switched on 2026-11-29, so the first club-channel searches happened 10–11 weeks after MD1 (09-16/17)
  and 6–7 weeks after MD2 (10-15). A high-volume channel's September clip is most likely past page 10
  by then. The cached clips fit this exactly:
  - Milan's channel clips link for MD3 (10-22), MD4 and MD5, but not MD1 (Milan v Benfica) or MD2
    (Salzburg v Milan, which is also uncovered in GB/IE/ES/FR);
  - Palace's link for MD3–5, but not MD1 (v Lech) or MD2 (Lyon v Palace, uncovered in ES/FR);
  - Celtic's for MD4 (near-miss) and MD5 only;
  - lower-volume club channels (Celta, Sparta, Sunderland, Real Sociedad) did link MD1 clips.

  **This is inferred:** the uploads pages aren't cached, so the clips' existence isn't proven.
  `gap_finder.py`'s own module notes already say a 10-page uploads search "can't reach a season back".

## 5 Registry channels that could fill gaps

Cached data only. "Registry" means channels already in `sources.json` (any competition or country) or
in `rights/2026.json`.

| Channel (registry use) | US-playable UEL evidence in the cache | Gaps it could fill | Verdict |
|---|---|---|---|
| **AC Milan** `UCKcx1uK38H4AOkmfv4ywlrg` (team channel, Serie A) | 3 linked `{}` clips: "Highlights Europa League \| Bournemouth 3-0 Milan…" (10-22), "…Milan 0-2 Ferencváros" (11-05), "Olympiacos-Milan 2-4" (11-26) | #1 Milan v Benfica | **Likely.** Needs a reach past page 10 or a UEL club playlist (section 7) |
| **Crystal Palace** `UCWB9N0012fG6bGyj486Qxmg` (team channel, PL) | 3 linked `{}`: "MATETA SCORES ON RETURN…" (10-23), "KAMADA EQUALISES LATE…" (11-06), "FRANKS FIRST WIN…" (11-27) | #2 Palace v Lech | **Likely**, same caveat |
| **Celtic** `UCBN-bb-hE7jYlcp4exwXRsQ` (team channel) | 1 linked `{}` ("Match Highlights \| Torreense v Celtic (27/11/26)") + near-miss `{}` "Unique Angle: Celtic 3-2 Beşiktaş…" | #3 Celtic v Ferencváros, #4 Benfica v Celtic | **Likely**, same caveat |
| TSG Hoffenheim `UCYnzpk_ECf4E2QWc9DBWjBQ` (team channel, Bundesliga) | 1 linked `{}` (Hoffenheim 3-0 Lyon, MD3) | #8 Hoffenheim v Beşiktaş | **No.** The scan reached 10-15 (it saw that day's post); no highlight was posted |
| SL Benfica `UC8zrah5cNf2c3jKKeD_Z3fw` (team channel) | none: no UEL clip from it anywhere | #1, #4, #6, #7 | **No** (scanned 12-06) |
| AFC Bournemouth `UCeOCuVSSweaEj6oVtJZEKQw` (team channel, PL) | none (its UEL matches were covered by opponents' channels) | #5 | **Unlikely**; will be scanned in the rotation |
| Stade Rennais (registry has Ligue 1 team playlist `PLHVmPzdSM8UPTFQGyjHI4mi9fetRwYB7q`, **no channel ID**) | 2 `{}` Ligue 1 tier-1 clips cached | #14 NEC v Rennes | **Unknown.** Its channel isn't a UEL source; adding the playlist owner's channel ID would let it be checked |
| CBS Sports Golazo `UCET00YnetHT7tOpu12v8jxg` (UCL, Serie A playlists; US-only clips) | UEL playlist configured, but 0 UEL 2026/27 clips cached and 0 near-misses for any target; newest upload 11-05 | none from the cache | **No evidence.** Whether its uploads feed has unplaylisted UEL clips can't be told from the cache |
| TUDN USA uploads `UUSo19KhHogXxu3sFsOpqrcQ` (flagged `MISSING_SOURCE`) | samples are Liga MX and already-covered UEL matches | none for MD1–5 (a high-volume feed can't reach back) | **Forward-looking only:** it might catch an unplaylisted MD6+ upload |
| TNT Sports `UC4i_9WvfPRTuRWEaWyfKuFw`, DAZN `UCSZ21xyG8w_33KriMM69IxQ` | GB/IE- and CA/NZ-locked | none for the US | **No** |

Other registry club channels post region-free UEL highlights but have no US gap: Sparta, Celta,
Real Sociedad, Union SG, Sunderland and Juventus.

**Answer to "how many need a channel":**
- **4** could be filled by registry channels already configured (Milan 1, Palace 1, Celtic 2), once
  the old uploads are reachable;
- **1** more may be fillable if Rennes' channel ID is added (no evidence);
- **0** by an alias;
- **10 have no fill known:**
  - 7 of the 8 Group C matches (all but NEC v Rennes): no video anywhere;
  - the 3 Group B matches: Bournemouth v Sturm (Bournemouth's channel is unlikely to help) and the 2
    Benfica matches with CA-only clips.

4 + 1 + 10 = 15.

## 6 Semi-automatic process proposal

**Design rule.** Detect from the cache, propose with evidence, and let a person decide in the Web Admin.
Nothing is applied automatically, no `search.list` call is added, no budget or cap is raised, and
there's no in-season candidate finder. Every step is keyed by (competition, country) from
`reports/country-coverage.json`, so nothing is UEL-specific.

### 6.1 Cache-only detection, per competition and country (0 units)

The first half of the Gap finder already does this: `collect_targets` reads the coverage report, the
fixtures (`_raw_fixtures` / `fixture_index`) and the cached `region`s, and builds the
match × uncovered-country targets. Proposed additions, all cache-only, in the same report:
1. **A per-target `cause` field** using this report's buckets:
   - `filtered:<rule>` and `alias` when a near-miss exists (as today);
   - `rights_locked:<countries>` when cached clips exist but only for other countries (Group B);
   - `reach_limited:<channel>` when a registry club channel has linked `{}` clips for that competition
     *after* the target date but none for the target, and the target is older than the channel's
     reachable window (Group A);
   - `no_publisher` when every planned source was scanned and nothing names either team (Group C).

   The admin's summary row then shows *why*, not only "No clip".
2. **A `coverage_by_source` count** per (competition, country): matches covered by each source
   (here: TUDN 66, clubs 9). A holder that publishes about 73% then reads as a property of the holder,
   not as a bug.
3. **Run per competition, not as a UEL special case.** Sort targets by (competition, country) with
   live countries first, so a live country's gaps get the budget before testing ones.

### 6.2 Alias suggestions with a confidence score (0 extra units)

Source: the Gap finder's existing `alias` near-misses (already paid for within its 150 units), plus
`detect-alias-gaps` once `uel` is added to `TOURNAMENTS` (section 7, fix 4). Both write proposals to
files the admin already reads:
- `reports/gap-finder/latest.json` `proposals[kind=alias]`;
- `highlights/alias-candidates.json`.

Add to each alias proposal:
- **`confidence` (0–1).** The sum of:
  - 0.30 if, with the alias added, the clip pairs with both teams (`verify_alias.both_teams`);
  - 0.15 for `title_ok`;
  - 0.10 for `in_window`;
  - 0.10 for `score_ok` (counted only when the title carries a scoreline);
  - 0.05 for `after_kickoff`;
  - 0.15 if the alias is a contiguous word sequence of the official name (the `detect_alias_gaps`
    rule);
  - 0.15 × min(distinct evidence clips from distinct sources, 3) / 3.

  Then caps:
  - **0.30 maximum**, and a `collision` flag, when the alias is a word of another tracked team
    (`_team_word_index`), has ≤ 3 characters, or is in `_GENERIC_TEAM_WORDS`;
  - **0.50 maximum** when it comes from a single clip that is a nickname or other-language form.
- **`examples`:** up to 3 titles with source, date and region (the existing `evidence` list).
- **`collision`:** the other teams the word belongs to, plus the matches in the cache that would
  newly pair with the alias. That's a dry run of `team_tokens` over all cached fixtures of that
  competition: no API call.

**Collision watch-list.** Never propose these as single words; the admin shows a red flag:
- `real` (Real Sociedad, Betis, Madrid, Oviedo, Valladolid, Racing);
- `sporting` (Sporting CP, SC Braga);
- `union`: **already a token** of Union SG and shared with 1. FC Union Berlin;
- `olympique` (Lyon, Marseille);
- `milan`: already a token; the index also maps it to Inter;
- `dinamo`, `hapoel`, `sparta`, `viktoria`, `celta`/`celtic` (different words, but one typo apart);
- 2–3-letter forms: `az`, `ol`, `om`, `nec`, `ofi`.

These existing tokens are safe today only because of the both-teams rule and the date windows. The
same dry run should be applied to them once, read-only, and the result reported.

**Admin flow:** unchanged.
- **Approve:** writes the alias to `team-aliases.json` and stamps `_changed[<team>]`. That re-opens the
  team's matches once in the alternatives pass (`ALIASES_CHANGED` / `_changed`).
- **Reject:** appends it to `alias-rejections.json`.
- **Undo:** removes either entry.

### 6.3 Channel suggestions: registry first

This covers Group A, plus a new Group C publisher if one appears. In order:
1. **Registry cross-source (0–30 units/run, within the Gap finder's 150).** For each `reach_limited`
   target, the channel is already in `sources.json`.
   - Give the Gap finder a **resumable uploads cursor**: store `{playlist_id, next_page_token,
     reached_date}` in `latest.json` and continue from it on the next run instead of restarting at
     page 1. A 15–20-page read then spreads over two or three runs at the same daily spend. Nothing
     raises `MAX_YT_PAGES` per run.
   - A clip it finds gets the usual near-miss classification: `pending`, `title_rule`, `alias` and so
     on.
2. **UEL / UCL club season playlists (weekly, within discover-season-playlists' 600).** Extend
   `discover_season_playlists.py` / `playlist_discovery.py` to look for per-competition club playlists
   on registry club channels ("Europa League 2026/27"). It currently skips EL. That's
   `playlists.list`, 1 unit per channel page, about 16–32 units a week for UEL's 16 channel clubs.
   - A found playlist becomes a `teamPlaylists["Europa League"]` proposal, approved in the admin like
     other discovered playlists.
   - A curated playlist needs one page instead of ten, so it fixes the reach problem for good, for the
     matcher and the alternatives pass too.
3. **Registry completion (≤ 1 unit per team).** When a team has a team playlist but no channel ID
   (Rennes), propose the playlist owner's channel as a `channel` card. Take it from
   `highlights/playlist-owners.json` when present. Rennes' `PLHVmPzdSM8UPTFQGyjHI4mi9fetRwYB7q` isn't
   there today, so one `playlists.list?id=` call (1 unit) gets its `channelId`, inside the Gap finder's
   probe allowance.
4. **Handle probes (as today, ≤ 24 units/run).** Fix transliteration (`ł→l`, `ø→o`), and read
   `PROBE_PAGES` with the same resumable cursor, so a found channel (Levski, NEC, OFI) is checked back
   to the target dates before it's discarded.
5. **The off-season candidate finder, last.**
   - `find_channel_candidates.py` keeps its rules: manual, off-season only, its existing `MAX_SEARCHES`
     cap and `find-channel-candidates` budget.
   - Proposed change: let a club with `no_publisher` targets in **any** competition, EL included, be
     one of the flagged teams. It then competes for the same capped slots: no extra `search.list`
     calls, no new schedule.
   - It runs only after steps 1–4 found nothing.

### 6.4 The admin flow (Countries → Gap finder)

| Card | Source | Approve | Dismiss / Reject | Undo |
|---|---|---|---|---|
| Alias (exists) | near-miss + confidence | `team-aliases.json` + `_changed` | `alias-rejections.json` | removes the entry |
| Channel (exists) | probe / registry completion | opens the prefilled Channels edit; a person saves | `gap-rejections.json` `channel:<team>:<id>` | deletes the key |
| Club playlist (new) | season discovery | prefilled `teamPlaylists[comp][team]` edit | `gap-rejections.json` `playlist:<comp>:<team>:<id>` | deletes the key |
| Title rule / window (exist) | near-miss | developer change (link to the rule) | `gap-rejections.json` | deletes the key |
| **Acknowledge "no publisher"** (new, on a summary row or a target) | `cause = no_publisher` or `rights_locked` for ≥ 14 days with every source scanned | – | writes `gap-rejections.json` `absent:<slug>/<season>/<id>:<CC>` with time and note | deletes the key |

**What a dismissal means for coverage numbers.** Today, dismissing changes no percentage; nothing that
computes coverage reads the rejection files (see `COPA_COVERAGE_AUDIT.md` §6). Keep that rule for
honesty: the US UEL figure stays 75/90 = 83%. An acknowledged gap:
- is shown as "acknowledged (no publisher)" and taken out of the **actionable** count only;
- re-opens on its own when the competition's source fingerprint or a club channel of either team
  changes. The same triggers the alternatives pass already uses.

The competition-level "no rights holder" marker that `COPA_COVERAGE_AUDIT.md` recommends (registry
`status: no_holder`) is the one tool that should change a percentage, to "n/a". A per-match "holder
didn't publish" never should.

### 6.5 Quota per day, within existing budgets

| Step | Job (budget in `quota-config.json`) | Units |
|---|---|---|
| 6.1 detection, cause, per-source counts | Gap finder (cache part) | 0 |
| 6.2 confidence, collision dry run | Gap finder / detect-alias-gaps (cache part) | 0 |
| detect-alias-gaps with `uel` added | `detect-alias-gaps` (500) | ≤ about 70 per run while UEL has no-clip matches (7 UEL playlists × ≤ 10 pages, shared page cache), usually far less |
| 6.3.1 resumable cursor | `gap-finder` (150) | no increase: same 150, spent across runs |
| 6.3.2 club season playlists | `discover-season-playlists` (600, weekly) | +16–32 per week |
| 6.3.4 probes | `gap-finder` (within the 150; ≤ 24) | unchanged |
| 6.3.5 candidate finder | `find-channel-candidates` (5,050, manual, off-season) | unchanged cap; EL clubs share its slots |
| **Daily total** | | unchanged: ≤ 150 (Gap finder) + ≤ 70 (alias detector), well within the 10,000 limit. The fetch reserve (6,000) is untouched |

### 6.6 Generality

Nothing above names UEL or the US. The inputs are:
- per (competition, country): `countries.json`, `reports/country-coverage.json` and each competition's
  `sources_for`;
- per club: `sources.json` teams, team playlists and `playlist-owners.json`.

UCL, the domestic leagues and summer tournaments get the same causes, cards and quota. For a summer
tournament (national teams), the club-channel steps are skipped, as the probes already do
(`SUMMER_TOURNAMENT_COMPS`).

## 7 Recommended fixes, smallest first

None of these was made.

1. **No code: record the finding in the registry.** In `rights/2026.json`, a person updates:
   - the US · TUDN entry's notes: "publishes highlights of about 73% of league-phase matches (66/90,
     MD1–5); the rest have none on YouTube";
   - the `PLKl0099ohpvEo_T-iaq1lFbPDxVq2txdy` playlist, which is configured but unlisted;
   - a US · CBS Sports Golazo highlights entry for `PLkwBiY2Dq-oYudAQQWU3ene4op723wpxg` (configured but
     unregistered; status as a person decides).

   This closes the 11 Group B/C gaps as "explained", not "fixed".
2. **No code, 0 units: a manual browser check.** Open AC Milan's, Crystal Palace's and Celtic's YouTube
   channels and look for:
   - "Milan 0-2 Benfica" (2026-09-16);
   - "Crystal Palace 4-0 Lech Poznań" (09-17);
   - "Celtic 1-3 Ferencváros" (09-17);
   - "Benfica 4-1 Celtic" (10-15).

   Note each clip's availability in the US. This confirms or refutes the reach explanation for
   Group A before any code is written. Also look up Stade Rennais' channel ID.
3. **No action: let the Gap finder's rotation reach Milan's, Palace's and Bournemouth's uploads** in
   the next one or two runs. Expect "No clip" for the MD1–2 matches (the same reach limit). This
   closes the "Not scanned" 3.
4. **Small code: add `uel` to `TOURNAMENTS` in `scripts/detect_alias_gaps.py`.** Also make it read
   `tournament-groups/{slug}/{season}.json` when `SEASON_OVERRIDE` is set. Recovers 0 today; it stops
   UEL alias gaps (8 no-clip matches now) from being invisible. About 70 units/run maximum, within its
   500.
5. **Tiny code: transliterate probe handles** in `gap_finder.handle_guesses` (`ł→l`, `ø→o`, other
   non-decomposing letters), with a test.
6. **Registry completion: add Stade Rennais' channel ID** to `sources.json` `teams` (a person, after
   fix 2). It may cover NEC v Rennes. Adding a club channel re-opens that match once (`clubs`).
7. **Medium code: UEL/UCL club season-playlist discovery** (6.3.2), +16–32 units a week within 600.
   The durable fix for Group A (likely 4 US gaps, plus Salzburg v Milan and Lyon v Palace for other
   countries). Make sure a newly approved team playlist re-opens the matches, as a club channel change
   does.
8. **Medium code: Gap finder resumable uploads cursor** (6.3.1), same 150 units. Lets the finder
   *prove* reach-limited clips before discovery runs, and lets probes check found channels (Levski,
   NEC, OFI) back to the target dates.
9. **Medium code: per-target `cause`, `coverage_by_source`, alias `confidence` and `collision`**
   (6.1, 6.2), 0 units.
10. **Larger, needs a product decision: the "Acknowledge – no publisher" card** (6.4), plus the
    competition-level `no_holder` marker shared with the Copa audit. A person decides who may
    acknowledge, and after which scans.
11. **Optional, a person's research:** whether TUDN's uploads feed (`UUSo19KhHogXxu3sFsOpqrcQ`,
    flagged `MISSING_SOURCE`) holds UEL highlights missing from its playlists. If so, add it as a
    `broadcasterChannels["Europa League"]` source with `requiredTerms` ["highlights", "UEFA Europa
    League"]. It can only help with new matches (MD6+), because a high-volume uploads feed can't reach
    back.

**Summary of the 15 US gaps:**
- an alias fixes **0**;
- a channel (already in the registry) probably fixes **4**, unverified; plus **1** possible after
  adding Rennes' channel ID;
- **10** have no known fill:
  - 7 with no video anywhere;
  - 3 with clips locked to GB/IE or CA/NZ.

None of them is a pipeline bug; the US rights holders didn't publish these matches on YouTube.
