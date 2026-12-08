from app.services.story_leads import _cup_stage


def _game(uid, day, stage, home, away):
    return {"id": uid, "date": day, "stage": stage, "home_uid": home, "away_uid": away, "competition_uid": 7}


GAMES = [_game(1, "2064-08-13", 10, 1, 2), _game(2, "2064-08-13", 10, 3, 4), _game(3, "2064-08-13", 10, 5, 6),
         _game(4, "2064-08-13", 10, 7, 8), _game(5, "2064-08-27", 11, 2, 3), _game(6, "2064-08-27", 11, 5, 8),
         _game(7, "2064-09-23", 12, 2, 5)]


class _W:
    def __init__(self, final_day):
        self.final_day = final_day

    def rows(self, sql, **k):
        if "decided_on = :d" in sql:
            return [{"1": 1}] if k["d"] == self.final_day else []
        if "max(decided_on)" in sql:
            return [{"d": "2064-03-15"}]
        return [g for g in GAMES if k["s"] < g["date"] <= k["d"]]


def test_a_cup_win_before_the_final_says_its_round_and_that_no_cup_is_won():
    # 8 Dec 2026: "One-nil, and the cup is Shrewsbury's", of a third-round game
    assert _cup_stage(_W(None), GAMES[6], "cup") == {
        "the_final": "no: the winner has won no cup; the competition goes on", "round": "round 3 of this season's competition"}
    assert _cup_stage(_W(None), GAMES[4], "cup")["round"] == "round 2 of this season's competition"


def test_the_final_takes_the_cup_and_a_national_team_game_says_nothing():
    assert _cup_stage(_W("2064-09-23"), GAMES[6], "cup") == {"the_final": "yes: the winner takes the cup"}
    assert _cup_stage(_W(None), GAMES[6], "national_teams") == {}
    assert "round" not in _cup_stage(_W(None), GAMES[6], "continental")
