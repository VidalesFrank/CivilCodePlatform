"""Entradas del módulo de grupos de pilotes con dado (cabezal) — NSR-10 C.15, C.11, C-A, C.21.12 y Título H.

Unidades: geometría en m, fuerzas kN, momentos kN·m, recubrimientos y diámetros en mm.

Ejes LOCALES del dado (el worker rota las fuerzas si el dado está girado en planta): origen
arbitrario; el polígono, los pilotes y la columna se dan en el mismo sistema.

Demandas = acciones de la columna SOBRE el dado, en la cara superior, regla de la mano derecha
(misma convención que `engine.design.footing`; el worker convierte las reacciones de ETABS,
que actúan sobre la estructura, cambiando su signo):
    P  > 0 compresión (kN)
    M2 = Mx momento alrededor de x ⇒ Mx > 0 comprime los pilotes del lado −y
    M3 = My momento alrededor de y ⇒ My > 0 comprime los pilotes del lado +x
    V2 = Vx, V3 = Vy cortantes en la cara superior (llegan a la cabeza de los pilotes con
         brazo h: My += Vx·h, Mx −= Vy·h).
(ARCO trataba MX y MY con signos inconsistentes entre sí, §2.3 de la metodología.)

Servicio (`service_combos`) → geotecnia de los pilotes (Qc, Qt, Qlat admisibles).
Mayoradas (`factored_combos`) → todo lo estructural (pilotes, puntal-tensor, cortante, flexión).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from ..common.materials import Materials
from ..common.rebar import Bar, bar
from ..pier.inputs import TransverseKind

Point = tuple[float, float]


@dataclass(frozen=True)
class PileType:
    """Tipo de pilote (catálogo del proyecto).

    Qc/Qt/Qlat_allow_kN: capacidades ADMISIBLES del estudio de suelos (servicio). Qt = 0 ⇒
    el pilote no admite tracción. Qlat None ⇒ la carga lateral se reporta sin verificar.
    Qc_allow_seismic_kN: admisible para combinaciones sísmicas de servicio (None ⇒ Qc).
    materials: None ⇒ los del dado. n_bars/bar: refuerzo longitudinal (None ⇒ sin verificar la
    sección estructural salvo concreto simple — se reporta). transverse_*: espiral/aros.
    fixity_depth_m: longitud equivalente de empotramiento (cabeza empotrada en el dado):
    Mu,cabeza = Vu,pilote·Lf/2. None ⇒ el momento por carga lateral no se verifica (advertencia).
    head_plastic_hinge: rótula prevista en la cabeza (Nota de la Tabla C.15.11-1); None ⇒ valor
    por defecto del nivel (engine.design.pier.levels).
    """

    name: str
    D_m: float
    Qc_allow_kN: float
    Qt_allow_kN: float = 0.0
    Qlat_allow_kN: float | None = None
    Qc_allow_seismic_kN: float | None = None
    materials: Materials | None = None
    n_bars: int | None = None
    bar: str | None = None
    transverse_bar: str | None = None
    pitch_conf_mm: float | None = None
    pitch_mm: float | None = None
    transverse_kind: TransverseKind = TransverseKind.SPIRAL
    length_m: float = 20.0
    cover_mm: float = 75.0
    fixity_depth_m: float | None = None
    head_plastic_hinge: bool | None = None

    def __post_init__(self) -> None:
        if self.D_m <= 0 or self.Qc_allow_kN <= 0 or self.Qt_allow_kN < 0:
            raise ValueError(f"Tipo de pilote {self.name}: D y Qc deben ser > 0, Qt ≥ 0")
        if (self.n_bars is None) != (self.bar is None):
            raise ValueError(f"Tipo de pilote {self.name}: n_bars y bar van juntos")
        if self.bar is not None:
            bar(self.bar)

    @property
    def area_m2(self) -> float:
        return math.pi * self.D_m**2 / 4.0


@dataclass(frozen=True)
class PileSlot:
    x_m: float
    y_m: float
    type_name: str


@dataclass(frozen=True)
class CapGeometry:
    """Dado de planta poligonal (vértices CCW) y espesor h; columna rectangular (o circular)
    de lados bx, by centrada en (col_x_m, col_y_m)."""

    polygon_m: tuple[Point, ...]
    thickness_m: float
    column_bx_m: float
    column_by_m: float
    col_x_m: float = 0.0
    col_y_m: float = 0.0
    column_circular: bool = False

    def __post_init__(self) -> None:
        if len(self.polygon_m) < 3:
            raise ValueError("El polígono del dado necesita ≥ 3 vértices")
        if self.thickness_m <= 0 or self.column_bx_m <= 0 or self.column_by_m <= 0:
            raise ValueError("Espesor y dimensiones de columna deben ser > 0")

    @classmethod
    def rectangle(cls, Bx_m: float, By_m: float, thickness_m: float, column_bx_m: float,
                  column_by_m: float | None = None, **kw: float | bool) -> CapGeometry:
        x, y = Bx_m / 2.0, By_m / 2.0
        return cls(((-x, -y), (x, -y), (x, y), (-x, y)), thickness_m, column_bx_m,
                   column_by_m if column_by_m is not None else column_bx_m, **kw)  # type: ignore[arg-type]

    def with_thickness(self, h_m: float) -> CapGeometry:
        return CapGeometry(self.polygon_m, h_m, self.column_bx_m, self.column_by_m, self.col_x_m, self.col_y_m,
                           self.column_circular)

    @property
    def column_eq(self) -> tuple[float, float]:
        """C.15.3: columna circular ⇒ cuadrado de igual área."""
        if self.column_circular:
            s = self.column_bx_m * math.sqrt(math.pi) / 2.0
            return s, s
        return self.column_bx_m, self.column_by_m

    @property
    def column_area_m2(self) -> float:
        if self.column_circular:
            return math.pi * self.column_bx_m**2 / 4.0
        return self.column_bx_m * self.column_by_m


@dataclass(frozen=True)
class PileCapInput:
    """Datos de un dado con su grupo de pilotes.

    Df_m: profundidad de desplante (cara inferior del dado) para el relleno sobre el dado; None ⇒
    sin relleno. include_weight: suma peso del dado + relleno a las reacciones de los pilotes
    (servicio ×1.0; mayoradas ×company["cap_weight_factor_max"] (1.2) para compresión y
    ×company["cap_weight_factor_min"] (0.9) para tracción, B.2.4). Las verificaciones del dado
    mismo (puntal-tensor, cortante, flexión) usan solo las reacciones debidas a la columna: el
    peso propio se equilibra localmente.
    column_bar: barra longitudinal de la columna (anclaje en el dado, C.21.12.2.1).
    Aa: coeficiente de aceleración pico efectiva (A.2.2), solo para reportar la fuerza mínima de
    las vigas de amarre 0.25·Aa·Pu (C.15.13.1(a) → A.3.6.4.2); None ⇒ no se reporta.
    """

    geometry: CapGeometry
    materials: Materials
    piles: tuple[PileSlot, ...]
    pile_types: tuple[PileType, ...]
    service_combos: tuple[str, ...]
    factored_combos: tuple[str, ...]
    cover_bottom_mm: float = 75.0  # C.7.7.1(a)
    cover_top_mm: float = 50.0  # C.7.7.1(b)
    cover_side_mm: float = 75.0
    Df_m: float | None = None
    gamma_c_kN_m3: float = 24.0
    gamma_soil_kN_m3: float = 18.0
    include_weight: bool = True
    column_bar: str | None = None
    Aa: float | None = None

    def __post_init__(self) -> None:
        if not self.piles:
            raise ValueError("El dado no tiene pilotes")
        names = {t.name for t in self.pile_types}
        missing = {p.type_name for p in self.piles} - names
        if missing:
            raise ValueError(f"Tipos de pilote no definidos: {sorted(missing)}")
        if set(self.service_combos) & set(self.factored_combos):
            raise ValueError("Una combinación no puede ser de servicio y mayorada a la vez")
        if self.cover_bottom_mm < 75.0:
            raise ValueError("C.7.7.1(a): recubrimiento inferior contra el suelo ≥ 75 mm")
        if self.column_bar is not None:
            bar(self.column_bar)
        if self.Aa is not None and not 0.0 < self.Aa <= 0.6:
            raise ValueError(f"Aa = {self.Aa} fuera de rango (0, 0.6]: Aa es adimensional (A.2.2)")

    def ptype(self, name: str) -> PileType:
        return next(t for t in self.pile_types if t.name == name)

    def pile_D(self, i: int) -> float:
        return self.ptype(self.piles[i].type_name).D_m


@dataclass(frozen=True)
class BarLayer:
    """n barras paralelas a un eje, uniformemente repartidas en el ancho del dado.
    hooked: gancho estándar de 90° en los extremos (C.12.5)."""

    bar: str
    n: int
    hooked: bool = True

    def __post_init__(self) -> None:
        bar(self.bar)
        if self.n < 2:
            raise ValueError("Se requieren al menos 2 barras por capa")

    @property
    def b(self) -> Bar:
        return bar(self.bar)

    @property
    def area_mm2(self) -> float:
        return self.n * self.b.area_mm2


@dataclass(frozen=True)
class CapReinforcement:
    """Parrilla inferior (x en la capa más baja por defecto), parrilla superior opcional.

    strut_reinf_ok: hay refuerzo que cruza los puntales según C-A.3.3 (Σ Asi·sinαi/(bs·si) ≥
    0.003) ⇒ βs = 0.75; si no, βs = 0.60λ (C-A.3.2.2). ARCO usaba 0.75 siempre (E11).
    """

    bottom_x: BarLayer
    bottom_y: BarLayer
    top_x: BarLayer | None = None
    top_y: BarLayer | None = None
    bottom_first: str = "x"
    strut_reinf_ok: bool = False

    def __post_init__(self) -> None:
        if self.bottom_first not in ("x", "y"):
            raise ValueError("bottom_first debe ser 'x' o 'y'")


@dataclass(frozen=True)
class PileCapDesign:
    """Contenido de DesignResult.reinforcement."""

    thickness_m: float
    reinforcement: CapReinforcement
    d_x_mm: float
    d_y_mm: float
    tie_bands: tuple[str, ...] = field(default_factory=tuple)
