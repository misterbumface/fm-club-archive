"""A player's international caps and goals as his profile shows them (23 Nov 2026, Astra): four bytes 40 bytes after the
sequence 01 ff ff 00 00 03 written three times, before the birth date. Matt Allen: 13 0b 02 02 (19 caps, 11 goals, U21 2 and 2)."""

from app.services import fm_save
from tests.test_world_pages import app, small_world  # noqa: F401


def test_the_caps_are_read_before_the_birth_date():
    mark = bytes.fromhex("01ffff000003") * 3
    record = b"\x00" * 100 + mark + b"\x00" * (fm_save.CAPS_AFTER_MARK - len(mark)) + bytes.fromhex("130b0202") + b"\x00" * 300
    birth = len(record)
    buffer = record + b"\x00" * 50
    assert fm_save.read_caps(buffer, birth, 0) == (19, 11, 2, 2)
    assert fm_save.read_caps(b"\x00" * 500, 400, 0) is None  # no mark: no totals, never a guess


def _retirement_manager(blocks: dict[int, bytes]) -> bytes:
    import struct

    import zstandard

    frames = [zstandard.ZstdCompressor().compress(block) for block in blocks.values()]
    entries, offset = [], 0
    for number, frame in zip(blocks, frames):
        entries.append(struct.pack("<III", number, offset, len(frame)))
        offset += len(frame)
    return struct.pack("<I", len(blocks)) + b"".join(entries) + b"".join(frames)


def test_a_retired_players_caps_come_from_the_retirement_records():
    """Astra (24 Nov 2026): a retired player's 53-byte block has the counters at 48-51 (Jamie Jones 85 3b 16 05)."""
    jones = bytes(48) + bytes.fromhex("853b1605") + bytes(1)
    other = bytes(40)  # not the tested length: unknown, never a guess
    assert fm_save.read_retired_caps(_retirement_manager({408848: jones, 7: other})) == {408848: (133, 59, 22, 5)}


def test_the_newest_counters_win(app, small_world):  # noqa: F811
    from datetime import date

    from app.models import world
    from app.services import world_queries as q

    with small_world.begin() as c:
        c.execute(world.WorldPerson.__table__.insert(), [{"fm_uid": 900, "name": "Jamie Jones", "as_of": date(2064, 7, 28)}])
        c.execute(world.WorldSave.__table__.insert(), [{"id": 8, "file_name": "old.fm", "game_date": date(2062, 8, 29)}])
        c.execute(world.WorldPlayerSnapshot.__table__.insert(), [{"person_uid": 900, "save_id": 8, "height_cm": 180, "weight_kg": 75,
                                                                  "attributes": {}, "caps": 120, "international_goals": 50}])
        c.execute(world.WorldRetiredCaps.__table__.insert(), [{"person_uid": 900, "as_of": date(2064, 7, 28), "caps": 133,
                                                               "international_goals": 59, "u21_caps": 22, "u21_goals": 5}])
    with small_world.connect() as c:
        assert q.caps_of(c, [900])[900] == {"person_uid": 900, "caps": 133, "international_goals": 59, "u21_caps": 22, "u21_goals": 5}


def test_a_player_without_counters_gets_the_rows_sum_marked_approximate(app, small_world):  # noqa: F811
    from datetime import date

    from app.models import world
    from app.services import world_queries as q
    from tests.test_world_pages import CHELSEA, ENGLAND, LEAGUE

    stats = {"substitute_appearances": 0, "assists": 0, "player_of_match": 0, "goals_conceded": 0, "clean_sheets": 0, "yellow_cards": 0,
             "red_cards": 0, "minutes": 0, "as_of": date(2064, 7, 28), "seq": 0, "league_uid": LEAGUE, "rated_appearances": 0, "rating_total": 0}
    with small_world.begin() as c:
        c.execute(world.WorldPerson.__table__.insert(), [{"fm_uid": 901, "name": "Old Cap", "as_of": date(2064, 7, 28)}])
        c.execute(world.WorldPlayerSeason.__table__.insert(), [
            *[{**stats, "person_uid": 901, "team_uid": ENGLAND, "season_start": y, "kind": 4, "starts": 10, "goals": 2} for y in (2040, 2041)],
            {**stats, "person_uid": 901, "team_uid": CHELSEA, "season_start": 2041, "kind": 4, "starts": 10, "goals": 2},  # the same season again
            {**stats, "person_uid": 901, "team_uid": CHELSEA, "season_start": 2042, "kind": 4, "starts": 60, "goals": 3}])  # no season has 60
    with small_world.connect() as c:
        assert q.caps_of(c, [901])[901] == {"person_uid": 901, "caps": 35, "international_goals": 7, "u21_caps": None, "u21_goals": None,
                                            "approximate": True}
        assert q.caps_of(c)[901]["caps"] == 35  # every player


def test_a_person_records_caps_need_one_place_that_passes_every_check():
    """Jill (24 Nov 2026): Bror Segerfalk 7c 2d 15 0e, between the row before his and his own."""
    import struct

    def record(caps: bytes, year: int = 2030) -> bytes:
        body = bytes(4) + caps + b"\x01\x00\x6c\x07" + struct.pack("<HH", 100, year) + bytes((5, 1)) + bytes(8) + b"\x05"
        return bytes(20) + body + bytes(10)

    segerfalk, too_late, twice = record(bytes.fromhex("7c2d150e")), record(bytes.fromhex("01020304"), year=2070), record(b"\x01\x01\x00\x00") * 2
    buffer, rows = bytes(12), {9: (9, 0)}  # the row before the first
    for number, (uid, part) in enumerate(((1, segerfalk), (2, too_late), (3, twice))):
        buffer += part
        rows[number] = (uid, len(buffer))
        buffer += bytes(12)  # the row
    assert fm_save.read_person_caps(buffer, rows, 2064) == {1: (124, 45, 21, 14)}  # a year after the save, or two places: unknown
