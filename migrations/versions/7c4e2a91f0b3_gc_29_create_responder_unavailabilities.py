"""GC-29 create responder_unavailabilities table

Revision ID: 7c4e2a91f0b3
Revises: 014b8e0fcdd1, 489dbd6e6982
Create Date: 2026-12-08 10:00:00.000000
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "7c4e2a91f0b3"
down_revision: str | Sequence[str] | None = ("014b8e0fcdd1", "489dbd6e6982")
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "responder_unavailabilities",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("responder_id", sa.Integer(), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "reason",
            sa.Enum(
                "LICENCIA_MEDICA",
                "DESCANSO",
                "EMERGENCIA_PERSONAL",
                name="unavailabilityreason",
                native_enum=False,
                length=30,
            ),
            nullable=False,
        ),
        sa.Column("notes", sa.String(length=255), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint("starts_at < ends_at", name="ck_unavailability_start_before_end"),
        sa.ForeignKeyConstraint(["responder_id"], ["responders.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_unavailability_responder_period",
        "responder_unavailabilities",
        ["responder_id", "starts_at", "ends_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_unavailability_responder_period", table_name="responder_unavailabilities")
    op.drop_table("responder_unavailabilities")
