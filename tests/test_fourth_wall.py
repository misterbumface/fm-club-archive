"""The papers stay inside the football world (17 Dec 2026)."""

from datetime import date

import pytest

from app.services import article_writer as aw, fourth_wall, outlets
from tests.test_outlets import _lead, fake_ai  # noqa: F401
from tests.test_world_pages import app, small_world  # noqa: F401


@pytest.mark.parametrize("sentence", [
    "Leonardo’s goal total remains unverified.",
    "But the available records do not establish that Avellino and Salernitana meet in the Italian Cup on 17 December.",
    "The fixture is on the calendar for 18 December, but the archive offers no form guide, stakes or team news.",
    "Lazio and Bologna: a tactical question without a confirmed fixture.",
    "That is the notebook, plainly: no minutes, no goals, no assists.",
    "Watford have just won the Football Manager Cup.",
    "Whether Reuss remains part of the club’s plans beyond that is not established.",
])
def test_steps_outside_the_world(sentence):
    assert fourth_wall.breaks(sentence) == [sentence]


@pytest.mark.parametrize("sentence", [
    "Amine Chaïb joins Quevilly Rouen for £1.4m, a club record.",
    "His career record reads 22 games and seven goals.",
    "Ferro's ten-match record with the pair remains a strong one.",
    "The brief is clear: mid-table is the requirement.",
    "The schedule gives them no gentle build-up.",
    "The keeper made a save forced by a deflection, and the evidence of his form has grown.",
    "Sosa will note that the record has changed hands twice in fourteen months.",
])
def test_football_words_stay_free(sentence):
    assert fourth_wall.breaks(sentence) == []


def test_a_piece_that_keeps_breaking_is_spiked_and_counted(small_world, fake_ai, monkeypatch):
    fourth_wall.reset()
    drafts = iter([
        dict(headline="The total remains unverified", standfirst="", body="The available records do not establish the total."),
        dict(headline="The total remains unverified", standfirst="", body="The available records do not establish the total."),
    ])
    monkeypatch.setattr(aw, "request_with_questions", lambda *a, **k: (next(drafts), []))
    monkeypatch.setattr(aw, "_revise", lambda *a, **k: next(drafts))
    with pytest.raises(fourth_wall.Spiked):
        aw.write_article(outlets.ensure_outlets()[0], _lead(), date(2063, 9, 3), "brief")
    seen = fourth_wall.reset()
    assert seen["rewritten"] == 1


def test_a_writer_can_spike_a_story_that_cannot_stand(small_world, fake_ai, monkeypatch):
    fourth_wall.reset()
    monkeypatch.setattr(aw, "request_with_questions", lambda *a, **k: ({"spike": "no match to place"}, []))
    with pytest.raises(fourth_wall.Spiked, match="no match to place"):
        aw.write_article(outlets.ensure_outlets()[0], _lead(), date(2063, 9, 3), "brief")
    assert fourth_wall.reset()["spiked"] == 1


def test_a_clean_piece_files(small_world, fake_ai, monkeypatch):
    monkeypatch.setattr(aw, "request_with_questions",
                        lambda *a, **k: (dict(headline="Liverpool lift the cup", standfirst="", body="Liverpool won the final."), []))
    article = aw.write_article(outlets.ensure_outlets()[0], _lead(), date(2063, 9, 3), "brief")
    assert article["headline"] == "Liverpool lift the cup"


def test_the_games_hidden_ratings_break_the_wall():
    assert fourth_wall.breaks("Its best eleven rates 169 out of 200 overall, with defence at 168.")
    assert not fourth_wall.breaks("Leipzig are strongest in midfield; their best players are Novillo and Parker.")
