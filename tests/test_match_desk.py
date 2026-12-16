from app.services.match_desk import compose

TEAMS = ["Athletic", "United"]


def game(score, goals=(), **kwargs):
    f = dict(id=33, date="2064-01-02", home_uid=100, away_uid=101, home_goals=score[0], away_goals=score[1], **kwargs)
    return dict(fixture=f, goals=list(goals))


def goal(side, minute, uid=4, kind=0, added=0):
    return dict(side=side, minute=minute, added_time=added, kind=kind, scorer_uid=uid, name=f"Player {uid}")


def shot(outcome="goal", **kw):
    return dict(
        dict(
            seq=5,
            side=1,
            minute=90,
            added=2,
            xg=0.22,
            xg_ambiguous=False,
            outcome=outcome,
            person_uid=4,
            name="Player 4",
        ),
        **kw,
    )


def test_incomplete_results_and_unplayed_fixtures():
    assert compose(game([None, None]), TEAMS) is None
    d = compose(game([3, 0], [goal(0, 13)]), TEAMS)
    assert d["brief"] and not d["moments"] and d["chart"] is None
    assert "3–0" in d["title"]


def test_ordered_comeback_and_no_future_result():
    data = game([2, 3], [goal(1, 90, 8, added=4), goal(0, 5), goal(0, 19), goal(1, 50, 6), goal(1, 62, 7)])
    data["meetings"] = [dict(date="2064-02-01", home_uid=100, home_goals=9, away_goals=0)]
    d = compose(data, TEAMS)
    assert "2 goals down" in d["title"]
    assert d["moments"][-1]["minute"] == "90+4′" and not d["context"]
    assert d == compose(data, TEAMS)


def test_shootout_not_counted_as_goals():
    data = game(
        [0, 0],
        [goal(1, 95, kind=1), goal(0, 100, kind=2), goal(1, 120, kind=4)],
        home_goals_after_extra_time=1,
        away_goals_after_extra_time=1,
        home_penalties=2,
        away_penalties=4,
    )
    d = compose(data, TEAMS)
    assert "United win the shoot-out 4–2" == d["title"]
    assert "1–1" in d["lead"] and "extra time" in d["lead"]
    assert (
        len(d["moments"]) == 2 and "own goal" in d["moments"][0]["text"] and "penalty spot" in d["moments"][1]["text"]
    )


def test_replay_links_require_matching_goal_and_preserve_official_minute():
    entry = dict(
        kind="goal",
        order=12,
        score=[0, 1],
        side=1,
        minute="90+2'",
        goal_map={"steps": [dict(seq=5, name="Player 4", kind="shot")]},
    )
    data = game([0, 1], [goal(1, 90, added=3)])
    d = compose(data, TEAMS, [entry], [shot()])
    assert d["moments"][0]["watch"] == 12 and d["moments"][0]["minute"] == "90+3′"
    assert compose(data, TEAMS, [entry], [shot(person_uid=55)])["moments"][0]["watch"] is None


def test_xg_and_added_time():
    data = game([0, 0])
    attempts = [shot("saved", minute=45, added=4, xg=0.15), shot("missed", minute=46, added=0, xg=0.01)]
    chart = compose(data, TEAMS, shots=attempts)["chart"]
    assert chart["events"][0]["x"] < chart["events"][1]["x"]
    assert chart["totals"] == ["0.00", "0.16"]
    attempts[0]["xg_ambiguous"] = True
    assert compose(data, TEAMS, shots=attempts)["chart"] is None


def test_substitute_and_hat_trick():
    data = game([0, 3], [goal(1, 65), goal(1, 80), goal(1, 90, kind=2)])
    data["game_report"] = dict(
        sides=[None, dict(players=[dict(person_uid=4, played=True, name="Player 4", minute_on=60)])]
    )
    d = compose(data, TEAMS)
    assert "hat-trick" in d["title"]
    assert "came on at 60" in d["moments"][0]["text"]
    assert "completed a hat-trick from the penalty spot" in d["moments"][-1]["text"]
