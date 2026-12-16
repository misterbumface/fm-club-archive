"""Match captured reports to their verified archive lineups."""

import hashlib
import json
from collections import Counter

from app.services import fm_save

COLUMNS = ("match_role", "start_role", "start_duty", "start_role_source")


def recover(db, index, apply=False, fixtures=None):
    counts = Counter()
    seen = set()
    proposed = {}
    for line in index.read_text().splitlines():
        item = json.loads(line)
        fid, sha = item.get("fixture"), item["sha256"]
        if not fid or (fid, sha) in seen or (fixtures is not None and fid not in fixtures):
            continue
        seen.add((fid, sha))
        if not db.execute(
            "select 1 from fixtures where id=? and date=? and home_uid=? and away_uid=?",
            (fid, item["date"], item["home"], item["away"]),
        ).fetchone():
            counts["fixture mismatch"] += 1
            continue
        raw = (index.parents[2] / "entries" / (sha + ".bin")).read_bytes()
        if hashlib.sha256(raw).hexdigest() != sha:
            raise ValueError(f"Corrupt entry for {fid}")
        if b"\x09\x08\x18\x02" not in raw:
            counts["no replay"] += 1
        reports = fm_save.match_reports_from_stream(raw)
        if len(reports) != 1:
            counts["no unique report"] += 1
            continue
        for side, team in enumerate((reports[0].home, reports[0].away)):
            stored = db.execute(
                """select seq,rating,passes,passes_completed,goals,minute_on,minute_off
                from match_players where fixture_id=? and side=? and played>0 order by seq""",
                (fid, side),
            ).fetchall()
            played = [(i, p) for i, p in enumerate(team.players) if p.played]
            if len(played) < 11 or stored != [
                (i, p.rating, p.passes, p.passes_completed, p.goals, p.minute_on, p.minute_off) for i, p in played
            ]:
                counts["unmatched lineup"] += 1
                continue
            key = fid, side
            val = [
                (p.match_role, p.start_role, p.start_duty, p.start_role_source, fid, side, i)
                for i, p in played
                if p.match_role or p.start_role
            ]
            if proposed.setdefault(key, val) != val:
                proposed[key] = None
    updates = [row for team in proposed.values() if team for row in team]
    counts.update(
        {
            "players": sum(bool(r[0]) for r in updates),
            "duties": sum(bool(r[2]) and r[0] == r[1] for r in updates),
            "personal": sum(r[3] == "personal" for r in updates),
            "conflicting XIs": sum(v is None for v in proposed.values()),
        }
    )

    if apply and updates:
        have = {r[1] for r in db.execute("pragma table_info(match_players)")}
        for name in COLUMNS:
            if name not in have:
                db.execute(f"alter table match_players add column {name} TEXT")
        db.executemany(
            """update match_players set match_role=?,start_role=?,start_duty=?,start_role_source=?
                       where fixture_id=? and side=? and seq=? and match_role is null and start_role is null""",
            updates,
        )

    return counts


def refresh_captured_roles(engine, index):
    """Fill verified roles for sync-owned rows. Undo removes the entire new lineup."""
    if not index.is_file():
        return
    with engine.begin() as conn:
        db = conn.connection.driver_connection
        fixtures = {
            r[0]
            for r in db.execute("""
            select distinct m.fixture_id from match_players m join fixtures f on f.id=m.fixture_id
            where m.match_role is null and m.start_role is null and m.played=1
            and f.date>=date((select max(game_date) from saves),'-31 days')
            and exists(select 1 from saves s where s.game_date=m.as_of and s.file_name like 'Sync from game %')
        """)
        }
        if fixtures:
            return recover(db, index, True, fixtures)
