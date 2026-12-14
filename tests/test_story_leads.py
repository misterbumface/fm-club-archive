# ruff: noqa: F811  (pytest fixtures imported from test_world_pages)
"""The story finder (docs/media-plan.md), on the small world of the page tests."""

import pytest
from datetime import date

from app.models import world
from app.services.story_leads import SCOUT_VIEWS, find_leads
from tests.test_world_pages import AS_OF, CHELSEA, FA_CUP, LEAGUE, LIVERPOOL, MYERS, SPURS, _fixture, app, small_world  # noqa: F401


def _prepare(engine):
    with engine.begin() as c:
        comps = world.WorldCompetition.__table__
        c.execute(comps.update().where(comps.c.fm_uid == LEAGUE).values(scope="league", nation_uid=765, level=1))
        c.execute(comps.update().where(comps.c.fm_uid == FA_CUP).values(scope="cup", nation_uid=765))
        # five earlier FA Cups won by others: Liverpool's 2063 win is its first
        c.execute(world.WorldEdition.__table__.insert(), [
            {"competition_uid": FA_CUP, "year": y, "season_label": f"{y - 1}/{str(y)[-2:]}", "decided_on": date(y, 5, 20)} for y in range(2055, 2060)])
        c.execute(world.WorldEditionPlace.__table__.insert(), [
            {"competition_uid": FA_CUP, "year": y, "place": 1, "team_uid": CHELSEA} for y in range(2055, 2060)])
        transfer = {"kind": 1, "fee_with_add_ons": 0}
        c.execute(world.WorldTransfer.__table__.insert(), [
            {**transfer, "person_uid": 1, "date": date(2060, 1, 1), "from_uid": SPURS, "to_uid": LIVERPOOL, "fee": 50_000_000},
            {**transfer, "person_uid": MYERS, "date": date(2063, 6, 1), "from_uid": SPURS, "to_uid": CHELSEA, "fee": 90_000_000}])
        c.execute(world.WorldFixture.__table__.insert(), [_fixture("2063-04-02", CHELSEA, SPURS, (8, 0), LEAGUE, 162)])


def test_the_finder_ranks_a_first_title_a_record_fee_and_a_big_win(small_world):
    _prepare(small_world)
    with small_world.connect() as c:
        leads = find_leads(c, date(2063, 3, 24), AS_OF)
    by_kind = {}
    for lead in leads:
        by_kind.setdefault(lead.kind, []).append(lead)

    cup = next(lead for lead in by_kind["title"] if lead.facts["competition"] == "English FA Cup")
    assert cup.headline == "Liverpool won for the first time: English FA Cup 2062/63"
    assert cup.facts["final"]["score"] == "2-1" and f"edition:{FA_CUP}:2063" in cup.refs and "nation:765" in cup.beats
    league = next(lead for lead in by_kind["title"] if lead.facts["competition"] == "English Premier Division")
    assert cup.score > league.score  # a first title is bigger news than a title with no history

    fee = by_kind["transfer"][0]
    assert "world record fee" in fee.facts["angles"] and fee.refs[0] == f"person:{MYERS}" and "transfers" in fee.beats
    assert by_kind["big_win"][0].facts["score"] == "8-0"
    assert len({lead.key for lead in leads}) == len(leads)


def test_the_scouts_report_a_teenager_with_a_great_ceiling_in_words_not_numbers(small_world):
    with small_world.begin() as c:
        c.execute(world.WorldPerson.__table__.insert(), [
            {"fm_uid": 77, "name": "Mark Webber", "birth_date": date(2046, 5, 26), "as_of": AS_OF, "team_uid": CHELSEA,
             "current_ability": 86, "potential_ability": 198},
            {"fm_uid": 78, "name": "Old Hand", "birth_date": date(2030, 1, 1), "as_of": AS_OF, "team_uid": CHELSEA,
             "current_ability": 120, "potential_ability": 190}])
    with small_world.connect() as c:
        leads = [lead for lead in find_leads(c, date(2063, 3, 24), AS_OF) if lead.kind == "scouting"]
    assert [lead.facts["player"] for lead in leads] == ["Mark Webber"]  # the 33-year-old is no prospect
    report = leads[0]
    assert report.facts["scout_view"] in SCOUT_VIEWS["behind, all promise"]  # his level in a scout's words, never the potential
    assert "age group" not in report.headline and "scouts_tags" not in report.facts
    assert "198" not in str(report.facts) and "86" not in str(report.facts)
    assert {"young", "home"} <= report.beats


def test_a_scout_rates_a_teenager_ahead_of_his_age_above_a_raw_one_with_a_higher_ceiling():
    from app.services.story_leads import scout_impression

    assert scout_impression(18, 130, 150) > scout_impression(17, 86, 198)
    assert scout_impression(15, 100, 198) > scout_impression(18, 130, 150)


def test_former_players_in_staff_jobs_make_appointments_and_where_now_features(small_world):
    stats = {"rated_appearances": 0, "assists": 0, "player_of_match": 0, "goals_conceded": 0, "clean_sheets": 0, "yellow_cards": 0,
             "red_cards": 0, "minutes": 0, "rating_total": 0, "as_of": AS_OF, "seq": 0, "substitute_appearances": 0}
    with small_world.begin() as c:
        c.execute(world.WorldPerson.__table__.insert(), [
            {"fm_uid": 90, "name": "Joe Haigh", "as_of": AS_OF, "staff_job": "Head of Youth Development", "staff_team_uid": CHELSEA,
             "staff_since": date(2046, 5, 8)},
            {"fm_uid": 91, "name": "New Coach", "as_of": AS_OF, "staff_job": "Manager", "staff_team_uid": LIVERPOOL,
             "staff_since": date(2063, 6, 1)}])
        c.execute(world.WorldPlayerSeason.__table__.insert(), [
            {**stats, "person_uid": 90, "team_uid": CHELSEA, "season_start": 2030 + i, "kind": 1, "league_uid": LEAGUE, "starts": 45,
             "goals": 45} for i in range(18)] + [
            {**stats, "person_uid": 91, "team_uid": CHELSEA, "season_start": 2040 + i, "kind": 1, "league_uid": LEAGUE, "starts": 30,
             "goals": 2} for i in range(10)])
    with small_world.connect() as c:
        leads = find_leads(c, date(2063, 3, 24), AS_OF)
    where = [lead for lead in leads if lead.kind == "where_now"]
    assert [lead.facts["person"] for lead in where] == ["Joe Haigh"]
    assert where[0].facts["now"] == "Head of Youth Development at Chelsea" and where[0].key == "where_now:person:90"
    appointed = [lead for lead in leads if lead.kind == "appointment"]
    assert [(lead.facts["person"], lead.facts["new_job"], lead.facts["at"]) for lead in appointed] == [("New Coach", "Manager", "Liverpool")]


def _match_player(fixture_id: int, side: int, seq: int, person: int | None, rating: float, **figures) -> dict:
    row = {name: 0 for name in world.MATCH_PLAYER_FIGURES}
    row.update(fixture_id=fixture_id, side=side, seq=seq, person_uid=person, played=1, rating=rating, distance=10_000.0, xg=0.0,
               xa=None, xg_faced=None, xg_on_target_faced=None, as_of=AS_OF)
    row.update(figures)
    return row


def test_match_reports_make_performance_sending_off_and_smash_and_grab_stories(small_world):
    from app.services import story_notebooks

    with small_world.begin() as c:
        comps = world.WorldCompetition.__table__
        c.execute(comps.update().where(comps.c.fm_uid == LEAGUE).values(scope="league", nation_uid=765, level=1, reputation=184))
        c.execute(world.WorldPerson.__table__.insert(), [
            {"fm_uid": 95, "name": "Spurs Keeper", "as_of": AS_OF}, {"fm_uid": 96, "name": "Hot Head", "as_of": AS_OF}])
        fixture_id = c.execute(world.WorldFixture.__table__.insert(),
                               _fixture("2063-04-12", SPURS, CHELSEA, (1, 0), LEAGUE, 162)).inserted_primary_key[0]
        c.execute(world.WorldMatchReport.__table__.insert(), {"fixture_id": fixture_id, "stadium": "Spurs Ground", "referee_name": "Wes Noble",
                                                             "player_of_the_match_uid": 95, "minutes": 90, "as_of": AS_OF})
        c.execute(world.WorldMatchTeam.__table__.insert(), [
            {"fixture_id": fixture_id, "side": 0, "team_uid": SPURS, "squad": 2, "passes": 300, "passes_completed": 200, "corners": 1,
             "woodwork": 0, "clear_cut_chances": 0, "fouls": 14, "yellow_cards": 2, "red_cards": 1, "as_of": AS_OF},
            {"fixture_id": fixture_id, "side": 1, "team_uid": CHELSEA, "squad": 1, "passes": 600, "passes_completed": 540, "corners": 12,
             "woodwork": 2, "clear_cut_chances": 4, "fouls": 6, "yellow_cards": 0, "red_cards": 0, "as_of": AS_OF}])
        c.execute(world.WorldMatchPlayer.__table__.insert(), [
            _match_player(fixture_id, 0, 0, 95, 9.2, passes=20, passes_completed=12, goals_conceded=0, xg_faced=2.6,
                          xg_on_target_faced=1.4),
            _match_player(fixture_id, 0, 1, 96, 6.1, goals=1, shots=2, shots_on_target=1, xg=0.3, red_cards=1, sent_off_minute=45,
                          added_time_off=1),
            _match_player(fixture_id, 1, 0, MYERS, 7.4, shots=22, shots_on_target=9, xg=2.6, key_passes=5, xa=0.83, assists=0)])
    with small_world.connect() as c:
        leads = find_leads(c, date(2063, 3, 24), AS_OF)
        facts = story_notebooks.match_report_facts(c, fixture_id)
    by_kind = {lead.kind: lead for lead in leads if lead.kind in ("performance", "sending_off", "smash_and_grab")}

    assert by_kind["performance"].facts["player"] == "Spurs Keeper" and by_kind["performance"].facts["player_of_the_match"]
    assert by_kind["sending_off"].facts["minute"] == "45+1'" and by_kind["sending_off"].facts["result"] == "won"
    assert by_kind["smash_and_grab"].facts["winner"] == "Tottenham" and by_kind["smash_and_grab"].facts["beaten_shots"] == 22
    assert f"match:2063-04-12:{SPURS}:{CHELSEA}" in by_kind["smash_and_grab"].refs
    assert facts["player_of_the_match"] == {"name": "Spurs Keeper", "team": "Tottenham", "rating": 9.2}
    assert facts["sent_off"] == [{"name": "Hot Head", "team": "Tottenham", "did": "1 goal", "minutes": "sent off 45+1'"}]
    assert facts["teams"][1]["possession"] == "73%" and facts["teams"][1]["hit_the_woodwork"] == 2
    assert facts["chances_missed"] == [{"name": "Ken Myers", "team": "Chelsea", "shots": 22, "expected_goals": 2.6}]
    # 14 Dec 2026: expected assists, and the keeper's expected goals prevented (on-target xG faced less goals conceded)
    assert facts["chance_creators"] == [{"name": "Ken Myers", "team": "Chelsea", "expected_assists": 0.83, "key_passes": 5, "assists": 0}]
    assert facts["goalkeepers"] == [{"name": "Spurs Keeper", "team": "Tottenham", "expected_goals_prevented": "+1.40", "goals_conceded": 0}]
    from app.services.article_writer import season_expected
    with small_world.begin() as c:  # two more games each: three games with the figures make a season line
        for n, day in enumerate(("2063-04-19", "2063-04-26")):
            fid = c.execute(world.WorldFixture.__table__.insert(), _fixture(day, SPURS, CHELSEA, (0, 2), LEAGUE, 162)).inserted_primary_key[0]
            c.execute(world.WorldMatchPlayer.__table__.insert(), [
                _match_player(fid, 0, 0, 95, 6.0, goals_conceded=2, xg_faced=1.0, xg_on_target_faced=0.6),
                _match_player(fid, 1, 0, MYERS, 7.0, xg=0.4, goals=1, xa=0.5, assists=1, key_passes=3)])
    with small_world.connect() as c:
        keeper = season_expected(c, 95, date(2063, 5, 1))
        creator = season_expected(c, MYERS, date(2063, 5, 1))
        assert season_expected(c, 96, date(2063, 5, 1)) is None  # one game: no season line
        assert season_expected(c, MYERS, date(2063, 4, 20)) is None  # two games by then
    assert keeper["games_with_these_figures"] == 3 and keeper["expected_goals_prevented"] == "-1.40" and keeper["goals_conceded"] == 4
    assert creator == {"games_with_these_figures": 3, "expected_goals": 3.4, "goals": 2, "expected_assists": 1.83, "assists": 2,
                       "key_passes": 11}



def test_the_papers_are_told_the_overused_phrases(app):
    from app.models.outlet import Outlet
    from app.models.world_soccer_article import WorldSoccerArticle
    from app.models.world_soccer_issue import WorldSoccerIssue
    from app.services import article_writer
    from app.extensions import db

    with app.app_context():
        outlet = Outlet(slug="t", name="T", voice="v", beats=[], byline="b")
        db.session.add(outlet)
        db.session.flush()
        issue = WorldSoccerIssue(outlet_id=outlet.id, edition_name="T", publication_date=AS_OF, knowledge_cutoff=AS_OF, status="published")
        db.session.add(issue)
        db.session.flush()
        for n in range(6):
            db.session.add(WorldSoccerArticle(issue_id=issue.id, headline=f"h{n}", body=f"Story {n}. He was simply a joy to watch again.",
                                              sort_order=n))
        db.session.commit()
        article_writer._overused_cache.clear()
        phrases = article_writer.overused_phrases()
    assert "far ahead of his age" in phrases and "simply a joy to" in phrases


def test_a_new_signing_is_no_scouting_report_and_a_seasons_figures_name_their_club(small_world):
    from tests.test_world_pages import ARSENAL

    stats = {"rated_appearances": 0, "assists": 0, "player_of_match": 0, "goals_conceded": 0, "clean_sheets": 0, "yellow_cards": 0,
             "red_cards": 0, "minutes": 0, "rating_total": 0, "as_of": AS_OF, "seq": 0, "substitute_appearances": 0}
    with small_world.begin() as c:
        c.execute(world.WorldPerson.__table__.insert(), [
            {"fm_uid": 77, "name": "Mark Webber", "birth_date": date(2046, 5, 26), "as_of": AS_OF, "team_uid": CHELSEA,
             "current_ability": 86, "potential_ability": 198},
            {"fm_uid": 79, "name": "Sascha Buechel", "birth_date": date(2046, 2, 10), "as_of": AS_OF, "team_uid": CHELSEA,
             "current_ability": 90, "potential_ability": 198}])
        c.execute(world.WorldPlayerSeason.__table__.insert(), [
            {**stats, "person_uid": 77, "team_uid": ARSENAL, "season_start": 2062, "kind": 1, "league_uid": None, "starts": 30, "goals": 3}])
        c.execute(world.WorldTransfer.__table__.insert(), [
            {"person_uid": 79, "date": date(2063, 6, 20), "kind": 1, "from_uid": ARSENAL, "to_uid": CHELSEA, "squad_uid": None,
             "fee": 5_600_000, "fee_with_add_ons": 5_600_000}])
    with small_world.connect() as c:
        leads = [lead for lead in find_leads(c, date(2063, 3, 24), AS_OF) if lead.kind == "scouting"]
    assert [lead.facts["player"] for lead in leads] == ["Mark Webber"]  # signed eleven days ago: a transfer story
    assert leads[0].facts["team"] == "Chelsea"
    assert leads[0].facts["his_season"]["by_club"] == [{"club": "Arsenal", "games": 30, "goals": 3}]  # not Chelsea's figures


def test_a_signing_of_this_year_is_scouted_as_a_signing_with_his_old_clubs_career(small_world):
    from app.services import article_writer
    from tests.test_world_pages import ARSENAL

    stats = {"rated_appearances": 0, "assists": 0, "player_of_match": 0, "goals_conceded": 0, "clean_sheets": 0, "yellow_cards": 0,
             "red_cards": 0, "minutes": 0, "rating_total": 0, "as_of": AS_OF, "seq": 0, "substitute_appearances": 0}
    with small_world.begin() as c:
        c.execute(world.WorldPerson.__table__.insert(), [{"fm_uid": 79, "name": "Sascha Buechel", "birth_date": date(2046, 2, 10), "as_of": AS_OF,
                                                          "team_uid": CHELSEA, "current_ability": 90, "potential_ability": 198}])
        c.execute(world.WorldPlayerSeason.__table__.insert(), [
            {**stats, "person_uid": 79, "team_uid": ARSENAL, "season_start": season, "kind": 1, "league_uid": None, "starts": games, "goals": goals}
            for season, games, goals in ((2061, 4, 0), (2062, 30, 3))])
        c.execute(world.WorldTransfer.__table__.insert(), [{"person_uid": 79, "date": date(2063, 3, 1), "kind": 1, "from_uid": ARSENAL,
                                                            "to_uid": CHELSEA, "squad_uid": None, "fee": 5_600_000, "fee_with_add_ons": 5_600_000}])
    with small_world.connect() as c:
        (lead,) = [lead for lead in find_leads(c, date(2063, 3, 24), AS_OF) if lead.kind == "scouting"]
        person = article_writer._person(c, 79, AS_OF)
    assert lead.facts["signed"] == "transfer from Arsenal on 2063-03-01, £5.6m"
    assert person["career_by_club"] == ["Arsenal 2061/62 to 2062/63: 34 games, 3 goals"]
    assert person["joined_club_now"] == "transfer from Arsenal on 2063-03-01, £5.6m"


def test_a_scouting_report_lists_the_games_he_was_in_and_those_he_sat_out(small_world):
    """Bähr had 23 minutes from the bench this season; the paper had him best on the pitch in a 2-1 over West Ham U21 that
    never happened (1 Nov 2026). The report lists his games, newest first, and his unused appearances; January is this season."""
    with small_world.begin() as c:
        c.execute(world.WorldTeam.__table__.insert(), [{"fm_uid": 6301, "club_uid": CHELSEA, "nation_uid": None, "name": "Chelsea U21", "age_limit": 21, "as_of": AS_OF},
                                                       {"fm_uid": 6302, "club_uid": 700, "nation_uid": None, "name": "Spurs U21", "age_limit": 21, "as_of": AS_OF}])
        c.execute(world.WorldPerson.__table__.insert(), [
            {"fm_uid": 77, "name": "Mark Webber", "birth_date": date(2046, 5, 26), "as_of": AS_OF, "team_uid": CHELSEA, "current_ability": 86, "potential_ability": 198}])
        c.execute(world.WorldPlayerGame.__table__.insert(), [
            {"person_uid": 77, "team_uid": 6301, "played_on": date(2063, 9, 2), "opponent_uid": 6302, "status": "played", "minutes": 10, "goals": 0, "assists": 1, "rating": 7.3, "as_of": AS_OF},
            {"person_uid": 77, "team_uid": 6301, "played_on": date(2063, 9, 9), "opponent_uid": 6302, "status": "unused", "minutes": None, "goals": None, "assists": None, "rating": None, "as_of": AS_OF},
            {"person_uid": 77, "team_uid": 6301, "played_on": date(2063, 9, 16), "opponent_uid": 6302, "status": "played", "minutes": 4, "goals": 0, "assists": 0, "rating": None, "as_of": AS_OF},
            {"person_uid": 77, "team_uid": 6301, "played_on": date(2063, 9, 20), "opponent_uid": 6302, "status": "unused", "minutes": None, "goals": None, "assists": None, "rating": None, "as_of": AS_OF}])
    with small_world.connect() as c:
        (report,) = [lead for lead in find_leads(c, date(2063, 9, 10), date(2063, 9, 24)) if lead.kind == "scouting"]
    assert report.facts["his_season"]["season"].startswith("2063/64")
    assert report.facts["his_games"] == ["2063-09-16, Chelsea U21 v Spurs U21: 4 minutes, 0 goals, 0 assists",
                                                     "2063-09-02, Chelsea U21 v Spurs U21: 10 minutes, 0 goals, 1 assists, rating 7.3"]
    assert report.facts["games_he_sat_out_as_an_unused_substitute"] == 2
    assert report.facts["his_teams_newest_game"] == "2063-09-20, Chelsea U21 v Spurs U21: he was unused"


def test_a_title_counts_for_the_stature_of_its_competition():
    """18 Nov 2026: Chelsea's Champions League scored 60, below a vacancy; a big title or final now counts its competition's stature."""
    from app.services.story_leads import occasion

    assert occasion({"scope": "continental", "reputation": 200}) == pytest.approx(1 + 80 / 30)
    assert occasion({"scope": "cup", "reputation": 156}) == pytest.approx(2.2)
    assert occasion({"scope": "league", "reputation": 180, "level": 1}) == pytest.approx(2.0)
    assert occasion({"scope": "league", "reputation": 180, "level": 2}) == occasion({"scope": "cup", "reputation": 110}) == 1.0
    assert occasion({"scope": "cup", "reputation": 190, "name": "FA Youth Cup"}) == 1.0


def test_a_refused_key_is_named_and_never_quoted():
    """18 Nov 2026: an expired OpenAI key refused 31 articles and the import said only "31 articles refused"."""
    from app.services.story_writer import KEY_PROBLEM, api_error

    class Answer:
        def __init__(self, status, body):
            self.status_code, self.body = status, body

        def json(self):
            return self.body

    expired = str(api_error(Answer(401, {"error": {"code": "expired_secret_key", "message": "Your key sk-abc1 has expired."}})))
    assert expired.startswith(f"{KEY_PROBLEM} has expired (401)") and "sk-" not in expired
    assert "was refused" in str(api_error(Answer(401, {"error": {"code": "invalid_api_key"}})))
    assert "no credit" in str(api_error(Answer(429, {"error": {"code": "insufficient_quota"}})))
    assert str(api_error(Answer(500, "not json"))) == "The AI model answered with an error (500)."


def test_an_upset_in_a_second_leg_carries_its_tie():
    """25 Nov 2026: Hibernian 3-1 Hamburger SV, a second leg after Hamburg's 5-1, was told as one game ("a five-goal cushion
    gone", "a fight on their hands" in a tie Hamburg had won 6-4)."""
    from types import SimpleNamespace

    from app.services.story_leads import two_legs

    def game(i, day, home, away, hg, ag):
        return {"id": i, "date": day, "competition_uid": 9, "home_uid": home, "away_uid": away, "home_goals": hg, "away_goals": ag,
                "home_goals_after_extra_time": None, "away_goals_after_extra_time": None, "home_penalties": None, "away_penalties": None}

    first, second = game(1, "2064-08-07", 947, 1575, 5, 1), game(2, "2064-08-14", 1575, 947, 3, 1)
    names = {947: "Hamburger SV", 1575: "Hibernian"}
    w = SimpleNamespace(name=names.get, rows=lambda sql, i, **kw: [g for g in (first, second) if g["id"] != i])
    assert two_legs(w, second) == {"leg": "the second of two legs", "first_leg": "Hamburger SV 5-1 Hibernian on 2064-08-07",
                                   "aggregate": "Hamburger SV 6-4 Hibernian", "through": "Hamburger SV go through; the tie is over"}
    assert two_legs(w, first) == {"leg": "the first of two legs", "second_leg": "at Hibernian on 2064-08-14"}
    assert two_legs(SimpleNamespace(name=names.get, rows=lambda sql, **kw: []), second) is None  # one game
