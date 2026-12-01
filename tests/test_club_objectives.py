"""Club Vision (22 Nov 2026): the board's and supporters' objectives read from the save, judged from the archive's facts."""

import struct
from datetime import date

from app.services import fm_save
from tests.test_world_pages import app, small_world  # noqa: F401


def _record(side: int, kind: int, importance: int, club: int | None = None, number: int = -1) -> bytes:
    ref = struct.pack("<H", club + 1) if club is not None else b"\xff\xff"
    return (b"\x00\x06" + bytes([side]) + b"\x00\x00\x01\x00\x6c\x07" + b"\xff" * 4 + b"\x00\x00\x01" + bytes([kind, importance])
            + b"\x01" + ref + b"\x00\x03" + b"\x9a\x1a\x10\x08" + b"\x01\x00\x6c\x07" + struct.pack("<i", number))


def test_the_objectives_are_read_with_their_club_importance_and_number():
    """The bytes as Vision-A has them: Chelsea (index 414) wants Millwall (469) beaten, Desired; over-34s on one-year deals."""
    body = (b"\x01\x05" + struct.pack("<H", 415) + b"\x00\x00\x9a\x1a\x10\x08\x03"
            + _record(2, 0xB5, 7, club=469) + _record(1, 0x51, 2, number=34) + _record(1, 0x7a, 5))
    found = fm_save.read_club_objectives(b"\x00" * 40 + body + b"\x00" * 40)
    millwall, contracts, unknown = found[414]
    assert (millwall.side, millwall.club, fm_save.importance_name(millwall.importance)) == (fm_save.SUPPORTERS, 469, "Desired")
    assert fm_save.OBJECTIVE_TEXTS[contracts.kind].format(n=contracts.number) == "Maximum one-year contracts for players over the age of 34"
    assert contracts.side == fm_save.BOARD and contracts.set_on == date(2064, 6, 2) and unknown.kind not in fm_save.OBJECTIVE_TEXTS
    assert [fm_save.importance_name(n) for n in (0, 2, 5, 8, 10)] == ["Not important", "Favored", "Preferred", "Desired", "Required"]


def test_a_dated_target_is_read_with_its_deadline_and_competition():
    """23 Nov 2026 (Astra's notes): Chelsea's FA Cup target as Vision-J has it: byte 3 is 03 and bytes 5-8 a real date,
    which the first pattern missed; the competition key 664 is the FA Cup, due at the end of 2064/65."""
    fa_cup = bytes.fromhex("00 06 01 03 00 b0 22 10 08 ff ff ff ff 01 00 01 0a 01 01 98 02 00 19 08 4b 10 08 9a 72 11 08 03 00 00 00")
    body = (b"\x01\x05" + struct.pack("<H", 415) + b"\x00\x00\x9a\x1a\x10\x08\x02" + _record(2, 0x9B, 10) + fa_cup)
    standing, target = fm_save.read_club_objectives(b"\x00" * 40 + body + b"\x00" * 40)[414]
    assert standing.due is None and standing.competition_key is None
    assert (target.side, target.kind, target.importance, target.competition_key, target.club) == (fm_save.BOARD, 0x0A, 1, 664, None)
    assert target.due.year == 2065 and target.due.month == 6
    assert fm_save.target_text(target.kind, "English FA Cup", target.number) == "Reach the latter stages of the English FA Cup (at least the quarter-finals)"
    assert fm_save.target_text(0x0A, "UEFA Champions League", 3) == "Reach the latter stages of the UEFA Champions League (at least the quarter-finals)"
    assert fm_save.target_text(0x10, "Sky Bet League One", 2) == "Win automatic promotion to the Sky Bet League One"
    assert fm_save.target_text(0x29, None, 10) == "Repair the club's financial damage" and fm_save.target_text(0x08, None, 14) is None


def test_the_targets_are_judged_for_their_season_and_the_later_ones_are_the_plan(small_world):
    from app.extensions import db
    from app.models import world
    from app.services import club_objectives
    from tests.test_story_leads_now import _season
    from tests.test_world_pages import CHELSEA, LEAGUE

    _season(small_world)
    row = {"club_uid": CHELSEA, "side": "board", "importance": 10, "subject_club_uid": None, "number": None, "set_on": None, "as_of": date(2063, 9, 3)}
    with small_world.begin() as c:
        c.execute(world.WorldClubObjective.__table__.insert(), [
            {**row, "seq": 0, "kind": 0x01, "text": "Win the English Premier Division", "due": date(2064, 6, 1), "competition_uid": LEAGUE},
            {**row, "seq": 1, "kind": 0x01, "text": "Win the UEFA Champions League", "due": date(2066, 6, 1), "competition_uid": 1301394},
            {**row, "seq": 2, "kind": 0x01, "text": "Win the English Premier Division", "due": date(2063, 6, 1), "competition_uid": LEAGUE},
            {**row, "seq": 3, "kind": 0x01, "text": "Win the UEFA Champions League", "due": date(2066, 6, 1), "competition_uid": 1301394, "importance": 9}])
    with db.engines[world.BIND].connect() as c:
        judged = club_objectives.judge(c, CHELSEA, date(2063, 9, 3))
        facts = club_objectives.facts_for(c, CHELSEA, date(2063, 9, 3))
    league = next(j for j in judged if j["objective"] == "Win the English Premier Division (2063/64)")
    assert league["status"] == club_objectives.ON_COURSE and "1st of" in league["fact"]
    assert not any("2062/63" in j["objective"] for j in judged)  # a past season's target is history
    assert facts["the_boards_five_year_plan"] == ["Win the UEFA Champions League (2065/66) (Required)"]
