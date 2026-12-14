"""Flexión de nervios: sección T (ala en compresión, M+) o rectangular bw (M−) — NSR-10 C.10.

φ según εt (C.9.3.2) — corrección frente a ARCO (φ = 0.90 fijo, β1 = 0.85 fijo).
Unidades: mm, MPa, kN·m.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from ..common.flexure import EPS_T_MIN_FLEXURE, as_min_flexure
from ..common.materials import EPS_CU, Materials
from ..common.phi import phi_flexure_axial


@dataclass(frozen=True)
class FlexResult:
    phiMn: float  # kN·m
    Mn: float
    phi: float
    a: float
    c: float
    eps_t: float
    equation: str


def phi_mn(As: float, d: float, mat: Materials, *, bw: float, bf: float | None = None,
           hf: float = 0.0) -> FlexResult:
    """φMn con bloque de Whitney. Si bf > bw y hf > 0: sección T con ala comprimida."""
    fc, fy = mat.fc_MPa, mat.fy_MPa
    if As <= 0:
        return FlexResult(0.0, 0.0, 0.9, 0.0, 0.0, math.inf, "As = 0 ⇒ φMn = 0")
    T = As * fy
    b = bf if (bf is not None and bf > bw and hf > 0) else bw
    a = T / (0.85 * fc * b)
    if b == bw or a <= hf:
        Mn = T * (d - a / 2.0)
        eq_core = f"a = Asfy/(0.85f'c·b) = {As:.0f}·{fy:.0f}/(0.85·{fc:.0f}·{b:.0f}) = {a:.2f} mm"
    else:
        Cf = 0.85 * fc * (b - bw) * hf
        Asw = As - Cf / fy
        a = Asw * fy / (0.85 * fc * bw)
        Mn = Asw * fy * (d - a / 2.0) + Cf * (d - hf / 2.0)
        eq_core = (f"a_ala > hf ⇒ Cf = 0.85f'c(bf−bw)hf = {Cf:.0f} N; Asw = {Asw:.1f}; "
                   f"a = {a:.2f} mm")
    c = a / mat.beta1
    eps_t = EPS_CU * (d - c) / c if c > 0 else math.inf
    phi = phi_flexure_axial(eps_t, mat.eps_y)
    Mn_kNm = Mn / 1e6
    eq = f"{eq_core}; c = a/β1 = {c:.2f}; εt = {eps_t:.4f}; φ = {phi:.3f}; φMn = {phi * Mn_kNm:.2f} kN·m"
    return FlexResult(phi * Mn_kNm, Mn_kNm, phi, a, c, eps_t, eq)


def as_max_mm2(d: float, mat: Materials, *, bw: float, bf: float | None = None, hf: float = 0.0) -> float:
    """C.10.3.5: As con εt = 0.004 (fluencia supuesta)."""
    c = EPS_CU / (EPS_CU + EPS_T_MIN_FLEXURE) * d
    a = mat.beta1 * c
    if bf is not None and bf > bw and hf > 0 and a > hf:
        C = 0.85 * mat.fc_MPa * (bw * a + (bf - bw) * hf)
    else:
        C = 0.85 * mat.fc_MPa * (bf if (bf and bf > bw and hf > 0) else bw) * a
    return C / mat.fy_MPa


def as_required_mm2(Mu: float, d: float, mat: Materials, *, bw: float, bf: float | None = None,
                    hf: float = 0.0) -> float:
    """As mínima tal que φMn ≥ Mu con εt ≥ 0.004 (bisección). inf si la sección no alcanza."""
    Mu = abs(Mu)
    if Mu < 1e-9:
        return 0.0
    hi = as_max_mm2(d, mat, bw=bw, bf=bf, hf=hf)
    if phi_mn(hi, d, mat, bw=bw, bf=bf, hf=hf).phiMn < Mu:
        return math.inf
    lo = 0.0
    for _ in range(80):
        mid = 0.5 * (lo + hi)
        if phi_mn(mid, d, mat, bw=bw, bf=bf, hf=hf).phiMn >= Mu:
            hi = mid
        else:
            lo = mid
    return hi


def as_min_mm2(As_req: float, bw: float, d: float, mat: Materials, *, flange_in_tension_determinate: bool = False,
               bf: float | None = None) -> tuple[float, str]:
    """C.10.5.1 con la excepción 4/3·As,req de C.10.5.3; C.10.5.2: T estáticamente
    determinada con ala en tracción ⇒ bw reemplazado por min(2bw, bf)."""
    b = bw
    clause = "C.10.5.1, C.10.5.3"
    if flange_in_tension_determinate and bf is not None:
        b = min(2.0 * bw, bf)
        clause = "C.10.5.2, C.10.5.3"
    amin = as_min_flexure(b, d, mat).value
    if As_req <= 0:
        return 0.0, clause
    return max(As_req, min(amin, 4.0 / 3.0 * As_req)), clause
