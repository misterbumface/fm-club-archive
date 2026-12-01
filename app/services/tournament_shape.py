"""The shape of a tournament, learned from its last finished editions in the save (22 Nov 2026: the archive called Spain v
Romania, the first Euro 2064 quarter-final drawn, "the final", because it named rounds only from the games it could see).

The game keeps a tournament's stage numbers from edition to edition (Euro: 367 Last 16, 368 quarter-finals, 369
semi-finals, 370 final, in 2056 and 2060 alike), and its bracket too: the quarter-finals of both editions joined the
winners of the Last 16 ties (5, 6), (1, 3), (2, 4) and (7, 8), counted in the order of the ties, and the semi-finals the
quarter-finals (1, 2) and (3, 4). So the last editions give:

- each knockout stage's round name, whatever has been drawn so far;
- the format: how many groups, how many teams go through, a third-place play-off or not;
- the bracket: which tie's winner meets which, so a writer can say "the winner meets the winner of Portugal v England".

A bracket link is kept only when the editions read agree on it (BRACKET_EDITIONS).
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta

from app.services import world_queries as q

EDITIONS = 2  # the finished editions read
TOURNAMENT_DAYS = 75  # an edition's games: this long before its final
THIRD_PLACE = "Third-place play-off"


def _rounds_of(w, uid: int, start: str, end: str) -> list[dict]:
    rows = w.rows("select * from fixtures where competition_uid = :c and date between :s and :e order by date, id", c=uid, s=start, e=end)
    stages: dict[int, list[dict]] = defaultdict(list)
    for f in rows:
        stages[f["stage"]].append(f)
    return q.round_names(sorted(stages.values(), key=lambda games: str(games[0]["date"])))


def _ties(r: dict) -> list[dict]:
    """A round's ties in the game's order (fixture ids): the first game of each pair."""
    seen, ties = set(), []
    for f in sorted(r["games"], key=lambda f: f["id"]):
        pair = frozenset((f["home_uid"], f["away_uid"]))
        if pair not in seen:
            seen.add(pair)
            ties.append(f)
    return ties


def _winner(r: dict, tie: dict) -> int | None:
    """The side that went through: the last game of the pair decides (a second leg's aggregate is not needed here: the
    side in the next round is the one that went through)."""
    games = [f for f in r["games"] if {f["home_uid"], f["away_uid"]} == {tie["home_uid"], tie["away_uid"]} and f["home_goals"] is not None]
    if not games:
        return None
    last = max(games, key=lambda f: (str(f["date"]), f["id"]))
    result = q.result_for(last, last["home_uid"])[2]
    return last["home_uid"] if result == "W" else last["away_uid"] if result == "L" else None


def shape(w, t: dict) -> dict | None:
    """The tournament's shape from its last finished editions: {"stages": {stage: name}, "order": [names], "groups": n,
    "group_size": n, "through": (per group, best thirds), "first_knockout": n sides, "third_place": bool,
    "feeds": {stage: [(slot, slot), ...]}}; None when no finished edition is in the save."""
    cache = w.__dict__.setdefault("_tournament_shapes", {})
    if t["uid"] in cache:
        return cache[t["uid"]]
    editions = w.rows("select year, decided_on from competition_editions where competition_uid = :c and year < :y and decided_on is not null "
                      "order by year desc limit :n", c=t["uid"], y=t["year"], n=EDITIONS)
    found, feeds_seen = None, []
    for e in editions:
        end = date.fromisoformat(str(e["decided_on"])[:10])
        rounds = _rounds_of(w, t["uid"], str(end - timedelta(days=TOURNAMENT_DAYS)), str(end))
        groups = [r for r in rounds if (r.get("name") or "").startswith("Group")]
        knockout = [r for r in rounds if r not in groups and r.get("name")]
        if not knockout or knockout[-1]["name"] != "Final":
            continue  # not a whole edition
        bracket = [r for r in knockout if r["name"] != THIRD_PLACE]
        feeds = {}
        for before, after in zip(bracket, bracket[1:]):
            slot = {_winner(before, tie): n for n, tie in enumerate(_ties(before), 1)}
            links = [tuple(sorted((slot.get(tie["home_uid"]), slot.get(tie["away_uid"])), key=lambda s: s or 0)) for tie in _ties(after)]
            if all(None not in link for link in links):
                feeds[after["games"][0]["stage"]] = links
        feeds_seen.append(feeds)
        if found is None:
            sides = len({x for f in bracket[0]["games"] for x in (f["home_uid"], f["away_uid"])})
            size = len({x for f in groups[0]["games"] for x in (f["home_uid"], f["away_uid"])}) if groups else 0
            per_group = sides // len(groups) if groups else 0
            found = {"stages": {r["games"][0]["stage"]: r["name"] for r in knockout}, "order": [r["name"] for r in knockout],
                     "groups": len(groups), "group_size": size, "first_knockout": sides,
                     "through": (per_group, sides - per_group * len(groups)) if groups else None,
                     "third_place": any(r["name"] == THIRD_PLACE for r in knockout), "year": e["year"]}
    if found is not None:  # a bracket link only when the editions agree
        found["feeds"] = {stage: links for stage, links in feeds_seen[0].items()
                          if all(seen.get(stage) == links for seen in feeds_seen[1:])}
    cache[t["uid"]] = found
    return found


def format_words(found: dict | None) -> str | None:
    """"24 teams in 6 groups of 4; the top two of each group and the 4 best third-placed sides reach the Last 16; then the
    quarter-finals, the semi-finals and the final (no third-place play-off)"."""
    if not found:
        return None
    rounds = [name for name in found["order"] if name != THIRD_PLACE]
    later = ", ".join(n.lower() if n != "Final" else "the final" for n in rounds[1:])
    first = rounds[0] if rounds[0].startswith("Last") else rounds[0].lower()
    if found["groups"]:
        per_group, thirds = found["through"]
        top = {1: "the winner", 2: "the top two", 3: "the top three"}.get(per_group, f"the top {per_group}")
        text = (f"{found['groups'] * found['group_size']} teams in {found['groups']} groups of {found['group_size']}; {top} of each group"
                + (f" and the {thirds} best third-placed sides" if thirds else "") + f" reach the {first}")
    else:
        text = f"a knockout from the {first}"
    return text + (f"; then {later}" if later else "") + (", and a third-place play-off" if found["third_place"] else " (no third-place play-off)") \
        + f" (as in {found['year']})"


def names(w, t: dict, rounds: dict[int, str], fixtures: list[dict]) -> dict[int, str]:
    """The round names with the knockout stages named from the shape (a stage only partly drawn keeps its true name)."""
    found = shape(w, t)
    if not found:
        return rounds
    return {**rounds, **{f["id"]: found["stages"][f["stage"]] for f in fixtures if f["stage"] in found["stages"]}}


def path(w, t: dict, f: dict) -> dict:
    """For a knockout game: what its winner reaches, how many wins from the final, and whom the winner meets next (the
    winner of the tie the bracket joins it with, or that side when it is through)."""
    found = shape(w, t)
    if not found or f["stage"] not in found["stages"] or found["stages"][f["stage"]] in ("Final", THIRD_PLACE):
        return {}
    order = [stage for stage, name in found["stages"].items() if name != THIRD_PLACE]
    order.sort(key=lambda s: found["order"].index(found["stages"][s]))
    at = order.index(f["stage"])
    nxt = order[at + 1]
    facts = {"what_the_winner_reaches": f"the {found['stages'][nxt].lower()}" if found["stages"][nxt] != "Final" else "the final",
             "wins_from_the_trophy": len(order) - at}
    rows = w.rows("select * from fixtures where competition_uid = :c and date between :s and :e order by date, id",
                  c=t["uid"], s=str(t["first"]), e=str(t["last"]))
    by_stage: dict[int, list[dict]] = defaultdict(list)
    for row in rows:
        by_stage[row["stage"]].append(row)
    slots = _slots(order, by_stage, found["feeds"])
    mine = slots.get(f["stage"], {}).get(frozenset((f["home_uid"], f["away_uid"])))
    links = found["feeds"].get(nxt)
    if mine is None or not links:
        return facts
    partner = next((b if a == mine else a for a, b in links if mine in (a, b)), None)
    other = next((tie for tie, slot in slots.get(f["stage"], {}).items() if slot == partner), None)
    if other is not None:
        tie = next(g for g in by_stage[f["stage"]] if frozenset((g["home_uid"], g["away_uid"])) == other)
        winner = _winner({"games": by_stage[f["stage"]]}, tie)
        facts["whom_the_winner_meets"] = (f"{w.name(winner)} (through from their tie against "
                                          f"{w.name(tie['away_uid'] if winner == tie['home_uid'] else tie['home_uid'])})" if winner
                                          else f"the winner of {w.name(tie['home_uid'])} v {w.name(tie['away_uid'])} ({tie['date']})")
    elif partner is not None and at > 0:  # that tie is not drawn yet: name the ties that feed it
        feeders = found["feeds"].get(f["stage"], [])
        before = {slot: tie for tie, slot in slots.get(order[at - 1], {}).items()}
        if partner <= len(feeders):
            ties = [before.get(slot) for slot in feeders[partner - 1]]
            if all(ties):
                said = []
                for pair in ties:
                    tie = next(g for g in by_stage[order[at - 1]] if frozenset((g["home_uid"], g["away_uid"])) == pair)
                    winner = _winner({"games": by_stage[order[at - 1]]}, tie)
                    said.append(w.name(winner) if winner else f"the winner of {w.name(tie['home_uid'])} v {w.name(tie['away_uid'])}")
                facts["whom_the_winner_meets"] = f"the winner of the {found['stages'][f['stage']].lower().rstrip('s')} between {said[0]} and {said[1]}"
    return facts


def _slots(order: list[int], by_stage: dict[int, list[dict]], feeds: dict[int, list[tuple]]) -> dict[int, dict[frozenset, int]]:
    """Each tie's place in the bracket, round by round: the first knockout round by the game's order of ties; a later
    round's ties by the places of the ties their two sides came through (drawn late, their ids do not follow the bracket)."""
    slots: dict[int, dict[frozenset, int]] = {}
    for n, stage in enumerate(order):
        ties = _ties({"games": by_stage.get(stage, [])})
        if n == 0:
            slots[stage] = {frozenset((tie["home_uid"], tie["away_uid"])): k for k, tie in enumerate(ties, 1)}
            continue
        before, links = order[n - 1], feeds.get(stage)
        if not links:
            break
        came = {}  # side -> the place of the tie it came through
        for pair, slot in slots.get(before, {}).items():
            for side in pair:
                came[side] = slot
        slots[stage] = {}
        for tie in ties:
            key = tuple(sorted((came.get(tie["home_uid"]), came.get(tie["away_uid"])), key=lambda s: s or 0))
            if key in links:
                slots[stage][frozenset((tie["home_uid"], tie["away_uid"]))] = links.index(key) + 1
    return slots
