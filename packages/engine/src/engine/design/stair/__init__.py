"""Escaleras NSR-10 (losa inclinada con descansos): B.2.4, C.7.12, C.9.5, C.10, C.11, C.21.13.

Ver docs/engineering/methodology/05_nervios_losas_escaleras.md (§3.3, §9.3).
Al importarse registra `STAIR_MODULE` en `engine.design.registry`.
"""

from ..registry import available, register
from ..types import ElementType
from .designer import STAIR_MODULE, VERSION, StairModule
from .inputs import StairDesign, StairGeometry, StairInput, StairLoads, StairReinforcement
from ..slab.strips import BarSpacing

if ElementType.STAIR not in available():
    register(STAIR_MODULE)

__all__ = [
    "STAIR_MODULE",
    "VERSION",
    "BarSpacing",
    "StairDesign",
    "StairGeometry",
    "StairInput",
    "StairLoads",
    "StairModule",
    "StairReinforcement",
]
