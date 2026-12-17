"""Offline checks for the on-demand reporting connection."""

from datetime import date

import pytest

from app.models import world

from app.services.archive_research import Research
from scripts.luna import definitions, index, lookup
from tests.test_story_leads_now import LEAGUE, SCORER, _match_player, _season
from tests.test_world_pages import app, small_world  # noqa: F401


def test_free_choice_no_anchor(small_world):  # noqa: F811
    _season(small_world)
    with small_world.connect() as c:
        desk = Research(c, date(2063, 8, 24))
        assert not desk.fixture
        assert LEAGUE in [r["competition"] for r in index(desk)]
        rows = lookup(desk, "results", dict(competition=str(LEAGUE), since="2063-08-01"))["data"]
        assert rows and max(str(r["date"]) for r in rows) == "2063-08-24"
        assert lookup(desk, "match_file", dict(fixture=str(rows[0]["fixture"])))["data"]["home"] == rows[0]["home"]
        row = rows[0]
        ref = f"match:{row['date']}:{row['home_uid']}:{row['away_uid']}"
        assert lookup(desk, "match_file", dict(fixture=ref))["data"]["home"] == row["home"]
        c.execute(
            world.WorldMatchPlayer.__table__.insert(),
            dict(_match_player(rows[0]["fixture"], 0, SCORER, 0.2, 1, 2), played=1),
        )
        recent = lookup(desk, "inspect", dict(subject=f"person:{SCORER}", section="recent_performances"))
        assert recent["data"][0]["competition_uid"] == LEAGUE
        assert recent["data"][0]["competition"]
        for name, args in [
            ("results", dict(competition=LEAGUE, since="2063-08-25")),
            ("execute", {}),
            ("results", dict(competition="1 OR 1")),
        ]:
            with pytest.raises(ValueError):
                lookup(desk, name, args)
        names = [tool["name"] for tool in definitions()]
        assert len(names) == len(set(names))
        assert "match_file" in names and "replay" not in names
