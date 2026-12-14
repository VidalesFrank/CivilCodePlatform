"""Cortante de pilas y pilotes circulares — NSR-10 C.11.2.3, C.11.2.1.2, C.11.2.2.3, C.11.4.

Sección circular (C.11.2.3): bw = D y d = 0.8·D. Espiral o aros (C.11.4.7.3): Av = 2·Ab,
s medido a lo largo del eje. Hueca: bw = 2·t (las dos paredes), d = 0.8·D y Ag neta en el
término de carga axial [criterio CivilCode; ARCO calculaba un Ag sin sentido por un error de
precedencia `D ^ 2 ^ -D2 ^ 2`].

Carga axial con su signo (corrige ARCO, que invertía Nu con FT = −1 y luego tomaba
min(Vc0, Vc1), anulando siempre el beneficio de la compresión y sin aplicar C.11-8):
  Nu > 0 compresión: Vc = 0.17(1 + Nu/(14Ag))λ√f'c·bw·d     (C.11.2.1.2)
  Nu < 0 tracción:   Vc = 0.17(1 + 0.29Nu/Ag)λ√f'c·bw·d ≥ 0 (C.11.2.2.3)
Demanda resultante Vu = √(V2² + V3²) (ARCO: max componente). φ = 0.75 (C.9.3.2.3).
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

from ..common.checks import cd_check, min_check, ratio_check
from ..common.materials import Materials
from ..common.phi import PHI_SHEAR
from ..common.rebar import Bar
from ..common.shear import av_min, s_max_shear, vc_with_axial, vs_max
from ..types import Check, Demand


@dataclass(frozen=True)
class ShearSection:
    bw_mm: float
    d_mm: float
    Ag_mm2: float
    Av_mm2: float


def shear_section(D_mm: float, hole_D_mm: float | None, Ag_mm2: float, tie: Bar) -> ShearSection:
    bw = D_mm if hole_D_mm is None else D_mm - hole_D_mm
    return ShearSection(bw, 0.8 * D_mm, Ag_mm2, 2.0 * tie.area_mm2)


@dataclass(frozen=True)
class ShearCapacity:
    phiVn: float
    Vc: float
    Vs: float
    equation: str


def capacity(ss: ShearSection, mat: Materials, Nu_kN: float, s_mm: float) -> ShearCapacity:
    vc = vc_with_axial(ss.bw_mm, ss.d_mm, ss.Ag_mm2, Nu_kN, mat)
    vs_raw = ss.Av_mm2 * mat.fyt * ss.d_mm / s_mm / 1e3
    vmax = vs_max(ss.bw_mm, ss.d_mm, mat).value
    vs = min(vs_raw, vmax)
    phiVn = PHI_SHEAR * (vc.value + vs)
    eq = (f"bw = {ss.bw_mm:.0f}, d = 0.8D = {ss.d_mm:.0f} mm; Nu = {Nu_kN:.1f} kN ⇒ {vc.equation} = {vc.value:.1f} kN "
          f"({vc.clause}); Vs = 2Ab·fyt·d/s = {ss.Av_mm2:.0f}·{mat.fyt:.0f}·{ss.d_mm:.0f}/{s_mm:.0f} = {vs_raw:.1f} kN"
          f"{' ≤ Vs,max = ' + format(vmax, '.1f') if vs_raw > vmax else ''}; "
          f"φVn = 0.75·({vc.value:.1f} + {vs:.1f}) = {phiVn:.1f} kN")
    return ShearCapacity(phiVn, vc.value, vs, eq)


def vu_of(d: Demand) -> float:
    return math.hypot(d.V2, d.V3)


def shear_checks(ss: ShearSection, mat: Materials, demands: Sequence[Demand], s_of_station, umbral: float,
                 prefix: str = "pier") -> list[Check]:
    """s_of_station(z_m) → separación del refuerzo transversal a esa profundidad."""
    out: list[Check] = []
    if not demands:
        return out
    worst: tuple[float, Demand, ShearCapacity] | None = None
    need_min: list[tuple[Demand, float, float]] = []  # (demanda, s, Vs requerido)
    for d in demands:
        Vu = vu_of(d)
        s = s_of_station(d.station_m)
        cap = capacity(ss, mat, d.P, s)
        cdv = math.inf if Vu < 1e-9 else cap.phiVn / Vu
        if worst is None or cdv < worst[0]:
            worst = (cdv, d, cap)
        if Vu > 0.5 * PHI_SHEAR * cap.Vc:  # C.11.4.6.1
            need_min.append((d, s, max(Vu / PHI_SHEAR - cap.Vc, 0.0)))
    assert worst is not None
    _, d, cap = worst
    Vu = vu_of(d)
    out.append(cd_check(
        f"{prefix}.shear", "C.11.2.3, C.11.2.1.2 / C.11.2.2.3, C.11.4.7.3, C.9.3.2.3",
        "Cortante con Vu resultante y carga axial con su signo", cap.phiVn, Vu, umbral=umbral, unit="kN",
        combo=d.combo,
        equation=f"Vu = √(V2² + V3²) = √({d.V2:.1f}² + {d.V3:.1f}²) = {Vu:.1f} kN [z = {d.station_m:.2f} m]; {cap.equation}"))
    if need_min:
        d, s, _ = max(need_min, key=lambda t: t[1])
        amin = av_min(ss.bw_mm, s, mat)
        out.append(min_check(
            f"{prefix}.shear.av_min", "C.11.4.6.1, C.11.4.6.3", "Refuerzo mínimo a cortante (Vu > φVc/2)",
            ss.Av_mm2, amin.value, unit="mm²", equation=f"{amin.equation} = {amin.value:.0f} mm²; Av = 2Ab = {ss.Av_mm2:.0f}"))
        d, s, vsr = max(need_min, key=lambda t: t[1] / s_max_shear(ss.d_mm, t[2], ss.bw_mm, mat).value)
        smx = s_max_shear(ss.d_mm, vsr, ss.bw_mm, mat)
        out.append(ratio_check(
            f"{prefix}.shear.s_max", smx.clause, "Separación máxima del refuerzo a cortante", s / smx.value, 1.0,
            combo=d.combo, equation=f"s = {s:.0f} mm ≤ {smx.equation} = {smx.value:.0f} mm"))
    return out
