"""GC-30 create mobilization_notifications table

Revision ID: e3a7c5b91d20
Revises: a89d13c4e7b0
Create Date: 2026-12-09 12:00:00.000000
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e3a7c5b91d20"
down_revision: str | Sequence[str] | None = "a89d13c4e7b0"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "mobilization_notifications",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("mission_id", sa.Integer(), nullable=False),
        sa.Column("responder_id", sa.Integer(), nullable=False),
        sa.Column("response_token", sa.String(length=64), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "PENDING",
                "CONFIRMED",
                "REJECTED",
                name="ck_mobilization_status",
                native_enum=False,
                create_constraint=True,
                length=10,
            ),
            server_default="PENDING",
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("responded_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "(status = 'PENDING' AND responded_at IS NULL) OR "
            "(status IN ('CONFIRMED', 'REJECTED') AND responded_at IS NOT NULL)",
            name="ck_mobilization_response_date",
        ),
        sa.ForeignKeyConstraint(["responder_id"], ["responders.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("response_token"),
    )
    op.create_index(
        "ix_mobilization_notifications_mission_id",
        "mobilization_notifications",
        ["mission_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_mobilization_notifications_mission_id", table_name="mobilization_notifications"
    )
    op.drop_table("mobilization_notifications")
