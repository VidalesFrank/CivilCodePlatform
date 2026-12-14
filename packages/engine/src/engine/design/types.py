"""Tipos comunes del contrato de módulos de diseño (docs/engineering/design-module-contract.md).

Unidades internas: kN, m, MPa; diámetros y recubrimientos en mm; áreas de barra en mm².
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Literal

from .common.checks import UMBRAL_CD


class ElementType(StrEnum):
    BEAM = "beam"
    COLUMN = "column"
    WALL = "wall"
    PIER = "pier"
    PILE_CAP = "pile_cap"
    JOIST = "joist"
    SLAB = "slab"
    STAIR = "stair"
    FOOTING = "footing"
    GRADE_BEAM = "grade_beam"
    RETAINING_WALL = "retaining_wall"
    BASEMENT_WALL = "basement_wall"
    NONSTRUCTURAL_WALL = "nonstructural_wall"


class Dissipation(StrEnum):
    """Capacidad de disipación de energía (NSR-10 A.3.1)."""

    DES = "DES"
    DMO = "DMO"
    DMI = "DMI"


@dataclass(frozen=True)
class Demand:
    """Fuerzas de una combinación en una estación del elemento.

    Convención: P > 0 compresión. Ejes locales del elemento (2 y 3 como ETABS).
    """

    combo: str
    station_m: float = 0.0
    P: float = 0.0  # kN
    V2: float = 0.0  # kN
    V3: float = 0.0  # kN
    T: float = 0.0  # kN·m
    M2: float = 0.0  # kN·m
    M3: float = 0.0  # kN·m
    seismic: bool = False


@dataclass(frozen=True)
class DemandSet:
    demands: tuple[Demand, ...]

    def by_combo(self, combo: str) -> tuple[Demand, ...]:
        return tuple(d for d in self.demands if d.combo == combo)

    @property
    def combos(self) -> tuple[str, ...]:
        seen: dict[str, None] = {}
        for d in self.demands:
            seen.setdefault(d.combo, None)
        return tuple(seen)


@dataclass(frozen=True)
class DesignOptions:
    dissipation: Dissipation = Dissipation.DES
    umbral_cd: float = UMBRAL_CD
    allowed_bars: tuple[str, ...] | None = None  # None = todo el catálogo
    clear_cover_mm: float | None = None  # None = valor por defecto del módulo (C.7.7.1)
    aggregate_max_mm: float = 19.0
    company: dict[str, object] = field(default_factory=dict)  # criterios de empresa explícitos


CheckKind = Literal["cd", "ratio"]


@dataclass(frozen=True)
class Check:
    """Una verificación normativa.

    kind="cd":    value = capacidad/demanda; cumple si value >= limit (umbral C/D).
    kind="ratio": value = relación que no es C/D (p. ej. ALR); cumple si value <= limit.
    """

    id: str
    clause: str
    description: str
    kind: CheckKind
    value: float
    limit: float
    passes: bool
    demand: float | None = None
    capacity: float | None = None
    unit: str = ""
    governing_combo: str | None = None
    equation: str = ""
    note: str = ""


@dataclass(frozen=True)
class TraceStep:
    """Paso de cálculo para la memoria (ecuación con valores sustituidos)."""

    title: str
    clause: str
    equation: str
    result: str


Status = Literal["ok", "warn", "fail"]


@dataclass(frozen=True)
class DesignResult:
    element_type: ElementType
    module_version: str
    status: Status
    checks: tuple[Check, ...]
    reinforcement: object | None = None
    warnings: tuple[str, ...] = ()
    trace: tuple[TraceStep, ...] = ()

    @property
    def governing(self) -> Check | None:
        """La verificación más crítica: el menor C/D normalizado al límite."""
        if not self.checks:
            return None

        def margin(c: Check) -> float:
            if c.kind == "cd":
                return c.value / c.limit if c.limit else c.value
            return c.limit / c.value if c.value else float("inf")

        return min(self.checks, key=margin)

    @staticmethod
    def status_from(checks: tuple[Check, ...], warnings: tuple[str, ...] = ()) -> Status:
        if any(not c.passes for c in checks):
            return "fail"
        return "warn" if warnings else "ok"
