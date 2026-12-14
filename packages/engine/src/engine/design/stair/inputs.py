"""Entradas de escaleras (losa inclinada con descansos, un vano en proyección horizontal).

Unidades: m, kN, kN/m², MPa; barras como `BarSpacing` (#N @ s mm).
Nunca se inventan cargas: acabados y carga viva son OBLIGATORIOS (sin valores por defecto).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal

from ..common.materials import Materials
from ..slab.serviceability import MemberUse, Partitions
from ..slab.cutoffs import BarMark
from ..slab.strips import BarSpacing

EndCondition = Literal["pinned", "integral", "fixed"]
"""Condición de cada apoyo extremo:
- "pinned":   apoyo simple sin restricción (p. ej. sobre mampostería). Sin acero superior.
- "integral": monolítico con viga/losa de apoyo pero analizado como articulado; el acero
              superior se diseña para wu·ln²/24 (analogía con C.8.3.3, borde integral con viga).
- "fixed":    continuidad total; momento de empotramiento por compatibilidad (EI constante).
"""

GAMMA_RC_DEFAULT = 24.0  # kN/m³, concreto reforzado — NSR-10 B.3.2 (Tabla B.3.2-1)


@dataclass(frozen=True)
class StairGeometry:
    """Tramo inclinado entre descansos opcionales (de abajo hacia arriba en x horizontal).

    flight_m: proyección horizontal del tramo inclinado; si es None se toma n_steps·tread.
    Las luces (descansos + tramo) son LIBRES entre caras de apoyo (el cortante se toma a d
    de la cara, C.11.1.3.1). h_m: espesor de la losa medido perpendicular a la pendiente
    (None solo en design(): el módulo lo escoge).
    """

    tread_m: float
    riser_m: float
    n_steps: int | None = None
    flight_m: float | None = None
    landing_bottom_m: float = 0.0
    landing_top_m: float = 0.0
    h_m: float | None = None
    b_m: float = 1.0

    def __post_init__(self) -> None:
        if self.tread_m <= 0 or self.riser_m <= 0:
            raise ValueError("Huella y contrahuella deben ser positivas")
        if self.flight_m is None and self.n_steps is None:
            raise ValueError("Defina n_steps o flight_m (proyección horizontal del tramo)")
        if self.flight_m is not None and self.n_steps is not None:
            if abs(self.flight_m - self.n_steps * self.tread_m) > 1e-6:
                raise ValueError("flight_m no coincide con n_steps·huella")
        if self.flight <= 0:
            raise ValueError("Tramo inclinado de longitud nula")
        if self.landing_bottom_m < 0 or self.landing_top_m < 0:
            raise ValueError("Longitud de descanso negativa")
        if self.b_m <= 0:
            raise ValueError("Ancho de diseño b debe ser positivo")
        if self.h_m is not None and self.h_m <= 0:
            raise ValueError("Espesor h debe ser positivo")

    @property
    def flight(self) -> float:
        return self.flight_m if self.flight_m is not None else self.n_steps * self.tread_m  # type: ignore[operator]

    @property
    def cos_theta(self) -> float:
        return self.tread_m / math.hypot(self.tread_m, self.riser_m)

    @property
    def span_m(self) -> float:
        """Luz horizontal total."""
        return self.landing_bottom_m + self.flight + self.landing_top_m

    @property
    def developed_m(self) -> float:
        """Longitud desarrollada (tramo inclinado medido sobre la pendiente)."""
        return self.landing_bottom_m + self.flight / self.cos_theta + self.landing_top_m


@dataclass(frozen=True)
class StairLoads:
    """Cargas de servicio superficiales (kN/m² en proyección horizontal). OBLIGATORIAS."""

    finish_kN_m2: float
    live_kN_m2: float
    gamma_kN_m3: float = GAMMA_RC_DEFAULT
    finish_on_riser: bool = True  # [EMPRESA] E8: acabado en huella + contrahuella ×(T+R)/T

    def __post_init__(self) -> None:
        for name in ("finish_kN_m2", "live_kN_m2"):
            v = getattr(self, name)
            if v is None or not isinstance(v, (int, float)) or math.isnan(v):
                raise ValueError(f"Carga '{name}' no definida: nunca se inventan cargas")
            if v < 0:
                raise ValueError(f"Carga '{name}' negativa")
        if self.gamma_kN_m3 <= 0:
            raise ValueError("Peso unitario del concreto no positivo")


@dataclass(frozen=True)
class StairInput:
    materials: Materials
    geometry: StairGeometry
    loads: StairLoads
    start: EndCondition = "pinned"
    end: EndCondition = "pinned"
    use: MemberUse = "floor"
    partitions: Partitions = "damageable"
    sustained_live_fraction: float = 0.0  # fracción de L sostenida (C.9.5.2.5)
    slides_at_one_end: bool = False  # junta deslizante: desacopla la escalera de la deriva

    def __post_init__(self) -> None:
        for e in (self.start, self.end):
            if e not in ("pinned", "integral", "fixed"):
                raise ValueError(f"Condición de apoyo desconocida: {e!r}")
        if not 0.0 <= self.sustained_live_fraction <= 1.0:
            raise ValueError("sustained_live_fraction debe estar en [0, 1]")
        if self.slides_at_one_end and "fixed" in (self.start, self.end) and self.start == self.end:
            raise ValueError("Junta deslizante incompatible con ambos extremos empotrados")


@dataclass(frozen=True)
class StairReinforcement:
    bottom: BarSpacing  # principal inferior, longitudinal
    transverse: BarSpacing  # repartición / retracción y temperatura (C.7.12)
    top_start: BarSpacing | None = None
    top_end: BarSpacing | None = None
    marks: tuple[BarMark, ...] | None = None  # despiece (design() lo genera; check() lo verifica)


@dataclass(frozen=True)
class StairDesign:
    """Salida de design(): espesor escogido + refuerzo."""

    h_m: float
    reinforcement: StairReinforcement
