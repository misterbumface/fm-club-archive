"""Private, per-save newspaper simulation. One step per football day, never per page view.

Ordinary writers own their state under profile["newsroom"]. Pundits have a separate
career engine. Only public bylines and editorial priorities cross the AI boundary.
"""

from collections import Counter, defaultdict
from copy import deepcopy
from datetime import date, timedelta
from hashlib import blake2b
import logging
from math import asin, cos, radians, sin, sqrt
from random import Random
from threading import RLock

from sqlalchemy import select, text

from app.services.editorial_evidence import topical
from app.extensions import db
from app.models.outlet import Writer
from app.models.world import BIND
from app.models.world_soccer_article import WorldSoccerArticle as Article
from app.models.world_soccer_issue import WorldSoccerIssue as Issue
from app.services import ai_settings, outlets, world_queries

log = logging.getLogger(__name__)
LOCK = RLock()
CLOCK = "newsroom_day_v1"
DAY = timedelta(days=1)
# A lens selects evidence. It never gives a writer a stock anecdote or catchphrase.
LENSES = {
    "Tactics": (
        "tactic formation coach full-back substitution shape system midfield",
        "Which decision affected the play?",
    ),
    "People": (
        "human people family player portrait interview youth young fan",
        "Whose experience gives this story its meaning?",
    ),
    "History": (
        "history historical past era decade memory record old",
        "What has changed since the last comparable occasion?",
    ),
    "Numbers": (
        "numbers statistics data figures spreadsheet expected",
        "Which comparison genuinely changes how we read the result?",
    ),
    "Transfers": (
        "market transfer agent signing deal financial contract",
        "Which squad or career decision is at stake?",
    ),
    "Places": (
        "local ground travel city stadium town supporter place",
        "What makes this story specific to this club or place?",
    ),
}


def rng(*parts):
    return Random(blake2b("|".join(map(str, parts)).encode(), digest_size=12).digest())


def life(writer):
    return (writer.profile or {}).get("newsroom", {})


def clock():
    value = ai_settings._setting(CLOCK, "")
    return date.fromisoformat(value) if value else None


def years(p, day):
    return day.year - int(p["birthday"][:4]) - (day.isoformat()[5:] < p["birthday"][5:])


def _age(text):
    units = "zero one two three four five six seven eight nine".split()
    tens = "zero ten twenty thirty forty fifty sixty seventy eighty ninety".split()
    token = text.lower().split(",")[0].strip()
    if token.isdigit() and 19 <= int(token) <= 90:
        return int(token)
    for i in range(20, 91):
        if token == tens[i // 10] + ("-" + units[i % 10] if i % 10 else ""):
            return i


def _start(w, day):
    roll = rng("person", w.id, w.name)
    age = _age(w.persona) or roll.randint(25, 55)
    birthday = day - timedelta(days=roll.randrange(365))
    birthday = birthday.replace(day=min(birthday.day, 28))
    birthday = birthday.replace(year=day.year - age - ((birthday.month, birthday.day) > (day.month, day.day)))
    desc = (w.style + " " + (w.quirks or "") + " " + w.persona).lower()
    order = sorted(
        LENSES, key=lambda k: sum(word in desc for word in LENSES[k][0].split()) + roll.random(), reverse=True
    )
    return dict(
        birthday=str(birthday),
        retire=max(age + 2, roll.randint(64, 74)),
        interests=order[:2],
        role="Correspondent",
        joined=str(day),
        first_day=str(day),
        private_interest=roll.choice(
            [
                "street photography",
                "chess",
                "long-distance running",
                "jazz",
                "birdwatching",
                "local history",
                "cooking",
                "cinema",
                "cycling",
                "architecture",
                "gardening",
                "live music",
                "poetry",
                "swimming",
            ]
        ),
        milestones=[],
        leave=[],
        trips=[],
        connections={},
        career=[],
        notes=[],
        trips_count=0,
        rest=None,
        traits={k: roll.randrange(20, 96) for k in ("sociability", "ambition", "patience")},
    )


def _career(p, day, event):
    p["career"].append(dict(day=str(day), event=event))


def _hire(paper, day, old, taken):
    roll = rng("intake", day, paper.id, old.id)
    first = "Ada Alina André Bruno Ciro Clara Daniel Elena Eva Felix Gabriel Hana Idris Inés Joana Leo Lina Luca Malik Mara Nadia Nico Olly Petra Rafa Rosa Sam Tara Theo Vera".split()
    last = "Ahmed Almeida Banks Bernard Costa Delgado Dias Duarte Ellis Fabbri Fischer Flores Grant Hart Ibarra Ivanov Jensen Kaur Kelly Khan Klein Laurent Malik Moreno Novak Okoro Park Pereira Rossi Silva Singh Soto Vega Walsh Weber".split()
    name = next(
        (name for name in (roll.choice(first) + " " + roll.choice(last) for _ in range(200)) if name not in taken), None
    )
    if not name:
        raise RuntimeError("No unused byline available")
    taken.add(name)
    styles = [
        "Writes briskly, with short, plain verbs.",
        "Prefers a patient account of a single incident.",
        "Enjoys a dry aside and lets the reader draw conclusions.",
        "Builds a case, then tests it against the evidence.",
        "Writes spare, conversational prose.",
        "Moves between close detail and the wider season.",
    ]
    origins = [
        "a local radio producer",
        "a youth coach",
        "a subeditor on a Sunday paper",
        "a football photographer",
        "a regional sports reporter",
        "a community football organiser",
        "a scout",
        "a matchday programme editor",
    ]
    w = Writer(
        name=name,
        outlet=paper,
        sort_order=old.sort_order,
        active=True,
        persona=f"Formerly {roll.choice(origins)}. Joined {paper.name} in {day.year}.",
        style=roll.choice(styles),
        quirks=roll.choice(
            [
                "Distrusts received wisdom.",
                "Listens for contradictions.",
                "Pays attention to overlooked roles.",
                "Has little patience for predictions.",
                "Follows careers across divisions.",
            ]
        ),
    )
    db.session.add(w)
    db.session.flush()
    from app.services.writer_backgrounds import initialise

    initialise(w)
    p = _start(w, day)
    p["birthday"] = f"{day.year - roll.randint(23, 32)}-{roll.randint(1, 12):02}-{roll.randint(1, 28):02}"
    _career(p, day, f"Joined {paper.name}")
    return w, p


def _review(day, staff, states, papers, taken):
    # Stagger annual reviews. A new recruit fills a vacancy in the same transaction.
    for w in list(staff):
        p = states[w.id]
        if not w.active:
            continue
        tenure = (day - date.fromisoformat(p["joined"])).days
        if tenure < 365 or day.strftime("%m-%d") != p["birthday"][5:]:
            continue
        roll = rng("review", w.id, day)
        origin = w.outlet
        if years(p, day) >= p["retire"]:
            w.active = False
            p["rest"] = None
            p["role"] = "Retired"
            _career(p, day, f"Retired from {w.outlet.name}")
        elif w.outlet.active and tenure >= 730 and roll.random() < p["traits"]["ambition"] / 650:
            choices = [
                o
                for o in papers
                if o.active
                and o != w.outlet
                and len(o.staff) < 6
                and not any(b.startswith("tournament") for b in o.beats)
            ]
            if not choices:
                continue
            dest = roll.choice(choices)
            w.outlet = dest
            _career(p, day, f"Moved from {origin.name} to {dest.name}")
            p["joined"] = str(day)
        else:
            if p["role"] == "Correspondent" and p["trips_count"] + p.get("articles", 0) >= 12:
                p["role"] = "Senior correspondent"
            elif p["role"] == "Senior correspondent" and tenure >= 1095 and roll.random() < 0.25:
                p["role"] = "Contributing editor"
            else:
                continue
            _career(p, day, f"Promoted to {p['role'].lower()} at {w.outlet.name}")
            continue
        if w.active and len(origin.staff) >= 3:
            continue
        new, record = _hire(origin, day, w, taken)
        staff.append(new)
        states[new.id] = record


def _distance(a, b):
    lat, lon, end, east = map(radians, (*a, *b))
    return 12742 * asin(min(1, sqrt(sin((lat - end) / 2) ** 2 + cos(lat) * cos(end) * sin((lon - east) / 2) ** 2)))


def _can_travel(p, day, game):
    if p["rest"] and p["rest"] >= str(day):
        return False
    if not p["trips"]:
        return True
    last = p["trips"][-1]
    days = (day - date.fromisoformat(last["day"])).days
    if days < 2:
        return False
    if not last["location"] or not game["location"]:
        return days >= 4
    return _distance(last["location"], game["location"]) <= (days - 1) * 3450


def _encounter(p, w, colleague, game, day):
    key = str(colleague.id)
    rel = p["connections"].setdefault(key, dict(respect=50, warmth=50, friction=0, together=0))
    roll = rng("encounter", w.id, colleague.id, day, game["ref"])
    rel["together"] += 1
    rel["last"] = str(day)
    # Each participant remembers their own side. Many uneventful days leave no diary entry.
    temperament = p["traits"]
    change = roll.randint(-18, 16) + (temperament["patience"] - 50) // 6
    rel["friction"] = min(100, max(0, rel["friction"] * 0.8 - change))
    rel["warmth"] = min(100, max(0, rel["warmth"] + change // 3 + (temperament["sociability"] - 40) // 8))
    rel["respect"] = min(100, max(0, rel["respect"] + roll.randint(-4, 7)))
    if abs(change) < 9:
        return
    feelings = (
        [
            "Needed some time alone afterwards.",
            "Would prefer a different partner next time.",
            "A long day in the same press box.",
            "Respected the work. Found the company hard going.",
        ]
        if change < 0
        else [
            "Would travel together again.",
            "Enjoyed comparing notes.",
            "Easy company on a long assignment.",
            "Came away with a fresh perspective.",
        ]
    )
    options = [s for s in feelings if s not in {n["text"] for n in p["notes"]}]
    if rel["together"] > 1 and rel["friction"] > 24:
        options = (
            [f"Back on the road with {colleague.name.split()[0]}. I was hoping for a quiet weekend."]
            if rel["together"] == 2
            else []
        )
    if options:
        p["notes"] = (
            p["notes"] + [dict(day=str(day), text=roll.choice(options), colleague=colleague.name, match=game["match"])]
        )[-16:]


def _off_duty(w, day, states):
    """Time away and contact between old colleagues can outlast their employment."""
    p = states[w.id]
    roll = rng("off duty", day, w.id)
    if day.month == 7 and day.day == (1 + w.id * 7 % 25):
        p["rest"] = str(day + DAY * roll.randint(4, 17))
        p["leave"] = (p["leave"] + [dict(start=str(day), end=p["rest"])])[-3:]
    if day.day != (w.id * 11 % 27) + 1 or roll.randrange(300) >= p["traits"]["sociability"]:
        return
    contacts = [
        int(uid)
        for uid, b in p["connections"].items()
        if int(uid) in states
        and b["warmth"] >= 48
        and b["last"] < str(day - 30 * DAY)
        and b.get("called", "") < str(day - 120 * DAY)
    ]
    if not contacts:
        return
    other = roll.choice(sorted(contacts))
    for one, two in ((w.id, other), (other, w.id)):
        bond = states[one]["connections"].get(str(two))
        if bond:
            bond["called"] = str(day)
            bond["warmth"] = min(100, bond["warmth"] + roll.randint(1, 6))
            bond["friction"] = max(0, bond["friction"] - roll.randint(0, 5))


def _games(conn, start, end):
    rows = conn.execute(
        text("""
        select f.date, f.home_uid, f.away_uid, f.home_goals, f.away_goals,
               h.name home,a.name away,h.club_uid hc,a.club_uid ac,c.name competition,
               c.nation_uid nation, f.attendance, s.latitude,s.longitude
        from fixtures f join teams h on h.fm_uid=f.home_uid join teams a on a.fm_uid=f.away_uid
        join competitions c on c.fm_uid=f.competition_uid
        left join stadiums s on s.fm_uid=h.stadium_uid
        where f.date between :start and :end and f.home_goals is not null and f.away_goals is not null
          and f.attendance>=5000 and coalesce(h.age_limit,0)=0 and coalesce(a.age_limit,0)=0
        order by f.date, f.attendance desc, f.id
    """),
        dict(start=str(start), end=str(end)),
    ).mappings()
    games = defaultdict(list)
    for g in rows:
        day = date.fromisoformat(str(g["date"]))
        if len(games[day]) >= 150:
            continue
        ref = f"match:{day}:{g['home_uid']}:{g['away_uid']}"
        loc = [g["latitude"], g["longitude"]] if None not in (g["latitude"], g["longitude"]) else None
        games[day].append(
            dict(
                ref=ref,
                country=f"nation:{g['nation']}",
                competition=g["competition"],
                match=f"{g['home']} {g['home_goals']}–{g['away_goals']} {g['away']}",
                clubs=[f"club:{g[k]}" for k in ("hc", "ac") if g[k]],
                location=loc,
            )
        )
    return games


def _send(paper, day, games, states):
    staff = sorted(paper.staff, key=lambda w: w.id)
    if not staff or not games:
        return
    roll = rng("dispatch", day, paper.id)
    countries = {b for b in paper.beats if b.startswith("nation:")}
    if roll.random() > (0.55 if countries or "world" in paper.beats else 0.16):
        return
    pool = [g for g in games if not countries or g["country"] in countries]
    if not pool:
        return
    # Prefer big crowds, with room for a different ground every weekend.
    recent = {t["clubs"][0] for w in staff for t in states[w.id]["trips"][-2:] if t["clubs"]}
    game = min(
        enumerate(pool[:10]),
        key=lambda item: item[0] * 0.1 + roll.random() + int(bool(item[1]["clubs"] and item[1]["clubs"][0] in recent)),
    )[1]
    pool = [w for w in staff if _can_travel(states[w.id], day, game)]
    if not pool:
        return

    def load(w):
        p = states[w.id]
        return sum(t["day"] >= str(day - 28 * DAY) for t in p["trips"]) + roll.random() * 1.7

    crew = [min(pool, key=load)]
    pool.remove(crew[0])
    p = states[crew[0].id]
    if pool and roll.random() < 0.42:

        def fit(w):
            bond = p["connections"].get(str(w.id), {})
            return (
                load(w)
                + (bond.get("friction", 0) - bond.get("warmth", 50)) / 75
                + (states[w.id]["interests"][0] == p["interests"][0])
            )

        eligible = [w for w in pool if p["connections"].get(str(w.id), {}).get("last", "") < str(day - 21 * DAY)]
        if eligible:
            crew.append(min(eligible, key=fit))
    for w in crew:
        p = states[w.id]
        partner = next((other for other in crew if other != w), None)
        if partner:
            _encounter(p, w, partner, game, day)
        p["trips_count"] += 1
        # A first dispatch and a return to a familiar club stay after routine trips fade.
        earlier = [t for t in p["trips"] if set(game["clubs"]) & set(t["clubs"])]
        if p["trips_count"] == 1 or (len(earlier) >= 2 and earlier[-1]["day"] < str(day - 60 * DAY)):
            memory = dict(
                day=str(day),
                match=game["match"],
                clubs=game["clubs"],
                reason="First recorded assignment" if not earlier else "Return to a familiar beat",
            )
            p["milestones"] = (p["milestones"] + [memory])[-10:]
        p["trips"] = (
            p["trips"] + [dict(game, day=str(day), paper=paper.name, partner=partner.name if partner else None)]
        )[-36:]


def _advance(conn, until):
    last = clock()
    if not until or (last and until <= last):
        return
    papers = outlets.ensure_outlets()
    staff = sorted((w for paper in papers for w in paper.staff), key=lambda w: w.id)
    taken = {w.name for o in papers for w in o.writers}
    start = last + DAY if last else until - 27 * DAY
    states = {w.id: deepcopy(life(w)) or _start(w, start) for w in staff}
    publications = defaultdict(Counter)
    counts = Counter()
    for wid, when, number in db.session.execute(
        select(Article.writer_id, Issue.publication_date, db.func.count())
        .join(Issue)
        .where(Issue.status == "published", Issue.publication_date <= until, Article.writer_id.isnot(None))
        .group_by(Article.writer_id, Issue.publication_date)
    ):
        if when < start:
            counts[wid] += number
        else:
            publications[when][wid] += number
    day = start
    while day <= until:
        end = min(until, day + 30 * DAY)
        games = _games(conn, day, end)
        while day <= end:
            counts.update(publications[day])
            for w in staff:
                if not w.active:
                    continue
                p = states[w.id]
                p["articles"] = counts[w.id]
                if day.day == 1:
                    for rel in p["connections"].values():
                        rel["friction"] = round(rel["friction"] * 0.9, 1)
                        if rel["last"] < str(day - 90 * DAY):
                            rel["warmth"] = round(50 + (rel["warmth"] - 50) * 0.96, 1)
                _off_duty(w, day, states)
            _review(day, staff, states, papers, taken)
            for paper in papers:
                if paper.active:
                    _send(paper, day, games.get(day), states)
            day += DAY
    for w in staff:
        w.profile = {**(w.profile or {}), "newsroom": states[w.id]}
    ai_settings._put(CLOCK, str(until))
    db.session.commit()


def catch_up():
    """Called after committing the world import and on launch, including paperless imports."""
    with LOCK:
        try:
            with db.engines[BIND].connect() as conn:
                _advance(conn, world_queries.game_date(conn))
        except Exception:
            db.session.rollback()
            log.exception("Newsroom will retry from the last committed football day")


def _clips(day):
    # Rebuild from published work so a withdrawn story immediately leaves the notebook.
    rows = db.session.execute(
        select(
            Article.writer_id,
            Article.headline,
            Article.lead_key,
            Article.lead["kind"].as_string(),
            Article.lead["refs"],
            Issue.publication_date,
        )
        .join(Issue)
        .where(Issue.status == "published", Issue.publication_date < day, Article.writer_id.isnot(None))
        .order_by(Issue.publication_date.desc(), Article.id.desc())
    )
    result = defaultdict(list)
    for wid, title, key, kind, refs, when in rows:
        result[wid].append((when, title, key, kind, set(refs or [])))
    return result


def _fit(w, lead, day, clips, workload):
    p = life(w)
    refs = set(lead.refs)
    roll = rng("commission", day, w.id, lead.key)
    text = (lead.kind + " " + lead.headline + " " + " ".join(sorted(lead.beats))).lower()
    lens = max(roll.sample(p["interests"], 2), key=lambda k: sum(word in text for word in LENSES[k][0].split()))
    score = roll.random() * 2 - 2.5 * workload
    if any(word in text for word in LENSES[lens][0].split()):
        score += 1.8
    if any(t["ref"] in refs and t["day"] <= str(lead.date) for t in p["trips"]):
        score += 4
    elif any(refs.intersection(t["clubs"]) and t["day"] <= str(lead.date) for t in p["trips"][-6:] + p["milestones"]):
        score += 0.7
    if clips and clips[0][3] == lead.kind:
        score -= 0.75
    if p["role"] == "Contributing editor" and lead.score >= 80:
        score += 0.8
    recall = None
    for when, title, key, _kind, subjects in clips:
        if when >= lead.date or key == lead.key or (day - when).days > 730:
            continue
        overlap = [ref for ref in subjects & refs if ref.startswith(("person:", "club:", "match:"))]
        if overlap and topical(lead, subjects):
            score += 1.6 / (1 + (day - when).days / 120)
            recall = dict(date=str(when), headline=title)
            break
    return score, lens, recall


def commission(plans, day, assignments=None):
    """Preserve specialist columns. Pass only public history to the writing threads."""
    if clock() != day:
        return
    history = _clips(day)
    # A previous byline can inform a follow-up without becoming a recurring anecdote.
    recalled = set(
        db.session.scalars(
            select(Article.lead["recalled_headline"].as_string())
            .join(Issue)
            .where(Issue.status == "published", Issue.publication_date.between(day - 90 * DAY, day))
        )
    )
    for plan in plans:
        pool = [w for w in plan.outlet.staff if life(w)]
        workload = Counter()
        for i, (lead, _) in enumerate(plan.items):
            if not any(w.id == plan.writers[i].get("id") for w in pool):
                continue
            available = [w for w in pool if (life(w)["rest"] or "") < str(day)] or pool
            ranking = [(_fit(w, lead, day, history[w.id], workload[w.id]), w) for w in available]
            preferred, question = (assignments or {}).get((plan.outlet.slug, lead.key), (None, ""))
            (_, lens, recall), writer = max(ranking, key=lambda pair: (pair[1].id == preferred, pair[0][0]))
            workload[writer.id] += 1
            byline = writer.as_dict()
            if _age(byline["persona"]):
                byline["persona"] = str(years(life(writer), day)) + "," + byline["persona"].split(",", 1)[-1]
            if question:
                byline["angle"] = question
            elif workload[writer.id] == 1:
                byline["angle"] = LENSES[lens][1]
            if recall and recall["headline"] not in recalled:
                byline["past_coverage"] = recall
                recalled.add(recall["headline"])
            plan.writers[i] = byline


def dossier(w):
    p, day = life(w), clock()
    if not p or not day:
        return None
    ties = [(db.session.get(Writer, int(uid)), rel) for uid, rel in p["connections"].items()]
    age_day = date.fromisoformat(p["career"][-1]["day"]) if p["role"] == "Retired" else day
    return dict(
        p,
        age=years(p, age_day),
        day=str(day),
        ties=sorted([(other, r) for other, r in ties if other], key=lambda t: t[1]["last"], reverse=True),
    )


def trial_byline(writer_id, day, clubs):
    """Read-only brief. Recall this writer's own work without exporting private diary or relationship state."""
    writer = db.session.get(Writer, writer_id)
    if not writer or not writer.active:
        raise ValueError("Select an active newsroom writer")
    byline = writer.as_dict()
    profile = life(writer)
    persona = writer.persona
    if profile.get("birthday") and _age(persona):
        persona = str(years(profile, day)) + "," + persona.split(",", 1)[-1]
    trips = sorted(
        (trip for trip in profile.get("trips", []) if trip["day"] < str(day)),
        key=lambda trip: (bool(clubs.intersection(trip["clubs"])), trip["day"]),
        reverse=True,
    )
    clips = [
        dict(date=str(when), headline=title)
        for when, title, _, _, refs in _clips(day)[writer.id]
        if clubs.intersection(refs) and 0 < (day - when).days <= 730
    ]
    return dict(
        name=writer.name,
        paper=writer.outlet.name,
        persona=persona,
        style=byline["style"],
        habits=byline["quirks"],
        background=byline.get("background"),
        interests=profile.get("interests", []),
        assignments=[dict(day=t["day"], match=t["match"]) for t in trips[:3]],
        own_byline=clips[:3],
    )
