"""Cortante de vigas — NSR-10 C.11 y diseño por capacidad C.21.5.4 (DES) / C.21.3.3 (DMO).

Corrige los bugs de CivilCode (§8): Ve usa Mpr⁻ de un extremo con Mpr⁺ del OPUESTO, sobre la
luz libre Ln, con la carga gravitacional dada (no inventada); DMO también tiene capacidad.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from ..common.calc import Calc
from ..common.materials import Materials
from ..common.phi import PHI_SHEAR, PHI_SHEAR_SEISMIC
from ..common.shear import vc_simple, vc_with_axial, vs_max


def vc_beam(bw_mm: float, d_mm: float, h_mm: float, mat: Materials, p_tension_kN: float) -> Calc:
    """C.11.2.1.1; con tracción axial significativa C.11.2.2.3 (la compresión se ignora: conservador)."""
    if p_tension_kN > 1e-6:
        return vc_with_axial(bw_mm, d_mm, bw_mm * h_mm, -p_tension_kN, mat)
    return vc_simple(bw_mm, d_mm, mat)


@dataclass(frozen=True)
class EndShear:
    """Cortante por capacidad en una cara."""

    Ve_seismic_kN: float  # (M_extremo + M_opuesto)/Ln — parte inducida por sismo
    Vg_kN: float  # gravitacional mayorada en la sección
    Vu_kN: float  # demanda de diseño
    equation: str
    clause: str


def capacity_end_shear(M_this_kNm: float, M_opp_kNm: float, Ln_m: float, Vg_kN: float, *,
                       label: str, clause: str) -> EndShear:
    """Ve = (M_this + M_opp)/Ln + Vg (los momentos ya son los de los extremos correctos:
    para la cara i con sismo que tracciona arriba en i: Mpr⁻_i + Mpr⁺_j)."""
    ve = (M_this_kNm + M_opp_kNm) / Ln_m
    vu = ve + abs(Vg_kN)
    eq = (f"{label}: Ve = ({M_this_kNm:.1f} + {M_opp_kNm:.1f})/{Ln_m:.3f} + {abs(Vg_kN):.1f} = "
          f"{ve:.1f} + {abs(Vg_kN):.1f} = {vu:.1f} kN")
    return EndShear(ve, abs(Vg_kN), vu, eq, clause)


def vc_effective_des(Vc_kN: float, Ve_seismic_kN: float, Vu_kN: float, Pu_comp_kN: float,
                     Ag_mm2: float, mat: Materials) -> tuple[float, str]:
    """C.21.5.4.2: Vc = 0 en la zona 2h si Ve,sismo ≥ ½·Vu y Pu < Ag·f'c/20."""
    lim_p = Ag_mm2 * mat.fc_MPa / 20.0 / 1e3
    cond_a = Vu_kN > 0 and Ve_seismic_kN >= 0.5 * Vu_kN
    cond_b = Pu_comp_kN < lim_p
    if cond_a and cond_b:
        return 0.0, (f"Ve,sismo = {Ve_seismic_kN:.1f} ≥ ½·Vu = {0.5 * Vu_kN:.1f} y Pu = {Pu_comp_kN:.1f} < "
                     f"Ag·f'c/20 = {lim_p:.1f} kN ⇒ Vc = 0")
    return Vc_kN, (f"Vc íntegro (Ve,sismo/Vu = {Ve_seismic_kN / Vu_kN if Vu_kN else 0:.2f}, "
                   f"Pu = {Pu_comp_kN:.1f} vs Ag·f'c/20 = {lim_p:.1f} kN)")


@dataclass(frozen=True)
class ShearCapacity:
    Vc_kN: float
    Vs_kN: float  # provisto (sin tope)
    Vs_used_kN: float  # min(Vs, Vs,max)
    Vs_max_kN: float
    phi: float

    @property
    def Vn_kN(self) -> float:
        return self.Vc_kN + self.Vs_used_kN

    @property
    def phi_Vn_kN(self) -> float:
        return self.phi * self.Vn_kN


def shear_capacity(Vc_kN: float, Av_mm2: float, s_mm: float, bw_mm: float, d_mm: float,
                   mat: Materials, phi: float = PHI_SHEAR) -> ShearCapacity:
    vs = Av_mm2 * mat.fyt * d_mm / s_mm / 1e3 if s_mm > 0 else 0.0
    vmax = vs_max(bw_mm, d_mm, mat).value
    return ShearCapacity(Vc_kN, vs, min(vs, vmax), vmax, phi)


def vn_required(Vu_kN: float, V_mn_kN: float | None) -> tuple[float, float]:
    """Vn requerido y φ asociado, con la regla C.9.3.4(a): φ = 0.60 si Vn < cortante asociado a Mn.

    Si Vu/0.75 ≥ V_mn basta φ = 0.75; si no, el menor entre llegar a V_mn (φ = 0.75) o Vu/0.60.
    """
    v75 = Vu_kN / PHI_SHEAR
    if V_mn_kN is None or v75 >= V_mn_kN:
        return v75, PHI_SHEAR
    v60 = Vu_kN / PHI_SHEAR_SEISMIC
    return (V_mn_kN, PHI_SHEAR) if V_mn_kN <= v60 else (v60, PHI_SHEAR_SEISMIC)


def s_for_vs(Vs_req_kN: float, Av_mm2: float, d_mm: float, mat: Materials) -> float:
    """s = Av·fyt·d/Vs (C.11.4.7.2); inf si no se requiere Vs."""
    if Vs_req_kN <= 0:
        return math.inf
    return Av_mm2 * mat.fyt * d_mm / (Vs_req_kN * 1e3)
