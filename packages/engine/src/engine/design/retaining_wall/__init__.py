"""Muros de contención en voladizo NSR-10 (H.6 estabilidad; B.2.4.2; C.10, C.11, C.12, C.14.3, C.7.12).

Ver docs/engineering/methodology/06_cimentaciones.md (§3.3, §3.3.10) y designer.py.
"""

from ..registry import available, register
from ..types import ElementType
from .analysis import WallModel, stability_case, ultimate_combos, ultimate_state
from .designer import VERSION, RetainingWallModule
from .inputs import (
    Backfill,
    BarSpacing,
    ElementDemand,
    Foundation,
    RetainingWallDesign,
    RetainingWallGeometry,
    RetainingWallInput,
    RetainingWallReinforcement,
    Seismic,
    StabilityCase,
    StabilityLimits,
    Surcharge,
    Theory,
    WallConstraints,
    Water,
)
from .levels import WallRules, rules_for
from .pressure import ka_coulomb, ka_rankine, kae_mononobe_okabe, kp_rankine

MODULE = RetainingWallModule()
if ElementType.RETAINING_WALL not in available():
    register(MODULE)

__all__ = [
    "MODULE",
    "VERSION",
    "Backfill",
    "BarSpacing",
    "ElementDemand",
    "Foundation",
    "RetainingWallDesign",
    "RetainingWallGeometry",
    "RetainingWallInput",
    "RetainingWallModule",
    "RetainingWallReinforcement",
    "Seismic",
    "StabilityCase",
    "StabilityLimits",
    "Surcharge",
    "Theory",
    "WallConstraints",
    "WallModel",
    "WallRules",
    "Water",
    "ka_coulomb",
    "ka_rankine",
    "kae_mononobe_okabe",
    "kp_rankine",
    "rules_for",
    "stability_case",
    "ultimate_combos",
    "ultimate_state",
]
