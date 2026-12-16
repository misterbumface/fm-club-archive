import json
from datetime import date
from types import SimpleNamespace

from app import create_app
from app.extensions import db
from app.models.world import WorldFixture, WorldGoal, WorldTeam
from app.public import create_public_app
from app.services import replay_requests as rr


def test_replay_request(tmp_path, monkeypatch):
    app = create_app("testing")
    app.config["HIGHLIGHTS_DIR"] = tmp_path / "reels"
    calls = []
    monkeypatch.setattr(rr.highlights, "pipeline", lambda *args: calls.append(args) or True)
    monkeypatch.setattr(rr.replay, "tool_dir", lambda: tmp_path)
    monkeypatch.setattr(rr.replay, "read_archive_settings", lambda _: SimpleNamespace(save_file="Game.fm"))
    (tmp_path / "sync-replays").touch()
    index = tmp_path / "capture/careers" / rr.replay.career_slug() / "index.jsonl"
    index.parent.mkdir(parents=True)
    sha = "a"*64
    day = date(2064, 11, 26)
    index.write_text(json.dumps(dict(date=str(day), home=111, away=222, has_body=True, sha256=sha, captured=str(day))))
    url = "/matches/99/generate-3d"
    with app.app_context():
        db.create_all()
        db.session.add_all([WorldTeam(fm_uid=uid, name=str(uid), as_of=day) for uid in (111, 222)])
        db.session.flush()
        db.session.add(WorldFixture(id=99, date=day, home_uid=111, away_uid=222, stage=1,
                                    home_goals=1, away_goals=0, as_of=day))
        db.session.flush()
        db.session.add(WorldGoal(fixture_id=99, seq=0, minute=13, added_time=0, side=0, kind=0, scorer_uid=7))
        db.session.commit()
        client = app.test_client()
        assert client.get(url).status_code == 404
        body = tmp_path / "capture/entries" / (sha + ".bin")
        body.parent.mkdir()
        body.touch()
        assert client.get(url).json == {"state": "available"}
        assert client.post(url).status_code == 403
        assert client.post(url, json={}, headers={"Sec-Fetch-Site":"cross-site"}).status_code == 403
        assert not calls
        for _ in range(2):
            assert client.post(url, json={}).status_code == 202
        assert calls == [("on_demand", ["match:2064-11-26:111:222", "99", sha])]
        assert client.get(url).json == {"state":"working"}
        (tmp_path / "reels/requests" / f"99-{sha}.json").write_text('{"state":"offline"}')
        assert client.get(url).json == {"state":"offline"}
        assert client.post(url, json={}).status_code == 202
        assert len(calls) == 2
    assert create_public_app("testing").test_client().post(url, json={}).status_code in (404,405)


def test_background_controls(tmp_path, monkeypatch):
    from app.services import replay_batch as batch
    import fcntl
    from collections import deque
    app = create_app("testing")
    app.config["HIGHLIGHTS_DIR"] = tmp_path / "reels"
    monkeypatch.setattr(rr.replay, "tool_dir", lambda: tmp_path)
    (tmp_path / "sync-replays").touch()
    url = "/settings/background-3d"
    client = app.test_client()
    headers = {"X-Archive": "settings"}
    assert not client.get(url).json["enabled"]
    assert client.post(url, json={"enabled": True}).status_code == 403
    assert client.post(url, json={"enabled": True}, headers=headers).json["enabled"]
    assert app.test_client().get(url).json["enabled"]
    with app.app_context():
        job = {"sha":"aa"}
        monkeypatch.setattr(rr, "candidate", lambda fid: job)
        path = tmp_path / "result"
        queue = deque([(99, job, path)])
        calls = []
        def request(fid, start, *, background):
            assert background
            calls.append(fid)
            path.write_text(json.dumps({"state": "offline" if len(calls)==1 else "ready"}))
            return {"state":"working"}
        monkeypatch.setattr(rr, "request_reel", request)
        monkeypatch.setattr(batch, "time", SimpleNamespace(time=__import__("time").time, sleep=lambda _:None))
        (tmp_path / "exchange").mkdir()
        with (tmp_path / "exchange/live.lock").open("a") as live:
            fcntl.flock(live, fcntl.LOCK_EX)
            batch.step(queue)
            assert not calls and queue
        for name in ("press", "manual"):
            with (tmp_path / f"exchange/{name}.lock").open("a") as gate:
                fcntl.flock(gate, fcntl.LOCK_SH)
                batch.step(queue)
                assert not calls and queue
        batch.step(queue)
        assert calls == [99] and queue
        batch.step(queue)
        assert not queue
        assert not client.post(url,json={"enabled":False},headers=headers).json["enabled"]
        batch.step(deque([(99,job,path)]))
        assert calls == [99,99]
    assert create_public_app("testing").test_client().get(url).status_code == 404
