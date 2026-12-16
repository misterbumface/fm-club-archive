"""Read one current-season FM24 snapshot. Only exact league matches enter the archive."""

import argparse
import csv
from collections import Counter
from datetime import date
import hashlib
from pathlib import Path
import sqlite3

from app.services import fm_save
from app.services.player_season_totals import METRICS, reconcile, write


def export(db, rows, path, start, end):
    players = dict(
        db.execute(
            "select fm_uid,name from people where fm_uid in (select person_uid from player_seasons where season_start=?)",
            (int(start[:4]),),
        )
    )
    teams = dict(db.execute("select fm_uid,name from teams"))
    leagues = dict(db.execute("select fm_uid,name from competitions"))
    with path.open("w", encoding="utf-8-sig", newline="") as out:
        writer = csv.writer(out)
        writer.writerow(
            [
                "Player",
                "Club",
                "League",
                "Player ID",
                "Start",
                "As of",
                "Status",
                "Match apps",
                "Apps with progressive passes",
                "Minutes",
                "FM rating",
                *METRICS,
                *(k + " per 90" for k in METRICS),
            ]
        )
        for r, v in rows:
            uid = r["person_uid"]
            prefix = [
                players.get(uid, uid),
                teams[r["team_uid"]],
                leagues[r["competition_uid"]],
                uid,
                start,
                end,
                r["status"],
                r["apps"],
                r["n_progressive_passes"],
            ]
            if not v:
                writer.writerow(prefix + [""] * (2 + 2 * len(METRICS)))
                continue
            writer.writerow(
                prefix
                + [
                    v["minutes"],
                    round(v["rating_total"] / 10 / v["rated"], 3) if v["rated"] else "",
                    *(v[k] for k in METRICS),
                    *(round(90 * v[k] / v["minutes"], 3) if v["minutes"] else "" for k in METRICS),
                ]
            )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("world", type=Path)
    p.add_argument("save", type=Path)
    p.add_argument("--csv", type=Path)
    p.add_argument("--start", type=date.fromisoformat, required=True)
    p.add_argument("--end", type=date.fromisoformat, required=True)
    p.add_argument("--leagues", nargs="+", type=int, required=True)
    p.add_argument("--apply", action="store_true")
    a = p.parse_args()
    with fm_save.FmSave(a.save) as save:
        if (
            not 0 <= (a.end - a.start).days < 366
            or max(x.date for x in fm_save.iter_fixtures(save.read("fix_man.dat")) if x.played) != a.end
        ):
            p.error("Check the season dates against the save")
        data = save.read("player_stats.dat")
        people = {i: v[0] for i, v in fm_save._person_rows(save.read("game_db.dat")).items()}
    start, end = str(a.start), str(a.end)
    with sqlite3.connect(a.world.resolve().as_uri() + ("?mode=rw" if a.apply else "?mode=ro"), uri=True) as db:
        db.execute("begin immediate" if a.apply else "begin")
        rows = list(reconcile(db, data, people, start, end, a.leagues))
        print(Counter(r["status"] for r, v in rows))
        print(Counter(r["competition_uid"] for r, v in rows if v))
        if a.apply:
            write(db, rows, start, end, hashlib.sha256(data).hexdigest())
            print(db.total_changes, "inserted")
        if a.csv:
            export(db, rows, a.csv, start, end)
