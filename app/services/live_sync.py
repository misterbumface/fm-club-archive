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
5. person social: feelings about people and clubs, and concerns (round 18's step 6). On 22 Nov 2064 the watcher and
   the archive agreed on every shared feeling, but the watcher saw 9,227 feelings about people and 1,186 about clubs
   the save reader missed: the sync adds what the archive lacks. For a person whose feelings or concerns changed after
   the save it also brings the archive to the game's newest state: a changed feeling or concern is updated (a concern
   keeps the archive's competition and nation), a new concern is added, and a feeling or an open concern the watcher
   saw and the game then dropped is removed (the user's choice, 15 Dec 2026). Ended concerns stay as history. Nothing is
   removed because the watcher never saw it.
6. club finances (round 18's step 7). On the save's day the watcher and the archive agreed on every club's bank and
   yearly income (budgets on all but 28). The sync adds a finance row for each club and each game day after the save
   (bank, budgets, yearly income); the debt stays empty there, as the watcher does not read debts: the debts table and
   the last known debt figure stand. A club whose income lines changed after the save (a new deal) gets the game's
   newest lines; the old ones are written down whole. The game holds 47 clubs (Brazilian lower leagues) as two first
   teams, and the archive files their money under the copy's number: a watcher club whose number the archive has no
   finances for takes the one team of its own that has them, if the save day's figures agree.
7. goals and players of new matches (round 18's steps 8 and 9). A match the archive has no goals for gets the
   watcher's list when its counted goals (normal, own goal, penalty: kinds 0-2) give the match's score side by side;
   disallowed goals and shoot-out kicks come with it, as the importer keeps them. The watcher has no assists: those
   stay empty. Many lower-league games have no goal list in either source; they stay without.
   Scorers and players keep the game's number even when the archive has no person for it: the game makes filler
   players for teams short of men and reuses their numbers, and the importer keeps those numbers too (15,448 goals
   and 150,696 line-up rows of 2064 on 15 Dec 2026). A watcher line with no number is an empty slot (never played);
   the importer writes none, so it is left out and the other lines keep their slot numbers.
8. statuses. Not every person or club is a full object in the game. people.status is the class of the person's object
   in the game, as the watcher reads it each game day (person_status_live.py; named on 15 Dec 2026 from people the
   owner looked up: Jon Nolan, Soon-Min Park, Therry Rouyard, Curtis Bonser, Joe Best). clubs.status is what the game
   keeps for the club: "loaded" with money on the newest finance day, "playing" with a fixture in the year to the
   game's day, else "shell" (no fixtures, no money kept: unloaded leagues; their squads still have contracts). Both
   are labels only: nothing else changes with them.
9. contracts (round 18's step 10). On the save's day the game had 99,681 contracts and the archive 57,227, all of them
   in the game: the importer missed 41,913 linked deals (Georgina's "extras"; 36,731 of the 37,443 players among them
   have that very team as people.team_uid). The archive's current contracts are those of the newest as_of. Each sync
   makes current every deal the game holds on its day that the person points to (linked), and national-team deals:
   a deal the archive has gets as_of and the dates it lacked; another is added. A deal that has ended is left as it is,
   so it is no longer current. Deals the game still lists unlinked (expired, 756 on the save's day) are left out.
10. moods (round 18's step 11). person_moods is one row per person, the newest state: each sync sets it to the game's
   on its day. A player takes all five values; anyone else only happiness: the game gives staff and player-staff
   sharpness, fatigue and condition 0 and often morale 0 (22,000 of them on the save's day), placeholders that would
   read as "completely unfit" (Georgina's warning: a missing value is not poor fitness). Values out of range are not
   written. Fatigue: the save reader drops a player's fitness above 500 as another layout, but the running game holds
   readings up to 680 that move day by day like the rest (Mohammed Sami, Ibrahim Kemal Aydas, Wolfgang Lanthaler on
   22 Nov 2064), so up to 1,000 is taken.
11. player values (round 18's step 12). The watcher's export holds every playing player (79,847 on the save's day, all
   in the archive). people: the team (the contract's club; the loan club during a loan, as the importer keeps it; none
   once released: the export's team 0), the three reputations, current and potential ability (potential read from
   15 Dec 2026: u16 two bytes after current ability; it matched the saves for all 78,546 players who had one).
   player_snapshots: a new one, dated the game's day, for each player whose attributes, positions, feet, hidden traits,
   preferred moves, height or weight changed since his newest snapshot (the importer reads about 47,000 players a save;
   32,697 had none of 2064). Values are converted as the importer does (fm_save.display_value: 1-100 to 1-20; the export
   on the save's day agrees with the save's snapshots for 98.4% of players whole, every miss a reading from before that
   day). Controversy is read from 15 Dec 2026 (person-241; equal to the save for 47,139 players); before that, and the
   game's caps (not in the export), it is carried from the newest snapshot.
   A snapshot belongs to a save: each sync day has its own saves row ("Sync from game 2064-11-25"), so the archive's
   today (max saves.game_date) follows the game. The sync's own starting point, the imports' check before taking back,
   stay on the imported saves (IMPORTS).
"""

from __future__ import annotations

import json
import sqlite3
import threading
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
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
    feelings: list[dict] = field(default_factory=list)  # {"table", "action": add|change|remove, row}
    concerns: list[dict] = field(default_factory=list)  # {"action": add|change|remove, row}
    finances: list[dict] = field(default_factory=list)  # club_finances rows to add
    incomes: list[dict] = field(default_factory=list)  # {"action": add|remove, club_incomes row}
    goals: list[dict] = field(default_factory=list)  # goals rows to add
    goals_waiting: int = 0  # new matches whose goal list does not give their score
    match_players: list[dict] = field(default_factory=list)  # match_players rows to add
    person_statuses: list[tuple] = field(default_factory=list)  # (uid, old, new)
    club_statuses: list[tuple] = field(default_factory=list)  # (uid, old, new)
    contracts: list[dict] = field(default_factory=list)  # contracts rows to add
    contract_refreshes: list[dict] = field(default_factory=list)  # {key, as_of, dates, old values}
    moods: list[dict] = field(default_factory=list)  # {"action": add|change, row, old}
    league_readings: dict = field(default_factory=dict, repr=False)
    league_added: int = 0
    new_day: bool = False  # the game's day has no saves row yet: the sync adds one, and the archive's today moves to it
    player_updates: list[dict] = field(default_factory=list)  # {"person_uid", the new PLAYER_FIELDS, "old": [...]}
    teams_waiting: int = 0  # a player's team the archive does not know
    snapshots: list[dict] = field(default_factory=list)  # player_snapshots rows (no save_id) with "old": the row replaced or None
    problem: str | None = None  # why nothing can be synced
    reading: bool = False  # still being worked out (cached_plan): the settings page shows it when ready

    @property
    def count(self) -> int:
        return (len(self.transfers) + len(self.scores) + len(self.team_stats) + len(self.injuries) + len(self.recovered)
                + len(self.clubs) + len(self.teams) + len(self.fills) + len(self.feelings) + len(self.concerns)
                + len(self.finances) + len(self.incomes) + len(self.goals) + len(self.match_players)
                + len(self.person_statuses) + len(self.club_statuses) + len(self.contracts) + len(self.contract_refreshes)
                + self.league_added + len(self.moods) + int(self.new_day) + len(self.player_updates) + len(self.snapshots))

    def counts(self) -> dict:
        return {"transfers": len(self.transfers), "transfers waiting": self.transfers_waiting, "scores": len(self.scores),
                "team stats": len(self.team_stats), "matches waiting": self.matches_waiting, "injuries": len(self.injuries),
                "recovered": len(self.recovered), "injuries waiting": self.injuries_waiting, "clubs": len(self.clubs),
                "teams": len(self.teams), "filled": len(self.fills), "differences": self.differences,
                **{f"feelings {a}": sum(f["action"] == a for f in self.feelings) for a in ("add", "change", "remove")},
                **{f"concerns {a}": sum(c["action"] == a for c in self.concerns) for a in ("add", "change", "remove")},
                "finance days": len(self.finances), "income lines": len(self.incomes), "goals": len(self.goals),
                "goal lists waiting": self.goals_waiting, "match players": len(self.match_players),
                "person statuses": len(self.person_statuses), "club statuses": len(self.club_statuses),
                "contracts added": len(self.contracts), "contracts kept current": len(self.contract_refreshes),
                "moods added": sum(m["action"] == "add" for m in self.moods), "moods changed": sum(m["action"] == "change" for m in self.moods),
                "players updated": len(self.player_updates), "teams waiting": self.teams_waiting, "snapshots": len(self.snapshots),
                "player_league_totals": self.league_added, "new day": int(self.new_day)}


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
    result.since = connection.execute(text(f"select max(game_date) from saves where {IMPORTS}")).scalar()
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
        _plan_social(connection, live, newest["branch"], result)
        _plan_finances(connection, live, newest["branch"], result)
        _plan_match_details(connection, live, newest["branch"], result)
        _plan_statuses(connection, live, newest["branch"], result)
        _plan_contracts(connection, live, newest["branch"], result)
        _plan_moods(connection, live, newest["branch"], result)
        _plan_player_values(connection, live, newest["branch"], result)
        if live.execute(
                "select 1 from sqlite_master where type='table' and name='league_readings'").fetchone():
            result.league_readings = dict(live.execute(
                "select person_uid, figures from league_readings where branch=? and game_date=?",
                (newest["branch"], result.live_date)))
            if result.league_readings and not (result.scores or result.match_players):
                from .player_season_totals import import_current
                result.league_added = import_current(connection, result.live_date, readings=result.league_readings, preview=True)
                if not result.league_added:
                    result.league_readings.clear()
    return result


_CACHE: dict = {}


def _plan_state(connection: Connection, live_file: Path | None, save_file: str | None) -> tuple | None:
    """What a plan depends on: the watcher's newest daily sync (not its file's time: the watcher writes the day's
    results every few seconds, and those wait a day anyway), the archive's newest sync and import, the save."""
    if live_file is None:
        return None
    try:
        with sqlite3.connect(f"file:{live_file}?mode=ro", uri=True) as live:
            newest = live.execute("select max(rowid), max(game_date) from syncs").fetchone()
    except sqlite3.Error:
        newest = None
    synced = connection.execute(text("select max(id) from live_syncs")).scalar() if connection.execute(
        text("select 1 from sqlite_master where name = 'live_syncs'")).first() else None
    return (str(live_file), newest, save_file, synced, str(connection.execute(text(f"select max(imported_at) from saves where {IMPORTS}")).scalar()))


SYNC_SAVE = "Sync from game "  # + the game's day: the saves row of a sync day (11. in the module text)
IMPORTS = f"file_name not like '{SYNC_SAVE}%'"

_LOCK = threading.Lock()
_WORK: dict = {}  # state: the thread working it out


def _work_out(engine: Engine, live_file: Path | None, save_file: str | None, state: tuple | None) -> None:
    try:
        with engine.connect() as connection:
            result = plan(connection, live_file, save_file)
    except Exception as exc:  # shown on the settings page; the next visit tries again
        result, state = Plan(problem=f"The live data could not be read: {exc}"), ("failed", state)
    with _LOCK:
        _CACHE.update(state=state, plan=result)


def cached_plan(engine: Engine, live_file: Path | None, save_file: str | None, wait: float = 2.0) -> Plan:
    """plan(), kept until what it depends on changes (_plan_state). Worked out once, in the background, however many
    visits ask meanwhile: a visit waits up to `wait` seconds, then gets a Plan(reading=True) (the whole plan reads
    about 3 million rows and takes 8 seconds or more on the live archive; the settings page must open at once)."""
    with engine.connect() as connection:
        state = _plan_state(connection, live_file, save_file)
    with _LOCK:
        if _CACHE.get("state") == state:
            return _CACHE["plan"]
        job = _WORK.get(state)
        if job is None or not job.is_alive():
            job = threading.Thread(target=_work_out, args=(engine, live_file, save_file, state), daemon=True, name="live-sync plan")
            _WORK.clear()
            _WORK[state] = job
            job.start()
    job.join(wait)
    with _LOCK:
        if _CACHE.get("state") == state:
            return _CACHE["plan"]
        if _CACHE.get("state") == ("failed", state):
            return _CACHE["plan"]
    return Plan(reading=True)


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


FEELINGS = {"person_feelings": "other_uid", "person_club_feelings": "club_uid"}
CONCERN_FIELDS = ("stage", "ref", "ref2", "about_person_uid", "ended")  # what a concern's moving on changes
CONCERN_ROW = ("person_uid", "seq", "kind", "code", "stage", "ref", "ref2", "about_person_uid", "competition_uid", "nation_uid",
               "started", "ended", "as_of")


def _day(value):
    return str(value)[:10] if value is not None else None


def _plan_social(connection: Connection, live: sqlite3.Connection, branch: int, result: Plan) -> None:
    states: dict[int, dict] = defaultdict(dict)  # person: {game day: (feelings, club feelings, concerns)}
    for r in live.execute("select person_uid, game_date, feelings_json, club_feelings_json, concerns_json from person_social"
                          " where branch = ? and game_date <= ?", (branch, result.live_date)):
        states[r["person_uid"]][r["game_date"]] = (json.loads(r["feelings_json"]), json.loads(r["club_feelings_json"]),
                                                   json.loads(r["concerns_json"]))
    people = {uid for (uid,) in connection.execute(text("select fm_uid from people"))}
    clubs = {uid for (uid,) in connection.execute(text("select fm_uid from clubs"))} | {c["fm_uid"] for c in result.clubs}
    for i, (table, other) in enumerate(FEELINGS.items()):
        known = people if i == 0 else clubs
        have: dict[int, dict] = defaultdict(dict)
        for p, o, likes, reason, level, as_of in connection.execute(text(f"select person_uid, {other}, likes, reason, level, as_of from {table}")):
            have[p][(o, likes)] = (reason, level, _day(as_of))
        for uid, by_day in states.items():
            if uid not in people:
                continue
            newest = max(by_day)
            now = {(o, likes): (reason, level) for o, likes, reason, level in by_day[newest][i] if o in known}
            mine = have.get(uid, {})
            for key, (reason, level) in now.items():
                row = {"person_uid": uid, other: key[0], "likes": key[1], "reason": reason, "level": level, "as_of": result.live_date}
                if key not in mine:
                    result.feelings.append({"table": table, "action": "add", **row})
                elif newest > result.since and mine[key][:2] != (reason, level):
                    result.feelings.append({"table": table, "action": "change", **row})
            if newest > result.since:
                seen = {(o, likes) for day, state in by_day.items() if day < newest for o, likes, _, _ in state[i]}
                for key in (mine.keys() & seen) - now.keys():
                    reason, level, as_of = mine[key]
                    result.feelings.append({"table": table, "action": "remove", "person_uid": uid, other: key[0], "likes": key[1],
                                            "reason": reason, "level": level, "as_of": as_of})
    have_concerns: dict[int, list] = defaultdict(list)
    for r in connection.execute(text(f"select {', '.join(CONCERN_ROW)} from person_concerns")).mappings():
        have_concerns[r["person_uid"]].append({k: (_day(v) if k in ("started", "ended", "as_of") else v) for k, v in r.items()})
    for uid, by_day in states.items():
        newest = max(by_day)
        if newest <= result.since or uid not in people:
            continue
        mine = list(have_concerns.get(uid, ()))
        next_seq = max((c["seq"] for c in mine), default=-1) + 1
        seen = {(c["kind"], c["code"], c["started"]) for day, state in by_day.items() if day < newest for c in state[2]}
        for c in by_day[newest][2]:
            match = next((m for m in mine if (m["kind"], m["code"], m["started"]) == (c["kind"], c["code"], c["started"])), None)
            if match is None:
                result.concerns.append({"action": "add", "person_uid": uid, "seq": next_seq, "kind": c["kind"], "code": c["code"],
                                        **{k: c.get(k) for k in CONCERN_FIELDS}, "competition_uid": None, "nation_uid": None,
                                        "started": c["started"], "as_of": result.live_date})
                next_seq += 1
                continue
            mine.remove(match)
            if any(match[k] != c.get(k) for k in CONCERN_FIELDS):
                result.concerns.append({"action": "change", "person_uid": uid, "seq": match["seq"], **{k: c.get(k) for k in CONCERN_FIELDS},
                                        "as_of": result.live_date})
        for m in mine:  # in the archive, not in the game now: an open one the watcher saw and the game dropped goes
            if m["ended"] is None and (m["kind"], m["code"], m["started"]) in seen:
                result.concerns.append({"action": "remove", **m})


INCOME_ROW = ("club_uid", "seq", "kind", "total", "yearly", "starts", "ends", "renews", "as_of")


def _plan_finances(connection: Connection, live: sqlite3.Connection, branch: int, result: Plan) -> None:
    rows: dict[int, dict] = defaultdict(dict)
    for r in live.execute("select * from club_finances where branch = ? and game_date >= ? and game_date <= ?",
                          (branch, result.since, result.live_date)):
        rows[r["club_uid"]][r["game_date"]] = r
    have = {}
    for r in connection.execute(text("select club_uid, game_date, bank, yearly_income from club_finances")):
        have.setdefault(r.club_uid, {})[str(r.game_date)[:10]] = (r.bank, r.yearly_income)
    own_teams: dict[int, set] = defaultdict(set)
    for team, club in live.execute("select team_uid, club_uid from teams where branch = ? and last_seen = ?", (branch, result.live_date)):
        own_teams[club].add(team)
    for club, by_day in rows.items():
        target = club
        if club not in have:  # a club the game holds as two first teams: the archive's number is one of its own teams
            choices = [t for t in own_teams.get(club, ()) if t in have and t not in rows]
            if len(choices) != 1:
                continue
            target = choices[0]
            saved = by_day.get(result.since)
            if saved is None or have[target].get(result.since) != (saved["bank"], saved["yearly_income"]):
                continue
        for day, r in sorted(by_day.items()):
            if day > result.since and day not in have[target]:
                result.finances.append({"club_uid": target, "game_date": day, "bank": r["bank"], "transfer_budget": r["transfer_budget"],
                                        "wage_budget": r["wage_budget"], "yearly_income": r["yearly_income"], "debt": None})
        days = sorted(by_day)
        if days[-1] <= result.since or result.since not in by_day:
            continue
        line = lambda x: (x["kind"], x["total"], x["yearly"], x["starts"], x["ends"], x["renews"])
        then, now = (sorted(map(line, json.loads(by_day[d]["incomes_json"]))) for d in (result.since, days[-1]))
        mine = [dict(r) for r in connection.execute(text(f"select {', '.join(INCOME_ROW)} from club_incomes where club_uid = :c order by seq"),
                                                    {"c": target}).mappings()]
        if now == then or sorted(line({**m, "starts": _day(m["starts"]), "ends": _day(m["ends"])}) for m in mine) != then:
            continue  # unchanged since the save, or the archive's lines are not the ones the watcher saw then
        for m in mine:
            result.incomes.append({"action": "remove", **{k: _day(v) if k in ("starts", "ends", "as_of") else v for k, v in m.items()}})
        seq = max((m["seq"] for m in mine), default=-1) + 1
        for k, x in enumerate(sorted(json.loads(by_day[days[-1]]["incomes_json"]), key=lambda x: -x["yearly"])):
            result.incomes.append({"action": "add", "club_uid": target, "seq": seq + k, **{c: x[c] for c in INCOME_ROW[2:8]},
                                   "as_of": days[-1]})


COUNTED = (0, 1, 2)  # fm_save Goal kinds that count: normal, own goal, penalty (3 not counted, 4/5 shoot-out kicks)
GOAL_ROW = ("fixture_id", "seq", "scorer_uid", "side", "minute", "added_time", "kind", "assist_uid")


def _plan_match_details(connection: Connection, live: sqlite3.Connection, branch: int, result: Plan) -> None:
    from app.models.world import ADVANCED_PLAYER_FIGURES, MATCH_PLAYER_FIGURES

    filled = {s["id"]: s for s in result.scores}
    span = (branch, result.since, result.live_date)
    goals, players = defaultdict(list), defaultdict(list)
    for r in live.execute("select * from goals where branch = ? and match_date >= ? and match_date < ? order by seq", span):
        goals[(r["home_uid"], r["away_uid"], r["match_date"])].append(r)
    for r in live.execute("select * from match_players where branch = ? and match_date >= ? and match_date < ? order by side, seq", span):
        players[(r["home_uid"], r["away_uid"], r["match_date"])].append(r)
    for key in goals.keys() | players.keys():
        home, away, day = key
        f = connection.execute(text("select id, home_goals, away_goals, home_goals_after_extra_time, away_goals_after_extra_time"
                                    " from fixtures where date = :d and home_uid = :h and away_uid = :a"), {"d": day, "h": home, "a": away}).first()
        if f is None:
            continue
        score = filled.get(f.id) or f._asdict()
        if score["home_goals"] is None:
            continue
        final = (score["home_goals_after_extra_time"] if score["home_goals_after_extra_time"] is not None else score["home_goals"],
                 score["away_goals_after_extra_time"] if score["away_goals_after_extra_time"] is not None else score["away_goals"])
        if goals.get(key) and not connection.execute(text("select 1 from goals where fixture_id = :f"), {"f": f.id}).first():
            listed = goals[key]
            gives_score = tuple(sum(g["side"] == s and g["kind"] in COUNTED for g in listed) for s in (0, 1)) == final
            if gives_score:
                result.goals += [{"fixture_id": f.id, "seq": g["seq"], "scorer_uid": g["scorer_uid"],
                                  "side": g["side"], "minute": g["minute"], "added_time": g["added_time"], "kind": g["kind"],
                                  "assist_uid": None} for g in listed]
            else:
                result.goals_waiting += 1
        if players.get(key) and not connection.execute(text("select 1 from match_players where fixture_id = :f"), {"f": f.id}).first():
            for r in players[key]:
                s = json.loads(r["stats_json"])
                if r["person_uid"] is None and not s.get("played"):
                    continue  # an empty slot
                start, end = fm_save.position_name(s.get("start_slot") or 0), fm_save.position_name(s.get("end_slot") or 0)
                keeper = "GK" in (start, end) or bool(sum(s.get(k) or 0 for k in ("saves_held", "saves_parried", "saves_tipped", "goals_conceded")))
                keeper_xg = keeper or bool(s.get("xg_faced") or s.get("xg_on_target_faced"))
                result.match_players.append({
                    **{k: s.get(k) for k in ADVANCED_PLAYER_FIGURES},
                    **{k: s.get(k) or 0 for k in MATCH_PLAYER_FIGURES}, "fixture_id": f.id, "side": r["side"], "seq": r["seq"],
                    "person_uid": r["person_uid"], "played": int(bool(s.get("played"))),
                    "rating": s.get("rating") or None, "distance": s.get("distance") or None, "xg": round(s.get("xg") or 0, 3),
                    "shirt_number": s.get("shirt_number") or None, "xa": s.get("xa"),
                    "xg_faced": s.get("xg_faced") if keeper_xg else None, "xg_on_target_faced": s.get("xg_on_target_faced") if keeper_xg else None,
                    "start_position": start, "end_position": end, "as_of": result.live_date})


PERSON_STATUSES = ("player", "player_staff", "filler", "staff", "referee", "journalist", "agent", "history", "other")
CLUB_STATUSES = ("loaded", "playing", "shell")


def _plan_statuses(connection: Connection, live: sqlite3.Connection, branch: int, result: Plan) -> None:
    if live.execute("select 1 from sqlite_master where name = 'person_status'").fetchone():
        game = dict(live.execute("select person_uid, status from person_status m where branch = ? and first_seen = (select max(first_seen)"
                                 " from person_status where person_uid = m.person_uid and branch = ? and first_seen <= ?)",
                                 (branch, branch, result.live_date)))
        for uid, old in connection.execute(text("select fm_uid, status from people")):
            new = game.get(uid)
            if new is not None and new != old:
                result.person_statuses.append((uid, old, new))
    newest_money = connection.execute(text("select max(game_date) from club_finances")).scalar()
    newest_money = max(filter(None, [str(newest_money)[:10] if newest_money else None, *(f["game_date"] for f in result.finances)]), default=None)
    loaded = {r[0] for r in connection.execute(text("select club_uid from club_finances where game_date = :d"), {"d": newest_money})}
    loaded |= {f["club_uid"] for f in result.finances if f["game_date"] == newest_money}
    year_ago = (date.fromisoformat(result.live_date) - timedelta(days=365)).isoformat()
    playing = {r[0] for r in connection.execute(text(
        "select distinct t.club_uid from fixtures f join teams t on t.fm_uid in (f.home_uid, f.away_uid)"
        " where f.date > :a and f.date <= :d and t.club_uid is not null"), {"a": year_ago, "d": result.live_date})}
    for uid, old in connection.execute(text("select fm_uid, status from clubs")):
        new = "loaded" if uid in loaded else "playing" if uid in playing else "shell"
        if new != old:
            result.club_statuses.append((uid, old, new))


CONTRACT_DATES = ("signed", "joined", "expires")


def _plan_contracts(connection: Connection, live: sqlite3.Connection, branch: int, result: Plan) -> None:
    nations = {r[0] for r in connection.execute(text("select fm_uid from nations"))}
    game = [r for r in live.execute("select * from contracts where branch = ? and last_seen = ?", (branch, result.live_date))
            if (r["linked"] or r["team_uid"] in nations) and r["job"]]  # no job: a half-read contract (27 Nov 2064: wage 1,814,554,072)
    have = {(r.person_uid, r.team_uid, r.wage): r for r in connection.execute(
        text("select person_uid, team_uid, wage, signed, joined, expires, as_of from contracts"))}
    people = _known(connection, "people", {r["person_uid"] for r in game})
    for r in game:
        key = (r["person_uid"], r["team_uid"], r["wage"])
        old = have.get(key)
        if old is None:
            if r["person_uid"] in people:
                result.contracts.append({"person_uid": key[0], "team_uid": key[1], "wage": key[2], "job": r["job"],
                                         **{d: r[d] for d in CONTRACT_DATES}, "happiness": None,
                                         "first_seen": r["first_seen"], "as_of": result.live_date})
            continue
        dates = {d: (_day(getattr(old, d)) or r[d]) for d in CONTRACT_DATES}
        if _day(old.as_of) < result.live_date or any(_day(getattr(old, d)) is None and r[d] for d in CONTRACT_DATES):
            result.contract_refreshes.append({"person_uid": key[0], "team_uid": key[1], "wage": key[2], "as_of": result.live_date,
                                              **dates, "old": [_day(old.as_of), *(_day(getattr(old, d)) for d in CONTRACT_DATES)]})


MOOD_FIELDS = ("morale", "happiness", "sharpness", "fatigue", "condition")
MOOD_RANGES = {"morale": (1, 20), "happiness": (-100, 100), "sharpness": (0, 10_000), "fatigue": (-500, 1_000), "condition": (0, 10_000)}


def _plan_moods(connection: Connection, live: sqlite3.Connection, branch: int, result: Plan) -> None:
    game = {r["person_uid"]: r for r in live.execute(
        "select * from person_moods m where branch = ? and game_date = (select max(game_date) from person_moods"
        " where person_uid = m.person_uid and branch = ? and game_date <= ?)", (branch, branch, result.live_date))}
    status = dict(connection.execute(text("select fm_uid, status from people where status is not null")).all())
    have = {r.person_uid: r for r in connection.execute(text(f"select person_uid, {', '.join(MOOD_FIELDS)}, as_of from person_moods"))}
    for uid, r in game.items():
        if uid not in status:
            continue
        kept = MOOD_FIELDS if status[uid] == "player" else ("happiness",)
        new = {f: r[f] if f in kept and r[f] is not None and MOOD_RANGES[f][0] <= r[f] <= MOOD_RANGES[f][1] else None for f in MOOD_FIELDS}
        old = have.get(uid)
        if old is None:
            if any(v is not None for v in new.values()):
                result.moods.append({"action": "add", "person_uid": uid, **new, "as_of": result.live_date})
            continue
        if status[uid] != "player":  # only happiness is the game's; the rest stays as it is
            new.update({f: getattr(old, f) for f in MOOD_FIELDS if f != "happiness"})
        if new["happiness"] is None:
            new["happiness"] = old.happiness
        if any(new[f] != getattr(old, f) for f in MOOD_FIELDS) or _day(old.as_of) < result.live_date:
            result.moods.append({"action": "change", "person_uid": uid, **new, "as_of": result.live_date,
                                 "old": [*(getattr(old, f) for f in MOOD_FIELDS), _day(old.as_of)]})


PLAYER_FIELDS = ("team_uid", "reputation_home", "reputation_current", "reputation_world", "current_ability", "potential_ability")
SNAPSHOT_ATTRIBUTES = {
    "Crossing": "crossing", "Dribbling": "dribbling", "Finishing": "finishing", "Heading": "heading", "Long Shots": "long_shots",
    "Marking": "marking", "Off The Ball": "off_the_ball", "Passing": "passing", "Penalty Taking": "penalty_taking", "Tackling": "tackling",
    "Vision": "vision", "Anticipation": "anticipation", "Decisions": "decisions", "Positioning": "positioning", "First Touch": "first_touch",
    "Technique": "technique", "Flair": "flair", "Corners": "corners", "Teamwork": "teamwork", "Work Rate": "work_rate",
    "Long Throws": "long_throws", "Acceleration": "acceleration", "Free Kick Taking": "free_kicks", "Strength": "strength",
    "Stamina": "stamina", "Pace": "pace", "Jumping Reach": "jumping_reach", "Leadership": "leadership", "Balance": "balance",
    "Bravery": "bravery", "Aggression": "aggression", "Agility": "agility", "Natural Fitness": "natural_fitness",
    "Determination": "determination", "Composure": "composure", "Concentration": "concentration"}
PERSON_TRAITS = {"Adaptability": "adaptability", "Ambition": "ambition", "Loyalty": "loyalty", "Pressure": "pressure",
                 "Professionalism": "professionalism", "Sportsmanship": "sportsmanship", "Temperament": "temperament"}  # 1-20 as stored
HIDDEN_ATTRIBUTES = {"Dirtiness": "dirtiness", "Consistency": "consistency", "Important Matches": "important_matches",
                     "Injury Proneness": "injury_proneness", "Versatility": "versatility"}  # 1-100, shown 1-20
EXPORT_POSITIONS = ("pos_gk", "pos_sw", "pos_dl", "pos_dc", "pos_dr", "pos_dm", "pos_ml", "pos_mc", "pos_mr", "pos_aml", "pos_amc",
                    "pos_amr", "pos_st", "pos_wbl", "pos_wbr")  # fm_save.POSITION_CODES' order, 1-20
SNAPSHOT_COMPARED = ("height_cm", "weight_kg", "attributes", "positions", "left_foot", "right_foot", "traits", "preferred_moves")
SNAPSHOT_COLUMNS = SNAPSHOT_COMPARED + ("caps", "international_goals", "u21_caps", "u21_goals")


def _snapshot(v: dict) -> dict:
    """A player_snapshots row (its compared part) from one export row, converted as the importer converts a save's."""
    show = fm_save.display_value
    bits = int(v["traits"] or 0)
    moves = None if bin(bits).count("1") > fm_save.MAX_PREFERRED_MOVES else \
        [name for number, name in enumerate(fm_save.PREFERRED_MOVES) if name and bits >> number & 1]
    snapshot = {"height_cm": int(v["height_cm"]), "weight_kg": int(v["weight_kg"]),
                "attributes": {name: show(int(v[c])) for name, c in SNAPSHOT_ATTRIBUTES.items()},
                "positions": dict(zip(fm_save.POSITION_CODES, (int(v[c]) for c in EXPORT_POSITIONS))),
                "left_foot": show(int(v["left_foot"])), "right_foot": show(int(v["right_foot"])),
                "traits": {**{name: int(v[c]) for name, c in PERSON_TRAITS.items()}, **{name: show(int(v[c])) for name, c in HIDDEN_ATTRIBUTES.items()}},
                "preferred_moves": moves}
    if 1 <= int(v.get("controversy") or 0) <= 20:  # u8 at person-241, read from 15 Dec 2026 (rows before have none)
        snapshot["traits"]["Controversy"] = int(v["controversy"])
    return snapshot


def _plan_player_values(connection: Connection, live: sqlite3.Connection, branch: int, result: Plan) -> None:
    newest_day = connection.execute(text("select max(game_date) from saves")).scalar()
    day_save = connection.execute(text("select id from saves where file_name = :f"), {"f": SYNC_SAVE + result.live_date}).scalar()
    result.new_day = day_save is None and (newest_day is None or _day(newest_day) < result.live_date)
    if not live.execute("select 1 from sqlite_master where name = 'meta'").fetchone():
        return
    names = live.execute("select value from meta where key = 'player_values_columns'").fetchone()
    if names is None:
        return
    columns = names[0].split("\t")
    rows = {uid: dict(zip(columns, tsv.split("\t"))) for uid, tsv in live.execute(
        "select person_uid, values_tsv from player_values m where branch = ? and game_date = (select max(game_date) from player_values"
        " where person_uid = m.person_uid and branch = ? and game_date <= ?)", (branch, branch, result.live_date))}
    people = {r.fm_uid: r for r in connection.execute(text(
        f"select fm_uid, {', '.join(PLAYER_FIELDS)} from people where status in ('player', 'player_staff')"))}
    club_of = dict(connection.execute(text("select fm_uid, club_uid from teams")).all())
    newest = {}
    for r in connection.execute(text(
            f"select person_uid, save_id, {', '.join(SNAPSHOT_COLUMNS)} from (select ps.*, row_number() over (partition by ps.person_uid"
            " order by s.game_date desc) n from player_snapshots ps join saves s on s.id = ps.save_id) where n = 1")).mappings():
        newest[r["person_uid"]] = r
    for uid, v in rows.items():
        person = people.get(uid)
        if person is None:
            continue
        team, playing = int(v["team_uid"] or 0), int(v.get("playing_team_uid") or v["team_uid"] or 0)
        new_team = None if team == 0 else playing if club_of.get(playing) != club_of.get(team) and playing in club_of else team
        if new_team is not None and new_team not in club_of:
            result.teams_waiting += 1
            new_team = person.team_uid
        new = {"team_uid": new_team, "reputation_home": int(v["home_reputation"]), "reputation_current": int(v["current_reputation"]),
               "reputation_world": int(v["world_reputation"]), "current_ability": int(v["current_ability"]),
               "potential_ability": int(v.get("potential_ability") or 0)}
        for k in PLAYER_FIELDS[1:4]:
            if not 0 <= new[k] <= 10_000:
                new[k] = getattr(person, k)
        if not 1 <= new["current_ability"] <= 200:
            new["current_ability"] = person.current_ability
        if not 1 <= new["potential_ability"] <= 200:  # rows read before 15 Dec 2026 have none
            new["potential_ability"] = person.potential_ability
        if any(new[k] != getattr(person, k) for k in PLAYER_FIELDS):
            result.player_updates.append({"person_uid": uid, **new, "old": [getattr(person, k) for k in PLAYER_FIELDS]})
        try:
            snap = _snapshot(v)
        except (KeyError, ValueError):
            continue
        last = newest.get(uid)
        if last is not None:
            seen = {k: json.loads(last[k]) if isinstance(last[k], str) and k in ("attributes", "positions", "traits", "preferred_moves") else last[k]
                    for k in SNAPSHOT_COLUMNS}
            mine = {k: snap[k] for k in SNAPSHOT_COMPARED}
            theirs = {k: seen[k] for k in SNAPSHOT_COMPARED}
            if "Controversy" not in snap["traits"]:  # rows read before 15 Dec 2026 have none
                theirs["traits"] = {k: x for k, x in (theirs["traits"] or {}).items() if k != "Controversy"}
            if mine == theirs:
                continue
            if "Controversy" not in snap["traits"] and "Controversy" in (seen["traits"] or {}):
                snap["traits"]["Controversy"] = seen["traits"]["Controversy"]
            snap.update({k: seen[k] for k in ("caps", "international_goals", "u21_caps", "u21_goals")})
        else:
            snap.update(caps=None, international_goals=None, u21_caps=None, u21_goals=None)
        replaced = None
        if day_save is not None and last is not None and last["save_id"] == day_save:
            replaced = [last[k] for k in SNAPSHOT_COLUMNS]
        result.snapshots.append({"person_uid": uid, **snap, "old": replaced})


def refresh_seasons(connection, day, log):
    from app.services.season_from_reports import fill_current_seasons

    return fill_current_seasons(connection, date.fromisoformat(str(day)), undo_log=log)


def undo_season(connection, values):
    from app.models.world import WorldPlayerSeason
    table = WorldPlayerSeason.__table__
    connection.execute(text("""delete from player_seasons where person_uid=:p and team_uid=:t
        and season_start=:s and kind=:k and seq=:n"""), dict(zip(("p","t","s","k","n"), values[:5])))
    if values[5]:
        names = [col.name for col in table.columns]
        connection.execute(text(f"insert into player_seasons ({','.join(names)}) values "
                                f"({','.join(':'+name for name in names)})"), values[5])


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
        for f in result.feelings:
            table, other = f["table"], FEELINGS[f["table"]]
            key = [f["person_uid"], f[other], f["likes"]]
            where = f"person_uid = :person_uid and {other} = :{other} and likes = :likes"
            if f["action"] == "add":
                connection.execute(text(f"insert into {table} (person_uid, {other}, likes, reason, level, as_of)"
                                        f" values (:person_uid, :{other}, :likes, :reason, :level, :as_of)"), f)
            elif f["action"] == "change":
                old = connection.execute(text(f"select reason, level, as_of from {table} where {where}"), f).one()
                connection.execute(text(f"update {table} set reason = :reason, level = :level, as_of = :as_of where {where}"), f)
                key += [old.reason, old.level, _day(old.as_of)]
            else:
                connection.execute(text(f"delete from {table} where {where}"), f)
                key += [f["reason"], f["level"], f["as_of"]]
            log.append((f"{table} {f['action']}", key))
        for c in result.concerns:
            where = "person_uid = :person_uid and seq = :seq"
            if c["action"] == "add":
                connection.execute(text(f"insert into person_concerns ({', '.join(CONCERN_ROW)}) values ({', '.join(':' + k for k in CONCERN_ROW)})"), c)
                key = [c["person_uid"], c["seq"]]
            elif c["action"] == "change":
                old = connection.execute(text(f"select {', '.join(CONCERN_FIELDS)}, as_of from person_concerns where {where}"), c).one()
                connection.execute(text(f"update person_concerns set {', '.join(f'{k} = :{k}' for k in CONCERN_FIELDS)}, as_of = :as_of"
                                        f" where {where}"), c)
                key = [c["person_uid"], c["seq"], *[_day(v) if hasattr(v, "isoformat") else v for v in old]]
            else:
                connection.execute(text(f"delete from person_concerns where {where}"), c)
                key = [c[k] for k in CONCERN_ROW]
            log.append((f"person_concerns {c['action']}", key))
        if result.finances:
            columns = ("club_uid", "game_date", "bank", "transfer_budget", "wage_budget", "yearly_income", "debt")
            connection.execute(text(f"insert into club_finances ({', '.join(columns)}) values ({', '.join(':' + c for c in columns)})"),
                               result.finances)
            log += [("club_finances", [r["club_uid"], r["game_date"]]) for r in result.finances]
        for r in result.incomes:
            if r["action"] == "remove":
                connection.execute(text("delete from club_incomes where club_uid = :club_uid and seq = :seq"), r)
                log.append(("club_incomes remove", [r[k] for k in INCOME_ROW]))
            else:
                connection.execute(text(f"insert into club_incomes ({', '.join(INCOME_ROW)}) values ({', '.join(':' + k for k in INCOME_ROW)})"), r)
                log.append(("club_incomes add", [r["club_uid"], r["seq"]]))
        if result.goals:
            connection.execute(text(f"insert into goals ({', '.join(GOAL_ROW)}) values ({', '.join(':' + k for k in GOAL_ROW)})"), result.goals)
            log += [("goals", [r["fixture_id"], r["seq"]]) for r in result.goals]
        if result.match_players:
            columns = list(result.match_players[0])
            connection.execute(text(f"insert into match_players ({', '.join(columns)}) values ({', '.join(':' + c for c in columns)})"),
                               result.match_players)
            log += [("match_players", [r["fixture_id"], r["side"], r["seq"]]) for r in result.match_players]
        for table, changes in (("people", result.person_statuses), ("clubs", result.club_statuses)):
            if changes:
                connection.execute(text(f"update {table} set status = :new where fm_uid = :uid"),
                                   [{"uid": u, "new": new} for u, _, new in changes])
                log += [(f"{table} status", [u, old]) for u, old, _ in changes]
        if result.contracts:
            columns = list(result.contracts[0])
            connection.execute(text(f"insert into contracts ({', '.join(columns)}) values ({', '.join(':' + c for c in columns)})"),
                               result.contracts)
            log += [("contracts add", [r["person_uid"], r["team_uid"], r["wage"]]) for r in result.contracts]
        if result.contract_refreshes:
            connection.execute(text("update contracts set as_of = :as_of, signed = :signed, joined = :joined, expires = :expires"
                                    " where person_uid = :person_uid and team_uid = :team_uid and wage = :wage"), result.contract_refreshes)
            log += [("contracts refresh", [r["person_uid"], r["team_uid"], r["wage"], *r["old"]]) for r in result.contract_refreshes]
        added = [m for m in result.moods if m["action"] == "add"]
        changed = [m for m in result.moods if m["action"] == "change"]
        columns = ("person_uid", *MOOD_FIELDS, "as_of")
        if added:
            connection.execute(text(f"insert into person_moods ({', '.join(columns)}) values ({', '.join(':' + c for c in columns)})"),
                               [{c: m[c] for c in columns} for m in added])
            log += [("person_moods add", [m["person_uid"]]) for m in added]
        if changed:
            connection.execute(text(f"update person_moods set {', '.join(f'{c} = :{c}' for c in columns[1:])} where person_uid = :person_uid"),
                               [{c: m[c] for c in columns} for m in changed])
            log += [("person_moods change", [m["person_uid"], *m["old"]]) for m in changed]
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
        if result.match_players:
            refresh_seasons(connection, result.live_date, log)
        if result.league_readings:
            from .player_season_totals import import_current
            result.league_added = import_current(connection, result.live_date, readings=result.league_readings, undo=log)
            result.league_readings.clear()
        if result.new_day:
            day_save = connection.execute(text("insert into saves (file_name, game_date, imported_at, counts) values (:f, :d, :at, null)"), {
                "f": SYNC_SAVE + result.live_date, "d": result.live_date, "at": datetime.now().isoformat(sep=" ")}).lastrowid
            log.append(("saves add", [day_save]))
        else:
            day_save = connection.execute(text("select id from saves where file_name = :f"), {"f": SYNC_SAVE + result.live_date}).scalar()
        if result.player_updates:
            connection.execute(text(f"update people set {', '.join(f'{k} = :{k}' for k in PLAYER_FIELDS)} where fm_uid = :person_uid"),
                               [{k: u[k] for k in ("person_uid", *PLAYER_FIELDS)} for u in result.player_updates])
            log += [("people values", [u["person_uid"], *u["old"]]) for u in result.player_updates]
        if result.snapshots and day_save is not None:
            rows = [{"person_uid": s["person_uid"], "save_id": day_save,
                     **{k: json.dumps(s[k]) if k in ("attributes", "positions", "traits", "preferred_moves") and s[k] is not None else s[k]
                        for k in SNAPSHOT_COLUMNS}} for s in result.snapshots]
            names = ("person_uid", "save_id") + SNAPSHOT_COLUMNS
            connection.execute(text(f"insert or replace into player_snapshots ({', '.join(names)}) values ({', '.join(':' + k for k in names)})"), rows)
            log += [("player_snapshots", [s["person_uid"], day_save, *(s["old"] or [])]) for s in result.snapshots]
        counts = result.counts() | {"newest import": str(connection.execute(text(f"select max(imported_at) from saves where {IMPORTS}")).scalar())}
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
    "player_league_totals": ("delete from player_league_totals where person_uid=:k0 and team_uid=:k1 "
                             "and competition_uid=:k2 and season_start=:k3 and as_of=:k4"),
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
    "person_concerns add": "delete from person_concerns where person_uid = :k0 and seq = :k1",
    "person_concerns change": "update person_concerns set " + ", ".join(f"{c} = :k{i + 2}" for i, c in enumerate(CONCERN_FIELDS + ("as_of",)))
                              + " where person_uid = :k0 and seq = :k1",
    "person_concerns remove": f"insert into person_concerns ({', '.join(CONCERN_ROW)}) values ({', '.join(f':k{i}' for i in range(len(CONCERN_ROW)))})",
}
UNDO["saves add"] = "delete from saves where id = :k0"
UNDO["people values"] = ("update people set team_uid = :k1, reputation_home = :k2, reputation_current = :k3, reputation_world = :k4,"
                         " current_ability = :k5, potential_ability = :k6 where fm_uid = :k0")
UNDO["person_moods add"] = "delete from person_moods where person_uid = :k0"
UNDO["person_moods change"] = ("update person_moods set morale = :k1, happiness = :k2, sharpness = :k3, fatigue = :k4, condition = :k5,"
                               " as_of = :k6 where person_uid = :k0")
UNDO["contracts add"] = "delete from contracts where person_uid = :k0 and team_uid = :k1 and wage = :k2"
UNDO["contracts refresh"] = ("update contracts set as_of = :k3, signed = :k4, joined = :k5, expires = :k6"
                             " where person_uid = :k0 and team_uid = :k1 and wage = :k2")
UNDO["people status"] = "update people set status = :k1 where fm_uid = :k0"
UNDO["clubs status"] = "update clubs set status = :k1 where fm_uid = :k0"
UNDO["goals"] = "delete from goals where fixture_id = :k0 and seq = :k1"
UNDO["match_players"] = "delete from match_players where fixture_id = :k0 and side = :k1 and seq = :k2"
UNDO["club_finances"] = "delete from club_finances where club_uid = :k0 and game_date = :k1"
UNDO["club_incomes add"] = "delete from club_incomes where club_uid = :k0 and seq = :k1"
UNDO["club_incomes remove"] = f"insert into club_incomes ({', '.join(INCOME_ROW)}) values ({', '.join(f':k{i}' for i in range(len(INCOME_ROW)))})"
for _table, _other in FEELINGS.items():
    _where = f"person_uid = :k0 and {_other} = :k1 and likes = :k2"
    UNDO[f"{_table} add"] = f"delete from {_table} where {_where}"
    UNDO[f"{_table} change"] = f"update {_table} set reason = :k3, level = :k4, as_of = :k5 where {_where}"
    UNDO[f"{_table} remove"] = f"insert into {_table} (person_uid, {_other}, likes, reason, level, as_of) values (:k0, :k1, :k2, :k3, :k4, :k5)"


def undo_last(engine: Engine) -> dict | None:
    """Take back the newest sync: delete exactly the rows it added and empty exactly the scores it filled."""
    with engine.begin() as connection:
        last = last_sync(connection)
        if last is None:
            return None
        imported = connection.execute(text(f"select max(imported_at) from saves where {IMPORTS}")).scalar()
        if str(imported) != last["counts"].get("newest import"):
            raise ValueError("A save was imported after that sync: its rows may be the save's own now, so it stays.")
        for table, key in connection.execute(text("select table_name, row_key from live_sync_rows where sync_id = :s order by rowid desc"),
                                             {"s": last["id"]}).all():
            values = json.loads(key)
            if table == "season refresh":
                undo_season(connection, values)
                continue
            if table == "player_snapshots":  # a new snapshot goes; one it replaced (a second sync of the same day) comes back
                connection.execute(text("delete from player_snapshots where person_uid = :p and save_id = :s"), {"p": values[0], "s": values[1]})
                if len(values) > 2:
                    names = ("person_uid", "save_id") + SNAPSHOT_COLUMNS
                    connection.execute(text(f"insert into player_snapshots ({', '.join(names)}) values ({', '.join(':' + k for k in names)})"),
                                       dict(zip(names, values)))
                continue
            connection.execute(text(UNDO[table]), {f"k{i}": v for i, v in enumerate(values)})
        connection.execute(text("delete from live_sync_rows where sync_id = :s"), {"s": last["id"]})
        connection.execute(text("delete from live_syncs where id = :s"), {"s": last["id"]})
    return last
