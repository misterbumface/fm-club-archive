"""Margot's view of what was published and her dated notebook (17 Dec 2026)."""
from datetime import date

from app.extensions import db
from app.models.editor_note import EditorNote
from app.services import margot_desk
from tests.test_world_pages import app, small_world  # noqa: F401

DAY = date(2064, 12, 11)


def test_notes_are_kept_closed_and_dated_by_the_game(app):
    with app.app_context():
        added, shut = margot_desk.keep("english-daily", DAY, [
            {"about": "Southampton", "note": "Crisis: revisit after Forest", "revisit": "Southampton v Forest"},
            {"about": "", "note": "no subject"}, "junk",
            {"about": "Pérez", "note": "x" * 900}, {"about": "A", "note": "a"}, {"about": "B", "note": "too many"},
        ], [])
        assert (added, shut) == (3, 0)
        notes = margot_desk.notes("english-daily", DAY)
        assert len(notes) == 3 and len(notes[-1][3] if notes[-1][2] == "Pérez" else max(n[3] for n in notes)) <= margot_desk.NOTE_LENGTH
        assert margot_desk.notes("italian-daily", DAY) == []  # another paper's notes stay its own
        assert margot_desk.notes("english-daily", date(2064, 12, 1)) == []  # before they were written: not yet known
        first = notes[-1][0]
        assert margot_desk.keep("english-daily", date(2064, 12, 15), [], [first, 99999, "x"]) == (0, 1)
        assert first not in [n[0] for n in margot_desk.notes("english-daily", date(2064, 12, 15))]
        assert first in [n[0] for n in margot_desk.notes("english-daily", DAY)]  # an undone sync: open again then
        db.session.add(EditorNote(paper=None, day=DAY, about="All", note="every paper"))
        db.session.commit()
        assert "All" in [n[2] for n in margot_desk.notes("italian-daily", DAY)]


def test_the_desk_shows_the_notebook_and_closes_a_note(app):
    with app.app_context():
        margot_desk.keep("english-daily", DAY, [{"about": "Southampton", "note": "Crisis deepens"}], [])
        uid = EditorNote.query.one().id
    client = app.test_client()
    from unittest.mock import patch
    from app.services import editions
    with patch.object(editions, "imported_day", return_value=DAY):
        page = client.get("/desk").get_data(as_text=True)
        assert "notebook" in page and "Crisis deepens" in page
        client.post(f"/desk/notes/{uid}/close")
        assert "Crisis deepens" not in client.get("/desk").get_data(as_text=True)
