from types import SimpleNamespace
import pytest
from app import create_app
from app.extensions import db
from app.services import idle_bios as b, bio_writer, story_writer
from app.models.person_bio import PersonBio


@pytest.fixture
def archive(monkeypatch):
    app = create_app("testing")
    with app.app_context():
        db.create_all()
        b.ai._put("deepseek_model", "omlx:test")
        b.ai._put("omlx_url", "http://127.0.0.1:8000")
        db.session.commit()
        monkeypatch.setattr(b, "idle_seconds", lambda: 180)
        monkeypatch.setattr(b.save_jobs, "busy", lambda app: False)
        monkeypatch.setattr(b, "deferred", {})
        b.configure(True)
        yield app


def test_guards(archive, monkeypatch):
    chosen = b.preference()
    with monkeypatch.context() as m:
        m.setattr(b, "idle_seconds", lambda: 179)
        with pytest.raises(b.Pause) as waiting:
            b.once()
        assert waiting.value.retry_after == 1
    with monkeypatch.context() as m:
        m.setattr(b.save_jobs, "busy", lambda app: True)
        with pytest.raises(b.Pause):
            b.once()
    writer = b.LocalWriter(chosen)
    assert not writer.session.trust_env
    url = chosen["url"] + writer.endpoint
    with pytest.raises(b.Pause):
        writer.post("https://example.org", json={"model":"test"})
    b.ai._put("deepseek_model", "deepseek-chat")
    db.session.commit()
    with pytest.raises(b.Pause):
        writer.post(url, json={"model":"test"})
    with pytest.raises(b.Pause):
        b.configure(True)
    with pytest.raises(b.Pause):
        b.local_address("http://8.8.8.8")
    b.configure(False)
    assert b.once() == 60


def test_idle_control(archive):
    c = archive.test_client()
    assert c.get("/settings/idle-bios").json["enabled"]
    assert c.post("/settings/idle-bios",json={"enabled":False}).status_code == 403
    assert not c.post("/settings/idle-bios",headers={"X-Archive":"settings"},json={"enabled":False}).json["enabled"]


def test_writer(archive,monkeypatch):
    monkeypatch.setattr(b.LocalWriter,"available",lambda self: True)
    monkeypatch.setattr(b,"candidate",lambda first: (first, 1, "Example"))
    monkeypatch.setattr(bio_writer,"player_notebook",lambda *a,**k:dict(seasons=[1],game_date=None))
    monkeypatch.setattr(story_writer.story_notebooks,"club_notebook",lambda *a:dict(seasons=[1]))
    answers=[]
    def send(self,url,**kwargs):
        assert url == "http://127.0.0.1:8000/v1/chat/completions"
        assert kwargs["allow_redirects"] is False
        assert kwargs["json"]["model"] == "test"
        answers.append(url)
        content='{"summary":"A strong side.","profile":"A good player.","history":"A famous club."}'
        return SimpleNamespace(status_code=200,json=lambda:dict(choices=[dict(message=dict(content=content))]))
    monkeypatch.setattr(b.requests.Session,"post",send)
    assert b.once() == 15
    assert b.once() == 15
    assert b.status()["counts"] == {"player":1,"club":1,"next":"player"}
    assert len(answers)==2
    bio = db.session.get(PersonBio,1)
    bio.profile="Curator"
    db.session.commit()
    b.once()
    assert db.session.get(PersonBio,1).profile=="Curator"
    assert b.status()["counts"]["player"] == 1


def test_only_established_first_team_players():
    import sqlite3
    with sqlite3.connect(":memory:") as con:
        con.executescript("""
        create table people(fm_uid,name,status,reputation_current,reputation_world);
        create table teams(fm_uid,club_uid,name,age_limit,reputation);
        create table player_seasons(person_uid,team_uid,starts,kind,league_uid);
        insert into teams values(1,1,'A',null,7000),(2,1,'B',null,6500);
        insert into people values (1,'Eligible','player',6500,4500),
          (2,'Low profile','player',6499,4600),(3,'Reserves','player',7500,6000),
          (4,'Local','player',7500,4400),(5,'Newcomer','player',7000,4600);
        insert into player_seasons values (1,1,16,1,99),(1,1,14,1,99),
          (2,1,100,1,99),(3,2,100,1,99),(4,1,100,1,99),(5,1,29,1,99);
        """)
        assert con.execute(b.QUERIES["player"]).fetchall() == [(1,"Eligible")]
        assert con.execute(b.QUERIES["club"]).fetchall() == [(1,"A")]


def test_follow_current_model_and_resume(archive, monkeypatch):
    b.ai._put(b.SETTING, '{"model":"omlx:previous","url":"http://localhost:9000"}')
    db.session.commit()
    assert b.preference()["model"] == "omlx:test"
    old = b.LocalWriter(b.preference())
    b.ai._put("deepseek_model", "deepseek-chat")
    db.session.commit()
    assert b.status()["enabled"] and not b.status()["available"]
    with pytest.raises(b.Pause):
        b.once()
    b.ai._put("deepseek_model", "omlx:replacement")
    db.session.commit()
    assert b.status()["model"] == "omlx:replacement"
    with pytest.raises(b.Pause):
        old.post(old.chosen["url"] + old.endpoint, json={"model":"test"})
    seen = []
    monkeypatch.setattr(b.LocalWriter, "available", lambda self: seen.append(self.model) or True)
    monkeypatch.setattr(b, "candidate", lambda first: ("player", 2, "Example"))
    monkeypatch.setattr(bio_writer, "write_bio", lambda uid, background: seen.append(background.model))
    b.set_timing(2, 45)
    assert b.once() == 45
    assert seen == ["omlx:replacement"] * 2


def test_timing(archive, monkeypatch):
    client = archive.test_client()
    def pace(minutes, seconds):
        return client.post("/settings/idle-bios", headers={"X-Archive": "settings"},
                           json={"idle_minutes": minutes, "pause_seconds": seconds})
    assert pace(5, 60).json["enabled"]
    for bad in [(0, 60), (True, 1), (2, 0), (3, 5.2), (121, 30), (1, 3601)]:
        assert pace(*bad).status_code == 400
    b.configure(False)
    b.configure(True)
    assert b.timing() == {"idle_minutes": 5, "pause_seconds": 60}
    monkeypatch.setattr(b, "idle_seconds", lambda: 299)
    with pytest.raises(b.Pause) as result:
        b.once()
    assert result.value.retry_after == 1


def test_manual_mode_bypasses_only_inactivity(archive, monkeypatch):
    client = archive.test_client()

    def change(mode):
        return client.post("/settings/idle-bios", headers={"X-Archive": "settings"}, json={"mode": mode})

    monkeypatch.setattr(b, "idle_seconds", lambda: 0)
    b.configure(False)
    assert change("manual").json["mode"] == "manual"
    chosen = b.preference()
    b.check(chosen)
    assert client.get("/settings/idle-bios").json["mode"] == "manual"
    with monkeypatch.context() as m:
        m.setattr(b.save_jobs, "busy", lambda app: True)
        with pytest.raises(b.Pause, match="archive job"):
            b.check(chosen)
    assert change("idle").json["mode"] == "idle"
    with pytest.raises(b.Pause, match="idle"):
        b.check(chosen)
    assert change("off").json["enabled"] is False
    assert change("invalid").status_code == 400
    b.ai._put("deepseek_model", "deepseek-chat")
    db.session.commit()
    assert change("manual").status_code == 400
    assert not b.enabled()
