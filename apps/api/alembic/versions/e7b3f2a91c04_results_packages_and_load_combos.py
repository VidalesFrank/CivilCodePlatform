"""paquetes de resultados ETABS (pier_forces, joint_reactions) y clasificación de combinaciones

Revision ID: e7b3f2a91c04
Revises: d4a1c7e93b25
Create Date: 2026-12-14 18:00:00.000000

- result_packages: un .xlsx de ETABS con una o varias tablas de resultados por revisión.
- pier_forces / joint_reactions: tablas «Pier Forces» y «Joint Reactions» (convención ETABS).
- combinations: classification (automática) + override (del ingeniero); nombres hasta 128.
- load_patterns.etabs_type; load_patterns/load_cases.name hasta 128.
- nodes.label: etiqueta de punto ETABS (Object Label) para enlazar Joint Reactions.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = 'e7b3f2a91c04'
down_revision: Union[str, None] = 'd4a1c7e93b25'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _base_cols() -> list[sa.Column]:
    return [
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    ]


def upgrade() -> None:
    jsonb = postgresql.JSONB(astext_type=sa.Text())
    op.create_table(
        'result_packages',
        sa.Column('building_revision_id', sa.Uuid(), nullable=False),
        sa.Column('uploaded_by_user_id', sa.Uuid(), nullable=True),
        sa.Column('filename', sa.String(length=255), nullable=False),
        sa.Column('file_key', sa.String(length=512), nullable=False),
        sa.Column('status', sa.String(length=32), nullable=False),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column('tables', jsonb, nullable=False, server_default=sa.text("'{}'::jsonb")),
        *_base_cols(),
        sa.ForeignKeyConstraint(['building_revision_id'], ['building_revisions.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['uploaded_by_user_id'], ['users.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_result_packages_building_revision_id'), 'result_packages', ['building_revision_id'])

    op.create_table(
        'pier_forces',
        sa.Column('building_revision_id', sa.Uuid(), nullable=False),
        sa.Column('package_id', sa.Uuid(), nullable=True),
        sa.Column('story', sa.String(length=64), nullable=False),
        sa.Column('pier', sa.String(length=64), nullable=False),
        sa.Column('output_case', sa.String(length=128), nullable=False),
        sa.Column('case_type', sa.String(length=32), nullable=False),
        sa.Column('step_type', sa.String(length=16), nullable=False),
        sa.Column('location', sa.String(length=16), nullable=False),
        *[sa.Column(c, sa.Float(), nullable=False) for c in ('p_kn', 'v2_kn', 'v3_kn', 't_knm', 'm2_knm', 'm3_knm')],
        *_base_cols(),
        sa.ForeignKeyConstraint(['building_revision_id'], ['building_revisions.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['package_id'], ['result_packages.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_pier_forces_building_revision_id'), 'pier_forces', ['building_revision_id'])
    op.create_index('ix_pier_forces_rev_pier', 'pier_forces', ['building_revision_id', 'pier'])

    op.create_table(
        'joint_reactions',
        sa.Column('building_revision_id', sa.Uuid(), nullable=False),
        sa.Column('package_id', sa.Uuid(), nullable=True),
        sa.Column('node_id', sa.Uuid(), nullable=True),
        sa.Column('story', sa.String(length=64), nullable=False),
        sa.Column('joint_label', sa.String(length=64), nullable=False),
        sa.Column('unique_name', sa.String(length=64), nullable=False),
        sa.Column('output_case', sa.String(length=128), nullable=False),
        sa.Column('case_type', sa.String(length=32), nullable=False),
        sa.Column('step_type', sa.String(length=16), nullable=False),
        *[sa.Column(c, sa.Float(), nullable=False) for c in ('fx_kn', 'fy_kn', 'fz_kn', 'mx_knm', 'my_knm', 'mz_knm')],
        *_base_cols(),
        sa.ForeignKeyConstraint(['building_revision_id'], ['building_revisions.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['package_id'], ['result_packages.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['node_id'], ['nodes.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_joint_reactions_building_revision_id'), 'joint_reactions', ['building_revision_id'])
    op.create_index(op.f('ix_joint_reactions_node_id'), 'joint_reactions', ['node_id'])
    op.create_index('ix_joint_reactions_rev_joint', 'joint_reactions', ['building_revision_id', 'story', 'joint_label'])

    op.add_column('combinations', sa.Column('classification', jsonb, nullable=False,
                                            server_default=sa.text("'{}'::jsonb")))
    op.add_column('combinations', sa.Column('override', jsonb, nullable=True))
    op.add_column('load_patterns', sa.Column('etabs_type', sa.String(length=32), nullable=True))
    for table in ('combinations', 'load_patterns', 'load_cases'):
        op.alter_column(table, 'name', type_=sa.String(length=128), existing_type=sa.String(length=64),
                        existing_nullable=False)
    op.add_column('nodes', sa.Column('label', sa.String(length=64), nullable=True))


def downgrade() -> None:
    op.drop_column('nodes', 'label')
    for table in ('combinations', 'load_patterns', 'load_cases'):
        op.alter_column(table, 'name', type_=sa.String(length=64), existing_type=sa.String(length=128),
                        existing_nullable=False)
    op.drop_column('load_patterns', 'etabs_type')
    op.drop_column('combinations', 'override')
    op.drop_column('combinations', 'classification')
    op.drop_index('ix_joint_reactions_rev_joint', table_name='joint_reactions')
    op.drop_index(op.f('ix_joint_reactions_node_id'), table_name='joint_reactions')
    op.drop_index(op.f('ix_joint_reactions_building_revision_id'), table_name='joint_reactions')
    op.drop_table('joint_reactions')
    op.drop_index('ix_pier_forces_rev_pier', table_name='pier_forces')
    op.drop_index(op.f('ix_pier_forces_building_revision_id'), table_name='pier_forces')
    op.drop_table('pier_forces')
    op.drop_index(op.f('ix_result_packages_building_revision_id'), table_name='result_packages')
    op.drop_table('result_packages')
