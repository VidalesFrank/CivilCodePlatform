"""Entradas y salidas del módulo de muros no estructurales de mampostería (NSR-10 A.9 + Título D).

Unidades: m, kN, kPa, MPa; diámetros y recubrimientos en mm; áreas de barra en mm². Todo por
metro de longitud de muro (b = 1 m) salvo que se diga otra cosa.

Ningún valor de carga tiene default: Sa, Aa, Fa, I, alturas, pesos y derivas son obligatorios
(regla del ingeniero: "nunca inventar cargas"). ap y Rp salen de la Tabla A.9.5-1 y de A.9.4.9
según el tipo de elemento y el anclaje; ap puede sobreescribirse solo con un análisis dinámico
(A.9.4.2.2).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from enum import StrEnum

from ..common.rebar import bar as _bar


class PerformanceGrade(StrEnum):
    """Grado de desempeño de los elementos no estructurales (A.9.2.1)."""

    SUPERIOR = "superior"
    BUENO = "bueno"
    BAJO = "bajo"


class UseGroup(StrEnum):
    """Grupo de uso de la edificación (A.2.5.1)."""

    I = "I"  # noqa: E741
    II = "II"
    III = "III"
    IV = "IV"


class HazardZone(StrEnum):
    """Zona de amenaza sísmica (A.2.3)."""

    BAJA = "baja"
    INTERMEDIA = "intermedia"
    ALTA = "alta"


class NSWallKind(StrEnum):
    """Filas de la Tabla A.9.5-1 aplicables a muros de mampostería."""

    FACADE = "facade"  # fachada separada lateralmente, apoyada arriba y abajo
    FACADE_CANTILEVER = "facade_cantilever"  # fachada separada, apoyada solo abajo
    FACADE_CONFINED = "facade_confined"  # mampostería no reforzada confinada por la estructura
    SHAFT_ENCLOSURE = "shaft_enclosure"  # muros que encierran puntos fijos, escaleras, ascensores
    CORRIDOR_PARTITION = "corridor_partition"  # divisorios de corredores en áreas públicas
    PARTITION_FULL = "partition_full"  # divisorio de altura total
    PARTITION_PARTIAL = "partition_partial"  # divisorio de altura parcial (voladizo)
    PARAPET = "parapet"  # áticos, parapetos y antepechos (voladizo vertical)

    @property
    def cantilever(self) -> bool:
        return self in (NSWallKind.FACADE_CANTILEVER, NSWallKind.PARTITION_PARTIAL, NSWallKind.PARAPET)

    @property
    def facade(self) -> bool:
        return self in (NSWallKind.FACADE, NSWallKind.FACADE_CANTILEVER, NSWallKind.FACADE_CONFINED)


class AnchorageType(StrEnum):
    """Tipos de anclaje de A.9.4.9 (en orden de capacidad de disipación creciente)."""

    WET = "wet"  # húmedos, Rp = 0.5 (A.9.4.9.4)
    NON_DUCTILE = "non_ductile"  # no dúctiles, Rp = 1.5 (A.9.4.9.3)
    DUCTILE = "ductile"  # dúctiles, Rp = 6 (A.9.4.9.2)
    SPECIAL = "special"  # especiales, Rp = 6 (A.9.4.9.1)

    @property
    def rank(self) -> int:
        return list(AnchorageType).index(self)

    @property
    def Rp(self) -> float:
        return {AnchorageType.WET: 0.5, AnchorageType.NON_DUCTILE: 1.5,
                AnchorageType.DUCTILE: 6.0, AnchorageType.SPECIAL: 6.0}[self]

    @property
    def clause(self) -> str:
        return {AnchorageType.WET: "A.9.4.9.4", AnchorageType.NON_DUCTILE: "A.9.4.9.3",
                AnchorageType.DUCTILE: "A.9.4.9.2", AnchorageType.SPECIAL: "A.9.4.9.1"}[self]


class GroutFill(StrEnum):
    NONE = "none"  # sin inyectar
    REINFORCED_CELLS = "reinforced_cells"  # solo celdas con refuerzo
    FULL = "full"  # todas las celdas inyectadas (sección sólida, D.5.4.4.1)


class MortarType(StrEnum):
    HMS = "HMS"  # morteros tipo H, M o S
    N = "N"


class MortarCement(StrEnum):
    PORTLAND_LIME = "portland_lime"
    MASONRY_CEMENT = "masonry_cement"


class Bond(StrEnum):
    RUNNING = "running"  # aparejo trabado
    STACK = "stack"  # aparejo en petaca


class Separation(StrEnum):
    """Estrategia de A.9.4.1."""

    SEPARATED = "separated"  # (a) separado de la estructura con holgura ≥ deriva
    ATTACHED = "attached"  # (b) adosado: el muro admite la deriva


class Installation(StrEnum):
    CAST_IN = "cast_in"  # dovela dejada en el vaciado de la losa
    POST_INSTALLED = "post_installed"  # dovela adherida con epóxico (calificada ACI 355.2)


@dataclass(frozen=True)
class NSWallSite:
    """Parámetros sísmicos del proyecto (A.2) y de la edificación.

    Sa_g: Sa(T) de diseño del edificio en g — el MAYOR de las dos direcciones (A.9.4.2.1).
    As_g: aceleración espectral a T = 0. None ⇒ Aa·Fa·I (ec. A.2.6-7 con T = 0); dar el valor
          de la microzonificación cuando exista.
    hn_m: altura desde la base del piso más alto. heq_m: None ⇒ 0.75·hn (A.9.4.2.1).
    masonry_structure: la estructura es de mampostería (deriva 0.5 %, Tabla A.6.4-1).
    """

    Aa: float
    Av: float
    Fa: float
    I: float  # noqa: E741
    Sa_g: float
    hn_m: float
    use_group: UseGroup
    heq_m: float | None = None
    As_g: float | None = None
    masonry_structure: bool = False

    def __post_init__(self) -> None:
        for name in ("Aa", "Av", "Fa", "I", "Sa_g", "hn_m"):
            v = getattr(self, name)
            if v is None or not math.isfinite(v) or v <= 0:
                raise ValueError(f"NSWallSite.{name} es obligatorio y > 0 (recibido {v!r})")
        if self.heq_m is not None and self.heq_m <= 0:
            raise ValueError("heq_m debe ser > 0")

    @property
    def heq(self) -> float:
        return self.heq_m if self.heq_m is not None else 0.75 * self.hn_m

    @property
    def As(self) -> float:
        return self.As_g if self.As_g is not None else self.Aa * self.Fa * self.I

    @property
    def zone(self) -> HazardZone:
        """A.2.3: baja si Aa y Av ≤ 0.10; alta si Aa o Av > 0.20; intermedia en otro caso."""
        m = max(self.Aa, self.Av)
        if m <= 0.10 + 1e-12:
            return HazardZone.BAJA
        if m > 0.20 + 1e-12:
            return HazardZone.ALTA
        return HazardZone.INTERMEDIA

    @property
    def drift_limit(self) -> float:
        return 0.005 if self.masonry_structure else 0.010


@dataclass(frozen=True)
class Masonry:
    """Mampostería de unidades de perforación vertical.

    t_m: espesor nominal. t_eff_m: espesor equivalente sólido de las paredes (área neta por
    metro / 1 m), obligatorio si la mampostería no está totalmente inyectada (cortante D.5.4.5.1,
    flexión no reforzada y carga axial). gamma_kN_m3: peso del muro terminado por m³ de volumen
    nominal (incluye pañetes e inyección) — obligatorio.
    """

    t_m: float
    fm_MPa: float
    gamma_kN_m3: float
    grout: GroutFill
    mortar: MortarType = MortarType.HMS
    cement: MortarCement = MortarCement.PORTLAND_LIME
    bond: Bond = Bond.RUNNING
    t_eff_m: float | None = None
    fy_MPa: float = 420.0
    clay: bool = False  # unidades de arcilla (Em = 750 f'm) o de concreto (900 f'm)

    def __post_init__(self) -> None:
        if self.t_m <= 0 or self.fm_MPa <= 0 or self.gamma_kN_m3 <= 0:
            raise ValueError("t, f'm y γ de la mampostería son obligatorios y > 0")
        if self.grout != GroutFill.FULL and (self.t_eff_m is None or not 0 < self.t_eff_m <= self.t_m):
            raise ValueError("t_eff_m (espesor neto equivalente) es obligatorio si la mampostería no está "
                             "totalmente inyectada, y debe ser 0 < t_eff ≤ t")

    def with_grout(self, grout: GroutFill) -> Masonry:
        return Masonry(self.t_m, self.fm_MPa, self.gamma_kN_m3, grout, self.mortar, self.cement, self.bond,
                       self.t_eff_m, self.fy_MPa, self.clay)

    def t_net(self, grout: GroutFill | None = None) -> float:
        g = grout or self.grout
        return self.t_m if g == GroutFill.FULL else float(self.t_eff_m)  # type: ignore[arg-type]


@dataclass(frozen=True)
class Panel:
    """Un paño de muro.

    support_elev_m: cota (desde la base de la estructura) del apoyo INFERIOR del paño; negativa en
    sótanos. height_m: altura libre del paño (luz vertical). drift_ratio: deriva de diseño del piso
    que contiene el paño (A.6.3.1, como fracción de hpi). storey_height_m: hpi para pasar la deriva a
    desplazamiento (None ⇒ height_m). Para voladizos (antepechos, parapetos) el apoyo es la base.
    slab_thickness_mm: espesor de la losa donde se anclan las dovelas (obligatorio en voladizos,
    para el desarrollo C.12.5 de las barras que transmiten el momento).
    """

    name: str
    support_elev_m: float
    height_m: float
    drift_ratio: float
    storey_height_m: float | None = None
    slab_thickness_mm: float | None = None

    def __post_init__(self) -> None:
        if self.height_m <= 0:
            raise ValueError(f"Paño {self.name}: altura > 0")
        if self.drift_ratio is None or not math.isfinite(self.drift_ratio) or self.drift_ratio < 0:
            raise ValueError(f"Paño {self.name}: deriva de diseño obligatoria (≥ 0)")

    @property
    def hpi(self) -> float:
        return self.storey_height_m if self.storey_height_m is not None else self.height_m


@dataclass(frozen=True)
class AnchorSlab:
    """Concreto donde se anclan las dovelas (losas).

    edge_distance_mm: distancia del eje de la dovela al borde de losa en la dirección del cortante
    (fachadas de borde). None ⇒ dovela lejos de bordes (no se evalúa arrancamiento por cortante
    C-D.6.2; sí el desprendimiento por cabeceo C-D.6.3).
    futa_MPa: resistencia última especificada de la dovela (NTC 2289: 550 MPa para fy = 420).
    """

    fc_MPa: float
    installation: Installation
    edge_distance_mm: float | None = None
    slab_thickness_mm: float | None = None
    futa_MPa: float = 550.0
    fya_MPa: float = 420.0
    lambda_: float = 1.0
    cracked: bool = True


@dataclass(frozen=True)
class NSWallInput:
    site: NSWallSite
    masonry: Masonry
    kind: NSWallKind
    panels: tuple[Panel, ...]
    anchor_slab: AnchorSlab
    grade: PerformanceGrade | None = None  # None ⇒ mínimo de la Tabla A.9.2-1
    ap_override: float | None = None  # solo con análisis dinámico (A.9.4.2.2)
    drift_capacity_ratio: float | None = None  # capacidad de deriva del muro adosado (A.9.4.1(b))
    wind_pressure_kPa: float | None = None  # fachadas: presión de viento de diseño (A.9.5.4, B.6)
    top_line_load_kN_m: float | None = None  # voladizos: carga lineal en la corona (L, B.4)

    def __post_init__(self) -> None:
        if not self.panels:
            raise ValueError("Se requiere al menos un paño")
        if self.ap_override is not None and not 1.0 <= self.ap_override <= 2.5:
            raise ValueError("ap debe estar entre 1.0 y 2.5 (A.9.4.2.2)")
        if self.top_line_load_kN_m is not None and not self.kind.cantilever:
            raise ValueError("top_line_load_kN_m solo aplica a elementos en voladizo (antepechos/parapetos)")
        if self.wind_pressure_kPa is not None and not self.kind.facade:
            raise ValueError("wind_pressure_kPa solo aplica a muros de fachada (A.9.5.4)")
        names = [p.name for p in self.panels]
        if len(set(names)) != len(names):
            raise ValueError("Los nombres de los paños deben ser únicos")


# ----------------------------------------------------------------------------- refuerzo


@dataclass(frozen=True)
class Dowel:
    """Dovelas de conexión muro–losa (una por celda inyectada) en cada apoyo."""

    bar: str
    spacing_m: float
    hef_mm: float  # empotramiento efectivo en la losa

    def __post_init__(self) -> None:
        _bar(self.bar)
        if self.spacing_m <= 0 or self.hef_mm <= 0:
            raise ValueError("Dovela: separación y empotramiento > 0")

    @property
    def deep(self) -> bool:
        """A.9.4.9.2: anclaje profundo si hef/db > 8."""
        return self.hef_mm / _bar(self.bar).db_mm > 8.0


@dataclass(frozen=True)
class JointReinforcement:
    """Refuerzo horizontal en juntas (escalerilla de 2 alambres)."""

    wire_mm: float
    spacing_m: float

    @property
    def area_mm2_per_m(self) -> float:
        return 2 * math.pi * self.wire_mm**2 / 4 / self.spacing_m


@dataclass(frozen=True)
class PanelReinforcement:
    """Solución de un paño. bar=None ⇒ mampostería no reforzada."""

    panel: str
    grout: GroutFill
    bar: str | None = None
    spacing_m: float | None = None
    dowel: Dowel | None = None  # None ⇒ anclaje húmedo (A.9.4.9.4)
    joint: JointReinforcement | None = None

    def __post_init__(self) -> None:
        if (self.bar is None) != (self.spacing_m is None):
            raise ValueError("bar y spacing_m van juntos")
        if self.bar is not None:
            _bar(self.bar)
            if self.grout == GroutFill.NONE:
                raise ValueError("Las celdas con refuerzo deben inyectarse (grout ≠ none)")


@dataclass(frozen=True)
class NSWallReinforcement:
    panels: tuple[PanelReinforcement, ...]
    separation: Separation
    gap_mm: float | None = None  # holgura provista (estrategia separada)
    grade: PerformanceGrade | None = None
    notes: tuple[str, ...] = field(default_factory=tuple)

    def for_panel(self, name: str) -> PanelReinforcement:
        for p in self.panels:
            if p.panel == name:
                return p
        raise KeyError(f"No hay refuerzo para el paño {name!r}")
