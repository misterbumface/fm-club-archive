"""Margot's notebook: what she asked herself to watch, dated by the game (17 Dec 2026)."""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import Date, DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.extensions import db


class EditorNote(db.Model):
    """One note: written on a game day for one paper (or all of them); seen again until it is closed. A note dated after
    the archive's day is not shown, so a re-import or an undone sync never leaves her remembering what has not happened."""
    __tablename__ = "editor_notes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    paper: Mapped[str | None] = mapped_column(String(80), index=True)
    day: Mapped[date] = mapped_column(Date, nullable=False)
    about: Mapped[str] = mapped_column(String(160), nullable=False)
    note: Mapped[str] = mapped_column(Text, nullable=False)
    revisit: Mapped[str | None] = mapped_column(String(200))
    closed_on: Mapped[date | None] = mapped_column(Date)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
