"""Entradas y refuerzo específicos de columnas (un tramo = un piso de un stack).

Convención de ejes (corrige A7 de ARCO, ver methodology/02_columnas.md §9.2):

    La sección vive en el plano local 2-3 de ETABS.
        y de la sección  ≡ eje local 2
        x de la sección  ≡ eje local 3
    t3 ("Depth" de ETABS) se mide a lo largo del eje 2 ⇒ es la dimensión en y;
        resiste M3 (flexión alrededor del eje 3 ≡ Mx de la sección) y V2 (fuerza en y).
    t2 ("Width" de ETABS) se mide a lo largo del eje 3 ⇒ es la dimensión en x;
        resiste M2 (≡ My de la sección) y V3 (fuerza en x).

Nunca se asume que t3 ≥ t2: si el modelo tiene la columna "acostada", M3 actúa sobre la
dimensión corta y así se calcula.

Signos: Mx = +M3, My = +M2 (P > 0 compresión, como `Demand`). Los armados que propone
`design()` son doblemente simétricos, de modo que el signo de los momentos no altera el
resultado; para armados asimétricos el usuario debe respetar la convención anterior.

Ramas de estribo (resuelve la ambigüedad A6): `legs_y` = ramas PARALELAS al eje y. Esas
ramas (a) resisten V2 (fuerza en y) y (b) son perpendiculares al lado del núcleo medido en
x, de modo que forman Ash para bc = bc_x (C.21.6.4.4). Análogamente `legs_x`.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import StrEnum

from ..common.hooks import HookKind
from ..common.materials import Materials
from ..common.rebar import Bar, bar


class Shape(StrEnum):
    RECT = "rect"
    CIRC = "circ"


class TransverseType(StrEnum):
    TIES = "ties"  # estribos cerrados de confinamiento (rectangulares o circulares)
    SPIRAL = "spiral"  # espiral continua (solo secciones circulares)


@dataclass(frozen=True)
class ColumnGeometry:
    """Geometría de un tramo de columna (mm).

    clear_height_mm: luz libre REAL del tramo (ln: cara superior de la losa/viga inferior
    a cara inferior de la viga más alta que llega arriba). Gobierna lo, Ve y traslapos.
    """

    shape: Shape
    clear_height_mm: float
    t2_mm: float = 0.0  # dimensión en x (eje local 3)
    t3_mm: float = 0.0  # dimensión en y (eje local 2)
    D_mm: float = 0.0
    label: str = ""
    story: str = ""

    def __post_init__(self) -> None:
        if self.clear_height_mm <= 0:
            raise ValueError("clear_height_mm debe ser > 0 (luz libre real del tramo)")
        if self.shape == Shape.RECT and (self.t2_mm <= 0 or self.t3_mm <= 0):
            raise ValueError("Sección rectangular: t2_mm y t3_mm deben ser > 0")
        if self.shape == Shape.CIRC and self.D_mm <= 0:
            raise ValueError("Sección circular: D_mm debe ser > 0")

    @classmethod
    def rect(cls, t2_mm: float, t3_mm: float, clear_height_mm: float, **kw: str) -> ColumnGeometry:
        return cls(Shape.RECT, clear_height_mm, t2_mm=t2_mm, t3_mm=t3_mm, **kw)

    @classmethod
    def circ(cls, D_mm: float, clear_height_mm: float, **kw: str) -> ColumnGeometry:
        return cls(Shape.CIRC, clear_height_mm, D_mm=D_mm, **kw)

    @property
    def dim_x(self) -> float:
        return self.t2_mm if self.shape == Shape.RECT else self.D_mm

    @property
    def dim_y(self) -> float:
        return self.t3_mm if self.shape == Shape.RECT else self.D_mm

    @property
    def min_dim(self) -> float:
        return min(self.dim_x, self.dim_y)

    @property
    def max_dim(self) -> float:
        return max(self.dim_x, self.dim_y)

    @property
    def Ag_mm2(self) -> float:
        if self.shape == Shape.RECT:
            return self.t2_mm * self.t3_mm
        return math.pi * self.D_mm**2 / 4.0


@dataclass(frozen=True)
class SlendernessInput:
    """Parámetros de esbeltez C.10.10.

    k3: factor de longitud efectiva para flexión M3 (pandeo en el plano 1-2); k2 para M2.
        Se usan en la magnificación a lo largo del elemento (C.10.10.6) ⇒ k ≤ 1.0.
    lu_mm: longitud no soportada; None = clear_height_mm.
    sway: pórtico con desplazamiento lateral. Si True se requiere δs (delta_s3/2) o Q (Q3/2):
        δs = 1/(1 − Q) (C.10-20). El δs se aplica a los momentos de extremo de las
        combinaciones sísmicas/laterales (`Demand.seismic`), ver slenderness.py.
    beta_dns: carga axial sostenida / carga axial total (C.10.10.6.1). 0.6 por defecto
        (conservador para edificios de oficinas/vivienda; ajustar por proyecto).
    transverse_load: cargas transversales entre apoyos ⇒ Cm = 1.0 (C.10.10.6.4).
    """

    k3: float = 1.0
    k2: float = 1.0
    lu_mm: float | None = None
    sway: bool = False
    delta_s3: float | None = None
    delta_s2: float | None = None
    Q3: float | None = None
    Q2: float | None = None
    beta_dns: float = 0.6
    transverse_load: bool = False


@dataclass(frozen=True)
class JointBeamMoments:
    """Momentos probables (kN·m) que las vigas de los nudos superior e inferior pueden
    entregar a ESTA columna (ya repartidos entre las columnas del nudo).

    Se usan para limitar Ve (C.21.6.5.1: Ve no necesita exceder el cortante asociado a la
    resistencia de los nudos basada en Mpr de las vigas).
    """

    top_kNm: float
    bottom_kNm: float


@dataclass(frozen=True)
class ColumnInput:
    geometry: ColumnGeometry
    materials: Materials
    transverse_type: TransverseType = TransverseType.TIES
    slenderness: SlendernessInput = SlendernessInput()
    beams_m3: JointBeamMoments | None = None  # vigas que flectan la columna en M3 (cortante V2)
    beams_m2: JointBeamMoments | None = None  # vigas que flectan la columna en M2 (cortante V3)
    # Columna fuerte – viga débil (DES, C.21.6.2.2): ΣMn de las vigas en el nudo superior (kN·m)
    # y Mn de la columna de arriba (None = igual a esta columna).
    scwb_sum_mnb_m3_kNm: float | None = None
    scwb_sum_mnb_m2_kNm: float | None = None
    scwb_mnc_above_m3_kNm: float | None = None
    scwb_mnc_above_m2_kNm: float | None = None
    # DMO C.21.3.3(b): cortante máximo de las combinaciones con E tomado como 2.0·E (kN), por eje.
    shear_amplified_e_v2_kN: float | None = None
    shear_amplified_e_v3_kN: float | None = None

    def __post_init__(self) -> None:
        if self.transverse_type == TransverseType.SPIRAL and self.geometry.shape != Shape.CIRC:
            raise ValueError("Espiral solo en secciones circulares")


@dataclass(frozen=True)
class LongitudinalBars:
    """Refuerzo longitudinal de un tramo.

    Rectangular: n_x barras por cada cara paralela a x (incluye las 2 esquinas) y n_y por
    cada cara paralela a y (incluye esquinas). Total = 2·n_x + 2·n_y − 4.
    Circular: n_circ barras equiespaciadas.
    corner_bar: calibre de esquina si difiere (cada barra se ubica con su área real: no se
    promedia As/N como ARCO, E7).
    """

    bar: str
    n_x: int = 0
    n_y: int = 0
    n_circ: int = 0
    corner_bar: str | None = None

    @property
    def main(self) -> Bar:
        return bar(self.bar)

    @property
    def corner(self) -> Bar:
        return bar(self.corner_bar) if self.corner_bar else self.main

    def count(self, shape: Shape) -> int:
        if shape == Shape.CIRC:
            return self.n_circ
        return 2 * self.n_x + 2 * self.n_y - 4

    def area_mm2(self, shape: Shape) -> float:
        if shape == Shape.CIRC:
            return self.n_circ * self.main.area_mm2
        return 4 * self.corner.area_mm2 + (self.count(shape) - 4) * self.main.area_mm2

    @property
    def db_min_mm(self) -> float:
        return min(self.main.db_mm, self.corner.db_mm)

    @property
    def db_max_mm(self) -> float:
        return max(self.main.db_mm, self.corner.db_mm)

    def describe(self, shape: Shape) -> str:
        if shape == Shape.CIRC:
            return f"{self.n_circ}{self.bar}"
        n = self.count(shape)
        if self.corner_bar and self.corner_bar != self.bar:
            return f"4{self.corner_bar} + {n - 4}{self.bar} ({self.n_x}×{self.n_y})"
        return f"{n}{self.bar} ({self.n_x}×{self.n_y})"


@dataclass(frozen=True)
class TransverseBars:
    """Refuerzo transversal.

    s_lo_mm: separación dentro de lo (zona confinada, extremos) y en la zona de traslapo DES.
    s_mid_mm: separación fuera de lo.
    legs_x / legs_y: ramas paralelas a x / y (ver docstring del módulo). Circular: 2 (fijo).
    lo_mm: longitud confinada provista en cada extremo; None = la requerida.
    hook: gancho de estribos/ganchos suplementarios; None = no declarado (no se verifica).
    """

    bar: str
    s_lo_mm: float
    s_mid_mm: float
    legs_x: int = 2
    legs_y: int = 2
    lo_mm: float | None = None
    hook: HookKind | None = None

    @property
    def tie(self) -> Bar:
        return bar(self.bar)


@dataclass(frozen=True)
class SpliceDetail:
    """Traslapo de las barras longitudinales (salida de diseño/verificación)."""

    length_mm: float
    start_mm: float  # medido desde la cara superior de la losa inferior
    end_mm: float
    zone_start_mm: float  # zona permitida
    zone_end_mm: float
    splice_class: str
    clause: str


@dataclass(frozen=True)
class ColumnReinforcement:
    longitudinal: LongitudinalBars
    transverse: TransverseBars
    splice: SpliceDetail | None = None  # lo calcula el módulo; se ignora como entrada
