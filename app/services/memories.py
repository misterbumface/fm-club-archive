"""The memory keeper: what football remembers of each player, club and national team (23 Nov 2026, the user: "Baggio won
the World Cup, fantastic, then had a disappointing tournament in the Euros ... Red cards in important games, like finals,
missed penalties in important games ... memories can definitely come from our own internal stories, it builds
persistence. I don't want 'the paper said'").

Three sources, run at the start of every news cycle for its window (app.models.memory has the table):

1. Big games (world database): every final of a major tournament, a continental cup or a big domestic cup, and the
   semi-finals of the biggest: the final won or lost, the goals in a final, the winner (in extra time above all), the
   player of the match, and in finals and semi-finals the red cards and the missed shoot-out kicks. (A penalty missed in
   play is not in the goals list; it is only a saved shot. Goal kind 3 is a sending-off: Astra, 23 Nov 2026, Friska's
   18th-minute red card at Arsenal v Chelsea. Shoot-out kicks are kinds 4 and 5: they matched the shoot-out score in 379 of
   380 games.)
   Each tournament of national teams also leaves each side's verdict (out in the groups as the holders: a poor tournament)
   and each player's (top scorer, a fine or a poor tournament by the ratings).
   With FM's own replay of a big game (match_replay_shots, accepted replays only), also the moments the save cannot
   show: a sitter missed by a side that did not win, with the game close; a keeper's great save on one, for a side
   that did not lose; a winner scored from almost nothing (the curator, 14 Dec 2026). In words, never the xG number:
   the number stays in the replay rows as the proof. A replay comes after the cycle's memories run, so each run also
   looks back REPLAY_DAYS for big games whose replay came later.
2. The cycle's own leads of lasting kinds (titles, relegations, records, awards, sackings, shocks): their headline, a fact
   written by the code.
3. The published stories: a cheap model reads each new edition and keeps what a story made of a moment that football
   will remember ("the hero of the final"), as common knowledge, never as "the paper said".

The first run fills the past (1 for every edition in the save); the stories are read newest first, a few editions a cycle.
"""

from __future__ import annotations

import json
import logging
import re
from collections import defaultdict
from datetime import date

from sqlalchemy.engine import Connection

from app.extensions import db
from app.models.memory import Memory, RememberedArticle
from app.services import world_queries as q

log = logging.getLogger(__name__)

PER_SUBJECT, IN_NOTEBOOK = 4, 12  # memories per player or club in a notebook, and in all
STORY_EDITIONS = 40  # published editions read per cycle (the past is read over the next cycles)
STORY_LINES = 3  # memories at most from one article
SEMI_FINALS_FROM = 145  # competitions this big (reputation) remember their semi-finals too
CUP_FROM = 130  # domestic cups this big remember their finals
CONTINENTAL_FROM = 100
SITTER, GREAT_CHANCE, FROM_NOTHING = 0.6, 0.45, 0.05  # replay xG: a sitter, a golden chance, a goal from almost nothing
REPLAY_DAYS = 120  # the match store keeps two or three months; a replay can come this long after the game

# A lead's kind -> the weight of its memory. Only kinds that football remembers after the week is over.
LEAD_KINDS = {"inquest": 7, "fall": 8, "rise": 7, "club_record": 7, "player_of_the_tournament": 9,
              "tournament_shock": 8, "goal_award": 6, "milestone": 6, "manager_out": 6, "objectives_verdict": 6, "appointment": 5,
              "career_end": 5, "giant_killing": 5, "transfer_request": 5, "points_docked": 5, "squad_dropped": 4,
              "performance": 4, "war_of_words": 4, "sending_off": 3, "injury_blow": 3}


def _base(rep: int, name: str) -> int:
    if name.startswith("World Cup"):
        return 10
    if "Super Cup" in name or "Supercup" in name or "Recopa" in name:  # one game, not a season's road
        return 6
    return 9 if rep >= 150 else 7 if rep >= CUP_FROM else 6


def _is_major(comp: dict) -> bool:
    from app.services.tournament_leads import MAJOR_TOURNAMENTS

    name = comp.get("name") or ""
    return (comp.get("scope") == "national_teams" and "Qualif" not in name and "Playoff" not in name and not name.startswith(("Under", "U1", "U2"))
            and "Youth" not in name and any(name == m or name.startswith(m) for m in MAJOR_TOURNAMENTS))


def _big(comp: dict) -> bool:
    rep = comp.get("reputation") or 0
    return _is_major(comp) or (comp.get("scope") == "continental" and rep >= CONTINENTAL_FROM) or (comp.get("scope") == "cup" and rep >= CUP_FROM)


class _Keeper:
    """Collects the memories of one run, one per key."""

    def __init__(self, w) -> None:
        self.w, self.found = w, {}
        self.people: dict[int, str] = {}

    def person(self, uid: int | None) -> str | None:
        if not uid:
            return None
        if uid not in self.people:
            rows = self.w.rows("select name from people where fm_uid = :p", p=uid)
            self.people[uid] = rows[0]["name"] if rows else None
        return self.people[uid]

    def add(self, key: str, subject: str, name: str | None, day, kind: str, line: str, weight: int, source: str | None = None) -> None:
        if not name or key in self.found:
            return
        self.found[key] = {"key": key, "subject": subject, "name": name, "day": date.fromisoformat(str(day)[:10]), "kind": kind,
                           "line": line, "weight": max(1, min(10, int(weight))), "source": source}


def _label(comp: dict, edition: dict) -> str:
    if comp.get("scope") == "national_teams" or not edition.get("season_label"):
        return f"{comp['name']} {edition['year']}"
    return f"{comp['name']} {edition['season_label']}"


def _score(f: dict) -> str:
    from app.services.tournament_leads import _score

    return _score(f)


def _game_words(w, f: dict) -> str:
    return f"{w.name(f['home_uid'])} {_score(f)} {w.name(f['away_uid'])}"


def _goals(w, f: dict) -> list[dict]:
    return w.rows("select * from goals where fixture_id = :f order by minute, added_time, seq", f=f["id"])


def _deciding_goal(f: dict, goals: list[dict], winner_side: int) -> dict | None:
    """The winning goal as football counts it: the winners' goal one more than the losers' total (the second in a 2-1);
    none when the game was won on penalties."""
    if f["home_penalties"] is not None:
        return None
    scored, conceded, _ = q.result_for(f, f["home_uid"] if winner_side == 0 else f["away_uid"])
    n = 0
    for g in goals:
        if g["kind"] in (0, 1, 2) and g["side"] == winner_side:
            n += 1
            if n == conceded + 1:
                return g
    return None


def _minute(g: dict) -> str:
    return f"{g['minute']}+{g['added_time']}'" if g.get("added_time") else f"{g['minute']}'"


def _big_game(k: _Keeper, comp: dict, label: str, round_name: str, f: dict, base: int, final: bool, replay_only: bool = False) -> None:
    """The moments of one final or semi-final that football remembers."""
    w = k.w
    if replay_only:
        _replay_moments(k, label, round_name, f, base, final)
        return
    _replay_moments(k, label, round_name, f, base, final)
    sides = (f["home_uid"], f["away_uid"])
    result = q.result_for(f, f["home_uid"])[2]
    winner_side = 0 if result == "W" else 1 if result == "L" else None
    game, day, source = _game_words(w, f), f["date"], f"match:{f['date']}:{f['home_uid']}:{f['away_uid']}"
    went = {0: "won" if winner_side == 0 else "lost" if winner_side == 1 else "drew", 1: "won" if winner_side == 1 else "lost" if winner_side == 0 else "drew"}
    where = f"the {label} {round_name.lower()}" if not final else f"the {label} final"
    goals = _goals(w, f)
    deciding = _deciding_goal(f, goals, winner_side) if winner_side is not None else None
    extra_time = f["home_goals_after_extra_time"] is not None
    by_scorer: dict[int, list[dict]] = defaultdict(list)
    for g in goals:
        if g["kind"] in (0, 2):  # (an own goal, kind 1, counts in the score but is nobody's memory)
            by_scorer[g["scorer_uid"]].append(g)
    for scorer, own in by_scorer.items():
        side, subject = own[0]["side"], f"person:{scorer}"
        team, name = w.name(sides[side]), k.person(scorer)
        winning = next((g for g in own if g is deciding), None)
        what = None
        if winning is not None:
            what = ("the extra-time winner" if extra_time and winning["minute"] > 90 else "the late winner" if winning["minute"] >= 85
                    else "the winner")
        if not final and what is None:
            continue  # a semi-final remembers its winner only
        count = {1: "", 2: " twice", 3: " a hat-trick"}.get(len(own), f" {len(own)} goals")
        minutes = ", ".join(_minute(g) + (" pen" if g["kind"] == 2 else "") for g in own)
        if len(own) == 1 and what:
            line = f"Scored {what} ({minutes}) in {where} for {team}: {game}"
        else:
            line = (f"Scored{count} ({minutes}) in {where} for {team}" + (f", {what} among them" if what else f", who {went[side]}") + f": {game}")
        weight = base - (0 if final else 2) - (what == "the winner") if what else (base - 1 if went[side] == "won" else base - 3)
        k.add(f"{source}:{subject}:scored", subject, name, day, "big_game", line, weight + (len(own) >= 3), source)
    for g in goals:
        team = w.name(sides[g["side"]])
        name = k.person(g["scorer_uid"])
        subject = f"person:{g['scorer_uid']}"
        if g["kind"] == 5:  # a missed shoot-out kick
            k.add(f"{source}:{subject}:missed-kick", subject, name, day, "big_game",
                  f"Missed his kick in the shoot-out of {where} for {team}, who {went[g['side']]}: {game}",
                  base - (1 if went[g["side"]] == "lost" and final else 2 if went[g["side"]] == "lost" else 4), source)
    sent_off = {(p["person_uid"], p["side"]): p["sent_off_minute"] for p in w.rows(
        "select person_uid, side, sent_off_minute from match_players where fixture_id = :f and red_cards > 0", f=f["id"])}
    for g in goals:  # goal kind 3 is a sending-off, in every era (23 Nov 2026, Astra); the match reports start in Dec 2061
        if g["kind"] == 3 and g["scorer_uid"]:
            sent_off.setdefault((g["scorer_uid"], g["side"]), g["minute"])
    for (uid, side), minute_off in sent_off.items():
        p = {"person_uid": uid, "side": side}
        subject = f"person:{uid}"
        minute = f" ({minute_off}')" if minute_off else ""
        k.add(f"{source}:{subject}:sent-off", subject, k.person(p["person_uid"]), day, "big_game",
              f"Sent off{minute} in {where} for {w.name(sides[p['side']])}, who {went[p['side']]}: {game}", base - (1 if final else 3), source)
    if final:
        for r in w.rows("select player_of_the_match_uid uid from match_reports where fixture_id = :f", f=f["id"]):
            if r["uid"]:
                subject = f"person:{r['uid']}"
                k.add(f"{source}:{subject}:player-of-the-match", subject, k.person(r["uid"]), day, "big_game",
                      f"Player of the match in {where}: {game}", base - 2, source)


def _replay_moments(k: _Keeper, label: str, round_name: str, f: dict, base: int, final: bool) -> None:
    """What FM's accepted replay of a big game adds: missed sitters, great saves, a winner from nothing."""
    w = k.w
    if not w.rows("select 1 from sqlite_master where type = 'table' and name = 'match_replay_shots'"):
        return
    shots = w.rows("select s.* from match_replay_shots s join match_replays r on r.fixture_id = s.fixture_id "
                   "where s.fixture_id = :f and r.status = 'accepted' order by s.minute, s.added, s.seq", f=f["id"])
    if not shots:
        return
    sides = (f["home_uid"], f["away_uid"])
    results = [q.result_for(f, sides[0])[2], q.result_for(f, sides[1])[2]]
    went = {"W": "won", "L": "lost", "D": "drew"}
    game, day, source = _game_words(w, f), f["date"], f"match:{f['date']}:{f['home_uid']}:{f['away_uid']}"
    where = f"the {label} final" if final else f"the {label} {round_name.lower()}"
    goals = [g for g in _goals(w, f) if g["kind"] in (0, 1, 2)]
    scored, conceded, _ = q.result_for(f, sides[0])
    close = abs(scored - conceded) <= 1  # a one-goal game, a draw, or one decided on penalties

    def state(shot) -> tuple[int, str]:
        """The score just before the shot, from the shooting side's view: its margin and the words."""
        at = (shot["minute"], shot["added"])
        n = [sum(1 for g in goals if g["side"] == side and (g["minute"], g["added_time"] or 0) < at) for side in (0, 1)]
        us, them = n[shot["side"]], n[1 - shot["side"]]
        return us - them, f"{us}-{them}" + ("" if us == them else " up" if us > them else " down")

    def keeper(side: int, minute: int) -> int | None:
        rows = w.rows("select person_uid, minute_on, minute_off from match_players where fixture_id = :f and side = :s and played = 1 "
                      "and (start_position = 'GK' or end_position = 'GK')", f=f["id"], s=side)
        on = [r for r in rows if (r["minute_on"] or 0) <= minute and (not r["minute_off"] or r["minute_off"] >= minute)]
        return (on or rows or [{"person_uid": None}])[0]["person_uid"]

    missed: dict[int, dict] = {}
    for shot in shots:
        if shot["outcome"] == "goal" or shot["xg"] is None or shot["xg"] < GREAT_CHANCE or not shot["person_uid"]:
            continue
        margin, words = state(shot)
        side = shot["side"]
        if abs(margin) <= 1 and (close or margin == 0) and results[side] != "W":
            if shot["person_uid"] not in missed or shot["xg"] > missed[shot["person_uid"]]["xg"]:
                missed[shot["person_uid"]] = dict(shot, words=words)
        if shot["outcome"] == "saved" and abs(margin) <= 1 and close and results[1 - side] != "L":
            gk = keeper(1 - side, shot["minute"])
            if gk and k.person(shot["person_uid"]):
                chance = "a sitter" if shot["xg"] >= SITTER else "a golden chance"
                subject = f"person:{gk}"
                k.add(f"{source}:{subject}:great-save", subject, k.person(gk), day, "big_game",
                      f"Made a great save from {chance} by {k.person(shot['person_uid'])} in {where} for "
                      f"{w.name(sides[1 - side])}, who {went[results[1 - side]]}: {game}", base - (2 if final else 4), source)
    for uid, shot in missed.items():
        side = shot["side"]
        chance = "a sitter" if shot["xg"] >= SITTER else "a golden chance"
        hit = " and hit the woodwork" if shot["outcome"] == "woodwork" else ""
        subject = f"person:{uid}"
        k.add(f"{source}:{subject}:missed-chance", subject, k.person(uid), day, "big_game",
              f"Missed {chance}{hit} at {shot['words']} in {where} for {w.name(sides[side])}, who {went[results[side]]}: {game}",
              base - (2 if final and results[side] == "L" else 3 if final else 4), source)
    winner_side = 0 if results[0] == "W" else 1 if results[1] == "W" else None
    deciding = _deciding_goal(f, _goals(w, f), winner_side) if winner_side is not None else None
    if deciding is not None and close and deciding["kind"] in (0, 2) and deciding["scorer_uid"]:
        shot = next((x for x in shots if x["outcome"] == "goal" and x["person_uid"] == deciding["scorer_uid"]
                     and abs(x["minute"] + x["added"] - deciding["minute"] - (deciding["added_time"] or 0)) <= 1), None)
        if shot is not None and shot["xg"] is not None and shot["xg"] <= FROM_NOTHING:
            subject = f"person:{deciding['scorer_uid']}"
            k.add(f"{source}:{subject}:winner-from-nothing", subject, k.person(deciding["scorer_uid"]), day, "big_game",
                  f"Scored the winner from almost nothing ({_minute(deciding)}) in {where} for {w.name(sides[winner_side])}: {game}",
                  base - (2 if final else 3), source)


def _edition_games(w, comp_uid: int, decided_on: str) -> list[list[dict]]:
    """An edition's games by stage, in order: from the day after the edition before was decided to this one's day."""
    before = w.rows("select max(decided_on) d from competition_editions where competition_uid = :c and decided_on < :d and decided_on > '1901-01-01'",
                    c=comp_uid, d=decided_on)
    start = before[0]["d"] if before and before[0]["d"] else "1901-01-01"
    rows = w.rows("select * from fixtures where competition_uid = :c and date > :s and date <= :e and home_goals is not null order by date, id",
                  c=comp_uid, s=str(start)[:10], e=str(decided_on)[:10])
    stages: dict[int, list[dict]] = defaultdict(list)
    for f in rows:
        stages[f["stage"]].append(f)
    return sorted(stages.values(), key=lambda games: str(games[0]["date"]))


def _sides(games: list[dict]) -> set[int]:
    return {x for f in games for x in (f["home_uid"], f["away_uid"])}


def _last_rounds(stages: list[list[dict]]) -> tuple[list[dict], list[dict] | None, list[dict] | None]:
    """The final, the third-place play-off (a two-side stage before the final, between the semi-finals' losers) and the
    semi-finals (four sides), when the edition has them."""
    final, third, semis = stages[-1], None, None
    rest = stages[:-1]
    if len(rest) >= 2 and len(_sides(rest[-1])) == 2 and _sides(rest[-1]) <= _sides(rest[-2]) and len(_sides(rest[-2])) == 4:
        third, rest = rest[-1], rest[:-1]
    if rest and len(_sides(rest[-1])) == 4:
        semis = rest[-1]
    return final, third, semis


def big_games(k: _Keeper, since: date, until: date, replay_only: bool = False) -> None:
    """Rule 1: the finals and semi-finals of the editions decided in the window, and the tournaments of national teams.
    replay_only: only what FM's replays add (for the look back over the replays that came after their window)."""
    w = k.w
    big = {uid: comp for uid, comp in w.competitions.items() if _big(comp)}
    if not big:
        return
    editions = w.rows(f"select * from competition_editions where competition_uid in ({','.join(map(str, big))}) and decided_on > :s and "
                      "decided_on <= :u and decided_on > '1901-01-01' order by decided_on", s=str(since), u=str(until))
    for e in editions:
        comp = big[e["competition_uid"]]
        label, base = _label(comp, e), _base(comp.get("reputation") or 0, comp["name"])
        stages = _legs_joined(_edition_games(w, e["competition_uid"], str(e["decided_on"])))
        if not stages:
            continue
        final = stages[-1]
        if len(_sides(final)) != 2:
            continue  # not a cup with a final (a league, a group table)
        champion = w.rows("select team_uid from edition_places where competition_uid = :c and year = :y and place = 1", c=e["competition_uid"], y=e["year"])
        winner = champion[0]["team_uid"] if champion else None
        if winner is None:
            last = final[-1]
            r = q.result_for(last, last["home_uid"])[2]
            winner = last["home_uid"] if r == "W" else last["away_uid"] if r == "L" else None
        if winner is None:
            continue
        loser = next(x for x in _sides(final) if x != winner)
        day, games = str(final[-1]["date"]), "; ".join(_game_words(w, f) for f in final)
        source = f"edition:{e['competition_uid']}:{e['year']}"
        if not replay_only:
            k.add(f"{source}:club:{winner}:won-final", f"club:{winner}", w.name(winner), day, "final", f"Won the {label} final: {games}", base, source)
            k.add(f"{source}:club:{loser}:lost-final", f"club:{loser}", w.name(loser), day, "final", f"Lost the {label} final: {games}", base - 2, source)
        for f in final:
            _big_game(k, comp, label, "Final", f, base, final=True, replay_only=replay_only)
        semis = _last_rounds(stages)[2]
        if (comp.get("reputation") or 0) >= SEMI_FINALS_FROM and semis:
            for f in semis:
                _big_game(k, comp, label, "Semi-finals", f, base, final=False, replay_only=replay_only)
        if replay_only:
            continue
        _ties(k, comp, label, base, stages, winner)
        if comp.get("scope") == "national_teams":
            _tournament(k, comp, e, label, base, stages, winner)
            _not_qualified(k, comp, e, label, stages)


def _knockout(stage: list[dict]) -> bool:
    """A knockout stage: each side meets one opponent only (one game or two legs)."""
    opponents: dict[int, set[int]] = defaultdict(set)
    for f in stage:
        opponents[f["home_uid"]].add(f["away_uid"])
        opponents[f["away_uid"]].add(f["home_uid"])
    return bool(opponents) and all(len(o) == 1 for o in opponents.values())


def _legs_joined(stages: list[list[dict]]) -> list[list[dict]]:
    """The stages with a two-legged round in one stage: the game files each leg as a stage of its own (23 Nov 2026: Chelsea's
    first-leg win over Rotherham was told as Chelsea out of the Champions League they went on to win)."""
    joined: list[list[dict]] = []
    for stage in stages:
        pairs = {frozenset((f["home_uid"], f["away_uid"])) for f in stage}
        if joined and pairs == {frozenset((f["home_uid"], f["away_uid"])) for f in joined[-1]}:
            joined[-1] = joined[-1] + stage
        else:
            joined.append(list(stage))
    return joined


def _ties(k: _Keeper, comp: dict, label: str, base: int, stages: list[list[dict]], champion: int) -> None:
    """Every knockout tie of the edition, filed under the pair of sides (subject pair:<a>:<b>): the writers get the
    record between two sides counted by the code, never by themselves (23 Nov 2026, rivalries)."""
    w = k.w
    names = {f["id"]: r.get("name") or "" for r in q.round_names(stages) for f in r["games"]}
    stages = _legs_joined(stages)
    later: set[int] = set()
    final, third, _ = _last_rounds(stages)
    for n in range(len(stages) - 1, -1, -1):
        stage = stages[n]
        if not _knockout(stage):
            break  # the groups and what came before them
        pairs: dict[frozenset, list[dict]] = defaultdict(list)
        for f in stage:
            pairs[frozenset((f["home_uid"], f["away_uid"]))].append(f)
        for pair, games in pairs.items():
            a, b = sorted(pair)
            if stage is final:
                winner = champion
            elif stage is third or not (pair & later):
                last = max(games, key=lambda f: (str(f["date"]), f["id"]))
                r = q.result_for(last, last["home_uid"])[2]
                winner = last["home_uid"] if r == "W" else last["away_uid"] if r == "L" else None
            else:
                winner = next(iter(pair & later))
            if winner is None:
                continue
            sides = len(_sides(stage))  # named by its sides: two legs looked like a group to round_names ("group g")
            round_name = ("final" if stage is final else "third-place play-off" if stage is third else "semi-finals" if sides == 4
                          else "quarter-finals" if sides == 8 else f"last {sides}" if sides in (16, 32, 64, 128)
                          else (names.get(games[0]["id"]) or "").lower() if (names.get(games[0]["id"]) or "").startswith("Round") else f"round of {sides}")
            line = f"{label} {round_name}: " + "; ".join(_game_words(w, f) for f in sorted(games, key=lambda f: str(f["date"])))
            weight = base if stage is final else base - 2 if round_name.startswith("semi") else base - 4
            day = str(max(f["date"] for f in games))
            k.add(f"tie:{games[0]['competition_uid']}:{games[0]['date']}:{a}:{b}", f"pair:{a}:{b}", f"{w.name(a)} v {w.name(b)}",
                  day, "tie", line, weight, f"club:{winner}")
            loser = b if winner == a else a
            played = "; ".join(_game_words(w, f) for f in sorted(games, key=lambda f: str(f["date"])))
            source = f"tie:{games[0]['competition_uid']}:{games[0]['date']}"
            # a club's deep run ended (23 Nov 2026: "getting knocked out in semi-finals, quarter-finals of big tournaments");
            # a national side's exit is told by _tournament
            if (stage is not final and stage is not third and comp.get("scope") != "national_teams" and (comp.get("reputation") or 0) >= SEMI_FINALS_FROM
                    and (round_name.startswith("semi") or round_name.startswith("quarter"))):
                k.add(f"{source}:club:{loser}:out", f"club:{loser}", w.name(loser), day, "exit",
                      f"Out of the {label} in the {round_name} to {w.name(winner)}: {played}", base - (3 if round_name.startswith("semi") else 4), source)
            # a minnow's day: knocked out by a side of half their standing or less
            big, small = w.rep(loser) or 0, w.rep(winner) or 0
            recent = (w.until - date.fromisoformat(day[:10])).days <= UPSET_YEARS * 366  # standing is today's: only recent ties
            if recent and big >= MINNOW_FROM and small and small * 2 <= big:
                k.add(f"{source}:club:{loser}:minnow", f"club:{loser}", w.name(loser), day, "upset",
                      f"Knocked out of the {label} ({round_name}) by {w.name(winner)}, a far smaller side: {played}", base - 2, source)
                k.add(f"{source}:club:{winner}:giant", f"club:{winner}", w.name(winner), day, "upset",
                      f"Knocked {w.name(loser)}, a far bigger side, out of the {label} ({round_name}): {played}", base - 1, source)
        later |= _sides(stage)


UPSET_YEARS = 4
MINNOW_FROM = 6000  # a side this big (team reputation, 0-10000) losing to one of half its standing is an upset
HEAVY = 4  # a defeat by this many goals is remembered, for a side this big or a national side
HEAVY_FROM = 6000
HEAVY_NATIONAL_FROM = 4000


def heavy_defeats(k: _Keeper, since: date, until: date) -> None:
    """Rule 1d: the drubbings (23 Nov 2026: "huge losses like a 4-0 drubbing"): a competitive defeat by four goals or more
    of a big club or a senior national side, remembered by both sides. Team standing is today's (the save keeps no past
    reputation)."""
    w = k.w
    comps = {uid: c for uid, c in w.competitions.items() if c.get("scope") in ("league", "cup", "continental", "national_teams")}
    if not comps:
        return
    teams = {r["fm_uid"]: r for r in w.rows("select fm_uid, club_uid, nation_uid, age_limit from teams")}
    for f in w.rows(f"select * from fixtures where competition_uid in ({','.join(map(str, comps))}) and home_goals is not null and date > :s and date <= :u "
                    "and abs(coalesce(home_goals_after_extra_time, home_goals) - coalesce(away_goals_after_extra_time, away_goals)) >= :n",
                    s=str(since), u=str(until), n=HEAVY):
        home_won = q.result_for(f, f["home_uid"])[2] == "W"
        winner, loser = (f["home_uid"], f["away_uid"]) if home_won else (f["away_uid"], f["home_uid"])
        t = teams.get(loser) or {}
        if t.get("age_limit"):
            continue
        national = t.get("club_uid") is None and t.get("nation_uid")
        if (w.rep(loser) or 0) < (HEAVY_NATIONAL_FROM if national else HEAVY_FROM):
            continue
        comp = comps[f["competition_uid"]]
        if national and not (_is_major(comp) or "Qualif" in (comp.get("name") or "")):
            continue
        scored, conceded, _ = q.result_for(f, loser)
        day = date.fromisoformat(str(f["date"])[:10])
        source = f"match:{f['date']}:{f['home_uid']}:{f['away_uid']}"
        margin = conceded - scored
        where = f"{'at home' if loser == f['home_uid'] else 'away'} in the {comp['name']}"
        k.add(f"{source}:club:{loser}:heavy", f"club:{loser}", w.name(loser), day, "heavy_defeat",
              f"Lost {scored}-{conceded} to {w.name(winner)} {where}, {day:%-d %B %Y}", 5 + (margin >= 6) + bool(national), source)
        k.add(f"{source}:club:{winner}:rout", f"club:{winner}", w.name(winner), day, "heavy_defeat",
              f"Beat {w.name(loser)} {conceded}-{scored} {'away' if loser == f['home_uid'] else 'at home'} in the {comp['name']}, {day:%-d %B %Y}",
              4 + (margin >= 6), source)


# the qualifying competitions of a tournament, by the start of their names
QUALIFYING = {"World Cup": "World Cup", "European Football Championship": "European Championship",
              "African Cup of Nations": "African Cup of Nations", "Asian Nations Cup": "Asian Nations Cup",
              "North American Gold Cup": "North American Gold Cup"}
QUALIFYING_YEARS = 3


def _not_qualified(k: _Keeper, comp: dict, e: dict, label: str, stages: list[list[dict]]) -> None:
    """The sides that tried to qualify and did not, when they had played at one of the two editions before."""
    w = k.w
    prefix = next((v for name, v in QUALIFYING.items() if comp["name"] == name), None)
    if not prefix:
        return
    qualifiers = [uid for uid, c in w.competitions.items() if c.get("scope") == "national_teams" and (c.get("name") or "").startswith(prefix)
                  and ("Qualif" in c["name"] or "Playoff" in c["name"])]
    first = min(str(f["date"]) for stage in stages for f in stage)
    if not qualifiers:
        return
    start = str(date.fromisoformat(first[:10]).replace(year=int(first[:4]) - QUALIFYING_YEARS))
    tried = {r["t"] for r in w.rows(f"select home_uid t from fixtures where competition_uid in ({','.join(map(str, qualifiers))}) and date between :s and :e "
                                    f"union select away_uid from fixtures where competition_uid in ({','.join(map(str, qualifiers))}) and date between :s and :e",
                                    s=start, e=first)}
    there = _sides([f for stage in stages for f in stage])
    before = w.rows("select year, decided_on from competition_editions where competition_uid = :c and year < :y and decided_on > '1901-01-01' "
                    "order by year desc limit 2", c=e["competition_uid"], y=e["year"])
    regulars: dict[int, int] = {}
    for b in before:
        for stage in _edition_games(w, e["competition_uid"], str(b["decided_on"])):
            for side in _sides(stage):
                regulars.setdefault(side, b["year"])
    source = f"edition:{e['competition_uid']}:{e['year']}"
    for team in tried - there:
        if team in regulars:
            k.add(f"{source}:club:{team}:not-qualified", f"club:{team}", w.name(team), first, "tournament",
                  f"Did not qualify for {label}, after playing at the {comp['name']} {regulars[team]}", 6, source)


# league titles (leagues this big) and the awards worth remembering
LEAGUES_FROM = 100
AWARD_WORDS = ("Player of the Year", "Footballer of the Year", "Golden Ball", "Golden Shoe", "Golden Boot", "Top Goalscorer",
               "Goalkeeper of the Year", "Young Player of the Year", "Manager of the Year")
AWARD_NOT = ("Youth", "Invitational", "Under", "U1", "U2", "Revelation")


def _award_weight(name: str) -> int:
    if name.startswith("World") or "Golden Ball" in name:
        return 9
    if "Golden Shoe" in name or "Champions League" in name:
        return 8
    if "Player of the Year" in name or "Footballer of the Year" in name:
        return 7
    return 6


def seasons(k: _Keeper, since: date, until: date) -> None:
    """Rule 1b: the league champions of the seasons decided in the window, and the awards of its years."""
    w = k.w
    leagues = {uid: c for uid, c in w.competitions.items() if c.get("scope") == "league" and (c.get("reputation") or 0) >= LEAGUES_FROM}
    if leagues:
        for e in w.rows(f"select e.*, p.team_uid from competition_editions e join edition_places p on p.competition_uid = e.competition_uid "
                        f"and p.year = e.year and p.place = 1 where e.competition_uid in ({','.join(map(str, leagues))}) and e.decided_on > :s "
                        "and e.decided_on <= :u and e.decided_on > '1901-01-01'", s=str(since), u=str(until)):
            comp = leagues[e["competition_uid"]]
            rep = comp.get("reputation") or 0
            k.add(f"edition:{e['competition_uid']}:{e['year']}:club:{e['team_uid']}:champions", f"club:{e['team_uid']}", w.name(e["team_uid"]),
                  e["decided_on"], "title", f"Champions of the {_label(comp, e)}", 7 if rep >= 175 else 6 if rep >= 150 else 5,
                  f"edition:{e['competition_uid']}:{e['year']}")
    for r in w.rows("select p.*, a.name award from award_places p join awards a on a.fm_uid = p.award_uid where p.place = 1 and p.year between :a and :b",
                    a=since.year, b=until.year):
        name = r["award"] or ""
        if not any(x in name for x in AWARD_WORDS) or any(x in name for x in AWARD_NOT) or not r["person_uid"]:
            continue
        subject = f"person:{r['person_uid']}"
        extra = f" ({r['goals']} goals)" if r.get("goals") and ("Goalscorer" in name or "Shoe" in name or "Boot" in name) else ""
        national = (w.team(r["club_uid"]) or {}).get("club_uid") is None if r.get("club_uid") else False
        club = f", {'with' if national else 'at'} {w.name(r['club_uid'])}" if r.get("club_uid") and w.name(r["club_uid"]) else ""
        k.add(f"award:{r['award_uid']}:{r['year']}:{subject}", subject, k.person(r["person_uid"]), f"{r['year']}-06-30", "award",
              f"Won the {name} {r['year']}{extra}{club}", _award_weight(name), f"award:{r['award_uid']}")


# firsts (23 Nov 2026, the user: "Player's debut, first goals ... that he was very young when he stepped into that Italy
# side"), for the players worth remembering: this many caps
CAPPED = 10
YOUNG = 19  # an age at a debut or a first goal worth saying


def _age(born, on: date) -> int | None:
    if not born:
        return None
    born = date.fromisoformat(str(born)[:10])
    return on.year - born.year - ((on.month, on.day) < (born.month, born.day))


def firsts(k: _Keeper, since: date, until: date) -> None:
    """Rule 1c: a capped player's international debut (its season and his age), his first goal for his country and his
    first senior goal for a club (the day, the opponent, his age), and a first-team place at 18 or younger."""
    w = k.w
    capped = {r["person_uid"]: r for r in w.rows(
        "select s.person_uid, min(case when s.starts + s.substitute_appearances > 0 then s.season_start end) debut, "
        "p.birth_date, p.nation_uid from player_seasons s join people p on p.fm_uid = s.person_uid "
        "where s.kind = 4 group by s.person_uid")}
    totals = q.caps_of(w.c, list(capped))  # the game's own caps decide who is capped (23 Nov 2026), the rows only the debut season
    capped = {uid: r for uid, r in capped.items() if (totals.get(uid) or {}).get("caps", 0) >= CAPPED}
    if not capped:
        return
    national = {r["nation_uid"]: r["fm_uid"] for r in w.rows("select fm_uid, nation_uid from teams where club_uid is null and nation_uid is not null "
                                                             "and age_limit is null")}
    for uid, r in capped.items():
        if r["debut"] is None or not (since.year - 1 <= r["debut"] <= until.year):
            continue
        team = national.get(r["nation_uid"])
        if not team:
            continue
        age = _age(r["birth_date"], date(r["debut"], 7, 1))
        young = age is not None and age <= YOUNG
        k.add(f"debut:{uid}", f"person:{uid}", k.person(uid), date(r["debut"], 9, 1), "first",
              f"Made his debut for {w.name(team)} in the {q.season_label(r['debut'])} season" + (f", aged {age} when it began" if age is not None else ""),
              6 if young else 4, f"club:{team}")
    ids = ",".join(map(str, capped))
    teams = {r["fm_uid"]: r for r in w.rows("select fm_uid, club_uid, nation_uid, age_limit from teams")}
    rows = w.rows(f"select g.scorer_uid, f.*, g.side from goals g join fixtures f on f.id = g.fixture_id where g.scorer_uid in ({ids}) "
                  "and g.kind in (0, 2) and f.date <= :u order by f.date, f.id", u=str(until))
    seen: set[tuple[int, str]] = set()
    for f in rows:
        uid = f["scorer_uid"]
        side = f["home_uid"] if f["side"] == 0 else f["away_uid"]
        other = f["away_uid"] if f["side"] == 0 else f["home_uid"]
        t = teams.get(side) or {}
        if t.get("age_limit"):
            continue  # a youth side
        kind = "country" if t.get("club_uid") is None and t.get("nation_uid") else "club"
        if (uid, kind) in seen:
            continue
        seen.add((uid, kind))
        day = date.fromisoformat(str(f["date"])[:10])
        if not since < day <= until:
            continue
        age = _age(capped[uid]["birth_date"], day)
        comp = w.comp(f["competition_uid"]).get("name") or "a game"
        young = age is not None and age <= YOUNG
        line = (f"First goal for {w.name(side)}: {day:%-d %B %Y}, against {w.name(other)} ({comp})" if kind == "country"
                else f"First senior goal: {day:%-d %B %Y}, for {w.name(side)} against {w.name(other)} ({comp})") + (f", aged {age}" if age is not None else "")
        k.add(f"first-goal:{kind}:{uid}", f"person:{uid}", k.person(uid), day, "first", line,
              (5 if kind == "country" else 3) + young, f"match:{f['date']}:{f['home_uid']}:{f['away_uid']}")
    for r in w.rows(f"select s.person_uid, s.team_uid, s.season_start, s.starts from player_seasons s join teams t on t.fm_uid = s.team_uid "
                    f"where s.kind = 1 and s.starts >= 10 and t.age_limit is null and t.club_uid is not null and s.person_uid in ({ids}) "
                    "and s.season_start between :a and :b order by s.season_start", a=since.year - 1, b=until.year):
        age = _age(capped[r["person_uid"]]["birth_date"], date(r["season_start"], 7, 1))
        if age is None or age > 18:
            continue
        k.add(f"young-regular:{r['person_uid']}", f"person:{r['person_uid']}", k.person(r["person_uid"]), date(r["season_start"], 9, 1), "first",
              f"A regular in {w.name(r['team_uid'])}'s side at {age}: {r['starts']} league starts in {q.season_label(r['season_start'])}", 5,
              f"club:{r['team_uid']}")


def _tournament(k: _Keeper, comp: dict, e: dict, label: str, base: int, stages: list[list[dict]], winner: int) -> None:
    """Each side's and each player's verdict on a tournament of national teams."""
    w = k.w
    rounds = q.round_names(stages)
    name_of = {f["id"]: r.get("name") or "" for r in rounds for f in r["games"]}
    games = [f for stage in stages for f in stage]
    holders = w.rows("select team_uid from edition_places where competition_uid = :c and year < :y and place = 1 order by year desc limit 1",
                     c=e["competition_uid"], y=e["year"])
    holders = holders[0]["team_uid"] if holders else None
    world_champions = None
    if not comp["name"].startswith("World Cup"):
        wc = [uid for uid, c in w.competitions.items() if c.get("scope") == "national_teams" and c.get("name") == "World Cup"]
        if wc:
            found = w.rows("select team_uid from edition_places where competition_uid = :c and place = 1 and year <= :y order by year desc limit 1",
                           c=wc[0], y=e["year"])
            world_champions = found[0]["team_uid"] if found else None
    final_round, third, semis = _last_rounds(stages)
    final_sides = _sides(final_round)
    semi_sides = _sides(semis) if semis else set()
    source = f"edition:{e['competition_uid']}:{e['year']}"
    for team in _sides(games):
        if team in final_sides:
            continue  # the final says it
        last = max((f for f in games if team in (f["home_uid"], f["away_uid"])), key=lambda f: (str(f["date"]), f["id"]))
        if third and team in _sides(third) and semis:  # third or fourth: the semi-final lost, then the play-off
            semi = next(f for f in semis if team in (f["home_uid"], f["away_uid"]))
            place = "Third" if q.result_for(last, team)[2] == "W" else "Fourth"
            k.add(f"{source}:club:{team}:tournament", f"club:{team}", w.name(team), str(last["date"]), "tournament",
                  f"{place} at {label}: out in the semi-finals ({_game_words(w, semi)}), then the third-place play-off: {_game_words(w, last)}",
                  base - 4, source)
            continue
        round_name = name_of.get(last["id"], "")
        in_stage = sum(1 for f in games if f["stage"] == last["stage"] and team in (f["home_uid"], f["away_uid"]))
        how = ("Out of {label} in the groups" if round_name.startswith("Group") or not round_name or in_stage > 1  # a group: more than one game
               else f"Out of {{label}} in the {round_name.lower()}: {_game_words(w, last)}").format(label=label)
        status = "the holders" if team == holders else "the world champions" if team == world_champions else None
        if status and team not in semi_sides:
            line, weight = f"A poor {label} as {status}: {how[0].lower()}{how[1:]}", base - 2
        else:
            line, weight = how, (base - 4 if team in semi_sides else 3)
        k.add(f"{source}:club:{team}:tournament", f"club:{team}", w.name(team), str(last["date"]), "tournament", line, weight, source)
    ids = ",".join(str(f["id"]) for f in games)
    scorers = w.rows(f"select scorer_uid, side, fixture_id, count(*) n from goals where fixture_id in ({ids}) and kind in (0, 2) group by scorer_uid", )
    team_of = {f["id"]: (f["home_uid"], f["away_uid"]) for f in games}
    if scorers:
        top = max(r["n"] for r in scorers)
        for r in scorers:
            if r["n"] == top and top >= 3:
                subject = f"person:{r['scorer_uid']}"
                k.add(f"{source}:{subject}:top-scorer", subject, k.person(r["scorer_uid"]), e["decided_on"], "tournament",
                      f"Top scorer at {label} with {top} goals for {w.name(team_of[r['fixture_id']][r['side']])}", base - 2, source)
    goals_of = {r["scorer_uid"]: r["n"] for r in scorers}
    _carried(k, games, scorers, team_of, ids, label, base, source, e["decided_on"],
             lambda team: "won it" if team == winner else "out in the final" if team in final_sides else "out in the semi-finals" if team in semi_sides else None)
    played = w.rows(f"select mp.person_uid, mp.side, mp.fixture_id, count(*) games, avg(mp.rating) rating, max(p.reputation_world) rep "
                    f"from match_players mp join people p on p.fm_uid = mp.person_uid where mp.fixture_id in ({ids}) and mp.rating > 0 "
                    "group by mp.person_uid")
    best_known: dict[int, list] = defaultdict(list)
    for r in played:
        best_known[team_of[r["fixture_id"]][r["side"]]].append(r)
    for team, rows in best_known.items():
        stars = {r["person_uid"] for r in sorted(rows, key=lambda r: -(r["rep"] or 0))[:3]}
        team_name = w.name(team)
        went = ("won it" if team == winner else "out in the final" if team in final_sides else "out in the semi-finals" if team in semi_sides
                else None)
        for r in rows:
            n, avg, goals = r["games"], r["rating"], goals_of.get(r["person_uid"], 0)
            if n < 3:
                continue
            subject = f"person:{r['person_uid']}"
            record = f"{n} games, {goals or 'no'} goal{'' if goals == 1 else 's'}, an average rating of {avg:.1f}"
            if avg >= 7.4 or goals >= 3:
                k.add(f"{source}:{subject}:tournament", subject, k.person(r["person_uid"]), e["decided_on"], "tournament",
                      f"A fine {label} for {team_name}: {record}" + (f"; {team_name} {went}" if went else ""), base - 4 + (team == winner), source)
            elif avg <= 6.5 and r["person_uid"] in stars:
                k.add(f"{source}:{subject}:tournament", subject, k.person(r["person_uid"]), e["decided_on"], "tournament",
                      f"A poor {label} for {team_name}: {record}" + (f"; {team_name} {went}" if went else ""), base - 3, source)


def _team_goals(games: list[dict]) -> dict[int, int]:
    """Each side's goals in these games, extra time counted, shoot-outs not."""
    found: dict[int, int] = defaultdict(int)
    for f in games:
        for side, team in (("home", f["home_uid"]), ("away", f["away_uid"])):
            after = f.get(f"{side}_goals_after_extra_time")
            found[team] += (after if after is not None else f.get(f"{side}_goals")) or 0
    return found


def _carried(k: _Keeper, games: list[dict], scorers: list[dict], team_of: dict, ids: str, label: str, base: int, source: str,
             day, went) -> None:
    """23 Nov 2026 (the user: Júnior "literally dragged Brazil with him in every game"): a player who scored or set up
    CARRIED of his side's goals at a tournament, with at least CARRIED_GOALS goals: "Scored 8 of Brazil's 19 goals"."""
    totals = _team_goals(games)
    assists = {r["person_uid"]: r["a"] or 0 for r in k.w.rows(
        f"select person_uid, sum(coalesce(assists, 0)) a from match_players where fixture_id in ({ids}) group by person_uid")}
    for r in scorers:
        team = team_of[r["fixture_id"]][r["side"]]
        total, goals, made = totals.get(team, 0), r["n"], assists.get(r["scorer_uid"], 0)
        if goals < CARRIED_GOALS or total < CARRIED_TEAM_GOALS or (goals + made) < CARRIED * total:
            continue
        subject, name, outcome = f"person:{r['scorer_uid']}", k.w.name(team), went(team)
        k.add(f"{source}:{subject}:carried", subject, k.person(r["scorer_uid"]), day, "tournament",
              f"Carried {name} at {label}: scored {goals} of their {total} goals" + (f" and set up {made} more" if made else "")
              + (f"; {name} {outcome}" if outcome else ""), base - 3, source)


def _subject(ref: str) -> str | None:
    """A ref a memory can be filed under: a person, a club, or a nation (filed under its team, which has the nation's number)."""
    kind, _, uid = ref.partition(":")
    if not uid.isdigit():
        return None
    return f"club:{uid}" if kind == "nation" else ref if kind in ("person", "club") else None


def from_leads(k: _Keeper, leads: list) -> None:
    """Rule 2: the cycle's leads of lasting kinds, by their headline."""
    for lead in leads:
        weight = LEAD_KINDS.get(lead.kind)
        if weight is None:
            continue
        for ref in dict.fromkeys(filter(None, map(_subject, lead.refs[:4]))):
            kind, _, uid = ref.partition(":")
            name = k.person(int(uid)) if kind == "person" else k.w.name(int(uid))
            k.add(f"lead:{lead.key}:{ref}", ref, name, lead.date, lead.kind, lead.headline, weight, None)


def _save(found: dict) -> int:
    if not found:
        return 0
    have = {key for (key,) in db.session.query(Memory.key).filter(Memory.key.in_(list(found))).all()}
    new = [Memory(**m) for key, m in found.items() if key not in have]
    db.session.add_all(new)
    db.session.commit()
    return len(new)


# The memories the rules make from the world database; when the rules change (RULES), they are all made again from the whole
# past at the next run. The memories of the leads and the stories are kept: they cannot be made again.
CARRIED, CARRIED_GOALS, CARRIED_TEAM_GOALS = 0.4, 3, 5  # scored or set up 40% of the side's goals, at least 3 of them
RULES = "2026-11-23.5"  # .5: sendings-off from goal kind 3 in every era
RULE_KINDS = ("final", "big_game", "tournament", "tie", "title", "award", "first", "exit", "upset", "heavy_defeat")
RULES_SETTING = "memories_rules"


def _rules_changed() -> bool:
    from app.models.app_setting import AppSetting

    setting = AppSetting.query.filter_by(key=RULES_SETTING).first()
    if setting is not None and setting.value == RULES:
        return False
    Memory.query.filter(Memory.kind.in_(RULE_KINDS)).delete(synchronize_session=False)
    if setting is None:
        db.session.add(AppSetting(key=RULES_SETTING, value=RULES))
    else:
        setting.value = RULES
    db.session.commit()
    return True


def remember(connection: Connection, since: date, until: date, leads: list | None = None, *, progress=None) -> int:
    """The memories of a cycle's window from the world database and the leads; on the first run, the whole past too."""
    from app.services.story_leads import _World

    w = _World(connection, since, until)
    k = _Keeper(w)
    first = _rules_changed() or not db.session.query(Memory.id).filter(Memory.kind.in_(RULE_KINDS)).first()
    if first and progress:
        progress("Rebuilding historical memories for the writers")
    big_games(k, date(1901, 1, 2) if first else since, until)
    if not first:  # the replays that came after their game's window (the keys keep each memory once)
        big_games(k, max(date(1901, 1, 2), date.fromordinal(since.toordinal() - REPLAY_DAYS)), since, replay_only=True)
    seasons(k, date(1901, 1, 2) if first else since, until)
    firsts(k, date(1901, 1, 2) if first else since, until)
    heavy_defeats(k, date(1901, 1, 2) if first else since, until)
    from_leads(k, leads or [])
    made = _save(k.found)
    log.info("memories: %d new (%s)", made, "the whole past" if first else f"{since} to {until}")
    return made


# --- what the published stories made of a moment --------------------------------------------------------------------

STORY_PROMPT = (
    "You keep football's memory for a newspaper group. Below are published articles, each with the people and clubs it is "
    "about (subjects, by ref). For each article, keep at most " + str(STORY_LINES) + " memories that football will still talk "
    "about in years: what the story made of a moment (the hero of a final, a goalkeeper's howler, a captain's last game, a "
    "feud, a collapse, a comeback, a disappointing tournament). Skip routine news, previews and anything not yet decided, "
    "and plain records (goal totals, milestones, fees, awards): those are kept already. "
    "Write each as a one-line fact about the subject, under 25 words, as common knowledge: never 'the paper said', 'was "
    "described as', 'reportedly', 'according to'. Use only facts and numbers that are in the article, and keep the "
    "competition and the year in the line. A weight of 1-10 says how much it will matter (10: a World Cup final hero). "
    'Return a JSON object {"memories": [{"article": <id>, "subject": "<ref>", "line": "...", "weight": n}]}, an empty list when '
    "nothing is memorable."
)
_ATTRIBUTION = re.compile(r"\b(papers?|reported(ly)?|wrote|described|according|columnist|writer|archive|headline)\b", re.I)
_NUMBER = re.compile(r"\d+")


def _story_lines(answer: dict, by_id: dict[int, dict]) -> dict:
    found = {}
    for m in (answer.get("memories") or [])[: STORY_LINES * len(by_id)]:
        try:
            article = by_id[int(m.get("article"))]
        except (TypeError, ValueError, KeyError):
            continue
        subject, line = str(m.get("subject") or ""), " ".join(str(m.get("line") or "").split())
        name = article["subjects"].get(subject)
        if not name or not line or len(line) > 220 or _ATTRIBUTION.search(line):
            continue
        text = article["text"]
        if any(n not in text for n in _NUMBER.findall(line)):
            continue  # a number that is not in the story
        n = sum(1 for key in found if key.startswith(f"article:{article['id']}:"))
        if n >= STORY_LINES:
            continue
        try:
            weight = int(m.get("weight") or 5)
        except (TypeError, ValueError):
            weight = 5
        found[f"article:{article['id']}:{n}"] = {"key": f"article:{article['id']}:{n}", "subject": subject, "name": name, "day": article["day"],
                                                 "kind": "story", "line": line, "weight": max(1, min(8, weight)), "source": f"article:{article['id']}"}
    return found


def remember_stories(connection: Connection, ask=None, editions: int = STORY_EDITIONS, only: list[int] | None = None) -> int:
    """Rule 3: what the published stories made of their moments; the newest editions not read yet, a few a cycle."""
    from app.models.world_soccer_article import WorldSoccerArticle
    from app.models.world_soccer_issue import WorldSoccerIssue

    if ask is None:
        from app.services import news_editor

        ask = news_editor.asker()
        if ask is None:
            return 0
    read = db.session.query(RememberedArticle.article_id)
    issues = (WorldSoccerIssue.query.filter_by(status="published").filter(WorldSoccerIssue.id.in_(only) if only else True)
              .filter(WorldSoccerIssue.articles.any(~WorldSoccerArticle.id.in_(read)))
              .order_by(WorldSoccerIssue.publication_date.desc(), WorldSoccerIssue.id.desc()).limit(editions).all())
    made = 0
    for issue in issues:
        articles = [a for a in issue.articles if not db.session.get(RememberedArticle, a.id)]
        by_id = {}
        for a in articles:
            refs = list(dict.fromkeys(filter(None, map(_subject, (a.lead or {}).get("refs") or []))))  # 23 Nov 2026: a nation's story too
            subjects = {}
            for ref in refs[:6]:
                kind, _, uid = ref.partition(":")
                table = "people" if kind == "person" else "teams"
                row = connection.exec_driver_sql(f"select name from {table} where fm_uid = ?", (int(uid),)).first()
                if row and row[0]:
                    subjects[ref] = row[0]
            if subjects:
                day = (a.lead or {}).get("date") or str(issue.publication_date)
                text = "\n".join(x for x in (a.headline, a.standfirst, a.body) if x)
                by_id[a.id] = {"id": a.id, "day": date.fromisoformat(str(day)[:10]), "subjects": subjects, "text": text}
        if by_id:
            payload = [{"article": a["id"], "date": str(a["day"]), "subjects": a["subjects"], "text": a["text"][:5000]} for a in by_id.values()]
            try:
                answer = ask([{"role": "system", "content": STORY_PROMPT}, {"role": "user", "content": json.dumps(payload, ensure_ascii=False)}])
            except Exception as exc:  # noqa: BLE001 - a model that fails leaves the edition for the next cycle
                log.warning("memories: edition %s not read: %s", issue.id, exc)
                continue
            made += _save(_story_lines(answer if isinstance(answer, dict) else {}, by_id))
        for a in articles:
            db.session.add(RememberedArticle(article_id=a.id))
        db.session.commit()
    log.info("memories: %d new from %d published editions", made, len(issues))
    return made


# --- for the writers ------------------------------------------------------------------------------------------------

def for_notebook(refs: list[str], before: date) -> dict[str, list[str]] | None:
    """What football remembers of the people and clubs of a story, from before it: per name, the weightiest first."""
    subjects = []
    for ref in refs:
        kind, _, uid = ref.partition(":")
        if kind in ("person", "club"):
            subjects.append(ref)
        elif kind == "nation" and uid.isdigit():
            subjects.append(f"club:{uid}")  # a nation's team has the nation's number
    subjects = list(dict.fromkeys(subjects))
    if not subjects:
        return None
    rows = (Memory.query.filter(Memory.subject.in_(subjects), Memory.day < before)
            .order_by(Memory.weight.desc(), Memory.day.desc()).all())
    by_subject: dict[str, list[Memory]] = defaultdict(list)
    for m in rows:
        if len(by_subject[m.subject]) < PER_SUBJECT and not any(m.line == x.line for x in by_subject[m.subject]):
            by_subject[m.subject].append(m)
    out, total = {}, 0
    out.update(_rivalries([x for x in subjects if x.startswith("club:")][:3], before))
    for subject in subjects:
        lines = []
        for m in by_subject.get(subject, []):
            if total >= IN_NOTEBOOK:
                break
            lines.append(f"{m.day:%B %Y}: {m.line}")
            total += 1
        if subject.startswith("club:"):
            # 4 Dec 2026: the papers called Real Madrid "the champions" for a month; their finals outweighed their league
            # titles here, so no line said they hold nothing. Every club gets its newest title and what it holds now.
            title = next((m for m in rows if m.subject == subject and m.kind == "title"), None)
            newest = max((m for m in rows if m.subject == subject and m.kind == "title"), key=lambda m: m.day, default=None)
            if newest is not None and f"{newest.day:%B %Y}: {newest.line}" not in lines:
                lines.append(f"{newest.day:%B %Y}: {newest.line} (the newest title)")
            now = holds_now(int(subject.split(":")[1]), before)
            if now:
                lines.insert(0, now)
            name = (by_subject[subject][0].name if by_subject.get(subject) else title.name if title else None)
            if lines and name is None:
                name = _team_name(int(subject.split(":")[1])) or subject
        else:
            name = by_subject[subject][0].name if by_subject.get(subject) else None
        if lines and name:
            out[name] = lines
    return out or None


HELD_SCOPES = ("league", "cup", "continental", "national_teams")  # senior titles; youth and reserve titles are not "held"


def _world():
    from app.models import world as world_models

    return db.engines[world_models.BIND].connect()


def _team_name(team_uid: int) -> str | None:
    with _world() as c:
        row = q._one(c, "select name from teams where fm_uid = :t", t=team_uid)
    return row["name"] if row else None


def holds_now(team_uid: int, before: date) -> str | None:
    """What a side holds on a day, from the game's own champions: "Now (September 2064): holds no title; the Spanish First
    Division champions are Athletico Madrid (2063/64); Real Madrid FC last won it in 2057/58." None when the save has no
    finished senior edition for it."""
    day = str(before)
    with _world() as c:
        held = q._rows(c, "select c.name, e.season_label from competition_editions e join competitions c on c.fm_uid = e.competition_uid "
                          "join edition_places p on p.competition_uid = e.competition_uid and p.year = e.year and p.place = 1 "
                          f"where p.team_uid = :t and c.scope in {HELD_SCOPES} and e.decided_on < :d and e.year = "
                          "(select max(e2.year) from competition_editions e2 where e2.competition_uid = e.competition_uid "
                          "and e2.decided_on < :d) order by e.decided_on desc", t=team_uid, d=day)
        league = q._one(c, "select f.competition_uid uid, c.name from fixtures f join competitions c on c.fm_uid = f.competition_uid "
                           "where (f.home_uid = :t or f.away_uid = :t) and c.scope = 'league' and f.date < :d "
                           "order by f.date desc limit 1", t=team_uid, d=day)
        champions = last = None
        if league:
            champions = q._one(c, "select t.name, e.season_label from competition_editions e join edition_places p on "
                                  "p.competition_uid = e.competition_uid and p.year = e.year and p.place = 1 join teams t on "
                                  "t.fm_uid = p.team_uid where e.competition_uid = :c and e.decided_on < :d "
                                  "order by e.year desc limit 1", c=league["uid"], d=day)
            last = q._one(c, "select e.season_label from competition_editions e join edition_places p on p.competition_uid = "
                             "e.competition_uid and p.year = e.year and p.place = 1 where e.competition_uid = :c and p.team_uid = :t "
                             "and e.decided_on < :d order by e.year desc limit 1", c=league["uid"], t=team_uid, d=day)
        name = q._one(c, "select name from teams where fm_uid = :t", t=team_uid)
    if not held and not champions:
        return None
    parts = [("holds " + ", ".join(f"the {h['name']} ({h['season_label']})" for h in held)) if held else "holds no title"]
    if champions and not any(h["name"] == league["name"] for h in held):
        parts.append(f"the {league['name']} champions are {champions['name']} ({champions['season_label']})")
        if name:
            parts.append(f"{name['name']} last won it in {last['season_label']}" if last else f"{name['name']} have never won it in the archive")
    return f"Now ({before:%B %Y}): " + "; ".join(parts)


def for_club_text(team_uid: int, before: date) -> list[str]:
    """All a club's memories for its "About the club", the titles first, then the weightiest; the line of what it holds
    now leads (4 Dec 2026: the Real Madrid history gave them a title the game gave Barcelona)."""
    rows = (Memory.query.filter(Memory.subject == f"club:{team_uid}", Memory.day < before)
            .order_by(Memory.day.desc()).all())
    titles = [m for m in rows if m.kind == "title"]
    others = sorted((m for m in rows if m.kind != "title"), key=lambda m: (-m.weight, -m.day.toordinal()))
    lines = [f"{m.day:%B %Y}: {m.line}" for m in titles + others[:CLUB_TEXT_OTHERS]]
    now = holds_now(team_uid, before)
    return ([now] if now else []) + lines


CLUB_TEXT_OTHERS = 40  # the weightiest non-title memories for a club history (finals, exits, big nights)


RIVALRY_TIES = 5  # the latest ties shown under a record


def _rivalries(clubs: list[str], before: date) -> dict[str, list[str]]:
    """The knockout record between each two sides of the story, counted here: "Romania won 3 of 4 knockout ties, Spain 1",
    then the latest ties."""
    out = {}
    for i, one in enumerate(clubs):
        for two in clubs[i + 1:]:
            a, b = sorted((int(one.split(":")[1]), int(two.split(":")[1])))
            ties = Memory.query.filter(Memory.subject == f"pair:{a}:{b}", Memory.day < before).order_by(Memory.day.desc()).all()
            if len(ties) < 2:
                continue
            names = ties[0].name.split(" v ", 1)
            won = {f"club:{a}": 0, f"club:{b}": 0}
            for t in ties:
                won[t.source] = won.get(t.source, 0) + 1
            first, second = sorted(((won[f"club:{a}"], names[0]), (won[f"club:{b}"], names[1])), reverse=True)
            record = (f"In knockout ties of big competitions: {len(ties)} meetings, {first[1]} won {first[0]}, {second[1]} won {second[0]}"
                      if first[0] != second[0] else f"In knockout ties of big competitions: {len(ties)} meetings, {first[0]} won by each")
            out[ties[0].name] = [record] + [f"{t.day:%B %Y}: {t.line}" for t in ties[:RIVALRY_TIES]]
    return out


WRITER_NOTE = (
    " what_football_remembers lists what everyone in football remembers of the people and clubs in this story, by name: "
    "finals, big-game moments, tournaments good and bad, titles, records. Use one or two as callbacks where they deepen "
    "this story (an old hero, an old wound, a redemption, a habit of big nights); say them as common knowledge, never as "
    "'reports said' or 'the papers wrote'; never retell them at length, never list them, and never contradict them. They "
    "are a few chosen memories, not the whole record: never count them or build a run, a streak or a 'first since' from "
    "them (23 Nov 2026: four exits in 16 years became 'a fourth tournament running'); an 'A v B' entry is the exception: its "
    "first line is the whole knockout record between the two, counted for you, to use as given. Keep each one's competition "
    "(a World Cup final is not one of the Euro's)."
)
