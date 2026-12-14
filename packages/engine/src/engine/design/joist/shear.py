"""Cortante de nervios — NSR-10 C.11 con el incremento de C.8.13.8.

- Vc = k·0.17λ√f'c·bw·d, k = 1.1 si el sistema cumple C.8.13 (C.8.13.8).
- Vs = Av·fyt·d/s (C.11.4.7.2), Vs ≤ 0.66√f'c·bw·d (C.11.4.7.9), s ≤ d/2 ó d/4 (C.11.4.5).
- Viguetas de C.8.13 exentas de Av,min (C.11.4.6.1).
"""

from __future__ import annotations

import math

from ..common.checks import cd_check, ratio_check
from ..common.materials import Materials
from ..common.phi import PHI_SHEAR
from ..common.rebar import bar
from ..common.shear import s_max_shear, vc_simple, vs, vs_max
from ..types import Check
from .inputs import Stirrups

S_STEP_MM = 10.0
S_MIN_MM = 50.0


def vc_joist(bw: float, d: float, mat: Materials, bonus: bool) -> float:
    k = 1.1 if bonus else 1.0
    return k * vc_simple(bw, d, mat).value


def shear_checks(tag: str, Vu: float, combo: str | None, bw: float, d: float, mat: Materials,
                 st: Stirrups | None, bonus: bool, umbral: float) -> list[Check]:
    Vc = vc_joist(bw, d, mat, bonus)
    k = 1.1 if bonus else 1.0
    Vs = vs(st.Av_mm2, st.s_m * 1e3, d, mat).value if st else 0.0
    cap = PHI_SHEAR * (Vc + Vs)
    out = [cd_check(
        f"joist.shear.{tag}", "C.11.1.3.1, C.11.2.1.1, C.8.13.8" if bonus else "C.11.1.3.1, C.11.2.1.1",
        f"Cortante a d de la cara {tag}", cap, Vu, umbral=umbral, unit="kN", combo=combo,
        equation=f"φVn = 0.75·({k}·0.17λ√f'c·bw·d + Vs) = 0.75·({Vc:.2f} + {Vs:.2f}) = {cap:.2f} kN",
        note="" if bonus else "Sin incremento 1.1 de C.8.13.8 (el sistema no cumple C.8.13 o sw > 750 mm)")]
    if st:
        vmax = vs_max(bw, d, mat).value
        out.append(ratio_check(f"joist.vs_max.{tag}", "C.11.4.7.9", "Vs ≤ 0.66√f'c·bw·d", Vs / vmax, 1.0,
                               equation=f"Vs = {Vs:.2f} ≤ {vmax:.2f} kN"))
        smax = s_max_shear(d, Vs, bw, mat)
        out.append(ratio_check(f"joist.s_max.{tag}", smax.clause, "Separación de estribos",
                               st.s_m * 1e3 / smax.value, 1.0,
                               equation=f"s = {st.s_m * 1e3:.0f} mm; {smax.equation} = {smax.value:.0f} mm"))
    return out


def design_stirrups(Vu: float, bw: float, d: float, mat: Materials, bonus: bool,
                    candidates: tuple[str, ...] = ("#2", "#3"), force: bool = False) -> Stirrups | None:
    """Estribo de 1 rama (gancho) a s = min(s_req, s_max) en pasos de 10 mm. None si
    φVc ≥ Vu y no se fuerza (C.11.4.6.1: viguetas exentas de Av,min)."""
    Vc = vc_joist(bw, d, mat, bonus)
    need = Vu / PHI_SHEAR - Vc
    if need <= 0 and not force:
        return None
    if need > vs_max(bw, d, mat).value:
        return None  # la sección no alcanza: el check lo reporta
    for lbl in candidates:
        Av = bar(lbl).area_mm2
        s_req = Av * mat.fyt * d / (need * 1e3) if need > 0 else math.inf
        smax = s_max_shear(d, max(need, 0.0), bw, mat).value
        s = math.floor(min(s_req, smax) / S_STEP_MM) * S_STEP_MM
        if s >= S_MIN_MM:
            return Stirrups(lbl, s / 1e3, 1)
    return None
