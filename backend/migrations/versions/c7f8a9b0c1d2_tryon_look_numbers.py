"""FORK: look numbers and occasion for "See it on me" renders

Revision ID: c7f8a9b0c1d2
Revises: b6e7f8a9b0c1
Create Date: 2026-12-23

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c7f8a9b0c1d2"
down_revision: str | None = "b6e7f8a9b0c1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("tryon_renders", sa.Column("number", sa.Integer()))
    op.add_column("tryon_renders", sa.Column("occasion", sa.String(50)))
    # Renders made before this get numbers in the order they were asked for.
    op.execute(
        """
        UPDATE tryon_renders AS r SET number = n.number
        FROM (
            SELECT id, row_number() OVER (PARTITION BY user_id ORDER BY created_at, id) AS number
            FROM tryon_renders
        ) AS n
        WHERE r.id = n.id
        """
    )
    op.alter_column("tryon_renders", "number", nullable=False)
    op.create_unique_constraint("uq_tryon_renders_number", "tryon_renders", ["user_id", "number"])


def downgrade() -> None:
    op.drop_constraint("uq_tryon_renders_number", "tryon_renders", type_="unique")
    op.drop_column("tryon_renders", "occasion")
    op.drop_column("tryon_renders", "number")
