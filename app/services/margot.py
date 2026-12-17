"""Margot's commissioning meetings: one short meeting per paper, all at the same time (17 Dec 2026).

One meeting for every paper (183 pitches, 10 papers, one agent session) held up the whole cycle: nothing came back after
nine minutes. Now each paper meets on its own, in parallel, with a deadline; a paper whose meeting is late or fails keeps
the points' picks, and the cycle goes on."""

import json
import logging
from concurrent.futures import ThreadPoolExecutor, wait
from contextlib import contextmanager
from time import monotonic

from flask import current_app

from app.extensions import db
from app.services import ai_settings, margot_desk, newsroom
from app.services.desk_agent import session

PAPER_DEADLINE = 90  # seconds for all the papers' meetings, held at the same time
LOOKUPS = 2  # read-only lookups per paper's meeting
DETAILED = 24  # candidates with their notes; the rest are headline tips
SHOWN = 40  # candidates shown to a meeting at most (must-carry stories always)

log = logging.getLogger(__name__)

INSTRUCTIONS = """
This is the commissioning meeting of {paper} as of {day}. Choose this paper's stories from its candidates and give each
to a writer. You may make up to {lookups} read-only lookups if a connection is worth checking; they are optional.
The first candidates have detailed notes. Further candidates are headline tips.
Look beyond obvious results. Give each story to an available writer from this paper, taking account of their
interests and sharing the work. Fixed columns keep their own specialist. For every story return writer (integer
staff ID, or null for a fixed column) and angle (up to 220 characters). Take the candidate's facts as true: an angle
never asks whether a match, a total or an event happened. Give each writer a distinct angle.
For top, name at most one ID of this paper's that belongs among the biggest stories of the whole cycle, or none.
published is what this paper ran in the last three weeks (date, headline, kind, writer); elsewhere is what the other
papers ran lately; since is what has happened to clubs and people this paper covered after it ran them. Follow a story
when something has changed; do not repeat one that has not. Each writer's recent pieces follow their interests.
notes is your own notebook (id, written, about, note, revisit). When anything in published or since is still
developing, write at least one note about it; add at most 3 notes worth following (about: who or
what; note: up to 200 characters; revisit: the event or date that should bring it back) and close the IDs of notes
that are done or no longer matter. Notes are yours: they are never printed.
Use only these fields in your JSON response:
{{"papers":[{{"paper":"{slug}","stories":[{{"id":1,"size":"full","writer":2,"angle":"...","replay":1}}]}}],"top":[1],
"notes":[{{"about":"...","note":"...","revisit":"..."}}],"close":[3]}}
Use only candidate IDs listed here. Copy each ID exactly once. Replay is optional.
"""


def roster(outlet, day):
    return [w for w in outlet.staff if (newsroom.life(w).get("rest") or "") < str(day)]


class Meeting:
    def __init__(self, plans, day, progress):
        self.plans = {p.outlet.slug: p for p in plans}
        self.day, self.progress = day, progress
        self.assignments = {}
        self.notebook = {}  # each paper's meeting: (new notes, IDs to close)

    def __call__(self, messages):
        self.assignments = {}
        self.notebook = {}
        packet = json.loads(messages[1]["content"])
        ids = {}
        others = [p.outlet for p in self.plans.values()]
        world = db.engines["world"].connect()
        for paper in packet["papers"]:
            slug = paper["paper"]
            plan = self.plans[slug]
            staff = roster(plan.outlet, self.day)
            recent = margot_desk.writers_recent(staff, self.day)
            paper["staff"] = [
                [w.id, w.name, newsroom.life(w).get("interests", []), (w.persona or "")[:105], recent.get(w.id, [])]
                for w in staff
            ]
            paper["published"], paper["elsewhere"] = margot_desk.published(
                plan.outlet, [o for o in others if o.id != plan.outlet.id], self.day)
            paper["since"] = margot_desk.since(world, plan.outlet, self.day)
            paper["notes"] = margot_desk.notes(slug, self.day)
            for i, (row, lead) in enumerate(zip(paper["candidates"], plan.candidates or [lead for lead, _ in plan.items])):
                row.pop("points", None)
                if i >= DETAILED and not row.get("must"):
                    row.pop("facts", None)
                ids[row["id"]] = (slug, lead.key)
        rules = messages[0]["content"].split("Answer only with JSON")[0]
        prompts = {}
        for paper in packet["papers"]:
            shown = [row for i, row in enumerate(paper["candidates"]) if i < SHOWN or row.get("must")]
            paper = {**paper, "candidates": shown}
            prompts[paper["paper"]] = (
                rules + INSTRUCTIONS.format(day=self.day, paper=self.plans[paper["paper"]].outlet.name, slug=paper["paper"],
                                            lookups=LOOKUPS)
                + json.dumps({"papers": [paper]}, ensure_ascii=False, separators=(",", ":"))
            )
        world.close()
        self.progress(f"Margot Vale is meeting {len(prompts)} desks at once ({len(ids)} pitches, "
                      f"{PAPER_DEADLINE}s at most)")
        answer = self.meet(prompts)
        added = shut = 0
        for slug, (written, closed) in self.notebook.items():
            a, s = margot_desk.keep(slug, self.day, written, closed)
            added, shut = added + a, shut + s
        if added or shut:
            self.progress(f"Margot's notebook: {added} new notes, {shut} closed")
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

    def meet(self, prompts):
        """Every paper's meeting at once; the answers of those done in time, as one plan (a late one is left out)."""
        app = current_app._get_current_object()
        started = monotonic()

        def one(slug, prompt):
            with app.app_context():
                try:
                    raw = self.ask(prompt).strip().removeprefix("```json").removesuffix("```")
                    return json.loads(raw)
                finally:
                    db.session.remove()

        pool = ThreadPoolExecutor(max_workers=max(1, len(prompts)))
        futures = {pool.submit(one, slug, prompt): slug for slug, prompt in prompts.items()}
        done, late = wait(futures, timeout=PAPER_DEADLINE)
        pool.shutdown(wait=False, cancel_futures=True)
        papers, top, failed = [], [], []
        for future in done:
            slug = futures[future]
            try:
                answer = future.result()
                rows = [row for row in answer.get("papers") or [] if isinstance(row, dict) and row.get("paper") == slug]
                papers.extend(rows)
                self.notebook[slug] = (answer.get("notes"), answer.get("close"))
                log.info("Margot's meeting for %s: %d stories, top %s, %d notes, %d closed", slug,
                         sum(len(r.get("stories") or []) for r in rows), answer.get("top") or "none",
                         len(answer.get("notes") or []), len(answer.get("close") or []))
                top.extend(uid for uid in answer.get("top") or [] if type(uid) is int)
            except Exception as exc:  # noqa: BLE001 - one paper's meeting must not stop the others
                failed.append(slug)
                log.warning("Margot's meeting for %s failed: %s", slug, exc)
        late_papers = sorted(futures[f] for f in late)
        note = f"Margot's meetings took {monotonic() - started:.0f}s: {len(done) - len(failed)} of {len(prompts)} desks planned"
        if late_papers or failed:
            note += f"; the points pick for {', '.join(sorted(late_papers + failed))}"
        log.info(note)
        self.progress(note)
        return {"papers": papers, "top": top}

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
            limit=LOOKUPS,
        )
        return result.output_text
