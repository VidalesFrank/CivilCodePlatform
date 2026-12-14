"""`check()` y `design()` de pilas preexcavadas NSR-10 (una pila por llamada).

check(): verificaciones geotécnicas con cargas de SERVICIO y estructurales con cargas
MAYORADAS (separadas: ARCO las mezclaba en Pilotes), más detallado por nivel de disipación.

design() — D, L y campana son datos (geotecnia/arquitectura):
1. Enumera armados longitudinales (calibre ∈ permitidos #5–#11, N ≥ 4 de la Tabla C.15.11-1 y
   ≥ 6 con espiral, C.10.9.2) con ρmin(nivel, Tabla C.15.11-1) ≤ ρ ≤
   company["pier_rho_max_design"] (0.04 por defecto, ≤ 0.08 de C.10.9.1) y separación libre
   C.7.6.3; ordena por (Ast, N).
2. Primer armado que cumple P-M con momento resultante en TODAS las combinaciones mayoradas,
   por los dos métodos (corte horizontal y radial): filtro φPn,max, contorno grueso, contorno
   completo.
3. Refuerzo transversal: menor calibre (≥ Tabla C.15.11-1 según D) con el que la separación en
   la zona superior (Tabla; con rótula so y ρs del C.21 del nivel; cortante con Vu resultante y
   Nu con signo, Av,min, s,max de C.11.4.5, paso libre de espiral) y en el resto de la zona
   armada (16 db, C.10.9.3 si espiral, cortante) queda ≥ s,min (espiral: 25 mm libres; aros:
   company["s_min_mm"] = 75). Redondea hacia abajo a company["s_step_mm"] (10 mm espiral,
   25 mm aros).
4. Longitudes: zona superior y refuerzo longitudinal requeridos, redondeados a 0.1 m (≤ L);
   traslapo clase B si exceden la barra comercial.
5. Ejecuta check(). Si la geotecnia no cumple, advierte el diámetro de campana necesario.
"""

from __future__ import annotations

import math
from dataclasses import replace

from ..common.rebar import Bar, bar, bars
from ..common.shear import av_min, s_max_shear, s_required, vc_with_axial, vs_max
from ..types import Check, Demand, DemandSet, DesignOptions, DesignResult, ElementType, TraceStep
from . import axial as axial_mod
from .detailing import (
    RHO_MAX,
    bar_chord_mm,
    confinement_checks,
    conf_zone_required_m,
    core_areas,
    fc_check,
    length_checks,
    long_length_required,
    longitudinal_checks,
    min_bars,
    min_clear_spacing_mm,
    pitch_max_general,
    pitch_max_zone,
    rho_min,
    rho_s_required,
    tie_bar_min,
)
from .flexure import CircularEvaluator, PMPoint, build_section, governing, pm_checks
from .geotech import bell_diameter_required_m, geotech_checks, self_weight_kN
from .inputs import PierInput, PierReinforcement, TransverseKind
from .levels import required_hook, rules
from .shear import shear_checks, shear_section, vu_of

MODULE_VERSION = "0.1.0"
DEFAULT_LONG_BARS = ("#5", "#6", "#7", "#8", "#9", "#10", "#11")
TIE_BARS = ("#2", "#3", "#4", "#5")


# =============================================================================== demandas


def split_demands(inp: PierInput, demands: DemandSet) -> tuple[list[Demand], list[Demand]]:
    """(servicio, mayoradas). Error si falta una familia necesaria o hay combos sin clasificar."""
    if not demands.demands:
        raise ValueError("El DemandSet de la pila está vacío")
    svc, fac = set(inp.service_combos), set(inp.factored_combos)
    unknown = [c for c in demands.combos if c not in svc and c not in fac]
    if unknown:
        raise ValueError(f"Combinaciones sin clasificar como servicio o mayoradas: {unknown}")
    service = [d for d in demands.demands if d.combo in svc]
    factored = [d for d in demands.demands if d.combo in fac]
    if not factored:
        raise ValueError("Faltan demandas MAYORADAS: no se puede verificar la resistencia de la pila")
    if inp.geotech is not None and not service:
        raise ValueError("Faltan demandas de SERVICIO para la verificación geotécnica (Título H)")
    return service, factored


def pm_points(factored: list[Demand]) -> list[PMPoint]:
    return [PMPoint(d.combo, d.station_m, d.P, d.M3, d.M2) for d in factored]


def moment_depth_m(factored: list[Demand]) -> float:
    """Estación más profunda con momento mayorado (la longitud armada debe cubrirla + ld)."""
    return max((d.station_m for d in factored if math.hypot(d.M2, d.M3) > 1e-9), default=0.0)


def _has_tension(inp: PierInput, service: list[Demand], factored: list[Demand]) -> bool:
    W = self_weight_kN(inp.geometry, inp.geotech) if inp.geotech is not None else 0.0
    return any(d.P < 0 for d in factored) or any(d.P + W < 0 for d in service)


# =============================================================================== check


def evaluate(inp: PierInput, reinf: PierReinforcement, demands: DemandSet, opts: DesignOptions, *,
             extra_trace: tuple[TraceStep, ...] = (), extra_warnings: tuple[str, ...] = ()) -> DesignResult:
    service, factored = split_demands(inp, demands)
    geom, mat = inp.geometry, inp.materials
    level, umbral, company = opts.dissipation, opts.umbral_cd, opts.company
    kind = inp.transverse_kind
    cover = inp.cover_mm
    hinge = inp.head_plastic_hinge
    exempt = inp.light_building_exemption  # C.21.12.4.6
    warnings: list[str] = list(extra_warnings)
    if hinge and rules(level).hinge is None:
        warnings.append(f"{level}: la Nota de la Tabla C.15.11-1 (rótula en la cabeza) no aplica a este nivel; "
                        "head_plastic_hinge se ignora")
    if exempt and rules(level).seismic_zone_k_D is None:
        warnings.append(f"{level}: la exención de C.21.12.4.6 solo afecta a DES (C.21.12 rige solo DES); "
                        "no cambia nada en este nivel")
    trace: list[TraceStep] = list(extra_trace)
    if exempt and rules(level).seismic_zone_k_D is not None:
        trace.append(TraceStep(
            "Exención C.21.12.4.6", "C.21.12.4.6",
            "Edificación de uno o dos pisos con muros de carga de aporticamiento ligero (declarado por el ingeniero)",
            "Sin refuerzo transversal de C.21.12.4.4/C.21.12.4.5; rige la Tabla C.15.11-1"))
    checks: list[Check] = []

    Ag = geom.Ag_mm2
    trace.append(TraceStep(
        "Sección", "C.7.7.1, C.10.2",
        f"D = {geom.D_mm:.0f} mm{'' if geom.hole_D_mm is None else f', hueca (Di = {geom.hole_D_mm:.0f} mm)'}; "
        f"L = {geom.length_m:.2f} m; {reinf.describe()} ({kind.value}); rec. libre {cover:.0f} mm",
        f"Ag = {Ag:.0f} mm²; ρ = {reinf.Ast_mm2 / Ag:.4f}"))

    # --- geotecnia (servicio)
    if inp.geotech is not None:
        g_checks, g_trace = geotech_checks(geom, inp.geotech, service, umbral)
        checks += g_checks
        trace += g_trace
    else:
        warnings.append("Sin parámetros geotécnicos: capacidad de punta y fuste NO verificada (Título H)")

    # --- esfuerzos axiales [EMPRESA] y tracción
    coefs = axial_mod.company_coefs(company)
    if coefs is not None:
        checks += axial_mod.stress_checks(Ag, mat, service, factored, coefs, umbral)
    checks += axial_mod.tension_check(reinf.Ast_mm2, mat, factored, umbral)

    # --- P-M (mayoradas)
    sec = build_section(geom.D_mm, geom.hole_D_mm, reinf.n_bars, reinf.main, reinf.tie, cover,
                        kind == TransverseKind.SPIRAL)
    ev = CircularEvaluator(sec, mat, reinf.n_bars)
    checks += pm_checks(ev, pm_points(factored), umbral)

    # --- detallado y confinamiento por nivel
    checks.append(fc_check(mat, level))
    checks += longitudinal_checks(geom, reinf, level, cover, opts.aggregate_max_mm, company, kind=kind)
    conf = confinement_checks(geom, mat, reinf, kind, level, cover, hinge=hinge, light_exempt=exempt)
    checks += conf.checks
    trace += conf.trace

    # --- cortante (mayoradas)
    ss = shear_section(geom.D_mm, geom.hole_D_mm, Ag, reinf.tie)
    conf_len = conf.conf_len_m

    def s_at(z: float) -> float:
        return reinf.pitch_conf_mm if (conf_len > 0 and z <= conf_len + 1e-9) else reinf.pitch_mm

    checks += shear_checks(ss, mat, factored, s_at, umbral)

    # --- longitudes
    has_t = _has_tension(inp, service, factored)
    l_checks, l_trace, long_len, splice = length_checks(geom, mat, reinf, level, has_t, conf_len, company,
                                                        moment_depth_m(factored))
    checks += l_checks
    trace += l_trace

    out_checks = tuple(checks)
    out_reinf = replace(reinf, conf_length_m=conf_len, long_length_m=long_len,
                        splice_length_mm=splice)
    return DesignResult(
        element_type=ElementType.PIER, module_version=MODULE_VERSION,
        status=DesignResult.status_from(out_checks, tuple(warnings)), checks=out_checks,
        reinforcement=out_reinf, warnings=tuple(warnings), trace=tuple(trace))


# =============================================================================== design


def _floor(v: float, step: float) -> float:
    return v if math.isinf(v) else math.floor(v / step + 1e-9) * step


def _long_bars(opts: DesignOptions) -> tuple[Bar, ...]:
    if opts.allowed_bars is None:
        return tuple(bar(b) for b in DEFAULT_LONG_BARS)
    return tuple(b for b in bars(opts.allowed_bars) if 5 <= b.number <= 11)


def candidates(inp: PierInput, opts: DesignOptions) -> list[PierReinforcement]:
    geom = inp.geometry
    rmin = rho_min(opts.dissipation, opts.company)
    rmax = min(float(opts.company.get("pier_rho_max_design", 0.04)), RHO_MAX)
    nmin, _ = min_bars(opts.dissipation, inp.transverse_kind)
    tie = bar(f"#{tie_bar_min(geom, opts.dissipation, inp.transverse_kind)[0]}")
    out: list[tuple[float, int, PierReinforcement]] = []
    for b in _long_bars(opts):
        for n in range(nmin, 120):
            rho = n * b.area_mm2 / geom.Ag_mm2
            if rho > rmax:
                break
            if bar_chord_mm(geom, n, b, tie, inp.cover_mm) - b.db_mm < min_clear_spacing_mm(b, opts.aggregate_max_mm):
                break
            if rho < rmin:
                continue
            out.append((n * b.area_mm2, n, PierReinforcement(n, b.label, tie.label, 100.0, 100.0)))
    out.sort(key=lambda t: (round(t[0], 3), t[1]))
    return [t[2] for t in out]


def _tie_set(inp: PierInput, opts: DesignOptions) -> tuple[Bar, ...]:
    pool = TIE_BARS if opts.allowed_bars is None else tuple(x for x in opts.allowed_bars if bar(x).label in TIE_BARS)
    nmin, _ = tie_bar_min(inp.geometry, opts.dissipation, inp.transverse_kind)
    out = tuple(t for t in sorted({bar(x) for x in pool}) if t.number >= nmin)
    return out or (bar(f"#{nmin}"),)


def design_transverse(inp: PierInput, reinf: PierReinforcement, factored: list[Demand], opts: DesignOptions,
                      trace: list[TraceStep], warnings: list[str]) -> PierReinforcement:
    geom, mat = inp.geometry, inp.materials
    level, kind, cover = opts.dissipation, inp.transverse_kind, inp.cover_mm
    spiral = kind == TransverseKind.SPIRAL
    step = float(opts.company.get("s_step_mm", 10.0 if spiral else 25.0))
    hinge = inp.head_plastic_hinge
    exempt = inp.light_building_exemption  # C.21.12.4.6
    last: PierReinforcement | None = None
    for tie in _tie_set(inp, opts):
        s_min = 25.0 + tie.db_mm if spiral else float(opts.company.get("s_min_mm", 75.0))
        ss = shear_section(geom.D_mm, geom.hole_D_mm, geom.Ag_mm2, tie)
        Dc, Ach = core_areas(geom, cover)
        lim_mid: dict[str, float] = {}
        lim_zone: dict[str, float] = {}
        pg = pitch_max_general(geom, level, kind, reinf.main, tie)
        lim_mid[pg.clause] = pg.value
        rs = rho_s_required(geom, mat, level, kind, cover, in_zone=False, hinge=hinge, light_exempt=exempt)
        if rs is not None:
            lim_mid[f"ρs {rs.clause}"] = tie.area_mm2 * math.pi * Dc / (rs.value * Ach)
        pz = pitch_max_zone(geom, level, reinf.main, tie, reinf.n_bars, cover, hinge, exempt)
        lim_zone[pz.clause] = pz.value
        rz = rho_s_required(geom, mat, level, kind, cover, in_zone=True, hinge=hinge, light_exempt=exempt)
        if rz is not None:
            lim_zone[f"ρs {rz.clause}"] = tie.area_mm2 * math.pi * Dc / (rz.value * Ach)
        if spiral:
            lim_zone["paso libre ≤ 75 (C.7.10.4.3)"] = 75.0 + tie.db_mm
        # cortante: todas las demandas se aplican a ambas zonas (conservador)
        s_v = math.inf
        s_mx = math.inf
        vmax = vs_max(ss.bw_mm, ss.d_mm, mat).value
        for d in factored:
            Vu = vu_of(d)
            Vc = vc_with_axial(ss.bw_mm, ss.d_mm, ss.Ag_mm2, d.P, mat).value
            if Vu / 0.75 - Vc > vmax:
                warnings.append(f"{d.combo}: Vu = {Vu:.0f} kN excede φ(Vc + Vs,max) (C.11.4.7.9): aumentar D")
            s_v = min(s_v, s_required(Vu, 0.75, Vc, ss.Av_mm2, ss.d_mm, mat).value)
            if Vu > 0.5 * 0.75 * Vc:
                k = av_min(ss.bw_mm, 1.0, mat).value  # Av,min por mm de s
                s_v = min(s_v, ss.Av_mm2 / k)
                s_mx = min(s_mx, s_max_shear(ss.d_mm, max(Vu / 0.75 - Vc, 0.0), ss.bw_mm, mat).value)
        lim_mid["cortante C.11.4"] = min(s_v, s_mx)
        lim_zone["cortante C.11.4"] = min(s_v, s_mx)
        s_mid = _floor(min(lim_mid.values()), step)
        s_zone = _floor(min(min(lim_zone.values()), s_mid), step)
        cand = replace(reinf, transverse_bar=tie.label, pitch_conf_mm=max(s_zone, step), pitch_mm=max(s_mid, step),
                       hook=None if spiral else required_hook(level, hinge, exempt)[0])
        last = cand
        if min(s_zone, s_mid) >= s_min:
            trace.append(TraceStep(
                "Diseño del refuerzo transversal", f"{rules(level).top_clause}, C.10.9.3, C.11.4",
                "zona: " + ", ".join(f"{k} = {v:.0f}" for k, v in lim_zone.items() if math.isfinite(v))
                + "; resto: " + ", ".join(f"{k} = {v:.0f}" for k, v in lim_mid.items() if math.isfinite(v)),
                f"{tie.label} @ {cand.pitch_conf_mm:.0f} (zona) / {cand.pitch_mm:.0f} mm"))
            return cand
    assert last is not None
    warnings.append("No se alcanzó la separación mínima del refuerzo transversal con el calibre máximo permitido")
    return last


def _round_up(v: float, step: float, cap: float) -> float:
    return min(round(math.ceil(v / step - 1e-9) * step, 6), cap)


class PierModule:
    element_type = ElementType.PIER
    code = "NSR-10"
    version = MODULE_VERSION

    def check(self, inp: PierInput, provided: PierReinforcement, demands: DemandSet,
              opts: DesignOptions) -> DesignResult:
        return evaluate(inp, provided, demands, opts)

    def design(self, inp: PierInput, demands: DemandSet, opts: DesignOptions) -> DesignResult:
        service, factored = split_demands(inp, demands)
        geom, mat = inp.geometry, inp.materials
        umbral = opts.umbral_cd
        points = pm_points(factored)
        Pu_max = max(p.P for p in points)
        spiral = inp.transverse_kind == TransverseKind.SPIRAL
        cands = candidates(inp, opts)
        if not cands:
            raise ValueError("No hay armados longitudinales factibles (ρ, separación libre) para este diámetro")
        trace: list[TraceStep] = []
        warnings: list[str] = []
        chosen: PierReinforcement | None = None
        tried = 0
        for c in cands:
            sec = build_section(geom.D_mm, geom.hole_D_mm, c.n_bars, c.main, c.tie, inp.cover_mm, spiral)
            k = (0.75 * 0.85) if spiral else (0.65 * 0.80)
            P0 = (0.85 * mat.fc_MPa * (sec.Ag_mm2 - c.Ast_mm2) + mat.fy_MPa * c.Ast_mm2) / 1e3
            if Pu_max > 0 and k * P0 < umbral * Pu_max:
                continue
            tried += 1
            coarse = CircularEvaluator(sec, mat, c.n_bars, n_angles=24, n=30)
            g = governing(coarse, points, stop_below=0.85 * umbral)
            if g is None or g.result.cd < 0.85 * umbral:
                if g is not None:
                    points.remove(g.point)
                    points.insert(0, g.point)
                continue
            full = CircularEvaluator(sec, mat, c.n_bars)
            g = governing(full, points, stop_below=umbral)
            gr = governing(full, points, radial=True, stop_below=umbral)
            if g is None or gr is None or min(g.result.cd, gr.result.cd) < umbral:
                continue
            chosen = c
            trace.append(TraceStep(
                "Selección del refuerzo longitudinal", "C.10.2, C.10.9",
                f"{len(cands)} armados candidatos por Ast; {tried} evaluados a P-M (momento resultante); primero que "
                f"cumple: {c.n_bars}{c.bar} (Ast = {c.Ast_mm2:.0f} mm², ρ = {c.Ast_mm2 / geom.Ag_mm2:.4f})",
                f"C/D horizontal = {g.result.cd:.3f}, radial = {gr.result.cd:.3f}"))
            break
        if chosen is None:
            chosen = max(cands, key=lambda c: (c.Ast_mm2, -c.n_bars))
            warnings.append("Ningún armado con ρ ≤ ρmax de diseño cumple flexo-compresión: aumentar D o f'c")
        reinf = design_transverse(inp, chosen, factored, opts, trace, warnings)
        zone = conf_zone_required_m(geom, opts.dissipation, inp.head_plastic_hinge,
                                    inp.light_building_exemption)
        conf_len = _round_up(zone.value, 0.1, geom.length_m)
        has_t = _has_tension(inp, service, factored)
        lreq = long_length_required(geom, mat, reinf.main, opts.dissipation, has_t, conf_len, moment_depth_m(factored))
        reinf = replace(reinf, conf_length_m=conf_len, long_length_m=_round_up(lreq.value, 0.1, geom.length_m))
        res = evaluate(inp, reinf, demands, opts, extra_trace=tuple(trace), extra_warnings=tuple(warnings))
        # el estribo definitivo cambia rc: si P-M deja de cumplir, se sube al siguiente armado
        if chosen in cands and not all(c.passes for c in res.checks if c.id.startswith("pier.pm")):
            for c in cands[cands.index(chosen) + 1:]:
                r2 = design_transverse(inp, c, factored, opts, [], [])
                r2 = replace(r2, conf_length_m=reinf.conf_length_m, long_length_m=reinf.long_length_m)
                res2 = evaluate(inp, r2, demands, opts, extra_trace=tuple(trace), extra_warnings=tuple(warnings))
                if all(x.passes for x in res2.checks if x.id.startswith("pier.pm")):
                    res = res2
                    break
        return _geotech_advice(inp, service, res, umbral)


def _geotech_advice(inp: PierInput, service: list[Demand], res: DesignResult, umbral: float) -> DesignResult:
    gp = inp.geotech
    if gp is None:
        return res
    extra: list[str] = []
    W = self_weight_kN(inp.geometry, gp)
    for c in res.checks:
        if c.id in ("pier.geotech.static", "pier.geotech.seismic") and not c.passes:
            seismic = c.id.endswith("seismic")
            Ps = max(d.P for d in service if d.seismic == seismic) + W
            Dc = bell_diameter_required_m(inp.geometry, gp, Ps, seismic, umbral)
            if Dc is not None:
                extra.append(f"{c.id}: no cumple; campana requerida Dc ≥ {Dc:.2f} m (o aumentar D/L)")
    if not extra:
        return res
    w = (*res.warnings, *extra)
    return replace(res, warnings=w, status=DesignResult.status_from(res.checks, w))
