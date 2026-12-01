"""What is expected of each nation at a major tournament (22 Nov 2026).

The game writes a national team's expectations ("The minimum expectation is that the team win the European
Championship") when it shows the screen; the save keeps no objective for a nation (Vision-D: England's manager added, no
list). The archive makes its own reckoning the same way the game does, from the squads: each side's best eleven by the
firepower model (app/services/firepower), ranked against the rest of the field. The writers are told it is the archive's
reckoning, never the federation's words.

Two uses: a line on every report and preview of the tournament ("England: the strongest squad of the 24"), and a
"tournament_shock" story when a side among the favourites goes out to a much weaker one, or an outsider reaches the last
four.
"""

from __future__ import annotations

from datetime import date

from app.services import firepower

FAVOURITES = 0.25  # the top quarter of the field by strength
OUTSIDERS = 0.5  # the bottom half
SHOCK_GAP = 0.25  # a favourite's exit is a shock when the winner ranks this share of the field below it
SHOCK_SIZE = 1.6
# The writer's note (22 Nov 2026: "their best eleven rates 169 of 200, sixth of the 24 teams here ... This is breaking the
# 4th wall"): a pundit's view of the squads, never the workings behind it.
WHOSE = ("a judgement of the squads on paper, not the federation's words: say it as a pundit would ('on paper', 'the "
         "stronger squad', 'among the favourites', 'outsiders'); never give a rating, a score, a rank or a number for it")


def ranking(w, t: dict) -> dict[int, dict]:
    """Every side in the tournament by the strength of its best eleven, strongest first: team -> rank, of, rating. Sides
    without eleven rated players come last, unranked."""
    cache = w.__dict__.setdefault("_tournament_rankings", {})
    if t["uid"] in cache:
        return cache[t["uid"]]
    teams = {r["team"] for r in w.rows("select home_uid team from fixtures where competition_uid = :c and date between :s and :e "
                                       "union select away_uid from fixtures where competition_uid = :c and date between :s and :e",
                                       c=t["uid"], s=str(t["first"]), e=str(t["last"]))}
    rated = sorted(((s["overall"], team) for team in teams if (s := firepower.strength(w.c, team))), reverse=True)
    found = {team: {"rank": n, "of": len(teams), "rating": rating} for n, (rating, team) in enumerate(rated, 1)}
    cache[t["uid"]] = found
    return found


def standing(found: dict | None) -> str | None:
    if not found:
        return None
    rank, of = found["rank"], found["of"]
    where = ("the strongest squad" if rank == 1 else "the second-strongest squad" if rank == 2 else
             "one of the strongest squads" if rank <= max(2, round(of * FAVOURITES)) else
             "one of the weakest squads" if rank > round(of * (1 - FAVOURITES)) else "a squad in the middle of the field")
    return f"{where} at the tournament"


def expectations(w, t: dict, teams) -> list[str] | None:
    """The line for a report or a preview: each side's place in the field, on paper (no ratings or ranks: the 4th wall)."""
    ranks = ranking(w, t)
    said = [f"{w.name(team)}: {standing(ranks.get(team))}" for team in teams if ranks.get(team)]
    return [*said, f"(how strong each side is: {WHOSE})"] if said else None


def shocks(w, t: dict, label: str, weight: float, rounds: dict[int, str], played: list[dict], Lead) -> list:
    """A favourite out of the tournament to a much weaker side; an outsider into the last four."""
    from app.services import world_queries as q

    ranks = ranking(w, t)
    leads = []
    for f in played:
        name = rounds.get(f["id"], "")
        if not name or name.startswith("Group"):
            continue
        result = q.result_for(f, f["home_uid"])[2]
        if result == "D":
            continue
        winner, loser = (f["home_uid"], f["away_uid"]) if result == "W" else (f["away_uid"], f["home_uid"])
        win, lose = ranks.get(winner), ranks.get(loser)
        if not win or not lose:
            continue
        of = win["of"]
        from app.services.tournament_leads import _score

        score = f"{w.name(f['home_uid'])} {_score(f)} {w.name(f['away_uid'])}"  # with extra time and penalties
        facts = {"tournament": label, "round": name, "date": str(f["date"]), "result": score,
                 "the_winners": f"{w.name(winner)}: {standing(win)}", "the_losers": f"{w.name(loser)}: {standing(lose)}",
                 "whose_reckoning": WHOSE}
        if lose["rank"] <= max(2, round(of * FAVOURITES)) and win["rank"] - lose["rank"] >= of * SHOCK_GAP:
            leads.append(Lead("tournament_shock", f"{label}: {w.name(loser)}, among the favourites, knocked out by {w.name(winner)}",
                              date.fromisoformat(str(f["date"])[:10]), weight * 10 * SHOCK_SIZE, facts,
                              [f"match:{f['date']}:{f['home_uid']}:{f['away_uid']}", f"competition:{t['uid']}", f"club:{loser}", f"club:{winner}"],
                              w.beats_for(winner, loser, competition_uid=t["uid"]) | {"world"}, slug=f"{t['uid']}:{loser}:out"))
        elif win["rank"] > of * OUTSIDERS and name.startswith("Quarter"):
            leads.append(Lead("tournament_shock", f"{label}: outsiders {w.name(winner)} into the last four",
                              date.fromisoformat(str(f["date"])[:10]), weight * 10 * SHOCK_SIZE, facts,
                              [f"match:{f['date']}:{f['home_uid']}:{f['away_uid']}", f"competition:{t['uid']}", f"club:{winner}", f"club:{loser}"],
                              w.beats_for(winner, loser, competition_uid=t["uid"]) | {"world"}, slug=f"{t['uid']}:{winner}:last-four"))
    return leads
