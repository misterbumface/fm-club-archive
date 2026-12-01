"""What football remembers: one-line memories of players, clubs and national teams for the writers.

Revision ID: f60bff268149
Revises: f4a6b8c0d2e3
"""

import sqlalchemy as sa
from alembic import op


revision = "f60bff268149"
down_revision = "f4a6b8c0d2e3"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "memories",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("key", sa.String(200), nullable=False, unique=True),
        sa.Column("subject", sa.String(40), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("kind", sa.String(30), nullable=False),
        sa.Column("line", sa.Text(), nullable=False),
        sa.Column("weight", sa.Integer(), nullable=False),
        sa.Column("source", sa.String(80), nullable=True),
        sa.Column("made_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_memories_subject", "memories", ["subject"])
    op.create_table(
        "remembered_articles",
        sa.Column("article_id", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("read_at", sa.DateTime(), nullable=False),
    )


def downgrade():
    op.drop_table("remembered_articles")
    op.drop_index("ix_memories_subject", "memories")
    op.drop_table("memories")
