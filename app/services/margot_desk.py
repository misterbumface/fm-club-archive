"""What Margot sees beyond the candidates (17 Dec 2026): what the papers published, what has happened since to what we
covered, her own dated notebook, and each writer's recent pieces. The user: "What if we gave her a view of what we've
already published, whats missing? Can we give her a persistent memory". Everything is read as of the meeting's game day."""

from __future__ import annotations

import json
from datetime import date, timedelta

from sqlalchemy import or_

from app.extensions import db
from app.models.editor_note import EditorNote
from app.models.world_soccer_article import WorldSoccerArticle
from app.models.world_soccer_issue import WorldSoccerIssue
from app.services import world_queries as q
from app.services.edition_visibility import visible

PUBLISHED_DAYS = 21  # this paper's own pieces of the last three weeks
OWN = 14
ELSEWHERE = 2  # the latest headlines of each other paper
OPEN_DAYS, OPEN = 28, 8  # subjects covered in the last four weeks with something new since, at most
WRITER_PIECES = 3
NOTES_SHOWN, NOTES_KEPT, NOTE_LENGTH = 12, 3, 240


def _articles(day: date, days: int):
    return (WorldSoccerArticle.query.join(WorldSoccerIssue, WorldSoccerArticle.issue_id == WorldSoccerIssue.id)
            .filter(WorldSoccerIssue.status == "published", visible(), WorldSoccerIssue.publication_date > day - timedelta(days=days),
                    WorldSoccerIssue.publication_date <= day)
            .order_by(WorldSoccerIssue.publication_date.desc(), WorldSoccerArticle.sort_order))


def _kind(article) -> str:
    try:
        lead = json.loads(article.lead) if isinstance(article.lead, str) else (article.lead or {})
        return str(lead.get("kind") or "").replace("_", " ")
    except ValueError:
        return ""


def published(outlet, others, day: date) -> tuple[list, list]:
    """This paper's own pieces (date, headline, kind, writer) and the other papers' latest headlines."""
    recent = _articles(day, PUBLISHED_DAYS).all()
    own = [[str(a.issue.publication_date), a.headline, _kind(a), a.byline] for a in recent if a.issue.outlet_id == outlet.id][:OWN]
    elsewhere = []
    for other in others:
        ran = [a.headline for a in recent if a.issue.outlet_id == other.id][:ELSEWHERE]
        if ran:
            elsewhere.append({"paper": other.name, "ran": ran})
    return own, elsewhere


def since(world, outlet, day: date) -> list[dict]:
    """What has happened since to the clubs and people this paper covered: the games a club has played, a player's move."""
    found, seen = [], set()
    for article in _articles(day, OPEN_DAYS).all():
        if article.issue.outlet_id != outlet.id:
            continue
        ran_on = article.issue.publication_date
        for link in article.entity_links:
            ref = link.world_ref or ""
            kind, _, uid = ref.partition(":")
            if ref in seen or kind not in ("club", "person") or not uid.isdigit():
                continue
            seen.add(ref)
            if kind == "club":
                games = q._rows(world, """select f.date, h.name home, a.name away, f.home_goals hg, f.away_goals ag from fixtures f
                    join teams h on h.fm_uid = f.home_uid join teams a on a.fm_uid = f.away_uid
                    where (f.home_uid = :u or f.away_uid = :u) and f.date > :ran and f.date <= :day
                    and f.home_goals is not null and f.away_goals is not null order by f.date limit 3""",
                                u=int(uid), ran=str(ran_on), day=str(day))
                news = [f"{g['home']} {g['hg']}-{g['ag']} {g['away']} ({str(g['date'])[:10]})" for g in games]
            else:
                moves = q._rows(world, """select t.date, coalesce(f.name, '?') from_club, coalesce(n.name, '?') to_club from transfers t
                    left join teams f on f.fm_uid = t.from_uid left join teams n on n.fm_uid = t.to_uid
                    where t.person_uid = :u and t.date > :ran and t.date <= :day order by t.date limit 2""",
                                u=int(uid), ran=str(ran_on), day=str(day))
                news = [f"moved from {m['from_club']} to {m['to_club']} ({str(m['date'])[:10]})" for m in moves]
            if news:
                rep = q._rows(world, "select reputation r from teams where fm_uid = :u" if kind == "club" else
                              "select reputation_world r from people where fm_uid = :u", u=int(uid))
                found.append(((rep[0]["r"] or 0) if rep else 0,
                              {"we_ran": article.headline, "on": str(ran_on), "about": link.label or ref, "since": news}))
    found.sort(key=lambda pair: -pair[0])  # the developments readers care most about first
    return [row for _, row in found[:OPEN]]


def writers_recent(staff, day: date) -> dict[int, list[str]]:
    ids = [w.id for w in staff]
    out: dict[int, list[str]] = {i: [] for i in ids}
    for a in _articles(day, 90).filter(WorldSoccerArticle.writer_id.in_(ids)).limit(len(ids) * 12):
        if len(out[a.writer_id]) < WRITER_PIECES:
            out[a.writer_id].append(a.headline)
    return out


def _open(day: date):
    return EditorNote.query.filter(EditorNote.day <= day, or_(EditorNote.closed_on.is_(None), EditorNote.closed_on > day))


def notes(slug: str, day: date) -> list[list]:
    """Her open notes for this paper (and those for every paper), newest first: id, written, about, note, revisit."""
    rows = _open(day).filter(or_(EditorNote.paper == slug, EditorNote.paper.is_(None))).order_by(EditorNote.day.desc(), EditorNote.id.desc())
    return [[n.id, str(n.day), n.about, n.note, n.revisit] for n in rows.limit(NOTES_SHOWN)]


def all_open(day: date) -> list[EditorNote]:
    return _open(day).order_by(EditorNote.paper, EditorNote.day.desc()).all()


def keep(slug: str, day: date, written, closed) -> tuple[int, int]:
    """Store a meeting's new notes (at most NOTES_KEPT) and close the IDs it names among this paper's open notes."""
    added = 0
    for row in written if isinstance(written, list) else []:
        if added >= NOTES_KEPT or not isinstance(row, dict):
            continue
        text, about = row.get("note"), row.get("about")
        if not isinstance(text, str) or not text.strip() or not isinstance(about, str) or not about.strip():
            continue
        revisit = row.get("revisit") if isinstance(row.get("revisit"), str) else None
        db.session.add(EditorNote(paper=slug, day=day, about=about.strip()[:160], note=text.strip()[:NOTE_LENGTH],
                                  revisit=revisit.strip()[:200] if revisit else None))
        added += 1
    mine = {n[0] for n in notes(slug, day)}
    shut = 0
    for uid in closed if isinstance(closed, list) else []:
        if type(uid) is int and uid in mine:
            db.session.get(EditorNote, uid).closed_on = day
            shut += 1
    db.session.commit()
    return added, shut
