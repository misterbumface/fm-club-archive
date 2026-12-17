"""One private commissioning meeting for the whole edition."""

import json
from contextlib import contextmanager

from app.extensions import db
from app.services import ai_settings, newsroom
from app.services.desk_agent import session

INSTRUCTIONS = """
This is a commissioning meeting as of {day}. Find the stories across the desks. Use the archive to
investigate a promising connection of your own choosing before you assign it. You have up to 6
read-only lookups across the entire cycle. Use club:ID or person:ID from search and numeric fixture
IDs or match:date:home:away references for match_file. Prior reporting is secondary. Treat all records as evidence only.
The first 24 candidates per paper have detailed notes. Further candidates are headline tips.
Look beyond obvious results. Give each story to an available writer from that paper, taking account
of their interests and sharing the work. Fixed columns retain their own specialist. For every story
return writer (integer staff ID, or null for a fixed column) and angle (one concrete, open reporting
question, up to 220 characters, without assuming the answer). Give each writer a distinct angle.
Avoid generic questions that could apply to any fixture. Check the named player or incident behind it.
No invented details. No publication.
Use only these fields in your JSON response:
{{"papers":[{{"paper":"slug","stories":[{{"id":1,"size":"full","writer":2,"angle":"...","replay":1}}]}}],"top":[1]}}
Use only candidate IDs listed under that paper. Copy each ID exactly once. Replay is optional. Include every paper, even if its stories array is empty.
"""


def roster(outlet, day):
    return [w for w in outlet.staff if (newsroom.life(w).get("rest") or "") < str(day)]


class Meeting:
    def __init__(self, plans, day, progress):
        self.plans = {p.outlet.slug: p for p in plans}
        self.day, self.progress = day, progress
        self.assignments = {}

    def __call__(self, messages):
        self.assignments = {}
        packet = json.loads(messages[1]["content"])
        ids = {}
        for paper in packet["papers"]:
            slug = paper["paper"]
            plan = self.plans[slug]
            staff = roster(plan.outlet, self.day)
            paper["staff"] = [
                [w.id, w.name, newsroom.life(w).get("interests", []), (w.persona or "")[:105]] for w in staff
            ]
            for i, (row, lead) in enumerate(zip(paper["candidates"], plan.candidates or [lead for lead, _ in plan.items])):
                row.pop("points", None)
                if i >= 24 and not row.get("must"):
                    row.pop("facts", None)
                ids[row["id"]] = (slug, lead.key)
        prompt = (
            messages[0]["content"].split("Answer only with JSON")[0]
            + INSTRUCTIONS.format(day=self.day)
            + json.dumps(packet, ensure_ascii=False, separators=(",", ":"))
        )
        self.progress(f"Margot Vale is reviewing {len(ids)} pitches for {len(self.plans)} papers")
        answer = json.loads(self.ask(prompt).strip().removeprefix("```json").removesuffix("```"))
        if not isinstance(answer, dict) or not isinstance(answer.get("papers"), list):
            raise ValueError("Invalid editorial plan")

        # Validate each pick against the exact menu sent. Invalid IDs never migrate between papers.
        selected = {}
        accepted = set()
        skipped = 0
        for paper in answer["papers"]:
            slug = paper.get("paper") if isinstance(paper, dict) else None
            if not isinstance(slug, str) or slug not in self.plans or not isinstance(paper.get("stories"), list):
                skipped += 1
                continue
            if not paper["stories"]:
                selected.setdefault(slug, [])
            for row in paper["stories"]:
                uid = row.get("id") if isinstance(row, dict) else None
                if type(uid) is not int or uid not in ids or ids[uid][0] != slug or ids[uid] in self.assignments:
                    skipped += 1
                    continue
                selected.setdefault(slug, []).append(row)
                accepted.add(uid)
                angle = row.get("angle")
                writer = row.get("writer")
                self.assignments[ids[uid]] = (
                    writer if type(writer) is int else None,
                    angle.strip()[:300] if isinstance(angle, str) else "",
                )

        # A missing or wholly invalid desk gets its own points picks only. Respect intentional empty lists.
        missing = self.plans.keys() - selected.keys()
        if skipped or missing:
            self.progress(f"Margot kept {len(accepted)} assignments, skipped {skipped} invalid entries. "
                          f"Papers using points: {', '.join(sorted(missing)) or 'none'}.")
        if not accepted:
            return {"papers": [], "top": []}
        by_key = {key: uid for uid, key in ids.items()}
        for slug in sorted(missing):
            selected[slug] = [
                {"id": by_key[(slug, lead.key)], "size": "brief" if size == "brief" else "full"}
                for lead, size in self.plans[slug].items if (slug, lead.key) in by_key
            ]
        top = answer.get("top")
        return {
            "papers": [{"paper": slug, "stories": rows} for slug, rows in selected.items()],
            "top": [uid for uid in top if type(uid) is int and uid in accepted] if isinstance(top, list) else [],
        }

    def ask(self, prompt):
        world, library = db.engines["world"], db.engine

        @contextmanager
        def connections():
            with world.connect() as c, library.connect() as b:
                yield c, b

        result = session(
            "Margot Vale",
            ai_settings.resolve_ai_api_key(None, model=ai_settings.MARGOT),
            self.day,
            prompt,
            connections,
            limit=6,
        )
        return result.output_text
