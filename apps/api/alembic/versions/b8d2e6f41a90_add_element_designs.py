"""add element_designs (Fase 3: diseño genérico vía engine.design)

Revision ID: b8d2e6f41a90
Revises: a7e3f90c2b14
Create Date: 2026-12-14 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = 'b8d2e6f41a90'
down_revision: Union[str, None] = 'a7e3f90c2b14'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    jsonb = postgresql.JSONB(astext_type=sa.Text())
    op.create_table(
        'element_designs',
        sa.Column('project_id', sa.Uuid(), nullable=False),
        sa.Column('building_revision_id', sa.Uuid(), nullable=True),
        sa.Column('created_by_user_id', sa.Uuid(), nullable=False),
        sa.Column('batch_id', sa.Uuid(), nullable=False),
        sa.Column('element_type', sa.String(length=32), nullable=False),
        sa.Column('label', sa.String(length=128), nullable=False),
        sa.Column('mode', sa.String(length=16), nullable=False),
        sa.Column('dissipation', sa.String(length=8), nullable=False),
        sa.Column('scope', jsonb, nullable=False),
        sa.Column('element_ids', jsonb, nullable=False),
        sa.Column('group_key', sa.String(length=128), nullable=True),
        sa.Column('options', jsonb, nullable=False),
        sa.Column('params', jsonb, nullable=False),
        sa.Column('manual_input', jsonb, nullable=True),
        sa.Column('manual_demands', jsonb, nullable=True),
        sa.Column('provided_reinforcement', jsonb, nullable=True),
        sa.Column('input', jsonb, nullable=True),
        sa.Column('demands', jsonb, nullable=True),
        sa.Column('status', sa.String(length=32), nullable=False),
        sa.Column('result', jsonb, nullable=True),
        sa.Column('error', sa.Text(), nullable=True),
        sa.Column('adapter_notes', jsonb, nullable=False),
        sa.Column('module_name', sa.String(length=128), nullable=True),
        sa.Column('module_version', sa.String(length=32), nullable=True),
        sa.Column('module_code', sa.String(length=32), nullable=True),
        sa.Column('task_id', sa.String(length=64), nullable=True),
        sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['building_revision_id'], ['building_revisions.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['created_by_user_id'], ['users.id'], ondelete='RESTRICT'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_element_designs_project_id'), 'element_designs', ['project_id'], unique=False)
    op.create_index(op.f('ix_element_designs_building_revision_id'), 'element_designs', ['building_revision_id'], unique=False)
    op.create_index(op.f('ix_element_designs_batch_id'), 'element_designs', ['batch_id'], unique=False)
    op.create_index(op.f('ix_element_designs_element_type'), 'element_designs', ['element_type'], unique=False)
    op.create_index(op.f('ix_element_designs_status'), 'element_designs', ['status'], unique=False)
    op.create_index('ix_element_designs_project_type', 'element_designs', ['project_id', 'element_type'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_element_designs_project_type', table_name='element_designs')
    op.drop_index(op.f('ix_element_designs_status'), table_name='element_designs')
    op.drop_index(op.f('ix_element_designs_element_type'), table_name='element_designs')
    op.drop_index(op.f('ix_element_designs_batch_id'), table_name='element_designs')
    op.drop_index(op.f('ix_element_designs_building_revision_id'), table_name='element_designs')
    op.drop_index(op.f('ix_element_designs_project_id'), table_name='element_designs')
    op.drop_table('element_designs')
