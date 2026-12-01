"""The inquest (23 Nov 2026): the post-mortem the English papers run when a side that should have done well did not.

The user: "One thing we don't have is the inquisition articles, the skewering articles that English media have, the
post-tournament trials, post season nastiness when teams mess up and fail where expected to succeed."

- tournament(w, t, ...): a favourite of a national tournament (the top quarter of the field by the strength of its best
  eleven, tournament_expectations.ranking) out at least one round earlier than its squad promised: the two strongest
  squads should reach the final, the next two the semi-finals, the rest of the top quarter the quarter-finals.
- seasons(w): a club among the top EXPECTED_TOP of its top-division league by squad strength that finished
  DROP_PLACES or more below that place, once its league has ended.

The facts are the case for the prosecution: the road, the exit or the final table, the manager, the players who did not
deliver (the lowest average ratings among the regulars), the costly signings and how they played, the worst defeats. The
reckoning of the squads is told in words only (tournament_expectations.WHOSE: the 4th wall).
"""

from __future__ import annotations

from datetime import date

from app.services import world_queries as q

INQUEST_SIZE = 1.5  # on the news scale: a favourite's failure is a big story
EXPECTED_TOP, DROP_PLACES = 6, 5  # a club in its league's top six on paper that finished five places lower or more
REGULAR_SHARE = 0.4  # a regular played this share of his side's games
WORST = 3  # the players, defeats and signings listed
SIGNING_FEE = 5_000_000
# how deep a round is: the groups 0 ... the final 5
DEPTHS = (("Final", 5), ("Third", 4), ("Semi", 4), ("Quarter", 3), ("16", 2), ("32", 1))


def _depth(name: str | None) -> int:
    name = name or ""
    return next((d for key, d in DEPTHS if key in name), 0)


def _expected_depth(rank: int, of: int) -> int | None:
    """The round a favourite's squad promised: the final for the two strongest, the semi-finals for the next two, the
    quarter-finals for the rest of the top quarter; nothing for the others."""
    if rank > max(2, round(of * 0.25)):
        return None
    return 5 if rank <= 2 else 4 if rank <= 4 else 3


DEPTH_WORDS = {5: "the final", 4: "the semi-finals", 3: "the quarter-finals", 2: "the last sixteen", 1: "the last thirty-two", 0: "the group stage"}


def _ordinal(n: int) -> str:
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def _players(w, games: list[dict], team: int) -> list[dict]:
    """Each player's games, goals and average rating for the team in these games (match reports)."""
    ids = ",".join(str(int(f["id"])) for f in games) or "0"
    rows = w.rows(f"select mp.person_uid, p.name, p.reputation_world rep, count(*) games, sum(coalesce(mp.goals, 0)) goals, "
                  f"avg(mp.rating) rating from match_players mp join fixtures f on f.id = mp.fixture_id join people p on p.fm_uid = mp.person_uid "
                  f"where mp.fixture_id in ({ids}) and mp.played > 0 and mp.rating > 0 and "
                  f"(case mp.side when 0 then f.home_uid else f.away_uid end) = :t group by mp.person_uid", t=team)
    return [r for r in rows if r["name"]]


def _verdicts(players: list[dict], played: int) -> dict:
    regulars = [p for p in players if p["games"] >= max(2, REGULAR_SHARE * played)]
    stars = sorted(regulars, key=lambda p: -(p["rep"] or 0))[:4]
    worst = sorted(regulars, key=lambda p: p["rating"])[:WORST]

    def line(p: dict) -> str:
        return f"{p['name']}: {p['games']} games, {p['goals'] or 'no'} goal{'' if p['goals'] == 1 else 's'}, an average rating of {p['rating']:.1f}"

    return {"the_big_names_and_how_they_played": [line(p) for p in stars] or None,
            "the_poorest_regulars": [line(p) for p in worst if p not in stars or p["rating"] < 6.6] or None}


# The manager's case (23 Nov 2026, the user: "the managers taking a player off, not playing the right player, using crap
# tactics, not calling up a player that could've made a difference, you know how they are")
LEFT_OUT = 3


def _shape(rows: list[dict]) -> str | None:
    """The shape at kick-off from the starters' slots: "4-1-2-2-1" (defence, holding midfield, midfield, attacking midfield, attack)."""
    lines = [sum(1 for r in rows if (r["start_position"] or "").split(" ")[0] == key) for key in ("D", "DM", "M", "AM", "ST")]
    lines = [str(n) for n in lines if n]
    return "-".join(lines) if len(lines) >= 2 else None


def _exit_game(w, f: dict, team: int, before: dict | None, tournament_players: dict[int, dict]) -> dict:
    """The exit game through the manager's choices: the shape, the changes and what came after them, the men left on the
    bench, and the starters of the game before who did not start this one."""
    side = 0 if f["home_uid"] == team else 1
    rows = w.rows("select mp.*, p.name from match_players mp left join people p on p.fm_uid = mp.person_uid "
                  "where mp.fixture_id = :f and mp.side = :s order by mp.seq", f=f["id"], s=side)
    if not rows:
        return {}
    against = [g["minute"] for g in w.rows("select minute from goals where fixture_id = :f and side != :s and kind in (0, 1, 2)", f=f["id"], s=side)]
    changes = []
    offs = sorted((r for r in rows if r["minute_off"] and r["played"]), key=lambda r: r["minute_off"])
    for n, off in enumerate(offs):
        on = next((r for r in rows if r["minute_on"] == off["minute_off"] and r["played"] and r["name"] not in {c[1] for c in changes}), None)
        until = next((o["minute_off"] for o in offs[n + 1:] if o["minute_off"] > off["minute_off"]), 999)
        # each goal against belongs to the last change before it only (a 70th-minute goal told twice became two goals)
        goals = [m for m in against if off["minute_off"] < m <= until]
        changes.append((off["minute_off"], on["name"] if on else None,
                        f"{off['minute_off']}': {off['name']} off (his rating then {off['rating']:.1f})" + (f", {on['name']} on" if on else "")
                        + (f"; the other side's next goal came on {', '.join(str(m) for m in goals)}'" if goals else "")))
    bench = [r for r in rows if not r["played"] and r["name"]]
    benched = sorted(bench, key=lambda r: -(tournament_players.get(r["person_uid"], {}).get("rating") or 0))[:LEFT_OUT]
    starters = {r["person_uid"] for r in rows if r["start_position"]}
    dropped = []
    if before:
        prev = w.rows("select mp.person_uid, p.name, mp.rating from match_players mp join people p on p.fm_uid = mp.person_uid "
                      "where mp.fixture_id = :f and mp.side = :s and mp.start_position is not null",
                      f=before["id"], s=0 if before["home_uid"] == team else 1)
        dropped = [f"{r['name']} (rated {r['rating']:.1f} in the game before)" for r in sorted(prev, key=lambda r: -(r["rating"] or 0))
                   if r["person_uid"] not in starters and r["rating"]][:LEFT_OUT + 1]
    shape_before = None
    if before:
        shape_before = _shape(w.rows("select start_position from match_players where fixture_id = :f and side = :s and start_position is not null",
                                     f=before["id"], s=0 if before["home_uid"] == team else 1))
    shape = _shape([r for r in rows if r["start_position"]])
    return {k: v for k, v in {
        "the_shape_at_kick_off": (shape + (f" (it was {shape_before} in the game before)" if shape_before and shape_before != shape else "")) if shape else None,
        "the_changes": [c[2] for c in changes] or None,
        "left_on_the_bench": [r["name"] + (f" (an average rating of {tournament_players[r['person_uid']]['rating']:.1f} in the tournament)"
                                           if r["person_uid"] in tournament_players else " (not used at the tournament)") for r in benched] or None,
        "dropped_from_the_game_before": dropped or None,
        "what_the_tactics_were": "only the shape is known: the instructions are not known from the save",
    }.items() if v is not None}


def _not_called_up(w, t: dict, team: int) -> list[str]:
    """The nation's in-form players left out of the squad: LEFT_OUT of its best-known with a good league season."""
    nation = (w.team(team) or {}).get("nation_uid")
    if not nation:
        return []
    squad_day = w.rows("select max(as_of) d from national_squads where team_uid = :t and as_of <= :e", t=team, e=str(t["last"]))[0]["d"]
    if not squad_day:
        return []
    squad = {r["person_uid"] for r in w.rows("select person_uid from national_squads where team_uid = :t and as_of = :d", t=team, d=squad_day)}
    season = t["first"].year - (0 if t["first"].month >= 7 else 1)
    rows = w.rows("select p.fm_uid, p.name, p.reputation_world rep, t.name club, sum(ps.starts) starts, sum(ps.goals) goals, "
                  "sum(ps.rating_total) rt, sum(ps.rated_appearances) ra from player_seasons ps join people p on p.fm_uid = ps.person_uid "
                  "left join teams t on t.fm_uid = p.team_uid where p.nation_uid = :n and ps.season_start = :s and ps.kind = 1 "
                  "and p.team_uid is not null group by p.fm_uid having starts >= 20 order by rep desc limit 40", n=nation, s=season)
    out = [r for r in rows if r["fm_uid"] not in squad and r["ra"] and r["rt"] / r["ra"] / 10 >= 7.0]
    return [f"{r['name']} ({r['club']}): {r['starts']} league starts, {r['goals']} goal{'' if r['goals'] == 1 else 's'}, an average rating of {r['rt'] / r['ra'] / 10:.1f} "
            f"in {q.season_label(season)}" for r in out[:LEFT_OUT]]


def tournament(w, t: dict, label: str, weight: float, rounds: dict[int, str], played: list[dict], Lead) -> list:
    """A favourite out earlier than its squad promised, told when it goes out."""
    from app.services import tournament_expectations as expected
    from app.services.story_leads_now import _manager
    from app.services.tournament_leads import _score

    ranks = expected.ranking(w, t)
    every = w.rows("select * from fixtures where competition_uid = :c and date between :s and :e order by date, id",
                   c=t["uid"], s=str(t["first"]), e=str(t["last"]))
    knockout_drawn = {x for f in every if _depth(rounds.get(f["id"])) > 0 for x in (f["home_uid"], f["away_uid"])}
    groups_over = all(f["home_goals"] is not None for f in every if _depth(rounds.get(f["id"])) == 0) and knockout_drawn
    leads = []
    for team, rank in ranks.items():
        promised = _expected_depth(rank["rank"], rank["of"])
        if promised is None:
            continue
        mine = [f for f in every if team in (f["home_uid"], f["away_uid"]) and f["home_goals"] is not None]
        if not mine:
            continue
        last = mine[-1]
        depth = _depth(rounds.get(last["id"]))
        if depth == 0:
            out = groups_over and team not in knockout_drawn
        else:
            result = q.result_for(last, team)[2]
            pens = last.get("home_penalties") is not None and (last["home_penalties"] < last["away_penalties"]) == (last["home_uid"] == team)
            out = result == "L" or (result == "D" and pens)
        if not out or depth >= promised or not any(f["id"] == last["id"] for f in played):
            continue
        name = w.name(team)
        road = [f"{f['date']}, {rounds.get(f['id']) or 'a game'}: {w.name(f['home_uid'])} {_score(f)} {w.name(f['away_uid'])}" for f in mine]
        facts = {"tournament": label, "the_side": name,
                 "how_they_went_out": f"out in {DEPTH_WORDS[depth]}: {road[-1]}",
                 "what_their_squad_promised": f"{expected.standing(rank)}: on paper, at least {DEPTH_WORDS[promised]}",
                 "whose_reckoning": expected.WHOSE, "their_road": road, "the_manager": _manager(w, team),
                 **_verdicts(_players(w, mine, team), len(mine)),
                 "the_managers_choices_in_the_exit_game": _exit_game(w, last, team, mine[-2] if len(mine) > 1 else None,
                                                                     {p["person_uid"]: p for p in _players(w, mine, team)}) or None,
                 "in_form_players_he_did_not_call_up": _not_called_up(w, t, team) or None,
                 "what_the_federation_said": "not known from the save"}
        leads.append(Lead("inquest", f"{label}: the inquest into {name}'s exit", date.fromisoformat(str(last["date"])[:10]),
                          weight * 10 * INQUEST_SIZE, {k: v for k, v in facts.items() if v is not None},
                          [f"club:{team}", f"competition:{t['uid']}", f"match:{last['date']}:{last['home_uid']}:{last['away_uid']}"],
                          w.beats_for(team, competition_uid=t["uid"]) | {"world"}, slug=f"{t['uid']}:{team}"))
    return leads


def _managers(w, team: int, start: str, end: str) -> list[str]:
    """The managers in charge during the season, with their whole spell's record (manager_spells)."""
    rows = w.rows("select m.*, p.name from manager_spells m join people p on p.fm_uid = m.person_uid where m.team_uid = :t "
                  "and coalesce(m.started, '1900-01-01') <= :e and coalesce(m.ended, '2999-12-31') >= :s order by m.started", t=team, s=start, e=end)
    return [f"{r['name']}: from {r['started'] or 'before the season'} to {r['ended'] or 'now'}; the spell's record: {r['won']} won, "
            f"{r['drawn']} drawn, {r['lost']} lost" for r in rows if r["name"]]


def _other_competitions(w, team: int, league: int, start: str, end: str) -> list[str]:
    """What else the season held for them: the editions decided in it where they finished first or second."""
    rows = w.rows("select c.name, ep.place, ce.year from edition_places ep join competition_editions ce on ce.competition_uid = ep.competition_uid "
                  "and ce.year = ep.year join competitions c on c.fm_uid = ep.competition_uid where ep.team_uid = :t and ep.competition_uid != :l "
                  "and ce.decided_on between :s and :e and ep.place <= 2", t=team, l=league, s=start, e=end)
    return [f"{r['name']}: {'won it' if r['place'] == 1 else 'runners-up'}" for r in rows]


def _board(w, team: int) -> dict:
    """What the board and the supporters asked of the season (the save's Club Vision objectives, judged by the archive), the
    failed ones first (the user, 23 Nov 2026: "this is where the board expectations ... would fit in well")."""
    from app.services import club_objectives

    try:
        judged = club_objectives.judge(w.c, team, w.until)
    except Exception:  # noqa: BLE001 - no objectives table yet
        return {}
    failed = [f"{j['objective']} ({j['side']}, {j['importance']}): {j['fact']}" for j in judged if j["status"] == club_objectives.FAILED]
    met = [f"{j['objective']} ({j['side']}, {j['importance']}): {j['fact']}" for j in judged if j["status"] == club_objectives.MET]
    return {k: v for k, v in {"what_the_board_and_fans_asked_and_did_not_get": failed or None,
                              "what_they_asked_and_got": met or None}.items() if v}


def seasons(w) -> list:
    """A big club that finished far below its squad's place, when its league ends in the cycle."""
    from app.services import firepower
    from app.services.story_leads import Lead
    from app.services.story_leads_now import _manager

    leads = []
    for uid, comp in w.competitions.items():
        if comp.get("scope") != "league" or comp.get("level") != 1 or not comp.get("reputation"):
            continue
        last = w.rows("select max(date) d from fixtures where competition_uid = :c and date <= :u", c=uid, u=str(w.until))[0]["d"]
        if not last or not (str(w.since) < str(last)[:10] <= str(w.until)):
            continue
        season = date.fromisoformat(str(last)[:10]).year - (0 if date.fromisoformat(str(last)[:10]).month >= 7 else 1)
        start, end = q.league_window(w.c, uid, season)
        if w.rows("select 1 from fixtures where competition_uid = :c and home_goals is null and date between :s and :e limit 1", c=uid, s=start, e=end):
            continue  # not over yet
        table = q.league_table(w.c, uid, start, end)
        if len(table) < 10:
            continue
        rated = sorted(((s["overall"], r["team_uid"]) for r in table if (s := firepower.strength(w.c, r["team_uid"]))), reverse=True)
        on_paper = {team: n for n, (_, team) in enumerate(rated, 1)}
        for row in table:
            team, place = row["team_uid"], row["position"]
            paper = on_paper.get(team)
            if paper is None or paper > EXPECTED_TOP or place - paper < DROP_PLACES:
                continue
            name = w.name(team)
            games = w.rows("select * from fixtures where competition_uid = :c and date between :s and :e and home_goals is not null "
                           "and (home_uid = :t or away_uid = :t) order by date", c=uid, s=start, e=end, t=team)
            defeats = sorted((f for f in games if q.result_for(f, team)[2] == "L"),
                             key=lambda f: -abs((f["home_goals"] or 0) - (f["away_goals"] or 0)))[:WORST]
            signings = w.rows("select p.name, tr.fee, tr.person_uid from transfers tr join people p on p.fm_uid = tr.person_uid "
                              "where tr.to_uid = :t and tr.date between :a and :e and tr.fee >= :f and p.staff_job is null "
                              "and tr.person_uid not in (select person_uid from manager_spells where person_uid is not null) "
                              "order by tr.fee desc limit :n",  # a manager's compensation is no signing (Valencia's Hoppe)
                              t=team, a=f"{season}-05-01", e=end, f=SIGNING_FEE, n=WORST)
            bought = []
            for s in signings:
                season_row = w.rows("select sum(starts + substitute_appearances) g, sum(goals) goals, sum(rating_total) rt, sum(rated_appearances) ra "
                                    "from player_seasons where person_uid = :p and team_uid = :t and season_start = :s and kind = 1",
                                    p=s["person_uid"], t=team, s=season)[0]
                rating = f", an average rating of {season_row['rt'] / season_row['ra'] / 10:.1f}" if season_row["ra"] else ""
                bought.append(f"{s['name']}: £{s['fee'] / 1e6:.1f}m; {season_row['g'] or 0} league games, {season_row['goals'] or 0} goals{rating}")
            strength = ("the strongest squad in the league" if paper == 1 else "one of the strongest squads in the league")
            facts = {"the_club": name, "league": comp.get("name"), "season": q.season_label(season) if not start.endswith("-01-01") else start[:4],
                     "where_they_finished": f"{_ordinal(place)} of {len(table)}, {row['points']} points",
                     "what_their_squad_promised": f"{strength}, on paper (say it as a pundit would; never a rating, a rank or a number for it)",
                     "the_managers_of_the_season": _managers(w, team, start, end) or None,
                     "the_manager_now": _manager(w, team),
                     "the_rest_of_their_season": _other_competitions(w, team, uid, start, end) or None,
                     **_board(w, team),
                     "their_worst_defeats": [f"{f['date']}: {w.name(f['home_uid'])} {f['home_goals']}-{f['away_goals']} {w.name(f['away_uid'])}" for f in defeats] or None,
                     "the_costly_signings": bought or None,
                     **_verdicts(_players(w, games, team), len(games)),
                     "what_the_board_said": "not known from the save"}
            leads.append(Lead("inquest", f"The inquest: how {name} fell so far short", w.until,
                              w.weight(uid) * 10 * INQUEST_SIZE * (1.3 if w.followed(team) else 1.0),
                              {k: v for k, v in facts.items() if v is not None}, [f"club:{team}", f"competition:{uid}"],
                              w.beats_for(team, competition_uid=uid), slug=f"{uid}:{team}:{season}"))
    return sorted(leads, key=lambda lead: -lead.score)[:4]
