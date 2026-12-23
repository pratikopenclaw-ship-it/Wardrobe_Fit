"""FORK: shop check outcome, and the budget and cache of "find it cheaper online"

Revision ID: d8a9b0c1d2e3
Revises: c7f8a9b0c1d2
Create Date: 2026-12-23

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "d8a9b0c1d2e3"
down_revision: str | None = "c7f8a9b0c1d2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "store_checks",
        sa.Column("outcome", sa.String(12), nullable=False, server_default="open"),
    )
    op.add_column("store_checks", sa.Column("outcome_reason", sa.String(20)))
    op.add_column("store_checks", sa.Column("outcome_note", sa.String(200)))
    op.add_column("store_checks", sa.Column("price_search", postgresql.JSONB()))
    # Checks that became an item were bought.
    op.execute("UPDATE store_checks SET outcome = 'bought' WHERE item_id IS NOT NULL")
    op.create_check_constraint(
        "ck_store_checks_outcome", "store_checks", "outcome IN ('open', 'bought', 'not_bought')"
    )
    op.create_index("ix_store_checks_user_outcome", "store_checks", ["user_id", "outcome"])

    op.create_table(
        "price_search_usage",
        sa.Column("month", sa.Date(), primary_key=True),
        sa.Column("used", sa.Integer(), nullable=False, server_default="0"),
    )
    op.create_table(
        "price_search_cache",
        sa.Column("country", sa.String(2), primary_key=True),
        sa.Column("phrase", sa.String(120), primary_key=True),
        sa.Column("offers", postgresql.JSONB(), nullable=False),
        sa.Column(
            "fetched_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )


def downgrade() -> None:
    op.drop_table("price_search_cache")
    op.drop_table("price_search_usage")
    op.drop_index("ix_store_checks_user_outcome", table_name="store_checks")
    op.drop_constraint("ck_store_checks_outcome", "store_checks", type_="check")
    op.drop_column("store_checks", "price_search")
    op.drop_column("store_checks", "outcome_note")
    op.drop_column("store_checks", "outcome_reason")
    op.drop_column("store_checks", "outcome")
