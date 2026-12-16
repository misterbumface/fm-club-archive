"""Shared club chronology. Saved stories remain plain text, including across restores."""
import re
from collections import defaultdict

from app.services.player_narrative_formatter import _split_oversized_paragraph

YEAR = r"(?:18|19|20|21)\d{2}"
STAMP = re.compile(rf"^({YEAR}(?:/\d{{2,4}})?)\s+[·–—-]\s+(.+)$")


def anchors(honours, managers):
    """JSON-ready dates for the writer notebook or an agent constructing a chapter."""
    return sorted({label for h in honours for label in h["seasons"] if re.fullmatch(YEAR + r"(?:/\d{2,4})?", label)}
                  | {str(m["started"])[:4] for m in managers if m.get("started") and not m.get("caretaker")})


def chapters(text, honours, managers, legends):
    dates = set(anchors(honours, managers))
    result = split_chapters(text, dates)
    used = set()
    for chapter in result:
        body = " ".join([chapter["heading"], *chapter["paragraphs"]])
        people = [m for m in managers if m.get("name") and m["name"] in body and m.get("person_uid")
                  and not m.get("caretaker") and m.get("started")]
        people.sort(key=lambda m: (m["name"] not in chapter["heading"], str(m["started"])[:4] != chapter["stamp"],
                                   body.find(m["name"]), str(m["started"])))
        chapter["person"] = None
        chapter["spells"] = []
        if people:
            manager = people[0]
            year = str(manager["started"])[:4]
            if not chapter["stamp"] and manager["name"] in chapter["heading"]:
                chapter["stamp"] = year
            if manager["person_uid"] not in used:
                chapter["spells"] = sorted((m for m in people if m["person_uid"] == manager["person_uid"]
                                            and m.get("games") and m.get("ended")), key=lambda m: m["started"])
                chapter["person"] = (manager["person_uid"], manager["name"], "Appointed " + year)
        if not chapter["person"]:
            for person in legends:
                if person["name"] and person["name"] in body and person["subject_uid"] not in used:
                    chapter["person"] = (person["subject_uid"], person["name"], "Club legend")
                    break
        if chapter["person"]:
            used.add(chapter["person"][0])
        if not chapter["stamp"]:
            date = re.search(rf"\b({YEAR}(?:/\d{{2,4}}|s)?)\b", chapter["heading"] or body[:120])
            if date and date[1].rstrip("s") in dates:
                chapter["stamp"] = date[1]
    return result


def decades(honours):
    """Group by season start, retaining the game's exact season labels."""
    groups = defaultdict(lambda: defaultdict(list))
    for h in honours:
        for label in h["seasons"]:
            if re.match(YEAR, label):
                groups[int(label[:3]) * 10][h["competition_uid"]].append(label)
    if not groups:
        return []
    return [dict(year=y, cups=groups[y], count=sum(map(len, groups[y].values())))
            for y in range(min(groups), max(groups) + 1, 10)]


def compose(history, notebook):
    """Compile agent chapters to portable plain text. Resolve references within this club only."""
    if isinstance(history, str):
        return history.strip()
    if not isinstance(history, list):
        return ""
    output = []
    for row in history:
        if not isinstance(row, dict):
            return ""
        title = row.get("heading")
        paragraphs = row.get("paragraphs")
        if not isinstance(title, str) or not title.strip() or not isinstance(paragraphs, list) or not paragraphs:
            return ""
        if any(not isinstance(p, str) or not p.strip() for p in paragraphs):
            return ""
        title = " ".join(title.split())
        event = row.get("event") or {}
        stamp = ""
        if isinstance(event, dict):
            for m in notebook.get("managers") or []:
                if m.get("from") and event.get("manager") == m["name"] and event.get("from") == m["from"]:
                    stamp = str(m["from"])[:4]
                    break
            for h in notebook.get("honours") or []:
                if event.get("competition") == h["competition"] and event.get("season") in h["seasons"]:
                    stamp = event["season"]
                    break
        output.append(f"{stamp} · {title}" if stamp and stamp in notebook.get("timeline_dates", []) else title)
        output.extend(p.strip() for p in paragraphs)
    return "\n\n".join(output)


def split_chapters(text, dates):
    result = []
    for block in re.split(r"\n\s*\n", (text or "").replace("**", "").strip()):
        first, _, rest = block.strip().partition("\n")
        title = first.lstrip("# ").strip()
        match = STAMP.match(title)
        if title and (match or first.startswith("#") or
                      (len(title) <= 100 and title[0].isupper() and title[-1] not in ".!?;,")):
            if match:
                title = match[2]
            result.append(dict(heading=title.rstrip(":"), stamp=match[1] if match and match[1] in dates else "",
                               paragraphs=[]))
            block = rest
        if block.strip():
            if not result:
                result.append(dict(heading="", stamp="", paragraphs=[]))
            result[-1]["paragraphs"].extend(_split_oversized_paragraph(" ".join(block.split()), max_words=68))

    return result
