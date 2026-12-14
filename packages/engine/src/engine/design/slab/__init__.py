"""Losas macizas en una y dos direcciones NSR-10 (C.7.12, C.8.3.3, C.9.5, C.10, C.11, C.13, C.21).

Ver docs/engineering/methodology/05_nervios_losas_escaleras.md (§12) y designer.py.
Los módulos `serviceability`, `strips`, `twoway` y `coefficients` los reutilizan `joist` y
`stair` (propuestos para `engine.design.common`).
"""

from ..registry import available, register
from ..types import ElementType
from .designer import SLAB_MODULE, VERSION, SlabModule
from .inputs import (
    FlatSlabColumn,
    OneWayReinforcement,
    OneWaySlabInput,
    SlabDesign,
    SlabLoads,
    StripBars,
    TwoWayReinforcement,
    TwoWaySlabInput,
)
from .strips import BarSpacing
from .twoway import PanelGeometry

if ElementType.SLAB not in available():
    register(SLAB_MODULE)

__all__ = [
    "SLAB_MODULE",
    "VERSION",
    "BarSpacing",
    "FlatSlabColumn",
    "OneWayReinforcement",
    "OneWaySlabInput",
    "PanelGeometry",
    "SlabDesign",
    "SlabLoads",
    "SlabModule",
    "StripBars",
    "TwoWayReinforcement",
    "TwoWaySlabInput",
]
