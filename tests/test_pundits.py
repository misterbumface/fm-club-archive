"""The pundits (23 Nov 2026): a great career ended half a year ago becomes a columnist on the paper of the country he
played in; his columns are about his clubs, he knows the people he played with, and he never tells the same memory twice."""

from __future__ import annotations

from datetime import date

from app.extensions import db
from app.models import world
from app.models.memory import KeptCharacter, Memory
from app.models.outlet import Writer
from app.services import outlets as outlet_service, pundits
from app.services.story_leads import Lead
from tests.test_world_pages import AS_OF, CHELSEA, ENGLAND, LEAGUE, app, small_world  # noqa: F401

OLD, MATE = 801, 802
UNTIL = date(2064, 1, 10)


def _career(engine):
    stats = {"substitute_appearances": 0, "assists": 0, "player_of_match": 0, "goals_conceded": 0, "clean_sheets": 0, "yellow_cards": 0,
             "red_cards": 0, "minutes": 0, "as_of": AS_OF, "seq": 0, "league_uid": LEAGUE, "rated_appearances": 0, "rating_total": 0}
    with engine.begin() as c:
        c.execute(world.WorldClub.__table__.update().values(nation_uid=ENGLAND))
        c.execute(world.WorldPerson.__table__.insert(), [
            {"fm_uid": OLD, "name": "Old Great", "as_of": AS_OF, "team_uid": None, "birth_date": date(2028, 5, 1), "nation_uid": ENGLAND},
            {"fm_uid": MATE, "name": "Young Mate", "as_of": AS_OF, "team_uid": CHELSEA, "birth_date": date(2040, 5, 1), "nation_uid": ENGLAND}])
        c.execute(world.WorldPlayerSeason.__table__.insert(), [
            *[{**stats, "person_uid": OLD, "team_uid": CHELSEA, "season_start": y, "kind": 1, "starts": 30, "goals": 5} for y in range(2050, 2063)],
            {**stats, "person_uid": OLD, "team_uid": ENGLAND, "season_start": 2055, "kind": 4, "starts": 70, "goals": 9},
            {**stats, "person_uid": MATE, "team_uid": CHELSEA, "season_start": 2061, "kind": 1, "starts": 20, "goals": 1}])
        c.execute(world.WorldSave.__table__.insert(), [{"id": 7, "file_name": "old.fm", "game_date": date(2063, 5, 1)}])
        c.execute(world.WorldPlayerSnapshot.__table__.insert(), [{"person_uid": OLD, "save_id": 7, "height_cm": 180, "weight_kg": 75,
                                                                  "attributes": {}, "caps": 70, "international_goals": 9}])  # the game's own caps
    for n, (day, line) in enumerate(((date(2058, 5, 30), "Scored the winner in the 2058 Champions League final for Chelsea"),
                                     (date(2060, 7, 10), "A fine Euro 2060 for England"),
                                     (date(2056, 5, 20), "Sent off in the 2056 FA Cup final for Chelsea"))):
        db.session.add(Memory(key=f"m{n}", subject=f"person:{OLD}", name="Old Great", day=day, kind="final", line=line, weight=9 - n))
    db.session.add(KeptCharacter(person_uid=OLD, name="Old Great", traits={"Controversy": 18}, as_of=AS_OF,
                                 clubs=[{"club": CHELSEA, "name": "Chelsea", "likes": 1, "why": "played there", "level": 90}], people=[]))
    db.session.commit()


def test_a_great_career_becomes_a_columnist_who_never_repeats_himself(app, small_world):
    _career(small_world)
    outlets = outlet_service.ensure_outlets()
    with small_world.connect() as c:
        joined = pundits.hire(c, UNTIL, outlets, ask=lambda messages: {"persona": "Outspoken.", "style": "Bold.", "quirks": "Grudges."})
    assert [lead.headline for lead in joined] == ["Old Great joins The English Daily as a columnist"]
    pundit = Writer.query.filter_by(person_uid=OLD).one()
    assert pundit.persona == "Outspoken." and pundit.profile["clubs"] == [CHELSEA] and pundit.profile["nation"] == ENGLAND
    assert pundit not in pundit.outlet.staff  # he writes his columns, never the paper's other stories
    with small_world.connect() as c:
        assert pundits.hire(c, UNTIL, outlets) == []  # never hired twice

    story = Lead("derby", "Chelsea beat Arsenal in the derby", UNTIL, 60.0, {"club": "Chelsea"}, [f"club:{CHELSEA}"], {"home"})
    told = []
    for cycle in range(4):
        day = date.fromordinal(UNTIL.toordinal() + 15 * cycle)
        with small_world.connect() as c:
            (column,) = pundits.columns(c, day, [story])
        assert column.kind == "pundit_column" and column.outlet_id == pundit.outlet_id and column.refs[-1] == f"person:{OLD}"
        assert pundits.writer_for(column)["name"] == "Old Great" and pundits.columnist_ref(column) == f"person:{OLD}"
        assert column.facts["people_he_knows_in_this_story"] == ["Young Mate: played together at Chelsea, 2061/62; now at Chelsea"]
        assert column.facts["how_he_feels_about_them"] == ["Chelsea: a club he loves (played there)"]
        told.append(column.facts.get("a_memory_he_may_tell"))
        pundits.record(column, f"Column {cycle}", day)
        db.session.commit()
        with small_world.connect() as c:
            assert pundits.columns(c, day, [story]) == []  # one column a fortnight
    assert told[0] == ["May 2058: Scored the winner in the 2058 Champions League final for Chelsea"]  # about Chelsea, the biggest first
    assert told[1] == ["May 2056: Sent off in the 2056 FA Cup final for Chelsea"]  # never the same memory twice
    assert told[2] == ["July 2060: A fine Euro 2060 for England"]
    assert told[3] == told[0]  # all told: the one told longest ago may come again
    assert "already_told_in_his_earlier_columns" in column.facts


def test_a_pundit_the_game_makes_a_manager_leaves_the_paper(app, small_world):
    _career(small_world)
    outlets = outlet_service.ensure_outlets()
    with small_world.connect() as c:
        pundits.hire(c, UNTIL, outlets, ask=lambda messages: {})
    with small_world.begin() as c:
        c.execute(world.WorldPerson.__table__.update().where(world.WorldPerson.__table__.c.fm_uid == OLD)
                  .values(staff_job="Manager", staff_team_uid=CHELSEA))
    with small_world.connect() as c:
        (lead,) = pundits.leave(c, UNTIL)
    assert lead.headline == "Old Great leaves The English Daily: Manager at Chelsea"
    assert not Writer.query.filter_by(person_uid=OLD).one().active
