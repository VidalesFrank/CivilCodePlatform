"""Entradas del módulo de muros estructurales — NSR-10 C.21.9 (DES/DMO) y C.11.9/C.14 (DMI).

Unidades: geometría de sección en mm, alturas en m, fuerzas kN / kN·m, esfuerzos MPa.
Ejes de la sección (los del núcleo `common.interaction`): **y a lo largo del muro (lw)**,
**x a través del espesor (tw)**. Extremo `neg` = y = −lw/2 (extremo I de ETABS),
extremo `pos` = y = +lw/2 (extremo D). Convención de demandas: P > 0 compresión;
**M3 > 0 comprime el extremo `pos`**; M2 es flexión fuera del plano.

Nada se inventa: sin demandas para una sección, sin δu con el método de
deformaciones o con geometría incoherente el módulo lanza `WallInputError`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Literal

from ..common.materials import Materials
from ..types import Demand, DemandSet

End = Literal["neg", "pos"]
ENDS: tuple[End, End] = ("neg", "pos")


class WallInputError(ValueError):
    """Datos de entrada insuficientes o incoherentes (nunca se suplen con valores por defecto)."""


class EBMethod(StrEnum):
    """Método para decidir elementos de borde especiales (C.21.9.6.1)."""

    DISPLACEMENT = "displacement"  # C.21.9.6.2
    STRESS = "stress"  # C.21.9.6.3
    BOTH = "both"  # requiere si cualquiera de los dos lo pide (conservador)


# --------------------------------------------------------------------------- geometría


@dataclass(frozen=True)
class Flange:
    """Aleta en un extremo del alma (muros T, L, C).

    width_mm: longitud total de la aleta medida en x (perpendicular al alma), incluye el alma.
    thickness_mm: espesor de la aleta medido en y (a lo largo del alma).
    offset_mm: x del centro de la aleta respecto al eje del alma (T: 0; L/C: ±(width − tw)/2).
    max_overhang_mm: mitad de la distancia al alma adyacente (C.21.9.5.2(a)); None = sin dato.
    """

    width_mm: float
    thickness_mm: float
    offset_mm: float = 0.0
    max_overhang_mm: float | None = None


@dataclass(frozen=True)
class WallSection:
    """Sección del muro en un piso (ordenar de abajo hacia arriba en `WallDesignInput`)."""

    story: str
    z_bot_m: float
    z_top_m: float
    tw_mm: float
    lw_mm: float  # longitud total del alma, incluidas las aletas de los extremos
    flange_neg: Flange | None = None
    flange_pos: Flange | None = None
    fc_MPa: float | None = None  # None = el de `WallDesignInput.materials`
    segment_hw_m: float | None = None  # altura del segmento (pila de muro), C.21.9.4.2
    is_pier: bool = False  # segmento vertical de muro (wall pier)

    @property
    def height_m(self) -> float:
        return self.z_top_m - self.z_bot_m

    @property
    def Acv_mm2(self) -> float:
        """Área del alma que resiste el cortante en el plano (C.21.9.4.1)."""
        return self.tw_mm * self.lw_mm

    def flange(self, end: End) -> Flange | None:
        return self.flange_neg if end == "neg" else self.flange_pos


@dataclass(frozen=True)
class PierGroup:
    """Pilas de muro que comparten una fuerza lateral común (C.21.9.4.4, tope 0.66√f'c·Acv)."""

    Acv_total_mm2: float
    Vu_total_kN: float
    combo: str | None = None


@dataclass(frozen=True)
class BuildingUse:
    """Datos de la edificación para la excepción de cuantías de C.21.9.2.2.

    use_group: Grupo de Uso según A.2.5.1 ("I" ocupación normal, "II", "III", "IV").
    stories: número de pisos de la edificación.
    housing_only: destinada exclusivamente a vivienda.
    """

    use_group: Literal["I", "II", "III", "IV"]
    stories: int
    housing_only: bool

    def __post_init__(self) -> None:
        if self.use_group not in ("I", "II", "III", "IV"):
            raise WallInputError(f"Grupo de Uso {self.use_group!r} no existe (A.2.5.1: I, II, III o IV)")
        if self.stories < 1:
            raise WallInputError("stories debe ser ≥ 1")

    @property
    def c21922(self) -> bool:
        """C.21.9.2.2: Grupo de Uso I (A.2.5.1.4), hasta tres pisos y solo vivienda."""
        return self.use_group == "I" and self.stories <= 3 and self.housing_only

    def describe(self) -> str:
        return (f"Grupo de Uso {self.use_group}, {self.stories} pisos, "
                f"{'solo vivienda' if self.housing_only else 'no exclusivamente vivienda'}")


@dataclass(frozen=True)
class WallDemand(Demand):
    """Demanda de muro ligada a un piso. `location`: 'top' | 'bottom' | '' (estación del pier)."""

    story: str = ""
    location: str = ""


@dataclass(frozen=True)
class WallDesignInput:
    label: str
    sections: tuple[WallSection, ...]  # de abajo hacia arriba
    materials: Materials
    hw_m: float  # altura TOTAL del muro (no la del piso): αc, δu/hw, extensión de EB
    delta_u_m: float | None = None  # desplazamiento de diseño en el tope, en el plano (C.21.9.6.2)
    eb_method: EBMethod = EBMethod.BOTH
    continuous_single_critical: bool = True  # condición de aplicabilidad de C.21.9.6.2
    critical_story: str | None = None  # None = la sección más baja
    c_combos: tuple[str, ...] | None = None  # combos para c (deformaciones); None = las sísmicas
    clear_cover_mm: float | None = None  # None = opts.clear_cover_mm o 20 mm (C.7.7.1c)
    base_on_footing: bool = True  # C.21.9.6.4(d): EB termina en zapata/losa ⇒ 300 mm
    pier_group: PierGroup | None = None
    biaxial: bool = False  # incluir M2 (fuera del plano) con check_biaxial del núcleo
    fy_mesh_MPa: float | None = None  # reservado (malla 490 MPa): el núcleo P-M usa un único fy
    building: BuildingUse | None = None  # C.21.9.2.2; None = no declarada ⇒ no se aplica la excepción

    def __post_init__(self) -> None:
        if not self.sections:
            raise WallInputError(f"{self.label}: el muro no tiene secciones")
        stories = [s.story for s in self.sections]
        if len(set(stories)) != len(stories):
            raise WallInputError(f"{self.label}: pisos repetidos {stories}")
        for s in self.sections:
            if s.tw_mm <= 0 or s.lw_mm <= 0 or s.height_m <= 0:
                raise WallInputError(f"{self.label}/{s.story}: tw, lw y altura deben ser > 0")
            if s.tw_mm > s.lw_mm:
                raise WallInputError(f"{self.label}/{s.story}: tw > lw (¿ejes invertidos?)")
        for a, b in zip(self.sections, self.sections[1:], strict=False):
            if b.z_bot_m < a.z_bot_m:
                raise WallInputError(f"{self.label}: secciones no ordenadas de abajo hacia arriba")
        span = max(s.z_top_m for s in self.sections) - min(s.z_bot_m for s in self.sections)
        if self.hw_m <= 0 or self.hw_m < span - 1e-6:
            raise WallInputError(
                f"{self.label}: hw = {self.hw_m} m debe ser la altura total del muro "
                f"(≥ {span:.2f} m cubiertos por las secciones)"
            )
        if self.delta_u_m is not None and self.delta_u_m < 0:
            raise WallInputError(f"{self.label}: δu negativo")
        if self.critical_story is not None and self.critical_story not in stories:
            raise WallInputError(f"{self.label}: piso crítico {self.critical_story!r} no existe")

    def section(self, story: str) -> WallSection:
        for s in self.sections:
            if s.story == story:
                return s
        raise WallInputError(f"{self.label}: piso {story!r} no existe")

    @property
    def critical(self) -> WallSection:
        return self.section(self.critical_story) if self.critical_story else self.sections[0]

    def materials_for(self, s: WallSection) -> Materials:
        if s.fc_MPa is None or s.fc_MPa == self.materials.fc_MPa:
            return self.materials
        m = self.materials
        return Materials(s.fc_MPa, m.fy_MPa, m.fyt_MPa, m.Es_MPa, m.lambda_)


def demands_by_story(inp: WallDesignInput, demands: DemandSet) -> dict[str, tuple[Demand, ...]]:
    """Asigna demandas a pisos. Un muro de una sola sección acepta `Demand` simples.

    Lanza `WallInputError` si alguna sección queda sin demandas (nunca se inventan).
    """
    out: dict[str, list[Demand]] = {s.story: [] for s in inp.sections}
    single = len(inp.sections) == 1
    for d in demands.demands:
        story = getattr(d, "story", "")
        if not story:
            if not single:
                raise WallInputError(
                    f"{inp.label}: demanda '{d.combo}' sin piso en un muro de varias secciones "
                    "(usar WallDemand(story=...))"
                )
            story = inp.sections[0].story
        if story not in out:
            continue  # demandas de pisos no incluidos en el diseño
        out[story].append(d)
    missing = [k for k, v in out.items() if not v]
    if missing:
        raise WallInputError(f"{inp.label}: sin demandas para los pisos {missing}")
    return {k: tuple(v) for k, v in out.items()}


# --------------------------------------------------------------------------- refuerzo


@dataclass(frozen=True)
class WebReinforcement:
    """Refuerzo distribuido del alma (también se usa en las aletas)."""

    curtains: int  # 1 o 2 cortinas
    vertical_bar: str
    vertical_spacing_mm: float
    horizontal_bar: str
    horizontal_spacing_mm: float
    horizontal_hooked: bool = False  # gancho estándar del horizontal en los extremos

    def __post_init__(self) -> None:
        if self.curtains not in (1, 2):
            raise WallInputError("curtains debe ser 1 o 2")
        if self.vertical_spacing_mm <= 0 or self.horizontal_spacing_mm <= 0:
            raise WallInputError("separaciones del alma deben ser > 0")


@dataclass(frozen=True)
class BoundaryElement:
    """Refuerzo concentrado en un extremo (EB especial o borde no especial).

    length_mm: longitud medida desde la cara exterior del extremo (incluye la aleta).
    n_bars: barras longitudinales en el alma del EB, en 2 filas (número par).
    legs_across: ramas que cruzan el espesor (confinan en la dirección de lw).
    legs_along: ramas paralelas a lw (confinan a través del espesor).
    height_m: no se usa por piso; la extensión vertical sale de los pisos con EB especial.
    """

    length_mm: float
    bar: str
    n_bars: int
    special: bool = False
    hoop_bar: str | None = None
    hoop_spacing_mm: float | None = None
    legs_across: int = 2
    legs_along: int = 2

    def __post_init__(self) -> None:
        if self.n_bars < 2 or self.n_bars % 2:
            raise WallInputError("n_bars del borde debe ser par y ≥ 2 (dos filas)")
        if self.length_mm <= 0:
            raise WallInputError("length_mm del borde debe ser > 0")
        if self.special and (self.hoop_bar is None or not self.hoop_spacing_mm):
            raise WallInputError("un EB especial necesita hoop_bar y hoop_spacing_mm")


class SpliceType(StrEnum):
    LAP = "lap"  # traslapo a tracción (C.12.15)
    MECHANICAL_T1 = "mechanical_t1"  # empalme mecánico tipo 1 (C.21.1.6.1(a); ubicación C.21.1.6.2)
    MECHANICAL_T2 = "mechanical_t2"  # empalme mecánico tipo 2 (desarrolla fu de la barra)
    WELDED = "welded"  # empalme soldado (C.21.1.7)


@dataclass(frozen=True)
class SpliceDetail:
    """Empalmes del refuerzo del piso (en la base del piso para el vertical).

    *_lap_mm: longitud de traslapo colocada; None = no hay empalme de ese refuerzo en el piso.
    fraction_spliced: fracción del refuerzo empalmada en una misma sección (C.12.15.2).
    """

    vertical_type: SpliceType = SpliceType.LAP
    web_vertical_lap_mm: float | None = None
    boundary_lap_mm: float | None = None
    horizontal_lap_mm: float | None = None
    fraction_spliced: float = 1.0


@dataclass(frozen=True)
class StoryReinforcement:
    story: str
    web: WebReinforcement
    end_neg: BoundaryElement | None = None
    end_pos: BoundaryElement | None = None
    splices: SpliceDetail | None = None

    def end(self, e: End) -> BoundaryElement | None:
        return self.end_neg if e == "neg" else self.end_pos


@dataclass(frozen=True)
class WallReinforcement:
    stories: tuple[StoryReinforcement, ...]
    support_extension_mm: float | None = None  # extensión del confinamiento en el apoyo (C.21.9.6.4d)
    notes: tuple[str, ...] = field(default=())

    def for_story(self, story: str) -> StoryReinforcement:
        for r in self.stories:
            if r.story == story:
                return r
        raise WallInputError(f"Sin refuerzo para el piso {story!r}")
