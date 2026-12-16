"""Match recent-game roles from the career's saves to existing archive appearances."""

import argparse
import sqlite3
from pathlib import Path

from app.services import fm_save
from app.services.fm_tactics import role_name


def collect(db, path):
    with fm_save.FmSave(path) as save:
        data = save.read("game_db.dat")
    people = fm_save.read_person_numbers(data)
    teams = fm_save.read_teams(data, fm_save.read_clubs(data))
    games = fm_save.read_player_games(data, people)
    db.executemany("insert or ignore into forms values(?,?,?,?,?,?,?,?,?)", (
        (people[g.person], teams[g.team].fm_uid, teams[g.opponent].fm_uid, str(g.date),
         x["passes"], x["passes_completed"], x["goals"], x["minutes"], role_name(x["role"]))
        for g in games if (x := g.figures) and g.team in teams and g.opponent in teams and role_name(x["role"])
    ))


def restore(db, apply):
    db.execute("""create temp table unique_forms as
        select uid,team,opp,d,passes,cmp,goals,min(role) role from forms
        group by uid,team,opp,d,passes,cmp,goals having count(distinct role)=1""")
    db.execute("create index temp.by_person on unique_forms(uid,d,team,opp)")
    for table, query in [
        ("player_games", """select g.rowid id,r.role,null direct from player_games g join unique_forms r
            on g.person_uid=r.uid and g.team_uid=r.team and g.opponent_uid=r.opp and g.played_on=r.d
            and g.passes=r.passes and g.passes_completed=r.cmp and g.goals=r.goals where g.status='played'"""),
        ("match_players", """select m.rowid id,r.role,m.match_role direct from match_players m join fixtures f
            on f.id=m.fixture_id join unique_forms r on m.person_uid=r.uid and f.date=r.d
            and r.team=case m.side when 0 then f.home_uid else f.away_uid end
            and r.opp=case m.side when 0 then f.away_uid else f.home_uid end
            and m.passes=r.passes and m.passes_completed=r.cmp and m.goals=r.goals where m.played>0"""),
    ]:
        rows = db.execute(query).fetchall()
        print(table, len(rows), "agree", sum(role == direct for _, role, direct in rows),
              "disagree", sum(direct is not None and role != direct for _, role, direct in rows))
        if apply:
            if "form_role" not in {r[1] for r in db.execute(f"pragma table_info({table})")}:
                db.execute(f"alter table {table} add column form_role TEXT")
            db.executemany(f"update {table} set form_role=? where rowid=? and form_role is null",
                           ((role, row) for row, role, direct in rows if direct is None or direct == role))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("world", type=Path)
    parser.add_argument("saves", type=Path, nargs="+")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    with sqlite3.connect(args.world.resolve().as_uri() + ("?mode=rw" if args.apply else "?mode=ro"), uri=True) as db:
        db.execute("""create temp table forms(uid,team,opp,d,passes,cmp,goals,minutes,role,
                   primary key(uid,team,opp,d,passes,cmp,goals,minutes,role))""")
        for path in args.saves:
            collect(db, path)
        db.commit()
        db.execute("begin immediate" if args.apply else "begin")
        restore(db, args.apply)
