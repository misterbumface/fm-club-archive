"""Club Vision (22 Nov 2026): the board's and supporters' objectives read from the save, judged from the archive's facts."""

import struct
from datetime import date

import pytest

from app.services import fm_save
from tests.test_world_pages import app, small_world  # noqa: F401


def _record(side: int, kind: int, importance: int, club: int | None = None, number: int = -1) -> bytes:
    ref = struct.pack("<H", club + 1) if club is not None else b"\xff\xff"
    return (b"\x00\x06" + bytes([side]) + b"\x00\x00\x01\x00\x6c\x07" + b"\xff" * 4 + b"\x00\x00\x01" + bytes([kind, importance])
            + b"\x01" + ref + b"\x00\x03" + b"\x9a\x1a\x10\x08" + b"\x01\x00\x6c\x07" + struct.pack("<i", number))


def test_the_objectives_are_read_with_their_club_importance_and_number():
    """The bytes as Vision-A has them: Chelsea (index 414) wants Millwall (469) beaten, Desired; over-34s on one-year deals."""
    body = (b"\x01\x05" + struct.pack("<H", 415) + b"\x00\x00\x9a\x1a\x10\x08\x03"
            + _record(2, 0xB5, 7, club=469) + _record(1, 0x51, 2, number=34) + _record(1, 0xFF, 5))
    found = fm_save.read_club_objectives(b"\x00" * 40 + body + b"\x00" * 40)
    millwall, contracts, unknown = found[414]
    assert (millwall.side, millwall.club, fm_save.importance_name(millwall.importance)) == (fm_save.SUPPORTERS, 469, "Desired")
    assert fm_save.OBJECTIVE_TEXTS[contracts.kind].format(n=contracts.number) == "Maximum one-year contracts for players over the age of 34"
    assert contracts.side == fm_save.BOARD and contracts.set_on == date(2064, 6, 2) and unknown.kind not in fm_save.OBJECTIVE_TEXTS
    assert [fm_save.importance_name(n) for n in (0, 2, 5, 8, 10)] == ["Not important", "Favored", "Preferred", "Desired", "Required"]


def test_crotone_recoups_funds_through_player_sales():
    core = bytes.fromhex("000601000201006c07ffffffff0100015e0901ffff7fff951a0f0801006c07ffffffff")
    header = b"\x01\x05" + struct.pack("<H", 7517) + b"\x00\x00\x95\x1a\x0f\x08\x01"
    policy, = fm_save.read_club_objectives(header + core)[7516]
    assert (policy.side, policy.kind, policy.importance, policy.due) == (fm_save.BOARD, 0x5E, 9, None)
    assert fm_save.OBJECTIVE_TEXTS[policy.kind] == "Recoup funds through player sales"


def test_cadiz_maintains_the_named_leagues_youth_system(small_world, tmp_path):
    from sqlalchemy import select

    from app.models.world import WorldClubObjective
    from app.services import save_import
    from tests.test_world_pages import CHELSEA

    core = bytes.fromhex("000601000d01006c07010000000104017a0401871700199b1a100801006c07ffffffff")
    header = b"\x01\x05" + struct.pack("<H", 1266) + b"\x00\x00\x9b\x1a\x10\x08\x01"
    found = fm_save.read_club_objectives(header + core)
    policy, = found[1265]
    assert (policy.kind, policy.due, policy.competition_key, policy.club) == (0x7A, None, 6023, None)
    reader = save_import._SaveReader(tmp_path, tmp_path, lambda _: None)
    reader.game_date = date(2064, 11, 1)
    reader.parts = {"club_objectives": found}
    reader.club_uid = {1265: CHELSEA}
    reader.competition_keys = {6023: 2000048846}
    reader.competition_names = {}
    table = WorldClubObjective.__table__
    with small_world.begin() as connection:
        reader._write_club_objectives(connection)
        assert reader.counts["club_objectives skipped"] == 1
        reader.competition_names[2000048846] = fm_save.CompetitionName(
            2000048846, "Spanish Federation First Division B", "Spanish Federation 1B", "1FB")
        reader._write_club_objectives(connection)
        row = connection.execute(select(table)).one()
        assert row.text == "Maintain the Spanish Federation 1B's best youth system"
        assert row.competition_uid == 2000048846 and row.due is None


def test_rafaela_board_favours_signing_from_lower_domestic_levels():
    core = bytes.fromhex("000601001501006c07ffffffff000201660301ffff7fff01006c0701006c07ffffffff")
    header = b"\x01\x05" + struct.pack("<H", 2804) + b"\x00\x00\xca\x6e\x10\x08\x01"
    policy, = fm_save.read_club_objectives(header + core)[2803]
    assert (policy.side, policy.kind, policy.importance) == (fm_save.BOARD, 0x66, 3)
    assert policy.due is None and policy.number is None and policy.club is None
    assert fm_save.OBJECTIVE_TEXTS[policy.kind] == "Sign players from the lower levels of the domestic game"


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


@pytest.mark.parametrize(("core", "kind", "due", "number", "expected"), [
    ("000601000001006c07ffffffff020001030a01080000197c1a10087d00120802000000",
     0x03, date(2066, 5, 5), 2, "Win promotion to the Sky Bet Championship"),
    ("000601000001006c07ffffffff0300010f0a01080000197c1a10087e00130814000000",
     0x0F, date(2067, 5, 6), 20, "Remain in the Sky Bet Championship"),
])
def test_boreham_wood_promotion_and_retention(core, kind, due, number, expected):
    header = b"\x01\x05" + struct.pack("<H", 3173) + b"\x00\x00\x7c\x1a\x10\x08\x01"
    target, = fm_save.read_club_objectives(header + bytes.fromhex(core))[3172]
    assert (target.side, target.importance, target.due) == (fm_save.BOARD, 10, due)
    assert (target.kind, target.competition_key, target.number) == (kind, 8, number)
    assert fm_save.target_text(target.kind, "Sky Bet Championship", target.number) == expected
    assert fm_save.target_text(target.kind, None, target.number) is None


@pytest.mark.parametrize(("club", "core", "deadline", "value"), [
    (836, "000601000001006c07ffffffff010001260a0117000019ec4a10089d7a110803000000", date(2065, 6, 6), 3),
    (825, "000601000001006c07ffffffff010001260a0117000019ec4a1008a478110802000000", date(2065, 6, 13), 2),
])
def test_sampdoria_and_parma_both_want_a_top_three_finish(club, core, deadline, value):
    header = b"\x01\x05" + struct.pack("<H", club + 1) + b"\x00\x00\xec\x4a\x10\x08\x01"
    target, = fm_save.read_club_objectives(header + bytes.fromhex(core))[club]
    assert (target.side, target.importance, target.due) == (fm_save.BOARD, 10, deadline)
    assert (target.kind, target.competition_key, target.number) == (0x26, 23, value)
    words = fm_save.target_text(target.kind, "Serie B", target.number, competition_key=target.competition_key)
    assert words == "Finish in the Serie B's top three places"
    assert fm_save.target_text(0x26, None, value, competition_key=23) is None
    assert fm_save.target_text(0x26, "Bundesliga", value, competition_key=293) is None
    for unknown in (None, 4, 5):
        assert fm_save.target_text(0x26, "Serie B", unknown, competition_key=23) is None


def test_genoa_board_wants_the_coppa_italia_proper():
    core = bytes.fromhex("0006010100e0221008ffffffff0100010c0a018c020019df7810088f1a110806000000")
    header = b"\x01\x05" + struct.pack("<H", 806) + b"\x00\x00\xdf\x78\x10\x08\x02"
    _, target = fm_save.read_club_objectives(header + _record(1, 0x2C, 10) + core)[805]
    assert (target.side, target.importance, target.due) == (fm_save.BOARD, 10, date(2065, 5, 23))
    assert (target.kind, target.competition_key, target.number) == (0x0C, 652, 6)
    words = fm_save.target_text(target.kind, "Coppa Italia", target.number, competition_key=target.competition_key)
    assert words == "Reach the Coppa Italia proper"
    assert fm_save.target_text(0x0C, "Champions League", 6, competition_key=639) is None


def test_sampdoria_youth_target_names_the_league():
    core = bytes.fromhex("000601000d01006c070b0000000300017a0401170000199d1a10089f7a1308ffffffff")
    header = b"\x01\x05" + struct.pack("<H", 837) + b"\x00\x00\x9d\x1a\x10\x08\x01"
    target, = fm_save.read_club_objectives(header + core)[836]
    assert (target.side, target.importance, target.due) == (fm_save.BOARD, 4, date(2067, 6, 8))
    assert (target.kind, target.competition_key, target.number) == (0x7A, 23, None)
    assert fm_save.target_text(target.kind, "Serie B", None) == "Develop the Serie B's best youth system"
    assert fm_save.target_text(target.kind, None, None) is None
    assert fm_save.OBJECTIVE_TEXTS[target.kind].startswith("Maintain ")


def _barrow_board_target(core: str):
    header = b"\x01\x05" + struct.pack("<H", 392) + b"\x00\x00\xd7\x00\x10\x08\x02"
    # The FA Cup core has byte 3 set to 02, so keep a standing record first as in the actual list.
    return fm_save.read_club_objectives(header + _record(1, 0x2C, 10) + bytes.fromhex(core))[391][1]


def test_barrow_board_asks_for_an_attempt_to_avoid_relegation():
    target = _barrow_board_target("000601000001006c07ffffffff0100011d0a0196000019d7001008821a110814000000")
    assert (target.kind, target.competition_key, target.number, target.due) == (0x1D, 150, 20, date(2065, 5, 10))
    assert fm_save.target_text(target.kind, "Vanarama National", target.number) == "Attempt to avoid relegation from the Vanarama National"
    assert fm_save.target_text(0x24, "Vanarama National", 20) == "Avoid relegation from the Vanarama National"


def test_barrow_board_wants_the_fa_cup_proper():
    target = _barrow_board_target("000601020025231008ffffffff0100010c0a0198020019084b1008821a110808000000")
    assert (target.kind, target.competition_key, target.number, target.due) == (0x0C, 664, 8, date(2065, 5, 10))
    assert fm_save.target_text(target.kind, "FA Cup", target.number, competition_key=target.competition_key) == "Reach the FA Cup proper"
    assert fm_save.target_text(0x0C, "Conference League", 6, competition_key=2943) is None
    assert fm_save.target_text(0x0C, "FA Cup", 6, competition_key=664) is None
    assert fm_save.target_text(0x0C, None, 8, competition_key=664) is None


@pytest.mark.parametrize(("core", "kind", "year", "weight", "expected"), [
    ("000601000001006c07ffffffff030001040601070000198d1a10088f42130801000000", 0x04, 2067, 6,
     "Become recognised as the 'best of the rest'"),
    ("000601000001006c07ffffffff050001050a01070000198d1a10089042150801000000", 0x05, 2069, 10,
     "Challenge for the Premier Division title"),
    ("000601001301006c07060000000200017909018b00000a325910088e421208ffffffff", 0x79, 2066, 9,
     "Develop the best youth system in the country"),
    ("000601000d01006c070d0000000300017b0901ffff7fff325910088f421308ffffffff", 0x7B, 2067, 9,
     "Develop the best youth system in the world"),
])
def test_southampton_five_year_plan(core, kind, year, weight, expected, small_world):
    from app.services import club_objectives

    header = b"\x01\x05" + struct.pack("<H", 497) + b"\x00\x00\x32\x59\x10\x08\x01"
    target, = fm_save.read_club_objectives(header + bytes.fromhex(core))[496]
    assert (target.side, target.kind, target.due.year, target.importance) == (fm_save.BOARD, kind, year, weight)
    league = kind in (0x04, 0x05)
    assert target.competition_key == (7 if league else None)
    words = fm_save.target_text(kind, "Premier Division" if league else None, target.number)
    assert words == expected
    row = dict(side=target.side, kind=kind, due=target.due, importance=weight, competition_uid=None, text=words, set_on=target.set_on)
    with small_world.connect() as connection:
        plan = club_objectives._target(connection, row, 496, "Southampton", 2064, None, [], False)
    assert plan["plan"] and plan["weight"] == weight
    assert plan["importance"] == ("Preferred" if weight == 6 else "Required")
    assert fm_save.importance_name(9) == "Desired"


def test_newcastle_youth_target_is_distinct_from_the_standing_policy():
    # Newcastle's 2065/66 board target. Reference 139 is not a competition.
    target = bytes.fromhex("00 06 01 00 13 01 00 6c 07 08 00 00 00 02 00 01 79 06 01 8b 00 00 0a 8d 1a 10 08 8e 42 12 08 ff ff ff ff")
    body = b"\x01\x05" + struct.pack("<H", 472) + b"\x00\x00\x8d\x1a\x10\x08\x02" + _record(1, 0x79, 6) + target
    policy, plan = fm_save.read_club_objectives(body)[471]
    assert policy.due is None and fm_save.OBJECTIVE_TEXTS[policy.kind] == "Maintain the best youth system in the country"
    assert (plan.side, plan.kind, plan.importance, plan.due) == (fm_save.BOARD, 0x79, 6, date(2066, 5, 22))
    assert plan.competition_key is None
    assert fm_save.target_text(plan.kind, None, plan.number) == "Develop the best youth system in the country"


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


def test_bilbao_signing_restriction_is_a_club_rule(small_world, tmp_path):
    from app.services import club_objectives, save_import
    from tests.test_world_pages import CHELSEA

    core = bytes.fromhex("000601000f01006c07ffffffff000001560a01ffff7fff58370f0801006c07ffffffff")
    header = b"\x01\x05" + struct.pack("<H", 1253) + b"\x00\x00\x9a\x1a\x10\x08\x01"
    reader = save_import._SaveReader(tmp_path, tmp_path, lambda _: None)
    reader.game_date = date(2064, 11, 1)
    reader.parts = {"club_objectives": fm_save.read_club_objectives(header + core)}
    reader.club_uid = {1252: CHELSEA}
    with small_world.begin() as connection:
        reader._write_club_objectives(connection)
        rule, = club_objectives.judge(connection, CHELSEA, reader.game_date)
        assert rule["kind"] == 0x56 and rule["rule"] and rule["status"] is None
        assert club_objectives.lines([rule], fm_save.BOARD) == ["Cannot sign non-Basque players (Club Rule)"]


def test_ajax_dated_reputation_target_differs_from_standing_policy():
    core = bytes.fromhex("000601000d01006c07030000000100013c02019e000009b0340f089d461108ffffffff")
    header = b"\x01\x05" + struct.pack("<H", 681) + b"\x00\x00\x9a\x1a\x10\x08\x01"
    target, = fm_save.read_club_objectives(header + core)[680]
    assert (target.kind, target.due, target.competition_key) == (0x3C, date(2065, 6, 6), None)
    assert fm_save.target_text(target.kind, None, target.number) == "Become the most reputable team in the country"
    assert fm_save.OBJECTIVE_TEXTS[target.kind].startswith("Maintain")


@pytest.mark.parametrize(("index", "core", "kind", "value"), [
    (1117, "000601000001006c07ffffffff010001250a0159010019d7001008941a110809000000", 0x25, 9),
    (16553, "000601000001006c07ffffffff010001260a0159010019d7001008941a110805000000", 0x26, 5),
])
def test_liga_ii_records_keep_the_league_without_borrowing_next_seasons_text(index, core, kind, value):
    header = b"\x01\x05" + struct.pack("<H", index + 1) + b"\x00\x00\xd7\x00\x10\x08\x01"
    target, = fm_save.read_club_objectives(header + bytes.fromhex(core))[index]
    assert (target.kind, target.competition_key, target.number, target.due) == (kind, 345, value, date(2065, 5, 28))
    assert fm_save.target_text(kind, "Liga II", value, competition_key=target.competition_key) is None


@pytest.mark.parametrize(("index", "core", "value", "day"), [
    (48, "000601000001006c07ffffffff0100011e0a0125010019d0781008955a110805000000", 5, 29),
    (4450, "000601000001006c07ffffffff0100011e0a0125010019d0781008935a110803000000", 3, 27),
])
def test_rapid_and_altach_keep_the_league_for_both_1e_values(index, core, value, day):
    header = b"\x01\x05" + struct.pack("<H", index + 1) + b"\x00\x00\xd0\x78\x10\x08\x01"
    target, = fm_save.read_club_objectives(header + bytes.fromhex(core))[index]
    assert (target.kind, target.competition_key, target.number, target.due) == (0x1E, 293, value, date(2065, 5, day))
    assert fm_save.target_text(target.kind, "Premier Division", value, competition_key=target.competition_key) is None
