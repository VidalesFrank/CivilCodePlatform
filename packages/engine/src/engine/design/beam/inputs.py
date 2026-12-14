"""Entradas y salidas específicas del módulo de vigas (ver methodology/01_vigas.md §9).

Unidades (contrato): longitudes de geometría y estaciones en m; diámetros, recubrimientos,
separaciones de estribos y anchos de apoyo en mm; áreas en mm²; kN, kN·m, kN/m.

Convenciones de demanda (`engine.design.types.Demand`):
- `station_m` en un eje único a lo largo de toda la viga (las caras de cada vano se dan
  en ese mismo eje con `BeamSpan.face_i_m` / `face_j_m`).
- `M3 > 0` tracciona la fibra inferior (momento positivo de viga, convención ETABS);
  si el modelo usa la contraria, `BeamInput.m3_sagging_positive=False`.
- `V2`: solo se usa su valor absoluto.
- `P > 0` compresión (contrato).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Literal

from ..common.cover import Exposure
from ..common.materials import Materials
from ..common.rebar import bar as _bar

Zone = Literal["I", "C", "J"]
Face = Literal["top", "bottom"]
ZONES: tuple[Zone, ...] = ("I", "C", "J")


class SupportKind(StrEnum):
    COLUMN = "column"  # nudo viga-columna: extremo restringido (rótula esperada en la cara)
    WALL = "wall"  # muro (también extremo restringido)
    BEAM = "beam"  # apoyo indirecto sobre otra viga (sin rótula de pórtico)
    FREE = "free"  # extremo libre de voladizo


@dataclass(frozen=True)
class Support:
    kind: SupportKind = SupportKind.COLUMN
    c1_mm: float | None = None  # dimensión del apoyo paralela al eje de la viga
    c2_mm: float | None = None  # dimensión del apoyo perpendicular a la viga
    beam_continues: bool | None = None  # None: se infiere (interior si hay vano a ambos lados)

    @property
    def restrained(self) -> bool:
        """Extremo donde se forma rótula por sismo (cara de columna o muro)."""
        return self.kind in (SupportKind.COLUMN, SupportKind.WALL)


@dataclass(frozen=True)
class BeamSpan:
    """Un vano entre caras de apoyo.

    Carga gravitacional para el cortante por capacidad (C.21.5.4.1 / C.21.3.3): se da
    `wu_kN_m` (carga uniforme mayorada de la combinación gravitacional asociada al sismo,
    p. ej. 1.2D + 1.0L) **o** `gravity_combo` (nombre de una combinación presente en el
    DemandSet cuyo V2 se interpola). El módulo nunca la inventa.

    `ve_E_kN`: cortante máximo debido solo a E (sin mayorar adicionalmente), para la
    opción (b) de C.21.3.3 en DMO (Vu con E duplicado). Si falta, DMO usa solo la opción (a).
    """

    id: str
    face_i_m: float
    face_j_m: float
    wu_kN_m: float | None = None
    gravity_combo: str | None = None
    ve_E_kN: float | None = None

    @property
    def Ln_m(self) -> float:
        return self.face_j_m - self.face_i_m


@dataclass(frozen=True)
class BeamInput:
    b_m: float
    h_m: float
    materials: Materials
    spans: tuple[BeamSpan, ...]
    supports: tuple[Support, ...]  # len(spans) + 1, de izquierda a derecha
    lateral_system: bool = True  # hace parte del sistema de resistencia sísmica
    clear_cover_mm: float | None = None  # recubrimiento libre al estribo; prevalece sobre opts
    exposure: Exposure = Exposure.INTERIOR
    m3_sagging_positive: bool = True
    name: str = ""

    def __post_init__(self) -> None:
        if not self.spans:
            raise ValueError("La viga necesita al menos un vano")
        if len(self.supports) != len(self.spans) + 1:
            raise ValueError("supports debe tener len(spans) + 1 elementos")
        if self.b_m <= 0 or self.h_m <= 0:
            raise ValueError("b y h deben ser positivos")
        for s in self.spans:
            if s.Ln_m <= 0:
                raise ValueError(f"Vano {s.id}: la cara j debe estar a la derecha de la cara i")

    @property
    def b_mm(self) -> float:
        return self.b_m * 1000.0

    @property
    def h_mm(self) -> float:
        return self.h_m * 1000.0


# --------------------------------------------------------------------------- refuerzo


@dataclass(frozen=True)
class FaceBars:
    """Barras de una cara en una zona: ((designación, cantidad), ...). Admite calibres mezclados."""

    bars: tuple[tuple[str, int], ...]

    def __post_init__(self) -> None:
        for lbl, n in self.bars:
            _bar(lbl)  # valida la designación (lanza KeyError si no existe)
            if n < 0:
                raise ValueError("Cantidad de barras negativa")

    @staticmethod
    def of(label: str, n: int) -> FaceBars:
        return FaceBars(((label, n),))

    @staticmethod
    def from_dict(d: Mapping[str, int]) -> FaceBars:
        return FaceBars(tuple((k, v) for k, v in d.items() if v))

    @property
    def n(self) -> int:
        return sum(n for _, n in self.bars)

    @property
    def area_mm2(self) -> float:
        return sum(_bar(lbl).area_mm2 * n for lbl, n in self.bars)

    @property
    def db_min_mm(self) -> float:
        return min((_bar(lbl).db_mm for lbl, n in self.bars if n > 0), default=0.0)

    @property
    def db_max_mm(self) -> float:
        return max((_bar(lbl).db_mm for lbl, n in self.bars if n > 0), default=0.0)

    def label(self) -> str:
        return " + ".join(f"{n}{lbl}" for lbl, n in self.bars if n > 0) or "—"


@dataclass(frozen=True)
class StirrupZone:
    """Estribos de una zona. `legs` = ramas verticales (no número de estribos)."""

    bar: str
    legs: int
    s_mm: float
    count: int
    first_mm: float = 50.0  # distancia de la cara al primer estribo (solo zonas I/J)

    @property
    def Av_mm2(self) -> float:
        return self.legs * _bar(self.bar).area_mm2

    @property
    def covered_mm(self) -> float:
        """Longitud cubierta desde la cara: primer estribo + (n − 1)·s."""
        return self.first_mm + max(self.count - 1, 0) * self.s_mm

    def label(self) -> str:
        return f"{self.count}E{self.bar} ({self.legs} ramas) @ {self.s_mm:.0f} mm"


@dataclass(frozen=True)
class Splice:
    """Traslapo de barras corridas: inicia en x_start_m (desde la cara i) con longitud length_m."""

    face: Face
    x_start_m: float
    length_m: float
    bar: str


@dataclass(frozen=True)
class SpanReinforcement:
    """Refuerzo de un vano.

    `top[z]` / `bottom[z]` = TODAS las barras presentes en la zona z (incluidas las corridas).
    `*_continuous` = subconjunto que corre a lo largo de todo el vano.

    Extensión de las zonas de flexión, medida desde la cara (m): en la zona I de la cara
    superior, por ejemplo, están presentes todas las barras `top["I"]` en [0, top_zone_i_m].
    Si no se dan: para la cara superior se derivan de `top_bar_length_*_m − max(d, 12db)`
    (C.12.10.3) y, si tampoco se dan, se supone Ln/4 (se advierte).
    """

    span_id: str
    top: Mapping[Zone, FaceBars]
    bottom: Mapping[Zone, FaceBars]
    top_continuous: FaceBars
    bottom_continuous: FaceBars
    stirrups: Mapping[Zone, StirrupZone]
    top_zone_i_m: float | None = None
    top_zone_j_m: float | None = None
    bottom_zone_i_m: float | None = None
    bottom_zone_j_m: float | None = None
    top_bar_length_i_m: float | None = None  # longitud física del bastón superior desde la cara
    top_bar_length_j_m: float | None = None
    splices: tuple[Splice, ...] = ()


@dataclass(frozen=True)
class BeamReinforcement:
    spans: tuple[SpanReinforcement, ...]

    def for_span(self, span_id: str) -> SpanReinforcement:
        for s in self.spans:
            if s.span_id == span_id:
                return s
        raise KeyError(f"No hay refuerzo para el vano {span_id}")


# --------------------------------------------------------------------------- salidas


@dataclass(frozen=True)
class EndMoments:
    """Resistencias a flexión en la cara de un extremo (para cortante por capacidad y el
    futuro módulo de nudos: columna fuerte–viga débil, C.21.6.2.2).

    Mn con fy (φ = 1); Mpr con 1.25·fy (φ = 1). Sección rectangular de la viga, con acero a
    compresión, sin aporte de losa (el módulo de nudos debe sumar la losa en el ancho
    efectivo cuando corresponda)."""

    span_id: str
    end: Literal["I", "J"]
    Mn_neg_kNm: float
    Mn_pos_kNm: float
    Mpr_neg_kNm: float
    Mpr_pos_kNm: float


@dataclass(frozen=True)
class SpliceZone:
    face: Face
    x_from_m: float
    x_to_m: float
    lap_mm: float
    stirrup_s_max_mm: float | None  # None: sin requisito adicional
    clause: str


@dataclass(frozen=True)
class SpanDetailing:
    span_id: str
    Lo_mm: float | None  # longitud de confinamiento (2h) en DES/DMO; None en DMI
    s0_max_mm: float | None  # separación máxima en zona confinada; None en DMI
    s_max_mm: float
    top_extra_length_i_m: float | None  # bastón superior (desde la cara)
    top_extra_length_j_m: float | None
    bottom_extra_from_m: float | None  # barras adicionales inferiores de centro
    bottom_extra_to_m: float | None
    bottom_extra_length_i_m: float | None  # adicionales inferiores en apoyo (sismo)
    bottom_extra_length_j_m: float | None
    ld_top_mm: float
    ld_bottom_mm: float
    ldh_top_mm: float
    ldh_bottom_mm: float
    splice_zones: tuple[SpliceZone, ...] = ()
    notes: tuple[str, ...] = ()


@dataclass(frozen=True)
class BeamDesign:
    """Lo que devuelve `design()` en `DesignResult.reinforcement`."""

    reinforcement: BeamReinforcement
    end_moments: tuple[EndMoments, ...] = ()
    detailing: tuple[SpanDetailing, ...] = ()
    extra: Mapping[str, object] = field(default_factory=dict)
