"""add revision tags to element_designs (confianza, fuente, plano_ref)

Revision ID: f1a2b3c4d5e6
Revises: e7b3f2a91c04
Create Date: 2026-12-15 20:30:00.000000

Campos de trazabilidad para el flujo de REVISIÓN estructural (mode="check"):
- confianza: qué tan confiable es el refuerzo capturado del plano ("baja"|"normal"|"alta").
  Replica el score de ARCO (import JSON v1.0 con <OptionalField>Confianza).
- fuente: de dónde viene el refuerzo ("manual"|"import"|"plano"). "manual" por defecto;
  "import" para plantilla CSV/JSON; "plano" para el futuro flujo de extracción desde PDF/IMG.
- plano_ref: nombre o referencia del plano de origen (texto libre, trazabilidad; opcional).

Los tres son NULLable: el flujo de diseño (mode="design") no los usa.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'f1a2b3c4d5e6'
down_revision: Union[str, None] = 'e7b3f2a91c04'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('element_designs', sa.Column('confianza', sa.String(16), nullable=True))
    op.add_column('element_designs', sa.Column('fuente', sa.String(16), nullable=True))
    op.add_column('element_designs', sa.Column('plano_ref', sa.String(128), nullable=True))


def downgrade() -> None:
    op.drop_column('element_designs', 'plano_ref')
    op.drop_column('element_designs', 'fuente')
    op.drop_column('element_designs', 'confianza')
