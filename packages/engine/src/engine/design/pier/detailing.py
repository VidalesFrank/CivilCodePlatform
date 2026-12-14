"""Detallado de pilas/pilotes vaciados en sitio: refuerzo longitudinal, transversal y longitudes.

Las reglas por nivel salen de levels.py (Tabla C.15.11-1, C.21.12.4 en DES, Nota de la Tabla
para rótula en la cabeza). `hinge` = rótula prevista (None ⇒ valor por defecto del nivel).

Longitudinal: ρmin del nivel (Tabla C.15.11-1) ≤ ρ ≤ 0.08 (C.10.9.1); N ≥ 4 (Tabla) y ≥ 6 si
espiral (C.10.9.2, condición para el φ y la meseta 0.85·P₀ de elementos zunchados); separación
libre ≥ max(1.5db, 40 mm, 4/3·agregado) (C.7.6.3); f'c ≥ 17.5 MPa (Tabla).

Transversal:
  zona superior = max(zona de la Tabla, C.21.12.4.4(a)(b) si el nivel la exige, zona de rótula)
    ≤ L, con s ≤ separación de la Tabla (75 mm DES/DMO, 100 mm DMI) y, con rótula, ≤ so del
    C.21 del nivel y ρs ≥ coef·f'c/fyt (+ C.10-5);
  resto de la zona armada: s ≤ 16 db (Tabla);
  espiral en toda la pila: ρs ≥ 0.45(Ag/Ach − 1)f'c/fyt (C.10.9.3) y paso libre 25–75 mm
    (C.7.10.4.3); calibre ≥ 10 mm (C.7.10.4.2);
  calibre de estribos según D (Tabla); gancho del nivel (levels.required_hook).
  ρs = Asp·π·Dc/(s·Ach), Dc = D − 2·rec (al exterior del refuerzo transversal).

Longitud del refuerzo longitudinal: sin tracción ⇒ max(Tabla: frac·L y mínimo absoluto, zona
superior, z(M=0) + ld, estación más profunda con momento + ld, longitud del estudio
geotécnico) ≤ L; con tracción ⇒ toda la pila (C.15.11.3(c); DES además C.21.12.4.2) salvo que
el estudio geotécnico defina una menor. Traslapo clase B (C.12.15.1) si la longitud supera la
barra comercial (company "stock_bar_length_m", 12 m).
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
from .levels import TABLE, hinge_rules, hook_satisfies, required_hook, rules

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


def min_bars(level: Dissipation, kind: TransverseKind) -> tuple[int, str]:
    R = rules(level)
    if kind == TransverseKind.SPIRAL and R.min_bars < 6:
        return 6, f"{R.min_bars_clause}, C.10.9.2 (espiral: 6 barras)"
    return R.min_bars, R.min_bars_clause


def fc_check(mat: Materials, level: Dissipation, prefix: str = "pier") -> Check:
    R = rules(level)
    return min_check(f"{prefix}.fc_min", TABLE, f"Resistencia mínima del concreto ({level})",
                     mat.fc_MPa, R.fc_min_MPa, unit="MPa",
                     equation=f"f'c = {mat.fc_MPa:.1f} MPa ≥ {R.fc_min_MPa:.1f} MPa")


def longitudinal_checks(geom: PierGeometry, reinf: PierReinforcement, level: Dissipation, cover_mm: float,
                        aggregate_mm: float, company: dict, prefix: str = "pier",
                        kind: TransverseKind = TransverseKind.SPIRAL) -> list[Check]:
    R = rules(level)
    Ag = geom.Ag_mm2
    rho = reinf.Ast_mm2 / Ag
    rmin = rho_min(level, company)
    nmin, nclause = min_bars(level, kind)
    out = [
        min_check(f"{prefix}.long.rho_min", R.rho_min_clause, f"Cuantía longitudinal mínima ({level})", rho, rmin,
                  equation=f"ρ = {reinf.Ast_mm2:.0f}/{Ag:.0f} = {rho:.4f} ≥ {rmin:.4f}"),
        ratio_check(f"{prefix}.long.rho_max", "C.10.9.1", "Cuantía longitudinal máxima", rho / RHO_MAX, 1.0,
                    equation=f"ρ = {rho:.4f} ≤ 0.08"),
        min_check(f"{prefix}.long.min_bars", nclause, f"Número mínimo de barras longitudinales ({TransverseKind(kind).value})",
                  reinf.n_bars, nmin, unit="barras", equation=f"N = {reinf.n_bars} ≥ {nmin}"),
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


def conf_zone_required_m(geom: PierGeometry, level: Dissipation, hinge: bool | None = None,
                         light_exempt: bool = False) -> Calc:
    """Zona superior: max(Tabla C.15.11-1, C.21.12.4.4(a)(b) si el nivel la exige, zona de rótula) ≤ L."""
    R = rules(level, light_exempt)
    H = hinge_rules(level, hinge, light_exempt)
    terms: list[tuple[float, str, str]] = [(R.top_len_m, f"Tabla {R.top_len_m:.2f}", R.top_clause)]
    if R.seismic_zone_k_D is not None and R.seismic_zone_abs_m is not None:
        v = max(R.seismic_zone_k_D * geom.D_m, R.seismic_zone_abs_m) + geom.unsupported_length_m
        terms.append((v, f"max({R.seismic_zone_k_D:.0f}·D = {R.seismic_zone_k_D * geom.D_m:.2f}, "
                         f"{R.seismic_zone_abs_m:.1f}) + sin soporte {geom.unsupported_length_m:.2f}",
                      R.seismic_zone_clause))
    if H is not None:
        v = max(H.zone_k_D * geom.D_m, H.zone_abs_m) + geom.unsupported_length_m
        terms.append((v, f"rótula max({H.zone_k_D:.0f}·D, {H.zone_abs_m:.1f}) + sin soporte "
                         f"{geom.unsupported_length_m:.2f} = {v:.2f}", H.zone_clause))
    v = min(max(t[0] for t in terms), geom.length_m)
    clause = ", ".join(dict.fromkeys(t[2] for t in terms))
    return Calc(v, "m", clause, "max(" + "; ".join(t[1] for t in terms) + f") ≤ L = {geom.length_m:.2f}")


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
                   in_zone: bool, hinge: bool | None = None, light_exempt: bool = False) -> Calc | None:
    _, Ach = core_areas(geom, cover_mm)
    Ag = geom.Ag_mm2
    fc, fyt = mat.fc_MPa, mat.fyt
    r_a = 0.45 * (Ag / Ach - 1.0) * fc / fyt  # C.10-5
    spiral = kind == TransverseKind.SPIRAL
    H = hinge_rules(level, hinge, light_exempt) if in_zone else None
    parts: list[tuple[float, str]] = []
    clause = "C.10.9.3"
    if spiral or (H is not None and H.c10_5_for_hoops):
        parts.append((r_a, f"0.45(Ag/Ach − 1)f'c/fyt = 0.45·({Ag:.0f}/{Ach:.0f} − 1)·{fc:.0f}/{fyt:.0f} = {r_a:.5f}"))
    if H is not None:
        r_b = H.rho_s_coef * fc / fyt
        parts.append((r_b, f"{H.rho_s_coef}·f'c/fyt = {r_b:.5f}"))
        clause = H.rho_s_clause
    if not parts:
        return None
    return Calc(max(p[0] for p in parts), "-", clause, "ρs ≥ max(" + "; ".join(p[1] for p in parts) + ")")


def hx_mm(geom: PierGeometry, n: int, b: Bar, tie: Bar, cover_mm: float) -> float:
    return bar_chord_mm(geom, n, b, tie, cover_mm)


def pitch_max_zone(geom: PierGeometry, level: Dissipation, b: Bar, tie: Bar, n: int, cover_mm: float,
                   hinge: bool | None = None, light_exempt: bool = False) -> Calc:
    """Separación máxima en la zona superior: la de la Tabla y, con rótula, so del C.21 del nivel."""
    R = rules(level, light_exempt)
    H = hinge_rules(level, hinge, light_exempt)
    D = geom.D_mm
    terms = [(R.top_s_max_mm, f"Tabla {R.top_s_max_mm:.0f}")]
    clause = R.top_clause
    if H is not None and H.pitch_rule == "des":
        hx = hx_mm(geom, n, b, tie, cover_mm)
        so_hx = min(max(100.0 + (350.0 - hx) / 3.0, 100.0), 150.0)
        terms.append((min(D / 4.0, 6.0 * b.db_mm, so_hx),
                      f"so = min(D/4 = {D / 4:.0f}, 6db = {6 * b.db_mm:.0f}, 100 + (350 − hx = {hx:.0f})/3 → "
                      f"{so_hx:.0f})"))
        clause += f", {H.pitch_clause}"
    elif H is not None and H.pitch_rule == "dmo":
        terms.append((min(8.0 * b.db_mm, 16.0 * tie.db_mm, D / 3.0, 150.0),
                      f"so = min(8db = {8 * b.db_mm:.0f}, 16dbe = {16 * tie.db_mm:.0f}, D/3 = {D / 3:.0f}, 150)"))
        clause += f", {H.pitch_clause}"
    return Calc(min(t[0] for t in terms), "mm", clause, "min(" + "; ".join(t[1] for t in terms) + ")")


def pitch_max_general(geom: PierGeometry, level: Dissipation, kind: TransverseKind, b: Bar, tie: Bar) -> Calc:
    """Resto de la zona armada: 16 db (Tabla C.15.11-1); espiral además paso libre ≤ 75 mm (C.7.10.4.3)."""
    R = rules(level)
    v16 = R.rest_s_db * b.db_mm
    if kind == TransverseKind.SPIRAL:
        v = min(v16, 75.0 + tie.db_mm)
        return Calc(v, "mm", f"{R.rest_clause}, C.7.10.4.3",
                    f"s = min({R.rest_s_db:.0f}db = {v16:.0f}, paso libre 75 + {tie.db_mm:.1f})")
    return Calc(v16, "mm", R.rest_clause, f"s = {R.rest_s_db:.0f}db = {R.rest_s_db:.0f}·{b.db_mm:.1f}")


def tie_bar_min(geom: PierGeometry, level: Dissipation, kind: TransverseKind) -> tuple[int, str]:
    """Calibre mínimo: Tabla C.15.11-1 según D; espiral vaciada en obra ≥ 10 mm (C.7.10.4.2 ⇒ Nº3)."""
    R = rules(level)
    n = R.tie_min_small if geom.D_mm <= R.tie_D_limit_mm + 1e-9 else R.tie_min_large
    clause = R.tie_clause
    if kind == TransverseKind.SPIRAL and n < 3:
        return 3, f"{clause}, C.7.10.4.2"
    return n, clause


@dataclass(frozen=True)
class ConfinementOutcome:
    checks: tuple[Check, ...]
    trace: tuple[TraceStep, ...]
    conf_len_m: float  # zona superior provista


def confinement_checks(geom: PierGeometry, mat: Materials, reinf: PierReinforcement, kind: TransverseKind,
                       level: Dissipation, cover_mm: float, prefix: str = "pier",
                       hinge: bool | None = None, light_exempt: bool = False) -> ConfinementOutcome:
    b, tie, n = reinf.main, reinf.tie, reinf.n_bars
    out: list[Check] = []
    trace: list[TraceStep] = []
    nmin, nclause = tie_bar_min(geom, level, kind)
    out.append(min_check(f"{prefix}.conf.bar_size", nclause, f"Calibre mínimo del refuerzo transversal ({level})",
                         tie.number, nmin, unit="#", equation=f"{tie.label} ≥ #{nmin} (D = {geom.D_mm:.0f} mm)"))
    if kind == TransverseKind.HOOPS and reinf.hook is not None:
        need, hclause = required_hook(level, hinge, light_exempt)
        h = standard_hook(tie, reinf.hook)
        out.append(min_check(f"{prefix}.conf.hook", hclause, f"Gancho de los aros ({level})",
                             1.0 if hook_satisfies(reinf.hook, need) else 0.0, 1.0,
                             equation=f"provisto {reinf.hook.value} (ext. {h.extension_mm:.0f} mm); "
                                      f"requerido ≥ {need.value}"))

    zone = conf_zone_required_m(geom, level, hinge, light_exempt)
    conf_prov = reinf.conf_length_m if reinf.conf_length_m is not None else zone.value
    out.append(min_check(f"{prefix}.conf.zone_length", zone.clause,
                         f"Longitud de la zona superior confinada ({level})", conf_prov, zone.value, unit="m",
                         equation=f"{zone.equation} = {zone.value:.2f} m; provista {conf_prov:.2f} m"))
    trace.append(TraceStep("Zona superior confinada", zone.clause, zone.equation, f"{zone.value:.2f} m"))
    rs = rho_s_required(geom, mat, level, kind, cover_mm, in_zone=True, hinge=hinge, light_exempt=light_exempt)
    if rs is not None:
        prov = rho_s_provided(geom, tie, reinf.pitch_conf_mm, cover_mm)
        out.append(min_check(f"{prefix}.conf.rho_s_zone", rs.clause, f"ρs en la zona superior ({level})", prov,
                             rs.value, equation=f"{rs.equation}; provisto Asp·π·Dc/(s·Ach) = {prov:.5f} "
                                                f"(s = {reinf.pitch_conf_mm:.0f} mm)"))
    pz = pitch_max_zone(geom, level, b, tie, n, cover_mm, hinge, light_exempt)
    out.append(ratio_check(f"{prefix}.conf.pitch_zone", pz.clause, f"Separación en la zona superior ({level})",
                           reinf.pitch_conf_mm / pz.value, 1.0,
                           equation=f"s = {reinf.pitch_conf_mm:.0f} ≤ {pz.equation} = {pz.value:.0f} mm"))
    # resto de la zona armada
    rs = rho_s_required(geom, mat, level, kind, cover_mm, in_zone=False, hinge=hinge, light_exempt=light_exempt)
    if rs is not None:
        prov = rho_s_provided(geom, tie, reinf.pitch_mm, cover_mm)
        out.append(min_check(f"{prefix}.conf.rho_s", rs.clause, "ρs de la espiral (fuera de la zona superior)", prov,
                             rs.value, equation=f"{rs.equation}; provisto = {prov:.5f} (s = {reinf.pitch_mm:.0f} mm)"))
    pg = pitch_max_general(geom, level, kind, b, tie)
    out.append(ratio_check(f"{prefix}.conf.pitch", pg.clause, "Separación del refuerzo transversal (resto de la zona "
                           "armada)", reinf.pitch_mm / pg.value, 1.0,
                           equation=f"s = {reinf.pitch_mm:.0f} ≤ {pg.equation} = {pg.value:.0f} mm"))
    if kind == TransverseKind.SPIRAL:
        for tag, s in (("zone", reinf.pitch_conf_mm), ("rest", reinf.pitch_mm)):
            clear = s - tie.db_mm
            out.append(min_check(f"{prefix}.conf.spiral_clear_min_{tag}", "C.7.10.4.3",
                                 "Paso libre de la espiral ≥ 25 mm", clear, 25.0, unit="mm",
                                 equation=f"{s:.0f} − {tie.db_mm:.1f} = {clear:.1f} mm ≥ 25 mm"))
            if tag == "zone":
                out.append(ratio_check(f"{prefix}.conf.spiral_clear_max_zone", "C.7.10.4.3",
                                       "Paso libre de la espiral ≤ 75 mm (zona superior)", clear / 75.0, 1.0,
                                       equation=f"{clear:.1f} mm ≤ 75 mm"))
    return ConfinementOutcome(tuple(out), tuple(trace), conf_prov)


# --------------------------------------------------------------------------- longitudes


def long_length_required(geom: PierGeometry, mat: Materials, b: Bar, level: Dissipation, has_tension: bool,
                         conf_len_m: float, moment_depth_m: float = 0.0) -> Calc:
    """Longitud mínima del refuerzo longitudinal desde la cabeza.

    moment_depth_m: estación más profunda con momento mayorado (las demandas con station_m).
    """
    R = rules(level)
    L = geom.length_m
    geo = geom.geotech_long_length_m
    if has_tension:
        if geo is None:
            return Calc(L, "m", R.tension_full_length_clause,
                        f"hay tracción ⇒ refuerzo continuo en toda la longitud L = {L:.2f} m")
    ld = ld_simplified(b, mat).value / 1e3
    t_tab = max(R.reinf_len_frac * L, R.reinf_len_min_m)
    frac = "L/2" if R.reinf_len_frac == 0.5 else "L/3"
    terms = [(t_tab, f"{frac} = {R.reinf_len_frac * L:.2f} ≥ {R.reinf_len_min_m:.0f}")]
    clauses = [R.reinf_len_clause]
    if conf_len_m > 0:
        terms.append((conf_len_m, f"zona superior {conf_len_m:.2f}"))
    if geom.fixity_depth_m is not None:
        terms.append((geom.fixity_depth_m + ld, f"z(M=0) + ld = {geom.fixity_depth_m:.2f} + {ld:.2f}"))
        clauses.append("C.12.10.3")
    if moment_depth_m > 0:
        terms.append((moment_depth_m + ld, f"estación con momento + ld = {moment_depth_m:.2f} + {ld:.2f}"))
        clauses.append("C.15.11.4, C.12.10.3")
    if geo is not None:
        terms.append((geo, f"estudio geotécnico {geo:.2f}"))
        clauses.append(R.tension_full_length_clause if has_tension else "Tabla C.15.11-1 (estudio geotécnico)")
    v = min(max(t[0] for t in terms), L)
    return Calc(v, "m", ", ".join(dict.fromkeys(clauses)), "max(" + ", ".join(t[1] for t in terms) + f") ≤ L = {L:.2f}")


def splice_length_mm(b: Bar, mat: Materials) -> Calc:
    return splice_tension(ld_simplified(b, mat), SpliceClass.B)


def length_checks(geom: PierGeometry, mat: Materials, reinf: PierReinforcement, level: Dissipation, has_tension: bool,
                  conf_len_m: float, company: dict, moment_depth_m: float = 0.0
                  ) -> tuple[list[Check], list[TraceStep], float, float | None]:
    req = long_length_required(geom, mat, reinf.main, level, has_tension, conf_len_m, moment_depth_m)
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
