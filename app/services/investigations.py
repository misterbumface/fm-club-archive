"""Read-only football reporting tools. No latent ratings, predictions or editorial ranking of stories."""

from datetime import date, timedelta
from app.services import world_queries as q

SPEC = {
    "player_rates": (
        "Player totals and per 90 by competition including subs. Progression, open-play creation, pressing, "
        "sprints, possession won/lost, defensive shot blocks, offsides, xG and xA. Optional from date.",
        "subject",
        "since",
    ),
    "rankings": (
        "Default fm ranks verified FM league season averages for all positions by unrounded rating, including substitutes. Position filters by most minutes. Use profile role for unranked measures. Cite measured and season minutes. Below 90% or unknown coverage, describe only the sample. Request a named role for its optional 450-minute score. Other profiles use starts. Optional role name and duty (Attack, Support, Defend, Automatic, Unknown). Other profiles are position-wide. striker support/attack, wing provider/attack/support, ten support/attack/build, "
        "central build/support/attack/recover, holding recover/build/support, wide_back provider/recover/build, "
        "centre_back cover/build/recover, keeper save/distribute. Also create/press except keeper and centre_back, circulate for "
        "central/holding/centre_back/wide_back. Build and create include progressive passes. Default leading leagues. Optional club or player "
        "subject filters after scoring. Supply league ID for domestic ranking. Days 90/180/365, minimum 90/270/450/900/1350 minutes.",
        "",
        "position profile subject league days minimum role duty",
    ),
    "squad": (
        "Club depth from league appearances by starting position, output, age and dated injury reports where available. Optional position code or from date.",
        "subject",
        "position since",
    ),
    "tactics": (
        "Club league matches, starting shapes, shots, creation and chances conceded. Optional from date.",
        "subject",
        "since",
    ),
    "match_file": (
        "Investigate an earlier fixture by numeric fixture ID. Choose a match section as for inspect.",
        "fixture",
        "section",
    ),
    "campaign": (
        "Compare a club's league season at a past date. Returns results, opponent ranks then and shooting.",
        "subject until",
        "",
    ),
    "signings": (
        "Club arrivals including loans, fees and subsequent recorded league performances since a date.",
        "subject",
        "since",
    ),
    "finances": (
        "Historical deal sizes, fee spending and receipts over preceding year. No assumed funds.",
        "subject",
        "",
    ),
    "recruit": (
        "Investigate candidates for a club by observed position code across leagues. Optional ceiling on previous fee in GBP. No evidence of interest.",
        "subject position",
        "max_fee",
    ),
}


class Investigations:
    def _club_id(self, subject):
        kind, uid = self.resolve(subject)
        if kind != "club":
            raise ValueError
        return uid

    def _period(self, uid, since):
        from app.services.story_leads_now import _window

        league = q._one(
            self.c,
            """select f.competition_uid id from fixtures f join competitions l on l.fm_uid=f.competition_uid
            where l.scope='league' and f.date<=:d and f.home_goals is not null and (f.home_uid=:u or f.away_uid=:u)
            order by f.date desc,f.id desc limit 1""",
            u=uid,
            d=str(self.day),
        )
        if not league:
            raise ValueError
        start = date.fromisoformat(str(since or _window(self.world, league["id"])[0]))
        if not 0 <= (self.day - start).days <= 366:
            raise ValueError
        return dict(u=uid, l=league["id"], a=str(start), d=str(self.day))

    def match_file(self, fixture, section="overview"):
        ref = str(fixture).removeprefix("match:")
        if ":" in ref:
            when, home, away = ref.split(":")
            rows = q._rows(self.c, """select id from fixtures where date=:when and date<=:day
                            and home_uid=:home and away_uid=:away and home_goals is not null
                            and away_goals is not null limit 2""", when=when, day=str(self.day),
                           home=int(home), away=int(away))
            if len(rows) != 1:
                raise ValueError("Expected one completed fixture by the archive cutoff")
            ref = rows[0]["id"]
        fid = int(ref)
        if not 0 < fid < 2**63 or not q._one(
            self.c, "select id from fixtures where id=:i and date<=:d", i=fid, d=str(self.day)
        ):
            raise ValueError
        desk = type(self).for_match(self.c, fid, self.library)
        return desk.inspect("match", section)

    def campaign(self, subject, until):
        uid = self._club_id(subject)
        day = date.fromisoformat(until)
        if day > self.day:
            raise ValueError
        past = type(self)(self.c, day, self.library)
        league = past._period(uid, None)["l"]
        fid = q._one(
            self.c,
            """select id from fixtures where competition_uid=:l and (home_uid=:u or away_uid=:u)
            and home_goals is not null and date<=:d order by date desc,id desc limit 1""",
            l=league,
            u=uid,
            d=str(day),
        )
        return type(self)(self.c, day, self.library, fid["id"]).season(f"club:{uid}")

    def squad(self, subject, position=None, since=None):
        params = self._period(self._club_id(subject), since)
        rows = q._rows(
            self.c,
            """select 'person:'||p.fm_uid id,p.name,p.birth_date,m.start_position role,
          (select max(i.as_of) from injuries i where i.person_uid=p.fm_uid and i.current=1
             and i.injured_on<=i.as_of and i.as_of<=:d and i.as_of>=:a) injured_as_of,
          count(*) games,round(avg(nullif(m.rating,0)),2) rating,sum(m.goals) goals,sum(m.assists) assists,
          sum(m.key_passes) key_passes,sum(m.shots) shots, max(f.date) last_played
          from fixtures f join match_players m on f.id=m.fixture_id join people p on m.person_uid=p.fm_uid
          where f.competition_uid=:l and f.date between :a and :d and m.played>0
          and ((m.side=0 and f.home_uid=:u) or (m.side=1 and f.away_uid=:u))
          and (:role is null or m.start_position=:role)
          group by m.person_uid,m.start_position order by m.start_position is null,role,games desc,p.fm_uid""",
            role=position,
            **params,
        )
        for row in rows:
            if not row["injured_as_of"] or row["injured_as_of"] < row["last_played"]:
                row.pop("injured_as_of")
            born = row.pop("birth_date")
            if born:
                b = date.fromisoformat(str(born))
                row["age"] = self.day.year - b.year - ((self.day.month, self.day.day) < (b.month, b.day))
            row["role"] = row["role"] or "substitute or no starting role"
            row["from"] = params["a"]
        return rows

    def tactics(self, subject, since=None):
        params = self._period(self._club_id(subject), since)
        rows = q._rows(
            self.c,
            """select f.id fixture,f.date,h.name home,a.name away,
          f.home_goals hg,f.away_goals ag,case when f.home_uid=:u then 0 else 1 end side,
          m.side as team,sum(m.shots) shots,sum(m.shots_on_target) on_target,
          round(sum(m.xg),2) player_xg,sum(m.key_passes) key_passes,sum(m.crosses) crosses,
          sum(m.crosses_completed) completed,sum(m.mistakes_leading_to_goal) errors_to_goal
          from fixtures f join teams h on f.home_uid=h.fm_uid join teams a on f.away_uid=a.fm_uid
          join match_players m on f.id=m.fixture_id and m.played>0
          where f.competition_uid=:l and (f.home_uid=:u or f.away_uid=:u) and f.date between :a and :d
          and f.home_goals is not null group by f.id,m.side order by f.date desc,f.id desc""",
            **params,
        )
        games = {}
        for row in rows:
            fid = row.pop("fixture")
            day = row.pop("date")
            result = f"{row.pop('home')} {row.pop('hg')}-{row.pop('ag')} {row.pop('away')}"
            game = games.setdefault(fid, dict(fixture=fid, date=day, result=result))
            game["own" if row.pop("side") == row.pop("team") else "opponent"] = row
        roles = q._rows(
            self.c,
            """select f.id,m.side,m.start_position role from fixtures f join match_players m on f.id=m.fixture_id
          where f.competition_uid=:l and (f.home_uid=:u or f.away_uid=:u) and f.date between :a and :d
          and m.start_position is not null and m.played>0 order by f.id,m.side,m.seq""",
            **params,
        )
        from collections import Counter

        shapes = {}
        for x in roles:
            shapes.setdefault(x["id"], {}).setdefault(x["side"], Counter())[x["role"]] += 1
        for fid, game in games.items():
            for side, counts in shapes.get(fid, {}).items():
                game["away_starts" if side else "home_starts"] = " ".join(f"{n}×{k}" for k, n in counts.items())
        return list(games.values())

    def signings(self, subject, since=None):
        params = self._period(self._club_id(subject), since)
        return q._rows(
            self.c,
            """select t.date,'person:'||p.fm_uid id,p.name,h.name origin,t.kind,t.fee fee_gbp,
          count(m.fixture_id) subsequent_league_appearances,count(m.start_position) starts,sum(m.goals) goals,
          sum(m.assists) assists,round(avg(nullif(m.rating,0)),2) rating
          from transfers t join people p on p.fm_uid=t.person_uid left join teams h on t.from_uid=h.fm_uid
          left join fixtures f on f.competition_uid=:l and f.date between t.date and :d and (f.home_uid=:u or f.away_uid=:u)
          left join match_players m on m.fixture_id=f.id and m.person_uid=t.person_uid and m.played>0
            and ((m.side=0 and f.home_uid=:u) or (m.side=1 and f.away_uid=:u))
          where t.to_uid=:u and t.date between :a and :d and t.kind in (1,2,3,4,6,7,8)
          group by t.person_uid,t.date,t.kind,t.from_uid order by t.date desc,t.fee desc,t.person_uid""",
            **params,
        )

    def finances(self, subject):
        uid = self._club_id(subject)
        start = str(self.day - timedelta(days=364))
        moves = q._rows(
            self.c,
            """select case when to_uid=:u then 'in' else 'out' end direction,
          count(*) deals,sum(fee) recorded_gbp,max(fee) highest_gbp from transfers
          where (to_uid=:u or from_uid=:u) and date between :a and :d and kind in (1,2,3,4,6,7,8)
          group by direction""",
            u=uid,
            a=start,
            d=str(self.day),
        )
        return dict(
            name=self.world.name(uid),
            since=start,
            fees=moves,
            scope="Recorded base fees incl loans, not cash flow. No public budget confirmed.",
        )

    def recruit(self, subject, position, max_fee=None):
        uid = self._club_id(subject)
        finances = self.finances(subject)
        ceiling = (
            int(max_fee)
            if max_fee is not None
            else next((r["highest_gbp"] for r in finances["fees"] if r["direction"] == "in"), None)
        )
        if ceiling is None or not 0 <= ceiling < 2**53:
            raise ValueError
        snapshot = q._one(
            self.c,
            """select transfer_budget from club_finances where club_uid=:u
          and game_date<=:d order by game_date desc limit 1""",
            u=self.world.team(uid).get("club_uid"),
            d=str(self.day),
        )
        if snapshot and snapshot["transfer_budget"] is not None:
            ceiling = min(ceiling, max(0, snapshot["transfer_budget"]))
        rows = q._rows(
            self.c,
            """with played as (
          select m.person_uid pid,case m.side when 0 then f.home_uid else f.away_uid end team,
          l.name league,count(*) starts,round(avg(nullif(m.rating,0)),2) rating,sum(m.goals) goals,
          sum(m.assists) assists,max(f.date) last_start
          from fixtures f join competitions l on l.fm_uid=f.competition_uid
          join match_players m on f.id=m.fixture_id
          where f.date between :a and :d and m.start_position=:role and m.played>0 and l.scope='league'
          group by pid,team,l.fm_uid having count(*)>=3)
          select 'person:'||p.fm_uid id,p.name,h.name club,x.league,x.starts,x.last_start,x.rating,x.goals,x.assists,
          t.fee previous_fee_gbp,t.date moved,t.kind,ct.expires contract_end
          from played x join teams h on h.fm_uid=x.team join people p on p.fm_uid=x.pid
          left join transfers t on t.person_uid=x.pid and t.to_uid=x.team and t.date=(
            select max(date) from transfers where person_uid=x.pid and date<=:d)
          left join contracts ct on ct.person_uid=x.pid and ct.team_uid=x.team and ct.job='Player'
             and ct.as_of<=:d and ct.first_seen<=:d and ct.expires>=:d
          where x.team!=:u and (t.fee between 1 and :cap or ct.expires<=:soon)
          and not exists (select 1 from transfers z where z.person_uid=x.pid and z.date between x.last_start and :d and z.to_uid!=x.team)
          order by x.starts desc,x.rating desc,x.pid limit 48""",
            a=str(self.day - timedelta(days=120)),
            d=str(self.day),
            role=position,
            u=uid,
            cap=ceiling,
            soon=str(self.day + timedelta(days=365)),
        )
        for row in rows:
            row["scope"] = (
                "Last 120 days, 3+ league starts. Previous fee or expiring contract only. Verify current club, price and availability. No evidence of interest."
            )
            row["role"] = position
        return rows

    def player_rates(self, subject, since=None):
        from app.services.player_benchmarks import player_rates

        kind, uid = self.resolve(subject)
        start = date.fromisoformat(str(since)) if since else self.day - timedelta(days=179)
        if kind != "person" or not 0 <= (self.day - start).days <= 366:
            raise ValueError
        return player_rates(self.c, uid, self.day, start)

    def rankings(self, position="all", profile=None, subject=None, league=0, days=180, minimum=450, role=None, duty=None):
        from app.services.player_benchmarks import leaders

        args = dict(league=int(league), days=int(days), minimum=int(minimum))
        data = leaders(self.c, self.day, position, profile, role=role, duty=duty, **args)
        rows = data["rows"]
        if subject:
            rows = rows + data["provisional"]
            kind, uid = self.resolve(subject)
            field = {"club": "team", "person": "uid"}[kind]
            rows = [r for r in rows if r[field] == uid]
        if data["profile"] == "fm":
            return [dict(id=f"person:{r['uid']}",name=r["name"],club=r["club"],competition=r["competition"],
                         profile="fm",rank=r["rank"],pool=data["total"],season_average=r["season_avg"],
                         season_average_source="FM league record",since=r["season_start"],as_of=str(self.day),
                         rated_appearances=r["rated_games"],starts=r["starts"],substitutes=r["subs"],
                         minutes=r["minutes"]) for r in rows]
        if data["profile"] == "role":
            return [
                dict(
                    id=f"person:{r['uid']}",
                    name=r["name"],
                    club=r["club"],
                    competition=r["competition"],
                    profile="role",
                    season_average=r["season_avg"],
                    season_minutes=r["season_minutes"],
                    fm_rank=r.get("fm_rank"),
                    fm_pool=data["fm_pool"],
                    season_average_source="FM league record" if r["fm_verified"] else "Match report estimate",
                    estimated_season_average=None if r["fm_verified"] else r["season_avg"],
                    rated_appearances=r["rated_games"],
                    coverage_pct=r["coverage_pct"],
                    season_claim_allowed=r["season_claim_allowed"],
                    **(
                        {
                            "role_score": round(r["role_scores"][role]["value"], 2),
                            "role_score_minutes": r["role_scores"][role]["minutes"],
                        }
                        if role in r["role_scores"]
                        else {}
                    ),
                    scope="Domestic only" if data["local_only"] else "Leading league benchmark",
                    since=str(data["start"]),
                    starts=r["starts"],
                    minutes=r["minutes"],
                    shots=r["shots"],
                    assignments=[
                        dict(
                            role=p["role"],
                            duty=p["duty"],
                            opening_duty=p["duty"] if p["recorded_minutes"] else None,
                            recorded_duty_minutes=p["recorded_minutes"],
                            fixed_duty_minutes=p["derived_minutes"],
                            season_measures=p["season_measures"],
                            **(
                                {
                                    "shots_faced": p["shots"],
                                    "goals_conceded": p["conceded"],
                                    "xg_on_target_faced": round(p["expected"], 3),
                                }
                                if p["position"] == "keeper"
                                else {}
                            ),
                            position=p["position"],
                            minutes=p["minutes"],
                            score_group=p.get("score_pool"),
                            score_peers=p.get("score_peers"),
                            elite_group=p.get("benchmark"),
                            elite_peers=p.get("peers"),
                            covered_minutes=p["covered"],
                            recovered_from_league_record=p["recovered"],
                            percentiles={m: round(v, 1) for m, v in p.get("percentiles", {}).items()},
                            figures={m: round(p[m], 3) if p[m] is not None else None for m in p["metrics"]},
                            elite_reference_medians={
                                m: round(b["elite"], 3) if b["elite"] is not None else None
                                for m, b in p.get("bench", {}).items()
                            },
                        )
                        for p in r["parts"]
                    ],
                    caveat="Cite role minutes out of season minutes. Use only season_measures for season claims "
                    "(at least 90% covered). Otherwise describe only the measured sample. Fixed duty comes from "
                    "the role, not the opening plan. Counts per 90, accuracy and conversion in %, keeper gap per "
                    "100 faced, losses per 100 attempted passes. Lower losses and offsides score higher.",
                )
                for r in rows
            ]
        return [
            dict(
                id=f"person:{r['uid']}",
                name=r["name"],
                club=r["club"],
                competition=r["competition"],
                profile=data["profile"],
                rank=r.get("rank"),
                pool=data["total"],
                score=round(r["score"], 2) if "score" in r else None,
                scope="Domestic only" if data["league"] else "Leading divisions by save competition reputation",
                since=str(data["start"]),
                starts=r["starts"],
                minutes=r["minutes"],
                **(
                    dict(
                        shots_total=r["shots_total"],
                        goals_conceded_total=r["goals_conceded"],
                        measured_starts=r["measured_starts"],
                        measured_minutes=r["measured_minutes"],
                        measured_shots=r["shots"],
                        measured_goals_conceded=r["conceded"],
                        measured_xg_on_target=round(r["expected"], 3) if r["expected"] is not None else None,
                        xg_gap_per_100=round(r["xg_gap_per_100"], 3) if "rank" in r else None,
                        evidence="xG of on-target attempts minus conceded per 100 faced. Compare peers only. This cannot identify keeper errors."
                        if "rank" in r
                        else f"Unranked. Needs {data['min_shots']} shots and {minimum} minutes with shot xG.",
                    )
                    if data["profile"] == "save"
                    else dict(per90_except_percent={m: round(r[m], 3) for m in data["metrics"]})
                ),
                elite_reference_medians={
                    m: round(b["elite"], 3) if b["elite"] is not None else None for m, b in data["bench"].items()
                },
                caveat="Only starts with all profile figures. Position-wide comparison. Duties not separated. No projection across leagues.",
            )
            for r in rows
        ]
