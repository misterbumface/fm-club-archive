"""Private background commentary. Public requests only read saved results."""
import json
import logging
import subprocess
import threading
import uuid
from datetime import date, timedelta
from pathlib import Path

from flask import current_app
from sqlalchemy import text

from app.extensions import db
from app.services import match_replays as replay

log = logging.getLogger(__name__)
_lock = threading.Lock()
_again = threading.Event()


def candidates(tool, fixture_id=None):
    index = tool / "capture" / "careers" / replay.career_slug() / "index.jsonl"
    if not index.is_file():
        return []
    bodies = {}
    with index.open() as stream:
        for line in stream:
            try:
                entry = json.loads(line)
                if entry.get("has_body") and entry.get("date") and entry.get("home") and entry.get("away"):
                    bodies[entry["date"], entry["home"], entry["away"]] = entry["sha256"]
            except (ValueError, KeyError):
                continue  # a capture may still be appending its last record
    if not bodies:
        return []
    wanted = []
    with db.engines[replay.world_models.BIND].connect() as conn:
        for f in conn.execute(text("""
            select f.id, f.date, f.home_uid, f.away_uid, r.status, r.entry_sha256,
                   c.fixture_id as log_id, s.fixture_id as sheet_id, t.fixture_id as team_id
            from fixtures f left join match_replays r on r.fixture_id=f.id
            left join match_commentary c on c.fixture_id=f.id
            left join match_replay_starters s on s.fixture_id=f.id and s.entry_sha256=r.entry_sha256
            left join match_teams t on t.fixture_id=f.id and t.side=0
            where (:fid is null or f.id=:fid) and f.date between :first and :last and f.home_goals is not null and f.away_goals is not null
            order by f.date desc, f.id desc
        """), {"fid": fixture_id, "first": min(bodies)[0], "last": max(bodies)[0]}).mappings():
            sha = bodies.get((f.date, f.home_uid, f.away_uid))
            if not sha or (f.status == "rejected" and f.entry_sha256 == sha):
                continue
            if f.status == "accepted" and f.log_id and (f.sheet_id or f.team_id):
                continue
            wanted.append(dict(fixture=f.id, date=f.date, home_uid=f.home_uid, away_uid=f.away_uid, sha=sha))
    return wanted


def prepare_report(fixture_id):
    """Try one captured game, including dates outside the daily worker's window."""
    try:
        tool = replay.tool_dir()
        if not tool or not (tool / "text-replay").is_file():
            return
        replay.ensure_tables()
        with db.engines[replay.world_models.BIND].connect() as conn:
            if replay.known_status(conn, fixture_id) == "accepted":
                return
        save = replay.read_archive_settings(replay.ARCHIVE_DIR).save_file
        if save:
            for job in candidates(tool, fixture_id):
                collect(tool, job, Path(save).stem, timeout=30)
    except Exception:
        log.exception("Replay unavailable for report %s, using archived evidence", fixture_id)


def collect(tool, job, save, timeout=1000):
    request = dict(job, request_id=str(uuid.uuid4()), career=replay.career(), world_db=replay._world_db(), save=save)
    result = subprocess.run([str(tool / "text-replay")], input=json.dumps(request), text=True, capture_output=True,
                            timeout=timeout, check=True)
    answer = json.loads(result.stdout)
    if any(answer.get(k) != request[k] for k in ("request_id", "career", "fixture", "date", "home_uid", "away_uid")):
        return "mismatch"
    if answer.get("status") != "accepted":
        log.info("Text replay %s deferred: %s", job["fixture"], answer.get("reason"))
        return answer.get("status")
    if answer.get("entry_sha256") != job["sha"]:
        return "mismatch"
    commentary = answer.get("commentary") or {}
    if (commentary.get("checks") or not commentary.get("entries") or commentary.get("fixture_id") != job["fixture"]
            or commentary.get("format") != replay.COMMENTARY_FORMAT):
        log.warning("No checked text for %s: %s", job["fixture"], answer.get("commentary_error"))
        return "unchecked"
    with db.engines[replay.world_models.BIND].connect() as conn:
        score = conn.execute(text("select coalesce(home_goals_after_extra_time, home_goals), "
                                  "coalesce(away_goals_after_extra_time, away_goals) from fixtures where id=:fid"),
                             {"fid": job["fixture"]}).first()
        if score is None or list(score) != commentary.get("score"):
            return "mismatch"
    return replay.keep_answer(answer)


def refresh(tool, save):
    replay.ensure_tables()
    jobs = candidates(tool)
    if not jobs:
        return
    # A new installation starts with a week, then resumes outstanding jobs on each sync.
    marker = tool / "exchange" / (replay.career_slug() + ".text-start")
    if not marker.exists():
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text(str(date.fromisoformat(jobs[0]["date"]) - timedelta(days=6)))
    since = marker.read_text().strip()
    for job in jobs:
        if job["date"] < since and not (tool / "exchange" / "results" /
                                       f"{replay.career_slug()}__{job['fixture']}.json").exists():
            continue
        try:
            if collect(tool, job, save) == "unavailable":
                break  # FM busy or closed. Resume on the next sync.
        except (ValueError, OSError, subprocess.SubprocessError):
            log.exception("Text replay %s failed", job["fixture"])


def schedule(capture=None):
    """An optional background job must never fail a completed import."""
    try:
        _schedule(capture)
    except Exception:
        log.exception("Could not start background commentary")


def _schedule(capture=None):
    """Run after capture without holding up imports, the press or the public site."""
    app = current_app._get_current_object()
    tool = replay.tool_dir()
    if not tool or (not capture and not (tool / "text-replay").is_file()):
        return
    save = replay.read_archive_settings(replay.ARCHIVE_DIR).save_file
    if not save:
        return

    def work():
        try:
            if capture:
                capture.wait(timeout=300)
                try:
                    with app.app_context():
                        from app.services.captured_roles import refresh_captured_roles
                        index = tool / "capture" / "careers" / replay.career_slug() / "index.jsonl"
                        refresh_captured_roles(db.engines["world"], index)
                except Exception:
                    log.exception("Could not refresh recorded roles")
                if not (tool / "text-replay").is_file():
                    return
            _again.set()
            with _lock, app.app_context():
                while _again.is_set():
                    _again.clear()
                    refresh(tool, Path(save).stem)
        except Exception:
            log.exception("Background commentary paused")

    threading.Thread(target=work, daemon=True, name="match commentary").start()
