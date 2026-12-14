"""Muros no estructurales de mampostería — NSR-10 A.9 (fuerzas, anclajes, deriva) y Título D (paño).

Ver docs/engineering/methodology/07_no_estructurales.md (§12 matriz por nivel) y designer.py.
"""

from ..registry import register
from .designer import VERSION, NonstructuralWallModule
from .inputs import (
    AnchorageType,
    AnchorSlab,
    Bond,
    Dowel,
    GroutFill,
    HazardZone,
    Installation,
    JointReinforcement,
    Masonry,
    MortarCement,
    MortarType,
    NSWallInput,
    NSWallKind,
    NSWallReinforcement,
    NSWallSite,
    Panel,
    PanelReinforcement,
    PerformanceGrade,
    Separation,
    UseGroup,
)

MODULE = register(NonstructuralWallModule())

__all__ = [
    "MODULE",
    "VERSION",
    "AnchorSlab",
    "AnchorageType",
    "Bond",
    "Dowel",
    "GroutFill",
    "HazardZone",
    "Installation",
    "JointReinforcement",
    "Masonry",
    "MortarCement",
    "MortarType",
    "NSWallInput",
    "NSWallKind",
    "NSWallReinforcement",
    "NSWallSite",
    "NonstructuralWallModule",
    "Panel",
    "PanelReinforcement",
    "PerformanceGrade",
    "Separation",
    "UseGroup",
]
