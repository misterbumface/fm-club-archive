import json
from datetime import date

from app.models.world_soccer_article import WorldSoccerArticle
from app.services import editions, national_press, outlets, story_writer
from app.services.story_leads import Lead
from tests.test_world_pages import app, small_world  # noqa: F401

DAY = date(2064, 12, 7)
EN, ES = "nation:765", "nation:796"


def story(kind, slug, score=60, beats=(EN,), **facts):
    return Lead(kind, slug, DAY, score, facts, [], set(beats), slug=slug)


def test_round_survives_club_report_and_editor_omission(app):
    english = next(o for o in outlets.ensure_outlets() if o.slug == "english-daily")
    game = "match:2064-12-07:630:99"
    report = story("club_report", "Chelsea", 99, ("home",))
    report.refs = [game]
    roundup = story("league_round", "Premier", 35, (EN, "world", "home"))
    roundup.refs = ["competition:11", game]
    extras = [story("interview", str(i), 100 + i) for i in range(70)]
    plans = editions.plan_editions([report, roundup, *extras], [english], {}, days=2)
    assert {roundup.key, report.key} <= plans[0].must

    def ask(messages):
        paper = json.loads(messages[1]["content"])["papers"][0]
        assert any(c.get("must") and c["story"] == "Premier" for c in paper["candidates"])
        return {
            "papers": [
                {
                    "paper": english.slug,
                    "stories": [{"id": next(c["id"] for c in paper["candidates"] if c["kind"] == "interview")}],
                }
            ]
        }

    edited = editions.edited(plans, ask=ask)[0]
    assert {lead.kind for lead, _ in edited.items} == {"interview", "league_round", "club_report"}
    assert not editions.plan_editions([roundup], [english], {english.id: {roundup.key}})


def test_market_cup_and_europe_are_local_and_prestige_first(app):
    papers = [o for o in outlets.ensure_outlets() if o.slug in {"english-daily", "spanish-daily", "world-soccer"}]
    deal = story("transfer", "signed", 95, (EN, ES, "world", "transfers"), fee_pounds=30_000_000)
    minor = story("transfer", "minor", 40)
    rumour = story("transfer_rumour", "rumour", 200)
    cup = story("cup_round", "cup")
    europe = story("european_nights", "Europe")
    final = story("tie_preview", "major", 50, european_weight=5)
    small = story("preview", "small", 90, european_weight=4)
    sack = story("manager_out", "dismissed", how="sacked")
    plans = editions.plan_editions([deal, minor, rumour, cup, europe, final, small, sack], papers, {}, days=2)
    english = next(p for p in plans if p.outlet.slug == "english-daily")
    assert english.must == {lead.key for lead in (deal, cup, europe, final, sack)}
    assert len(english.items) > len(english.must)
    assert next(p for p in plans if p.outlet.slug == "spanish-daily").must == {deal.key}
    assert all(deal not in p.candidates for p in plans if p.outlet.slug == "world-soccer")


def test_failed_required_article_uses_only_archive_results(app, small_world, monkeypatch):
    with small_world.begin() as con:
        con.exec_driver_sql("update saves set game_date=?", (DAY.isoformat(),))
    paper = next(o for o in outlets.ensure_outlets() if o.slug == "english-daily")
    cup = story("cup_round", "Cup", results=["Chelsea 2-0 Leicester"])
    plans = editions.plan_editions([cup], [paper], {})
    monkeypatch.setattr(editions, "prepare_cycle", lambda *a: (plans, [], 1))
    monkeypatch.setattr(editions, "_write_all", lambda *a: {(paper.id, cup.key): "bad draft"})
    cycle = editions.make_editions(date(2064, 12, 4), DAY, publish=False)
    assert cycle.written == 1 and not cycle.refused
    article = WorldSoccerArticle.query.filter_by(lead_key=cup.key).one()
    assert article.body == "Chelsea 2-0 Leicester" and article.model == "archive-desk"
    assert not article.writer_id
    assert national_press.bulletin(story("interview", "optional"), paper) is None


def test_regular_luna_research_accepts_tools(app, monkeypatch):
    from tests.test_archive_questions import _Reply

    def post(url, headers, json, timeout):
        assert json["reasoning_effort"] == "none" and json["tools"]
        return _Reply({"choices": [{"message": {"content": '{"headline":"News","body":"Text"}'}}]})

    monkeypatch.setattr(story_writer.requests, "post", post)
    story_writer.request_with_questions("gpt-6-luna", "test", [], [{"type": "function"}], None, 10)


def test_one_european_result_is_news_without_domestic_games(small_world):
    from app.services.story_leads import _World
    from app.services.story_leads_now import european_nights
    from tests.test_story_leads_now import _big_cup, _season
    from tests.test_world_pages import CHELSEA

    _season(small_world)
    _big_cup(small_world, (1, 1))
    with small_world.begin() as con:
        con.exec_driver_sql("update clubs set nation_uid=765 where fm_uid=?", (CHELSEA,))
        world = _World(con, date(2063, 9, 1), date(2063, 9, 2), ())
        world._now_leagues = []
        lead = next(x for x in european_nights(world) if EN in x.beats)
        assert lead.facts["priority_competition"] == "UEFA Champions League"
        assert len(lead.facts["fixtures"]) == 1
        assert "aggregate" in lead.facts["results"][0]
