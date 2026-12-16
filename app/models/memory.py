"""What football remembers (23 Nov 2026: "Baggio won the World Cup, fantastic, then had a disappointing tournament in the
Euros. These little tidbits can be stored as one-liners in the inner memory of the team or the players").

One row is one memory of one player, club or national team: a final won or lost, a winner in extra time, a red card or a
missed penalty in a big game, a poor or fine tournament, a title, a record, and what the papers' own published stories made
of a moment ("the hero of the final"). Rules over the world database and the published stories write them; the writers get
them as background in their notebooks. Never shown on the pages (the user: "its for the writers").

Kept in the main database, like the stories, so a rebuild of the world database does not lose the papers' memories.
"""

from __future__ import annotations

from datetime import UTC, date, datetime

from sqlalchemy import JSON, Date, DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.extensions import db


class Memory(db.Model):
    __tablename__ = "memories"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    key: Mapped[str] = mapped_column(String(200), nullable=False, unique=True)  # one memory of one event per subject
    subject: Mapped[str] = mapped_column(String(40), nullable=False, index=True)  # person:<uid> or club:<team uid>
    name: Mapped[str] = mapped_column(String(200), nullable=False)  # the subject's name when it was remembered
    day: Mapped[date] = mapped_column(Date, nullable=False)  # the game date of the moment
    kind: Mapped[str] = mapped_column(String(30), nullable=False)  # final, big_game, tournament, story, or a lead's kind
    line: Mapped[str] = mapped_column(Text, nullable=False)
    weight: Mapped[int] = mapped_column(Integer, nullable=False, default=5)  # 1-10: how much it matters
    source: Mapped[str | None] = mapped_column(String(80))  # match:..., edition:..., article:<id>
    made_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=lambda: datetime.now(UTC).replace(tzinfo=None))


class RememberedArticle(db.Model):
    """A published article the memory keeper has read (with or without a memory from it)."""

    __tablename__ = "remembered_articles"

    article_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    read_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=lambda: datetime.now(UTC).replace(tzinfo=None))


class KeptCharacter(db.Model):
    """A great player's character while he still plays (23 Nov 2026): the save forgets a player's hidden traits and his
    favourite and disliked clubs and people once he retires, so the archive keeps them for the pundits (pundits.py)."""

    __tablename__ = "kept_characters"

    person_uid: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    traits: Mapped[dict | None] = mapped_column(JSON)
    clubs: Mapped[list | None] = mapped_column(JSON)  # [{"club": uid, "name", "likes": 1/0, "why", "level"}]
    people: Mapped[list | None] = mapped_column(JSON)  # [{"person": uid, "name", "likes": 1/0, "why", "level"}]
    as_of: Mapped[date] = mapped_column(Date, nullable=False)


class ResearchNote(db.Model):
    """Private, dated editorial research. Never part of the public record of results."""
    __tablename__ = "research_notes"

    key: Mapped[str] = mapped_column(String(160), primary_key=True)
    club_uid: Mapped[int] = mapped_column(Integer, index=True)
    day: Mapped[date] = mapped_column(Date)
    kind: Mapped[str] = mapped_column(String(20))
    model: Mapped[str] = mapped_column(Text)
    detail: Mapped[dict] = mapped_column(JSON)
