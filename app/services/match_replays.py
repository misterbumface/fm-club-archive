"""FM's own replays of the matches the papers write about (plan version 2, reviewed 14 Dec 2026).

A separate private tool (matchlab: the GPL match harness, a probe and converters) replays a match from FM's match
store. This app never runs the harness. It only:

1. before each save import, makes a snapshot of the save (an APFS clone: no time, no space) that FM cannot change;
   after the import, if the save is still the same file (size, time, inode), starts the tool's capture on that
   snapshot, so the import and the capture read the same bytes. If FM saved over the file during the import, the
   store is not kept for that import. The match store keeps about two or three months of matches, so every body is
   kept while the save still has it. A failed capture keeps its snapshot and is tried again at the next import; it
   never stops the import.
2. after the editor has chosen a cycle's stories, writes one request file per played match those stories are about
   (one per career and fixture, however many papers chose it), starts the tool's server, and waits for the answers
   until one shared deadline (REPLAY_WAIT seconds). A match already accepted needs no request.
3. keeps each answer: an accepted replay with its shots and its compact goal build-up, for good, so the archive can
   show where a published claim came from after the tool's own files are gone; a rejected one with its reason. An
   accepted replay is never replaced by a failed attempt. "unavailable" (FM not open with the career, say) is not
   kept: the match can be asked for again. "no_replay" (the store kept only the report) is kept, so it is not asked for
   again. An answer that comes after the deadline is read at the next cycle and
   never rewrites an article already published.
4. besides the printed stories' matches, asks for the matches of the editor's best unprinted leads (a final, a derby,
   a big upset that no paper had room for; senior teams only, at most EXTRA_MATCHES a cycle), and for every senior match of the followed clubs played in the cycle's days (the
   coverage Georgina proposed, 14 Dec 2026): never youth or reserve teams, never a bulk run over the league.
5. keeps an accepted answer's live text commentary (match_commentary) beside its replay, for the match pages.

Nothing happens when the archive's settings name no tool folder (``matchlab_dir`` in archive.json).
The save stays the authority: the tool checks every replay against the save's score, scorers and minutes, and only
an accepted replay gives the writers facts.
"""
from __future__ import annotations

import json
import logging
import re
import shutil
import subprocess
import time
import uuid
from datetime import date, datetime
from pathlib import Path

from sqlalchemy import text

from app.extensions import db
from app.models import world as world_models
from app.models.app_setting import AppSetting
from config import ARCHIVE_DIR, read_archive_settings

log = logging.getLogger(__name__)

REPLAY_WAIT = 120  # seconds, shared by all of a cycle's matches
MAX_MATCHES = 40  # a cycle never asks for more than this
EXTRA_MATCHES = 8  # matches of unprinted leads, the highest scored first
CAPTURE_TIMEOUT = 300
PENDING_KEY = "matchlab_capture_pending"
ASKED_KEY = "matchlab_asked"  # the requests this archive sent and has no answer for yet: {file name: request id}
ASKED_DAYS = 30  # a request with no answer after this long is forgotten (the match can be asked for again)
LAUNCHER = "matchlab"  # the tool's own start script, in its folder
COMMENTARY_FORMAT = "fm-archive-commentary/1"


def tool_dir() -> Path | None:
    folder = read_archive_settings(ARCHIVE_DIR).matchlab_dir
    if not folder:
        return None
    path = Path(folder).expanduser()
    return path if (path / LAUNCHER).is_file() else None


def career() -> str:
    """The archive's folder name names the career in the exchange (one archive follows one career)."""
    return ARCHIVE_DIR.name


def career_slug() -> str:
    return re.sub(r"[^A-Za-z0-9]+", "-", career()).strip("-") or "career"


def exchange_dir(tool: Path) -> Path:
    return tool / "exchange"


def ensure_tables() -> None:
    """The two replay tables. The app makes new tables at the first import of a new version (save_import.create_tables);
    until then a cycle makes its own."""
    engine = db.engines[world_models.BIND]
    for model in (world_models.WorldMatchReplay, world_models.WorldMatchReplayShot, world_models.WorldMatchCommentary):
        model.__table__.create(engine, checkfirst=True)
        for index in model.__table__.indexes:
            index.create(engine, checkfirst=True)


def _world_db() -> str:
    return str(db.engines[world_models.BIND].url.database)


# -- capture -------------------------------------------------------------------------------------------------------
def _setting(key: str, empty):
    row = db.session.query(AppSetting).filter_by(key=key).first()
    return json.loads(row.value) if row else empty


def _set_setting(key: str, value) -> None:
    row = db.session.query(AppSetting).filter_by(key=key).first()
    if row is None:
        row = AppSetting(key=key, value="null")
        db.session.add(row)
    row.value = json.dumps(value)
    db.session.commit()


def _pending() -> list[dict]:
    return _setting(PENDING_KEY, [])


def _set_pending(items: list[dict]) -> None:
    _set_setting(PENDING_KEY, items)


def _asked() -> dict[str, dict]:
    """The open requests, {file name: {"id": request id, "at": when}}, without those older than ASKED_DAYS."""
    now = datetime.now()
    return {name: item for name, item in _setting(ASKED_KEY, {}).items()
            if (now - datetime.fromisoformat(item["at"])).days < ASKED_DAYS}


def _identity(save: Path) -> list[int]:
    st = save.stat()
    return [st.st_size, st.st_mtime_ns, st.st_ino]


def snapshot_save(save: Path) -> dict | None:
    """Before an import: a copy of the save that FM cannot change, and the file's identity. None when there is no tool
    or no copy (the import goes on; the store is then not kept for it)."""
    tool = tool_dir()
    if tool is None:
        return None
    try:
        before = _identity(save)
        folder = tool / "capture" / "snapshots"
        folder.mkdir(parents=True, exist_ok=True)
        snap = folder / f"{save.stem}.{before[1]}{save.suffix}"
        if subprocess.run(["cp", "-c", str(save), str(snap)], capture_output=True).returncode:
            shutil.copyfile(save, snap)  # not APFS: a plain copy
        if _identity(save) != before or snap.stat().st_size != before[0]:
            snap.unlink(missing_ok=True)
            log.warning("the save %s changed while it was copied; its match store is not kept", save.name)
            return None
        return {"save": str(save), "snapshot": str(snap), "identity": before}
    except OSError as exc:
        log.warning("no snapshot of %s: %s", save.name, exc)
        return None


def drop_snapshot(snapshot: dict | None) -> None:
    """Delete a snapshot that will not be captured (the import failed)."""
    if snapshot:
        Path(snapshot["snapshot"]).unlink(missing_ok=True)


def _run_capture(tool: Path, snapshot: Path, save_name: str) -> str | None:
    """None when the capture worked, else why not."""
    try:
        done = subprocess.run([str(tool / LAUNCHER), "capture", "--career", career(), "--world-db", _world_db(),
                               "--save-name", save_name, str(snapshot)],
                              capture_output=True, text=True, timeout=CAPTURE_TIMEOUT)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return str(exc)
    if done.returncode:
        return (done.stderr or done.stdout).strip()[-300:] or f"exit code {done.returncode}"
    log.info("match store captured: %s", done.stdout.strip()[-200:])
    return None


def capture_after_import(save: Path, progress=log.info, snapshot: dict | None = None) -> str | None:
    """Capture the imported save's match store from its snapshot (snapshot_save, made before the import), and try
    again the captures that failed before. Never raises. Returns a short note for the import's status line, or None."""
    tool = tool_dir()
    if tool is None:
        return None
    try:
        jobs, note = [], None
        if snapshot is None:
            note = "match store not kept (no snapshot of the save)"
        elif not save.is_file() or _identity(save) != snapshot["identity"]:
            Path(snapshot["snapshot"]).unlink(missing_ok=True)
            log.warning("the save %s changed during the import; its match store is not kept", save.name)
            note = "match store not kept: the save changed during the import"
        else:
            jobs.append(snapshot)
        retry = []
        for p in _pending():
            if Path(p.get("snapshot", "")).is_file():
                retry.append(p)
            else:
                log.warning("match store of %s was never captured: its snapshot went (%s)", p.get("save"), p.get("why"))
        still = []
        progress("Keeping the match store")
        for job in retry + jobs:
            snap = Path(job["snapshot"])
            why = _run_capture(tool, snap, Path(job["save"]).name)
            if why:
                log.warning("match store capture failed for %s: %s", Path(job["save"]).name, why)
                still.append({"save": job["save"], "snapshot": job["snapshot"], "identity": job["identity"], "why": why,
                              "at": datetime.now().isoformat(timespec="seconds")})
            else:
                snap.unlink(missing_ok=True)
        _set_pending(still)
        if still:
            return f"match store not kept ({len(still)} to try again)"
        return note
    except Exception:  # noqa: BLE001 - the import worked; a capture problem must not undo it
        log.exception("match store capture")
        db.session.rollback()
        return "match store not kept (error)"


# -- requests and answers ------------------------------------------------------------------------------------------
def match_refs(leads) -> list[str]:
    """The match refs ("match:<day>:<home uid>:<away uid>") of the chosen stories, each once, in story order."""
    seen: list[str] = []
    for lead in leads:
        for ref in lead.refs:
            if ref.startswith("match:") and ref not in seen:
                seen.append(ref)
    return seen


def _played_fixture(connection, ref: str, until: date) -> dict | None:
    _, day, home, away = ref.split(":")
    if day > until.isoformat():
        return None
    row = connection.execute(text("select id, date, home_uid, away_uid from fixtures where date = :d and home_uid = :h and "
                                  "away_uid = :a and home_goals is not null"), {"d": day, "h": int(home), "a": int(away)}).mappings().first()
    return dict(row) if row else None


def known_status(connection, fixture_id: int) -> str | None:
    row = connection.execute(text("select status from match_replays where fixture_id = :f"), {"f": fixture_id}).first()
    return row[0] if row else None


def covered_fixtures(connection, since: date | None, until: date) -> list[dict]:
    """The played matches of the followed clubs' senior teams (no age limit; the club's best-known such team) after
    since and up to until, oldest first. Nothing without a since: the first cycle does not reach back."""
    from app.services.story_leads import followed_clubs

    if since is None:
        return []
    out = []
    for club in followed_clubs():
        team = connection.execute(text("select fm_uid from teams where club_uid = :c and age_limit is null "
                                       "order by reputation desc limit 1"), {"c": club}).first()
        if team is None:
            continue
        out += [dict(r) for r in connection.execute(text(
            "select id, date, home_uid, away_uid from fixtures where (home_uid = :t or away_uid = :t) and date > :s and date <= :u "
            "and home_goals is not null order by date, id"), {"t": team[0], "s": since.isoformat(), "u": until.isoformat()}).mappings()]
    return out


def important_unprinted(connection, candidates, printed, until: date) -> list[dict]:
    """The played senior matches of the highest scored leads that no paper printed, at most EXTRA_MATCHES. The lead's
    score is the editor's own measure of importance (the competition's stature, finals and titles, upsets, rivalries,
    the followed clubs)."""
    printed_ids = {id(lead) for lead in printed}  # the same lead objects as the cycle's candidates
    out: list[dict] = []
    for lead in sorted((x for x in candidates if id(x) not in printed_ids), key=lambda x: -x.score):
        for ref in lead.refs:
            if not ref.startswith("match:"):
                continue
            fixture = _played_fixture(connection, ref, until)
            if fixture is None or any(f["id"] == fixture["id"] for f in out):
                continue
            youth = connection.execute(text("select count(*) from teams where fm_uid in (:h, :a) and age_limit is not null"),
                                       {"h": fixture["home_uid"], "a": fixture["away_uid"]}).scalar()
            if not youth:
                out.append(fixture)
        if len(out) >= EXTRA_MATCHES:
            break
    return out[:EXTRA_MATCHES]


def prepare(leads, until: date, progress=log.info, wait: float = REPLAY_WAIT, since: date | None = None,
            candidates=()) -> dict:
    """Ask the tool for the replays of the chosen stories' matches and of the followed clubs' senior matches since the
    last cycle, and keep the answers. Never raises. Returns counts for the log: asked, accepted, rejected, unavailable, late."""
    counts = {"asked": 0, "accepted": 0, "rejected": 0, "no_replay": 0, "unavailable": 0, "late": 0}
    tool = tool_dir()
    if tool is None:
        return counts
    try:
        ensure_tables()
        exchange = exchange_dir(tool)
        read_answers(exchange)  # answers that came after an earlier cycle's deadline
        wanted: dict[int, dict] = {}
        with db.engines[world_models.BIND].connect() as connection:
            for ref in match_refs(leads):
                fixture = _played_fixture(connection, ref, until)
                if fixture and fixture["id"] not in wanted and known_status(connection, fixture["id"]) is None:
                    wanted[fixture["id"]] = fixture
                if len(wanted) >= MAX_MATCHES:
                    break
            for fixture in important_unprinted(connection, candidates, leads, until) + covered_fixtures(connection, since, until):
                # the printed stories' matches come first, then the editor's best unprinted ones, then the followed clubs
                if len(wanted) >= MAX_MATCHES:
                    break
                if fixture["id"] not in wanted and known_status(connection, fixture["id"]) is None:
                    wanted[fixture["id"]] = fixture
        if not wanted:
            return counts
        save = read_archive_settings(ARCHIVE_DIR).save_file
        requests = exchange / "requests"
        requests.mkdir(parents=True, exist_ok=True)
        asked: dict[str, str] = {}
        for fixture in wanted.values():
            request_id = str(uuid.uuid4())
            name = f"{career_slug()}__{fixture['id']}.json"
            body = {"request_id": request_id, "career": career(), "save": Path(save).stem if save else None,
                    "world_db": _world_db(), "fixture": fixture["id"], "date": str(fixture["date"]),
                    "home_uid": fixture["home_uid"], "away_uid": fixture["away_uid"],
                    "requested_at": datetime.now().isoformat(timespec="seconds")}
            tmp = requests / (name + ".tmp")
            tmp.write_text(json.dumps(body))
            tmp.replace(requests / name)
            asked[name] = request_id
        _set_setting(ASKED_KEY, {**_asked(), **{name: {"id": rid, "at": datetime.now().isoformat(timespec="seconds")}
                                                for name, rid in asked.items()}})
        counts["asked"] = len(asked)
        progress(f"Asking FM for the replays of {len(asked)} matches")
        subprocess.Popen([str(tool / LAUNCHER), "serve", "--exchange", str(exchange), "--once"],  # noqa: S603
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        deadline = time.monotonic() + wait
        answered: dict[str, dict] = {}  # each answer is read once, and kept only if it carries this request's id
        while True:
            for name, request_id in asked.items():
                if name not in answered:
                    answer = _answer_for(exchange / "results" / name, request_id)
                    if answer is not None:
                        answered[name] = answer
            if len(answered) == len(asked) or time.monotonic() >= deadline:
                break
            time.sleep(1)
        for answer in answered.values():
            status = keep_answer(answer)
            counts[status] = counts.get(status, 0) + 1
        _set_setting(ASKED_KEY, {k: v for k, v in _asked().items() if k not in answered})
        counts["late"] = len(asked) - len(answered)
        log.info("match replays: %s", counts)
        return counts
    except Exception:  # noqa: BLE001 - the papers come out without replay facts
        log.exception("match replays")
        db.session.rollback()
        return counts


def _answer_for(path: Path, request_id: str) -> dict | None:
    """The answer in path if it answers this request, else None (an old or another archive's answer)."""
    try:
        answer = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    return answer if isinstance(answer, dict) and answer.get("request_id") == request_id else None


def read_answers(exchange: Path) -> int:
    """Keep the late answers: those in the results folder that answer a request this archive sent and is still
    waiting for. An answer to another archive's request (a copy of the career, an older request) is never kept."""
    kept = 0
    results = exchange / "results"
    asked = _asked()
    if not results.is_dir() or not asked:
        _set_setting(ASKED_KEY, asked)
        return 0
    for name, item in list(asked.items()):
        try:
            answer = json.loads((results / name).read_text())
        except (OSError, ValueError):
            continue
        if answer.get("request_id") != item["id"]:
            continue
        status = "no_replay" if answer.get("status") == "unavailable" and answer.get("retry") is False else answer.get("status")
        if status in ("accepted", "rejected", "no_replay"):
            keep_answer(answer)
            kept += 1
            asked.pop(name)
    _set_setting(ASKED_KEY, asked)
    return kept


def keep_answer(answer: dict) -> str:
    """Write one answer to match_replays and match_replay_shots. Returns its status."""
    status = answer.get("status")
    if status == "unavailable" and answer.get("retry") is False:
        status = "no_replay"  # the store kept only the report: asking again can never help
    if status not in ("accepted", "rejected", "no_replay") or answer.get("career") != career():
        return "unavailable"
    fixture = int(answer["fixture"])
    engine = db.engines[world_models.BIND]
    with engine.begin() as connection:
        row = connection.execute(text("select date, home_uid, away_uid from fixtures where id = :f"), {"f": fixture}).mappings().first()
        if row is None or str(row["date"]) != answer["date"] or (row["home_uid"], row["away_uid"]) != (answer["home_uid"], answer["away_uid"]):
            log.warning("replay answer for fixture %s does not fit the archive's fixture; not kept", fixture)
            return "unavailable"
        old = known_status(connection, fixture)
        if old == "accepted" and status != "accepted":
            return "accepted"  # never replace accepted evidence with a failed attempt
        facts = answer.get("facts") or {}
        team_xg = facts.get("team_xg") or [None, None]
        pitch = answer.get("pitch") or {}
        connection.execute(text("delete from match_commentary where fixture_id = :f"), {"f": fixture})
        connection.execute(text("delete from match_replay_shots where fixture_id = :f"), {"f": fixture})
        connection.execute(text("delete from match_replays where fixture_id = :f"), {"f": fixture})
        connection.execute(world_models.WorldMatchReplay.__table__.insert(), [{
            "fixture_id": fixture, "status": status, "reason": str(answer.get("reason") or "")[:300],
            "store_key": answer.get("store_key"), "entry_sha256": answer.get("entry_sha256"), "pkm_sha256": answer.get("pkm_sha256"),
            "converter": answer.get("converter"), "game": answer.get("game"), "seed": answer.get("seed"),
            "pitch_length_m": pitch.get("length_m"), "pitch_width_m": pitch.get("width_m"),
            "second_half_kickoff_tick": pitch.get("second_half_kickoff_tick"),
            "home_xg": team_xg[0], "away_xg": team_xg[1],
            "goals": facts.get("goals") if status == "accepted" else None,
            "goals_without_shot_row": facts.get("goals_without_shot_row") if status == "accepted" else None,
            "request_id": answer.get("request_id"), "answered_at": answer.get("answered"),
        }])
        if status == "accepted":
            rows = [{"fixture_id": fixture, "seq": s["seq"], "minute": s["minute"], "added": s["added"], "side": s["side"],
                     "person_uid": s["uid"], "outcome": s["outcome"], "xg": s["xg"], "xg_ambiguous": int(bool(s["xg_ambiguous"])),
                     "xg_group": s.get("xg_group"), "xg_group_total": s.get("xg_group_total"),
                     "header_likely": int(bool(s["header_likely"])), "clear_cut": int(bool(s["clear_cut"])),
                     "along_m": s["along_m"], "left_m": s["left_m"], "distance_m": s["distance_m"],
                     "assist_uid": s["assist_uid"], "assist_confidence": s["assist_confidence"],
                     "assist_reason": (s["assist_reason"] or "")[:200] or None} for s in facts.get("shots") or []]
            if rows:
                connection.execute(world_models.WorldMatchReplayShot.__table__.insert(), rows)
            commentary = answer.get("commentary")
            if isinstance(commentary, dict) and commentary.get("format") == COMMENTARY_FORMAT and commentary.get("entries") \
                    and commentary.get("fixture_id") == fixture:
                connection.execute(world_models.WorldMatchCommentary.__table__.insert(), [{
                    "fixture_id": fixture, "format": COMMENTARY_FORMAT, "version": str(commentary.get("version") or "")[:200],
                    "seed": commentary.get("seed"), "score": commentary.get("score"), "penalties": commentary.get("penalties"),
                    "aggregate": (commentary.get("aggregate") or None) and str(commentary["aggregate"])[:200],
                    "entries": commentary["entries"], "answered_at": answer.get("answered")}])
            elif answer.get("commentary_error"):
                log.warning("replay %s: no commentary (%s)", fixture, str(answer["commentary_error"])[:200])
    return status


def commentary(connection, fixture_id: int) -> dict | None:
    """The match page's live text commentary, or None: {version, score, penalties, aggregate, entries (oldest first)}.
    Shown only beside an accepted replay."""
    if not _have_tables(connection) or not connection.execute(text(
            "select count(*) from sqlite_master where type = 'table' and name = 'match_commentary'")).scalar():
        return None
    row = connection.execute(text("select c.* from match_commentary c join match_replays r on r.fixture_id = c.fixture_id "
                                  "where c.fixture_id = :f and r.status = 'accepted'"), {"f": fixture_id}).mappings().first()
    if row is None:
        return None
    out = dict(row)
    for key in ("score", "penalties", "entries"):
        if isinstance(out[key], str):
            out[key] = json.loads(out[key])
    return out


# -- facts for the writers and the fact checker --------------------------------------------------------------------
class _Names:
    """Team and player names for the notebook (a player with no name in the archive is left out of a line)."""

    def __init__(self, connection) -> None:
        from app.services.story_notebooks import _Lookup

        self.c, self.teams, self.people = connection, _Lookup(connection), {}

    def team(self, uid):
        return self.teams.team(uid)

    def person(self, uid):
        if uid is None:
            return None
        if uid not in self.people:
            row = self.c.execute(text("select name from people where fm_uid = :p"), {"p": uid}).first()
            self.people[uid] = row[0] if row else None
        return self.people[uid]


BYLINE_M, WING_M = 8, 25  # a cross from this close to the goal line, or from this far from the middle, is a cross as people see it


def delivery_words(delivery: dict, length: float) -> str:
    """The last ball's kind as a viewer would call it. The game counts every ball into the box from a wide area as a
    completed cross (its own cross count agrees with the replay's on 8,279 of 8,279 player rows), but its text says
    "feeds the ball through" for a low one from the corner of the box (Roseiro to Greberg, Atletico Pamplona 2-1 Real
    Madrid, 2 Nov 2064: 26 m out, 21 m left of centre)."""
    if delivery.get("kind") != "cross":
        return delivery.get("kind")
    along, left = delivery.get("from_along_m"), delivery.get("from_left_m")
    if along is not None and length - along <= BYLINE_M:
        return "cross from near the byline"
    if left is not None and abs(left) >= WING_M:
        return "cross from the wing"
    return "ball into the area"


def _have_tables(connection) -> bool:
    return connection.execute(text("select count(*) from sqlite_master where type = 'table' and name in "
                                   "('match_replays', 'match_replay_shots')")).scalar() == 2


def notebook_facts(connection, fixture_id: int) -> dict | None:
    if not _have_tables(connection):
        return None
    try:
        return _notebook_facts(connection, fixture_id, _Names(connection))
    except Exception:  # noqa: BLE001 - a writer never loses the game's notebook over the replay
        log.exception("replay facts for fixture %s", fixture_id)
        return None


def _notebook_facts(connection, fixture_id: int, names) -> dict | None:
    """The accepted replay's facts for a match notebook, by name, or None. The writer and the fact checker read the
    same notebook. A shot whose own xG is not proven (xg_ambiguous) gives no xG of its own: only the verified total of
    its group, and it never counts as the game's best chance. A header is only ever "likely". A rebound is told only
    when the scorer's ball came straight from the save, block or woodwork; a goal after the team kept the ball and
    played it again is "after_a_save" (Georgina's review, 14 Dec 2026)."""
    replay = connection.execute(text("select * from match_replays where fixture_id = :f and status = 'accepted'"),
                                {"f": fixture_id}).mappings().first()
    if replay is None:
        return None
    fixture = connection.execute(text("select home_uid, away_uid from fixtures where id = :f"), {"f": fixture_id}).mappings().first()
    teams = [names.team(fixture["home_uid"]), names.team(fixture["away_uid"])]
    shots = [dict(s) for s in connection.execute(text("select * from match_replay_shots where fixture_id = :f order by seq"),
                                                 {"f": fixture_id}).mappings()]
    by_seq = {s["seq"]: s for s in shots}
    length = replay["pitch_length_m"] or 105.0

    def when(minute, added):
        return f"{minute}+{added}" if added else str(minute)

    def group_size(goal):
        return sum(1 for s in shots if s["side"] == goal["side"] and s["xg_group"] is not None and s["xg_group"] == goal.get("xg_group"))

    def side_word(left_m):
        if left_m is None:
            return None
        return "left" if left_m > 9 else "right" if left_m < -9 else "centre"

    goals = []
    stored = replay["goals"]
    for g in (json.loads(stored) if isinstance(stored, str) else stored) or []:
        shot = by_seq.get(g["seq"])
        line = {"minute": when(g["minute"], g["added"]), "team": teams[g["side"]], "scorer": names.person(g["scorer_uid"]),
                "distance_m": round(g["distance_m"]) if g.get("distance_m") is not None else None}
        if g.get("header_likely"):
            line["header"] = "likely"
        if g.get("xg_ambiguous"):
            if g.get("xg_group_total") is not None and shot:
                line["chance_xg"] = (f"{round(g['xg_group_total'], 2)} for {group_size(g)} attempts by the same player close "
                                     "together (no split)")
        elif g.get("xg") is not None:
            line["xg"] = round(g["xg"], 2)
        if g.get("assist_uid"):
            line["assist"] = names.person(g["assist_uid"])
        delivery = g.get("delivery")
        if delivery:
            line["delivery"] = {"kind": delivery_words(delivery, length), "by": names.person(delivery["from_uid"]),
                                "from_the": side_word(delivery.get("from_left_m")),
                                "metres_from_goal_line": round(length - delivery["from_along_m"]) if delivery.get("from_along_m") is not None else None}
        rebound = g.get("rebound")
        if rebound and rebound.get("kind") in ("direct", "second_phase"):
            told = {"after": {"saved": "a save", "blocked": "a block", "woodwork": "the woodwork"}[rebound["outcome"]],
                    "from_a_shot_by": names.person(rebound["uid"])}
            if rebound["kind"] == "direct":
                line["rebound"] = told
            else:
                line["after_a_save"] = {**told, "then": "the team kept the ball and played it again: not a rebound"}
        if g.get("set_piece"):
            line["from_a"] = g["set_piece"]
        move = g.get("move") or {}
        if move.get("passes"):
            line["move"] = {"passes": move["passes"], "seconds": move.get("seconds")}
        goals.append({k: v for k, v in line.items() if v is not None})
    missed = [s for s in shots if s["outcome"] != "goal" and s["xg"] is not None and not s["xg_ambiguous"]]
    best = max(missed, key=lambda s: s["xg"], default=None)
    no_row = replay["goals_without_shot_row"] or {}
    no_row = json.loads(no_row) if isinstance(no_row, str) else no_row
    facts = {
        "source": "FM's own replay of this game, checked against its result, scorers and minutes",
        "expected_goals": {teams[0]: round(replay["home_xg"], 2), teams[1]: round(replay["away_xg"], 2)},
        "goals": goals,
        "how_to_use": ("Numbers only as given here. header \"likely\" is the replay's inference, not a fact: say it with a "
                       "qualifier (\"appeared to head it in\") or leave it out; no header field means the replay does not "
                       "show the body part, not a shot with the foot. No assist means the replay does not show who gave "
                       "the ball: do not name one. A delivery is the scorer's last ball, from a team-mate; its kind is how a viewer saw it (a ball into the area is low or from the edge of the box: not a cross from the wing). A chance_xg is "
                       "shared by attempts close together: never give one attempt its own value. after_a_save is not a "
                       "rebound."),
    }
    if best and best["xg"] >= 0.15:
        facts["best_chance_not_scored"] = {"minute": when(best["minute"], best["added"]), "player": names.person(best["person_uid"]),
                                           "team": teams[best["side"]], "xg": round(best["xg"], 2), "ended": best["outcome"],
                                           "distance_m": round(best["distance_m"]) if best["distance_m"] is not None else None}
    if any(no_row.values()):
        facts["goals_not_in_the_replay_list"] = "penalties and own goals: take them from the match report"
    return facts
