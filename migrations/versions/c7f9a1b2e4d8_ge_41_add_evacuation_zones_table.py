"""GE-41 add evacuation_zones table

Revision ID: c7f9a1b2e4d8
Revises: bc10ef008022, d233560baa9d
Create Date: 2026-12-08 19:30:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'c7f9a1b2e4d8'
down_revision: Union[str, Sequence[str], None] = ('bc10ef008022', 'd233560baa9d')
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'evacuation_zones',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('evacuation_order_id', sa.Integer(), nullable=False),
        sa.Column('zone_name', sa.String(length=100), nullable=False),
        sa.Column(
            'created_at',
            sa.DateTime(timezone=True),
            server_default=sa.text('now()'),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ['evacuation_order_id'],
            ['evacuation_orders.id'],
            ondelete='CASCADE',
        ),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint(
            'evacuation_order_id',
            'zone_name',
            name='uq_evacuation_zones_order_zone',
        ),
    )
    op.create_index(
        op.f('ix_evacuation_zones_evacuation_order_id'),
        'evacuation_zones',
        ['evacuation_order_id'],
        unique=False,
    )
    op.create_index(
        op.f('ix_evacuation_zones_id'),
        'evacuation_zones',
        ['id'],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f('ix_evacuation_zones_id'), table_name='evacuation_zones')
    op.drop_index(op.f('ix_evacuation_zones_evacuation_order_id'), table_name='evacuation_zones')
    op.drop_table('evacuation_zones')
