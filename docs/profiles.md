# Player and club profiles

Open a player or club in the desktop Archive. The opening photograph, story extract and key numbers lead into the tabs. **Read the story** opens the player biography. **Read the club story** opens the club chronicle. The full text, picture tools and writing controls remain available without crowding the cover.

## Player → Story

Select a bar to see a season's clubs, league appearances, goals, assists and recorded trophies. The horizontal axis is the **starting year**. A diamond marks honours. Bar height counts league appearances including substitute appearances. The initial selection is the first season with the highest appearance count.

A mid-season move produces **one bar and separate club lines**. For example, 15 games for one club and nine for another make 24 games in that season. The Stats tab counts distinct seasons but retains both rows. All-competition totals, when displayed, include the league games. Do not add them together. A season with cup appearances alone can have a zero-height league bar.

Use the chapter index to jump within the biography. A recognised club can link to its page and show league figures. A chapter tied to a single season shows the relevant club's figures for that season. An undated club chapter can show career totals for that club. International chapters can show senior caps and goals. These figures come from the current archive, while the biography date belongs to the saved text. Later imports can move the totals ahead of the prose.

**Biography and writing tools** contains the voice selector and Write bio or New bio. An existing biography already receives the layout. Requesting a new bio replaces the saved text and uses the selected Archive texts model, which may be hosted. The [lazy writer](lazy-writer.md) only fills gaps.

## Club → Story and History

Select a decade in **Story** to see its winning competitions and seasons. The chart opens on the earliest highest total. A title in 2039/40 belongs to the 2030s. Only honours with usable season labels enter the chart. The cover total can include undated records. Empty intervening decades have no selectable detail.

Chapter markers can link to managers and club legends. Each recorded completed spell can show its own wins, draws and losses. An active appointment has no completed-spell record. The chart does not infer a current win rate from incomplete fixtures. Expand **Story editions and writing tools** for generation and earlier versions. See the [club writer contract](club-timeline.md).

**History** is the season-by-season reference, including league positions, points, silverware, leading scorers and appearance leaders. Select a season to open it. This separate tab is useful when checking a narrative against the underlying record.

## Missing content

A club cover uses an archive stadium image, stadium pack or club photo, with crest or lettering available as fallbacks. Player covers prefer a wide picture or action photo, then the portrait or initials. The opening extract can fall back to a recorded career highlight or club record. Missing prose does not block the charts. Missing images, uncertain names and incomplete dates can leave individual markers unillustrated. Photos can be managed in **Photos** for players and **Pictures** for clubs.

## Writer and renderer contract

The player notebook supplies season labels and club names. The writer returns two plain strings in JSON. A minimal formatting example follows.

```json
{
  "summary": "A right-back whose career took him to Lyon.",
  "profile": "2063/64 · A move to Lyon and a new beginning\n\nHe played for Lyon.\n\nThe international years\n\nHe won 12 caps."
}
```

Use a date only when that season appears in the player's notebook. Use the full club name and separate each heading and paragraph with a blank line. The renderer accepts an exact year or split-season prefix, recognises longer headings and splits long paragraphs. An unrecognised date cannot create a new season. The renderer can also recognise a season in prose. A unique club name match, or a single club in the identified season, supplies the club link. Ambiguous multi-club references can be left unlinked. The player writer expects a string even though the club writer also accepts arrays.

For a dry run, call `player_timeline.timeline(career.rows, teams, profile, summary)` with the same rows and team lookup as the person route. It returns `player_seasons`, `intro` and `bio_sections`. Keep numeric graphics derived from records. Do not ask the model to calculate them. Display formatting does not rewrite saved biographies or verify every claim in them.

## Maintenance

- [World routes](../app/routes/world.py) supply [player](../app/services/player_timeline.py) and [club](../app/services/club_timeline.py) timeline data. Both use the shared chapter parser and [controls](../app/templates/world/_timeline_controls.html). Templates are [player](../app/templates/world/_player_chronicle.html) and [club](../app/templates/world/_chronicle.html). Styles live in [world.css](../app/static/css/world.css).
- Club overview skips historical league table and leader calculations. The first History selection fetches `/clubs/<uid>/history` and retains it for that page. If the panel fails, use `/clubs/<uid>?full=1#history`. [World queries](../app/services/world_queries.py) use the partial league index `ix_player_seasons_league` where present and a distinct lookup on older read-only worlds. Below-fold images can load lazily.
- Check wide and phone layouts with a split season, a long heading, a missing portrait, an undated chapter and a club with no honours. Check navigation from both cover links and direct fragments such as `#story`, `#about` and `#history`.
- Run `python -m pytest -q tests/test_player_timeline.py tests/test_club_timeline.py tests/test_world_pages.py tests/test_world_stories.py` from the repository with its environment active.
