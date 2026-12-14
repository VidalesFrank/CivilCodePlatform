"""Muros estructurales de concreto reforzado — NSR-10 C.21.9 (DES/DMO), C.11.9 y C.14 (DMI).

Metodología: docs/engineering/methodology/03_muros.md. Contrato: design-module-contract.md.
"""

from __future__ import annotations

from ..registry import register
from ..types import DemandSet, DesignOptions, DesignResult, ElementType
from . import designer
from .designer import MODULE_VERSION
from .inputs import (
    BoundaryElement,
    BuildingUse,
    EBMethod,
    Flange,
    PierGroup,
    SpliceDetail,
    SpliceType,
    StoryReinforcement,
    WallDemand,
    WallDesignInput,
    WallInputError,
    WallReinforcement,
    WallSection,
    WebReinforcement,
)


class WallDesignModule:
    element_type = ElementType.WALL
    code = "NSR-10"
    version = MODULE_VERSION

    def design(self, inp: WallDesignInput, demands: DemandSet, opts: DesignOptions) -> DesignResult:
        return designer.design(inp, demands, opts)

    def check(self, inp: WallDesignInput, provided: WallReinforcement, demands: DemandSet,
              opts: DesignOptions) -> DesignResult:
        return designer.check(inp, provided, demands, opts)


MODULE = WallDesignModule()
try:
    register(MODULE)
except ValueError:  # ya registrado (recarga del módulo)
    pass

__all__ = [
    "MODULE",
    "BoundaryElement",
    "BuildingUse",
    "EBMethod",
    "Flange",
    "PierGroup",
    "SpliceDetail",
    "SpliceType",
    "StoryReinforcement",
    "WallDemand",
    "WallDesignInput",
    "WallDesignModule",
    "WallInputError",
    "WallReinforcement",
    "WallSection",
    "WebReinforcement",
]
