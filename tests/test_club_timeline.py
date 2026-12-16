from app.services.club_timeline import anchors, chapters, compose, decades

CUPS = [{"competition_uid": 9, "competition": "Cup", "seasons": ["2049/50", "2052/53"]}]
BOSSES = [{"person_uid": 3, "name": "Jo Lee", "started": "2048-01-03"}]


def test_legacy_long_heading_and_manager_link():
    text = "The Jo Lee Era and European Glory\n\nJo Lee won the cup.\n\nOrigins\n\nThe club began here."
    sections = chapters(text, CUPS, BOSSES, [])
    assert [s["heading"] for s in sections] == ["The Jo Lee Era and European Glory", "Origins"]
    assert sections[0]["person"][0] == 3 and sections[0]["stamp"] == "2048"
    assert [d["year"] for d in decades(CUPS)] == [2040, 2050]
    assert decades([]) == []
    assert compose(text, {}) == text


def test_agent_events_must_resolve_to_correct_record():
    notebook = dict(honours=CUPS, managers=[{"name": "Jo Lee", "from": "2048-01-03"}],
                    timeline_dates=anchors(CUPS, BOSSES))
    draft = [{"heading": "Jo Lee arrives", "paragraphs": ["A new manager."],
              "event": {"manager": "Jo Lee", "from": "2048-01-03"}},
             {"heading": "Cup triumph", "paragraphs": ["They won."],
              "event": {"season": "2049/50", "competition": "Cup"}}]
    text = compose(draft, notebook)
    assert [s["stamp"] for s in chapters(text, CUPS, BOSSES, [])] == ["2048", "2049/50"]
    draft[0]["event"]["manager"] = "Somebody else"
    draft[1]["event"]["competition"] = "Other cup"
    assert "·" not in compose(draft, notebook)
    assert compose([{"heading": "Incomplete"}], notebook) == ""
