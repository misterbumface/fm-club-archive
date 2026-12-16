from datetime import date, timedelta
from types import SimpleNamespace
import json

import pytest

from app import create_app
from app.extensions import db
from app.models.outlet import Writer
from app.models.world_soccer_article import WorldSoccerArticle
from app.models.world_soccer_issue import WorldSoccerIssue
from app.services import newsroom as room, outlets
from app.services.story_leads import Lead

DAY = date(2064, 12, 4)


@pytest.fixture()
def archive(monkeypatch):
    app = create_app("testing")
    with app.app_context():
        db.create_all()
        papers = outlets.ensure_outlets()
        for paper in papers[1:]:
            paper.active = False
        db.session.commit()
        monkeypatch.setattr(
            room,
            "_games",
            lambda conn, start, end: {
                d: [
                    dict(
                        match="One 2–1 Two",
                        country="nation:1",
                        competition="Test",
                        location=[43, 3],
                        clubs=["club:1", "club:2"],
                        ref=f"match:{d}:1:2",
                    )
                ]
                for d in (start + timedelta(days=i) for i in range((end - start).days + 1))
            },
        )
        yield papers[0]


def test_clock_repeat_rewind_and_travel(archive):
    room._advance(None, DAY)
    people = archive.staff
    before = [json.dumps(w.profile) for w in people]
    assert any(room.life(w)["connections"] for w in people)
    for w in people:
        p = room.life(w)
        assert all(t["day"] <= str(DAY) for t in p["trips"])
        assert len({t["day"] for t in p["trips"]}) == len(p["trips"])
        assert "newsroom" not in json.dumps(w.as_dict())
        for uid, b in p["connections"].items():
            peer = db.session.get(Writer, int(uid))
            assert room.life(peer)["connections"][str(w.id)]["together"] == b["together"]
    room._advance(None, DAY)
    room._advance(None, DAY - timedelta(days=30))
    assert before == [json.dumps(w.profile) for w in people]
    assert not room._can_travel(
        {"rest": None, "trips": [{"day": "2064-12-02", "location": [51, -1]}]}, DAY, {"location": [-34, 151]}
    )


def test_same_world_in_one_or_many_imports(archive):
    room._advance(None, DAY)
    first = [w.profile for w in archive.staff]
    room._advance(None, DAY + timedelta(days=120))
    final = [w.profile for w in archive.staff]
    for w, original in zip(archive.staff, first):
        w.profile = original
    room.ai_settings._put(room.CLOCK, str(DAY))
    db.session.commit()
    for delta in [7, 20, 90, 120]:
        room._advance(None, DAY + timedelta(days=delta))
    assert [w.profile for w in archive.staff] == final


def test_replacement_and_pundit_isolation(archive):
    pundit = Writer(name="Guest", outlet=archive, persona="", style="", person_uid=42, profile={"columns": ["old"]})
    db.session.add(pundit)
    db.session.commit()
    room._advance(None, DAY)
    staff = archive.staff
    w = staff[0]
    w.profile = {"newsroom": dict(room.life(w), birthday="1994-12-05", retire=70, joined="2050-06-02", rest=None)}
    db.session.commit()
    room._advance(None, DAY + timedelta(days=1))
    assert not w.active and room.life(w)["role"] == "Retired"
    assert len(archive.staff) == len(staff) and any(person not in staff for person in archive.staff)
    assert pundit.profile == {"columns": ["old"]}


def test_only_published_relevant_past_is_available(archive):
    room._advance(None, DAY)
    w = archive.staff[0]
    for delta, status, title in [(-1, "published", "Earlier"), (-2, "draft", "Private"), (1, "published", "Later")]:
        d = DAY + timedelta(days=delta)
        issue = WorldSoccerIssue(outlet=archive, publication_date=d, knowledge_cutoff=d, status=status)
        db.session.add(
            WorldSoccerArticle(issue=issue, writer=w, headline=title, body="Text", lead={"refs": ["club:1"]})
        )
    db.session.commit()
    assert [entry[1] for entry in room._clips(DAY)[w.id]] == ["Earlier"]
    lead = Lead("match", "A match", DAY, 92, refs=["club:1"])
    plan = SimpleNamespace(
        outlet=archive, items=[(lead, "lead"), (lead, "brief")], writers=[w.as_dict(), {"name": "Guest"}]
    )
    room.commission([plan], DAY)
    assert plan.writers[1] == {"name": "Guest"}
    assert "angle" in plan.writers[0]
    assert not {"newsroom", "notes", "connections", "traits"} & set(plan.writers[0])


def test_trial_writer_recall_is_private_and_before_kickoff(archive, monkeypatch):
    room._advance(None, DAY)
    writer = archive.staff[0]
    trips = [
        dict(day=str(DAY - timedelta(days=i)), clubs=["club:1"], match=f"Game {i}", partner="PRIVATE")
        for i in (-1, 0, 1)
    ]
    monkeypatch.setattr(room, "life", lambda w: dict(trips=trips, notes=["PRIVATE"]))
    monkeypatch.setattr(
        room,
        "_clips",
        lambda day: {writer.id: [(DAY - timedelta(days=i), f"Story {i}", "", "", {"club:1"}) for i in (-1, 0, 1, 731)]},
    )
    brief = room.trial_byline(writer.id, DAY, {"club:1"})
    assert brief["own_byline"] == [{"date": "2064-12-03", "headline": "Story 1"}]
    assert brief["assignments"] == [{"day": "2064-12-03", "match": "Game 1"}]
    assert "PRIVATE" not in str(brief)
    with pytest.raises(ValueError):
        room.trial_byline(-1, DAY, set())


def test_private_histories_and_legacy_voice(archive):
    from app.services import article_writer, writer_backgrounds as past
    from app.services.writer_personas import FIRST_STAFF

    assert {row["name"] for staff in FIRST_STAFF.values() for row in staff} <= past.STORIES.keys()
    for w in Writer.query.all():
        history = w.profile["background"]
        assert history["supports"] != history["dislikes"]
        assert history["past"] and history["blind_spot"]
        assert history["past"] in article_writer._persona(w.as_dict())
        assert not past.initialise(w)
    w = Writer.query.filter_by(name="Paco Esteve").one()
    w.profile = {"newsroom": {"notes": ["private"]}}
    w.quirks = "Says 'in my day'; loves cup runs and the provinces."
    w.style = "My own style"
    brief = room.trial_byline(w.id, DAY, set())
    assert "in my day" not in str(brief).lower()
    assert brief["style"] == w.style and "background" not in w.profile
    assert past.initialise(w)
    assert w.profile["newsroom"]["notes"] == ["private"]
    assert w.profile["background"] == brief["background"]
    w.name = "Renamed"
    assert w.as_dict()["background"] == brief["background"]
    w.person_uid = 10
    assert "background" not in w.as_dict()
