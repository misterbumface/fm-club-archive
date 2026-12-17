"""Margot's notebook."""

from alembic import op
import sqlalchemy as sa

revision = "c3e1a9d47b20"
down_revision = "71aa62bd40af"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "editor_notes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("paper", sa.String(80)),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("about", sa.String(160), nullable=False),
        sa.Column("note", sa.Text(), nullable=False),
        sa.Column("revisit", sa.String(200)),
        sa.Column("closed_on", sa.Date()),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_editor_notes_paper", "editor_notes", ["paper"])


def downgrade():
    op.drop_table("editor_notes")
