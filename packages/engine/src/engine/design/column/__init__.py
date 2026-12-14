"""Módulo de diseño de columnas NSR-10 (`engine.design.column`).

Metodología: docs/engineering/methodology/02_columnas.md. Contrato:
docs/engineering/design-module-contract.md. Se registra en `engine.design.registry` al importarse.
"""

from ..registry import register
from .designer import MODULE_VERSION, ColumnModule
from .inputs import (
    ColumnGeometry,
    ColumnInput,
    ColumnReinforcement,
    JointBeamMoments,
    LongitudinalBars,
    Shape,
    SlendernessInput,
    SpliceDetail,
    TransverseBars,
    TransverseType,
)

MODULE = register(ColumnModule())

__all__ = [
    "MODULE",
    "MODULE_VERSION",
    "ColumnGeometry",
    "ColumnInput",
    "ColumnModule",
    "ColumnReinforcement",
    "JointBeamMoments",
    "LongitudinalBars",
    "Shape",
    "SlendernessInput",
    "SpliceDetail",
    "TransverseBars",
    "TransverseType",
]
