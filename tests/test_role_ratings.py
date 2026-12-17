from datetime import date

from app.services import role_ratings as rr
from app.services.fm_tactics import ROLES


def test_role_dictionary_and_forward_measures():
    assert set(rr.ROLE) == {name for name, _ in ROLES.values()}
    assert "dribbles" not in rr.measures("Advanced Forward", "Attack")
    assert "conversion" in rr.measures("Complete Forward", "Attack")
    assert "key_passes" in rr.measures("Complete Forward", "Support")
    assert rr.measures("Complete Forward", None) != rr.measures("Complete Forward", "Support")
    assert rr.measures("Goalkeeper", "Defend") == rr.KEEP


def test_rates_use_total_attempts_and_covered_minutes():
    games = [dict(mins=45, shots=1, shots_on_target=1, goals=1), dict(mins=90, shots=9, shots_on_target=3, goals=1)]
    row = rr.summarize(games, rr.FINISH)
    assert row["conversion"] == 20 and row["on_target_pct"] == 40
    assert row["goals"] == 180 / 135
    assert rr.summarize([dict(mins=90, shots=0, shots_on_target=0, goals=0)], rr.FINISH)["conversion"] is None


def test_comparison_widens_without_mixing_player_minutes(monkeypatch):
    def game(uid, job, league=1):
        return dict(
            uid=uid,
            team=uid,
            name=str(uid),
            club="Club",
            competition="League",
            league_id=league,
            role="Inside Forward",
            duty=job,
            shots=30,
            goals=uid,
            shots_on_target=uid,
            mins=90,
        )

    games = [game(i, "Attack") for i in range(1, 11)] + [game(i, None) for i in range(11, 21)]
    games += [game(1, None), dict(game(1, None), role=None)] + [game(i, None, 2) for i in range(1, 7)]
    monkeypatch.setattr(rr.q, "_rows", lambda *a, **kw: games)

    def board(league):
        return rr.board(
            None,
            {"league": league, "minimum": 90},
            "",
            "",
            [{"uid": 1}],
            "striker",
            date(2064, 1, 1),
            date(2064, 6, 1),
            180,
        )

    data = board(1)
    assert data["known"] == 21 and data["coverage"] == 22
    rows = [r for r in data["rows"] if r["uid"] == 1]
    assert len(rows) == 1 and rows[0]["minutes"] == 180
    rows = rows[0]["parts"]
    assert len(rows) == 2 and all(r["minutes"] == 90 for r in rows)
    assert rows[0]["benchmark"] == "Role across duties" and rows[0]["peers"] == 20
    assert rows[0]["bench"]["goals"]["elite"] == 19.5
    local = board(2)
    assert local["local_only"] and local["rows"][0]["parts"][0]["score_peers"] == 6
    assert local["rows"][0]["parts"][0]["bench"] == rows[0]["bench"]


def test_weight_uses_minutes_and_checks_eligibility_after_combining():
    def spell(team, minutes, score):
        return dict(
            team=team,
            uid=1,
            league_id=2,
            club="Club",
            name="Forward",
            competition="League",
            minutes=minutes,
            score=score,
            shots=1,
            starts=1,
            role="Complete Forward",
            metrics=rr.FINISH,
        )

    result, other = rr.combine([spell(1, 360, 60), spell(1, 180, 90), spell(2, 180, 100)], 450, 20)
    assert (
        len(result) == 1 and result[0]["role_scores"]["Complete Forward"]["value"] == 70 and result[0]["minutes"] == 540
    )
    assert len(other) == 1 and "score" not in other[0]
    assert not {"rank", "score"} & result[0].keys()
    split = [spell(1, 360, 60), dict(spell(1, 180, 90), role="Advanced Forward")]
    assert rr.combine(split, 450, 20)[0][0]["role_scores"] == {}
    assert rr.combine([spell(1, 449, 70)], 90, 20)[0][0]["role_scores"] == {}
    assert rr.combine([spell(1, 450, 70)], 90, 20)[0][0]["role_scores"]["Complete Forward"]["value"] == 70


def test_one_missing_role_can_use_verified_balance_without_splitting():
    snap = {"starts": 2, "subs": 1, "gaps": {"progressive_passes": (2, 7), "xa": (2, 0.3)}}
    games = [
        dict(mins=90, shots=1, progressive_passes=2, xa=0.1, snapshot=snap),
        dict(mins=90, shots=0, snapshot=snap),
        dict(minute_on=60, mins=30, shots=0, snapshot=snap),
    ]
    metrics = ("progressive_passes", "xa")
    part = rr.summarize(games[:2], metrics)
    assert part["recovered"] == [] and part["progressive_passes"] == 2 and part["covered"]["xa"] == 90
    other = rr.summarize(games[1:], metrics)
    assert other["recovered"] == ["progressive_passes"] and other["progressive_passes"] == 5.25
    assert other["xa"] is None and other["minutes"] == 120 and other["starts"] == 1
    assert rr.summarize(games, metrics)["recovered"] == list(metrics)
    games[1].pop("snapshot")
    assert not rr.summarize(games, metrics)["recovered"]


def test_context_rates_are_directional_and_weighted_by_coverage():
    row = dict(goals=2, offsides=3, covered={"goals": 180, "offsides": 90})
    rr.score(row, {"goals": [0, 1], "offsides": [1, 2]})
    assert row["percentiles"] == {"goals": 100, "offsides": 0}
    assert row["score"] == 100 * 180 / (180 + 90 / 4)
    assert "sprints" in rr.measures("Pressing Forward", "Attack")
    assert "fouls_drawn" in rr.measures("Winger", "Support")
    assert "losses_per_100_passes" in rr.measures("Deep Lying Playmaker", "Support")


def test_stored_average_has_priority_over_estimate(monkeypatch):
    monkeypatch.setattr(rr.q, "_rows", lambda *args, **kw: [dict(uid=1, team=2, lid=3, av=6.9, apps=12)])
    row = dict(uid=1, team=2, league_id=3, score=70)
    data = dict(end=date(2064, 12, 9), rows=[row], provisional=[])
    rr.season_averages(None, data, {(1, 2, 3): dict(minutes=1440, rated=16, rating_total=1148)})
    assert row["season_avg"] == 7.18 and row["fm_verified"] and row["score"] == 70
    rr.season_averages(None, data, {})
    assert row["season_avg"] == 6.9 and not row["fm_verified"]


def test_fixed_duty_merges_minutes_without_changing_the_opening_plan(monkeypatch):
    assert set(rr.SINGLE_DUTY) <= set(rr.ROLE)
    for name in ("Advanced Forward", "Shadow Striker", "Raumdeuter"):
        g = dict(role=name, duty=None)
        rr.resolve_duty(g)
        assert g["duty"] == "Attack" and g["recorded_duty"] is None
    for name in ("Complete Forward", "Central Defender", "Inside Forward", "Sweeper Keeper", "Winger"):
        g = dict(role=name, duty=None)
        rr.resolve_duty(g)
        assert g["duty"] is None
    g = dict(role="Raumdeuter", duty="Support")
    rr.resolve_duty(g)
    assert g["duty"] == "Support"
    base = dict(
        uid=1,
        team=2,
        league_id=3,
        role="Raumdeuter",
        shots=3,
        shots_on_target=1,
        goals=1,
        offsides=0,
        name="Example",
        club="Club",
        competition="League",
    )
    games = [dict(base, duty="Attack", mins=111), dict(base, duty=None, mins=118)]
    monkeypatch.setattr(rr.q, "_rows", lambda *a, **kw: games)
    d = rr.board(
        None,
        {"league": 3, "minimum": 90},
        "",
        "",
        [{"uid": 3}],
        "wing",
        date(2064, 7, 1),
        date(2064, 12, 9),
        180,
        duty="Attack",
    )
    (part,) = d["parts"]
    assert (part["minutes"], part["recorded_minutes"], part["derived_minutes"]) == (229, 111, 118)


def test_season_claim_requires_measured_minutes_for_each_stat():
    part = dict(covered={"goals": 900, "xa": 899}, goals=0, xa=1, in_season=True)
    r = dict(minutes=900, season_minutes=1000, parts=[part])
    rr.evidence_scope(r)
    assert r["season_claim_allowed"] and part["season_measures"] == ["goals"]
    for measured, total in [(696, 934), (900, None), (1001, 1000)]:
        row = dict(r, minutes=measured, season_minutes=total, parts=[dict(part, covered={"goals": measured})])
        rr.evidence_scope(row)
        assert not row["season_claim_allowed"] and not row["parts"][0]["season_measures"]
    part["in_season"] = False
    rr.evidence_scope(r)
    assert r["coverage_pct"] is None and not r["season_claim_allowed"]


def test_thin_keeper_has_raw_evidence_but_no_rating(monkeypatch):
    g = dict(
        uid=1,
        team=2,
        league_id=3,
        role="Goalkeeper",
        duty=None,
        mins=90,
        name="Keeper",
        club="Club",
        competition="League",
        faced=2,
        xg_on_target_faced=0.5,
        goals_conceded=1,
    )
    monkeypatch.setattr(rr.q, "_rows", lambda *a, **kw: [dict(g) for _ in range(7)])
    d = rr.board(
        None, {"league": 3, "minimum": 450}, "", "", [{"uid": 3}], "keeper", date(2064, 7, 1), date(2064, 12, 9), 180
    )
    (r,) = d["rows"]
    (p,) = r["parts"]
    assert (p["shots"], p["conceded"], p["expected"]) == (14, 7, 3.5)
    assert not r["role_scores"] and "percentiles" not in p and p["xg_gap_per_100"] is None
