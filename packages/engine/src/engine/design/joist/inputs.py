"""Entradas y salidas del módulo de nervios (losas nervadas en una y dos direcciones).

Unidades (contrato): geometría y estaciones en m; recubrimientos y separaciones de barras en
mm (BarSpacing) salvo `Stirrups.s_m` en m; cargas superficiales en kN/m²; kN, kN·m.

Convenciones de demanda (ETABS, `Element Forces - Beams`):
- `station_m` a lo largo del eje del tramo, de 0 (nudo i) a `length_m` (nudo j).
- `M3 > 0` = momento positivo (tracción abajo). `V2`: solo su valor absoluto.

Sin ambigüedad de altura (corrección del bug `H_Nervio` de ARCO): `h_m` es SIEMPRE la
altura TOTAL (loseta incluida), y la misma `h_m` se usa para el peso propio y para `d`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from ..common.materials import Materials
from ..common.rebar import area_of, bar
from ..slab.serviceability import MemberUse, OneWaySupport, Partitions
from ..slab.cutoffs import BarMark
from ..slab.strips import BarSpacing
from ..slab.twoway import Method, PanelGeometry

Forms = Literal["removable", "permanent"]
System = Literal["one_way", "two_way"]


@dataclass(frozen=True)
class RibSection:
    """Sección de la vigueta + loseta (común a una y dos direcciones).

    bw_m: ancho del alma (mínimo); h_m: altura TOTAL; tf_m: espesor de loseta;
    spacing_m: separación centro a centro de nervios (en una dirección) — en dos
    direcciones se usa `RibbedPanelInput.spacing_x_m/spacing_y_m`.
    """

    bw_m: float
    h_m: float
    tf_m: float
    spacing_m: float
    forms: Forms = "removable"

    def __post_init__(self) -> None:
        if not (0 < self.tf_m < self.h_m):
            raise ValueError("Se requiere 0 < tf < h (h = altura TOTAL con loseta)")
        if self.bw_m <= 0 or self.spacing_m <= self.bw_m:
            raise ValueError("Se requiere 0 < bw < separación c-c de nervios")

    @property
    def clear_spacing_m(self) -> float:
        """Separación libre entre almas sw = s − bw."""
        return self.spacing_m - self.bw_m


@dataclass(frozen=True)
class JoistGeometry:
    """Tramo de nervio en una dirección (un frame de ETABS entre nudos de apoyo)."""

    section: RibSection
    length_m: float  # eje a eje
    continuity: OneWaySupport  # para h_min (Tabla C.9.5(a)): simple / one_end / both_ends / cantilever
    support_i_m: float = 0.0  # SEMIANCHO del apoyo en i (cara = eje + semiancho)
    support_j_m: float = 0.0
    cross_rib_clear_spacing_m: float | None = None  # riostras transversales; None ⇒ aviso
    frames_into_columns: bool = False  # el nervio llega a columnas (C.21.13 en DES)
    is_T: bool = True  # loseta monolítica que trabaja como ala
    exterior_i: bool = False  # apoyo i exterior (viga de borde): superior con gancho (C.12.5)
    exterior_j: bool = False

    @property
    def cantilever(self) -> bool:
        return self.continuity == "cantilever"

    @property
    def x_i(self) -> float:
        return self.support_i_m

    @property
    def x_j(self) -> float:
        return self.length_m - (0.0 if self.cantilever else self.support_j_m)


@dataclass(frozen=True)
class Stirrups:
    bar: str
    s_m: float
    legs: int = 1

    @property
    def Av_mm2(self) -> float:
        return self.legs * bar(self.bar).area_mm2


@dataclass(frozen=True)
class RibBars:
    """Refuerzo de UN nervio: barras {calibre: cantidad}."""

    top_i: dict[str, int] = field(default_factory=dict)
    bottom: dict[str, int] = field(default_factory=dict)
    top_j: dict[str, int] = field(default_factory=dict)
    stirrups_i: Stirrups | None = None
    stirrups_j: Stirrups | None = None
    top_continuous: int = 0  # nº de barras superiores continuas en todo el tramo
    bottom_continuous: int | None = None  # None = todas las inferiores son continuas

    @property
    def As_top_i(self) -> float:
        return area_of(self.top_i)

    @property
    def As_top_j(self) -> float:
        return area_of(self.top_j)

    @property
    def As_bottom(self) -> float:
        return area_of(self.bottom)

    @property
    def n_bottom_continuous(self) -> int:
        n = sum(self.bottom.values())
        return n if self.bottom_continuous is None else min(self.bottom_continuous, n)


@dataclass(frozen=True)
class JoistReinforcement:
    rib: RibBars
    topping: BarSpacing | None = None  # malla/barras de la loseta (cada dirección)
    marks: tuple[BarMark, ...] | None = None  # despiece por nervio (C.12.10–C.12.12); None ⇒ aviso


@dataclass(frozen=True)
class ToppingLoads:
    """Cargas sobre la loseta (servicio), para su flexión entre nervios. kN/m²."""

    qD_super: float
    qL: float


@dataclass(frozen=True)
class JoistInput:
    geometry: JoistGeometry
    materials: Materials
    factored_combos: tuple[str, ...]
    service_dead_combo: str | None = None  # combinación/caso de SERVICIO de carga muerta
    service_live_combo: str | None = None  # caso de SERVICIO de carga viva
    use: MemberUse = "floor"
    partitions: Partitions = "damageable"
    sustained_live_fraction: float = 0.0  # fracción de L sostenida (C.9.5.2.5)
    redistribution_i: float = 0.0  # C.8.4 (fracción, ≤ 0.20 y ≤ 1000εt %)
    redistribution_j: float = 0.0
    topping_loads: ToppingLoads | None = None
    system: System = "one_way"


@dataclass(frozen=True)
class RibbedPanelInput:
    """Losa nervada (reticular) en dos direcciones sobre un panel rectangular.

    `panel`: geometría y condiciones de borde (slab.twoway). Cargas de SERVICIO obligatorias:
    `qD_super` (muerta adicional, sin peso propio) y `qL` (viva). El peso propio se calcula
    con la geometría explícita (γ = gamma_kN_m3, NSR-10 B.3).
    """

    panel: PanelGeometry
    bw_m: float
    h_m: float
    tf_m: float
    spacing_x_m: float  # separación c-c (medida en y) de los nervios que salvan la luz x
    spacing_y_m: float  # separación c-c (medida en x) de los nervios que salvan la luz y
    materials: Materials
    qD_super: float
    qL: float
    method: Method = "ddm"
    forms: Forms = "removable"
    gamma_kN_m3: float = 24.0
    use: MemberUse = "floor"
    partitions: Partitions = "damageable"
    sustained_live_fraction: float = 0.0  # fracción de L sostenida (C.9.5.2.5)
    deflection: Literal["compute", "h_min"] = "compute"  # C.9.5.3.4 (calcular) o solo h_min C.9.5.3

    def section(self, d: str) -> RibSection:
        return RibSection(self.bw_m, self.h_m, self.tf_m,
                          self.spacing_x_m if d == "x" else self.spacing_y_m, self.forms)


StripKey = tuple[str, str]  # (dirección "x"/"y", franja "column"/"middle")


@dataclass(frozen=True)
class RibbedPanelReinforcement:
    ribs: dict[StripKey, RibBars]
    topping: BarSpacing | None = None
