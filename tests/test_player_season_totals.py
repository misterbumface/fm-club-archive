import struct
from app.services.player_season_totals import league_records, compare, CHECKS, FIELDS


def test_separate_league_from_friendly_and_cup():
    header = b"\x03\x01tad.\x0f\x00"
    person = b"\x01" + struct.pack("<I", 37) + bytes(16)
    league = bytearray(139)
    struct.pack_into("<2sHH5B", league, 0, b"\x01\x06", 1148, 1440, 16, 0, 16, 5, 4)
    struct.pack_into("<H", league, 93, 368)
    struct.pack_into("<H", league, 119, 83)
    cup = bytearray(league)
    struct.pack_into("<H", cup, 119, 5)
    for friendly in (cup, b"\x00"):
        data = header + person + friendly + league + cup
        record = league_records(data, {37: 500}, {500})[500]
        assert (record["minutes"], record["xa"], record["progressive_passes"]) == (1440, 3.68, 83)
        assert league_records(data + data, {37: 500}, {500}) == {}
        assert league_records(header + person + friendly + b"\x00" + cup, {37: 500}, {500}) == {}


def test_only_compatible_totals_can_fill_gaps():
    rec = dict.fromkeys((*FIELDS, *CHECKS), 0)
    rec.update(starts=16, subs=0, goals=5, assists=4, progressive_passes=83, xa=3.68)
    row = dict(rec, apps=16, keeper=False, progressive_passes=42, xa=2.56, n_xa=11)
    row.update({"n_" + k: 11 for k in FIELDS})
    assert compare(row, rec) == "verified"
    for changes in [
        dict(apps=17),
        dict(n_progressive_passes=16),
        dict(progressive_passes=84),
        dict(xa=4),
        dict(assists=5),
    ]:
        assert compare(row | changes, rec) != "verified"
