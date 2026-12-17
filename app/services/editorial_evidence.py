"""Dated results and editorial checks shared by every paper and rewrite."""

import calendar
import re
from datetime import date, timedelta

from app.services import world_queries as q
from app.services.fact_check import Finding

GUIDANCE = """
Verify form from dated results, including wins. A list of defeats and draws cannot establish a first win.
Use calendar firsts only with explicit evidence covering the period, competition and venue. Never infer a drought
from missing games. Keep the date of the game separate from publication. Past headlines are leads only.
Give a football verdict in your own voice. Predictions, opinions and metaphors are welcome. Check the facts
behind them. Only attribute actions, private decisions or reactions to other people when the evidence supports it.
"""


def recent_results(connection, sides, until):
    """Last five completed fixtures plus every recorded result in the current calendar month."""
    records = []
    for uid in sides:
        games = q._rows(
            connection,
            """
            select f.date, h.name as home, a.name as away, coalesce(f.home_goals_after_extra_time, f.home_goals) as home_goals,
                   coalesce(f.away_goals_after_extra_time, f.away_goals) as away_goals,
                   f.home_goals_after_extra_time as extra,
                   f.home_penalties, f.away_penalties, c.name as competition, c.scope,
                   case when f.home_uid = :team then 'home' else 'away' end as venue
            from fixtures f join teams h on h.fm_uid=f.home_uid join teams a on a.fm_uid=f.away_uid
            left join competitions c on c.fm_uid=f.competition_uid
            where (f.home_uid=:team or f.away_uid=:team) and f.date<=:until
              and (f.date>=:start or (f.home_goals is not null and f.away_goals is not null))
            order by f.date desc, f.id desc limit 36
        """,
            team=uid,
            until=until.isoformat(),
            start=until.replace(day=1).isoformat(),
        )
        start = until.replace(day=1).isoformat()
        # Require a prior result and no unresolved fixtures before trusting a monthly count.
        covered = (
            games
            and str(games[-1]["date"]) < start
            and all(g["home_goals"] is not None and g["away_goals"] is not None for g in games)
        )
        count = 0
        for g in games:
            if g["home_goals"] is None or g["away_goals"] is None:
                continue
            if count >= 5 and str(g["date"]) < start:
                break
            home, away = g["home_goals"], g["away_goals"]
            margin = (home - away) * (1 if g["venue"] == "home" else -1)
            row = dict(
                day=str(g["date"]),
                team=g[g["venue"]],
                venue=g["venue"],
                result=f"{g['home']} {home}-{away} {g['away']}",
                competition=g["competition"],
                scope=g["scope"],
                outcome="win" if margin > 0 else "loss" if margin < 0 else "draw",
            )
            if count == 0 and covered and str(g["date"]) == until.isoformat():
                row["recorded_results_since"] = start
            count += 1
            if g["extra"] is not None:
                row["after_extra_time"] = True
            if g["home_penalties"] is not None:
                row["shootout_home_first"] = f"{g['home_penalties']}-{g['away_penalties']}"
            records.append(row)
    return records


MONTH = re.compile(
    r"\b(first|only)\s+(?:(home|away)\s+)?(?:(league|cup)\s+)?"
    r"(win|victory|defeat|loss|draw)\s+(?:(?:of|in)\s+)?("
    + "|".join(calendar.month_name[1:])
    + r"|this month)\b(?:\s+(\d{4}))?",
    re.I,
)
NUMBERS = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty".split()
RANKS = "first second third fourth fifth sixth seventh eighth ninth tenth".split()
GAP = re.compile(r"\b(?:the )?gap to (\w+) (?:is|was|stands at) (?:already |now |just )?(\w+) points?\b", re.I)


def gap_check(sentence, facts):
    # For an unnamed starting rank require the number to be impossible from every higher side.
    table = {}
    for line in facts.get("table_top") or []:
        m = re.match(r"(\d+)\. (.+?): (\d+) points?\b", str(line))
        if m:
            table[int(m[1])] = (m[2], int(m[3]))
    for rank, count in GAP.findall(sentence.lower()):
        if rank not in RANKS or not (count.isdecimal() or count in NUMBERS):
            continue
        target = RANKS.index(rank) + 1
        if target < 2 or not all(i in table for i in range(1, target + 1)):
            continue
        points = int(count) if count.isdecimal() else NUMBERS.index(count)
        gaps = {table[i][1] - table[target][1] for i in range(1, target)}
        if points not in gaps:
            truth = ", ".join(f"{table[i][0]} {table[i][1]}" for i in range(1, target + 1))
            yield Finding(
                sentence,
                {"kind": "place"},
                "wrong",
                f"Points in order: {truth}. No higher side is {points} points clear of {rank}.",
            )


DROUGHT = re.compile(
    r"\b(?:ha(?:s|ve)(?:n['’]t| not) (?:yet )?won(?: a (?:game|match))?|"
    r"(?:is|are|remain|remains) (?:still )?winless|(?:has|have) (?:yet to win|no wins?))"
    r"(?: (at home|away))?(?: in the (league|cup))? (?:in |during |so far in )?("
    + "|".join(calendar.month_name[1:])
    + r"|this month)\b(?: (\d{4}))?",
    re.I,
)


def drought_check(sentence, day, games):
    """Require a concrete counterexample for the identified side and time window."""
    if not day:
        return
    when = date.fromisoformat(day)
    sides = {g["team"] for g in games}
    for match in DROUGHT.finditer(sentence):
        prefix = sentence[: match.start()].strip()
        names = {name for name in sides if re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", prefix, re.I)}
        if not names and len(sides) == 1 and prefix.lower() in ("they", "the team", "the club", ""):
            names = sides
        if len(names) != 1 or re.search(r"\b(?:if|unless|imagine|before|until)\b", prefix, re.I):
            continue
        team = next(iter(names))
        venue, scope, month, year = (v.lower() if v else None for v in match.groups())
        number = when.month if month == "this month" else list(calendar.month_name).index(month.title())
        period = f"{year or when.year}-{number:02}"
        for g in games:
            if (
                g["team"] == team
                and g["outcome"] == "win"
                and g["day"].startswith(period)
                and g["day"] <= day
                and (not scope or scope == g["scope"])
                and (not venue or venue.endswith(g["venue"]))
            ):
                yield Finding(
                    sentence,
                    {"kind": "calendar"},
                    "wrong",
                    f"{team} won on {g['day']} ({g['result']}, {g['competition']})",
                )
                break


def review(text, notebook):
    story = notebook.get("story", {})
    facts = story.get("facts") or {}
    games = notebook.get("recent_results", [])
    day = story.get("date", "")
    for sentence in re.split(r"(?<=[.!?])\s+|\n+", text):
        sentence = sentence.strip()
        yield from drought_check(sentence, day, games)
        for match in MONTH.finditer(sentence):
            if re.search(
                r"\b(?:not|wasn't|wasn’t|isn't|isn’t|seeking|chasing|searching for|looking for|hoping for) (?:their |its |a |the )?$",
                sentence[: match.start()],
                re.I,
            ):
                continue
            yield from calendar_check(sentence, match, day, games)
        if GAP.search(sentence) and not re.search(r"\b(?:if|would|could|might|should)\b", sentence, re.I):
            yield from gap_check(sentence, facts)


_NON_DOMESTIC = re.compile(
    r"\b(?:Champions League|Europa League|Conference League|UEFA|Copa Libertadores|"
    r"league phase|European (?:campaign|record|form)|in Europe|cup|continental)\b", re.I
)


def scope_mismatch(claim, notebook):
    """The automated table/record lookup only knows today's domestic league.
    A mismatched denominator is not grounds to correct or delete a sentence.
    """
    kind = claim.get("kind")
    if kind not in {"place", "record", "form", "title_run", "player_season"}:
        return False
    sentence = claim.get("sentence") or ""
    if claim.get("scope") in ("historical", "subset", "other_competition", "uncertain"):
        return True
    story = (notebook or {}).get("story") or {}
    facts = story.get("facts") or {}
    if story.get("kind") == "anniversary" and not re.search(r"\b(?:now|currently|this season)\b", sentence, re.I):
        return True
    if kind == "player_season":
        return bool(re.search(
            r"\b(?:starts?|started|in (?:the|that|this) (?:role|position)|"
            r"recorded (?:games|matches|minutes)|in which .{0,30}(?:counted|recorded))\b", sentence, re.I
        ) or _NON_DOMESTIC.search(str(claim.get("competition") or "")))
    if any(_NON_DOMESTIC.search(str(v)) for v in (sentence, claim.get("league"), claim.get("competition"))):
        return True
    # In a European preview an unqualified “third with 13 points” is ambiguous.
    if _NON_DOMESTIC.search(str(facts.get("competition") or "")):
        domestic = [str(facts.get(f"{side}_in_their_own_league") or "").partition(":")[0]
                    for side in ("home", "away")]
        return not any(name and name.casefold() in sentence.casefold() for name in domestic) and not re.search(
            r"\b(?:domestic|domestically|domestic league)\b", sentence, re.I
        )
    return False


def model_checks(checker, claims, text, notebook=None):
    """Use the same evidence standard for publication, corrections and retrospective review."""
    sentences = set(re.split(r"(?<=[.!?])\s+|\n+", text)) | set(text.splitlines())
    for claim in claims:
        sentence = claim.get("sentence")
        if not isinstance(sentence, str):
            continue
        kind = claim.get("kind")
        if scope_mismatch(claim, notebook):
            yield Finding(sentence, claim, "unknown", "Needs matching competition, period or sample.")
            continue
        if kind in ("pressure", "calendar") and sentence not in sentences:
            continue
        if kind == "calendar" and (MONTH.search(sentence) or DROUGHT.search(sentence)):
            continue  # the dated fixture check owns these
        if kind == "player_season" and re.search(
            r"\b(?:last season|previous season|this cycle|this week)\b", sentence, re.I
        ):
            continue
        if kind in ("record", "place", "player_season") and re.search(
            r"\b(?:last season|a year ago|previous season|on that measure|expected points|xG table)\b", sentence, re.I
        ):
            continue
        if kind == "place":
            # Never let the model manufacture a points total or rank from a comparison.
            claim = dict(claim)
            for field in ("position", "points"):
                v = claim.get(field)
                if isinstance(v, int) and not re.search(r"(?<!\d)" + str(v) + r"(?!\d)", sentence):
                    words = RANKS if field == "position" else NUMBERS
                    index = v - 1 if field == "position" else v
                    if not (0 <= index < len(words) and re.search(r"\b" + words[index] + r"\b", sentence, re.I)):
                        claim.pop(field)
        yield checker.check(claim)


def calendar_check(sentence, match, day, games):
    _, venue, scope, result, month, year = (s.lower() if s else None for s in match.groups())
    outcome = {"victory": "win", "defeat": "loss"}.get(result, result)
    claim = {"kind": "calendar"}
    if day:
        when = date.fromisoformat(day)
        period = f"{year or when.year}-{when.month if month == 'this month' else list(calendar.month_name).index(month.title()):02}"
        candidates = [
            g
            for g in games
            if g["day"].startswith(period)
            and g["outcome"] == outcome
            and (not venue or g["venue"] == venue)
            and (not scope or g["scope"] == scope)
        ]
        named = {g["team"] for g in candidates if g["team"].casefold() in sentence.casefold()}
        teams = named or {g["team"] for g in candidates if g["day"] == day}
        if len(teams) == 1:
            team = next(iter(teams))
            rows = sorted((g for g in candidates if g["team"] == team), key=lambda g: g["day"], reverse=True)
            if len(rows) == 1 and rows[0]["day"] == day and rows[0].get("recorded_results_since") == period + "-01":
                return
            if len(rows) > 1 and rows[0]["day"] == day and rows[-1]["day"] < day:
                prior = rows[-1]
                yield Finding(
                    sentence,
                    claim,
                    "wrong",
                    f"{team} already had a {outcome} on {prior['day']} ({prior['result']}, {prior['competition']})",
                )
                return
    yield Finding(
        sentence,
        claim,
        "unsupported",
        "Selected results alone do not prove a calendar first or an only result. Give the dated result instead.",
    )


def topical(lead, refs):
    """Match coverage needs the fixture, the pairing or a named player. A club tag alone is too broad."""
    shared = set(lead.refs).intersection(refs or ())
    if any(r.startswith(("person:", "match:")) for r in shared):
        return True
    matches = [r for r in lead.refs if r.startswith("match:")]
    if matches:
        for ref in matches:
            pair = {f"club:{uid}" for uid in ref.split(":")[2:4]}
            if len(pair) == 2 and pair <= shared:
                return True
        return False
    return any(r.startswith("club:") for r in shared)


def fixture_ref(lead):
    """Single-game pieces can be keyed by a player or club before their fixture."""
    if "preview" in lead.kind or lead.kind.endswith("_round"):
        return None
    matches = {r for r in lead.refs if r.startswith("match:")}
    return next(iter(matches)) if len(matches) == 1 else None


def as_of(lead, published):
    ref = fixture_ref(lead)
    if ref:
        try:
            return min(published, date.fromisoformat(ref.split(":")[1]))
        except ValueError:
            pass
    return published


def match_facts(connection, lead, day):
    """Rebuild volatile fields even for a rewrite whose stored lead used the edition's table."""
    from app.services.story_leads import _World
    from app.services import story_leads_now as now

    facts = dict(lead.facts or {})
    ref = fixture_ref(lead)
    if not ref:
        return facts
    if day < (q.game_date(connection) or day):
        # This annotation describes the whole cycle and can include a later defeat.
        facts.pop("in_crisis", None)
    _, played, home, away = ref.split(":")[:4]
    fixture = q._one(
        connection,
        "select competition_uid from fixtures where date=:d and home_uid=:h and away_uid=:a",
        d=played,
        h=int(home),
        a=int(away),
    )
    if not fixture or played > str(day):
        return facts
    uid = fixture["competition_uid"]
    w = _World(connection, day, day)
    sides = (("home", int(home)), ("away", int(away)))
    for side, _ in sides:
        for field in ("place_before_matchday", "place_now", "league_season", "in_their_own_league"):
            facts.pop(f"{side}_{field}", None)
    scope = w.comp(uid).get("scope")
    if scope == "league":
        table, places, _ = now._table(w, uid)
    elif scope == "continental":
        table, places, _ = now._phase_table(w, uid, {})
        facts.update(now._own_league_facts(w, uid, sides))
    else:
        return facts
    prior_day = date.fromisoformat(played) - timedelta(days=1)
    prior = _World(connection, prior_day, prior_day)
    old, ranks = [], {}
    if prior.season == w.season:
        old, ranks, _ = now._table(prior, uid) if scope == "league" else now._phase_table(prior, uid, {})
    for side, team in sides:
        if team in places and team in ranks and old[ranks[team]-1]["played"] + 1 == table[places[team]-1]["played"]:
            facts[f"{side}_place_before_matchday"] = now._place_words(prior, uid, old, ranks, team, form=False)
        if team in places:
            facts[f"{side}_place_now"] = now._place_words(w, uid, table, places, team, form=False)
        if scope == "league" and (
            lead.kind in ("promised_report", "club_report") or f"{side}_league_season" in (lead.facts or {})
        ):
            facts[f"{side}_league_season"] = now._league_record(w, team, uid, played)
    return facts


def form_record(notebook):
    facts = notebook.get("story", {}).get("facts", {})
    games, team = facts.get("the_last_games"), facts.get("team")
    if not games or not team:
        return
    results = [line.rsplit(", ", 1)[-1] for line in games]
    if not all(r == "a draw" or r.endswith(" won") for r in results):
        return
    wins, draws = results.count(team + " won"), results.count("a draw")
    if facts.get("points_from_them") != f"{3*wins+draws} of {3*len(games)}":
        return
    return dict(team=team, games=len(games), wins=wins, draws=draws, losses=len(games)-wins-draws)


def competition_split(connection, refs, games, cutoff):
    """Match the exact dated form window, rejecting missing or ambiguous fixtures."""
    clubs = [int(r[5:]) for r in refs if r.startswith("club:") and r[5:].isdigit()]
    if len(clubs) != 1 or not games:
        return {}
    result = {}
    for line in games:
        day = line[:10]
        rows = q._rows(connection, """
            select f.id fixture, c.name competition, h.name home, a.name away, f.home_goals hg, f.away_goals ag
            from fixtures f join competitions c on c.fm_uid=f.competition_uid
            join teams h on h.fm_uid=f.home_uid join teams a on a.fm_uid=f.away_uid
            where f.date=:day and f.date<=:cutoff and (f.home_uid=:club or f.away_uid=:club)
            and f.home_goals is not null""", day=day, cutoff=str(cutoff), club=clubs[0])
        if len(rows) != 1:
            return {}
        row = rows[0]
        if not line.startswith(f"{day}: {row['home']} {row['hg']}-{row['ag']} {row['away']},"):
            return {}
        result.setdefault(row["competition"], []).append({"date": day, "fixture_id": row["fixture"]})
    return result
