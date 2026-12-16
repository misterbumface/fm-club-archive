"""Deterministic match copy. Read on demand, independent of commissioned MatchText."""

from collections import Counter
from math import ceil
from datetime import date
from sqlalchemy import text

from app.services import match_replays, tactics


def clock(event):
    added = event.get("added_time") or event.get("added")
    return str(event["minute"]) + (f"+{added}" if added else "") + "′"


def _shots(c, fid):
    if not match_replays._have_tables(c):
        return []
    return [
        dict(row)
        for row in c.execute(
            text("""
        select s.*, p.name from match_replay_shots s
        join match_replays r on r.fixture_id=s.fixture_id and r.status='accepted'
        left join people p on p.fm_uid=s.person_uid
        where s.fixture_id=:fid order by s.seq"""),
            {"fid": fid},
        ).mappings()
    ]


def chart(shots, teams, extra):
    """Step at the actual attempt, keeping added time inside its own period."""
    if not shots or any(
        s.get("xg") is None
        or s.get("xg_ambiguous")
        or not 0 <= s["xg"] <= 1
        or not s.get("minute")
        or s["minute"] > 120
        for s in shots
    ):
        return None
    periods = [45, 90, 105, 120] if extra or max(s["minute"] for s in shots) > 90 else [45, 90]
    injury = {p: max((s["added"] or 0 for s in shots if s["minute"] == p), default=0) for p in periods}
    length = periods[-1] + sum(injury.values())
    sums = [0.0, 0.0]
    events = []
    for s in shots:
        m, side = s["minute"], s["side"]
        x = (m + (s["added"] or 0) + sum(injury[p] for p in periods if p < m)) / length
        sums[side] += s["xg"]
        outcome = {
            "saved": "Saved",
            "missed": "Off target",
            "woodwork": "Woodwork",
            "goal": "Goal",
            "blocked": "Blocked",
        }
        events.append(
            dict(
                x=round(x * 600, 2),
                side=side,
                at=clock(s),
                name=s.get("name") or teams[side],
                outcome=outcome.get(s["outcome"], "Shot"),
                goal=s["outcome"] == "goal",
                value=f"{s['xg']:.2f}",
                totals=sums.copy(),
            )
        )
    scale = max(1, ceil(max(sums)))
    paths = ["M0 144", "M0 144"]
    for e in events:
        side = e["side"]
        e["y"] = round(144 * (1 - e["totals"][side] / scale), 2)
        paths[side] += f" H{e['x']} V{e['y']}"
    return dict(
        events=events,
        paths=[p + " H600" for p in paths],
        scale=scale,
        half=round((45 + injury[45]) * 600 / length),
        totals=[f"{v:.2f}" for v in sums],
    )


def _result(f):
    if f.get("home_goals_after_extra_time") is not None and f.get("away_goals_after_extra_time") is not None:
        return [f["home_goals_after_extra_time"], f["away_goals_after_extra_time"]]
    return [f["home_goals"], f["away_goals"]]


def _headline(teams, score, goals, f, shots, subs):
    h, a = teams
    drawn = score[0] == score[1]
    win = int(score[1] > score[0])
    w, opponent = teams[win], teams[1 - win]
    if f.get("home_penalties") is not None and f.get("away_penalties") is not None:
        p = [f["home_penalties"], f["away_penalties"]]
        if p[0] != p[1]:
            return f"{teams[int(p[1] > p[0])]} win the shoot-out {max(p)}–{min(p)}"
    tally = [0, 0]
    deficit = 0
    decisive = None
    for g in goals:
        tally[g["side"]] += 1
        deficit = max(deficit, tally[1 - win] - tally[win])
        if tally[win] == tally[1 - win] + 1 and g["side"] == win:
            decisive = g
    scorers = Counter(
        g["scorer_uid"]
        for g in goals
        if g["kind"] != 1 and g.get("name") and g["scorer_uid"] and (drawn or g["side"] == win)
    )
    if scorers:
        uid, n = scorers.most_common(1)[0]
        name = next(g["name"] for g in goals if g["scorer_uid"] == uid)
        if n >= 3:
            feat = "hat-trick" if n == 3 else f"{n} goals"
            return (
                f"{name} hits a hat-trick as {h} and {a} draw"
                if drawn and n == 3
                else (
                    f"{name} scores {n} in a draw"
                    if drawn
                    else f"{name} leads {w} past {opponent} with {'a ' if n == 3 else ''}{feat}"
                )
            )
    if drawn:
        if goals and goals[-1]["minute"] >= 85:
            return f"{teams[goals[-1]['side']]} snatch a late equaliser"
        if score[0] >= 3:
            return f"{h} and {a} share {sum(score)} goals"
        return f"{h} and {a} finish level" if score[0] else f"No way through for {h} or {a}"
    if deficit >= 2:
        return f"{w} come from {deficit} goals down to beat {opponent}"
    if decisive:
        name = decisive.get("name") if decisive["kind"] != 1 else None
        if decisive["minute"] >= 85:
            when = "stoppage-time" if decisive.get("added_time") else "late"
            return f"{name} grabs a {when} winner for {w}" if name else f"{w} leave it late against {opponent}"
        if name and decisive["scorer_uid"] in subs:
            return f"Substitute {name} settles it for {w}"
    if deficit:
        return f"{w} fight back to beat {opponent}"
    if shots[win] is not None and shots[1 - win] is not None and shots[1 - win] >= max(12, 2 * shots[win]):
        return f"{w} win despite being outshot by {opponent}"
    if score[win] - score[1 - win] >= 4:
        return f"{w} put {score[win]} past {opponent}"
    if scorers and scorers.most_common(1)[0][1] == 2 and score[win] == 2:
        uid = scorers.most_common(1)[0][0]
        return next(g["name"] for g in goals if g["scorer_uid"] == uid) + " scores both as " + w + " beat " + opponent
    if sum(score) == 1 and decisive and decisive.get("name") and decisive["kind"] != 1:
        return f"{decisive['name']} scores the only goal for {w}"
    if score[1 - win] == 0 and score[win] <= 2:
        return f"{w} keep a clean sheet against {opponent}"
    if score[1 - win] == 0:
        return f"{w} score {score[win]} without reply against {opponent}"
    return f"{w} see off {opponent} by {score[win] - score[1 - win]} " + (
        "goal" if score[win] - score[1 - win] == 1 else "goals"
    )


def _move(diagram, scorer, kind):
    steps = diagram.get("steps", [])
    if diagram.get("rebound_note") and kind==0:
        return diagram["rebound_note"]
    if not steps or kind != 0:
        return ""
    passes = [s for s in steps if s["kind"] not in ("carry", "shot")]
    if not passes:
        return ""
    last = passes[-1]
    supplier = last["name"]
    finish = steps[-1]
    distance = diagram.get("distance")
    where = f" from {distance:.0f} metres" if distance and distance >= 2 else " from close range" if distance else ""
    if passes[0]["kind"] == "corner" and len(passes) >= 3 and passes[0]["name"] == supplier and last["kind"] == "cross":
        return (
            (
                f"{supplier} took the corner, exchanged passes with {passes[1]['name']} "
                f"and crossed for {scorer} to finish{where}."
            )
            if len(passes) == 3
            else (f"The ball came back to {supplier} after the corner. The cross found {scorer}, who scored{where}.")
        )
    if last["kind"] == "clearance":
        return ""
    if last["kind"] == "cross":
        action = "crossed from the " + ("left" if last["a"][1] > 0 else "right")
    elif last["kind"] == "corner":
        action = "sent in the corner"
    elif last["kind"] == "throw":
        action = "took the throw-in"
    elif last["kind"] == "switch":
        action = "switched play across the pitch"
    elif last["b"][0] - last["a"][0] >= 20:
        action = "sent the ball forward"
    else:
        action = "supplied the final pass"
    if len(passes) >= 7 and not any(s["kind"] == "clearance" for s in passes):
        return f"{scorer} finished a {len(passes)}-pass move{where} after {supplier} {action}."
    if len(passes) >= 2 and passes[-2]["name"] == scorer and last["kind"] == "pass":
        return f"{scorer} exchanged passes with {supplier} before finishing{where}."
    if finish["a"][0] - last["b"][0] > 6:
        return f"{supplier} {action}. {scorer} carried the ball forward and scored{where}."
    if last["kind"] == "pass" and last["b"][0] - last["a"][0] >= 20:
        prefix = f"{passes[-2]['name']} found {supplier}, who " if len(passes) > 1 else supplier + " "
        return prefix + f"played {scorer} through for a finish{where}."
    if len(passes) >= 2 and passes[-2]["name"] != supplier:
        if action == "supplied the final pass":
            return f"{passes[-2]['name']} picked out {supplier}. The next pass left {scorer} to finish{where}."
        return f"{passes[-2]['name']} found {supplier}, who {action} for {scorer} to score{where}."
    return f"{supplier} {action} for {scorer} to finish{where}."


def _context(f, meetings, teams):
    previous = sorted(
        (m for m in meetings if str(m["date"]) < str(f["date"]) and m.get("home_goals") is not None),
        key=lambda m: str(m["date"]),
        reverse=True,
    )
    if not previous:
        return ""
    last = previous[0]
    old = _result(last)
    if last["home_uid"] != f["home_uid"]:
        old.reverse()
    score = _result(f)
    if old == score and sum(score) > 0:
        return f"The last meeting between these sides also finished {teams[0]} {old[0]}–{old[1]} {teams[1]}."
    if (old[0] - old[1]) * (score[0] - score[1]) < 0:
        side = int(old[1] > old[0])
        return f"{teams[side]} had won the previous meeting {max(old)}–{min(old)}."
    return ""


def _chances(shots, teams, sides):
    """Choose one early spell and one significant later chance, in match order."""
    rows = []
    for side in (0, 1):
        attempts = [s for s in shots if s["side"] == side]
        saves = [s for s in attempts if s["outcome"] == "saved" and s["minute"] <= 30]
        if len(saves) >= 4:
            keeper = next(
                (
                    p["name"]
                    for p in (sides[1 - side] or {}).get("players", [])
                    if p.get("start_position") == "GK"
                    and p.get("name")
                    and not p.get("minute_off")
                    and not p.get("sent_off_minute")
                ),
                None,
            )
            subject = keeper or f"The {teams[1 - side]} goalkeeper"
            end = saves[-1]["minute"]
            rows.append((end, 0, f"{subject} made {len(saves)} saves in the opening {end} minutes."))
        elif len(attempts) == 1 and attempts[0]["outcome"] != "goal":
            s = attempts[0]
            how = {
                "saved": "was saved",
                "missed": "went off target",
                "woodwork": "hit the woodwork",
                "blocked": "was blocked",
            }
            if s["outcome"] in how:
                rows.append(
                    (
                        s["minute"],
                        s["added"] or 0,
                        f"The only attempt by {teams[side]} came at {clock(s)} and {how[s['outcome']]}.",
                    )
                )
    candidates = [
        s
        for s in shots
        if s["outcome"] in ("saved", "missed", "woodwork", "blocked")
        and not s["xg_ambiguous"]
        and s.get("name")
        and s.get("minute")
        and (s["outcome"] == "woodwork" or (s["xg"] or 0) >= 0.20)
        and sum(t["side"] == s["side"] for t in shots) > 1
    ]
    if candidates:
        s = max(candidates, key=lambda s: (s["outcome"] == "woodwork", s["xg"] or 0))
        action = {
            "woodwork": "hit the woodwork",
            "saved": "had a shot saved",
            "blocked": "had a shot blocked",
            "missed": "missed the target",
        }
        distance = f" from {s['distance_m']:.0f} metres" if (s.get("distance_m") or 0) >= 2 else ""
        rows.append((s["minute"], s["added"] or 0, f"{s['name']} {action[s['outcome']]}{distance} at {clock(s)}."))
    return rows


def compose(data, teams, entries=(), shots=()):
    f = data["fixture"]
    score = _result(f)
    if None in score or not all(teams):
        return None
    h, a = teams
    extra = f.get("home_goals_after_extra_time") is not None
    goals = sorted(
        (g for g in data["goals"] if g["kind"] in (0, 1, 2)),
        key=lambda g: (g.get("minute") or 0, g.get("added_time") or 0),
    )
    if (
        any(g["side"] not in (0, 1) or not g.get("minute") for g in goals)
        or [sum(g["side"] == i for g in goals) for i in (0, 1)] != score
    ):
        goals = []
    report = data.get("game_report") or {}
    sides = report.get("sides") or [None, None]
    players = [p for side in sides if side for p in side["players"] if p.get("played")]
    subs = {
        p["person_uid"]: p["minute_on"]
        for p in players
        if p.get("person_uid") and p.get("minute_on") and not p.get("start_position")
    }
    shots = [s for s in shots if s.get("minute") and s["side"] in (0, 1)]
    graph = chart(shots, teams, extra)
    attempts = (
        [sum(s["side"] == i for s in shots) for i in (0, 1)]
        if shots
        else [(s or {}).get("shots") if (s or {}).get("players") else None for s in sides]
    )
    rich = bool(players or shots or goals or any(g["kind"] == 3 for g in data["goals"]))
    title = _headline(teams, score, goals, f, attempts, subs)
    winner = int(score[1] > score[0])
    suffix = " after extra time" if extra else ""
    if score[0] == score[1]:
        lead = f"{h} and {a} drew {score[0]}–{score[1]}{suffix}"
    else:
        lead = f"{teams[winner]} beat {teams[1 - winner]} {max(score)}–{min(score)}{suffix}"
    if goals and score[0] != score[1]:
        decisive = [g for g in goals if g["side"] == winner][score[1 - winner]]
        name = decisive.get("name") if decisive["kind"] != 1 else None
        result = f"{max(score)}–{min(score)}"
        victor, beaten = teams[winner], teams[1 - winner]
        if name and sum(score) == 1:
            role = "Substitute " if decisive["scorer_uid"] in subs else ""
            if decisive["minute"] >= 90 and decisive["added_time"]:
                lead = f"{role}{name} struck in added time to give {victor} a 1–0 win over {beaten}{suffix}"
            else:
                lead = f"{role}{name} scored the only goal as {victor} beat {beaten} 1–0{suffix}"
        elif (
            name
            and sum(g["scorer_uid"] == decisive["scorer_uid"] and g["kind"] != 1 and g["side"] == winner for g in goals)
            == score[winner]
        ):
            haul = {2: "both goals", 3: "all three goals"}.get(score[winner], f"all {score[winner]} goals")
            lead = f"{name} scored {haul} in a {result} win for {victor} over {beaten}{suffix}"
        elif goals[0]["side"] != winner:
            lead = f"{victor} recovered from conceding first to beat {beaten} {result}{suffix}"
        elif winner == 1:
            lead = f"{victor} won {result} away to {beaten}{suffix}"
    if f.get("home_penalties") is not None:
        lead = f"The match finished {h} {score[0]}–{score[1]} {a}{suffix}"
    if f.get("attendance"):
        lead += f" in front of {f['attendance']:,} spectators"
    lead += "."
    if not rich and f.get("home_penalties") is None:
        title = f"{h} {score[0]}–{score[1]} {a}"
        if f.get("attendance"):
            lead = f"Attendance was {f['attendance']:,}."
        else:
            lead = ""
        if extra:
            lead = f"After extra time. The score at 90 minutes was {f['home_goals']}–{f['away_goals']}. " + lead
    narrow_late = (
        len(goals) >= 2
        and not extra
        and goals[-2]["minute"] >= 85
        and goals[-1]["side"] == goals[-2]["side"] == winner
        and abs(score[0] - score[1]) == 3
    )
    if narrow_late:
        lead += f" Only a goal separated the sides until the {goals[-2]['minute']}-minute mark."
    elif len(goals) >= 3 and goals[-1]["minute"] <= 25:
        lead += f" All {len(goals)} goals came in the first {goals[-1]['minute']} minutes."
    elif len(goals) > 1 and goals[0]["minute"] >= 85 and not extra:
        lead += " The game was still goalless with ten minutes of normal time remaining."
    elif len(goals) >= 2 and goals[0]["side"] == goals[1]["side"] and goals[1]["minute"] <= 20:
        lead += " Two goals in the opening 20 minutes put " + teams[goals[0]["side"]] + " in control."
    if None not in attempts and max(attempts) > 0:
        most = int(attempts[1] > attempts[0])
        if max(attempts) >= 2 * min(attempts) and max(attempts) >= 8:
            lead += f" Of the {sum(attempts)} attempts, {max(attempts)} came from {teams[most]}."
        elif score == [0, 0]:
            lead += f" Neither side found a way through from a combined {sum(attempts)} attempts."
        elif attempts[0] == attempts[1]:
            lead += f" Both teams had {attempts[0]} attempts."
    analysis = []
    if all(sides):
        shapes = []
        for side in sides:
            slots = [p["start_position"] for p in side["players"] if p.get("start_position")]
            shape = tactics.formation(slots) if len(slots) == 11 else None
            shapes.append(shape.split()[0] if shape else None)
        if all(shapes):
            analysis.append(
                f"Both teams started in a {shapes[0]}."
                if shapes[0] == shapes[1]
                else f"{h} started in a {shapes[0]}, while {a} lined up in a {shapes[1]}."
            )
        if all(s.get("shots_on_target") is not None for s in sides) and None not in attempts:
            targets = [s["shots_on_target"] for s in sides]
            if any(targets) and all(t <= n for t, n in zip(targets, attempts)):
                if targets[0] != targets[1]:
                    best = int(targets[1] > targets[0])
                    analysis.append(
                        f"{teams[best]} put {targets[best]} efforts on target, compared with {targets[1 - best]} for {teams[1 - best]}."
                    )
                elif sum(attempts) > 0:
                    analysis.append(f"Both sides put {targets[0]} attempts on target.")
        if not graph and all(s.get("xg") is not None for s in sides) and sum(s["xg"] for s in sides) > 0:
            analysis.append(
                f"Expected goals finished at {sides[0]['xg']:.2f} for {h} and {sides[1]['xg']:.2f} for {a}."
            )
    moments = [(m, ad, dict(text=t)) for m, ad, t in _chances(shots, teams, sides)]
    for card in data["goals"]:
        if card["kind"] == 3 and card.get("minute") and card.get("name") and card["side"] in (0, 1):
            moments.append(
                (
                    card["minute"],
                    card.get("added_time") or 0,
                    dict(text=f"{teams[card['side']]} had {card['name']} sent off at {clock(card)}."),
                )
            )
    maps = {tuple(e["score"]): e for e in entries if e.get("kind") == "goal" and e.get("goal_map") and e.get("score")}
    tally = [0, 0]
    led = set()
    scored = Counter()
    for i, g in enumerate(goals):
        side = g["side"]
        tally[side] += 1
        team = teams[side]
        who = g.get("name")
        own = g["kind"] == 1
        entry = maps.get(tuple(tally))
        if entry:
            # The replay may date the strike a minute earlier than the goal line crossing.
            # Resolve that case by shot identity while keeping the official minute in the copy.
            steps = entry["goal_map"].get("steps", [])
            shot = next((s for s in shots if steps and s["seq"] == steps[-1].get("seq")), None)
            same_shot = (
                shot and shot["outcome"] == "goal" and shot["person_uid"] == g["scorer_uid"] and shot["side"] == side
            )
            if (
                not steps
                or entry.get("side") != side
                or (shot and not same_shot)
                or (not same_shot and str(entry.get("minute", "")).rstrip("′'") != clock(g)[:-1])
            ):
                entry = None
        diagram = entry["goal_map"] if entry else {}
        scorer = who or team
        actor = scorer
        if not own and who:
            scored[g["scorer_uid"]] += 1
        on = subs.get(g["scorer_uid"])
        if (
            on
            and on <= g["minute"]
            and who
            and not own
            and not any(x["scorer_uid"] == g["scorer_uid"] for x in goals[:i])
        ):
            actor = f"{who}, who came on at {on}′,"
        if own:
            actor = f"An own goal by {who}" if who else "An own goal"
        if sum(tally) == 1:
            action = f"gave {team} the lead" if who or own else "took the lead"
        elif tally[0] == tally[1]:
            action = f"brought {team} level" if who or own else "drew level"
        elif tally[side] == tally[1 - side] + 1:
            action = f"put {team} back in front" if side in led else f"put {team} ahead"
            if not who and not own:
                action = "went ahead"
        elif tally[side] < tally[1 - side]:
            action = f"pulled one back for {team}" if who or own else "pulled one back"
        else:
            action = (
                f"made it {tally[side]}–{tally[1 - side]} to {team}"
                if who or own
                else f"extended the lead to {tally[side]}–{tally[1 - side]}"
            )
        if tally[side] > tally[1 - side]:
            led.add(side)
        if who and not own and scored[g["scorer_uid"]] == 3:
            action = "completed a hat-trick"
        elif not own and who and tally[side] - tally[1 - side] >= 2:
            if scored[g["scorer_uid"]] == 2:
                action = "struck again"
            elif tally[side] == 2:
                action = f"doubled the lead for {team}"
            elif tally[side] >= 3:
                action = (
                    f"added another for {team}" if i % 2 else f"extended the lead to {tally[side]}–{tally[1 - side]}"
                )
        if g["kind"] == 2:
            action += " from the penalty spot"
        text = f"{actor} {action}."
        if (
            i
            and not own
            and who
            and goals[i - 1]["side"] == side
            and 0 < g["minute"] - goals[i - 1]["minute"] <= 4
            and not g["added_time"]
            and not goals[i - 1]["added_time"]
            and not any(goals[i - 1]["minute"] <= p < g["minute"] for p in (45, 90, 105))
        ):
            gap = g["minute"] - goals[i - 1]["minute"]
            text = ("A minute later" if gap == 1 else f"Just {gap} minutes later") + f", {actor} {action}."
        if who and not own:
            strikes = [
                s
                for s in shots
                if s["person_uid"] == g["scorer_uid"]
                and s["minute"] == g["minute"]
                and (s["added"] or 0) == (g["added_time"] or 0)
                and s["side"] == side
            ]
            if strikes and strikes[-1]["outcome"] == "goal" and any(s["outcome"] == "saved" for s in strikes[:-1]):
                text += " The goalkeeper had denied the same player moments earlier."
        detail = _move(diagram, diagram["steps"][-1]["name"], g["kind"]) if who and diagram.get("steps") else ""
        if detail:
            text += " " + detail
        elif who and not own and g["kind"] == 0 and (diagram.get("distance") or 0) >= 18:
            text += f" The shot came from {diagram['distance']:.0f} metres."
        if not own and diagram.get("keeper_note"):
            text += " " + diagram["keeper_note"]
        moments.append(
            (
                g["minute"],
                g["added_time"] or 0,
                dict(
                    text=text, watch=entry["order"] if entry else None, minute=clock(g), score=f"{tally[0]}–{tally[1]}"
                ),
            )
        )
    moments.sort(key=lambda t: t[:2])
    star = None
    rated = [p for p in players if p.get("name") and p.get("rating_shown")]
    if rated:
        player = next((p for p in rated if p["person_uid"] == report.get("player_of_the_match_uid")), None)
        official = bool(player)
        player = player or max(rated, key=lambda p: p["rating_shown"])
        contributions = []
        for key, label in (
            ("goals", "goal"),
            ("assists", "assist"),
            ("key_passes", "key pass"),
            ("tackles_won", "tackle won"),
        ):
            n = player.get(key)
            if n:
                plural = {"goal": "goals", "assist": "assists", "key pass": "key passes", "tackle won": "tackles won"}
                contributions.append(f"{n} {label if n == 1 else plural[label]}")
        star = dict(
            name=player["name"],
            label="Player of the match" if official else "Highest rating",
            rating=f"{player['rating_shown']:.2f}",
            detail=" · ".join(contributions[:3]),
        )
    return dict(
        title=title,
        lead=lead,
        teams=teams,
        brief=not rich,
        moments=[m for _, _, m in moments],
        chart=graph,
        star=star,
        analysis=" ".join(analysis),
        context=_context(f, data.get("meetings", []), teams),
        shots=attempts if None not in attempts and sum(attempts) > 0 else None,
    )


def _recent(c, f, teams):
    # Use short runs in the same competition. Avoid statements about an
    # unbeaten run when the archive might be missing other competitions.
    if not f.get("competition_uid") or f.get("home_penalties") is not None:
        return ""
    score = _result(f)
    for i, uid in enumerate((f["home_uid"], f["away_uid"])):
        previous = (
            c.execute(
                text("""
            select home_uid,home_goals,away_goals,home_goals_after_extra_time,away_goals_after_extra_time
            from fixtures where (home_uid=:uid or away_uid=:uid) and competition_uid=:comp
            and date<:day and date>=date(:day,'-90 days') and home_goals is not null
            order by date desc,id desc limit 4"""),
                dict(uid=uid, comp=f["competition_uid"], day=str(f["date"])[:10]),
            )
            .mappings()
            .all()
        )
        if len(previous) < 4:
            continue
        scores = [_result(m) if m["home_uid"] == uid else _result(m)[::-1] for m in previous]
        if score[1 - i] == 0 and all(against == 0 for _, against in scores):
            return f"{teams[i]} have now kept five successive clean sheets in this competition."
        if score[i] > score[1 - i]:
            if all(a > b for a, b in scores):
                return f"That makes five wins in a row for {teams[i]} in this competition."
            if all(a <= b for a, b in scores):
                return f"It was the first win in five games in this competition for {teams[i]}."
        if score[i] == 0 and all(a == 0 for a, b in scores):
            return f"{teams[i]} have gone five games without scoring in this competition."
    return ""


def build(c, data, teams, entries=()):
    f = data["fixture"]
    # Preserve the full team name for youth and reserve sides.
    names = dict(
        c.execute(
            text("""select t.fm_uid, c.short_name from teams t
        join clubs c on c.fm_uid=t.club_uid and t.name=c.name
        where t.fm_uid in (:h,:a) and t.age_limit is null"""),
            dict(h=f["home_uid"], a=f["away_uid"]),
        ).all()
    )
    short = [names.get(uid) or name for uid, name in zip((f["home_uid"], f["away_uid"]), teams)]
    if short[0] != short[1]:
        teams = short
    desk = compose(data, teams, entries, _shots(c, data["fixture"]["id"]))
    if not desk or desk["brief"]:
        return desk
    desk["context"] = _recent(c, f, teams) or desk["context"]
    # Show only fixture details. No later result or subsequent table position.
    upcoming = []
    for i, uid in enumerate((f["home_uid"], f["away_uid"])):
        row = (
            c.execute(
                text("""
            select f.date, f.home_uid, f.home_goals, t.name from fixtures f
            join teams t on t.fm_uid=case when f.home_uid=:uid then f.away_uid else f.home_uid end
            where (f.home_uid=:uid or f.away_uid=:uid) and f.date>:day
            and f.date<=date(:day,'+14 days')
            order by f.date, f.id limit 1"""),
                {"uid": uid, "day": str(f["date"])[:10]},
            )
            .mappings()
            .first()
        )
        if row and row["home_goals"] is None:
            upcoming.append(
                dict(
                    team=teams[i],
                    opponent=row["name"],
                    venue="H" if uid == row["home_uid"] else "A",
                    date=date.fromisoformat(str(row["date"])[:10]).strftime("%d %b %Y").lstrip("0"),
                )
            )
    desk["upcoming"] = upcoming
    return desk
