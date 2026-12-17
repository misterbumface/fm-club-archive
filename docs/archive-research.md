# Researching a match from the scoreline

For current newspaper limits use [the installed workflow](release-2026-12-17.md#reporting-and-the-assigning-desk) and [commission evidence](#newspaper-commission-and-reporting-evidence--17-december-2026). Private runners below have independent budgets and can incur separate charges.

[Shared archive tools](../app/services/archive_research.py) support an unpublished writing trial. The trial leaves edition production, the background writer and the retrospective audit alone. Agents can use the tools independently of any model.

## Start a session

Supply a world database connection and optionally a library connection. Use a separate session for each writer. Research.for_match derives its cutoff from a completed fixture. Research(world, until, library) works outside a match assignment.

```python
from app.services.archive_research import Research, TOOLS

desk = Research.for_match(world, 1560489, library)
brief = desk.brief()
team = desk.answer("inspect", {"subject": "Armenio", "section": "overview"})
past = desk.answer("history", {"subject": "Gonzalo Godoy"})
```

Pass TOOLS and desk.answer to a function-calling client. The callback returns JSON. The separate file_match(desk, complete) adapter takes a callback returning text from (messages, research_phase). This lets clients that skip native tool calls submit requests as JSON before writing. The session trace stores the requests and returned records. Keep it private.

| Tool | Purpose |
| --- | --- |
| search | Resolve subjects to person or club IDs. Match participants take precedence. |
| inspect | Request one section. The overview lists sections. Use match as the subject for the assigned fixture. |
| history | Fetch distinct player or club memories from before the game. The optional since date is inclusive. |
| compare | Compare recorded appearances or goals for two players, or results for two teams, over a common interval. |
| replay | Request a numbered goal, goals or chances from accepted replay evidence. |
| read | Retrieve a biography or published article by summary, index or chapter number. Long chapters are split into 2,000-character passages. |

Lists return up to eight records per page. Use next_offset to continue. Some sections deliberately show only recent records. Empty or partial coverage cannot establish a drought, career total or first. A preferred foot does not establish which foot took a shot. The match table puts the two participants first and retains explicit ranks. Results include the reporting day. Previous meetings exclude it.

## Memory and sources

History reads the existing memories library for person and club subjects, with higher-weight and newer entries first. It excludes same-day and future events and article-sourced recollections. Previous coverage is separate and limited to published issues before the game. Memories are selective historical records and do not establish a player's feelings. A player's relationships include teammates with recorded appearances in the same game. Club relationships use dated archive records. No generated private thoughts or hidden ability ratings are supplied.

Person biographies require a suitable game date. Club text lacks a historical game date, so the trial withholds it for earlier saves. Club sections `board`, `supporters` and `expectations` return targets recorded by the fixture date, within their known start and due dates. These are objectives only. Never infer a reaction from them. The trial withholds a club’s objectives when overlapping payroll mandates suggest merged lists, as seen for Inter in the December 2064 save. This conservative check can hide valid targets and cannot identify every bad import. Names and positions are archive identifiers and profile descriptions, not reconstructed historical snapshots. Inspect the match sheet for the position played. Article text and biographies are secondary material. Recheck any claim before publication.

## Repeat a trial

From the checkout, choose an unused output path for each run.

```sh
PYTHONPATH=. .venv/bin/python scripts/research_trial.py "$ARCHIVE" 1560489 "$MODEL" "$OUTPUT"
```

ARCHIVE contains fm_archive.sqlite3 and fm_world.sqlite3. Both connections use SQLite read-only mode. MODEL accepts an omlx: model ID or DeepSeek model. A hosted run sends the fixture, questions and requested evidence to the selected provider and can incur charges. The output contains the brief, exact lookup trail, unedited article, elapsed seconds and provider usage. The script never publishes or changes the configured writer.

The initial brief contains date, competition, teams, attendance, score and goals. Writers can stop at any point, with up to two lookups per turn and eight in total. Filing receives the brief and only that run's lookup trail. The model controls subject, length and voice within a 2,400-token output limit. Temperature is 0.65 and thinking is requested off. This is a raw writing test without automated editing or a publication check.

Run `python -m pytest -q tests/test_archive_research.py` for cutoff, identity, memory, reading, replay and filing checks.

### Find the story

Add `--stats` to the same command for the shorter instruction “You’re a journalist. You just watched [teams and score]. Find the story. Here are your tools.” Possession, attempts, shots on target, expected goals, corners and recorded woodwork hits accompany the opening brief when available. Other material, including memories, remains on demand. Filing starts a fresh prompt containing the assignment, match facts and the requested records. This prevents the research JSON instructions carrying over into the copy. A missing statistic means unavailable. The trial does not substitute a different model when a lookup fails.

### Private working notebook

Add `--notebook` to the trial to create a fresh [working notebook](../app/services/working_notebook.py) per article. The five-row default limits what the writer takes into filing. Set `--capacity 0` for unlimited retention or choose a positive integer. The original full-trace trial is still available by omitting the flag. Existing publication and background jobs are unchanged.

```sh
PYTHONPATH=. .venv/bin/python scripts/research_trial.py "$ARCHIVE" 1560489 deepseek-flash "$OUTPUT" --stats --notebook
```

Each research turn receives the opening brief and menu, a short index of retained records, and newly requested rows. The model selects IDs to keep or drop. New unselected rows expire. A drop frees a slot before additions. An over-capacity selection is logged and skipped. An exact duplicate already in view reuses its ID. Unknown IDs and invented prose cannot enter the filing evidence. The final research decision may spend tokens even after the last lookup. Filing receives the brief and exact retained rows with source context. The private trial output also includes the full trace and per-turn selections for review. Keep this file local. With a hosted model, the provider processes the prompts and retrieved records.

The notebook limits context, not factual errors. Word count, model choices, cache hits and lookup volume vary. To compare runs, sum the provider's total_tokens across every call including selection and filing. Report uncached input separately. These trials bypass publication checks.

### Five-match Flash trial

Add `--world` to `--stats --notebook` to invite the reporter to explore careers, club history and expectations. This changes the assignment only. No subject is preselected and no research is compulsory. The JSON records the flag. Keep the output private.

On 6 December 2064 the test covered fixtures 1561425, 1561429, 1561346, 1561639 and 1561713. One generation per fixture per condition gave these totals across research and filing.

| Assignment | Lookups | Total tokens | Uncached input |
| --- | ---: | ---: | ---: |
| Full trace | 40 | 55,701 | 32,111 |
| Five slots | 16 | 22,423 | 14,870 |
| Five slots with broader brief | 36 | 36,783 | 20,360 |

The broader brief found a pair of contrasting Chelsea careers. No draft developed a board story. A single saved career row cannot establish a first goal, and a biography remains a secondary source. The lookup counts vary, so these runs measure end-to-end usage under each approach. They do not isolate compression alone.

### Five Ws and How

Run the private trial with `--stats --notebook --five-ws` for open reporting questions. Replace `--five-ws` with `--editor` to also suggest following a subject back in time after the first answers when lookups remain. The suggestion stays in research. Both modes leave the subject and final structure to the writer. Neither changes publication.

The same five fixtures used 34,115 tokens across 32 lookups with the Five Ws, and 43,993 across 38 with the editor. Uncached input was 20,117 and 18,674 respectively. Each condition ran once. Both found Frosinone’s January defeat. The editor version also found Palace’s 2031 cup final. Neither discovered the Matt Allen connection or used board targets effectively. Check score arithmetic, season dates and possession before relying on these drafts.

During the editor trial the Frosinone writer returned objects containing IDs for two board targets and a memory. Those selections were lost. Subsequent runs accept the ID alone from such objects and retrieve the original record. Model-supplied descriptions are ignored. The reported counts and articles preserve the original behaviour.

### DeepSeek comparison, 16 December 2026

Repeat the five fixtures above with model `deepseek-v4-pro` and `--stats --notebook --five-ws`, then replace `--five-ws` with `--editor`. Compared with the saved Flash runs, the briefs matched exactly. Pro ran after object ID support was added. These are exploratory single drafts with thinking disabled, including research and writing, excluding publication checks.

| Model and brief | Cached input | Uncached input | Output | Total | Off-peak USD per draft |
| --- | ---: | ---: | ---: | ---: | ---: |
| Flash | 10,624 | 20,117 | 3,374 | 34,115 | 0.001015 |
| Pro | 15,744 | 18,102 | 5,829 | 39,675 | 0.004767 |
| Flash with editor | 20,991 | 18,674 | 4,328 | 43,993 | 0.001092 |
| Pro with editor | 15,360 | 14,957 | 4,767 | 35,084 | 0.003930 |

Estimates use [DeepSeek pricing](https://api-docs.deepseek.com/quick_start/pricing/) on the trial date. Per million tokens in column order the off-peak rates were $0.003, $0.15 and $0.60 for Flash and $0.022, $0.66 and $1.98 for Pro. The equivalent peak cost was double. Check the current rates when repeating. Verify save-specific identity, substitutions, score arithmetic and whether a head-to-head run includes the match just played.

### Reporting from inside the save

The trial and newspaper writer share [reporting_world](../app/services/reporting_world.py). It sets the football world to the reporting cutoff and limits factual claims to supplied archive evidence, including familiar names and venues. The edition date still controls relative dates in print. The rule applies to research and filing, including newspaper revisions. This is a prompt instruction and cannot guarantee factual accuracy. The newspaper keeps its existing tools, model limits and checks.

Twenty new drafts repeated the comparison on the same fixtures, after the notebook ID fix. The only brief change was the shared instruction. Each row represents five unpublished drafts.

| Condition | Tokens | Lookups | Drafts requesting player records | Drafts retaining player records |
| --- | ---: | ---: | ---: | ---: |
| Flash | 38,673 | 37 | 3 | 2 |
| Flash with editor | 42,724 | 40 | 3 | 2 |
| Pro | 40,516 | 38 | 1 | 1 |
| Pro with editor | 45,230 | 40 | 1 | 0 |

Counts use answers and saved records with a person subject. Match sheets and club queries can mention players without investigating them individually. Flash made 12 individual requests, ten for basic profiles. Pro made two. Neither found Allen’s Liverpool connection. Flash with the editor retained the January defeat and four supporter or board expectations at Frosinone. Comparisons are descriptive with one sample per condition. The model still made unsupported claims, including the cause of a penalty.

### Fixture connections and final selection

Use `connections` with no arguments or subject `match` for both sides. A participating club name or ID narrows the search to that side. A player name or ID also checks which opponents played for the same team in previous fixtures. The [implementation](../app/services/fixture_connections.py) requires a completed match on the reporting date. Past appearances require both a played flag and a strictly earlier fixture. The two latest moves into the clubs are dated through match day. Move type comes from the transfer record. Appearance counts describe available games across competitions. They cannot establish full career totals. Shared fixtures do not prove a personal friendship or overlapping minutes.

The lookup also checks manager spells, selected prior club memories mentioning the other team and dated objectives mentioning the opponent or competition. Text matches are leads to verify. They can miss aliases or match similar names. The standard offset and eight-row page apply. The private trial exposes this through the shared research menu. Existing newspaper assignments and budgets are unchanged.

Run `--stats --notebook --five-ws` or `--stats --notebook --editor` as before. Add `--reselect` for one optional final pass over labels of all offered records. Only the chosen original evidence reaches filing. Invalid or over-capacity choices preserve the earlier selection. This is separate from the editor follow-up. It costs an additional generation when there are alternatives.

In ten new Flash trials the solo runs used 44,225 tokens and editor runs 42,814. Three drafts queried connections. Both United runs saved the prior loan then dropped it. Only the solo Frosinone draft retained connections. Two separate United runs with clearer labels still missed the loan in print. Replaying the original United lookups and decisions with a fresh final selection and filing produced two Allen-led drafts. Selection used 831 and 844 tokens. This checks retention in those particular traces, not repeatability of discovery. The drafts bypassed publication checks.

### Fresh-match check on 3 December 2064

Five new fixtures (1561243, 1561254, 1561264, 1561278, 1561294) were chosen across five leagues before reviewing background. One DeepSeek Flash draft per fixture used `--stats --notebook --five-ws --reselect`, the other used `--stats --notebook --editor --reselect`. No hints or retries. All ten final selections changed the saved evidence. Only the editor drafts for Rotherham and Venlo called connections. The solo Barcelona reporter used memories to recover Joel’s 2063 cup final goal and Euro 2064 record at selection time.

Solo used 40 lookups and 49,543 tokens. Editor used 36 lookups and 46,076 tokens. Final selection used 10,417 tokens across the ten drafts. No simultaneous control omitted final selection, so the trial cannot establish its causal effect. Desk preference was three editor drafts and two solo. The drafts bypassed publication checks. Errors included claiming a promotion race in the English top flight and overstating the length of Go Ahead Eagles’ lead.

### Two reporters on the same match

Add `--writer ID` to `scripts/research_trial.py` for one active newsroom journalist. Omit it for an anonymous trial. The profile accompanies research, selection and filing. It includes the outlet, voice, interests, habits, up to three prior assignments (club overlap first) and up to three of that writer’s relevant headlines from the previous 730 days. Same-day and later work, diaries and colleague relationships stay out. Headlines supply context only. Dated recall uses the current stored staff profile, so this is not a reconstruction of past personnel records. No assignment lens is supplied.

Fixture 1561294, Barcelona 1–2 Real Madrid FC, 3 December 2064. Separate DeepSeek Flash sessions used `--stats --notebook --five-ws --reselect` with `--writer 20` and `--writer 21`. Same brief, seven lookups each, five retained records each, one draft each. No publication or production checks.

Lucía Ferrán (10,928 tokens) investigated Joel’s form and criticised Barcelona’s finishing. She inferred a pattern without checking previous losses. Paco Esteve (12,025 tokens) used club memories and match connections, then described a supporter expectation dated 29 July as a club commitment. The distinction survived selection and was lost in the prose. Both led on Joel and the shooting figures. The voices diverged more than the stories. One sample per reporter cannot isolate the effect of memory from voice or sampling variation.

### Paco Esteve across five matches

On fixtures 1561297, 1561299, 1561311, 1561312 and 1561743 the same solo Flash setup with `--writer 21` used 61,722 tokens in total. These are independent assignments using pre-existing recall. Dates overlap, and drafts never feed later assignments. This tests consistency across five fresh matches, not a ten-match learning sequence.

The profile explicitly names “in my day”. Case-insensitive counts in draft order were 1, 1, 2, 3 and 1. One opened with those words. Four opened with “There was” or “There is”. In the same save 105 of 122 published article bodies carried the phrase, 24 at the very start. That comparison spans different workflows. The fifth draft independently retrieved two 6–0 defeats from club memory. Those records establish results, not Paco’s attendance. His profile supplies neither a playing career nor a team allegiance. No profile or publication changes were made.

### Private loyalties and return fixtures

The 36 fictional staff writers and Away Days columnist have individual histories in `app/services/writer_backgrounds.py`. Each has a formative experience, a club they support, a club they dislike and a blind spot. Replacements and custom hires get stable fictional backgrounds. Retired footballer pundits keep their archive-derived careers and loyalties. A reporter’s private fiction can shape their questions and opinions. It cannot establish a football fact, a quote or personal attendance.

Normal staff setup stores the background alongside existing profile data. Once stored it follows the person between papers. Matching fingerprints retire only unchanged stock voice instructions. Custom wording survives. Read-only trials resolve the same defaults in memory. The article writer and Five Ws trial both receive this background. Private here means unavailable to readers. A configured model receives the fictional profile when writing. Private diary entries and colleague relationships stay out of the trial.

Paco’s amateur career, cinema connection, affection for Valencia and resentment of Madrid’s prominence are new fiction. The same five matches above ran once each again with identical briefs, Flash, Five Ws, five notebook slots and final selection. The old expression fell from eight occurrences to zero with no phrase filter. Total usage rose from 61,722 to 62,660 tokens. No new draft used connections. The Sevilla opening showed the dry voice well, but the Pamplona draft lost the older story. This is a paired sample with several profile changes and stochastic generation.

These unedited drafts bypassed publication checks. Girona had already won away in Düsseldorf on 25 November. The Villarreal report assigned saves for both teams to one keeper. The sequence of 2–0 wins over Pamplona holds only in league play, with a Spanish Cup defeat between them. The retained evidence and the full research trail can differ. Check the original fixtures before claiming a first or a streak.

### Reporter-led questions before research

For solo named Five Ws notebook trials, Flash gets one separate request before it sees the statistics or menu. It sees the dated score, goals, competition, byline and existing memories. It proposes its own question. There is no prescribed topic, tool or example. The question stays available during research and final selection, can change or be dropped, and occupies no evidence slot. The filing call gets the brief and selected records without the question. A malformed pitch falls back to open research. Inspect notebook.pitch and subsequent turns with a question field. Anonymous trials, editor mode and live publishing are unchanged.

Same five fixtures, same profiles, same eight-lookup ceiling and five slots with reselection. The earlier baseline cost 62,660 tokens. Asking for a question alongside the first calls cost 71,360. Asking separately before statistics cost 77,062 including the extra request per fixture. Both new batches made 40 enquiries. In the latter batch Paco recalled his 1 November Villarreal headline in his pitch but dropped the Valencia comparison when filing. None used connections. Both batches misdated Valencia’s second goal in the headline, despite a 46th-minute goal after first-half added time. Neither establishes an improvement in feature writing. One draft per condition, no publication checks or publication.

### A feature for tomorrow’s back page

Use `--feature --writer 21 --five-ws --notebook --stats --reselect` with `scripts/research_trial.py` to commission one private feature. The editor says the report has already run and gives the writer tomorrow’s back page. The earlier pitch step already said the editor had a report. This trial changes the assignment throughout research, selection and filing. No subject, question, preferred tool or feature template is supplied. Tomorrow describes the edition. The evidence cutoff remains the match day. This flag neither publishes nor schedules stories. Leave ordinary coverage alone unless an editor chooses a particular assignment.

DeepSeek Flash on 1561297, 1561299, 1561311, 1561312 and 1561743 used identical profiles and match briefs to the previous run. Both batches used 40 lookups. Tokens went from 77,062 to 80,406. Four features consulted connections and two retained historical defeats. Four leads used the same opening construction. One run per fixture cannot establish causation. The desk preferred Las Palmas after editing, with Pamplona second. These drafts bypass publication checks. Examples to correct include the attribution of possession to the losing team at Getafe and treating Pamplona’s board and supporter objectives as set in the same year.

### Filing from a conference

Run `scripts/research_trial.py` with its usual archive, fixture ID, model and new output path plus `--conference conference.json --item 1 --writer 20 --stats --notebook --five-ws --reselect`. Item numbers start at one. Use the approved fixture and byline for each assignment. The script checks fixture membership, table date and the commissioned name. It does not infer a subject from free text. For a roundup choose the anchor fixture. The wire carries the other scores and standings. Each writer receives the editor’s format, assignment and rationale, not colleagues’ drafts. The game date remains the cutoff. The request to write for the next edition does not make later results available. This is a private experiment without production fact checks or publication.

The season tool supplies a club’s dated league results, shots and shots on target as one notebook record. Opponent ranks refer to the table at the research cutoff, not the day of each earlier game. Missing shooting data stays null. Final selection replaces saved rows. The index now identifies season records and shows which IDs the reporter had saved.

The 4 December 2064 private edition used items 1–6 with fixture IDs 1561294, 1561297, 1561297, 1561296, 1561301, 1561299 and writer IDs 20, 19, 21, 19, 20, 21. Flash’s first Valencia analysis dropped the season evidence at reselection. Refiled item 3 after improving the index. The six retained drafts cost 107,735 tokens. The discarded first draft added 20,681. The edited proof corrects errors including four wins against the current top half, only one Valencia defeat at home, Barcelona’s one shot on target as the season low, and three points for Girona. Other changes included headlines, cuts, additional verified detail and rewritten passages. Preserve original drafts for evaluation.

## Investigative reporting and private leads

Named Five Ws trials can opt into a longer investigation. Example using the third original Spanish Daily commission, with a new output filename and an existing conference file.

```sh
PYTHONPATH=. .venv/bin/python scripts/research_trial.py "$ARCHIVE" 1561297 deepseek-flash valencia-proof.json \
  --writer 21 --conference conference.json --item 3 --stats --notebook --five-ws --reselect --capacity 10 --investigate
```

The trial reads the save and library, writes a local proof and may store one private follow-up. The selected model receives the research and reflection prompts. Hosted calls are billable. No publication or changes to scheduled newspaper generation. The extended mode allows 16 tool lookups, up to two per turn. Notebook capacity is independent of that limit.

The shared Research menu exposes these operations in app/services/investigations.py. Use a club name or club ID as subject. List responses have eight rows per page and next_offset when more are available. Dates are ISO calendar dates. Most club queries use the latest played league and default to the current campaign. Optional since dates can go back 366 days.

| Tool | Evidence and limits |
| --- | --- |
| squad | League appearances by recorded starting role, age, goals, assists, shots, key passes, rating, last appearance and dated injury reports where available. Optional position and since. A substitute may have a separate row. Missing injury data cannot establish fitness. |
| tactics | Fixture IDs, starting position counts and both sides’ player totals, including xG, crosses and errors. Optional since. Shapes alone cannot establish instructions. |
| match_file | Open a completed fixture by fixture ID and optional match section such as lineups. Uses that fixture’s date. |
| campaign | Supply until to reconstruct a previous league campaign at that date. As with season, ranks and half-table splits use the requested cutoff for all opponents. Each game now includes a fixture ID. |
| signings | Recorded arrivals including loans, base fees in GBP and subsequent league appearances, starts and returns at that team. Optional since. |
| finances | Recorded incoming and outgoing deals in the trailing year. Fees exclude unrecorded terms. They do not establish money available. |
| recruit | Supply an observed position code. Searches league starters with three or more starts in 120 days. Screens on previous fee or a dated contract ending within a year. Default fee ceiling is the largest incoming fee in the trailing year, adjustable with max_fee in GBP and capped internally by dated budget when known. A missing ceiling requires an explicit one. Check current club, role, wages and availability independently. No hidden ability ratings, asking price or claim of contact. |

### Valencia trial, 3 December 2064

DeepSeek Flash used 27,253 total tokens on the original commission and 40,263 on an independent open brief, including reflection. The open brief supplied Valencia's tally and gave Paco the back page. Both received the same results sheet and profile. Both chose opponent strength. Only the open version investigated tactics and the squad. Neither pursued transfers. The open draft found one shot worth 0.01 xG at Ponferrada. It miscounted nine bottom-half fixtures, confused the sequence of matches and attributed its own October column to a colleague. The original incorrectly listed Vigo among Barcelona’s dropped points. Hold both drafts. Explicit split totals, direct fixture IDs and clearer ownership of past headlines were added after these runs. Their effect on future copy has not been measured.

Run tests with `.venv/bin/python -m pytest -q tests/test_archive_research.py tests/test_conference_trial.py`.

## Editorial follow-up

Use the investigative command above with `--follow-up` for a discretionary review. Add `--challenge` to request a first challenge. These modes are separate from the older scripted `--editor` experiment. Neither affects production. For the open Valencia trial the commission was a 700-word back-page feature giving the reporter Valencia’s tally and freedom to choose the subject.

The first draft uses the usual Five Ws notebook. A separate model request sees the assignment, dated briefing, draft, retained rows and previous editorial questions. It receives neither the reporter’s private background nor the personal journal directly. It can accept or send back a question. The challenge option asks for a return on the first pass only. A malformed review gets one formatting retry and is marked invalid on continued failure. Neither acceptance nor exhaustion of the review budget is fact clearance.

A return permits up to eight further lookups. The reporter receives the retained evidence, prior lookup list and editor’s question. The reporter may disagree, stop or reselect evidence. The previous draft stays out of the evidence and rewrite request. A maximum of two returns produces up to three drafts. Only the last selection feeds the future journal. The private proof includes notebook.reviews with each draft under review, decision, lookup boundary and any challenge or retry flag. The last article sits at the top level. Additional requests incur model charges.

The 3 December 2064 Valencia trial replayed the identical first selection and draft for two branches, verifying the evidence and trace before resuming. Flash returned an unreadable initial decision under the first parser. Discretionary review accepted on replay. A separate challenge branch used 10 initial lookups, then 6 and 7 more. The editor miscounted the split, later identified an unexamined defeat at Barcelona and proposed the interpretation the writer adopted. Paco opened the match statistics, chances and goals. His filed copy reversed the keepers’ saves and misstated a four-week interval. No recruitment search occurred. Across the original run, review replay and challenge continuation the API reported 38,309 + 7,290 + 85,706 tokens. These totals include retries and journal work. Season records now include total played and split points and goals computed from dated fixtures.

## Players and the rankings tool

The default is **FM season average**, all positions and at least 450 league minutes. Read [Player rankings and evidence](player-rankings.md) for the calculation, validation, coverage and Undo. The primary board requires a verified record for the desk’s date. An empty result can mean a missing snapshot or insufficient minutes. It is never a zero rating.

```python
desk.answer("rankings", {})
desk.answer("rankings", {"league": 11, "subject": "Chelsea"})
desk.answer("rankings", {"league": 11, "profile": "role", "subject": "person:2002595972"})
desk.answer("rankings", {"position": "striker", "profile": "support", "subject": "Valencia"})
desk.answer("player_rates", {"subject": "person:2002434232", "since": "2064-07-01"})
```

The example IDs and date belong to the reference career. Omit subject for discovery. A subject filters after ranking. Pass the next offset for later pages. With the default profile, cite `rank`, `pool`, `season_average`, `rated_appearances` and `minutes`. With `profile="role"` the only rank is `fm_rank` from the primary pool. Report `minutes` out of `season_minutes`. Use `covered_minutes` for each measure. Only measures in `season_measures` can support season claims. If `season_claim_allowed` is false or the denominator is unknown, describe only the observed sample. Check the source of the average, assignment minutes, covered minutes, peer scope and sample size before citing a percentile. A role or duty filter without a profile requests role analysis.

### Position-wide profiles

These optional views use recorded league starts, exclude substitutions and require a common sample for their measures. The trailing window defaults to 180 days. A centre forward’s Support profile uses key passes, assists, completed passes and dribbles. The Attack profile for centre forwards uses goals, xG and shots on target. The profiles are analytical choices independent of actual duties. Percentiles use midranks and the score averages them equally. The elite reference reports medians of the top tenth, including ties, when at least 20 qualify.

### Match performance fields and per 90 calculations · 16 December 2026

Players → Build-up combines progressive passes, completion percentage, open-play key passes and dribbles. Circulation compares passing volume and accuracy. Creation combines open-play key passes, xA, progressive passes and fouls drawn. Pressing uses completed pressures, possession won and sprints. Ball winner includes possession won. Stopper counts defensive shot blocks. Possession lost remains contextual because risk and ball involvement differ across duties.

Player → Stats and the newsroom share `player_rates`. Both include substitutes, split teams and competitions, and default to 180 days through the requested day. The newsroom accepts an inclusive start date. Each measure uses 90 × sum of observed totals / sum of minutes in those same appearances. Ignore zero-minute appearances. Without a known duration outside league play, skip the match. No sum of competition rates or average of per-match rates. Only the position-wide statistical profiles require a common sample. A missing statistic stays unknown. A recorded zero counts.

```python
desk.answer("player_rates", {"subject": "person:2002850455", "since": "2064-08-03"})
desk.answer("rankings", {"position": "central", "profile": "build"})
```

The match performances section provides individual match counts. Research ends on the desk's date. A journalist can investigate a pattern without receiving an assigned conclusion.

#### Checks against FM on 9 December 2064

Reassembled Chelsea appearances from overlapping match reports, counting each game once. Values below give count and recalculated per 90. All eight rates match the two FM Stag screens to two decimals.

| Player | Minutes | Progressive passes | Open-play key passes | Completed pressures | Sprints |
|---|---:|---:|---:|---:|---:|
| Marcelo Formicola | 927 | 45 / 4.37 | 27 / 2.62 | 56 / 5.44 | 188 / 18.25 |
| José Calderón | 1,353 | 125 / 8.31 | 29 / 1.93 | 34 / 2.26 | 366 / 24.35 |

The offsets in the saved player record are 164, 162, 147 and 168 respectively. None of the 57,207 recovered rows has more progressive passes than completed passes or more open-play key passes than key passes. The candidate pressure attempt count at 146 fell below completed pressures in 64 rows. Omit attempts and success rates.

Possession won and lost (137 and 138) have indirect validation. They flank clearances in the same order as the game counters. Myers' 16 Chelsea matches yield 154 won and 145 lost. Summing competition rates as the skin appears to do gives 62.27 and 58.28 before internationals. Adding 39 and 25 over 325 international minutes reproduces 73.07 and 65.20 to display precision. Those residual international totals are inferences and are never stored. Four international reports lack these fields. The league sample alone gives 60 progressive passes over 852 minutes (6.34). The screen's 50.22 covers multiple competitions and is unsafe to import.

Fouls drawn and offsides (60 and 61) sit between fouls and cards in game order. Myers has nine drawn across club reports, matching the competition breakdown, and zero offsides. Defensive shot blocks (54) match the opponent's blocked attempts (42) in 474 of 505 home-side comparisons. The two event counts sometimes differ. Keep them separate. The shooter's blocked attempts previously entered both defensive profiles incorrectly.

#### Historical recovery

Run `PYTHONPATH=. .venv/bin/python scripts/restore_player_stats.py WORLD.sqlite3 SAVE.fm ...` for a dry run. Back up the archive before adding `--apply`. Use overlapping saves from the same career. Match both ordered lineups exactly by side, slot, distance, rating, passes completed, goals and substitution times, requiring at least ten positive distances on each side. Skip ambiguous matches and conflicting reports. Fill null figures and missing report headers with recorded duration and stadium in one transaction. This does not advance the save date or rewrite published pieces.

The 7 December archive matched 2,030 fixtures across seven files. That earlier check used 9 December for validation only. The subsequent current-season import included the 9 December records. Future save imports carry the new fields. Live feeds lacking them leave the columns empty until a matching report arrives.

### Keeper shot stopping · 16 December 2026

The optional Shot stopping profile compares (FM xG for on-target attempts − goals conceded) × 100 / shots faced, using only starts with measured xG on target. Estimate shots faced from held, tipped and parried saves plus conceded goals. The score is a percentile within the qualifying pool. Higher means a better gap relative to peers. This is a comparison of recorded outcomes. FM's xG on these attempts can run well below observed goals across the entire pool. It does not isolate placement, individual fault or overall keeper quality.

Saves per 90 no longer enter the score. A start without shots adds minutes without changing the gap. Show all qualifying starts and shots separately from the measured subset. Require the selected minutes floor on measured starts and at least 20 measured shots. This is a provisional editorial threshold to reduce volatility, with no promise of statistical certainty. Below either threshold the page shows Unranked. Direct subject queries return the evidence with null score and rank. Discovery and elite medians use ranked keepers only. The recovery script now restores missing keeper xG from exact report matches.

For the 365 days through 7 December 2064 with 900 minutes selected, Elias Jimenez had 19 league starts, 44 shots faced and 16 conceded. Twelve starts had xG coverage, with 29 shots, 5.622 xG on target and 11 conceded. The revised ranking was 71 of 87. The 180-day view covered 16 shots and withheld the rank. Awards and club identity have no weight.

### Recorded roles and kick-off duties

The match performance and recent appearance tools return the starting position, FM's recorded match role and, where available, the duty in the matching kick-off plan. A blank is unknown. A single recorded role does not establish how many minutes the player spent in that role. These fields determine the diagnostic sample and have no weight in FM season ordering.

The report stores a single role bit in the eight bytes at player offset 113. Recent form stores the bit index at offset 23, where zero is goalkeeper. Both use the Formation role dictionary. The report takes priority. A substitute can have a recorded role. Unused players do not receive one.

The replay's first two pairs of tactical headers describe the two sides' opening plans and reserves. Require 11 distinct matching positions including left and right before assigning a plan. Apply active personal instructions only for the corresponding player and slot. The plan and the recorded role can differ. Show a duty only for matching roles, and leave unrecognised duty bits blank. No subsequent switches or substitute duties are inferred.

For historical recovery run the following from the project root using the archive environment. Both commands preview by default. Back up the career before adding `--apply`. Use the same career for every input and run the match step first on a migrated archive.

```sh
PYTHONPATH=. .venv/bin/python scripts/restore_match_roles.py "$world" "$career_index"
PYTHONPATH=. .venv/bin/python scripts/restore_form_roles.py "$world" "$save" "$older_save"
```

The match step checks the captured file digest, date, opponents and each playing lineup's figures. The form step matches player, teams, date, passing and goals and ignores conflicting records. Neither step creates fixtures. On the December 2064 career check, all 12 Chelsea appearances on Valera's form screen agreed with the save. The latest one against CFR Cluj was in the save beyond the archive fixture cutoff.

### Player ratings by assignment

Select **Role analysis** or ask for `profile="role"`. Each club, competition, position group, role and matching opening duty has a separate sample. Include starters at their opening position and substitutes at their recorded final position. A missing duty stays unknown unless FM24 allows exactly one duty for the role. The raw plan stays unchanged. An absent role excludes the appearance. The reported minutes describe the appearance associated with that assignment, with no inference about the exact minute of a tactical switch.

The role and duty determine the measures. Advanced forwards emphasise finishing, conversion and on-target output. No dribbling requirement applies. A supporting Complete Forward is also assessed for creation and link play. For keepers the measure is the expected goals gap per 100 measured on-target attempts. Workload alone earns no points.

Compare each observed measure with peer midranks. Lower offsides and fewer possession losses per 100 attempted passes score higher. Those two measures, fouls drawn and sprints receive one quarter of normal weight. Each weight also reflects minutes with evidence for that measure. Undefined percentages are omitted. Rank the resulting mean against the same peer composites to put single-measure and multi-measure roles on comparable scales.

Start with role and opening duty, then broaden the reference to the role across duties and finally the position when fewer than 20 spells qualify. The subject’s sample stays fixed. Below five peers suppress the score. Elite figures are medians for the top tenth of the leading group, including ties, with at least 20 qualifying spells. Outside the leading leagues the score uses local peers. Check both the scoring pool and the elite reference before quoting either.

### Combined scores and the season comparison

Role analysis returns evidence in FM order. There is no role leaderboard. To inspect an optional single-role score, specify a role such as `desk.answer("rankings", {"league": 11, "role": "Advanced Forward"})`. The score requires 450 scored minutes in that one role at the same club and league, even when the selection minimum is lower. Duties within the selected role contribute by measured minutes. There is no score across different roles. Keeper assignments below 20 measured on-target attempts show shots faced, goals conceded and xG on target without a gap percentile or score.

The duty field combines evidence. The opening duty and its minutes refer only to recorded plans. Fixed-duty minutes are derived separately. Unknown duties form a separate sample and the reference for that sample starts with the role across duties. Do not describe a fixed duty as a recovered tactical instruction.

The 90% rule applies to exact minute counts before rounding. Mixed seasons and missing denominators fail the check. It applies to statements based on tactical evidence. A verified FM season fact, such as a league average, is independently reportable. These are instructions and structured evidence for the reporter. There is no automatic check of every sentence in a finished article.

Verified averages take priority. Where no verified record is available the role view alone can show a marked estimate from reports rounded to tenths, omitting substitute appearances below 15 minutes. In the first English top-ten check this approximation matched eight displayed averages and missed two by 0.01. The verified board subsequently matched all ten. The separate historical season table retains its own aggregation conventions.

Live sync refreshes current season totals when match players arrive and logs displaced rows for Undo. The optional capture worker fills missing roles from verified recent lineups. Incomplete evidence leaves roles blank.

### Private editorial lessons · 16 December 2026

In a named research trial with `--investigate`, the reporter journal now recalls editor-approved methods across clubs. The private output lists `lesson_codes`. These codes select fixed guidance for research, record selection and writing. The independent editor and the questions journal do not receive the guidance as evidence. This does not train a model or change edition production.

After a reviewed assignment, use `journal_for(archive, writer_id).teach(day, fixture_id, codes)` with the assignment date and reviewed codes from `reporters_journal.LESSONS`. Only later reporting days see them. Repeated entries have no additional effect. The separate lessons table contains codes and provenance only. Drafts cannot add instructions. The three Manchester codes are `reconcile`, `missing` and `coverage`.

Paco Esteve (21) received all three for fixture 1561425 on 6 December 2064. The Rotherham test used an open player brief, fixture 1561430 as background and the 9 December research cutoff for the FM snapshot. The ordinary match trial uses the fixture date. In this trial the lessons reached both research and filing. The writer got the season line right but missed the early concentration of assists, reversed two dates and reported eighth as second. Hold the draft. The guidance is advisory and this single trial cannot establish a learning effect.

### Luna’s open morning conference

The optional [Luna runner](../scripts/luna.py) connects a saved OpenAI agent to dated archive queries. It uses the OpenAI project key stored in FM Club Archive. Install the optional dependency with `.venv/bin/python -m pip install openai==3.71.0`. Run from the repository root. Supply the actual agent ID, an ISO in-game date and a new private output directory.

```sh
PYTHONPATH=. .venv/bin/python scripts/luna.py "$ARCHIVE" "$LUNA_ID" "$DAY" "$OUTPUT"
```

Use `--connect` once for a Luna definition with no tools. This persists the function descriptions. The runner must be active to answer queries. Each invocation starts a new session. To carry over leads, add `--previous path/to/desk-note.md` with the earlier desk note from the same save. No scheduled jobs or newspaper publication occur.

The first input consists of an open invitation, date, limits and a seven-day index of competitions with completed fixtures. There is no anchor fixture. The agent may make up to 36 read-only requests. Results can span up to 366 days and player appearances include competition identifiers. Requested records and any previous note are sent to the configured OpenAI project. The local output contains the brief, private research log, session reference and original dispatch. Keep these out of source control. The agent has no shell, public web search, raw database access or write tools.

### Margot Vale’s independent review

Use the same runner with Margot Vale’s saved agent ID and the original draft. Add `--connect` once if her agent has no tools.

```sh
PYTHONPATH=. .venv/bin/python scripts/luna.py "$ARCHIVE" "$MARGOT_ID" "$DAY" "$OUTPUT" --review "$DRAFT"
```

Each review opens a fresh session with the edition date, neutral instructions and the draft text. The runner omits the competition index and rejects `--previous`. Margot can request up to 36 archive lookups. The draft and requested records go to the configured OpenAI project. The local folder holds her private `review.md`, the exact brief, session reference, any research log and available token usage. The runner neither forwards feedback to the reporter nor publishes the draft.

### Vera Sokolov in Settings → Fact checker

The selection `agent:vera-sokolov` is per archive. It resolves the unique saved Vera Sokolov agent in the configured OpenAI project. The ordinary GPT-6 Luna option still runs the original model-based checker. The writer, editor and top-story choices are independent.

Each initial newspaper check sends the draft, selected desk records, the reporter’s answers and requested evidence to OpenAI in a new paid session. The app answers up to four read-only lookups per session through the shared newsroom tools at the story cutoff. A revised draft can require another session. The saved agent has no background access to the files. Generated biographies are secondary reporting.

Vera checks results, scorers, venues, competition outcomes, completed moves and other consequential events. Local and hosted findings go back together once. If the writer returns unchanged copy, the desk uses the original findings. Changed copy gets one more review. The desk cuts unresolved sentences and uses the original lead headline if needed. Empty or unsafe copy and failed checks remain subject to the normal hold and national bulletin rules.

Each assignment keeps a private evidence list in memory for one revision. The first review receives the assignment’s compact evidence notebook. Later sessions get the numbered draft with edits and neighbouring paragraphs marked, plus up to 80 cited findings and disputes. Check changed meanings and new assertions. Local checks still read the entire article. The case expires when the assignment finishes. A changed world file, WAL or cutoff triggers a full review. The in-process cache shares up to 256 game record answers (competition index, results, table and match files) by world snapshot, date and exact request. It saves database work. Returning a cached answer to an agent still consumes input tokens.

Allow harmless fictional colour, including short quotes without transcripts. Verify material facts inside the colour. Form totals can provide context. Minor statistical differences, timing trivia, appearances and games remaining should never trigger a rewrite. Archive biographies and other non-newspaper texts retain their own checks.


Use `inspect` with a club ID and `schedule` for the next 40 fixtures recorded by the cutoff. The reply omits all future scores. Use `meetings:OTHER_NUMERIC_ID` for the latest 40 completed meetings through the cutoff, including that day. Both lists are paginated. An absent fixture can reflect incomplete coverage.

Vera is no longer asked to audit day intervals. A unique case-insensitive match can restore the original wording. A missing or ambiguous quote triggers one targeted repair session for the defective items. Valid items stay in the review. Failed repairs hold the story. Each new session may incur charges.

The 11 December 2064 private trial used the original excerpts and evidence in a fresh session. Vera found Formicola’s goal in fixture 1561898 and Bragança Paulista in the biography for club 317. The biography alone cannot independently establish the town. A separate automated draft exposed a date subtraction error, covered by the fixture-pair check and tests/test_vera.py.

### Margot Vale as assigning editor

Settings → Editor → Margot Vale selects the saved agent in the OpenAI project for this archive. One paid session covers the cycle when pitches are available. The archive finds leads first, filters by beat and previous coverage, and offers up to 60 eligible pitches per paper plus required stories. Margot can investigate with six read-only lookups, order each paper, choose full stories or briefs, nominate the priority stories and give reporters questions. The first 24 pitches per paper carry fuller context.

The archive checks story ownership, duplicates, space, and required coverage. It preserves specialist columns and uses the existing staff rotation when a writer is unavailable. The angle enters the writing prompt as a question to verify. Invalid, duplicate or wrong-paper selections are skipped individually. Valid assignments, angles and eligible top picks survive. A missing paper or one with only invalid choices uses its points picks, subject to normal space and ownership rules. An explicitly empty list still allows mandatory coverage. If no assignments survive or the meeting fails, the existing points plan takes over. Writing and fact-checking remain independent settings. A private trial for 11 December 2064 is recorded in Newsroom trial/2064-12-11/Margot-desk.

### Newspaper commission and reporting evidence · 17 December 2026

Every newspaper assignment now starts with the paper, date, assigned personality, headline, reporting question, length and filing format. Up to six lookup identifiers point to dated records. Regular stories and marquee stories retain the question for rewrites. Fixed columnists keep their voice. If the editor supplies no question the reporter uses a standing editorial question.

Writers and Vera receive the same dated desk records, including on correction. The archive selects structured facts from the lead after applying the story cutoff. The limit is 1,800 characters with up to 12 complete entries per list. Lists may be partial. A scheduled fixture can be later than the cutoff. Interest, rumours, bids and completed transfers retain their distinct meanings. A headline or reporting question alone is not evidence. The reporter omits missing background silently. Vera only challenges a supplied fact with comparable evidence.

The writer gets up to four optional read-only lookups per story, with no new research during corrections. Replies over 500 characters use previews with detail documents or pagination. The full notebook, earlier articles, background notes and memories stay off the initial prompt. Local checks retain the notebook. Vera also receives the draft and the reporter’s own answers. Corrections return the latest draft, targeted feedback and that reporter’s research. Qwen on oMLX uses a 2,048-token thinking budget for newspaper research. A provider rejecting research tools stops the request.

Compare positions before the matchday and at the reporting cutoff only when the team played one more game. Crisis counts cover competitive games across competitions. Report a competition split only after matching every dated score to an unambiguous fixture. Revision sessions carry fixture identifiers, replay goals and relevant chances alongside prior findings. A summary with no assist detail cannot disprove a recorded cross.

The private two-story trial used the saved agents in The English Daily. See Newsroom trial/2064-12-11/Newsroom-four/comparison.html for the articles, counts and timing assumptions. The additional revision check used the same first Cluj revision after the evidence fix. That private check covered one revision. A separate [production cycle](release-2026-12-17.md#what-happened-on-17-december) subsequently filed 23 articles.
