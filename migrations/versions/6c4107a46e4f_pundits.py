"""Pundits (23 Nov 2026): a writer can be a retired player (person_uid, profile), and the archive keeps the great players'
characters while they still play (kept_characters).

Revision ID: 6c4107a46e4f
Revises: ae547510bba4
"""

import sqlalchemy as sa
from alembic import op

revision = "6c4107a46e4f"
down_revision = "ae547510bba4"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("writers") as batch:
        batch.add_column(sa.Column("person_uid", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("profile", sa.JSON(), nullable=True))
        batch.create_index("ix_writers_person_uid", ["person_uid"])
    op.create_table(
        "kept_characters",
        sa.Column("person_uid", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("traits", sa.JSON(), nullable=True),
        sa.Column("clubs", sa.JSON(), nullable=True),
        sa.Column("people", sa.JSON(), nullable=True),
        sa.Column("as_of", sa.Date(), nullable=False),
        sa.PrimaryKeyConstraint("person_uid"),
    )


def downgrade():
    op.drop_table("kept_characters")
    with op.batch_alter_table("writers") as batch:
        batch.drop_index("ix_writers_person_uid")
        batch.drop_column("profile")
        batch.drop_column("person_uid")
