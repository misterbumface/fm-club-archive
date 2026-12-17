"""The public site (app/public): published stories only, each story once, and none of the archive's own pages."""

from datetime import date, timedelta

import pytest

from app.extensions import db
from app.models.world_soccer_article import WorldSoccerArticle
from app.models.world_soccer_issue import WorldSoccerIssue
from app.public import create_public_app, section_of, stories


@pytest.fixture()
def site():
    app = create_public_app("testing")
    app.config["PUBLIC_TICKER"] = False  # the ticker repeats headlines and scores; its own test turns it on
    with app.app_context():
        db.create_all()

        def issue(day: date, status: str, articles: list[tuple[str, str, str, str]]) -> WorldSoccerIssue:
            made = WorldSoccerIssue(publication_date=day, knowledge_cutoff=day, status=status, edition_name="The English Daily")
            for order, (headline, section, key, prominence) in enumerate(articles):
                made.articles.append(WorldSoccerArticle(headline=headline, section=section, lead_key=key, prominence=prominence,
                                                        body="First paragraph.\n\nSecond <b>paragraph</b>.", byline="Sports desk",
                                                        standfirst=f"About {headline}.", article_type="report", sort_order=order))
            db.session.add(made)
            return made

        issue(date(2063, 10, 19), "published", [("Chelsea ten from ten", "Form", "run:630", "brief")])
        issue(date(2063, 10, 27), "published", [("Chelsea's run goes on", "Form", "run:630", "lead"),
                                                ("AEK v Chelsea: what to expect", "Coming up", "preview:1", "standard"),
                                                ("English clubs in Europe", "Europe", "european_nights:765", "brief")])
        issue(date(2063, 10, 27), "draft", [("A draft nobody should see", "Results", "big_win:1", "lead")])
        db.session.commit()
        yield app


@pytest.fixture()
def a_logo(tmp_path, monkeypatch):
    """Chelsea's crest in a logo folder of the test's own: the real Logos pack is not in the repository."""
    from app.services import logo_assets

    root = tmp_path / "Logos"
    for size in ("Normal", "Small"):
        (root / "Club" / size).mkdir(parents=True)
        (root / "Club" / size / "630.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    monkeypatch.setattr(logo_assets, "LOGO_ROOT", root)
    logo_assets.resolve_logo_path.cache_clear()  # a lookup made before, with the real folder, must not answer
    logo_assets.pack_index.cache_clear()
    yield root
    logo_assets.resolve_logo_path.cache_clear()
    logo_assets.pack_index.cache_clear()


def test_only_published_stories_each_once(site):
    with site.app_context():
        found = stories()
    assert [a.headline for a in found] == ["Chelsea's run goes on", "AEK v Chelsea: what to expect", "English clubs in Europe"]
    assert section_of("Coming up") == "coming-up" and section_of("Champions League") == "europe" and section_of("Odd") == "news"


def test_the_pages_show_the_stories_and_hide_drafts(site):
    pages = site.test_client()
    front = pages.get("/").data.decode()
    assert "Chelsea&#39;s run goes on" in front and "A draft nobody should see" not in front and "Coming up" in front
    europe = pages.get("/section/europe").data.decode()
    assert "English clubs in Europe" in europe and "AEK" not in europe
    with site.app_context():
        draft = WorldSoccerArticle.query.filter_by(headline="A draft nobody should see").one()
        published = WorldSoccerArticle.query.filter_by(headline="Chelsea's run goes on").one()
    assert pages.get(f"/story/{draft.id}").status_code == 404
    story = pages.get(f"/story/{published.id}/chelseas-run-goes-on").data.decode()
    assert "<p>First paragraph.</p>" in story and "Second &lt;b&gt;paragraph&lt;/b&gt;." in story  # the body is escaped


def test_none_of_the_archive_is_reachable(site):
    pages = site.test_client()
    for path in ("/desk", "/settings", "/people/1", "/news/world-soccer", "/matches/1", "/static/generated/../../fm_archive.sqlite3",
                 "/static/generated/notes.txt", "/section/nothing"):
        assert pages.get(path).status_code == 404, path
    assert pages.post("/").status_code == 405


def _league(app) -> None:
    """A league of three clubs: two results and a fixture in October 2063."""
    from app.models import world

    day = date(2063, 10, 1)
    with app.app_context():
        engine = db.engines[world.BIND]
        with engine.begin() as c:
            c.execute(world.WorldCompetition.__table__.insert(), [{"fm_uid": 11, "name": "English Premier Division", "short_name": "Premier Division",
                                                                    "abbreviation": "EPD", "scope": "league", "level": 1, "reputation": 190}])
            clubs = {630: "Chelsea", 662: "Liverpool", 650: "Arsenal"}
            c.execute(world.WorldClub.__table__.insert(), [{"fm_uid": u, "name": n, "short_name": n, "as_of": day} for u, n in clubs.items()])
            c.execute(world.WorldTeam.__table__.insert(), [{"fm_uid": u, "club_uid": u, "nation_uid": None, "name": n, "age_limit": None, "as_of": day}
                                                           for u, n in clubs.items()])
            rows = [(date(2063, 10, 5), 630, 662, 3, 0), (date(2063, 10, 12), 650, 630, 1, 1), (date(2063, 10, 19), 662, 650, None, None)]
            c.execute(world.WorldFixture.__table__.insert(), [{"date": d, "home_uid": h, "away_uid": a, "competition_uid": 11, "stage": 1,
                                                               "home_goals": hg, "away_goals": ag, "as_of": day} for d, h, a, hg, ag in rows])
            stats = {"substitute_appearances": 0, "rated_appearances": 0, "goals": 0, "assists": 0, "player_of_match": 0, "goals_conceded": 0,
                     "clean_sheets": 0, "yellow_cards": 0, "red_cards": 0, "minutes": 0, "rating_total": 0, "as_of": day, "seq": 0}
            c.execute(world.WorldPlayerSeason.__table__.insert(), [{**stats, "person_uid": 1, "team_uid": 630, "season_start": 2063, "kind": 1,
                                                                    "league_uid": 11, "starts": 2}])  # makes it a league


def test_a_league_play_off_is_named_as_one(site):
    """19 Nov 2026: Lens v Guingamp, the Ligue 1 relegation play-off, showed as a Ligue 1 game."""
    from app.models import world
    from app.public import football

    _league(site)
    with site.app_context():
        with db.engines[world.BIND].begin() as c:
            c.execute(world.WorldFixture.__table__.insert(), [{"date": date(2063, 8, 1) + timedelta(days=n), "home_uid": 630, "away_uid": 662, "competition_uid": 11,
                                                               "stage": 1, "home_goals": 1, "away_goals": 0, "as_of": date(2063, 10, 1)} for n in range(40)])
            c.execute(world.WorldFixture.__table__.insert(), [{"date": date(2063, 11, 30), "home_uid": 650, "away_uid": 662, "competition_uid": 11,
                                                               "stage": 99, "home_goals": 2, "away_goals": 1, "as_of": date(2063, 10, 1)}])
        with db.engines[world.BIND].connect() as c:
            assert football.q.play_off_stages(c, [11]) == {(11, 99)}
    with site.test_request_context():
        with db.engines[world.BIND].connect() as c:
            names = [x["name"] for x in football.day_results(c, date(2063, 11, 30), [11])]
    assert names == ["English Premier Division play-off"]


def test_the_scores_tables_and_club_pages(site):
    _league(site)
    pages = site.test_client()
    table = pages.get("/tables/11").data.decode()
    assert table.index("Chelsea") < table.index("Arsenal") < table.index("Liverpool")  # 4 points, 1, 0
    assert "<b>4</b>" in table
    scores = pages.get("/scores").data.decode()
    assert "1-1" in scores and "19 Oct" in scores and "3-0" not in scores  # the latest round only
    club = pages.get("/clubs/630/chelsea").data.decode()
    assert "1st in the" in club and "English Premier Division" in club and "3-0" in club
    front = pages.get("/").data.decode()
    assert "Latest scores" in front and "Table ›" in front
    assert pages.get("/clubs/1/nobody").status_code == 404 and pages.get("/tables/99").status_code == 404


def test_a_european_story_is_in_europe_and_in_its_own_section(site):
    from app.models import world
    from app.models.world_soccer_entity_link import WorldSoccerEntityLink

    _league(site)
    with site.app_context():
        with db.engines[world.BIND].begin() as c:
            c.execute(world.WorldCompetition.__table__.insert(), [{"fm_uid": 1301394, "name": "UEFA Champions League", "short_name": "Champions League",
                                                                    "abbreviation": "UCL", "scope": "continental", "reputation": 200}])
            c.execute(world.WorldFixture.__table__.insert(), [{"date": date(2063, 11, 6), "home_uid": 662, "away_uid": 630, "competition_uid": 1301394,
                                                               "stage": 1, "as_of": date(2063, 10, 27)}])
        preview = WorldSoccerArticle.query.filter_by(headline="AEK v Chelsea: what to expect").one()
        preview.entity_links.append(WorldSoccerEntityLink(entity_type="match", entity_id=662, world_ref="match:2063-11-06:662:630", label="AEK v Chelsea"))
        db.session.commit()
    pages = site.test_client()
    europe = pages.get("/section/europe").data.decode()
    assert "AEK v Chelsea" in europe and "English clubs in Europe" in europe
    assert "AEK v Chelsea" in pages.get("/section/coming-up").data.decode()


def test_a_played_score_opens_its_match_page(site):
    from app.models import world

    _league(site)
    with site.app_context():
        with db.engines[world.BIND].connect() as c:
            played, later = (c.exec_driver_sql(f"select id from fixtures where date = '{d}'").scalar() for d in ("2063-10-05", "2063-10-19"))
    pages = site.test_client()
    assert f"/matches/{played}/" in pages.get("/clubs/630/chelsea").data.decode()  # the 3-0 links to its match
    page = pages.get(f"/matches/{played}/chelsea-liverpool").data.decode()
    assert "<b>3</b><b>0</b>" in page and "Chelsea" in page and "Liverpool" in page and "Automated result" in page and 'id="report"' in page
    coming = pages.get(f"/matches/{later}").data.decode()  # not played yet: its preview
    assert "Liverpool v Arsenal: preview" in coming and "Head to head" not in coming and "Form" in coming
    assert f"/matches/{later}/" in pages.get("/clubs/650/arsenal").data.decode()  # the fixture links to it
    assert pages.get("/matches/987654").status_code == 404


def test_a_player_page_and_the_links_to_it(site):
    from app.models import world
    from tests.test_story_leads import _match_player

    _league(site)
    with site.app_context():
        with db.engines[world.BIND].begin() as c:
            c.execute(world.WorldPerson.__table__.insert(), [{"fm_uid": 2002756238, "name": "Pablo Ferrer", "as_of": date(2063, 10, 1),
                                                              "team_uid": 630, "birth_date": date(2039, 5, 1)}])
            played = c.exec_driver_sql("select id from fixtures where date = '2063-10-05'").scalar()
            c.execute(world.WorldMatchPlayer.__table__.insert(), [_match_player(played, 0, 0, 2002756238, 8.4, goals=2, xg=1.1,
                                                                                start_position="ST (C)", end_position="ST (C)", shirt_number=26)])
            c.execute(world.WorldGoal.__table__.insert(), [{"fixture_id": played, "seq": i, "scorer_uid": 2002756238, "side": 0, "minute": m,
                                                           "added_time": 0, "kind": 0} for i, m in enumerate((71, 88))])
    pages = site.test_client()
    page = pages.get("/players/2002756238/pablo-ferrer").data.decode()
    assert "Pablo Ferrer" in page and "Chelsea" in page and "<b>2</b>goals" in page and "8.4" in page
    match = pages.get(f"/matches/{played}").data.decode()
    assert match.count('href="/players/2002756238/pablo-ferrer"') >= 2  # the scorer and the player on the pitch
    assert "71&#39;" in match or "71'" in match
    assert pages.get("/players/1").status_code == 404


def _history(app) -> None:
    """Chelsea champions of 2061/62 and 2062/63 (Liverpool second), a 260-goal Chelsea striker who won the Golden Ball."""
    from app.models import world

    _league(app)
    with app.app_context():
        with db.engines[world.BIND].begin() as c:
            c.execute(world.WorldEdition.__table__.insert(), [{"competition_uid": 11, "year": y, "season_label": f"{y - 1}/{str(y)[2:]}",
                                                               "decided_on": date(y, 5, 20)} for y in (2062, 2063)])
            c.execute(world.WorldEditionPlace.__table__.insert(), [{"competition_uid": 11, "year": y, "place": p, "team_uid": t}
                                                                   for y in (2062, 2063) for p, t in ((1, 630), (2, 662))])
            c.execute(world.WorldPerson.__table__.insert(), [{"fm_uid": 2002312311, "name": "Paul Malcolm", "as_of": date(2063, 10, 1), "team_uid": 630}])
            stats = {"substitute_appearances": 0, "rated_appearances": 0, "assists": 0, "player_of_match": 0, "goals_conceded": 0,
                     "clean_sheets": 0, "yellow_cards": 0, "red_cards": 0, "minutes": 0, "rating_total": 0, "as_of": date(2063, 10, 1), "seq": 0}
            c.execute(world.WorldPlayerSeason.__table__.insert(), [{**stats, "person_uid": 2002312311, "team_uid": 630, "season_start": s, "kind": 1,
                                                                    "league_uid": 11, "starts": 40, "goals": 26} for s in range(2052, 2062)])
            c.execute(world.WorldAward.__table__.insert(), [{"fm_uid": 102406, "name": "Golden Ball", "short_name": "Golden Ball"}])
            c.execute(world.WorldAwardPlace.__table__.insert(), [{"award_uid": 102406, "year": 2062, "place": 1, "person_uid": 2002312311, "club_uid": 630,
                                                                  "age": 30, "appearances": 40, "goals": 26, "assists": 5, "rating_total": 0, "votes": 0}])


def test_the_history_pages(site):
    from app.public import history

    _history(site)
    history._cache.clear()
    pages = site.test_client()
    comp = pages.get("/competitions/11/premier-division").data.decode()
    assert "2062/63" in comp and "2061/62" in comp and "Most titles" in comp and "<b>2</b>" in comp
    season = pages.get("/competitions/11/premier-division/2063").data.decode()
    assert "English Premier Division 2062/63" in season and "Champions" in season and "Chelsea" in season
    records = pages.get("/records").data.decode()
    assert "Paul Malcolm" in records and "<b>260</b>" in records
    legends = pages.get("/legends").data.decode()
    assert "Paul Malcolm" in legends
    hub = pages.get("/history").data.decode()
    assert "Paul Malcolm" in hub and "Competitions" in hub
    club = pages.get("/clubs/630/chelsea").data.decode()
    assert "Trophy cabinet" in club and "All-time top scorers" in club and "League finishes" in club
    award = pages.get("/awards/102406/golden-ball").data.decode()
    assert "Golden Ball" in award and "Paul Malcolm" in award
    player = pages.get("/players/2002312311/paul-malcolm").data.decode()
    assert "Golden Ball" in player and "/awards/102406/golden-ball" in player
    assert "Competitions" in pages.get("/competitions").data.decode()
    assert pages.get("/competitions/99999").status_code == 404 and pages.get("/competitions/11/x/1800").status_code == 404


def test_the_uefa_and_international_pages(site):
    """A Champions League league phase in play (no edition recorded yet) and a qualifying group of national teams."""
    from app.models import world

    _league(site)
    day = date(2063, 10, 1)
    with site.app_context():
        with db.engines[world.BIND].begin() as c:
            c.execute(world.WorldCompetition.__table__.insert(), [
                {"fm_uid": 1301394, "name": "UEFA Champions League", "short_name": "Champions League", "abbreviation": "UCL", "scope": "continental", "reputation": 200},
                {"fm_uid": 100109, "name": "European Championship Qualifying", "short_name": "Euro Qualifying", "abbreviation": "ECQ", "scope": "national_teams", "reputation": None}])
            c.execute(world.WorldEdition.__table__.insert(), [{"competition_uid": 1301394, "year": 2063, "season_label": "2062/63",
                                                               "decided_on": date(2063, 5, 30)}])
            c.execute(world.WorldNation.__table__.insert(), [{"fm_uid": n, "name": name, "short_name": name, "abbreviation": name[:3].upper(), "adjective": name}
                                                             for n, name in ((765, "England"), (796, "Spain"), (771, "Germany"))])
            c.execute(world.WorldTeam.__table__.insert(), [{"fm_uid": n, "club_uid": None, "nation_uid": n, "name": name, "age_limit": None, "as_of": day}
                                                           for n, name in ((765, "England"), (796, "Spain"), (771, "Germany"))])
            games = [(date(2063, 10, 1), 630, 662, 2, 0, 1301394, 5), (date(2063, 10, 22), 650, 630, 1, 3, 1301394, 5),
                     (date(2063, 10, 12), 765, 796, 2, 1, 100109, 3), (date(2063, 10, 15), 771, 765, 0, 0, 100109, 3),
                     (date(2063, 11, 15), 796, 771, None, None, 100109, 3)]
            c.execute(world.WorldFixture.__table__.insert(), [{"date": d, "home_uid": h, "away_uid": a, "home_goals": hg, "away_goals": ag,
                                                               "competition_uid": comp, "stage": stage, "as_of": day} for d, h, a, hg, ag, comp, stage in games])
    pages = site.test_client()
    uefa = pages.get("/uefa").data.decode()
    assert "UEFA Champions League" in uefa and "Tables, results" in uefa
    cl = pages.get("/tournaments/1301394/uefa-champions-league").data.decode()
    assert "Chelsea" in cl and "2063/64" in cl and "1-3" in cl  # the season after the last one recorded (2062/63)
    national = pages.get("/international").data.decode()
    assert "European Championship Qualifying" in national and "England" in national
    group = pages.get("/tournaments/100109").data.decode()
    assert "England" in group and "Spain" in group and "Germany" in group and "15 Nov" in group
    assert pages.get("/tournaments/424242").status_code == 404


def test_the_club_page_shows_how_they_play(site):
    from app.models import world

    _league(site)
    day = date(2063, 10, 1)
    with site.app_context():
        engine = db.engines[world.BIND]
        with engine.begin() as c:
            c.execute(world.WorldPerson.__table__.insert(), [{"fm_uid": 19, "name": "Lionel Messi", "as_of": day}])
            (made,) = c.execute(world.WorldTeamTactic.__table__.insert().values(
                team_uid=630, slot=1, name="GPT 5.6 x", style="Tiki-Taka", mentality="Positive", fluidity="Flexible",
                formation="4-3-3 DM Wide", as_of=day)).inserted_primary_key
            played = c.execute(world.WorldFixture.__table__.select().where(world.WorldFixture.__table__.c.home_goals.is_not(None))).first().id
            (old,) = c.execute(world.WorldTeamTactic.__table__.insert().values(
                team_uid=630, fixture_id=played, played_on=date(2063, 10, 5), name="Gardiola", style="Gegenpress", mentality="Positive",
                formation="4-3-3 DM Wide", as_of=day)).inserted_primary_key
            c.execute(world.WorldTeamTacticSlot.__table__.insert(), [
                {"tactic_id": made, "seq": 0, "position": "GK", "side": None, "duty": "Support", "role_key": "1.10", "role": "Sweeper Keeper", "person_uid": None},
                {"tactic_id": made, "seq": 1, "position": "AM (L)", "side": None, "duty": "Support", "role_key": "3.08", "role": "Inside Forward", "person_uid": None},
                {"tactic_id": made, "seq": 101, "position": "AM (L)", "side": None, "duty": "Attack", "role_key": "6.02", "role": "Inverted Winger", "person_uid": 19},
                {"tactic_id": old, "seq": 0, "position": "GK", "side": None, "duty": "Defend", "role_key": "0.01", "role": "Goalkeeper", "person_uid": None}])
    club = site.test_client().get("/clubs/630/chelsea").data.decode()
    assert "How they play" in club and "4-3-3 DM Wide" in club and "Tiki-Taka" in club and "Sweeper Keeper" in club and "Usually" in club
    assert "Lionel Messi" in club and "Inverted Winger, Attack" in club  # his personalised role
    assert "Systems over the years" in club and "Gardiola" in club and "Gegenpress" in club and "2063/64" in club


def test_a_preview_and_its_report_point_at_each_other(site):
    from app.models.world_soccer_entity_link import WorldSoccerEntityLink

    with site.app_context():
        preview = WorldSoccerArticle.query.filter_by(headline="AEK v Chelsea: what to expect").one()
        issue = preview.issue
        report = WorldSoccerArticle(headline="As previewed: AEK 0-2 Chelsea", section="Results", lead_key="promised_report:match:2063-10-27:1:630:2063",
                                    prominence="standard", body="Done.", byline="Desk", article_type="report", sort_order=9)
        issue.articles.append(report)
        for a in (preview, report):
            a.entity_links.append(WorldSoccerEntityLink(entity_type="match", entity_id=1, world_ref="match:2063-10-27:1:630", label="AEK v Chelsea"))
        db.session.commit()
        preview_id, report_id = preview.id, report.id
    pages = site.test_client()
    before = pages.get(f"/story/{preview_id}").data.decode()
    assert "The match report:" in before and "As previewed: AEK 0-2 Chelsea" in before
    after = pages.get(f"/story/{report_id}").data.decode()
    assert "What we said before the game:" in after and "AEK v Chelsea: what to expect" in after


def test_a_competition_story_shows_a_pool_picture_before_the_logo(site):
    from app.models.archive_image import ArchiveImageLink
    from app.models.world_soccer_entity_link import WorldSoccerEntityLink
    from app.services import image_library

    with site.app_context():
        image = image_library.register_archive_image("/static/generated/world/photos/competition-1-z.jpg", kind="photograph", source="generated")
        image.links.append(ArchiveImageLink(entity_type="competition", entity_id=1, relation="subject", world_ref="competition:1"))
        europe = WorldSoccerArticle.query.filter_by(headline="English clubs in Europe").one()
        europe.entity_links.append(WorldSoccerEntityLink(entity_type="competition", entity_id=1, world_ref="competition:1", label="Europe"))
        db.session.commit()
    page = site.test_client().get("/section/europe").data.decode()
    assert "/static/generated/world/photos/competition-1-z.jpg" in page


def test_the_player_page_has_the_transfer_talk(site):
    from app.models import world

    _league(site)
    day = date(2063, 11, 24)
    with site.app_context():
        engine = db.engines[world.BIND]
        with engine.begin() as c:
            c.execute(world.WorldPerson.__table__.insert(), [{"fm_uid": 7, "name": "Júnior", "as_of": day, "team_uid": 630}])
            c.execute(world.WorldTransferInterest.__table__.insert(), [
                {"team_uid": 650, "person_uid": 7, "rumoured": 0, "wage": 40000, "offered_wage": 80000, "as_of": day},
                {"team_uid": 662, "person_uid": 7, "rumoured": 1, "wage": 40000, "offered_wage": 40000, "as_of": day}])
            c.execute(world.WorldTransferOffer.__table__.insert(), [
                {"team_uid": 650, "person_uid": 7, "squad_uid": 650, "fee": 43_000_000, "status": "collapsed", "offered_on": day, "until": day, "completes_on": day, "as_of": day}])
    page = site.test_client().get("/players/7/junior").data.decode()
    assert "Transfer talk" in page and "Wanted by" in page and "Arsenal" in page and "Rumoured" in page and "Liverpool" in page
    assert "bid £43,000,000" in page and "collapsed" in page


def test_the_player_page_lists_his_recent_games_for_each_team(site):
    from app.models import world

    _league(site)
    day = date(2063, 11, 24)
    with site.app_context():
        engine = db.engines[world.BIND]
        with engine.begin() as c:
            c.execute(world.WorldPerson.__table__.insert(), [{"fm_uid": 7, "name": "Júnior", "as_of": day, "team_uid": 630}])
            c.execute(world.WorldPlayerGame.__table__.insert(), [
                {"person_uid": 7, "team_uid": 630, "played_on": date(2063, 11, 19), "opponent_uid": 650, "status": "played", "minutes": 90, "rating": 7.6,
                 "xg": 0.89, "goals": 1, "assists": 0, "passes": 26, "passes_completed": 22, "as_of": day},
                {"person_uid": 7, "team_uid": 630, "played_on": date(2063, 11, 16), "opponent_uid": 662, "status": "unused", "minutes": None, "rating": None,
                 "xg": None, "goals": None, "assists": None, "passes": None, "passes_completed": None, "as_of": day}])
    page = site.test_client().get("/players/7/junior").data.decode()
    assert "Recent games for" in page and "19 Nov 2063" in page and "7.6" in page and "0.89" in page and "unused substitute" in page


def test_a_match_without_a_report_shows_the_players_we_know_of(site):
    from app.models import world
    from app.services import story_notebooks

    _league(site)
    day = date(2063, 11, 24)
    with site.app_context():
        engine = db.engines[world.BIND]
        with engine.begin() as c:
            played = c.exec_driver_sql("select id from fixtures where date = '2063-10-05'").scalar()
            c.execute(world.WorldPerson.__table__.insert(), [{"fm_uid": 7, "name": "Júnior", "as_of": day, "team_uid": 630},
                                                             {"fm_uid": 8, "name": "Marc", "as_of": day, "team_uid": 662}])
            empty = {"minutes": None, "minute_off": None, "rating": None, "xg": None, "goals": None, "assists": None, "passes": None, "passes_completed": None,
                     "key_passes": None, "shots": None, "shots_on_target": None, "tackles": None, "tackles_won": None, "headers": None, "headers_won": None,
                     "interceptions": None, "yellow_cards": None}
            c.execute(world.WorldPlayerGame.__table__.insert(), [
                {**empty, "person_uid": 7, "team_uid": 630, "played_on": date(2063, 10, 5), "opponent_uid": 662, "fixture_id": played, "status": "played",
                 "minutes": 90, "rating": 8.1, "xg": 0.89, "goals": 2, "assists": 0, "passes": 26, "passes_completed": 22, "key_passes": 3, "shots": 4,
                 "shots_on_target": 3, "tackles": 1, "tackles_won": 1, "headers": 7, "headers_won": 7, "interceptions": 0, "yellow_cards": 1, "as_of": day},
                {**empty, "person_uid": 8, "team_uid": 662, "played_on": date(2063, 10, 5), "opponent_uid": 630, "fixture_id": played, "status": "unused", "as_of": day}])
        page = site.test_client().get(f"/matches/{played}/chelsea-liverpool").data.decode()
        assert "The players we know of" in page and "Júnior" in page and "8.1" in page and "Marc" in page and "unused substitute" in page
        assert "no detailed report" not in page
        with engine.connect() as c:
            facts = story_notebooks.known_players_facts(c, played)
    assert facts["players"][0] == {"name": "Júnior", "team": "Chelsea", "position": None, "rating": 8.1, "minutes": 90, "replaced_at": None, "came_on": None,
                                   "did": "2 goals, 3 key passes, 4 shots, 3 on target, xG 0.89, a yellow card"}
    assert facts["players"][1] == {"name": "Marc", "team": "Liverpool", "note": "unused substitute"}


def test_a_world_cup_in_play_puts_the_site_in_tournament_mode(site, monkeypatch):
    from app.models import world
    from app.public import football

    _league(site)
    day = date(2063, 11, 24)
    with site.app_context():
        engine = db.engines[world.BIND]
        with engine.begin() as c:
            c.execute(world.WorldCompetition.__table__.insert(), [{"fm_uid": 1301385, "name": "World Cup", "short_name": "World Cup", "abbreviation": "WC",
                                                                    "scope": "national_teams", "level": None, "reputation": 200}])
            c.execute(world.WorldNation.__table__.insert(), [{"fm_uid": n, "name": name, "short_name": name, "abbreviation": name[:3].upper(), "adjective": name, "as_of": day}
                                                             for n, name in ((800, "Spain"), (801, "England"), (802, "Brazil"), (803, "Japan"))])
            c.execute(world.WorldTeam.__table__.insert(), [{"fm_uid": 900 + n, "nation_uid": 800 + n, "name": name, "age_limit": None, "as_of": day}
                                                           for n, name in enumerate(("Spain", "England", "Brazil", "Japan"))])
            games = [(date(2064, 6, 12), 900, 901, 1, 1, 1), (date(2064, 6, 12), 902, 903, 3, 0, 1), (date(2064, 6, 16), 900, 902, None, None, 1), (date(2064, 7, 10), 901, 903, None, None, 2)]
            c.execute(world.WorldFixture.__table__.insert(), [{"date": d, "home_uid": h, "away_uid": a, "competition_uid": 1301385, "stage": st,
                                                               "home_goals": hg, "away_goals": ag, "as_of": day} for d, h, a, hg, ag, st in games])
            c.execute(world.WorldPerson.__table__.insert(), [{"fm_uid": 7, "name": "Júnior", "as_of": day, "team_uid": 630}])
            first = c.exec_driver_sql("select id from fixtures where date = '2064-06-12' and home_uid = 900").scalar()
            c.execute(world.WorldPlayerGame.__table__.insert(), [{"person_uid": 7, "team_uid": 900, "played_on": date(2064, 6, 12), "opponent_uid": 901, "fixture_id": first,
                                                                  "status": "played", "minutes": 90, "rating": 7.9, "xg": 0.4, "goals": 1, "assists": 0, "as_of": day}])
            # 21 Nov 2026: the box shows the tournament's best players from every side, a followed club's man marked
            c.execute(world.WorldPerson.__table__.insert(), [{"fm_uid": 8, "name": "Bruno Rei", "as_of": day, "team_uid": 662, "reputation_world": 9000}])
            table = world.WorldMatchPlayer.__table__
            zero = {col.name: 0 for col in table.columns if not col.nullable and not col.primary_key} | {"as_of": day}
            brazil = c.exec_driver_sql("select id from fixtures where date = '2064-06-12' and home_uid = 902").scalar()
            c.execute(table.insert(), [{**zero, "fixture_id": first, "side": 0, "seq": 1, "person_uid": 7, "played": 1, "rating": 7.9, "goals": 1},
                                       {**zero, "fixture_id": brazil, "side": 0, "seq": 1, "person_uid": 8, "played": 1, "rating": 8.6, "goals": 2}])
            c.execute(world.WorldNationalSquad.__table__.insert(), [{"team_uid": 902, "as_of": day, "person_uid": 8, "role": None}])
    monkeypatch.setattr(football, "today_of", lambda c: date(2064, 6, 13))
    with site.app_context():
        with db.engines[world.BIND].connect() as c:
            t = football.major_tournament(c)
            assert (t["name"], t["label"], t["phase"], t["day"], t["played"], t["games"]) == ("World Cup", "2064", "in play", 2, 2, 4)
    pages = site.test_client()
    front = pages.get("/").data.decode()
    assert 'class="thub"' in front and "World Cup 2064" in front and "Yesterday" in front and "Best players so far" in front
    best = front.split("Best players so far", 1)[1].split("</table>", 1)[0]
    assert best.index("Bruno Rei") < best.index("Júnior") and best.count('class="followed"') == 1  # by rating; ours marked only
    page = pages.get("/tournaments/1301385/world-cup").data.decode()
    assert "Day 2" in page and "The best players so far" in page and "Spain" in page
    monkeypatch.setattr(football, "today_of", lambda c: date(2064, 6, 1))  # eleven days before: the build-up, as the tournament paper
    front = pages.get("/").data.decode()
    assert "starts in 11 days" in front and "Opening day, 12 June" in front and "Yesterday" not in front
    assert "Players to watch" in front and "Bruno Rei" in front.split("Players to watch", 1)[1]
    monkeypatch.setattr(football, "today_of", lambda c: date(2064, 5, 28))  # fifteen days before: not yet
    with site.app_context():
        with db.engines[world.BIND].connect() as c:
            assert football.major_tournament(c) is None



def test_two_tournaments_in_play_get_a_tab_each(site, monkeypatch):
    """23 Nov 2026: with the Euro and the Copa América on together, the box showed the Euro only; one tab each now, the
    biggest first, and the left column gets the last results and the next games."""
    from app.models import world
    from app.public import football

    _league(site)
    day = date(2064, 7, 8)
    with site.app_context():
        with db.engines[world.BIND].begin() as c:
            c.execute(world.WorldCompetition.__table__.insert(), [
                {"fm_uid": 1301388, "name": "European Football Championship", "short_name": "Euro", "abbreviation": "EC", "scope": "national_teams", "level": None, "reputation": 180},
                {"fm_uid": 1301389, "name": "Copa América", "short_name": "Copa", "abbreviation": "CA", "scope": "national_teams", "level": None, "reputation": 160}])
            sides = ("Belgium", "Spain", "England", "Norway", "Uruguay", "Brazil")
            c.execute(world.WorldNation.__table__.insert(), [{"fm_uid": 800 + n, "name": name, "short_name": name, "abbreviation": name[:3].upper(), "adjective": name, "as_of": day}
                                                             for n, name in enumerate(sides)])
            c.execute(world.WorldTeam.__table__.insert(), [{"fm_uid": 900 + n, "nation_uid": 800 + n, "name": name, "age_limit": None, "as_of": day}
                                                           for n, name in enumerate(sides)])
            games = [(date(2064, 6, 14), 900, 901, 1, 0, 1301388), (date(2064, 7, 6), 902, 903, 1, 0, 1301388), (date(2064, 7, 9), 900, 901, None, None, 1301388),
                     (date(2064, 7, 12), 901, 902, None, None, 1301388), (date(2064, 6, 20), 904, 905, 0, 0, 1301389), (date(2064, 7, 8), 904, 905, 1, 1, 1301389)]
            c.execute(world.WorldFixture.__table__.insert(), [{"date": d, "home_uid": h, "away_uid": a, "competition_uid": comp, "stage": 1,
                                                               "home_goals": hg, "away_goals": ag, "as_of": day} for d, h, a, hg, ag, comp in games])
    monkeypatch.setattr(football, "today_of", lambda c: day)
    front = site.test_client().get("/").data.decode()
    tabs = front.split('class="thub-tabs"', 1)[1].split("</div>", 1)[0]
    assert tabs.index("Euro 2064") < tabs.index("Copa América 2064")
    euro, copa = front.split('id="thub-panel-1"', 1)[1].split('id="thub-panel-2"', 1)
    assert "Latest results, 6 July" in euro and "Tomorrow" in euro and "Coming up" in euro and "12 Jul" in euro
    assert "Today" in copa and "Uruguay" in copa and "Latest results, 20 June" in copa

def test_the_public_site_shows_its_holding_page_when_taken_offline(site):
    from app.services import public_site

    _league(site)
    pages = site.test_client()
    assert pages.get("/").status_code == 200
    with site.app_context():
        public_site.set_offline(True)
        assert public_site.offline()
    answer = pages.get("/tables/11")
    assert answer.status_code == 503 and b"Back soon" in answer.data
    assert pages.get("/static/css/pages.css").status_code == 200  # the styles still serve
    with site.app_context():
        public_site.set_offline(False)
    assert pages.get("/").status_code == 200
    log = ('2026-10-25T08:34:04Z INF Updated to new configuration config="{\\"ingress\\":[{\\"hostname\\":\\"worldsport.uk\\", \\"service\\":\\"http://localhost:8080\\"}, '
           '{\\"hostname\\":\\"www.worldsport.uk\\", \\"service\\":\\"http://localhost:8080\\"}, {\\"service\\":\\"http_status:404\\"}]}"\n'
           '2026-10-25T08:40:00Z ERR Failed to dial\n')
    assert public_site.hostnames_from_log(log) == ["worldsport.uk", "www.worldsport.uk"]
    assert public_site.errors_from_log(log) == ["Failed to dial"]
    status = public_site.TunnelStatus(installed=True, running=True, hostnames=["www.worldsport.uk", "worldsport.uk"], reachable=True, http_status=200)
    assert status.address == "https://worldsport.uk" and status.word == "online"


def test_a_page_asks_only_for_its_own_stories(site):
    from app.public import stories
    from app.models.world_soccer_article import WorldSoccerArticle

    with site.test_request_context():
        everything = stories()
        assert [a.headline for a in everything][0] == "Chelsea's run goes on" and "A draft nobody should see" not in [a.headline for a in everything]
        older = WorldSoccerArticle.query.filter_by(headline="Chelsea ten from ten").one()  # the older version of a story: not shown
        newest = everything[0]
        assert stories(among={older.id}) == [] and stories(among={newest.id, older.id}) == [newest] and stories(among=set()) == []
        assert [a.id for a in stories(1)] == [newest.id] and all(a.section == "Coming up" for a in stories(section="coming-up"))


def test_an_export_keeps_unchanged_stories_and_renders_changed_ones(site, tmp_path, monkeypatch):
    from app.models.world_soccer_article import WorldSoccerArticle
    from app.services import site_publish

    _league(site)
    out = tmp_path / "out"
    first = site_publish.export_site(site, out, (630,))
    assert first.kept == 0 and first.pages > 3
    second = site_publish.export_site(site, out, (630,))
    stories = [path for path in second.types if path.startswith("/story/")]
    played = 2  # Chelsea's two results; a game not played yet is rendered each time
    assert second.kept == len(stories) + played and len(stories) > 1 and second.pages == first.pages and not (tmp_path / "out.previous").exists()
    assert ".pages.json" not in str(site_publish.manifest_of(out)[0])  # never uploaded
    article = WorldSoccerArticle.query.filter_by(headline="Chelsea's run goes on").one()
    page = next(out / path.lstrip("/") for path in stories if f"/story/{article.id}/" in path)
    article.body = "A corrected paragraph."
    db.session.commit()
    third = site_publish.export_site(site, out, (630,))
    assert third.kept == len(stories) + played - 1 and "A corrected paragraph." in page.read_text()
    monkeypatch.setattr("app.public.picture", lambda article: "/static/a-new-photograph.png")  # the player has a new photograph
    assert site_publish.export_site(site, out, (630,)).kept == played
    (out / ".pages.json").unlink()  # an export stopped half way has no note
    stopped = site_publish.export_site(site, out, (630,))
    assert stopped.kept == 0
    site_publish.export_site(site, out, (630,))
    assert site_publish.export_site(site, out, (630, 602)).kept == 0  # the followed clubs change what every page shows


def test_the_paper_is_exported_as_static_pages_and_published_to_cloudflare(site, tmp_path, monkeypatch, a_logo):
    from app.services import site_publish

    _league(site)
    export = site_publish.export_site(site, tmp_path / "out", (630,))
    out = tmp_path / "out"
    assert (out / "index.html").exists() and (out / "tables" / "11" / "index.html").exists() and (out / "404.html").exists()
    assert (out / "clubs" / "630" / "chelsea" / "index.html").exists()  # the followed club
    assert export.pages > 5 and export.types["/index.html"] == "text/html" and any(k.startswith("/logos/") for k in export.types)
    # the crawl's rules
    assert site_publish.follow_link("club", "player", from_followed=True) and not site_publish.follow_link("club", "player", from_followed=False)
    assert not site_publish.follow_link("player", "match", False) and site_publish.follow_link("player", "club", False)
    assert site_publish.follow_link("story", "player", False) and site_publish.target_path("/clubs/630/chelsea") == "clubs/630/chelsea/index.html"
    assert not site_publish.follow_link("awards", "player", False) and not site_publish.follow_link("legends", "player", False)
    assert site_publish.follow_link("tournaments", "player", False) and not site_publish.follow_link("awards", "club", False)
    assert not site_publish.follow_link("match", "club", False) and site_publish.follow_link("tables", "club", False) and site_publish.follow_link("player", "club", False)
    assert not site_publish.follow_link("competitions", "club", False) and not site_publish.follow_link("competitions", "competitions", False)
    assert site_publish.follow_link("competitions", "tables", False) and site_publish.follow_link("story", "competitions", False)
    assert site_publish.kind_of("/competitions/11/english-premier-division/2063") == "edition" and site_publish.kind_of("/competitions/11/x") == "competitions"
    assert site_publish.follow_link("story", "edition", False) and not site_publish.follow_link("club", "edition", True)
    assert not site_publish.follow_link("player", "edition", False) and not site_publish.follow_link("match", "edition", False)
    assert site_publish.file_hash(b"<html>", ".html") == site_publish.file_hash(b"<html>", ".html") and len(site_publish.file_hash(b"x", ".css")) == 32
    assert site_publish.script_name("Sam Archer - Chelsea v2") == "fm-archive-sam-archer-chelsea-v2"
    assert site_publish.script_name("Sam Archer - Chelsea v2", "worldsport.uk") == "site-worldsport-uk"

    calls = []

    class FakeCloudflare(site_publish.Cloudflare):
        def call(self, method, path, *, bearer=None, **kwargs):
            calls.append((method, path.split("?")[0], bearer is not None))
            if path.endswith("/accounts?per_page=5"):
                return [{"id": "acc1"}]
            if path.endswith("assets-upload-session"):
                manifest = kwargs["json"]["manifest"]
                hashes = [entry["hash"] for entry in manifest.values()]
                return {"jwt": "upload-jwt", "buckets": [hashes[:3], hashes[3:]]}
            if "/workers/assets/upload" in path:
                assert bearer == "upload-jwt" and all(len(k) == 32 for k in kwargs["files"])
                return {"jwt": "completion-jwt"}
            if path.endswith("/subdomain") and method == "GET":
                return {"subdomain": "sam"}
            if path.startswith("/zones?name="):
                return [{"id": "zone1"}]
            return {}

    result = site_publish.publish(site, tmp_path / "out", "Sam Archer - Chelsea v2", (630,), "token", "worldsport.uk",
                                  client=FakeCloudflare("token"))
    assert result["address"] == "https://worldsport.uk" and result["files"] == export.pages + export.assets + 1 and result["pages"] == export.pages
    paths = [p for _, p, _ in calls]
    assert paths[:2] == ["/accounts", "/accounts/acc1/workers/scripts/site-worldsport-uk/assets-upload-session"]
    assert paths.count("/accounts/acc1/workers/assets/upload") == 2
    assert "/accounts/acc1/workers/scripts/site-worldsport-uk" in paths and "/accounts/acc1/workers/domains" in paths
    assert ("PUT", "/accounts/acc1/workers/scripts/site-worldsport-uk", False) in calls


def test_a_publish_renders_again_only_when_the_archive_changed(site, tmp_path, a_logo):
    from datetime import timedelta

    from app.services import site_publish

    _league(site)
    out = tmp_path / "out"
    site_publish.export_site(site, out, (630,))
    with site.app_context():
        assert not site_publish.export_is_fresh(out)  # never stamped: render
        site_publish.set_setting(site_publish.EXPORTED_SETTING, site_publish.utc_now().isoformat(timespec="seconds"))
        assert not site_publish.export_is_fresh(out)  # stamped, but by no known app: render
        site_publish.set_setting(site_publish.EXPORTED_VERSION_SETTING, site_publish.app_version())
        assert site_publish.export_is_fresh(out)  # stamped after every import, by this app: fresh
        site_publish.set_setting(site_publish.EXPORTED_VERSION_SETTING, "an older app")
        assert not site_publish.export_is_fresh(out)  # a new app may draw the pages differently: render
        assert site_publish.archive_changed_since(site_publish.utc_now() - timedelta(days=4000))  # the fixtures' import lies after that
        assert not site_publish.archive_changed_since(site_publish.utc_now() + timedelta(minutes=1))
        site_publish.set_setting(site_publish.EXPORTED_VERSION_SETTING, site_publish.app_version())
        site_publish.set_setting(site_publish.EXPORTED_SETTING, (site_publish.utc_now() + timedelta(seconds=1)).isoformat(timespec="seconds"))
        assert site_publish.export_is_fresh(out)
        story = WorldSoccerArticle.query.first()
        story.body += " Corrected."  # a story corrected by hand, a little later: the export is stale
        story.updated_at = site_publish.utc_now() + timedelta(seconds=2)
        db.session.commit()
        assert not site_publish.export_is_fresh(out)
    kept = site_publish.export_from_folder(out)
    assert kept.pages > 5 and kept.assets >= 1 and "/404.html" in kept.types


def test_the_away_days_column_and_the_interviews_have_a_features_section(site):
    """The column's paper section "Away days" fell to the "news" bucket, which has no front row and no page (25 Oct 2026)."""
    with site.app_context():
        made = WorldSoccerIssue(publication_date=date(2063, 10, 28), knowledge_cutoff=date(2063, 10, 28), status="published", edition_name="World Soccer")
        made.articles.append(WorldSoccerArticle(headline="Away Days: a wet night in Molde", section="Away days", lead_key="travel_log:77", prominence="standard",
                                                body="One.\n\nTwo.", byline="Teodor Albescu", standfirst="Trip one.", article_type="column", sort_order=0))
        made.articles.append(WorldSoccerArticle(headline="Morel: I never wanted to be a tourist", section="Interviews", lead_key="interview:5", prominence="brief",
                                                body="One.\n\nTwo.", byline="Desk", standfirst="A talk.", article_type="report", sort_order=1))
        db.session.add(made)
        db.session.commit()
    pages = site.test_client()
    features = pages.get("/section/features").data.decode()
    assert "a wet night in Molde" in features and "never wanted to be a tourist" in features
    front = pages.get("/").data.decode()
    assert "/section/features" in front and "a wet night in Molde" in front


def test_every_paper_section_has_a_site_section():
    """Academy, Rising, Fallen, Great finals, International, On this day, Tournament and the two features fell to the "news"
    bucket, which has no front row and no page (25 Oct 2026)."""
    from app.public import SECTIONS
    from app.services import editions

    mapped = set().union(*(names for _, names in SECTIONS.values()))
    assert set(editions.SECTIONS.values()) - mapped == set()


def test_the_navigation_names_international_once(site):
    """The International section row doubled the hub's link in the menu (25 Oct 2026)."""
    front = site.test_client().get("/").data.decode()
    nav = front[front.index("<nav"):front.index("</nav>")]
    assert nav.count(">International<") == 1 and 'href="/international"' in nav and 'href="/section/features"' in nav


def test_the_scores_step_through_the_days(site, monkeypatch):
    """ESPN-style (26 Oct 2026): the front box shows the latest match day only, with the day before to step back to, and every
    match day has its own page with the days around it."""
    from app.public import football

    _league(site)
    monkeypatch.setattr(football, "today_of", lambda c: date(2063, 10, 15))
    pages = site.test_client()
    front = pages.get("/").data.decode()
    assert "Friday 12 October" in front and "1-1" in front and "3-0" not in front and "/scores/2063-10-05" in front
    day = pages.get("/scores/2063-10-05").data.decode()
    assert "3-0" in day and "1-1" not in day and "/scores/2063-10-12" in day and "Friday 5 October 2063" in day
    assert pages.get("/scores/2063-10-06").status_code == 404 and pages.get("/scores/nonsense").status_code == 404


def test_the_about_page_says_what_the_site_is(site):
    pages = site.test_client()
    about = pages.get("/about").data.decode()
    assert "About World Sport" in about and "Football Manager 2024" in about and "The stories are checked" in about
    assert "stories printed" not in about or "<b>4</b>" in about  # the world's numbers only when a world was read
    assert '/about"' in pages.get("/").data.decode()  # the footer links it, so the export prints it


def test_the_front_leads_with_big_events_then_home_and_far_stories_last(site, monkeypatch):
    from app.models import world
    from app.models.world_soccer_entity_link import WorldSoccerEntityLink
    from app.public import BIG, FAR, HOME, story_reach
    from app.services import world_queries

    _league(site)
    monkeypatch.setattr(world_queries, "cached_nation_continents", lambda c: {765: "Europe", 1649: "South America"})
    monkeypatch.setattr("app.public.football.followed", lambda: (630,))
    with site.app_context():
        with db.engines[world.BIND].begin() as c:
            c.execute(world.WorldClub.__table__.insert(), [{"fm_uid": 319, "name": "Corinthians", "short_name": "Corinthians", "nation_uid": 1649,
                                                            "as_of": date(2063, 10, 1)}])
            c.execute(world.WorldClub.__table__.update().where(world.WorldClub.fm_uid.in_((630, 662))).values(nation_uid=765))
            c.execute(world.WorldCompetition.__table__.insert(), [{"fm_uid": 9, "name": "World Cup", "short_name": "World Cup",
                                                                    "abbreviation": "WC", "scope": "national_teams", "reputation": 200},
                                                                   {"fm_uid": 31, "name": "UEFA Champions League", "short_name": "Champions League",
                                                                    "abbreviation": "UCL", "scope": "continental", "reputation": 200},
                                                                   {"fm_uid": 32, "name": "Small Cup", "short_name": "Small Cup",
                                                                    "abbreviation": "SC", "scope": "cup", "reputation": 100}])

        def article(headline: str, order: int, kind: str, uid: int, ref: str, lead: dict | None = None) -> WorldSoccerArticle:
            made = WorldSoccerArticle(headline=headline, section="Transfers", lead_key=f"key:{order}", prominence="lead" if order == 0 else "standard",
                                      body="Text.", byline="Desk", article_type="report", sort_order=order, lead=lead)
            made.entity_links.append(WorldSoccerEntityLink(entity_type=kind, entity_id=uid, world_ref=ref, label=headline))
            return made

        far, near = article("Corinthians sign a midfielder", 0, "club", 319, "club:319"), article("Liverpool new man", 1, "club", 662, "club:662")
        big = article("The World Cup draw", 2, "competition", 9, "competition:9")
        made = WorldSoccerIssue(publication_date=date(2063, 10, 28), knowledge_cutoff=date(2063, 10, 28), status="published", edition_name="The Transfer Wire")
        # 18 Nov 2026: a big title or final is a big event (the edition link); a small cup's, or the same competition's news, is not
        crown = article("Chelsea crown Europe", 3, "edition", 31, "edition:31:2064", {"kind": "title"})
        small = article("A small cup is won", 4, "edition", 32, "edition:32:2064", {"kind": "title"})
        talk = article("Champions League talk", 5, "edition", 31, "edition:31:2064", {"kind": "preview"})
        made = WorldSoccerIssue(publication_date=date(2063, 10, 28), knowledge_cutoff=date(2063, 10, 28), status="published", edition_name="The Transfer Wire")
        made.articles.extend([far, near, big, crown, small, talk])
        db.session.add(made)
        db.session.commit()
        reach = story_reach(stories())
        assert (reach[far.id][0], reach[near.id], reach[big.id][0]) == (FAR, (HOME, 190), BIG)
        assert (reach[crown.id][0], reach[small.id][0], reach[talk.id][0]) == (BIG, HOME, HOME)
    page = site.test_client().get("/").data.decode()
    assert page.index("The World Cup draw") < page.index("Liverpool new man") < page.index("Corinthians sign a midfielder")


def test_the_front_puts_football_before_flavour_then_the_bigger_competition_then_the_bigger_story():
    from types import SimpleNamespace

    from app.public import FAR, HOME, front_order

    day = SimpleNamespace(publication_date=date(2064, 3, 1))

    def story(uid: int, kind: str, score: float) -> SimpleNamespace:
        return SimpleNamespace(id=uid, issue=day, lead={"kind": kind, "score": score})

    reach = {1: (HOME, 184), 2: (HOME, 184), 3: (HOME, 183), 4: (HOME, 120), 5: (HOME, 200), 6: (FAR, 200)}
    found = [story(1, "where_now", 90), story(2, "derby", 60), story(3, "knockout_preview", 80), story(4, "big_win", 99),
             story(5, "transfer_rumour", 99), story(6, "derby", 99), story(7, "expected_points", 95)]
    reach[7] = (HOME, 184)
    assert [a.id for a in sorted(found, key=lambda a: front_order(a, reach))] == [3, 2, 4, 5, 7, 1, 6]


def test_the_briefs_are_the_days_in_brief_log(site):
    """21 Nov 2026: the briefs read as a log of the day, not as cards of their own."""
    pages = site.test_client()
    front = pages.get("/").data.decode()
    log = front.split("In brief", 1)[1]
    assert "English clubs in Europe" in log and "<p>First paragraph.</p>" in log  # the brief's own text, on the front page
    assert "English clubs in Europe" not in front.split("In brief", 1)[0]  # not also a card at the top
    day = pages.get("/in-brief/2063-10-27").data.decode()
    assert "English clubs in Europe" in day and "/in-brief/2063-10-19" not in day  # that brief became the 27th's lead: shown once
    assert pages.get("/in-brief").status_code == 200 and pages.get("/in-brief/2063-10-19").status_code == 404
    assert pages.get("/in-brief/nonsense").status_code == 404


def test_a_story_filed_under_news_takes_its_kinds_section_and_the_newest_day_gets_cards(site):
    """21 Nov 2026: a Euro camp story printed under "News" sat in no row of the front page and had to be dug up; a row
    of four could not hold the day's tournament stories."""
    with site.app_context():
        made = WorldSoccerIssue(publication_date=date(2063, 10, 28), knowledge_cutoff=date(2063, 10, 28), status="published", edition_name="x")
        for n in range(7):
            kind = "tournament_camp" if n == 0 else "tournament_report"
            made.articles.append(WorldSoccerArticle(headline=f"Euro story {n}", section="News" if n == 0 else "Tournament",
                                                    lead_key=f"{kind}:1:{n}", prominence="standard", body="x", byline="Desk",
                                                    article_type="report", sort_order=n))
        db.session.add(made)
        db.session.commit()
        assert [a.headline for a in stories(section="international")][0] == "Euro story 0"
    page = site.test_client().get("/").data.decode()
    cards = page.split("Also in the news")[0]
    assert all(f"Euro story {n}" in cards for n in range(7))  # five at the top at most, the rest in a row that grows
    assert "<b>Tournament</b>" in page and "Euro story 0" in site.test_client().get("/section/international").data.decode()


def test_the_ticker_and_the_links_under_the_lead(site):
    """21 Nov 2026: a news ticker at the top; the top stories after the first three are one-line links under the lead (the
    fourth and fifth were hidden on a wide screen, and counted as shown)."""
    from app import public

    public._ticker_cache.clear()
    site.config["PUBLIC_TICKER"] = True
    page = site.test_client().get("/").data.decode()
    ticker = page.split('class="ticker"', 1)[1].split("</div></div></div></div>", 1)[0]
    assert "Chelsea&#39;s run goes on" in ticker and "<b>Form</b>" in ticker and ticker.count("aria-hidden") == 1  # one copy for the loop
    assert "nth-child(n+4) { display: none" not in page
    assert 'class="ticker"' in site.test_client().get("/section/europe").data.decode()  # on every page
    with site.test_request_context("/"):  # made once, not once a page: it doubled the export's time
        assert public.ticker() is public.ticker()


def test_a_story_is_dated_on_its_own_day(site):
    """25 Nov 2026: "I played 2-3 games and all the news stories came out on that day". A story shows its event's day
    when that falls after the edition before and not after its own; the newest event comes first within an edition."""
    from app.public import story_day

    with site.app_context():
        issue = WorldSoccerIssue.query.filter_by(publication_date=date(2063, 10, 27), status="published").one()
        run, preview, europe = sorted(issue.articles, key=lambda a: a.sort_order)
        run.lead = {"date": "2063-10-21"}  # a game between the two editions
        preview.lead = {"date": "2063-10-25"}
        europe.lead = {"date": "2063-10-12"}  # before the edition before: news only now
        db.session.commit()
        assert story_day(run) == date(2063, 10, 21) and story_day(europe) == date(2063, 10, 27)
        assert [a.headline for a in stories()] == ["English clubs in Europe", "AEK v Chelsea: what to expect", "Chelsea's run goes on"]
        from app.public import story_url

        with site.test_request_context():
            url = story_url(run)
        page = site.test_client().get(url).get_data(as_text=True)
    assert "21 October 2063" in page and "27 October 2063" not in page.split("<article>")[-1].split("</article>")[0]


def test_match_commentary_is_public_only_for_an_accepted_replay(site):
    from app.models import world

    _league(site)
    pages = site.test_client()
    with site.app_context():
        with db.engines[world.BIND].begin() as c:
            fid = c.exec_driver_sql("select id from fixtures where date = '2063-10-05'").scalar()
            c.execute(world.WorldMatchReplay.__table__.insert(), {"fixture_id": fid, "status": "accepted"})
            entries = [
                {"order": 0, "minute": "Pre", "period": "pre_match", "kind": "build_up", "text": "The scene"},
                {"order": 2, "minute": "45+2'", "period": "first_half", "kind": "goal", "text": "Second strike",
                 "side": 0, "score": [2, 0]},
                {"order": 1, "minute": "45+2'", "period": "first_half", "kind": "goal", "text": "First strike",
                 "side": 0, "score": [1, 0]},
                {"order": 3, "minute": "46'", "period": "second_half", "kind": "goal", "text": "<script>Third</script>",
                 "side": 0, "score": [3, 0]},
                {"order": 4, "minute": "FT", "period": "summary", "kind": "summary", "text": "Final thoughts"},
            ]
            c.execute(world.WorldMatchCommentary.__table__.insert(), {
                "fixture_id": fid, "format": "fm-archive-commentary/1", "version": "test", "entries": entries,
            })
        url = f"/matches/{fid}"
        html = pages.get(url).get_data(as_text=True)
        assert 'href="#commentary"' in html and "no detailed report" not in html
        assert html.index("&lt;script&gt;Third") < html.index("Second strike") < html.index("First strike")
        assert "The scene" in html and "Final thoughts" in html and ">2–0</b>" in html
        assert "Key events only" in html and "Oldest first" in html
        with db.engines[world.BIND].begin() as c:
            c.exec_driver_sql("update match_replays set status='rejected' where fixture_id=?", (fid,))
        html = pages.get(url).get_data(as_text=True)
        assert "As it happened" not in html and "First strike" not in html and "Automated result" in html and 'class="desk-plot"' not in html


def test_shootout_shows_kick_score_separately_from_match_score(site):
    from flask import render_template

    log = {"aggregate": "Level on aggregate", "updates": [
        {"minute": "Pens", "kind": "penalty_kick", "side": 1, "text": "Converted.", "score": [1, 1], "penalties": [3, 4]},
    ]}
    with site.test_request_context():
        html = render_template("public/_commentary.html", page={"commentary": log}, g={"away": {"name": "Visitors"},
                                                                                       "home": {"name": "Hosts"}})
    assert "Level on aggregate" in html and "Visitors" in html and ">3–4</b>" in html and ">1–1</b>" not in html


def test_old_commentary_groups_ambiguous_subs_and_matches_unique_positions():
    from app.public.football import _legacy_changes

    def player(name, pos, on):
        return dict(name=name, end_position=pos, minute_on=54 if on else 0, minute_off=0 if on else 54, red_cards=0)

    squad = {"starters": [player("A", "DM", False), player("B", "D (R)", False), player("C", "DM", False)],
             "subs": [player("X", "DM", True), player("Y", "DM", True), player("Z", "D (R)", True)]}
    event = dict(kind="substitution", side=1, minute="54'", text="Wrong")
    other = dict(event, side=0, text="Other team")
    result = list(_legacy_changes([event, other, event, event], [{}, squad]))
    assert len(result) == 2 and result[1] == other
    assert "Z replaces B (right-back)" in result[0]["text"]
    assert "On (defensive midfielder) — X, Y." in result[0]["text"]
    assert "Off — A, C." in result[0]["text"]


def test_goal_maps_are_chronological_and_safe_to_embed(site):
    from flask import render_template

    def goal(order):
        return {"order": order, "kind": "goal", "side": 1, "minute": f"{order}'", "score": [0, order],
                "text": "Finish", "goal_map": {"steps": [{"kind": "shot", "name": "</script><b>test</b>",
                                                         "a": [100, 1], "b": [106, 0], "number": 7}],
                                               "length": 105, "width": 68}}

    log = {"updates": [goal(2), goal(1)]}
    with site.test_request_context():
        html = render_template("public/_commentary.html", page={"commentary": log},
                               g={"away": {"name": "Visitors"}, "home": {"name": "Hosts"}})
    assert html.index('data-goal="1"') < html.index('data-goal="2"')
    assert html.count('href="#goal-maps"') == 2 and '</script><b>test' not in html


def test_live_match_without_header_and_without_article(site):
    from app.models import world
    from tests.test_story_leads import _match_player

    _league(site)
    with site.app_context(), db.engines[world.BIND].begin() as c:
        fid = c.exec_driver_sql("select id from fixtures where date='2063-10-05'").scalar()
        for side, team in enumerate((630, 662)):
            c.execute(world.WorldMatchTeam.__table__.insert(), dict(
                fixture_id=fid, side=side, team_uid=team, squad=12, passes=300, passes_completed=200,
                corners=1, woodwork=2, clear_cut_chances=0, fouls=8, yellow_cards=1, red_cards=0, as_of=date(2063, 10, 6)))
            c.execute(world.WorldMatchPlayer.__table__.insert(), [
                _match_player(fid, side, i, 100 + side * 20 + i, 7.4, shots=1, booked_minute=62 if i == 2 else 0,
                              start_position="M (C)" if i < 11 else None)
                for i in range(12)])
        c.execute(world.WorldGoal.__table__.insert(), dict(fixture_id=fid, seq=0, minute=45, added_time=2,
                                                            side=0, kind=2, scorer_uid=100))
    page = site.test_client().get(f"/matches/{fid}").data.decode()
    assert page.count('class="pl ') == 22
    assert "Match stats" in page and "Woodwork" in page and "Estimated possession" in page
    assert "Penalty scored" in page and "45+2′" in page and "Yellow card" in page
    assert "no detailed report" not in page and 'id="commentary"' not in page


def test_import_limits_public_stories_before_deduplication(site):
    from app.models import world

    with db.engines[world.BIND].begin() as connection:
        connection.execute(world.WorldSave.__table__.insert(), {"file_name": "main.fm", "game_date": date(2063, 10, 19)})
    client = site.test_client()
    front = client.get("/").get_data(as_text=True)
    assert "Chelsea ten from ten" in front and "run goes on" not in front and "Local preview" not in front
    later = WorldSoccerArticle.query.filter_by(headline="English clubs in Europe").one()
    assert client.get(f"/story/{later.id}").status_code == 404
    with db.engines[world.BIND].begin() as connection:
        connection.execute(world.WorldSave.__table__.update().values(game_date=date(2063, 10, 27)))
    assert client.get(f"/story/{later.id}").status_code == 200
