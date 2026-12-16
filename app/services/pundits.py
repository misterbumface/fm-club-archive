"""Pundits (23 Nov 2026): a few retired greats of the game write columns for the papers, with their memories, the people
they played with, their favourite and hated clubs, and a voice from their character.

The user: "Some of the high profile retired players? We turn them into pundits and journalists, with their memories. They
follow their club or league, their national team... Not right away, after retirement but in a more natural way, and not
too many. If we have their personality traits, that's even better." And: "Columns only", "the pundit can still know the
players he played with, if they're still in the game... the manager from their time in the game. They also have
favourite teams, hated teams", and "We must be careful that he doesn't tell the exact same story over and over".

- keep_characters: the save forgets a player's hidden traits and his favourite and disliked clubs and people when he
  retires, so each cycle keeps them for the great players of 30 and over (KeptCharacter).
- hire: one new pundit a cycle at most, PUNDITS in all, one a paper; a great career (GREAT_TROPHIES or GREAT_CAPS),
  retired HIRE_AFTER_DAYS to HIRE_UNTIL_DAYS ago, not coaching. His paper is the one of the country he played most in,
  else of his own country, else World Soccer. The paper announces him (pundit_joins).
- leave: a pundit the game makes a coach or a manager leaves the paper (pundit_leaves); the game always wins.
- columns: each pundit writes at most one column every COLUMN_EVERY_DAYS, on the cycle's biggest story about his clubs or
  his country, as an opinion column in the first person. He gets at most MEMORIES_PER_COLUMN of his memories, never one
  he has told before (until he has told them all), and the headlines of his last columns.
"""

from __future__ import annotations

import json
import logging
from datetime import date, timedelta

from sqlalchemy.engine import Connection

from app.extensions import db
from app.models.memory import KeptCharacter, Memory
from app.models.outlet import Outlet, Writer
from app.services import world_queries as q
from app.services.story_leads import Lead

log = logging.getLogger(__name__)

PUNDITS = 6  # in the world at a time
HIRE_AFTER_DAYS, HIRE_UNTIL_DAYS = 180, 730  # after his retirement: not right away
GREAT_TROPHIES, GREAT_CAPS = 12, 60
CAREER_SEASONS, CAREER_GAMES = 12, 300
RANKED = 12  # the careers whose trophies are counted
KEEP_REPUTATION, KEEP_AGE = 6000, 30  # the characters kept while they play
COLUMN_EVERY_DAYS = 14
COLUMN_MIN_SCORE = 40
MEMORIES_PER_COLUMN = 1  # a trial column told both of two in one sentence
LAST_COLUMNS = 4
KNOWN_IN_STORY = 4
TEAMMATE_STARTS = 10  # both started this many games for the club that season
# the stories a former player has an opinion on: his clubs' and his country's big moments, not features, wages or rumours
COLUMN_STORIES = {"title", "title_clinched", "giant_killing", "rise", "fall", "transfer", "spending", "appointment", "vacancy", "derby",
                  "club_record", "crisis", "crisis_over", "tie_report", "knockout_round", "national_team", "national_squad", "squad_dropped",
                  "objectives_verdict", "fans_objective", "points_docked", "transfer_request", "unsettled", "dressing_room", "system_change",
                  "club_report", "expectations", "tournament_report", "tournament_preview", "tournament_round_up", "tournament_shock",
                  "tournament_bracket", "our_players_at_tournament", "inquest"}
MAIN_CLUB_SHARE, MAIN_CLUBS = 0.2, 3  # his clubs: a fifth of his club games or more, three at most
CLUB_WHY = {1: "a supporter", 2: "played there", 3: "head coach there", 4: "on the coaching staff there"}
PERSON_WHY = {2: "family", 5: "team-mate", 6: "his manager", 7: "a player he managed", 8: "backroom staff", 9: "his idol", 10: "a friend"}

_given: dict[str, list[str]] = {}  # a column lead's key: the memory keys it was given (recorded once it is written)


# --- the characters, kept while they play ----------------------------------------------------------------------------

def keep_characters(connection: Connection, until: date) -> int:
    """The great players' traits, clubs and people as the newest save has them (players of KEEP_AGE and over)."""
    born_before = date(until.year - KEEP_AGE, until.month, min(until.day, 28))
    rows = q._rows(connection, "select fm_uid, name from people where reputation_world >= :r and team_uid is not null "
                               "and birth_date <= :b and name is not null", r=KEEP_REPUTATION, b=str(born_before))
    kept = 0
    for r in rows:
        uid = r["fm_uid"]
        attributes = q.latest_attributes(connection, uid) or {}
        clubs = [{"club": c["club_uid"], "name": c["club"], "likes": c["likes"], "why": CLUB_WHY.get(c["reason"]), "level": c["level"]}
                 for c in q._rows(connection, "select f.club_uid, t.name club, f.likes, f.reason, f.level from person_club_feelings f "
                                              "join teams t on t.fm_uid = f.club_uid where f.person_uid = :p order by f.level desc", p=uid)]
        people = [{"person": c["other_uid"], "name": c["other"], "likes": c["likes"], "why": PERSON_WHY.get(c["reason"]), "level": c["level"]}
                  for c in q._rows(connection, "select f.other_uid, p.name other, f.likes, f.reason, f.level from person_feelings f "
                                               "join people p on p.fm_uid = f.other_uid where f.person_uid = :p and p.name is not null "
                                               "order by f.level desc limit 12", p=uid)]
        if not (attributes.get("traits") or clubs or people):
            continue
        found = db.session.get(KeptCharacter, uid) or KeptCharacter(person_uid=uid)
        found.name, found.traits, found.clubs, found.people, found.as_of = r["name"], attributes.get("traits"), clubs, people, until
        db.session.add(found)
        kept += 1
    db.session.commit()
    return kept


# --- who can be a pundit ---------------------------------------------------------------------------------------------

def _careers(connection: Connection, until: date) -> list[dict]:
    """Long careers that ended HIRE_AFTER_DAYS to HIRE_UNTIL_DAYS ago, of men out of the game (no club, no coaching job)."""
    newest = until - timedelta(days=HIRE_AFTER_DAYS)
    oldest = until - timedelta(days=HIRE_UNTIL_DAYS)
    rows = q._rows(connection,
                   "select ps.person_uid, p.name, p.nation_uid, p.birth_date, "
                   "max(case when ps.kind in (1, 2, 3) and ps.starts + ps.substitute_appearances > 0 then ps.season_start end) last, "
                   "count(distinct case when ps.kind in (1, 2, 3) then ps.season_start end) seasons, "
                   "sum(case when ps.kind in (1, 2, 3) then ps.starts + ps.substitute_appearances else 0 end) games, "
                   "sum(case when ps.kind in (1, 2, 3) then ps.goals else 0 end) goals, "
                   "sum(case when ps.kind = 4 then ps.starts + ps.substitute_appearances else 0 end) caps "
                   "from player_seasons ps join people p on p.fm_uid = ps.person_uid "
                   "where p.team_uid is null and p.reputation_current is null and p.staff_job is null and p.name is not null "
                   "group by ps.person_uid having seasons >= :s and games >= :g and last between :a and :b",
                   s=CAREER_SEASONS, g=CAREER_GAMES, a=oldest.year - 1, b=newest.year - 1)
    rows = [{**r, "retired": date(r["last"] + 1, 6, 30)} for r in rows]  # the end of his last season
    rows = [r for r in rows if oldest <= r["retired"] <= newest]
    # how much football remembers of him (finals, awards, tournaments, titles) ranks them: the trophies are counted only for
    # the best few (counting them for every long career took 38 s)
    weights = dict(db.session.query(Memory.subject, db.func.sum(Memory.weight)).filter(
        Memory.subject.in_([f"person:{r['person_uid']}" for r in rows]), Memory.kind != "story").group_by(Memory.subject).all()) if rows else {}
    for r in rows:
        r["remembered"] = weights.get(f"person:{r['person_uid']}", 0)
    totals = q.caps_of(connection, [r["person_uid"] for r in rows])  # the game's own caps (23 Nov 2026), from his last snapshot
    for r in rows:
        r["caps"] = (totals.get(r["person_uid"]) or {}).get("caps") or 0
    found = []
    for r in sorted(rows, key=lambda r: -(r["remembered"] + (r["caps"] or 0) / 5 + (r["goals"] or 0) / 50))[:RANKED]:
        r["trophies"] = sum(1 for h in q.player_honours(connection, r["person_uid"]) if h["place"] == 1)
        if r["trophies"] >= GREAT_TROPHIES or (r["caps"] or 0) >= GREAT_CAPS:
            found.append(r)
    return sorted(found, key=lambda r: -(r["trophies"] + (r["caps"] or 0) / 10 + r["remembered"] / 2))


def _clubs(connection: Connection, uid: int) -> list[dict]:
    """His clubs, in order: the team, its country, the seasons and his games there."""
    return q._rows(connection, "select ps.team_uid, t.name, coalesce(cl.league_nation_uid, cl.nation_uid) nation_uid, min(ps.season_start) first, "
                               "max(ps.season_start) last, sum(ps.starts + ps.substitute_appearances) games, sum(ps.goals) goals from player_seasons ps "
                               "join teams t on t.fm_uid = ps.team_uid left join clubs cl on cl.fm_uid = t.club_uid "
                               "where ps.person_uid = :p and ps.kind in (1, 2, 3) "
                               "and t.club_uid is not null group by ps.team_uid having games > 0 order by first", p=uid)


def _outlet_for(outlets: list[Outlet], clubs: list[dict], nation: int | None, taken: set[int]) -> Outlet | None:
    """The paper of the country he played most in, else of his own country, else World Soccer; one pundit a paper."""
    by_beat = {beat: o for o in outlets if o.active and o.id not in taken for beat in o.beats}
    played = {}
    for c in clubs:
        played[c["nation_uid"]] = played.get(c["nation_uid"], 0) + (c["games"] or 0)
    for n in [*sorted(played, key=lambda n: -played[n]), nation]:
        if n is not None and f"nation:{n}" in by_beat:
            return by_beat[f"nation:{n}"]
    return by_beat.get("world")


def _known(connection: Connection, uid: int, clubs: list[dict]) -> list[dict]:
    """The people he played with (TEAMMATE_STARTS starts each in a season at a club) and the managers he played under."""
    found: dict[int, dict] = {}
    for r in q._rows(connection, "select o.person_uid, t.name club, min(o.season_start) first, max(o.season_start) last "
                                 "from player_seasons me join player_seasons o on o.team_uid = me.team_uid and o.season_start = me.season_start "
                                 "and o.kind = 1 and o.person_uid != me.person_uid join teams t on t.fm_uid = me.team_uid "
                                 "where me.person_uid = :p and me.kind = 1 and me.starts >= :n and o.starts >= :n and t.club_uid is not null "
                                 "group by o.person_uid, me.team_uid", p=uid, n=TEAMMATE_STARTS):
        found.setdefault(r["person_uid"], {"person": r["person_uid"], "how": f"played together at {r['club']}, "
                                           f"{q.season_label(r['first'])}" + (f" to {q.season_label(r['last'])}" if r["last"] != r["first"] else "")})
    for c in clubs:
        start, end = f"{c['first']}-07-01", f"{c['last'] + 1}-06-30"
        for r in q._rows(connection, "select person_uid from manager_spells where team_uid = :t and person_uid is not null "
                                     "and coalesce(started, '1900-01-01') <= :e and coalesce(ended, '2999-12-31') >= :s",
                         t=c["team_uid"], s=start, e=end):
            found[r["person_uid"]] = {"person": r["person_uid"], "how": f"his manager at {c['name']}"}
    return list(found.values())


# --- the persona -----------------------------------------------------------------------------------------------------

PERSONA_PROMPT = (
    "You make a newspaper columnist out of a retired footballer, for a football newspaper group in a game world. From his "
    "career, his character (the game's hidden traits, in words), his favourite and hated clubs and what football remembers "
    "of him, write: persona (two or three sentences: who he is now, his age, his clubs and country, his loyalties and "
    "grudges), style (one or two sentences: how he writes, from his character: an outspoken man writes boldly, a cool "
    "professional writes exactly, a hothead takes defeats personally) and quirks (one or two sentences: outlook and interests, no prescribed wording or slogans). "
    "Use only the facts given for his career; invent nothing about results, trophies or people. His habits must be about "
    "how he sees today's game, never about telling his own goals, finals or medals: a columnist who keeps telling his own "
    "story is tiresome. "
    'Return JSON: {"persona": "...", "style": "...", "quirks": "..."}.'
)


def _persona(ask, facts: dict) -> dict:
    """The persona from the model, or plain words from the facts when there is none."""
    if ask is not None:
        try:
            answer = ask([{"role": "system", "content": PERSONA_PROMPT}, {"role": "user", "content": json.dumps(facts, ensure_ascii=False, default=str)}])
            if isinstance(answer, dict) and all(isinstance(answer.get(k), str) and answer[k].strip() for k in ("persona", "style")):
                return {k: (answer.get(k) or "").strip() for k in ("persona", "style", "quirks")}
        except Exception as exc:  # noqa: BLE001 - a model that fails: the plain persona
            log.warning("pundit persona for %s: %s", facts.get("name"), exc)
    character = ", ".join(facts.get("character") or []) or "a measured man"
    return {"persona": f"{facts['name']}, {facts.get('age') or 'a'}-year-old former player: {facts['career']}. {facts['trophies']} trophies.",
            "style": f"First person, from the dressing room: {character}.",
            "quirks": "Measures today's players against the men he played with."}


def _profile_facts(connection: Connection, r: dict, clubs: list[dict], kept: KeptCharacter | None, until: date) -> dict:
    born = date.fromisoformat(str(r["birth_date"])[:10]) if r.get("birth_date") else None
    career = "; ".join(f"{c['name']} {q.season_label(c['first'])}" + (f" to {q.season_label(c['last'])}" if c["last"] != c["first"] else "")
                       + f" ({c['games']} games, {c['goals']} goals)" for c in clubs)
    lines = [m.line for m in Memory.query.filter_by(subject=f"person:{r['person_uid']}").order_by(Memory.weight.desc()).limit(6)]
    return {"name": r["name"], "age": (until.year - born.year - ((until.month, until.day) < (born.month, born.day))) if born else None,
            "career": career, "trophies": r["trophies"], "caps": r["caps"], "retired_after": q.season_label(r["last"]),
            "character": q.character_words(kept.traits) if kept else [],
            "favourite_clubs": [c["name"] for c in (kept.clubs or []) if c["likes"]] if kept else [],
            "hated_clubs": [c["name"] for c in (kept.clubs or []) if not c["likes"]] if kept else [],
            "what_football_remembers": lines}


def hire(connection: Connection, until: date, outlets: list[Outlet], ask=None) -> list[Lead]:
    """At most one new pundit this cycle, and his paper's announcement."""
    pundits = Writer.query.filter(Writer.person_uid.isnot(None), Writer.active.is_(True)).all()
    if len(pundits) >= PUNDITS:
        return []
    ever = {w.person_uid for w in Writer.query.filter(Writer.person_uid.isnot(None))}
    taken = {w.outlet_id for w in pundits}
    for r in _careers(connection, until):
        if r["person_uid"] in ever:
            continue
        clubs = _clubs(connection, r["person_uid"])
        outlet = _outlet_for(outlets, clubs, r["nation_uid"], taken)
        if outlet is None or not clubs:
            continue
        kept = db.session.get(KeptCharacter, r["person_uid"])
        facts = _profile_facts(connection, r, clubs, kept, until)
        if ask is None:
            from app.services import news_editor

            ask = news_editor.asker()
        persona = _persona(ask, facts)
        home = max(clubs, key=lambda c: c["games"] or 0)
        total = sum(c["games"] or 0 for c in clubs)
        main = sorted((c for c in clubs if (c["games"] or 0) >= MAIN_CLUB_SHARE * total or c is home), key=lambda c: -(c["games"] or 0))[:MAIN_CLUBS]
        profile = {"joined": str(until), "clubs": [c["team_uid"] for c in main],
                   "nation": r["nation_uid"], "known": _known(connection, r["person_uid"], clubs), "columns": []}
        writer = Writer(outlet_id=outlet.id, name=r["name"], persona=persona["persona"], style=persona["style"],
                        quirks=persona.get("quirks") or None, active=True, sort_order=99, person_uid=r["person_uid"], profile=profile)
        db.session.add(writer)
        db.session.commit()
        log.info("pundits: %s joins %s", r["name"], outlet.name)
        return [Lead("pundit_joins", f"{r['name']} joins {outlet.name} as a columnist", until, 55.0,
                     {"columnist": r["name"], "paper": outlet.name, "his_career": facts["career"], "trophies": r["trophies"],
                      "caps": r["caps"], "retired_after": facts["retired_after"], "what_he_will_write": "a column on the biggest stories "
                      "of his old clubs and his country", "his_character": facts["character"] or None},
                     [f"person:{r['person_uid']}"], set(outlet.beats), slug=str(r["person_uid"]), outlet_id=outlet.id)]
    return []


def leave(connection: Connection, until: date) -> list[Lead]:
    """A pundit the game has made a coach or a manager leaves his paper."""
    leads = []
    for w in Writer.query.filter(Writer.person_uid.isnot(None), Writer.active.is_(True)).all():
        p = q._one(connection, "select staff_job, staff_team_uid, team_uid from people where fm_uid = :p", p=w.person_uid)
        if not p or not (p["staff_job"] or p["team_uid"]):
            continue
        job = f"{p['staff_job']} at {q.teams(connection, {p['staff_team_uid']}).get(p['staff_team_uid'], {}).get('name')}" \
            if p["staff_job"] and p["staff_team_uid"] else "back in the game"
        w.active = False
        w.profile = {**(w.profile or {}), "left": str(until), "for": job}
        leads.append(Lead("pundit_leaves", f"{w.name} leaves {w.outlet.name}: {job}", until, 45.0,
                          {"columnist": w.name, "paper": w.outlet.name, "his_new_job": job,
                           "columns_he_wrote": len((w.profile or {}).get("columns") or [])},
                          [f"person:{w.person_uid}"], set(w.outlet.beats), slug=f"{w.person_uid}:{until.year}", outlet_id=w.outlet_id))
    db.session.commit()
    return leads


# --- the columns -----------------------------------------------------------------------------------------------------

def _subjects(w: Writer) -> set[str]:
    profile = w.profile or {}
    found = {f"club:{c}" for c in profile.get("clubs") or []}
    if profile.get("nation"):
        found |= {f"nation:{profile['nation']}", f"club:{profile['nation']}"}
    return found


def _memories_to_tell(w: Writer, lead: Lead, until: date) -> tuple[list[str], list[str], list[str]]:
    """At most MEMORIES_PER_COLUMN of his memories he has not told yet, those about the story's sides first; the keys;
    and the lines he has told before."""
    told = [key for column in (w.profile or {}).get("columns") or [] for key in column.get("memories") or []]
    rows = Memory.query.filter(Memory.subject == f"person:{w.person_uid}", Memory.day < until).order_by(Memory.weight.desc(), Memory.day.desc()).all()
    fresh = [m for m in rows if m.key not in told]
    if not fresh and rows:  # he has told them all: the one told longest ago may come again
        first_told = {key: n for n, key in enumerate(told)}
        fresh = sorted(rows, key=lambda m: first_told.get(m.key, -1))[:1]
    names = {(lead.facts.get(k) or "") for k in ("club", "home", "away", "team", "winner", "loser")} | {lead.headline}
    about = {m.key for m in fresh if any(n and n in m.line for n in names)}
    # about the story's sides first, then the big moments (finals, tournaments, awards) before a debut or a first goal
    chosen = sorted(fresh, key=lambda m: (m.key not in about, m.kind == "first", -m.weight))[:MEMORIES_PER_COLUMN]
    told_lines = [m.line for m in rows if m.key in told][-6:]
    return [f"{m.day:%B %Y}: {m.line}" for m in chosen], [m.key for m in chosen], told_lines


def _in_story(connection: Connection, w: Writer, lead: Lead) -> tuple[list[str], list[str]]:
    """The people of the story he knows, and how he feels about its clubs and people (kept from his playing days)."""
    clubs = {int(r.split(":")[1]) for r in lead.refs if r.startswith(("club:", "nation:")) and r.split(":")[1].isdigit()}
    people = {int(r.split(":")[1]) for r in lead.refs if r.startswith("person:") and r.split(":")[1].isdigit()}
    known = {k["person"]: k["how"] for k in (w.profile or {}).get("known") or []}
    marks = ",".join(str(int(u)) for u in known) or "0"
    found = []
    for r in q._rows(connection, f"select fm_uid, name, team_uid, staff_job, staff_team_uid from people where fm_uid in ({marks}) and name is not null"):
        now_at = r["staff_team_uid"] if r["staff_job"] else r["team_uid"]
        if r["fm_uid"] in people or (now_at is not None and now_at in clubs):
            now = (f"now {r['staff_job'].lower()} at " if r["staff_job"] else "now at ") + (q.teams(connection, {now_at}).get(now_at, {}).get("name") or "?") \
                if now_at else "now out of the game"
            found.append(f"{r['name']}: {known[r['fm_uid']]}; {now}")
    kept = db.session.get(KeptCharacter, w.person_uid)
    feelings = []
    if kept:
        for c in kept.clubs or []:
            if c["club"] in clubs:
                feelings.append(f"{c['name']}: {'a club he loves' if c['likes'] else 'a club he cannot stand'}" + (f" ({c['why']})" if c.get("why") else ""))
        for p in kept.people or []:
            if p["person"] in people:
                feelings.append(f"{p['name']}: {'he likes him' if p['likes'] else 'he dislikes him'}" + (f" ({p['why']})" if p.get("why") else ""))
    return found[:KNOWN_IN_STORY], feelings


def columns(connection: Connection, until: date, leads: list[Lead]) -> list[Lead]:
    """Each pundit's column this cycle, on the biggest story about his clubs or his country (one story, one pundit)."""
    found, used = [], set()
    for w in Writer.query.filter(Writer.person_uid.isnot(None), Writer.active.is_(True)).all():
        written = (w.profile or {}).get("columns") or []
        if written and date.fromisoformat(written[-1]["date"]) > until - timedelta(days=COLUMN_EVERY_DAYS):
            continue
        mine = _subjects(w)
        story = next((lead for lead in sorted(leads, key=lambda lead: -lead.score)
                      if (lead.kind in COLUMN_STORIES or lead.kind.startswith("crisis")) and lead.score >= COLUMN_MIN_SCORE and lead.key not in used and mine & set(lead.refs)), None)
        if story is None:
            continue
        used.add(story.key)
        tell, keys, told = _memories_to_tell(w, story, until)
        known, feelings = _in_story(connection, w, story)
        last = [c["headline"] for c in written[-LAST_COLUMNS:]]
        facts = {"the_story": story.headline, **story.facts,
                 "the_columnist": f"{w.name}, writing in the first person (I, me, my in the column are {w.name})",
                 "people_he_knows_in_this_story": known or None, "how_he_feels_about_them": feelings or None,
                 "a_memory_he_may_tell": tell or None, "already_told_in_his_earlier_columns": told or None,
                 "his_last_columns": last or None}
        column = Lead("pundit_column", f"{w.name}: {story.headline}", until, story.score, {k: v for k, v in facts.items() if v is not None},
                      [*[r for r in story.refs if r != f"person:{w.person_uid}"], f"person:{w.person_uid}"], set(w.outlet.beats) | set(story.beats),
                      slug=f"w{w.id}:{story.key}", outlet_id=w.outlet_id)
        _given[column.key] = keys
        found.append(column)
    return found


def writer_for(lead: Lead) -> dict | None:
    """The pundit who writes a column lead."""
    if lead.kind != "pundit_column" or not lead.slug or not lead.slug.startswith("w"):
        return None
    w = db.session.get(Writer, int(lead.slug[1:].split(":", 1)[0]))
    return w.as_dict() if w else None


def columnist_ref(lead: Lead) -> str | None:
    """The column's own writer (the last ref): his memories reach the notebook only as a_memory_he_may_tell."""
    return lead.refs[-1] if lead.kind == "pundit_column" and lead.refs else None


def record(lead: Lead, headline: str, day: date) -> None:
    """A column written: its day, headline and the memories it was given, so they are not told again."""
    if lead.kind != "pundit_column" or not lead.slug:
        return
    w = db.session.get(Writer, int(lead.slug[1:].split(":", 1)[0]))
    if w is None:
        return
    profile = dict(w.profile or {})
    profile["columns"] = [*(profile.get("columns") or []), {"date": str(day), "headline": headline, "story": lead.headline,
                                                            "memories": _given.pop(lead.key, [])}]
    w.profile = profile


def cycle(connection: Connection, until: date, leads: list[Lead], outlets: list[Outlet]) -> list[Lead]:
    """The pundits' leads this cycle: the characters kept, the comings and goings, and the columns."""
    keep_characters(connection, until)
    found = leave(connection, until)
    found += hire(connection, until, outlets)
    found += columns(connection, until, leads)
    return found
