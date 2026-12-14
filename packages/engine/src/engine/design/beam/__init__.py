"""Módulo de diseño de vigas de pórtico NSR-10 (DES / DMO / DMI).

Ver docs/engineering/methodology/01_vigas.md y docs/engineering/design-module-contract.md.
Al importarse registra `BEAM_MODULE` en `engine.design.registry`.
"""

from ..registry import available, register
from ..types import ElementType
from .designer import BEAM_MODULE, VERSION, BeamModule
from .rules import RULES, LevelRules, rules_for
from .inputs import (
    BeamDesign,
    BeamInput,
    BeamReinforcement,
    BeamSpan,
    EndMoments,
    FaceBars,
    SpanDetailing,
    SpanReinforcement,
    Splice,
    SpliceZone,
    StirrupZone,
    Support,
    SupportKind,
)

if ElementType.BEAM not in available():
    register(BEAM_MODULE)

__all__ = [
    "BEAM_MODULE",
    "RULES",
    "VERSION",
    "LevelRules",
    "rules_for",
    "BeamDesign",
    "BeamInput",
    "BeamModule",
    "BeamReinforcement",
    "BeamSpan",
    "EndMoments",
    "FaceBars",
    "SpanDetailing",
    "SpanReinforcement",
    "Splice",
    "SpliceZone",
    "StirrupZone",
    "Support",
    "SupportKind",
]
