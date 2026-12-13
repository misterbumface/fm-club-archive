"""Keep only verified goal links from rolling reports and award highlights."""

from collections import Counter
import re
import struct

from app.services import fm_save

# Each goal records side, minute, added time, scorer and optional provider.
# Rolling reports use save-local people. Highlights use their own embedded FM UIDs.
Goal = tuple[int, int, int, int, int | None]


def decode(events, rosters) -> tuple[Goal, ...]:
    """Roster entries are (person, goals, assists). Reject incomplete or ambiguous evidence."""
    goals = []
    providers = {}
    totals = [Counter(), Counter()]
    for e in events:
        if len(e) != 53 or e[0] != 2 or e[1] > 1:
            return ()
        if e[3] not in (1, 3, 36, 37):
            continue
        side, slot = e[1:3]
        if slot >= len(rosters[side]):
            return ()
        person = rosters[side][slot][0]
        if not person:
            return ()
        key = (side, e[4:8], e[8], e[9])
        if e[3] in (36, 37):
            if key in providers:
                return ()
            providers[key] = person
            totals[1][side, slot] += 1
        else:
            goals.append((key, person))
            totals[0][side, slot] += 1
    if not providers or len({key for key, _ in goals}) != len(goals):
        return ()
    for side, roster in enumerate(rosters):
        for slot, (_, g, a) in enumerate(roster):
            if (g, a) != (totals[0][side, slot], totals[1][side, slot]):
                return ()
    links = []
    for key, scorer in goals:
        provider = providers.pop(key, None)
        if provider == scorer:
            return ()
        links.append((key[0], key[2], key[3], scorer, provider))
    # A provider may also be credited on an own goal (event 2). Ignore that pair only.
    return tuple(links) if any(g[4] for g in links) else ()


def roster(report, resolve):
    return [[(resolve(p.person), p.goals, p.assists) for p in side.players] for side in (report.home, report.away)]


def rolling(cfg):
    stream = b"".join(fm_save.iter_inner_blocks(cfg))
    reports = fm_save.match_reports_from_stream(stream)
    found = []
    for index, r in enumerate(reports):
        end = min(r.position + 50000, reports[index + 1].position if index + 1 < len(reports) else len(stream))
        if not any(p.assists for side in (r.home, r.away) for p in side.players):
            continue
        for match in _START.finditer(stream, r.position, end):
            i = match.start() + 2
            stop = i + 53 * stream[i - 2]
            if stop >= end or stream[stop] > 60:
                continue
            marker = stop + 14 + 24 * stream[stop]
            if stream[marker : marker + 2] != bytes((1, 9)):
                continue
            links = decode((stream[j : j + 53] for j in range(i, stop, 53)), roster(r, int))
            if links:
                found.append((index, links))
    return reports, found


_START = re.compile(rb"(?=([\x01-\x60])\x00\x02[\x00\x01][\x00-\x1f][\x01-\x50]..\0\0[\x01-\x82][\x00-\x1f])", re.S)


def legacy(a):
    # Old 64-bit references. Find the last duplicated team header.
    header = list(re.finditer(rb"\x02\x01(.{8})\x01(.{8}).{11}\x02\x01(.{8})\x01(.{8})", a, re.S))
    if not header:
        return None
    m = header[-1]
    mapping = {
        z[1]: int.from_bytes(z[2], "little")
        for z in re.finditer(rb"\x01(....\0{4})\x01(....\0{4})\x01\xff{8}", a[: m.start()], re.S)
    }
    hits = [z.start() for z in re.finditer(rb"\x01(....\0{4})", a, re.S) if z.start() > m.start() and z[1] in mapping]
    rosters = []
    for number in [1, 3]:
        marker = b"\x01" + m[number]
        for j in [z.start() for z in re.finditer(re.escape(marker), a, re.S) if z.start() > m.end()]:
            n = a[j + 9]
            if not 11 <= n <= 32:
                continue
            for index, t in enumerate(hits):
                if not j < t < j + 2200 or hits[index - 1] != t - 17:
                    continue
                slots = hits[index : index + n]
                if len(slots) == n and all(193 <= y - x <= 850 for x, y in zip(slots, slots[1:])):
                    rosters.append(slots)
                    break
            if len(rosters) == (number + 1) // 2:
                break
    if len(rosters) != 2:
        return None
    return (
        int.from_bytes(m[2], "little"),
        int.from_bytes(m[4], "little"),
        rosters,
        mapping,
    )


def highlight(data):
    # APM ends with the event list, a counted 24-byte list and 13 trailing bytes.
    candidates = []
    for n in range(100):
        end = len(data) - 14 - 24 * n
        if end < 55:
            break
        if data[end] != n:
            continue
        for count in range(1, 100):
            i = end - count * 53
            if i < 2 or data[i] != 2 or data[i + 1] > 1:
                break
            if int.from_bytes(data[i - 2 : i], "little") == count:
                candidates.append((i, end))
    if len(candidates) != 1:
        return None
    start, end = candidates[0]
    reports = fm_save.match_reports_from_stream(data)
    if len(reports) == 1:
        r = reports[0]
        h, v = [struct.unpack_from("<I", data, r.position + i)[0] for i in (7, 29)]
        ids = {}
        for m in re.finditer(rb"\x02(.{4})\x02(.{4})\x02\xff{4}", data[: r.position], re.S):
            local, uid = [int.from_bytes(z, "little") for z in m.groups()]
            ids.setdefault(local, set()).add(uid)
        people = {k: next(iter(v)) for k, v in ids.items() if len(v) == 1}
        players = roster(r, people.get)
    elif not reports:
        old = legacy(data)
        if not old:
            return None
        h, v, slots, mapping = old
        players = [[(mapping[data[i + 1 : i + 9]], data[i + 24], data[i + 56]) for i in side] for side in slots]
    else:
        return None
    links = decode((data[i : i + 53] for i in range(start, end, 53)), players)
    if links:
        return h, v, links
    return None


def highlights(save):
    found = set()
    for name in save.names():
        m = re.fullmatch(r"[0-9]+_([0-9]{1,10})_[0-9]+\.apm", name)
        if not m:
            continue
        packed = int(m[1])
        day = fm_save._date_from_day_of_year((packed >> 8) & 511, packed >> 17)
        if day is None:
            continue
        try:
            item = highlight(save.read(name))
        except (IndexError, struct.error, fm_save.FmSaveError, ValueError):
            continue
        if item:
            found.add((day, *item))
    return sorted(found, key=lambda row: row[:3])
