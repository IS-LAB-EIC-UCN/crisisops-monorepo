"""Merge develop and maintenance migration heads.

Revision ID: d4a9c1e7b6f2
Revises: c889f3412464, e3a7c5b91d20
Create Date: 2026-12-09
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "d4a9c1e7b6f2"
down_revision: Union[str, Sequence[str], None] = ("c889f3412464", "e3a7c5b91d20")
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
