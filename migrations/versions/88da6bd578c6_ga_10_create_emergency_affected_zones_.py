"""GA-10 create emergency affected zones table

Revision ID: 88da6bd578c6
Revises: e3a7c5b91d20
Create Date: 2026-12-09 22:29:16.247014
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "88da6bd578c6"
down_revision: str | Sequence[str] | None = "e3a7c5b91d20"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "emergency_affected_zones",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("emergency_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("description", sa.String(length=250), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["emergency_id"], ["emergencies.id"]),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_index(
        op.f("ix_emergency_affected_zones_emergency_id"),
        "emergency_affected_zones",
        ["emergency_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_emergency_affected_zones_emergency_id"),
        table_name="emergency_affected_zones",
    )

    op.drop_table("emergency_affected_zones")