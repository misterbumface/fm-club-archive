"""Current league totals in FM24 player_stats.dat. Never allocate a season total to a match."""

from collections import Counter, defaultdict
from datetime import date
import hashlib
import re
import struct

# Relative to the passes attempted counter in a 139-byte competition record.
# The same space used for tackles/headers can carry keeper figures. Skip those
# four checks for keepers. Never source their duel stats from those bytes.
CHECKS = {
    "passes": 0,
    "passes_completed": 2,
    "tackles": 4,
    "tackles_won": 6,
    "headers": 8,
    "headers_won": 10,
    "dribbles": 12,
    "fouls": 14,
    "shots": 18,
    "shots_on_target": 20,
    "key_passes": 46,
    "interceptions": 52,
    "clear_cut_chances": 54,
    "clearances": 68,
    "crosses": 104,
    "crosses_completed": 106,
}
FIELDS = {
    "fouls_drawn": 16,
    "offsides": 40,
    "possession_lost": 60,
    "possession_won": 62,
    "sprints": 88,
    "progressive_passes": 92,
    "pressures_completed": 96,
    "open_play_key_passes": 98,
    "defensive_shot_blocks": 108,
}
DUELS = {"tackles", "tackles_won", "headers", "headers_won"}


def decode_record(data):
    """Both readers supply nine appearance bytes and 110 competition bytes."""
    if not isinstance(data, bytes) or len(data) != 119:
        return None
    rating, minutes, starts, subs, rated, goals, assists = struct.unpack_from("<HH5B", data)
    if not (
        starts + subs > 0 and 0 <= minutes <= 120 * (starts + subs) and rated <= starts + subs and rating <= rated * 100
    ):
        return None
    values = {k: struct.unpack_from("<H", data, 9 + off)[0] for k, off in (CHECKS | FIELDS).items()}
    values.update(
        starts=starts,
        subs=subs,
        goals=goals,
        assists=assists,
        rated=rated,
        minutes=minutes,
        rating_total=rating,
        xa=struct.unpack_from("<H", data, 75)[0] / 100,
    )
    return values


def league_records(data, people, wanted):
    """Use the save's internal person numbers. Never match a player by name or by stats alone."""
    if data[:8] != b"\x03\x01tad.\x0f\x00":
        raise ValueError("Unexpected FM24 player_stats.dat header")
    found = defaultdict(list)
    # Friendly slot at +21, either one absent byte or one complete record.
    # League is the next slot. A missing league slot must not be skipped.
    for m in re.finditer(rb"(?=\x01(.{4}).{16}(?:\x01\x06|\x00\x01\x06))", data, re.S):
        uid = people.get(int.from_bytes(m[1], "little"))
        if uid not in wanted:
            continue
        j = m.start() + 21
        j += 1 if data[j] == 0 else 139
        if data[j : j + 2] != b"\x01\x06" or j + 139 > len(data):
            continue
        values = decode_record(data[j + 2 : j + 11] + data[j + 27 : j + 137])
        if values is None:
            continue
        found[uid].append(values)
    return {uid: recs[0] for uid, recs in found.items() if len(recs) == 1}


def compare(row, record):
    if not record:
        return "no unique league record"
    if (row["starts"], row["apps"] - row["starts"]) != (record["starts"], record["subs"]):
        return "appearance split differs"
    checks = set(CHECKS) | {"goals", "assists"}
    if row["keeper"]:
        checks -= DUELS
    if any(row[k] != record[k] for k in checks):
        return "match totals differ"
    for k in FIELDS:
        if row[k] is not None and (record[k] < row[k] or (row["n_" + k] == row["apps"] and record[k] != row[k])):
            return "advanced counts differ"
    # The save accumulates expected figures in hundredths. Keep the more
    # precise match sum for complete samples.
    if row["xa"] is not None:
        gap = record["xa"] - row["xa"]
        if gap < -0.00551 * row["apps"] or (row["n_xa"] == row["apps"] and gap > 0.00551 * row["apps"]):
            return "xA differs"
    return "verified"


def match_rows(db, start, end, leagues):
    columns = [f"sum(m.{k}) as {k}" for k in (*CHECKS, *FIELDS, "goals", "assists", "xa")]
    columns += [f"count(m.{k}) as n_{k}" for k in (*FIELDS, "xa")]
    q = f"""select m.person_uid, f.competition_uid, case m.side when 0 then f.home_uid else f.away_uid end team_uid,
              count(*) apps, sum(coalesce(m.minute_on,0)=0) starts, max(m.end_position='GK' or m.start_position='GK') keeper,
              {",".join(columns)}
            from fixtures f join match_players m on f.id=m.fixture_id
            where f.date between ? and ? and f.competition_uid in ({",".join("?" for _ in leagues)})
              and f.home_goals is not null and f.away_goals is not null and m.played and m.person_uid is not null
            group by 1,2,3"""
    cursor = db.execute(q, (start, end, *leagues))
    names = [c[0] for c in cursor.description]
    return [dict(zip(names, r)) for r in cursor]


def reconcile(db, data, people, start, end, leagues):
    rows = match_rows(db, start, end, leagues)
    records = league_records(data, people, {r["person_uid"] for r in rows})
    return reconcile_rows(rows, records)


def reconcile_rows(rows, records):
    seen = Counter()
    for r in rows:
        rec = records.get(r["person_uid"])
        r["status"] = compare(r, rec)
        if r["status"] == "verified":
            seen[r["person_uid"]] += 1
    for r in rows:
        uid = r["person_uid"]
        if seen[uid] > 1:
            r["status"] = "ambiguous team"
        yield r, records[uid] if r["status"] == "verified" else None


METRICS = (*FIELDS, "xa")
COLUMNS = (
    "person_uid",
    "team_uid",
    "competition_uid",
    "season_start",
    "as_of",
    "source_sha256",
    "starts",
    "subs",
    "minutes",
    "rated",
    "rating_total",
    *METRICS,
)


def write(db, rows, start, end, digest):
    inserted = []
    db.execute(f"""create table if not exists player_league_totals (
        person_uid integer not null, team_uid integer not null, competition_uid integer not null,
        season_start text not null, as_of text not null, source_sha256 text not null,
        starts integer, subs integer, minutes integer, rated integer, rating_total integer,
        {",".join(k + " integer" for k in FIELDS)}, xa real,
        primary key(person_uid,team_uid,competition_uid,season_start,as_of))""")
    for row, rec in rows:
        if not rec:
            continue
        values = {**row, **rec, "season_start": start, "as_of": end, "source_sha256": digest}
        args = tuple(values[k] for k in COLUMNS)
        existing = db.execute(
            f"""select {",".join(COLUMNS)} from player_league_totals
            where person_uid=? and team_uid=? and competition_uid=? and season_start=? and as_of=?""",
            args[:5],
        ).fetchone()
        if existing:
            if tuple(existing)[6:] != args[6:]:
                raise ValueError(f"Conflicting snapshot for {row['person_uid']}")
            continue
        db.execute(
            f"insert into player_league_totals ({','.join(COLUMNS)}) values ({','.join('?' for _ in args)})", args
        )
        inserted.append(args[:5])
    return inserted


def import_current(connection, day, *, saved=None, people=None, readings=None, undo=None, preview=False):
    """Run after match rows are in the same transaction. Use only this season."""
    db = connection.connection.driver_connection
    day = date.fromisoformat(str(day)[:10])
    summer = date(day.year - (day.month < 7), 7, 1)
    calendar = date(day.year, 1, 1)
    leagues = defaultdict(list)
    for uid, label in db.execute("""select c.fm_uid,
            (select season_label from competition_editions e where e.competition_uid=c.fm_uid
             order by year desc limit 1) from competitions c where c.scope='league'"""):
        leagues[calendar if label and "/" not in label else summer].append(uid)
    rows = []
    for start, ids in leagues.items():
        for row in match_rows(db, str(start), str(day), ids):
            row["start"] = start
            rows.append(row)
    wanted = {r["person_uid"] for r in rows}
    if saved is not None:
        records = league_records(saved, people, wanted)
        digest = hashlib.sha256(saved).hexdigest()
    else:
        records = {}
        h = hashlib.sha256()
        for uid, data in sorted(readings.items()):
            if uid in wanted and (rec := decode_record(data)):
                records[uid] = rec
                h.update(struct.pack("<Q", uid) + data)
        digest = h.hexdigest()
    grouped = defaultdict(list)
    for row, rec in reconcile_rows(rows, records):
        if rec:
            grouped[row["start"]].append((row, rec))
    if preview:
        existing = set()
        if db.execute("select 1 from sqlite_master where name='player_league_totals'").fetchone():
            existing = {
                tuple(r)
                for r in db.execute(
                    "select person_uid,team_uid,competition_uid,season_start from player_league_totals where as_of=?",
                    (str(day),),
                )
            }
        return sum(
            (r["person_uid"], r["team_uid"], r["competition_uid"], str(start)) not in existing
            for start, pairs in grouped.items()
            for r, _ in pairs
        )
    count = 0
    for start, pairs in grouped.items():
        keys = write(db, pairs, str(start), str(day), digest)
        count += len(keys)
        if undo is not None:
            undo.extend(("player_league_totals", list(key)) for key in keys)
    return count
