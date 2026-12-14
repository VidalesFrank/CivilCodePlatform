"""design() / check() de escaleras — NSR-10 B.2.4, C.7.6.5, C.7.12, C.9.5, C.10, C.11, C.21.13.

Modelo: losa de ancho b, un vano sobre la proyección horizontal con carga uniforme a trozos
(descanso inferior / tramo inclinado / descanso superior). Combinaciones 1.4D y 1.2D+1.6L
(B.2.4.2) en envolvente.

Correcciones frente a ARCO (ver metodología §3.3):
- Peso de peldaños γ·R/2 incluido (ARCO lo omitía).
- Ie con momento de SERVICIO (C.9.5.2.3), As COLOCADO, λΔ = ξ/(1 + 50ρ') solo sobre la carga
  sostenida y combinación de la Tabla C.9.5(b) (ARCO: Ie con Mu y δLP = 2·δ(D+L)).
- As,min de losa C.10.5.4 (= retracción C.7.12.2.1, sobre área bruta) y s ≤ min(3h, 450).
- Retracción con 0.0018·420/fy si fy > 420; s ≤ min(5h, 450).
- Cortante a d de la cara (C.11.1.3.1) contra UMBRAL_CD; C/D con φMn del refuerzo colocado.
- `s = A_b·b/As` para cualquier ancho b (ARCO suponía b = 1 m).

design(): si h no viene dado, arranca en h_min (Tabla C.9.5(a), longitud desarrollada)
redondeado a 10 mm y sube de 10 en 10 mm hasta que TODAS las verificaciones cumplan con
C/D ≥ 1.0 (sin la tolerancia del umbral); en cada h escoge la barra @ s de menor área.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace

from ..common.checks import cd_check, min_check, ratio_check
from ..common.flexure import as_required_rect, phi_mn_rect, rho_temperature
from ..common.materials import EPS_CU, Materials
from ..common.phi import PHI_SHEAR
from ..common.rebar import Bar, bar, bars
from ..common.shear import vc_simple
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
from ..slab.strips import (
    BarSpacing,
    as_temperature_per_m,
    s_max_flexure_one_way,
    s_max_temperature,
    select_bar_spacing,
)
from ..types import Check, DemandSet, DesignOptions, DesignResult, ElementType, TraceStep
from . import detailing, levels
from .analysis import BeamResult, solve
from .inputs import StairDesign, StairInput, StairReinforcement
from .loads import COMBOS, Segment, segments

VERSION = "0.1.0"
DEFAULT_BARS = ("#3", "#4", "#5", "#6")
DEFAULT_COVER_MM = 20.0  # C.7.7.1 (c): losas no expuestas, barras #11 y menores
H_STEP_MM = 10.0
H_MAX_MM = 400.0
EPS_T_MIN = 0.004  # C.10.3.5


def _cover(opts: DesignOptions) -> float:
    return opts.clear_cover_mm if opts.clear_cover_mm is not None else DEFAULT_COVER_MM


def _d(h_mm: float, cover: float, lay: BarSpacing) -> float:
    return h_mm - cover - bar(lay.bar).db_mm / 2.0


# --------------------------------------------------------------------------- análisis


@dataclass(frozen=True)
class Analysis:
    h_m: float
    segs: tuple[Segment, ...]
    factored: dict[str, BeamResult]
    w_eq: dict[str, float]  # carga uniforme equivalente mayorada por combinación (kN/m)
    trace: tuple[TraceStep, ...]


def analyze(inp: StairInput, h_m: float) -> Analysis:
    segs, tr = segments(inp, h_m)
    fs, fe = inp.start == "fixed", inp.end == "fixed"
    L = inp.geometry.span_m
    res: dict[str, BeamResult] = {}
    weq: dict[str, float] = {}
    for name, kD, kL in COMBOS:
        w = {s.name: kD * s.D + kL * s.L for s in segs}
        res[name] = r = solve(segs, w, fs, fe)
        weq[name] = sum(w[s.name] * s.length for s in segs) / L
        tr.append(TraceStep(
            f"Análisis {name}", "B.2.4.2",
            "wu = " + ", ".join(f"{s.name}: {w[s.name]:.3f}" for s in segs) + " kN/m",
            f"RA = {r.R_A:.2f} kN, RB = {r.R_B:.2f} kN, M+max = {r.M_pos_max:.2f} kN·m en x = {r.x_pos_max:.3f} m, "
            f"MA = {r.MA:.2f}, MB = {r.MB:.2f} kN·m"))
    return Analysis(h_m, tuple(segs), res, weq, tuple(tr))


def _max_combo(values: dict[str, float]) -> tuple[float, str]:
    name = max(values, key=lambda k: values[k])
    return values[name], name


def mu_pos(an: Analysis) -> tuple[float, str]:
    return _max_combo({k: r.M_pos_max for k, r in an.factored.items()})


def mu_neg(an: Analysis, inp: StairInput, which: str) -> tuple[float, str, str]:
    """(Mu−, combo, cláusula) en el extremo 'start' o 'end'."""
    cond = inp.start if which == "start" else inp.end
    L = inp.geometry.span_m
    if cond == "fixed":
        v, c = _max_combo({k: -(r.MA if which == "start" else r.MB) for k, r in an.factored.items()})
        return max(v, 0.0), c, "C.8.3 (compatibilidad, EI constante)"
    if cond == "integral":
        v, c = _max_combo({k: w * L**2 / 24.0 for k, w in an.w_eq.items()})
        return v, c, "C.8.3.3 (analogía: borde integral con viga, wu·ln²/24)"
    return 0.0, "", ""


def vu_at_d(an: Analysis, d_m: float) -> tuple[float, str]:
    """C.11.1.3.1: Vu a d de la cara de cada apoyo (el mayor de los dos extremos)."""
    vals = {}
    for k, r in an.factored.items():
        vals[k] = max(abs(r.V_at(d_m)), abs(r.V_at(r.L - d_m)))
    return _max_combo(vals)


# --------------------------------------------------------------------------- deflexiones


@dataclass(frozen=True)
class Deflection:
    Ec: float
    Ig: float
    Mcr: float
    Icr_pos: float
    Ma_D: float  # momento positivo máximo de SERVICIO (D)
    Ma_DL: float  # momento positivo máximo de SERVICIO (D+L)
    Ie_D: float
    Ie_DL: float
    delta_D: float  # mm
    delta_DL: float
    delta_L: float
    delta_sus: float
    lam: float
    delta_after: float
    limits: dict[str, tuple[float, str]]


def deflections(inp: StairInput, an: Analysis, r: StairReinforcement, cover: float) -> Deflection:
    mat = inp.materials
    g = inp.geometry
    b_mm, h_mm = g.b_m * 1e3, an.h_m * 1e3
    sec = GrossSection(b_mm, h_mm)
    Ec = mat.Ec_MPa
    n = mat.Es_MPa / Ec
    Mcr = mcr_kNm(sec, mat.fr_MPa, True).value
    Icr_pos, _ = icr_mm4(b_mm, _d(h_mm, cover, r.bottom), r.bottom.area_in(b_mm), n)
    tops = [t for t in (r.top_start, r.top_end) if t is not None]
    if tops:
        t = min(tops, key=lambda x: x.area_per_m)
        Icr_neg, _ = icr_mm4(b_mm, _d(h_mm, cover, t), t.area_in(b_mm), n)
    else:
        Icr_neg = Icr_pos  # sin acero superior: aproximación (el chequeo de flexión negativa falla)
    fs, fe = inp.start == "fixed", inp.end == "fixed"

    def state(kL: float) -> tuple[float, float, float]:
        w = {s.name: s.D + kL * s.L for s in an.segs}
        res = solve(an.segs, w, fs, fe)
        Ma_pos = res.M_pos_max
        Ma_neg = max(-res.MA, -res.MB, 0.0)
        Ie_p = ie_branson(Mcr, Ma_pos, sec.Ig, Icr_pos).value
        Ie_n = ie_branson(Mcr, Ma_neg, sec.Ig, Icr_neg).value
        kap = [m * 1e6 / (Ec * (Ie_p if m >= 0 else Ie_n)) * 1e3 for m in res.M]
        delta = max(deflection_from_curvature(res.xs, kap)) * 1e3
        return delta, Ma_pos, Ie_p

    dD, MaD, IeD = state(0.0)
    dDL, MaDL, IeDL = state(1.0)
    dL = max(dDL - dD, 0.0)
    psi = inp.sustained_live_fraction
    dsus = dD + psi * dL
    lam = lambda_delta(0.0).value  # sin acero a compresión en el centro de la luz: ρ' = 0
    dafter = lam * dsus + dL
    lim = deflection_limits(g.span_m, inp.use, inp.partitions)
    return Deflection(Ec, sec.Ig, Mcr, Icr_pos, MaD, MaDL, IeD, IeDL, dD, dDL, dL, dsus, lam, dafter, lim)


# --------------------------------------------------------------------------- verificaciones


def _eps_t(As: float, b_mm: float, d_mm: float, mat: Materials) -> float:
    c = As * mat.fy_MPa / (0.85 * mat.fc_MPa * b_mm) / mat.beta1
    return EPS_CU * (d_mm - c) / c if c > 0 else math.inf


def evaluate(inp: StairInput, h_m: float, r: StairReinforcement, demands: DemandSet | None,
             opts: DesignOptions) -> tuple[list[Check], list[str], list[TraceStep]]:
    mat = inp.materials
    g = inp.geometry
    cover = _cover(opts)
    umbral = opts.umbral_cd
    b_mm, h_mm = g.b_m * 1e3, h_m * 1e3
    an = analyze(inp, h_m)
    checks: list[Check] = []
    warnings: list[str] = []
    trace = list(an.trace)
    As_temp = rho_temperature(mat.fy_MPa) * b_mm * h_mm  # C.10.5.4 / C.7.12.2.1 (área bruta)

    def layer_checks(lay: BarSpacing, tag: str, Mu: float, combo: str, clause_m: str, cid: str) -> None:
        d = _d(h_mm, cover, lay)
        As = lay.area_in(b_mm)
        cap = phi_mn_rect(As, b_mm, d, mat)
        checks.append(cd_check(cid, f"C.10.2, C.9.3.2, {clause_m}".rstrip(", "), f"Flexión {tag}",
                               cap.value, Mu, umbral=umbral, unit="kN·m", combo=combo,
                               equation=f"{lay.label}: As = {As:.0f} mm², d = {d:.1f} mm; {cap.equation}"))
        sfx = "" if tag == "positiva" else f".top.{cid.rsplit('.', 1)[-1]}"
        checks.append(min_check(f"stair.as_min{sfx}", "C.10.5.4, C.7.12.2.1",
                                f"As mínimo de losa ({tag})", As, As_temp, unit="mm²",
                                equation=f"As,min = ρ·b·h = {rho_temperature(mat.fy_MPa):.4f}·{b_mm:.0f}·{h_mm:.0f} = {As_temp:.0f} mm²"))
        eps = _eps_t(As, b_mm, d, mat)
        checks.append(ratio_check(f"stair.eps_t{sfx}", "C.10.3.5", f"εt ≥ 0.004 ({tag})",
                                  EPS_T_MIN / eps if eps > 0 else math.inf, 1.0,
                                  equation=f"εt = {eps:.4f} ≥ 0.004"))
        smax = s_max_flexure_one_way(h_mm)
        checks.append(ratio_check(f"stair.s_max.flex{sfx}", smax.clause, f"Separación máxima refuerzo principal ({tag})",
                                  lay.s_mm, smax.value, unit="mm", equation=f"s = {lay.s_mm:.0f} mm; {smax.equation} = {smax.value:.0f} mm"))

    Mp, cp = mu_pos(an)
    layer_checks(r.bottom, "positiva", Mp, cp, "", "stair.flex.pos")
    for which, top in (("start", r.top_start), ("end", r.top_end)):
        Mn, cn, cl = mu_neg(an, inp, which)
        if Mn <= 0:
            continue
        if top is None:
            checks.append(cd_check(f"stair.flex.neg.{which}", f"C.10.2, {cl}", f"Flexión negativa ({which}) sin acero superior",
                                   0.0, Mn, umbral=umbral, unit="kN·m", combo=cn))
        else:
            layer_checks(top, f"negativa {which}", Mn, cn, cl, f"stair.flex.neg.{which}")
        if (inp.start if which == "start" else inp.end) == "integral":
            warnings.append(f"Apoyo '{which}' integral: analizado articulado; acero superior para wu·ln²/24 (analogía C.8.3.3)")

    # Cortante: losa sin estribos (C.11.4.6.1(a)), Vu a d de la cara
    d_v = _d(h_mm, cover, r.bottom)
    Vu, cv = vu_at_d(an, d_v / 1e3)
    Vc = vc_simple(b_mm, d_v, mat)
    checks.append(cd_check("stair.shear", "C.11.1.3.1, C.11.2.1.1, C.9.3.2.3", "Cortante a d de la cara (sin estribos)",
                           PHI_SHEAR * Vc.value, Vu, umbral=umbral, unit="kN", combo=cv,
                           equation=f"φVc = 0.75·{Vc.equation} = {PHI_SHEAR * Vc.value:.2f} kN; Vu(d = {d_v:.0f} mm) = {Vu:.2f} kN",
                           note="Cortante de la proyección horizontal (conservador: V⊥ = V·cosθ en el tramo)"))

    # Retracción y temperatura (transversal)
    At = r.transverse.area_in(b_mm)
    checks.append(min_check("stair.temp", "C.7.12.2.1", "Refuerzo de retracción y temperatura (transversal)",
                            At, As_temp, unit="mm²",
                            equation=f"{r.transverse.label}: {At:.0f} mm² ≥ ρ·b·h = {As_temp:.0f} mm²"))
    st = s_max_temperature(h_mm)
    checks.append(ratio_check("stair.s_max.temp", st.clause, "Separación máxima de retracción y temperatura",
                              r.transverse.s_mm, st.value, unit="mm", equation=f"s = {r.transverse.s_mm:.0f} mm; {st.equation} = {st.value:.0f} mm"))

    # h_min (informativo: siempre se calculan deflexiones, C.9.5.2.2)
    nfix = (inp.start == "fixed") + (inp.end == "fixed")
    sup = {0: "simple", 1: "one_end", 2: "both_ends"}[nfix]
    hm = h_min_one_way(g.developed_m, sup, "solid", mat.fy_MPa)  # type: ignore[arg-type]
    c = ratio_check("stair.h_min", hm.clause, "Espesor mínimo (longitud desarrollada)", hm.value, h_mm,
                    unit="mm", equation=f"{hm.equation} = {hm.value:.0f} mm ≤ h = {h_mm:.0f} mm",
                    note="Informativo: las deflexiones se calculan explícitamente (C.9.5.2.2)")
    if not c.passes:
        warnings.append(f"h = {h_mm:.0f} mm < h_min = {hm.value:.0f} mm (Tabla C.9.5(a)); se acepta por deflexión calculada")
        c = replace(c, passes=True)
    checks.append(c)

    # Deflexiones
    df = deflections(inp, an, r, cover)
    if inp.sustained_live_fraction == 0.0:
        warnings.append("Fracción sostenida de la carga viva = 0: verifique (C.9.5.2.5)")
    lim, desc = df.limits["live"]
    checks.append(ratio_check("stair.defl.live", "C.9.5.2.3, Tabla C.9.5(b)", f"Deflexión inmediata por viva ≤ {desc}",
                              df.delta_L, lim, unit="mm",
                              equation=f"δL = δ(D+L) − δD = {df.delta_DL:.2f} − {df.delta_D:.2f} = {df.delta_L:.2f} mm ≤ {lim:.2f}"))
    if "after" in df.limits:
        lim, desc = df.limits["after"]
        checks.append(ratio_check("stair.defl.after", "C.9.5.2.5, Tabla C.9.5(b)",
                                  f"Deflexión después de unir elementos no estructurales ≤ {desc}",
                                  df.delta_after, lim, unit="mm",
                                  equation=f"λΔ·δsus + δL = {df.lam:.2f}·{df.delta_sus:.2f} + {df.delta_L:.2f} = {df.delta_after:.2f} mm ≤ {lim:.2f}"))
    trace.append(TraceStep("Deflexiones (momentos de SERVICIO)", "C.9.5.2.3",
                           f"Mcr = {df.Mcr:.2f} kN·m, Ig = {df.Ig:.4g}, Icr = {df.Icr_pos:.4g} mm⁴; "
                           f"Ma(D) = {df.Ma_D:.2f}, Ma(D+L) = {df.Ma_DL:.2f} kN·m",
                           f"Ie(D) = {df.Ie_D:.4g}, Ie(D+L) = {df.Ie_DL:.4g} mm⁴; δD = {df.delta_D:.2f}, δL = {df.delta_L:.2f} mm"))

    # Despiece: anclaje en apoyos simples (C.12.11.3) y marcas (C.12.10–C.12.12)
    checks += detailing.anchorage_checks(inp, an, r, h_mm, cover)
    if r.marks is None:
        warnings.append("Despiece no verificado: el refuerzo no trae marcas (C.12.10–C.12.12)")
    else:
        checks += detailing.cutoff_checks(inp, an, r, h_mm, cover)
        trace.append(TraceStep("Despiece", "C.12.10–C.12.12",
                               "; ".join(f"{m.mark}: {m.bar} {m.quantity} [{m.x_from_m:.2f}, {m.x_to_m:.2f}] m" for m in r.marks),
                               "x desde la cara del apoyo inicial"))

    # Nivel de disipación
    As_long = r.bottom.area_in(b_mm) + max((t.area_in(b_mm) for t in (r.top_start, r.top_end) if t), default=0.0)
    lc, lw, lt = levels.level_checks(opts.dissipation, inp, demands, h_mm=h_mm, As_long_mm2=As_long,
                                     mat=mat, umbral=umbral)
    checks += lc
    warnings += lw
    trace += lt
    return checks, warnings, trace


def _result(checks: list[Check], warnings: list[str], trace: list[TraceStep], reinf: object) -> DesignResult:
    w = tuple(dict.fromkeys(warnings))
    return DesignResult(ElementType.STAIR, VERSION, DesignResult.status_from(tuple(checks), w),
                        tuple(checks), reinf, w, tuple(trace))


# --------------------------------------------------------------------------- diseño


def _choose(Mu: float, As_min: float, h_mm: float, b_mm: float, cover: float, mat: Materials,
            cands: tuple[Bar, ...], s_max: float) -> BarSpacing | None:
    best: tuple[tuple[float, float, int], BarSpacing] | None = None
    for bb in cands:
        d = h_mm - cover - bb.db_mm / 2.0
        if d <= 0:
            continue
        As = as_required_rect(Mu, b_mm, d, mat).value if Mu > 0 else 0.0
        if math.isinf(As):
            continue
        req = max(As, As_min) * 1000.0 / b_mm
        try:
            lay = select_bar_spacing(req, s_max, (bb,))
        except ValueError:
            continue
        key = (round(lay.area_per_m, 6), -lay.s_mm, bb.number)
        if best is None or key < best[0]:
            best = (key, lay)
    return best[1] if best else None


def propose(inp: StairInput, h_m: float, opts: DesignOptions) -> StairReinforcement | None:
    mat = inp.materials
    cover = _cover(opts)
    b_mm, h_mm = inp.geometry.b_m * 1e3, h_m * 1e3
    cands = bars(opts.allowed_bars or DEFAULT_BARS)
    an = analyze(inp, h_m)
    As_min = rho_temperature(mat.fy_MPa) * b_mm * h_mm
    smax = s_max_flexure_one_way(h_mm).value
    bottom = _choose(mu_pos(an)[0], As_min, h_mm, b_mm, cover, mat, cands, smax)
    if bottom is None:
        return None
    double = bool(opts.company.get("stair_double_layer", False))  # [EMPRESA] E3, opt-in
    tops: dict[str, BarSpacing | None] = {}
    for which in ("start", "end"):
        Mn = mu_neg(an, inp, which)[0]
        if Mn > 0 or double:
            t = _choose(Mn, As_min if Mn > 0 else 0.5 * As_min, h_mm, b_mm, cover, mat, cands, smax)
            if t is None:
                return None
            tops[which] = t
        else:
            tops[which] = None
    try:
        tr = select_bar_spacing(as_temperature_per_m(h_mm, mat.fy_MPa).value, s_max_temperature(h_mm).value, cands)
    except ValueError:
        return None
    return StairReinforcement(bottom, tr, tops["start"], tops["end"])


class StairModule:
    element_type = ElementType.STAIR
    code = "NSR-10"
    version = VERSION

    def check(self, inp: StairInput, provided: StairReinforcement, demands: DemandSet | None,
              opts: DesignOptions) -> DesignResult:
        h = inp.geometry.h_m
        if h is None:
            raise ValueError("check() requiere el espesor h de la escalera")
        checks, warnings, trace = evaluate(inp, h, provided, demands, opts)
        return _result(checks, warnings, trace, StairDesign(h, provided))

    def design(self, inp: StairInput, demands: DemandSet | None, opts: DesignOptions) -> DesignResult:
        levels.split_demands(demands)  # valida el DemandSet antes de iterar
        g = inp.geometry
        if g.h_m is not None:
            hs = [g.h_m * 1e3]
        else:
            nfix = (inp.start == "fixed") + (inp.end == "fixed")
            sup = {0: "simple", 1: "one_end", 2: "both_ends"}[nfix]
            hmin = h_min_one_way(g.developed_m, sup, "solid", inp.materials.fy_MPa).value  # type: ignore[arg-type]
            h0 = math.ceil(hmin / H_STEP_MM - 1e-9) * H_STEP_MM
            hs = [h0 + i * H_STEP_MM for i in range(int((H_MAX_MM - h0) / H_STEP_MM) + 1)]
        strict = replace(opts, umbral_cd=1.0)
        for h_mm in hs:
            h_m = round(h_mm / 1e3, 6)
            reinf = propose(inp, h_m, opts)
            if reinf is None:
                continue
            reinf = replace(reinf, marks=detailing.make_marks(inp, analyze(inp, h_m), reinf, h_mm, _cover(opts)))
            checks, _, _ = evaluate(inp, h_m, reinf, demands, strict)
            if all(c.passes for c in checks):
                checks, warnings, trace = evaluate(inp, h_m, reinf, demands, opts)
                trace.insert(0, TraceStep("Diseño", "C.9.5.2.1", f"h escogido = {h_mm:.0f} mm",
                                          f"inferior {reinf.bottom.label}; transversal {reinf.transverse.label}"))
                if opts.company.get("stair_double_layer"):
                    warnings.append("[EMPRESA] E3: capa superior en ambos extremos por criterio de empresa")
                return _result(checks, warnings, trace, StairDesign(h_m, reinf))
        raise ValueError(f"No se encontró un diseño de escalera con h ≤ {H_MAX_MM:.0f} mm "
                         "(revise luces, cargas o barras permitidas)")


STAIR_MODULE = StairModule()
