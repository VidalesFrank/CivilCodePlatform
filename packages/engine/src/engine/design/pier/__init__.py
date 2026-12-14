"""Módulo de diseño de pilas preexcavadas NSR-10 (`engine.design.pier`).

Metodología: docs/engineering/methodology/04_pilas_pilotes.md (matriz por nivel en §12).
Contrato: docs/engineering/design-module-contract.md. Se registra al importarse.
`engine.design.pile_cap` reutiliza flexure/shear/detailing para la sección de los pilotes.
"""

from ..registry import register
from .designer import MODULE_VERSION, PierModule
from .inputs import GeotechParams, PierGeometry, PierInput, PierReinforcement, TransverseKind

MODULE = register(PierModule())

__all__ = [
    "MODULE",
    "MODULE_VERSION",
    "GeotechParams",
    "PierGeometry",
    "PierInput",
    "PierModule",
    "PierReinforcement",
    "TransverseKind",
]
