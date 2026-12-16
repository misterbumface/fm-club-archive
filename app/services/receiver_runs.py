"""Small pitch-space receiver paths from the verified, attack-normalised reel."""
from functools import lru_cache
import hashlib
import json
from math import dist


@lru_cache(maxsize=8)
def _clips(path, key):
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != key:
        return []
    marker = b'<script type="application/json" id="tracking">'
    return json.loads(raw.split(marker, 1)[1].split(b'</script>', 1)[0])


def _align(clip, diagram):
    # Some earlier exports use a 105 m goal line even on shorter pitches.
    # Require at least three matching kick origins before shifting the frame.
    shift = diagram["length"] - 105
    if not shift:
        return clip
    frames = clip["frames"]
    shirts = clip["numbers"][0]
    matches = set()
    for actor, t in clip["kicks"]:
        if actor >= 11 or not -18 <= t <= 12:
            continue
        x, y = frames[round((t+18)*4)][actor]
        for s in diagram["steps"]:
            if (s["kind"] != "carry" and s["number"] == shirts[actor]
                    and dist((x+shift, y), s["a"]) < .1):
                matches.add(t)
    if len(matches) < 3:
        return clip
    return dict(clip, frames=[[[x+shift, y] for x, y in row] for row in frames])


def _route(clip, step, receiver):
    # Clip order always puts the attacking side first, even for an away goal.
    shirts = clip["numbers"][0]
    if step["kind"] not in ("pass", "cross", "switch", "throw", "corner"):
        return
    if any(not n or shirts.count(n) != 1 for n in (step["number"], receiver["number"])):
        return
    passer, runner = shirts.index(step["number"]), shirts.index(receiver["number"])
    if passer == runner:
        return
    frames = clip["frames"]
    matches = []
    for actor, t in clip["kicks"]:
        if actor != passer:
            continue
        start = round((t+18)*4)
        if not 0 <= start < len(frames) or dist(frames[start][actor], step["a"]) > 2.5:
            continue
        # The target can be the first touch, several seconds before the next kick.
        for j in range(start+1, min(len(frames), start+21)):
            error = dist(frames[j][runner], step["b"]) + dist(frames[j][22], step["b"])
            if error <= 3.5:
                matches.append((error, start, j))
    if not matches:
        return
    _, start, end = min(matches)
    return [row[runner][:2] for row in frames[start:end]] + [step["b"]]


def _squad(clip, diagram):
    """Use the verified full reel when the shorter keeper window is absent or starts late."""
    frames = clip["frames"]
    length, width = clip["fixture"]["pitch"]
    if (length, width) != (diagram["length"], diagram["width"]) or len(frames) != 121:
        return
    numbers = clip["numbers"][0] + clip["numbers"][1]
    if len(numbers) != 22 or any(len(row) < 23 for row in frames):
        return
    # The 3D exporter places the opponent goal at 105 m on every pitch.
    return dict(first=clip["tick"]-100, strike=clip["tick"], players=[
        dict(attacking=i < 11, keeper=i == 11, number=number,
             positions=[[round(row[i][0]+length-105, 2), round(row[i][1], 2)] for row in frames])
        for i, number in enumerate(numbers)])


def _touches(clip):
    """Match the 3D short-touch detector on the four-Hz ball and player samples."""
    frames = clip["frames"]
    contacts = list(clip.get("controls") or [])
    times = [t for _, t in contacts + clip["kicks"]]
    times.extend(a["time"] for a in clip.get("challenges", []))
    times.extend(a["end"] for a in (clip.get("redirects") or []) + (clip.get("aerial") or []))
    shot = clip.get("shotClock") or clip["shotTime"]
    times.append(shot)
    z = clip.get("ballZ") or []
    arc = clip.get("arc") or []
    heights = [v if v is not None else (arc[j] if j < len(arc) else None)
               for j, v in enumerate(z or [None]*len(frames))]
    for j in range(1, min(len(heights), len(frames))-1):
        t = j/4-18
        if not clip["start"] <= t < shot or any(abs(t-k) < .44 for k in times):
            continue
        if any(v is None or v > .24 for v in heights[j-1:j+2]):
            continue
        a, b, d = frames[j-1:j+2]
        ids = [i for i in range(22) if dist(b[i], b[22]) < 1.12]
        if len(ids) != 1 or ids[0] % 11 == 0:
            continue
        i = ids[0]
        gap, after = dist(b[i], b[22]), dist(d[i], d[22])
        incoming, outgoing = dist(a[22], b[22]), dist(b[22], d[22])
        if not .16 <= gap <= .74 or after > 1.25 or not .07 <= outgoing <= 2.5:
            continue
        catch = dist(a[i], a[22])-gap
        dot = sum((y-x)*(z-y) for x, y, z in zip(a[22], b[22], d[22]))
        reception = incoming > 1.15 and outgoing < incoming*.58 and catch > .38
        cut = min(incoming, outgoing) > .16 and dot < .65*incoming*outgoing
        push = (catch > .09 and after > gap+.065 and outgoing > incoming*1.18
                and outgoing-incoming > .023)
        if reception or cut or push:
            contacts.append([i, t])
            times.append(t)
    return sorted(contacts, key=lambda pair: pair[1])


def _control_data(clip, diagram, team):
    """Attach presentation cues only. Leave the event feed and scoring untouched."""
    first = team["first"]
    actors = team["players"]
    taps = _touches(clip)
    result = {"touches": [[actors[i]["number"], first+72+4*t] for i,t in taps if i < 11]}
    # Some diagrams start mid-possession. Recover an earlier tracked carry
    # only if the first recorded release agrees on time, shirt and location.
    step = diagram["steps"][0]
    start = step.get("clock")
    if start is None or step["kind"] not in ("pass", "cross", "switch"):
        return result
    events = []
    for i,t in clip["kicks"] + taps:
        clock = first+72+4*t
        if t < clip["start"] or clock > start+.1 or not 0 <= clock-first < 121:
            continue
        j = round(clock-first)
        if dist(clip["frames"][j][i], clip["frames"][j][22]) > 2.3:
            continue
        events.append((clock, i))
    events.extend((first+72+4*a["time"], a["actor"]) for a in clip.get("challenges", [])
                  if clip["start"] <= a["time"] and first+72+4*a["time"] < start)
    events.sort()
    if not events or abs(events[-1][0]-start) > .1:
        return result
    last = actors[events[-1][1]]
    if last["number"] != step["number"] or dist(last["positions"][round(start-first)], step["a"]) > 2:
        return result
    prefix = []
    end = step["a"]
    for (at, i), (until, receiver) in reversed(list(zip(events, events[1:]))):
        actor = actors[i]
        origin = actor["positions"][round(at-first)]
        if (until-at < .5 or until-at > 12 or not actor["number"] or i%11 == 0
                or dist(origin, end) > (until-at)*(2.6 if i == receiver else 8)):
            break
        if i >= 11 and i == receiver:
            break
        kind = "carry" if i == receiver else "clearance" if i >= 11 else "pass"
        if (kind == "pass" and abs(origin[1]) >= diagram["width"]/2-.2
                and abs(clip["frames"][round(at-first)][22][1]) >= diagram["width"]/2-.2
                and clip.get("ballZ") and clip["ballZ"][round(at-first)] == 2):
            kind = "throw"
        if prefix and kind == prefix[0]["kind"] == "carry" and actor["number"] == prefix[0]["number"]:
            prefix[0].update(clock=at, a=origin)
        else:
            prefix.insert(0, dict(clock=at, number=actor["number"], name=clip["names"][i],
                                  kind=kind, challenge=i >= 11, a=origin, b=end))
        end = origin
    if any(s["kind"] == "carry" for s in prefix):
        result["prefix"] = prefix
    return result


def _shot_samples(clip):
    # Same 4 Hz clock as the broadcast. Keep the two samples around release
    # and the subsequent flight without sending a second full squad.
    frames = clip["frames"]
    if len(frames) < 104 or not clip.get("contact"):
        return None
    data = {k: clip.get(k) for k in ("shotClock", "shotTime", "height", "contact")}
    data["jumpers"] = clip.get("jumpers") or []
    data["redirects"] = [True] if clip.get("redirects") else []
    data["repairFlight"] = bool(clip.get("repairFlight"))
    if clip.get("shotPath"):
        data["shotPath"] = {"keys": clip["shotPath"]["keys"][:1]}
    z = clip.get("ballZ") or clip.get("arc") or []
    data["samples"] = [[row[22], row[clip["scorer"]], z[j] if j < len(z) else None]
                       for j, row in enumerate(frames[100:], 100)]
    return data


def receiver_runs(path, key, maps):
    result = {}
    try:
        clips = _clips(path, key)
        for i, entry in enumerate(maps):
            goal = sum(entry["score"])-1
            if not 0 <= goal < len(clips):
                continue
            clip = clips[goal]
            if clip["side"] != entry["side"] or clip["score"] != entry["score"]:
                continue
            diagram = entry["goal_map"]
            window = diagram.get("defence")
            # Pitch metadata is stored once per match on the first clip.
            meta = clip.get("fixture") or clips[0].get("fixture", {})
            try:
                if shot := _shot_samples(clip):
                    result.setdefault(i, {})["shot"] = shot
            except (KeyError, IndexError, TypeError):
                pass
            if meta.get("pitch") and (team := _squad(dict(clip, fixture=meta), diagram)):
                try:
                    cues = _control_data(clip, diagram, team)
                except (ValueError, KeyError, TypeError, IndexError, ArithmeticError):
                    cues = {}
                if cues.get("touches") or cues.get("prefix"):
                    result.setdefault(i, {}).update(cues)
                needs_lead = cues.get("prefix") and (not window or cues["prefix"][0]["clock"] < window["first"])
                if not window or needs_lead or (clip.get("fixture") and window["first"] > team["first"]):
                    if window:
                        for actor in team["players"]:
                            match = next((p for p in window["players"] if p.get("contact") and
                                          p["attacking"] == actor["attacking"] and p["number"] == actor["number"]), None)
                            if match:
                                actor.update(contact=True, name=match.get("name"))
                    result.setdefault(i, {})["squad"] = team
            clip = _align(clip, diagram)
            steps = entry["goal_map"]["steps"]
            for k, (step, receiver) in enumerate(zip(steps, steps[1:])):
                if route := _route(clip, step, receiver):
                    result.setdefault(i, {})[str(k)] = route
    except (OSError, ValueError, TypeError, IndexError, KeyError, AttributeError):
        return {}
    return result
