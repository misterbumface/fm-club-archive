# World Sport publishing and the archive clock

Updated 17 December 2026. The football date in the worked example is 11 December 2064. See the [release record](release-2026-12-17.md) for what was installed and the [newsroom guide](newsroom.md) for how the papers are made.

## Which page should I compare?

| View | What it shows | When it changes |
| --- | --- | --- |
| Newsstand | Each outlet’s most recent visible edition, with its own lead and links to earlier editions | When editions change or another save becomes available in the archive |
| Desk | Visible drafts, latest published editions and controls to make or correct editions | After local changes or an import |
| Preview website | World Sport built from the current local records, using the public front page, sections, story selection and templates | On a fresh request, subject to short-lived caches |
| [worldsport.uk](https://worldsport.uk/) | The last deployed static export | After successful deployment |

Open **Preview website** from the Newsstand or Desk. Settings → Site also has a **Local preview** link. Use **← Newsstand** in the preview to return. The preview lives at `/preview/` in the archive. Its internal story links stay under that prefix. The standalone public application mounts the same blueprint at the root and has no archive controls. Its offline holding page is separate from the archive preview.

A national paper may lead with a local angle on Barcelona–Liverpool. World Sport has one combined front page. Across published articles sharing a lead key, it takes the newest issue date, then the more prominent version on that date. Articles without a lead key retain their own identity. The front page considers geographic reach, publication day, football content, competition reputation and lead score. Briefs and sections have their own presentation. A match can appear in the [UEFA section](https://worldsport.uk/uefa) without leading the homepage. Comparing the same route in preview and on the live site is the useful test.

## Football dates and the Champions League example

1. Check the game date of the latest imported world. Advancing FM or saving a file alone does not establish a new archive date. The reader uses the maximum game date in the archive’s world saves.
2. On the Desk inspect **Make editions**. The inputs use game dates and cap both ends at the imported day. When there is no new period, the manual default looks back to the preceding distinct cutoff or the normal cycle interval. Without an imported day, import before commissioning a cycle.
3. The start is exclusive and the end inclusive. For the December round use **From 2064-12-07 to 2064-12-11** to consider 8–11 December. An equal or reversed window is invalid. The server validates the dates before queueing work and the edition service checks again. A future fixture can be previewed if the schedule was already known.
4. Use **See the story leads** to inspect the available fixtures and pitches. An offline planning check found an 18-game Champions League round and protected European coverage for all five national dailies. A pitch can already have been covered. More leads than assignments is normal.
5. **Make editions now** can incur writing and checking charges. Check existing editions and the preview first. Republishing an existing edition requires no new writing.

The [visibility rule](../app/services/edition_visibility.py) requires **both publication date and knowledge cutoff** to be on or before the imported day. The app reads that day once per request. Legacy paper collections with no imported world retain their existing reading access. The restriction on making editions still applies.

The filter runs before choosing the newest paper and before public deduplication. It also covers desk drafts, back issues, staff lists, story threads, linked articles, club news, legacy issue pages, public edition dates, direct story pages and eligible highlights. The public ticker cache includes the cutoff. The rules hide rows without modifying their status. A future story link returns 404 while hidden. When a later import reaches both dates, the local edition can return automatically. Review those issues before the next website publication. Date filtering cannot improve old copy.

## Correct an edition and publish

1. Open **Desk → Unpublish to correct** for the relevant edition. Its archive status changes to draft. The last deployed copy can still be read online.
2. Edit, reorder, drop or rewrite the affected articles. The first article leads that edition. A rewrite can spend tokens. Manual edits do not automatically receive a new AI review.
3. Publish the corrected edition in the archive. Check the paper and the combined preview. If a story disappears, look for a more recent version of the same lead, a different section, a draft or a future cutoff.
4. In **Settings → Site**, check the intended domain and publish. Follow the Desk’s progress. Resume can reuse a finished export when its news still matches. A changed news signature forces a new render even on resume. Use ordinary publication after software or template changes.
5. Verify the public domain, the relevant section and an individual article. For a withdrawal check the old direct link too. If the intent is to remove a story from the internet before correcting it, publish the site while the edition is withdrawn, then publish again after correction.

## What the status means

| Display | Interpretation |
| --- | --- |
| Site not published | No last publication recorded in this archive |
| News sync unknown | A previous deployment has no comparable news signature |
| News changes to publish | The current fingerprint differs from the last recorded deployment |
| News in sync | The two news fingerprints match |
| Last publication failed | The latest recorded attempt failed. Check Settings and verify the site directly |

The [publisher](../app/services/site_publish.py) takes a SHA-256 fingerprint of the game cutoff, latest import timestamp and ordered visible published issue and article rows when rendering starts. A changed import can flag a difference even when the headlines look identical. Removing an article, editing its body or withdrawing an issue also changes the signature. Hidden drafts and future issues do not count as published news.

The completed export stores the signature in `.pages.json`. The deployment result carries the export’s signature into `publish_last`. A later edit cannot be marked published merely because it happened before upload finished. If news changes during rendering, check the indicator and render again. The export reads a working database over time and does not freeze it for the duration.

This indicator compares local records with a stored deployment receipt. It makes no network request. It cannot certify domain health, browser caches, externally changed deployments, every picture or related table, software versions or complete file coverage. Ordinary export reuse also checks application version and database timestamps. The page reuse stamp includes the imported day. The static export follows links within a file budget. Reaching that limit can leave deeper pages out even when the preview serves them.

## Release verification and repeatable checks

The 17 December deployment replaced a front page dated 1 December 2064 with one dated 11 December. The archive retained 11 future published editions containing 15 stories dated 13 or 17 December, plus two future draft articles. All 17 future article IDs were absent from the candidate story directories. No future content was deleted.

| Live check | Result on 17 December |
| --- | --- |
| [Front page](https://worldsport.uk/) | 200, all 91 story links identical in order to preview |
| [UEFA](https://worldsport.uk/uefa) | 200, all 36 story links identical |
| [Liverpool at Barcelona](https://worldsport.uk/story/3257/liverpool-make-barcelona-answer-for-a-european-night) | 200, 34 matching story links |
| [River](https://worldsport.uk/story/3253/four-minutes-that-did-not-move-river) | 200, 35 matching story links |
| Future story 3230 | 404 in both views |

Counts include repeated links. They measure navigation parity on the sampled pages. They do not establish that every page or image is identical. The local banner appeared only in preview. The post-deployment archive reported **News in sync**.

Run these from the project root using the project environment. The tests use fixtures and avoid a real deployment.

```sh
.venv/bin/python -m pytest -q tests/test_public.py tests/test_editions.py
```

The two date regressions cover hiding a later version before deduplication, advancing the import within one running app, nested preview links, blocking direct issue and story access, ignoring hidden news in the signature and detecting a body correction. For a real deployment also compare ordered story URLs after removing the local preview prefix. Check the date and response code independently.
