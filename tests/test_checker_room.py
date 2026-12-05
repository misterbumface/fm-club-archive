"""The fact checker on long pieces (5 Dec 2026): more room, then halves."""
from app import create_app
from app.services import fact_check
from app.services import story_writer


def test_a_long_piece_the_checker_cannot_answer_for_is_checked_in_halves(monkeypatch):
    asked = []

    def answer(model, key, messages, temperature=0.5, retry=True, max_tokens=0):
        text = messages[1]["content"]
        asked.append((len(text), max_tokens))
        if len(asked) == 1:
            raise story_writer.StoryError("The AI model's answer was not a text.")
        return {"claims": [{"sentence": f"part {len(asked) - 1}"}]}

    monkeypatch.setattr(story_writer, "request_json", answer)
    piece = "\n\n".join(" ".join(["word"] * 100) for _ in range(4))
    with create_app("testing").app_context():
        found = fact_check.claims("m", "k", piece, {})
    assert [c["sentence"] for c in found] == ["part 1", "part 2"]
    assert all(t == fact_check.CLAIM_TOKENS for _, t in asked) and len(asked) == 3


def test_a_short_piece_is_not_split(monkeypatch):
    def fail(*a, **k):
        raise story_writer.StoryError("no")

    monkeypatch.setattr(story_writer, "request_json", fail)
    with create_app("testing").app_context():
        assert fact_check.claims("m", "k", "A short brief.\n\nTwo lines.", {}) == []
