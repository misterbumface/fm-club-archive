"""The board's and the supporters' objectives (Club Vision, 22 Nov 2026): data for the writers and the story leads.

The save keeps each club's objectives (fm_save.read_club_objectives, table club_objectives) but not their status: the
game works that out when it shows the screen. The archive judges the ones its facts can settle, and says which fact:

- "Finish above X in the league": the two clubs' places in this season's league table;
- "Get the better of / Be competitive against X": the season's games between them (competitive against: no defeat by
  COMPETITIVE_MARGIN goals or more);
- "Play attacking / entertaining football": the club's league goals a game, against the league's other clubs;
- "Play defensively solid football": its league goals conceded a game, likewise;
- "Maintain a higher reputation than X": the two clubs' reputations;
- "the most reputable team in its country", "the biggest team in the world": the team's reputation rank.

The others (play styles the archive does not measure, contract rules, the wage bill) are given with no judgment.
Nothing here is shown on the pages (the user, 22 Nov 2026: it makes a mess of them).
"""

from __future__ import annotations

from datetime import date

from sqlalchemy import text
from sqlalchemy.engine import Connection

from app.services import fm_save
from app.services import world_queries as q

COMPETITIVE_MARGIN = 3  # "be competitive against X": no defeat by this many goals
GOALS_THIRD = 1 / 3  # attacking football: among the league's top third for goals a game; struggling in its bottom third
RIVALS = (0xB4, 0xB5, 0xB6, 0xB7)
COMPETITIVE = (0xB6, 0xB7)
ABOVE = 0xB8
ATTACKING = (0x96, 0x9B)
DEFENSIVE = 0x97
HIGHER_REPUTATION = 0xB9
REPUTATION = {0x3C: "country", 0x3E: "world"}
BASQUE_ONLY = 0x56
RULES = {0x51, 0x52, 0x53, 0x54, BASQUE_ONLY}
STORY_IMPORTANCE = 4  # Preferred and above
STANDING = 6000  # the clubs whose objectives make news: a first team at least this well known, or a followed one
ON_COURSE, STRUGGLING, MET, FAILED = "on course", "struggling", "met", "failed"


def season_of(day: date) -> int:
    return day.year if day.month >= 7 else day.year - 1


def _league(c: Connection, team: int, start: str, end: str, leagues: set[int]) -> int | None:
    rows = c.execute(text("select competition_uid, count(*) from fixtures where (home_uid = :t or away_uid = :t) and date between :s and :e "
                          "group by 1 order by 2 desc"), {"t": team, "s": start, "e": end}).all()
    return next((uid for uid, _ in rows if uid in leagues), None)


def _season(c: Connection, team: int, today: date, leagues: set[int]) -> tuple[int, str, str, int | None, bool]:
    """The season the objectives are judged on (the one under way, or the one just ended before a ball is kicked in the
    next), its window, the team's league and whether the league is over."""
    season = season_of(today)
    start, end = q.season_window(season)
    league = _league(c, team, start, str(today), leagues)
    if league is None:  # the close season: the season just ended
        season -= 1
        start, end = q.season_window(season)
        league = _league(c, team, start, end, leagues)
    over = league is not None and not c.execute(text("select 1 from fixtures where competition_uid = :l and date between :s and :e "
                                                     "and home_goals is null limit 1"), {"l": league, "s": start, "e": end}).first()
    return season, start, min(end, str(today)), league, over


def _place(table: list[dict], team: int) -> int | None:
    return next((n for n, row in enumerate(table, 1) if row.get("team_uid", row.get("uid")) == team), None)


def _meetings(c: Connection, team: int, other: int, start: str, end: str) -> list[tuple[str, int, int]]:
    rows = c.execute(text("select date, home_uid, home_goals, away_goals from fixtures where home_goals is not null and date between :s and :e "
                          "and ((home_uid = :a and away_uid = :b) or (home_uid = :b and away_uid = :a)) order by date"),
                     {"a": team, "b": other, "s": start, "e": end}).all()
    return [(str(d), hg, ag) if home == team else (str(d), ag, hg) for d, home, hg, ag in rows]


def _rank(c: Connection, team: int, scope: str) -> int | None:
    """The team's place among the senior club first teams by reputation: in its country, or in the world."""
    where = "t.club_uid is not null and t.age_limit is null and t.reputation is not null"
    if scope == "country":
        where += " and c.nation_uid = (select c2.nation_uid from teams t2 join clubs c2 on c2.fm_uid = t2.club_uid where t2.fm_uid = :t)"
    row = c.execute(text(f"select count(*) + 1 from teams t join clubs c on c.fm_uid = t.club_uid where {where} "
                         "and t.reputation > (select reputation from teams where fm_uid = :t)"), {"t": team}).first()
    return row[0] if row else None


def judge(c: Connection, club_uid: int, today: date, *, leagues: set[int] | None = None) -> list[dict]:
    """The club's objectives, most important first, each with the archive's status and the fact it rests on (None when
    the archive cannot judge it)."""
    rows = c.execute(text("select o.*, s.name subject from club_objectives o left join clubs s on s.fm_uid = o.subject_club_uid "
                          "where o.club_uid = :c order by o.importance desc, o.seq"), {"c": club_uid}).mappings().all()
    if not rows:
        return []
    team = club_uid  # a club's first team has the club's uid
    name = (q._one(c, "select name from clubs where fm_uid = :c", c=club_uid) or {}).get("name") or "the club"
    season, start, end, league, over = _season(c, team, today, q.league_uids(c) if leagues is None else leagues)
    table = q.league_table(c, league, start, end) if league else []
    out = []
    for r in rows:
        status = fact = None
        if r.get("due"):  # a dated target (the season objectives and the 5-year plan, 23 Nov 2026)
            target = _target(c, r, team, name, season, league, table, over)
            same = next((j for j in out if j.get("due_season") and (j["side"], j["objective"]) == (target["side"], target["objective"])), None) if target else None
            if same is not None:  # the game keeps two records of one target (Chelsea's Champions League at 9 and 10): the higher one
                if target["weight"] > same["weight"]:
                    out[out.index(same)] = target
            elif target is not None:
                out.append(target)
            continue
        if r["kind"] == ABOVE and r["subject_club_uid"] and table:
            mine, theirs = _place(table, team), _place(table, r["subject_club_uid"])
            if mine and theirs:
                ahead = mine < theirs
                status = (MET if ahead else FAILED) if over else (ON_COURSE if ahead else STRUGGLING)
                fact = f"{name} {mine}, {r['subject']} {theirs} in the league table ({q.season_label(season)}{'' if over else ', so far'})"
        elif r["kind"] in RIVALS and r["subject_club_uid"]:
            games = _meetings(c, team, r["subject_club_uid"], start, end)
            if games:
                won = sum(f > a for _, f, a in games)
                lost = sum(f < a for _, f, a in games)
                if r["kind"] in COMPETITIVE:
                    heavy = [g for g in games if g[2] - g[1] >= COMPETITIVE_MARGIN]
                    status = STRUGGLING if heavy else ON_COURSE
                else:
                    status = ON_COURSE if won > lost else STRUGGLING if lost > won else None
                fact = f"against {r['subject']} in {q.season_label(season)}: " + ", ".join(f"{f}-{a} ({d})" for d, f, a in games)
        elif r["kind"] in ATTACKING and table:
            rates = sorted(((row.get("scored", row.get("gf", 0)) or 0) / max(1, row.get("played", 0) or 1), row.get("team_uid", row.get("uid")))
                           for row in table)[::-1]
            place = next((n for n, (_, uid) in enumerate(rates, 1) if uid == team), None)
            if place:
                share = place / len(rates)
                status = ON_COURSE if share <= GOALS_THIRD else STRUGGLING if share > 1 - GOALS_THIRD else None
                fact = f"{name} scored the {_ordinal(place)} most league goals a game of {len(rates)} clubs ({q.season_label(season)})"
        elif r["kind"] == DEFENSIVE and table:
            rates = sorted((row["conceded"] / max(1, row["played"]), row["team_uid"]) for row in table)
            place = next((n for n, (_, uid) in enumerate(rates, 1) if uid == team), None)
            if place:
                share = place / len(rates)
                status = ON_COURSE if share <= GOALS_THIRD else STRUGGLING if share > 1 - GOALS_THIRD else None
                fact = f"{name} conceded the {_ordinal(place)} fewest league goals a game of {len(rates)} clubs ({q.season_label(season)})"
        elif r["kind"] == HIGHER_REPUTATION and r["subject_club_uid"]:
            both = dict(c.execute(text("select fm_uid, reputation from teams where fm_uid in (:a, :b)"), {"a": team, "b": r["subject_club_uid"]}).all())
            if both.get(team) is not None and both.get(r["subject_club_uid"]) is not None:
                status = ON_COURSE if both[team] > both[r["subject_club_uid"]] else STRUGGLING
                fact = f"reputation: {name} {both[team]}, {r['subject']} {both[r['subject_club_uid']]} (out of 10,000)"
        elif r["kind"] in REPUTATION:
            rank = _rank(c, team, REPUTATION[r["kind"]])
            if rank:
                status = ON_COURSE if rank == 1 else STRUGGLING
                fact = f"{name}'s reputation is the {_ordinal(rank)} highest " + ("in its country" if REPUTATION[r["kind"]] == "country" else "in the world")
        importance = "Club Rule" if r["kind"] == BASQUE_ONLY else fm_save.importance_name(r["importance"])
        out.append({"side": r["side"], "objective": r["text"], "importance": importance,
                    "weight": r["importance"], "kind": r["kind"], "subject_club_uid": r["subject_club_uid"],
                    "rule": r["kind"] in RULES, "status": status, "fact": fact, "set_on": r["set_on"]})
    return out


WIN, QUALIFY, TOP_HALF, CHALLENGE, LATTER_STAGES, DOMESTIC_CUP, COMPETITIVE_IN = 0x01, 0x02, 0x07, 0x09, 0x0A, 0x0D, 0x21


def _target(c: Connection, r, team: int, name: str, season: int, league: int | None, table: list[dict], over: bool) -> dict | None:
    """A dated target judged for the season it is due (the season under way, or the one just ended); a later one is the
    5-year plan, told without a status; an earlier one is history and left out (the lists keep past seasons' targets)."""
    due = r["due"] if isinstance(r["due"], date) else date.fromisoformat(str(r["due"])[:10])
    due_season = due.year - 1 if due.month < 7 else due.year
    if due_season < season:
        return None
    label = q.season_label(due_season)
    status = fact = None
    comp = r["competition_uid"]
    if due_season == season:
        if comp is not None and comp == league and table and r["kind"] in (WIN, TOP_HALF):
            place = _place(table, team)
            if place:
                done = place == 1 if r["kind"] == WIN else place <= len(table) // 2
                status = (MET if done else FAILED) if over else (ON_COURSE if done else STRUGGLING)
                fact = f"{name} {_ordinal(place)} of {len(table)} in the league ({label}{'' if over else ', so far'})"
        elif comp is not None and r["kind"] in (WIN, CHALLENGE, LATTER_STAGES):
            start, end = q.season_window(season)
            won = c.execute(text("select ep.place from edition_places ep join competition_editions ce on ce.competition_uid = ep.competition_uid "
                                 "and ce.year = ep.year where ep.competition_uid = :c and ep.team_uid = :t and ce.decided_on between :s and :e "
                                 "order by ep.place limit 1"), {"c": comp, "t": team, "s": start, "e": end}).scalar()
            decided = c.execute(text("select 1 from competition_editions where competition_uid = :c and decided_on between :s and :e limit 1"),
                                {"c": comp, "s": start, "e": end}).first()
            if decided:
                status = MET if won == 1 or (r["kind"] != WIN and won == 2) else FAILED if r["kind"] == WIN or won is None else None
                fact = f"{name}: {'won it' if won == 1 else 'runners-up' if won == 2 else 'did not win it'} ({label})"
    # 12 Dec 2026: Southampton's dated youth targets show Required at 9 in 2065/66 and 2066/67.
    youth_required = r["kind"] in (0x79, 0x7B) and r["importance"] == 9
    importance = "Required" if youth_required else fm_save.importance_name(r["importance"])
    return {"side": r["side"], "objective": f"{r['text']} ({label})", "importance": importance,
            "weight": r["importance"], "kind": r["kind"], "subject_club_uid": None, "rule": False, "status": status, "fact": fact,
            "set_on": r["set_on"], "due_season": label, "plan": due_season > season}


def _ordinal(n: int) -> str:
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def lines(judged: list[dict], side: str, limit: int = 6) -> list[str] | None:
    """The writers' lines for one side: "Finish above Liverpool in the league (Preferred): on course: Chelsea 1st, ..."."""
    found = sorted((j for j in judged if j["side"] == side and (j["weight"] >= STORY_IMPORTANCE or j["status"])),
                   key=lambda j: (j["status"] is None, -j["weight"]))[:limit]  # the judged ones first: they carry a fact
    return [f"{j['objective']} ({j['importance']})" + (f": {j['status']}" if j["status"] else "") + (f" ({j['fact']})" if j["fact"] else "")
            for j in found] or None


def facts_for(c: Connection, club_uid: int | None, today: date) -> dict:
    """What a club's board and supporters expect, for a writer's facts; empty when the save gives the club no objectives."""
    if not club_uid:
        return {}
    try:
        judged = judge(c, club_uid, today)
    except Exception:  # noqa: BLE001 - an archive imported before the objectives were read: no table
        return {}
    plan = [j for j in judged if j.get("plan")]
    judged = [j for j in judged if not j.get("plan")]
    found = {"what_the_board_expects": lines(judged, fm_save.BOARD), "what_the_supporters_expect": lines(judged, fm_save.SUPPORTERS),
             "the_boards_five_year_plan": [f"{j['objective']} ({j['importance']})" for j in plan if j["side"] == fm_save.BOARD][:6] or None}
    return {k: v for k, v in found.items() if v}


def rival_wish(c: Connection, club_uid: int | None, other_uid: int | None) -> str | None:
    """The supporters' objective about the other club, when they have one: "Chelsea supporters want Millwall beaten (Desired)"."""
    if not club_uid or not other_uid:
        return None
    try:
        row = c.execute(text("select text, importance from club_objectives where club_uid = :c and subject_club_uid = :o "
                             "and side = :s order by importance desc limit 1"), {"c": club_uid, "o": other_uid, "s": fm_save.SUPPORTERS}).first()
    except Exception:  # noqa: BLE001 - no table yet
        return None
    return f"the supporters' objective: {row[0]} ({fm_save.importance_name(row[1])})" if row else None


# -- story leads ---------------------------------------------------------------------------------------------------------
def objectives(w) -> list:
    """Two stories: a club beaten in the cycle by a rival its supporters named in their objectives; and, when a club's
    league ends in the cycle, the verdict on its objectives the archive can judge (met and failed)."""
    from app.services.story_leads import Lead

    try:
        clubs = [r[0] for r in w.c.execute(text("select distinct o.club_uid from club_objectives o join teams t on t.fm_uid = o.club_uid "
                                                "where t.reputation >= :r"), {"r": STANDING}).all()]
    except Exception:  # noqa: BLE001 - no table yet
        return []
    clubs = set(clubs) | {uid for uid in w.c.execute(text("select distinct club_uid from club_objectives")).scalars() if w.followed(uid)}
    leads = []
    for club in clubs:
        judged = judge(w.c, club, w.until, leagues=w.leagues)
        name = w.name(club)
        for j in judged:
            if j["side"] != fm_save.SUPPORTERS or j["kind"] not in RIVALS or j["weight"] < STORY_IMPORTANCE:
                continue
            for d, f, a in _meetings(w.c, club, j["subject_club_uid"], str(w.since), str(w.until)):
                heavy = j["kind"] in COMPETITIVE and a - f >= COMPETITIVE_MARGIN
                if f < a and (j["kind"] not in COMPETITIVE or heavy):
                    rival = w.name(j["subject_club_uid"])
                    headline = (f"{name} swept aside by {rival}, the side their supporters expect them to compete with" if heavy
                                else f"{name} lose to rivals {rival}, the side their supporters most want beaten")
                    leads.append(Lead("fans_objective", headline,
                                      date.fromisoformat(d), (6 + j["weight"]) * (1.3 if w.followed(club) else 1.0),
                                      {"the_result": f"{name} {f}-{a} {rival} ({d})", "the_supporters_objective": j["objective"],
                                       "how_much_it_matters_to_them": j["importance"], "the_season_between_them": j["fact"],
                                       "what_the_supporters_said": "not known from the save"},
                                      [f"club:{club}", f"club:{j['subject_club_uid']}"], w.beats_for(club), slug=f"{club}:{j['subject_club_uid']}:{d}"))
        verdicts = [j for j in judged if j["status"] in (MET, FAILED) and j["weight"] >= STORY_IMPORTANCE]
        if verdicts and _league_ended_in(w, club):
            failed = [j for j in verdicts if j["status"] == FAILED]
            headline = (f"{name} fall short of what was asked of them" if failed else f"{name} deliver what the board and fans asked")
            leads.append(Lead("objectives_verdict", headline, w.until, (5 + 3 * len(failed)) * (1.3 if w.followed(club) else 1.0),
                              {"met": [f"{j['objective']} ({j['side']}, {j['importance']}): {j['fact']}" for j in verdicts if j["status"] == MET] or None,
                               "failed": [f"{j['objective']} ({j['side']}, {j['importance']}): {j['fact']}" for j in failed] or None,
                               "what_the_board_said": "not known from the save"},
                              [f"club:{club}"], w.beats_for(club), slug=f"{club}:{season_of(w.until)}"))
    return leads


def _league_ended_in(w, club: int) -> bool:
    season = season_of(w.until)
    start, end = q.season_window(season)
    league = _league(w.c, club, start, end, w.leagues) or _league(w.c, club, *q.season_window(season - 1), w.leagues)
    if league is None:
        return False
    last = w.c.execute(text("select max(date) from fixtures where competition_uid = :l and date <= :u"), {"l": league, "u": str(w.until)}).scalar()
    pending = w.c.execute(text("select 1 from fixtures where competition_uid = :l and home_goals is null and date between :s and :e limit 1"),
                          {"l": league, "s": str(w.since), "e": str(date.fromisoformat(str(last)) if last else w.until)}).first()
    return bool(last) and str(w.since) <= str(last) <= str(w.until) and not pending


FINDERS = (objectives,)
