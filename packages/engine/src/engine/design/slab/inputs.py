"""Entradas y refuerzo de losas macizas (por metro de ancho). Unidades: m, kN, MPa; barras mm."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from ..common.materials import Materials
from .serviceability import MemberUse, Partitions
from .cutoffs import BarMark
from .strips import BarSpacing
from .twoway import Direction, Method, PanelGeometry

SpanType = Literal["simple", "end", "interior", "cantilever"]
ExteriorSupport = Literal["unrestrained", "spandrel", "column"]
ColumnPosition = Literal["interior", "edge", "corner"]


@dataclass(frozen=True)
class SlabLoads:
    """Cargas de SERVICIO superficiales (kN/m²). Obligatorias: nunca se inventan.

    qD_super: carga muerta sobreimpuesta (acabados, particiones, …); el peso propio se calcula
    con `gamma_kN_m3` (NSR-10 B.3.2, concreto reforzado 24 kN/m³).
    sustained_live_fraction: fracción de L que se considera sostenida (C.9.5.2.5).
    """

    qD_super_kN_m2: float
    qL_kN_m2: float
    gamma_kN_m3: float = 24.0
    sustained_live_fraction: float = 0.0

    def __post_init__(self) -> None:
        if self.qD_super_kN_m2 < 0 or self.qL_kN_m2 < 0:
            raise ValueError("Cargas negativas")
        if not 0.0 <= self.sustained_live_fraction <= 1.0:
            raise ValueError("Fracción sostenida de L fuera de [0, 1]")


@dataclass(frozen=True)
class OneWaySlabInput:
    """Franja de 1 m de losa maciza en una dirección.

    ln_m: luz libre. span_type: "simple" (un vano), "end" (vano extremo de un sistema continuo,
    el extremo exterior es el INICIO), "interior", "cantilever" (empotrado en el inicio).
    Para "end"/"interior" se usan los coeficientes de C.8.3.3 (normativos), que exigen
    n_spans ≥ 2, luces adyacentes que no difieran más del 20 % y L ≤ 3D.
    h_m: None ⇒ design() elige el espesor.
    """

    materials: Materials
    loads: SlabLoads
    ln_m: float
    span_type: SpanType
    h_m: float | None = None
    exterior_support: ExteriorSupport = "unrestrained"
    n_spans: int | None = None
    adjacent_ln_m: float | None = None
    next_to_end_span: bool = False  # vano interior contiguo al extremo: −wu·ln²/10 en el inicio
    use: MemberUse = "floor"
    partitions: Partitions = "damageable"

    def __post_init__(self) -> None:
        if self.ln_m <= 0:
            raise ValueError("Luz libre no positiva")
        if self.h_m is not None and self.h_m <= 0:
            raise ValueError("Espesor no positivo")


@dataclass(frozen=True)
class FlatSlabColumn:
    """Columna que soporta una losa sin vigas (punzonamiento C.11.11).

    c1_m: dimensión en la dirección x; c2_m: en y. position: "edge" = borde libre que corta la
    dirección x (la losa continúa solo hacia +x); "corner" = bordes libres en x e y.
    part_of_sfrs: el pórtico losa-columna es parte del sistema de resistencia sísmica.
    drift_ratio: deriva de diseño del piso Δx/hsx (C.21.13.6, obligatoria en DES).
    shear_reinforcement: hay refuerzo de cortante en la losa que cumple C.21.13.6 (a)-(b).
    """

    c1_m: float
    c2_m: float
    position: ColumnPosition = "interior"
    part_of_sfrs: bool = False
    drift_ratio: float | None = None
    shear_reinforcement: bool = False


@dataclass(frozen=True)
class TwoWaySlabInput:
    materials: Materials
    loads: SlabLoads
    panel: PanelGeometry
    h_m: float | None = None
    method: Method = "ddm"
    column: FlatSlabColumn | None = None
    drop_panels: bool = False
    deflection: Literal["compute", "h_min"] = "compute"  # "h_min": solo C.9.5.3 (sin cálculo)
    use: MemberUse = "floor"
    partitions: Partitions = "damageable"


@dataclass(frozen=True)
class OneWayReinforcement:
    """Refuerzo de la franja: inferior principal, superior en apoyos y repartición (perpendicular)."""

    bottom: BarSpacing
    temperature: BarSpacing
    top_start: BarSpacing | None = None
    top_end: BarSpacing | None = None
    marks: tuple[BarMark, ...] | None = None  # despiece (None ⇒ no se verifica, aviso)


@dataclass(frozen=True)
class StripBars:
    """Refuerzo de una franja (por metro). `band_top`: barras ADICIONALES dentro del ancho
    efectivo c2 + 3h sobre la columna; `top_continuous`: barras superiores continuas en todo el
    vano (C.21.3.6.4). `bottom_continuous`: todo el inferior es continuo (C.21.3.6.5-6)."""

    bottom: BarSpacing
    top_start: BarSpacing | None = None
    top_end: BarSpacing | None = None
    band_top: BarSpacing | None = None
    top_continuous: BarSpacing | None = None
    bottom_continuous: bool = True


@dataclass(frozen=True)
class TwoWayReinforcement:
    x_column: StripBars
    x_middle: StripBars
    y_column: StripBars
    y_middle: StripBars
    outer: Direction = "x"  # dirección de la capa exterior (mayor d)
    marks: tuple[BarMark, ...] | None = None  # despiece (None ⇒ no se verifica, aviso)

    def strip(self, d: Direction, s: Literal["column", "middle"]) -> StripBars:
        return getattr(self, f"{d}_{s}")


@dataclass(frozen=True)
class SlabDesign:
    """Salida de design(): espesor elegido + refuerzo."""

    h_m: float
    reinforcement: OneWayReinforcement | TwoWayReinforcement
    notes: tuple[str, ...] = field(default=())
