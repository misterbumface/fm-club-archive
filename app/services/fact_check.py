"""The editor: every hard fact in an article, checked against the archive before it goes in the paper (2 Nov 2026).

A report of Chelsea 2-1 Newcastle said "the champions' only league defeat this season came at Manchester City in
November"; Chelsea had won 4-0 there and lost at Rotherham. The year and score checks could not see it: no score was
written. So one more model call lists the article's hard facts (results, records, places, a player's numbers in the game,
ages, a career at a club, past meetings) in fixed fields, and this code, not the model, checks each one in the archive as
it stood on the article's day. A wrong fact goes back to the writer with the truth; a hard fact the archive cannot check
and the notebook does not give goes. Colour ("a low drive", "the crowd rose") is never a claim: the archive cannot know it.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date, timedelta

from flask import current_app

from app.services import dated_stats, world_queries as q

KINDS = ("result", "record", "form", "place", "fixture", "player_game", "goal_kind", "player_season", "player_age", "player_club",
         "meetings", "title_run", "tie", "goal_minute", "goal_order", "half_time", "clean_sheet", "game_day", "other")
GOAL_ORDER = ("opened", "equaliser", "pulled_back", "lead")
GAME_STATS = ("goals", "assists", "shots", "shots_on_target", "passes", "passes_completed", "key_passes", "tackles", "tackles_won",
              "interceptions", "headers_won", "dribbles", "fouls", "yellow_cards", "minutes", "conceded")
TIE_DAYS = 45  # a "through" or "out" is about a tie of these last weeks
OPEN = -1  # a tie not decided yet
WEEKDAY_DAYS = 10  # "on Wednesday" is a game of these days, before or after the article's day
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
LEG_DAYS = 35  # the legs of one tie lie within this of each other (a league-phase meeting months before is not a leg)
RECORD_FIELDS = ("played", "won", "drawn", "lost", "points", "unbeaten_run", "winning_run")

PROMPT = (
    "You are the paper's fact checker. The user message has the notebook the writer worked from and the article. List "
    "every hard fact in the article that the archive of results and statistics could check, each as one claim in fixed "
    "fields. A hard fact is a result, a win, draw or defeat, a team's record or run, a place or points in a table, a "
    "player's numbers in a game (goals, assists, passes, tackles...), an age, a player's games or goals for a club, past "
    "meetings between two clubs, or any other fact with a number, a date or a count (a title count, 'first since 2058'). "
    "Leave football opinions, metaphors, predictions and verdicts alone. Extract checkable facts inside them separately. "
    "When the notebook has the_columnist, the article is his column: 'I', 'me' and 'my' are that man, so write his name "
    "in the claim's player field (23 Nov 2026: the pundits). "
    'Answer with JSON: {"claims": [{"sentence": "...", "kind": "...", ...}]}. "sentence" is the sentence that makes the '
    "claim, copied exactly, character for character. The kinds and their fields (teams and players by the names the article "
    "uses; numbers as numbers). Give only the fields the sentence itself states: a venue only when it says home, away, "
    "'at X' or 'travel to', a day only when it gives one; never fill a field from the notebook or from what you suppose:\n"
    '- "result": a game\'s outcome. team, opponent, outcome ("won", "drawn" or "lost", for team), score ("2-1", team\'s goals '
    'first), venue ("home" or "away", for team), month ("YYYY-MM") or day ("YYYY-MM-DD"), competition, '
    'this_season (true when the article places it this season). "Their only defeat came at X" is a result: team lost away at X.\n'
    '- "record": a team\'s league record this season. team, and any of: played, won, drawn, lost, points, unbeaten_run '
    "(league games without defeat up to now), winning_run (league wins in a row up to now).\n"
    '- "form": a team\'s last league games. team, last (how many games), won, drawn, lost (how many of them).\n'
    '- "fixture": a game still to come. team, opponent, day ("YYYY-MM-DD"), venue ("home" or "away", for team), competition.\n'
    '- "place": a team\'s league place now. team, position, points, league (the league the sentence puts the team in, by '
    'the words it uses), and gap with other_team (points ahead of it, '
    "negative when behind).\n"
    '- "player_game": a player\'s numbers in the game the article reports. player, team, stat (one of '
    + ", ".join(GAME_STATS) + "), value. \"X made Y's goal\" or \"from X's pass\" is X with assists, value 1.\n"
    '- "goal_kind": how a goal in the game the article reports was scored. player, team, shot ("header", "volley", "drive" for '
    'a low hard strike, "shot" for any other strike with the foot), and range when the article tells it ("close" for close '
    'range, a tap-in or from a few yards; "outside" for from outside the box or from distance; "inside" for from inside the '
    'box). "Headed in" is a header.\n'
    '- "player_season": a player\'s numbers this season. player, team, competition ("league" or "all"), appearances, goals, '
    'assists. "His second league goal this season" is goals 2, competition "league".\n'
    '- "player_age": player, team, age.\n'
    '- "player_club": a player\'s whole career at a club, over all his seasons there. player, club, appearances, goals.\n'
    '- "meetings": the last games between two teams. team, opponent, last (how many meetings), won (how many of them team won), '
    "drawn, lost.\n"
    '- "tie": a team through to the next round of a cup or out of it, over one game or two legs. team, outcome ("through" or '
    '"out", for team), opponent and competition when the sentence names them. "The curtain has fallen for X", "X are out", '
    '"X go through", "X reach the last 16" are ties.\n'
    '- "goal_minute": when a goal was scored. team (that scored), opponent, player (the scorer) when named, and minute (a number: '
    '"the 37th minute", "after 37 minutes" are 37) or half ("first" or "second": "before the break", "after the interval"). '
    '"A late goal" without a minute is colour.\n'
    '- "goal_order": where a goal came in the run of the game. team (that scored), opponent, player (the scorer) when named, '
    'and order: "opened" (the first goal of the game: "struck first", "opened the scoring", "took the lead"), "equaliser" '
    '(made it level), "pulled_back" (made it closer while still behind: "pulled one back", "a consolation"), "lead" (put the '
    'team ahead: "restored the lead", "the winner"); or score_after, the score just after the goal ("2-1", team\'s goals first).\n'
    '- "half_time": the score at half-time. team, opponent, and score ("2-1", team\'s goals first) or state ("ahead", "level" '
    'or "behind", for team). "Led at the break through two goals" is state "ahead", and goals 2 when it counts them.\n'
    '- "clean_sheet": team, opponent, kept (true when the sentence says the team or its goalkeeper conceded nothing, false '
    'when it says they did concede).\n'
    '- "game_day": the day of the week of a game, played or to come. team, opponent when named, weekday ("Monday" to '
    '"Sunday"), when ("past" or "future"). "On Wednesday, Napoli went to Cluj" is team Napoli, weekday Wednesday, past.\n'
    '- "title_run": league titles won in a row. team, won_in_a_row (the titles already won one after another up to now; '
    '"on course for a 42nd title in a row" is 41).\n'
    '- "pressure": only a specific unsupported report of a decision, statement or action by a person or group. '
    'For example, the board issued an ultimatum or supporters booed. Set in_notebook to false only after checking '
    'the evidence. Never flag perceived mood, analysis, predictions, metaphors, tactical pressure, a writer calling form ominous, '
    'a result a reprieve or a season a disaster. No demand for proof of opinions.\n'
    '- "calendar": only an unsupported factual milestone (first, last, only, first since). '
    'Skip intentions and predictions. Check dated results and scope.\n'
    'For record, form, place, title_run and player_season add scope. Use "historical" for past seasons, '
    '"subset" for starts, minutes or a limited sample, "other_competition" for cup or continental figures, '
    '"current" for today’s domestic league or complete all-club player totals and "uncertain" if ambiguous. '
    'Resolve references such as "they" and "this competition" using the surrounding article. '
    'Keep team age groups, competition and period exact. Never map last season or one week to player_season. '
    'Never infer dates from weekdays. Report a numerical points gap even when the target is a position.\n'
    '- "other": any other hard fact. in_notebook: true when the notebook gives this fact, false when it does not.\n'
    "List each fact once. When the article has no hard fact, answer {\"claims\": []}."
)


CLUB_KINDS = "1, 2, 3"  # league, cup, continental: the game files a player's international line under his club too (15 Dec 2026)
CLUB_SCOPES = ("league", "cup", "continental")


@dataclass
class Finding:
    sentence: str
    claim: dict
    verdict: str  # "right", "wrong", "unknown" (kept) or "unsupported" (it goes)
    truth: str = ""


# A model label alone cannot turn colour into a factual claim.
REACTION = re.compile(
    r"\b(?:fans|supporters|crowd|entire city|board|directors|owners|players|dressing room|dressing-room|"
    r"manager|coach|chairman|scouts|squad|club)\b[^.!?\n]{0,65}?\b(?:booed|jeered|chanted|protested|"
    r"walked out|demanded|called for|issued|threatened|held a meeting|voted|decided|confirmed|admitted|"
    r"said|told|insisted|refused|gave .{1,30} an ultimatum)\b", re.I)


def attributable(kind, sentence, claim):
    if claim.get("in_notebook") is True or re.search(
            r"\b(?:could|might|would|will|should|may|perhaps|if|expect|predict|seems?|looks?|appears?)\b", sentence, re.I):
        return False
    if kind == "pressure":
        return bool(REACTION.search(sentence))
    return bool(re.search(r"\b(?:first|only|last|unbeaten since|winless since)\b", sentence, re.I)
                and re.search(r"\b(?:win|victory|defeat|loss|draw|won|lost|unbeaten|winless)\b",sentence,re.I)
                and not re.search(r"\b(?:seeking|chasing|searching for|looking for|hoping for)\b", sentence, re.I))


class Checker:
    """The claims of one article, checked in the archive as it stood on ``until``; ``game`` is the fixture it reports."""

    def __init__(self, connection, until: date, game: dict | None = None) -> None:
        from app.services.archive_questions import Archive

        self.archive = Archive(connection, until)
        self.c, self.w, self.until, self.game = connection, self.archive.w, until, game

    def check(self, claim: dict) -> Finding:
        kind = str(claim.get("kind") or "")
        sentence = str(claim.get("sentence") or "").strip()
        if kind in ("pressure", "calendar"):
            if not attributable(kind, sentence, claim):
                return Finding(sentence, claim, "unknown")
            reason = ("Remove the unverified attribution. Keep the writer's own judgement."
                      if kind == "pressure" else "Remove the unverified calendar milestone and give a dated result.")
            return Finding(sentence, claim, "unsupported", reason)
        try:
            verdict, truth = getattr(self, f"_{kind}")(claim) if kind in KINDS else ("unknown", "")
        except (TypeError, ValueError, KeyError):
            verdict, truth = "unknown", ""
        return Finding(sentence, claim, verdict, truth)

    # -- the kinds ---------------------------------------------------------------------------------------------------
    def _result(self, claim):
        team, other = self._team(claim.get("team")), self._team(claim.get("opponent"))
        if not team or not other:
            return "unknown", ""
        games = self.w.rows("select * from fixtures where ((home_uid = :t and away_uid = :o) or (home_uid = :o and away_uid = :t)) "
                            "and home_goals is not null and date <= :d order by date", t=team, o=other, d=str(self.until))
        start = self._season_start(team, other)
        if claim.get("this_season"):
            games = [f for f in games if str(f["date"]) >= start]
        when = str(claim.get("day") or claim.get("month") or "")
        if when:
            games = [f for f in games if str(f["date"]).startswith(when)]
        competition = str(claim.get("competition") or "").lower()
        if competition:
            games = [f for f in games if self._competition_fits(f["competition_uid"], competition)]
        if not games and not (when or claim.get("this_season")):
            return "unknown", ""  # a meeting further back than the archive, or a name it reads otherwise
        fits = [f for f in games if self._game_fits(f, team, claim)]
        if fits:
            return "right", ""
        season = self.w.rows("select * from fixtures where ((home_uid = :t and away_uid = :o) or (home_uid = :o and away_uid = :t)) "
                             "and home_goals is not null and date >= :s and date <= :d order by date",
                             t=team, o=other, s=start, d=str(self.until))
        shown = games or season
        told = "; ".join(self._line(f) for f in shown) or "none"
        return "wrong", (f"the games between {self.w.name(team)} and {self.w.name(other)}"
                         f"{' in that period' if games else ' this season'}: {told}")

    def _season_start(self, team: int, other: int) -> str:
        """The first day of "this season": 1 July for clubs; for national teams, a year back (23 Nov 2026: Spain's Euro
        group games of June were "none this season" in a story of 6 July, and four true results stopped the story)."""
        national = all((self.w.team(x) or {}).get("club_uid") is None and (self.w.team(x) or {}).get("nation_uid") for x in (team, other))
        return str(self.until - timedelta(days=365)) if national else f"{self.w.season}-07-01"

    def _record(self, claim):
        team = self._team(claim.get("team"))
        league = self._league(team) if team else None
        if not league:
            return "unknown", ""
        record = self._league_record(team, league)
        wrong = [f"{field} {claim[field]} (the archive: {record[field]})" for field in RECORD_FIELDS
                 if isinstance(claim.get(field), (int, float)) and int(claim[field]) != record[field]]
        if not wrong:
            return "right", ""
        return "wrong", (f"{self.w.name(team)}'s league record this season: played {record['played']}, won {record['won']}, drawn "
                         f"{record['drawn']}, lost {record['lost']}, {record['points']} points; {record['unbeaten_run']} unbeaten, "
                         f"{record['winning_run']} wins in a row. Wrong: " + ", ".join(wrong))

    def _form(self, claim):
        team = self._team(claim.get("team"))
        league = self._league(team) if team else None
        last = claim.get("last")
        if not league or not isinstance(last, (int, float)) or last < 1:
            return "unknown", ""
        games = self.w.rows("select * from fixtures where competition_uid = :l and (home_uid = :t or away_uid = :t) and home_goals is not null "
                            "and date <= :d order by date desc limit :n", l=league, t=team, d=str(self.until), n=int(last))
        if len(games) < int(last):
            return "unknown", ""
        outcome = {"won": 0, "drawn": 0, "lost": 0}
        for f in games:
            outcome[self._outcome(f, team)] += 1
        wrong = [f"{field} {claim[field]} (the archive: {outcome[field]})" for field in outcome
                 if isinstance(claim.get(field), (int, float)) and int(claim[field]) != outcome[field]]
        if not wrong:
            return "right", ""
        return "wrong", (f"{self.w.name(team)}'s last {int(last)} league games: " + "; ".join(self._line(f) for f in games)
                         + ". Wrong: " + ", ".join(wrong))

    def _fixture(self, claim):
        team, other = self._team(claim.get("team")), self._team(claim.get("opponent"))
        if not team:
            return "unknown", ""
        # still to come: the paper's own day counts until its game is played (26 Feb 2064: "Ponferrada host Manchester United"
        # that evening was called wrong)
        games = self.w.rows("select * from fixtures where (home_uid = :t or away_uid = :t) and (date > :d or (date >= :d and "
                            "home_goals is null)) order by date limit 6", t=team, d=str(self.until))
        if not games:
            return "unknown", ""
        day, venue = str(claim.get("day") or ""), str(claim.get("venue") or "").lower()
        for f in games:
            opponent = f["away_uid"] if f["home_uid"] == team else f["home_uid"]
            if (not other or opponent == other) and (not day or str(f["date"]).startswith(day)) and \
                    (venue not in ("home", "away") or (f["home_uid"] == team) == (venue == "home")):
                return "right", ""
        return "wrong", f"{self.w.name(team)}'s next games: " + "; ".join(
            f"{str(f['date'])[:10]}: {self.w.name(f['home_uid'])} v {self.w.name(f['away_uid'])} ({self.w.comp(f['competition_uid']).get('name') or 'friendly'})"
            for f in games)

    def _place(self, claim):
        team = self._team(claim.get("team"))
        league = self._league(team) if team else None
        if not league:
            return "unknown", ""
        table = self._table(league)
        rows = {r["team_uid"]: r for r in table}
        if team not in rows:
            return "unknown", ""
        mine, wrong = rows[team], []
        if isinstance(claim.get("position"), (int, float)) and int(claim["position"]) != mine["position"]:
            wrong.append(f"place {claim['position']} (the archive: {mine['position']})")
        if isinstance(claim.get("points"), (int, float)) and int(claim["points"]) != mine["points"]:
            wrong.append(f"{claim['points']} points (the archive: {mine['points']})")
        # the league named must be the team's own (26 Feb 2064: "In the English Premier Division, Ponferrada are ninth": the
        # Spanish place and points were right): wrong only when the words name another league; a nickname ("La Liga") passes
        named = str(claim.get("league") or "").strip().lower()
        if named and not self._competition_fits(league, named) and any(
                uid != league and c.get("scope") == "league" and str(c.get("name") or "").lower() in (named, named.removeprefix("the "))
                for uid, c in self.w.competitions.items()):
            wrong.append(f"the {claim['league']} (they play in the {self.w.comp(league).get('name')})")
        other = self._team(claim.get("other_team")) if claim.get("other_team") else None
        if other in rows and isinstance(claim.get("gap"), (int, float)):
            gap = mine["points"] - rows[other]["points"]
            if abs(int(claim["gap"])) != abs(gap):
                wrong.append(f"a gap of {claim['gap']} with {self.w.name(other)} (the archive: {gap:+d})")
        if not wrong:
            return "right", ""
        return "wrong", f"{self.w.name(team)} are {mine['position']} with {mine['points']} points in {len(table)}. Wrong: " + ", ".join(wrong)

    def _player_game(self, claim):
        stat = str(claim.get("stat") or "")
        if not self.game or stat not in GAME_STATS or not isinstance(claim.get("value"), (int, float)):
            return "unknown", ""
        person = self.archive.person(str(claim.get("player") or ""), claim.get("team"))
        if not person:
            return "unknown", ""
        rows = q._rows(self.c, f"select {stat} value from player_games where person_uid = :p and fixture_id = :f", p=person, f=self.game["id"])
        if not rows and stat != "minutes":
            column = "goals_conceded" if stat=="conceded" else stat
            rows = q._rows(self.c, f"select {column} value from match_players where person_uid=:p and fixture_id=:f and played=1",
                           p=person,f=self.game["id"])
        if not rows or rows[0]["value"] is None:
            return "unknown", ""
        real, told = rows[0]["value"], claim["value"]
        if stat == "assists" and told == 1 and real >= 1 or real == told:
            return "right", ""
        name = q._rows(self.c, "select name from people where fm_uid = :p", p=person)[0]["name"]
        return "wrong", f"{name}'s {stat.replace('_', ' ')} in this game: {real}" + (
            " (he made no goal)" if stat == "assists" and not real else "") + self._assisters(stat)

    def _goal_kind(self, claim):
        told = str(claim.get("shot") or "").lower()
        far = str(claim.get("range") or "").lower()
        if not self.game or (told not in ("header", "volley", "drive", "shot") and far not in ("close", "outside", "inside")):
            return "unknown", ""
        person = self.archive.person(str(claim.get("player") or ""), claim.get("team"))
        if not person:
            return "unknown", ""
        goals = q._rows(self.c, "select kind, range, outside_box from match_shots where fixture_id = :f and person_uid = :p and outcome = 'goal'",
                        f=self.game["id"], p=person)
        if far in ("close", "outside", "inside") and goals:
            verdict = self._goal_range(far, goals, person)
            if verdict[0] == "wrong" or told not in ("header", "volley", "drive", "shot"):
                return verdict
        kinds = [r["kind"] for r in goals]
        if not kinds or not all(kinds):
            return "unknown", ""  # a goal the game kept no event for
        # a header and a volley are told apart from any other strike; "drive" and "shot" both fit a strike with the foot
        fits = {"header": ("header",), "volley": ("volley",), "drive": ("drive", "finish"), "shot": ("drive", "finish", "volley")}[told]
        if any(kind in fits for kind in kinds):
            return "right", ""
        name = q._rows(self.c, "select name from people where fm_uid = :p", p=person)[0]["name"]
        return "wrong", f"{name}'s goal{'s' if len(kinds) > 1 else ''} in this game: " + ", ".join(
            {"finish": "a shot with the foot", "drive": "a drive", "header": "a header", "volley": "a volley"}[k] for k in kinds)

    def _goal_range(self, far: str, goals: list, person: int):
        """Close range or outside the box from each goal's event (docs/goal-labels.md); inside the box from either."""
        ranges = ["close" if g["range"] == "close" else "outside" if g["outside_box"] == 1 else "inside" if g["outside_box"] == 0 else None
                  for g in goals]
        fits = {"close": ("close",), "outside": ("outside",), "inside": ("close", "inside")}[far]
        if any(r in fits for r in ranges):
            return "right", ""
        if None in ranges or (far == "close" and "inside" in ranges):  # a goal of unknown range, or inside but not said close
            return "unknown", ""
        name = q._rows(self.c, "select name from people where fm_uid = :p", p=person)[0]["name"]
        return "wrong", f"{name}'s goal{'s' if len(ranges) > 1 else ''} in this game: " + ", ".join(
            {"close": "from close range", "outside": "from outside the box", "inside": "from inside the box"}[r] for r in ranges)

    def _player_season(self, claim):
        person = self.archive.person(str(claim.get("player") or ""), claim.get("team"))
        if not person:
            return "unknown", ""
        rows = [r for r in dated_stats.player_rows(self.c,person,self.until) or [] if r["season_start"]==self.w.season]
        if not rows:
            return "unknown", ""
        def totals(lines):
            return dict(appearances=sum(r["starts"]+r["substitute_appearances"] for r in lines),
                        goals=sum(r["goals"] for r in lines),assists=sum(r["assists"] for r in lines))
        league = totals([r for r in rows if r["kind"]==1])
        every = totals(rows)
        scope = str(claim.get("competition") or "").lower()
        allowed = lambda k: {league[k]} if scope == "league" else {every[k]} if scope == "all" else {league[k], every[k]}  # noqa: E731
        wrong = [f"{claim[k]} {k}" for k in ("appearances", "goals", "assists")
                 if isinstance(claim.get(k), (int, float)) and int(claim[k]) not in allowed(k)]
        if not wrong:
            return "right", ""
        name = q._rows(self.c, "select name from people where fm_uid = :p", p=person)[0]["name"]
        return "wrong", (f"{name} this season up to this article's day: in the league {league['appearances']} games, "
                         f"{league['goals']} goals, {league['assists']} assists; in all {every['appearances']} games, {every['goals']} goals, "
                         f"{every['assists']} assists. Wrong: " + ", ".join(wrong))

    def _player_age(self, claim):
        person = self.archive.person(str(claim.get("player") or ""), claim.get("team"))
        if not person or not isinstance(claim.get("age"), (int, float)):
            return "unknown", ""
        row = q._rows(self.c, "select name, birth_date from people where fm_uid = :p", p=person)[0]
        age = q.age_on(row["birth_date"], self.until) if row["birth_date"] else None
        if age is None or age == int(claim["age"]):
            return ("unknown" if age is None else "right"), ""
        return "wrong", f"{row['name']} is {age}"

    def _player_club(self, claim):
        person = self.archive.person(str(claim.get("player") or ""))
        club = self._team(claim.get("club"))
        if not person or not club:
            return "unknown", ""
        rows = [r for r in dated_stats.player_rows(self.c,person,self.until) or [] if r["team_uid"]==club]
        if not rows:
            return "unknown", ""
        league = next(iter(dated_stats.spells([r for r in rows if r["kind"]==1])),{"games":0,"goals":0})
        every = dated_stats.spells(rows)[0]
        wrong = []
        for field, key in (("appearances", "games"), ("goals", "goals")):
            told = claim.get(field)
            if isinstance(told, (int, float)) and int(told) not in (league[key], every[key]):
                wrong.append(f"{told} {field}")
        if not wrong:
            return "right", ""
        name = q._rows(self.c, "select name from people where fm_uid = :p", p=person)[0]["name"]
        return "wrong", (f"{name} at {self.w.name(club)}: {league['games']} league games and {league['goals']} league goals; "
                         f"{every['games']} games and {every['goals']} goals in all. Wrong: " + ", ".join(wrong))

    def _meetings(self, claim):
        team, other = self._team(claim.get("team")), self._team(claim.get("opponent"))
        last = claim.get("last")
        if not team or not other or not isinstance(last, (int, float)) or last < 1:
            return "unknown", ""
        games = self.w.rows("select * from fixtures where ((home_uid = :t and away_uid = :o) or (home_uid = :o and away_uid = :t)) "
                            "and home_goals is not null and date <= :d order by date desc limit :n", t=team, o=other, d=str(self.until), n=int(last))
        if len(games) < int(last):
            return "unknown", ""
        outcome = {"won": 0, "drawn": 0, "lost": 0}
        for f in games:
            outcome[self._outcome(f, team)] += 1
        wrong = [f"{field} {claim[field]} (the archive: {outcome[field]})" for field in outcome
                 if isinstance(claim.get(field), (int, float)) and int(claim[field]) != outcome[field]]
        if not wrong:
            return "right", ""
        return "wrong", (f"the last {int(last)} games between {self.w.name(team)} and {self.w.name(other)}: "
                         + "; ".join(self._line(f) for f in games) + ". Wrong: " + ", ".join(wrong))

    def _tie(self, claim):
        """Through or out of a cup tie, from its legs (25 Feb 2064: Napoli sent out on 3-2 on aggregate in their favour)."""
        team, other = self._team(claim.get("team")), self._team(claim.get("opponent"))
        told = str(claim.get("outcome") or "").lower()
        if not team or told not in ("through", "out"):
            return "unknown", ""
        cups = ",".join(str(u) for u, c in self.w.competitions.items() if c.get("scope") in ("cup", "continental")) or "0"
        games = self.w.rows(f"select * from fixtures where (home_uid = :t or away_uid = :t) and competition_uid in ({cups}) "
                            f"and home_goals is not null and date <= :d and date >= :s order by date desc, id desc",
                            t=team, d=str(self.until), s=str(self.until - timedelta(days=TIE_DAYS)))
        if other:
            games = [f for f in games if other in (f["home_uid"], f["away_uid"])]
        competition = str(claim.get("competition") or "").lower()
        if competition:
            games = [f for f in games if self._competition_fits(f["competition_uid"], competition)]
        for f in games:
            winner = self._tie_winner(f)
            if winner is None:
                continue  # a league-phase or group game
            if winner == OPEN:
                return "unknown", ""  # the latest tie is not decided yet: an older one is not what the sentence means
            if (winner == team) == (told == "through"):
                return "right", ""
            rival = f["away_uid"] if f["home_uid"] == team else f["home_uid"]
            return "wrong", (f"{self.w.name(winner)} went through against {self.w.name(rival if winner == team else team)}: "
                             + "; ".join(self._line(g) for g in self._legs(f)))
        return "unknown", ""

    def _goal_minute(self, claim):
        """A goal's minute or half (25 Feb 2064: Cluj's goal, scored after 37 minutes, put "in the second half")."""
        team, other = self._team(claim.get("team")), self._team(claim.get("opponent"))
        minute, half = claim.get("minute"), str(claim.get("half") or "").lower()
        if not team or not (isinstance(minute, (int, float)) or half in ("first", "second")):
            return "unknown", ""
        f = self._recent_game(team, other)
        if f is None:
            return "unknown", ""
        side = 0 if f["home_uid"] == team else 1
        goals = q._rows(self.c, "select g.minute, g.added_time, g.side, g.scorer_uid, p.name from goals g left join people p on "
                                "p.fm_uid = g.scorer_uid where g.fixture_id = :f and g.kind in (0, 1, 2) order by g.minute, g.seq", f=f["id"])
        person = self.archive.person(str(claim["player"]), claim.get("team")) if claim.get("player") else None
        mine = [g for g in goals if g["side"] == side and (person is None or g["scorer_uid"] == person)]
        if not goals or claim.get("player") and person is None:
            return "unknown", ""

        def fits(g) -> bool:
            at = g["minute"] + (g["added_time"] or 0)
            if isinstance(minute, (int, float)) and not (abs(g["minute"] - minute) <= 1 or abs(at - minute) <= 1):
                return False
            return half not in ("first", "second") or (g["minute"] <= 45) == (half == "first")

        if any(fits(g) for g in mine):
            return "right", ""
        return "wrong", f"the goals of {self._line(f)}: " + ", ".join(
            f"{g['name'] or 'unknown'} {g['minute']}{'+' + str(g['added_time']) if g['added_time'] else ''}' "
            f"({self.w.name(f['home_uid'] if g['side'] == 0 else f['away_uid'])})" for g in goals)

    def _run_of_goals(self, claim):
        """The game a sentence tells and its goals in order, each with the score before and after it for the claim's team
        (19 Nov 2026: "Ponferrada pulled one back through Juan José", who had opened the scoring; "led at the break
        through Valera's first two", whose second came after it). None when the archive lacks a goal of the score."""
        team, other = self._team(claim.get("team")), self._team(claim.get("opponent"))
        if not team:
            return None
        f = self._recent_game(team, other)
        if f is None or f["home_goals"] is None:
            return None
        goals = q._rows(self.c, "select g.minute, g.added_time, g.side, g.scorer_uid, p.name from goals g left join people p on "
                                "p.fm_uid = g.scorer_uid where g.fixture_id = :f and g.kind in (0, 1, 2) "
                                "order by g.minute, coalesce(g.added_time, 0), g.seq", f=f["id"])
        if len(goals) != sum(self._goals(f, team)):
            return None
        side, mine, theirs, run = (0 if f["home_uid"] == team else 1), 0, 0, []
        for g in goals:
            before = (mine, theirs)
            mine, theirs = (mine + 1, theirs) if g["side"] == side else (mine, theirs + 1)
            run.append({**g, "ours": g["side"] == side, "before": before, "after": (mine, theirs)})
        return team, f, run

    def _goal_list(self, team: int, f: dict, run: list) -> str:
        return f"the goals of {self._line(f)}, in order: " + ", ".join(
            f"{g['name'] or 'unknown'} {g['minute']}{'+' + str(g['added_time']) if g['added_time'] else ''}' "
            f"({self.w.name(f['home_uid'] if g['side'] == 0 else f['away_uid'])}, "
            f"{self.w.name(team)} {g['after'][0]}-{g['after'][1]})" for g in run)

    def _goal_order(self, claim):
        order, score = str(claim.get("order") or "").lower(), str(claim.get("score_after") or "").replace(" ", "")
        # Increasing an existing lead is different from taking the lead.
        words = str(claim.get("sentence") or "")
        if order == "lead" and re.search(r"\b(?:doubled|extended|increased) (?:their|the|his side.s) (?:lead|advantage)\b",words,re.I):
            order = "doubled" if "doubled" in words.lower() else "extended"
        if order == "lead" and re.search(r"\b(?:added|scored|grabbed) (?:a|the|their) third\b",words,re.I):
            order = "third"
        if order not in (*GOAL_ORDER,"doubled","extended","third") and not re.fullmatch(r"\d+-\d+", score):
            return "unknown", ""
        game = self._run_of_goals(claim)
        if game is None:
            return "unknown", ""
        team, f, run = game
        person = self.archive.person(str(claim["player"]), claim.get("team")) if claim.get("player") else None
        if claim.get("player") and person is None:
            return "unknown", ""

        def fits(i: int, g: dict) -> bool:
            (m0, t0), (m1, t1) = g["before"], g["after"]
            if score and f"{m1}-{t1}" != score:
                return False
            return {"opened": i == 0, "equaliser": m1 == t1, "pulled_back": m0 < t0 and m1 < t1,
                    "lead": m0 <= t0 and m1 > t1, "extended": m0 > t0,
                    "doubled": m0 - t0 == 1, "third": m1 == 3}.get(order, True)

        if any(g["ours"] and (person is None or g["scorer_uid"] == person) and fits(i, g) for i, g in enumerate(run)):
            return "right", ""
        return "wrong", self._goal_list(team, f, run)

    def _half_time(self, claim):
        score, state = str(claim.get("score") or "").replace(" ", ""), str(claim.get("state") or "").lower()
        told_goals = claim.get("goals")
        if not re.fullmatch(r"\d+-\d+", score) and state not in ("ahead", "level", "behind") and not isinstance(told_goals, int):
            return "unknown", ""
        game = self._run_of_goals(claim)
        if game is None:
            return "unknown", ""
        team, f, run = game
        first = [g for g in run if g["minute"] <= 45]
        mine, theirs = first[-1]["after"] if first else (0, 0)
        real_state = "ahead" if mine > theirs else "level" if mine == theirs else "behind"
        if (not score or score == f"{mine}-{theirs}") and (state not in ("ahead", "level", "behind") or state == real_state) \
                and (not isinstance(told_goals, int) or told_goals == mine):
            return "right", ""
        return "wrong", f"half-time: {self.w.name(team)} {mine}-{theirs}; " + self._goal_list(team, f, run)

    def _clean_sheet(self, claim):
        team, other = self._team(claim.get("team")), self._team(claim.get("opponent"))
        if not team or not isinstance(claim.get("kept"), bool):
            return "unknown", ""
        f = self._recent_game(team, other)
        if f is None or f["home_goals"] is None:
            return "unknown", ""
        conceded = self._goals(f, team)[1]
        if (conceded == 0) == claim["kept"]:
            return "right", ""
        return "wrong", f"{self.w.name(team)} conceded {conceded} in {self._line(f)}"

    def _recent_game(self, team: int, other: int | None) -> dict | None:
        """The game a sentence tells: the article's own game when the team played in it, else the team's last game against
        the opponent in these weeks."""
        if self.game and not other:
            rows = self.w.rows("select * from fixtures where id = :f and (home_uid = :t or away_uid = :t)", f=self.game["id"], t=team)
            return rows[0] if rows else None
        if not other:
            return None
        rows = self.w.rows("select * from fixtures where ((home_uid = :t and away_uid = :o) or (home_uid = :o and away_uid = :t)) "
                           "and home_goals is not null and date <= :d and date >= :s order by date desc limit 1",
                           t=team, o=other, d=str(self.until), s=str(self.until - timedelta(days=TIE_DAYS)))
        return rows[0] if rows else None

    def _game_day(self, claim):
        """The weekday of a game of these days, played or to come (25 Feb 2064: Milan's Wednesday second leg put on a Thursday)."""
        team, other = self._team(claim.get("team")), self._team(claim.get("opponent"))
        told = str(claim.get("weekday") or "").strip().capitalize()
        when = str(claim.get("when") or "").lower()
        if not team or told not in WEEKDAYS or when not in ("past", "future"):
            return "unknown", ""
        if when == "past":
            games = self.w.rows("select * from fixtures where (home_uid = :t or away_uid = :t) and home_goals is not null and date <= :d "
                                "and date >= :s order by date desc", t=team, d=str(self.until), s=str(self.until - timedelta(days=WEEKDAY_DAYS)))
        else:
            games = self.w.rows("select * from fixtures where (home_uid = :t or away_uid = :t) and (date > :d or (date >= :d and "
                                "home_goals is null)) and date <= :e order by date",
                                t=team, d=str(self.until), e=str(self.until + timedelta(days=WEEKDAY_DAYS)))
        if other:
            games = [f for f in games if other in (f["home_uid"], f["away_uid"])][:1]
        if not games:
            return "unknown", ""
        if any(date.fromisoformat(str(f["date"])[:10]).strftime("%A") == told for f in games):
            return "right", ""  # without an opponent, any game of these days on that weekday
        return "wrong", f"{self.w.name(team)}'s games of these days: " + "; ".join(
            f"{date.fromisoformat(str(f['date'])[:10]):%A %-d %B}: {self.w.name(f['home_uid'])} v {self.w.name(f['away_uid'])}" for f in games)

    def _legs(self, f: dict) -> list[dict]:
        """The legs of the tie a cup game belongs to: the same two teams in the same competition within LEG_DAYS."""
        rows = self.w.rows("select * from fixtures where competition_uid = :c and ((home_uid = :h and away_uid = :a) or "
                           "(home_uid = :a and away_uid = :h)) and date <= :d order by date", c=f["competition_uid"], h=f["home_uid"],
                           a=f["away_uid"], d=str(self.until))
        day = date.fromisoformat(str(f["date"])[:10])
        return [g for g in rows if abs((date.fromisoformat(str(g["date"])[:10]) - day).days) <= LEG_DAYS]

    def _tie_winner(self, f: dict) -> int | None:
        """Who went through a knockout tie with this game in it; OPEN while it is not decided; None for a league-phase game."""
        from app.services.story_leads_now import _tie

        if self.w.comp(f["competition_uid"]).get("scope") == "continental":
            told = _tie(self.w, f)  # the big cups' knockout rounds; a league-phase game has no tie
            if not told:
                return None
            if " go through" not in told.get("the_tie", ""):
                return OPEN
        (tie,) = q.ties(self._legs(f))
        return tie["winner"] if tie["played"] and tie["winner"] else OPEN

    def _title_run(self, claim):
        team = self._team(claim.get("team"))
        told = claim.get("won_in_a_row")
        league = self._league(team) if team else None
        if not league or not isinstance(told, (int, float)):
            return "unknown", ""
        winners = q._rows(self.c, "select year, team_uid from edition_places where competition_uid = :c and place = 1 and year <= :y "
                                  "order by year desc", c=league, y=self.until.year)
        run = 0
        for row in winners:
            if row["team_uid"] != team:
                break
            run += 1
        if not winners or run == int(told):
            return ("right" if winners else "unknown"), ""
        return "wrong", f"{self.w.name(team)} have won {run} league title{'s' if run != 1 else ''} in a row (the archive's champions, latest first)"

    def _other(self, claim):
        return ("unsupported", "") if claim.get("in_notebook") is False else ("unknown", "")

    # -- helpers -----------------------------------------------------------------------------------------------------
    def _team(self, name) -> int | None:
        return self.archive.team(str(name)) if name and str(name).strip() else None

    def _league(self, team: int) -> int | None:
        leagues = ",".join(str(u) for u, c in self.w.competitions.items() if c.get("scope") == "league") or "0"
        rows = self.w.rows(f"select competition_uid, count(*) n from fixtures where (home_uid = :t or away_uid = :t) and home_goals is not null "
                           f"and competition_uid in ({leagues}) and date >= :s and date <= :d group by 1 order by n desc limit 1",
                           t=team, s=f"{self.w.season}-07-01", d=str(self.until))
        return rows[0]["competition_uid"] if rows else None

    def _table(self, league: int) -> list[dict]:
        from app.services.story_leads_now import _window

        start, _ = _window(self.w, league)
        return q.league_table(self.c, league, start, str(self.until))

    def _league_record(self, team: int, league: int) -> dict:
        from app.services.story_leads_now import _window

        start, _ = _window(self.w, league)
        games = self.w.rows("select * from fixtures where competition_uid = :l and (home_uid = :t or away_uid = :t) and home_goals is not null "
                            "and date >= :s and date <= :d order by date", l=league, t=team, s=start, d=str(self.until))
        results = [self._outcome(f, team) for f in games]
        unbeaten = winning = 0
        for r in reversed(results):
            if r == "lost":
                break
            unbeaten += 1
        for r in reversed(results):
            if r != "won":
                break
            winning += 1
        won, drawn, lost = (results.count(x) for x in ("won", "drawn", "lost"))
        return {"played": len(results), "won": won, "drawn": drawn, "lost": lost, "points": 3 * won + drawn,
                "unbeaten_run": unbeaten, "winning_run": winning}

    def _competition_fits(self, uid: int, words: str) -> bool:
        comp = self.w.comp(uid)
        name = str(comp.get("name") or "").lower()
        if "league" in words and comp.get("scope") == "league" and "champions" not in words and "europa" not in words:
            return True
        return words in name or name in words

    def _game_fits(self, f: dict, team: int, claim: dict) -> bool:
        outcome = str(claim.get("outcome") or "").lower()
        outcome = {"draw": "drawn", "drew": "drawn", "win": "won", "loss": "lost", "defeat": "lost"}.get(outcome, outcome)
        mine, theirs = self._goals(f, team)
        # a game level after extra time and won on penalties is a draw on the pitch too (23 Nov 2026: "one goal each after
        # two hours" was cut as wrong from Uruguay 1-1 Brazil, 3-1 on penalties)
        if outcome and outcome != self._outcome(f, team) and not (outcome == "drawn" and mine == theirs):
            return False
        venue = str(claim.get("venue") or "").lower()
        if venue in ("home", "away") and (f["home_uid"] == team) != (venue == "home"):
            return False
        score = re.findall(r"\d+", str(claim.get("score") or ""))
        if len(score) == 2:
            mine, theirs = self._goals(f, team)
            if sorted(map(int, score)) != sorted((mine, theirs)) or (outcome and (int(score[0]), int(score[1])) != (mine, theirs)
                                                                      and (int(score[1]), int(score[0])) != (mine, theirs)):
                return False
        return True

    @staticmethod
    def _goals(f: dict, team: int) -> tuple[int, int]:
        extra = f["home_goals_after_extra_time"] is not None
        home, away = (f["home_goals_after_extra_time"], f["away_goals_after_extra_time"]) if extra else (f["home_goals"], f["away_goals"])
        return (home, away) if f["home_uid"] == team else (away, home)

    def _outcome(self, f: dict, team: int) -> str:
        mine, theirs = self._goals(f, team)
        if mine == theirs and f["home_penalties"] is not None and f["home_penalties"] != f["away_penalties"]:
            won = (f["home_penalties"] > f["away_penalties"]) == (f["home_uid"] == team)
            return "won" if won else "lost"
        return "won" if mine > theirs else "drawn" if mine == theirs else "lost"

    def _line(self, f: dict) -> str:
        from app.services.story_leads_now import _result_line

        return f"{_result_line(self.w, f)} ({self.w.comp(f['competition_uid']).get('name') or 'friendly'})"

    def _assisters(self, stat: str) -> str:
        if stat != "assists" or not self.game:
            return ""
        rows = q._rows(self.c, "select p.name, g.assists from player_games g join people p on p.fm_uid = g.person_uid "
                               "where g.fixture_id = :f and g.assists > 0", f=self.game["id"])
        return ("; the assists in this game: " + ", ".join(f"{r['name']} {r['assists']}" for r in rows)) if rows else ""


# 5 Dec 2026: the checker (gpt-6-luna, thinking low) ran out of its 5,000 tokens on a 1,100-word round-up and answered
# nothing, so long matchday pieces went out unchecked (28 Nov, 4 Dec). It gets more room, and a piece it still cannot
# answer for is checked in halves, by paragraphs.
CLAIM_TOKENS = 16_000
HALVES_FROM = 300  # words: a shorter piece that fails is not split


def claims(model: str, key: str, article_text: str, notebook: dict, halves: bool = True) -> list[dict]:
    """The article's hard facts in fixed fields, from the model."""
    from app.services.story_writer import StoryError, request_json

    try:
        answer = request_json(model, key, [{"role": "system", "content": PROMPT}, {"role": "user", "content": json.dumps(
            {"notebook": notebook, "article": article_text}, ensure_ascii=False, default=str)}], temperature=0.0,
            max_tokens=CLAIM_TOKENS)
    except StoryError as exc:  # the checker could not answer
        paragraphs = [x for x in article_text.split("\n\n") if x.strip()]
        if halves and len(article_text.split()) >= HALVES_FROM and len(paragraphs) > 1:
            current_app.logger.warning("fact check failed (%s): checking the piece in two halves", exc)
            middle = len(paragraphs) // 2
            return [c for part in ("\n\n".join(paragraphs[:middle]), "\n\n".join(paragraphs[middle:]))
                    for c in claims(model, key, part, notebook, halves=False)]
        current_app.logger.warning("fact check failed: %s", exc)  # the article keeps the checks it had before
        return []
    found = answer.get("claims") if isinstance(answer, dict) else None
    return [c for c in found if isinstance(c, dict) and c.get("sentence")] if isinstance(found, list) else []


def problems(findings: list[Finding]) -> list[Finding]:
    """The wrong and the unsupported, each sentence and truth once (a model lists some claims twice)."""
    seen, found = set(), []
    for f in findings:
        if f.verdict in ("wrong", "unsupported") and (f.sentence, f.truth) not in seen:
            seen.add((f.sentence, f.truth))
            found.append(f)
    return found


def fix_note(findings: list[Finding]) -> str:
    """What the writer is told: each sentence, and the truth or that it goes."""
    lines = []
    for f in findings:
        if f.claim.get("kind") == "fourth_wall":
            lines.append(f'"{f.sentence}": {f.truth}')
        elif f.verdict == "unsupported" and f.truth:
            lines.append(f'"{f.sentence}" lacks support. {f.truth}')
        elif f.verdict == "wrong":
            lines.append(f'"{f.sentence}" is wrong. The facts: {f.truth}. Correct it with these facts, or cut the claim.')
        else:
            lines.append(f'"{f.sentence}": this is not one of the facts you have. Cut it without a word about it; keep the rest of the paragraph.')
    return ("The paper's fact checker went through your article. Preserve the writer’s opinions, voice and predictions. Correct only the disputed facts in these sentences and leave the "
            "rest as it is:\n" + "\n".join(lines))


def cut(article: dict, findings: list[Finding]) -> dict:
    """The article without the sentences that are still wrong after the writer's fix: the standfirst and body lose them."""
    article = dict(article)
    for f in findings:
        for part in ("standfirst", "body"):
            if f.sentence and f.sentence in article.get(part, ""):
                article[part] = article[part].replace(f.sentence, "")
    for part in ("standfirst", "body"):
        paragraphs = [re.sub(r"[ \t]{2,}", " ", p).strip() for p in article.get(part, "").split("\n")]
        article[part] = re.sub(r"\n{3,}", "\n\n", "\n".join(paragraphs)).strip()
    return article
