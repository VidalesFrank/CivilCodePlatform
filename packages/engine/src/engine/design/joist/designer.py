"""design() / check() de nervios — NSR-10 C.8.12, C.8.13, C.9.5, C.10, C.11, C.21.11, C.21.13.

Dos tipos de entrada (despacho por tipo):
- `JoistInput`: un tramo de nervio en una dirección con estaciones de ETABS.
- `RibbedPanelInput`: panel de losa nervada en dos direcciones (análisis C.13.6 por defecto,
  coeficientes ACI 318-63 como [EMPRESA]); momentos por nervio = momento por metro × separación.

design(): por zona (M− i, M+, M− j) el MENOR número de barras (1–3, misma barra, entre las
permitidas #3–#6 por defecto) con φMn ≥ Mu, As ≥ As,min (C.10.5.1/C.10.5.3) y εt ≥ 0.004;
todas las inferiores continuas (≥ 1); estribos de 1 rama solo si Vu > φ·(1.1)Vc (o si DES lo
exige); malla de loseta (barra @ s) por temperatura y flexión entre nervios. El diseño usa
C/D ≥ 1.0; la verificación usa el umbral del proyecto.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace

from ..common.checks import cd_check, min_check, ratio_check
from ..common.cover import Exposure, Member, min_clear_cover_mm
from ..common.flexure import EPS_T_MIN_FLEXURE
from ..common.rebar import Bar, bar, bars
from ..slab.serviceability import GrossSection, h_min_two_way_no_beams, h_min_two_way_with_beams
from ..slab.twoway import PanelAnalysis, analyze_panel
from ..types import Check, DemandSet, DesignOptions, DesignResult, Dissipation, ElementType, TraceStep
from . import levels
from .detailing import Ctx, cutoff_checks, envelope, plan_marks
from .demands import SpanDemands, redistribute, span_demands
from .flexure import as_min_mm2, as_required_mm2, phi_mn
from .geometry import dimension_checks, effective_flange_m, vc_bonus_applies
from .inputs import (
    JoistInput,
    JoistReinforcement,
    RibBars,
    RibbedPanelInput,
    RibbedPanelReinforcement,
    RibSection,
    Stirrups,
)
from .serviceability import compute_deflections, deflection_checks, h_min_check, panel_deflection_checks
from .shear import design_stirrups, shear_checks
from .topping import design_topping, topping_checks

VERSION = "0.1.0"
DEFAULT_BARS = ("#3", "#4", "#5", "#6")
TOPPING_BARS = ("#2", "#3", "#4")
MAX_BARS_PER_RIB = 3


# --------------------------------------------------------------------------- sección


@dataclass(frozen=True)
class _Sec:
    sec: RibSection
    bw: float
    h: float
    hf: float
    be: float | None  # mm (None = rectangular)
    cover: float


def _cover(opts: DesignOptions) -> float:
    # C.7.7.1: losas, muros y viguetas, interior, barras ≤ #11 ⇒ 20 mm
    return opts.clear_cover_mm if opts.clear_cover_mm is not None else min_clear_cover_mm(
        Exposure.INTERIOR, Member.SLAB_WALL_JOIST, bar("#5"))


def _mk_sec(sec: RibSection, span_m: float, is_T: bool, opts: DesignOptions) -> tuple[_Sec, TraceStep]:
    be = effective_flange_m(sec, span_m)
    s = _Sec(sec, sec.bw_m * 1e3, sec.h_m * 1e3, sec.tf_m * 1e3, be.value * 1e3 if is_T else None, _cover(opts))
    return s, TraceStep("Ancho efectivo del ala", be.clause, be.equation, f"be = {be.value:.3f} m")


def _d(s: _Sec, zone: dict[str, int], tie: Stirrups | None, default_bar: str = "#4") -> float:
    db = max((bar(k).db_mm for k in zone), default=bar(default_bar).db_mm)
    return s.h - s.cover - (bar(tie.bar).db_mm if tie else 0.0) - db / 2.0


def _fits(s: _Sec, b: Bar, n: int, tie: Stirrups | None) -> bool:
    tie_db = bar(tie.bar).db_mm if tie else 0.0
    gap = max(25.0, b.db_mm)  # C.7.6.1
    return n * b.db_mm + (n - 1) * gap + 2.0 * (s.cover + tie_db) <= s.bw + 1e-9


# --------------------------------------------------------------------------- verificaciones de flexión


def _flex_checks(tag: str, Mu: float, combo: str | None, As: float, d: float, s: _Sec, mat, positive: bool,
                 cantilever: bool, umbral: float, prefix: str = "joist") -> tuple[list[Check], float]:
    """Devuelve (checks, εt)."""
    bf = s.be if positive else None
    fl = phi_mn(As, d, mat, bw=s.bw, bf=bf, hf=s.hf)
    sect = f"T (be = {s.be:.0f} mm)" if bf else f"rectangular bw = {s.bw:.0f} mm"
    out = [cd_check(f"{prefix}.flex.{tag}", "C.10.2, C.9.3.2" + (", C.8.12.2" if bf else ""),
                    f"Flexión {'positiva' if positive else 'negativa'} ({sect})", fl.phiMn, Mu,
                    umbral=umbral, unit="kN·m", combo=combo, equation=fl.equation)]
    if Mu > 1e-9:
        req = as_required_mm2(Mu, d, mat, bw=s.bw, bf=bf, hf=s.hf)
        need, clause = as_min_mm2(req if math.isfinite(req) else 0.0, s.bw, d, mat,
                                  flange_in_tension_determinate=(cantilever and not positive and s.be is not None),
                                  bf=s.be)
        out.append(min_check(f"{prefix}.as_min.{tag}", clause, "Acero mínimo de flexión (entra al veredicto)",
                             As, need, unit="mm²",
                             equation=f"As = {As:.0f} ≥ max(As,req = {req:.0f}, min(As,min, 4/3·As,req)) = {need:.0f} mm²"))
    if As > 0:
        out.append(ratio_check(f"{prefix}.eps_t.{tag}", "C.10.3.5", "Deformación neta de tracción εt ≥ 0.004",
                               EPS_T_MIN_FLEXURE / fl.eps_t if fl.eps_t > 0 else math.inf, 1.0,
                               equation=f"εt = {fl.eps_t:.4f} ≥ 0.004"))
    return out, fl.eps_t


# --------------------------------------------------------------------------- tramo en una dirección


def _depths(s: _Sec, rib: RibBars) -> tuple[float, float, float, float, float]:
    d_ti = _d(s, rib.top_i, rib.stirrups_i)
    d_tj = _d(s, rib.top_j, rib.stirrups_j)
    d_b = _d(s, rib.bottom, rib.stirrups_i or rib.stirrups_j)
    d_si = d_ti if rib.top_i else d_b  # cortante: d de la armadura de tracción en el apoyo
    d_sj = d_tj if rib.top_j else d_b
    return d_ti, d_tj, d_b, d_si, d_sj


def _ctx(inp: JoistInput, s: _Sec, rib: RibBars, bonus: bool) -> Ctx:
    d_ti, d_tj, d_b, _, _ = _depths(s, rib)
    return Ctx(inp.geometry, inp.materials, s.bw, s.h, s.hf, s.be, s.cover, d_ti, d_tj, d_b, bonus, rib)


def _check_span(inp: JoistInput, rib: RibBars, topping, demands: DemandSet, opts: DesignOptions,
                marks=None) -> tuple[list[Check], list[str], list[TraceStep], SpanDemands]:
    g = inp.geometry
    mat = inp.materials
    lv = Dissipation(opts.dissipation)
    s, tr_be = _mk_sec(g.section, g.length_m, g.is_T, opts)
    checks, warns = dimension_checks(g.section, inp.system, opts, g.cross_rib_clear_spacing_m)
    bonus = vc_bonus_applies(g.section, checks)
    trace = [tr_be]
    d_ti, d_tj, d_b, d_si, d_sj = _depths(s, rib)
    sd = span_demands(g, demands, inp.factored_combos, d_si / 1e3, d_sj / 1e3)
    warns += levels.columns_rule(lv, g.frames_into_columns, sd.seismic)
    trace.append(TraceStep("Demandas en caras (envolvente)", "C.8.9, C.11.1.3.1",
                           f"caras x = {g.x_i:.3f}, {g.x_j:.3f} m; Vu a d de la cara",
                           f"M−i = {sd.neg_i.value:.2f}, M+ = {sd.pos.value:.2f}, M−j = {sd.neg_j.value:.2f} kN·m; "
                           f"Vu,i = {sd.Vu_i.value:.2f}, Vu,j = {sd.Vu_j.value:.2f} kN"))
    # Redistribución C.8.4 con εt del refuerzo real
    for tag, f, As, d in (("i", inp.redistribution_i, rib.As_top_i, d_ti), ("j", inp.redistribution_j, rib.As_top_j, d_tj)):
        if f > 0:
            et = phi_mn(As, d, mat, bw=s.bw).eps_t if As > 0 else 0.0
            allowed = min(0.20, 10.0 * et) if et >= 0.0075 else 0.0
            checks.append(ratio_check(f"joist.redistribution.{tag}", "C.8.4",
                                      "Redistribución de momento negativo", f / allowed if allowed else math.inf, 1.0,
                                      equation=f"f = {f:.0%} ≤ min(1000εt %, 20 %) con εt = {et:.4f} ≥ 0.0075"))
    sd = redistribute(sd, inp.redistribution_i, inp.redistribution_j)
    u = opts.umbral_cd
    c, _ = _flex_checks("neg.i", sd.neg_i.value, sd.neg_i.combo, rib.As_top_i, d_ti, s, mat, False, g.cantilever, u)
    checks += c
    c, _ = _flex_checks("pos", sd.pos.value, sd.pos.combo, rib.As_bottom, d_b, s, mat, True, g.cantilever, u)
    checks += c
    if not g.cantilever:
        c, _ = _flex_checks("neg.j", sd.neg_j.value, sd.neg_j.combo, rib.As_top_j, d_tj, s, mat, False, False, u)
        checks += c
    checks += shear_checks("i", sd.Vu_i.value, sd.Vu_i.combo, s.bw, d_si, mat, rib.stirrups_i, bonus, u)
    if not g.cantilever:
        checks += shear_checks("j", sd.Vu_j.value, sd.Vu_j.combo, s.bw, d_sj, mat, rib.stirrups_j, bonus, u)
    tl = (inp.topping_loads.qD_super, inp.topping_loads.qL) if inp.topping_loads else None
    c, w = topping_checks(g.section, mat, topping, tl, u)
    checks += c
    warns += w
    c, w = levels.diaphragm_checks(lv, g.section, mat.fy_MPa, topping)
    checks += c
    warns += w
    checks += levels.columns_checks(lv, g.frames_into_columns, rib, min(d_si, d_sj))
    # Despiece (C.12.10–C.12.12)
    if marks is not None:
        checks += cutoff_checks(_ctx(inp, s, rib, bonus), envelope(g, demands, inp.factored_combos), marks)
    else:
        warns.append("Despiece no suministrado: puntos de corte y anclajes (C.12.10–C.12.12) no verificados")
    # Servicio
    hchk, hmin = h_min_check(g, mat)
    checks.append(hchk)
    required = g.section.h_m * 1e3 < hmin - 1e-9 or inp.partitions == "damageable"
    have = bool(inp.service_dead_combo and inp.service_live_combo)
    if required and not have:
        raise ValueError(
            "C.9.5.2: se requiere calcular deflexiones (h < h_min o elementos no estructurales "
            "susceptibles de daño) y faltan service_dead_combo / service_live_combo")
    if have:
        defl = compute_deflections(inp, demands, rib, s.be or s.bw, d_b, min(d_ti, d_tj))
        trace += list(defl.trace)
        checks += deflection_checks(inp, defl)
    elif not required:
        warns.append("Deflexiones no calculadas: h ≥ h_min y sin elementos susceptibles (C.9.5.2.1)")
    return checks, warns, trace, sd


def _select_bars(Mu: float, s: _Sec, mat, positive: bool, cantilever: bool, tie: Stirrups | None,
                 cands: tuple[Bar, ...], n_min: int) -> dict[str, int]:
    if Mu < 1e-9 and n_min == 0:
        return {}
    bf = s.be if positive else None
    for n in range(max(n_min, 1), MAX_BARS_PER_RIB + 1):
        feas = []
        for b in cands:
            if not _fits(s, b, n, tie):
                continue
            d = s.h - s.cover - (bar(tie.bar).db_mm if tie else 0.0) - b.db_mm / 2.0
            As = n * b.area_mm2
            fl = phi_mn(As, d, mat, bw=s.bw, bf=bf, hf=s.hf)
            req = as_required_mm2(Mu, d, mat, bw=s.bw, bf=bf, hf=s.hf)
            need, _ = as_min_mm2(req if math.isfinite(req) else math.inf, s.bw, d, mat,
                                 flange_in_tension_determinate=cantilever and not positive and s.be is not None,
                                 bf=s.be)
            if fl.phiMn >= Mu and As >= need - 1e-9 and fl.eps_t >= EPS_T_MIN_FLEXURE:
                feas.append((As, b.number, b))
        if feas:
            As, _, b = min(feas)
            return {b.label: n}
    raise ValueError(f"Ningún arreglo de 1–{MAX_BARS_PER_RIB} barras resiste Mu = {Mu:.2f} kN·m en bw = "
                     f"{s.bw:.0f} mm: aumentar la sección del nervio")


def _cands(opts: DesignOptions) -> tuple[Bar, ...]:
    return bars(opts.allowed_bars) if opts.allowed_bars else bars(DEFAULT_BARS)


def _design_span(inp: JoistInput, demands: DemandSet, opts: DesignOptions) -> tuple[JoistReinforcement, list[str]]:
    g = inp.geometry
    mat = inp.materials
    lv = Dissipation(opts.dissipation)
    s, _ = _mk_sec(g.section, g.length_m, g.is_T, opts)
    dims, _ = dimension_checks(g.section, inp.system, opts, g.cross_rib_clear_spacing_m)
    bonus = vc_bonus_applies(g.section, dims)
    nmin = levels.min_bars_continuous(lv, g.frames_into_columns)
    force_st = nmin > 0  # DES + columnas: estribos s ≤ d/2 en toda la luz (C.21.13.3.1)
    cands = _cands(opts)
    rib = RibBars()
    st_i = st_j = None
    for _ in range(3):  # el estribo cambia d, y d cambia Vu a d de la cara
        probe = RibBars({"#4": 1}, {"#4": 1}, {"#4": 1}, st_i, st_j)
        _, _, _, d_si, d_sj = _depths(s, probe)
        sd = redistribute(span_demands(g, demands, inp.factored_combos, d_si / 1e3, d_sj / 1e3),
                          inp.redistribution_i, inp.redistribution_j)
        top_i = _select_bars(sd.neg_i.value, s, mat, False, g.cantilever, st_i, cands, nmin)
        bot = _select_bars(sd.pos.value, s, mat, True, g.cantilever, st_i or st_j, cands, max(nmin, 1))
        top_j = {} if g.cantilever else _select_bars(sd.neg_j.value, s, mat, False, False, st_j, cands, nmin)
        rib = RibBars(top_i, bot, top_j, st_i, st_j, top_continuous=nmin)
        _, _, _, d_si, d_sj = _depths(s, rib)
        new_i = design_stirrups(sd.Vu_i.value, s.bw, d_si, mat, bonus, force=force_st)
        new_j = None if g.cantilever else design_stirrups(sd.Vu_j.value, s.bw, d_sj, mat, bonus, force=force_st)
        if new_i == st_i and new_j == st_j:
            break
        st_i, st_j = new_i, new_j
    rib = replace(rib, stirrups_i=st_i, stirrups_j=st_j)
    tl = (inp.topping_loads.qD_super, inp.topping_loads.qL) if inp.topping_loads else None
    smax_extra = levels.DIAPHRAGM_S_MAX_MM if lv == Dissipation.DES else None
    topping = design_topping(g.section, mat, tl, bars(TOPPING_BARS), smax_extra)
    marks, _ = plan_marks(_ctx(inp, s, rib, bonus), envelope(g, demands, inp.factored_combos), nmin)
    return JoistReinforcement(rib, topping, marks), []


# --------------------------------------------------------------------------- panel en dos direcciones


def panel_self_weight(inp: RibbedPanelInput) -> tuple[float, str]:
    """Peso propio por m² con la MISMA h total usada en el diseño (corrige H_Nervio de ARCO):
    w = γ·[tf·sx·sy + bw·(h − tf)·(sx + sy − bw)]/(sx·sy)."""
    sx, sy = inp.spacing_x_m, inp.spacing_y_m
    V = inp.tf_m * sx * sy + inp.bw_m * (inp.h_m - inp.tf_m) * (sx + sy - inp.bw_m)
    w = inp.gamma_kN_m3 * V / (sx * sy)
    eq = (f"w = γ·[tf·sx·sy + bw(h − tf)(sx + sy − bw)]/(sx·sy) = {inp.gamma_kN_m3:g}·[{inp.tf_m}·{sx}·{sy} + "
          f"{inp.bw_m}·{inp.h_m - inp.tf_m:.3f}·{sx + sy - inp.bw_m:.3f}]/{sx * sy:.4f}")
    return w, eq


def _panel_analysis(inp: RibbedPanelInput) -> tuple[PanelAnalysis, float, TraceStep]:
    if inp.qD_super is None or inp.qL is None:
        raise ValueError("Faltan cargas del panel (qD_super, qL)")
    w, eq = panel_self_weight(inp)
    an = analyze_panel(inp.panel, w + inp.qD_super, inp.qL, inp.method)
    return an, w, TraceStep("Peso propio losa nervada", "B.3", eq, f"{w:.3f} kN/m²")


def _rib_spacing(inp: RibbedPanelInput, d: str) -> float:
    return inp.spacing_x_m if d == "x" else inp.spacing_y_m


def _panel_h_min(inp: RibbedPanelInput) -> Check:
    """C.9.5.3 con espesor equivalente de losa maciza de igual inercia por unidad de ancho."""
    sp = max(inp.spacing_x_m, inp.spacing_y_m) * 1e3
    gs = GrossSection(inp.bw_m * 1e3, inp.h_m * 1e3, sp, inp.tf_m * 1e3)
    h_eq = (12.0 * gs.Ig / sp) ** (1.0 / 3.0)
    p = inp.panel
    ln = max(p.ln("x"), p.ln("y"))
    beta = ln / min(p.ln("x"), p.ln("y"))
    afm = 0.5 * (p.alpha_f_x + p.alpha_f_y)
    if afm > 0.2:
        hm = h_min_two_way_with_beams(ln, inp.materials.fy_MPa, beta, afm)
    else:
        interior = all(e == "continuous" for e in (p.x_start, p.x_end, p.y_start, p.y_end))
        panel = "interior" if interior else ("exterior_edge_beam" if p.edge_beam else "exterior_no_edge_beam")
        hm = h_min_two_way_no_beams(ln, inp.materials.fy_MPa, panel, False)
    return min_check("joist.h_min", hm.clause, "Espesor mínimo (equivalente) de losa nervada en dos direcciones",
                     h_eq, hm.value, unit="mm",
                     equation=f"h_eq = (12·Ig/s)^(1/3) = {h_eq:.0f} mm; {hm.equation}",
                     note="Solo h_min (el usuario optó por no calcular deflexiones, C.9.5.3)")


def _check_panel(inp: RibbedPanelInput, reinf: RibbedPanelReinforcement, opts: DesignOptions,
                 ) -> tuple[list[Check], list[str], list[TraceStep]]:
    an, _, tr = _panel_analysis(inp)
    mat = inp.materials
    lv = Dissipation(opts.dissipation)
    u = opts.umbral_cd
    checks: list[Check] = []
    warns = list(an.warnings)
    trace = [tr, *an.trace]
    for d in ("x", "y"):
        sec = inp.section(d)
        dims, w = dimension_checks(sec, "two_way", opts)
        warns += w
        checks += [replace(c, id=f"{c.id}.{d}") for c in dims]
        bonus = vc_bonus_applies(sec, dims)
        s, tr_be = _mk_sec(sec, inp.panel.L(d), True, opts)  # type: ignore[arg-type]
        trace.append(tr_be)
        sp = _rib_spacing(inp, d)
        for strip in ("column", "middle"):
            sm = an.strip(d, strip)  # type: ignore[arg-type]
            rib = reinf.ribs.get((d, strip))
            if rib is None:
                raise ValueError(f"Falta el refuerzo del nervio en la franja {strip} dirección {d}")
            d_ti, d_tj, d_b, d_si, d_sj = _depths(s, rib)
            pre = f"joist.panel.{d}.{strip}"
            Ms = (sm.M_neg_start * sp, sm.M_pos * sp, sm.M_neg_end * sp)
            trace.append(TraceStep(f"Momentos por nervio {d}/{strip}", "M_nervio = M/m × s",
                                   f"s = {sp:.3f} m", f"M−i = {Ms[0]:.2f}, M+ = {Ms[1]:.2f}, M−j = {Ms[2]:.2f} kN·m"))
            for tag, M, As, dd, pos in (("neg.i", Ms[0], rib.As_top_i, d_ti, False),
                                        ("pos", Ms[1], rib.As_bottom, d_b, True),
                                        ("neg.j", Ms[2], rib.As_top_j, d_tj, False)):
                c, _ = _flex_checks(tag, M, an.governing_combo, As, dd, s, mat, pos, False, u, prefix=pre)
                checks += c
            for tag, dd, st in (("i", d_si, rib.stirrups_i), ("j", d_sj, rib.stirrups_j)):
                Vu = max(an.V_face[d] - an.qu * dd / 1e3, 0.0) * sp
                checks += [replace(c, id=c.id.replace("joist.", f"{pre}.", 1))
                           for c in shear_checks(tag, Vu, an.governing_combo, s.bw, dd, mat, st, bonus, u)]
    sec_max = inp.section("x" if inp.spacing_x_m >= inp.spacing_y_m else "y")
    c, w = topping_checks(sec_max, mat, reinf.topping, (inp.qD_super, inp.qL), u)
    checks += c
    warns += w
    c, w = levels.diaphragm_checks(lv, sec_max, mat.fy_MPa, reinf.topping)
    checks += c
    warns += w
    hmin = _panel_h_min(inp)
    if inp.deflection == "compute":
        info = {}
        for d in ("x", "y"):
            s, _ = _mk_sec(inp.section(d), inp.panel.L(d), True, opts)  # type: ignore[arg-type]
            for strip in ("column", "middle"):
                rib = reinf.ribs[(d, strip)]
                d_ti, d_tj, d_b, _, _ = _depths(s, rib)
                info[(d, strip)] = (s.bw, s.h, s.hf, s.be, _rib_spacing(inp, d), rib, d_b, d_ti, d_tj)
        dchecks, dtrace, dwarns = panel_deflection_checks(inp, an, info)
        checks += dchecks
        trace += dtrace
        warns += dwarns
        ok = all(c.passes for c in dchecks)
        if not hmin.passes and ok:
            hmin = replace(hmin, passes=True,
                           note="h < h_min permitido: deflexiones calculadas cumplen la Tabla C.9.5(b) (C.9.5.3.4)")
        elif hmin.passes:
            hmin = replace(hmin, note="Informativo: además se calcularon las deflexiones (C.9.5.3.4)")
    checks.append(hmin)
    return checks, warns, trace


def _design_panel(inp: RibbedPanelInput, opts: DesignOptions) -> RibbedPanelReinforcement:
    an, _, _ = _panel_analysis(inp)
    mat = inp.materials
    lv = Dissipation(opts.dissipation)
    cands = _cands(opts)
    ribs: dict[tuple[str, str], RibBars] = {}
    for d in ("x", "y"):
        sec = inp.section(d)
        dims, _ = dimension_checks(sec, "two_way", opts)
        bonus = vc_bonus_applies(sec, dims)
        s, _ = _mk_sec(sec, inp.panel.L(d), True, opts)  # type: ignore[arg-type]
        sp = _rib_spacing(inp, d)
        for strip in ("column", "middle"):
            sm = an.strip(d, strip)  # type: ignore[arg-type]
            top_i = _select_bars(sm.M_neg_start * sp, s, mat, False, False, None, cands, 0)
            bot = _select_bars(sm.M_pos * sp, s, mat, True, False, None, cands, 1)
            top_j = _select_bars(sm.M_neg_end * sp, s, mat, False, False, None, cands, 0)
            rib = RibBars(top_i, bot, top_j)
            _, _, _, d_si, d_sj = _depths(s, rib)
            sts = [design_stirrups(max(an.V_face[d] - an.qu * dd / 1e3, 0.0) * sp, s.bw, dd, mat, bonus)
                   for dd in (d_si, d_sj)]
            ribs[(d, strip)] = replace(rib, stirrups_i=sts[0], stirrups_j=sts[1])
    sec_max = inp.section("x" if inp.spacing_x_m >= inp.spacing_y_m else "y")
    smax_extra = levels.DIAPHRAGM_S_MAX_MM if lv == Dissipation.DES else None
    topping = design_topping(sec_max, mat, (inp.qD_super, inp.qL), bars(TOPPING_BARS), smax_extra)
    return RibbedPanelReinforcement(ribs, topping)


# --------------------------------------------------------------------------- módulo


def _result(checks: list[Check], warns: list[str], trace: list[TraceStep], reinf: object) -> DesignResult:
    ch = tuple(checks)
    w = tuple(dict.fromkeys(warns))
    return DesignResult(ElementType.JOIST, VERSION, DesignResult.status_from(ch, w), ch, reinf, w, tuple(trace))


class JoistModule:
    element_type = ElementType.JOIST
    code = "NSR-10"
    version = VERSION

    def design(self, inp: object, demands: DemandSet | None, opts: DesignOptions) -> DesignResult:
        if isinstance(inp, RibbedPanelInput):
            reinf = _design_panel(inp, opts)
            return self.check(inp, reinf, demands, opts)
        if isinstance(inp, JoistInput):
            if demands is None:
                raise ValueError("El nervio en una dirección requiere un DemandSet (estaciones de ETABS)")
            reinf, warns = _design_span(inp, demands, opts)
            res = self.check(inp, reinf, demands, opts)
            return replace(res, warnings=tuple(dict.fromkeys((*res.warnings, *warns))))
        raise TypeError(f"Entrada no soportada por el módulo de nervios: {type(inp).__name__}")

    def check(self, inp: object, provided: object, demands: DemandSet | None, opts: DesignOptions) -> DesignResult:
        if isinstance(inp, RibbedPanelInput):
            if not isinstance(provided, RibbedPanelReinforcement):
                raise TypeError("Se esperaba RibbedPanelReinforcement")
            checks, warns, trace = _check_panel(inp, provided, opts)
            return _result(checks, warns, trace, provided)
        if isinstance(inp, JoistInput):
            if not isinstance(provided, JoistReinforcement):
                raise TypeError("Se esperaba JoistReinforcement")
            if demands is None:
                raise ValueError("El nervio en una dirección requiere un DemandSet (estaciones de ETABS)")
            checks, warns, trace, _ = _check_span(inp, provided.rib, provided.topping, demands, opts,
                                                  provided.marks)
            return _result(checks, warns, trace, provided)
        raise TypeError(f"Entrada no soportada por el módulo de nervios: {type(inp).__name__}")


JOIST_MODULE = JoistModule()
