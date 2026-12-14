"""Flexión en secciones rectangulares — NSR-10 C.10.

Entradas en kN·m y mm; áreas en mm². Para secciones generales y flexo-compresión
usar `interaction.py`.
"""

from __future__ import annotations

import math

from .calc import Calc
from .materials import EPS_CU, Materials
from .phi import PHI_TENSION_CONTROLLED, phi_flexure_axial

EPS_T_MIN_FLEXURE = 0.004  # C.10.3.5: elementos a flexión no presforzados


def as_required_rect(
    Mu_kNm: float, b_mm: float, d_mm: float, mat: Materials, *, phi: float = PHI_TENSION_CONTROLLED
) -> Calc:
    """Acero de tracción para una sección rectangular simplemente reforzada (bloque de Whitney).

    Devuelve inf si la sección no alcanza (requiere aumentar sección o acero a compresión).
    """
    Mu = abs(Mu_kNm) * 1e6  # N·mm
    fc, fy = mat.fc_MPa, mat.fy_MPa
    Rn = Mu / (phi * b_mm * d_mm**2)
    disc = 1.0 - 2.0 * Rn / (0.85 * fc)
    if disc < 0:
        return Calc(
            math.inf, "mm²", "C.10.2",
            f"Rn = Mu/(φbd²) = {Rn:.3f} MPa > 0.425f'c: la sección no alcanza a flexión",
        )
    rho = 0.85 * fc / fy * (1.0 - math.sqrt(disc))
    As = rho * b_mm * d_mm
    eq = (
        f"Rn = {Mu / 1e6:.2f}e6/({phi}·{b_mm:.0f}·{d_mm:.0f}²) = {Rn:.3f} MPa; "
        f"ρ = 0.85f'c/fy·(1−√(1−2Rn/(0.85f'c))) = {rho:.5f}; As = ρbd"
    )
    return Calc(As, "mm²", "C.10.2", eq)


def as_min_flexure(bw_mm: float, d_mm: float, mat: Materials) -> Calc:
    """C.10.5.1: As,min = max(0.25√f'c/fy, 1.4/fy)·bw·d."""
    k = max(0.25 * math.sqrt(mat.fc_MPa) / mat.fy_MPa, 1.4 / mat.fy_MPa)
    val = k * bw_mm * d_mm
    return Calc(val, "mm²", "C.10.5.1", f"As,min = max(0.25√f'c/fy, 1.4/fy)·bw·d = {k:.5f}·{bw_mm:.0f}·{d_mm:.0f}")


def as_min_with_133_rule(as_required: float, bw_mm: float, d_mm: float, mat: Materials) -> Calc:
    """C.10.5.3: no es necesario el mínimo si As,prov ≥ 4/3·As,req."""
    amin = as_min_flexure(bw_mm, d_mm, mat).value
    val = min(amin, 4.0 / 3.0 * as_required)
    return Calc(val, "mm²", "C.10.5.3", f"min(As,min = {amin:.0f}, 4/3·As,req = {4 / 3 * as_required:.0f})")


def rho_max_flexure(mat: Materials, eps_t_min: float = EPS_T_MIN_FLEXURE) -> Calc:
    """C.10.3.5: εt ≥ 0.004 ⇒ ρmax = 0.85β1·f'c/fy · εcu/(εcu+εt,min) (sección rectangular)."""
    val = 0.85 * mat.beta1 * mat.fc_MPa / mat.fy_MPa * EPS_CU / (EPS_CU + eps_t_min)
    return Calc(
        val, "-", "C.10.3.5",
        f"ρmax = 0.85·{mat.beta1:.3f}·{mat.fc_MPa:.0f}/{mat.fy_MPa:.0f}·0.003/(0.003+{eps_t_min})",
    )


def rho_temperature(fy_MPa: float) -> float:
    """C.7.12.2.1: refuerzo de retracción y temperatura (sobre el área bruta)."""
    if fy_MPa < 420:
        return 0.0020
    if fy_MPa == 420:
        return 0.0018
    return max(0.0018 * 420.0 / fy_MPa, 0.0014)


def phi_mn_rect(As_mm2: float, b_mm: float, d_mm: float, mat: Materials) -> Calc:
    """Momento resistente φMn (kN·m) de una sección rectangular simplemente reforzada.

    Supone fluencia del acero; φ según εt (C.9.3.2). Devuelve también εt en la ecuación.
    """
    fc, fy = mat.fc_MPa, mat.fy_MPa
    a = As_mm2 * fy / (0.85 * fc * b_mm)
    c = a / mat.beta1
    eps_t = EPS_CU * (d_mm - c) / c if c > 0 else math.inf
    phi = phi_flexure_axial(eps_t, mat.eps_y)
    Mn = As_mm2 * fy * (d_mm - a / 2.0) / 1e6
    return Calc(
        phi * Mn, "kN·m", "C.10.2, C.9.3.2",
        f"a = Asfy/(0.85f'cb) = {a:.1f} mm; εt = {eps_t:.4f}; φ = {phi:.3f}; "
        f"φMn = φ·As·fy·(d−a/2) = {phi:.3f}·{Mn:.2f}",
    )
