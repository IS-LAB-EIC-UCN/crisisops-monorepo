"""create evacuee and family group tables

Revision ID: 8d2f6a4c9e17
Revises: 3b8e5d7a1c42
Create Date: 2026-12-09 17:30:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "8d2f6a4c9e17"
down_revision: str | Sequence[str] | None = "3b8e5d7a1c42"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "family_groups",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("family_group_code", sa.String(length=50), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("family_group_code"),
    )
    op.create_index(op.f("ix_family_groups_id"), "family_groups", ["id"], unique=False)

    op.create_table(
        "evacuee_records",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("evacuee_code", sa.String(length=50), nullable=False),
        sa.Column("family_group_id", sa.Integer(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["family_group_id"], ["family_groups.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_evacuee_records_id"), "evacuee_records", ["id"], unique=False)
    op.create_index(
        op.f("ix_evacuee_records_evacuee_code"), "evacuee_records", ["evacuee_code"], unique=True
    )

    op.execute(
        "INSERT INTO evacuee_records (evacuee_code) "
        "SELECT DISTINCT evacuee_code FROM shelter_admissions"
    )

    op.create_index(
        op.f("ix_shelter_admissions_evacuee_code"),
        "shelter_admissions",
        ["evacuee_code"],
        unique=False,
    )
    op.create_foreign_key(
        "shelter_admissions_evacuee_code_fkey",
        "shelter_admissions",
        "evacuee_records",
        ["evacuee_code"],
        ["evacuee_code"],
    )


def downgrade() -> None:
    op.drop_constraint(
        "shelter_admissions_evacuee_code_fkey", "shelter_admissions", type_="foreignkey"
    )
    op.drop_index(op.f("ix_shelter_admissions_evacuee_code"), table_name="shelter_admissions")
    op.drop_index(op.f("ix_evacuee_records_evacuee_code"), table_name="evacuee_records")
    op.drop_index(op.f("ix_evacuee_records_id"), table_name="evacuee_records")
    op.drop_table("evacuee_records")
    op.drop_index(op.f("ix_family_groups_id"), table_name="family_groups")
    op.drop_table("family_groups")
