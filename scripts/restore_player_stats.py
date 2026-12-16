"""Recover missing player figures from overlapping FM saves. Dry run unless --apply."""

import argparse
import sqlite3
from pathlib import Path

from app.models.world import ADVANCED_PLAYER_FIGURES
from app.services.save_import import _keeper_xg
from app.services.fm_save import FmSave, read_match_reports

# Exact ordered signature of every played appearance, on both sides.
KEY = ("side", "seq", "distance", "rating", "passes_completed", "goals", "minute_on", "minute_off")
FIELDS = (*ADVANCED_PLAYER_FIGURES, "xa", "xg_faced", "xg_on_target_faced")


def records(paths):
    found = {}
    for path in paths:
        with FmSave(path) as save:
            for report in read_match_reports(save.read("match_stats_cfg.dat")):
                players = [
                    (side, seq, p)
                    for side, team in enumerate((report.home, report.away))
                    for seq, p in enumerate(team.players)
                    if p.played
                ]
                if any(sum(s == side and p.distance > 0 for s, _, p in players) < 10 for side in (0, 1)):
                    continue
                key = tuple(
                    (s, i, p.distance or None, p.rating, p.passes_completed, p.goals, p.minute_on, p.minute_off)
                    for s, i, p in players
                )
                values = tuple(
                    tuple(getattr(p, name) for name in ADVANCED_PLAYER_FIGURES) + (p.xa, *_keeper_xg(p).values())
                    for _, _, p in players
                )
                entry = (report.minutes, report.stadium, values)
                if found.setdefault(key, entry) != entry:
                    found[key] = None
    return found


def recover(db, found, apply=False):
    from itertools import groupby

    present = {r[1] for r in db.execute("pragma table_info(match_players)")}
    rows = db.execute(
        f"select fixture_id,{','.join(KEY)} from match_players where played>0 order by fixture_id,side,seq"
    )
    matches = {}
    for fid, group in groupby(rows, lambda r: r[0]):
        key = tuple(r[1:] for r in group)
        if found.get(key):
            matches[key] = None if key in matches else fid
    updates = [
        (*v, fid, *k[:2])
        for key, fid in matches.items()
        if fid is not None
        for k, v in zip(key, found[key][2], strict=True)
    ]
    print(sum(fid is not None for fid in matches.values()), "matched fixtures,", len(updates), "appearances")
    if apply and updates:
        for field in ADVANCED_PLAYER_FIGURES:
            if field not in present:
                db.execute(f"alter table match_players add column {field} INTEGER")
        # Watcher-only matches can lack the duration. Never assume a cup tie lasted 90 minutes.
        db.executemany(
            """insert into match_reports(fixture_id, minutes, stadium, as_of)
               select ?, ?, ?, max(as_of) from match_players where fixture_id=?
               on conflict(fixture_id) do nothing""",
            [(fid, *found[key][:2], fid) for key, fid in matches.items() if fid is not None],
        )
        sets = ",".join(f"{f}=coalesce({f},?)" for f in FIELDS)
        db.executemany(f"update match_players set {sets} where fixture_id=? and side=? and seq=?", updates)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("world", type=Path)
    parser.add_argument("saves", type=Path, nargs="+")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    reports = records(args.saves)
    with sqlite3.connect(args.world.resolve().as_uri() + ("?mode=rw" if args.apply else "?mode=ro"), uri=True) as db:
        db.execute("begin immediate" if args.apply else "begin")
        recover(db, reports, args.apply)
