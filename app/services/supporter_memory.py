"""Private newspaper research. Replay public events at the issue cutoff, never write social posts."""

from collections import Counter, defaultdict
from datetime import date, timedelta
from hashlib import blake2b

from app.services import world_queries as q
from app.services.story_leads import Lead, _World, followed_clubs


def number(*parts):
    return int.from_bytes(blake2b(str(parts).encode(), digest_size=8).digest(), "big")


def strength(days, half_life):
    return 2 ** (-days / half_life)


def voices(club, day, accounts):
    # A stable birth cohort, including when producing an older edition. No new accounts.
    pool = [(a.name, (a.persona or {}).get("temper", "regular")) for a in accounts]
    if not pool:
        pool = [(None, t) for t in ("oldtimer", "young", "nerd", "critic", "optimist")]
    result = []
    for name, temper in pool:
        seed = number(club, name, temper)
        age = {"oldtimer": 56, "young": 17}.get(temper, 28) + seed % (9 if temper == "young" else 19)
        birth = 2064 - age
        if not 16 <= day.year - birth <= 95:
            continue
        result.append(dict(name=name, outlook=temper, since=birth + 6 + seed % 5, patience=21 + seed % 70, seed=seed))
    return result


def selection(rows, fan, day):
    """Rank actual senior starters within their observed positions. Counts fade separately for each fan."""
    scores = defaultdict(float)
    starts = Counter()
    goals = Counter()
    appearances = Counter()
    ratings = defaultdict(list)
    for r in rows:
        age = (day - date.fromisoformat(r["day"])).days
        if age < 0 or age > 180 or not r["pos"] or not r["name"]:
            continue
        key = r["pos"], r["uid"], r["name"]
        appearances[key] += 1
        starts[key] += int(r["started"])
        if r["rating"]:
            ratings[key].append(r["rating"])
        goals[key] += r["goals"] or 0
        # A persistent soft spot for particular players, and different tolerance for poor form.
        affection = 0.85 + number(fan["seed"], r["uid"]) % 31 / 100
        form = (r["rating"] or 6.7) - 6.7
        scores[key] += (
            affection
            * strength(age, fan["patience"])
            * (1 if r["started"] else 0.65)
            * (0.55 + form * (1.3 if fan["outlook"] == "critic" else 0.8) + 0.25 * (r["goals"] or 0))
        )
    result = []
    for k in sorted(scores, key=scores.get, reverse=True):
        # Even unknown youngsters must have earned attention on a senior league pitch.
        if starts[k] < 2 and not (
            appearances[k] >= 3
            and (goals[k] >= 2 or (len(ratings[k]) >= 3 and sum(ratings[k]) / len(ratings[k]) >= 7.2))
        ):
            continue
        result.append(dict(position=k[0], player=k[2], starts=starts[k], appearances=appearances[k], goals=goals[k]))
    return result


def recollection(w, club, fan, game, history, honours, relations):
    choices = []
    for r in history:
        when = date.fromisoformat(r["day"])
        if when >= game or when.year < fan["since"]:
            continue
        margin = r["gf"] - r["ga"]
        same = r["opponent"] == club["opponent"]
        if not same and abs(margin) < 3:
            continue
        life = fan["patience"] * (5 if abs(margin) >= 3 else 1)
        weight = strength((game - when).days, life) * (3 if same else 1)
        if weight > 0.2:
            choices.append(
                (
                    weight,
                    dict(date=r["day"], opponent=w.name(r["opponent"]), club_goals=r["gf"], opponent_goals=r["ga"]),
                )
            )
    for r in honours:
        personal = r["year"] >= fan["since"]
        weight = strength(game.year - r["year"], 32 if r["place"] == 1 else 12)
        weight *= (2 if fan["outlook"] == "oldtimer" else 0.8) if personal else 0.25
        if weight > 0.08:
            choices.append(
                (
                    weight,
                    dict(
                        competition=r["name"],
                        year=r["year"],
                        place=r["place"],
                        source="within living memory" if personal else "inherited club history only",
                    ),
                )
            )
    for r in relations:
        if not r["permanent"] or r["relation"] != "favourite":
            continue
        group = q.relation_group(r["relation"], r["level"], True)
        choices.append(
            (
                0.7 if group == "Legend" else 0.35,
                dict(person=r["name"], standing=group, source="club tradition only, no claim of seeing them play"),
            )
        )
    if choices:

        def rank(item):
            return item[0] * (0.4 + number(fan["seed"], item[1], club["opponent"]) % 100 / 100)

        return max(choices, key=rank)[1]


def debate(w, event, fans, previous):
    team, comp = event["team"], event["competition_uid"]
    day = date.fromisoformat(event["day"])
    params = dict(t=team, end=str(day), start=str(day - timedelta(days=180)), c=comp)
    rows = w.rows(
        """
        select f.date day,coalesce(m.start_position,m.end_position) pos,
        m.start_position is not null started,m.person_uid uid,p.name,m.goals,m.rating,p.birth_date
        from fixtures f join match_players m on m.fixture_id=f.id and m.side=(f.away_uid=:t)
        join people p on p.fm_uid=m.person_uid
        where (f.home_uid=:t or f.away_uid=:t) and f.competition_uid=:c
        and f.date between :start and :end and coalesce(m.start_position,m.end_position) is not null and m.played=1
        order by f.date desc,m.seq""",
        **params,
    )
    history = w.rows(
        """
        select date day,case when home_uid=:t then away_uid else home_uid end opponent,
        case when home_uid=:t then home_goals else away_goals end gf,
        case when home_uid=:t then away_goals else home_goals end ga
        from fixtures where (home_uid=:t or away_uid=:t) and competition_uid=:c
        and date<:end and home_goals is not null and away_goals is not null order by date desc limit 80""",
        **params,
    )
    honours = w.rows(
        """
        select e.year,e.place,c.name from edition_places e join competitions c on e.competition_uid=c.fm_uid
        join competition_editions d on d.competition_uid=e.competition_uid and d.year=e.year
        where e.team_uid=:t and e.place in (1,2) and d.decided_on<:end
        and (c.level=1 or (c.scope='cup' and c.reputation>=150)) order by e.year desc limit 24""",
        **params,
    )
    relations = w.rows(
        """
        select p.name,r.relation,r.permanent,r.level from club_relations r join people p on p.fm_uid=r.subject_uid
        where r.club_uid=:t and r.as_of<=:cutoff and r.relation='favourite' and r.permanent=1
        order by r.level desc,r.subject_uid limit 12""",
        t=team,
        cutoff=str(w.until),
    )
    facts = dict(
        club=w.name(team),
        opponent=w.name(event["opponent"]),
        date=event["day"],
        competition=w.comp(comp)["name"],
        club_goals=event["gf"],
        opponent_goals=event["ga"],
        shots=event["shots"],
        on_target=event["on_target"],
        supporters=[],
    )
    if not event["gf"]:
        loan = w.rows(
            """
            select p.name,b.name borrowing_club,m.goals,m.start_position position
            from fixtures f join match_players m on m.fixture_id=f.id
            join people p on p.fm_uid=m.person_uid join transfers x on x.person_uid=m.person_uid
            join teams b on b.fm_uid=x.to_uid
            where f.date=:end and f.competition_uid=:c and m.goals>0 and x.kind=3 and x.from_uid=:t
            and x.to_uid=case when m.side=0 then f.home_uid else f.away_uid end
            and x.date between date(:end,'-1 year') and :end and not exists
            (select 1 from transfers y where y.person_uid=x.person_uid and y.date>x.date and y.date<=:end)
            order by m.goals desc,p.fm_uid limit 1""",
            **params,
        )
        if loan:
            facts["loan_scorer_same_day"] = loan[0]
    starters = [r for r in rows if r["day"] == event["day"] and r["started"]]
    recent_memories = [
        voice.get("memory")
        for printed, old in previous
        if 0 < (day - printed).days <= 90
        for voice in old["supporters"]
    ]
    for fan in fans:
        voice = dict(name=fan["name"], outlook=fan["outlook"], following_since=fan["since"])
        memory = recollection(w, event, fan, day, history, honours, relations)
        if memory and memory not in recent_memories and not any(v.get("memory") == memory for v in facts["supporters"]):
            voice["memory"] = memory
        ranked = selection(rows, fan, day)
        # Recover a preference in each slot of the observed formation. Only forward
        # the disputed place to the writer, keeping the rest of the team private.
        choices = defaultdict(list)
        for option in ranked:
            choices[option["position"]].append(option)
        focus = ("GK", "D ") if event["ga"] - event["gf"] >= 3 else ("ST", "AM")
        for starter in sorted(starters, key=lambda r: (not r["pos"].startswith(focus), r["rating"] or 7)):
            if not starter["pos"].startswith(focus):
                continue
            candidates = choices[starter["pos"]]
            if len(candidates) < 2:
                continue
            voice["selection"] = dict(
                actual_starter=starter["name"],
                personal_pick=candidates[0],
                comparison=next((r for r in candidates[1:] if r["player"] == starter["name"]), candidates[1]),
                league_appearances_in_role_since=params["start"],
            )
            prospect = next((r for r in candidates if r["starts"] <= 1), None)
            if prospect:
                born = next(r["birth_date"] for r in rows if r["name"] == prospect["player"])
                age = q.age_on(born, day) if born else None
                if age is not None and age <= 21:
                    voice["young_player_with_senior_evidence"] = dict(prospect, age=age)
            break
        for printed, old in previous:
            if printed >= day or strength((day - printed).days, fan["patience"]) < 0.2:
                continue
            prior = next(
                (
                    v
                    for v in old["supporters"]
                    if v["name"] == fan["name"] and v["outlook"] == fan["outlook"] and v.get("selection")
                ),
                None,
            )
            if prior:
                voice["earlier_preference"] = dict(date=old["date"], **prior["selection"]["personal_pick"])
                break
        facts["supporters"].append(voice)
    return facts


def candidates(w, accounts, past):
    # Require complete shot records. Missing tracking must never become "zero attempts".
    events = w.rows(
        """
        select f.id,f.date day,f.competition_uid,
        case when m.side=0 then home_uid else away_uid end team,
        case when m.side=0 then away_uid else home_uid end opponent,
        case when m.side=0 then home_goals else away_goals end gf,
        case when m.side=0 then away_goals else home_goals end ga,
        sum(m.shots) shots,sum(m.shots_on_target) on_target
        from fixtures f join competitions c on c.fm_uid=f.competition_uid
        join match_players m on m.fixture_id=f.id
        where f.date>:start and f.date<=:end and c.scope='league' and c.level in (1,2)
        and f.home_goals is not null and f.away_goals is not null and m.played=1
        group by f.id,m.side having count(m.shots)=count(*) and count(m.shots_on_target)=count(*)
        and count(*)>=11 and (ga-gf>=3 or (gf=0 and (sum(m.shots)=0 or sum(m.shots_on_target)>=6)))
        order by day desc,f.id,m.side""",
        start=str(max(w.since, w.until - timedelta(days=14))),
        end=str(w.until),
    )

    def priority(e):
        return (w.followed(e["team"]), not e["shots"], w.rep(e["team"]) or 0, e["day"])

    chosen = set()
    for e in sorted(events, key=priority, reverse=True):
        team = e["team"]
        if team in chosen or not (w.followed(team) or (w.rep(team) or 0) >= 6500):
            continue
        earlier = past.get(team, [])
        if any((w.until - d).days < 21 for d, _ in earlier):
            continue
        day = date.fromisoformat(e["day"])
        cast = voices(team, day, accounts.get(team, []))
        if not cast:
            continue
        # Invite a familiar voice back when a previous judgement is still fresh.
        known = {
            (v["name"], v["outlook"])
            for printed, old in earlier
            if 0 < (day - printed).days <= 90
            for v in old["supporters"]
        }
        cast.sort(key=lambda v: number(e["id"], v["seed"]))
        if known:
            returning = next((v for v in cast if (v["name"], v["outlook"]) in known), None)
            if returning:
                cast.remove(returning)
                cast.insert(0, returning)
        facts = debate(w, e, cast[:2], earlier)
        if not any(v.get("memory") or v.get("selection") for v in facts["supporters"]):
            continue
        chosen.add(team)
        angle = (
            "a loan scorer while the first team drew a blank"
            if facts.get("loan_scorer_same_day")
            else "no attempts on goal"
            if not e["shots"]
            else "a heavy defeat"
            if e["ga"] - e["gf"] >= 3
            else "chances wasted"
        )
        yield Lead(
            "supporter_view",
            f"{facts['club']} supporters weigh up {angle} against {facts['opponent']}",
            day,
            w.weight(e["competition_uid"]) * (16 if not e["shots"] or facts.get("loan_scorer_same_day") else 12),
            facts,
            [f"club:{team}", f"club:{e['opponent']}"],
            w.beats_for(team, competition_uid=e["competition_uid"]),
            slug=f"{team}:{e['id']}",
        )
        if len(chosen) >= 5:
            break


def pitches(connection, since, until):
    from app.models.social import FAN, SocialAccount
    from app.models.world_soccer_article import WorldSoccerArticle as Article
    from app.models.world_soccer_issue import WorldSoccerIssue as Issue

    accounts, past = defaultdict(list), defaultdict(list)
    for fan in (
        SocialAccount.query.with_entities(SocialAccount.club_uid, SocialAccount.name, SocialAccount.persona)
        .filter(SocialAccount.kind == FAN)
        .order_by(SocialAccount.id)
    ):
        accounts[fan.club_uid].append(fan)
    for article, printed in (
        Article.query.with_entities(Article.lead, Issue.publication_date)
        .join(Issue, Issue.id == Article.issue_id)
        .filter(
            Article.lead_key.like("supporter_view:%"),
            Issue.status == "published",
            Issue.publication_date.between(until - timedelta(days=240), until),
        )
        .order_by(Issue.publication_date.desc())
    ):
        if article and article.get("kind") == "supporter_view":
            past[int(article["slug"].split(":")[0])].append((printed, article["facts"]))
    return list(candidates(_World(connection, since, until, followed_clubs()), accounts, past))
