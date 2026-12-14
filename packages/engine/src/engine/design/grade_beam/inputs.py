"""Entradas y salidas del módulo de vigas de fundación / de amarre (NSR-10 C.15.13, C.21.12.3).

Unidades: geometría en m, fuerzas en kN, momentos en kN·m, recubrimientos y diámetros en mm,
áreas de barra en mm².

Ejes: x a lo largo de la viga, desde el eje de la columna "i" (x = 0) hasta el eje de la
columna "j" (x = span_m). Convención de `engine.design.Demand` para esta viga:
    P  > 0 compresión (kN)
    M3 > 0 momento positivo (tracción ABAJO), M3 < 0 negativo (tracción ARRIBA)
    V2 cortante (kN)
    station_m = x (m)

Tres orígenes de demanda, todos EXPLÍCITOS (nunca se inventan cargas):
1. `tie`: fuerza de amarre sísmica T = 0.25·Aa·Pu (C.15.13.1(a) → A.3.6.4.2), en tracción y en
   compresión, en los tres niveles y en toda zona de amenaza. Obligatoria salvo renuncia explícita
   (`tie_waiver`).
2. `strap`: viga de enlace (strap) de una zapata medianera excéntrica en x = 0 — equilibrio
   con la zapata excéntrica, reacciones y diagramas M/V por combinación mayorada.
3. `settlement`: asentamiento diferencial Δ entre los extremos (dato del estudio de suelos)
   ⇒ M = 6·Ec·Ie·Δ/L², V = 12·Ec·Ie·Δ/L³ (viga empotrada-empotrada).
Además, `DemandSet` puede traer fuerzas internas de un análisis (p. ej. muros sobre la viga).
"""

from __future__ import annotations

from dataclasses import dataclass

from ..common.materials import Materials
from ..common.rebar import bar as _bar


@dataclass(frozen=True)
class GradeBeamGeometry:
    """Sección b × h (m); `span_m` = distancia entre ejes de columnas; `clear_span_m` = luz libre."""

    b_m: float
    h_m: float
    span_m: float
    clear_span_m: float

    def __post_init__(self) -> None:
        if min(self.b_m, self.h_m, self.span_m, self.clear_span_m) <= 0:
            raise ValueError("b, h, luz y luz libre deben ser > 0")
        if self.clear_span_m > self.span_m + 1e-9:
            raise ValueError("La luz libre no puede exceder la luz entre ejes")


@dataclass(frozen=True)
class TieForce:
    """Fuerza de amarre C.15.13.1(a) → A.3.6.4.2: T = 0.25·Aa·Pu,max.

    A.3.6.4.2 pide resistir en tracción o compresión una fuerza no menor de 0.25·Aa veces la "carga
    vertical total" del elemento de cimentación más cargado de los que la viga interconecta, además
    de las fuerzas que le transmita la superestructura. El numeral no dice si esa carga es mayorada:
    CivilCode usa la MAYORADA (cota superior; la fuerza resultante es de nivel de resistencia,
    A.3.6.2) — interpretación conservadora; el ingeniero puede entregar la de servicio si lo justifica.

    Aa: coeficiente de aceleración pico efectiva (A.2.2, adimensional; ARCO lo rotulaba "m²").
    Pu_max_column_kN: carga vertical MAYORADA del elemento (columna) más cargado de los que conecta.
    factor: 0.25 = mínimo de A.3.6.4.2; solo puede aumentarse.
    """

    Aa: float
    Pu_max_column_kN: float
    factor: float = 0.25

    def __post_init__(self) -> None:
        if not 0.0 < self.Aa <= 0.6:
            raise ValueError(f"Aa = {self.Aa} fuera de rango (0, 0.6]: Aa es adimensional (A.2.2), no un área")
        if self.factor < 0.25:
            raise ValueError(f"factor = {self.factor} < 0.25: A.3.6.4.2 fija T ≥ 0.25·Aa·P (mínimo normativo)")
        if self.Pu_max_column_kN <= 0:
            raise ValueError("Pu de la columna más cargada debe ser > 0 (mayorada, kN)")

    @property
    def T_kN(self) -> float:
        return self.factor * self.Aa * self.Pu_max_column_kN


@dataclass(frozen=True)
class StrapLoad:
    """Acciones MAYORADAS de la columna exterior (medianera) en una combinación.

    P_kN: axial de la columna (> 0 compresión). M_kNm: momento de la columna en su base en el
    plano de la viga, positivo si tiende a girar la columna hacia el interior (mismo sentido que
    P·e, aumenta el momento de la viga). Debe darse explícitamente (0.0 si el análisis da 0).
    """

    combo: str
    P_kN: float
    M_kNm: float
    seismic: bool = False


@dataclass(frozen=True)
class StrapAction:
    """Viga de enlace de una zapata medianera en x = 0 (columna exterior "i").

    col_width_m: dimensión c1 de la columna exterior a lo largo de la viga (su cara exterior
    está en el lindero). footing_length_m: dimensión B1 de la zapata medianera a lo largo de la
    viga, medida desde el lindero. La zapata interior (x = span_m) se supone concéntrica.
    Excentricidad e = B1/2 − c1/2 (entre el eje de la columna y el centro de la zapata).
    """

    col_width_m: float
    footing_length_m: float
    loads: tuple[StrapLoad, ...]

    def __post_init__(self) -> None:
        if self.col_width_m <= 0 or self.footing_length_m < self.col_width_m:
            raise ValueError("Se requiere 0 < c1 ≤ B1 en la zapata medianera")
        if not self.loads:
            raise ValueError("La viga de enlace necesita las cargas mayoradas de la columna exterior")

    @property
    def e_m(self) -> float:
        return self.footing_length_m / 2.0 - self.col_width_m / 2.0


@dataclass(frozen=True)
class DifferentialSettlement:
    """Asentamiento diferencial Δ entre extremos (del estudio geotécnico).

    I_factor: Ie/Ig de la sección fisurada (0.35, C.10.10.4.1 para vigas).
    load_factor: factor de la acción impuesta en combinaciones gravitacionales (1.2·T de
    B.2.4-2; T incluye el asentamiento diferencial, B.2.2). No se suma a las combinaciones
    sísmicas (B.2.4-5 y B.2.4-7 no contienen T).
    """

    delta_m: float
    I_factor: float = 0.35
    load_factor: float = 1.2

    def __post_init__(self) -> None:
        if self.delta_m <= 0:
            raise ValueError("Δ debe ser > 0 (m)")


@dataclass(frozen=True)
class GradeBeamInput:
    """Datos de una viga de fundación / amarre.

    clear_cover_mm: recubrimiento libre al estribo (C.7.7.1: 75 mm si se vacía contra el suelo;
    50 mm con formaleta expuesta al suelo, barras #6+).
    anchorage_available_mm: longitud recta disponible para anclar las barras longitudinales
    dentro de la zapata/dado o más allá de la columna (C.21.12.3.1). None ⇒ solo se reporta ld.
    anchorage_hooked: las barras terminan con gancho estándar de 90° (se compara con ldh, C.12.5).
    part_of_frame: la viga recibe flexión de columnas del sistema de resistencia sísmica
    (C.21.12.3.3 ⇒ en DES diseñar con C.21.5, módulo `beam`).
    tie_waiver: texto que justifica no aplicar la fuerza de amarre (decisión del ingeniero).
    """

    geometry: GradeBeamGeometry
    materials: Materials
    tie: TieForce | None = None
    strap: StrapAction | None = None
    settlement: DifferentialSettlement | None = None
    clear_cover_mm: float = 50.0
    anchorage_available_mm: float | None = None
    anchorage_hooked: bool = True
    part_of_frame: bool = False
    gamma_c_kN_m3: float = 24.0
    tie_waiver: str | None = None

    def __post_init__(self) -> None:
        if self.tie is None and not self.tie_waiver:
            raise ValueError(
                "Falta la fuerza de amarre (TieForce con Aa y Pu de la columna más cargada, C.15.13). "
                "Si no aplica, justificarlo en tie_waiver."
            )
        if self.clear_cover_mm < 40.0:
            raise ValueError("C.7.7.1: recubrimiento de elementos en contacto con el suelo ≥ 40 mm")


@dataclass(frozen=True)
class Stirrups:
    bar: str
    legs: int
    s_mm: float

    def __post_init__(self) -> None:
        _bar(self.bar)
        if self.legs < 2 or self.s_mm <= 0:
            raise ValueError("Estribos: ≥ 2 ramas y s > 0")

    @property
    def Av_mm2(self) -> float:
        return self.legs * _bar(self.bar).area_mm2


@dataclass(frozen=True)
class GradeBeamReinforcement:
    """Barras continuas superiores e inferiores (una capa cada cara) y estribos cerrados."""

    top_bar: str
    n_top: int
    bottom_bar: str
    n_bottom: int
    stirrups: Stirrups

    def __post_init__(self) -> None:
        _bar(self.top_bar)
        _bar(self.bottom_bar)
        if self.n_top < 2 or self.n_bottom < 2:
            raise ValueError("Se requieren al menos 2 barras continuas por cara")

    @property
    def As_top_mm2(self) -> float:
        return self.n_top * _bar(self.top_bar).area_mm2

    @property
    def As_bottom_mm2(self) -> float:
        return self.n_bottom * _bar(self.bottom_bar).area_mm2

    @property
    def Ast_mm2(self) -> float:
        return self.As_top_mm2 + self.As_bottom_mm2


@dataclass(frozen=True)
class StrapReaction:
    """Equilibrio de la viga de enlace en una combinación (para el módulo de zapatas)."""

    combo: str
    R_ext_kN: float  # reacción de la zapata medianera (centrada en su planta)
    delta_P_int_kN: float  # alivio de la carga sobre la zapata interior (P_int,ef = P_int − ΔP)
    M_max_kNm: float  # momento negativo máximo de la viga (tracción arriba, < 0)
    x_Mmax_m: float


@dataclass(frozen=True)
class GradeBeamDesign:
    """Contenido de DesignResult.reinforcement."""

    geometry: GradeBeamGeometry
    reinforcement: GradeBeamReinforcement
    tie_force_kN: float | None
    strap_reactions: tuple[StrapReaction, ...]
    ld_required_mm: float
    lap_splice_mm: float
    stirrup_hook: str
    notes: tuple[str, ...] = ()
