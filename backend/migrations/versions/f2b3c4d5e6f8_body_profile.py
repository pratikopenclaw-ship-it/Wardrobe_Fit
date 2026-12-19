"""FORK: body profile, colour seasons, shape and fit rules

Revision ID: f2b3c4d5e6f8
Revises: f1a2b3c4d5e7
Create Date: 2026-12-19

"""

import json
from collections.abc import Sequence
from pathlib import Path

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "f2b3c4d5e6f8"
down_revision: str | None = "f1a2b3c4d5e7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_SEEDS = Path(__file__).resolve().parents[2] / "app" / "data" / "seeds"


def _seed(name: str) -> list[dict]:
    return json.loads((_SEEDS / f"{name}.json").read_text())


def _numbered(name: str) -> list[dict]:
    return [{"position": n, **row} for n, row in enumerate(_seed(name))]


def _limit(name: str) -> sa.Column:
    return sa.Column(name, sa.Float())


def upgrade() -> None:
    op.create_table(
        "body_profiles",
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("shape", sa.String(20)),
        sa.Column("skin_depth", sa.String(10)),
        sa.Column("undertone", sa.String(10)),
        sa.Column("contrast", sa.String(10)),
        sa.Column("season", sa.String(10)),
        sa.Column("best_colors", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("avoid_colors", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("confirmed_at", sa.DateTime(timezone=True)),
        sa.Column("draft", postgresql.JSONB()),
        sa.Column("status", sa.String(10), nullable=False, server_default="idle"),
        sa.Column("error_code", sa.String(50)),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("next_try_at", sa.DateTime(timezone=True)),
        sa.Column("face_photo", sa.String(100)),
        sa.Column("body_photo", sa.String(100)),
        sa.CheckConstraint(
            "status IN ('idle','queued','waiting','done','failed')", name="ck_body_profiles_status"
        ),
    )
    shapes = op.create_table(
        "body_shape_rules",
        sa.Column("position", sa.Integer(), primary_key=True),
        sa.Column("shape", sa.String(20), nullable=False),
        _limit("chest_waist_min"),
        _limit("chest_waist_max"),
        _limit("shoulder_waist_min"),
        _limit("hip_chest_min"),
    )
    fits = op.create_table(
        "fit_rules",
        sa.Column("position", sa.Integer(), primary_key=True),
        sa.Column("shape", sa.String(20), nullable=False),
        sa.Column("role", sa.String(20), nullable=False),
        sa.Column("attribute", sa.String(10), nullable=False),
        sa.Column("value", sa.String(50)),
        sa.Column("effect", sa.Float(), nullable=False),
        sa.Column("advice", sa.Text(), nullable=False),
        sa.CheckConstraint("effect BETWEEN -1 AND 1", name="ck_fit_rules_effect"),
        sa.CheckConstraint(
            "attribute IN ('any','type','fit','shade')", name="ck_fit_rules_attribute"
        ),
    )
    palettes = op.create_table(
        "color_palettes",
        sa.Column("season", sa.String(10), primary_key=True),
        sa.Column("best_colors", postgresql.JSONB(), nullable=False),
        sa.Column("avoid_colors", postgresql.JSONB(), nullable=False),
    )
    seasons = op.create_table(
        "color_season_rules",
        sa.Column("position", sa.Integer(), primary_key=True),
        sa.Column("undertone", sa.String(10), nullable=False),
        sa.Column("contrast", sa.String(10)),
        sa.Column("depths", postgresql.ARRAY(sa.String()), nullable=False),
        sa.Column("season", sa.String(10), sa.ForeignKey("color_palettes.season"), nullable=False),
    )
    op.bulk_insert(shapes, _numbered("body_shape_rules"))
    op.bulk_insert(fits, _numbered("fit_rules"))
    op.bulk_insert(palettes, _seed("color_palettes"))
    op.bulk_insert(seasons, _numbered("color_season_rules"))


def downgrade() -> None:
    for table in (
        "color_season_rules",
        "color_palettes",
        "fit_rules",
        "body_shape_rules",
        "body_profiles",
    ):
        op.drop_table(table)
