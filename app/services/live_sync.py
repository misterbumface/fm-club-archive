"""Sync from game: the live watcher's data moved into the archive, one dataset at a time, when the curator asks.

The private match lab's watcher (``living/watch.py`` in the folder archive.json names as ``matchlab_dir``) reads the
running game once per game day into its own database, ``living/living.sqlite3``. Nothing goes from there into the
archive by itself: Settings > Archive shows what a sync would add, and the curator's button adds it.

A sync only adds rows the archive does not have; it never changes or deletes one. Each row it adds is written down
(``live_sync_rows``), so the last sync can be taken back exactly.

Datasets, in the order the comparison of 15 Dec 2026 (round 18) set:
1. transfers: the moves after the newest save's date. Every archive move from 2062 on was among the watcher's, with
   the same fees, so a newer move is safe to add. Kinds above 15 stay out, as the save importer leaves them out. A
   move whose player or team the archive does not know yet waits (it would show nowhere).
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine

LIVE_FILE = Path("living") / "living.sqlite3"
CLUB_KINDS = 15  # fm_save.TRANSFER_KINDS go up to 15; higher kinds are other movements the importer skips
TRANSFER_KEY = ("person_uid", "date", "kind", "from_uid", "to_uid")
TRANSFER_COLUMNS = TRANSFER_KEY + ("squad_uid", "fee", "fee_with_add_ons")

LOG_TABLES = """
create table if not exists live_syncs (id integer primary key, synced_at text not null, live_date text, counts text);
create table if not exists live_sync_rows (sync_id integer not null, table_name text not null, row_key text not null);
"""


@dataclass
class Plan:
    """What a sync would add now."""

    live_date: str | None = None  # the newest game day the watcher read
    since: str | None = None  # the newest save's game date
    transfers: list[dict] = field(default_factory=list)
    transfers_waiting: int = 0  # moves whose player or team the archive does not know yet
    problem: str | None = None  # why nothing can be synced

    @property
    def count(self) -> int:
        return len(self.transfers)


def live_path(matchlab_dir: str | None) -> Path | None:
    if not matchlab_dir:
        return None
    path = Path(matchlab_dir).expanduser() / LIVE_FILE
    return path if path.is_file() else None


def _live(path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=30)
    connection.row_factory = sqlite3.Row
    return connection


def _known(connection: Connection, table: str, uids: set[int]) -> set[int]:
    found: set[int] = set()
    wanted = sorted(uids)
    for start in range(0, len(wanted), 500):
        part = wanted[start:start + 500]
        marks = ", ".join(f":u{i}" for i in range(len(part)))
        found.update(r[0] for r in connection.execute(text(f"select fm_uid from {table} where fm_uid in ({marks})"),
                                                       {f"u{i}": uid for i, uid in enumerate(part)}))
    return found


def plan(connection: Connection, live_file: Path | None, save_file: str | None) -> Plan:
    """What the watcher has that the archive lacks, for the save this archive follows."""
    result = Plan()
    if live_file is None:
        result.problem = "No live data: the archive settings name no match-lab folder, or it has no living/living.sqlite3."
        return result
    result.since = connection.execute(text("select max(game_date) from saves")).scalar()
    if result.since is None:
        result.problem = "Import a save first: a sync adds what happened after it."
        return result
    result.since = str(result.since)[:10]
    save = Path(save_file).stem if save_file else None
    with _live(live_file) as live:
        newest = live.execute("select game_date, save, branch from syncs order by id desc limit 1").fetchone()
        if newest is None:
            result.problem = "The watcher has not read a game day yet."
            return result
        result.live_date = newest["game_date"]
        if save and newest["save"] != save:
            result.problem = f"The watcher last read another save ({newest['save']}), not {save}."
            return result
        if result.live_date <= result.since:
            return result
        rows = [dict(r) for r in live.execute(
            "select person_uid, date, kind, ifnull(from_uid, 0) from_uid, ifnull(to_uid, 0) to_uid, nullif(squad_uid, 0) squad_uid,"
            " fee, fee_with_add_ons from transfers where branch = ? and date >= ? and kind <= ? order by date, person_uid",
            (newest["branch"], result.since, CLUB_KINDS))]
    people = _known(connection, "people", {r["person_uid"] for r in rows})
    teams = _known(connection, "teams", {r[k] for r in rows for k in ("from_uid", "to_uid", "squad_uid") if r[k]})
    for row in rows:
        if row["person_uid"] not in people or any(row[k] and row[k] not in teams for k in ("from_uid", "to_uid")):
            result.transfers_waiting += 1
            continue
        if row["squad_uid"] not in teams:
            row["squad_uid"] = None
        there = connection.execute(text("select 1 from transfers where person_uid = :person_uid and date = :date and kind = :kind"
                                         " and from_uid = :from_uid and to_uid = :to_uid"), row).first()
        if there is None:
            result.transfers.append(row)
    return result


def apply(engine: Engine, live_file: Path | None, save_file: str | None) -> Plan:
    """Add what plan() finds, in one transaction, and write down each added row."""
    with engine.begin() as connection:
        for statement in LOG_TABLES.strip().split(";\n"):
            connection.exec_driver_sql(statement)
        result = plan(connection, live_file, save_file)
        if result.problem or not result.count:
            return result
        marks = ", ".join(f":{c}" for c in TRANSFER_COLUMNS)
        connection.execute(text(f"insert into transfers ({', '.join(TRANSFER_COLUMNS)}) values ({marks})"), result.transfers)
        sync_id = connection.execute(text("insert into live_syncs (synced_at, live_date, counts) values (:at, :d, :c)"), {
            "at": datetime.now().isoformat(timespec="seconds"), "d": result.live_date,
            "c": json.dumps({"transfers": result.count, "transfers waiting": result.transfers_waiting,
                             "newest import": str(connection.execute(text("select max(imported_at) from saves")).scalar())})}).lastrowid
        connection.execute(text("insert into live_sync_rows (sync_id, table_name, row_key) values (:s, 'transfers', :k)"),
                           [{"s": sync_id, "k": json.dumps([r[c] for c in TRANSFER_KEY])} for r in result.transfers])
    return result


def last_sync(connection: Connection) -> dict | None:
    if connection.execute(text("select 1 from sqlite_master where name = 'live_syncs'")).first() is None:
        return None
    row = connection.execute(text("select id, synced_at, live_date, counts from live_syncs order by id desc limit 1")).mappings().first()
    return dict(row, counts=json.loads(row["counts"] or "{}")) if row else None


def undo_last(engine: Engine) -> dict | None:
    """Take back the newest sync: delete exactly the rows it added."""
    with engine.begin() as connection:
        last = last_sync(connection)
        if last is None:
            return None
        imported = connection.execute(text("select max(imported_at) from saves")).scalar()
        if str(imported) != last["counts"].get("newest import"):
            raise ValueError("A save was imported after that sync: its moves may be the save's own now, so it stays.")
        for (key,) in connection.execute(text("select row_key from live_sync_rows where sync_id = :s and table_name = 'transfers'"),
                                         {"s": last["id"]}).all():
            connection.execute(text("delete from transfers where person_uid = :p and date = :d and kind = :k and from_uid = :f"
                                    " and to_uid = :t"), dict(zip("pdkft", json.loads(key))))
        connection.execute(text("delete from live_sync_rows where sync_id = :s"), {"s": last["id"]})
        connection.execute(text("delete from live_syncs where id = :s"), {"s": last["id"]})
    return last
