"""Confinamiento y separación del refuerzo transversal de columnas.

DES — C.21.6.4: lo = max(h_max, ln/6, 450 mm) (C.21.6.4.1, con la luz libre REAL, corrige
A4/A4b); hx ≤ 350 mm (C.21.6.4.2); so = min(b_min/4, 6·db,min, 100 + (350 − hx)/3 ∈ [100, 150])
(C.21.6.4.3, C.21-5, corrige A4c); Ash ≥ max(0.3·s·bc·f'c/fyt·(Ag/Ach − 1), 0.09·s·bc·f'c/fyt)
(C.21-7, C.21-8); espiral o aro circular ρs ≥ max(0.45(Ag/Ach − 1)f'c/fyt, 0.12f'c/fyt)
(C.10-5, C.21-6); fuera de lo s ≤ min(6·db, 150 mm) (C.21.6.4.5).

DMO — C.21.3.5: lo = max(ln/6, h_max, 500 mm) (C.21.3.5.6(e)-(g)); so = min(8·db,min, 16·dbe,
b_min/3, 150 mm) (C.21.3.5.6(a)-(d)); hx ≤ 350 mm (C.21.3.5.8); Ash ≥ max(0.20·…·(Ag/Ach − 1),
0.06·s·bc·f'c/fyt) (C.21-2, C.21-3); espiral o aro circular ρs ≥ max(0.08f'c/fyt (C.21-1), C.10-5)
(C.21.3.5.5); fuera de lo s ≤ 2·s(lo) (C.21.3.5.11) y ≤ C.7.10.5.2.

DMO con Pu ≤ Ag·f'c/10 — C.21.3.2 → C.21.3.4 (detallado de elemento de pórtico tipo viga):
lo = 2h (C.21.3.4.6, h = mayor dimensión); so = min(d/4, 8·db,min, 24·dbe, 300 mm)
(C.21.3.4.6(a)-(d), d = menor altura efectiva); sin Ash ni hx (C.21.3.4.7 → C.7.10.5.3); fuera
de 2h s ≤ d/2 con ganchos sísmicos (C.21.3.4.8) y ≤ C.7.10.5.2.

DMI — C.7.10: s ≤ min(16·db, 48·dbe, b_min) (C.7.10.5.2); espiral C.10-5 (C.10.9.3).

Comunes: soporte lateral de barras (C.7.10.5.3: esquinas y barras alternas; ninguna barra sin
soporte a más de 150 mm libres de una soportada), calibre mínimo del estribo (C.7.10.5.1),
paso libre de espiral 25–75 mm (C.7.10.4.3).

Los mínimos prescriptivos se verifican con `min_check` (C/D ≥ 1.0, sin la tolerancia del
umbral C/D de resistencia).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from ..common.calc import Calc
from ..common.checks import min_check, ratio_check
from ..common.materials import Materials
from ..common.hooks import standard_hook
from ..common.rebar import Bar
from ..types import Check, TraceStep
from .inputs import ColumnGeometry, LongitudinalBars, Shape, TransverseBars, TransverseType
from .levels import Level, hook_satisfies, rules

CLEAR_UNSUPPORTED_MAX = 150.0


def lo_required(geom: ColumnGeometry, dissipation: Level) -> Calc | None:
    R = rules(dissipation)
    if R.lo_abs_min_mm is None:
        return None
    if R.lo_rule == "beam_2h":
        h = geom.max_dim
        return Calc(2.0 * h, "mm", R.lo_clause, f"lo = 2h = 2·{h:.0f} mm")
    ln = geom.clear_height_mm
    v = max(geom.max_dim, ln / 6.0, R.lo_abs_min_mm)
    return Calc(v, "mm", R.lo_clause,
                f"lo = max(h = {geom.max_dim:.0f}, ln/6 = {ln / 6:.0f}, {R.lo_abs_min_mm:.0f}) mm")


@dataclass(frozen=True)
class Face:
    """Cara con n barras a paso `pitch` soportadas por ramas paralelas a la otra dirección."""

    name: str  # "x" (cara paralela a x, soportada por legs_y) | "y"
    n: int
    pitch_mm: float


def faces(geom: ColumnGeometry, lb: LongitudinalBars, cover_c_mm: float) -> tuple[Face, Face]:
    x0 = geom.dim_x / 2.0 - cover_c_mm
    y0 = geom.dim_y / 2.0 - cover_c_mm
    return (Face("x", lb.n_x, 2 * x0 / (lb.n_x - 1)), Face("y", lb.n_y, 2 * y0 / (lb.n_y - 1)))


def legs_required(face: Face, db_mm: float, hx_max: float) -> int:
    """Ramas para soportar lateralmente las barras de una cara (C.7.10.5.3 y, en DES, hx)."""
    if face.n <= 2:
        return 2
    gap = 2 if (face.pitch_mm - db_mm <= CLEAR_UNSUPPORTED_MAX and 2 * face.pitch_mm <= hx_max) else 1
    return math.ceil((face.n - 1) / gap) + 1


def hx_provided(face: Face, legs: int) -> float:
    if legs < 2:
        return math.inf
    legs = min(legs, face.n)
    return math.ceil((face.n - 1) / (legs - 1)) * face.pitch_mm


def hx_of(geom: ColumnGeometry, lb: LongitudinalBars, tb: TransverseBars, cover_c_mm: float) -> float:
    if geom.shape == Shape.CIRC:
        r = geom.D_mm / 2.0 - cover_c_mm
        return 2 * r * math.sin(math.pi / lb.n_circ)
    fx, fy = faces(geom, lb, cover_c_mm)
    return max(hx_provided(fx, tb.legs_y), hx_provided(fy, tb.legs_x))


def d_min_mm(geom: ColumnGeometry, cover_c_mm: float | None) -> float:
    """Menor altura efectiva de la sección: menor dimensión − recubrimiento al eje de la barra."""
    if cover_c_mm is None:
        raise ValueError("C.21.3.4.6/C.21.3.4.8 necesitan d: falta el recubrimiento al eje de la barra")
    return geom.min_dim - cover_c_mm


def so_max(geom: ColumnGeometry, dissipation: Level, db_long_min: float, tie: Bar, hx: float,
           cover_c_mm: float | None = None) -> Calc:
    R = rules(dissipation)
    bmin = geom.min_dim
    if R.so_rule == "dmo_beam":
        d = d_min_mm(geom, cover_c_mm)
        v = min(d / 4.0, 8.0 * db_long_min, 24.0 * tie.db_mm, 300.0)
        return Calc(v, "mm", R.so_clause,
                    f"so = min(d/4 = {d / 4:.1f}, 8db = {8 * db_long_min:.1f}, 24dbe = {24 * tie.db_mm:.1f}, 300) mm")
    if R.so_rule == "des":
        so_hx = min(max(100.0 + (350.0 - hx) / 3.0, 100.0), 150.0)
        v = min(bmin / 4.0, 6.0 * db_long_min, so_hx)
        return Calc(v, "mm", R.so_clause,
                    f"so = min(b/4 = {bmin / 4:.1f}, 6db = {6 * db_long_min:.1f}, "
                    f"100 + (350 − hx = {hx:.0f})/3 → {so_hx:.1f}) mm")
    if R.so_rule == "dmo":
        v = min(8.0 * db_long_min, 16.0 * tie.db_mm, bmin / 3.0, 150.0)
        return Calc(v, "mm", R.so_clause,
                    f"so = min(8db = {8 * db_long_min:.1f}, 16dbe = {16 * tie.db_mm:.1f}, b/3 = {bmin / 3:.1f}, 150) mm")
    return s_general_max(geom, db_long_min, tie, R.so_clause)


def s_general_max(geom: ColumnGeometry, db_long_min: float, tie: Bar, clause: str = "C.7.10.5.2") -> Calc:
    v = min(16.0 * db_long_min, 48.0 * tie.db_mm, geom.min_dim)
    return Calc(v, "mm", clause,
                f"s = min(16db = {16 * db_long_min:.1f}, 48dbe = {48 * tie.db_mm:.1f}, b = {geom.min_dim:.0f}) mm")


def s_mid_max(geom: ColumnGeometry, dissipation: Level, db_long_min: float, tie: Bar,
              s_lo_mm: float = math.inf, cover_c_mm: float | None = None) -> Calc:
    """Separación máxima fuera de lo. En DMO depende de la separación USADA en lo (s_lo_mm)."""
    R = rules(dissipation)
    if R.s_mid_rule == "des":
        v = min(6.0 * db_long_min, 150.0)
        return Calc(v, "mm", R.s_mid_clause, f"s = min(6db = {6 * db_long_min:.1f}, 150) mm")
    gen = s_general_max(geom, db_long_min, tie, R.s_mid_clause)
    if R.s_mid_rule == "dmo_beam":
        # C.21.3.4.8: estribos con ganchos sísmicos a s ≤ d/2; además el general C.7.10.5.2
        d = d_min_mm(geom, cover_c_mm)
        v = min(d / 2.0, gen.value)
        return Calc(v, "mm", R.s_mid_clause, f"s = min(d/2 = {d / 2:.1f}, C.7.10.5.2 = {gen.value:.1f}) mm")
    if R.s_mid_rule == "dmo":
        # C.21.3.5.11: misma disposición que en lo, s ≤ 2·s(lo); además el general C.7.10.5.2
        v = min(2.0 * s_lo_mm, gen.value)
        return Calc(v, "mm", R.s_mid_clause, f"s = min(2·s(lo) = {2 * s_lo_mm:.1f}, C.7.10.5.2 = {gen.value:.1f}) mm")
    return gen


def tie_bar_min(lb: LongitudinalBars) -> int:
    """C.7.10.5.1: #3 para longitudinales ≤ #10; #4 para #11, #14 y paquetes."""
    return 4 if max(lb.main.number, lb.corner.number) >= 11 else 3


@dataclass(frozen=True)
class AshCoef:
    """Ash,req = k_per_s · s  (mm²), para el núcleo bc medido en la dirección `axis`."""

    axis: str
    bc_mm: float
    k_per_s: float
    equation: str
    clause: str


def ash_coefs(geom: ColumnGeometry, mat: Materials, dissipation: Level, clear_cover_mm: float) -> tuple[AshCoef, ...]:
    R = rules(dissipation)
    if R.ash is None or geom.shape == Shape.CIRC:
        return ()
    (c1, c2), clause = R.ash, R.ash_clause
    bcx, bcy = geom.dim_x - 2 * clear_cover_mm, geom.dim_y - 2 * clear_cover_mm
    Ag, Ach = geom.Ag_mm2, bcx * bcy
    fc, fyt = mat.fc_MPa, mat.fyt
    out = []
    for axis, bc in (("x", bcx), ("y", bcy)):
        k1 = c1 * bc * fc / fyt * (Ag / Ach - 1.0)
        k2 = c2 * bc * fc / fyt
        out.append(AshCoef(axis, bc, max(k1, k2),
                           f"Ash/s = max({c1}·bc·f'c/fyt·(Ag/Ach − 1), {c2}·bc·f'c/fyt) = max({k1:.3f}, {k2:.3f}) mm²/mm; "
                           f"bc = {bc:.0f} mm, Ag/Ach = {Ag:.0f}/{Ach:.0f}", clause))
    return tuple(out)


def rho_s_required(geom: ColumnGeometry, mat: Materials, dissipation: Level,
                   ttype: TransverseType, clear_cover_mm: float) -> Calc | None:
    if geom.shape != Shape.CIRC:
        return None
    Dc = geom.D_mm - 2 * clear_cover_mm
    Ag, Ach = geom.Ag_mm2, math.pi * Dc**2 / 4.0
    fc, fyt = mat.fc_MPa, mat.fyt
    r_a = 0.45 * (Ag / Ach - 1.0) * fc / fyt  # C.10-5
    spiral = ttype == TransverseType.SPIRAL
    R = rules(dissipation)
    use_a = spiral or R.c10_5_for_hoops
    parts: list[tuple[float, str]] = []
    if use_a:
        parts.append((r_a, f"0.45(Ag/Ach − 1)f'c/fyt = {r_a:.5f}"))
    if R.rho_s_hoop_coef is not None:
        r_b = R.rho_s_hoop_coef * fc / fyt
        parts.append((r_b, f"{R.rho_s_hoop_coef}f'c/fyt = {r_b:.5f}"))
    if not parts:
        return None
    v = max(p[0] for p in parts)
    return Calc(v, "-", R.rho_s_clause, "ρs = max(" + ", ".join(p[1] for p in parts) + ")")


def rho_s_provided(geom: ColumnGeometry, tie: Bar, s_mm: float, clear_cover_mm: float) -> float:
    Dc = geom.D_mm - 2 * clear_cover_mm
    return 4.0 * tie.area_mm2 / (Dc * s_mm)


@dataclass(frozen=True)
class ConfinementOutcome:
    checks: tuple[Check, ...]
    trace: tuple[TraceStep, ...]
    lo_req_mm: float
    lo_prov_mm: float


def confinement_checks(geom: ColumnGeometry, mat: Materials, lb: LongitudinalBars, tb: TransverseBars,
                       ttype: TransverseType, dissipation: Level, clear_cover_mm: float,
                       cover_c_mm: float) -> ConfinementOutcome:
    tie = tb.tie
    checks: list[Check] = []
    trace: list[TraceStep] = []
    db_min = lb.db_min_mm

    # calibre mínimo del estribo
    nmin = tie_bar_min(lb)
    checks.append(min_check("col.ties.size", "C.7.10.5.1", "Calibre mínimo del refuerzo transversal",
                            tie.number, nmin, unit="#", equation=f"estribo #{tie.number} ≥ #{nmin}"))

    # gancho de los estribos
    R = rules(dissipation)
    if tb.hook is not None:
        h = standard_hook(tie, tb.hook)
        checks.append(min_check(
            "col.ties.hook", R.hook_clause, "Gancho del refuerzo transversal",
            1.0 if hook_satisfies(tb.hook, R.hook_required) else 0.0, 1.0,
            equation=f"provisto {tb.hook.value} (extensión {h.extension_mm:.0f} mm); requerido ≥ {R.hook_required.value}"))

    # soporte lateral y hx (rectangular)
    hx = hx_of(geom, lb, tb, cover_c_mm)
    if geom.shape == Shape.RECT:
        R = rules(dissipation)
        hx_max = R.hx_max_mm
        for face, legs, lname in zip(faces(geom, lb, cover_c_mm), (tb.legs_y, tb.legs_x), ("legs_y", "legs_x"),
                                     strict=True):
            req = legs_required(face, db_min, hx_max)
            checks.append(min_check(
                f"col.ties.support_{face.name}", "C.7.10.5.3" + (f", {R.hx_clause}" if math.isfinite(hx_max) else ""),
                f"Ramas que soportan las {face.n} barras de la cara paralela a {face.name}",
                legs, req, unit="ramas",
                equation=f"{lname} = {legs}; requeridas = {req} (paso {face.pitch_mm:.0f} mm, db = {db_min:.1f} mm)"))
        if math.isfinite(hx_max):
            checks.append(ratio_check("col.conf.hx", R.hx_clause, f"hx ≤ {hx_max:.0f} mm", hx / hx_max, 1.0,
                                      equation=f"hx = {hx:.0f} mm ≤ {hx_max:.0f} mm"))

    # lo
    lo = lo_required(geom, dissipation)
    lo_req = lo.value if lo else 0.0
    lo_prov = tb.lo_mm if tb.lo_mm is not None else lo_req
    if lo is not None:
        checks.append(min_check("col.conf.lo", lo.clause, "Longitud confinada lo en cada extremo", lo_prov, lo.value,
                                unit="mm", equation=f"{lo.equation} = {lo.value:.0f} mm; provista {lo_prov:.0f} mm"))
        trace.append(TraceStep("Longitud de confinamiento", lo.clause, lo.equation, f"lo = {lo.value:.0f} mm"))

    # so (dentro de lo) y separación fuera de lo
    so = so_max(geom, dissipation, db_min, tie, hx, cover_c_mm)
    checks.append(ratio_check("col.conf.s_lo", so.clause, "Separación del refuerzo transversal en lo",
                              tb.s_lo_mm / so.value, 1.0,
                              equation=f"s = {tb.s_lo_mm:.0f} mm ≤ {so.equation} = {so.value:.0f} mm"))
    sm = s_mid_max(geom, dissipation, db_min, tie, tb.s_lo_mm, cover_c_mm)
    checks.append(ratio_check("col.conf.s_mid", sm.clause, "Separación del refuerzo transversal fuera de lo",
                              tb.s_mid_mm / sm.value, 1.0,
                              equation=f"s = {tb.s_mid_mm:.0f} mm ≤ {sm.equation} = {sm.value:.0f} mm"))
    trace.append(TraceStep("Separación máxima en lo", so.clause, so.equation, f"so = {so.value:.0f} mm"))

    # Ash (rectangular)
    for co in ash_coefs(geom, mat, dissipation, clear_cover_mm):
        legs = tb.legs_y if co.axis == "x" else tb.legs_x  # ramas perpendiculares a bc
        prov = legs * tie.area_mm2
        req = co.k_per_s * tb.s_lo_mm
        checks.append(min_check(
            f"col.conf.ash_{co.axis}", co.clause, f"Ash para bc medido en {co.axis}", prov, req, unit="mm²",
            equation=f"{co.equation}; s = {tb.s_lo_mm:.0f} ⇒ Ash,req = {req:.1f} mm²; "
                     f"provisto {legs}·{tie.area_mm2:.0f} = {prov:.0f} mm²"))

    # Espiral / aro circular
    rs = rho_s_required(geom, mat, dissipation, ttype, clear_cover_mm)
    if rs is not None:
        prov = rho_s_provided(geom, tie, tb.s_lo_mm, clear_cover_mm)
        checks.append(min_check("col.conf.spiral", rs.clause, "Cuantía volumétrica de espiral/aro ρs", prov, rs.value,
                                equation=f"{rs.equation} = {rs.value:.5f}; ρs = 4Asp/(Dc·s) = {prov:.5f}"))
    if ttype == TransverseType.SPIRAL:
        for zone, s in (("lo", tb.s_lo_mm), ("mid", tb.s_mid_mm)):
            clear = s - tie.db_mm
            ok = 25.0 <= clear <= 75.0
            checks.append(ratio_check(
                f"col.conf.spiral_pitch_{zone}", "C.7.10.4.3", "Paso libre de espiral entre 25 y 75 mm",
                (clear / 75.0) if clear >= 25.0 else math.inf, 1.0,
                equation=f"paso libre = {s:.0f} − {tie.db_mm:.1f} = {clear:.1f} mm ({'ok' if ok else 'fuera de 25–75'})"))
    return ConfinementOutcome(tuple(checks), tuple(trace), lo_req, lo_prov)
