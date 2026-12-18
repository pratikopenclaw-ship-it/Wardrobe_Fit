"""FORK: item categories, occasions, wash rules and wardrobe status

Revision ID: f0a1b2c3d4e5
Revises: a7d3c9e1f5b2
Create Date: 2026-12-18

"""

import json
from collections.abc import Sequence
from pathlib import Path

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "f0a1b2c3d4e5"
down_revision: str | None = "a7d3c9e1f5b2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_DATA = Path(__file__).resolve().parents[2] / "app" / "data"
_STATUSES = "'clean','worn','laundry','dry_clean','retired','reuse_candidate','reused'"
_CARE = "'machine','hand','dry_clean'"
_ITEM_COLUMNS = (
    "needs_review",
    "wardrobe_status",
    "sent_to_laundry",
    "effective_care",
    "wash_limit",
    "care",
    "occasions",
    "color_details",
    "category",
)


def _text_list(name: str) -> sa.Column:
    return sa.Column(name, postgresql.ARRAY(sa.String()), nullable=False, server_default="{}")


def _seed(name: str) -> list[dict]:
    return json.loads((_DATA / "seeds" / f"{name}.json").read_text())


def upgrade() -> None:
    occasions = op.create_table(
        "occasions",
        sa.Column("key", sa.String(50), primary_key=True),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("parent", sa.String(50)),
        sa.Column("formality_min", sa.Integer(), nullable=False),
        sa.Column("formality_max", sa.Integer(), nullable=False),
        _text_list("allowed_categories"),
        _text_list("preferred_categories"),
        _text_list("excluded_types"),
        _text_list("preferred_color_families"),
        _text_list("avoid_color_families"),
        sa.Column("notes", sa.Text()),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.CheckConstraint(
            "formality_min BETWEEN 1 AND 5 AND formality_max BETWEEN formality_min AND 5",
            name="ck_occasions_formality",
        ),
    )
    wash_rules = op.create_table(
        "wash_rules",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("category", sa.String(20)),
        sa.Column("type", sa.String(50)),
        sa.Column("subtype", sa.String(50)),
        sa.Column("wear_limit", sa.Integer(), nullable=False),
        sa.Column("care", sa.String(20), nullable=False),
        sa.CheckConstraint("wear_limit >= 0", name="ck_wash_rules_limit"),
        sa.CheckConstraint(f"care IN ({_CARE})", name="ck_wash_rules_care"),
        sa.CheckConstraint("(category IS NULL) <> (type IS NULL)", name="ck_wash_rules_target"),
    )
    climates = op.create_table(
        "climate_profiles",
        sa.Column("key", sa.String(20), primary_key=True),
        sa.Column("region", sa.String(2), nullable=False, unique=True),
        sa.Column("multiplier", sa.Numeric(4, 2), nullable=False),
        sa.CheckConstraint("multiplier > 0", name="ck_climate_multiplier"),
    )
    op.create_table(
        "wardrobe_settings",
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("region", sa.String(2), nullable=False, server_default="DE"),
    )

    rules = _seed("wash_rules")
    op.bulk_insert(occasions, [{**row, "position": i} for i, row in enumerate(_seed("occasions"))])
    op.bulk_insert(wash_rules, rules)
    op.bulk_insert(climates, _seed("climate_profiles"))

    for column in (
        sa.Column("category", sa.String(20)),
        sa.Column("color_details", postgresql.JSONB(), nullable=False, server_default="[]"),
        _text_list("occasions"),
        sa.Column("care", sa.String(20)),
        sa.Column("wash_limit", sa.Integer()),
        sa.Column("effective_care", sa.String(20)),
        sa.Column("sent_to_laundry", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("wardrobe_status", sa.String(20), nullable=False, server_default="clean"),
        sa.Column("needs_review", sa.Boolean(), nullable=False, server_default=sa.false()),
    ):
        op.add_column("clothing_items", column)
    op.create_check_constraint(
        "ck_clothing_items_wardrobe_status", "clothing_items", f"wardrobe_status IN ({_STATUSES})"
    )
    op.create_check_constraint("ck_clothing_items_care", "clothing_items", f"care IN ({_CARE})")
    op.create_index(
        "ix_clothing_items_user_wardrobe_status", "clothing_items", ["user_id", "wardrobe_status"]
    )
    _backfill(rules)


def _backfill(rules: list[dict]) -> None:
    vocabulary = json.loads((_DATA / "wardrobe_vocabulary.json").read_text())
    for category, types in vocabulary["type_categories"].items():
        op.execute(
            sa.text(
                "UPDATE clothing_items SET category = :category "
                "WHERE type = ANY(string_to_array(:types, ','))"
            ).bindparams(category=category, types=",".join(types))
        )
    for rule in (r for r in rules if r["type"]):
        op.execute(
            sa.text(
                "UPDATE clothing_items SET effective_care = :care, "
                "wash_limit = COALESCE(wash_interval, :wear_limit) WHERE type = :type"
            ).bindparams(care=rule["care"], wear_limit=rule["wear_limit"], type=rule["type"])
        )
    op.execute(
        "UPDATE clothing_items SET effective_care = COALESCE(effective_care, 'machine'), "
        "wash_limit = COALESCE(wash_limit, wash_interval, 3)"
    )
    op.execute(
        """
        UPDATE clothing_items SET
            needs_wash = wash_limit > 0 AND wears_since_wash >= wash_limit,
            wardrobe_status = CASE
                WHEN wash_limit > 0 AND wears_since_wash >= wash_limit THEN
                    CASE WHEN effective_care = 'dry_clean' THEN 'dry_clean' ELSE 'laundry' END
                WHEN wears_since_wash > 0 THEN 'worn'
                ELSE 'clean'
            END
        """
    )
    colors = json.loads((_DATA / "garment_vocabulary.json").read_text())["colors"]
    op.execute(
        sa.text(
            """
            UPDATE clothing_items SET color_details = (
                SELECT jsonb_agg(jsonb_build_object(
                    'hex', CAST(:hexes AS jsonb) -> c.name,
                    'name', c.name, 'family', c.name, 'share', NULL) ORDER BY c.ord)
                FROM unnest(colors) WITH ORDINALITY AS c(name, ord)
            )
            WHERE cardinality(colors) > 0
            """
        ).bindparams(hexes=json.dumps({c["value"]: c["hex"].lower() for c in colors}))
    )


def downgrade() -> None:
    # needs_wash was recalculated with the new limits and is left as it is.
    op.drop_index("ix_clothing_items_user_wardrobe_status", table_name="clothing_items")
    op.drop_constraint("ck_clothing_items_care", "clothing_items", type_="check")
    op.drop_constraint("ck_clothing_items_wardrobe_status", "clothing_items", type_="check")
    for column in _ITEM_COLUMNS:
        op.drop_column("clothing_items", column)
    for table in ("wardrobe_settings", "climate_profiles", "wash_rules", "occasions"):
        op.drop_table(table)
