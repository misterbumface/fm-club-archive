"""Current injuries read from a player record (4 Dec 2026)."""
from app.services import fm_save

# Billy Laing's damaged achilles tendon (England v Netherlands, 7 Jun 2064, 117 days), as the save has it
LAING = bytes.fromhex("01 02 0c 00 01 01 9f 4a 10 08 e2 09 00 00 01 00 9e 02 00 00 00 b1 02 00 00 01 01 60 6c 0d 00 9f 58 10 08 "
                      "51 00 75 00 04 02 00 ff ff ff ff 00 1d 02 00 00 01 b0 ef 39 00 00 05 00 ff ff 00 00 00")


def test_a_current_injury_with_a_value_after_its_team_is_read():
    """The four bytes after the team held 01 and a person, not ffffffff, and the archive missed the injury."""
    match = fm_save._CURRENT_INJURY.search(LAING)
    assert match is not None
    assert int.from_bytes(match["days"], "little") == 117 and match["kind"] == b"\x04"
    assert int.from_bytes(match["cause"], "little") == 5
