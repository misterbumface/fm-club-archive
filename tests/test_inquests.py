"""The inquest (23 Nov 2026): a favourite out earlier than its squad promised, and the manager's choices."""

from __future__ import annotations

from app.services import inquests


def test_what_a_squad_promised_and_how_deep_a_round_is():
    assert [inquests._expected_depth(rank, 24) for rank in (1, 2, 3, 4, 5, 6, 7)] == [5, 5, 4, 4, 3, 3, None]
    assert [inquests._depth(name) for name in ("Group D", "Last 16", "Quarter-finals", "Semi-finals", "Third-place play-off", "Final")] == [0, 2, 3, 4, 4, 5]
    assert inquests.DEPTH_WORDS[inquests._depth("Semi-finals")] == "the semi-finals"


def test_the_shape_at_kick_off_from_the_starters_slots():
    slots = ["GK", "D (R)", "D (C)", "D (C)", "D (L)", "DM", "M (C)", "M (C)", "AM (R)", "AM (L)", "ST (C)", None]
    assert inquests._shape([{"start_position": s} for s in slots]) == "4-1-2-2-1"
    assert inquests._shape([{"start_position": "GK"}]) is None
