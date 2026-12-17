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


def definitions():
    for name, (description, required, optional) in MENU.items():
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
