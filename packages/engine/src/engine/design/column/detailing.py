"""Detallado de columnas: cuantías, número y separación de barras, dimensiones, ALR, traslapos.

- ρ: 0.01 ≤ ρ ≤ 0.04 (DES C.21.6.3.1; DMO C.21.3.5.2; DMI C.10.9.1). Límites ajustables por
  `company["rho_min"]`, `company["rho_max"]`.
- Número mínimo de barras: 4 con estribos rectangulares o circulares, 6 con espiral (C.10.9.2).
- Separación libre ≥ max(1.5·db, 40 mm, 4/3·agregado) (C.7.6.3, C.3.3.2).
- Dimensiones: DES b_min ≥ 300 mm y b_min/b_max ≥ 0.4 (C.21.6.1.1-2); DMO b_min ≥ 250 mm
  (C.21.3.5.1) o ≥ 200 mm si Pu ≤ Ag·f'c/10 (C.21.3.2 → C.21.3.4.1). Las excepciones para secciones T, C o I (DES 250 mm y 0.09 m²; DMO 200 mm y
  0.0625 m²) no se modelan (solo secciones rectangulares y circulares).
- ALR = Pu/(f'c·Ag) — **criterio de empresa** (no es C/D ni artículo NSR-10), límite
  `company["alr_limit"]` (0.30 por defecto, methodology §9.2).
- Traslapo: DES (C.21.6.3.2) y DMO (C.21.3.5.3) solo en la mitad central de la luz libre, como
  empalme de TRACCIÓN clase B = 1.3·ld (C.12.15.1; ld = menor de C.12.2.2 y C.12.2.3 con Ktr de
  los estribos del traslapo, sin reducción por exceso de refuerzo). En DES con el refuerzo
  transversal de lo (s ≤ so, C.21.6.3.2) en toda su longitud; en DMO con el de fuera de lo.
  DMO con Pu ≤ Ag·f'c/10 (C.21.3.2 → C.21.3.4.5: solo se prohíbe en el nudo) y DMI: centrado,
  sin restricción de zona dentro de ln.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

from ..common.checks import cd_check, min_check, ratio_check
from ..common.development import SpliceClass, ktr, ld_general, ld_simplified, splice_tension
from ..common.materials import Materials
from ..types import Check, Demand, Dissipation, TraceStep
from .confinement import faces
from ..common.interaction import Section
from .inputs import ColumnGeometry, ColumnInput, LongitudinalBars, Shape, SpliceDetail, TransverseBars, TransverseType
from .levels import Level, rules

RHO_MIN = 0.01
RHO_MAX = 0.04


def rho_limits(company: dict[str, object]) -> tuple[float, float]:
    return float(company.get("rho_min", RHO_MIN)), float(company.get("rho_max", RHO_MAX))  # type: ignore[arg-type]


def min_clear_spacing(lb: LongitudinalBars, aggregate_max_mm: float) -> float:
    return max(1.5 * lb.db_max_mm, 40.0, 4.0 / 3.0 * aggregate_max_mm)


def bar_pitch_min(geom: ColumnGeometry, lb: LongitudinalBars, cover_c_mm: float) -> float:
    """Menor separación centro a centro entre barras adyacentes."""
    if geom.shape == Shape.CIRC:
        r = geom.D_mm / 2.0 - cover_c_mm
        return 2 * r * math.sin(math.pi / lb.n_circ)
    return min(f.pitch_mm for f in faces(geom, lb, cover_c_mm))


def bar_pitch_max(geom: ColumnGeometry, lb: LongitudinalBars, cover_c_mm: float) -> float:
    if geom.shape == Shape.CIRC:
        return bar_pitch_min(geom, lb, cover_c_mm)
    return max(f.pitch_mm for f in faces(geom, lb, cover_c_mm))


def detailing_checks(geom: ColumnGeometry, mat: Materials, lb: LongitudinalBars, ttype: TransverseType,
                     dissipation: Level, cover_c_mm: float, aggregate_max_mm: float,
                     company: dict[str, object]) -> list[Check]:
    out: list[Check] = []
    Ag = geom.Ag_mm2
    Ast = lb.area_mm2(geom.shape)
    rho = Ast / Ag
    rmin, rmax = rho_limits(company)
    R = rules(dissipation)
    clause = R.rho_clause
    out.append(min_check("col.rho.min", clause, "Cuantía longitudinal mínima", rho, rmin,
                         equation=f"ρ = Ast/Ag = {Ast:.0f}/{Ag:.0f} = {rho:.4f} ≥ {rmin}"))
    out.append(ratio_check("col.rho.max", clause, "Cuantía longitudinal máxima", rho, rmax,
                           equation=f"ρ = {rho:.4f} ≤ {rmax}"))
    nmin = 6 if ttype == TransverseType.SPIRAL else 4
    n = lb.count(geom.shape)
    out.append(min_check("col.bars.min", "C.10.9.2", "Número mínimo de barras longitudinales", n, nmin,
                         unit="barras", equation=f"n = {n} ≥ {nmin}"))
    s_req = min_clear_spacing(lb, aggregate_max_mm)
    clear = bar_pitch_min(geom, lb, cover_c_mm) - lb.db_max_mm
    out.append(min_check("col.bars.clear_spacing", "C.7.6.3, C.3.3.2", "Separación libre mínima entre barras",
                         clear, s_req, unit="mm",
                         equation=f"libre = {clear:.0f} mm ≥ max(1.5db, 40, 4/3·{aggregate_max_mm:.0f}) = {s_req:.1f} mm"))
    if R.dims_min_mm is not None:
        out.append(min_check("col.dims.min", R.dims_clause, f"Dimensión menor de la sección ({R.level})",
                             geom.min_dim, R.dims_min_mm, unit="mm",
                             equation=f"b_min = {geom.min_dim:.0f} ≥ {R.dims_min_mm:.0f} mm"))
    if R.dims_aspect_min is not None:
        out.append(min_check("col.dims.aspect", R.dims_clause, f"Relación b_min/b_max ({R.level})",
                             geom.min_dim / geom.max_dim, R.dims_aspect_min,
                             equation=f"{geom.min_dim:.0f}/{geom.max_dim:.0f} = {geom.min_dim / geom.max_dim:.2f} "
                                      f"≥ {R.dims_aspect_min}"))
    return out


def alr_check(geom: ColumnGeometry, mat: Materials, demands: Sequence[Demand], company: dict[str, object],
              dissipation: Dissipation) -> Check | None:
    """Límite por nivel: company["alr_limit_DES|DMO|DMI"] → company["alr_limit"] → 0.30."""
    comp = [d for d in demands if d.P > 0]
    if not comp:
        return None
    d = max(comp, key=lambda x: x.P)
    lim = float(company.get(f"alr_limit_{Dissipation(dissipation).value}", company.get("alr_limit", 0.30)))  # type: ignore[arg-type]
    alr = d.P * 1e3 / (mat.fc_MPa * geom.Ag_mm2)
    return ratio_check("col.alr", "[EMPRESA] (no NSR-10)", "Relación de carga axial ALR = Pu/(f'c·Ag)", alr, lim,
                       combo=d.combo,
                       equation=f"ALR = {d.P:.0f}e3/({mat.fc_MPa:.0f}·{geom.Ag_mm2:.0f}) = {alr:.3f} ≤ {lim:.2f}",
                       note="Criterio de empresa: el 0.30 no es un artículo NSR-10 (ver 02_columnas.md §3 paso 7)")


def splice_design(geom: ColumnGeometry, mat: Materials, lb: LongitudinalBars, tb: TransverseBars,
                  dissipation: Level, clear_cover_mm: float, cover_c_mm: float,
                  lo_mm: float, umbral_fit: float = 1.0) -> tuple[SpliceDetail, list[Check], TraceStep]:
    """ld = menor entre C.12.2.2 (simplificado) y C.12.2.3 (general con cb y Ktr de los
    estribos del traslapo); ambos métodos están permitidos por la norma."""
    b = lb.corner if lb.corner.db_mm >= lb.main.db_mm else lb.main
    pitch = bar_pitch_min(geom, lb, cover_c_mm)
    clear_cover_bar = clear_cover_mm + tb.tie.db_mm
    # en la zona de traslapo las barras van en pareja: separación libre entre pares = paso − 2db
    favorable = clear_cover_bar >= b.db_mm and (pitch - 2 * b.db_mm) >= b.db_mm
    ld_s = ld_simplified(b, mat, favorable=favorable)
    # C.12.2.3: cb = min(recubrimiento al centro de la barra, ½ separación c-c); Ktr = 40·Atr/(s·n)
    R = rules(dissipation)
    s_lap = tb.s_lo_mm if R.splice_confined else tb.s_mid_mm
    cb = min(cover_c_mm, pitch / 2.0)
    if geom.shape == Shape.RECT:
        fx, fy = faces(geom, lb, cover_c_mm)
        ktr_v = min(ktr(tb.legs_y * tb.tie.area_mm2, s_lap, fx.n), ktr(tb.legs_x * tb.tie.area_mm2, s_lap, fy.n))
    else:
        ktr_v = 0.0  # conservador: plano de hendimiento radial no modelado
    ld_g = ld_general(b, mat, cb_mm=cb, ktr_mm=ktr_v)
    ld = ld_g if ld_g.value < ld_s.value else ld_s
    ls = splice_tension(ld, SpliceClass.B)
    ln = geom.clear_height_mm
    clause = R.splice_clause
    if R.splice_zone == "mid_half":
        z0, z1 = ln / 4.0, 3.0 * ln / 4.0
    elif R.splice_zone == "outside_lo":
        z0, z1 = lo_mm, ln - lo_mm
    else:
        z0, z1 = 0.0, ln
    start = ln / 2.0 - ls.value / 2.0
    det = SpliceDetail(ls.value, start, start + ls.value, z0, z1, "B", clause)
    chk = cd_check("col.splice.fit", clause, "El traslapo cabe en la zona permitida", z1 - z0, ls.value,
                   umbral=umbral_fit, unit="mm",
                   equation=f"zona [{z0:.0f}, {z1:.0f}] mm = {z1 - z0:.0f} mm ≥ ls = {ls.equation}",
                   note="Si no cabe: empalmes mecánicos/soldados (C.21.1.6) o barras de menor diámetro")
    step = TraceStep("Traslapo de barras longitudinales", clause,
                     f"{ld_s.equation}; {ld_g.equation} (cb = {cb:.1f} mm, Ktr = {ktr_v:.1f} mm, s = {s_lap:.0f} mm) "
                     f"⇒ se usa {ld.clause}; {ls.equation}; ubicado en [{start:.0f}, {start + ls.value:.0f}] mm "
                     f"sobre la losa; refuerzo transversal en el traslapo: s = {s_lap:.0f} mm",
                     f"ls = {ls.value:.0f} mm")
    return det, [chk], step


def scwb_checks(inp: ColumnInput, sec: Section, demands: Sequence[Demand], dissipation: Level) -> list[Check]:
    """Columna fuerte – viga débil (DES C.21.6.2.2, DMO C.21.3.6.2; ec. C.21-4):
    ΣMnc ≥ factor·ΣMnb, con Mnc el MENOR Mn de la columna en el rango de Pu sísmico."""
    R = rules(dissipation)
    if R.scwb_factor is None:
        return []
    from .shear import nominal_moment  # import local: evita ciclo detailing ↔ shear

    out: list[Check] = []
    seis = [d for d in demands if d.seismic] or list(demands)
    P_lo, P_hi = min(d.P for d in seis), max(d.P for d in seis)
    for ax, mnb, above in (("3", inp.scwb_sum_mnb_m3_kNm, inp.scwb_mnc_above_m3_kNm),
                           ("2", inp.scwb_sum_mnb_m2_kNm, inp.scwb_mnc_above_m2_kNm)):
        if mnb is None:
            continue
        axis = "2" if ax == "3" else "3"  # M3 ↔ eje de cortante 2 (Mx), M2 ↔ 3 (My)
        if inp.geometry.shape == Shape.CIRC:
            axis = "r"
        mnc = nominal_moment(sec, inp.materials, axis, P_lo, P_hi, 1.0, lowest=True)
        mnc_above = above if above is not None else mnc
        cap = mnc + mnc_above
        out.append(cd_check(
            f"col.scwb.{ax}", R.scwb_clause, f"Columna fuerte – viga débil (M{ax})", cap, R.scwb_factor * mnb,
            umbral=1.0, unit="kN·m",
            equation=f"ΣMnc = {mnc:.1f} + {mnc_above:.1f} = {cap:.1f} kN·m ≥ {R.scwb_factor}·ΣMnb = "
                     f"{R.scwb_factor}·{mnb:.1f} = {R.scwb_factor * mnb:.1f} kN·m (Mnc mínimo en Pu∈[{P_lo:.0f}, {P_hi:.0f}])",
            note=R.scwb_alt_note))
    return out
