"""Private archive requests. Only an explicit POST starts a local extraction."""
import json
import re
import threading
import time
from functools import lru_cache

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.extensions import db
from app.models.world import BIND
from app.services import match_replays as replay, story_highlights as highlights

_guard = threading.Lock()


@lru_cache(maxsize=3)
def _sources(index, version):
    sources = {}
    with index.open() as stream:
        for line in stream:
            try:
                entry = json.loads(line)
                if entry["has_body"]:
                    key = (entry["date"], int(entry["home"]), int(entry["away"]))
                    if key not in sources or entry["captured"] > sources[key]["captured"]:
                        sources[key] = entry
            except (KeyError, ValueError, TypeError):
                continue
    return sources


def candidate(fid):
    try:
        lab = replay.tool_dir()
        if not lab or not (lab / "sync-replays").is_file():
            return
        if not replay.read_archive_settings(replay.ARCHIVE_DIR).save_file:
            return
        slug = replay.career_slug()
        index = lab / "capture" / "careers" / slug / "index.jsonl"
        with db.engines[BIND].connect() as conn:
            row = conn.execute(text("""
                select date,home_uid,away_uid,home_goals,away_goals from fixtures
                where id=:fid and home_goals + away_goals between 1 and 32
                and home_goals_after_extra_time is null
            """), dict(fid=fid)).first()
            if not row:
                return
            day, home, away, x, y = row
            item = _sources(index, index.stat().st_mtime_ns).get((day, home, away))
            if not item:
                return
            sha = item["sha256"]
            if not re.fullmatch(r"[a-f0-9]{64}", sha):
                return
            body = lab / "capture" / "entries" / (sha + ".bin")
            if not body.is_file():
                return
            goals = conn.execute(text("""
                select side,minute,added_time,scorer_uid from goals where fixture_id=:fid
                and kind in (0,1,2) order by seq
            """), dict(fid=fid)).all()
            if len(goals) != x+y or any(not g[3] for g in goals):
                return
        answer = lab / "exchange/results" / f"{slug}__{fid}.json"
        if answer.exists():
            r = json.loads(answer.read_bytes())
            if r.get("entry_sha256") == sha and r.get("status") == "rejected":
                return
            if r.get("entry_sha256") == sha and r.get("status") == "accepted":
                if (r["career"], r["fixture"], r["date"], r["home_uid"], r["away_uid"], r["replay_score"]) != (
                        replay.career(), fid, day, home, away, f"{x}-{y}"):
                    return
                doc = json.loads((lab / "out" / slug / f"{fid}.json").read_bytes())
                shots = [s for s in doc["shots"] if s["outcome"] == "goal"]
                if (doc["check"]["status"] != "accepted" or doc["source"]["store_entry_sha256"] != sha
                        or goals != [(s["side"], s["minute"], s["added"], s["uid"]) for s in shots]
                        or any(s["tick"] <= 100 or s["tick"]+20 > doc["replay"]["clock_ticks"] for s in shots)):
                    return
        return dict(sha=sha, ref=f"match:{day}:{home}:{away}")
    except (OSError, KeyError, TypeError, ValueError, SQLAlchemyError):
        return


def request_reel(fid, start=False, *, background=False):
    if reel := highlights.match_reel(fid):
        return dict(state="ready", key=reel["key"])
    job = candidate(fid)
    if not job:
        return dict(state="unavailable")
    path = highlights._folder() / "requests" / f"{fid}-{job['sha']}.json"
    with _guard:
        state = "available"
        if path.exists():
            try:
                state = json.loads(path.read_bytes())["state"]
                if state == "ready" or (state == "working" and time.time()-path.stat().st_mtime > 1800):
                    state = "failed"
            except (OSError, ValueError, KeyError):
                state = "failed"
        if start and state != "working":
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps(dict(state="working")))
                mode = "background" if background else "on_demand"
                if not highlights.pipeline(mode, [job["ref"], str(fid), job["sha"]]):
                    path.unlink(missing_ok=True)
                    return dict(state="failed")
                state = "working"
            except OSError:
                return dict(state="failed")
    return dict(state=state)
