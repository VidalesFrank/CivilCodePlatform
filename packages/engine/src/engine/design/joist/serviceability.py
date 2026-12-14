"""h_min y deflexiones de nervios — NSR-10 C.9.5.2 (Tabla C.9.5(a) columna "nervadas", Tabla C.9.5(b)).

Deflexión: curvatura M/(Ec·Ie) integrada numéricamente a lo largo del eje con los momentos de
SERVICIO de ETABS (corrección frente a ARCO: Ie con Ma de servicio, As colocado, λΔ solo sobre
la carga sostenida). Ie por región de signo (C.9.5.2.4: promedio implícito al integrar):
M+ con sección T (ala comprimida) y As inferior; M− con alma bw comprimida y As superior.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..common.checks import min_check
from ..common.materials import Materials
from ..common.rebar import bar
from ..slab.serviceability import (
    GrossSection,
    deflection_from_curvature,
    deflection_limits,
    h_min_one_way,
    icr_mm4,
    ie_branson,
    lambda_delta,
    mcr_kNm,
)
from ..types import Check, DemandSet, TraceStep
from .demands import combo_series, interp
from .inputs import JoistGeometry, JoistInput, RibBars


def h_min_check(g: JoistGeometry, mat: Materials) -> tuple[Check, float]:
    hm = h_min_one_way(g.length_m, g.continuity, "ribbed", mat.fy_MPa)
    h = g.section.h_m * 1e3
    return min_check("joist.h_min", hm.clause, "Altura mínima sin cálculo de deflexiones", h, hm.value,
                     unit="mm", equation=f"h = {h:.0f} mm; {hm.equation} = {hm.value:.0f} mm"), hm.value


@dataclass(frozen=True)
class Deflections:
    live_mm: float
    after_mm: float
    lam: float
    trace: tuple[TraceStep, ...]


def compute_deflections(inp: JoistInput, demands: DemandSet, rib: RibBars, be_mm: float, d_pos: float,
                        d_neg: float) -> Deflections:
    g = inp.geometry
    sec = g.section
    mat = inp.materials
    if not inp.service_dead_combo or not inp.service_live_combo:
        raise ValueError("Deflexiones requeridas (C.9.5.2): faltan service_dead_combo y service_live_combo")
    xD, mD, _ = combo_series(demands, inp.service_dead_combo)
    xL, mL, _ = combo_series(demands, inp.service_live_combo)
    if len(xD) < 3:
        raise ValueError("Se requieren ≥ 3 estaciones de servicio para calcular deflexiones")
    mL_on = [interp(xL, mL, x) for x in xD]
    mDL = [a + b for a, b in zip(mD, mL_on)]
    bw, h, hf = sec.bw_m * 1e3, sec.h_m * 1e3, sec.tf_m * 1e3
    gs = GrossSection(bw, h, be_mm if g.is_T else None, hf if g.is_T else 0.0)
    Ec = mat.Ec_MPa
    n = mat.Es_MPa / Ec
    fr = mat.fr_MPa
    As_top = min(x for x in (rib.As_top_i, rib.As_top_j) if x > 0) if (rib.As_top_i or rib.As_top_j) else 0.0
    As_bot = rib.As_bottom
    mcr_p = mcr_kNm(gs, fr, tension_bottom=True).value
    mcr_n = mcr_kNm(gs, fr, tension_bottom=False).value
    icr_p = icr_mm4(be_mm if g.is_T else bw, d_pos, As_bot, n, bw_mm=bw, hf_mm=hf if g.is_T else 0.0)[0] if As_bot else gs.Ig
    icr_n = icr_mm4(bw, d_neg, As_top, n)[0] if As_top else gs.Ig
    trace: list[TraceStep] = []

    def deflection(ms: list[float], label: str) -> float:
        Ma_p = max([m for m in ms if m > 0], default=0.0)
        Ma_n = max([-m for m in ms if m < 0], default=0.0)
        Ie_p = ie_branson(mcr_p, Ma_p, gs.Ig, icr_p).value
        Ie_n = ie_branson(mcr_n, Ma_n, gs.Ig, icr_n).value
        kap = [m * 1e9 / (Ec * (Ie_p if m >= 0 else Ie_n)) for m in ms]
        y = deflection_from_curvature(xD, kap, cantilever=g.cantilever)
        dmax = max(y, key=abs) * 1e3
        trace.append(TraceStep(f"Deflexión inmediata ({label})", "C.9.5.2.3-4",
                               f"Ma+ = {Ma_p:.2f}, Ma− = {Ma_n:.2f} kN·m; Ie+ = {Ie_p:.4g}, Ie− = {Ie_n:.4g} mm⁴; "
                               f"Ig = {gs.Ig:.4g}, Mcr+ = {mcr_p:.2f}, Mcr− = {mcr_n:.2f}",
                               f"δ = {dmax:.2f} mm"))
        return dmax

    dD = deflection(mD, "D")
    dDL = deflection(mDL, "D+L")
    dL = dDL - dD
    psi = inp.sustained_live_fraction
    d_sus = dD + psi * dL
    if g.cantilever:  # compresión abajo en el empotramiento
        rho_p = rib.As_bottom / (bw * d_neg)
    else:  # compresión arriba en el centro del vano: barras superiores continuas
        top_bars = [bar(k) for k in (*rib.top_i, *rib.top_j)]
        a_top = min((b.area_mm2 for b in top_bars), default=0.0)
        rho_p = rib.top_continuous * a_top / (bw * d_pos)
    lam = lambda_delta(rho_p).value
    after = lam * d_sus + dL
    trace.append(TraceStep("Deflexión diferida + viva", "C.9.5.2.5, Tabla C.9.5(b)",
                           f"δL = {dL:.2f}; δsost = δD + {psi:.2f}·δL = {d_sus:.2f}; λΔ = {lam:.3f} (ρ' = {rho_p:.5f})",
                           f"δ_después = λΔ·δsost + δL = {after:.2f} mm"))
    return Deflections(dL, after, lam, tuple(trace))


def deflection_checks(inp: JoistInput, defl: Deflections) -> list[Check]:
    from ..common.checks import ratio_check

    L = inp.geometry.length_m
    lims = deflection_limits(L, inp.use, inp.partitions)
    out = []
    lim, desc = lims["live"]
    out.append(ratio_check("joist.defl.live", "C.9.5.2, Tabla C.9.5(b)", f"Deflexión inmediata por viva ≤ {desc}",
                           abs(defl.live_mm) / lim, 1.0, equation=f"δL = {defl.live_mm:.2f} ≤ {lim:.2f} mm"))
    if "after" in lims:
        lim, desc = lims["after"]
        out.append(ratio_check("joist.defl.after", "C.9.5.2.5, Tabla C.9.5(b)",
                               f"Deflexión después de unir elementos no estructurales ≤ {desc}",
                               abs(defl.after_mm) / lim, 1.0, equation=f"δ = {defl.after_mm:.2f} ≤ {lim:.2f} mm"))
    return out


# --------------------------------------------------------------------------- panel en dos direcciones


def panel_deflection_checks(inp, an, info) -> tuple[list[Check], list[TraceStep], list[str]]:
    """Deflexión del centro del panel nervado por vigas cruzadas (slab.twoway_deflection).

    info[(dir, franja)] = (bw, h, hf, be, s_m, rib, d_b, d_ti, d_tj) en mm (s_m en m).
    Ie por nervio (T con ala comprimida para M+, alma bw con As superior para M−) dividido
    por la separación ⇒ por metro. Ma por nervio = Ma por metro × s. Momentos de servicio
    = momentos mayorados × q_servicio/qu (análisis lineal).
    """
    from ..common.checks import ratio_check
    from ..slab.twoway_deflection import panel_deflection_mm

    mat = inp.materials
    Ec = mat.Ec_MPa
    n = mat.Es_MPa / Ec
    fr = mat.fr_MPa

    def ie_fn(d: str, strip: str, region: str, Ma_m: float) -> tuple[float, float]:
        bw, h, hf, be, sp, rib, d_b, d_ti, d_tj = info[(d, strip)]
        gs = GrossSection(bw, h, be, hf)
        Ma = Ma_m * sp
        if region == "pos":
            mcr = mcr_kNm(gs, fr, tension_bottom=True).value
            As = rib.As_bottom
            icr = icr_mm4(be or bw, d_b, As, n, bw_mm=bw, hf_mm=hf if be else 0.0)[0] if As else gs.Ig
        else:
            mcr = mcr_kNm(gs, fr, tension_bottom=False).value
            As, dd = (rib.As_top_i, d_ti) if region == "start" else (rib.As_top_j, d_tj)
            icr = icr_mm4(bw, dd, As, n)[0] if As else gs.Ig
        Ie = ie_branson(mcr, Ma, gs.Ig, icr).value
        return Ie / sp, gs.Ig / sp

    from .designer import panel_self_weight

    w, _ = panel_self_weight(inp)
    qD = w + inp.qD_super
    qL = inp.qL
    Is = info[("x", "middle")]
    gs_x = GrossSection(Is[0], Is[1], Is[3], Is[2])
    Is_m = gs_x.Ig / Is[4]
    dD = panel_deflection_mm(an, inp.panel, qD / an.qu, Ec, ie_fn, Is_m)
    dDL = panel_deflection_mm(an, inp.panel, (qD + qL) / an.qu, Ec, ie_fn, Is_m)
    dL = max(dDL.delta_mm - dD.delta_mm, 0.0)
    psi = inp.sustained_live_fraction
    lam = lambda_delta(0.0).value  # ρ' = 0: sin acero de compresión continuo en el centro del vano
    after = lam * (dD.delta_mm + psi * dL) + dL
    ln = max(an.ln["x"], an.ln["y"])
    lims = deflection_limits(ln, inp.use, inp.partitions)
    out: list[Check] = []
    lim, desc = lims["live"]
    out.append(ratio_check("joist.panel.defl.live", "C.9.5.3.4, Tabla C.9.5(b)",
                           f"Deflexión inmediata por viva del panel ≤ {desc}", dL / lim, 1.0,
                           equation=f"δL = δ(D+L) − δ(D) = {dDL.delta_mm:.2f} − {dD.delta_mm:.2f} = {dL:.2f} ≤ {lim:.2f} mm"))
    if "after" in lims:
        lim, desc = lims["after"]
        out.append(ratio_check("joist.panel.defl.after", "C.9.5.2.5, C.9.5.3.4, Tabla C.9.5(b)",
                               f"Deflexión después de unir elementos no estructurales ≤ {desc}", after / lim, 1.0,
                               equation=f"λΔ·(δD + ψδL) + δL = {lam:.2f}·({dD.delta_mm:.2f} + {psi:.2f}·{dL:.2f}) + {dL:.2f} = {after:.2f} ≤ {lim:.2f} mm"))
    trace = [TraceStep("Deflexión del panel (vigas cruzadas)", "C.9.5.3.4, C.9.5.2.3",
                       f"D: {dD.equation}; D+L: {dDL.equation}", f"ln (luz larga) = {ln:.3f} m")]
    warns = []
    if psi == 0.0 and "after" in lims:
        warns.append("Fracción sostenida de la carga viva = 0 (C.9.5.2.5): verifique la ocupación")
    return out, trace, warns
