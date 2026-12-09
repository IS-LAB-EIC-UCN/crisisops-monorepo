"""GB-105 add unique constraint on vehiculos patente

Revision ID: 489dbd6e6982
Revises: f159c164da85
Create Date: 2026-12-08 14:36:35.865538
"""
from typing import Sequence, Union

from alembic import op


revision: str = '489dbd6e6982'
down_revision: Union[str, Sequence[str], None] = 'f159c164da85'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Dos vehículos no pueden compartir patente (HU-08). La API ya la guarda
    # normalizada (mayúsculas, sin guiones ni espacios), así que basta con
    # comparar el valor tal cual.
    op.create_unique_constraint('uq_vehiculos_patente', 'vehiculos', ['patente'])


def downgrade() -> None:
    op.drop_constraint('uq_vehiculos_patente', 'vehiculos', type_='unique')
