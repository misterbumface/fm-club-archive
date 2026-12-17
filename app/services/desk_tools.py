"""Dated, read-only research tools shared by the newsroom agents."""
import json
from datetime import date, timedelta
from app.services import world_queries as q
from app.services.archive_research import SPEC

MENU = {k: v for k, v in SPEC.items() if k not in ("season", "replay", "connections")}
MENU.update(
    results=(
        "Completed fixtures in one competition, newest first. Numeric competition ID, optional ISO since date within 366 days.",
        "competition",
        "since",
    ),
    table=("Current league standings. Numeric competition ID.", "competition", ""),
    competitions=("Index of competitions with completed matches in the past seven days.", "", ""),
)
MENU["inspect"] = (
    MENU["inspect"][0].replace(
        "Use match, a participant name or an ID.", "Use a club or player ID. For matches use match_file."
    ),
    "subject",
    "section",
)

# 17 Dec 2026: the links between two clubs, dated (the match-day connections tool needs an assigned game). Angles come from
# here: a former player returning, a manager facing his old club.
MENU["links"] = (
    "Links between two clubs as of the edition day: players now at one who played for the other (seasons, games, goals) "
    "and managers now at one who managed the other. Two club IDs.",
    "subject other",
    "",
)
# Each agent's own tools. Margot plans with 2 lookups in 90 seconds: the editorial ones only; the analytics stay with the
# writers, who have the lookups to use them. Vera keeps the tools she was given.
EDITOR_TOOLS = ("search", "inspect", "links", "match_file", "history", "results", "table", "read")
CHECKER_LEAVES_OUT = ("links",)


def menu(agent_name: str | None = None) -> dict:
    if agent_name == "Margot Vale":
        return {k: MENU[k] for k in EDITOR_TOOLS}
    if agent_name == "Vera Sokolov":
        return {k: v for k, v in MENU.items() if k not in CHECKER_LEAVES_OUT}
    return dict(MENU)


def definitions(agent_name: str | None = None):
    for name, (description, required, optional) in menu(agent_name).items():
        fields = {k: dict(type="string") for k in (required + " " + optional).split()}
        fields["offset"] = dict(type="integer", description="Continue at next_offset")
        yield dict(
            type="function",
            name=name,
            description=description,
            parameters=dict(type="object", properties=fields, required=required.split(), additionalProperties=False),
        )


def index(desk):
    return q._rows(
        desk.c,
        """select l.fm_uid competition,l.name,l.scope,count(*) fixtures from fixtures f
        join competitions l on l.fm_uid=f.competition_uid where f.date between :start and :day
        and f.home_goals is not null and f.away_goals is not null group by l.fm_uid order by l.name,l.fm_uid""",
        start=str(desk.day - timedelta(days=6)),
        day=str(desk.day),
    )


def lookup(desk, name, args):
    args = dict(args)
    if name not in MENU:
        raise ValueError
    if name == "links":
        return links(desk, _club(args["subject"]), _club(args["other"]))
    if name in SPEC:
        result = json.loads(desk.answer(name, args))
        if name == "inspect" and args.get("section") == "recent_performances":
            for row in result.get("data", []):
                row.update(
                    q._one(
                        desk.c,
                        """select l.name competition, f.competition_uid from fixtures f
                    left join competitions l on f.competition_uid=l.fm_uid where f.id=:i""",
                        i=row["fixture"],
                    )
                )
        return result
    offset = int(args.get("offset", 0))
    if not 0 <= offset <= 100000:
        raise ValueError
    if name == "competitions":
        return index(desk)[offset:]
    competition = int(args["competition"])
    if not 0 < competition < 2**63:
        raise ValueError
    if name == "table":
        table = desk.table(competition)
        return table[offset:] if isinstance(table, list) else table or {"coverage": "No league table available"}
    start = date.fromisoformat(args["since"]) if args.get("since") else desk.day - timedelta(days=6)
    if not 0 <= (desk.day - start).days <= 366:
        raise ValueError
    rows = q._rows(
        desk.c,
        """select f.id fixture,f.date,h.name home,f.home_uid,a.name away,f.away_uid,
         f.home_goals,f.away_goals from fixtures f join teams h on f.home_uid=h.fm_uid
         join teams a on f.away_uid=a.fm_uid where f.competition_uid=:cid and f.date between :start and :day
         and f.home_goals is not null and f.away_goals is not null order by f.date desc,f.id limit 33 offset :off""",
        cid=competition,
        start=str(start),
        day=str(desk.day),
        off=offset,
    )
    return dict(data=rows[:32], next_offset=offset + 32 if len(rows) > 32 else None)


def _club(value) -> int:
    uid = int(str(value).removeprefix("club:"))
    if not 0 < uid < 2**63:
        raise ValueError
    return uid


def links(desk, one: int, two: int) -> dict:
    """Players now at one club who played league or cup seasons for the other, up to the edition day's season, and managers
    in charge at one who managed the other before."""
    day = str(desk.day)
    season = desk.day.year if desk.day.month >= 7 else desk.day.year - 1
    names = {r["fm_uid"]: r["name"] for r in q._rows(desk.c, "select fm_uid, name from teams where fm_uid in (:a, :b)", a=one, b=two)}
    players, managers = [], []
    for now, was in ((one, two), (two, one)):
        for r in q._rows(desk.c, """select p.name, min(ps.season_start) first, max(ps.season_start) last,
                sum(ps.starts + ps.substitute_appearances) games, sum(ps.goals) goals from people p
                join teams t on t.fm_uid = p.team_uid join player_seasons ps on ps.person_uid = p.fm_uid
                join teams w on w.fm_uid = ps.team_uid where coalesce(t.club_uid, t.fm_uid) = :now
                and coalesce(w.club_uid, w.fm_uid) = :was and ps.kind in (1, 2, 3) and ps.season_start <= :season
                group by p.fm_uid having games > 0 order by games desc limit 6""", now=now, was=was, season=season):
            players.append({"player": r["name"], "now_at": names.get(now), "formerly_at": names.get(was),
                            "seasons": f"{q.season_label(r['first'])} to {q.season_label(r['last'])}",
                            "games": r["games"], "goals": r["goals"]})
        for r in q._rows(desk.c, """select p.name, old.started, old.ended from manager_spells cur
                join manager_spells old on old.person_uid = cur.person_uid join people p on p.fm_uid = cur.person_uid
                where cur.team_uid = :now and cur.started <= :d and (cur.ended is null or cur.ended >= :d)
                and old.team_uid = :was and old.ended < :d order by old.ended desc limit 2""", now=now, was=was, d=day):
            managers.append({"manager": r["name"], "now_managing": names.get(now), "formerly_managed": names.get(was),
                             "from": r["started"], "to": r["ended"]})
    found = {k: v for k, v in (("players", players), ("managers", managers)) if v}
    return found or {"coverage": "No players or managers link these clubs."}
