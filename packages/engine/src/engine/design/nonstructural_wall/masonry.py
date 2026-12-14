"""Mampostería de unidades de perforación vertical solicitada fuera del plano — NSR-10 Título D.

Reforzada (método de resistencia, D.5):
    φ = 0.80 flexión, 0.60 cortante                                (D.5.1.5.1)
    bloque 0.80·f'm, a = 0.85·c, εmu = 0.003                         (D.5.1.6.5, D.5.1.6.6)
    Pu < 0.10·f'm·Ae ⇒ Mu ≤ φ·Re·Mn                                  (D.5.7.2, D.5.7-1)
    Mn = Ase·fy·(d − a/2), Ase = (As·fy + Pu)/fy, a = (As·fy + Pu)/(0.80 f'm b)   (D.5.7-2..4)
    ρ = As/(b·d) ≤ 0.5·ρb                                            (D.5.7.2)
    Re = 1 − (h'/42t)² (h'/t ≤ 30) ó (21t/h')²                      (D.5.5-2)
    h' = luz libre (apoyado arriba y abajo) ó 2·h (voladizo)         (D.5.4.3)
    b efectivo por barra = min(s, 6t) trabado / min(s, 3t) petaca; s si todo inyectado (D.5.4.4.1)
Cortante fuera del plano: φVn = 0.60·(1/6)·√f'm·Amv, Amv = área efectiva  (D.5.7.4, D.5.4.5.1)
No reforzada (D.9.3.1 ⇒ esfuerzos admisibles, Apéndice D-1):
    fb − fa ≤ Ft (Tabla D-1.5-1, tracción perpendicular a las juntas horizontales)
    con 0.6D + 0.7E (B.2.3-10, A.9.4.7); sin incremento de esfuerzos admisibles
Desarrollo en mortero de relleno: ld = 1.5·db²·fy/(K·√f'm) ≥ 300 mm, K ≤ 5db   (D.4.2-1)

b efectivo: el texto de D.5.4.4.1 dice "la mayor" entre 6t y la separación; se usa la MENOR
(TMS 402, conservador). Ver pregunta P-2 en la metodología.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from ..common.calc import Calc
from ..common.rebar import Bar
from .inputs import Bond, GroutFill, Masonry, MortarCement, MortarType

PHI_FLEX = 0.80  # D.5.1.5.1(a)
PHI_SHEAR = 0.60  # D.5.1.5.1(b)
EPS_MU = 0.003  # D.5.1.6.5
ES = 200_000.0  # D.5.2-1


def slenderness_Re(h_eff_m: float, t_m: float) -> Calc:
    r = h_eff_m / t_m
    if r <= 30.0:
        v = 1.0 - (h_eff_m / (42.0 * t_m)) ** 2
        eq = f"Re = 1 − (h'/42t)² = 1 − ({h_eff_m:.2f}/(42·{t_m:.3f}))²"
    else:
        v = (21.0 * t_m / h_eff_m) ** 2
        eq = f"h'/t = {r:.1f} > 30: Re = (21t/h')² = (21·{t_m:.3f}/{h_eff_m:.2f})²"
    return Calc(v, "-", "D.5.5-2", eq)


@dataclass(frozen=True)
class FlexureResult:
    phi_Re_Mn: float  # kN·m/m
    Mn: float  # kN·m/m
    Re: float
    a_mm: float
    d_mm: float
    b_bar_mm: float
    rho: float
    rho_b: float
    axial_ok: bool  # Pu < 0.10 f'm Ae (D.5.7.2)
    equation: str


def rho_balanced(m: Masonry) -> float:
    """ρb = 0.80 f'm·ab/(fy·d), ab = 0.85·εmu/(εmu + fy/Es)·d (D.5.1-2)."""
    return 0.80 * m.fm_MPa * 0.85 * EPS_MU / (EPS_MU + m.fy_MPa / ES) / m.fy_MPa


def flexure_reinforced(m: Masonry, grout: GroutFill, b: Bar, s_m: float, Pu_kN_m: float,
                       h_eff_m: float) -> FlexureResult:
    """φ·Re·Mn por metro de una cortina centrada (d = t/2) de barras b @ s."""
    t = m.t_m * 1000.0
    d = t / 2.0
    s = s_m * 1000.0
    if grout == GroutFill.FULL:
        b_bar = s
    else:
        b_bar = min(s, (6.0 if m.bond == Bond.RUNNING else 3.0) * t)
    Pu_bar = max(Pu_kN_m, 0.0) * 1e3 * s / 1000.0  # N por barra
    T = b.area_mm2 * m.fy_MPa + Pu_bar
    a = T / (0.80 * m.fm_MPa * b_bar)
    Mn_bar = T * (d - a / 2.0) / 1e6  # kN·m
    Mn = Mn_bar * 1000.0 / s
    Re = slenderness_Re(h_eff_m, m.t_m).value
    rho = b.area_mm2 / (b_bar * d)
    rho_b = rho_balanced(m)
    Ae = 1000.0 * m.t_net(grout) * 1000.0
    axial_ok = Pu_kN_m * 1e3 < 0.10 * m.fm_MPa * Ae
    eq = (f"b = {b_bar:.0f} mm, d = t/2 = {d:.0f} mm; a = (As·fy + Pu)/(0.80f'm·b) = ({b.area_mm2:.0f}·{m.fy_MPa:.0f}"
          f" + {Pu_bar:.0f})/(0.80·{m.fm_MPa}·{b_bar:.0f}) = {a:.1f} mm; Mn = (As·fy + Pu)(d − a/2)·1000/s = "
          f"{Mn:.3f} kN·m/m; Re = {Re:.3f}; φReMn = {PHI_FLEX}·{Re:.3f}·{Mn:.3f}")
    return FlexureResult(PHI_FLEX * Re * Mn, Mn, Re, a, d, b_bar, rho, rho_b, axial_ok, eq)


def shear_capacity(m: Masonry, grout: GroutFill) -> Calc:
    """φVn = 0.60·(1/6)·√f'm·Amv por metro (D.5.7-7). Amv = área efectiva (D.5.4.5.1)."""
    t_net = m.t_net(grout) * 1000.0
    Amv = 1000.0 * t_net
    Vn = math.sqrt(m.fm_MPa) * Amv / 6.0 / 1e3
    return Calc(PHI_SHEAR * Vn, "kN/m", "D.5.7.4 (D.5.7-7), D.5.1.5.1(b)",
                f"φVn = 0.60·(1/6)·√f'm·Amv = 0.60·√{m.fm_MPa}·1000·{t_net:.0f}/6")


# Tabla D-1.5-1: tracción por flexión PERPENDICULAR A LAS JUNTAS HORIZONTALES (luz vertical), MPa.
# Columnas: (portland-cal H/M/S, portland-cal N, cemento de mampostería H/M/S, cemento de mampostería N)
_FT_HOLLOW = (0.17, 0.13, 0.10, 0.06)
_FT_GROUTED = (0.45, 0.43, 0.42, 0.40)


def ft_allowable(m: Masonry, grout: GroutFill) -> Calc:
    col = (0 if m.mortar == MortarType.HMS else 1) + (0 if m.cement == MortarCement.PORTLAND_LIME else 2)
    row = _FT_GROUTED if grout == GroutFill.FULL else _FT_HOLLOW
    v = row[col]
    label = "rellenas" if grout == GroutFill.FULL else "sin rellenar"
    return Calc(v, "MPa", "D-1.5.4 (Tabla D-1.5-1)",
                f"Ft (perpendicular a juntas horizontales, perforación vertical {label}, mortero "
                f"{m.mortar}/{m.cement}) = {v}")


def unreinforced_stress(m: Masonry, grout: GroutFill, M_asd_kNm: float, P_asd_kN: float) -> tuple[float, float, str]:
    """Esfuerzo neto de tracción (MPa) en esfuerzos de trabajo: ft = M/S − P/A.

    M_asd y P_asd ya combinados (p. ej. 0.7·M_E y 0.6·D por B.2.3-10, A.9.4.7).
    S = 1000·t_net²/6 (sección rectangular equivalente: conservador para paredes de bloque).
    """
    t = m.t_net(grout) * 1000.0
    S = 1000.0 * t**2 / 6.0
    A = 1000.0 * t
    fb = M_asd_kNm * 1e6 / S
    fa = P_asd_kN * 1e3 / A
    eq = (f"ft = M/S − P/A = {M_asd_kNm:.3f}e6/{S:.4g} − {P_asd_kN:.2f}e3/{A:.0f} = {fb:.3f} − {fa:.3f}")
    return fb - fa, fb, eq


def ld_grout(b: Bar, m: Masonry) -> Calc:
    """D.4.2-1 con K = recubrimiento de la barra centrada (t/2 − db/2) ≤ 5db."""
    K = min(m.t_m * 1000.0 / 2.0 - b.db_mm / 2.0, 5.0 * b.db_mm)
    raw = 1.5 * b.db_mm**2 * m.fy_MPa / (K * math.sqrt(m.fm_MPa))
    v = max(raw, 300.0)
    return Calc(v, "mm", "D.4.2.5.2 (D.4.2-1)",
                f"ld = 1.5·db²·fy/(K√f'm) = 1.5·{b.db_mm}²·{m.fy_MPa:.0f}/({K:.1f}·√{m.fm_MPa}) = {raw:.0f} mm ≥ 300")
