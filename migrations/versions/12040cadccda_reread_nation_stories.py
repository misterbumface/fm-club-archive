"""Read again the stories with a nation among their refs (23 Nov 2026): the story memories skipped nations, so a
national team's story left no memory for the team.

Revision ID: 12040cadccda
Revises: f60bff268149
"""

from alembic import op

revision = "12040cadccda"
down_revision = "f60bff268149"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("delete from remembered_articles where article_id in "
               "(select id from world_soccer_articles where lead like '%\"nation:%')")


def downgrade():
    pass
