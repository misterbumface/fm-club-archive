"""Retirement memories in the new words (23 Nov 2026): "X: no games since 2063/64 after 19 seasons, …" was read by the
writers as no games IN 2063/64 ("a farewell that never came"); it becomes "X retires after 2063/64: 19 seasons, …".

Revision ID: ae547510bba4
Revises: 12040cadccda
"""

import re

import sqlalchemy as sa
from alembic import op

revision = "ae547510bba4"
down_revision = "12040cadccda"
branch_labels = None
depends_on = None

OLD = re.compile(r"^(?P<name>.+?): no games since (?P<season>\S+) after (?P<rest>.+)$")


def upgrade():
    c = op.get_bind()
    for row in c.execute(sa.text("select id, line from memories where line like '%: no games since %'")).fetchall():
        found = OLD.match(row.line)
        if found:
            c.execute(sa.text("update memories set line = :l where id = :i"),
                      {"l": f"{found['name']} retires after {found['season']}: {found['rest']}", "i": row.id})


def downgrade():
    pass
