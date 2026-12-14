"""design() / check() de muros de contención en voladizo — NSR-10 H.6 (estabilidad), B.2.4.2,
C.10, C.11, C.12, C.14.3, C.7.12.

El muro genera sus propias cargas (empujes, pesos, agua, sobrecarga, sismo): el DemandSet debe
llegar vacío (cargas externas sobre la corona no están implementadas ⇒ error, no se ignoran).

design():
1. Vástago: t_base del vástago desde t_top en pasos de 50 mm hasta que el cortante a d de la base
   cumpla sin estribos y la flexión sea controlada por tracción (ρ ≤ ρ(εt = 0.005)).
2. Losa de base: espesor desde max(300 mm, ldh del vástago + 75 + db) en pasos de 50 mm; para cada
   espesor, la planta (B, puntera, talón) de MENOR B que cumple todas las verificaciones de
   estabilidad estática y sísmica con sus FS exactos (sin umbral), respetando lindero (max_toe /
   max_heel); entre las de igual B, la de menor q_max/q_adm. Si ninguna cumple hasta
   B_max_over_H·H, se agrega llave de cortante (profundidad en pasos de 0.15 m).
3. Refuerzo por elemento (barra y separación múltiplo de 25 mm, ≥ 100 mm [EMPRESA]) de menor área
   que cumple flexión, mínimos y separaciones; ganchos en los extremos libres si el desarrollo
   recto no cabe; corte de la mitad de las barras del vástago si cumple C.12.10.
4. Si alguna verificación estructural no cumple con C/D ≥ 1.0 se aumenta el espesor de la base.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import replace

from ..common.cover import Exposure, Member, min_clear_cover_mm, min_clear_spacing_mm
from ..common.development import SpliceClass, ld_simplified, ldh, splice_tension
from ..common.flexure import as_required_rect, rho_max_flexure, rho_temperature
from ..common.materials import Materials
from ..common.phi import PHI_SHEAR
from ..common.rebar import Bar, bar, bars
from ..common.shear import vc_simple
from ..types import Check, DemandSet, DesignOptions, DesignResult, ElementType, TraceStep
from .analysis import (
    WallModel,
    UltimateState,
    heel_demand,
    key_demand,
    quick_stability,
    stability_case,
    stem_demand,
    toe_demand,
    b245_gamma_h,
    ultimate_combos,
    ultimate_state,
)
from .checks import (
    COVER_EARTH,
    anchorage_checks,
    element_demands,
    ldh_stem,
    stability_checks,
    stem_cutoff_height,
    structural_checks,
)
from .inputs import (
    BarSpacing,
    RetainingWallDesign,
    RetainingWallGeometry,
    RetainingWallInput,
    RetainingWallReinforcement,
    StabilityCase,
)
from .levels import WallRules, rules_for

VERSION = "0.1.0"
DEFAULT_BARS = ("#4", "#5", "#6", "#7", "#8")
S_MIN_MM = 100.0  # [EMPRESA] separación mínima de diseño
STEP_S_MM = 25.0


# --------------------------------------------------------------------------- análisis completo


def _seismic_active(inp: RetainingWallInput) -> bool:
    s = inp.seismic
    return s is not None and (s.kh > 0 or s.kv != 0)


def stability_cases(m: WallModel) -> list[StabilityCase]:
    out = [stability_case(m, seismic=False)]
    if _seismic_active(m.inp):
        out.append(stability_case(m, seismic=True))
    return out


def ultimate_states(m: WallModel, company: dict[str, object] | None = None) -> list[UltimateState]:
    return [ultimate_state(m, c) for c in ultimate_combos(_seismic_active(m.inp), b245_gamma_h(company))]


def _passes_design(c: Check) -> bool:
    if c.kind == "cd":
        return c.value >= max(c.limit, 1.0) - 1e-9
    return c.passes


def evaluate(inp: RetainingWallInput, g: RetainingWallGeometry, r: RetainingWallReinforcement, opts: DesignOptions,
             umbral: float) -> tuple[list[Check], list[str], WallModel, list[StabilityCase], object, object]:
    m = WallModel(inp, g)
    cases = stability_cases(m)
    checks, warns = stability_checks(m, cases)
    states = ultimate_states(m, opts.company)
    sc, env, dp = structural_checks(m, r, states, umbral, opts.clear_cover_mm, opts.aggregate_max_mm)
    return checks + sc, warns, m, cases, env, dp


def _govern(checks: list[Check]) -> list[Check]:
    def margin(c: Check) -> float:
        if c.kind == "cd":
            return c.value / c.limit if c.limit else c.value
        return c.limit / c.value if c.value else math.inf

    best: dict[str, Check] = {}
    for c in checks:
        if c.id not in best or margin(c) < margin(best[c.id]):
            best[c.id] = c
    return list(best.values())


def _trace(m: WallModel, cases: list[StabilityCase], rules: WallRules,
           company: dict[str, object] | None = None) -> list[TraceStep]:
    inp, co = m.inp, m.co
    tr = [TraceStep("Coeficiente de empuje", co.clause, f"K = {co.K:.4f}, δ = {co.delta_deg:.1f}°",
                    f"H virtual = {m.H:.3f} m")]
    s = inp.seismic
    if _seismic_active(inp) and s is not None:
        tr.append(TraceStep("Mononobe-Okabe", "H.6.8 (método de reconocida aceptación), H.5.2.5",
                            f"ψ = atan(kh/(1 − kv)) = atan({s.kh}/(1 − {s.kv})); KAE con δ = {co.delta_deg:.1f}°, "
                            f"β = {inp.backfill.beta_deg:.1f}°",
                            f"KAE = {m.kae:.4f}; ΔK = (1 − kv)·KAE − K = {m.dK():.4f}; ΔPae a "
                            f"{s.dPae_height_ratio}·H"))
    elif s is not None:
        tr.append(TraceStep("Sismo", "H.6", "kh = kv = 0 (decisión explícita)", "sin caso sísmico"))
    for c in cases:
        tr.append(TraceStep(f"Estabilidad — {c.name}", rules.stability,
                            f"N = {c.N_kN:.2f}, ΣH = {c.H_kN:.2f}, MR = {c.MR_kNm:.2f}, MO = {c.MO_kNm:.2f}",
                            f"FS_vol = {c.FS_overturning:.3f}, FS_desl = {c.FS_sliding:.3f}, e = {c.e_m:.4f} m, "
                            f"q_max = {c.q_max_kPa:.2f} kPa"))
    tr.append(TraceStep("Combinaciones mayoradas", rules.combos,
                        "; ".join(f"{c.name} [{c.clause}]"
                                  for c in ultimate_combos(_seismic_active(inp), b245_gamma_h(company))), ""))
    return tr


def _detail(m: WallModel, r: RetainingWallReinforcement, cases: list[StabilityCase], env, notes: list[str]
            ) -> RetainingWallDesign:
    mat = m.inp.materials
    b = bar(r.stem_back.bar)
    lap = splice_tension(ld_simplified(b, mat), SpliceClass.B).value
    return RetainingWallDesign(m.g, r, tuple(cases), tuple(element_demands(env, m.g.has_key)),
                               ldh_stem(r, mat).value, lap, tuple(notes))


def _result(inp: RetainingWallInput, g: RetainingWallGeometry, r: RetainingWallReinforcement, opts: DesignOptions,
            extra_warn: list[str], notes: list[str], extra_trace: list[TraceStep]) -> DesignResult:
    rules = rules_for(opts.dissipation)
    checks, warns, m, cases, env, _ = evaluate(inp, g, r, opts, opts.umbral_cd)
    checks = _govern(checks)
    warns = list(dict.fromkeys(warns + extra_warn + _input_warnings(inp)))
    tr = extra_trace + _trace(m, cases, rules, opts.company)
    return DesignResult(ElementType.RETAINING_WALL, VERSION, DesignResult.status_from(tuple(checks), tuple(warns)),
                        tuple(checks), _detail(m, r, cases, env, notes), tuple(warns), tuple(tr))


def _input_warnings(inp: RetainingWallInput) -> list[str]:
    w = ["Estabilidad global (falla profunda) no verificada: corresponde al estudio geotécnico (H.6)."]
    if inp.seismic is not None and not _seismic_active(inp):
        w.append("kh = kv = 0: sin caso sísmico por decisión explícita del ingeniero.")
    return w


def _check_demands(demands: DemandSet) -> None:
    if demands.demands:
        raise ValueError("El muro de contención genera sus propias cargas: el DemandSet debe ir vacío "
                         "(cargas externas sobre la corona no implementadas)")


# --------------------------------------------------------------------------- selección de barras


def _cands(opts: DesignOptions) -> tuple[Bar, ...]:
    return bars(opts.allowed_bars if opts.allowed_bars is not None else DEFAULT_BARS)


def pick(cands: tuple[Bar, ...], need: Callable[[Bar], float], s_max: Callable[[Bar], float], agg: float
         ) -> BarSpacing | None:
    """Barra y separación de menor As/m que cumple As ≥ need(bar) y s ≤ s_max(bar)."""
    best: tuple[float, int, BarSpacing] | None = None
    for b in cands:
        req = need(b)
        if not math.isfinite(req):
            continue
        s = min(b.area_mm2 * 1000.0 / req if req > 0 else math.inf, s_max(b))
        s = math.floor(s / STEP_S_MM + 1e-9) * STEP_S_MM
        if s < max(S_MIN_MM, b.db_mm + min_clear_spacing_mm(b, agg)):
            continue
        bs = BarSpacing(b.label, s)
        key = (bs.As_mm2_m, b.number)
        if best is None or key < (best[0], best[1]):
            best = (bs.As_mm2_m, b.number, bs)
    return best[2] if best else None


def _crack_smax(mat: Materials, cover: float) -> float:
    fs = 2.0 / 3.0 * mat.fy_MPa
    return min(380.0 * 280.0 / fs - 2.5 * cover, 300.0 * 280.0 / fs)


def select_reinforcement(m: WallModel, opts: DesignOptions) -> RetainingWallReinforcement | None:
    g, mat = m.g, m.inp.materials
    cands = _cands(opts)
    agg = opts.aggregate_max_mm
    states = ultimate_states(m, opts.company)
    if any(not st.bp.stable for st in states):
        return None
    ov = opts.clear_cover_mm
    t_mm, ts_mm = g.t_stem_base_m * 1e3, g.t_base_m * 1e3
    rt = rho_temperature(mat.fy_MPa)

    def cov(b: Bar) -> float:
        return max(min_clear_cover_mm(Exposure.EXPOSED, Member.SLAB_WALL_JOIST, b), ov or 0.0)

    def rv(b: Bar) -> float:
        return 0.0012 if (b.number <= 5 and mat.fy_MPa >= 420) else 0.0015

    def rh(b: Bar) -> float:
        return 0.0020 if (b.number <= 5 and mat.fy_MPa >= 420) else 0.0025

    Mst = max(abs(stem_demand(m, st.combo, g.H_stem_m)[0]) for st in states)

    def need_stem(b: Bar) -> float:
        d = t_mm - cov(b) - b.db_mm / 2.0
        return max(as_required_rect(Mst, 1000.0, d, mat).value, rv(b) * 1000.0 * t_mm / 2.0)

    s_wall = min(3.0 * t_mm, 450.0)
    stem_back = pick(cands, need_stem, lambda b: min(s_wall, _crack_smax(mat, cov(b))), agg)
    stem_front = pick(cands, lambda b: rv(b) * 1000.0 * t_mm / 2.0, lambda b: s_wall, agg)
    stem_h = pick(cands, lambda b: rh(b) * 1000.0 * t_mm / 2.0, lambda b: s_wall, agg)

    heel_M = [heel_demand(m, st)[0] for st in states]
    toe_M_list = []
    for st in states:
        toe_M_list.append(toe_demand(m, st, (ts_mm - COVER_EARTH - 8.0) / 1e3)[0])
    M_top = max([x for x in heel_M if x > 0] + [-x for x in toe_M_list if x < 0] + [0.0])
    M_bot = max([x for x in toe_M_list if x > 0] + [-x for x in heel_M if x < 0] + [0.0])
    s_slab = min(3.0 * ts_mm, 450.0)

    def need_top(b: Bar) -> float:
        d = ts_mm - cov(b) - b.db_mm / 2.0
        return max(as_required_rect(M_top, 1000.0, d, mat).value, rt * 1000.0 * ts_mm)

    def need_bot(b: Bar) -> float:
        d = ts_mm - COVER_EARTH - b.db_mm / 2.0
        return max(as_required_rect(M_bot, 1000.0, d, mat).value, rt * 1000.0 * ts_mm)

    heel_top = pick(cands, need_top, lambda b: min(s_slab, _crack_smax(mat, cov(b))), agg)
    toe_bot = pick(cands, need_bot, lambda b: min(s_slab, _crack_smax(mat, COVER_EARTH)), agg)
    base_long = pick(cands, lambda b: rt * 1000.0 * ts_mm / 2.0, lambda b: min(5.0 * ts_mm, 450.0), agg)
    key = None
    if g.has_key:
        km, _ = key_demand(m)
        kw = g.key_width_m * 1e3

        def need_key(b: Bar) -> float:
            d = kw - COVER_EARTH - b.db_mm / 2.0
            return max(as_required_rect(km, 1000.0, d, mat).value, rt * 1000.0 * kw)

        key = pick(cands, need_key, lambda b: min(3.0 * kw, 450.0), agg)
        if key is None:
            return None
    parts = (stem_back, stem_front, stem_h, heel_top, toe_bot, base_long)
    if any(p is None for p in parts):
        return None
    r = RetainingWallReinforcement(stem_back, stem_front, stem_h, heel_top, toe_bot, base_long, key)  # type: ignore[arg-type]
    # ganchos en los extremos libres si el desarrollo recto no cabe
    _, _, dp = structural_checks(m, r, states, 1.0, ov, agg)
    an = {c.id: c for c in anchorage_checks(m, r, dp)}
    if "RW-LD-HEEL" in an and not _passes_design(an["RW-LD-HEEL"]):
        r = replace(r, heel_hooked=True)
    if "RW-LD-TOE" in an and not _passes_design(an["RW-LD-TOE"]):
        r = replace(r, toe_hooked=True)
    if bool(opts.company.get("stem_cutoff", True)):
        hc = stem_cutoff_height(m, r, dp, states)
        if hc is not None:
            r = replace(r, stem_cutoff_m=hc)
    return r


# --------------------------------------------------------------------------- dimensionamiento


def _ceil(x: float, step: float = 0.05) -> float:
    return round(math.ceil(x / step - 1e-9) * step, 6)


def size_stem(inp: RetainingWallInput, t_top: float, Hs: float, company: dict[str, object]) -> float:
    """t del vástago en la base: cortante sin estribos a d y ρ ≤ k·ρ(εt = 0.005), con k =
    company['stem_rho_ratio'] (0.5 por defecto [EMPRESA]: economía y rigidez; 1.0 = solo norma)."""
    mat = inp.materials
    k = float(company.get("stem_rho_ratio", 0.5))  # type: ignore[arg-type]
    rho_max = k * rho_max_flexure(mat, 0.005).value
    t = max(t_top, 0.20)
    probe = bar("#5")
    for _ in range(80):
        g = RetainingWallGeometry(Hs, t_top, t, 0.4, 0.5, 1.0)
        m = WallModel(inp, g)
        d = t * 1e3 - min_clear_cover_mm(Exposure.EXPOSED, Member.SLAB_WALL_JOIST, probe) - probe.db_mm / 2.0
        ok = True
        for c in ultimate_combos(_seismic_active(inp), b245_gamma_h(company)):
            Mu, _ = stem_demand(m, c, Hs)
            _, Vu = stem_demand(m, c, max(Hs - d / 1e3, 0.0))
            As = as_required_rect(Mu, 1000.0, d, mat).value
            if not math.isfinite(As) or As > rho_max * 1000.0 * d or Vu > PHI_SHEAR * vc_simple(1000.0, d, mat).value:
                ok = False
                break
        if ok:
            return t
        t = round(t + 0.05, 6)
    return t


def _best_at(inp: RetainingWallInput, Hs: float, t_top: float, tb: float, ts: float, B: float, kd: float,
             key_w: float) -> RetainingWallGeometry | None:
    """Mejor puntera para B y llave dadas (menor q_max/q_adm). Barrido grueso (2·paso) y refinamiento."""
    cons = inp.constraints
    step = cons.step_m

    def geo(toe: float) -> RetainingWallGeometry | None:
        toe = round(toe, 6)
        heel = round(B - tb - toe, 6)
        if toe < -1e-9 or heel < -1e-9:
            return None
        if cons.max_toe_m is not None and toe > cons.max_toe_m + 1e-9:
            return None
        if cons.max_heel_m is not None and heel > cons.max_heel_m + 1e-9:
            return None
        return RetainingWallGeometry(Hs, t_top, tb, ts, max(toe, 0.0), max(heel, 0.0), key_depth_m=kd,
                                     key_width_m=key_w if kd > 0 else 0.0)

    def test(toe: float) -> tuple[float, RetainingWallGeometry] | None:
        g = geo(toe)
        if g is None:
            return None
        ok, q = quick_stability(WallModel(inp, g))
        return (q, g) if ok else None

    n = int(round((B - tb) / step))
    # Filtro: N (y la resistencia al deslizamiento) es lineal en la puntera con ΣH constante ⇒ el
    # máximo FS de deslizamiento está en una de las punteras extremas. Si ninguna cumple, no hay solución.
    ext = [g for g in (geo(0.0), geo(n * step)) if g is not None]
    if not ext and cons.max_toe_m is not None:
        ext = [g for g in (geo(min(cons.max_toe_m, n * step)),) if g is not None]
    lim = inp.limits
    seismic_cases = [False] + ([True] if _seismic_active(inp) else [])
    for seismic in seismic_cases:
        need = lim.sliding_seismic if seismic else lim.sliding_static
        if ext and all(stability_case(WallModel(inp, g), seismic).FS_sliding < need for g in ext):
            return None
    best: tuple[float, RetainingWallGeometry] | None = None
    tried: set[int] = set()
    for i in list(range(0, n + 1, 2)) + ([n] if n % 2 else []):
        tried.add(i)
        r = test(i * step)
        if r and (best is None or r[0] < best[0]):
            best = r
    if best is None:  # una franja angosta de punteras válidas puede caer entre puntos gruesos
        for i in range(1, n + 1, 2):
            if i in tried:
                continue
            r = test(i * step)
            if r and (best is None or r[0] < best[0]):
                best = r
        return best[1] if best else None
    i0 = int(round(best[1].toe_m / step))
    for i in (i0 - 1, i0 + 1):
        if 0 <= i <= n and i not in tried:
            r = test(i * step)
            if r and r[0] < best[0]:
                best = r
    return best[1]


def size_plan(inp: RetainingWallInput, Hs: float, t_top: float, tb: float, ts: float
              ) -> RetainingWallGeometry | None:
    """Menor B (en pasos) que cumple la estabilidad con alguna llave (la menor); luego, sin llave o con
    llaves menores, se buscan B mayores mientras el concreto (B·h_base + llave) siga siendo menor."""
    cons = inp.constraints
    step = cons.step_m
    B_max = cons.B_max_over_H * (Hs + ts)
    key_w = float(max(0.30, min(tb, 0.40)))
    keys = [0.0] + ([0.3, 0.45, 0.6, 0.75, 0.9] if cons.allow_key else [])

    def cost(g: RetainingWallGeometry) -> float:
        return g.B_m * ts + g.key_depth_m * g.key_width_m

    B = _ceil(tb + step, step)
    first: RetainingWallGeometry | None = None
    while B <= B_max + 1e-9 and first is None:
        for kd in keys:
            g = _best_at(inp, Hs, t_top, tb, ts, B, kd, key_w)
            if g is not None:
                first = g
                break
        B = round(B + step, 6)
    if first is None:
        return None
    chosen = first
    for kd in [k for k in keys if k < first.key_depth_m]:
        B = round(first.B_m + step, 6)
        while B <= B_max + 1e-9 and B * ts + kd * key_w < cost(chosen) - 1e-9:
            g = _best_at(inp, Hs, t_top, tb, ts, B, kd, key_w)
            if g is not None:
                chosen = g
                break
            B = round(B + step, 6)
    return chosen


# --------------------------------------------------------------------------- módulo


class RetainingWallModule:
    element_type = ElementType.RETAINING_WALL
    code = "NSR-10"
    version = VERSION

    def check(self, inp: RetainingWallInput, provided: RetainingWallReinforcement, demands: DemandSet,
              opts: DesignOptions) -> DesignResult:
        _check_demands(demands)
        if inp.geometry is None:
            raise ValueError("check() requiere la geometría del muro")
        return _result(inp, inp.geometry, provided, opts, [], [], [])

    def design(self, inp: RetainingWallInput, demands: DemandSet, opts: DesignOptions) -> DesignResult:
        _check_demands(demands)
        Hs = inp.stem_height
        t_top = inp.geometry.t_top_m if inp.geometry is not None else inp.t_top_m
        notes: list[str] = []
        warns: list[str] = []
        if inp.geometry is not None:
            warns.append("design(): se usan H_stem y t_top de la geometría dada; el resto se dimensiona.")
        tb = size_stem(inp, t_top, Hs, opts.company)
        probe = bar("#5")
        ts = max(0.30, _ceil((ldh_stem_probe(inp.materials, probe) + COVER_EARTH + probe.db_mm) / 1e3))
        ts = max(ts, _ceil(tb - 0.05)) if tb > 0.35 else ts
        g_final: RetainingWallGeometry | None = None
        r_final: RetainingWallReinforcement | None = None
        while ts <= inp.constraints.t_base_max_m + 1e-9:
            g = size_plan(inp, Hs, t_top, tb, ts)
            if g is not None:
                m = WallModel(inp, g)
                r = select_reinforcement(m, opts)
                if r is not None:
                    checks, _, _, _, _, _ = evaluate(inp, g, r, opts, 1.0)
                    g_final, r_final = g, r
                    if all(_passes_design(c) for c in checks):
                        break
            ts = round(ts + 0.05, 6)
        if g_final is None or r_final is None:
            raise ValueError("No se encontró una geometría estable dentro de las restricciones "
                             f"(B ≤ {inp.constraints.B_max_over_H}·H, h_base ≤ {inp.constraints.t_base_max_m} m). "
                             "Revisar suelo, lindero o permitir llave.")
        if g_final.has_key:
            notes.append(f"Llave de cortante de {g_final.key_depth_m:.2f} × {g_final.key_width_m:.2f} m: el "
                         "deslizamiento no cumple sin ella dentro de B máximo.")
        tr = [TraceStep("Dimensionamiento", "H.6, C.11.2, C.12.5",
                        "Vástago por cortante/flexión; base desde ldh del vástago; planta de menor B con FS exactos",
                        f"t_vást = {g_final.t_stem_base_m:.2f} m, h_base = {g_final.t_base_m:.2f} m, "
                        f"B = {g_final.B_m:.2f} m (puntera {g_final.toe_m:.2f}, talón {g_final.heel_m:.2f})")]
        return _result(inp, g_final, r_final, opts, warns, notes, tr)


def ldh_stem_probe(mat: Materials, b: Bar) -> float:
    return ldh(b, mat).value
