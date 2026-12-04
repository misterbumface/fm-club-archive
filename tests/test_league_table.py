"""League tables: sides level on points (4 Dec 2026)."""
from app.services.world_queries import table_from


def game(home, away, hg, ag):
    return {"home_uid": home, "away_uid": away, "home_goals": hg, "away_goals": ag}


def test_a_head_to_head_league_splits_sides_level_on_points_by_their_games():
    """Barcelona and Real Madrid had 79 points each in 2061/62; Barcelona won the head-to-head and the title, and the
    archive put Madrid first on goal difference."""
    games = [game(1, 2, 1, 1), game(2, 1, 1, 0),  # 2 beat 1 over their two games
             game(1, 3, 9, 0), game(3, 1, 0, 9), game(2, 3, 0, 0), game(3, 2, 0, 0),
             game(1, 4, 0, 0), game(4, 1, 1, 0), game(2, 4, 1, 1), game(4, 2, 1, 1)]
    by_goals = table_from(games)
    assert [r["points"] for r in by_goals[:2]] == [8, 8]
    assert [r["team_uid"] for r in by_goals[:2]] == [1, 2]
    assert [r["team_uid"] for r in table_from(games, head_to_head=True)[:2]] == [2, 1]


def test_head_to_head_waits_until_the_pair_has_met_home_and_away():
    games = [game(1, 2, 0, 1), game(1, 3, 5, 0), game(3, 2, 0, 0), game(4, 1, 0, 0)]  # 1 and 2 on 4 points, one meeting
    assert [r["team_uid"] for r in table_from(games, head_to_head=True)[:1]] == [1]
