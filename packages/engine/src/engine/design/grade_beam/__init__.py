"""Vigas de fundación / de amarre NSR-10 (C.15.13, C.21.12.3; C.10, C.11, C.12).

Incluye la viga de enlace (strap) de zapatas medianeras y el asentamiento diferencial.
Ver docs/engineering/methodology/06_cimentaciones.md (§3.2, §3.2.1) y designer.py.
"""

from ..registry import available, register
from ..types import ElementType
from .demand import StationForce, station_forces, strap_reaction, strap_summary
from .designer import VERSION, GradeBeamModule
from .inputs import (
    DifferentialSettlement,
    GradeBeamDesign,
    GradeBeamGeometry,
    GradeBeamInput,
    GradeBeamReinforcement,
    Stirrups,
    StrapAction,
    StrapLoad,
    StrapReaction,
    TieForce,
)
from .levels import GradeBeamRules, rules_for

MODULE = GradeBeamModule()
if ElementType.GRADE_BEAM not in available():
    register(MODULE)

__all__ = [
    "MODULE",
    "VERSION",
    "DifferentialSettlement",
    "GradeBeamDesign",
    "GradeBeamGeometry",
    "GradeBeamInput",
    "GradeBeamModule",
    "GradeBeamReinforcement",
    "GradeBeamRules",
    "StationForce",
    "Stirrups",
    "StrapAction",
    "StrapLoad",
    "StrapReaction",
    "TieForce",
    "rules_for",
    "station_forces",
    "strap_reaction",
    "strap_summary",
]
