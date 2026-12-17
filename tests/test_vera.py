import json
from datetime import date
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from app.services import ai_settings, article_writer, vera
from app.services.story_writer import StoryError
from tests.test_settings import settings_app  # noqa: F401


def test_vera_slot(settings_app):
    client = settings_app.test_client()
    before = ai_settings.get_papers_model(), ai_settings.get_top_model()
    response = client.post("/settings/checker-model", data={"checker_model": ai_settings.VERA}, follow_redirects=True)
    assert b'value="agent:vera-sokolov" selected' in response.data
    assert ai_settings.get_checker_model() == ai_settings.VERA
    assert ai_settings.ai_model_provider(ai_settings.VERA) == "openai"
    assert (ai_settings.get_papers_model(), ai_settings.get_top_model()) == before
    client.post("/settings/checker-model", data={"checker_model": "gpt-6-luna"})
    assert ai_settings.get_checker_model() == "gpt-6-luna"


def test_only_cited_contradictions():
    item = dict(quote="three days", verdict="contradicted", source="fixture 1561286", truth="six days")
    checks = [dict(item, verdict=v) for v in ("unverified", "opinion", "supported")] + [item]
    findings = vera.corrections(json.dumps(dict(checks=checks)), "three days earlier")
    assert len(findings) == 1 and findings[0].sentence == "three days"
    for invalid in [[], [dict(item, source="")], [dict(item, quote="absent")]]:
        with pytest.raises(ValueError):
            vera.corrections(json.dumps(dict(checks=invalid)), "three days earlier")


def test_vera_sends_back_only_errors(settings_app):
    ai_settings.set_checker_model(ai_settings.VERA)
    day = date(2064, 12, 11)
    article = dict(headline="At Cluj", standfirst="", body="Cluj won. What a night.")
    fixed = dict(article, body="Chelsea won. What a night.")
    issue = SimpleNamespace(output_text=json.dumps(dict(checks=[
        dict(quote="Cluj won", verdict="contradicted", source="1561286", truth="Chelsea won")])))
    ok = SimpleNamespace(output_text='{"checks":[{"verdict":"supported"}]}')
    args = ("unused", "unused", "", {}, article, SimpleNamespace(kind="report", refs=[]), day)
    with patch.object(vera, "run", side_effect=[issue, ok, issue, ValueError()]), \
            patch.object(article_writer, "_ask", side_effect=[fixed, article]), \
            patch.object(article_writer.fact_check, "claims", side_effect=AssertionError):
        assert article_writer._fact_checked(*args) == fixed
        assert article_writer._fact_checked(*args)["body"] == "What a night."
        with pytest.raises(StoryError, match="could not complete"):
            article_writer._fact_checked(*args)


def test_archive_recalculates_relative_days():
    from sqlalchemy import create_engine
    from functools import partial

    engine = create_engine("sqlite://")
    with engine.begin() as c:
        c.exec_driver_sql("create table fixtures (id, date, home_goals, away_goals)")
        c.exec_driver_sql("insert into fixtures values (1,'2064-12-03',1,3), (2,'2064-12-09',0,3)")
    gap = partial(vera.fixture_gap, engine, date(2064, 12, 11))
    item = dict(quote="three days earlier", verdict="supported", fixture_pair=[1, 2])
    findings = vera.corrections(json.dumps(dict(checks=[item])), item["quote"], gap)
    assert len(findings) == 1 and findings[0].truth.startswith("6 days earlier")
    item.update(quote="six days earlier", verdict="contradicted")
    assert not vera.corrections(json.dumps(dict(checks=[item])), item["quote"], gap)
    with pytest.raises(KeyError):
        vera.fixture_gap(engine, date(2064, 12, 5), 1, 2)


def test_quote_repair_is_local_and_advice_is_nonblocking():
    def problem(q):
        return dict(quote=q, verdict="contradicted", source="fixture 32", truth="one")
    bad = problem("a substitute")
    checks = [problem("two goals"), bad, dict(verdict="advisory"), dict(verdict="opinion"),
              dict(problem("Sunday"), verdict="unverified")]

    def repair(items):
        assert [x["check"] for x in items] == [bad]
        return json.dumps(dict(checks=[problem("The sub")]))

    findings = vera.corrections(json.dumps(dict(checks=checks)), "Two goals on Sunday. The sub.", repair=repair)
    assert {(f.sentence, f.verdict) for f in findings} == {
        ("Two goals", "wrong"), ("The sub", "wrong"), ("Sunday", "unsupported")}
    with pytest.raises(ValueError, match="ambiguous"):
        vera.corrections(json.dumps(dict(checks=[problem("goal")])), "Goal GOAL")


@pytest.mark.parametrize("phrase,delta,wrong", [
    ("before that", -7, False), ("days after", 3, False), ("four days after", 3, True),
    ("a week after", 7, False), ("two days before", 2, True)])
def test_comparison_phrases(phrase, delta, wrong):
    checks = [dict(quote=phrase, verdict="supported", fixture_pair=[2, 1])]
    assert bool(vera.corrections(json.dumps(dict(checks=checks)), phrase, lambda a,b: delta)) == wrong


def test_only_one_revision_even_for_new_evidence(settings_app):
    ai_settings.set_checker_model(ai_settings.VERA)
    def report(word):
        item = dict(quote=word, verdict="contradicted", source="game", truth="remove")
        return SimpleNamespace(output_text=json.dumps(dict(checks=[item])))
    article = dict(headline="At Cluj", standfirst="", body="Town won. What a night.")
    args = ("unused", "unused", "", {}, article, SimpleNamespace(kind="report", refs=[]), date(2064,12,11))
    fixed = dict(article, body="Allen scored the winner. What a night.")
    with patch.object(vera, "run", side_effect=[report("Town won"), report("Allen scored")]) as run, \
            patch.object(article_writer, "_ask", return_value=fixed) as ask:
        assert article_writer._fact_checked(*args)["body"] == "What a night."
        assert ask.call_count == 1 and run.call_count == 2


def test_mainz_and_rosario_trivia_never_trigger_rewrites(settings_app):
    ai_settings.set_checker_model(ai_settings.VERA)
    article = dict(headline="Mainz", standfirst="33 goals in 113 appearances.",
                   body="26 league appearances. Rosario Central have three games to play. “We meant business.”")
    checks = [dict(quote=q, verdict="contradicted", truth="count differs", source="season")
              for q in ["113 appearances", "26 league appearances", "three games to play"]]
    checks.append(dict(quote="We meant business", category="colour", verdict="unverified"))
    args = ("unused", "unused", "", {}, article, SimpleNamespace(kind="report", refs=[]), date(2064,12,11))
    with patch.object(vera, "run", return_value=SimpleNamespace(output_text=json.dumps(dict(checks=checks)))) as run, \
            patch.object(article_writer, "_revise", side_effect=AssertionError):
        assert article_writer._fact_checked(*args) == article
        assert run.call_count == 1


@pytest.mark.parametrize("category,quote", [
    ("transfer", "Allen signed for City"), ("competition", "Cluj qualified"),
    ("result", "Town won"), ("scorer", "Allen scored"), ("venue", "at Stamford Bridge")
])
def test_major_errors_still_intervene(category, quote):
    for verdict in ("unverified", "contradicted"):
        item = dict(category=category, quote=quote, verdict=verdict, truth="check event", source="archive")
        assert vera.corrections(json.dumps(dict(checks=[item])), quote)[0].sentence == quote


def test_smart_quotes_keep_the_actual_draft_span():
    item = dict(quote="“We can’t lose.”", verdict="unverified", source="notebook", truth="No transcript")
    original = '"We can\'t lose."'
    assert vera.corrections(json.dumps(dict(checks=[item])), original)[0].sentence == original


def test_revision_uses_evidence_without_replaying_notebook(settings_app):
    from app.services.vera_memory import Case

    case = Case()
    day = date(2064, 12, 11)
    text = "Final\nOne win\n\nWe meant business.\n\nTwo wins."
    items = [
        dict(quote="One win", truth="W1 D2 L3", source="fixture list", verdict="supported"),
        dict(quote="We meant business.", truth="colour", source="writer", verdict="opinion"),
        dict(quote="Two wins", truth="One win", source="fixture list", verdict="contradicted"),
    ]
    reply = SimpleNamespace(output_text=json.dumps({"checks": items}))
    ok = SimpleNamespace(output_text='{"checks":[{"verdict":"advisory"}]}')
    with patch.object(vera, "run", side_effect=[reply, ok, ok]) as run:
        notebook = {"long": "notebook marker", "desk_records": {"facts": {"club_goals": 204}}}
        assert vera.check("key", day, text, notebook, case)
        fixed = text.replace("Two wins", "One win")
        assert not vera.check("key", day, fixed, notebook, case)
        payload = json.loads(run.call_args.args[2].splitlines()[-1])
        assert "notebook" not in payload and 6 in payload["review_lines"]
        assert payload["desk_records"] == notebook["desk_records"]
        assert payload["prior_evidence"] == [["One win", "W1 D2 L3", "fixture list"],
                                             ["Two wins", "One win (fixture list)", "wrong"]]
        vera.check("key", date(2064, 12, 12), fixed, notebook, case)
        assert "notebook marker" in run.call_args.args[2]


def test_shared_evidence_is_scoped_to_world_and_cutoff(tmp_path):
    from sqlalchemy import create_engine
    from app.services.vera_memory import evidence, snapshot

    day = date(2064, 12, 11)
    path = tmp_path / "world"
    path.touch()
    engine = create_engine("sqlite:///" + str(path))
    scope = snapshot(engine, day)
    args = {"fixture": "1"}
    assert evidence(scope, "match_file", args, lambda: [1]) == [1]
    assert evidence(scope, "match_file", args, lambda: [2]) == [1]
    assert evidence(scope, "match_file", {"fixture": "2"}, lambda: [2]) == [2]
    for i in [3, 4]:
        assert evidence(scope, "inspect", args, lambda i=i: [i]) == [i]
    assert snapshot(engine, date(2064, 12, 10)) != scope
    (tmp_path / "world-wal").write_bytes(b"import")
    assert evidence(snapshot(engine, day), "match_file", args, lambda: [5]) == [5]


def test_form_totals_require_same_team_and_window():
    facts = dict(team="Saints", points_from_them="5 of 18",
                 the_last_games=["a, Saints won", "b, a draw", "c, a draw"] + ["d, City won"] * 3)
    record = vera.form_record({"story": {"facts": facts}})
    assert record == dict(team="Saints", games=6, wins=1, draws=2, losses=3)
    for line in ["Saints have won only twice in those six matches", "Saints lost 2 of their last 6 games"]:
        assert [x.sentence for x in vera.form_errors(line, record)] == [line]
    for line in ["City won twice in those six matches", "Saints won twice in those ten matches",
                 "Saints have won once in their last six games"]:
        assert not list(vera.form_errors(line, record))


def test_revision_retains_primary_match_evidence(settings_app):
    from app.services.vera_memory import Case

    case = Case()
    day = date(2064, 12, 9)
    goal = dict(scorer="Sergio Benito", delivery={"by": "Formicola"})
    shot = dict(player="Sergio Benito", minute="73")
    notebook = dict(match_report=dict(fixture_id=1561898, replay=dict(goals=[goal], key_chances=[shot])))
    reply = SimpleNamespace(output_text='{"checks":[{"verdict":"supported"}]}')
    with patch.object(vera, "run", return_value=reply) as run:
        vera.check("key", day, "Benito had his first chance.", notebook, case)
        vera.check("key", day, "Benito had a chance.", notebook, case)
        data = json.loads(run.call_args.args[2].splitlines()[-1])
        assert data["fixture_id"] == 1561898
        assert data["selected_chances"] == [shot]
        assert data["archive_replay_goals"] == [goal]
        assert "notebook" not in data


def test_venue_records_use_actual_completed_fixtures_only():
    from sqlalchemy import create_engine

    engine = create_engine("sqlite://")
    with engine.begin() as c:
        c.exec_driver_sql("create table fixtures (id, date, home_uid, away_uid, home_goals, away_goals)")
        c.exec_driver_sql("create table teams (fm_uid, name)")
        c.exec_driver_sql("create table match_reports (fixture_id, stadium)")
        c.exec_driver_sql("insert into match_reports values (8, 'The Ground')")
        c.exec_driver_sql("insert into teams values (1,'Town'), (2,'City')")
        c.exec_driver_sql("""insert into fixtures values
          (7,'2064-12-03',1,2,1,3), (8,'2064-12-08',2,1,0,3),
          (9,'2064-12-24',1,2,0,1), (10,'2064-12-07',1,2,null,null)""")
    notes = {"answers_from_the_archive": [
        {"answer": {"source": "archive", "columns": ["match", "result"], "data": [[7, "reversed teams"]]}},
        {"answer": {"source": "archive", "data": [{"match": 7}, {"match": 8}, {"match": 9}, {"match": 10}]}},
        {"answer": [{"competition": 7}]},
    ]}
    venues = vera.venue_records(engine, date(2064, 12, 11), notes, "At the Ground")
    assert venues[0][-1] == "The Ground" and venues[1][-1] is None
    assert vera.venue_records(engine, date(2064, 12, 11), notes) == [
        [8, "2064-12-08", "City", "Town"], [7, "2064-12-03", "Town", "City"]
    ]


def test_rhetoric_does_not_trigger_a_historical_search(settings_app):
    def respond(key, day, prompt, connections, evidence):
        fetch = lambda: {"historical": True}
        result = evidence("inspect", {"section": "meetings:123"}, fetch)
        assert bool(result.get("historical")) == ("last six meetings" in prompt)
        assert evidence("inspect", {"section": "results"}, fetch) == {"historical": True}
        return SimpleNamespace(output_text='{"checks":[{"verdict":"opinion"}]}')

    with patch.object(vera, "run", side_effect=respond):
        for phrase in ("They cannot beat Town.", "They won the last six meetings with Town."):
            assert not vera.check("key", date(2064, 12, 11), phrase, {})


def test_elapsed_span_uses_absolute_gap():
    item = dict(quote="in seven days", verdict="supported", fixture_pair=[1, 2])
    reply = json.dumps(dict(checks=[item]))
    assert not vera.corrections(reply, item["quote"], lambda a, b: -7)
    assert vera.corrections(reply, item["quote"], lambda a, b: 8)[0].verdict == "wrong"


def test_cut_retains_voice_and_holds_empty_copy():
    lead = SimpleNamespace(headline="At the ground")
    draft = dict(headline="Allen signed", standfirst="Allen signed today.",
                 body="“What a night!” Allen signed today. The crowd roared.")
    issue = article_writer.fact_check.Finding("Allen signed", {"kind": "vera"}, "wrong", "No move")
    cleaned = article_writer._trim_disputes(draft, [issue], lead)
    assert cleaned == dict(headline=lead.headline, standfirst="", body="“What a night!” The crowd roared.")
    with pytest.raises(StoryError):
        article_writer._trim_disputes(dict(draft, body="Allen signed."), [issue], lead)
