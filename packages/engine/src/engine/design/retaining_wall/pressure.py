"""Coeficientes de empuje y resultantes de presión lateral por metro.

Plano de empuje VERTICAL (α = 0): el plano virtual por el extremo del talón (estabilidad, talón)
o la cara trasera del vástago (diseño del vástago). Ángulos en grados en la interfaz.

Rankine (β):  Ka = cosβ·(cosβ − √(cos²β − cos²φ)) / (cosβ + √(cos²β − cos²φ)), empuje inclinado β
Coulomb (α = 0): Ka = cos²φ / {cosδ·[1 + √(sin(φ+δ)·sin(φ−β)/(cosδ·cosβ))]²}, inclinado δ
Reposo:       K0 = 1 − sinφ
Pasivo frontal (Rankine, β = 0, δ = 0): Kp = tan²(45° + φ/2) — no Coulomb pasivo con δ > 0 (B-M5)
Mononobe-Okabe (α = 0), ψ = atan(kh/(1 − kv)):
  KAE = cos²(φ − ψ) / {cosψ·cos(δ+ψ)·[1 + √(sin(φ+δ)·sin(φ−β−ψ)/(cos(δ+ψ)·cosβ))]²}
  con el MISMO δ y β que el caso estático (Rankine ⇒ δ = β): corrige B-M4 de ARCO (Kae con
  δ = 20° y Pa con δ = 0). φ − β − ψ < 0 ⇒ sin solución: ERROR (ARCO devolvía Kae = 1).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from .inputs import Backfill, Theory


def _r(deg: float) -> float:
    return math.radians(deg)


def ka_rankine(phi: float, beta: float = 0.0) -> float:
    p, b = _r(phi), _r(beta)
    cb = math.cos(b)
    root = math.sqrt(max(cb**2 - math.cos(p) ** 2, 0.0))
    return cb * (cb - root) / (cb + root)


def ka_coulomb(phi: float, delta: float, beta: float = 0.0) -> float:
    p, d, b = _r(phi), _r(delta), _r(beta)
    root = math.sqrt(math.sin(p + d) * math.sin(p - b) / (math.cos(d) * math.cos(b)))
    return math.cos(p) ** 2 / (math.cos(d) * (1.0 + root) ** 2)


def kp_rankine(phi: float) -> float:
    return math.tan(_r(45.0 + phi / 2.0)) ** 2


def k0(phi: float) -> float:
    return 1.0 - math.sin(_r(phi))


def kae_mononobe_okabe(phi: float, delta: float, beta: float, kh: float, kv: float = 0.0) -> float:
    psi = math.atan(kh / (1.0 - kv))
    p, d, b = _r(phi), _r(delta), _r(beta)
    if p - b - psi < 0:
        raise ValueError(
            f"Mononobe-Okabe sin solución: φ − β − ψ = {phi - beta - math.degrees(psi):.2f}° < 0 "
            "(kh demasiado alto para el relleno). Requiere otro método: decisión del ingeniero."
        )
    root = math.sqrt(math.sin(p + d) * math.sin(p - b - psi) / (math.cos(d + psi) * math.cos(b)))
    return math.cos(p - psi) ** 2 / (math.cos(psi) * math.cos(d + psi) * (1.0 + root) ** 2)


@dataclass(frozen=True)
class EarthCoefficients:
    K: float  # coeficiente estático
    delta_deg: float  # inclinación del empuje (δ efectivo)
    theory: Theory
    clause: str

    @property
    def cos_d(self) -> float:
        return math.cos(_r(self.delta_deg))

    @property
    def sin_d(self) -> float:
        return math.sin(_r(self.delta_deg))


def coefficients(bf: Backfill) -> EarthCoefficients:
    if bf.theory == Theory.RANKINE:
        return EarthCoefficients(ka_rankine(bf.phi_deg, bf.beta_deg), bf.beta_deg, bf.theory, "Rankine")
    if bf.theory == Theory.COULOMB:
        assert bf.delta_deg is not None
        return EarthCoefficients(ka_coulomb(bf.phi_deg, bf.delta_deg, bf.beta_deg), bf.delta_deg, bf.theory,
                                 "Coulomb (α = 0)")
    return EarthCoefficients(k0(bf.phi_deg), 0.0, bf.theory, "Reposo K0 = 1 − sinφ")


def kae(bf: Backfill, co: EarthCoefficients, kh: float, kv: float) -> float:
    """KAE con δ y β coherentes con la teoría estática."""
    return kae_mononobe_okabe(bf.phi_deg, co.delta_deg, bf.beta_deg, kh, kv)


# --------------------------------------------------------------------------- resultantes


@dataclass(frozen=True)
class Resultant:
    F: float  # kN/m (magnitud de la presión integrada)
    arm: float  # m, sobre la base del plano

    @property
    def M(self) -> float:
        return self.F * self.arm

    def __add__(self, o: Resultant) -> Resultant:
        F = self.F + o.F
        return Resultant(F, (self.M + o.M) / F if abs(F) > 1e-12 else 0.0)

    def scaled(self, k: float) -> Resultant:
        return Resultant(self.F * k, self.arm)


ZERO = Resultant(0.0, 0.0)


def integrate(points: list[tuple[float, float]], Hz: float) -> Resultant:
    """Presión lineal por tramos [(z desde arriba, p)], z creciente hasta Hz. Brazo desde z = Hz."""
    F = M = 0.0
    for (z1, p1), (z2, p2) in zip(points, points[1:], strict=False):
        dz = z2 - z1
        if dz <= 0:
            continue
        f = (p1 + p2) / 2.0 * dz
        if abs(f) < 1e-15:
            continue
        zc = z1 + dz * (p1 + 2.0 * p2) / (3.0 * (p1 + p2))
        F += f
        M += f * (Hz - zc)
    return Resultant(F, M / F if abs(F) > 1e-12 else 0.0)


@dataclass(frozen=True)
class LateralProfile:
    """Presiones sobre un plano vertical de altura Hz (z = 0 arriba)."""

    soil: Resultant  # K·σ'v (sin sobrecarga), magnitud inclinada δ
    surcharge: Resultant  # K·q, inclinada δ
    water: Resultant  # γw·(z − zw), horizontal


def lateral(Hz: float, K: float, gamma: float, gamma_sat: float | None, z_water: float | None, q: float,
            gamma_w: float) -> LateralProfile:
    """z_water: profundidad del nivel freático desde arriba del plano (None ⇒ seco)."""
    if Hz <= 0:
        return LateralProfile(ZERO, ZERO, ZERO)
    if z_water is None or z_water >= Hz:
        soil = integrate([(0.0, 0.0), (Hz, K * gamma * Hz)], Hz)
        water = ZERO
    else:
        zw = max(z_water, 0.0)
        assert gamma_sat is not None
        g_sub = gamma_sat - gamma_w
        sv_w = gamma * zw
        soil = integrate([(0.0, 0.0), (zw, K * sv_w), (Hz, K * (sv_w + g_sub * (Hz - zw)))], Hz)
        water = integrate([(zw, 0.0), (Hz, gamma_w * (Hz - zw))], Hz)
    sur = integrate([(0.0, K * q), (Hz, K * q)], Hz) if q > 0 else ZERO
    return LateralProfile(soil, sur, water)
