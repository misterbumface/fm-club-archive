from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.services import editorial_evidence as evidence
from app.services.fact_check import problems
from scripts.press_trial import assignments, validate_reviews


def test_three_across_network():
    def job(key, score, top=False, size="lead"):
        return (None, SimpleNamespace(key=key, score=score, kind="match", refs=["match:" + key]), size, top)

    jobs = [
        job("one", 1, True),
        job("one", 3, True),
        job("brief", 9, False, "brief"),
        job("two", 2),
        job("three", 4),
        job("four", 6),
    ]
    assert assignments(jobs) == {1, 4, 5}


def test_incomplete_review():
    r = dict(id=1, decision="RUN", reason="OK", change="")
    with pytest.raises(ValueError):
        validate_reviews([r, r], [dict(id=1), dict(id=2)])


@pytest.mark.parametrize(
    "kind,sentence,story",
    [
        ("place", "Both have ten points from four games in the Conference League phase.", {}),
        (
            "record",
            "They won 25 of those 38, drew seven, lost six, and finished on 82 points.",
            {"kind": "anniversary"},
        ),
        (
            "form",
            "Hertha have taken three wins and a draw from their last four in this competition.",
            {"facts": {"competition": "UEFA Europa League"}},
        ),
        ("player_season", "Daniel Pérez has started three games in the position and scored once.", {}),
    ],
)
def test_wrong_scope_cannot_cut(kind, sentence, story):
    checker = Mock()
    findings = list(evidence.model_checks(checker, [dict(kind=kind, sentence=sentence)], sentence, dict(story=story)))
    assert findings[0].verdict == "unknown" and not problems(findings)
    checker.check.assert_not_called()


def test_still_checks_domestic_league_in_european_preview():
    s = "Fortuna sit sixth in the Eredivisie."
    facts = {"home_in_their_own_league": "Eredivisie: 18", "competition": "UEFA Europa Conference League"}
    checker = Mock()
    list(evidence.model_checks(checker, [dict(kind="place", sentence=s, position=6)], s, dict(story=dict(facts=facts))))
    checker.check.assert_called_once()
