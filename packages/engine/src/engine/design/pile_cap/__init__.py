"""Módulo de diseño de grupos de pilotes con dado NSR-10 (`engine.design.pile_cap`).

Metodología: docs/engineering/methodology/04_pilas_pilotes.md (matriz por nivel en §12).
Contrato: docs/engineering/design-module-contract.md. Se registra al importarse.
La sección estructural de los pilotes se verifica con `engine.design.pier`.
"""

from ..registry import register
from .designer import MODULE_VERSION, PileCapModule
from .group import distribute, group_props
from .inputs import BarLayer, CapGeometry, CapReinforcement, PileCapDesign, PileCapInput, PileSlot, PileType

MODULE = register(PileCapModule())

__all__ = [
    "MODULE",
    "MODULE_VERSION",
    "BarLayer",
    "CapGeometry",
    "CapReinforcement",
    "PileCapDesign",
    "PileCapInput",
    "PileCapModule",
    "PileSlot",
    "PileType",
    "distribute",
    "group_props",
]
