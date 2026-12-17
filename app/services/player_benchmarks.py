"""Verified FM league rankings and separate investigative profiles."""

from fractions import Fraction

from bisect import bisect_left, bisect_right
from datetime import timedelta
from statistics import median, mean
from math import ceil
from app.services import world_queries as q

POSITIONS = {
    "striker": ("Centre forwards", ("ST (C)",)),
    "wing": ("Wingers", ("AM (L)", "AM (R)", "M (L)", "M (R)")),
    "ten": ("Attacking midfielders", ("AM (C)",)),
    "central": ("Central midfielders", ("M (C)",)),
    "holding": ("Defensive midfielders", ("DM",)),
    "wide_back": ("Full & wing backs", ("D (L)", "D (R)", "WB (L)", "WB (R)")),
    "centre_back": ("Centre backs", ("D (C)",)),
    "keeper": ("Goalkeepers", ("GK",)),
}
PROFILES = {
    "fm": ("FM season average", ()),
    "role": ("Role analysis", ()),
    "support": ("Support", ("key_passes", "assists", "passes_completed", "dribbles")),
    "attack": ("Attack", ("goals", "xg", "shots_on_target", "dribbles")),
    "provider": ("Wide creator", ("crosses_completed", "key_passes", "assists", "dribbles")),
    "build": ("Build-up", ("progressive_passes", "accuracy", "open_play_key_passes", "dribbles")),
    "create": ("Creation", ("open_play_key_passes", "xa", "progressive_passes", "fouls_drawn")),
    "press": ("Pressing", ("pressures_completed", "possession_won", "sprints")),
    "circulate": ("Circulation", ("passes_completed", "accuracy")),
    "recover": ("Ball winner", ("tackles_won", "interceptions", "headers_won", "possession_won")),
    "cover": ("Stopper", ("headers_won", "clearances", "interceptions", "defensive_shot_blocks")),
    "save": ("Shot stopping", ("xg_gap_per_100",)),
    "distribute": ("Distribution", ("accuracy", "passes_completed")),
}
OPTIONS = {
    "striker": ("support", "attack"),
    "wing": ("provider", "attack", "support"),
    "ten": ("support", "attack", "build"),
    "central": ("build", "support", "attack", "recover"),
    "holding": ("recover", "build", "support"),
    "wide_back": ("provider", "recover", "build"),
    "centre_back": ("cover", "build", "recover"),
    "keeper": ("save", "distribute"),
}
for position in ("striker", "wing", "ten", "central", "holding", "wide_back"):
    OPTIONS[position] += ("create", "press")
for position in ("central", "holding", "centre_back", "wide_back"):
    OPTIONS[position] += ("circulate",)
for key in OPTIONS:
    OPTIONS[key] = ("fm", "role", *OPTIONS[key])
OPTIONS["all"] = ("fm", "role")
POSITIONS["all"] = ("All positions", ())
LABELS = dict(
    conversion="Conversion %",
    on_target_pct="On target %",
    losses_per_100_passes="Losses per 100 attempted passes",
    possession_lost="Possession lost",
    offsides="Offsides",
    key_passes="Key passes",
    assists="Assists",
    passes_completed="Passes made",
    dribbles="Dribbles",
    goals="Goals",
    xg="xG",
    shots_on_target="On target",
    crosses_completed="Crosses made",
    accuracy="Pass %",
    tackles_won="Tackles won",
    interceptions="Interceptions",
    headers_won="Headers won",
    defensive_shot_blocks="Shots blocked",
    possession_won="Possession won",
    progressive_passes="Progressive passes",
    open_play_key_passes="Open-play key passes",
    pressures_completed="Pressures completed",
    sprints="Sprints",
    fouls_drawn="Fouls drawn",
    xa="xA",
    clearances="Clearances",
    xg_gap_per_100="xG gap / 100 shots",
)
MIN_SHOTS = 20
WINDOWS = (90, 180, 365)
MINUTES = (90, 270, 450, 900, 1350)


def grade(rows, metrics):
    """Mean of empirical midrank percentiles. Ties share both score and rank."""
    rows = [r for r in rows if all(r.get(m) is not None for m in metrics)]
    if not rows:
        return [], {}
    distributions = {m: sorted(r[m] for r in rows) for m in metrics}
    for r in rows:
        r["percentiles"] = {
            m: 50 * (bisect_left(v, r[m]) + bisect_right(v, r[m])) / len(rows) for m, v in distributions.items()
        }
        r["score"] = mean(r["percentiles"].values())
    rows.sort(key=lambda r: (-r["score"], -r["minutes"], r["uid"]))
    for i, r in enumerate(rows):
        r["rank"] = rows[i - 1]["rank"] if i and rows[i - 1]["score"] == r["score"] else i + 1
    elite = [r for r in rows if r["rank"] <= ceil(len(rows) / 10)] if len(rows) >= 20 else []
    return rows, {
        m: dict(typical=median(v), elite=median(r[m] for r in elite) if elite else None)
        for m, v in distributions.items()
    }


def fm_average(total, rated):
    """FM stores the sum in tenths. Round only the displayed average."""
    return (20 * total + rated) // (2 * rated) / 100


def season_board(c, day, position, league, minimum, days):
    data = dict(
        profile="fm",
        position=position,
        league=league,
        minimum=minimum,
        days=days,
        end=day,
        start=day,
        rows=[],
        provisional=[],
        total=0,
        reference=[],
    )
    if not c.exec_driver_sql("select 1 from sqlite_master where type='table' and name='player_league_totals'").first():
        return data
    # Match the leading-league selection while remaining independent of tactical coverage.
    reference = q._rows(
        c,
        """select l.fm_uid uid,l.name from competitions l
        where l.scope='league' and l.level=1 and l.reputation>0 and exists (
            select 1 from player_league_totals s where s.competition_uid=l.fm_uid and s.as_of=:day)
        order by l.reputation desc,l.fm_uid limit 5""",
        day=str(day),
    )
    data["reference"] = reference
    ids = [league] if league else [item["uid"] for item in reference]
    if not ids:
        return data
    args = {f"l{i}": uid for i, uid in enumerate(ids)}
    pools = ",".join(":" + k for k in args)
    rows = q._rows(
        c,
        f"""select s.person_uid uid,p.name,s.team_uid team,t.name club,
        s.competition_uid league_id,l.name competition,s.starts,s.subs,s.minutes,s.rated rated_games,
        s.rating_total,s.season_start from player_league_totals s
        join people p on p.fm_uid=s.person_uid join teams t on t.fm_uid=s.team_uid
        join competitions l on l.fm_uid=s.competition_uid
        where s.as_of=:day and s.competition_uid in ({pools}) and s.rated>0
        and s.rating_total between 1 and 100*s.rated and s.minutes>=:minimum""",
        **args,
        day=str(day),
        minimum=minimum,
    )
    if position != "all" and rows:
        # Filter by where most recorded minutes were played. FM rates the whole league season.
        positions = q._rows(
            c,
            f"""select s.person_uid uid,s.team_uid team,s.competition_uid league_id,
            case when coalesce(m.minute_on,0)>0 then m.end_position else m.start_position end pos,
            sum(max(0,min(coalesce(r.minutes,90),coalesce(nullif(m.minute_off,0),120),
                coalesce(nullif(m.sent_off_minute,0),120))-coalesce(m.minute_on,0))) mins
            from fixtures f join match_players m on f.id=m.fixture_id left join match_reports r on r.fixture_id=f.id
            join player_league_totals s on s.person_uid=m.person_uid and s.competition_uid=f.competition_uid
            and s.team_uid=case m.side when 0 then f.home_uid else f.away_uid end
            where s.as_of=:day and s.competition_uid in ({pools}) and m.played
            and f.date between :start and :day and f.date>=s.season_start
            group by 1,2,3,4""",
            **args,
            day=str(day),
            start=min(r["season_start"] for r in rows),
        )
        from collections import Counter, defaultdict

        groups = {code: k for k, (_, codes) in POSITIONS.items() for code in codes}
        minutes = defaultdict(Counter)
        for g in positions:
            if g["pos"] in groups and g["mins"] > 0:
                minutes[g["uid"], g["team"], g["league_id"]][groups[g["pos"]]] += g["mins"]
        rows = [
            r for r in rows if (m := minutes[r["uid"], r["team"], r["league_id"]]) and m[position] == max(m.values())
        ]
    rows.sort(key=lambda r: (-Fraction(r["rating_total"], r["rated_games"]), -r["minutes"], r["uid"], r["team"]))
    previous = None
    for i, r in enumerate(rows):
        value = Fraction(r["rating_total"], r["rated_games"])
        r["rank"] = rows[i - 1]["rank"] if previous == value else i + 1
        previous = value
        r["season_avg"] = fm_average(r["rating_total"], r["rated_games"])
    data.update(rows=rows, total=len(rows))
    return data


def leaders(c, day, position="all", profile=None, league=0, days=180, minimum=450, role=None, duty=None):
    if position not in OPTIONS or days not in WINDOWS or minimum not in MINUTES or not 0 <= league < 2**63:
        raise ValueError
    profile = profile or ("role" if role or duty else "fm")
    if profile == "fm":
        if role or duty:
            raise ValueError("Select role analysis for role and duty filters")
        return season_board(c, day, position, league, minimum, days)
    if profile not in OPTIONS[position]:
        raise ValueError
    metrics = PROFILES[profile][1]
    if position == "striker" and profile == "attack":
        metrics = ("goals", "xg", "shots_on_target")
    start = day - timedelta(days=days - 1)
    args = dict(start=str(start), end=str(day), league=league, minimum=minimum)
    reference = q._rows(
        c,
        """select l.fm_uid uid,l.name from competitions l
        where l.scope='league' and l.level=1 and l.reputation>0 and exists (
            select 1 from fixtures f join match_players m on m.fixture_id=f.id
            where f.competition_uid=l.fm_uid and f.date between :start and :end
            and f.home_goals is not null and m.start_position is not null)
        order by l.reputation desc,l.fm_uid limit 5""",
        **args,
    )
    ids = [x["uid"] for x in reference]
    pools = ",".join(f":l{i}" for i in range(len(ids))) or "null"
    args.update({f"l{i}": v for i, v in enumerate(ids)})
    if profile == "role":
        from app.services.role_ratings import board, combine, evidence_scope, season_averages, snapshots

        records = snapshots(c, day - timedelta(days=366), day)

        boards = []
        for key in POSITIONS if position == "all" else [position]:
            if key == "all":
                continue
            codes = POSITIONS[key][1]
            places = ",".join(f":p{i}" for i in range(len(codes)))
            params = {**args, **{f"p{i}": v for i, v in enumerate(codes)}}
            boards.append(board(c, params, pools, places, reference, key, start, day, days, role, duty, records))
        data = boards[0]
        if position == "all":
            parts = [p for b in boards for p in b["parts"]]
            rows, thin = combine(parts, minimum, MIN_SHOTS)
            data.update(
                position="all",
                parts=parts,
                rows=rows,
                provisional=thin,
                total=len(rows),
                known=sum(b["known"] for b in boards),
                coverage=sum(b["coverage"] for b in boards),
                roles=sorted({n for b in boards for n in b["roles"]}),
            )
        season_averages(c, data, records)
        primary = season_board(c, day, position, league, minimum, days)
        data["fm_pool"] = primary["total"]
        ranks = {(r["uid"], r["team"], r["league_id"]): r["rank"] for r in primary["rows"]}
        for r in data["rows"] + data["provisional"]:
            evidence_scope(r)
            r["fm_rank"] = ranks.get((r["uid"], r["team"], r["league_id"]))
        for subset in (data["rows"], data["provisional"]):
            subset.sort(key=lambda r: r["fm_rank"] or float("inf"))
        return data
    codes = POSITIONS[position][1]
    places = ",".join(f":p{i}" for i in range(len(codes)))
    args.update({f"p{i}": v for i, v in enumerate(codes)})
    fields = set(metrics) - {"accuracy", "xg_gap_per_100"}
    if "accuracy" in metrics:
        fields.update(("passes", "passes_completed"))
    if profile == "save":
        fields.update(("saves_held", "saves_parried", "saves_tipped", "goals_conceded"))
    # Keep one common sample for every measure in a profile, including the minutes floor.
    covered = " and ".join(f"m.{x} is not null" for x in sorted(fields))
    sums = ",".join(f"case when count(m.{x})=count(*) then sum(m.{x}) end as {x}" for x in sorted(fields))
    duration = """min(coalesce(r.minutes,90),coalesce(nullif(m.minute_off,0),120),
        coalesce(nullif(m.sent_off_minute,0),120))"""
    if profile == "save":
        sums += f""",count(m.xg_on_target_faced) measured_starts,
            sum(case when m.xg_on_target_faced is not null then {duration} else 0 end) measured_minutes,
            sum(m.xg_on_target_faced) expected,
            sum(case when m.xg_on_target_faced is not null then m.goals_conceded end) conceded,
            sum(case when m.xg_on_target_faced is not null then
                m.saves_held+m.saves_parried+m.saves_tipped+m.goals_conceded else 0 end) shots"""
    data = q._rows(
        c,
        f"""select m.person_uid uid,p.name, t.name club,t.fm_uid team,l.name competition,l.fm_uid league_id,
        count(*) starts,sum({duration}) covered_minutes,
        {sums}
        from fixtures f join competitions l on l.fm_uid=f.competition_uid
        join match_players m on m.fixture_id=f.id
        left join match_reports r on r.fixture_id=f.id
        join people p on p.fm_uid=m.person_uid
        join teams t on t.fm_uid=case m.side when 0 then f.home_uid else f.away_uid end
        where f.date between :start and :end and f.home_goals is not null and f.away_goals is not null
        and l.scope='league' and (l.fm_uid in ({pools}) or (:league>0 and l.fm_uid=:league))
        and {covered} and m.played>0 and m.start_position in ({places}) and coalesce(m.minute_on,0)=0
        group by m.person_uid,t.fm_uid,l.fm_uid having covered_minutes>=:minimum""",
        **args,
    )
    for r in data:
        r["minutes"] = r.pop("covered_minutes")
        if "accuracy" in metrics:
            r["accuracy"] = (
                100 * r["passes_completed"] / r["passes"] if r["passes"] and r["passes_completed"] is not None else None
            )
        if profile == "save":
            r["shots_total"] = sum(r[k] for k in fields)
            r["xg_gap_per_100"] = None
            if r["shots"] >= MIN_SHOTS and r["measured_minutes"] >= minimum:
                r["xg_gap_per_100"] = 100 * (r["expected"] - r["conceded"]) / r["shots"]
            continue
        for m in metrics:
            if m != "accuracy" and r.get(m) is not None:
                r[m] = 90 * r[m] / r["minutes"]
    provisional = [
        r
        for r in data
        if profile == "save" and r["xg_gap_per_100"] is None and (not league or r["league_id"] == league)
    ]
    reference_rows, reference_bench = grade([r.copy() for r in data if r["league_id"] in ids], metrics)
    if league:
        rows, bench = grade([r for r in data if r["league_id"] == league], metrics)
        for key in bench:
            bench[key]["elite"] = reference_bench.get(key, {}).get("elite")
    else:
        rows, bench = reference_rows, reference_bench
    return dict(
        reference=reference,
        reference_count=len(reference_rows),
        provisional=provisional,
        min_shots=MIN_SHOTS,
        rows=rows,
        bench=bench,
        metrics=metrics,
        position=position,
        profile=profile,
        league=league,
        days=days,
        minimum=minimum,
        start=start,
        end=day,
        total=len(rows),
    )


def player_rates(connection, uid, day, start=None):
    """Rates per team and competition, each with its own observed minutes."""
    start = start or day - timedelta(days=179)
    from app.models.world import ADVANCED_PLAYER_FIGURES

    fields = (*ADVANCED_PLAYER_FIGURES, "passes_completed", "key_passes", "goals", "xg", "assists", "xa")
    rows = q._rows(
        connection,
        f"""select f.competition_uid, l.name competition, t.name team,t.fm_uid club_id,
        min(coalesce(nullif(m.minute_off,0),120),coalesce(nullif(m.sent_off_minute,0),120),
            coalesce(r.minutes,case when l.scope='league' then 90 end))
        - coalesce(m.minute_on,0) mins, {",".join("m." + k for k in fields)}
        from match_players m join fixtures f on f.id=m.fixture_id left join match_reports r on r.fixture_id=f.id
        join competitions l on l.fm_uid=f.competition_uid
        join teams t on t.fm_uid=case m.side when 0 then f.home_uid else f.away_uid end
        where m.person_uid=:uid and m.played>0 and f.date between :start and :day
        and f.home_goals is not null and f.away_goals is not null and mins>0
        order by f.date desc,f.id desc""",
        uid=uid,
        start=str(start),
        day=str(day),
    )
    snapshots = {}
    if connection.exec_driver_sql(
        "select 1 from sqlite_master where type='table' and name='player_league_totals'"
    ).first():
        for snapshot in q._rows(
            connection,
            """select * from player_league_totals where person_uid=:uid and as_of=:day
               and season_start>=:start and minutes>0""",
            uid=uid,
            day=str(day),
            start=str(start),
        ):
            snapshots[snapshot["competition_uid"], snapshot["team_uid"]] = snapshot
    groups = {}
    for row in rows:
        groups.setdefault((row["competition_uid"], row["club_id"]), []).append(row)
    result = []
    for (league, team), games in groups.items():
        rates = {}
        snapshot = snapshots.get((league, team))
        if snapshot and (
            len(games) != snapshot["starts"] + snapshot["subs"] or sum(g["mins"] for g in games) != snapshot["minutes"]
        ):
            snapshot = None
        for k in fields:
            sample = [g for g in games if g[k] is not None]
            # Season totals cannot describe a role, a shorter window or a later date.
            if snapshot and len(sample) < len(games) and k in snapshot and snapshot[k] is not None:
                total, minutes = snapshot[k], snapshot["minutes"]
                rates[k] = dict(
                    total=total,
                    minutes=minutes,
                    per90=round(90 * total / minutes, 3),
                    source="FM league record",
                    as_of=str(day),
                )
                continue
            minutes = sum(g["mins"] for g in sample)
            if minutes:
                total = sum(g[k] for g in sample)
                rates[k] = dict(total=round(total, 3), minutes=minutes, per90=round(90 * total / minutes, 3))
        result.append(
            dict(
                player=uid,
                team=games[0]["team"],
                team_id=team,
                competition=games[0]["competition"],
                competition_id=league,
                since=str(start),
                reports=len(games),
                recorded_minutes=sum(g["mins"] for g in games),
                figures=rates,
            )
        )
    return result
