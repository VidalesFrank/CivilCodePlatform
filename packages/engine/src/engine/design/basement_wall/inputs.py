"""Entradas y salidas del muro de sótano ("muro cortina" en ARCO): pantalla de concreto reforzado que
contiene el terreno y se apoya lateralmente en las losas (viga continua vertical de N tramos).

Unidades: m, kN, kPa, MPa; recubrimientos y diámetros en mm; resultados por metro de muro (b = 1 m).
Cotas medidas desde el apoyo inferior (cara superior de la cimentación) hacia arriba.

No hay defaults de carga: suelo (γ, φ' o K0), cota del terreno, sobrecargas (tupla, puede ser
vacía), nivel freático (None = sin agua, explícito) y sismo (None solo si se justifica; ver
levels.py) son obligatorios.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from enum import StrEnum

from ..common.materials import Materials
from ..common.rebar import bar as _bar


class SupportKind(StrEnum):
    FIXED = "fixed"  # empotrado (p. ej. base monolítica con la cimentación)
    PINNED = "pinned"  # apoyo simple (losa)
    FREE = "free"  # borde libre (corona sin losa)


@dataclass(frozen=True)
class Support:
    elevation_m: float
    kind: SupportKind
    label: str = ""


@dataclass(frozen=True)
class BasementWallGeometry:
    """supports: de abajo hacia arriba; thicknesses_m[i] = espesor del tramo entre supports[i] y [i+1]."""

    supports: tuple[Support, ...]
    thicknesses_m: tuple[float, ...]

    def __post_init__(self) -> None:
        if len(self.supports) < 2:
            raise ValueError("Se requieren al menos dos apoyos (base y corona)")
        if len(self.thicknesses_m) != len(self.supports) - 1:
            raise ValueError("Debe haber un espesor por tramo (len(supports) − 1)")
        el = [s.elevation_m for s in self.supports]
        if any(b <= a for a, b in zip(el, el[1:])):
            raise ValueError("Las cotas de los apoyos deben ser estrictamente crecientes")
        if any(t <= 0 for t in self.thicknesses_m):
            raise ValueError("Espesores > 0")
        if any(s.kind == SupportKind.FREE for s in self.supports[1:-1]):
            raise ValueError("Un apoyo intermedio no puede ser libre")

    @property
    def base(self) -> float:
        return self.supports[0].elevation_m

    @property
    def top(self) -> float:
        return self.supports[-1].elevation_m

    @property
    def n_spans(self) -> int:
        return len(self.thicknesses_m)

    def with_thicknesses(self, t: tuple[float, ...]) -> BasementWallGeometry:
        return BasementWallGeometry(self.supports, t)


@dataclass(frozen=True)
class SoilProfile:
    """Relleno retenido (H.6.4).

    K0: coeficiente horizontal en reposo; None ⇒ H.6.4-3/4/5: (1 − sinφ')·OCR^sinφ'·(1 + sinβ).
    ground_elev_m: cota de la superficie del terreno sobre el muro (desde la base).
    gamma_sat_kN_m3: obligatorio si hay nivel freático.
    """

    gamma_kN_m3: float
    ground_elev_m: float
    phi_deg: float | None = None
    K0: float | None = None
    gamma_sat_kN_m3: float | None = None
    ocr: float = 1.0
    beta_deg: float = 0.0

    def __post_init__(self) -> None:
        if self.gamma_kN_m3 <= 0:
            raise ValueError("γ del suelo > 0")
        if self.K0 is None and self.phi_deg is None:
            raise ValueError("Se requiere φ' o K0 (H.6.4.3): no se asume empuje")
        if self.phi_deg is not None and not 0 < self.phi_deg < 60:
            raise ValueError("φ' fuera de rango")
        if self.phi_deg is not None and abs(self.beta_deg) > self.phi_deg + 1e-9:
            raise ValueError("H.6.4-5 válida solo para |β| ≤ φ'")

    @property
    def K0h(self) -> float:
        if self.K0 is not None:
            return self.K0
        s = math.sin(math.radians(self.phi_deg))  # type: ignore[arg-type]
        return (1.0 - s) * self.ocr**s * (1.0 + math.sin(math.radians(self.beta_deg)))

    @property
    def K0_equation(self) -> str:
        if self.K0 is not None:
            return f"K0 dado = {self.K0:.4f}"
        return (f"K0h = (1 − sinφ')·OCR^sinφ'·(1 + sinβ) = (1 − sin{self.phi_deg}°)·{self.ocr}^sin{self.phi_deg}°·"
                f"(1 + sin{self.beta_deg}°) = {self.K0h:.4f}")


class SurchargeKind(StrEnum):
    LIVE = "live"  # L (tráfico, uso)
    DEAD = "dead"  # D (edificación vecina, rellenos permanentes)


@dataclass(frozen=True)
class Surcharge:
    q_kPa: float
    kind: SurchargeKind

    def __post_init__(self) -> None:
        if self.q_kPa < 0:
            raise ValueError("Sobrecarga ≥ 0")


class SeismicMethod(StrEnum):
    WOOD = "wood"  # muro rígido no cedente: ΔPE = kh·γ·H², presión uniforme kh·γ·H
    SEED_WHITMAN = "seed_whitman"  # ΔPE = 3/8·kh·γ·H², triángulo invertido (resultante a 2H/3)


@dataclass(frozen=True)
class SeismicEarth:
    """Incremento sísmico del empuje (H.6.8 → H.5.2.5).

    a_max_g: aceleración máxima del terreno (espectro a T = 0 o microzonificación).
    method: WOOD por defecto (decisión del ingeniero 2026-12-14): el muro cortina queda apoyado en
    las losas y no cede, así que no se forma cuña activa y no aplica Mononobe-Okabe (ese método es
    para muros de contención en voladizo). SEED_WHITMAN solo si el estudio de suelos justifica
    flexibilidad del muro.
    kh_ratio: Kst/amax ≥ 0.80 para suelos sin análisis de amplificación (Tabla H.5.2-1), ≤ 1.0.
    """

    a_max_g: float
    method: SeismicMethod = SeismicMethod.WOOD
    kh_ratio: float = 0.80

    def __post_init__(self) -> None:
        if self.a_max_g < 0:
            raise ValueError("a_max ≥ 0")
        if not 0.5 <= self.kh_ratio <= 1.0:
            raise ValueError("Kst/amax debe estar entre 0.50 y 1.0 (Tabla H.5.2-1; mínimo 0.80 sin análisis de "
                             "amplificación)")

    @property
    def kh(self) -> float:
        return self.kh_ratio * self.a_max_g


@dataclass(frozen=True)
class BasementWallInput:
    geometry: BasementWallGeometry
    soil: SoilProfile
    materials: Materials
    surcharges: tuple[Surcharge, ...]
    water_elev_m: float | None
    seismic: SeismicEarth | None
    soil_face_cover_mm: float = 75.0  # C.7.7.1(a): vaciado contra el suelo
    interior_face_cover_mm: float = 20.0  # C.7.7.1(c): muros no expuestos, barras ≤ #11
    footing_thickness_m: float | None = None  # para desarrollar las barras de un apoyo inferior empotrado
    sfrs_member: bool = False  # el muro hace parte del sistema de resistencia sísmica (en su plano)
    gamma_w_kN_m3: float = 9.81

    def __post_init__(self) -> None:
        if self.water_elev_m is not None and self.soil.gamma_sat_kN_m3 is None:
            raise ValueError("Con nivel freático se requiere γsat del suelo")
        if self.soil.ground_elev_m <= self.geometry.base:
            raise ValueError("La cota del terreno debe estar por encima de la base del muro")


# ----------------------------------------------------------------------------- refuerzo


@dataclass(frozen=True)
class FaceBars:
    bar: str
    spacing_m: float

    def __post_init__(self) -> None:
        _bar(self.bar)
        if self.spacing_m <= 0:
            raise ValueError("Separación > 0")

    @property
    def area_mm2_per_m(self) -> float:
        return _bar(self.bar).area_mm2 / self.spacing_m


@dataclass(frozen=True)
class SpanReinforcement:
    """Refuerzo de un tramo. Las barras verticales (principales) van por fuera de las horizontales."""

    span: int
    thickness_m: float
    interior: FaceBars  # cara libre (tracción con momento positivo: centro de tramo)
    soil: FaceBars  # cara contra el terreno (tracción en apoyos continuos, empotramiento y voladizo)
    horizontal: FaceBars  # por cara


@dataclass(frozen=True)
class SupportReaction:
    label: str
    elevation_m: float
    combo: str
    force_kN_m: float  # fuerza del muro sobre la losa; > 0 hacia el lado libre (la losa trabaja a compresión)
    moment_kNm_m: float = 0.0  # solo apoyos empotrados


@dataclass(frozen=True)
class BasementWallReinforcement:
    spans: tuple[SpanReinforcement, ...]
    reactions: tuple[SupportReaction, ...] = field(default_factory=tuple)
    lap_lengths_mm: dict[str, float] = field(default_factory=dict, hash=False)
