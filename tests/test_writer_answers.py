import json

from app.services.writer_answers import LIMIT, WriterAnswers, encode
from app.services import archive_questions


def test_preview_preserves_source_and_next_unseen_row():
    replies = WriterAnswers()
    rows = [
        {"match": i, "result": f"Team {i} 3-0 Chelsea", "competition": "Champions League", "description": "Ω" * 100}
        for i in range(8)
    ]
    raw = {"data": rows, "next_offset": 16, "source": "Archive", "as_of": "2064-12-11"}
    brief = replies.ask("inspect", {"section": "results", "offset": 8}, lambda: raw)
    assert len(encode(brief)) <= LIMIT
    assert brief["source"] == raw["source"] and brief["as_of"] == raw["as_of"]
    assert brief["next_offset"] == 8 + len(brief["data"])
    assert brief["columns"] == ["match", "result", "competition"]
    assert brief["data"][0] == [0, "Team 0 3-0 Chelsea", "Champions League"]
    request = {"document": brief["detail_document"]}
    assert replies.ask("read", request, None) == raw
    assert "error" in replies.ask("read", dict(request, offset=8), None)
    assert "error" in WriterAnswers().ask("read", request, None)


def test_preview_does_not_change_small_answers_or_invent_zeros():
    replies = WriterAnswers()
    for raw in [{"coverage": "Unavailable"}, {"error": "Missing"}, {"data": [{"goals": 0, "assist": None}]}]:
        assert replies.preview(raw, "goals") == raw
    raw = {"data": [{"quote": "long" * 300}], "source": "Previous writing"}
    short = replies.preview(raw, "read")
    assert short["preview"] and "data" not in short
    assert replies.ask("read", {"document": short["detail_document"]}, None) == raw


def test_large_index_and_nested_lists_keep_complete_rows():
    raw = [dict(competition=i, name="Racing " + str(i), scope="cup") for i in range(98)]
    page = WriterAnswers().preview(raw, "competitions")
    assert len(encode(page)) <= LIMIT and page["next_offset"] == len(page["data"])
    table = {"table": ["Chelsea " * 7] * 30}
    preview = WriterAnswers().preview(table, "league_table")
    assert len(encode(preview)) <= LIMIT
    assert preview["data"]["table"] == table["table"][: len(preview["data"]["table"])]


def test_regular_writer_can_read_details_without_repeating_the_query(monkeypatch):
    desk = object.__new__(archive_questions.Archive)
    desk.answers = WriterAnswers()
    result = {"table": ["1. Chelsea 30 pts"] * 50}
    monkeypatch.setattr(desk, "_league_table", lambda: result)
    preview = json.loads(desk.answer("league_table", {}))
    assert len(encode(preview)) <= LIMIT
    assert json.loads(desk.answer("read", {"document": preview["detail_document"]})) == result


def test_competitions_continue_at_first_omitted_row(monkeypatch):
    from app.services import desk_tools

    raw = [dict(competition=i, name=f"Division {i}", scope="league") for i in range(60)]
    monkeypatch.setattr(desk_tools, "index", lambda desk: raw)
    offset = 0
    seen = []
    replies = WriterAnswers()
    while offset < len(raw):
        args = {"offset": offset}
        page = replies.ask("competitions", args, lambda: desk_tools.lookup(None, "competitions", args))
        assert len(encode(page)) <= LIMIT
        if isinstance(page, list):
            seen.extend(row["competition"] for row in page)
            break
        seen.extend(row[0] for row in page["data"])
        if "next_offset" not in page:
            break
        assert page["next_offset"] > offset
        offset = page["next_offset"]
    assert seen == list(range(60))
