"""Sync from game: the watcher's newer data added to the archive on the curator's word, and taken back exactly."""

import sqlite3
from datetime import datetime

import pytest
from sqlalchemy import text

from app.extensions import db
from app.models import world
from app.services import live_sync
from tests.test_world_pages import AS_OF, CHELSEA, LIVERPOOL, MYERS, app, small_world  # noqa: F401

SAVE = "main"
UNKNOWN_TEAM = 999_999


def _live(tmp_path, save=SAVE, game_date="2063-07-05"):
    path = tmp_path / "living" / "living.sqlite3"
    path.parent.mkdir(exist_ok=True)
    c = sqlite3.connect(path)
    c.executescript("""
        create table syncs (id integer primary key, started text, game_date text, game_time text, save text, branch integer,
          players integer, changed integer, state_rows integer, seconds real, note text);
        create table transfers (person_uid integer, date text, kind integer, from_uid integer, to_uid integer,
          squad_uid integer, fee integer, fee_with_add_ons integer, branch integer, seen_on text,
          primary key (person_uid, date, kind, from_uid, to_uid, branch));
    """)
    c.execute("insert into syncs (game_date, save, branch) values (?, ?, 1)", (game_date, save))
    c.executemany("insert into transfers values (?,?,?,?,?,?,?,?,?,?)", [
        (MYERS, "2063-07-01", 4, LIVERPOOL, CHELSEA, 0, 5_000_000, 5_000_000, 1, "2063-07-01"),  # the save has it
        (MYERS, "2063-07-03", 1, CHELSEA, LIVERPOOL, 0, 9_000_000, 9_500_000, 1, "2063-07-03"),  # new
        (MYERS, "2063-07-04", 4, LIVERPOOL, UNKNOWN_TEAM, 0, 0, 0, 1, "2063-07-04"),  # a team the archive lacks: waits
        (MYERS, "2063-07-04", 37, LIVERPOOL, CHELSEA, 0, 0, 0, 1, "2063-07-04"),  # not a club move: never added
        (MYERS, "2063-07-04", 1, LIVERPOOL, CHELSEA, 0, 1, 1, 2, "2063-07-04"),  # another branch (an older save's line)
        (MYERS, "2063-06-01", 1, LIVERPOOL, CHELSEA, 0, 1, 1, 1, "2063-06-01"),  # before the save
    ])
    c.commit(); c.close()
    return path


def _with_saved_move(small_world):
    with small_world.begin() as c:
        c.execute(world.WorldTransfer.__table__.insert(), [{"person_uid": MYERS, "date": AS_OF, "kind": 4, "from_uid": LIVERPOOL,
                                                             "to_uid": CHELSEA, "squad_uid": None, "fee": 5_000_000, "fee_with_add_ons": 5_000_000}])


def _moves(small_world):
    with small_world.connect() as c:
        return c.execute(text("select date, kind, from_uid, to_uid, squad_uid, fee from transfers order by date")).all()


def test_a_sync_adds_only_newer_club_moves_the_archive_can_show(small_world, tmp_path):
    _with_saved_move(small_world)
    with small_world.connect() as c:
        plan = live_sync.plan(c, _live(tmp_path), SAVE + ".fm")
    assert plan.problem is None and plan.since == "2063-07-01" and plan.live_date == "2063-07-05"
    assert [(m["date"], m["kind"], m["squad_uid"]) for m in plan.transfers] == [("2063-07-03", 1, None)]
    assert plan.transfers_waiting == 1


def test_another_save_or_no_watcher_adds_nothing(small_world, tmp_path):
    with small_world.connect() as c:
        assert "another save" in live_sync.plan(c, _live(tmp_path, save="other"), SAVE + ".fm").problem
        assert "No live data" in live_sync.plan(c, live_sync.live_path(str(tmp_path / "nowhere")), SAVE + ".fm").problem


def test_a_sync_is_written_down_and_taken_back_exactly(small_world, tmp_path):
    _with_saved_move(small_world)
    live = _live(tmp_path)
    before = _moves(small_world)
    assert live_sync.apply(small_world, live, SAVE + ".fm").count == 1
    assert len(_moves(small_world)) == len(before) + 1
    assert live_sync.apply(small_world, live, SAVE + ".fm").count == 0  # nothing twice
    with small_world.connect() as c:
        assert live_sync.last_sync(c)["counts"]["transfers"] == 1
    live_sync.undo_last(small_world)
    assert _moves(small_world) == before


def test_a_sync_stays_once_a_save_is_imported_after_it(small_world, tmp_path):
    live = _live(tmp_path)
    live_sync.apply(small_world, live, SAVE + ".fm")
    with small_world.begin() as c:
        c.execute(world.WorldSave.__table__.insert(), [{"file_name": "newer.fm", "game_date": AS_OF, "imported_at": datetime(2999, 1, 1)}])
    with pytest.raises(ValueError):
        live_sync.undo_last(small_world)


def test_the_settings_page_shows_the_sync_and_the_button_syncs(app, small_world, tmp_path, monkeypatch):
    _with_saved_move(small_world)
    live = _live(tmp_path)
    monkeypatch.setattr(live_sync, "live_path", lambda folder: live)
    import config
    from dataclasses import replace

    archive = replace(config.read_archive_settings(config.ARCHIVE_DIR), matchlab_dir="x", save_file=SAVE + ".fm")
    monkeypatch.setattr(config, "read_archive_settings", lambda *a: archive)
    client = app.test_client()
    page = client.get("/settings/").get_data(as_text=True)
    assert "Sync from game" in page and "1 new transfer to add" in page
    client.post("/settings/live-sync")
    assert any(m.kind == 1 and str(m.date) == "2063-07-03" for m in _moves(small_world))
