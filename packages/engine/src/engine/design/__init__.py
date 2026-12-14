"""Módulos de diseño NSR-10 por tipo de elemento.

Ver docs/engineering/design-module-contract.md y docs/engineering/methodology/.
"""

from .registry import DesignModule, available, get, register
from .types import (
    Check,
    Demand,
    DemandSet,
    DesignOptions,
    DesignResult,
    Dissipation,
    ElementType,
    TraceStep,
)

__all__ = [
    "Check",
    "Demand",
    "DemandSet",
    "DesignModule",
    "DesignOptions",
    "DesignResult",
    "Dissipation",
    "ElementType",
    "TraceStep",
    "available",
    "get",
    "register",
]
