"""Add operation schedules, assignment states, and operation logs.

Revision ID: 70a1b2c3d4e5
Revises: f159c164da85
Create Date: 2026-12-08 00:45:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "70a1b2c3d4e5"
down_revision: str | Sequence[str] | None = "f159c164da85"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("missions", sa.Column("planned_start_at", sa.DateTime(timezone=True)))
    op.add_column("missions", sa.Column("planned_end_at", sa.DateTime(timezone=True)))

    assignment_status = sa.Enum(
        "RESERVED",
        "CONFIRMED",
        "RELEASED",
        name="assignmentstatus",
        native_enum=False,
        length=20,
    )
    op.add_column(
        "mission_resource_assignments",
        sa.Column(
            "status",
            assignment_status,
            nullable=False,
            server_default=sa.text("'RESERVED'"),
        ),
    )
    op.alter_column(
        "mission_resource_assignments",
        "status",
        existing_type=assignment_status,
        server_default=None,
    )
    op.add_column(
        "mission_resource_assignments",
        sa.Column("external_ref", sa.String(length=100), nullable=True),
    )

    op.add_column(
        "mission_personnel_assignments",
        sa.Column(
            "status",
            sa.Enum(
                "RESERVED",
                "CONFIRMED",
                "RELEASED",
                name="assignmentstatus",
                native_enum=False,
                length=20,
            ),
            nullable=False,
            server_default=sa.text("'RESERVED'"),
        ),
    )
    op.alter_column(
        "mission_personnel_assignments",
        "status",
        existing_type=assignment_status,
        server_default=None,
    )
    op.add_column(
        "mission_personnel_assignments",
        sa.Column("external_ref", sa.String(length=100), nullable=True),
    )

    op.create_table(
        "operation_logs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("operation_id", sa.Integer(), nullable=False),
        sa.Column("mission_id", sa.Integer(), nullable=True),
        sa.Column("event_type", sa.String(length=50), nullable=False),
        sa.Column("actor", sa.String(length=100), nullable=False),
        sa.Column("previous_status", sa.String(length=20), nullable=True),
        sa.Column("new_status", sa.String(length=20), nullable=True),
        sa.Column("reason", sa.String(length=500), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["mission_id"], ["missions.id"]),
        sa.ForeignKeyConstraint(["operation_id"], ["operations.id"]),
        sa.PrimaryKeyConstraint("id"),
    )


def downgrade() -> None:
    op.drop_table("operation_logs")

    op.drop_column("mission_personnel_assignments", "external_ref")
    op.drop_column("mission_personnel_assignments", "status")
    op.drop_column("mission_resource_assignments", "external_ref")
    op.drop_column("mission_resource_assignments", "status")

    op.drop_column("missions", "planned_end_at")
    op.drop_column("missions", "planned_start_at")
