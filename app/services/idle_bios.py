"""Private desktop biography and newspaper research writer. Follow the current local Archive texts selection."""
import ipaddress
import json
import re
import socket
import subprocess
import threading
import time
from urllib.parse import urlsplit

import requests
from flask import current_app
from sqlalchemy import text

from app.extensions import db
from app.models.person_bio import PersonBio
from app.models.world import BIND
from app.models.world_story import ClubText
from app.services import ai_settings as ai, save_jobs

SETTING = "idle_biographies"
COUNTS = "idle_biographies_counts"
background_lock = threading.Lock()
wake = threading.Event()
message = ""
deferred = {}
TIMING = "idle_biographies_timing"
ERROR_RETRY = 180


class Pause(Exception):
    def __init__(self, reason, retry_after=30):
        super().__init__(reason)
        self.retry_after = retry_after


def idle_seconds():
    try:
        data = subprocess.check_output(
            ["/usr/sbin/ioreg", "-r", "-c", "IOHIDSystem", "-d", "1"], timeout=4)
        match = re.search(rb'"HIDIdleTime"\s*=\s*(\d+)', data)
        return int(match[1]) / 1e9 if match else 0
    except (OSError, subprocess.SubprocessError):
        return 0


def selected():
    model = ai.get_deepseek_model()
    provider = ai.ai_model_provider(model)
    if provider not in ai.LOCAL_PROVIDERS or "cloud" in model.lower():
        return None
    url = ai.OLLAMA_URL if provider == "ollama" else ai.server_url(provider)
    return dict(model=model, url=url.rstrip("/"))


def local_address(url):
    parsed = urlsplit(url)
    if parsed.scheme != "http" or parsed.username or parsed.password or parsed.path or parsed.query or parsed.fragment or not parsed.hostname:
        raise Pause("Use a local HTTP server on this Mac or your private network.")
    addresses = socket.getaddrinfo(parsed.hostname, parsed.port or 80, type=socket.SOCK_STREAM)
    for result in addresses:
        ip = ipaddress.ip_address(result[4][0])
        if ip.is_loopback or any(ip in ipaddress.ip_network(net) for net in
                                 ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "fc00::/7")):
            host = f"[{ip}]" if ip.version == 6 else str(ip)
            return f"http://{host}:{parsed.port or 80}"
    raise Pause("Only loopback and private network addresses are allowed.")


def mode():
    # Earlier versions stored a snapshot of the model and URL when enabled.
    saved = json.loads(ai._setting(SETTING, "null"))
    if saved == "manual":
        return "manual"
    if saved is True or (isinstance(saved, dict) and saved.get("model")):
        return "idle"
    return "off"


def enabled():
    return mode() != "off"


def preference():
    return selected() if enabled() else None


def timing():
    return json.loads(ai._setting(TIMING, '{"idle_minutes":3,"pause_seconds":15}'))


def set_timing(minutes, seconds):
    if type(minutes) is not int or not 1 <= minutes <= 120:
        raise Pause("Choose 1 to 120 whole minutes of inactivity.")
    if type(seconds) is not int or not 1 <= seconds <= 3600:
        raise Pause("Choose 1 to 3600 whole seconds between profiles.")
    ai._put(TIMING, json.dumps(dict(idle_minutes=minutes, pause_seconds=seconds)))
    db.session.commit()
    settings_changed()


def settings_changed():
    global message
    message = ""
    wake.set()


def waiting(minutes):
    return f"Waiting for {minutes} idle minute" + ("s" if minutes != 1 else "")


def configure(enabled, *, manual=False):
    chosen = selected() if enabled else None
    if enabled:
        if not chosen:
            raise Pause("Select a local Archive texts model first.")
        local_address(chosen["url"])
    ai._put(SETTING, json.dumps("manual" if enabled and manual else enabled))
    db.session.commit()
    settings_changed()


def status():
    state, active, pace = mode(), selected(), timing()
    on = state != "off"
    label = message or ("Ready to write" if state == "manual" else waiting(pace["idle_minutes"]))
    if not on:
        label = "Off"
    elif not active:
        label = "Paused · choose a local Archive texts model to resume"
    return dict(mode=state, enabled=on, available=bool(active), model=(active or {}).get("model"),
                message=label, counts=json.loads(ai._setting(COUNTS, "{}")), **pace)


def check(chosen):
    db.session.remove()
    if preference() != chosen:
        raise Pause("Checking the current local model", 1)
    minutes = timing()["idle_minutes"]
    remaining = 0 if mode() == "manual" else minutes * 60 - idle_seconds()
    if remaining > 0:
        raise Pause(waiting(minutes), min(30, remaining))
    if save_jobs.busy(current_app._get_current_object()):
        raise Pause("Waiting for an archive job to finish")
    if not current_app.testing:
        from app.services import match_replays
        import fcntl
        lab = match_replays.tool_dir()
        if lab:
            for gate, lock_mode in (("live", fcntl.LOCK_SH), ("press", fcntl.LOCK_EX)):
                path = lab / "exchange" / (gate + ".lock")
                if path.exists():
                    with path.open("rb") as handle:
                        try:
                            fcntl.flock(handle, lock_mode | fcntl.LOCK_NB)
                        except BlockingIOError:
                            raise Pause("Waiting for live coverage or the newspaper", 15) from None
    db.session.remove()


class LocalWriter:
    def __init__(self, chosen):
        self.chosen = chosen
        self.model = chosen["model"]
        self.name = self.model.split(":", 1)[1]
        self.ollama = self.model.startswith(ai.OLLAMA_PREFIX)
        self.endpoint = "/api/chat" if self.ollama else "/v1/chat/completions"
        self.base = local_address(chosen["url"])
        self.session = requests.Session()
        self.session.trust_env = False

    def available(self):
        path = "/api/tags" if self.ollama else "/v1/models"
        res = self.session.get(self.base + path, timeout=4, allow_redirects=False)
        if res.status_code != 200:
            return False
        key, field = ("models", "name") if self.ollama else ("data", "id")
        return any(row.get(field) == self.name and not row.get("remote_host") and not row.get("remote_model")
                   for row in res.json().get(key, []))

    def post(self, url, *, json, **kwargs):
        check(self.chosen)
        if url != self.chosen["url"] + self.endpoint or json.get("model") != self.name:
            raise Pause("Paused · model or server changed")
        try:
            return self.session.post(self.base + self.endpoint, json=json, allow_redirects=False, **kwargs)
        except requests.RequestException as exc:
            raise Pause("Waiting for the local server") from exc


QUERIES = {
    "player": """
        select p.fm_uid, p.name from people p
        where p.status='player' and p.reputation_current >= 6500 and p.reputation_world >= 4500
        and (select sum(s.starts) from player_seasons s join teams t on t.fm_uid=s.team_uid
             where s.person_uid=p.fm_uid and s.kind=1 and s.league_uid is not null
             and t.club_uid=t.fm_uid and coalesce(t.age_limit,0)=0) >= 30
        order by p.reputation_world desc,p.reputation_current desc,p.fm_uid""",
    "club": """
        select t.fm_uid, t.name from teams t
        where t.fm_uid=t.club_uid and t.reputation >= 5000 and coalesce(t.age_limit,0)=0
        and exists (select 1 from player_seasons s where s.team_uid=t.fm_uid
                    and s.kind=1 and s.league_uid is not null)
        order by t.reputation desc,t.fm_uid"""
}


def candidate(first):
    with db.engines[BIND].connect() as conn:
        for kind in (first, "player" if first == "club" else "club"):
            key = PersonBio.fm_uid if kind == "player" else ClubText.club_uid
            existing = set(db.session.scalars(db.select(key)))
            for uid, name in conn.execute(text(QUERIES[kind])):
                if uid not in existing and deferred.get((kind, uid), 0) <= time.monotonic():
                    return kind, uid, name


def once():
    global message
    from app.services import bio_writer, story_writer, idle_research

    if not enabled():
        return 60
    chosen = selected()
    if not chosen:
        raise Pause("Waiting for a local Archive texts model")
    check(chosen)
    writer = LocalWriter(chosen)
    with writer.session:
        if not writer.available():
            raise Pause("Waiting for the selected local model")
        counts = json.loads(ai._setting(COUNTS, "{}"))
        turn = counts.get("turn", 0)
        desk = idle_research.ROTATION[turn]
        bio = candidate(desk) if desk in QUERIES else None
        research = None
        if not bio:
            research = idle_research.candidate(counts, deferred)
            if not research:
                bio = candidate(counts.get("next", "player"))
        if not research and not bio:
            message = "No eligible work waiting"
            return 1800
        if research:
            kind, uid, name = "research", research["key"], research["label"]
            message = f"Researching · {name}"
        else:
            kind, uid, name = bio
            message = f"Writing · {name}"
        try:
            if research:
                idle_research.write(research, writer)
            else:
                write = bio_writer.write_bio if kind == "player" else story_writer.write_club_text
                write(uid, background=writer)
        except Pause:
            raise
        except Exception:
            db.session.rollback()
            current_app.logger.exception("Deferred idle job %s %s", kind, uid)
            deferred[kind, uid] = time.monotonic() + 86400
            message = f"Deferred · {name}"
        else:
            counts[kind] = counts.get(kind, 0) + 1
            message = f"Last researched · {name}" if research else f"Last written · {name}"
        if bio:
            counts["next"] = "club" if kind == "player" else "player"
        if research or "turn" in counts:
            counts["turn"] = (turn + 1) % len(idle_research.ROTATION)
        ai._put(COUNTS, json.dumps(counts))
        db.session.commit()
        return timing()["pause_seconds"]


def run(app):
    global message
    while True:
        wake.clear()
        delay = 30
        try:
            with app.app_context():
                if background_lock.acquire(blocking=False):
                    try:
                        delay = once()
                    finally:
                        background_lock.release()
                else:
                    message = "Waiting for the fan writer"
        except Pause as exc:
            message = str(exc)
            delay = exc.retry_after
        except (OSError, requests.RequestException):
            message = "Waiting for the local server"
            delay = ERROR_RETRY
        except Exception:
            app.logger.exception("Idle biography writer paused")
            message = "Paused · will try again later"
            delay = ERROR_RETRY
        wake.wait(delay)

