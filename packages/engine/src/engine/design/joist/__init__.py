"""Nervios y losas nervadas NSR-10 (una y dos direcciones; DES / DMO / DMI).

Ver docs/engineering/methodology/05_nervios_losas_escaleras.md y designer.py.
Al importarse registra `JOIST_MODULE` en `engine.design.registry`.
"""

from ..registry import available, register
from ..types import ElementType
from .designer import JOIST_MODULE, VERSION, JoistModule, panel_self_weight
from .inputs import (
    JoistGeometry,
    JoistInput,
    JoistReinforcement,
    RibBars,
    RibbedPanelInput,
    RibbedPanelReinforcement,
    RibSection,
    Stirrups,
    ToppingLoads,
)

if ElementType.JOIST not in available():
    register(JOIST_MODULE)

__all__ = [
    "JOIST_MODULE",
    "VERSION",
    "JoistGeometry",
    "JoistInput",
    "JoistModule",
    "JoistReinforcement",
    "RibBars",
    "RibSection",
    "RibbedPanelInput",
    "RibbedPanelReinforcement",
    "Stirrups",
    "ToppingLoads",
    "panel_self_weight",
]
