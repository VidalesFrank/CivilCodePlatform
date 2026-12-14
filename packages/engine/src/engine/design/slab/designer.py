"""design() / check() de losas macizas en una y dos direcciones — NSR-10.

Una dirección (`OneWaySlabInput`): momentos por C.8.3.3 (o estática para vano simple y
voladizo); flexión C.10.2 con φ según εt (C.9.3.2); As,min = retracción y temperatura
(C.10.5.4 → C.7.12.2.1); s ≤ min(3h, 450) (C.7.6.5); repartición C.7.12 con s ≤ min(5h, 450);
cortante sin estribos en la cara + d (C.11.1.3.1, C.11.2.1.1); h_min Tabla C.9.5(a) y
deflexiones con Ie de Branson con momentos de SERVICIO (C.9.5.2.3-5, Tabla C.9.5(b)).

Dos direcciones (`TwoWaySlabInput`): Método Directo C.13.6 por defecto (o coeficientes
[EMPRESA]); por franja y sección: flexión, As,min C.13.3.1, s ≤ min(2h, 450) (C.13.3.2);
cortante en una dirección; punzonamiento C.11.11 con transferencia de momento C.13.5.3 si es
losa sin vigas apoyada en columna; h_min C.9.5.3.

design(): elige el espesor (si h_m es None: desde h_min, pasos de 10 mm) y el refuerzo
"barra @ s" de menor área por metro que cumple todas las verificaciones con C/D ≥ 1.0 (el
diseño no usa la tolerancia del umbral). check(): verifica el refuerzo dado.
"""

from __future__ import annotations

import math
from dataclasses import replace

from ..common.checks import cd_check, min_check, ratio_check
from ..common.cover import Exposure, Member, min_clear_cover_mm
from ..common.flexure import as_required_rect, phi_mn_rect, rho_temperature
from ..common.materials import EPS_CU, Materials
from ..common.phi import PHI_SHEAR
from ..common.rebar import Bar, bar, bars
from ..types import Check, DemandSet, DesignOptions, DesignResult, ElementType, TraceStep
from . import detailing, levels
from .inputs import (
    FlatSlabColumn,
    OneWayReinforcement,
    OneWaySlabInput,
    SlabDesign,
    StripBars,
    TwoWayReinforcement,
    TwoWaySlabInput,
)
from .oneway import analyze_one_way, service_diagram
from .punching import critical_section, gamma_f, punching_stress
from .serviceability import (
    GrossSection,
    deflection_from_curvature,
    deflection_limits,
    h_min_one_way,
    h_min_two_way_no_beams,
    h_min_two_way_with_beams,
    icr_mm4,
    ie_branson,
    lambda_delta,
    mcr_kNm,
)
from .strips import (
    BarSpacing,
    as_temperature_per_m,
    s_max_flexure_one_way,
    s_max_flexure_two_way,
    s_max_temperature,
    select_bar_spacing,
)
from .twoway import Direction, PanelAnalysis, analyze_panel
from .twoway_deflection import panel_deflection_mm

VERSION = "0.1.0"
DEFAULT_BARS = ("#3", "#4", "#5", "#6")
H_STEP_M = 0.01
H_MAX_M = 0.60
EPS_T_MIN = 0.004  # C.10.3.5
NOT_H_FIXABLE = ("slab.des.drift_punching",)
B = 1000.0  # franja de 1 m


# --------------------------------------------------------------------------- utilidades


def _margin(c: Check) -> float:
    if c.kind == "cd":
        return c.value / c.limit if c.limit else c.value
    return c.limit / c.value if c.value else math.inf


def govern(checks: list[Check]) -> list[Check]:
    """La peor verificación por id, conservando el orden de aparición."""
    best: dict[str, Check] = {}
    for c in checks:
        if c.id not in best or _margin(c) < _margin(best[c.id]):
            best[c.id] = c
    return list(best.values())


def _cover(opts: DesignOptions, b: Bar) -> float:
    if opts.clear_cover_mm is not None:
        return opts.clear_cover_mm
    return min_clear_cover_mm(Exposure.INTERIOR, Member.SLAB_WALL_JOIST, b)


def _candidates(opts: DesignOptions) -> tuple[Bar, ...]:
    return bars(opts.allowed_bars or DEFAULT_BARS)


def eps_t_rect(As_mm2: float, b_mm: float, d_mm: float, mat: Materials) -> float:
    a = As_mm2 * mat.fy_MPa / (0.85 * mat.fc_MPa * b_mm)
    c = a / mat.beta1
    return EPS_CU * (d_mm - c) / c if c > 0 else math.inf


def phi_mn_per_m(As_per_m: float, d_mm: float, mat: Materials) -> float:
    return phi_mn_rect(As_per_m, B, d_mm, mat).value


def flexure_checks(prefix: str, clause_extra: str, Mu: float, lay: BarSpacing | None, d_mm: float,
                   h_mm: float, mat: Materials, umbral: float, s_max: float, s_clause: str,
                   combo: str) -> list[Check]:
    """cd de flexión + As,min + εt + separación para una capa (por metro)."""
    out: list[Check] = []
    if Mu <= 1e-9 and lay is None:
        return out
    As = lay.area_per_m if lay else 0.0
    if lay is None:
        out.append(cd_check(f"{prefix}.flex", "C.10.2" + clause_extra, "Flexión: falta refuerzo", 0.0, Mu,
                            umbral=umbral, unit="kN·m/m", combo=combo, equation="As = 0"))
        return out
    cap = phi_mn_rect(As, B, d_mm, mat)
    out.append(cd_check(f"{prefix}.flex", "C.10.2, C.9.3.2" + clause_extra, f"Flexión ({lay.label})",
                        cap.value, Mu, umbral=umbral, unit="kN·m/m", combo=combo,
                        equation=f"d = {d_mm:.1f} mm; {cap.equation} = {cap.value:.2f} kN·m/m"))
    req = rho_temperature(mat.fy_MPa) * B * h_mm
    out.append(min_check(f"{prefix}.as_min", "C.10.5.4, C.7.12.2.1" if "C.13" not in clause_extra else "C.13.3.1, C.7.12.2.1",
                         "Refuerzo mínimo de losa (sobre el área bruta)", As, req, unit="mm²/m",
                         equation=f"As = {As:.0f} ≥ {rho_temperature(mat.fy_MPa):.4f}·1000·{h_mm:.0f} = {req:.0f}"))
    et = eps_t_rect(As, B, d_mm, mat)
    out.append(min_check(f"{prefix}.eps_t", "C.10.3.5", "Deformación neta de tracción εt ≥ 0.004",
                         et, EPS_T_MIN, equation=f"εt = {et:.4f} ≥ 0.004"))
    out.append(ratio_check(f"{prefix}.s_max", s_clause, "Separación máxima del refuerzo de flexión",
                           lay.s_mm, s_max, unit="mm", equation=f"s = {lay.s_mm:.0f} ≤ {s_max:.0f} mm"))
    return out


def design_layer(Mu: float, d_mm: float, h_mm: float, mat: Materials, s_max: float,
                 cands: tuple[Bar, ...], *, required: bool = True) -> BarSpacing | None:
    """As = max(As,req, As,min de losa); None si no hay momento y no se exige mínimo."""
    if Mu <= 1e-9 and not required:
        return None
    As_req = as_required_rect(Mu, B, d_mm, mat).value if Mu > 1e-9 else 0.0
    if math.isinf(As_req):
        raise _NeedThicker()
    As = max(As_req, rho_temperature(mat.fy_MPa) * B * h_mm)
    return select_bar_spacing(As, s_max, cands)


class _NeedThicker(Exception):
    pass


def shear_check(cid: str, Vu: float, d_mm: float, mat: Materials, umbral: float, combo: str, eq: str) -> Check:
    phiVc = PHI_SHEAR * 0.17 * mat.lambda_ * mat.sqrt_fc * B * d_mm / 1e3
    return cd_check(cid, "C.11.1.3.1, C.11.2.1.1", "Cortante en una dirección (sin estribos; C.11.4.6.1(a))",
                    phiVc, Vu, umbral=umbral, unit="kN/m", combo=combo,
                    equation=f"φVc = 0.75·0.17·λ√f'c·1000·{d_mm:.1f} = {phiVc:.2f} kN/m; {eq}")


# --------------------------------------------------------------------------- una dirección


def _ow_depths(h_mm: float, r: OneWayReinforcement, opts: DesignOptions) -> tuple[float, float, float]:
    db = bar(r.bottom.bar)
    d_bot = h_mm - _cover(opts, db) - db.db_mm / 2.0
    tops = [t for t in (r.top_start, r.top_end) if t]
    d_top = {}
    for t in tops:
        bt = bar(t.bar)
        d_top[t.bar] = h_mm - _cover(opts, bt) - bt.db_mm / 2.0
    return d_bot, d_top.get(r.top_start.bar, d_bot) if r.top_start else d_bot, d_top.get(r.top_end.bar, d_bot) if r.top_end else d_bot


def _ie_region(Ma: float, sec: GrossSection, mat: Materials, As: float, d_mm: float, n: float,
               tension_bottom: bool) -> float:
    if Ma <= 1e-12:
        return sec.Ig
    mcr = mcr_kNm(sec, mat.fr_MPa, tension_bottom).value
    if As <= 0:
        return sec.Ig
    icr, _ = icr_mm4(B, d_mm, As, n)
    return ie_branson(mcr, Ma, sec.Ig, icr).value


def one_way_deflection(inp: OneWaySlabInput, h_mm: float, r: OneWayReinforcement, qD: float,
                       d_bot: float, d_ts: float, d_te: float) -> tuple[list[Check], list[TraceStep], list[str]]:
    mat = inp.materials
    sec = GrossSection(B, h_mm)
    n = mat.Es_MPa / mat.Ec_MPa
    qL = inp.loads.qL_kN_m2
    psi = inp.loads.sustained_live_fraction
    Ec = mat.Ec_MPa
    As_b = r.bottom.area_per_m
    As_s = r.top_start.area_per_m if r.top_start else 0.0
    As_e = r.top_end.area_per_m if r.top_end else 0.0
    cant = inp.span_type == "cantilever"

    def deflect(w: float) -> tuple[float, dict[str, float]]:
        xs, Ms = service_diagram(inp, w)
        ln = inp.ln_m
        Mpos = max((m for m in Ms), default=0.0)
        Mneg_s = max((-m for x, m in zip(xs, Ms) if x <= ln / 2), default=0.0)
        Mneg_e = max((-m for x, m in zip(xs, Ms) if x > ln / 2), default=0.0)
        Ie_p = _ie_region(max(Mpos, 0.0), sec, mat, As_b, d_bot, n, True)
        Ie_s = _ie_region(max(Mneg_s, 0.0), sec, mat, As_s, d_ts, n, False)
        Ie_e = _ie_region(max(Mneg_e, 0.0), sec, mat, As_e, d_te, n, False)
        kap = []
        for x, m in zip(xs, Ms):
            ie = Ie_p if m >= 0 else (Ie_s if x <= ln / 2 else Ie_e)
            kap.append(m * 1e6 / (Ec * ie) * 1e3)  # 1/m
        ys = deflection_from_curvature(xs, kap, cantilever=cant)
        delta = (ys[-1] if cant else max(ys)) * 1e3  # mm
        return delta, {"Ie+": Ie_p, "Ie−i": Ie_s, "Ie−j": Ie_e, "M+": Mpos}

    dD, infoD = deflect(qD)
    dDL, infoDL = deflect(qD + qL)
    dL = max(dDL - dD, 0.0)
    lam = lambda_delta(0.0)
    d_sus = dD + psi * dL
    after = lam.value * d_sus + dL
    lims = deflection_limits(inp.ln_m * (2.0 if cant else 1.0), inp.use, inp.partitions)
    checks = []
    lim, txt = lims["live"]
    checks.append(ratio_check("slab.defl.live", "C.9.5.2.3, Tabla C.9.5(b)", f"Deflexión inmediata por carga viva ({txt})",
                              dL, lim, unit="mm", equation=f"δL = δ(D+L) − δ(D) = {dDL:.2f} − {dD:.2f} = {dL:.2f} ≤ {lim:.2f} mm"))
    if "after" in lims:
        lim, txt = lims["after"]
        checks.append(ratio_check("slab.defl.after", "C.9.5.2.5, Tabla C.9.5(b)",
                                  f"Deflexión después de instalar elementos no estructurales ({txt})", after, lim, unit="mm",
                                  equation=f"λΔ·(δD + ψ·δL) + δL = {lam.value:.2f}·({dD:.2f} + {psi:.2f}·{dL:.2f}) + {dL:.2f} = {after:.2f} ≤ {lim:.2f} mm"))
    trace = [TraceStep("Inercia efectiva con momentos de SERVICIO", "C.9.5.2.3",
                       f"D: Ma+ = {infoD['M+']:.2f}, Ie+ = {infoD['Ie+']:.4g}; D+L: Ma+ = {infoDL['M+']:.2f}, Ie+ = {infoDL['Ie+']:.4g} mm⁴",
                       f"δD = {dD:.2f} mm, δD+L = {dDL:.2f} mm, {lam.equation} = {lam.value:.2f}")]
    warns = []
    if psi == 0.0 and "after" in lims:
        warns.append("Fracción sostenida de la carga viva = 0 (C.9.5.2.5): verifique la ocupación")
    return checks, trace, warns


def _ow_support(inp: OneWaySlabInput) -> str:
    return {"simple": "simple", "end": "one_end", "interior": "both_ends", "cantilever": "cantilever"}[inp.span_type]


def evaluate_one_way(inp: OneWaySlabInput, h_m: float, r: OneWayReinforcement, demands: DemandSet,
                     opts: DesignOptions, umbral: float) -> tuple[list[Check], list[TraceStep], list[str]]:
    mat = inp.materials
    h = h_m * 1e3
    mom, wu, combo, qD, trace = analyze_one_way(inp, h_m)
    d_bot, d_ts, d_te = _ow_depths(h, r, opts)
    checks: list[Check] = []
    smax = s_max_flexure_one_way(h).value
    if mom.M_pos > 0 or inp.span_type != "cantilever":
        checks += flexure_checks("slab.bottom", "", mom.M_pos, r.bottom, d_bot, h, mat, umbral, smax, "C.7.6.5", combo)
    checks += flexure_checks("slab.top.start", "", mom.M_neg_start, r.top_start, d_ts, h, mat, umbral, smax, "C.7.6.5", combo)
    checks += flexure_checks("slab.top.end", "", mom.M_neg_end, r.top_end, d_te, h, mat, umbral, smax, "C.7.6.5", combo)
    # repartición / temperatura
    at = as_temperature_per_m(h, mat.fy_MPa)
    checks.append(min_check("slab.temp", "C.7.12.2.1", "Refuerzo de retracción y temperatura (repartición)",
                            r.temperature.area_per_m, at.value, unit="mm²/m", equation=f"{r.temperature.label}: {r.temperature.area_per_m:.0f} ≥ {at.equation} = {at.value:.0f}"))
    st = s_max_temperature(h)
    checks.append(ratio_check("slab.temp.s_max", "C.7.12.2.2", "Separación del refuerzo de temperatura",
                              r.temperature.s_mm, st.value, unit="mm", equation=f"s = {r.temperature.s_mm:.0f} ≤ {st.value:.0f} mm"))
    # cortante a d de la cara
    ln = inp.ln_m
    if inp.span_type == "cantilever":
        dv = d_ts / 1e3
        Vu = wu * max(ln - dv, 0.0)
        eq = f"Vu = wu·(ln − d) = {wu:.2f}·({ln:.3f} − {dv:.3f}) = {Vu:.2f} kN/m"
        checks.append(shear_check("slab.shear", Vu, d_ts, mat, umbral, combo, eq))
    else:
        dv = d_bot / 1e3
        Vf = max(mom.V_face_start, mom.V_face_end)
        Vu = max(Vf - wu * dv, 0.0)
        eq = f"Vu = V,cara − wu·d = {Vf:.2f} − {wu:.2f}·{dv:.3f} = {Vu:.2f} kN/m"
        checks.append(shear_check("slab.shear", Vu, d_bot, mat, umbral, combo, eq))
    # deflexiones (siempre se calculan: hay cargas) y h_min
    dchecks, dtrace, dwarns = one_way_deflection(inp, h, r, qD, d_bot, d_ts, d_te)
    hm = h_min_one_way(ln, _ow_support(inp), "solid", mat.fy_MPa)  # type: ignore[arg-type]
    defl_ok = all(c.passes for c in dchecks)
    applies = inp.partitions != "damageable"
    passes = h >= hm.value - 1e-9 or defl_ok
    note = ("Tabla C.9.5(a) no aplica con particiones susceptibles de daño: rigen las deflexiones calculadas"
            if not applies else ("h < h_min permitido: deflexiones calculadas cumplen (C.9.5.2.1)"
                                 if h < hm.value and defl_ok else ""))
    checks.append(Check(id="slab.h_min", clause=hm.clause, description="Espesor mínimo sin cálculo de deflexiones",
                        kind="cd", value=h / hm.value, limit=1.0, passes=passes, demand=hm.value, capacity=h, unit="mm",
                        equation=f"h = {h:.0f} mm vs {hm.equation} = {hm.value:.0f} mm", note=note))
    checks += dchecks
    trace += dtrace
    # nivel de disipación (diafragma)
    checks += levels.diaphragm_checks(opts.dissipation, h, {"main": (r.bottom, h), "transverse": (r.temperature, h)},
                                      rho_temperature(mat.fy_MPa))
    warns = list(dwarns)
    if r.marks is None:
        warns.append("Despiece no suministrado: longitudes de corte y anclaje (C.12.10–C.12.12) no verificadas")
    else:
        b = r.bottom
        mc = next((m for m in r.marks if m.mark == "I-cont"), None)
        As_c = bar(b.bar).area_mm2 * 1000.0 / (mc.s_mm or b.s_mm) if mc else b.area_per_m
        a = As_c * mat.fy_MPa / (0.85 * mat.fc_MPa * B)
        Mn = As_c * mat.fy_MPa * (d_bot - a / 2.0) / 1e6
        checks += detailing.one_way_mark_checks(inp, h, r, r.marks, wu, qD, d_bot, d_ts, d_te, Mn,
                                                (mom.V_face_start, mom.V_face_end))
        trace.append(TraceStep("Despiece", "C.12.10–C.12.12",
                               "; ".join(f"{m.mark}: {m.bar} {m.quantity}, x = [{m.x_from_m:.2f}, {m.x_to_m:.2f}] m, L = {m.length_m:.2f} m"
                                         for m in r.marks), f"{len(r.marks)} marcas"))
    return checks, trace, warns


def design_one_way(inp: OneWaySlabInput, demands: DemandSet, opts: DesignOptions) -> tuple[float, OneWayReinforcement]:
    mat = inp.materials
    cands = _candidates(opts)
    if inp.h_m is not None:
        h_list = [inp.h_m]
    else:
        hm = h_min_one_way(inp.ln_m, _ow_support(inp), "solid", mat.fy_MPa).value / 1e3  # type: ignore[arg-type]
        h0 = math.ceil(hm / H_STEP_M - 1e-9) * H_STEP_M
        h_list = [round(h0 + i * H_STEP_M, 3) for i in range(int((H_MAX_M - h0) / H_STEP_M) + 1)]
    last_err = ""
    for h_m in h_list:
        h = h_m * 1e3
        mom, wu, combo, qD, _ = analyze_one_way(inp, h_m)
        smax = s_max_flexure_one_way(h).value
        try:
            # d con la barra menor como estimación; se recalcula al verificar
            r = _ow_iterate(inp, h, mom, smax, cands, opts)
            d_bot, d_ts, d_te = _ow_depths(h, r, opts)
            r = replace(r, marks=detailing.one_way_marks(inp, h, r, wu, qD, d_bot, d_ts, d_te,
                                                         rho_temperature(mat.fy_MPa) * B * h))
        except _NeedThicker:
            last_err = "flexión excede la capacidad de la sección"
            continue
        checks, _, _ = evaluate_one_way(inp, h_m, r, demands, opts, 1.0)
        if all(c.passes for c in checks if c.id not in NOT_H_FIXABLE):
            return h_m, r
        last_err = ", ".join(c.id for c in checks if not c.passes)
    raise ValueError(f"No se encontró espesor ≤ {h_list[-1]:.2f} m que cumpla ({last_err})")


def _ow_iterate(inp: OneWaySlabInput, h: float, mom, smax: float, cands: tuple[Bar, ...],
                opts: DesignOptions) -> OneWayReinforcement:
    mat = inp.materials
    temp_req = as_temperature_per_m(h, mat.fy_MPa).value
    temp = select_bar_spacing(temp_req, s_max_temperature(h).value, cands)

    def layer(M: float, required: bool) -> BarSpacing | None:
        lay = None
        for _ in range(4):  # d depende de la barra elegida
            db = bar(lay.bar) if lay else cands[0]
            d = h - _cover(opts, db) - db.db_mm / 2.0
            new = design_layer(M, d, h, mat, smax, cands, required=required)
            if new == lay:
                break
            lay = new
        return lay

    bottom = layer(mom.M_pos, True)
    ts = layer(mom.M_neg_start, False)
    te = layer(mom.M_neg_end, False)
    return OneWayReinforcement(bottom=bottom, temperature=temp, top_start=ts, top_end=te)  # type: ignore[arg-type]


# --------------------------------------------------------------------------- dos direcciones


def _tw_depth(h: float, r: TwoWayReinforcement, d: Direction, s: str, layer: str, opts: DesignOptions) -> float:
    sb = r.strip(d, s)  # type: ignore[arg-type]
    other = r.strip("y" if d == "x" else "x", s)  # type: ignore[arg-type]
    if layer == "bottom":
        mine, oth = sb.bottom, other.bottom
    else:
        mine = sb.top_start or sb.top_end or sb.top_continuous or sb.bottom
        oth = other.top_start or other.top_end or other.top_continuous or other.bottom
    bm, bo = bar(mine.bar), bar(oth.bar)
    dd = h - _cover(opts, bm) - bm.db_mm / 2.0
    if d != r.outer:
        dd -= bo.db_mm
    return dd


def _hmin_two_way(inp: TwoWaySlabInput) -> tuple[float, str]:
    g = inp.panel
    lnx, lny = g.ln("x"), g.ln("y")
    ln_long = max(lnx, lny)
    fy = inp.materials.fy_MPa
    exterior = any(e != "continuous" for e in (g.x_start, g.x_end, g.y_start, g.y_end))
    alpha_fm = (g.alpha_f_x + g.alpha_f_y) / 2.0
    if alpha_fm <= 0.2:
        panel = "interior" if not exterior else ("exterior_edge_beam" if g.edge_beam else "exterior_no_edge_beam")
        c = h_min_two_way_no_beams(ln_long, fy, panel, inp.drop_panels)  # type: ignore[arg-type]
        return c.value, f"{c.equation} ({panel})"
    beta = ln_long / min(lnx, lny)
    c = h_min_two_way_with_beams(ln_long, fy, beta, alpha_fm)
    val, eq = c.value, c.equation
    if exterior and min(g.alpha_f_x, g.alpha_f_y) < 0.8:
        val *= 1.10
        eq += " ×1.10 (borde discontinuo con αf < 0.80, C.9.5.3.3(d))"
    return val, eq


def _punching_inputs(inp: TwoWaySlabInput, an: PanelAnalysis, qu: float, d_mm: float):
    col = inp.column
    g = inp.panel
    assert col is not None
    c1, c2 = col.c1_m * 1e3, col.c2_m * 1e3
    cs = critical_section(c1, c2, d_mm, col.position)
    Lx, Ly = g.Lx_m, g.Ly_m
    if col.position == "interior":
        A_trib = Lx * Ly
    elif col.position == "edge":
        A_trib = (Lx / 2.0 + col.c1_m / 2.0) * Ly
    else:
        A_trib = (Lx / 2.0 + col.c1_m / 2.0) * (Ly / 2.0 + col.c2_m / 2.0)
    A_crit = cs.b1_mm * cs.b2_mm / 1e6
    Vu = qu * (A_trib - A_crit)
    return cs, Vu, A_trib, A_crit


def _unbalanced_moments(inp: TwoWaySlabInput, an: PanelAnalysis, qD: float, qL: float) -> dict[str, float]:
    """C.13.6.3.6 (borde: 0.3·Mo) y C.13.6.9.2 (interior, luces adyacentes iguales)."""
    col = inp.column
    g = inp.panel
    assert col is not None
    out: dict[str, float] = {}
    qLu = 1.6 * qL
    for d in ("x", "y"):
        o = "y" if d == "x" else "x"
        l2 = g.L(o)  # type: ignore[arg-type]
        ln = an.ln[d]
        edge_dir = (col.position == "edge" and d == "x") or col.position == "corner"
        if edge_dir:
            if col.position == "corner":
                l2 = l2 / 2.0
            Mo = an.qu * l2 * ln**2 / 8.0
            out[d] = 0.3 * Mo
        else:
            if col.position in ("edge", "corner"):
                l2 = l2 / 2.0
            out[d] = 0.07 * (0.5 * qLu) * l2 * ln**2  # C.13.6.9.2 con q'Du·l2'·ln'² = qDu·l2·ln²
    return out


def evaluate_two_way(inp: TwoWaySlabInput, h_m: float, r: TwoWayReinforcement, demands: DemandSet,
                     opts: DesignOptions, umbral: float) -> tuple[list[Check], list[TraceStep], list[str]]:
    mat = inp.materials
    g = inp.panel
    h = h_m * 1e3
    levels.flat_slab_sfrs_guard(opts.dissipation, inp.column, g.has_beams)
    qD = inp.loads.gamma_kN_m3 * h_m + inp.loads.qD_super_kN_m2
    qL = inp.loads.qL_kN_m2
    an = analyze_panel(g, qD, qL, inp.method)
    trace = [TraceStep("Carga muerta", "B.3.2", f"qD = γ·h + qD,sup = {inp.loads.gamma_kN_m3:.1f}·{h_m:.3f} + {inp.loads.qD_super_kN_m2:.2f}", f"{qD:.3f} kN/m²")]
    trace += list(an.trace)
    warns = list(an.warnings)
    checks: list[Check] = []
    smax = s_max_flexure_two_way(h).value
    clause = ", C.13.3" + (", C.13.6" if an.method == "ddm" else ", C.13.5.1 [EMPRESA]")
    for d in ("x", "y"):
        for s in ("column", "middle"):
            sm = an.strip(d, s)  # type: ignore[arg-type]
            sb = r.strip(d, s)  # type: ignore[arg-type]
            pre = f"slab.{d}.{s}"
            db = _tw_depth(h, r, d, s, "bottom", opts)  # type: ignore[arg-type]
            dt = _tw_depth(h, r, d, s, "top", opts)  # type: ignore[arg-type]
            checks += flexure_checks(f"{pre}.pos", clause, sm.M_pos, sb.bottom, db, h, mat, umbral, smax, "C.13.3.2", an.governing_combo)
            checks += flexure_checks(f"{pre}.neg.start", clause, sm.M_neg_start, sb.top_start, dt, h, mat, umbral, smax, "C.13.3.2", an.governing_combo)
            checks += flexure_checks(f"{pre}.neg.end", clause, sm.M_neg_end, sb.top_end, dt, h, mat, umbral, smax, "C.13.3.2", an.governing_combo)
        dv = _tw_depth(h, r, d, "middle", "bottom", opts)  # type: ignore[arg-type]
        Vu = max(an.V_face[d] - an.qu * dv / 1e3, 0.0)
        checks.append(shear_check(f"slab.{d}.shear", Vu, dv, mat, umbral, an.governing_combo,
                                  f"Vu = V,cara − qu·d = {an.V_face[d]:.2f} − {an.qu:.2f}·{dv / 1e3:.3f} = {Vu:.2f} kN/m"))
    # punzonamiento y transferencia de momento (losa sin vigas apoyada en columna)
    col = inp.column
    cs = None
    Vug = 0.0
    if col is not None and not g.has_beams:
        d_avg = (_tw_depth(h, r, "x", "column", "top", opts) + _tw_depth(h, r, "y", "column", "top", opts)) / 2.0
        cs, Vu, A_trib, A_crit = _punching_inputs(inp, an, an.qu, d_avg)
        Mu = _unbalanced_moments(inp, an, qD, qL)
        pr = punching_stress(cs, Vu, Mu, col.c1_m * 1e3, col.c2_m * 1e3, mat)
        checks.append(cd_check("slab.punching", "C.11.11.2.1, C.11.11.7.2, C.13.5.3",
                               f"Punzonamiento columna {col.position} (sin refuerzo de cortante)", pr.phi_vc_MPa, pr.vu_MPa,
                               umbral=umbral, unit="MPa", combo=an.governing_combo,
                               equation=f"Vu = qu·(A_trib − A_crit) = {an.qu:.2f}·({A_trib:.3f} − {A_crit:.3f}) = {Vu:.1f} kN; "
                                        f"{pr.equation}; φvc = {pr.phi_vc_MPa:.3f} MPa"))
        trace.append(TraceStep("Momentos desbalanceados transferidos", "C.13.6.3.6, C.13.6.9.2",
                               ", ".join(f"Mu,{k} = {v:.2f} kN·m" for k, v in Mu.items()), "luces adyacentes iguales supuestas"))
        for d in ("x", "y"):
            sb = r.strip(d, "column")  # type: ignore[arg-type]
            tops = [t for t in (sb.top_start, sb.top_end) if t is not None]
            if not tops or Mu[d] <= 0:
                continue
            top = min(tops, key=lambda t: t.area_per_m)
            c2 = (col.c2_m if d == "x" else col.c1_m) * 1e3
            w_cs = an.strip(d, "column").width_m * 1e3  # type: ignore[arg-type]
            be = min(c2 + 3.0 * h, w_cs)
            As_band = top.area_in(be) + (sb.band_top.area_in(be) if sb.band_top else 0.0)
            dt = _tw_depth(h, r, d, "column", "top", opts)  # type: ignore[arg-type]
            cap = phi_mn_per_m(As_band * 1000.0 / be, dt, mat) * be / 1000.0
            b1 = cs.b1_mm if d == "x" else cs.b2_mm
            b2 = cs.b2_mm if d == "x" else cs.b1_mm
            gf = gamma_f(b1, b2)
            checks.append(cd_check(f"slab.transfer.{d}", "C.13.5.3.2-3",
                                   f"Transferencia de momento por flexión en c2 + 3h, dirección {d}", cap, gf * Mu[d],
                                   umbral=umbral, unit="kN·m",
                                   equation=f"φMn(be = {be:.0f} mm) = {cap:.2f} ≥ γf·Mu = {gf:.3f}·{Mu[d]:.2f}"))
        Vug = (1.2 * qD + 1.0 * qL) * (A_trib - A_crit)  # gravedad de la combinación sísmica (B.2.4.2-5)
        strips = {}
        for d in ("x", "y"):
            strips[d] = (r.strip(d, "column"), an.strip(d, "column").width_m,  # type: ignore[arg-type]
                         _tw_depth(h, r, d, "column", "top", opts), col.c2_m if d == "x" else col.c1_m)  # type: ignore[arg-type]
        checks += levels.dmo_slab_column_checks(opts.dissipation, col, demands, h, strips, cs, Vug, mat,
                                                lambda As, dd: phi_mn_per_m(As, dd, mat))
        checks += levels.des_drift_punching(opts.dissipation, col, g.has_beams, cs, Vug, mat)
    elif col is not None and g.has_beams:
        warns.append("Columna informada en panel con vigas: el punzonamiento no rige (cortante a las vigas)")
    # h_min C.9.5.3 y deflexión calculada (C.9.5.3.4)
    hmin, eqh = _hmin_two_way(inp)
    if inp.deflection == "h_min":
        checks.append(min_check("slab.h_min", "C.9.5.3", "Espesor mínimo de losa en dos direcciones", h, hmin, unit="mm",
                                equation=f"h = {h:.0f} ≥ {eqh}",
                                note="Opción del usuario: sin cálculo de deflexiones (C.9.5.3.4 no usado)"))
    else:
        dchecks, dtrace, dwarns = two_way_deflection(inp, h, r, an, qD, qL, opts)
        defl_ok = all(c.passes for c in dchecks)
        checks.append(Check(id="slab.h_min", clause="C.9.5.3, C.9.5.3.4",
                            description="Espesor mínimo (o deflexiones calculadas que cumplen)", kind="cd",
                            value=h / hmin, limit=1.0, passes=h >= hmin - 1e-9 or defl_ok, demand=hmin, capacity=h,
                            unit="mm", equation=f"h = {h:.0f} vs {eqh}",
                            note=("h < h_min permitido: deflexiones calculadas cumplen (C.9.5.3.4)"
                                  if h < hmin - 1e-9 and defl_ok else "")))
        checks += dchecks
        trace += dtrace
        warns += dwarns
    # esquinas exteriores con vigas rígidas (C.13.3.6)
    corners = sum(1 for a, b in ((g.x_start, g.y_start), (g.x_start, g.y_end), (g.x_end, g.y_start), (g.x_end, g.y_end))
                  if a != "continuous" and b != "continuous")
    if corners and min(g.alpha_f_x, g.alpha_f_y) > 1.0:
        mpos = max(an.strip(d, "middle").M_pos for d in ("x", "y"))  # type: ignore[arg-type]
        warns.append(f"C.13.3.6: {corners} esquina(s) exterior(es): refuerzo superior e inferior de esquina para "
                     f"M = {mpos:.2f} kN·m/m en una longitud L/5 (no incluido en el despiece)")
    # diafragma (DES)
    rho_t = rho_temperature(mat.fy_MPa)
    checks += levels.diaphragm_checks(opts.dissipation, h, {"x": (r.x_middle.bottom, h), "y": (r.y_middle.bottom, h)}, rho_t)
    depth = lambda dd, ss, ll: _tw_depth(h, r, dd, ss, ll, opts)  # noqa: E731
    if r.marks is None:
        warns.append("Despiece no suministrado: extensiones (C.12, Fig. C.13.3.8) no verificadas")
    else:
        checks += detailing.two_way_mark_checks(inp, an, r, r.marks, h, depth)
        trace.append(TraceStep("Despiece", "C.13.3.8, C.12.10–C.12.12",
                               "; ".join(f"{m.mark}: {m.bar} {m.quantity}, L = {m.length_m:.2f} m" for m in r.marks),
                               f"{len(r.marks)} marcas"))
    return checks, trace, warns


def two_way_deflection(inp: TwoWaySlabInput, h: float, r: TwoWayReinforcement, an: PanelAnalysis, qD: float,
                       qL: float, opts: DesignOptions) -> tuple[list[Check], list[TraceStep], list[str]]:
    """C.9.5.3.4: vigas cruzadas con Ie (C.9.5.2.3) por franja y región y λΔ (C.9.5.2.5)."""
    mat = inp.materials
    Ig = B * h**3 / 12.0
    sec = GrossSection(B, h)
    n = mat.Es_MPa / mat.Ec_MPa

    def ie_fn(d: str, s: str, region: str, Ma: float) -> tuple[float, float]:
        sb = r.strip(d, s)  # type: ignore[arg-type]
        lay = {"pos": sb.bottom, "start": sb.top_start, "end": sb.top_end}[region]
        if Ma <= 1e-12 or lay is None:
            return Ig, Ig
        dd = _tw_depth(h, r, d, s, "bottom" if region == "pos" else "top", opts)  # type: ignore[arg-type]
        mcr = mcr_kNm(sec, mat.fr_MPa, region == "pos").value
        icr, _ = icr_mm4(B, dd, lay.area_per_m, n)
        return ie_branson(mcr, Ma, Ig, icr).value, Ig

    sD = qD / an.qu
    sDL = (qD + qL) / an.qu
    dD = panel_deflection_mm(an, inp.panel, sD, mat.Ec_MPa, ie_fn, Ig)
    dDL = panel_deflection_mm(an, inp.panel, sDL, mat.Ec_MPa, ie_fn, Ig)
    dL = max(dDL.delta_mm - dD.delta_mm, 0.0)
    psi = inp.loads.sustained_live_fraction
    lam = lambda_delta(0.0)
    after = lam.value * (dD.delta_mm + psi * dL) + dL
    L = max(an.ln.values())
    lims = deflection_limits(L, inp.use, inp.partitions)
    out = []
    lim, txt = lims["live"]
    out.append(ratio_check("slab.defl.live", "C.9.5.3.4, Tabla C.9.5(b)", f"Deflexión inmediata por carga viva en el centro del panel ({txt}, ln mayor)",
                           dL, lim, unit="mm", equation=f"δL = δ(D+L) − δ(D) = {dDL.delta_mm:.2f} − {dD.delta_mm:.2f} = {dL:.2f} ≤ {lim:.2f} mm"))
    if "after" in lims:
        lim, txt = lims["after"]
        out.append(ratio_check("slab.defl.after", "C.9.5.2.5, Tabla C.9.5(b)", f"Deflexión después de los elementos no estructurales ({txt})",
                               after, lim, unit="mm",
                               equation=f"λΔ(δD + ψδL) + δL = {lam.value:.2f}·({dD.delta_mm:.2f} + {psi:.2f}·{dL:.2f}) + {dL:.2f} = {after:.2f} ≤ {lim:.2f}"))
    trace = [TraceStep("Deflexión de panel (vigas cruzadas)", "C.9.5.3.4, C.9.5.2.3", f"D: {dD.equation}", f"D+L: {dDL.equation}")]
    warns = []
    if psi == 0.0 and "after" in lims:
        warns.append("Fracción sostenida de la carga viva = 0 (C.9.5.2.5): verifique la ocupación")
    return out, trace, warns


def _tw_outer(inp: TwoWaySlabInput) -> Direction:
    g = inp.panel
    return "x" if g.ln("x") <= g.ln("y") else "y"


def design_two_way(inp: TwoWaySlabInput, demands: DemandSet, opts: DesignOptions) -> tuple[float, TwoWayReinforcement]:
    mat = inp.materials
    g = inp.panel
    cands = _candidates(opts)
    levels.flat_slab_sfrs_guard(opts.dissipation, inp.column, g.has_beams)
    if inp.h_m is not None:
        h_list = [inp.h_m]
    else:
        hmin, _ = _hmin_two_way(inp)
        if inp.deflection == "compute":  # C.9.5.3.4: puede quedar < h_min si las flechas cumplen
            hmin = max(0.75 * hmin, 100.0)
        h0 = math.ceil(hmin / 1e3 / H_STEP_M - 1e-9) * H_STEP_M
        h_list = [round(h0 + i * H_STEP_M, 3) for i in range(int((H_MAX_M - h0) / H_STEP_M) + 1)]
    outer = _tw_outer(inp)
    last_err = ""
    for h_m in h_list:
        h = h_m * 1e3
        qD = inp.loads.gamma_kN_m3 * h_m + inp.loads.qD_super_kN_m2
        an = analyze_panel(g, qD, inp.loads.qL_kN_m2, inp.method)
        smax = s_max_flexure_two_way(h).value
        try:
            r = _tw_layers(inp, an, h, smax, cands, outer, opts, demands)
            r = replace(r, marks=detailing.two_way_marks(inp, an, r, h, lambda dd, ss, ll: _tw_depth(h, r, dd, ss, ll, opts)))
        except _NeedThicker:
            last_err = "flexión excede la capacidad de la sección"
            continue
        checks, _, _ = evaluate_two_way(inp, h_m, r, demands, opts, 1.0)
        if all(c.passes for c in checks if c.id not in NOT_H_FIXABLE):
            return h_m, r
        last_err = ", ".join(c.id for c in checks if not c.passes)
    raise ValueError(f"No se encontró espesor ≤ {h_list[-1]:.2f} m que cumpla ({last_err})")


def _tw_layers(inp: TwoWaySlabInput, an: PanelAnalysis, h: float, smax: float, cands: tuple[Bar, ...],
               outer: Direction, opts: DesignOptions, demands: DemandSet) -> TwoWayReinforcement:
    mat = inp.materials
    db_max = max(c.db_mm for c in cands)

    def d_of(d: Direction) -> float:
        b0 = cands[0]
        dd = h - _cover(opts, b0) - b0.db_mm / 2.0
        return dd - (db_max if d != outer else 0.0)  # estimación conservadora para la capa interior

    out: dict[str, StripBars] = {}
    sfrs_dmo = (inp.column is not None and inp.column.part_of_sfrs and not inp.panel.has_beams
                and opts.dissipation == "DMO")
    Msc = levels.seismic_support_moments(demands) if sfrs_dmo else {"x": 0.0, "y": 0.0}
    for d in ("x", "y"):
        dd = d_of(d)  # type: ignore[arg-type]
        for s in ("column", "middle"):
            sm = an.strip(d, s)  # type: ignore[arg-type]
            bottom = design_layer(sm.M_pos, dd, h, mat, smax, cands)
            ts = design_layer(sm.M_neg_start, dd, h, mat, smax, cands, required=False)
            te = design_layer(sm.M_neg_end, dd, h, mat, smax, cands, required=False)
            band = cont = None
            if sfrs_dmo and s == "column":
                if Msc[d] <= 0:
                    raise ValueError("DMO con losa-columna en el SRS: faltan momentos sísmicos de franja (C.21.3.6.1)")
                col = inp.column
                assert col is not None
                w = sm.width_m * 1e3
                M_cs = Msc[d] / sm.width_m
                need = as_required_rect(M_cs, B, dd, mat).value
                if math.isinf(need):
                    raise _NeedThicker()
                tops = [t for t in (ts, te) if t is not None]
                At = min((t.area_per_m for t in tops), default=0.0)
                if At < need:
                    lay = select_bar_spacing(max(need, rho_temperature(mat.fy_MPa) * B * h), smax, cands)
                    ts = lay if ts is None or ts.area_per_m < lay.area_per_m else ts
                    te = lay if te is None or te.area_per_m < lay.area_per_m else te
                At = min(t.area_per_m for t in (ts, te) if t is not None)
                c2 = (col.c2_m if d == "x" else col.c1_m) * 1e3
                be = min(c2 + 3.0 * h, w)
                b1 = (col.c1_m if d == "x" else col.c2_m) * 1e3 + dd
                b2 = c2 + dd
                gf = gamma_f(b1, b2)
                band_need = as_required_rect(gf * Msc[d] * 1000.0 / be, B, dd, mat).value
                if math.isinf(band_need):
                    raise _NeedThicker()
                Ax = max(At * (w - be) / be - At, band_need - At, 0.0)
                if Ax > 1e-6:
                    band = select_bar_spacing(Ax, smax, cands, s_min_mm=75.0)
                Ax_prov = band.area_per_m if band else 0.0
                total = (At + Ax_prov) * be / 1e3 + At * (w - be) / 1e3  # mm²
                cont = select_bar_spacing(0.25 * total / (w / 1e3), 450.0, cands)
            out[f"{d}_{s}"] = StripBars(bottom=bottom, top_start=ts, top_end=te, band_top=band, top_continuous=cont)  # type: ignore[arg-type]
    return TwoWayReinforcement(outer=outer, **out)  # type: ignore[arg-type]


# --------------------------------------------------------------------------- módulo


class SlabModule:
    element_type = ElementType.SLAB
    code = "NSR-10"
    version = VERSION

    def _result(self, inp, h_m: float, r, demands: DemandSet, opts: DesignOptions, design: bool) -> DesignResult:
        if isinstance(inp, OneWaySlabInput):
            checks, trace, warns = evaluate_one_way(inp, h_m, r, demands, opts, opts.umbral_cd)
        else:
            checks, trace, warns = evaluate_two_way(inp, h_m, r, demands, opts, opts.umbral_cd)
        checks = govern(checks)
        trace.insert(0, TraceStep("Nivel de disipación", "A.3.1, regla 6 del contrato", str(opts.dissipation),
                                  "matriz §12.2 de la metodología 05"))
        cks = tuple(checks)
        reinf = SlabDesign(h_m, r) if design else r
        return DesignResult(ElementType.SLAB, VERSION, DesignResult.status_from(cks, tuple(warns)), cks,
                            reinforcement=reinf, warnings=tuple(warns), trace=tuple(trace))

    def design(self, inp: OneWaySlabInput | TwoWaySlabInput, demands: DemandSet, opts: DesignOptions) -> DesignResult:
        if isinstance(inp, OneWaySlabInput):
            h_m, r = design_one_way(inp, demands, opts)
        elif isinstance(inp, TwoWaySlabInput):
            h_m, r = design_two_way(inp, demands, opts)
        else:
            raise TypeError(f"Entrada de losa no reconocida: {type(inp).__name__}")
        return self._result(inp, h_m, r, demands, opts, True)

    def check(self, inp: OneWaySlabInput | TwoWaySlabInput, provided: OneWayReinforcement | TwoWayReinforcement,
              demands: DemandSet, opts: DesignOptions) -> DesignResult:
        if inp.h_m is None:
            raise ValueError("check() requiere el espesor h_m de la losa")
        if isinstance(inp, OneWaySlabInput) != isinstance(provided, OneWayReinforcement):
            raise TypeError("El refuerzo no corresponde al tipo de losa")
        return self._result(inp, inp.h_m, provided, demands, opts, False)


SLAB_MODULE = SlabModule()

__all__ = ["SLAB_MODULE", "VERSION", "SlabModule", "FlatSlabColumn"]
