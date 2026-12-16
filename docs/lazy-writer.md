# Lazy writer

Open **Settings → Writing** in the desktop app. Pick and save a local **Archive texts** model. Start its server and make sure the exact model is listed. Then choose a mode in **Lazy writer**.

| Mode | When the next job may start |
| --- | --- |
| Off | No new jobs. An outstanding request can finish. |
| Idle only | Once the Mac has been inactive for the selected number of minutes. Returning to the keyboard prevents the next request while active. |
| Run now | Even while you use the Mac. This continues until you change mode, including across Archive restarts. |

**Run now is continuous.** To leave the writer running overnight but stop it when you return, switch to **Idle only**. To stop scheduling altogether, select **Off**. Closing the desktop Archive stops its worker. The public website runs no writer.

Set **Start after** to 1–120 whole minutes and **Wait** to 1–3,600 whole seconds, then choose **Save timing**. A new archive defaults to 3 minutes and 15 seconds. Existing values are preserved. The wait follows a job, so a 20-second job with a 5-second pause takes about 25 seconds per cycle before other delays. Run now skips only the inactivity test. It keeps the pause and the priority checks.

## Where the work goes

The writer shares turns between player profiles, club histories and private research into supporters, historical connections, transfers and journalists. An empty category can yield its turn. The counters show completed work recorded here. They are not counts of everything on file or promises of how many articles will appear.

- A player must have player status, current reputation at least 6,500, world reputation at least 4,500 and at least 30 recorded senior first-team league starts. World reputation ranks first, then current reputation.
- A club must have a senior first team, reputation at least 5,000 and league history. Existing player and club texts are skipped. To replace one deliberately, use its Story tab.
- Research pairs two dated source records. The newsroom verifies both before use and excludes generated questions even from older notes. It can inform a later [newspaper assignment](newsroom.md). It does not publish an article, rewrite the football world or create a supporter dashboard.

## Models and troubleshooting

The worker reads the current Archive texts choice. It never silently substitutes a hosted model. Changing the saved choice wakes the worker. Choosing a hosted model pauses it until an eligible local choice returns. Newspaper writing and manual generation have their own request paths. The local-only rule here covers the lazy worker. Relevant research can subsequently inform the configured newspaper model.

Local providers are oMLX, LM Studio and Ollama. Use a plain HTTP server origin such as `http://127.0.0.1:8000` with the port your server actually uses. Use loopback or a private network address without an API suffix, embedded credentials, query or fragment. The worker checks the model list and rejects remote model markers. Its session ignores proxy environment settings and follows no redirects. A private endpoint is not proof of how a separately configured server processes data.

| What you see | What to check |
| --- | --- |
| Checking or saved model unavailable | Keep Writing open with the server running. Discovery retries while visible. A late server does not clear a saved choice. Save again only to change it. |
| Waiting for the selected local model | Verify the exact model ID in the server's model list, including any quantisation suffix. |
| Waiting for live coverage, newspaper, fan writer or archive work | Leave those jobs to finish. Run now preserves these checks. It does not cancel an in-flight model request. |
| Deferred | The job failed. The worker rolls back and sets an in-memory 24-hour delay for that item. Inspect the app log for the cause. |
| No eligible work waiting | No candidate passed the current checks. The worker can wait 30 minutes before checking again. |
| Picture provider still checking | Draw Things and InvokeAI use a separate background status check with a 60-second answer cache. Their availability does not select the text model. |

## Implementation and tests

[Desktop startup](../macapp/server.py) starts [idle_bios.py](../app/services/idle_bios.py). [Settings](../app/routes/settings.py) exposes the private `GET /settings/idle-bios` status. Changes use a same-origin JSON POST with `X-Archive: settings`. Send exactly one shape per request.

```json
{"mode":"manual"}
```

Other mode values are `idle` and `off`. Legacy `{"enabled":true}` selects idle mode. Timing uses `{"idle_minutes":3,"pause_seconds":15}`. The worker wakes on changes. Existing enabled flags and earlier model snapshots resolve to idle mode without fixing the worker to an old model. The settings keys are `idle_biographies`, `idle_biographies_timing` and `idle_biographies_counts`.

[AI settings](../app/services/ai_settings.py) and the [settings page](../app/templates/settings/index.html) keep saved choices separate from provider discovery. The local model probes use `/settings/local-models/<provider>`. Picture status uses `/settings/picture-status`. No particular model, thinking budget or measured writing speed is required.

Run `python -m pytest -q tests/test_idle_bios.py tests/test_idle_research.py tests/test_settings_probe.py`. For an end-to-end check in a test archive, exercise Off → Run now → Idle only while using the keyboard. Verify the persisted mode after reopening, the selected local model, job spacing and a pause when the model is unavailable.
