import json
from datetime import date
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from app.services import ai_settings as settings, article_writer as writer, luna
from app.services.story_leads import Lead
from tests.test_settings import settings_app  # noqa: F401

DAY = date(2064, 12, 11)


def test_luna_is_only_a_top_story_choice(settings_app):
    client = settings_app.test_client()
    settings.set_papers_model("deepseek-flash")
    settings.set_checker_model(settings.VERA)
    html = client.post(
        "/settings/newsroom",
        data=dict(editor_model=settings.MARGOT, top_model=settings.LUNA, top_count=3, text_checks=1),
        follow_redirects=True,
    ).get_data(as_text=True)
    assert html.count('value="agent:luna"') == 1
    assert 'value="agent:luna" selected' in html
    assert settings.get_top_model() == settings.LUNA
    assert settings.get_top_count() == 3
    assert settings.get_papers_model() == "deepseek-flash"
    assert settings.get_checker_model() == settings.VERA
    assert settings.get_editor_model() == settings.MARGOT
    assert settings.ai_model_provider(settings.LUNA) == "openai"
    with pytest.raises(ValueError):
        settings.set_papers_model(settings.LUNA)


def test_marquee_voice_and_revision(settings_app):
    settings_app.config.update(OPENAI_API_KEY="test", DEEPSEEK_API_KEY="test")
    settings.set_checker_model(settings.VERA)
    settings.set_newsroom(settings.MARGOT, settings.LUNA, 3, False)
    settings.set_papers_model("deepseek-flash")
    outlet = SimpleNamespace(name="Daily", tagline="", voice="Local")
    lead = Lead("match", "The match", DAY, 92, refs=[])
    journalist = dict(name="Paco Esteve", id=21, style="Dry historian", angle="Who changed the game?")
    reply = SimpleNamespace(output_text=json.dumps(dict(headline="The game", body="A detail.\n\nBy Luna")))
    with (
        patch.object(writer, "article_notebook", return_value={}),
        patch.object(writer.memories, "for_notebook", return_value=[]),
        patch.object(writer, "overused_phrases", return_value=[]),
        patch.object(luna, "session", return_value=reply) as agent,
        patch.object(writer, "get_checker_model", return_value=settings.VERA),
        patch.object(writer.vera, "check", side_effect=[
            [writer.fact_check.Finding("The game", {"kind": "vera"}, "wrong", "Revise")], []
        ]),
        patch.object(
            writer, "_ask_with_questions", return_value=dict(headline="News", body="Copy", standfirst="")
        ) as flash,
    ):
        draft = writer.write_article(outlet, lead, DAY, writer=journalist, top=True)
        assert draft["body"] == "A detail." and draft["byline"] == "Paco Esteve"
        assert draft["model"] == settings.LUNA and draft["writer_id"] == 21
        assert draft["marquee"] and draft["editor_question"] == journalist["angle"]
        assert [c.kwargs["limit"] for c in agent.call_args_list] == [4, 0]
        for call in agent.call_args_list:
            assert call.args[:3] == ("Luna", "test", DAY)
            assert all(x in call.args[3] for x in ("Dry historian", "Paco Esteve", "Who changed the game?"))
        assert "Revise" in agent.call_args.args[3]
        normal = writer.write_article(outlet, lead, DAY, writer=journalist)
        assert normal["model"] == "deepseek-flash"
        assert flash.call_count == 1 and agent.call_count == 2


def test_latest_correction_reaches_luna(settings_app):
    reply = SimpleNamespace(output_text=json.dumps(dict(headline="Title", body="Text")))
    messages = [{"content": x} for x in ("brief", "notes", "old draft", "old issue", "latest draft", "new issue")]
    with patch.object(luna, "session", return_value=reply) as agent:
        luna.write("test", DAY, messages, {})
    prompt = agent.call_args.args[3]
    assert "latest draft" in prompt and "new issue" in prompt and "old draft" not in prompt


def test_literal_paragraphs_in_luna_copy(settings_app):
    reply = SimpleNamespace(output_text='{"headline":"Match","body":"First.\n\nSecond."}')
    with patch.object(luna, "session", return_value=reply):
        draft = luna.write("test", DAY, [{"content": "brief"}, {"content": "notes"}], {})
    assert draft["body"] == "First.\n\nSecond."


@pytest.mark.parametrize("top", [True, False])
def test_only_commission_and_own_answers_reach_writer(settings_app, top):
    settings_app.config.update(OPENAI_API_KEY="test", DEEPSEEK_API_KEY="test")
    settings.set_checker_model(settings.VERA)
    settings.set_newsroom(settings.MARGOT, settings.LUNA, 3, False)
    settings.set_papers_model("deepseek-flash")
    lead = Lead("club_report", "Match", DAY, 90, refs=["match:2064-12-11:1:2", "club:2"])
    reporter = dict(name="Paco", style="Wry", angle="Who changed the game?",
                    past_coverage={"headline": "PRIVATE"})
    # 17 Dec 2026: the story's notebook is handed to the writer and the checker; the writer's past coverage is not
    local = dict(match_report=dict(fixture_id=32, line_ups=["HANDED"]), clubs=["HANDED"],
                 story={"facts": {"home": "Lazio", "away": "Bologna", "score": "2-1"}})
    article = dict(headline="Title", body="Text")
    calls = []

    def agent(name, key, day, prompt, connections, record, limit):
        calls.append(prompt)
        if len(calls) == 1:
            record("match_file", {"fixture": "32"}, {"data": "RESEARCH"})
        return SimpleNamespace(output_text=json.dumps(article))

    def model(name, key, messages, tools, answer, limit, temperature):
        calls.append(json.dumps(messages))
        assert {"match_file", "read", "inspect"} <= {t["function"]["name"] for t in tools}
        assert limit == 4
        answer("match_file", {"fixture": "32"})
        return article, []

    def fix(name, key, messages, temperature):
        calls.append(json.dumps(messages))
        return article

    with (
        patch.object(writer, "article_notebook", return_value=local),
        patch.object(writer.memories, "for_notebook", return_value=["HANDED"]),
        patch.object(luna, "session", side_effect=agent),
        patch.object(writer.desk_tools, "lookup", return_value={"data": "RESEARCH"}),
        patch.object(writer, "request_with_questions", side_effect=model),
        patch.object(writer, "request_json", side_effect=fix),
        patch.object(writer, "get_checker_model", return_value=settings.VERA),
        patch.object(writer.vera, "check", return_value=[
            writer.fact_check.Finding("Title", {"kind": "vera"}, "wrong", "Revise")
        ]) as review,
    ):
        writer.write_article(SimpleNamespace(name="Daily"), lead, DAY, writer=reporter, top=top)
    initial, correction = calls
    assert all(x in initial for x in ["Wry", "Who changed the game?", "fixture 32", "club:2"])
    assert "PRIVATE" not in initial + correction and "HANDED" in initial
    assert "RESEARCH" not in initial and "RESEARCH" in correction and "Revise" in correction
    records = review.call_args.args[3]["desk_records"]
    assert records["story"]["facts"] == {"home": "Lazio", "away": "Bologna", "score": "2-1"}
    assert records["match_report"] == {"line_ups": ["HANDED"]}  # fixture_id is for the desk, not the writer
    assert "Lazio" in initial and "Lazio" in correction
    assert "answers_from_the_archive" in review.call_args.args[3]
    assert "PRIVATE" not in json.dumps(review.call_args.args[3])


@pytest.mark.parametrize("kind,facts", [
    ("preview", dict(competition="Italian Cup", date="2064-12-18", home="Lazio", away="Bologna")),
    ("transfer_interest", dict(player="McLellan", club="PSG", clubs_after_him=["Watford"], rumoured=["Town"])),
    ("club_record", dict(goals=41, previous_record=40, previous_record_holder="Schumann")),
    ("milestone", dict(club_goals=204, season="2064/65")),
])
def test_shared_records_are_compact_and_dated(kind, facts):
    lead = Lead(kind, "Pitch", DAY, 90, facts={"goals": 999})
    notes = {"story": {"facts": {**facts, "last_meetings": ["x" * 800] * 20, "memory": "PRIVATE"}}}
    packet = writer.commission_facts(lead, notes)
    assert packet["event"] == kind and packet["lead_date"] == str(DAY)
    assert packet["facts"] == {**facts, "last_meetings": ["x" * 800] * 2}
    assert len(writer.desk_notes(packet)) <= writer.DESK_LIMIT
