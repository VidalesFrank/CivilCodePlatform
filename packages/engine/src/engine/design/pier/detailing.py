"""Detallado de pilas/pilotes: refuerzo longitudinal, confinamiento por nivel y longitudes.

Longitudinal (R1, R2 de levels.py): ρ ≥ ρmin del nivel, ρ ≤ 0.08 (C.10.9.1), N ≥ 6 barras
(C.10.9.2), separación libre ≥ max(1.5db, 40 mm, 4/3·agregado) (C.7.6.3).

Confinamiento (R3–R6):
  zona superior (DES, DMO) de longitud max(5D, 1.8 m) + tramo sin soporte lateral
  (C.21.12.4.4(a)(b)) con ρs y separación del nivel; fuera de ella (y en toda la pila DMI):
  espiral ⇒ C.10.9.3 (ρs ≥ 0.45(Ag/Ach − 1)f'c/fyt) y paso libre 25–75 mm (C.7.10.4.3);
  aros ⇒ s ≤ min(16db, 48dbe, D) (C.7.10.5.2).
  ρs = Asp·π·Dc/(s·Ach), Dc = D − 2·rec (al exterior de la espiral) — para maciza = 4Asp/(Dc·s).

Longitud del refuerzo longitudinal (R7): con tracción mayorada o de servicio ⇒ toda la pila
(C.21.12.4.2); sin tracción ⇒ max(zona confinada si el nivel la exige, profundidad de momento
nulo + ld) ≤ L; sin profundidad de momento nulo declarada ⇒ toda la pila.
Traslapo clase B (C.12.15.1) si la longitud supera la barra comercial (company
"stock_bar_length_m", 12 m).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from ..common.calc import Calc
from ..common.checks import min_check, ratio_check
from ..common.development import SpliceClass, ld_simplified, splice_tension
from ..common.hooks import standard_hook
from ..common.materials import Materials
from ..common.rebar import Bar
from ..types import Check, Dissipation, TraceStep
from .flexure import cover_to_center_mm
from .inputs import PierGeometry, PierReinforcement, TransverseKind
from .levels import hook_satisfies, rules

RHO_MAX = 0.08  # C.10.9.1
STOCK_BAR_M = 12.0


# --------------------------------------------------------------------------- longitudinal


def bar_chord_mm(geom: PierGeometry, n: int, b: Bar, tie: Bar, cover_mm: float) -> float:
    r = geom.D_mm / 2.0 - cover_to_center_mm(cover_mm, tie, b.db_mm)
    return 2.0 * r * math.sin(math.pi / n)


def min_clear_spacing_mm(b: Bar, aggregate_mm: float) -> float:
    """C.7.6.3: elementos a compresión con espiral o estribos."""
    return max(1.5 * b.db_mm, 40.0, 4.0 / 3.0 * aggregate_mm)


def rho_min(level: Dissipation, company: dict) -> float:
    return float(company.get("pier_rho_min", rules(level).rho_min))


def longitudinal_checks(geom: PierGeometry, reinf: PierReinforcement, level: Dissipation, cover_mm: float,
                        aggregate_mm: float, company: dict, prefix: str = "pier") -> list[Check]:
    R = rules(level)
    Ag = geom.Ag_mm2
    rho = reinf.Ast_mm2 / Ag
    rmin = rho_min(level, company)
    out = [
        min_check(f"{prefix}.long.rho_min", R.rho_min_clause, f"Cuantía longitudinal mínima ({level})", rho, rmin,
                  equation=f"ρ = {reinf.Ast_mm2:.0f}/{Ag:.0f} = {rho:.4f} ≥ {rmin:.4f}"),
        ratio_check(f"{prefix}.long.rho_max", "C.10.9.1", "Cuantía longitudinal máxima", rho / RHO_MAX, 1.0,
                    equation=f"ρ = {rho:.4f} ≤ 0.08"),
        min_check(f"{prefix}.long.min_bars", R.min_bars_clause, "Número mínimo de barras (espiral o aros circulares)",
                  reinf.n_bars, R.min_bars, unit="barras", equation=f"N = {reinf.n_bars} ≥ {R.min_bars}"),
    ]
    chord = bar_chord_mm(geom, reinf.n_bars, reinf.main, reinf.tie, cover_mm)
    smin = min_clear_spacing_mm(reinf.main, aggregate_mm)
    out.append(min_check(
        f"{prefix}.long.clear_spacing", "C.7.6.3", "Separación libre entre barras longitudinales",
        chord - reinf.main.db_mm, smin, unit="mm",
        equation=f"cuerda − db = {chord:.0f} − {reinf.main.db_mm:.1f} = {chord - reinf.main.db_mm:.0f} mm ≥ "
                 f"max(1.5db, 40, 4/3·{aggregate_mm:.0f}) = {smin:.0f} mm"))
    return out


# --------------------------------------------------------------------------- confinamiento


def conf_zone_required_m(geom: PierGeometry, level: Dissipation) -> Calc | None:
    R = rules(level)
    if R.conf_zone_k_D is None or R.conf_zone_abs_m is None:
        return None
    base = max(R.conf_zone_k_D * geom.D_m, R.conf_zone_abs_m)
    v = min(base + geom.unsupported_length_m, geom.length_m)
    return Calc(v, "m", R.conf_zone_clause,
                f"max({R.conf_zone_k_D:.0f}·D = {R.conf_zone_k_D * geom.D_m:.2f}, {R.conf_zone_abs_m:.1f}) + "
                f"tramo sin soporte {geom.unsupported_length_m:.2f} m (≤ L)")


def core_areas(geom: PierGeometry, cover_mm: float) -> tuple[float, float]:
    """(Dc, Ach) — Dc al exterior del refuerzo transversal; Ach descuenta el hueco."""
    Dc = geom.D_mm - 2.0 * cover_mm
    Ach = math.pi * Dc**2 / 4.0
    if geom.hole_D_mm is not None:
        Ach -= math.pi * geom.hole_D_mm**2 / 4.0
    return Dc, Ach


def rho_s_provided(geom: PierGeometry, tie: Bar, s_mm: float, cover_mm: float) -> float:
    Dc, Ach = core_areas(geom, cover_mm)
    return tie.area_mm2 * math.pi * Dc / (s_mm * Ach)


def rho_s_required(geom: PierGeometry, mat: Materials, level: Dissipation, kind: TransverseKind, cover_mm: float,
                   in_zone: bool) -> Calc | None:
    _, Ach = core_areas(geom, cover_mm)
    Ag = geom.Ag_mm2
    fc, fyt = mat.fc_MPa, mat.fyt
    r_a = 0.45 * (Ag / Ach - 1.0) * fc / fyt  # C.10-5
    spiral = kind == TransverseKind.SPIRAL
    parts: list[tuple[float, str]] = []
    clause = "C.10.9.3"
    R = rules(level)
    zone_applies = in_zone and R.rho_s_coef is not None
    if spiral or (zone_applies and R.c10_5_for_hoops):
        parts.append((r_a, f"0.45(Ag/Ach − 1)f'c/fyt = 0.45·({Ag:.0f}/{Ach:.0f} − 1)·{fc:.0f}/{fyt:.0f} = {r_a:.5f}"))
    if zone_applies:
        r_b = R.rho_s_coef * fc / fyt  # type: ignore[operator]
        parts.append((r_b, f"{R.rho_s_coef}·f'c/fyt = {r_b:.5f}"))
        clause = R.rho_s_clause
    if not parts:
        return None
    return Calc(max(p[0] for p in parts), "-", clause, "ρs ≥ max(" + "; ".join(p[1] for p in parts) + ")")


def hx_mm(geom: PierGeometry, n: int, b: Bar, tie: Bar, cover_mm: float) -> float:
    return bar_chord_mm(geom, n, b, tie, cover_mm)


def pitch_max_zone(geom: PierGeometry, level: Dissipation, b: Bar, tie: Bar, n: int, cover_mm: float) -> Calc | None:
    R = rules(level)
    D = geom.D_mm
    if R.pitch_rule == "des":
        hx = hx_mm(geom, n, b, tie, cover_mm)
        so_hx = min(max(100.0 + (350.0 - hx) / 3.0, 100.0), 150.0)
        v = min(D / 4.0, 6.0 * b.db_mm, so_hx)
        return Calc(v, "mm", R.pitch_clause,
                    f"so = min(D/4 = {D / 4:.0f}, 6db = {6 * b.db_mm:.0f}, 100 + (350 − hx = {hx:.0f})/3 → {so_hx:.0f})")
    if R.pitch_rule == "dmo":
        v = min(8.0 * b.db_mm, 16.0 * tie.db_mm, D / 3.0, 150.0)
        return Calc(v, "mm", R.pitch_clause,
                    f"so = min(8db = {8 * b.db_mm:.0f}, 16dbe = {16 * tie.db_mm:.0f}, D/3 = {D / 3:.0f}, 150)")
    return None


def pitch_max_general(geom: PierGeometry, kind: TransverseKind, b: Bar, tie: Bar) -> Calc:
    if kind == TransverseKind.SPIRAL:
        return Calc(75.0 + tie.db_mm, "mm", "C.7.10.4.3", f"paso libre ≤ 75 mm ⇒ s ≤ 75 + {tie.db_mm:.1f}")
    v = min(16.0 * b.db_mm, 48.0 * tie.db_mm, geom.D_mm)
    return Calc(v, "mm", "C.7.10.5.2",
                f"s = min(16db = {16 * b.db_mm:.0f}, 48dbe = {48 * tie.db_mm:.0f}, D = {geom.D_mm:.0f})")


def tie_bar_min(b: Bar) -> int:
    """C.7.10.5.1 (aros: #3 para ≤ #10, #4 para #11+); C.7.10.4.2 (espiral ≥ 9.5 mm ⇒ #3)."""
    return 4 if b.number >= 11 else 3


@dataclass(frozen=True)
class ConfinementOutcome:
    checks: tuple[Check, ...]
    trace: tuple[TraceStep, ...]
    conf_len_m: float  # provista (0 si el nivel no la exige)


def confinement_checks(geom: PierGeometry, mat: Materials, reinf: PierReinforcement, kind: TransverseKind,
                       level: Dissipation, cover_mm: float, prefix: str = "pier") -> ConfinementOutcome:
    R = rules(level)
    b, tie, n = reinf.main, reinf.tie, reinf.n_bars
    out: list[Check] = []
    trace: list[TraceStep] = []
    nmin = tie_bar_min(b)
    out.append(min_check(f"{prefix}.conf.bar_size", "C.7.10.5.1, C.7.10.4.2", "Calibre mínimo del refuerzo transversal",
                         tie.number, nmin, unit="#", equation=f"{tie.label} ≥ #{nmin}"))
    if kind == TransverseKind.HOOPS and reinf.hook is not None:
        h = standard_hook(tie, reinf.hook)
        out.append(min_check(f"{prefix}.conf.hook", R.hook_clause, f"Gancho de los aros ({level})",
                             1.0 if hook_satisfies(reinf.hook, R.hook_required) else 0.0, 1.0,
                             equation=f"provisto {reinf.hook.value} (ext. {h.extension_mm:.0f} mm); "
                                      f"requerido ≥ {R.hook_required.value}"))

    zone = conf_zone_required_m(geom, level)
    conf_prov = 0.0
    if zone is not None:
        conf_prov = reinf.conf_length_m if reinf.conf_length_m is not None else zone.value
        out.append(min_check(f"{prefix}.conf.zone_length", zone.clause,
                             f"Longitud de la zona confinada superior ({level})", conf_prov, zone.value, unit="m",
                             equation=f"{zone.equation} = {zone.value:.2f} m; provista {conf_prov:.2f} m"))
        trace.append(TraceStep("Zona confinada superior", zone.clause, zone.equation, f"{zone.value:.2f} m"))
        rs = rho_s_required(geom, mat, level, kind, cover_mm, in_zone=True)
        if rs is not None:
            prov = rho_s_provided(geom, tie, reinf.pitch_conf_mm, cover_mm)
            out.append(min_check(f"{prefix}.conf.rho_s_zone", rs.clause, f"ρs en la zona confinada ({level})", prov,
                                 rs.value, equation=f"{rs.equation}; provisto Asp·π·Dc/(s·Ach) = {prov:.5f} "
                                                    f"(s = {reinf.pitch_conf_mm:.0f} mm)"))
        pz = pitch_max_zone(geom, level, b, tie, n, cover_mm)
        if pz is not None:
            out.append(ratio_check(f"{prefix}.conf.pitch_zone", pz.clause, f"Separación en la zona confinada ({level})",
                                   reinf.pitch_conf_mm / pz.value, 1.0,
                                   equation=f"s = {reinf.pitch_conf_mm:.0f} ≤ {pz.equation} = {pz.value:.0f} mm"))
    # fuera de la zona (toda la pila si el nivel no tiene zona)
    rs = rho_s_required(geom, mat, level, kind, cover_mm, in_zone=False)
    if rs is not None:
        prov = rho_s_provided(geom, tie, reinf.pitch_mm, cover_mm)
        out.append(min_check(f"{prefix}.conf.rho_s", rs.clause, "ρs de la espiral (fuera de la zona confinada)", prov,
                             rs.value, equation=f"{rs.equation}; provisto = {prov:.5f} (s = {reinf.pitch_mm:.0f} mm)"))
    pg = pitch_max_general(geom, kind, b, tie)
    out.append(ratio_check(f"{prefix}.conf.pitch", pg.clause, "Separación del refuerzo transversal (fuera de la zona)",
                           reinf.pitch_mm / pg.value, 1.0,
                           equation=f"s = {reinf.pitch_mm:.0f} ≤ {pg.equation} = {pg.value:.0f} mm"))
    if kind == TransverseKind.SPIRAL:
        pitches = [("zone", reinf.pitch_conf_mm)] if zone is not None else []
        pitches.append(("rest", reinf.pitch_mm))
        for tag, s in pitches:
            clear = s - tie.db_mm
            out.append(min_check(f"{prefix}.conf.spiral_clear_min_{tag}", "C.7.10.4.3",
                                 "Paso libre de la espiral ≥ 25 mm", clear, 25.0, unit="mm",
                                 equation=f"{s:.0f} − {tie.db_mm:.1f} = {clear:.1f} mm ≥ 25 mm"))
            if tag == "zone":
                out.append(ratio_check(f"{prefix}.conf.spiral_clear_max_zone", "C.7.10.4.3",
                                       "Paso libre de la espiral ≤ 75 mm (zona confinada)", clear / 75.0, 1.0,
                                       equation=f"{clear:.1f} mm ≤ 75 mm"))
    return ConfinementOutcome(tuple(out), tuple(trace), conf_prov)


# --------------------------------------------------------------------------- longitudes


def long_length_required(geom: PierGeometry, mat: Materials, b: Bar, level: Dissipation, has_tension: bool,
                         conf_len_m: float) -> Calc:
    R = rules(level)
    L = geom.length_m
    if has_tension:
        return Calc(L, "m", R.tension_full_length_clause,
                    f"hay tracción ⇒ refuerzo continuo en toda la longitud L = {L:.2f} m")
    if geom.fixity_depth_m is None:
        return Calc(L, "m", "C.12.10.3 (criterio CivilCode)",
                    f"sin profundidad de momento nulo declarada ⇒ toda la longitud L = {L:.2f} m")
    ld = ld_simplified(b, mat).value / 1e3
    terms = [(geom.fixity_depth_m + ld, f"z(M=0) + ld = {geom.fixity_depth_m:.2f} + {ld:.2f}")]
    clause = "C.12.10.3"
    if R.conf_zone_reinforced and conf_len_m > 0:
        terms.append((conf_len_m, f"zona confinada {conf_len_m:.2f}"))
        clause += f", {R.conf_zone_clause}"
    v = min(max(t[0] for t in terms), L)
    return Calc(v, "m", clause, "max(" + ", ".join(t[1] for t in terms) + f") ≤ L = {L:.2f}")


def splice_length_mm(b: Bar, mat: Materials) -> Calc:
    return splice_tension(ld_simplified(b, mat), SpliceClass.B)


def length_checks(geom: PierGeometry, mat: Materials, reinf: PierReinforcement, level: Dissipation, has_tension: bool,
                  conf_len_m: float, company: dict) -> tuple[list[Check], list[TraceStep], float, float | None]:
    req = long_length_required(geom, mat, reinf.main, level, has_tension, conf_len_m)
    prov = reinf.long_length_m if reinf.long_length_m is not None else geom.length_m
    checks = [min_check("pier.long.length", req.clause, "Longitud del refuerzo longitudinal desde la cabeza", prov,
                        req.value, unit="m", equation=f"{req.equation} = {req.value:.2f} m; provista {prov:.2f} m")]
    trace = [TraceStep("Longitud del refuerzo longitudinal", req.clause, req.equation, f"{req.value:.2f} m")]
    stock = float(company.get("stock_bar_length_m", STOCK_BAR_M))
    splice = None
    if prov > stock:
        sp = splice_length_mm(reinf.main, mat)
        splice = sp.value
        trace.append(TraceStep("Traslapo del refuerzo longitudinal", sp.clause, sp.equation, f"{sp.value:.0f} mm"))
    return checks, trace, prov, splice
