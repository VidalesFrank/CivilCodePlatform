"""Detallado de vigas: confinamiento, separaciones, ramas, desarrollo, corte de barras y traslapos.

NSR-10: C.21.5.3 (DES), C.21.3.4 (DMO), C.11.4.5, C.7.10.5.3, C.12.10–C.12.12, C.12.15,
C.21.5.2.3, C.21.7.2.3, C.21.7.5. Las longitudes salen de `common.development`.

Corrige la metodología §5.4 (bug de ARCO): n₀ = ceil((Lo − s₁)/s₀) + 1 garantiza
s₁ + (n₀ − 1)·s₀ ≥ Lo, y s₀ se redondea siempre HACIA ABAJO.
"""

from __future__ import annotations

import math

from ..common.calc import Calc
from ..common.development import (
    ld_simplified,
    ldh,
    ldh_seismic,
    splice_tension,
)
from ..common.materials import Materials
from ..common.rebar import Bar
from .rules import LevelRules

FIRST_HOOP_MAX_MM = 50.0  # C.21.5.3.2 / C.21.3.4.2
LATERAL_SUPPORT_CLEAR_MM = 150.0  # C.7.10.5.3


def confinement_length(h_mm: float, rules: LevelRules) -> Calc:
    """Lo = 2h desde la cara (DES C.21.5.3.1, DMO C.21.3.4.2). En DMI no hay zona confinada."""
    if rules.lo_clause is None:
        raise ValueError(f"{rules.level}: no hay longitud de confinamiento normativa")
    return Calc(2.0 * h_mm, "mm", rules.lo_clause, f"Lo = 2h = 2·{h_mm:.0f}")


def s0_max(rules: LevelRules, d_mm: float, db_long_min_mm: float, db_tie_mm: float) -> Calc:
    """Separación máxima en la zona confinada según el nivel.

    DES (C.21.5.3.2): min(d/4, 6·db,long, 150 mm) — más estricto que ACI 318-08 (8db, 24dbe, 300).
    DMO (C.21.3.4.2): min(d/4, 8·db,long, 24·db,estribo, 300 mm).
    """
    r = rules.s0
    if r is None:
        raise ValueError(f"{rules.level}: no hay zona confinada")
    terms = [d_mm / 4.0, r.k_db * db_long_min_mm]
    txt = [f"d/4 = {d_mm / 4:.1f}", f"{r.k_db:.0f}db = {r.k_db:.0f}·{db_long_min_mm:.1f} = {r.k_db * db_long_min_mm:.1f}"]
    if r.k_dbe is not None:
        terms.append(r.k_dbe * db_tie_mm)
        txt.append(f"{r.k_dbe:.0f}dbe = {r.k_dbe * db_tie_mm:.1f}")
    terms.append(r.s_abs_mm)
    txt.append(f"{r.s_abs_mm:.0f}")
    return Calc(min(terms), "mm", r.clause, "s₀ = min(" + ", ".join(txt) + ")")


def s_max_general(rules: LevelRules, d_mm: float, Vs_req_kN: float, bw_mm: float, mat: Materials) -> Calc:
    """Fuera de la zona confinada: d/2 ≤ 600 (DMI C.11.4.5.1; DMO C.21.3.4.3; DES C.21.5.3.4) y
    d/4 ≤ 300 si Vs > 0.33√f'c·bw·d (C.11.4.5.3, todos los niveles)."""
    lim = 0.33 * mat.sqrt_fc * bw_mm * d_mm / 1e3
    if Vs_req_kN > lim:
        return Calc(min(d_mm / 4.0, 300.0), "mm", "C.11.4.5.3",
                    f"Vs = {Vs_req_kN:.1f} > 0.33√f'c·bw·d = {lim:.1f} kN ⇒ s ≤ min(d/4, 300)")
    return Calc(min(d_mm / 2.0, 600.0), "mm", rules.s_out_clause, f"s ≤ min(d/2, 600) = min({d_mm / 2:.1f}, 600)")


def floor_to(x: float, step: float) -> float:
    return math.floor(x / step + 1e-9) * step


def ceil_to(x: float, step: float) -> float:
    return math.ceil(x / step - 1e-9) * step


def legs_for_lateral_support(n_layer: int, clear_spacing_mm: float) -> int:
    """C.7.10.5.3 (exigido en DES por C.21.5.3.3): toda barra de esquina y barras alternas con
    soporte lateral; ninguna barra sin soporte a más de 150 mm libres de una soportada.
    Con barras equiespaciadas: alternas si s libre ≤ 150, si no todas."""
    if n_layer <= 2:
        return 2
    if clear_spacing_mm <= LATERAL_SUPPORT_CLEAR_MM:
        return math.ceil((n_layer - 1) / 2) + 1
    return n_layer


def end_zone_count(Lo_mm: float, s0_mm: float, first_mm: float = FIRST_HOOP_MAX_MM) -> int:
    """n₀ tal que first + (n₀ − 1)·s₀ ≥ Lo."""
    return max(1, math.ceil((Lo_mm - first_mm) / s0_mm - 1e-9) + 1)


def center_count(L_mm: float, s_mm: float) -> int:
    """Estribos interiores en un tramo de longitud L entre dos estribos existentes."""
    if L_mm <= 0:
        return 0
    return max(0, math.ceil(L_mm / s_mm - 1e-9) - 1)


def is_top_cast(h_mm: float, y_from_top_mm: float) -> bool:
    """C.12.2.4(a): ψt = 1.3 si hay más de 300 mm de concreto fresco debajo de la barra."""
    return h_mm - y_from_top_mm > 300.0


def ld_bar(b: Bar, mat: Materials, *, top: bool, favorable: bool) -> Calc:
    return ld_simplified(b, mat, favorable=favorable, top=top)


def hook_length(b: Bar, mat: Materials, rules: LevelRules) -> Calc:
    """Gancho estándar 90° en el apoyo extremo: C.21.7.5.1 en DES; C.12.5 en DMO y DMI."""
    if rules.hook == "seismic":
        return ldh_seismic(b, mat)
    return ldh(b, mat)


def lap_length(b: Bar, mat: Materials, *, top: bool, favorable: bool) -> Calc:
    """Traslapo clase B (C.12.15.1): 1.3·ld, ld sin reducción por exceso de refuerzo."""
    return splice_tension(ld_bar(b, mat, top=top, favorable=favorable))


def splice_stirrup_s_max(rules: LevelRules, d_mm: float) -> Calc | None:
    """DES C.21.5.2.3: estribos en la longitud del traslapo a s ≤ min(d/4, 100 mm). DMO/DMI: sin requisito."""
    if rules.lap_stirrups_clause is None:
        return None
    return Calc(min(d_mm / 4.0, 100.0), "mm", rules.lap_stirrups_clause, f"s ≤ min(d/4, 100) = min({d_mm / 4:.1f}, 100)")


def negative_bar_extension(d_mm: float, db_mm: float, Ln_m: float) -> float:
    """C.12.12.3: ≥ 1/3 del As⁻ se prolonga max(d, 12db, ln/16) más allá del punto de inflexión (mm)."""
    return max(d_mm, 12.0 * db_mm, Ln_m * 1000.0 / 16.0)


def cutoff_extension(d_mm: float, db_mm: float) -> float:
    """C.12.10.3: las barras se prolongan max(d, 12db) más allá del punto donde dejan de requerirse."""
    return max(d_mm, 12.0 * db_mm)


def hmin_table(Ln_m: float, cont_i: bool, cont_j: bool, cantilever: bool, fy_MPa: float) -> Calc:
    """C.9.5(a): altura mínima de vigas sin cálculo de deflexiones (L/16, L/18.5, L/21, L/8)."""
    if cantilever:
        k, case = 8.0, "voladizo"
    elif cont_i and cont_j:
        k, case = 21.0, "ambos extremos continuos"
    elif cont_i or cont_j:
        k, case = 18.5, "un extremo continuo"
    else:
        k, case = 16.0, "simplemente apoyada"
    corr = 0.4 + fy_MPa / 700.0
    val = Ln_m * 1000.0 / k * corr
    return Calc(val, "mm", "C.9.5(a)", f"hmin = L/{k}·(0.4 + fy/700) = {Ln_m * 1000:.0f}/{k}·{corr:.2f} ({case})")


def torsion_threshold_kNm(b_mm: float, h_mm: float, mat: Materials) -> float:
    """C.11.5.1(a): Tu despreciable si Tu < φ·0.083λ√f'c·Acp²/pcp (φ = 0.75)."""
    acp = b_mm * h_mm
    pcp = 2.0 * (b_mm + h_mm)
    return 0.75 * 0.083 * mat.lambda_ * mat.sqrt_fc * acp**2 / pcp / 1e6
