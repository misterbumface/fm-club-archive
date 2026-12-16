"""Player story graphics drawn from recorded career rows, including split seasons."""
import re
from collections import defaultdict

from app.services.club_timeline import split_chapters
from app.services.player_narrative_formatter import _split_oversized_paragraph
from app.services.world_queries import season_label


def timeline(rows, teams, profile, summary):
    groups = defaultdict(list)
    for row in rows:
        groups[row["season"]].append(row)
    seasons = [dict(year=y, rows=group, apps=sum(r["apps"] for r in group),
                    cups=sum(len(r["won"]) for r in group))
               for y, group in sorted(groups.items())]
    labels = {label: year for year in groups for label in (str(year), season_label(year))}
    chapters = split_chapters(profile, labels)
    for chapter in chapters:
        text = " ".join([chapter["heading"], *chapter["paragraphs"]])
        chapter["international"] = bool(re.search(r"\b(caps|international career|national team|international football)\b", text, re.I))
        label = chapter["stamp"]
        year = labels.get(label)
        if year is None:
            label = next((s for s in re.findall(r"\b\d{4}/\d{2}\b", text) if s in labels), None)
            year = labels.get(label)
        choices = groups[year] if year else rows
        matches = {}
        for r in choices:
            team = teams.get(r["team_uid"]) or {}
            for name in (team.get("name"), team.get("short_name")):
                if name and len(name) >= 3 and re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", text, re.I):
                    matches[r["team_uid"]] = team
        if year:
            chapter["stamp"] = chapter["stamp"] or label
        if len(matches) == 1 or (year and len(choices) == 1):
            uid = next(iter(matches), choices[0]["team_uid"])
            selected = [r for r in choices if r["team_uid"] == uid]
            chapter["club"] = dict(uid=uid, apps=sum(r["apps"] for r in selected),
                                   goals=sum(r["goals"] for r in selected), cups=sum(len(r["won"]) for r in selected))
    return dict(player_seasons=seasons, bio_sections=chapters,
                intro=_split_oversized_paragraph(summary, max_words=65) if summary else [])
