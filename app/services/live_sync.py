"""Sync from game: the live watcher's data moved into the archive, one dataset at a time, when the curator asks.

The private match lab's watcher (``living/watch.py`` in the folder archive.json names as ``matchlab_dir``) reads the
running game once per game day into its own database, ``living/living.sqlite3``. Nothing goes from there into the
archive by itself: Settings > Archive shows what a sync would add, and the curator's button adds it.

A sync adds rows the archive does not have and fills fields the archive left empty; it never overwrites or deletes
anything. Each row it adds or fills is written down (``live_sync_rows``), so the last sync can be taken back exactly.

Datasets, in the order the comparison of 15 Dec 2026 (round 18) set:
1. transfers: every move the watcher holds (it reads them from 2062 on) that the archive lacks. Every archive move from
   2062 on was among the watcher's, with the same fees, so the others are safe to add: newer moves, and older ones the
   save importer skipped because it did not know a team (it skips a move whose team number it cannot name). Kinds
   above 15 stay out, as the importer leaves them out. A move whose player or team the archive does not know waits (it
   would show nowhere); it joins once its club does (step 4).
2. scores and team stats of new matches. A save lists the season's games before they are played, so a new match's
   fixture is in the archive already, without a score: the sync fills its score, extra time, penalties and crowd, and
   adds the teams' stats. On 15 Dec 2026 all 239,045 matches in both agreed on all eight score fields, and all 1,340
   team stat lines on every figure. A match of the watcher's newest day waits a day (round 18: games still running).
3. injuries. The watcher reads each player's finished injuries (not the current ones). On 15 Dec 2026 the 545,357 past
   injuries both had agreed on name, date, days, severity, place, cause and treatment; 27,748 players had no past
   injuries in the archive at all (the save reader missed their links: round 17). The sync adds the whole history of a
   player without one, and newer finished injuries of the others. A finished injury the archive still holds as current
   (same name and date) is one the player has got over: that row stops being current and takes the real time out; its
   old values are written down for taking back. An older injury the archive lacks for a player who has a history waits
   for review (the archive's history and the watcher's disagree there, as for Julián Rojas).
4. clubs and teams (round 18's step 5). The game holds 25,053 teams the archive lacks, but on 15 Dec 2026 only 30 of
   them took part in anything (Nigerian league clubs, a university side); the rest are dormant: defunct clubs, "(EXT)"
   copies, all-star sides. So the sync adds a team (and its club) only once the watcher's data uses it: a contract, a
   move or a result. It also fills what the archive left empty: a team's reputation (1,601 first teams had none) and
   stadium (only stadiums the archive has), a club's nations. Differences are held for review: a team's club, a
   changed reputation, age limit or stadium.
"""

from __future__ import annotations

import json
import sqlite3
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine

from app.services import fm_save

LIVE_FILE = Path("living") / "living.sqlite3"
CLUB_KINDS = 15  # fm_save.TRANSFER_KINDS go up to 15; higher kinds are other movements the importer skips
TRANSFER_KEY = ("person_uid", "date", "kind", "from_uid", "to_uid")
TRANSFER_COLUMNS = TRANSFER_KEY + ("squad_uid", "fee", "fee_with_add_ons")
SCORE = {  # fixtures column: the watcher's results column
    "home_goals": "home_goals", "away_goals": "away_goals",
    "home_goals_after_extra_time": "home_aet", "away_goals_after_extra_time": "away_aet",
    "home_penalties": "home_pens", "away_penalties": "away_pens", "attendance": "attendance", "away_fans": "away_fans",
}
INJURY_FIELDS = ("days", "severity", "place", "cause", "treatment", "team_uid")  # what recovering changes (and taking back restores)
NO_TEAM = (None, -1, 0xFFFFFFFF)
TEAM_STATS = ("squad", "passes", "passes_completed", "corners", "woodwork", "clear_cut_chances", "fouls", "yellow_cards", "red_cards")

LOG_TABLES = """
create table if not exists live_syncs (id integer primary key, synced_at text not null, live_date text, counts text);
create table if not exists live_sync_rows (sync_id integer not null, table_name text not null, row_key text not null)
"""


@dataclass
class Plan:
    """What a sync would add now."""

    live_date: str | None = None  # the newest game day the watcher read
    since: str | None = None  # the newest save's game date
    transfers: list[dict] = field(default_factory=list)
    transfers_waiting: int = 0  # moves whose player or team the archive does not know yet
    scores: list[dict] = field(default_factory=list)  # {"id": fixture, fixtures column: value}
    team_stats: list[dict] = field(default_factory=list)  # match_teams rows
    matches_waiting: int = 0  # results without a fixture in the archive
    injuries: list[dict] = field(default_factory=list)  # injuries rows to add
    recovered: list[dict] = field(default_factory=list)  # {"person_uid", "seq", new values, "old": old values}
    injuries_waiting: int = 0  # older injuries the archive lacks for a player with a history: for review
    clubs: list[dict] = field(default_factory=list)  # clubs rows to add
    teams: list[dict] = field(default_factory=list)  # teams rows to add
    fills: list[dict] = field(default_factory=list)  # {"table", "fm_uid", "column", "value"}: an empty field filled
    differences: int = 0  # club and team fields that differ: held for review
    problem: str | None = None  # why nothing can be synced

    @property
    def count(self) -> int:
        return (len(self.transfers) + len(self.scores) + len(self.team_stats) + len(self.injuries) + len(self.recovered)
                + len(self.clubs) + len(self.teams) + len(self.fills))

    def counts(self) -> dict:
        return {"transfers": len(self.transfers), "transfers waiting": self.transfers_waiting, "scores": len(self.scores),
                "team stats": len(self.team_stats), "matches waiting": self.matches_waiting, "injuries": len(self.injuries),
                "recovered": len(self.recovered), "injuries waiting": self.injuries_waiting, "clubs": len(self.clubs),
                "teams": len(self.teams), "filled": len(self.fills), "differences": self.differences}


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
        _plan_clubs(connection, live, newest["branch"], result)
        _plan_transfers(connection, live, newest["branch"], result)
        _plan_matches(connection, live, newest["branch"], result)
        _plan_injuries(connection, live, newest["branch"], result)
    return result


_CACHE: dict = {}


def cached_plan(connection: Connection, live_file: Path | None, save_file: str | None) -> Plan:
    """plan(), kept until the watcher's file, the archive's newest import or its newest sync changes (the injury part
    reads about 1.4 million rows: the settings page should not pay that on every visit)."""
    state = None
    if live_file is not None:
        synced = connection.execute(text("select max(id) from live_syncs")).scalar() if connection.execute(
            text("select 1 from sqlite_master where name = 'live_syncs'")).first() else None
        stat = live_file.stat()
        state = (str(live_file), stat.st_mtime_ns, stat.st_size, save_file, synced,
                 str(connection.execute(text("select max(imported_at) from saves")).scalar()))
    if state is None or _CACHE.get("state") != state:
        _CACHE.update(state=state, plan=plan(connection, live_file, save_file))
    return _CACHE["plan"]


def _plan_transfers(connection: Connection, live: sqlite3.Connection, branch: int, result: Plan) -> None:
    rows = [dict(r) for r in live.execute(
        "select person_uid, date, kind, ifnull(from_uid, 0) from_uid, ifnull(to_uid, 0) to_uid, nullif(squad_uid, 0) squad_uid,"
        " fee, fee_with_add_ons from transfers where branch = ? and kind <= ? order by date, person_uid", (branch, CLUB_KINDS))]
    people = _known(connection, "people", {r["person_uid"] for r in rows})
    teams = _known(connection, "teams", {r[k] for r in rows for k in ("from_uid", "to_uid", "squad_uid") if r[k]}) | {t["fm_uid"] for t in result.teams}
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


def _plan_clubs(connection: Connection, live: sqlite3.Connection, branch: int, result: Plan) -> None:
    """Clubs and teams the game holds today (last seen on the watcher's newest day: stale copies left in memory are not)."""
    clubs = {r["club_uid"]: r for r in live.execute("select * from clubs where branch = ? and last_seen = ?", (branch, result.live_date))}
    teams = {r["team_uid"]: r for r in live.execute("select * from teams where branch = ? and last_seen = ?", (branch, result.live_date))}
    have_clubs = {r.fm_uid: r for r in connection.execute(text("select fm_uid, nation_uid, league_nation_uid from clubs"))}
    have_teams = {r.fm_uid: r for r in connection.execute(text("select fm_uid, club_uid, nation_uid, age_limit, reputation, stadium_uid from teams"))}
    stadiums = {uid for (uid,) in connection.execute(text("select fm_uid from stadiums"))}
    used = set()  # teams the watcher's data refers to: only those may join the archive
    for query in ("select team_uid from contracts where branch = ? and last_seen = ?",
                  "select from_uid from transfers where branch = ? and seen_on <= ?", "select to_uid from transfers where branch = ? and seen_on <= ?",
                  "select home_uid from results where branch = ? and seen_on <= ?", "select away_uid from results where branch = ? and seen_on <= ?"):
        used.update(uid for (uid,) in live.execute(query, (branch, result.live_date)))
    teams = {uid: t for uid, t in teams.items() if uid in used or uid in have_teams}
    with_teams = {t["club_uid"] for uid, t in teams.items() if uid not in have_teams}  # not the clubs of held club links
    for uid, c in clubs.items():
        if uid in have_clubs:
            for column in ("nation_uid", "league_nation_uid"):
                if getattr(have_clubs[uid], column) is None and c[column] is not None:
                    result.fills.append({"table": "clubs", "fm_uid": uid, "column": column, "value": c[column]})
        elif c["name"] and uid in with_teams:
            result.clubs.append({"fm_uid": uid, "name": c["name"], "short_name": c["short_name"] or c["name"], "nation_uid": c["nation_uid"],
                                 "league_nation_uid": c["league_nation_uid"], "as_of": result.live_date})
    known_clubs = set(have_clubs) | {c["fm_uid"] for c in result.clubs}
    for uid, t in teams.items():
        stadium = t["stadium_uid"] if t["stadium_uid"] in stadiums else None
        if uid in have_teams:
            have = have_teams[uid]
            if have.reputation is None and t["reputation"] is not None:
                result.fills.append({"table": "teams", "fm_uid": uid, "column": "reputation", "value": t["reputation"]})
            elif have.reputation is not None and t["reputation"] is not None and have.reputation != t["reputation"]:
                result.differences += 1
            if have.stadium_uid is None and stadium is not None:
                result.fills.append({"table": "teams", "fm_uid": uid, "column": "stadium_uid", "value": stadium})
            elif have.stadium_uid is not None and stadium is not None and have.stadium_uid != stadium:
                result.differences += 1
            result.differences += sum(have_v is not None and v is not None and have_v != v for have_v, v in (
                (have.club_uid, t["club_uid"]), (have.nation_uid, t["nation_uid"]), (have.age_limit, t["age_limit"])))
        elif t["name"] and t["club_uid"] in known_clubs and t["nation_uid"] is None:
            result.teams.append({"fm_uid": uid, "club_uid": t["club_uid"], "nation_uid": None, "name": t["name"], "age_limit": t["age_limit"],
                                 "reputation": t["reputation"], "stadium_uid": stadium, "as_of": result.live_date})


def _plan_matches(connection: Connection, live: sqlite3.Connection, branch: int, result: Plan) -> None:
    results = live.execute(f"select home_uid, away_uid, match_date, {', '.join(SCORE.values())} from results"
                           " where branch = ? and match_date >= ? and match_date < ? order by match_date",
                           (branch, result.since, result.live_date)).fetchall()
    sides = {}
    for r in live.execute("select home_uid, away_uid, match_date, side, stats_json from match_teams"
                          " where branch = ? and match_date >= ? and match_date < ?", (branch, result.since, result.live_date)):
        sides.setdefault((r["home_uid"], r["away_uid"], r["match_date"]), []).append((r["side"], json.loads(r["stats_json"])))
    for r in results:
        fixture = connection.execute(text("select id, home_goals from fixtures where date = :d and home_uid = :h and away_uid = :a"),
                                     {"d": r["match_date"], "h": r["home_uid"], "a": r["away_uid"]}).first()
        if fixture is None:
            result.matches_waiting += 1
            continue
        if fixture.home_goals is None and r["home_goals"] is not None:
            result.scores.append({"id": fixture.id, **{column: r[ours] for column, ours in SCORE.items()}})
        have = {s for (s,) in connection.execute(text("select side from match_teams where fixture_id = :f"), {"f": fixture.id})}
        for side, stats in sides.get((r["home_uid"], r["away_uid"], r["match_date"]), []):
            if side not in have and stats.get("squad") is not None:
                result.team_stats.append({"fixture_id": fixture.id, "side": side,
                                          "team_uid": r["home_uid"] if side == 0 else r["away_uid"],
                                          **{k: stats.get(k) for k in TEAM_STATS}, "as_of": result.live_date})


def _plan_injuries(connection: Connection, live: sqlite3.Connection, branch: int, result: Plan) -> None:
    people = {uid for (uid,) in connection.execute(text("select fm_uid from people"))}
    teams = {uid for (uid,) in connection.execute(text("select fm_uid from teams"))} | {t["fm_uid"] for t in result.teams}
    number_to_team = {n: uid for uid, n in live.execute("select team_uid, number from teams where branch = ? order by last_seen", (branch,))}
    past: dict[int, Counter] = defaultdict(Counter)
    current: dict[int, list] = defaultdict(list)
    last_seq: dict[int, int] = {}
    for uid, seq, name, day, days, now in connection.execute(text("select person_uid, seq, injury, injured_on, days, current from injuries")):
        day = str(day)[:10] if day is not None else None
        last_seq[uid] = max(last_seq.get(uid, -1), seq)
        if now:
            current[uid].append((seq, name, day))
        else:
            past[uid][(name, day, days)] += 1
    found: dict[int, list] = defaultdict(list)
    for row in live.execute("select person_uid, name, injured_on, days, kind, cause, treatment, team_number from injuries"
                            " where branch = ? order by person_uid, seq", (branch,)):
        if row["person_uid"] in people and row["name"]:
            found[row["person_uid"]].append(row)
    for uid, rows in found.items():
        missing = Counter((r["name"], r["injured_on"], r["days"]) for r in rows) - past.get(uid, Counter())
        if not missing:
            continue
        open_ = list(current.get(uid, ()))
        for r in rows:
            key = (r["name"], r["injured_on"], r["days"])
            if not missing[key]:
                continue
            missing[key] -= 1
            team = None if r["team_number"] in NO_TEAM else r["team_number"]
            injury = fm_save.Injury(r["name"], None, r["days"], r["cause"], r["treatment"], r["kind"], team)
            team_uid = number_to_team.get(team) if team is not None else None
            values = {"days": r["days"], "severity": injury.severity, "place": injury.place,
                      "cause": fm_save.INJURY_CAUSES.get(r["cause"]), "treatment": fm_save.INJURY_TREATMENTS.get(r["treatment"]),
                      "team_uid": team_uid if team_uid and team_uid in teams else None}
            healed = next((o for o in open_ if o[1] == r["name"] and o[2] == r["injured_on"]), None)
            if healed is not None:
                open_.remove(healed)
                result.recovered.append({"person_uid": uid, "seq": healed[0], **values})
            elif uid not in past or (r["injured_on"] or "") > result.since:
                last_seq[uid] = last_seq.get(uid, -1) + 1
                result.injuries.append({"person_uid": uid, "seq": last_seq[uid], "injury": r["name"], "injured_on": r["injured_on"],
                                        **values, "current": 0, "as_of": result.live_date})
            else:
                result.injuries_waiting += 1


def apply(engine: Engine, live_file: Path | None, save_file: str | None) -> Plan:
    """Add what plan() finds, in one transaction, and write down each added row and each filled fixture."""
    with engine.begin() as connection:
        for statement in LOG_TABLES.strip().split(";\n"):
            connection.exec_driver_sql(statement)
        result = plan(connection, live_file, save_file)
        if result.problem or not result.count:
            return result
        log = []
        if result.clubs:
            columns = ("fm_uid", "name", "short_name", "nation_uid", "league_nation_uid", "as_of")
            connection.execute(text(f"insert into clubs ({', '.join(columns)}) values ({', '.join(':' + c for c in columns)})"), result.clubs)
            log += [("clubs", [r["fm_uid"]]) for r in result.clubs]
        if result.teams:
            columns = ("fm_uid", "club_uid", "nation_uid", "name", "age_limit", "reputation", "stadium_uid", "as_of")
            connection.execute(text(f"insert into teams ({', '.join(columns)}) values ({', '.join(':' + c for c in columns)})"), result.teams)
            log += [("teams", [r["fm_uid"]]) for r in result.teams]
        for f in result.fills:  # table and column come from _plan_clubs, never from the data
            connection.execute(text(f"update {f['table']} set {f['column']} = :value where fm_uid = :fm_uid and {f['column']} is null"), f)
            log.append((f"{f['table']}.{f['column']}", [f["fm_uid"]]))
        if result.transfers:
            marks = ", ".join(f":{c}" for c in TRANSFER_COLUMNS)
            connection.execute(text(f"insert into transfers ({', '.join(TRANSFER_COLUMNS)}) values ({marks})"), result.transfers)
            log += [("transfers", [r[c] for c in TRANSFER_KEY]) for r in result.transfers]
        if result.scores:
            sets = ", ".join(f"{c} = :{c}" for c in SCORE)
            connection.execute(text(f"update fixtures set {sets} where id = :id and home_goals is null"), result.scores)
            log += [("fixtures", [r["id"]]) for r in result.scores]
        if result.team_stats:
            columns = ("fixture_id", "side", "team_uid") + TEAM_STATS + ("as_of",)
            connection.execute(text(f"insert into match_teams ({', '.join(columns)}) values ({', '.join(':' + c for c in columns)})"),
                               result.team_stats)
            log += [("match_teams", [r["fixture_id"], r["side"]]) for r in result.team_stats]
        if result.injuries:
            columns = ("person_uid", "seq", "injury", "injured_on") + INJURY_FIELDS + ("current", "as_of")
            connection.execute(text(f"insert into injuries ({', '.join(columns)}) values ({', '.join(':' + c for c in columns)})"),
                               result.injuries)
            log += [("injuries", [r["person_uid"], r["seq"]]) for r in result.injuries]
        for r in result.recovered:
            old = connection.execute(text(f"select {', '.join(INJURY_FIELDS)}, as_of from injuries where person_uid = :person_uid and seq = :seq"),
                                     r).one()
            sets = ", ".join(f"{c} = :{c}" for c in INJURY_FIELDS)
            connection.execute(text(f"update injuries set {sets}, current = 0, as_of = :as_of where person_uid = :person_uid and seq = :seq"),
                               r | {"as_of": result.live_date})
            log.append(("injuries recovered", [r["person_uid"], r["seq"], *[str(v) if hasattr(v, "isoformat") else v for v in old]]))
        counts = result.counts() | {"newest import": str(connection.execute(text("select max(imported_at) from saves")).scalar())}
        sync_id = connection.execute(text("insert into live_syncs (synced_at, live_date, counts) values (:at, :d, :c)"), {
            "at": datetime.now().isoformat(timespec="seconds"), "d": result.live_date, "c": json.dumps(counts)}).lastrowid
        connection.execute(text("insert into live_sync_rows (sync_id, table_name, row_key) values (:s, :t, :k)"),
                           [{"s": sync_id, "t": table, "k": json.dumps(key)} for table, key in log])
    return result


def last_sync(connection: Connection) -> dict | None:
    if connection.execute(text("select 1 from sqlite_master where name = 'live_syncs'")).first() is None:
        return None
    row = connection.execute(text("select id, synced_at, live_date, counts from live_syncs order by id desc limit 1")).mappings().first()
    return dict(row, counts=json.loads(row["counts"] or "{}")) if row else None


UNDO = {
    "transfers": "delete from transfers where person_uid = :k0 and date = :k1 and kind = :k2 and from_uid = :k3 and to_uid = :k4",
    "fixtures": "update fixtures set " + ", ".join(f"{c} = null" for c in SCORE) + " where id = :k0",
    "match_teams": "delete from match_teams where fixture_id = :k0 and side = :k1",
    "injuries": "delete from injuries where person_uid = :k0 and seq = :k1",
    "clubs": "delete from clubs where fm_uid = :k0",
    "teams": "delete from teams where fm_uid = :k0",
    "clubs.nation_uid": "update clubs set nation_uid = null where fm_uid = :k0",
    "clubs.league_nation_uid": "update clubs set league_nation_uid = null where fm_uid = :k0",
    "teams.reputation": "update teams set reputation = null where fm_uid = :k0",
    "teams.stadium_uid": "update teams set stadium_uid = null where fm_uid = :k0",
    "injuries recovered": "update injuries set current = 1, " + ", ".join(f"{c} = :k{i + 2}" for i, c in enumerate(INJURY_FIELDS + ("as_of",)))
                          + " where person_uid = :k0 and seq = :k1",
}


def undo_last(engine: Engine) -> dict | None:
    """Take back the newest sync: delete exactly the rows it added and empty exactly the scores it filled."""
    with engine.begin() as connection:
        last = last_sync(connection)
        if last is None:
            return None
        imported = connection.execute(text("select max(imported_at) from saves")).scalar()
        if str(imported) != last["counts"].get("newest import"):
            raise ValueError("A save was imported after that sync: its rows may be the save's own now, so it stays.")
        for table, key in connection.execute(text("select table_name, row_key from live_sync_rows where sync_id = :s order by rowid desc"),
                                             {"s": last["id"]}).all():
            connection.execute(text(UNDO[table]), {f"k{i}": v for i, v in enumerate(json.loads(key))})
        connection.execute(text("delete from live_sync_rows where sync_id = :s"), {"s": last["id"]})
        connection.execute(text("delete from live_syncs where id = :s"), {"s": last["id"]})
    return last
