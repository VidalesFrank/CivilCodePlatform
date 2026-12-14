"""Entradas y salidas del módulo de muros de contención en voladizo (NSR-10 Títulos C y H).

Análisis por metro de muro. Unidades: m, kN, kPa, grados; recubrimientos y diámetros en mm.

Ejes: x desde la punta de la puntera (lado libre, x = 0) hacia el talón (x = B); y desde la cara
inferior de la losa de base. Cara trasera del vástago (lado del suelo) VERTICAL; la cara
frontal puede ser inclinada (t_top ≤ t_base).

    toe_m   puntera: de la punta a la cara FRONTAL del vástago en la base (sin ambigüedad: el bug
            B-M1 de ARCO usaba b1 a veces como cara y a veces como eje del vástago)
    heel_m  talón: de la cara TRASERA del vástago al extremo del talón
    B = toe + t_stem_base + heel

Nada se inventa: suelo, nivel freático, sobrecarga y sismo son entradas explícitas; si el
muro debe verificarse para sismo y no se dan kh/kv, es error.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum

from ..common.materials import Materials
from ..common.rebar import bar as _bar


class Theory(StrEnum):
    RANKINE = "rankine"  # plano virtual vertical en el talón, empuje inclinado β
    COULOMB = "coulomb"  # plano virtual vertical, empuje inclinado δ (dato)
    AT_REST = "at_rest"  # K0 = 1 − sinφ (muros que no pueden desplazarse; β = 0)


@dataclass(frozen=True)
class Backfill:
    """Relleno detrás del muro.

    beta_deg: inclinación de la superficie del relleno (≥ 0, sube hacia atrás desde la corona).
    delta_deg: fricción en el plano virtual (solo Coulomb; en Rankine δ = β por definición).
    gamma_sat_kN_m3: obligatorio si hay nivel freático.
    """

    phi_deg: float
    gamma_kN_m3: float
    theory: Theory = Theory.RANKINE
    beta_deg: float = 0.0
    delta_deg: float | None = None
    gamma_sat_kN_m3: float | None = None

    def __post_init__(self) -> None:
        if not 10.0 <= self.phi_deg <= 50.0:
            raise ValueError("φ del relleno fuera de rango [10°, 50°]")
        if self.gamma_kN_m3 <= 0:
            raise ValueError("γ del relleno debe ser > 0")
        if not 0.0 <= self.beta_deg < self.phi_deg:
            raise ValueError("Se requiere 0 ≤ β < φ")
        if self.theory == Theory.COULOMB and self.delta_deg is None:
            raise ValueError("Coulomb requiere δ (fricción en el plano virtual) explícito")
        if self.theory != Theory.COULOMB and self.delta_deg is not None:
            raise ValueError("δ solo aplica a Coulomb (Rankine usa δ = β; reposo δ = 0)")
        if self.theory == Theory.AT_REST and self.beta_deg > 0:
            raise ValueError("Empuje en reposo implementado solo para relleno horizontal (β = 0)")


@dataclass(frozen=True)
class Foundation:
    """Suelo de fundación (estudio geotécnico, H.4).

    q_adm_*: capacidad admisible (ya con el FS de H.4); q_adm_is_net ⇒ se compara q − γ·Df.
    mu_base: coeficiente de fricción base-suelo; None ⇒ tan(2φ/3).
    adhesion_kPa: adhesión base-suelo (solo si el estudio la da).
    Df_front_m: profundidad del suelo frente al muro medida desde la cara inferior de la base
    (para el pasivo y el suelo sobre la puntera).
    passive_fraction: fracción del empuje pasivo Rankine que se moviliza en deslizamiento
    (0 = se ignora; 0.5 por defecto [EMPRESA]); passive_ignore_top_m: espesor superior que se
    desprecia (erosión/excavación).
    """

    phi_deg: float
    gamma_kN_m3: float
    q_adm_static_kPa: float
    Df_front_m: float
    q_adm_seismic_kPa: float | None = None
    q_adm_is_net: bool = False
    mu_base: float | None = None
    adhesion_kPa: float = 0.0
    passive_fraction: float = 0.5
    passive_ignore_top_m: float = 0.0

    def __post_init__(self) -> None:
        if self.q_adm_static_kPa <= 0 or self.gamma_kN_m3 <= 0:
            raise ValueError("q_adm y γ del suelo de fundación deben ser > 0")
        if self.Df_front_m < 0:
            raise ValueError("Df frontal debe ser ≥ 0")
        if not 0.0 <= self.passive_fraction <= 1.0:
            raise ValueError("passive_fraction en [0, 1]")


@dataclass(frozen=True)
class Surcharge:
    """Sobrecarga viva uniforme sobre el relleno (kPa). No es estabilizante (corrige B-M5)."""

    q_kPa: float

    def __post_init__(self) -> None:
        if self.q_kPa < 0:
            raise ValueError("Sobrecarga ≥ 0")


@dataclass(frozen=True)
class Water:
    """Nivel freático: alturas sobre la cara inferior de la base, detrás y delante del muro.

    Subpresión lineal entre ambos niveles bajo la base (hipótesis conservadora documentada).
    """

    height_back_m: float
    height_front_m: float = 0.0
    gamma_w_kN_m3: float = 9.81

    def __post_init__(self) -> None:
        if self.height_back_m < 0 or self.height_front_m < 0:
            raise ValueError("Alturas de agua ≥ 0")


@dataclass(frozen=True)
class Seismic:
    """Coeficientes pseudo-estáticos (Mononobe-Okabe). kh y kv son DATOS del estudio (H.6.8 →
    H.5.2.5: kh ≤ amax con los mínimos kh/amax de la Tabla H.5.2-1); kv > 0 reduce la gravedad
    efectiva (factor 1 − kv).
    dPae_height_ratio: altura del incremento dinámico ΔPae sobre la base (0.6 Seed-Whitman).
    """

    kh: float
    kv: float = 0.0
    dPae_height_ratio: float = 0.6

    def __post_init__(self) -> None:
        if not 0.0 <= self.kh < 1.0 or not -0.5 < self.kv < 0.5:
            raise ValueError("kh en [0, 1) y kv en (−0.5, 0.5)")


@dataclass(frozen=True)
class StabilityLimits:
    """Factores de seguridad mínimos — Tabla H.6.9-1 (H.6.9). Se comparan
    EXACTAMENTE (FS ≥ FS_min), nunca con el umbral C/D 0.895 (bug B-M2 de ARCO)."""

    overturning_static: float = 3.0
    overturning_seismic: float = 2.0
    sliding_static: float = 1.6
    sliding_seismic: float = 1.05
    ecc_divisor_static: float = 6.0  # |e| ≤ B/6
    ecc_divisor_seismic: float = 4.0  # |e| ≤ B/4
    clause: str = "Tabla H.6.9-1"


@dataclass(frozen=True)
class RetainingWallGeometry:
    """Geometría del muro (m). key_*: llave de cortante bajo la base (0 = sin llave);
    key_x_m: posición de la cara frontal de la llave desde la puntera (None ⇒ bajo el vástago)."""

    H_stem_m: float
    t_top_m: float
    t_stem_base_m: float
    t_base_m: float
    toe_m: float
    heel_m: float
    key_depth_m: float = 0.0
    key_width_m: float = 0.0
    key_x_m: float | None = None

    def __post_init__(self) -> None:
        if min(self.H_stem_m, self.t_top_m, self.t_stem_base_m, self.t_base_m) <= 0:
            raise ValueError("Alturas y espesores deben ser > 0")
        if self.t_top_m > self.t_stem_base_m + 1e-9:
            raise ValueError("t_top ≤ t_stem_base (cara frontal inclinada hacia afuera en la base)")
        if self.toe_m < 0 or self.heel_m < 0:
            raise ValueError("Puntera y talón ≥ 0")
        if (self.key_depth_m > 0) != (self.key_width_m > 0):
            raise ValueError("La llave necesita profundidad y ancho > 0 (o ambos 0)")

    @property
    def B_m(self) -> float:
        return self.toe_m + self.t_stem_base_m + self.heel_m

    @property
    def x_front(self) -> float:
        return self.toe_m

    @property
    def x_back(self) -> float:
        return self.toe_m + self.t_stem_base_m

    @property
    def has_key(self) -> bool:
        return self.key_depth_m > 0

    @property
    def key_x(self) -> float:
        if self.key_x_m is not None:
            return self.key_x_m
        return self.toe_m + (self.t_stem_base_m - self.key_width_m) / 2.0


@dataclass(frozen=True)
class WallConstraints:
    """Restricciones de design(): lindero (puntera o talón máximos), llave permitida, pasos."""

    max_toe_m: float | None = None
    max_heel_m: float | None = None
    allow_key: bool = True
    step_m: float = 0.05
    B_max_over_H: float = 2.0
    t_base_max_m: float = 1.5


@dataclass(frozen=True)
class RetainingWallInput:
    """Datos de un muro de contención en voladizo.

    geometry: obligatoria en check(); en design() se usan H_stem y t_top (el resto se dimensiona).
    seismic: obligatorio (regla: no se inventan cargas). kh = 0 explícito ⇒ advertencia.
    include_front_fill: el suelo sobre la puntera cuenta como peso estabilizante y como carga en
    la puntera (False por defecto: puede excavarse; conservador).
    supports_building: el muro es parte del sistema de resistencia sísmica / sótano ⇒ fuera de
    alcance (otro módulo).
    """

    materials: Materials
    backfill: Backfill
    foundation: Foundation
    seismic: Seismic | None
    geometry: RetainingWallGeometry | None = None
    H_stem_m: float | None = None
    t_top_m: float = 0.25
    surcharge: Surcharge | None = None
    water: Water | None = None
    limits: StabilityLimits = field(default_factory=StabilityLimits)
    constraints: WallConstraints = field(default_factory=WallConstraints)
    gamma_c_kN_m3: float = 24.0
    include_front_fill: bool = False
    supports_building: bool = False

    def __post_init__(self) -> None:
        if self.seismic is None:
            raise ValueError(
                "Faltan los coeficientes sísmicos (Seismic kh, kv; H.6). No se suponen: si el muro no "
                "requiere caso sísmico, darlo explícitamente con kh = 0."
            )
        if self.supports_building:
            raise ValueError("Muro que soporta la edificación / sótano: usar el módulo de muros de sótano "
                             "(fuera del alcance de retaining_wall)")
        if self.water is not None and self.backfill.gamma_sat_kN_m3 is None:
            raise ValueError("Con nivel freático se requiere γsat del relleno")
        if self.water is not None and self.seismic.kh > 0:
            raise ValueError("Sismo + nivel freático no implementado (requiere método con agua: decisión del "
                             "ingeniero, §10 de 06_cimentaciones.md)")

    @property
    def stem_height(self) -> float:
        if self.geometry is not None:
            return self.geometry.H_stem_m
        if self.H_stem_m is None:
            raise ValueError("design() requiere H_stem_m (o geometry)")
        return self.H_stem_m


@dataclass(frozen=True)
class BarSpacing:
    """Barra y separación (mm) por metro de muro."""

    bar: str
    s_mm: float

    def __post_init__(self) -> None:
        _bar(self.bar)
        if self.s_mm <= 0:
            raise ValueError("s > 0")

    @property
    def As_mm2_m(self) -> float:
        return _bar(self.bar).area_mm2 * 1000.0 / self.s_mm


@dataclass(frozen=True)
class RetainingWallReinforcement:
    """Refuerzo por metro.

    stem_back: vertical principal, cara del SUELO (tracción del voladizo), gancho en la base.
    stem_front: vertical cara libre. stem_horizontal: horizontal en CADA cara.
    heel_top: principal del talón (tracción ARRIBA). toe_bottom: principal de la puntera
    (tracción ABAJO). base_long: longitudinal (a lo largo del muro) en CADA cara de la base.
    stem_cutoff_m: altura sobre la base donde se suspende la mitad de las barras stem_back
    (None = todas corridas). *_hooked: gancho estándar en el extremo libre.
    """

    stem_back: BarSpacing
    stem_front: BarSpacing
    stem_horizontal: BarSpacing
    heel_top: BarSpacing
    toe_bottom: BarSpacing
    base_long: BarSpacing
    key: BarSpacing | None = None
    stem_cutoff_m: float | None = None
    heel_hooked: bool = False
    toe_hooked: bool = False


@dataclass(frozen=True)
class StabilityCase:
    """Resultados de un caso de servicio (para memoria y UI)."""

    name: str
    seismic: bool
    N_kN: float
    H_kN: float
    MR_kNm: float
    MO_kNm: float
    FS_overturning: float
    FS_sliding: float
    e_m: float
    q_max_kPa: float
    q_min_kPa: float
    contact_m: float


@dataclass(frozen=True)
class ElementDemand:
    """Demanda mayorada gobernante de un elemento."""

    element: str
    Mu_kNm: float  # por metro (> 0)
    Vu_kN: float
    combo: str
    tension_face: str


@dataclass(frozen=True)
class RetainingWallDesign:
    """Contenido de DesignResult.reinforcement."""

    geometry: RetainingWallGeometry
    reinforcement: RetainingWallReinforcement
    stability: tuple[StabilityCase, ...]
    demands: tuple[ElementDemand, ...]
    ldh_stem_mm: float
    stem_lap_mm: float
    notes: tuple[str, ...] = ()
