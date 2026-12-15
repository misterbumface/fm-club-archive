"""Sync from game: the watcher's newer data added to the archive on the curator's word, and taken back exactly."""

import json
import sqlite3
from datetime import date
from datetime import datetime

import pytest
from sqlalchemy import text

from app.extensions import db
from app.models import world
from app.services import live_sync
from tests.test_world_pages import ARSENAL, AS_OF, CHELSEA, LIVERPOOL, MYERS, app, small_world  # noqa: F401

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
    c.executescript("""
        create table results (home_uid integer, away_uid integer, match_date text, branch integer, stage_uid integer, match_id integer,
          home_goals integer, away_goals integer, home_aet integer, away_aet integer, home_pens integer, away_pens integer,
          attendance integer, away_fans integer, seen_on text, primary key (home_uid, away_uid, match_date, branch));
        create table match_teams (home_uid integer, away_uid integer, match_date text, branch integer, side integer, stats_json text,
          seen_on text, primary key (home_uid, away_uid, match_date, branch, side));
    """)
    stats = {"squad": 18, "passes": 500, "passes_completed": 450, "corners": 5, "woodwork": 1, "clear_cut_chances": 2, "fouls": 9,
             "yellow_cards": 1, "red_cards": 0, "player_of_the_match_uid": MYERS}
    c.executemany("insert into results values (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", [
        (CHELSEA, LIVERPOOL, "2063-07-02", 1, 0, 0, 2, 1, None, None, None, None, 40000, 3000, "2063-07-02"),
        (LIVERPOOL, CHELSEA, "2063-07-05", 1, 0, 0, 0, 0, None, None, None, None, 50000, 2000, "2063-07-05"),  # the newest day: waits
        (CHELSEA, ARSENAL, "2063-07-03", 1, 0, 0, 1, 1, None, None, None, None, 1, 1, "2063-07-03"),  # no fixture in the archive
    ])
    c.executemany("insert into match_teams values (?,?,?,?,?,?,?)", [
        (CHELSEA, LIVERPOOL, "2063-07-02", 1, side, json.dumps(stats), "2063-07-02") for side in (0, 1)])
    c.executescript("""
        create table injuries (person_uid integer, branch integer, seq integer, code integer, injured_on text, days integer, kind integer,
          cause integer, treatment integer, team_number integer, seen_on text, name text, primary key (person_uid, branch, seq));
        create table teams (team_uid integer, branch integer, club_uid integer, nation_uid integer, number integer, name text, own_name text,
          own_short_name text, age_limit integer, reputation integer, stadium_uid integer, first_seen text, last_seen text,
          primary key (team_uid, branch, first_seen));
    """)
    c.execute("insert into teams (team_uid, branch, number, last_seen) values (?, 1, 7, '2063-07-05')", (CHELSEA,))
    c.commit(); c.close()
    return path


NEWCOMER = 2009000001


def _with_injuries(small_world, live):
    """Myers: a cold both know, a twisted ankle the archive holds as current (30 days expected), a flu only the watcher has
    from before the save (waits), a tight calf after the save (added). The newcomer has no injuries in the archive."""
    with small_world.begin() as c:
        c.execute(world.WorldPerson.__table__.insert(), [{"fm_uid": NEWCOMER, "name": "New Comer", "as_of": AS_OF}])
        c.execute(world.WorldInjury.__table__.insert(), [
            {"person_uid": MYERS, "seq": 0, "injury": "cold", "injured_on": date(2060, 1, 1), "days": 4, "severity": "Minor", "current": 0, "as_of": AS_OF},
            {"person_uid": MYERS, "seq": 1, "injury": "twisted ankle", "injured_on": date(2063, 6, 20), "days": 30, "severity": "Major",
             "current": 1, "as_of": AS_OF}])
    c = sqlite3.connect(live)
    c.executemany("insert into injuries (person_uid, branch, seq, injured_on, days, kind, cause, treatment, team_number, name)"
                  " values (?, 1, ?, ?, ?, ?, ?, ?, ?, ?)", [
        (MYERS, 0, "2060-01-01", 4, 3, 0, 0, 0xFFFFFFFF, "cold"),
        (MYERS, 1, "2061-02-02", 6, 3, 0, 0, 0xFFFFFFFF, "flu"),
        (MYERS, 2, "2063-06-20", 12, 1, 12, 1, 7, "twisted ankle"),
        (MYERS, 3, "2063-07-02", 3, 3, 5, 1, 0xFFFFFFFF, "tight calf"),
        (NEWCOMER, 0, "2058-03-03", 40, 1, 1, 2, 99, "broken leg")])
    c.commit(); c.close()


def _injuries(small_world, uid):
    with small_world.connect() as c:
        return [tuple(r) for r in c.execute(text("select seq, injury, days, severity, place, cause, treatment, team_uid, current"
                                                 " from injuries where person_uid = :u order by seq"), {"u": uid})]


def _with_fixtures(small_world):
    with small_world.begin() as c:
        c.execute(world.WorldFixture.__table__.insert(), [
            {"id": 9001, "date": date(2063, 7, 2), "home_uid": CHELSEA, "away_uid": LIVERPOOL, "competition_uid": None, "stage": 0, "as_of": AS_OF},
            {"id": 9002, "date": date(2063, 7, 5), "home_uid": LIVERPOOL, "away_uid": CHELSEA, "competition_uid": None, "stage": 0, "as_of": AS_OF},
        ])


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
    assert "Sync from game" in page and "1 new transfer, 2063-07-03 to 2063-07-03" in page
    client.post("/settings/live-sync")
    assert any(m.kind == 1 and str(m.date) == "2063-07-03" for m in _moves(small_world))


def test_a_new_match_gets_its_score_and_team_stats_and_loses_them_on_undo(small_world, tmp_path):
    _with_fixtures(small_world)
    live = _live(tmp_path)
    with small_world.connect() as c:
        plan = live_sync.plan(c, live, SAVE + ".fm")
    assert [s["id"] for s in plan.scores] == [9001] and plan.matches_waiting == 1  # 9002 is of the newest day
    assert [(t["side"], t["team_uid"]) for t in plan.team_stats] == [(0, CHELSEA), (1, LIVERPOOL)]
    live_sync.apply(small_world, live, SAVE + ".fm")
    with small_world.connect() as c:
        assert c.execute(text("select home_goals, away_goals, attendance from fixtures where id = 9001")).one() == (2, 1, 40000)
        assert c.execute(text("select home_goals from fixtures where id = 9002")).scalar() is None
        assert c.execute(text("select count(*), sum(passes) from match_teams where fixture_id = 9001")).one() == (2, 1000)
    live_sync.undo_last(small_world)
    with small_world.connect() as c:
        assert c.execute(text("select home_goals, attendance from fixtures where id = 9001")).one() == (None, None)
        assert c.execute(text("select count(*) from match_teams where fixture_id = 9001")).scalar() == 0


def test_a_score_the_archive_has_is_never_overwritten(small_world, tmp_path):
    _with_fixtures(small_world)
    with small_world.begin() as c:
        c.execute(text("update fixtures set home_goals = 3, away_goals = 3 where id = 9001"))
    live_sync.apply(small_world, _live(tmp_path), SAVE + ".fm")
    with small_world.connect() as c:
        assert c.execute(text("select home_goals, away_goals from fixtures where id = 9001")).one() == (3, 3)


def test_injuries_fill_missing_histories_and_heal_the_current_ones(small_world, tmp_path):
    live = _live(tmp_path)
    _with_injuries(small_world, live)
    before = _injuries(small_world, MYERS)
    with small_world.connect() as c:
        plan = live_sync.plan(c, live, SAVE + ".fm")
    assert (len(plan.injuries), len(plan.recovered), plan.injuries_waiting) == (2, 1, 1)
    live_sync.apply(small_world, live, SAVE + ".fm")
    assert _injuries(small_world, MYERS) == [
        (0, "cold", 4, "Minor", None, None, None, None, 0),
        (1, "twisted ankle", 12, "Moderate", "In match", "Being tackled", "Physio", CHELSEA, 0),  # over it: the real time out
        (2, "tight calf", 3, "Slight", "In training", "Sprinting", "Physio", None, 0)]
    assert _injuries(small_world, NEWCOMER) == [(0, "broken leg", 40, "Major", "In match", "Impact from player", "Specialist", None, 0)]
    live_sync.undo_last(small_world)
    assert _injuries(small_world, MYERS) == before and _injuries(small_world, NEWCOMER) == []
