"""Fill only missing advanced fields from verified MatchLab captures and FM reports.

Run with PYTHONPATH=. and explicit inclusive dates and league IDs. Dry run by
default. Never create fixtures or reports (sync Undo owns live lineups).
"""

import argparse
from collections import Counter
from datetime import date
import hashlib
from itertools import groupby
import json
from pathlib import Path
import re
import sqlite3

from app.services import fm_save
from app.services.save_import import _keeper_xg
from scripts.restore_player_stats import ADVANCED_PLAYER_FIGURES, FIELDS, KEY


def sources(index, saves, start, end, fixtures):
    seen = set()
    with index.open() as stream:
        for line in stream:
            item = json.loads(line)
            fid = item.get("fixture")
            if fid not in fixtures or fixtures[fid] != (item["date"], item["home"], item["away"]):
                continue
            sha = item["sha256"]
            if sha in seen:
                continue
            seen.add(sha)
            raw = (index.parents[2] / "entries" / (sha + ".bin")).read_bytes()
            if hashlib.sha256(raw).hexdigest() != sha:
                raise ValueError(f"Corrupt capture for {fid}")
            reports = fm_save.match_reports_from_stream(raw)
            if len(reports) == 1:
                yield fid, sha, reports[0]
    for path in saves:
        with fm_save.FmSave(path) as save:
            for report in fm_save.read_match_reports(save.read("match_stats_cfg.dat")):
                yield None, path.name, report
            for name in save.names():
                match = re.fullmatch(r"\d+_(\d+)(?:_\d+)?\.(apm|scm)", name)
                if not match:
                    continue
                packed = int(match[1])
                day = fm_save._date_from_day_of_year((packed >> 8) & 511, packed >> 17)
                if day and start <= day <= end:
                    for report in fm_save.match_reports_from_stream(save.read(name)):
                        yield None, path.name + "/" + name, report


def plan(db, index, saves, start, end, leagues):
    if start > end or not leagues:
        raise ValueError("Provide a date range and at least one league")
    cols = KEY + ("passes", "shots", "assists") + FIELDS
    rows = db.execute(
        f"""select f.id,f.date,f.home_uid,f.away_uid,{",".join("m." + k for k in cols)}
        from fixtures f join match_players m on f.id=m.fixture_id
        where f.date between ? and ? and f.competition_uid in ({",".join("?" for _ in leagues)})
        and f.home_goals is not null and f.away_goals is not null and m.played>0
        order by f.id, m.side, m.seq""",
        (start.isoformat(), end.isoformat(), *leagues),
    )
    fixtures, signatures, stored = {}, {}, {}
    for fid, group in groupby(rows, lambda r: r[0]):
        team = list(group)
        fixtures[fid] = team[0][1:4]
        key = tuple(r[4 : -len(FIELDS)] for r in team)
        signatures[key] = fid if key not in signatures else None
        stored[fid] = [r[-len(FIELDS) :] for r in team]

    found, conflicts, counts = {}, set(), Counter()
    for expected, src, report in sources(index, saves, start, end, fixtures):
        players = [
            (s, i, p) for s, t in enumerate((report.home, report.away)) for i, p in enumerate(t.players) if p.played
        ]
        if any(sum(s == side and p.distance > 0 for s, _, p in players) < 10 for side in (0, 1)):
            continue
        key = tuple(
            (
                s,
                i,
                p.distance or None,
                p.rating,
                p.passes_completed,
                p.goals,
                p.minute_on,
                p.minute_off,
                p.passes,
                p.shots,
                p.assists,
            )
            for s, i, p in players
        )
        fid = signatures.get(key)
        if fid is None or (expected is not None and expected != fid):
            continue
        values = [
            tuple(getattr(p, k) for k in ADVANCED_PLAYER_FIGURES) + (p.xa, *_keeper_xg(p).values())
            for _, _, p in players
        ]
        if found.setdefault(fid, (key, values, src))[1] != values:
            conflicts.add(fid)

    changes = []
    for fid, (key, values, source) in found.items():
        updates = []
        for row, old, new in zip(key, stored[fid], values, strict=True):
            fill = {}
            for field, a, b in zip(FIELDS, old, new, strict=True):
                if b is None:
                    continue
                if a is None:
                    fill[field] = b
                elif a == b or (field in ("xa", "xg_faced", "xg_on_target_faced") and abs(a - b) <= 0.000501):
                    counts["verified fields"] += 1
                else:
                    conflicts.add(fid)
                    counts["mismatch " + field] += 1
            if fill:
                updates.append((fid, *row[:2], fill, source))
        if fid not in conflicts:
            changes.extend(updates)
    counts["conflicting fixtures"] = len(conflicts)
    counts["matched fixtures"] = len(found)
    counts["changed fixtures"] = len({v[0] for v in changes})
    counts["changed appearances"] = len(changes)
    for _, _, _, fill, _ in changes:
        counts.update(fill.keys())
    return changes, counts


def apply(db, changes):
    for fid, side, seq, fill, _ in changes:
        if not set(fill) <= set(FIELDS):
            raise ValueError("Unknown field")
        sets = ",".join(f"{k}=coalesce({k},?)" for k in fill)
        cur = db.execute(
            f"update match_players set {sets} where fixture_id=? and side=? and seq=? and played>0",
            (*fill.values(), fid, side, seq),
        )
        if cur.rowcount != 1:
            raise ValueError("Lineup changed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("world", type=Path)
    parser.add_argument("index", type=Path)
    parser.add_argument("saves", nargs="*", type=Path)
    parser.add_argument("--start", type=date.fromisoformat, required=True)
    parser.add_argument("--end", type=date.fromisoformat, required=True)
    parser.add_argument("--leagues", type=int, nargs="+", required=True)
    parser.add_argument("--log", type=Path)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    with sqlite3.connect(args.world.resolve().as_uri() + ("?mode=rw" if args.apply else "?mode=ro"), uri=True) as db:
        db.execute("begin immediate" if args.apply else "begin")
        changes, counts = plan(db, args.index, args.saves, args.start, args.end, args.leagues)
        print(dict(counts))
        if args.log:
            with args.log.open("x") as out:
                for change in changes:
                    print(json.dumps(change), file=out)
        if args.apply:
            apply(db, changes)
