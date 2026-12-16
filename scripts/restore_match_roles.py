"""Recover recorded roles and kick-off plans from one career's captured match files. Dry run by default."""

import argparse
import sqlite3
from pathlib import Path

from app.services.captured_roles import recover


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("world", type=Path)
    parser.add_argument("index", type=Path)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    with sqlite3.connect(args.world.resolve().as_uri() + ("?mode=rw" if args.apply else "?mode=ro"), uri=True) as db:
        db.execute("begin immediate" if args.apply else "begin")
        print(recover(db, args.index.resolve(), args.apply))
