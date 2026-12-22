"""FORK: "See it on me" renders

Revision ID: b6e7f8a9b0c1
Revises: a5d6e7f8a9b0
Create Date: 2026-12-23

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "b6e7f8a9b0c1"
down_revision: str | None = "a5d6e7f8a9b0"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "tryon_renders",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column("body_photo", sa.String(100), nullable=False),
        sa.Column("garments", postgresql.ARRAY(sa.String()), nullable=False),
        sa.Column("cache_key", sa.String(64), nullable=False),
        sa.Column("not_shown", postgresql.ARRAY(sa.String()), nullable=False, server_default="{}"),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("error_code", sa.String(50)),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("next_try_at", sa.DateTime(timezone=True)),
        sa.Column("image_path", sa.String(200)),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("user_id", "cache_key", name="uq_tryon_renders_key"),
    )
    op.create_index(
        "ix_tryon_renders_due",
        "tryon_renders",
        ["next_try_at"],
        postgresql_where=sa.text("status IN ('queued', 'waiting')"),
    )


def downgrade() -> None:
    op.drop_index("ix_tryon_renders_due", table_name="tryon_renders")
    op.drop_table("tryon_renders")
