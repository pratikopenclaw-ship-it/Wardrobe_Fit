"""FORK: in-store checks and their limits

Revision ID: a5d6e7f8a9b0
Revises: f4c5d6e7f8a9
Create Date: 2026-12-19

"""

import json
from collections.abc import Sequence
from pathlib import Path

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "a5d6e7f8a9b0"
down_revision: str | None = "f4c5d6e7f8a9"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_SEED = Path(__file__).resolve().parents[2] / "app" / "data" / "seeds" / "scoring_weights.json"
_WEIGHTS = sa.table(
    "scoring_weights",
    sa.column("key", sa.String),
    sa.column("value", sa.Float),
    sa.column("description", sa.Text),
)


def _is_ours(key: str) -> bool:
    return key in ("duplicate_delta_e", "check_min_outfits") or key.startswith("wears_")


def _rows() -> list[dict]:
    return [row for row in json.loads(_SEED.read_text()) if _is_ours(row["key"])]


def _remove_rows() -> None:
    op.execute(_WEIGHTS.delete().where(_WEIGHTS.c.key.in_([row["key"] for row in _rows()])))


def upgrade() -> None:
    op.create_table(
        "store_checks",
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
        sa.Column("shows_me", sa.Boolean(), nullable=False),
        sa.Column("photo", sa.String(100), nullable=False),
        sa.Column("price", sa.Numeric(10, 2)),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("size", sa.String(32)),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.Column("error", postgresql.JSONB()),
        sa.Column("engine", sa.String(10)),
        sa.Column("tags", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("result", postgresql.JSONB()),
        sa.Column(
            "item_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("clothing_items.id", ondelete="SET NULL"),
        ),
        sa.CheckConstraint(
            "status IN ('reading','needs_tags','done')", name="ck_store_checks_status"
        ),
        sa.CheckConstraint("engine IN ('local','cloud','rules')", name="ck_store_checks_engine"),
    )
    op.create_index("ix_store_checks_user_created", "store_checks", ["user_id", "created_at"])
    # A fresh install got these from the Phase 2 migration already, which reads the same seed file.
    _remove_rows()
    op.bulk_insert(_WEIGHTS, _rows())


def downgrade() -> None:
    _remove_rows()
    op.drop_table("store_checks")
