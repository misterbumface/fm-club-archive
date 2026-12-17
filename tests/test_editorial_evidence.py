from datetime import date

import pytest

from app.services import article_writer as aw, editorial_evidence as ee, fact_check, outlets
from app.services.story_leads import Lead
from tests.test_outlets import _lead, fake_ai  # noqa: F401
from tests.test_story_leads_now import _season
from tests.test_world_pages import app, small_world, CHELSEA  # noqa: F401

DAY = date(2064, 12, 6)
LIE = "It was their first win of December, a victory that felt more like a reprieve than a triumph."


def notebook():
    return dict(
        story=dict(
            kind="club report",
            date=str(DAY),
            facts=dict(
                home="Chelsea",
                competition="League",
                home_league_season="10 league games unbeaten since the last defeat.",
            ),
        ),
        recent_results=[
            dict(
                day=str(DAY),
                team="Chelsea",
                venue="home",
                outcome="win",
                scope="league",
                competition="League",
                result="Chelsea 2-0 Leicester City",
            ),
            dict(
                day="2064-12-02",
                team="Chelsea",
                venue="away",
                outcome="win",
                scope="league",
                result="Stoke City 0-3 Chelsea",
                competition="League",
            ),
        ],
    )


def test_december_and_pressure():
    n = notebook()
    (calendar,) = ee.review(LIE, n)
    assert calendar.verdict == "wrong" and "Stoke City 0-3 Chelsea" in calendar.truth
    assert not list(ee.review("It felt more like a reprieve than a triumph.", n))
    assert not list(ee.review("It felt like a reprieve after they survived two late penalties.", n))
    assert not list(ee.review("It was not their first win of December.", n))
    n["recent_results"][1]["scope"] = "cup"
    assert next(ee.review("Their first league win in December.", n)).verdict == "unsupported"
    n["recent_results"][0]["recorded_results_since"] = "2064-12-01"
    assert not list(ee.review("Their first league win in December.", n))
    assert next(ee.review("Their first win this month.", n)).verdict == "wrong"
    assert next(ee.review("Their first win in December 2063.", n)).verdict == "unsupported"
    assert next(ee.review("Their first win in December.", {})).verdict == "unsupported"


def test_recall_requires_a_subject():
    lead = Lead(
        "club_report", "Chelsea v Leicester", DAY, 30, refs=["match:2064-12-06:630:673", "club:630", "club:673"]
    )
    assert not ee.topical(lead, ["club:630", "club:999"])
    assert ee.topical(lead, ["club:630", "club:673"])
    assert ee.topical(lead, [lead.refs[0]])


def test_as_of_results(small_world):
    _season(small_world)
    with small_world.connect() as c:
        rows = ee.recent_results(c, [CHELSEA], date(2063, 8, 31))
        assert rows[0]["day"] == "2063-08-31" and rows[0]["outcome"] == "win"
        assert "Liverpool" in rows[0]["result"]
        assert rows[0] not in ee.recent_results(c, [CHELSEA], date(2063, 8, 30))


def test_review_even_when_extractor_misses_both_times(small_world, monkeypatch):
    draft = dict(headline="Chelsea win", standfirst=LIE, body="Chelsea won.")
    monkeypatch.setattr(fact_check, "claims", lambda *a: [])
    monkeypatch.setattr(aw, "_ask", lambda *a: draft)
    assert aw._fact_checked("local", "", "", notebook(), draft, _lead(), DAY)["standfirst"] == ""
    draft.update(headline=LIE, standfirst="")
    assert aw._fact_checked("local", "", "", notebook(), draft, _lead(), DAY)["headline"] == _lead().headline


def test_column_editor_catches_unfounded_reaction(small_world, fake_ai, monkeypatch):
    claim = "The board issued an ultimatum."
    draft = dict(headline="A cup final", standfirst="", body="Liverpool won. " + claim)
    rounds = [[dict(sentence=claim, kind="pressure")], []]
    monkeypatch.setattr(fact_check, "claims", lambda *a: rounds.pop(0))
    fake_ai += [draft, draft]
    assert aw.write_article(outlets.ensure_outlets()[0], _lead(), date(2063, 9, 3), "brief")["body"] == "Liverpool won."


@pytest.mark.parametrize(
    "line",
    [
        "Inter's form is ominous.",
        "Juventus will not go away quietly.",
        "The entire city was furious.",
        "The manager is under pressure.",
        "It felt more like a reprieve than a triumph.",
        "The supporters should demand his resignation.",
        "It was a bloody disgrace.",
    ],
)
def test_editor_leaves_voice_alone(line):
    assert not fact_check.attributable("pressure", line, {})
    assert not list(ee.review(line, notebook()))


def test_drought_requires_a_counterexample():
    n = notebook()
    n["recent_results"] = n["recent_results"][1:]
    for sentence in (
        "Chelsea hasn't won in December.",
        "Chelsea haven’t won this month.",
        "Chelsea are winless in December 2064.",
    ):
        (f,) = ee.review(sentence, n)
        assert f.verdict == "wrong" and "Stoke City" in f.truth
    for sentence in (
        "Chelsea haven't won at home in December.",
        "Chelsea haven't won in December 2063.",
        "Leicester haven't won in December.",
        "Chelsea haven't won in the cup in December.",
        "Leicester are searching for their first win of December.",
    ):
        assert not list(ee.review(sentence, n))
    assert not list(ee.review("Chelsea haven't won in December.", {}))


def test_table_gap_in_opinion():
    n = notebook()
    n["story"]["facts"]["table_top"] = [
        f"{i}. {name}: {points} points from 13 games"
        for i, (name, points) in enumerate([("Inter", 32), ("Juventus", 31), ("Fiorentina", 31), ("Lazio", 25)], 1)
    ]
    (f,) = ee.review("Inter look ominous and the gap to fourth is already five points.", n)
    assert f.verdict == "wrong" and "Lazio 25" in f.truth
    assert not list(ee.review("The gap to fourth is six points.", n))
    assert not list(ee.review("The gap to fourth is seven points.", n))


def test_delayed_derby_and_player_story_use_game_day(small_world):
    from tests.test_story_leads_now import SCORER
    from tests.test_world_pages import ARSENAL

    _season(small_world)
    day, friday = date(2063, 8, 24), date(2063, 9, 3)
    ref = f"match:{day}:{CHELSEA}:{ARSENAL}"
    for kind in ("derby", "big_win", "promised_report", "giant_killing", "performance", "sending_off", "tie_report"):
        lead = Lead(kind, "Chelsea", day, 50, {"home_place_now": "Friday's table"}, [f"person:{SCORER}", ref])
        assert aw._as_of(lead, friday) == day
    with small_world.connect() as c:
        facts = ee.match_facts(c, lead, day)
        assert "9 points from 3 games" in facts["home_place_now"]
        assert "6 points from 2 games" in facts["home_place_before_matchday"]
        clubs = [f"club:{CHELSEA}"]
        games = ["2063-08-24: Chelsea 1-0 Arsenal, Chelsea won"]
        split = ee.competition_split(c, clubs, games, day)
        assert next(iter(split.values()))[0]["fixture_id"] == aw._game(c, lead)["id"]
        assert not ee.competition_split(c, clubs, games, date(2063, 8, 23))
        assert aw._game(c, lead)
        claim = dict(team="Chelsea", kind="place", points=9)
        assert fact_check.Checker(c, day).check(claim).verdict == "right"
        assert fact_check.Checker(c, friday).check(claim).verdict == "wrong"
    lead.kind = "club_preview"
    assert aw._as_of(lead, friday) == friday
    lead.kind = "league_round"
    assert aw._as_of(lead, friday) == friday


def test_season_cutoff_shared_by_writer_and_checker(small_world):
    from app.models import world
    from app.services import archive_questions
    from tests.test_story_leads_now import SCORER, LEAGUE

    _season(small_world)
    with small_world.begin() as c:
        day = date(2063, 8, 24)
        later = date(2063, 9, 3)
        c.execute(world.WorldSave.__table__.update().values(game_date=later))
        c.execute(world.WorldPlayerSeason.__table__.update().values(as_of=later))
        checker = fact_check.Checker(c, day)
        claim = dict(kind="player_season", player="Sam Scorer", competition="league", goals=3)
        assert checker.check(claim).verdict == "unknown"
        table = world.WorldMatchPlayer.__table__
        blank = {col.name: 0 for col in table.columns if not col.nullable}
        for fid, home in c.exec_driver_sql(
            "select id,home_uid from fixtures where competition_uid=? and ? in (home_uid,away_uid) and date between '2063-08-01' and '2063-08-24'",
            (LEAGUE, CHELSEA),
        ).all():
            c.execute(
                table.insert(),
                [
                    dict(
                        blank,
                        fixture_id=fid,
                        seq=i,
                        side=int(home != CHELSEA),
                        person_uid=SCORER if i == 0 else i,
                        played=1,
                        goals=int(i == 0),
                        minute_on=0,
                        as_of=later,
                    )
                    for i in range(11)
                ],
            )
        assert checker.check(claim).verdict == "right"
        assert fact_check.Checker(c, later).check(claim).verdict == "wrong"
        assert archive_questions.Archive(c, day)._player("Sam Scorer")["his_season"][0]["goals"] == 3


def test_world_boundary_for_newspaper(small_world, fake_ai, monkeypatch):
    def answer(model, key, messages, *args, **kwargs):
        prompt = messages[0]["content"]
        assert "journalist inside this football world" in prompt and "only source of facts" not in prompt
        assert "2063-09-03" in prompt
        return dict(headline="A cup final", standfirst="", body="Liverpool won."), []

    monkeypatch.setattr(aw, "request_with_questions", answer)
    aw.write_article(outlets.ensure_outlets()[0], _lead(), date(2063, 9, 3), "brief")
