from datetime import datetime

import zstandard

from app.services.auto_pilot import _finished_directory
from app.services.fm_save import SECTION_HEADER


def test_completed_and_partial_save_directory(tmp_path):
    save = tmp_path / "Chelsea.fm"
    frame = zstandard.ZstdCompressor(write_checksum=True).compress(b"game_db" * 100)
    header = SECTION_HEADER + bytes((8, 0, 0))
    for body, complete in ((frame[:-1], False), (frame, True), (frame + b"extra", False)):
        save.write_bytes(header + body)
        modified = datetime.fromtimestamp(save.stat().st_mtime)
        assert _finished_directory(save, modified) is complete
