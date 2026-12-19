"""FORK: essentials, palette categories, stores and reuse snoozes

Revision ID: f4c5d6e7f8a9
Revises: f2b3c4d5e6f8
Create Date: 2026-12-19

"""

import json
from collections.abc import Sequence
from pathlib import Path

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "f4c5d6e7f8a9"
down_revision: str | None = "f2b3c4d5e6f8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_SEEDS = Path(__file__).resolve().parents[2] / "app" / "data" / "seeds"
_LIMITS = (
    "min_harmony",
    "coverage_min",
    "reuse_min_outfits",
    "reuse_idle_days",
    "reuse_snooze_days",
)
_WEIGHTS = sa.table(
    "scoring_weights",
    sa.column("key", sa.String),
    sa.column("value", sa.Float),
    sa.column("description", sa.Text),
)


def _seed(name: str) -> list[dict]:
    return json.loads((_SEEDS / f"{name}.json").read_text())


def _numbered(name: str) -> list[dict]:
    return [{**row, "position": n} for n, row in enumerate(_seed(name))]


def _words(name: str) -> sa.Column:
    return sa.Column(name, postgresql.ARRAY(sa.String()), nullable=False)


def _common() -> list[sa.Column]:
    return [
        sa.Column("key", sa.String(50), primary_key=True),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
    ]


def _active() -> sa.Column:
    return sa.Column("is_active", sa.Boolean(), nullable=False, server_default="true")


def upgrade() -> None:
    essentials = op.create_table(
        "essentials",
        *_common(),
        _words("types"),
        sa.Column("subtype", sa.String(50)),
        _words("colors"),
        sa.Column("pattern", sa.String(50)),
        sa.Column("formality", sa.String(50), nullable=False),
        _active(),
        sa.CheckConstraint("cardinality(types) > 0", name="ck_essentials_types"),
    )
    categories = op.create_table(
        "palette_categories",
        *_common(),
        _words("types"),
        sa.Column("formality", sa.String(50), nullable=False),
        _words("colors"),
    )
    stores = op.create_table(
        "stores",
        *_common(),
        sa.Column("country", sa.String(2), nullable=False),
        sa.Column("search_url", sa.Text(), nullable=False),
        _words("categories"),
        _active(),
        sa.CheckConstraint("country IN ('DE','IN')", name="ck_stores_country"),
    )
    op.create_table(
        "reuse_snoozes",
        sa.Column(
            "item_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("clothing_items.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("until", sa.Date(), nullable=False),
    )
    op.bulk_insert(essentials, _numbered("essentials"))
    op.bulk_insert(categories, _numbered("palette_categories"))
    op.bulk_insert(stores, _numbered("stores"))
    # A fresh install got these from the Phase 2 migration already, which reads the same seed file.
    op.execute(_WEIGHTS.delete().where(_WEIGHTS.c.key.in_(_LIMITS)))
    op.bulk_insert(_WEIGHTS, [row for row in _seed("scoring_weights") if row["key"] in _LIMITS])


def downgrade() -> None:
    op.execute(_WEIGHTS.delete().where(_WEIGHTS.c.key.in_(_LIMITS)))
    for table in ("reuse_snoozes", "stores", "palette_categories", "essentials"):
        op.drop_table(table)
