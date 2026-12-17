"""One private case per assignment. Only dated game records may cross desks."""

import json
from collections import OrderedDict
from difflib import SequenceMatcher
from pathlib import Path
from threading import Lock
from urllib.parse import unquote

_records = OrderedDict()
_lock = Lock()


def snapshot(engine, day):
    name = engine.url.database
    if not name or name == ":memory:":
        return engine, day
    path = Path(unquote(name.removeprefix("file:"))).resolve()

    def stamp(p):
        try:
            s = p.stat()
            return s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns
        except FileNotFoundError:
            return None

    return str(path), day, stamp(path), stamp(Path(str(path) + "-wal"))


def evidence(scope, name, args, fetch):
    # Exclude biographies, published coverage and other library-dependent tools.
    if len(scope) != 4 or not scope[2] or name not in ("results", "competitions", "table", "match_file"):
        return fetch()
    key = scope, name, json.dumps(args, sort_keys=True)
    with _lock:
        if key in _records:
            _records.move_to_end(key)
            return _records[key]
    data = fetch()
    if data and not (isinstance(data, dict) and "error" in data):
        with _lock:
            _records[key] = data
            while len(_records) > 256:
                _records.popitem(last=False)
    return data


class Case:
    def __init__(self):
        self.scope = None
        self.text = ""
        self.facts = []

    def changes(self, scope, text):
        if scope != self.scope or not self.text:
            return None
        before, after = self.text.splitlines(), text.splitlines()
        changed = set()
        for op, _i, _j, start, end in SequenceMatcher(None, before, after, autojunk=False).get_opcodes():
            if op != "equal":
                changed.update(range(start, end))
                # Deleted context can change the meaning of the surviving paragraph.
                for side in (range(start - 1, -1, -1), range(end, len(after))):
                    adjacent = next((k for k in side if after[k].strip()), None)
                    if adjacent is not None:
                        changed.add(adjacent)
        return {
            "review_lines": [k + 1 for k in sorted(changed) if after[k].strip()],
            "lines": {k + 1: line for k, line in enumerate(after) if line.strip()},
            "prior_evidence": self.facts,
        }

    def remember(self, scope, text, checks, findings):
        facts = self.facts if self.scope == scope else []
        # Local interval arithmetic overrides the agent, even for supported verdicts.
        for item in checks:
            if (
                item.get("verdict") == "supported"
                and not item.get("fixture_pair")
                and all(isinstance(item.get(k), str) and item[k].strip() for k in ("truth", "source", "quote"))
                and item["quote"] in text
            ):
                facts.append([item["quote"], item["truth"], item["source"]])
        self.facts = [f for f in facts if f[0] in text and not any(x.sentence in f[0] for x in findings)]
        self.facts.extend([f.sentence, f.truth, f.verdict] for f in findings)
        self.facts = list(dict.fromkeys(map(tuple, self.facts)))[-80:]
        self.scope, self.text = scope, text
