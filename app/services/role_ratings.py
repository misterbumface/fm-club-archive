"""Unranked role evidence, with separate recorded and fixed-duty minutes."""

from bisect import bisect_left, bisect_right
from collections import defaultdict
from functools import lru_cache

from app.services import world_queries as q
from app.services.player_season_totals import METRICS

# FM24 role names match fm_tactics.ROLES. Keep derived duties out of raw plans.
SINGLE_DUTY = {
    **dict.fromkeys(("Advanced Forward", "Poacher", "Trequartista", "Raumdeuter", "Shadow Striker"), "Attack"),
    **dict.fromkeys(
        ("False Nine", "Enganche", "Box to Box Midfielder", "Carrilero", "Regista", "Roaming Playmaker"), "Support"
    ),
    **dict.fromkeys(("Goalkeeper", "Anchor", "Half Back", "No Nonsense Full Back", "Inverted Full Back"), "Defend"),
}


def resolve_duty(game):
    if "recorded_duty" not in game:
        game["recorded_duty"] = game["duty"]
    game["duty"] = game["recorded_duty"] or SINGLE_DUTY.get(game["role"])


FINISH = ("goals", "conversion", "on_target_pct", "shots_on_target")
LINK = ("xa", "key_passes", "assists", "passes_completed", "goals")
MAKE = ("xa", "open_play_key_passes", "progressive_passes", "assists")
WIDE = ("xa", "key_passes", "crosses_completed", "dribbles")
WIN = ("possession_won", "interceptions", "tackles_won", "pressures_completed")
BUILD = ("progressive_passes", "accuracy", "passes_completed", "interceptions")
STOP = ("headers_won", "interceptions", "defensive_shot_blocks", "tackles_won")
KEEP = ("xg_gap_per_100",)
ROLE = {}
for group, names in [
    (KEEP, "Goalkeeper|Sweeper Keeper"),
    (STOP, "Central Defender|No Nonsense Centre Back|No Nonsense Full Back"),
    (
        BUILD,
        "Ball Playing Defender|Libero|Inverted Full Back|Inverted Wing Back|Deep Lying Playmaker|Central Midfielder|Carrilero",
    ),
    (WIN, "Ball Winning Midfielder|Anchor|Defensive Midfielder|Half Back|Defensive Winger|Full Back|Wide Centre Back"),
    (WIDE, "Wing Back|Complete Wing Back|Wide Midfielder|Winger|Wide Target Forward"),
    (
        MAKE,
        "Advanced Playmaker|Roaming Playmaker|Regista|Wide Playmaker|Enganche|Trequartista|Attacking Midfielder|Mezzala|Inverted Winger",
    ),
    (LINK, "Deep Lying Forward|False Nine|Complete Forward"),
    (FINISH, "Poacher|Advanced Forward|Shadow Striker|Raumdeuter|Inside Forward"),
    (("pressures_completed", "possession_won", "goals", "shots_on_target"), "Pressing Forward"),
    (("headers_won", "key_passes", "goals", "shots_on_target"), "Target Forward"),
    (("possession_won", "progressive_passes", "xa", "interceptions"), "Box to Box Midfielder|Segundo Volante"),
]:
    for name in names.split("|"):
        ROLE[name] = group


def core_measures(role, duty):
    base = ROLE[role]
    if base == KEEP:
        return KEEP
    if duty == "Defend":
        if role == "Pressing Forward":
            return WIN
        if base == BUILD:
            return ("progressive_passes", "accuracy", "interceptions", "tackles_won")
        return STOP if base == STOP or role == "Wide Centre Back" else WIN
    if duty == "Support":
        if role == "Target Forward":
            return ("headers_won", "key_passes", "xa", "assists")
        if role == "Inside Forward":
            return ("xa", "key_passes", "dribbles", "goals")
        if role in ("Full Back", "Wide Centre Back"):
            return ("progressive_passes", "crosses_completed", "interceptions", "tackles_won")
    if duty == "Attack":
        if role in ("Complete Forward", "Deep Lying Forward"):
            return ("goals", "conversion", "shots_on_target", "xa")
        if role in ("Full Back", "Wide Centre Back"):
            return WIDE
        if base == MAKE or role in ("Central Midfielder", "Segundo Volante"):
            return ("xa", "open_play_key_passes", "goals", "shots_on_target")
        if base == WIDE:
            return ("xa", "dribbles", "crosses_completed", "goals")
    if duty is None and role == "Complete Forward":
        return ("goals", "shots_on_target", "xa", "key_passes")
    return base


def measures(role, duty):
    core = core_measures(role, duty)
    if core == KEEP:
        return core
    if role == "Pressing Forward" or role == "Defensive Winger":
        return (*core, "sprints")
    if core == FINISH or (role in ("Complete Forward", "Deep Lying Forward") and duty == "Attack"):
        return (*core, "offsides")
    if core == LINK or role in ("False Nine", "Target Forward"):
        return (*core, "fouls_drawn")
    if ROLE[role] == WIDE or role in ("Inside Forward", "Inverted Winger"):
        return (*core, "fouls_drawn")
    if core == STOP:
        return (*core, "possession_won")
    if core == WIN:
        return (*core, "defensive_shot_blocks")
    if ROLE[role] == BUILD:
        return (*core, "losses_per_100_passes")
    if ROLE[role] == MAKE and "progressive_passes" not in core:
        return (*core, "progressive_passes")
    return core


# Limit the influence of activity and risk. Offside runs, sprints and turnovers
# reflect tactical instructions as well as execution.
LOWER = {"offsides", "losses_per_100_passes"}
SECONDARY = LOWER | {"sprints", "fouls_drawn"}


def snapshots(c, start, day):
    if not c.exec_driver_sql("select 1 from sqlite_master where type='table' and name='player_league_totals'").first():
        return {}
    rows = q._rows(
        c,
        """select * from player_league_totals where as_of=:day and season_start>=:start""",
        day=str(day),
        start=str(start),
    )
    records = {(r["person_uid"], r["team_uid"], r["competition_uid"]): r for r in rows}
    if not records:
        return records
    # Account for all appearances, including games without roles and zero-minute subs.
    cols = ", ".join(f"count(m.{k}) n_{k}, sum(m.{k}) sum_{k}" for k in METRICS)
    for r in q._rows(
        c,
        f"""select t.person_uid,t.team_uid,t.competition_uid,count(*) apps,
      sum(min(coalesce(r.minutes,90),coalesce(nullif(m.minute_off,0),120),
          coalesce(nullif(m.sent_off_minute,0),120))-coalesce(m.minute_on,0)) mins,{cols}
      from fixtures f join match_players m on f.id=m.fixture_id left join match_reports r on r.fixture_id=f.id
      join player_league_totals t on t.person_uid=m.person_uid and t.competition_uid=f.competition_uid
      and t.team_uid=case m.side when 0 then f.home_uid else f.away_uid end
      where f.date between :start and :day and f.date>=t.season_start and t.as_of=:day
        and m.played and f.home_goals is not null and f.away_goals is not null group by 1,2,3""",
        start=str(min(r["season_start"] for r in rows)),
        day=str(day),
    ):
        snap = records.get((r["person_uid"], r["team_uid"], r["competition_uid"]))
        if snap and snap["starts"] + snap["subs"] == r["apps"] and snap["minutes"] == r["mins"]:
            snap["gaps"] = {
                k: (r["apps"] - r["n_" + k], snap[k] - (r["sum_" + k] or 0))
                for k in METRICS
                if snap[k] is not None and r["n_" + k] < r["apps"]
            }
    return records


def summarize(games, metrics):
    ratios = {
        "conversion": ("shots", "goals"),
        "on_target_pct": ("shots", "shots_on_target"),
        "accuracy": ("passes", "passes_completed"),
        "losses_per_100_passes": ("passes", "possession_lost"),
    }
    if metrics == KEEP:
        games = [g for g in games if g["xg_on_target_faced"] is not None and g["faced"] is not None]
    if not games:
        return None
    minutes = sum(g["mins"] for g in games)
    row = dict(starts=sum(not g.get("minute_on") for g in games), minutes=minutes, covered={}, recovered=[])
    if metrics == KEEP:
        shots = sum(g["faced"] for g in games)
        row.update(
            shots=shots,
            expected=sum(g["xg_on_target_faced"] for g in games),
            conceded=sum(g["goals_conceded"] for g in games),
        )
        row["xg_gap_per_100"] = 100 * (row["expected"] - row["conceded"]) / shots if shots else None
        row["covered"]["xg_gap_per_100"] = minutes
        return row
    snap = games[0].get("snapshot")
    # A residual belongs here only if every missing observation is in this sample.
    # Never split an unexplained balance between assignments.
    if snap and any(g.get("snapshot") is not snap for g in games):
        snap = None
    for m in metrics:
        den, num = ratios.get(m, (None, m))
        sample = [g for g in games if g.get(num) is not None and (not den or g.get(den) is not None)]
        total = sum(g[num] for g in sample)
        gap = snap.get("gaps", {}).get(num) if snap else None
        if (
            gap
            and gap[0] == len(games) - len(sample)
            and gap[1] >= 0
            and (not den or all(g.get(den) is not None for g in games))
            and (num != "xa" or len(games) == snap["starts"] + snap["subs"])
        ):
            sample, total = games, total + gap[1]
            row["recovered"].append(m)
        covered = sum(g["mins"] for g in sample)
        row["covered"][m] = covered
        divisor = sum(g[den] for g in sample) if den else covered
        row[m] = (100 if den else 90) * total / divisor if divisor else None
    row["shots"] = sum(g["shots"] for g in games)
    return row


def score(row, dist):
    percentiles = {}
    weights = {}
    for m, v in dist.items():
        if row[m] is None or not v:
            continue
        pct = 50 * (bisect_left(v, row[m]) + bisect_right(v, row[m])) / len(v)
        percentiles[m] = 100 - pct if m in LOWER else pct
        weights[m] = row["covered"][m] * (0.25 if m in SECONDARY else 1)
    row["percentiles"] = percentiles
    row["score"] = sum(p * weights[m] for m, p in percentiles.items()) / sum(weights.values())


def board(c, args, pools, places, reference, position, start, day, days, role=None, duty=None, records=None):
    from app.services.player_benchmarks import MIN_SHOTS
    from statistics import median
    from math import ceil

    league, minimum = args["league"], args["minimum"]
    ids = {x["uid"] for x in reference}
    games = q._rows(
        c,
        f"""
        select f.date played_on,m.person_uid uid,p.name,t.fm_uid team,t.name club,l.fm_uid league_id,l.name competition,
        coalesce(m.match_role,m.form_role) role,
        case when coalesce(m.match_role,m.form_role)=m.start_role then m.start_duty end duty,
        m.minute_on, m.offsides,m.fouls_drawn,m.possession_lost,m.sprints,
        min(coalesce(r.minutes,90),coalesce(nullif(m.minute_off,0),120),coalesce(nullif(m.sent_off_minute,0),120))-coalesce(m.minute_on,0) mins,
        m.goals,m.shots,m.shots_on_target,m.xa,m.key_passes,m.assists,m.passes_completed,m.passes,
        m.open_play_key_passes,m.progressive_passes,m.crosses_completed,m.dribbles,m.possession_won,
        m.interceptions,m.tackles_won,m.pressures_completed,m.headers_won,m.defensive_shot_blocks,
        m.xg_on_target_faced,m.goals_conceded,
        m.saves_held+m.saves_parried+m.saves_tipped+m.goals_conceded faced
        from fixtures f join competitions l on l.fm_uid=f.competition_uid
        join match_players m on m.fixture_id=f.id left join match_reports r on r.fixture_id=f.id
        join people p on p.fm_uid=m.person_uid
        join teams t on t.fm_uid=case m.side when 0 then f.home_uid else f.away_uid end
        where f.date between :start and :end and f.home_goals is not null and f.away_goals is not null
        and l.scope='league' and (l.fm_uid in ({pools}) or l.fm_uid=:league)
        and m.played>0 and (case when coalesce(m.minute_on,0)>0 then m.end_position else m.start_position end) in ({places}) and mins>0
        order by f.date,f.id,m.seq""",
        **args,
    )
    groups = defaultdict(list)
    available = set()
    coverage = known = 0
    for g in games:
        resolve_duty(g)
        if records:
            snap = records.get((g["uid"], g["team"], g["league_id"]))
            if snap and g["played_on"] >= snap["season_start"]:
                g["snapshot"] = snap
        if league and g["league_id"] != league:
            continue
        coverage += 1
        if g["role"] not in ROLE:
            continue
        known += 1
        available.add(g["role"])
        if role and role != g["role"] or duty and duty != (g["duty"] or "Unknown"):
            continue
        groups[g["uid"], g["team"], g["league_id"], g["role"], g["duty"]].append(g)

    def qualifies(row, metrics):
        return (
            row
            and row["minutes"] >= minimum
            and all(row[m] is not None for m in metrics if m not in SECONDARY)
            and (metrics != KEEP or row["shots"] >= MIN_SHOTS)
        )

    @lru_cache(None)
    def pool(metrics, name, job, local):
        spells = defaultdict(list)
        for g in games:
            if g["league_id"] != league if local else g["league_id"] not in ids:
                continue
            if g["role"] not in ROLE or name and name != g["role"] or job and job != g["duty"]:
                continue
            spells[g["uid"], g["team"], g["league_id"]].append(g)
        peers = []
        for (uid, _, _), sample in spells.items():
            row = summarize(sample, metrics)
            if qualifies(row, metrics):
                peers.append(dict(row, uid=uid))
        dist = {m: sorted(p[m] for p in peers if p[m] is not None) for m in metrics}
        dist = {m: v for m, v in dist.items() if len(v) >= 5}
        if not dist:
            return 0, {}, {}, []
        for peer in peers:
            score(peer, dist)
        peers.sort(key=lambda p: -p["score"])
        elite = []
        if len(peers) >= 20:
            threshold = peers[ceil(len(peers) / 10) - 1]["score"]
            elite = [p for p in peers if p["score"] >= threshold]
        bench = {
            m: dict(
                typical=median(v),
                elite=median(p[m] for p in elite if p[m] is not None) if any(p[m] is not None for p in elite) else None,
            )
            for m, v in dist.items()
            if v
        }
        return len(peers), bench, dist, sorted(p["score"] for p in peers)

    def comparison(metrics, name, job, local):
        # Broaden the reference only. The player's own line always stays split.
        scopes = [(name, job, "Role and duty")] if job else []
        scopes += [(name, None, "Role across duties"), (None, None, "Position")]
        for n, j, label in scopes:
            count, bench, dist, composites = pool(metrics, n, j, local)
            if count >= 20 or not n:
                return label, count, bench, dist, composites

    rows, provisional = [], []
    for (uid, team, lid, name, job), sample in groups.items():
        metrics = measures(name, job)
        stats = summarize(sample, metrics)
        if not stats:
            continue
        g = sample[0]
        row = dict(
            uid=uid,
            team=team,
            league_id=lid,
            name=g["name"],
            club=g["club"],
            competition=g["competition"],
            role=name,
            duty=job,
            metrics=metrics,
            **stats,
        )
        row["position"] = position
        measured = [
            g for g in sample if metrics != KEEP or (g["xg_on_target_faced"] is not None and g["faced"] is not None)
        ]
        row["recorded_minutes"] = sum(g["mins"] for g in measured if g["recorded_duty"])
        row["derived_minutes"] = row["minutes"] - row["recorded_minutes"] if job else 0
        row["in_season"] = all(g.get("snapshot") for g in measured)
        if metrics == KEEP and row["shots"] < MIN_SHOTS:
            row["xg_gap_per_100"] = None
            provisional.append(row)
            continue
        # A shotless spell still contributes zero goals and zero shots on target.
        # Percentages with no attempts have no observed value.
        observed = [m for m in metrics if row[m] is not None]
        if not set(observed) - SECONDARY:
            provisional.append(row)
            continue
        scope, count, bench, dist, composites = comparison(metrics, name, job, False)
        row.update(benchmark=scope, peers=count, bench=bench)
        if league and league not in ids:
            scope, count, _, dist, composites = comparison(metrics, name, job, True)
        if count < 5 or not set(observed).intersection(dist) - SECONDARY:
            provisional.append(row)
            continue
        row.update(score_pool=scope, score_peers=count)
        score(row, dist)
        # One keeper measure spans the entire percentile scale while a mean
        # of several measures tends towards 50. Rank like composites together.
        raw = row["score"]
        row["metric_average"] = raw
        row["score"] = 50 * (bisect_left(composites, raw) + bisect_right(composites, raw)) / len(composites)
        rows.append(row)
    parts = rows + provisional
    rows, provisional = combine(parts, minimum, MIN_SHOTS)
    return dict(
        parts=parts,
        reference=reference,
        rows=rows,
        provisional=provisional,
        min_shots=MIN_SHOTS,
        position=position,
        profile="role",
        league=league,
        days=days,
        minimum=minimum,
        start=start,
        end=day,
        total=len(rows),
        roles=sorted(available),
        role=role,
        duty=duty,
        known=known,
        coverage=coverage,
        local_only=bool(league and league not in ids),
    )


def combine(parts, minimum, min_shots):
    """Apply eligibility once to each player's combined evidence within a club and league."""
    players = defaultdict(list)
    for part in parts:
        players[part["uid"], part["team"], part["league_id"]].append(part)
    eligible, thin = [], []
    for group in players.values():
        group.sort(key=lambda x: -x["minutes"])
        row = {key: group[0][key] for key in ("uid", "team", "league_id", "club", "competition", "name")}
        # Retain evidence even when no comparable peers or too few keeper shots.
        minutes = sum(p["minutes"] for p in group)
        row.update(
            parts=group,
            minutes=minutes,
            starts=sum(p["starts"] for p in group),
            shots=sum(p["shots"] for p in group),
            role_scores={},
        )
        by_role = defaultdict(list)
        for part in group:
            if "score" in part:
                by_role[part["role"]].append(part)
        for name, spells in by_role.items():
            n = sum(p["minutes"] for p in spells)
            if n >= 450 and (spells[0]["metrics"] != KEEP or sum(p["shots"] for p in spells) >= min_shots):
                row["role_scores"][name] = dict(minutes=n, value=sum(p["score"] * p["minutes"] for p in spells) / n)
        (eligible if minutes >= minimum else thin).append(row)
    for subset in (eligible, thin):
        subset.sort(key=lambda r: (r["name"].casefold(), r["uid"], r["team"]))
    return eligible, thin


def evidence_scope(row):
    """Use unrounded coverage and reject mixed seasons, even for long windows."""
    season = row["season_minutes"]
    valid = season and 0 < row["minutes"] <= season and all(p["in_season"] for p in row["parts"])
    row["coverage_pct"] = round(100 * row["minutes"] / season, 2) if valid else None
    row["season_claim_allowed"] = bool(valid and row["minutes"] * 10 >= season * 9)
    for part in row["parts"]:
        part["season_measures"] = [
            k for k, n in part["covered"].items() if valid and part.get(k) is not None and n * 10 >= season * 9
        ]


def season_averages(c, data, records=None):
    """Independent league comparison, including substitutes. Never enter the score."""
    from app.services.player_benchmarks import fm_average

    day = data["end"]
    ids = {r["league_id"] for r in data["rows"] + data["provisional"]}
    data["fm_pool"] = 0
    if not ids:
        return data
    leagues = ",".join(str(int(uid)) for uid in ids)
    summer = day.year - (day.month < 7)
    ratings = q._rows(
        c,
        f"""
        with calendar as (
          select competition_uid from competition_editions e where year=(
            select max(year) from competition_editions x where x.competition_uid=e.competition_uid)
            and season_label not like '%/%'
        )
        select m.person_uid uid,f.competition_uid lid,case m.side when 0 then f.home_uid else f.away_uid end team,
               count(*) apps, round(avg(round(m.rating,1)),2) av
        from fixtures f join match_players m on f.id=m.fixture_id
        where f.competition_uid in ({leagues}) and f.date between :earliest and :day
        and f.date>=case when f.competition_uid in (select competition_uid from calendar)
            then :january else :july end
        and f.home_goals is not null and f.away_goals is not null and m.played=1 and m.rating>0
        and (coalesce(m.minute_on,0)=0 or
            min(coalesce(nullif(m.minute_off,0),90),coalesce(nullif(m.sent_off_minute,0),90),90)-m.minute_on>=15)
        group by m.person_uid,f.competition_uid,case m.side when 0 then f.home_uid else f.away_uid end
        """,
        day=str(day),
        earliest=f"{summer}-01-01",
        january=f"{day.year}-01-01",
        july=f"{summer}-07-01",
    )
    lookup = {(r["uid"], r["team"], r["lid"]): r for r in ratings}
    for r in data["rows"] + data["provisional"]:
        saved = (records or {}).get((r["uid"], r["team"], r["league_id"]))
        r["season_minutes"] = saved["minutes"] if saved else None
        r["fm_verified"] = bool(saved and saved["rated"])
        if r["fm_verified"]:
            # Integer half-up rounding, e.g. 1148 tenths across 16 games gives 7.18.
            n = saved["rated"]
            r.update(season_avg=fm_average(saved["rating_total"], n), rated_games=n)
            continue
        fm = lookup.get((r["uid"], r["team"], r["league_id"]))
        r.update(season_avg=fm["av"] if fm else None, rated_games=fm["apps"] if fm else 0)
    return data
