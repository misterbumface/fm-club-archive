# Newsroom, supporters and research

For the installed model choices, lookup limits, revision process and reference run, see the [December release](release-2026-12-17.md#reporting-and-the-assigning-desk). For the edition window, preview and live status, see [World Sport](world-sport.md). Private conference trials below describe earlier experiments.

Open **Staff** from the Newsstand or Desk. Choose a byline to see its journal and published work. Staff changes and assignments run automatically. The newspaper editor still decides which stories make the paper.

## Three different kinds of memory

| Memory | Time and evidence | Where it appears |
| --- | --- | --- |
| Journalist | Simulated football days, encounters, assignments, published work and career changes | Staff, writer journal and assignment decisions |
| Supporter | Dated club results, observed senior performances, honours, rivalries and club relationships | Candidate perspectives for newspaper stories |
| Research | A local writer pairs two source records as of a game date | Selected newspaper briefs, when relevant |

[Newsroom](../app/services/newsroom.py) keeps ordinary writers' state in their profiles under `newsroom`. Pundits have a separate career system. The first catch-up covers 28 game days ending on the save date. Later catch-ups start the day after the stored `newsroom_day_v1` clock. Reopening the same date does not simulate another day. This short initial simulation can draw on much older football records. It does not recreate decades of daily staff activity.

Daily steps consider assignments, travel, encounters, time off, relationships, career reviews and replacements. [Edition planning](../app/services/editions.py) considers suitability, prior coverage and workload. A byline remains attached to its published article even if the journalist moves outlets. A shared assignment can affect a relationship. It does not guarantee a dialogue or a joint article. The ordinary rotation remains available if commissioning fails.

## How a supporter forms a view

[Supporter memory](../app/services/supporter_memory.py) reconstructs perspectives for the issue window. Supporters can differ in outlook, attachment, how long they have followed the club and how quickly memories fade. Personal memories and inherited history receive different weight. As an example, an older supporter can remember a title-winning side when judging the present team. The event stays in the archive as its influence fades.

For selection debates, performances are grouped by observed position and player over the preceding 180 days. Starts, substitute appearances, ratings and goals contribute. Two starts qualify a player for consideration. With fewer starts, the player needs at least three appearances and either two goals or at least three ratings averaging 7.2 or higher. Hidden potential alone cannot put an unknown youth player into a supporter's preferred side. This ranking is an inference from senior evidence. A simulated opinion is neither an official board judgement nor a measured poll.

### When a supporter column is considered

The current match trigger looks back at most 14 football days within the issue window. It considers top-two-tier league matches with complete shot and on-target counts for at least 11 participating players on the side. The trigger is a defeat by three or more, or a scoreless side with either zero attempts or at least six shots on target. Missing data can never qualify as zero attempts.

A club must be followed or have reputation of at least 6,500. A recent supporter piece for the club imposes a 21-day gap. A familiar voice from the previous 90 days can return. Up to two perspectives enter a pitch, and at least one must offer a memory or selection argument. The pass proposes at most five clubs, once each. These thresholds apply to supporter columns, not all critical coverage.

Supporter history can produce a pitch. Earlier coverage and available evidence affect selection. Some editions will have none. These views belong in articles. The feature adds no separate management task and does not post to the social feed.

## Research and publication boundary

The [lazy writer](lazy-writer.md) runs [idle research](../app/services/idle_research.py). A valid response selects two distinct numbered source records. The private library stores a dated ResearchNote with its owner, source evidence, model and subject. See the [library migration](../migrations/versions/71aa62bd40af_private_research.py). Rebuilding the football database cannot recover these notes or the journalists' private state. Back up the library.

Attachment checks the issue date, lead date, club reference and relevance. Supporter notes must match the specific voice. Journalist notes require two published pieces by the assigned writer. Briefs, unassigned items and pundit pieces skip this pass. The writer receives only the selected source records and their identifying context. All generated questions, including those in legacy notes, are excluded. Raw private journals and research tables are not public pages.

Run `python -m pytest -q tests/test_newsroom.py tests/test_supporter_memory.py tests/test_idle_research.py tests/test_editions.py tests/test_news_editor.py`. When investigating a missing perspective, check the football date, eligible source records, recent coverage, assignment and final editorial selection before changing the model.

## Checking the story before publication

Every generated edition, brief, column, desk sample and AI rewrite uses [the shared writer](../app/services/article_writer.py). These checks run for local and hosted writers. Previously published copy and manual edits stay intact.

* **Match date.** A single fixture reference anywhere in a report sets the end of the match day as the cutoff, capped at the edition's knowledge date. A Friday edition covering Tuesday uses Tuesday's table, including other Tuesday results. Previews and multi-game roundups use the edition cutoff. The notebook keeps `facts_as_of` separate from `published_on`. Writer questions, earlier coverage, research selection and the checker use the same cutoff for match stories.
* **Player totals.** [Dated statistics](../app/services/dated_stats.py) rebuild affected current-season totals from dated team sheets when the saved counter covers a different set of games. An incomplete required sheet makes the total unavailable. These checks depend on the fixtures the archive actually holds. They cannot reconstruct every historical squad attribute. Run `python -m pytest -q tests/test_editorial_evidence.py tests/test_idle_research.py tests/test_story_leads_now.py` for delayed reports and research selection.
* **Results.** New league records include the dates and scores of wins, draws and losses. For stories with one or two identified sides the writer also queries the last five completed games and recorded results this month, up to 36 fixtures per side. Match reports stop at the match date even if the edition comes later. Extra time counts towards the score. Shootouts are labelled separately.
* **Research.** A match story needs the same fixture, the same pairing or a shared player to reuse prior coverage. The editor checks both journalist clips against the published byline, date, headline and subject before selection. If either fails, the next eligible note can be used. The editor also checks transfer, history and supporter records against the dated archive. A match confirms the source, without establishing the truth of every past headline. Rewrites clear stale recall and research references.
* **Claims.** The [editorial checks](../app/services/editorial_evidence.py) compare common first and only result claims with dated fixtures, respecting league, cup and venue qualifiers. A result before the month and no unresolved fixtures in the recorded window are required to accept a monthly first from that window. Missing matches in the underlying archive can still affect the conclusion. The checker looks for concrete counterexamples to claims such as “Chelsea haven’t won in December” and impossible points gaps against the saved table. It distinguishes taking a lead from adding to it and skips comparisons to a different season or expected standings when it recognises them.

Opinions, predictions, metaphors, perceived mood and tactical pressure need no proof. A writer may describe a win as a reprieve even during a long unbeaten run. The [fact checker](../app/services/fact_check.py) can still challenge an unsupported report of a specific act, such as a board issuing an ultimatum. The same filters apply to the model’s claims in both live copy and retrospective review.

Review the first draft and send combined corrections back once. With Vera selected, identical returned copy retains the original findings. Changed copy gets a second check. A surviving disputed sentence can still be cut if the second review misses it. A disputed headline can revert to the lead headline. If the problem cannot be located or no safe headline or body remains, hold the draft. A required story may qualify for a separate factual bulletin. Local rules still run when the model returns no claims, but cannot recognise every paraphrase or interpret every reaction.

The regression case is Chelsea 2–0 Leicester on 6 December 2064. Chelsea had already won 3–0 at Stoke on 2 December and had gone ten league games unbeaten. Run `python -m pytest -q tests/test_editorial_evidence.py tests/test_fact_check.py tests/test_idle_research.py tests/test_editions.py`.

## Retrospective audit

[The audit script](../scripts/newspaper_audit.py) reads both SQLite databases in read-only mode. Run from the repository with PYTHONPATH set to the repository root. Supply the archive directory, a private output directory and either `offline` or `local`. Run offline first to freeze the latest seven calendar days of publication, including the newest published issue date. Resuming with a snapshot outside that week is refused. Reuse that directory to resume, or use a new directory for a fresh snapshot. The output contains unpublished lead data and should stay private.

Offline runs calendar and points gap checks and rechecks journalist research eligibility. Local requires the selected oMLX writer, processes a reproducibly shuffled list one at a time and never calls the hosted checker. It reconstructs the notebook from each saved lead and the current world archive. Original tool conversations and historical database snapshots may be unavailable. Empty or failed extractions are retried across three passes. Check the coverage file for outstanding items. A completed review can include unknown claims or unmatched quotes.

The December 2064 audit has a companion report in the studio's Newspaper audit folder. Reload Audit.html for the latest results. Coverage.csv includes every article. Findings.csv separates verified errors from possible factual contradictions. Research eligibility and unsupported suggestions stay out of the public-facing count. Verified counts come from individual review. Model comparisons across seasons, age groups or reporting windows can produce false positives. A research link excluded by today's rules says nothing by itself about the accuracy of the copy. The audit never rewrites an article.

## Archive research trials

[Research from the scoreline](archive-research.md) describes the shared lookup tools, dated memories and unpublished comparison runner.

## Football loyalties

The private background stays with a fictional journalist through job changes. It records a formative experience, favourite club, disliked club and a bias the writer has to manage. These details inform judgement and research without supplying stock lines. The writer’s own published work and dated assignments remain separate from this fictional history. Existing retired-player pundits use their actual save careers. See [the return fixtures](archive-research.md#private-loyalties-and-return-fixtures) for storage, legacy upgrades, what reaches the model and the five-match comparison.

## Private morning conference

From the repository root, run `PYTHONPATH=. .venv/bin/python scripts/conference_trial.py "/path/to/archive" 2064-12-04 conference.json` with a fresh output path and configured DeepSeek Flash. This opens both databases read-only. The trial sends yesterday’s completed Spanish First Division fixtures (competition 67), basic stats, scorers and dated table to each active Spanish Daily staff writer in a separate request. Each receives only their own trial profile and dated recall. The editor sees the same briefing and all ranked offers, without the profiles. Pitches can reveal preferences. There is no live debate, quota, score weighting or automatic publication. Output includes the brief, pitches, decisions and token usage. The editor’s choices are proposals pending verification.

On 4 December 2064 eight results produced 18 offers and six commissions using 17,524 tokens across four requests. All three pitched Barcelona–Madrid and Valencia. Nobody got their first choice. The editor split the Valencia report and analysis and declined Vallecano. Lucía and Paco independently drew on their different 1 December Barcelona headlines. Lucía misordered the Pamplona goals in her pitch. The editor got the sequence right. Check rivalry labels and changes in league position from additional records before filing.

### Player comparisons

Use [FM season averages](player-rankings.md) for a league ranking. For a story about how the player performed, follow the [research examples](archive-research.md#players-and-the-rankings-tool) and cite the role, minutes and comparison group.

### Private questions across assignments

See [investigative reporting](archive-research.md#investigative-reporting-and-private-leads) for the trial command and tools. Each writer has a separate history in reporter-questions.sqlite3 under the archive directory. This is a local sidecar. Keep it private when sharing or backing up a save. The conference trial recalls relevant questions for each individual pitch. The editor sees pitches. Named investigations with --investigate read questions at the research stage and use an extra model call after filing to open, revise, close or decline a follow-up. Routine production is unchanged.

A question must name a participating club and cite one to three retained evidence rows. A revision must identify a recalled thread. An empty revision closes it. Source copies stay in the local journal. Row validation checks references only, so a reporter must verify the premise again. Recall is scoped by archive, writer and club, strictly before the reporting day, within 365 days. It shows at most four open threads, collapsing alternative drafts for the same club and fixture on one day. Older revisions remain on disk. No direct journal injection into final copy or public profiles. Questions may be sent to the configured model for subsequent research. No past articles were backfilled.

For a private editor–reporter exchange, see [Editorial follow-up](archive-research.md#editorial-follow-up). Editors may question a draft without access to the reporter’s personal notebook. Their interpretations can steer the reporting and their arithmetic can be wrong. Check factual claims against the dated records before using a proof.

## National papers · 17 December 2026

The planner reserves eligible local coverage before other outlets choose. Existing date, publication, beat and minimum score checks still apply. The editor sees reserved pitches marked must even outside the shortlist, picks the lead, assigns writers and angles, and can leave discretionary pages empty. A crowded paper can grow to hold its required coverage and one editorial choice. Specialists still have their own beats. A transfer across two covered countries can have an angle in each country.

* England, Spain, Italy, Germany and France get top-flight roundups even for a short matchday. A Chelsea report and a Premier Division roundup can coexist. The last roundup in a cycle carries a table note when the leader changes or clubs cross the historical drop line, where the archive can establish a comparable table.
* Domestic senior cups use a minimum competition weight of 3.35 (90 on FM’s reputation scale, with the existing crowd fallback). Results are grouped by competition and matchday. Title decisions, reported relegations and high-profile sackings are protected.
* A single European result qualifies even during a domestic break. Results are ordered by competition weight times the existing occasion multiplier, then local team reputation. The highest-weight available European preview within seven days gets a place, with story score breaking ties.
* Reserve the highest-scoring eligible completed transfer and all record moves, world stars (8,000 or more) and fees at or above the existing £20m big-bid threshold. In the absence of a completed deal, protect the strongest qualifying bid. Interest and rumours remain editorial choices.
* If a required news draft fails, use a short sports desk bulletin generated from its primary records when available. It uses no model, rejected prose or invented byline. Archive-desk pieces are marked with model archive-desk. The normal draft/publication setting applies. Missing data can still prevent coverage.
* The regular GPT-6 Luna chat writer uses reasoning effort none for tool requests, following the API rejection in the 17 December run. Saved agents have independent settings. Job progress reports completions in arrival order, including failed drafts.

Offline planning replays used the 2064 windows 4–7 December (five domestic roundups), 7–11 December (five European reports led by the Champions League), 15–17 December (no completed top-flight results) and 28 August–2 September (eight protected transfer slots across the five papers). These checks used open shortlists without previous publication exclusions. No paid articles were produced.
