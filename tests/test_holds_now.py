"""What a club holds now (4 Dec 2026): the papers called Real Madrid "the champions" for a month."""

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

LIGA, MADRID, BARCELONA, ATLETICO = 67, 1736, 1708, 1687


def _row(model, **values) -> dict:
    row = {}
    for column in model.__table__.columns:
        if column.name in values or column.nullable or column.default is not None or (column.primary_key and column.autoincrement is True):
            continue
        row[column.name] = date(2064, 1, 1) if isinstance(column.type, (Date, DateTime)) else 0 if isinstance(column.type, (Integer, Float)) else ""
    return {**row, **values}


@pytest.fixture()
def liga():
    application = create_app("testing")
    with application.app_context():
        db.create_all()
        create_tables(db.engines[world.BIND])
        with db.engines[world.BIND].begin() as c:
            c.execute(world.WorldCompetition.__table__.insert(), [_row(world.WorldCompetition, fm_uid=LIGA, name="Spanish First Division", scope="league")])
            c.execute(world.WorldTeam.__table__.insert(), [_row(world.WorldTeam, fm_uid=u, name=n) for u, n in
                                                           ((MADRID, "Real Madrid FC"), (BARCELONA, "Barcelona"), (ATLETICO, "Athletico Madrid"))])
            c.execute(world.WorldEdition.__table__.insert(), [
                _row(world.WorldEdition, competition_uid=LIGA, year=y, season_label=f"{y - 1}/{y % 100:02d}", decided_on=date(y, 5, 20))
                for y in (2058, 2062, 2064)])
            c.execute(world.WorldEditionPlace.__table__.insert(), [
                _row(world.WorldEditionPlace, competition_uid=LIGA, year=y, place=1, team_uid=t)
                for y, t in ((2058, MADRID), (2062, BARCELONA), (2064, ATLETICO))])
            c.execute(world.WorldFixture.__table__.insert(), [_row(world.WorldFixture, id=1, date=date(2064, 9, 1), home_uid=MADRID,
                                                                   away_uid=BARCELONA, competition_uid=LIGA, stage=1, home_goals=1, away_goals=1)])
        db.session.add_all([Memory(key="t1", subject=f"club:{MADRID}", name="Real Madrid FC", day=date(2058, 5, 26), kind="title",
                                   line="Champions of the Spanish First Division 2057/58", weight=7),
                            *[Memory(key=f"f{i}", subject=f"club:{MADRID}", name="Real Madrid FC", day=date(2033 + i, 5, 22), kind="final",
                                     line=f"Won the UEFA Champions League {2032 + i}/{(33 + i) % 100:02d} final", weight=9) for i in range(6)]])
        db.session.commit()
        yield application
        db.session.remove()
        db.drop_all()


def test_a_club_that_holds_nothing_is_told_so_with_its_last_title(liga):
    now = memories.holds_now(MADRID, date(2064, 9, 12))
    assert now == ("Now (September 2064): holds no title; the Spanish First Division champions are Athletico Madrid (2063/64); "
                   "Real Madrid FC last won it in 2057/58")
    assert memories.holds_now(ATLETICO, date(2064, 9, 12)) == "Now (September 2064): holds the Spanish First Division (2063/64)"


def test_the_notebook_keeps_the_newest_title_when_finals_outweigh_it(liga):
    lines = memories.for_notebook([f"club:{MADRID}"], date(2064, 9, 12))["Real Madrid FC"]
    assert lines[0].startswith("Now (September 2064): holds no title")
    assert lines[-1] == "May 2058: Champions of the Spanish First Division 2057/58 (the newest title)"
    assert sum("final" in x for x in lines) == memories.PER_SUBJECT  # nothing taken out


def test_a_club_history_gets_every_title_first(liga):
    lines = memories.for_club_text(MADRID, date(2064, 9, 12))
    assert lines[0].startswith("Now (September 2064)") and lines[1] == "May 2058: Champions of the Spanish First Division 2057/58"
    assert len(lines) == 8
