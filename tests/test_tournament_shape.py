"""A tournament's shape from its last editions (22 Nov 2026): round names, the format and the bracket path."""

from datetime import date, timedelta

from app.services import tournament_shape as ts


def _game(fid, day, stage, home, away, hg=None, ag=None):
    return {"id": fid, "date": str(day), "stage": stage, "home_uid": home, "away_uid": away, "home_goals": hg, "away_goals": ag,
            "home_goals_after_extra_time": None, "away_goals_after_extra_time": None, "home_penalties": None, "away_penalties": None}


def _edition(year, first_id, played=True):
    """Two groups of four, then a bracket: semi-finals join the quarter-finals (1, 3) and (2, 4); the home side wins."""
    d, games, n = date(year, 6, 1), [], first_id
    for stage, teams in ((900, (1, 2, 3, 4)), (901, (5, 6, 7, 8))):
        for a, b in ((0, 1), (2, 3), (0, 2), (1, 3), (0, 3), (1, 2)):
            games.append(_game(n, d, stage, teams[a], teams[b], 1, 0))
            n += 1
    quarters = [(1, 6), (5, 2), (3, 8), (7, 4)]  # winners 1, 5, 3, 7
    for k, (h, a) in enumerate(quarters):
        games.append(_game(n + k, d + timedelta(days=10), 910, h, a, *((1, 0) if played else (None, None))))
    if played:
        games += [_game(n + 10, d + timedelta(days=14), 911, 1, 3, 1, 0), _game(n + 11, d + timedelta(days=14), 911, 5, 7, 1, 0),
                  _game(n + 20, d + timedelta(days=18), 912, 1, 5, 1, 0)]
    return games


class _World:
    def __init__(self, games, editions):
        self.games, self.editions = games, editions

    def rows(self, sql, **kw):
        if "competition_editions" in sql:
            return [e for e in self.editions if e["year"] < kw["y"]][: kw["n"]]
        return sorted((g for g in self.games if kw["s"] <= g["date"] <= kw["e"]), key=lambda g: (g["date"], g["id"]))

    def name(self, uid):
        return f"Side {uid}"


def test_the_shape_names_rounds_gives_the_format_and_the_path():
    past = _edition(2060, 1)
    now = _edition(2064, 100, played=False)
    w = _World(past + now, [{"year": 2060, "decided_on": str(date(2060, 6, 19))}])
    t = {"uid": 1, "year": 2064, "first": date(2064, 6, 1), "last": date(2064, 6, 30)}
    found = ts.shape(w, t)
    assert found["order"] == ["Quarter-finals", "Semi-finals", "Final"] and found["feeds"][911] == [(1, 3), (2, 4)]
    assert ts.format_words(found).startswith("8 teams in 2 groups of 4; the top 4 of each group reach the quarter-finals")
    quarter = next(g for g in now if g["stage"] == 910 and g["home_uid"] == 1)
    assert ts.path(w, t, quarter) == {"what_the_winner_reaches": "the semi-finals", "wins_from_the_trophy": 3,
                                      "whom_the_winner_meets": "the winner of Side 3 v Side 8 (2064-06-11)"}
    assert ts.names(w, t, {}, [quarter]) == {quarter["id"]: "Quarter-finals"}
