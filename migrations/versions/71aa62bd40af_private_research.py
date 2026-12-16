"""Private background research for newspapers."""

from alembic import op
import sqlalchemy as sa

revision = "71aa62bd40af"
down_revision = "6c4107a46e4f"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "research_notes",
        sa.Column("key", sa.String(160), primary_key=True),
        sa.Column("club_uid", sa.Integer(), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("model", sa.Text(), nullable=False),
        sa.Column("detail", sa.JSON(), nullable=False),
    )
    op.create_index("ix_research_notes_club_uid", "research_notes", ["club_uid"])


def downgrade():
    op.drop_table("research_notes")
