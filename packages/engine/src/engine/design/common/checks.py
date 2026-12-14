"""Construcción de verificaciones y regla única de cumplimiento C/D.

UMBRAL_CD = 0.895 replica la decisión de ARCO (Funciones_00_Varias.vb:11-28):
equivale a redondear C/D a 2 cifras y comparar contra 0.90, de modo que un
0.898 que la UI muestra como "0.90" no aparezca como "no cumple".
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..types import Check

UMBRAL_CD = 0.895


def cd(capacity: float, demand: float) -> float:
    """C/D seguro: demanda nula ⇒ +inf (no gobierna); capacidad <= 0 con demanda ⇒ 0."""
    demand = abs(demand)
    if demand < 1e-12:
        return math.inf
    return max(capacity, 0.0) / demand


def cd_check(
    id: str,
    clause: str,
    description: str,
    capacity: float,
    demand: float,
    *,
    umbral: float = UMBRAL_CD,
    unit: str = "",
    combo: str | None = None,
    equation: str = "",
    note: str = "",
) -> Check:
    from ..types import Check

    value = cd(capacity, demand)
    return Check(
        id=id,
        clause=clause,
        description=description,
        kind="cd",
        value=value,
        limit=umbral,
        passes=value >= umbral,
        demand=abs(demand),
        capacity=capacity,
        unit=unit,
        governing_combo=combo,
        equation=equation,
        note=note,
    )


def ratio_check(
    id: str,
    clause: str,
    description: str,
    value: float,
    limit: float,
    *,
    unit: str = "",
    combo: str | None = None,
    equation: str = "",
    note: str = "",
) -> Check:
    """Relaciones que NO son C/D (ALR, cuantías, separaciones): cumple si value <= limit."""
    from ..types import Check

    return Check(
        id=id,
        clause=clause,
        description=description,
        kind="ratio",
        value=value,
        limit=limit,
        passes=value <= limit * (1 + 1e-9),
        unit=unit,
        governing_combo=combo,
        equation=equation,
        note=note,
    )


def min_check(
    id: str,
    clause: str,
    description: str,
    provided: float,
    required: float,
    *,
    umbral: float = 1.0,
    unit: str = "",
    equation: str = "",
    note: str = "",
) -> Check:
    """Requisitos de mínimo (provisto ≥ requerido) expresados como C/D sin tolerancia."""
    return cd_check(
        id, clause, description, provided, required,
        umbral=umbral, unit=unit, equation=equation, note=note,
    )
