from types import SimpleNamespace
import pytest
from scripts.conference_trial import conference


def test_independent_pitches_shared_brief_and_editor_only_sees_offers():
    staff = [{"name": "A", "background": "privateA"}, {"name": "B", "background": "privateB"}]
    paper = SimpleNamespace(name="Daily", voice="Football")
    wires = []

    def complete(name, role, wire, prompt):
        wires.append(wire)
        if name == "Editor":
            assert "scoop" in prompt and "private" not in prompt.lower()
            return {"commissions": [], "desk_note": "Pass"}
        assert "scoop" not in prompt
        assert "private" + name in role
        assert ("privateB" if name == "A" else "privateA") not in role
        return {"pitches": [{"subject": "scoop", "pitch": "test"}] if name == "A" else []}

    result = conference({"morning": "2064-12-04"}, paper, staff, complete)
    assert len(wires) == 3 and len(set(wires)) == 1
    assert not result["editor"]["commissions"] and not result["pitches"][1]["pitches"]
    with pytest.raises(ValueError):
        conference(
            {"morning": "2064-12-04"}, paper, staff, lambda *a: {"pitches": [], "commissions": [{"writer": "Guest"}]}
        )
