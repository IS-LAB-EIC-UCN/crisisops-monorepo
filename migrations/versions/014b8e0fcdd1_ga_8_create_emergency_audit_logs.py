
"""GA-8 create emergency audit logs

Revision ID: 014b8e0fcdd1
Revises: f159c164da85
Create Date: 2026-12-09 07:16:52.409364
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "014b8e0fcdd1"
down_revision: str | Sequence[str] | None = "f159c164da85"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "emergency_audit_logs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("emergency_id", sa.Integer(), nullable=False),
        sa.Column(
            "action",
            sa.Enum(
                "CREATED",
                "UPDATED",
                "VALIDATED",
                "REJECTED",
                name="auditaction",
                native_enum=False,
                length=30,
            ),
            nullable=False,
        ),
        sa.Column("actor", sa.String(length=120), nullable=False),
        sa.Column(
            "actor_role",
            sa.Enum(
                "OPERATOR",
                "COORDINATOR",
                "SUPERVISOR",
                name="role",
                native_enum=False,
                length=20,
            ),
            nullable=False,
        ),
        sa.Column(
            "occurred_at",
            sa.DateTime(timezone=True),
            nullable=False,
        ),
        sa.Column(
            "previous_status",
            sa.Enum(
                "REPORTED",
                "VALIDATED",
                "REJECTED",
                "ACTIVE",
                "CONTROLLED",
                "CLOSED",
                "CANCELLED",
                name="emergencystatus",
                native_enum=False,
                length=20,
            ),
            nullable=True,
        ),
        sa.Column(
            "new_status",
            sa.Enum(
                "REPORTED",
                "VALIDATED",
                "REJECTED",
                "ACTIVE",
                "CONTROLLED",
                "CLOSED",
                "CANCELLED",
                name="emergencystatus",
                native_enum=False,
                length=20,
            ),
            nullable=True,
        ),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("changes", sa.JSON(), nullable=True),
        sa.ForeignKeyConstraint(
            ["emergency_id"],
            ["emergencies.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_index(
        op.f("ix_emergency_audit_logs_emergency_id"),
        "emergency_audit_logs",
        ["emergency_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_emergency_audit_logs_emergency_id"),
        table_name="emergency_audit_logs",
    )
    op.drop_table("emergency_audit_logs")
