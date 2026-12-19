"""FORK: outfit engine rules and rejected combinations

Revision ID: f1a2b3c4d5e7
Revises: f0a1b2c3d4e5
Create Date: 2026-12-19

"""

import json
from collections.abc import Sequence
from pathlib import Path

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "f1a2b3c4d5e7"
down_revision: str | None = "f0a1b2c3d4e5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_DATA = Path(__file__).resolve().parents[2] / "app" / "data"
# The pieces that make a combination. A belt or socks do not turn it into a new one.
_CORE_ROLES = {"full_body", "base_top", "mid_layer", "suit", "outer_layer", "bottom", "footwear"}


def _seed(name: str) -> list[dict]:
    return json.loads((_DATA / "seeds" / f"{name}.json").read_text())


def upgrade() -> None:
    # Not part of seeds/occasions.json, which the Phase 1 migration inserts before this column.
    op.add_column(
        "occasions",
        sa.Column("top_repeat_days", sa.Integer(), nullable=False, server_default="0"),
    )
    op.create_check_constraint("ck_occasions_top_repeat", "occasions", "top_repeat_days >= 0")
    op.execute("UPDATE occasions SET top_repeat_days = 7 WHERE key = 'office'")

    weights = op.create_table(
        "scoring_weights",
        sa.Column("key", sa.String(50), primary_key=True),
        sa.Column("value", sa.Float(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.CheckConstraint("value >= 0", name="ck_scoring_weights_value"),
    )
    colors = op.create_table(
        "color_rules",
        sa.Column("family", sa.String(50), primary_key=True),
        sa.Column("is_neutral", sa.Boolean(), nullable=False),
        sa.Column("goes_with", postgresql.ARRAY(sa.String()), nullable=False),
        sa.Column("clashes_with", postgresql.ARRAY(sa.String()), nullable=False),
    )
    op.create_table(
        "rejected_combinations",
        sa.Column("outfit_id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("item_ids", postgresql.ARRAY(postgresql.UUID(as_uuid=True)), nullable=False),
        sa.Column("occasion", sa.String(50), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.bulk_insert(weights, _seed("scoring_weights"))
    op.bulk_insert(colors, _seed("color_rules"))

    vocabulary = json.loads((_DATA / "garment_vocabulary.json").read_text())
    core = [t["value"] for t in vocabulary["types"] if t["role"] in _CORE_ROLES]
    op.execute(
        sa.text(
            "INSERT INTO rejected_combinations (outfit_id, user_id, item_ids, occasion, created_at) "
            "SELECT o.id, o.user_id, array_agg(i.id ORDER BY i.id), o.occasion, "
            "COALESCE(o.responded_at, o.created_at) "
            "FROM outfits o JOIN outfit_items oi ON oi.outfit_id = o.id "
            "JOIN clothing_items i ON i.id = oi.item_id "
            "WHERE o.status = 'rejected' AND i.type = ANY(string_to_array(:core, ',')) "
            "GROUP BY o.id"
        ).bindparams(core=",".join(core))
    )


def downgrade() -> None:
    for table in ("rejected_combinations", "color_rules", "scoring_weights"):
        op.drop_table(table)
    op.drop_constraint("ck_occasions_top_repeat", "occasions", type_="check")
    op.drop_column("occasions", "top_repeat_days")
