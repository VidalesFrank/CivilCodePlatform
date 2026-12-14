"""Zapatas aisladas NSR-10 (C.15, C.11.11, C.12, C.10.14; H.4).

Ver docs/engineering/methodology/06_cimentaciones.md (§3.1, §9.1) y designer.py.
"""

from ..registry import register
from .designer import VERSION, FootingModule
from .inputs import (
    Column,
    ColumnShape,
    ColumnTies,
    DirectionBars,
    Dowels,
    FootingDesign,
    FootingGeometry,
    FootingInput,
    FootingReinforcement,
    PlanConstraints,
    SoilParams,
)
from .soil import PressureField, solve_pressure

MODULE = register(FootingModule())

__all__ = [
    "MODULE",
    "VERSION",
    "Column",
    "ColumnShape",
    "ColumnTies",
    "DirectionBars",
    "Dowels",
    "FootingDesign",
    "FootingGeometry",
    "FootingInput",
    "FootingModule",
    "FootingReinforcement",
    "PlanConstraints",
    "PressureField",
    "SoilParams",
    "solve_pressure",
]
