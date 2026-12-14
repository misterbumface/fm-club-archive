"""What football remembers (23 Nov 2026): a final's winner in extra time, a red card in a final, a missed shoot-out kick
in a semi-final, the holders out in the groups, the paper's own stories, and the writers' notebook."""

from __future__ import annotations

from datetime import date

import pytest
from sqlalchemy import Date, DateTime, Float, Integer

from app import create_app
from app.extensions import db
from app.models import world
from app.models.memory import Memory
from app.services import memories
from app.services.save_import import create_tables
from app.services.story_leads import Lead

EURO, SPAIN, BELGIUM, ITALY, GERMANY, ALBANIA, CROATIA = 1301388, 796, 757, 790, 769, 701, 703
VALERA, JACQUET, ROMERO, BAGGIO = 1, 2, 3, 4
AS_OF = date(2064, 7, 20)


def _row(model, **values) -> dict:
    """A row with every required column filled."""
    row = {}
    for column in model.__table__.columns:
        if column.name in values or column.nullable or column.default is not None or (column.primary_key and column.autoincrement is True):
            continue
        row[column.name] = AS_OF if isinstance(column.type, (Date, DateTime)) else 0 if isinstance(column.type, (Integer, Float)) else ""
    return {**row, **values}


@pytest.fixture()
def app():
    application = create_app("testing")
    with application.app_context():
        db.create_all()
        yield application
        db.session.remove()
        db.drop_all()


@pytest.fixture()
def euro(app):
    create_tables(db.engines[world.BIND])
    games = []

    def game(gid, day, home, away, stage, hg, ag, et=None, pens=None):
        games.append(_row(world.WorldFixture, id=gid, date=date.fromisoformat(day), home_uid=home, away_uid=away, competition_uid=EURO, stage=stage,
                          home_goals=hg, away_goals=ag, home_goals_after_extra_time=et[0] if et else None,
                          away_goals_after_extra_time=et[1] if et else None, home_penalties=pens[0] if pens else None,
                          away_penalties=pens[1] if pens else None))

    game(1, "2064-06-14", ITALY, ALBANIA, 1, 0, 1)
    game(2, "2064-06-14", CROATIA, GERMANY, 1, 1, 1)
    game(3, "2064-06-18", ITALY, CROATIA, 1, 1, 1)
    game(4, "2064-06-18", SPAIN, BELGIUM, 1, 2, 2)
    game(10, "2064-07-08", SPAIN, GERMANY, 5, 1, 0)
    game(11, "2064-07-09", BELGIUM, ALBANIA, 5, 1, 1, et=(1, 1), pens=(4, 3))
    game(20, "2064-07-14", SPAIN, BELGIUM, 6, 1, 1, et=(2, 1))
    with db.engines[world.BIND].begin() as c:
        c.execute(world.WorldCompetition.__table__.insert(), [_row(world.WorldCompetition, fm_uid=EURO, name="European Football Championship",
                                                                   short_name="Euro", abbreviation="EC", scope="national_teams", reputation=190)])
        names = ((SPAIN, "Spain"), (BELGIUM, "Belgium"), (ITALY, "Italy"), (GERMANY, "Germany"), (ALBANIA, "Albania"), (CROATIA, "Croatia"))
        c.execute(world.WorldNation.__table__.insert(), [_row(world.WorldNation, fm_uid=u, name=n, short_name=n, abbreviation=n[:3]) for u, n in names])
        c.execute(world.WorldTeam.__table__.insert(), [_row(world.WorldTeam, fm_uid=u, name=n, club_uid=None, nation_uid=u, age_limit=None)
                                                       for u, n in ((SPAIN, "Spain"), (BELGIUM, "Belgium"), (ITALY, "Italy"), (GERMANY, "Germany"),
                                                                    (ALBANIA, "Albania"), (CROATIA, "Croatia"))])
        c.execute(world.WorldPerson.__table__.insert(), [_row(world.WorldPerson, fm_uid=u, name=n, reputation_world=r)
                                                         for u, n, r in ((VALERA, "Nacho Valera", 9000), (JACQUET, "Vittorio Jacquet", 8000),
                                                                         (ROMERO, "Bran Romero", 7000), (BAGGIO, "Baggio", 9500))])
        c.execute(world.WorldEdition.__table__.insert(), [_row(world.WorldEdition, competition_uid=EURO, year=2060, season_label="2060", decided_on=date(2060, 7, 10)),
                                                          _row(world.WorldEdition, competition_uid=EURO, year=2064, season_label="2064", decided_on=date(2064, 7, 14))])
        c.execute(world.WorldEditionPlace.__table__.insert(), [{"competition_uid": EURO, "year": 2060, "place": 1, "team_uid": ITALY},
                                                               {"competition_uid": EURO, "year": 2064, "place": 1, "team_uid": SPAIN}])
        c.execute(world.WorldFixture.__table__.insert(), games)
        c.execute(world.WorldGoal.__table__.insert(), [
            _row(world.WorldGoal, fixture_id=20, seq=0, scorer_uid=JACQUET, side=1, minute=30, added_time=0, kind=0),
            _row(world.WorldGoal, fixture_id=20, seq=1, scorer_uid=VALERA, side=0, minute=60, added_time=0, kind=0),
            _row(world.WorldGoal, fixture_id=20, seq=2, scorer_uid=VALERA, side=0, minute=108, added_time=0, kind=0),
            _row(world.WorldGoal, fixture_id=11, seq=0, scorer_uid=JACQUET, side=0, minute=120, added_time=0, kind=5),
            _row(world.WorldGoal, fixture_id=4, seq=0, scorer_uid=VALERA, side=0, minute=10, added_time=0, kind=0),
            _row(world.WorldGoal, fixture_id=4, seq=1, scorer_uid=VALERA, side=0, minute=20, added_time=0, kind=0),
            _row(world.WorldGoal, fixture_id=20, seq=3, scorer_uid=JACQUET, side=1, minute=115, added_time=0, kind=3),  # a sending-off
        ])
        c.execute(world.WorldMatchPlayer.__table__.insert(), [
            _row(world.WorldMatchPlayer, fixture_id=20, side=1, seq=0, person_uid=ROMERO, rating=6.0, red_cards=1, sent_off_minute=95),
            *[_row(world.WorldMatchPlayer, fixture_id=f, side=0, seq=0, person_uid=BAGGIO, rating=6.1, red_cards=0, sent_off_minute=None) for f in (1, 3)],
        ])
        c.execute(world.WorldMatchReport.__table__.insert(), [_row(world.WorldMatchReport, fixture_id=20, player_of_the_match_uid=VALERA)])


def test_a_final_and_a_tournament_are_remembered(euro):
    with db.engines[world.BIND].connect() as c:
        made = memories.remember(c, date(2064, 7, 10), date(2064, 7, 20))
    lines = {(m.subject, m.line) for m in Memory.query.all()}
    assert made == len(lines)
    final = "Spain 2-1 after extra time Belgium"
    assert (f"club:{SPAIN}", f"Won the European Football Championship 2064 final: {final}") in lines
    assert (f"club:{BELGIUM}", f"Lost the European Football Championship 2064 final: {final}") in lines
    assert (f"person:{VALERA}", f"Scored twice (60', 108') in the European Football Championship 2064 final for Spain, the extra-time winner among them: {final}") in lines
    assert (f"person:{ROMERO}", f"Sent off (95') in the European Football Championship 2064 final for Belgium, who lost: {final}") in lines
    # 23 Nov 2026 (Astra): goal kind 3 is a sending-off, known without a match report
    assert (f"person:{JACQUET}", f"Sent off (115') in the European Football Championship 2064 final for Belgium, who lost: {final}") in lines
    assert (f"person:{VALERA}", f"Player of the match in the European Football Championship 2064 final: {final}") in lines
    assert any(s == f"person:{JACQUET}" and line.startswith("Missed his kick in the shoot-out of the European Football Championship 2064 semi-finals for Belgium, who won")
               for s, line in lines)
    assert (f"club:{ITALY}", "A poor European Football Championship 2064 as the holders: out of European Football Championship 2064 in the groups") in lines
    # the first run filled the past; a second run of the same window adds nothing
    with db.engines[world.BIND].connect() as c:
        assert memories.remember(c, date(2064, 7, 10), date(2064, 7, 20)) == 0


def test_leads_of_lasting_kinds_and_the_notebook(euro):
    title = Lead("tournament_shock", "Euro 2064: Italy, among the favourites, knocked out by Albania", date(2064, 6, 14), 50.0, {},
                 [f"club:{ITALY}", f"club:{ALBANIA}"], set())
    routine = Lead("tired_legs", "Valera jaded", date(2064, 6, 14), 5.0, {}, [f"person:{VALERA}"], set())
    with db.engines[world.BIND].connect() as c:
        memories.remember(c, date(2064, 6, 1), date(2064, 7, 20), [title, routine])
    assert Memory.query.filter_by(kind="tournament_shock").count() == 2
    assert not Memory.query.filter_by(kind="tired_legs").count()
    notebook = memories.for_notebook([f"person:{VALERA}", f"nation:{SPAIN}", "competition:1"], date(2066, 6, 1))
    assert notebook["Nacho Valera"][0] == "July 2064: Scored twice (60', 108') in the European Football Championship 2064 final for Spain, the extra-time winner among them: Spain 2-1 after extra time Belgium"
    assert "Spain" in notebook and len(notebook["Nacho Valera"]) <= memories.PER_SUBJECT
    assert memories.for_notebook([f"person:{VALERA}"], date(2064, 7, 14)) is None  # nothing from the day of the story or after


def test_story_lines_keep_only_clean_memories():
    by_id = {7: {"id": 7, "day": date(2062, 7, 16), "subjects": {f"person:{BAGGIO}": "Baggio"},
                 "text": "Baggio scored in the 112th minute of the World Cup 2062 final and became the hero of Italy."}}
    answer = {"memories": [
        {"article": 7, "subject": f"person:{BAGGIO}", "line": "The hero of the World Cup 2062 final, his 112th-minute goal won it for Italy", "weight": 10},
        {"article": 7, "subject": f"person:{BAGGIO}", "line": "The paper called him the hero of 2062", "weight": 6},
        {"article": 7, "subject": f"person:{BAGGIO}", "line": "Scored 4 goals in the World Cup 2062", "weight": 6},
        {"article": 7, "subject": "person:99", "line": "Someone else", "weight": 6},
    ]}
    found = memories._story_lines(answer, by_id)
    assert [m["line"] for m in found.values()] == ["The hero of the World Cup 2062 final, his 112th-minute goal won it for Italy"]
    assert next(iter(found.values()))["weight"] == 8  # a story's memory never outweighs the save's own



def test_a_club_record_or_a_remembered_top_scorer_is_not_a_fault():
    """23 Nov 2026: 'He became their leading scorer' and 'FC Lorient's all-time top scorer' stopped club-record stories."""
    from app.services.story_writer import absence_faults

    record = {"story": {"headline": "Mulholand becomes FC Lorient's all-time top scorer: 67 goals", "facts": {"club": "FC Lorient", "goals": 67}}}
    assert not absence_faults("He became their leading scorer. Mulholand is FC Lorient's all-time top scorer.", record)
    remembered = {"what_football_remembers": {"Nacho Valera": ["July 2062: Top scorer at World Cup 2062 with 10 goals for Spain"]}}
    assert not absence_faults("Valera, the top scorer at the last World Cup, starts.", remembered)
    assert absence_faults("Their top scorer Federico Rocchi starts.", {"home": "Ponferrada"})


def test_third_place_is_told_as_third(euro):
    """23 Nov 2026: 'Out of World Cup 2062 in the third-place play-off: Israel 0-2 Spain' was Spain's third place."""
    from app.services.memories import _last_rounds

    semis = [{"home_uid": 1, "away_uid": 2}, {"home_uid": 3, "away_uid": 4}]
    third, final = [{"home_uid": 2, "away_uid": 4}], [{"home_uid": 1, "away_uid": 3}]
    assert _last_rounds([[{"home_uid": 9, "away_uid": 8}], semis, third, final]) == (final, third, semis)
    assert _last_rounds([semis, final]) == (final, None, semis)


def test_ties_and_the_rivalry_record(euro):
    """23 Nov 2026: every knockout tie is kept under the pair; the notebook gets the record counted by the code."""
    with db.engines[world.BIND].connect() as c:
        memories.remember(c, date(2064, 7, 10), date(2064, 7, 20))
    ties = Memory.query.filter_by(kind="tie").all()
    assert {(t.subject, t.source) for t in ties} == {(f"pair:{BELGIUM}:{SPAIN}", f"club:{SPAIN}"), (f"pair:{GERMANY}:{SPAIN}", f"club:{SPAIN}"),
                                                     (f"pair:{ALBANIA}:{BELGIUM}", f"club:{BELGIUM}")}
    db.session.add(Memory(key="tie:old", subject=f"pair:{BELGIUM}:{SPAIN}", name="Belgium v Spain", day=date(2060, 7, 1), kind="tie",
                          line="European Football Championship 2060 semi-finals: Belgium 2-0 Spain", weight=7, source=f"club:{BELGIUM}"))
    db.session.commit()
    notebook = memories.for_notebook([f"nation:{SPAIN}", f"club:{BELGIUM}"], date(2066, 1, 1))
    assert notebook["Belgium v Spain"][0] == "In knockout ties of big competitions: 2 meetings, 1 won by each"
    assert notebook["Belgium v Spain"][1].startswith("July 2064: European Football Championship 2064 final: Spain 2-1")


def test_two_legs_are_one_tie():
    """23 Nov 2026: a first leg filed as its own stage made Chelsea 'out' of the Champions League they won."""
    from app.services.memories import _legs_joined

    leg1 = [{"home_uid": 1, "away_uid": 2}, {"home_uid": 3, "away_uid": 4}]
    leg2 = [{"home_uid": 2, "away_uid": 1}, {"home_uid": 4, "away_uid": 3}]
    final = [{"home_uid": 1, "away_uid": 3}]
    assert _legs_joined([leg1, leg2, final]) == [leg1 + leg2, final]


def test_the_shoot_out_winner_the_right_way_round():
    """23 Nov 2026: Uruguay won 3-1 on penalties; the story sent Brazil into the final."""
    from app.services.story_writer import winner_faults

    notebook = {"story": {"facts": {"who_goes_through": "Uruguay go through; Brazil are out",
                                    "the_shoot_out_score": "Uruguay won it 3-1; Brazil lost it"}}}
    assert len(winner_faults("Uruguay lost the shoot-out 3-1, sending Brazil into the final.", notebook)) == 2
    assert winner_faults("Brazil go to the final and will meet Argentina.", notebook)
    assert winner_faults("Uruguay are out.", notebook)
    assert not winner_faults("Uruguay go through to the final; Brazil are out after missing three kicks.", notebook)


def test_a_player_who_carried_his_side(euro):
    """23 Nov 2026 (Júnior "dragged Brazil with him"): a player with 40% of his side's goals, extra time counted."""
    with db.engines[world.BIND].connect() as c:
        memories.remember(c, date(2064, 7, 10), date(2064, 7, 20))
    carried = [m.line for m in Memory.query.filter_by(subject=f"person:{VALERA}").all() if m.line.startswith("Carried")]
    assert carried == ["Carried Spain at European Football Championship 2064: scored 4 of their 5 goals; Spain won it"]
    assert not any(m.line.startswith("Carried") for m in Memory.query.filter_by(subject=f"person:{JACQUET}").all())


def test_a_nation_ref_is_filed_under_its_team():
    assert memories._subject(f"nation:{SPAIN}") == f"club:{SPAIN}"
    assert memories._subject(f"person:{VALERA}") == f"person:{VALERA}"
    assert memories._subject("competition:1") is None and memories._subject("nation:x") is None


def test_a_replay_that_comes_after_the_final_adds_its_moments_in_words(euro):
    """FM's replay of a final (the curator, 14 Dec 2026): a sitter missed by the losers in a close game, the keeper's save
    on one, a winner from almost nothing. The replay comes after the cycle's memories ran: the next run looks back."""
    keeper = 5
    with db.engines[world.BIND].connect() as c:
        memories.remember(c, date(2064, 7, 10), date(2064, 7, 20))
    assert not Memory.query.filter(Memory.key.like("%missed-chance")).count()
    with db.engines[world.BIND].begin() as c:
        c.execute(world.WorldPerson.__table__.insert(), [_row(world.WorldPerson, fm_uid=keeper, name="Iker Guardian", reputation_world=7000)])
        c.execute(world.WorldMatchPlayer.__table__.insert(), [_row(world.WorldMatchPlayer, fixture_id=20, side=0, seq=1, person_uid=keeper,
                                                                   played=1, start_position="GK", end_position="GK", minute_on=0, minute_off=0)])
        c.execute(world.WorldMatchReplay.__table__.insert(), [{"fixture_id": 20, "status": "accepted"}])
        shot = dict(fixture_id=20, added=0, xg_ambiguous=0, header_likely=0, clear_cut=0)
        c.execute(world.WorldMatchReplayShot.__table__.insert(), [
            dict(shot, seq=1, minute=100, side=1, person_uid=ROMERO, outcome="saved", xg=0.7),  # at 1-1
            dict(shot, seq=2, minute=104, side=1, person_uid=JACQUET, outcome="missed", xg=0.2),  # not a big chance
            dict(shot, seq=3, minute=108, side=0, person_uid=VALERA, outcome="goal", xg=0.03),  # the winner
        ])
    with db.engines[world.BIND].connect() as c:
        memories.remember(c, date(2064, 7, 20), date(2064, 8, 1))
    lines = {m.key.rsplit(":", 1)[1]: (m.subject, m.line) for m in Memory.query.filter(Memory.kind == "big_game").all()}
    final = "Spain 2-1 after extra time Belgium"
    where = "the European Football Championship 2064 final"
    assert lines["missed-chance"] == (f"person:{ROMERO}", f"Missed a sitter at 1-1 in {where} for Belgium, who lost: {final}")
    assert lines["great-save"] == (f"person:{keeper}", f"Made a great save from a sitter by Bran Romero in {where} for Spain, who won: {final}")
    assert lines["winner-from-nothing"] == (f"person:{VALERA}", f"Scored the winner from almost nothing (108') in {where} for Spain: {final}")
    assert not any("xG" in line or "0." in line for _, line in lines.values())  # words, never the number
    assert Memory.query.filter(Memory.subject == f"person:{JACQUET}", Memory.key.like("%missed-chance")).count() == 0
    with db.engines[world.BIND].connect() as c:  # once only
        assert memories.remember(c, date(2064, 8, 1), date(2064, 8, 10)) == 0
