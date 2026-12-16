"""Dated leads for a fixture. Each row stands alone when copied into a notebook."""

from app.services import world_queries as q


def _returns(desk, side, club, other, person):
    # Use games actually played, not registrations or a season total that may include later matches.
    rows = q._rows(
        desk.c,
        """
        with past as (
          select p.fm_uid uid,p.name,f.date,f.id fixture,old.goals,
                 case when old.side=0 then f.away_uid else f.home_uid end against_uid,
                 count(*) over (partition by p.fm_uid) games_on_file,
                 row_number() over (partition by p.fm_uid order by f.date desc,f.id desc) recency
          from match_players now join people p on p.fm_uid=now.person_uid
          join match_players old on old.person_uid=now.person_uid and old.played=1
          join fixtures f on f.id=old.fixture_id
          where now.fixture_id=:fixture and now.side=:side and now.played=1
            and (:person is null or p.fm_uid=:person)
            and f.date<:day and f.home_goals is not null and f.away_goals is not null
            and (case when old.side=0 then f.home_uid else f.away_uid end)=:other
        )
        select past.*,t.name against from past join teams t on t.fm_uid=against_uid
        where recency=1 order by date desc,uid
        """,
        fixture=desk.fixture_id,
        side=side,
        person=person,
        day=str(desk.day),
        other=other,
    )
    for row in rows:
        uid = row["uid"]
        moves = q._rows(
            desk.c,
            """
            select t.date,t.kind,a.name origin,b.name destination from transfers t
            join teams a on a.fm_uid=t.from_uid join teams b on b.fm_uid=t.to_uid
            where t.person_uid=:p and t.date<=:d and t.to_uid in (:club,:other)
            order by t.date desc limit 2""",
            p=uid,
            d=str(desk.day),
            club=club,
            other=other,
        )
        for move in moves:
            move["kind"] = q.TRANSFER_KINDS.get(move["kind"], "move")
        yield dict(
            player=row["name"],
            id=f"person:{uid}",
            playing_for=desk.world.name(club),
            played_for_today_opponent=desk.world.name(other),
            games_on_file=row["games_on_file"],
            latest_game={k: row[k] for k in ("date", "fixture", "against", "goals")},
            moves=moves,
        )


def _colleagues(desk, uid):
    return q._rows(
        desk.c,
        """
        select p.name player,'person:'||p.fm_uid id,other.name opponent,'person:'||other.fm_uid opponent_id,
               t.name shared_team,count(*) games_together,max(f.date) latest
        from match_players now join people p on p.fm_uid=now.person_uid
        join match_players old on old.person_uid=p.fm_uid and old.played=1
        join fixtures f on f.id=old.fixture_id
        join teams t on t.fm_uid=case when old.side=0 then f.home_uid else f.away_uid end
        join match_players mate on mate.fixture_id=f.id and mate.side=old.side and mate.played=1
        join match_players rival on rival.fixture_id=now.fixture_id and rival.side!=now.side
            and rival.person_uid=mate.person_uid and rival.played=1
        join people other on other.fm_uid=rival.person_uid
        where now.fixture_id=:fixture and now.person_uid=:uid and now.played=1
          and f.date<:day and f.home_goals is not null and f.away_goals is not null
        group by other.fm_uid,t.fm_uid order by games_together desc,latest desc,other.fm_uid,t.fm_uid limit 12
        """,
        fixture=desk.fixture_id,
        uid=uid,
        day=str(desk.day),
    )


def connections(desk, subject="match"):
    if not desk.fixture or str(desk.day) != str(desk.fixture["date"]):
        return []
    kind, uid = desk.resolve(subject)
    teams = [desk.fixture[s + "_uid"] for s in ("home", "away")]
    leads = []
    context = []
    for side, club in enumerate(teams):
        other = teams[1 - side]
        if kind == "club" and uid != club:
            continue
        leads.extend(_returns(desk, side, club, other, uid if kind == "person" else None))
        manager = desk.club(club, "manager")
        if manager and (kind != "person" or manager["id"] == f"person:{uid}"):
            spell = q._one(
                desk.c,
                """select started,ended from manager_spells where team_uid=:other
                and person_uid=:p and ended<:d and started<=ended order by ended desc limit 1""",
                other=other,
                p=int(manager["id"].split(":")[1]),
                d=str(desk.day),
            )
            if spell:
                leads.append(
                    dict(
                        manager=manager,
                        managing=desk.world.name(club),
                        previously_managed=desk.world.name(other),
                        **spell,
                    )
                )
        if kind == "person":
            continue
        name = desk.world.name(club)
        rival = desk.world.name(other)
        memories = [m for m in desk.history(f"club:{club}") if rival and rival in (m.get("line") or "")]
        context.extend(dict(club=name, memory=m) for m in memories[:2])
        for target in desk.club(club, "expectations"):
            text = target["objective"] or ""
            if (rival and rival in text) or (desk.fixture["competition"] and desk.fixture["competition"] in text):
                context.append(dict(club=name, **target))
    if kind == "person":
        return leads + _colleagues(desk, uid)
    return leads + context
