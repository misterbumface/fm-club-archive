"""Replays are optional and available on verified matches and selected published stories."""
import hashlib
import json
from datetime import date

import pytest

from app import create_app
from app.extensions import db
from app.models.world import WorldFixture, WorldGoal, WorldTeam
from app.models.world_soccer_article import WorldSoccerArticle
from app.models.world_soccer_entity_link import WorldSoccerEntityLink
from app.models.world_soccer_issue import WorldSoccerIssue
from app.public import create_public_app
from app.services.story_highlights import story_highlights


@pytest.mark.parametrize("factory", [create_public_app, create_app])
def test_highlight_access(factory, tmp_path):
    app = factory("testing")
    app.config.update(HIGHLIGHTS_DIR=tmp_path, PUBLIC_TICKER=False)
    ref = "match:2064-11-05:111:222"
    data = b"<html>replay</html>"
    key = hashlib.sha256(data).hexdigest()
    index = {ref: dict(key=key, teams=["Home", "Away"], score="0-1", goals=[[1, "45+2′"]])}
    day = date(2064, 11, 5)
    with app.test_request_context():
        db.create_all()
        db.session.add_all([WorldTeam(fm_uid=uid, name=str(uid), as_of=day) for uid in (111, 222)])
        db.session.flush()
        issue = WorldSoccerIssue(publication_date=day, knowledge_cutoff=day, status="published", edition_name="Daily")
        article = WorldSoccerArticle(issue=issue, headline="Away win", section="Results", body="A late goal.",
                                     byline="Desk", prominence="lead", article_type="report", sort_order=0)
        article.entity_links.append(WorldSoccerEntityLink(entity_type="match", entity_id=77, world_ref=ref))
        goal = WorldGoal(fixture_id=99, seq=0, minute=45, added_time=2, side=1, kind=0)
        db.session.add_all([article, WorldFixture(id=99, date=day, home_uid=111, away_uid=222, stage=1,
                                                home_goals=0, away_goals=1, as_of=day), goal])
        db.session.commit()
        path = f"/story/{article.id}/highlights/{key}"
        client = app.test_client()
        assert client.get(path).status_code == 404
        (tmp_path / "index.json").write_text(json.dumps(index))
        player = tmp_path / (key + ".html")
        player.write_bytes(data)
        # Each HTTP request gets its own catalog, even across a rebuild.
        from flask import g
        g.pop("story_reels", None)
        assert story_highlights(article) == [dict(key=key, title="Home v Away", count=1, poster=False)]
        match_path = f"/matches/99/highlights/{key}"
        assert client.get(match_path).data.startswith(data)
        assert client.get(f"/matches/100/highlights/{key}").status_code == 404
        assert client.get("/matches/99/highlights/" + "f"*64).status_code == 404
        from app.services.story_highlights import editorial_choices
        from types import SimpleNamespace
        assert ref in editorial_choices([SimpleNamespace(kind="report", refs=[ref])])
        assert not editorial_choices([SimpleNamespace(kind="club_preview", refs=[ref])])
        for pick in [None, "match:2064-11-05:222:111"]:
            article.lead = {"replay_ref": pick}
            db.session.commit()
            assert client.get(path).status_code == 404
            assert client.get(match_path).status_code == 200
        article.lead = {"replay_ref": ref}
        db.session.commit()
        response = client.get(path)
        assert response.data == data
        assert "sandbox allow-scripts" in response.headers["Content-Security-Policy"]
        assert client.get(path[:-1] + "z").status_code == 404
        goal.added_time = 1
        db.session.commit()
        assert client.get(path).status_code == 404
        assert client.get(match_path).status_code == 404
        goal.added_time = 2
        article.section = "Coming up"
        db.session.commit()
        assert client.get(path).status_code == 404
        article.section = "Results"
        issue.status = "draft"
        db.session.commit()
        assert client.get(path).status_code == 404
        issue.status = "published"
        db.session.commit()
        player.write_bytes(b"changed")
        assert client.get(path).status_code == 404
        assert client.get(match_path).status_code == 404
        player.unlink()
        assert not story_highlights(article)


def test_private_refresh(tmp_path, monkeypatch):
    from app.services import story_highlights as service
    from types import SimpleNamespace

    launched = []
    app = create_app("testing")
    world = tmp_path / "world.db"
    world.touch()
    monkeypatch.setattr(service, "db", SimpleNamespace(engines={service.BIND: SimpleNamespace(url=SimpleNamespace(database=str(world)))}))
    monkeypatch.setattr(service.match_replays, "tool_dir", lambda: tmp_path)
    monkeypatch.setattr(service.match_replays, "career_slug", lambda: "test")
    monkeypatch.setattr(service.subprocess, "Popen", lambda command, **kw: launched.append(command))
    with app.app_context():
        service.prepare()
        assert not launched
        launcher = tmp_path / "build-highlights"
        launcher.touch()
        service.prepare()
        assert launched == [[str(launcher), "test", str(world), str(tmp_path / "news-reels/test")]]


def test_delivery_is_specific_to_goal_and_passer(tmp_path, monkeypatch):
    from app.services import match_replays as replay
    from sqlalchemy import create_engine

    monkeypatch.setattr(replay, "tool_dir", lambda: tmp_path)
    monkeypatch.setattr(replay, "career_slug", lambda: "test")
    (tmp_path / "editorial").mkdir()
    ref = "match:2064-11-26:1:2"
    note = dict(match=ref, score=[1, 0], passer=3, scorer=4, minute=30, added=0, delivery="lofted volley")
    (tmp_path / "editorial/test.json").write_text(json.dumps([note]))
    with create_engine("sqlite://").connect() as conn:
        conn.exec_driver_sql("create table fixtures as select 1 id,'2064-11-26' date,1 home_uid,2 away_uid,1 home_goals,0 away_goals")
        conn.exec_driver_sql("create table teams as select 1 fm_uid,'A' name union all select 2,'B'")
        conn.exec_driver_sql("create table people as select 3 fm_uid,'Passer' name union all select 4,'Scorer'")
        conn.exec_driver_sql("create table goals as select 1 fixture_id,0 side,30 minute,0 added_time,4 scorer_uid,null assist_uid,0 kind")
        conn.exec_driver_sql("create table match_players as select 1 fixture_id,0 side,3 person_uid,1 assists,1 played,0 minute_on,73 minute_off")
        assert replay.eyewitness_details(conn, [ref])[0]["passer"] == "Passer"
        assert replay.eyewitness_details(conn, [], ["2064-11-26: A 1-0 B, A won"])[0]["delivery"] == "lofted volley"
        assert not replay.eyewitness_details(conn, [], ["2064-11-26: A 2-0 B, A won"])
        assert not replay.eyewitness_details(conn, ["match:2064-11-26:2:1"])
        conn.exec_driver_sql("update goals set assist_uid=5")
        assert not replay.eyewitness_details(conn, [ref])
        conn.exec_driver_sql("update goals set assist_uid=null,minute=74")
        assert not replay.eyewitness_details(conn, [ref])


def test_sync_and_press_use_configured_career_and_compatible_reader(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from app.services import story_highlights as s

    archive = SimpleNamespace(save_file="Named save.fm")
    world = tmp_path / "world.sqlite3"
    world.touch()
    (tmp_path / "sync-replays").touch()
    calls = []
    monkeypatch.setattr(s.match_replays, "tool_dir", lambda: tmp_path)
    monkeypatch.setattr(s.match_replays, "career", lambda: "My career")
    monkeypatch.setattr(s.match_replays, "_world_db", lambda: str(world))
    monkeypatch.setattr(s.match_replays, "read_archive_settings", lambda _: archive)
    monkeypatch.setattr(s.subprocess, "Popen", lambda command, **kw: calls.append(("background", command)))
    monkeypatch.setattr(s.subprocess, "run", lambda command, **kw: calls.append(("wait", command)))
    with create_app("testing").app_context():
        assert s.pipeline("capture")
        assert s.pipeline("before_press")
        s.prepare(["match:2064-11-26:111:222"])
        assert [(when, cmd[1]) for when, cmd in calls] == [
            ("background", "capture"), ("wait", "capture"), ("background", "track")]
        assert calls[-1][1][2:] == ["My career", str(world), "Named save", str(tmp_path / "news-reels/My-career"),
                                     "match:2064-11-26:111:222"]
        archive.save_file = None
        assert not s.pipeline("capture")
        assert len(calls) == 3


def test_reel_static_export_preserves_poster_path():
    from app.services.site_publish import target_path
    player = "/story/21/highlights/" + "a" * 64
    assert target_path(player + "/poster.jpg") == player[1:] + "/poster.jpg"
    assert target_path(player) == player[1:] + "/index.html"
