from collections import Counter
from datetime import date, timedelta
from types import SimpleNamespace
import pytest
from app.extensions import db
from app.models.memory import Memory, ResearchNote
from app.models.world import WorldTeam, WorldSave, WorldClub
from app.services import idle_bios, idle_research as ir, story_writer
from app.services.story_leads import Lead
from tests.test_idle_bios import archive  # noqa: F401

DAY = date(2064, 12, 4)


def setup_world():
    db.session.add(WorldClub(fm_uid=630, name="Chelsea", short_name="Chelsea", as_of=DAY))
    db.session.flush()
    db.session.add(WorldSave(file_name="season", game_date=DAY))
    db.session.add(WorldTeam(fm_uid=630, club_uid=630, name="Chelsea", reputation=9000, as_of=DAY))
    for year in (2060, 2061, 2065):
        db.session.add(
            Memory(
                key=str(year),
                subject="club:630",
                day=date(year, 5, 2),
                name="Chelsea",
                kind="final",
                line=f"Final of {year}",
            )
        )
    db.session.commit()


def test_queue_and_recall(archive, monkeypatch):
    setup_world()
    monkeypatch.setattr(idle_bios.LocalWriter, "available", lambda self: True)

    def ask(model, key, messages, **kwargs):
        assert isinstance(kwargs["transport"], idle_bios.LocalWriter)
        assert "2065" not in messages[1]["content"]
        return {"links": [2, 1], "question": "Would the old side have been forgiven so easily?"}

    monkeypatch.setattr(story_writer, "request_json", ask)
    assert idle_bios.once() == 15
    note = ResearchNote.query.one()
    assert note.kind == "supporter" and note.model == "omlx:test"
    assert note.detail["evidence"][0]["source"] == "2060"
    assert idle_bios.status()["counts"]["turn"] == 1
    assert "question" not in note.detail
    note.detail = {**note.detail, "question": "Did two consecutive defeats change everything?"}
    owner = note.detail["owner"]
    fan = dict(name=owner["name"], outlook=owner["outlook"], following_since=owner["since"])
    lead = Lead("supporter_view", "Who starts?", DAY, 60, dict(supporters=[fan]), ["club:630"])
    plan = SimpleNamespace(items=[(lead, "standard")] * 2, writers=[{"id": 1}, {"id": 2}])
    ir.attach([plan], DAY)
    assert plan.writers[0]["research_key"] == note.key
    assert "research" not in plan.writers[1]
    assert "consecutive" not in str(plan.writers[0])
    assert plan.writers[0]["research"]["as_of"] == str(DAY)
    fan["name"] = "Different supporter"
    assert ir.relevance(note, lead, {}, DAY) == 0
    assert idle_bios.once() == 15
    assert ResearchNote.query.count() == 2
    assert ir.candidate({"turn": 1}, {}).get("kind") == "supporter"


def test_invalid_links(archive, monkeypatch):
    setup_world()
    job = ir.candidate({}, {})
    monkeypatch.setattr(
        story_writer, "request_json", lambda *a, **k: dict(links=[1, 3], question="Did the side improve?")
    )
    with pytest.raises(ValueError):
        ir.write(job, idle_bios.LocalWriter(idle_bios.selected()))
    assert not ResearchNote.query.count()


def test_rotation_and_private_byline():
    assert Counter(ir.ROTATION) == dict(supporter=7, history=4, transfer=3, journalist=2, player=2, club=2)
    note = ResearchNote(key="one", day=DAY, club_uid=630, kind="journalist", detail={"owner": {"writer_id": 12}})
    lead = Lead("club_report", "Chelsea", DAY, 30, refs=["club:630"])
    assert ir.relevance(note, lead, {"id": 12}, DAY) > 0
    assert ir.relevance(note, lead, {"id": 13}, DAY) == 0
    assert ir.relevance(note, lead, {"id": 12}, DAY - timedelta(days=1)) == 0
    lead.refs = ["club:728"]
    assert ir.relevance(note, lead, {"id": 12}, DAY) == 0


def test_model_string_keys_and_unsupported_dates(archive, monkeypatch):
    setup_world()
    job = ir.candidate({}, {})
    result = dict(links=["1", "2"], question="Which side would a supporter pick today?")
    monkeypatch.setattr(story_writer, "request_json", lambda *a, **k: result)
    writer = idle_bios.LocalWriter(idle_bios.selected())
    ir.write(job, writer)
    assert ResearchNote.query.one().detail["evidence"][0]["source"] == "2061"
    db.session.rollback()
    result["question"] = "Could the side of 1998 have competed?"
    ir.write(job, writer)
    assert "question" not in ResearchNote.query.one().detail
    db.session.rollback()
    result["links"] = [1, 1]
    with pytest.raises(ValueError):
        ir.write(job, writer)
    assert not ResearchNote.query.count()
