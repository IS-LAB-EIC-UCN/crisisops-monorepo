"""create evacuation module tables

Revision ID: f159c164da85
Revises: bc10ef008022, d233560baa9d
Create Date: 2026-12-08 20:04:38.476953
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f159c164da85"
down_revision: str | Sequence[str] | None = ("bc10ef008022", "d233560baa9d")
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "evacuation_orders",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("emergency_id", sa.String(length=50), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("people_in_motion", sa.Integer(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_evacuation_orders_emergency_id"),
        "evacuation_orders",
        ["emergency_id"],
        unique=False,
    )
    op.create_index(op.f("ix_evacuation_orders_id"), "evacuation_orders", ["id"], unique=False)
    op.create_table(
        "shelters",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("location", sa.String(length=150), nullable=False),
        sa.Column("capacity", sa.Integer(), nullable=False),
        sa.Column("current_occupancy", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_shelters_id"), "shelters", ["id"], unique=False)
    op.create_table(
        "people_movement",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("emergency_id", sa.Integer(), nullable=True),
        sa.Column("shelter_id", sa.Integer(), nullable=True),
        sa.Column("people_count", sa.Integer(), nullable=False),
        sa.Column("location", sa.String(length=150), nullable=False),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["shelter_id"],
            ["shelters.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_people_movement_id"), "people_movement", ["id"], unique=False)
    op.create_table(
        "shelter_admissions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("shelter_id", sa.Integer(), nullable=False),
        sa.Column("evacuee_code", sa.String(length=50), nullable=False),
        sa.Column("people_count", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column(
            "admitted_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("departed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("people_count > 0", name="ck_shelter_admissions_people_count_positive"),
        sa.ForeignKeyConstraint(
            ["shelter_id"],
            ["shelters.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_shelter_admissions_id"), "shelter_admissions", ["id"], unique=False)
    op.create_index(
        op.f("ix_shelter_admissions_shelter_id"), "shelter_admissions", ["shelter_id"], unique=False
    )
    op.create_table(
        "evacuation_zones",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("evacuation_order_id", sa.Integer(), nullable=False),
        sa.Column("zone_name", sa.String(length=100), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["evacuation_order_id"], ["evacuation_orders.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "evacuation_order_id", "zone_name", name="uq_evacuation_zones_order_zone"
        ),
    )
    op.create_index(
        op.f("ix_evacuation_zones_evacuation_order_id"),
        "evacuation_zones",
        ["evacuation_order_id"],
        unique=False,
    )
    op.create_index(op.f("ix_evacuation_zones_id"), "evacuation_zones", ["id"], unique=False)
    op.create_table(
        "notification_attempts",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("evacuation_order_id", sa.Integer(), nullable=False),
        sa.Column("message", sa.String(length=500), nullable=False),
        sa.Column("channel", sa.String(length=30), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["evacuation_order_id"],
            ["evacuation_orders.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_notification_attempts_evacuation_order_id"),
        "notification_attempts",
        ["evacuation_order_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_notification_attempts_id"), "notification_attempts", ["id"], unique=False
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_notification_attempts_id"), table_name="notification_attempts")
    op.drop_index(
        op.f("ix_notification_attempts_evacuation_order_id"), table_name="notification_attempts"
    )
    op.drop_table("notification_attempts")
    op.drop_index(op.f("ix_evacuation_zones_id"), table_name="evacuation_zones")
    op.drop_index(op.f("ix_evacuation_zones_evacuation_order_id"), table_name="evacuation_zones")
    op.drop_table("evacuation_zones")
    op.drop_index(op.f("ix_shelter_admissions_shelter_id"), table_name="shelter_admissions")
    op.drop_index(op.f("ix_shelter_admissions_id"), table_name="shelter_admissions")
    op.drop_table("shelter_admissions")
    op.drop_index(op.f("ix_people_movement_id"), table_name="people_movement")
    op.drop_table("people_movement")
    op.drop_index(op.f("ix_shelters_id"), table_name="shelters")
    op.drop_table("shelters")
    op.drop_index(op.f("ix_evacuation_orders_id"), table_name="evacuation_orders")
    op.drop_index(op.f("ix_evacuation_orders_emergency_id"), table_name="evacuation_orders")
    op.drop_table("evacuation_orders")
