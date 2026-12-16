# Club timeline for writers

Use `story_notebooks.club_notebook(connection, club_uid)` in the archive app context. This returns the club's managers, honours and timeline_dates. Pick an event only when it belongs to the chapter. Use the exact name and full start date or exact competition and season from this notebook.

The club writer accepts a plain history or structured JSON. Example with fictional records

```json
{
  "summary": "The club's introduction.",
  "history": [
    {"heading":"Origins", "paragraphs":["Opening paragraph."], "event":null},
    {"heading":"The Jo Lee years", "paragraphs":["Jo Lee took charge in January."], "event":{"manager":"Jo Lee","from":"2048-01-03"}},
    {"heading":"A first cup", "paragraphs":["The side won the Cup."], "event":{"competition":"Cup","season":"2049/50"}}
  ]
}
```

Use `club_timeline.compose(history, notebook)` for a dry run. Empty output means malformed or missing content. Unmatched event references yield undated headings. The function checks event references only. The usual story checks still apply to the prose. The existing club writer saves the resulting plain text and handles versioning. The page rebuilds chapters and the decade chart from the saved text and current archive records. No HTML, image URLs or private database IDs are needed in model responses.

## Rendering and restoring

The local background writer and the manual club writer both use [the club writing service](../app/services/story_writer.py). Keep the heading descriptive even if the event is omitted. A manager event needs both the exact full name and the start date of that particular spell. A trophy event needs the competition and one of its listed season labels. The date must also occur in the notebook's timeline_dates. A null event is valid.

The stored prefix is the appointment year or winning season followed by a middle dot and the heading. The saved text retains no arbitrary event IDs. At display time [the timeline](../app/services/club_timeline.py) can infer a marker from a named manager or a recognised date, even in older prose. An unmatched reference does not remove a chapter. Portraits and links are resolved against the current archive. The decade chart always uses recorded honours, independently of the writer's selection.

In **Club → Story → Story editions and writing tools**, a replacement keeps the previous text as a story version. Restoring a version retains the outgoing text and splits the restored version at the first blank line into summary and history. Keep a single summary paragraph. Layout changes alone require no regeneration or restore.

See [player and club profiles](profiles.md) for the interface, the distinct player format and regression checks.
