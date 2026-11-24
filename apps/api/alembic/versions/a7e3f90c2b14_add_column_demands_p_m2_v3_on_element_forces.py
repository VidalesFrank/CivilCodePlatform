"""add column demands p/m2/v3 on element_forces

Revision ID: a7e3f90c2b14
Revises: 3ffd24ac5ef8
Create Date: 2026-11-23 08:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'a7e3f90c2b14'
down_revision: Union[str, None] = '3ffd24ac5ef8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'element_forces',
        sa.Column('p_kn', sa.Float(), nullable=False, server_default='0.0'),
    )
    op.add_column(
        'element_forces',
        sa.Column('m2_knm', sa.Float(), nullable=False, server_default='0.0'),
    )
    op.add_column(
        'element_forces',
        sa.Column('v3_kn', sa.Float(), nullable=False, server_default='0.0'),
    )
    # Quitamos los defaults del servidor una vez agregadas las columnas; la
    # app ya pone 0.0 desde el modelo.
    op.alter_column('element_forces', 'p_kn', server_default=None)
    op.alter_column('element_forces', 'm2_knm', server_default=None)
    op.alter_column('element_forces', 'v3_kn', server_default=None)


def downgrade() -> None:
    op.drop_column('element_forces', 'v3_kn')
    op.drop_column('element_forces', 'm2_knm')
    op.drop_column('element_forces', 'p_kn')
