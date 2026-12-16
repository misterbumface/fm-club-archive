"""One set of club totals for a newspaper notebook, archive questions and fact checks."""

from collections import defaultdict

from app.services import world_queries as q


def player_rows(connection, person, day):
    """Return career lines through the close of play. None means a total cannot be established.

    A season counter may predate the latest match import or include later games. Rebuild the
    affected competition from dated teamsheets. Never interpret a missing teamsheet as a benching.
    """
    season = day.year - (day.month < 7)
    rows = q._rows(
        connection,
        """
        select s.team_uid, coalesce(t.club_uid,s.team_uid) club, s.kind, s.league_uid, s.season_start,
               s.starts, s.substitute_appearances, s.goals, s.assists, s.rating_total, s.rated_appearances, s.as_of
        from player_seasons s left join teams t on t.fm_uid=s.team_uid
        where s.person_uid=:p and s.season_start<=:s and s.kind in (1,2,3) order by s.season_start
    """,
        p=person,
        s=season,
    )
    latest = q.game_date(connection)
    if latest and day > latest and all(str(r["as_of"]) <= str(day) for r in rows):
        return rows
    past = [r for r in rows if r["season_start"] < season]
    groups = defaultdict(list)
    for r in rows:
        if r["season_start"] == season:
            groups[r["team_uid"], r["kind"]].append(r)
    for (team, kind), lines in groups.items():
        scope = {1: "league", 2: "cup", 3: "continental"}[kind]
        if all(str(r["as_of"]) == str(day) for r in lines):
            past.extend(lines)
            continue
        fixtures = q._rows(
            connection,
            """
            select f.id, f.date, f.competition_uid, count(m.person_uid) listed,
                   sum(m.played=1) played, max(case when m.person_uid=:p then m.played end) appeared,
                   max(case when m.person_uid=:p then m.minute_on end) minute_on,
                   max(case when m.person_uid=:p then m.goals end) goals,
                   max(case when m.person_uid=:p then m.assists end) assists,
                   max(case when m.person_uid=:p then m.rating end) rating
            from fixtures f join competitions c on f.competition_uid=c.fm_uid
            left join match_players m on m.fixture_id=f.id and m.side=(f.away_uid=:team)
            where (f.home_uid=:team or f.away_uid=:team) and c.scope=:scope and f.home_goals is not null
              and f.date between :start and :end group by f.id
        """,
            p=person,
            team=team,
            scope=scope,
            start=f"{season}-07-01",
            end=f"{season + 1}-06-30",
        )
        if not any(
            min(str(day), str(r["as_of"])) < str(f["date"]) <= max(str(day), str(r["as_of"]))
            for f in fixtures
            for r in lines
        ):
            if not fixtures and any(
                str(r["as_of"]) > str(day) and r["starts"] + r["substitute_appearances"] for r in lines
            ):
                return None
            past.extend(lines)
            continue
        before = [f for f in fixtures if str(f["date"]) <= str(day)]
        if any(f["played"] is None or f["played"] < 11 or f["listed"] < 11 for f in before):
            return None
        games = [f for f in before if f["appeared"] == 1]
        ratings = [f["rating"] for f in games if f["rating"] is not None]
        starts = sum(not f["minute_on"] for f in games)
        past.append(
            dict(
                lines[0],
                starts=starts,
                substitute_appearances=len(games) - starts,
                goals=sum(f["goals"] for f in games),
                assists=sum(f["assists"] for f in games),
                rating_total=sum(ratings) * 10,
                rated_appearances=len(ratings),
                as_of=str(day),
            )
        )
    return past


def spells(rows, combine=False):
    totals = {}
    for r in rows or ():
        key = r["club" if combine else "team_uid"]
        line = totals.setdefault(key, dict(team_uid=key, club=key, first=r["season_start"], games=0, goals=0))
        line["last"] = r["season_start"]
        line["games"] += r["starts"] + r["substitute_appearances"]
        line["goals"] += r["goals"]
    return list(totals.values())
