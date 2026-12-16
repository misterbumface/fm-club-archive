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
from tests.test_world_pages import ARSENAL, AS_OF, CHELSEA, ENGLAND, LIVERPOOL, MYERS, app, small_world  # noqa: F401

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
        (MYERS, "2063-06-01", 1, LIVERPOOL, CHELSEA, 0, 1, 1, 1, "2063-06-01"),  # before the save, which skipped it: added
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
    c.execute("""create table clubs (club_uid integer, branch integer, name text, short_name text, nation_uid integer,
        league_nation_uid integer, first_seen text, last_seen text, primary key (club_uid, branch, first_seen))""")
    c.execute("""create table person_social (person_uid integer, game_date text, branch integer, feelings_json text,
        club_feelings_json text, concerns_json text, primary key (person_uid, game_date, branch))""")
    c.execute("""create table goals (home_uid integer, away_uid integer, match_date text, branch integer, seq integer, scorer_uid integer,
        side integer, minute integer, added_time integer, kind integer, primary key (home_uid, away_uid, match_date, branch, seq))""")
    c.execute("""create table match_players (home_uid integer, away_uid integer, match_date text, branch integer, side integer, seq integer,
        person_uid integer, stats_json text, seen_on text, primary key (home_uid, away_uid, match_date, branch, side, seq))""")
    c.execute("""create table person_moods (person_uid integer, game_date text, branch integer, morale integer, happiness integer,
        sharpness integer, fatigue integer, condition integer, primary key (person_uid, game_date, branch))""")
    c.execute("create table person_status (person_uid integer, branch integer, status text, first_seen text, primary key (person_uid, branch, first_seen))")
    c.execute("""create table club_finances (club_uid integer, game_date text, branch integer, bank integer, transfer_budget integer,
        wage_budget integer, yearly_income integer, incomes_json text, primary key (club_uid, game_date, branch))""")
    c.execute("""create table contracts (person_uid integer, team_uid integer, job text, wage integer, branch integer, signed text,
        joined text, expires text, linked integer, first_seen text, last_seen text)""")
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


def test_a_sync_adds_the_club_moves_the_archive_lacks_and_can_show(small_world, tmp_path):
    _with_saved_move(small_world)
    with small_world.connect() as c:
        plan = live_sync.plan(c, _live(tmp_path), SAVE + ".fm")
    assert plan.problem is None and plan.since == "2063-07-01" and plan.live_date == "2063-07-05"
    assert [(m["date"], m["kind"], m["squad_uid"]) for m in plan.transfers] == [("2063-06-01", 1, None), ("2063-07-03", 1, None)]
    assert plan.transfers_waiting == 1


def test_another_save_or_no_watcher_adds_nothing(small_world, tmp_path):
    with small_world.connect() as c:
        assert "another save" in live_sync.plan(c, _live(tmp_path, save="other"), SAVE + ".fm").problem
        assert "No live data" in live_sync.plan(c, live_sync.live_path(str(tmp_path / "nowhere")), SAVE + ".fm").problem


def test_a_sync_is_written_down_and_taken_back_exactly(small_world, tmp_path):
    _with_saved_move(small_world)
    live = _live(tmp_path)
    before = _moves(small_world)
    assert live_sync.apply(small_world, live, SAVE + ".fm").count == 2 + 4 + 1  # the clubs' first statuses, the game's day
    assert len(_moves(small_world)) == len(before) + 2
    assert live_sync.apply(small_world, live, SAVE + ".fm").count == 0  # nothing twice
    with small_world.connect() as c:
        assert live_sync.last_sync(c)["counts"]["transfers"] == 2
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
    assert "Sync from game" in page and "2 new transfers, 2063-06-01 to 2063-07-03" in page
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


NEW_CLUB, STALE_CLUB, DORMANT = 3_000_001, 3_000_002, 3_000_003


def _with_clubs(small_world, live):
    """A club the archive lacks with its team; a stale copy (not seen on the newest day); Chelsea's reputation is empty in
    the archive and Liverpool's differs; Arsenal's club has no nation."""
    with small_world.begin() as c:
        c.execute(text("update teams set reputation = null where fm_uid = :u"), {"u": CHELSEA})
        c.execute(text("update teams set reputation = 5000 where fm_uid = :u"), {"u": LIVERPOOL})
    c = sqlite3.connect(live)
    c.executemany("insert into clubs values (?, 1, ?, ?, ?, ?, '2063-07-01', ?)", [
        (NEW_CLUB, "Yerevan United", "Yerevan Utd", ENGLAND, ENGLAND, "2063-07-05"),
        (STALE_CLUB, "Gone FC", "Gone", None, None, "2063-07-02"),
        (ARSENAL, "Arsenal", "Arsenal", ENGLAND, ENGLAND, "2063-07-05")])
    c.execute("insert into contracts (person_uid, team_uid, branch, last_seen) values (?, ?, 1, '2063-07-05')", (MYERS, NEW_CLUB))
    c.executemany("insert into teams (team_uid, branch, club_uid, number, name, age_limit, reputation, stadium_uid, last_seen)"
                  " values (?, 1, ?, ?, ?, ?, ?, ?, ?)", [
        (NEW_CLUB, NEW_CLUB, 50, "Yerevan United", None, 1200, 424242, "2063-07-05"),
        (STALE_CLUB, STALE_CLUB, 51, "Gone FC", None, 900, None, "2063-07-02"),
        (DORMANT, NEW_CLUB, 52, "Yerevan United (EXT)", None, 5000, None, "2063-07-05"),  # nobody plays for it: stays out
        (CHELSEA + 0, CHELSEA, 7, "Chelsea", None, 9000, None, "2063-07-05"),
        (LIVERPOOL, LIVERPOOL, 8, "Liverpool", None, 8800, None, "2063-07-05")])
    c.commit(); c.close()


def test_clubs_the_archive_lacks_are_added_and_blanks_filled_differences_held(small_world, tmp_path):
    live = _live(tmp_path)
    _with_clubs(small_world, live)
    with small_world.connect() as c:
        plan = live_sync.plan(c, live, SAVE + ".fm")
        arsenal_nation = c.execute(text("select nation_uid from clubs where fm_uid = :u"), {"u": ARSENAL}).scalar()
    assert [x["fm_uid"] for x in plan.clubs] == [NEW_CLUB] and [x["fm_uid"] for x in plan.teams] == [NEW_CLUB]
    assert plan.teams[0]["stadium_uid"] is None  # a stadium the archive does not have
    fills = {(f["table"], f["fm_uid"], f["column"]): f["value"] for f in plan.fills}
    assert fills[("teams", CHELSEA, "reputation")] == 9000 and ("teams", LIVERPOOL, "reputation") not in fills
    assert (("clubs", ARSENAL, "nation_uid") in fills) == (arsenal_nation is None)
    assert plan.differences >= 1  # Liverpool's reputation
    live_sync.apply(small_world, live, SAVE + ".fm")
    with small_world.connect() as c:
        assert c.execute(text("select name from clubs where fm_uid = :u"), {"u": NEW_CLUB}).scalar() == "Yerevan United"
        assert c.execute(text("select reputation from teams where fm_uid = :u"), {"u": CHELSEA}).scalar() == 9000
        assert c.execute(text("select reputation from teams where fm_uid = :u"), {"u": LIVERPOOL}).scalar() == 5000
    live_sync.undo_last(small_world)
    with small_world.connect() as c:
        assert c.execute(text("select count(*) from clubs where fm_uid = :u"), {"u": NEW_CLUB}).scalar() == 0
        assert c.execute(text("select reputation from teams where fm_uid = :u"), {"u": CHELSEA}).scalar() is None


def _concern(kind, started, ended=None, stage=1):
    return {"started": started, "ended": ended, "ref": None, "ref2": None, "code": 1, "stage": stage, "kind": kind, "about_person_uid": None}


def test_social_adds_what_the_save_missed_and_follows_the_game_after_it(small_world, tmp_path):
    """Myers on the save's day: likes and dislikes the newcomer, likes Chelsea (the archive missed that), an open concern
    A (with the archive's competition), an ended B, an open D. Three days later: he likes the newcomer more, the dislike
    and D are gone, A has ended, a new C has begun, B has dropped out of the game's list."""
    with small_world.begin() as c:
        c.execute(world.WorldPerson.__table__.insert(), [{"fm_uid": NEWCOMER, "name": "New Comer", "as_of": AS_OF}])
        c.execute(text("insert into person_feelings values (:p, :o, 1, 6, 50, :d), (:p, :o, 0, 2, 10, :d)"), {"p": MYERS, "o": NEWCOMER, "d": AS_OF.isoformat()})
        c.execute(text("insert into person_concerns (person_uid, seq, kind, code, stage, competition_uid, started, ended, as_of) values"
                       " (:p, 0, 38, 1, 1, 77, '2063-01-01', null, :d), (:p, 1, 27, 1, 2, null, '2062-01-01', '2062-02-01', :d),"
                       " (:p, 2, 40, 1, 1, null, '2063-03-01', null, :d)"), {"p": MYERS, "d": AS_OF.isoformat()})
    live = _live(tmp_path)
    then = ([[NEWCOMER, 1, 6, 50], [NEWCOMER, 0, 2, 10]], [[CHELSEA, 1, 1, 100]],
            [_concern(38, "2063-01-01"), _concern(27, "2062-01-01", "2062-02-01", 2), _concern(40, "2063-03-01")])
    now = ([[NEWCOMER, 1, 6, 80]], [[CHELSEA, 1, 1, 100]], [_concern(38, "2063-01-01", "2063-07-03", 2), _concern(41, "2063-07-02")])
    c = sqlite3.connect(live)
    c.executemany("insert into person_social values (?, ?, 1, ?, ?, ?)",
                  [(MYERS, day, *map(json.dumps, state)) for day, state in (("2063-07-01", then), ("2063-07-04", now))])
    c.commit(); c.close()

    def state():
        with small_world.connect() as c:
            return (c.execute(text("select other_uid, likes, level from person_feelings where person_uid = :p order by likes"), {"p": MYERS}).all(),
                    c.execute(text("select club_uid, level from person_club_feelings where person_uid = :p"), {"p": MYERS}).all(),
                    c.execute(text("select seq, kind, stage, competition_uid, ended from person_concerns where person_uid = :p order by seq"),
                              {"p": MYERS}).all())
    before = state()
    with small_world.connect() as c:
        counts = live_sync.plan(c, live, SAVE + ".fm").counts()
    assert (counts["feelings add"], counts["feelings change"], counts["feelings remove"]) == (1, 1, 1)
    assert (counts["concerns add"], counts["concerns change"], counts["concerns remove"]) == (1, 1, 1)
    live_sync.apply(small_world, live, SAVE + ".fm")
    feelings, clubs, concerns = state()
    assert [tuple(f) for f in feelings] == [(NEWCOMER, 1, 80)] and [tuple(x) for x in clubs] == [(CHELSEA, 100)]
    assert [tuple(x) for x in concerns] == [(0, 38, 2, 77, "2063-07-03"), (1, 27, 2, None, "2062-02-01"), (3, 41, 1, None, None)]
    live_sync.undo_last(small_world)
    assert state() == before


DOUBLE = 3_100_001  # the game's own number for a club it holds as two first teams; the archive files it under Arsenal's


def test_finances_add_each_day_after_the_save_and_follow_new_deals(small_world, tmp_path):
    with small_world.begin() as c:
        c.execute(text("insert into club_finances (club_uid, game_date, bank, transfer_budget, wage_budget, yearly_income, debt) values"
                       " (:c, :d, 100, 10, 5, 50, 7), (:a, :d, 300, 30, 15, 90, null)"), {"c": CHELSEA, "a": ARSENAL, "d": AS_OF.isoformat()})
        c.execute(text("insert into club_incomes values (:c, 0, 1, 90, 30, '2060-07-01', '2063-07-02', 1, :d)"), {"c": CHELSEA, "d": AS_OF.isoformat()})
    old_deal = {"kind": 1, "total": 90, "yearly": 30, "starts": "2060-07-01", "ends": "2063-07-02", "renews": 1}
    new_deal = {"kind": 1, "total": 120, "yearly": 40, "starts": "2063-07-03", "ends": "2066-07-03", "renews": 1}
    live = _live(tmp_path)
    c = sqlite3.connect(live)
    c.executemany("insert into club_finances values (?, ?, 1, ?, ?, ?, ?, ?)", [
        (CHELSEA, "2063-07-01", 100, 10, 5, 50, json.dumps([old_deal])),
        (CHELSEA, "2063-07-03", 120, 10, 5, 60, json.dumps([new_deal])),
        (DOUBLE, "2063-07-01", 300, 30, 15, 90, "[]"),
        (DOUBLE, "2063-07-04", 310, 30, 15, 90, "[]")])
    c.executemany("insert into teams (team_uid, branch, club_uid, number, last_seen) values (?, 1, ?, ?, '2063-07-05')",
                  [(DOUBLE, DOUBLE, 60), (ARSENAL, DOUBLE, 61)])
    c.commit(); c.close()

    def money():
        with small_world.connect() as c:
            return (c.execute(text("select club_uid, game_date, bank, debt from club_finances order by club_uid, game_date")).all(),
                    c.execute(text("select club_uid, seq, total, ends from club_incomes order by club_uid, seq")).all())
    before = money()
    live_sync.apply(small_world, live, SAVE + ".fm")
    finances, incomes = money()
    assert [tuple(r) for r in finances] == [(CHELSEA, "2063-07-01", 100, 7), (CHELSEA, "2063-07-03", 120, None),
                                            (ARSENAL, "2063-07-01", 300, None), (ARSENAL, "2063-07-04", 310, None)]
    assert [tuple(r) for r in incomes] == [(CHELSEA, 1, 120, "2066-07-03")]
    live_sync.undo_last(small_world)
    assert money() == before


def test_a_new_match_gets_goals_that_give_its_score_and_its_players(small_world, tmp_path):
    """Chelsea 2-1 Liverpool on 2 July: Myers twice (one disallowed goal between), a Liverpool goal. The fixture of
    5 July (the newest day) waits; a goal list that does not give the score is held."""
    _with_fixtures(small_world)
    with small_world.begin() as c:
        c.execute(world.WorldPerson.__table__.insert(), [{"fm_uid": NEWCOMER, "name": "New Comer", "as_of": AS_OF}])
    live = _live(tmp_path)
    c = sqlite3.connect(live)
    c.executemany("insert into goals values (?, ?, ?, 1, ?, ?, ?, ?, 0, ?)", [
        (CHELSEA, LIVERPOOL, "2063-07-02", 0, MYERS, 0, 10, 0),
        (CHELSEA, LIVERPOOL, "2063-07-02", 1, MYERS, 0, 30, 3),  # not counted
        (CHELSEA, LIVERPOOL, "2063-07-02", 2, NEWCOMER, 1, 50, 0),
        (CHELSEA, LIVERPOOL, "2063-07-02", 3, MYERS, 0, 80, 2)])
    keeper = {"played": 1, "rating": 7.1, "distance": 0, "xg": 0.0, "saves_held": 3, "start_slot": 1, "end_slot": 1, "xg_faced": 1.2,
              "xg_on_target_faced": 0.9, "shirt_number": 1}
    striker = {"played": 1, "rating": 8.4, "distance": 10500.5, "xg": 1.23456, "goals": 2, "start_slot": 0, "end_slot": 0, "shirt_number": 9,
               "xg_faced": 0.0}
    c.executemany("insert into match_players values (?, ?, ?, 1, ?, ?, ?, ?, ?)", [
        (CHELSEA, LIVERPOOL, "2063-07-02", 0, 0, 2002000001, json.dumps(keeper), "2063-07-02"),
        (CHELSEA, LIVERPOOL, "2063-07-02", 0, 1, MYERS, json.dumps(striker), "2063-07-02"),
        (CHELSEA, LIVERPOOL, "2063-07-02", 0, 2, None, json.dumps({"played": 0}), "2063-07-02")])
    c.commit(); c.close()
    with small_world.connect() as c:
        plan = live_sync.plan(c, live, SAVE + ".fm")
    assert [(g["seq"], g["kind"], g["scorer_uid"]) for g in plan.goals] == [(0, 0, MYERS), (1, 3, MYERS), (2, 0, NEWCOMER), (3, 2, MYERS)]
    keeper_row, striker_row = plan.match_players  # the empty slot is left out
    assert keeper_row["start_position"] == "GK" and keeper_row["xg_faced"] == 1.2 and keeper_row["person_uid"] == 2002000001  # a filler: kept
    assert striker_row["xg"] == 1.235 and striker_row["xg_faced"] is None and striker_row["distance"] == 10500.5 and striker_row["goals"] == 2
    live_sync.apply(small_world, live, SAVE + ".fm")
    with small_world.connect() as c:
        assert c.execute(text("select count(*) from goals where fixture_id = 9001")).scalar() == 4
        assert c.execute(text("select count(*) from match_players where fixture_id = 9001")).scalar() == 2
    live_sync.undo_last(small_world)
    with small_world.connect() as c:
        assert c.execute(text("select count(*) from goals where fixture_id = 9001")).scalar() == 0


def test_a_filler_scorer_keeps_the_games_number(small_world, tmp_path):
    _with_fixtures(small_world)
    live = _live(tmp_path)
    c = sqlite3.connect(live)
    c.executemany("insert into goals values (?, ?, '2063-07-02', 1, ?, ?, ?, ?, 0, 0)",
                  [(CHELSEA, LIVERPOOL, 0, MYERS, 0, 10), (CHELSEA, LIVERPOOL, 1, MYERS, 0, 20), (CHELSEA, LIVERPOOL, 2, 2009999999, 1, 30)])
    c.commit(); c.close()
    with small_world.connect() as c:
        plan = live_sync.plan(c, live, SAVE + ".fm")
    assert [g["scorer_uid"] for g in plan.goals] == [MYERS, MYERS, 2009999999] and plan.goals_waiting == 0


def test_a_goal_list_that_does_not_give_the_score_waits(small_world, tmp_path):
    _with_fixtures(small_world)
    live = _live(tmp_path)
    c = sqlite3.connect(live)
    c.execute("insert into goals values (?, ?, '2063-07-02', 1, 0, ?, 0, 10, 0, 0)", (CHELSEA, LIVERPOOL, MYERS))  # 1-0, not 2-1
    c.commit(); c.close()
    with small_world.connect() as c:
        plan = live_sync.plan(c, live, SAVE + ".fm")
    assert plan.goals == [] and plan.goals_waiting == 1


def test_statuses_follow_the_game_and_are_taken_back(small_world, tmp_path):
    """A person takes the game's newest class up to the game's day; a club with money on the newest finance day is loaded,
    one with a fixture in the year playing, the rest shells."""
    _with_fixtures(small_world)
    with small_world.begin() as c:
        c.execute(text("insert into club_finances (club_uid, game_date, bank, transfer_budget, wage_budget, yearly_income) values"
                       " (:c, :d, 1, 1, 1, 1)"), {"c": CHELSEA, "d": AS_OF.isoformat()})
    live = _live(tmp_path)
    c = sqlite3.connect(live)
    c.executemany("insert into person_status values (?, 1, ?, ?)", [
        (MYERS, "player", "2063-07-01"), (MYERS, "staff", "2063-07-04"), (MYERS, "history", "2063-07-09"),  # after the game's day
        (2009999999, "filler", "2063-07-01")])  # not in the archive
    c.commit(); c.close()
    with small_world.connect() as c:
        plan = live_sync.plan(c, live, SAVE + ".fm")
        clubs = {r.fm_uid for r in c.execute(text("select fm_uid from clubs"))}
    assert plan.person_statuses == [(MYERS, None, "staff")]
    club = {u: new for u, _, new in plan.club_statuses}
    assert club[CHELSEA] == "loaded" and club[LIVERPOOL] == "playing" and set(club) == clubs
    live_sync.apply(small_world, live, SAVE + ".fm")
    with small_world.connect() as c:
        assert c.execute(text("select status from people where fm_uid = :u"), {"u": MYERS}).scalar() == "staff"
    live_sync.undo_last(small_world)
    with small_world.connect() as c:
        assert c.execute(text("select count(*) from people where status is not null")).scalar() == 0
        assert c.execute(text("select count(*) from clubs where status is not null")).scalar() == 0


def test_contracts_the_game_holds_become_current_and_are_taken_back(small_world, tmp_path):
    """Myers' saved deal stays current and gets the expiry the save lacked; a deal the importer missed is added; an
    expired deal the game still lists unlinked is left out; Liverpool's old deal of Myers is no longer current."""
    with small_world.begin() as c:
        c.execute(text("insert into contracts values (:p, :t, 1000, 'Player', '2062-07-01', '2062-07-01', null, 50, :d, :d),"
                       " (:p, :l, 500, 'Player', '2058-07-01', '2058-07-01', '2062-06-30', 40, :d, :d)"),
                  {"p": MYERS, "t": CHELSEA, "l": LIVERPOOL, "d": AS_OF.isoformat()})
        c.execute(world.WorldPerson.__table__.insert(), [{"fm_uid": NEWCOMER, "name": "New Comer", "as_of": AS_OF}])
    live = _live(tmp_path)
    c = sqlite3.connect(live)
    c.executemany("insert into contracts values (?, ?, 'Player', ?, 1, ?, ?, ?, ?, '2063-07-01', '2063-07-05')", [
        (MYERS, CHELSEA, 1000, "2062-07-01", "2062-07-01", "2066-06-30", 1),
        (NEWCOMER, ARSENAL, 300, "2063-01-01", "2063-01-01", "2065-06-30", 1),
        (2009999999, ARSENAL, 100, "2063-01-01", "2063-01-01", "2065-06-30", 1),  # not in the archive's people
        (NEWCOMER, LIVERPOOL, 50, "2060-01-01", "2060-01-01", "2061-06-30", 0)])  # expired, unlinked
    c.execute("insert into contracts values (?, ?, null, 1814554072, 1, null, null, null, ?, '2063-07-01', '2063-07-05')",
              (NEWCOMER, CHELSEA, 1))  # half read: no job, no dates (seen 27 Nov 2064); left out
    c.commit(); c.close()

    def deals():
        with small_world.connect() as c:
            return [tuple(r) for r in c.execute(text("select person_uid, team_uid, wage, expires, as_of from contracts order by 1, 2"))]
    before = deals()
    plan = live_sync.apply(small_world, live, SAVE + ".fm")
    assert (len(plan.contracts), len(plan.contract_refreshes)) == (1, 1)
    with small_world.connect() as c:
        current = c.execute(text("select person_uid, team_uid, expires from contracts where as_of = (select max(as_of) from contracts)"
                                 " order by 1")).all()
    assert [tuple(r) for r in current] == [(MYERS, CHELSEA, "2066-06-30"), (NEWCOMER, ARSENAL, "2065-06-30")]
    live_sync.undo_last(small_world)
    assert deals() == before


def test_the_plan_is_worked_out_once_in_the_background(small_world, tmp_path, monkeypatch):
    """Visits while the plan is being worked out get Plan(reading=True) and start no second one; the next visit after it
    is done gets the plan; it stays until the watcher's next daily sync."""
    import threading
    live = _live(tmp_path)
    live_sync._CACHE.clear()
    started, release, real = [], threading.Event(), live_sync.plan

    def slow(*args):
        started.append(1)
        release.wait(5)
        return real(*args)
    monkeypatch.setattr(live_sync, "plan", slow)
    assert live_sync.cached_plan(small_world, live, SAVE + ".fm", wait=0.05).reading
    assert live_sync.cached_plan(small_world, live, SAVE + ".fm", wait=0.05).reading
    release.set()
    ready = live_sync.cached_plan(small_world, live, SAVE + ".fm", wait=5)
    assert not ready.reading and ready.live_date == "2063-07-05" and len(started) == 1
    assert live_sync.cached_plan(small_world, live, SAVE + ".fm", wait=0) is ready
    c = sqlite3.connect(live)
    c.execute("insert into syncs (game_date, save, branch) values ('2063-07-06', ?, 1)", (SAVE,))
    c.commit(); c.close()
    release.clear(); release.set()
    assert live_sync.cached_plan(small_world, live, SAVE + ".fm", wait=5) is not ready and len(started) == 2


def test_moods_follow_the_game_but_staff_get_only_happiness(small_world, tmp_path):
    """Myers (a player) takes all five values, a fatigue of 680 included; the coach only his happiness (the game's 0
    sharpness and condition for staff are placeholders); a morale of 0 is never written."""
    COACH = 2009000002
    with small_world.begin() as c:
        c.execute(world.WorldPerson.__table__.insert(), [{"fm_uid": COACH, "name": "A Coach", "status": "staff", "as_of": AS_OF}])
        c.execute(text("update people set status = 'player' where fm_uid = :m"), {"m": MYERS})
        c.execute(text("insert into person_moods (person_uid, morale, happiness, sharpness, fatigue, condition, as_of) values"
                       " (:m, 12, 60, 9000, -100, 9800, :d), (:c, null, 50, null, null, null, :d)"), {"m": MYERS, "c": COACH, "d": AS_OF.isoformat()})
    live = _live(tmp_path)
    c = sqlite3.connect(live)
    c.executemany("insert into person_moods values (?, ?, 1, ?, ?, ?, ?, ?)", [
        (MYERS, "2063-07-04", 9, 40, 8000, 680, 9000),
        (MYERS, "2063-07-09", 1, 1, 1, 1, 1),  # after the game's day
        (COACH, "2063-07-03", 0, 70, 0, 0, 0)])
    c.commit(); c.close()

    def moods():
        with small_world.connect() as c:
            return [tuple(r) for r in c.execute(text("select person_uid, morale, happiness, sharpness, fatigue, condition, as_of"
                                                     " from person_moods order by 1"))]
    before = moods()
    live_sync.apply(small_world, live, SAVE + ".fm")
    after = {r[0]: r[1:6] for r in moods()}
    assert after[MYERS] == (9, 40, 8000, 680, 9000)
    assert after[COACH] == (None, 70, None, None, None)
    live_sync.undo_last(small_world)
    assert moods() == before


def _values_row(**changes):
    """An export row for Myers (fm_save.display_value: 1-100 shown 1-20; 60 -> 12)."""
    row = {c: "60" for c in live_sync.SNAPSHOT_ATTRIBUTES.values()}
    row.update({c: "12" for c in live_sync.PERSON_TRAITS.values()}, **{c: "50" for c in live_sync.HIDDEN_ATTRIBUTES.values()})
    row.update({c: "1" for c in live_sync.EXPORT_POSITIONS}, pos_st="20", left_foot="50", right_foot="100", traits=str(1 << 34),
               height_cm="180", weight_kg="75", team_uid=str(CHELSEA), playing_team_uid=str(CHELSEA), home_reputation="5000",
               current_reputation="6000", world_reputation="4000", current_ability="140", potential_ability="175")
    row.update(changes)
    return row


def test_player_values_update_people_add_a_snapshot_dated_the_games_day_and_go_back_whole(small_world, tmp_path):
    with small_world.begin() as c:
        c.execute(text("update people set status = 'player', team_uid = :t, current_ability = 120, potential_ability = 150 where fm_uid = :m"),
                  {"t": LIVERPOOL, "m": MYERS})
        before_today = c.execute(text("select max(game_date) from saves")).scalar()
    live = _live(tmp_path)
    row = _values_row()
    c = sqlite3.connect(live)
    c.execute("create table meta (key text primary key, value text)")
    c.execute("create table player_values (person_uid integer, game_date text, branch integer, team_uid integer, values_tsv text,"
              " primary key (person_uid, game_date, branch))")
    c.execute("insert into meta values ('player_values_columns', ?)", ("\t".join(row),))
    c.execute("insert into player_values values (?, '2063-07-03', 1, ?, ?)", (MYERS, CHELSEA, "\t".join(row.values())))
    later = _values_row(current_ability="190")
    c.execute("insert into player_values values (?, '2063-07-09', 1, ?, ?)", (MYERS, CHELSEA, "\t".join(later.values())))  # after the day
    c.commit(); c.close()

    def state():
        with small_world.connect() as c:
            return (c.execute(text("select team_uid, reputation_current, current_ability, potential_ability from people where fm_uid = :m"),
                              {"m": MYERS}).one(),
                    c.execute(text("select count(*) from player_snapshots")).scalar(), c.execute(text("select count(*) from saves")).scalar())
    before = state()
    plan = live_sync.apply(small_world, live, SAVE + ".fm")
    assert plan.new_day and len(plan.player_updates) == 1 and len(plan.snapshots) == 1
    with small_world.connect() as c:
        assert tuple(c.execute(text("select team_uid, reputation_current, current_ability, potential_ability from people where fm_uid = :m"),
                               {"m": MYERS}).one()) == (CHELSEA, 6000, 140, 175)
        assert str(c.execute(text("select max(game_date) from saves")).scalar())[:10] == "2063-07-05"  # the archive's today follows the game
        snap = c.execute(text("select ps.attributes, ps.positions, ps.left_foot, ps.right_foot, ps.traits, ps.preferred_moves, s.file_name"
                              " from player_snapshots ps join saves s on s.id = ps.save_id where ps.person_uid = :m"), {"m": MYERS}).one()
    assert json.loads(snap.attributes)["Pace"] == 12 and json.loads(snap.positions)["ST (C)"] == 20 and (snap.left_foot, snap.right_foot) == (10, 20)
    assert json.loads(snap.traits)["Ambition"] == 12 and json.loads(snap.traits)["Consistency"] == 10
    assert json.loads(snap.preferred_moves) == ["Avoids Using Weaker Foot"] and snap.file_name == "Sync from game 2063-07-05"
    with small_world.connect() as c:  # the next plan finds nothing new: the snapshot is the newest
        again = live_sync.plan(c, live, SAVE + ".fm")
    assert not again.snapshots and not again.player_updates and not again.new_day and again.since == str(before_today)[:10]
    live_sync.undo_last(small_world)
    assert state() == before


def test_a_released_player_has_no_team_and_a_loan_shows_the_loan_club(small_world, tmp_path):
    with small_world.begin() as c:
        c.execute(text("update people set status = 'player', team_uid = :t where fm_uid = :m"), {"t": CHELSEA, "m": MYERS})
    live = _live(tmp_path)
    c = sqlite3.connect(live)
    c.execute("create table meta (key text primary key, value text)")
    c.execute("create table player_values (person_uid integer, game_date text, branch integer, team_uid integer, values_tsv text,"
              " primary key (person_uid, game_date, branch))")
    loan = _values_row(playing_team_uid=str(LIVERPOOL))
    c.execute("insert into meta values ('player_values_columns', ?)", ("\t".join(loan),))
    c.execute("insert into player_values values (?, '2063-07-03', 1, ?, ?)", (MYERS, CHELSEA, "\t".join(loan.values())))
    c.commit(); c.close()
    with small_world.connect() as c:
        assert live_sync.plan(c, live, SAVE + ".fm").player_updates[0]["team_uid"] == LIVERPOOL
    c = sqlite3.connect(live)
    c.execute("update player_values set values_tsv = ?", ("\t".join(_values_row(team_uid="0", playing_team_uid="0").values()),))
    c.commit(); c.close()
    with small_world.connect() as c:
        assert live_sync.plan(c, live, SAVE + ".fm").player_updates[0]["team_uid"] is None


def test_controversy_comes_from_the_game_once_read_and_is_carried_before():
    row = _values_row()
    assert "Controversy" not in live_sync._snapshot(row)["traits"]  # rows read before 15 Dec 2026
    assert live_sync._snapshot(row | {"controversy": "9"})["traits"]["Controversy"] == 9


def test_league_records_follow_branch_date_and_undo(small_world, tmp_path):
    import struct
    from tests.test_world_pages import LEAGUE
    from app.services.player_season_totals import import_current

    _with_fixtures(small_world)
    with small_world.begin() as c:
        c.execute(text("update competitions set scope='league' where fm_uid=:league"), {"league": LEAGUE})
        c.execute(text("update fixtures set competition_uid=:league where id=9001"), {"league": LEAGUE})
    path = _live(tmp_path)
    stats = {"played": 1, "rating": 7.1, "distance": 10000, "xg": 0.0, "goals": 1, "shirt_number": 9}
    header = struct.pack("<HH5B", 71, 90, 1, 0, 1, 1, 0)
    counters = bytearray(110)
    counters[92] = 8
    with sqlite3.connect(path) as live:
        live.execute("insert into match_players values (?, ?, ?, 1, 0, 1, ?, ?, ?)",
                     (CHELSEA, LIVERPOOL, "2063-07-02", MYERS, json.dumps(stats), "2063-07-02"))
        live.execute("create table league_readings (branch, game_date, person_uid, figures)")
        live.executemany("insert into league_readings values (?, ?, ?, ?)", [
            (1, "2063-07-05", MYERS, header + counters),
            (2, "2063-07-05", MYERS, header + bytes(110)),
            (1, "2063-07-04", MYERS, header + bytes(110))])
    r = live_sync.apply(small_world, path, SAVE + ".fm")
    assert r.league_added == 1
    assert live_sync.apply(small_world, path, SAVE + ".fm").count == 0
    with small_world.begin() as c:
        assert c.exec_driver_sql("select progressive_passes from player_league_totals").scalar() == 8
        data = (b"\x03\x01tad.\x0f\x00\x01" + struct.pack("<I", 37) + bytes(17)
                + b"\x01\x06" + header + bytes(16) + counters + bytes(2))
        assert import_current(c, r.live_date, saved=data, people={37: MYERS}) == 0
    live_sync.undo_last(small_world)
    with small_world.connect() as c:
        assert c.exec_driver_sql("select count(*) from player_league_totals").scalar() == 0
