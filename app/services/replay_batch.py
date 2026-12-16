"""Private desktop queue. Only the open archive schedules new jobs."""
import fcntl
import json
import shutil
import threading
import time
from collections import deque

from sqlalchemy import bindparam, text

from app.services import replay_requests as rr

wake = threading.Event()
progress = {}


def switch():
    return rr.highlights._folder() / ".background-3d"


def configure(enabled):
    path = switch()
    if enabled:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    else:
        path.unlink(missing_ok=True)
    wake.set()


def status():
    enabled = switch().is_file()
    message = progress.get("message", "Checking archive…")
    if not enabled:
        message = "Finishing current match" if progress.get("busy") else "Off"
    return dict(enabled=enabled, message=message, remaining=progress.get("remaining"),
                deferred=progress.get("deferred", 0))


def scan():
    lab = rr.replay.tool_dir()
    index = lab / "capture" / "careers" / rr.replay.career_slug() / "index.jsonl"
    if not index.exists():
        return deque(), 0
    sources = rr._sources(index, index.stat().st_mtime_ns)
    catalog = rr.highlights._catalog()
    queue = deque()
    deferred = 0
    # Match on date and ordered teams. Fixture IDs can change after a save import.
    days = sorted({d for d, _, _ in sources if isinstance(d, str)})
    with rr.db.engines[rr.BIND].connect() as conn:
        rows = []
        for i in range(0, len(days), 400):
            rows.extend(conn.execute(text("""
                select id,date,home_uid,away_uid from fixtures
                where date in :days and home_goals + away_goals between 1 and 32
                and home_goals_after_extra_time is null
            """).bindparams(bindparam("days", expanding=True)), {"days": days[i:i+400]}))
    for fid, day, home, away in sorted(rows, key=lambda row: row[1], reverse=True):
        if (day, home, away) not in sources:
            continue
        if f"match:{day}:{home}:{away}" in catalog and rr.highlights.match_reel(fid):
            continue
        if not (job := rr.candidate(fid)):
            continue
        path = rr.highlights._folder() / "requests" / f"{fid}-{job['sha']}.json"
        try:
            if time.time() - path.stat().st_mtime < 86400 and json.loads(path.read_bytes()).get("state") == "failed":
                deferred += 1
                continue
        except (OSError, ValueError):
            pass
        queue.append((fid, job, path))
    return queue, deferred


def step(queue):
    folder = switch().parent
    if shutil.disk_usage(folder).free < 10 * 1024**3:
        progress.update(message="Paused · less than 10 GB free")
        return 60
    fid, job, path = queue[0]
    exchange = rr.replay.tool_dir() / "exchange"
    exchange.mkdir(exist_ok=True)
    for name, label in (("live", "live watcher"), ("press", "newspaper research"), ("manual", "manual replay")):
        with (exchange / (name + ".lock")).open("a") as gate:
            mode = fcntl.LOCK_SH if name == "live" else fcntl.LOCK_EX
            try:
                fcntl.flock(gate, mode | fcntl.LOCK_NB)
            except BlockingIOError:
                progress.update(message=f"Waiting for {label}")
                return 3
    if not switch().is_file():
        return 1
    if job != rr.candidate(fid):
        queue.popleft()
        return 1
    progress.update(message=f"Preparing match {fid}", busy=True)
    try:
        state = rr.request_reel(fid, start=True, background=True)["state"]
        if state == "working":
            while True:
                time.sleep(2)
                state = json.loads(path.read_bytes())["state"]
                if state != "working" or time.time() - path.stat().st_mtime > 1800:
                    break
    finally:
        progress.update(busy=False)
    if state == "offline":
        progress.update(message="Waiting for FM to be idle with this career open")
        return 60
    queue.popleft()
    if state != "ready":
        progress["deferred"] += 1
    progress.update(remaining=len(queue), message="Continuing" if queue else "Checking archive…")
    return 3


def run(app):
    queue = deque()
    refresh = 0
    while True:
        wake.clear()
        delay = 60
        try:
            with app.app_context():
                if rr.replay.tool_dir() and switch().is_file():
                    with switch().with_suffix(".worker.lock").open("a") as lock:
                        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        if time.monotonic() >= refresh:
                            queue, deferred = scan()
                            progress.update(remaining=len(queue), deferred=deferred)
                            refresh = time.monotonic() + 300
                        if queue:
                            delay = step(queue)
                        else:
                            progress.update(message="No pending matches · checking for new captures")
                            refresh = 0
                else:
                    refresh = 0
                    progress.clear()
        except BlockingIOError:
            progress.update(message="Another archive window is processing replays")
        except Exception:
            app.logger.exception("Background 3D replay paused")
            progress.update(message="Paused · retrying in a minute")
            refresh = 0
        wake.wait(delay)

