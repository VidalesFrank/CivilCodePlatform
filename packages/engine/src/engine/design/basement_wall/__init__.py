"""Muro de sótano ("muro cortina" de ARCO): pantalla de concreto apoyada en las losas — NSR-10 H.6, C.10-C.14.

No es una fachada de vidrio. Ver docs/engineering/methodology/07_no_estructurales.md (§3.B, §12) y designer.py.
"""

from ..registry import register
from .designer import VERSION, BasementWallModule, analyze
from .inputs import (
    BasementWallGeometry,
    BasementWallInput,
    BasementWallReinforcement,
    FaceBars,
    SeismicEarth,
    SeismicMethod,
    SoilProfile,
    SpanReinforcement,
    Support,
    SupportKind,
    SupportReaction,
    Surcharge,
    SurchargeKind,
)

MODULE = register(BasementWallModule())

__all__ = [
    "MODULE",
    "VERSION",
    "BasementWallGeometry",
    "BasementWallInput",
    "BasementWallModule",
    "BasementWallReinforcement",
    "FaceBars",
    "SeismicEarth",
    "SeismicMethod",
    "SoilProfile",
    "SpanReinforcement",
    "Support",
    "SupportKind",
    "SupportReaction",
    "Surcharge",
    "SurchargeKind",
    "analyze",
]
