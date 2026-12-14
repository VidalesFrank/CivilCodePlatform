"""add projects.design_settings y element_designs.settings_snapshot (datos base del proyecto)

Revision ID: d4a1c7e93b25
Revises: b8d2e6f41a90
Create Date: 2026-12-14 16:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = 'd4a1c7e93b25'
down_revision: Union[str, None] = 'b8d2e6f41a90'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    jsonb = postgresql.JSONB(astext_type=sa.Text())
    op.add_column(
        'projects',
        sa.Column('design_settings', jsonb, nullable=False, server_default=sa.text("'{}'::jsonb")),
    )
    op.add_column('element_designs', sa.Column('settings_snapshot', jsonb, nullable=True))


def downgrade() -> None:
    op.drop_column('element_designs', 'settings_snapshot')
    op.drop_column('projects', 'design_settings')
