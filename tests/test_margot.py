import json
from app.services import ai_settings, editions, margot, newsroom
from app.services.story_leads import Lead
from tests.test_newsroom import archive, DAY  # noqa: F401
from tests.test_settings import settings_app  # noqa: F401


def test_commission(archive, monkeypatch):
    newsroom._advance(None, DAY)
    writer, second = archive.staff[:2]
    lead = Lead("match", "A match", DAY, 92, refs=["club:1"])
    plan = editions.Plan(archive, [(lead, "lead")], candidates=[lead])
    meeting = margot.Meeting([plan], DAY, lambda s: None)

    def reply(prompt):
        assert second.name in prompt
        return json.dumps(
            {
                "papers": [
                    {
                        "paper": archive.slug,
                        "stories": [{"id": 1, "size": "full", "writer": second.id, "angle": "Who took the corners?"}],
                    }
                ],
                "top": [1],
            }
        )

    monkeypatch.setattr(meeting, "ask", reply)
    plans = editions.edited([plan], ask=meeting)
    newsroom.commission(plans, DAY, meeting.assignments)
    assert plans[0].writers[0]["id"] == second.id
    assert plans[0].writers[0]["angle"] == "Who took the corners?"
    newsroom.commission(plans, DAY, {(archive.slug, lead.key): (-1, "New question?")})
    assert plans[0].writers[0]["id"] in {w.id for w in archive.staff}
    plans[0].writers[0] = {"name": "Columnist"}
    newsroom.commission(plans, DAY, meeting.assignments)
    assert plans[0].writers[0] == {"name": "Columnist"}


def test_bad_row_does_not_discard_valid_assignment(archive, monkeypatch):
    lead = Lead("match", "A match", DAY, 92, refs=["club:1"])
    plan = editions.Plan(archive, [(lead, "lead")], candidates=[lead])
    meeting = margot.Meeting([plan], DAY, lambda s: None)
    monkeypatch.setattr(
        meeting,
        "ask",
        lambda _: json.dumps({"papers": [{"paper": archive.slug, "stories": [{"id": 1, "writer": 3}, {"id": 999}]}]}),
    )
    plans = editions.edited([plan], ask=meeting)
    assert plans[0].items[0][0].key == lead.key
    assert meeting.assignments == {(archive.slug, lead.key): (3, "")}


def test_editor_settings(settings_app):
    client = settings_app.test_client()
    response = client.post(
        "/settings/newsroom",
        data={"editor_model": ai_settings.MARGOT, "top_model": "deepseek-flash", "top_count": "3", "text_checks": "1"},
        follow_redirects=True,
    )
    assert b'value="agent:margot-vale" selected' in response.data
    assert ai_settings.get_editor_model() == ai_settings.MARGOT
    assert ai_settings.ai_model_provider(ai_settings.MARGOT) == "openai"
    assert ai_settings.get_top_model() == "deepseek-flash"


def test_wrong_desk_preserves_other_picks_and_priority(archive, monkeypatch):
    from types import SimpleNamespace
    from app.services import news_editor

    other = SimpleNamespace(id=archive.id + 100, slug="other", name="Other", staff=archive.staff,
                            beats=[], tagline="")
    a = Lead("match", "A", DAY, 92, refs=["club:1"])
    b = Lead("match", "B", DAY, 91, refs=["club:2"])
    c = Lead("match", "C", DAY, 90, refs=["club:3"])
    d = Lead("match", "D", DAY, 89, refs=["club:4"])
    plans = [editions.Plan(archive, [(a, "lead")], candidates=[a, b]),
             editions.Plan(other, [(c, "lead")], candidates=[c, d])]
    progress = []
    meeting = margot.Meeting(plans, DAY, progress.append)
    monkeypatch.setattr(news_editor, "top_count", lambda: 3)
    answer = {"papers": [
        {"paper": archive.slug, "stories": [None, {"id": 4}, {"id": True}, {"id": 2, "angle": "Why B?"},
                                            {"id": 2, "angle": "Duplicate"}]},
        {"paper": "other", "stories": [{"id": 1}]},
        {"paper": [], "stories": []}], "top": [4, True, 2]}
    monkeypatch.setattr(meeting, "ask", lambda _: json.dumps(answer))
    first, second = editions.edited(plans, ask=meeting)
    assert first.items[0][0] == b and first.top == {b.key}
    assert second.items[0][0] == c and not second.top
    assert meeting.assignments == {(archive.slug, b.key): (None, "Why B?")}
    assert "skipped" in progress[-1]


def test_each_paper_meets_at_once_and_a_late_one_keeps_the_points_picks(archive, monkeypatch):
    """17 Dec 2026: one meeting for every paper stalled the cycle. A paper whose meeting misses the deadline keeps the
    points' picks; the others get Margot's."""
    import time
    from types import SimpleNamespace

    other = SimpleNamespace(id=archive.id + 100, slug="other", name="Other", staff=archive.staff, beats=[], tagline="")
    a = Lead("match", "A", DAY, 92, refs=["club:1"])
    b = Lead("match", "B", DAY, 91, refs=["club:2"])
    c = Lead("match", "C", DAY, 90, refs=["club:3"])
    d = Lead("match", "D", DAY, 89, refs=["club:4"])
    plans = [editions.Plan(archive, [(a, "lead")], candidates=[a, b]),
             editions.Plan(other, [(c, "lead")], candidates=[c, d])]
    progress, asked = [], []
    meeting = margot.Meeting(plans, DAY, progress.append)
    monkeypatch.setattr(margot, "PAPER_DEADLINE", 0.3)

    def ask(prompt):
        asked.append(prompt)
        if '"paper":"other"' in prompt:
            assert '"paper":"' + archive.slug + '"' not in prompt  # each meeting sees only its own paper
            time.sleep(1)
            return json.dumps({"papers": [{"paper": "other", "stories": [{"id": 4}]}]})
        return json.dumps({"papers": [{"paper": archive.slug, "stories": [{"id": 2, "angle": "How B was won"}]}]})

    monkeypatch.setattr(meeting, "ask", ask)
    first, second = editions.edited(plans, ask=meeting)
    assert len(asked) == 2
    assert first.items[0][0] == b and meeting.assignments == {(archive.slug, b.key): (None, "How B was won")}
    assert second.items[0][0] == c  # late: the points' pick
    assert any("the points pick for other" in line for line in progress)
