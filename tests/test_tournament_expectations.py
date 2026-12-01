"""A tournament's favourites and outsiders by the archive's own reckoning of the squads (22 Nov 2026)."""

from datetime import date

from app.services import firepower, tournament_expectations as te
from app.services.story_leads import Lead


class _World:
    def __init__(self, teams):
        self.c, self.teams = None, teams

    def rows(self, sql, **_):
        return [{"team": t} for t in self.teams]

    def name(self, uid):
        return f"Side {uid}"

    def beats_for(self, *uids, competition_uid=None):
        return set()


def _game(fid, home, away, hg, ag):
    return {"id": fid, "date": "2064-07-01", "home_uid": home, "away_uid": away, "home_goals": hg, "away_goals": ag,
            "home_penalties": None, "away_penalties": None, "home_goals_after_extra_time": None, "away_goals_after_extra_time": None}


def test_a_favourite_out_to_a_weak_side_and_an_outsider_in_the_last_four(monkeypatch):
    monkeypatch.setattr(firepower, "strength", lambda c, team: {"overall": 200 - team})  # side 1 the strongest of 16
    w = _World(range(1, 17))
    t = {"uid": 9, "first": date(2064, 6, 10), "last": date(2064, 7, 14)}
    assert te.standing(te.ranking(w, t)[1]) == "the strongest squad at the tournament"
    games = [_game(1, 2, 12, 0, 1), _game(2, 14, 5, 2, 1), _game(3, 1, 3, 1, 0), _game(4, 3, 16, 3, 0)]
    rounds = {1: "Round of 16", 2: "Quarter-final", 3: "Quarter-final", 4: "Group A"}
    leads = te.shocks(w, t, "Euro 2064", 5.0, rounds, games, Lead)
    assert [lead.headline for lead in leads] == ["Euro 2064: Side 2, among the favourites, knocked out by Side 12",
                                                 "Euro 2064: outsiders Side 14 into the last four"]
    assert "not the federation's words" in leads[0].facts["whose_reckoning"] and "200" not in leads[0].facts["the_losers"]


def test_a_round_only_partly_drawn_is_not_the_final():
    """22 Nov 2026: with only Spain v Romania drawn of the Euro's quarter-finals, the archive called it the final."""
    from app.services import world_queries as q

    def game(i, home, away):
        return {"id": i, "home_uid": home, "away_uid": away, "date": f"2064-06-{10 + i // 10:02d}"}

    groups = [[game(n * 10 + k, n * 4 + a, n * 4 + b) for k, (a, b) in enumerate(((1, 2), (3, 4), (1, 3), (2, 4), (1, 4), (2, 3)))] for n in range(4)]
    last16 = [game(50 + k, 100 + 2 * k, 101 + 2 * k) for k in range(8)]
    quarter = [game(60, 100, 102)]
    names = [r["name"] for r in q.round_names([*groups, last16, quarter])]
    assert names[-2:] == ["Last 16", "Quarter-finals"] and names[0] == "Group A"
    finished = [game(70, 100, 104)]
    assert [r["name"] for r in q.round_names([last16[:4], [game(61, 100, 102), game(62, 104, 106)], finished])] == \
        ["Quarter-finals", "Semi-finals", "Final"]


def test_no_workings_in_the_paper():
    """22 Nov 2026: "their best eleven rates 169 of 200 ... by the reckoning of the squads. This is breaking the 4th wall"."""
    from app.services.story_writer import workings

    assert "200" not in te.standing({"rank": 6, "of": 24, "rating": 169.0})
    assert workings("By the reckoning of the squads, Belgium's best eleven rates 169 of 200.")
    assert workings("The archive's numbers favour Spain.")
    assert not workings("On paper Belgium have the stronger squad, and a day of reckoning awaits Germany.")


def test_the_tournaments_top_scorer_must_be_the_leader():
    """23 Nov 2026: "England have the tournament's top scorer in Matt Allen" (4 goals; Jake Woolley had 7)."""
    from app.services.story_writer import absence_faults

    notebook = {"home": "Belgium", "away": "England",
                "the_tournaments_top_scorers": ["Jake Woolley (England) 7", "Eloi (Spain) 5", "Matt Allen (England) 4"]}
    wrong = absence_faults("England have the tournament's top scorer in Matt Allen.", notebook)
    assert wrong and "Jake Woolley" in wrong[0]
    assert absence_faults("England have the tournament's top scorer in Jake Woolley.", notebook) == []


def test_a_players_count_must_match_his_line():
    """23 Nov 2026: "Allen has six games, five goals" where his line said 5 games, 4 goals."""
    import json

    from app.services.story_writer import player_count_faults

    facts = json.dumps({"our_players": ["Matt Allen (Chelsea, England): 5 games, 342 minutes, 4 goals, rated 7.58",
                                        "Ken Myers (Chelsea, England): 4 games, 290 minutes, rated 6.90"]})
    assert len(player_count_faults("Allen has six games, five goals and a rating of 7.58.", facts)) == 2
    assert player_count_faults("Allen has 5 games and 4 goals. Myers has four games.", facts) == []
    assert player_count_faults("Allen and Myers have nine games between them.", facts) == []  # two men: not pinned
    assert player_count_faults("Allen scored two goals in the semi-final.", facts) == []  # one game, not his total
    assert player_count_faults("Allen has five goals at the tournament.", facts)
    assert player_count_faults("Allen has scored 13 league goals in 23 games this season.", facts) == []  # another count
    assert player_count_faults("The leader, Woolley, is on seven goals, and Allen has four.", facts) == []  # the seven is not his
