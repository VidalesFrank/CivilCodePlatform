"""Entradas y salidas del módulo de zapatas aisladas (NSR-10 C.15 y H.4).

Unidades: geometría en m, fuerzas en kN, momentos en kN·m, presiones en kPa,
recubrimientos y diámetros en mm, áreas de barra en mm².

Sistema de ejes de la zapata: origen en el centroide de la planta, x a lo largo de
B, y a lo largo de L. La columna/pedestal tiene su centro en (col_x_m, col_y_m).

Mapeo de `engine.design.Demand` (acciones de la columna SOBRE la zapata, en la cara
superior de la zapata, regla de la mano derecha):
    P  = carga axial, > 0 compresión (kN)
    M2 = Mx, momento alrededor del eje x (kN·m)  ⇒ ey = −Mx/P
    M3 = My, momento alrededor del eje y (kN·m)  ⇒ ex = +My/P
    V2 = Vx, cortante en dirección x (kN)
    V3 = Vy, cortante en dirección y (kN)
El worker es responsable de convertir las reacciones de ETABS (que actúan sobre la
estructura) a acciones sobre la zapata (signo opuesto).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from enum import StrEnum

from ..common.materials import Materials
from ..common.rebar import bar as _bar


class ColumnShape(StrEnum):
    RECT = "rect"
    CIRCULAR = "circular"


@dataclass(frozen=True)
class Column:
    """Columna o pedestal que llega a la zapata.

    cx_m: lado en x (diámetro si es circular); cy_m: lado en y (None ⇒ cuadrada).
    bar / n_bars: refuerzo longitudinal de la columna (dovelas y desarrollo C.21.12.2).
    fc_MPa: f'c de la columna para aplastamiento en su base (None ⇒ el de la zapata).
    """

    cx_m: float
    cy_m: float | None = None
    shape: ColumnShape = ColumnShape.RECT
    bar: str | None = None
    n_bars: int | None = None
    fc_MPa: float | None = None
    clear_height_m: float | None = None  # luz libre de la columna (ubicación del empalme en DES)
    cover_mm: float = 40.0  # recubrimiento libre de la columna (C.7.7.1(c)) para el núcleo confinado

    def __post_init__(self) -> None:
        if self.cx_m <= 0 or (self.cy_m is not None and self.cy_m <= 0):
            raise ValueError("Dimensiones de columna deben ser > 0")
        if self.bar is not None:
            _bar(self.bar)

    @property
    def dims(self) -> tuple[float, float]:
        """Dimensiones reales envolventes (x, y)."""
        if self.shape == ColumnShape.CIRCULAR:
            return self.cx_m, self.cx_m
        return self.cx_m, self.cy_m if self.cy_m is not None else self.cx_m

    @property
    def eq_dims(self) -> tuple[float, float]:
        """C.15.3: columna circular ⇒ cuadrado de igual área (punzonamiento, cortante, flexión)."""
        if self.shape == ColumnShape.CIRCULAR:
            s = self.cx_m * math.sqrt(math.pi) / 2.0
            return s, s
        return self.dims

    @property
    def area_m2(self) -> float:
        if self.shape == ColumnShape.CIRCULAR:
            return math.pi * self.cx_m**2 / 4.0
        bx, by = self.dims
        return bx * by

    @property
    def beta(self) -> float:
        """C.11.11.2.1: relación lado largo/lado corto de la columna (1 para circular)."""
        bx, by = self.dims
        return max(bx, by) / min(bx, by)


@dataclass(frozen=True)
class SoilParams:
    """Parámetros geotécnicos (estudio de suelos, NSR-10 H.4).

    q_adm_*: capacidad admisible (ya incluye el factor de seguridad de H.4).
    q_adm_is_net: True ⇒ q_adm neta (se compara q_bruta − γs·Df).
    mu_base: coeficiente de fricción suelo-base para deslizamiento (None ⇒ no se verifica).
    """

    q_adm_static_kPa: float
    gamma_kN_m3: float
    q_adm_seismic_kPa: float | None = None
    q_adm_is_net: bool = False
    mu_base: float | None = None

    def __post_init__(self) -> None:
        if self.q_adm_static_kPa <= 0 or self.gamma_kN_m3 <= 0:
            raise ValueError("q_adm y γ del suelo deben ser > 0")

    def q_adm(self, seismic: bool) -> float:
        if seismic and self.q_adm_seismic_kPa is not None:
            return self.q_adm_seismic_kPa
        return self.q_adm_static_kPa


@dataclass(frozen=True)
class FootingGeometry:
    """Zapata rectangular B (x) × L (y) × h, con la columna centrada en (col_x_m, col_y_m)."""

    B_m: float
    L_m: float
    h_m: float
    col_x_m: float = 0.0
    col_y_m: float = 0.0

    def __post_init__(self) -> None:
        if min(self.B_m, self.L_m, self.h_m) <= 0:
            raise ValueError("B, L y h deben ser > 0")

    @property
    def area_m2(self) -> float:
        return self.B_m * self.L_m


@dataclass(frozen=True)
class PlanConstraints:
    """Restricciones para el dimensionamiento en design().

    max_*_m: distancia máxima del CENTRO de la columna al borde de la zapata en cada
    lado (p. ej. lindero: max_xneg_m = cx/2 ⇒ zapata medianera con la cara de la columna
    en el borde −x). None = libre.
    aspect_L_over_B: relación L/B fija; None ⇒ voladizos iguales en x e y.
    center_on_resultant_combo: combinación de servicio cuya resultante se centra con la
    planta (zapata excéntrica respecto a la columna para presión uniforme).
    """

    max_xneg_m: float | None = None
    max_xpos_m: float | None = None
    max_yneg_m: float | None = None
    max_ypos_m: float | None = None
    aspect_L_over_B: float | None = None
    center_on_resultant_combo: str | None = None
    plan_step_m: float = 0.05
    h_step_m: float = 0.05
    h_min_m: float | None = None
    h_max_m: float = 2.5
    max_side_m: float = 15.0


@dataclass(frozen=True)
class FootingInput:
    """Datos de una zapata aislada.

    service_combos: combinaciones de SERVICIO (no mayoradas) → suelo (C.15.2.2, H.4).
    factored_combos: combinaciones MAYORADAS (B.2.4) → diseño estructural (C.15.2.1).
    Todas las combinaciones del DemandSet deben estar en exactamente una de las dos listas.
    Demand.seismic en las de servicio selecciona q_adm sísmica y el contacto mínimo sísmico.
    shear_lever_m: altura del punto de aplicación de V sobre la base (None ⇒ h, cara superior).
    geometry: obligatoria en check(); en design() se ignora (se dimensiona).
    """

    column: Column
    materials: Materials
    soil: SoilParams
    Df_m: float
    service_combos: tuple[str, ...]
    factored_combos: tuple[str, ...]
    gamma_c_kN_m3: float = 24.0
    cover_mm: float = 75.0  # C.7.7.1(a): concreto vaciado contra el suelo
    shear_lever_m: float | None = None
    geometry: FootingGeometry | None = None
    Aa: float | None = None  # coeficiente de aceleración (A.2.2) para reportar la fuerza de vigas de amarre
    constraints: PlanConstraints = field(default_factory=PlanConstraints)

    def __post_init__(self) -> None:
        if self.Df_m <= 0:
            raise ValueError("Df debe ser > 0")
        if self.cover_mm < 75.0:
            raise ValueError("C.7.7.1(a): recubrimiento contra el suelo ≥ 75 mm")
        if set(self.service_combos) & set(self.factored_combos):
            raise ValueError("Una combinación no puede ser de servicio y mayorada a la vez")


@dataclass(frozen=True)
class BandLayout:
    """Distribución C.15.4.4.2 del refuerzo en la dirección corta de zapatas rectangulares."""

    width_m: float
    center_m: float  # coordenada del centro de la banda en el eje en que se reparten las barras
    n_band: int


@dataclass(frozen=True)
class DirectionBars:
    """Barras paralelas a un eje (x: paralelas a B, repartidas en L; y: paralelas a L, repartidas en B).

    n_band: barras dentro de la banda central (C.15.4.4.2); None ⇒ distribución uniforme.
    hooked: gancho estándar de 90° en ambos extremos (C.12.5).
    """

    bar: str
    n: int
    hooked: bool = False
    n_band: int | None = None

    def __post_init__(self) -> None:
        _bar(self.bar)
        if self.n < 2:
            raise ValueError("Se requieren al menos 2 barras por dirección")
        if self.n_band is not None and not 0 < self.n_band <= self.n:
            raise ValueError("n_band fuera de rango")

    @property
    def area_mm2(self) -> float:
        return self.n * _bar(self.bar).area_mm2


@dataclass(frozen=True)
class Dowels:
    """Dovelas: n barras; projection_mm = longitud que sobresale de la cara superior de la zapata
    (longitud disponible para el traslapo con la columna). None ⇒ no informada (no cumple)."""

    bar: str
    n: int
    projection_mm: float | None = None

    @property
    def area_mm2(self) -> float:
        return self.n * _bar(self.bar).area_mm2


@dataclass(frozen=True)
class FootingReinforcement:
    """Parrilla inferior + dovelas (+ parrilla superior opcional, necesaria con levantamiento).

    bottom: dirección de la capa inferior ("x" o "y"). top_x / top_y: barras superiores
    (top_x en la capa más alta).
    """

    x: DirectionBars
    y: DirectionBars
    bottom: str = "x"
    dowels: Dowels | None = None
    top_x: DirectionBars | None = None
    top_y: DirectionBars | None = None
    col_ties: ColumnTies | None = None

    def __post_init__(self) -> None:
        if self.bottom not in ("x", "y"):
            raise ValueError("bottom debe ser 'x' o 'y'")


@dataclass(frozen=True)
class ColumnTies:
    """Estribos de la columna DENTRO de la zapata (C.21.12.2.3).

    legs_x: ramas paralelas a x (resisten en x; área perpendicular a bc,y); legs_y: paralelas a y.
    n_sets: número de estribos dentro de la zapata, a separación spacing_mm.
    """

    bar: str
    spacing_mm: float
    n_sets: int
    legs_x: int = 2
    legs_y: int = 2

    def __post_init__(self) -> None:
        _bar(self.bar)
        if self.spacing_mm <= 0 or self.n_sets < 1 or min(self.legs_x, self.legs_y) < 2:
            raise ValueError("Estribos: s > 0, n_sets ≥ 1 y ≥ 2 ramas por dirección")


@dataclass(frozen=True)
class DirectionLayout:
    """Detalle calculado de una dirección (para despiece y memoria)."""

    direction: str
    d_mm: float
    spacing_mm: float  # separación uniforme o, con banda, la de la banda
    spacing_outside_mm: float | None
    band: BandLayout | None
    bar_length_m: float
    hooked: bool


@dataclass(frozen=True)
class FootingDesign:
    """Contenido de DesignResult.reinforcement."""

    geometry: FootingGeometry
    reinforcement: FootingReinforcement
    layout_x: DirectionLayout
    layout_y: DirectionLayout
    level: LevelDetail | None = None


@dataclass(frozen=True)
class LevelDetail:
    """Requisitos dependientes del nivel de disipación que se REPORTAN (matriz §3.1.1 de
    06_cimentaciones.md): pertenecen a la columna o a otro módulo, pero nacen en la zapata."""

    dissipation: str
    column_anchorage: str  # N1
    dowel_splice: str  # N3
    dowel_splice_length_mm: float | None
    confinement_required: bool  # N4
    confinement_depth_mm: float | None
    tie_beam: str  # N9
    tie_force_kN: float | None
    top_steel_required: bool  # N5
