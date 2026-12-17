# Match centre and replay queues

**17 December 2026 · Reporting evidence.** For key chances passed to the newsroom, the precise shooting position supplies the side when available. A broad delivery lane can describe a different part of the move. The change concerns the reporter’s description and leaves the underlying replay unchanged. See [match evidence](../app/services/match_replays.py) and [regression tests](../tests/test_match_replays.py).

## Watching a match

The match page combines the result and teams with available match records. [Match desk](../app/services/match_desk.py) builds automated copy, context and chance summaries from stored facts on demand. A commissioned report can sit above the automated version. [Text commentary](../app/services/match_text.py) is prepared privately and read from saved results. A match can have a report without commentary, tactical tracking or a 3D reel.

Use the goal selector to inspect a particular incident. In a current multi-goal 3D fixture, **Play** starts at the selected goal and advances to the following goals. Press Play again after the last goal to restart at the first. **Theatre** enlarges the viewer within the page. With viewer focus, T toggles theatre and Escape exits. Camera choices, playback rate, seeking and trail controls change the presentation. They do not change the recorded result or shot speed.

The tactical view and the 3D reconstruction use available tracking. The replay can infer positions between samples, movement by a receiver and a keeper's reach. Missing or sparse tracks limit what can be reconstructed. A visual touch, deflection or dive alone cannot establish an official assist or save. See [goal labels](goal-labels.md) and [assist attribution](match-assists.md).

## Preparing replays

These controls need the optional private Match Lab installation, its configured archive folder and the matching FM career. They are separate from the [lazy writer](lazy-writer.md).

1. Open the corresponding career in FM and leave it idle for extraction. Import the save in the desktop Archive to supply match records and, when configured, capture the match store.
2. On an eligible match choose **Generate 3D replay** for one fixture. For the backlog use **Settings → Archive → Background 3D replays**. Enabling the queue applies to the open archive. Pausing lets the current match finish. Opening Settings alone never requests extraction.
3. Check ready, remaining and deferred counts. Ready counts indexed files found on disk. A particular page still checks the fixture and media before showing a reel.

Live coverage goes first. Newspaper work takes priority over background rendering. Before starting another match, the batch also checks for manual replay work. These are cooperative checks between steps. A running step can finish. A Desk message such as “Asking FM for the replays of 26 matches” describes a newspaper evidence request. It does not mean 26 players will be embedded in the edition.

| Symptom | Explanation or next check |
| --- | --- |
| Missing background panel | Check the archive's `matchlab_dir` and the private `sync-replays` launcher. The public reader has no generation controls. |
| No generation button | A fixture record alone is insufficient. Verify the career capture, date, home and away teams, score, goal list and track coverage. |
| Waiting for FM | Check that the open career matches and FM is idle. Leave the Archive open. |
| Paused for space | Background preparation pauses below 10 GiB of free space on the output volume. |
| Deferred | The batch skips a failed request for the same fixture and source hash for 24 hours. Previously rejected or mismatched evidence can remain ineligible. |
| Ready match missing from a story | Check the published issue, article match reference and editorial selection. A ready reel alone does not force an embed. |
| Old movement after a viewer change | Check which HTML file the index selects. Previously exported self-contained viewers retain their bundled code until upgraded or rebuilt. |

## Evidence, selection and delivery

[Capture](../app/services/match_replays.py) uses a snapshot so the import and captured match store refer to the same save. Saving over it during import can invalidate that capture. Retain the captured bodies. An old scoreline cannot recreate a missing tracking stream.

[Batch scanning](../app/services/replay_batch.py) prefers newer matches, joins on date and ordered teams, and skips verified existing reels. The current [candidate check](../app/services/replay_requests.py) requires 1–32 goals in total and no recorded extra-time score. It checks the source hash, body and scorer records. Accepted results must agree on identity, score and ordered goal data and supply a sufficient window around every goal. Fixture IDs can change after import. A stable reference looks like `match:YYYY-MM-DD:HOME_UID:AWAY_UID`.

A newspaper editor can choose a supported scoring match for a full piece. Evidence for writing and permission to show a reel are separate. New article metadata uses `replay_ref`. An explicit null means no reel. Older articles without the field can use their matching linked fixtures. Coming-up items and unpublished issues are excluded from story playback. A match page can still have its own verified reel.

[Highlight delivery](../app/services/story_highlights.py) reads the configured `HIGHLIGHTS_DIR`, otherwise the tool's `news-reels/<career-slug>` or the instance highlights folder. The batch switch is `.background-3d` in the output folder. Requests live under `requests/`. Serve only the intended indexed assets. The HTML content hash must match its key. The match embed adds the goal-selector bridge after verification. The stored file remains unchanged. Treat embedded tracking as visible to anyone given the file. Keep saves, raw captures, research, exchange logs and request state private.

## Ball travel and speed

[Shared ball physics](../app/templates/public/_ball_physics.js) uses metres and seconds. Timed samples constrain impact and goal-line crossing. Drag, controlled bends, close touches and rebounds reconstruct the path between them. The 3D rig, camera and contact choices are additional presentation layers. Playback rate and a dramatic freeze have no effect on the estimate.

**Est. avg. km/h** uses the horizontal path length up to the interpolated goal-line crossing, divided by elapsed time from contact, multiplied by 3.6 and rounded. For example, 10 metres in 0.5 seconds gives 72 km/h. This is an estimated average across the shot, not launch velocity. Missing crossings, invalid timing, intervals below 0.06 seconds and results outside 1–180 km/h suppress the badge. Illustrative timing is insufficient.

## Verification

Run the following from the repository with its Python environment active and Node available.

```bash
python -m pytest -q tests/test_match_desk.py tests/test_match_replays.py tests/test_replay_requests.py tests/test_keeper_tracking.py tests/test_story_highlights.py tests/test_public.py
node tests/ball_physics.cjs
node tests/goal_map_geometry.cjs
```

For the separate private renderer see Replay Studio's `REPLAY.md` and `NEWS.md`. Its scripts, local fixtures and animation assets are outside this repository.
