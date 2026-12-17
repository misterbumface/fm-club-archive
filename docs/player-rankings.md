# Player rankings and evidence

Desktop release of 16 December 2026. The football check used 9 December 2064 in one career. Scope was the current league season. No historical rescore was run.

## What the two views answer

**Players → FM season average** answers who has the highest average match rating in the selected league or group. **Role analysis** asks what a player did in recorded assignments and how those figures compare with peers. Both views use the same FM rank. Role analysis has no independent leaderboard. The [research desk](archive-research.md#players-and-the-rankings-tool) uses the same queries as the desktop.

| Decision | FM season average | Role analysis |
| --- | --- | --- |
| Source | Verified league record dated to the archive day | Individual league appearances with a recognised role |
| Default | All positions, five leading divisions, 450 league minutes | 180 days, 450 measured minutes across assignments |
| Denominator | FM’s rated appearances | Minutes with measurements, or attempts for percentages |
| Position | Group with most observed minutes, including equal leaders | Actual position group per appearance |
| Missing tactics | Eligible on the all-positions board | Fixed duties derived separately, other missing duties unknown |
| Goalkeepers | Same rule as outfield players | Raw figures below 20 measured shots in the assignment |
| Missing FM record | Absent from primary board | A report estimate can appear with an ≈ mark |

Select a single league for domestic ranks. The default group uses up to five top divisions with verified records, ordered by competition reputation in the save. This selects the pool. No club, award, player reputation, potential or tactical score changes the FM rating. A transfer can produce multiple club and competition lines. Compare the same season, club and competition before drawing conclusions.

### Calculation and ordering

Divide the saved sum of ratings in tenths by ten times the number of rated appearances. Rank the exact fractions, then display two decimals with half-up rounding. Exact ties share the same competition rank. Minutes and identifiers give tied rows a stable display order. A displayed tie need not be an exact tie.

For example, 790 tenths over 11 ratings gives 7.181818… and 1,149 tenths over 16 gives 7.18125. Both display 7.18. The first ranks ahead. Starts plus substitutes can exceed the number of ratings. The minimum uses all league minutes. It is an archive setting, and FM’s own eligibility rules have not been established for every competition.

The minimum can be 90, 270, 450, 900 or 1,350 minutes. The primary view always covers the current season. The 90, 180 and 365-day windows apply to diagnostic profiles. Selecting a position keeps the whole FM league average. A position filter needs observed positions, so try All positions if evidence is missing.

## Evidence rules after review

Expand an assignment to see measure minutes and peer percentiles. Only selecting one role unlocks an optional score, with a fixed minimum of 450 scored minutes in that role. The app combines duties by minutes within that role. It never ranks these scores. Below 90% coverage describe only the measured sample. A season claim about a measure also needs 90% coverage for that individual measure. An unavailable denominator never qualifies.

The game’s recorded roles are decoded by [fm_tactics](../app/services/fm_tactics.py). The [fixed-duty map](../app/services/role_ratings.py) was cross-checked against the [FM24 Scout role table](https://github.com/mickyyy68/fm24-scout/blob/master/docs/FM_DATA_STRUCTURE.md). The save does not supply a complete list of legal role and duty pairs. The map is FM24-specific and applies at query time only. Explicit plans take precedence.

| Fixed duty | Roles |
| --- | --- |
| Attack | Advanced Forward, Poacher, Trequartista, Raumdeuter, Shadow Striker |
| Support | False Nine, Enganche, Box to Box Midfielder, Carrilero, Regista, Roaming Playmaker |
| Defend | Goalkeeper, Anchor, Half Back, No Nonsense Full Back, Inverted Full Back |

The original English trial had 246 eligible players. Only 26 had complete role coverage and 100 fell below 75%. On those same players, resolving fixed duties explained 25,956 minutes and reduced unknown duty time from 58.8% to 46.5%. The evidence view also retains two additional players with measured minutes, bringing it to 248. The primary English board still has 271.

## How a record reaches the archive

1. **Save import.** The reader checks the supported header in `player_stats.dat`, resolves the internal person number to an FM UID and reads the league slot after the optional friendly slot. An absent league slot stays absent. Multiple candidate records for a player are rejected.
2. **Live sync.** The separate MatchLab watcher reads ordinary players and player-staff through the read-only harness. It checks ownership and reads appearance figures and competition counters. The shadow database keeps the latest sample per branch in `league_readings`. The app selects the matching branch and game date after checking the save. A watcher without that table still supports the existing sync.
3. **Shared checks.** Both paths use the same decoder for nine appearance bytes and 110 counter bytes. The archive builds league samples from played fixtures, splitting by person, team and competition. The season starts on 1 January for calendar-year competitions and 1 July otherwise, inferred from the latest edition label. Check unusual calendars separately.
4. **Reconciliation.** Starts, substitutes, goals, assists and match counters must agree. Keeper duel fields can hold different data and are excluded from those checks. Partial advanced counts cannot exceed the season total. Complete counts must match. Expected assists allow for rounding in the source. Ambiguous team matches are withheld. Agreement between memory and the save on its own does not establish a team or league.
5. **Storage.** The key of `player_league_totals` is player UID, team UID, competition UID, season start and as-of date. A source digest records provenance. An identical repeat adds nothing even if the source digest differs. Conflicting values for an existing key raise an error. Sync logs inserted keys so Undo can remove those rows without disturbing older snapshots. The standard protection against undoing across a later full save import still applies.

The operator can verify the two readers against the same saved game, then run a sync, repeat it and test Undo on a copy. Compare keys and values separately from the source digest. A new game date requires fresh records. Never substitute a later snapshot for an earlier reporting date.

## Advanced figures and uncertainty

The league record supplies fouls drawn, offsides, possession lost and won, sprints, progressive passes, completed pressures, open-play key passes, defensive shot blocks and xA. The match archive also supplies shots, goals, passing, xG and other report fields. Pressure attempts remain unverified. Possession counters have indirect validation. A defender’s shot blocks and a shooter’s blocked attempts are different measures.

For a count, use 90 × observed total divided by minutes from the same observations. Use aggregate attempts for percentages. Zero measured events and missing evidence mean different things. Do not add competition rates or average match rates.

- **Player Stats and Paco’s player_rates** prefer measured match figures. A verified league total can fill missing coverage only when the date, team, league, season window, number of appearances and minutes agree. A shorter window uses its own observations. Zero-minute records cannot supply a rate.
- **Role analysis** can use a remaining league balance only if the appearance and minute checks pass and every missing observation belongs to the selected sample. xA also requires the entire season sample. A season total is never distributed proportionally between roles or written into individual matches.
- **General statistical profiles** use starts with a common measured sample. Their filters and denominators differ from both of the above.

See [the recorded-role evidence](archive-research.md#recorded-roles-and-kick-off-duties) for tactical matching, scoring and limitations.

## Release checks and limits

| Check | Result in the reference career |
| --- | --- |
| Live league readings | 54,975 |
| Unique save matches | 54,967 agreed on every compared field, eight unmatched |
| Verified against archive fixtures | 2,800 player records across 19 competitions, all found in both readers |
| Existing plus new | 1,894 original records plus 906 added in the expansion |
| Repeat and Undo on a copy | Zero duplicate additions, then restoration of the original 1,894 |
| Primary board at 450 minutes | 1,164 in the five leading leagues, 271 in England |
| In-game check | First ten English players in the same order with matching displayed averages |

The 2,800 include 35 zero-minute records. Even a verified record needs a rated appearance and enough minutes to rank. Role analysis can include players without a verified season average. Gaps in match coverage, missing duties, small samples and unobserved tactical changes remain the main limits. The game comparison verifies this particular leaderboard, without establishing how FM computes a match rating.

### Where to inspect the implementation

- [Save reading](../app/services/save_reading.py), [save writing](../app/services/save_import.py), [live sync and Undo](../app/services/live_sync.py), [shared validation](../app/services/player_season_totals.py).
- [FM board and player rates](../app/services/player_benchmarks.py), [role diagnostics](../app/services/role_ratings.py), [Paco’s tools](../app/services/investigations.py), [desktop board](../app/templates/world/_fm_board.html).
- [Reader checks](../tests/test_player_season_totals.py), [sync checks](../tests/test_live_sync.py), [role checks](../tests/test_role_ratings.py), [research and primary order](../tests/test_archive_research.py).
- The live watcher is a separate local dependency. The Mac build includes the research modules explicitly in the [bundle recipe](../scripts/fm_club_archive.spec). Packing a tool does not schedule an investigation or publish an article.
