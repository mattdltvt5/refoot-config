# Coverage gaps audit: Copa América 2024, Euro 2024, Europa League 2026

Read-only audit, 2026-12-09. Data: the committed cache at `refoot-config` main (`reports/country-coverage.json` generated 2026-12-09T13:26:25Z, the Gap finder report generated 2026-12-07T21:57:48Z). No cache, config or workflow was changed. No YouTube or API-Sports calls were made.

## 1. How the Web Admin computes coverage

The Countries tab doesn't compute anything from the cache itself. It reads `reports/country-coverage.json` (the season copy `reports/country-coverage/{season}.json` first), `countries.json` and `rights/{season}.json`.
The report is rebuilt by every fetch run with `scripts/country_coverage.py`:

- **Competition and season:** for each competition, the latest season folder in `highlights/{slug}/`.
- **Denominator, `finished`:** the FINISHED fixtures, plus any cached match that has a clip.
  - Fixtures come from `highlight_alternatives._raw_fixtures`: `fixtures/{slug}/{season}.json` for leagues, or `tournament-groups/{slug}.json` / `tournament-groups/{slug}/{season}.json` for UCL, UEL and tournaments.
  - Fixtures join to `highlights/{slug}/{season}/*.json` records on `match_id`.
- **Numerator, `playable[cc]`:** the matches with at least one cached clip whose `region` plays in country *cc* (`region_is_playable_in`).
  - `{}` means everywhere, `{"allowed": [...]}` means only those countries, `{"blocked": [...]}` means everywhere except those.
  - A clip with no `region` counts as playable everywhere. There are none of those in the three competitions audited: every clip has region data.
- **A country's cell:** `playable[cc] / finished`.
- **The total row ("All (17)" etc.):** Σ`playable[cc]` ÷ (countries counted × `finished`), over the countries the status filter shows.
  - It leaves out a country that `rights/{season}.json` lists as `no_source` for that competition (`excluded`; shown as n/a).
  - **Hidden countries count in the All filter.**
- **Registry, "23 / 83":** the `approved` entries ÷ all entries in `rights/{season}.json` for the countries shown. It doesn't count matches.

## 2. Summary

| Competition | Finished | Covered in all 17 | **A: no clip anywhere** (A1 no title match / A2 matched but filtered / A3 truly absent) | **B: covered in some countries only** | All-17 total | Live + testing total | Conclusion |
|---|---|---|---|---|---|---|---|
| Copa America 2024 | 32 | 0 | 0 (0 / 0 / 0) | 32 | 15% (13 countries) | 100% (2) | **Mostly regional.** Every match has clips, but all are geo-locked to the US or CA. The 15% is the 11 hidden countries plus no source outside North America. |
| Euro Cup 2024 | 51 | 0 | 0 (0 / 0 / 0) | 51 | 23% (16 countries) | 75% (5) | **Mostly regional.** Every match has clips, all geo-locked to US/CA/GB/IE. FR and the 11 hidden countries are at 0%. |
| Europa League 2026 | 90 | 31 | 8 (0 / 1 / 7) | 51 | 40% (17 countries) | 50% (6) | **Mostly regional, with some sourcing.** 51 matches play in some countries only (mostly the US-only TUDN clip), and 8 have no clip anywhere. There are no missing fixtures. |

Every finished match of the three competitions that some country can't play is in exactly one bucket: A (no clip plays in any of the 17 countries) or B (it plays in at least one). The appendix lists all of them.

**The biggest single driver is the filter, not the cache.** The tab's "All" filter averages over all 17 countries in `countries.json`, and 11 of them are `hidden`: measured only, with no sources researched.

- Hidden countries are 0% for both summer tournaments and 31–33 of 90 for the UEL.
- With the "Live + Testing" filter, Copa is 100% and Euro is 75%. The UEL is 50%.

## 3. Per competition

### Copa America 2024

- **Fixtures:** 32 cached (FINISHED 32).
- **Highlight records:** 32, of which 32 have at least one clip.
- **Denominator:** 32.
- **Clips without a fixture:** 0.
- **FINISHED fixtures with no record:** 0.
- **Excluded (`no_source`):** ES, FR, GB, IE.
- **Clips with no region data:** 0 of 64 cached clips (0 play everywhere). Region data is complete, so no clip is counted as playable just because its region was never checked.

**10 worst countries** (playable / finished; * = excluded from the total as `no_source`):

| Country | Status | Playable | Share |
|---|---|---|---|
| AR | hidden | 0/32 | 0% |
| AT | hidden | 0/32 | 0% |
| AU | hidden | 0/32 | 0% |
| BE | hidden | 0/32 | 0% |
| BR | hidden | 0/32 | 0% |
| CH | hidden | 0/32 | 0% |
| DE | hidden | 0/32 | 0% |
| ES* | testing | 0/32 | 0% |
| FR* | testing | 0/32 | 0% |
| GB* | live | 0/32 | 0% |

All 17: US 100%, CA 100%, GB 0%, IE 0%, ES 0%, FR 0%, DE 0%, IT 0%, PT 0%, NL 0%, BE 0%, CH 0%, AT 0%, MX 0%, BR 0%, AR 0%, AU 0%.

**B, region only (32 matches): where these matches play**

| Plays in | Matches |
|---|---|
| US, CA | 32 |

Clips on these matches, by source (inferred from each clip's stored `region` and its title; the cache doesn't store the source):

| Source | Clips |
|---|---|
| TSN (CA) | 32 |
| Fox Soccer (US) | 31 |
| TUDN USA (US) | 1 |

Examples:

- 2024-06-21 Argentina – Canada: plays in US, CA; missing in 15 (GB, IE, ES, FR, DE, IT, PT, NL, BE, CH, AT, MX, BR, AR, AU). Clips: "Argentina vs. Canada Highlights | 2024 Copa América" [Fox Soccer (US)]; "Argentina vs. Canada Full Highlights | Copa America 2024" [TSN (CA)]
- 2024-06-22 Peru – Chile: plays in US, CA; missing in 15 (GB, IE, ES, FR, DE, IT, PT, NL, BE, CH, AT, MX, BR, AR, AU). Clips: "Chile vs. Peru Highlights | 2024 Copa América" [Fox Soccer (US)]; "Peru vs. Chile Full Highlights | Copa America 2024" [TSN (CA)]
- 2024-06-22 Ecuador – Venezuela: plays in US, CA; missing in 15 (GB, IE, ES, FR, DE, IT, PT, NL, BE, CH, AT, MX, BR, AR, AU). Clips: "HIGHLIGHTS | Ecuador vs Venezuela | Copa América 2024 - J1 | TUDN" [TUDN USA (US)]; "Ecuador vs. Venezuela Full Highlights | Copa America 2024" [TSN (CA)]
- 2024-06-23 Mexico – Jamaica: plays in US, CA; missing in 15 (GB, IE, ES, FR, DE, IT, PT, NL, BE, CH, AT, MX, BR, AR, AU). Clips: "Jamaica vs. Mexico Highlights | 2024 Copa América" [Fox Soccer (US)]; "Mexico vs. Jamaica Full Highlights | Copa America 2024" [TSN (CA)]

**A, no clip anywhere (0 matches)**

None. Every match has at least one clip that plays somewhere.


### Euro Cup 2024

- **Fixtures:** 51 cached (FINISHED 51).
- **Highlight records:** 51, of which 51 have at least one clip.
- **Denominator:** 51.
- **Clips without a fixture:** 0.
- **FINISHED fixtures with no record:** 0.
- **Excluded (`no_source`):** ES.
- **Clips with no region data:** 0 of 191 cached clips (0 play everywhere). Region data is complete, so no clip is counted as playable just because its region was never checked.

**10 worst countries** (playable / finished; * = excluded from the total as `no_source`):

| Country | Status | Playable | Share |
|---|---|---|---|
| AR | hidden | 0/51 | 0% |
| AT | hidden | 0/51 | 0% |
| AU | hidden | 0/51 | 0% |
| BE | hidden | 0/51 | 0% |
| BR | hidden | 0/51 | 0% |
| CH | hidden | 0/51 | 0% |
| DE | hidden | 0/51 | 0% |
| ES* | testing | 0/51 | 0% |
| FR | testing | 0/51 | 0% |
| IT | hidden | 0/51 | 0% |

All 17: US 100%, CA 98%, GB 96%, IE 80%, ES 0%, FR 0%, DE 0%, IT 0%, PT 0%, NL 0%, BE 0%, CH 0%, AT 0%, MX 0%, BR 0%, AR 0%, AU 0%.

**B, region only (51 matches): where these matches play**

| Plays in | Matches |
|---|---|
| US, GB, IE, CA | 39 |
| US, GB, CA | 9 |
| US, GB, IE | 1 |
| US, CA | 1 |
| US, IE, CA | 1 |

Clips on these matches, by source (inferred from each clip's stored `region` and its title; the cache doesn't store the source):

| Source | Clips |
|---|---|
| Fox Soccer (US) | 51 |
| TSN (CA) | 50 |
| ITV Sport (GB) | 49 |
| RTÉ Sport (IE) | 41 |

Examples:

- 2024-06-14 Germany – Scotland: plays in US, GB, IE; missing in 14 (CA, ES, FR, DE, IT, PT, NL, BE, CH, AT, MX, BR, AR, AU). Clips: "Germany vs. Scotland Highlights | UEFA Euro 2024" [Fox Soccer (US)]; "HIGHLIGHTS - Germany v Scotland | Euro 2024" [ITV Sport (GB)]; "Hosts Germany rout Scotland to kick-off Euro 2024 | Germany 5-1 Scotland | Euro 2024 Highlights" [RTÉ Sport (IE)]
- 2024-06-15 Hungary – Switzerland: plays in US, GB, IE, CA; missing in 13 (ES, FR, DE, IT, PT, NL, BE, CH, AT, MX, BR, AR, AU). Clips: "Hungary vs. Switzerland Highlights | UEFA Euro 2024" [Fox Soccer (US)]; "HIGHLIGHTS - Hungary v Switzerland | Euro 2024" [ITV Sport (GB)]; "Swiss too slick for Hungary | Switzerland 3-1 Hungary | Euro 2024 Highlights" [RTÉ Sport (IE)]
- 2024-06-15 Italy – Albania: plays in US, GB, IE, CA; missing in 13 (ES, FR, DE, IT, PT, NL, BE, CH, AT, MX, BR, AR, AU). Clips: "Italy vs. Albania Highlights | UEFA Euro 2024" [Fox Soccer (US)]; "HIGHLIGHTS - Italy v Albania - EURO 2024" [ITV Sport (GB)]; "Italy survive early scare to beat Albania | Italy 2-1 Albania | Euro 2024 highlights" [RTÉ Sport (IE)]
- 2024-06-15 Spain – Croatia: plays in US, GB, IE, CA; missing in 13 (ES, FR, DE, IT, PT, NL, BE, CH, AT, MX, BR, AR, AU). Clips: "Spain vs. Croatia Highlights | UEFA Euro 2024" [Fox Soccer (US)]; "HIGHLIGHTS - Spain v Croatia | EURO 2024" [ITV Sport (GB)]; "Spain send a message with three-goal salvo | Spain 3-0 Croatia | Euro 2024 highlights" [RTÉ Sport (IE)]

**A, no clip anywhere (0 matches)**

None. Every match has at least one clip that plays somewhere.


### Europa League 2026

- **Fixtures:** 144 cached (FINISHED 90, TIMED 54).
- **Highlight records:** 90, of which 82 have at least one clip.
- **Denominator:** 90.
- **Clips without a fixture:** 0.
- **FINISHED fixtures with no record:** 0.
- **Excluded (`no_source`):** none.
- **Clips with no region data:** 0 of 181 cached clips (31 play everywhere). Region data is complete, so no clip is counted as playable just because its region was never checked.

**10 worst countries** (playable / finished; * = excluded from the total as `no_source`):

| Country | Status | Playable | Share |
|---|---|---|---|
| AR | hidden | 31/90 | 34% |
| AT | hidden | 31/90 | 34% |
| AU | hidden | 31/90 | 34% |
| BR | hidden | 31/90 | 34% |
| CH | hidden | 31/90 | 34% |
| DE | hidden | 31/90 | 34% |
| ES | testing | 31/90 | 34% |
| IT | hidden | 31/90 | 34% |
| MX | hidden | 31/90 | 34% |
| NL | hidden | 31/90 | 34% |

All 17: US 83%, CA 63%, GB 42%, IE 42%, FR 37%, BE 37%, ES 34%, DE 34%, IT 34%, PT 34%, NL 34%, CH 34%, AT 34%, MX 34%, BR 34%, AR 34%, AU 34%.

**B, region only (51 matches): where these matches play**

| Plays in | Matches |
|---|---|
| US | 23 |
| US, CA | 17 |
| GB, IE, CA | 3 |
| GB, IE | 2 |
| US, GB, IE, CA | 2 |
| CA | 2 |
| US, CA, FR, BE | 2 |

Clips on these matches, by source (inferred from each clip's stored `region` and its title; the cache doesn't store the source):

| Source | Clips |
|---|---|
| TUDN USA (US) | 61 |
| DAZN Football (CA/NZ) | 26 |
| TNT Sports Football (GB/IE) | 7 |
| Olympique Lyonnais channel (FR/BE) | 2 |

Examples:

- 2026-09-16 Bayer 04 Leverkusen – Celje: plays in US, CA; missing in 15 (GB, IE, ES, FR, DE, IT, PT, NL, BE, CH, AT, MX, BR, AR, AU). Clips: "SUPER EXTENDED HIGHLIGHTS - Leverkusen vs Celje | UEFA Europa League - Fase de Liga Fase de Liga" [TUDN USA (US)]; "HIGHLIGHTS - Leverkusen vs Celje | UEFA Europa League - Fase de Liga Fase de Liga | TUDN" [TUDN USA (US)]; "Bayer Leverkusen vs Celje | UEFA Europa League Highlights | Matchday 1 | 2026-2027" [DAZN Football (CA/NZ)]
- 2026-09-16 AC Milan – Sport Lisboa e Benfica: plays in GB, IE, CA; missing in 14 (US, ES, FR, DE, IT, PT, NL, BE, CH, AT, MX, BR, AR, AU). Clips: "Benfica Silence The San Siro! 🤫 | AC Milan 0-2 Benfica | UEFA Europa League Highlights" [TNT Sports Football (GB/IE)]; "AC Milan vs Benfica | UEFA Europa League Highlights | Matchday 1 | 2026-2027" [DAZN Football (CA/NZ)]
- 2026-09-16 PAE Olympiakos SFP – Jagiellonia Białystok: plays in US, CA; missing in 15 (GB, IE, ES, FR, DE, IT, PT, NL, BE, CH, AT, MX, BR, AR, AU). Clips: "SUPER EXTENDED HIGHLIGHTS - Olympiacos vs Jagiellonia Bialystok | UEFA EL - Fase de Liga | TUDN" [TUDN USA (US)]; "HIGHLIGHTS - Olympiacos vs Jagiellonia Bialystok | UEFA Europa League - Fase de Liga Fase de Liga" [TUDN USA (US)]; "Olympiacos vs Jagiellonia Białystok | UEFA Europa League Highlights | Matchday 1 | 2026-2027" [DAZN Football (CA/NZ)]
- 2026-09-16 Anderlecht – Olympique Lyonnais: plays in US, CA; missing in 15 (GB, IE, ES, FR, DE, IT, PT, NL, BE, CH, AT, MX, BR, AR, AU). Clips: "SUPER EXTENDED HIGHLIGHTS - Anderlecht vs Lyon | UEFA Europa League - Fase de Liga Fase de Liga" [TUDN USA (US)]; "HIGHLIGHTS - Anderlecht vs Lyon | UEFA Europa League - Fase de Liga Fase de Liga | TUDN" [TUDN USA (US)]; "R.S.C. Anderlecht vs AZ Lyon | UEFA Europa League Highlights | Matchday 1 | 2026-2027" [DAZN Football (CA/NZ)]

**A, no clip anywhere (8 matches)**

- **A2 matched but filtered**: 2026-10-15 TSG 1899 Hoffenheim – Beşiktaş JK. Alternatives checks so far: 2. Evidence: title_rule `allowlist:voller` from TSG 1899 Hoffenheim: "Danke für Euren Support 💙🤍 Voller Fokus auf Sonntag 👊 #Hoffenheim #Besiktas #EuropaLeague".
- **A3 truly absent**: 2026-10-15 NEC Nijmegen – Levski Sofia. Alternatives checks so far: 2. Evidence: no near-miss in any scanned source.
- **A3 truly absent**: 2026-10-15 Ferencváros TC – Viktoria Plzeň. Alternatives checks so far: 3. Evidence: no near-miss in any scanned source.
- **A3 truly absent**: 2026-10-22 Jagiellonia Białystok – Anderlecht. Alternatives checks so far: 2. Evidence: no near-miss in any scanned source.
- **A3 truly absent**: 2026-11-05 SK Sturm Graz – Celje. Alternatives checks so far: 3. Evidence: no near-miss in any scanned source.
- **A3 truly absent**: 2026-11-05 Levski Sofia – Jagiellonia Białystok. Alternatives checks so far: 3. Evidence: no near-miss in any scanned source.
- **A3 truly absent**: 2026-11-26 NEC Nijmegen – Stade Rennais FC 1901. Alternatives checks so far: 3. Evidence: no near-miss in any scanned source.
- **A3 truly absent**: 2026-11-26 OFI – Anderlecht. Alternatives checks so far: 3. Evidence: no near-miss in any scanned source.

## 4. Silent season or date-window discards (Copa, Euro)

- **Copa America:** `tournament-groups/copa-america.json` has 32 rows (0 with `utcDate`), `season` = 2024, statuses {'FINISHED': 32}.
- **Euro Cup:** `tournament-groups/euro-cup.json` has 51 rows (51 with `utcDate`), `season` = <absent>, statuses {'FINISHED': 51}.
- **Copa:** the rows carry `"season": 2024`, so `_raw_fixtures` keeps all of them without a date filter (32/32 = the full 2024 edition: 24 group + 8 knockout matches).
- **Euro:** the rows have no `season`, so they're filtered by `utcDate` year = 2024. All 51/51 survive (36 group + 15 knockout).
- **Verdict: no silent season-window discard.** Both denominators equal the official match counts, every FINISHED fixture has a cached record, and no clip sits on a match the fixtures don't list.
  - The earlier Copa bug (rows lacking `utcDate` dropped by the year filter) was fixed by config #102 and doesn't recur.
- **Clip date windows:** the Gap finder's cached near-misses for these two editions (Copa 70, Euro 46) are all class `matchable`, with no `date_window` or `title_rule` entries.
  - Every one is a clip the matcher would take, refused only because it doesn't play in the country (TSN "GAME IN 25" and Fox replays for CA/US).
  - So no candidate was lost to a date window or a title rule.

## 5. Europa League: fixtures vs expected

- **Expected:** the league phase is 36 teams × 8 matchdays = **144 matches**, 18 per matchday.
  - Matchdays 1–5 have been played (MD5 on 2026-11-26), so 90 should be finished. MD6 is on 2026-12-10.
- **Cached:** `tournament-groups/uel/2026.json` has **144 fixtures**: {'FINISHED': 90, 'TIMED': 54}.
  - There are 90 highlight records for the 90 finished matches; 82 have a clip.
- **Verdict: no missing fixtures.** The denominator (90) is exactly the matches played.
  - UEL fixtures now come from TheSportsDB (config #89–#91, live since 2026-11-29), not the paywalled football-data.org feed, so this brief's "paywalled and parked" is out of date.
  - The 40% is entirely clip availability: 8 matches have no clip, and 51 play in only some countries.

## 6. Sources scanned (sources.json + discovered-playlist overrides, as the pipeline loads them)

| Competition | Broadcaster playlists (tier 4) | Competition channel | Broadcaster channels | Club channels |
|---|---|---|---|---|
| Copa América 2024 | Fox Soccer `PLKHdj0BT9oN6AiWrcZt7t61-_3vs5Ud-n`; TUDN USA `PLKl0099ohpvGzB04i1_uSJdvLc1G4z4o4`; TSN `PL6ndzuHRRemDIkRVM5kUCg7wuNnHAl89a` | none | none | none (national teams) |
| Euro 2024 | Fox Soccer `PLKHdj0BT9oN7qBYlsW9zhH4PDRfLqPR6b`; ITV Sport `PLRhC9EroPISkPzs7cPRoBxKxJ-wvMA3eU`; RTÉ Sport `PLJq_wJ4tVeXbqmPaDxlVrjpuM-hmiRSP3`; TSN `PL6ndzuHRRemAohdjmpboUr4oeo7UKGWki` | none | none | none (national teams) |
| Europa League 2026 | CBS Sport Golazo `PLkwBiY2Dq-oYudAQQWU3ene4op723wpxg`; TUDN USA `PLbjpW6CPW-cY`, `PLcE9NeEBOTA8`, `PLKl0099ohpvEo_T-iaq1lFbPDxVq2txdy`; TNT Sports Football `PLRlbVVd4wIDU`; DAZN Football `PLXhdA6kkbl90`, `PLY1Gs5nP686dk0Avx-LSiwZQPDgROldsK` | none | none | 16 of 36 clubs (list below) |

- **UEL clubs with a channel:** AC Milan, AC Sparta Praha, AFC Bournemouth, Bayer 04 Leverkusen, Celtic FC, Crystal Palace FC, Juventus FC, Olympique Lyonnais, Olympique de Marseille, PAE Olympiakos SFP, RC Celta de Vigo, Real Sociedad de Fútbol, Royale Union Saint-Gilloise, Sport Lisboa e Benfica, Sunderland AFC, TSG 1899 Hoffenheim.
- **Without one (20):** AZ Alkmaar, Anderlecht, Ararat-Armenia, Beşiktaş JK, Celje, FC Red Bull Salzburg, Ferencváros TC, GNK Dinamo Zagreb, Hapoel Be'er Sheva, Jagiellonia Białystok, Lech Poznań, Levski Sofia, Lillestrøm, NEC Nijmegen, OFI, Omonia Nicosia, SK Sturm Graz, Stade Rennais FC 1901, Torreense, Viktoria Plzeň.
  - Every A match is between two of these clubs, apart from Hoffenheim–Beşiktaş.
- **Rights registry:**
  - Copa 2024: US and CA approved; GB/IE/ES/FR rejected and `no_source`.
  - Euro 2024: GB/IE/CA approved; ES rejected and `no_source`; **FR rejected (twice) but not `no_source`**, so Euro FR still counted as 0% instead of n/a (fixed by config #179 after this audit).
  - UEL 2026: US/GB/IE/CA approved; ES/FR unverified.
  - The 11 hidden countries have no entries for any of the three.

## 7. Limits of this audit (cached data only)

- **"Truly absent" (A3) evidence:** it means no near-miss appears in the Gap finder's cached report.
  - That report records scanned clips that name at least one of the teams, within `NEAR_MISS_DAYS` of the match; scans carry forward for `CARRY_DAYS`.
  - It is backed by each match's 2–3 alternatives checks, every one finding nothing.
  - A clip in a source the pipeline doesn't scan can't show up here.
- **Clip sources:** the cache doesn't store each clip's playlist or channel. Sources above are inferred from the stored `region` and the title wording ("| TUDN", "FULL HIGHLIGHTS" etc.).
- **Hidden countries:** they are measured from the same clips (their `region` is stored), but no source was ever searched for them.

## 8. Likely fix per bucket (no code proposed yet)

- **Hidden countries (the bulk of the low All %):** a reporting choice, not a cache gap.
  - Read the tab with the Live + Testing filter.
  - Or mark hidden countries n/a for competitions never researched there.
- **B, region only:**
  - Copa/Euro outside their markets: rights-limited. The checked-and-rejected sources are recorded.
    - Euro FR needs the `no_source` row its rejected entries imply (**done:** config #179, merged 2026-12-09).
    - The 11 hidden countries need a source search before any fix.
  - UEL: the US-only TUDN clip is often the only one.
    - Already shipped: Lyon/Marseille score recaps (#176, pending its re-checks: expected FR +5, GB/IE/ES +2 here).
    - Otherwise: more club channels that post worldwide highlights (20 clubs have none), and a licensed ES/FR source (none found so far).
- **A1 no title match:** none in these competitions.
- **A2 matched but filtered:** 1 (Hoffenheim–Beşiktaş). The only candidate is a fan post ("Danke für Euren Support… Voller Fokus auf Sonntag"), which the allowlist rightly refused, so it's effectively absent.
- **A3 truly absent:** 7 UEL matches between small clubs with no configured channel, and no broadcaster playlist clip.
  - Fix: find those clubs' channels (the Gap finder's handle probes have found none so far) or a broadcaster that posts every match.

## Appendix: every uncovered finished match

### Copa America 2024 (32 of 32)

Missing in = the live and testing countries that can't play it (* = `no_source` for this competition). Every match listed is also missing in all 11 hidden countries, except where Plays in names one.

| Date | Match | Bucket | Plays in | Missing in (live + testing) | Missing (of 17) |
|---|---|---|---|---|---|
| 2024-06-21 | Argentina – Canada | B region only | US, CA | GB*, IE*, ES*, FR* | 15 |
| 2024-06-22 | Peru – Chile | B region only | US, CA | GB*, IE*, ES*, FR* | 15 |
| 2024-06-22 | Ecuador – Venezuela | B region only | US, CA | GB*, IE*, ES*, FR* | 15 |
| 2024-06-23 | Mexico – Jamaica | B region only | US, CA | GB*, IE*, ES*, FR* | 15 |
| 2024-06-23 | USA – Bolivia | B region only | US, CA | GB*, IE*, ES*, FR* | 15 |
| 2024-06-24 | Uruguay – Panama | B region only | US, CA | GB*, IE*, ES*, FR* | 15 |
| 2024-06-24 | Colombia – Paraguay | B region only | US, CA | GB*, IE*, ES*, FR* | 15 |
| 2024-06-25 | Brazil – Costa Rica | B region only | US, CA | GB*, IE*, ES*, FR* | 15 |
| 2024-06-26 | Chile – Argentina | B region only | US, CA | GB*, IE*, ES*, FR* | 15 |
| 2024-06-26 | Peru – Canada | B region only | US, CA | GB*, IE*, ES*, FR* | 15 |
| 2024-06-27 | Ecuador – Jamaica | B region only | US, CA | GB*, IE*, ES*, FR* | 15 |
| 2024-06-27 | Venezuela – Mexico | B region only | US, CA | GB*, IE*, ES*, FR* | 15 |
| 2024-06-28 | Panama – USA | B region only | US, CA | GB*, IE*, ES*, FR* | 15 |
| 2024-06-28 | Uruguay – Bolivia | B region only | US, CA | GB*, IE*, ES*, FR* | 15 |
| 2024-06-29 | Paraguay – Brazil | B region only | US, CA | GB*, IE*, ES*, FR* | 15 |
| 2024-06-29 | Colombia – Costa Rica | B region only | US, CA | GB*, IE*, ES*, FR* | 15 |
| 2024-06-30 | Argentina – Peru | B region only | US, CA | GB*, IE*, ES*, FR* | 15 |
| 2024-06-30 | Canada – Chile | B region only | US, CA | GB*, IE*, ES*, FR* | 15 |
| 2024-07-01 | Jamaica – Venezuela | B region only | US, CA | GB*, IE*, ES*, FR* | 15 |
| 2024-07-01 | Mexico – Ecuador | B region only | US, CA | GB*, IE*, ES*, FR* | 15 |
| 2024-07-02 | Bolivia – Panama | B region only | US, CA | GB*, IE*, ES*, FR* | 15 |
| 2024-07-02 | USA – Uruguay | B region only | US, CA | GB*, IE*, ES*, FR* | 15 |
| 2024-07-03 | Brazil – Colombia | B region only | US, CA | GB*, IE*, ES*, FR* | 15 |
| 2024-07-03 | Costa Rica – Paraguay | B region only | US, CA | GB*, IE*, ES*, FR* | 15 |
| 2024-07-05 | Argentina – Ecuador | B region only | US, CA | GB*, IE*, ES*, FR* | 15 |
| 2024-07-06 | Venezuela – Canada | B region only | US, CA | GB*, IE*, ES*, FR* | 15 |
| 2024-07-06 | Colombia – Panama | B region only | US, CA | GB*, IE*, ES*, FR* | 15 |
| 2024-07-07 | Uruguay – Brazil | B region only | US, CA | GB*, IE*, ES*, FR* | 15 |
| 2024-07-10 | Argentina – Canada | B region only | US, CA | GB*, IE*, ES*, FR* | 15 |
| 2024-07-11 | Uruguay – Colombia | B region only | US, CA | GB*, IE*, ES*, FR* | 15 |
| 2024-07-14 | Canada – Uruguay | B region only | US, CA | GB*, IE*, ES*, FR* | 15 |
| 2024-07-15 | Argentina – Colombia | B region only | US, CA | GB*, IE*, ES*, FR* | 15 |

### Euro Cup 2024 (51 of 51)

Missing in = the live and testing countries that can't play it (* = `no_source` for this competition). Every match listed is also missing in all 11 hidden countries, except where Plays in names one.

| Date | Match | Bucket | Plays in | Missing in (live + testing) | Missing (of 17) |
|---|---|---|---|---|---|
| 2024-06-14 | Germany – Scotland | B region only | US, GB, IE | CA, ES*, FR | 14 |
| 2024-06-15 | Hungary – Switzerland | B region only | US, GB, IE, CA | ES*, FR | 13 |
| 2024-06-15 | Italy – Albania | B region only | US, GB, IE, CA | ES*, FR | 13 |
| 2024-06-15 | Spain – Croatia | B region only | US, GB, IE, CA | ES*, FR | 13 |
| 2024-06-16 | Slovenia – Denmark | B region only | US, GB, IE, CA | ES*, FR | 13 |
| 2024-06-16 | Serbia – England | B region only | US, GB, IE, CA | ES*, FR | 13 |
| 2024-06-16 | Poland – Netherlands | B region only | US, GB, IE, CA | ES*, FR | 13 |
| 2024-06-17 | Austria – France | B region only | US, GB, CA | IE, ES*, FR | 14 |
| 2024-06-17 | Romania – Ukraine | B region only | US, GB, IE, CA | ES*, FR | 13 |
| 2024-06-17 | Belgium – Slovakia | B region only | US, GB, IE, CA | ES*, FR | 13 |
| 2024-06-18 | Turkey – Georgia | B region only | US, GB, IE, CA | ES*, FR | 13 |
| 2024-06-18 | Portugal – Czechia | B region only | US, GB, IE, CA | ES*, FR | 13 |
| 2024-06-19 | Germany – Hungary | B region only | US, GB, IE, CA | ES*, FR | 13 |
| 2024-06-19 | Scotland – Switzerland | B region only | US, GB, IE, CA | ES*, FR | 13 |
| 2024-06-19 | Croatia – Albania | B region only | US, GB, IE, CA | ES*, FR | 13 |
| 2024-06-20 | Spain – Italy | B region only | US, GB, IE, CA | ES*, FR | 13 |
| 2024-06-20 | Slovenia – Serbia | B region only | US, GB, IE, CA | ES*, FR | 13 |
| 2024-06-20 | Denmark – England | B region only | US, GB, IE, CA | ES*, FR | 13 |
| 2024-06-21 | Netherlands – France | B region only | US, GB, IE, CA | ES*, FR | 13 |
| 2024-06-21 | Poland – Austria | B region only | US, GB, IE, CA | ES*, FR | 13 |
| 2024-06-21 | Slovakia – Ukraine | B region only | US, GB, IE, CA | ES*, FR | 13 |
| 2024-06-22 | Belgium – Romania | B region only | US, GB, CA | IE, ES*, FR | 14 |
| 2024-06-22 | Turkey – Portugal | B region only | US, GB, IE, CA | ES*, FR | 13 |
| 2024-06-22 | Georgia – Czechia | B region only | US, GB, IE, CA | ES*, FR | 13 |
| 2024-06-23 | Scotland – Hungary | B region only | US, GB, IE, CA | ES*, FR | 13 |
| 2024-06-23 | Switzerland – Germany | B region only | US, GB, IE, CA | ES*, FR | 13 |
| 2024-06-24 | Albania – Spain | B region only | US, GB, IE, CA | ES*, FR | 13 |
| 2024-06-24 | Croatia – Italy | B region only | US, GB, IE, CA | ES*, FR | 13 |
| 2024-06-25 | Denmark – Serbia | B region only | US, GB, IE, CA | ES*, FR | 13 |
| 2024-06-25 | England – Slovenia | B region only | US, GB, IE, CA | ES*, FR | 13 |
| 2024-06-25 | France – Poland | B region only | US, GB, IE, CA | ES*, FR | 13 |
| 2024-06-25 | Netherlands – Austria | B region only | US, GB, IE, CA | ES*, FR | 13 |
| 2024-06-26 | Ukraine – Belgium | B region only | US, GB, CA | IE, ES*, FR | 14 |
| 2024-06-26 | Slovakia – Romania | B region only | US, GB, IE, CA | ES*, FR | 13 |
| 2024-06-26 | Czechia – Turkey | B region only | US, GB, IE, CA | ES*, FR | 13 |
| 2024-06-26 | Georgia – Portugal | B region only | US, GB, IE, CA | ES*, FR | 13 |
| 2024-06-29 | Switzerland – Italy | B region only | US, GB, IE, CA | ES*, FR | 13 |
| 2024-06-29 | Germany – Denmark | B region only | US, GB, IE, CA | ES*, FR | 13 |
| 2024-06-30 | England – Slovakia | B region only | US, GB, CA | IE, ES*, FR | 14 |
| 2024-06-30 | Spain – Georgia | B region only | US, GB, IE, CA | ES*, FR | 13 |
| 2024-07-01 | France – Belgium | B region only | US, CA | GB, IE, ES*, FR | 15 |
| 2024-07-01 | Portugal – Slovenia | B region only | US, GB, CA | IE, ES*, FR | 14 |
| 2024-07-02 | Austria – Turkey | B region only | US, GB, CA | IE, ES*, FR | 14 |
| 2024-07-02 | Romania – Netherlands | B region only | US, GB, CA | IE, ES*, FR | 14 |
| 2024-07-05 | Spain – Germany | B region only | US, GB, CA | IE, ES*, FR | 14 |
| 2024-07-05 | Portugal – France | B region only | US, IE, CA | GB, ES*, FR | 14 |
| 2024-07-06 | England – Switzerland | B region only | US, GB, IE, CA | ES*, FR | 13 |
| 2024-07-06 | Netherlands – Turkey | B region only | US, GB, IE, CA | ES*, FR | 13 |
| 2024-07-09 | Spain – France | B region only | US, GB, CA | IE, ES*, FR | 14 |
| 2024-07-10 | Netherlands – England | B region only | US, GB, IE, CA | ES*, FR | 13 |
| 2024-07-14 | Spain – England | B region only | US, GB, IE, CA | ES*, FR | 13 |

### Europa League 2026 (59 of 90)

Missing in = the live and testing countries that can't play it (* = `no_source` for this competition). Every match listed is also missing in all 11 hidden countries, except where Plays in names one.

| Date | Match | Bucket | Plays in | Missing in (live + testing) | Missing (of 17) |
|---|---|---|---|---|---|
| 2026-09-16 | Bayer 04 Leverkusen – Celje | B region only | US, CA | GB, IE, ES, FR | 15 |
| 2026-09-16 | AC Milan – Sport Lisboa e Benfica | B region only | GB, IE, CA | US, ES, FR | 14 |
| 2026-09-16 | PAE Olympiakos SFP – Jagiellonia Białystok | B region only | US, CA | GB, IE, ES, FR | 15 |
| 2026-09-16 | Anderlecht – Olympique Lyonnais | B region only | US, CA | GB, IE, ES, FR | 15 |
| 2026-09-16 | Hapoel Be'er Sheva – GNK Dinamo Zagreb | B region only | US, CA | GB, IE, ES, FR | 15 |
| 2026-09-16 | SK Sturm Graz – Stade Rennais FC 1901 | B region only | US, CA | GB, IE, ES, FR | 15 |
| 2026-09-17 | Crystal Palace FC – Lech Poznań | B region only | GB, IE, CA | US, ES, FR | 14 |
| 2026-09-17 | Celtic FC – Ferencváros TC | B region only | GB, IE, CA | US, ES, FR | 14 |
| 2026-09-17 | Lillestrøm – Torreense | B region only | US, CA | GB, IE, ES, FR | 15 |
| 2026-09-17 | Juventus FC – NEC Nijmegen | B region only | US, CA | GB, IE, ES, FR | 15 |
| 2026-09-17 | Beşiktaş JK – Olympique de Marseille | B region only | US, CA | GB, IE, ES, FR | 15 |
| 2026-09-17 | Viktoria Plzeň – Royale Union Saint-Gilloise | B region only | US, CA | GB, IE, ES, FR | 15 |
| 2026-09-17 | Levski Sofia – FC Red Bull Salzburg | B region only | US, CA | GB, IE, ES, FR | 15 |
| 2026-09-17 | OFI – TSG 1899 Hoffenheim | B region only | US, CA | GB, IE, ES, FR | 15 |
| 2026-10-15 | AFC Bournemouth – SK Sturm Graz | B region only | GB, IE | US, CA, ES, FR | 15 |
| 2026-10-15 | Olympique Lyonnais – Crystal Palace FC | B region only | US, GB, IE, CA | ES, FR | 13 |
| 2026-10-15 | Olympique de Marseille – PAE Olympiakos SFP | B region only | US | GB, IE, CA, ES, FR | 16 |
| 2026-10-15 | Stade Rennais FC 1901 – OFI | B region only | US | GB, IE, CA, ES, FR | 16 |
| 2026-10-15 | TSG 1899 Hoffenheim – Beşiktaş JK | A2 matched but filtered | - | US, GB, IE, CA, ES, FR | 17 |
| 2026-10-15 | AZ Alkmaar – Hapoel Be'er Sheva | B region only | US | GB, IE, CA, ES, FR | 16 |
| 2026-10-15 | Sport Lisboa e Benfica – Celtic FC | B region only | GB, IE | US, CA, ES, FR | 15 |
| 2026-10-15 | Jagiellonia Białystok – Ararat-Armenia | B region only | US | GB, IE, CA, ES, FR | 16 |
| 2026-10-15 | Lech Poznań – Bayer 04 Leverkusen | B region only | US | GB, IE, CA, ES, FR | 16 |
| 2026-10-15 | NEC Nijmegen – Levski Sofia | A3 truly absent | - | US, GB, IE, CA, ES, FR | 17 |
| 2026-10-15 | FC Red Bull Salzburg – AC Milan | B region only | US, CA | GB, IE, ES, FR | 15 |
| 2026-10-15 | GNK Dinamo Zagreb – Anderlecht | B region only | US | GB, IE, CA, ES, FR | 16 |
| 2026-10-15 | Ferencváros TC – Viktoria Plzeň | A3 truly absent | - | US, GB, IE, CA, ES, FR | 17 |
| 2026-10-15 | Celje – Omonia Nicosia | B region only | US | GB, IE, CA, ES, FR | 16 |
| 2026-10-22 | Jagiellonia Białystok – Anderlecht | A3 truly absent | - | US, GB, IE, CA, ES, FR | 17 |
| 2026-10-22 | Viktoria Plzeň – Levski Sofia | B region only | US | GB, IE, CA, ES, FR | 16 |
| 2026-10-22 | GNK Dinamo Zagreb – NEC Nijmegen | B region only | US | GB, IE, CA, ES, FR | 16 |
| 2026-10-22 | SK Sturm Graz – Olympique de Marseille | B region only | US, CA | GB, IE, ES, FR | 15 |
| 2026-10-22 | Ferencváros TC – Torreense | B region only | US | GB, IE, CA, ES, FR | 16 |
| 2026-10-22 | OFI – Bayer 04 Leverkusen | B region only | US, CA | GB, IE, ES, FR | 15 |
| 2026-10-22 | Omonia Nicosia – Sport Lisboa e Benfica | B region only | CA | US, GB, IE, ES, FR | 16 |
| 2026-10-22 | Ararat-Armenia – AZ Alkmaar | B region only | US | GB, IE, CA, ES, FR | 16 |
| 2026-10-22 | Celje – FC Red Bull Salzburg | B region only | US | GB, IE, CA, ES, FR | 16 |
| 2026-11-04 | Stade Rennais FC 1901 – PAE Olympiakos SFP | B region only | US | GB, IE, CA, ES, FR | 16 |
| 2026-11-05 | Bayer 04 Leverkusen – Olympique de Marseille | B region only | US, CA | GB, IE, ES, FR | 15 |
| 2026-11-05 | Sport Lisboa e Benfica – Lech Poznań | B region only | CA | US, GB, IE, ES, FR | 16 |
| 2026-11-05 | Celtic FC – Beşiktaş JK | B region only | US, GB, IE, CA | ES, FR | 13 |
| 2026-11-05 | Lillestrøm – Viktoria Plzeň | B region only | US | GB, IE, CA, ES, FR | 16 |
| 2026-11-05 | NEC Nijmegen – Omonia Nicosia | B region only | US | GB, IE, CA, ES, FR | 16 |
| 2026-11-05 | Real Sociedad de Fútbol – Olympique Lyonnais | B region only | US, CA, FR, BE | GB, IE, ES | 13 |
| 2026-11-05 | Anderlecht – FC Red Bull Salzburg | B region only | US, CA | GB, IE, ES, FR | 15 |
| 2026-11-05 | Hapoel Be'er Sheva – OFI | B region only | US | GB, IE, CA, ES, FR | 16 |
| 2026-11-05 | SK Sturm Graz – Celje | A3 truly absent | - | US, GB, IE, CA, ES, FR | 17 |
| 2026-11-05 | Levski Sofia – Jagiellonia Białystok | A3 truly absent | - | US, GB, IE, CA, ES, FR | 17 |
| 2026-11-05 | Torreense – Ararat-Armenia | B region only | US | GB, IE, CA, ES, FR | 16 |
| 2026-11-26 | Olympique Lyonnais – Lillestrøm | B region only | US, CA, FR, BE | GB, IE, ES | 13 |
| 2026-11-26 | TSG 1899 Hoffenheim – SK Sturm Graz | B region only | US | GB, IE, CA, ES, FR | 16 |
| 2026-11-26 | NEC Nijmegen – Stade Rennais FC 1901 | A3 truly absent | - | US, GB, IE, CA, ES, FR | 17 |
| 2026-11-26 | Beşiktaş JK – Hapoel Be'er Sheva | B region only | US | GB, IE, CA, ES, FR | 16 |
| 2026-11-26 | Viktoria Plzeň – Sport Lisboa e Benfica | B region only | US | GB, IE, CA, ES, FR | 16 |
| 2026-11-26 | FC Red Bull Salzburg – Ararat-Armenia | B region only | US | GB, IE, CA, ES, FR | 16 |
| 2026-11-26 | GNK Dinamo Zagreb – Bayer 04 Leverkusen | B region only | US, CA | GB, IE, ES, FR | 15 |
| 2026-11-26 | AC Sparta Praha – AZ Alkmaar | B region only | US | GB, IE, CA, ES, FR | 16 |
| 2026-11-26 | Ferencváros TC – Celje | B region only | US | GB, IE, CA, ES, FR | 16 |
| 2026-11-26 | OFI – Anderlecht | A3 truly absent | - | US, GB, IE, CA, ES, FR | 17 |
