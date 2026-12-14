"""Elementos de borde de muros — NSR-10 C.21.9.6.

- Método de deformaciones (C.21.9.6.2): requiere EB si c ≥ lw / (600·δu/hw), δu/hw ≥ 0.007;
  extensión vertical ≥ max(lw, Mu/(4Vu)) desde la sección crítica.
- Método de esfuerzos (C.21.9.6.3): σ = Pu/Ag + Mu·y/I (sección bruta, elástica) > 0.2f'c;
  se puede descontinuar donde σ < 0.15f'c. Unidades coherentes kN·1e3/mm² = MPa (corrige
  BUG-CC 1: el umbral de CivilCode era 10 veces menor y sin momento).
- Longitud horizontal (C.21.9.6.4a): max(c − 0.1·lw, c/2); con aletas incluye la aleta y
  ≥ 300 mm dentro del alma (C.21.9.6.4b).
- Confinamiento DES (C.21.9.6.4c → C.21.6.4.2–4, sin ec. C.21-7): Ash ≥ 0.09·s·bc·f'c/fyt
  (C.21-8) en las DOS direcciones (corrige A7 de ARCO); s ≤ min(b/3, 6·db, s0),
  s0 = 100 + (350 − hx)/3 ∈ [100, 150] (C.21.9.6.4c sustituye b/4 de C.21.6.4.3(a) por b/3;
  corrige A6 de ARCO, que usaba la fórmula de columnas DMO); hx ≤ 350 mm.
- Confinamiento DMO (C.21.4.4.3 sustituye C.21.9.6.4c): C.21.3.5.6(a)-(d), C.21.3.5.7 sin la
  ec. C.21-2 (Ash ≥ 0.06·s·bc·f'c/fyt, C.21-3) y C.21.3.5.8 (hx ≤ 350 mm); el límite (c) pasa a
  b/2 sin necesidad de ser menor que 150 mm.
- Borde no especial (C.21.9.6.5): si ρ_borde > 2.8/fy, refuerzo transversal con s ≤ 200 mm.

DMO: δu/hw ≥ 0.0035 (C.21.4.4.1), σ de requerir/descontinuar 0.30/0.22f'c (C.21.4.4.2) y
coeficiente de Ash 0.06 (C.21.4.4.3) son valores NSR-10; la empresa puede sustituirlos
(opts.company) y en ese caso se emite una nota.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

from ..common.calc import Calc
from ..types import DesignOptions
from .inputs import Flange
from .levels import LevelRules, level_rules

HX_MAX_MM = 350.0  # C.21.6.4.2
S_NONSPECIAL_MAX_MM = 200.0  # C.21.9.6.5(a)


EBParams = LevelRules  # compatibilidad: los parámetros de EB viven en la matriz de niveles


def eb_params(opts: DesignOptions) -> LevelRules:
    return level_rules(opts)


def eb_tolerance(opts: DesignOptions) -> float:
    """Criterio de empresa E2/E3: requiere si ratio > 1/tolerancia (1.0 = norma)."""
    return float(opts.company.get("wall_eb_tolerance", 1.0))


# --------------------------------------------------------------------------- método de deformaciones


def c_limit(lw_mm: float, delta_u_m: float, hw_m: float, drift_min: float = 0.007) -> Calc:
    """C.21.9.6.2(a): c_lim = lw / (600·max(δu/hw, mínimo)) — en mm."""
    r = delta_u_m / hw_m
    rr = max(r, drift_min)
    val = lw_mm / (600.0 * rr)
    return Calc(val, "mm", "C.21.9.6.2(a)",
                f"c_lim = lw/(600·max(δu/hw, {drift_min})) = {lw_mm:.0f}/(600·max({delta_u_m:.4f}/{hw_m:.2f}"
                f" = {r:.5f}, {drift_min})) = {val:.1f} mm")


def eb_height_displacement(lw_mm: float, Mu_kNm: float, Vu_kN: float) -> Calc:
    """C.21.9.6.2(b): extensión vertical ≥ max(lw, Mu/(4·Vu)) — en mm."""
    mv = math.inf if abs(Vu_kN) < 1e-9 else abs(Mu_kNm) / (4.0 * abs(Vu_kN)) * 1000.0
    val = max(lw_mm, mv)
    return Calc(val, "mm", "C.21.9.6.2(b)",
                f"max(lw = {lw_mm:.0f}, Mu/(4Vu) = {abs(Mu_kNm):.0f}/(4·{abs(Vu_kN):.0f}) = {mv:.0f}) mm")


# --------------------------------------------------------------------------- método de esfuerzos


@dataclass(frozen=True)
class GrossProps:
    A_mm2: float
    yc_mm: float
    I_mm4: float  # respecto al eje x centroidal (flexión en el plano)
    y_max_mm: float
    y_min_mm: float


def gross_props(poly: Sequence[tuple[float, float]]) -> GrossProps:
    a = sy = ixx = 0.0
    n = len(poly)
    for i in range(n):
        x0, y0 = poly[i]
        x1, y1 = poly[(i + 1) % n]
        cr = x0 * y1 - x1 * y0
        a += cr
        sy += (y0 + y1) * cr
        ixx += (y0 * y0 + y0 * y1 + y1 * y1) * cr
    a *= 0.5
    yc = sy / (6.0 * a)
    ixx = ixx / 12.0
    if a < 0:
        a, ixx = -a, -ixx
    I = ixx - a * yc * yc
    ys = [p[1] for p in poly]
    return GrossProps(a, yc, I, max(ys), min(ys))


def edge_stress(g: GrossProps, P_kN: float, M3_kNm: float, end: str) -> float:
    """σ (MPa, compresión +) en la fibra extrema del extremo `end`. M3 > 0 comprime `pos`."""
    if end == "pos":
        dist, m = g.y_max_mm - g.yc_mm, M3_kNm
    else:
        dist, m = g.yc_mm - g.y_min_mm, -M3_kNm
    return P_kN * 1e3 / g.A_mm2 + m * 1e6 * dist / g.I_mm4


# --------------------------------------------------------------------------- geometría y confinamiento


def eb_length_required(c_mm: float, lw_mm: float, flange: Flange | None) -> Calc:
    """C.21.9.6.4(a)(b): max(c − 0.1lw, c/2); con aleta comprimida: tf + 300 mm como mínimo."""
    a, b = c_mm - 0.1 * lw_mm, c_mm / 2.0
    val = max(a, b)
    eq = f"max(c − 0.1lw, c/2) = max({c_mm:.0f} − {0.1 * lw_mm:.0f}, {c_mm:.0f}/2) = {val:.0f} mm"
    clause = "C.21.9.6.4(a)"
    if flange is not None:
        fl = flange.thickness_mm + 300.0
        if fl > val:
            val = fl
        eq += f"; aleta: ≥ tf + 300 = {fl:.0f} mm"
        clause += ", C.21.9.6.4(b)"
    return Calc(val, "mm", clause, eq)


def s0_mm(hx_mm: float) -> float:
    """C.21.6.4.3(c): s0 = 100 + (350 − hx)/3, entre 100 y 150 mm."""
    return min(150.0, max(100.0, 100.0 + (350.0 - hx_mm) / 3.0))


def eb_spacing_max(b_min_mm: float, db_long_mm: float, hx_mm: float,
                   model: str = "C.21.6.4.3", db_hoop_mm: float | None = None) -> Calc:
    """Separación máxima de estribos del EB especial según el nivel.

    DES (C.21.9.6.4c → C.21.6.4.3): s ≤ min(b/3, 6·db, s0), s0 = 100 + (350 − hx)/3 ∈ [100, 150]
    (C.21.9.6.4c reemplaza el b/4 de C.21.6.4.3(a) por b/3).
    DMO (C.21.4.4.3 → C.21.3.5.6(a)-(d)): s ≤ min(8·db, 16·dbe, (c), 150), con el límite (c) igual
    a b/2 pero sin necesidad de tomarlo menor que 150 mm: (c) = max(b/2, 150).
    """
    if model == "C.21.3.5.6":
        dbe = db_hoop_mm if db_hoop_mm is not None else 9.5
        lim_c = max(b_min_mm / 2.0, 150.0)
        val = min(8.0 * db_long_mm, 16.0 * dbe, lim_c, 150.0)
        return Calc(val, "mm", "C.21.4.4.3 → C.21.3.5.6(a)-(d)",
                    f"s ≤ min(8db = {8 * db_long_mm:.0f}, 16dbe = {16 * dbe:.0f}, "
                    f"max(b/2 = {b_min_mm / 2:.0f}, 150) = {lim_c:.0f}, 150) = {val:.0f} mm")
    s0 = s0_mm(hx_mm)
    val = min(b_min_mm / 3.0, 6.0 * db_long_mm, s0)
    return Calc(val, "mm", "C.21.9.6.4(c), C.21.6.4.3",
                f"s ≤ min(b/3 = {b_min_mm / 3:.0f}, 6db = {6 * db_long_mm:.0f}, "
                f"s0 = 100 + (350 − {hx_mm:.0f})/3 = {s0:.0f}) = {val:.0f} mm")


def ash_required(coef: float, s_mm: float, bc_mm: float, fc_MPa: float, fyt_MPa: float) -> Calc:
    """Ash = coef·s·bc·f'c/fyt. DES: C.21-8 con 0.09 (C.21-7 no se exige, C.21.9.6.4c);
    DMO: C.21-3 con 0.06 (C.21-2 no se exige, C.21.4.4.3)."""
    val = coef * s_mm * bc_mm * fc_MPa / fyt_MPa
    return Calc(val, "mm²", "C.21.9.6.4(c), C.21.6.4.4",
                f"Ash = {coef}·s·bc·f'c/fyt = {coef}·{s_mm:.0f}·{bc_mm:.0f}·{fc_MPa:.0f}/{fyt_MPa:.0f} = {val:.0f} mm²")


@dataclass(frozen=True)
class CoreDims:
    bc_long_mm: float  # núcleo a lo largo del muro (perpendicular a las ramas que cruzan el espesor)
    bc_thick_mm: float  # núcleo a través del espesor
    hx_mm: float


def core_dims(length_mm: float, tw_mm: float, cover_mm: float, legs_across: int, legs_along: int) -> CoreDims:
    """Dimensiones del núcleo medidas a los bordes exteriores del estribo (C.21.6.4.4).

    A lo largo del muro el EB tiene una sola cara libre: bc_long = L − rec.
    """
    bl = length_mm - cover_mm
    bt = tw_mm - 2.0 * cover_mm
    hx = max(bl / max(legs_across - 1, 1), bt / max(legs_along - 1, 1))
    return CoreDims(bl, bt, hx)
