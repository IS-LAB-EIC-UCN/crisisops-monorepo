"""add mission_id to evacuation orders

Revision ID: 5c1e9b7d2a64
Revises: 8d2f6a4c9e17
Create Date: 2026-12-09 20:20:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "5c1e9b7d2a64"
down_revision: str | Sequence[str] | None = "8d2f6a4c9e17"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("evacuation_orders", sa.Column("mission_id", sa.Integer(), nullable=True))
    op.create_index(
        op.f("ix_evacuation_orders_mission_id"), "evacuation_orders", ["mission_id"], unique=False
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_evacuation_orders_mission_id"), table_name="evacuation_orders")
    op.drop_column("evacuation_orders", "mission_id")
