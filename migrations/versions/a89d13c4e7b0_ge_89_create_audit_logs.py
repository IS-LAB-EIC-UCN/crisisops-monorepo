"""GE-89 create audit logs table

Revision ID: a89d13c4e7b0
Revises: 5c1e9b7d2a64
Create Date: 2026-12-09 19:57:47.685030
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a89d13c4e7b0"
down_revision: str | Sequence[str] | None = "5c1e9b7d2a64"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "audit_logs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("entity_type", sa.String(length=50), nullable=False),
        sa.Column("entity_id", sa.String(length=100), nullable=False),
        sa.Column("event_type", sa.String(length=50), nullable=False),
        sa.Column("actor", sa.String(length=120), nullable=False),
        sa.Column("previous_value", sa.JSON(), nullable=True),
        sa.Column("new_value", sa.JSON(), nullable=True),
        sa.Column(
            "occurred_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_audit_logs_entity_history",
        "audit_logs",
        ["entity_type", "entity_id", "occurred_at", "id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_audit_logs_entity_history", table_name="audit_logs")
    op.drop_table("audit_logs")
