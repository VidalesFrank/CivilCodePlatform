"""`check()` y `design()` de dados sobre pilotes NSR-10 (un dado + su grupo por llamada).

check(): reparto rígido biaxial → pilotes (geotecnia con servicio, estructural con mayoradas,
carga lateral) → dado (punzonamiento de columna y de pilotes de borde/esquina, cortante en una
dirección, flexión en la cara, puntal-tensor con tensor por franja y su anclaje, nodos,
mínimos) → requisitos por nivel (anclajes, refuerzo superior, vigas de amarre).

design() — planta y disposición de pilotes son datos:
1. Espesor h: desde max(company["cap_h_min_m"] (0.40), 300 mm + rec + 2·db) en pasos de
   company["cap_h_step_m"] (0.05) hasta el primero que cumple lo que depende de h:
   punzonamiento (columna y pilotes), cortante en una dirección, puntales y ángulo ≥ 25°,
   anclaje de la columna (nivel) y de los pilotes, d ≥ 300 mm.
2. Parrilla inferior por dirección: calibre/número uniforme de menor área que cumple TODOS los
   tensores de su dirección (barras dentro de cada franja), flexión en la cara, ρmin
   0.0018·b·h, s ≤ min(3h, 450), separación libre, s ≥ company["cap_bar_s_min_mm"] (100 mm,
   [EMPRESA] práctica constructiva) y anclaje con gancho del tensor.
   Si ninguna combinación cumple, sube h (más brazo z ⇒ menos tensión).
3. Parrilla superior solo si hay pilotes a tracción (flexión negativa) o, en DES, levantamiento
   (C.21.12.2.4); company["cap_top_min"] = True la exige siempre [EMPRESA E14].
4. Recalcula d con las barras reales (si algo deja de cumplir sube h) y ejecuta check().
El nodo bajo la columna no depende de h: si falla se advierte (crecer la columna/pedestal o f'c).
"""

from __future__ import annotations

import math
from dataclasses import replace

from ..common.cover import min_clear_spacing_mm
from ..common.development import ld_simplified, ldh
from ..common.flexure import phi_mn_rect, rho_temperature
from ..common.rebar import Bar, bar, bars
from ..types import Check, Demand, DemandSet, DesignOptions, DesignResult, ElementType, TraceStep
from . import levels as lv
from .geometry import ray_to_edge
from .group import distribute, group_props, weight_kN
from .inputs import BarLayer, CapReinforcement, PileCapDesign, PileCapInput
from .piles import geotech_checks, structural_checks
from .structural import (
    Depths,
    depths,
    detailing_checks,
    face_moments,
    flexure_checks,
    geometry_checks,
    one_way_shear,
    plan_width,
    punching_column,
    punching_piles,
    stm_struts_nodes,
    stm_ties,
    tie_bands,
    bars_in_band,
)

MODULE_VERSION = "0.1.0"
DEFAULT_BARS = ("#5", "#6", "#7", "#8", "#9", "#10")


# =============================================================================== demandas


def split_demands(inp: PileCapInput, demands: DemandSet) -> tuple[list[Demand], list[Demand]]:
    if not demands.demands:
        raise ValueError("El DemandSet del dado está vacío")
    svc, fac = set(inp.service_combos), set(inp.factored_combos)
    unknown = [c for c in demands.combos if c not in svc and c not in fac]
    if unknown:
        raise ValueError(f"Combinaciones sin clasificar como servicio o mayoradas: {unknown}")
    service = [d for d in demands.demands if d.combo in svc]
    factored = [d for d in demands.demands if d.combo in fac]
    if not service:
        raise ValueError("Faltan demandas de SERVICIO: no se puede verificar la geotecnia de los pilotes (Título H)")
    if not factored:
        raise ValueError("Faltan demandas MAYORADAS: no se puede verificar el dado ni los pilotes")
    return service, factored


class _Reactions:
    def __init__(self, inp: PileCapInput, service: list[Demand], factored: list[Demand], company: dict) -> None:
        wmax = float(company.get("cap_weight_factor_max", 1.2))
        wmin = float(company.get("cap_weight_factor_min", 0.9))
        self.svc = [distribute(inp, d, 1.0) for d in service]
        self.R0 = [distribute(inp, d, 0.0) for d in factored]
        self.Rmax = [distribute(inp, d, wmax) for d in factored]
        self.Rmin = [distribute(inp, d, wmin) for d in factored]
        self.column_tension = any(d.P < 0 for d in factored)

    @property
    def uplift(self) -> bool:
        return self.column_tension or any(x < 0 for r in self.R0 for x in r.R)


def _avail_column_mm(dp: Depths, inp: PileCapInput, reinf: CapReinforcement | None, gx: float, gy: float) -> float:
    dbx = reinf.bottom_x.b.db_mm if reinf else gx
    dby = reinf.bottom_y.b.db_mm if reinf else gy
    return dp.h_mm - inp.cover_bottom_mm - dbx - dby


def _avail_pile_mm(dp: Depths, inp: PileCapInput, reinf: CapReinforcement | None) -> float:
    top = 0.0
    if reinf is not None:
        top = sum(lay.b.db_mm for lay in (reinf.top_x, reinf.top_y) if lay is not None)
    return dp.h_mm - inp.cover_top_mm - top


def _level_checks(inp: PileCapInput, dp: Depths, reinf: CapReinforcement | None, rx: _Reactions, opts: DesignOptions,
                  gx: float = 19.1, gy: float = 19.1) -> tuple[list[Check], list[str]]:
    mat = inp.materials
    out: list[Check] = []
    warnings: list[str] = []
    col_bar = bar(inp.column_bar) if inp.column_bar else None
    c, w = lv.column_anchorage(opts.dissipation, col_bar, mat, _avail_column_mm(dp, inp, reinf, gx, gy),
                               rx.column_tension)
    out += c
    warnings += w
    hooked = bool(opts.company.get("pile_bars_hooked", True))
    for pt in {inp.ptype(p.type_name).name: inp.ptype(p.type_name) for p in inp.piles}.values():
        if pt.bar is None:
            continue
        idx = [i for i, p in enumerate(inp.piles) if p.type_name == pt.name]
        tension = any(r.R[i] < 0 for r in rx.Rmin for i in idx)
        out.append(lv.pile_anchorage(opts.dissipation, bar(pt.bar), pt.materials or mat, _avail_pile_mm(dp, inp, reinf),
                                     tension, hooked, pt.name))
    return out, warnings


# =============================================================================== check


def evaluate(inp: PileCapInput, reinf: CapReinforcement, demands: DemandSet, opts: DesignOptions, *,
             extra_trace: tuple[TraceStep, ...] = (), extra_warnings: tuple[str, ...] = ()) -> DesignResult:
    service, factored = split_demands(inp, demands)
    g, mat = inp.geometry, inp.materials
    umbral, company, level = opts.umbral_cd, opts.company, opts.dissipation
    rx = _Reactions(inp, service, factored, company)
    warnings: list[str] = list(extra_warnings)
    trace: list[TraceStep] = list(extra_trace)
    checks: list[Check] = []

    gp = group_props(inp)
    W = weight_kN(inp) if inp.include_weight else 0.0
    trace.append(TraceStep(
        "Grupo de pilotes (dado rígido)", "C.15.2, Título H",
        f"n = {gp.n}; centroide ({gp.xbar:.3f}, {gp.ybar:.3f}); Suu = {gp.Suu:.4f}, Svv = {gp.Svv:.4f}, "
        f"Suv = {gp.Suv:.4f} m²; W dado + relleno = {W:.1f} kN",
        "Pᵢ = P/n + a·uᵢ + b·vᵢ (tensor de inercia completo; excentricidad columna–grupo y V·h incluidos)"))
    unres = max((r.unresisted_kNm for r in rx.svc + rx.R0), default=0.0)
    if unres > 1e-6:
        warnings.append(f"Momento no resistido por el grupo (pilotes alineados o pilote único): {unres:.1f} kN·m — "
                        "debe tomarlo un sistema de vigas de amarre")

    checks += geometry_checks(inp, company)
    gc, gw = geotech_checks(inp, rx.svc, umbral)
    checks += gc
    warnings += gw
    ps = structural_checks(inp, rx.Rmax, rx.Rmin, opts, rx.svc)
    checks += ps.checks
    warnings += ps.warnings
    trace += ps.trace

    dp = depths(g.thickness_m, inp.cover_bottom_mm, reinf.bottom_x.b.db_mm, reinf.bottom_y.b.db_mm, reinf.bottom_first)
    c, w = punching_column(inp, dp, rx.R0, umbral)
    checks += c
    warnings += w
    c, w = punching_piles(inp, dp, rx.R0, umbral)
    checks += c
    warnings += w
    checks += one_way_shear(inp, dp, rx.R0, umbral)
    checks += flexure_checks(inp, dp, reinf, rx.R0, umbral)
    st = stm_struts_nodes(inp, dp, rx.R0, reinf.strut_reinf_ok, umbral)
    checks += st.checks
    c, t, w = stm_ties(inp, dp, reinf, rx.R0, umbral, company)
    checks += c
    trace += t
    warnings += w
    checks += detailing_checks(inp, dp, reinf, opts.aggregate_max_mm)

    # nivel de disipación
    c, w = _level_checks(inp, dp, reinf, rx, opts)
    checks += c
    warnings += w
    for axis in ("x", "y"):
        top = reinf.top_x if axis == "x" else reinf.top_y
        checks += lv.top_steel_min(level, rx.uplift, plan_width(inp, axis) * 1e3, dp.h_mm,
                                   top.area_mm2 if top else 0.0, mat.fy_MPa, axis)
    Pu_max = max((d.P for d in factored), default=0.0)
    F_tie = lv.tie_force_kN(inp.Aa, Pu_max)
    trace.append(TraceStep("Vigas de amarre", "C.15.13.1(a) → A.3.6.4.2" + (", C.21.12.3" if level == "DES" else ""),
                           lv.tie_beam_note(level, inp.Aa, Pu_max),
                           f"F ≥ {F_tie:.1f} kN" if F_tie is not None else "otro módulo (Aa no declarado)"))

    # rigidez [EMPRESA E8]
    n = len(inp.piles)
    Lmax = max((math.hypot(a.x_m - b.x_m, a.y_m - b.y_m) for i, a in enumerate(inp.piles)
                for b in inp.piles[i + 1:]), default=0.0)
    if Lmax > 0:
        lam = g.thickness_m / Lmax
        lam_min = float(company.get("cap_rigidity_lambda", 0.5))
        trace.append(TraceStep("Rigidez del dado [EMPRESA E8]", "—", f"λ = h/L_max = {g.thickness_m:.2f}/{Lmax:.3f}",
                               f"λ = {lam:.3f}"))
        if lam < lam_min and n > 1:
            warnings.append(f"Dado flexible (λ = h/L_max = {lam:.2f} < {lam_min}) [EMPRESA E8]: el reparto rígido "
                            "puede no ser conservador")

    out_checks = tuple(checks)
    bands, _ = tie_bands(inp, dp, rx.R0, company)
    design_out = PileCapDesign(g.thickness_m, reinf, dp.d_x_mm, dp.d_y_mm, tuple(b.label for b in bands))
    return DesignResult(
        element_type=ElementType.PILE_CAP, module_version=MODULE_VERSION,
        status=DesignResult.status_from(out_checks, tuple(warnings)), checks=out_checks,
        reinforcement=design_out, warnings=tuple(warnings), trace=tuple(trace))


# =============================================================================== design


def _pool(opts: DesignOptions) -> tuple[Bar, ...]:
    if opts.allowed_bars is None:
        return tuple(bar(b) for b in DEFAULT_BARS)
    return tuple(b for b in bars(opts.allowed_bars) if 4 <= b.number <= 11)


def _h_dependent_ok(inp: PileCapInput, dp: Depths, rx: _Reactions, opts: DesignOptions, strut_ok: bool,
                    reinf: CapReinforcement | None, gx: float, gy: float) -> tuple[bool, list[str]]:
    u = opts.umbral_cd
    cs: list[Check] = []
    cs += punching_column(inp, dp, rx.R0, u)[0]
    cs += punching_piles(inp, dp, rx.R0, u)[0]
    cs += one_way_shear(inp, dp, rx.R0, u)
    cs += [c for c in stm_struts_nodes(inp, dp, rx.R0, strut_ok, u).checks if c.id != "cap.stm.node_column"
           and not c.id.startswith("cap.stm.node_pile")]
    cs += _level_checks(inp, dp, reinf, rx, opts, gx, gy)[0]
    failing = [c.id for c in cs if not c.passes]
    if min(dp.d_x_mm, dp.d_y_mm) < 300.0:
        failing.append("cap.min_depth")
    return not failing, failing


def _anchor_avail_mm(inp: PileCapInput, axis: str, rx: _Reactions, dp: Depths, company: dict) -> float:
    bands, _ = tie_bands(inp, dp, rx.R0, company)
    best = math.inf
    for band in bands:
        if band.axis != axis:
            continue
        c0 = inp.geometry.col_x_m if axis == "x" else inp.geometry.col_y_m
        for i in band.piles:
            p = inp.piles[i]
            e = (p.x_m if axis == "x" else p.y_m) - c0
            if abs(e) < 1e-6:
                continue
            sgn = 1.0 if e > 0 else -1.0
            d = ray_to_edge(inp.geometry.polygon_m, p.x_m, p.y_m, *((sgn, 0.0) if axis == "x" else (0.0, sgn)))
            best = min(best, (d + inp.pile_D(i) / 2) * 1e3 - inp.cover_side_mm)
    return best


def _design_layer(inp: PileCapInput, axis: str, dp: Depths, rx: _Reactions, opts: DesignOptions,
                  hooked: bool = True) -> tuple[BarLayer, str] | None:
    mat = inp.materials
    u = opts.umbral_cd
    bands = [b for b in tie_bands(inp, dp, rx.R0, opts.company)[0] if b.axis == axis]
    fm = next(f for f in face_moments(inp, rx.R0) if f.axis == axis)
    W = plan_width(inp, axis)
    d = dp.d_x_mm if axis == "x" else dp.d_y_mm
    As_min = rho_temperature(mat.fy_MPa) * W * 1e3 * dp.h_mm
    smax = min(3 * dp.h_mm, 450.0)
    avail = _anchor_avail_mm(inp, axis, rx, dp, opts.company)
    s_prac = float(opts.company.get("cap_bar_s_min_mm", 100.0))  # [EMPRESA] separación práctica mínima
    frac = min(fm.b_m / W, 1.0) if fm.b_m > 0 else 1.0
    best: tuple[float, int, BarLayer, str] | None = None
    for b in _pool(opts):
        need = ldh(b, mat, side_cover_ok=inp.cover_side_mm >= 65.0) if hooked else ld_simplified(b, mat)
        if math.isfinite(avail) and avail < need.value:
            continue
        Wc = W * 1e3 - 2 * inp.cover_side_mm - b.db_mm
        n0 = max(2, math.ceil(Wc / smax) + 1)
        for n in range(n0, 400):
            s = Wc / (n - 1)
            if s - b.db_mm < min_clear_spacing_mm(b, opts.aggregate_max_mm) or s < s_prac:
                break
            layer = BarLayer(b.label, n, hooked)
            if layer.area_mm2 < As_min:
                continue
            if fm.Mu_bottom > 0 and phi_mn_rect(layer.area_mm2 * frac, fm.b_m * 1e3, d, mat).value < u * fm.Mu_bottom:
                continue
            ok = True
            for band in bands:
                req = band.T_kN * 1e3 / (0.75 * mat.fy_MPa)
                if bars_in_band(inp, layer, axis, band) * b.area_mm2 < u * req:
                    ok = False
                    break
            if not ok:
                continue
            gov = f"{n}{b.label} (s = {s:.0f} mm): ρmin {As_min:.0f} mm², Mu = {fm.Mu_bottom:.0f} kN·m, " \
                  f"{len(bands)} tensores; anclaje {need.value:.0f} ≤ {avail:.0f} mm"
            key = (layer.area_mm2, n)
            if best is None or key < (best[0], best[1]):
                best = (layer.area_mm2, n, layer, gov)
            break
    return None if best is None else (best[2], best[3])


def _design_top(inp: PileCapInput, axis: str, dp: Depths, rx: _Reactions, opts: DesignOptions) -> BarLayer | None:
    mat = inp.materials
    fm = next(f for f in face_moments(inp, rx.R0) if f.axis == axis)
    need_des = opts.dissipation == "DES" and rx.uplift
    need_company = bool(opts.company.get("cap_top_min", False))
    if fm.Mu_top <= 0 and not need_des and not need_company:
        return None
    W = plan_width(inp, axis)
    As_min = rho_temperature(mat.fy_MPa) * W * 1e3 * dp.h_mm if (need_des or need_company) else 0.0
    smax = min(3 * dp.h_mm, 450.0)
    frac = min(fm.b_m / W, 1.0) if fm.b_m > 0 else 1.0
    for b in _pool(opts):
        Wc = W * 1e3 - 2 * inp.cover_side_mm - b.db_mm
        d_top = dp.h_mm - inp.cover_top_mm - b.db_mm / 2
        for n in range(max(2, math.ceil(Wc / smax) + 1), 400):
            if (Wc / (n - 1) - b.db_mm < min_clear_spacing_mm(b, opts.aggregate_max_mm)
                    or Wc / (n - 1) < float(opts.company.get("cap_bar_s_min_mm", 100.0))):
                break
            As = n * b.area_mm2
            if As < As_min:
                continue
            if fm.Mu_top > 0 and phi_mn_rect(As * frac, fm.b_m * 1e3, d_top, mat).value < opts.umbral_cd * fm.Mu_top:
                continue
            return BarLayer(b.label, n, True)
    return None


class PileCapModule:
    element_type = ElementType.PILE_CAP
    code = "NSR-10"
    version = MODULE_VERSION

    def check(self, inp: PileCapInput, provided: CapReinforcement, demands: DemandSet,
              opts: DesignOptions) -> DesignResult:
        return evaluate(inp, provided, demands, opts)

    def design(self, inp: PileCapInput, demands: DemandSet, opts: DesignOptions) -> DesignResult:
        service, factored = split_demands(inp, demands)
        company = opts.company
        rx = _Reactions(inp, service, factored, company)
        strut_ok = bool(company.get("cap_strut_reinf", False))
        step = float(company.get("cap_h_step_m", 0.05))
        h_max = float(company.get("cap_h_max_m", 3.0))
        gx = gy = bar("#6").db_mm
        h0 = max(float(company.get("cap_h_min_m", 0.40)), (300.0 + inp.cover_bottom_mm + gx + gy) / 1e3)
        h = math.ceil(h0 / step - 1e-9) * step
        trace: list[TraceStep] = []
        warnings: list[str] = []
        last_fail: list[str] = []
        result: CapReinforcement | None = None
        while h <= h_max + 1e-9:
            inp_h = replace(inp, geometry=inp.geometry.with_thickness(h))
            rx = _Reactions(inp_h, service, factored, company)  # el peso cambia con h
            dp = depths(h, inp.cover_bottom_mm, gx, gy)
            ok, last_fail = _h_dependent_ok(inp_h, dp, rx, opts, strut_ok, None, gx, gy)
            if not ok:
                h = round(h + step, 6)
                continue
            lx = _design_layer(inp_h, "x", dp, rx, opts)
            ly = _design_layer(inp_h, "y", dp, rx, opts)
            if lx is None or ly is None:
                last_fail = ["tensores/flexión/anclaje de la parrilla inferior"]
                h = round(h + step, 6)
                continue
            # d real con las barras elegidas: iterar hasta que los calibres no cambien
            lx2, ly2 = lx, ly
            dp2 = dp
            for _ in range(4):
                dp2 = depths(h, inp.cover_bottom_mm, lx2[0].b.db_mm, ly2[0].b.db_mm)
                nx_ = _design_layer(inp_h, "x", dp2, rx, opts)
                ny_ = _design_layer(inp_h, "y", dp2, rx, opts)
                if nx_ is None or ny_ is None:
                    lx2 = ly2 = None  # type: ignore[assignment]
                    break
                stable = nx_[0].bar == lx2[0].bar and ny_[0].bar == ly2[0].bar
                lx2, ly2 = nx_, ny_
                if stable:
                    break
            if lx2 is None or ly2 is None:
                h = round(h + step, 6)
                continue
            dp2 = depths(h, inp.cover_bottom_mm, lx2[0].b.db_mm, ly2[0].b.db_mm)
            ok2, last_fail = _h_dependent_ok(inp_h, dp2, rx, opts, strut_ok, None,
                                             lx2[0].b.db_mm, ly2[0].b.db_mm)
            if not ok2:
                h = round(h + step, 6)
                continue
            top_x = _design_top(inp_h, "x", dp2, rx, opts)
            top_y = _design_top(inp_h, "y", dp2, rx, opts)
            result = CapReinforcement(lx2[0], ly2[0], top_x, top_y, "x", strut_ok)
            trace.append(TraceStep(
                "Diseño del espesor del dado", "C.15.7, C.11.11, C.15.5, C-A",
                f"h mínimo que cumple punzonamiento (columna y pilotes), cortante, puntales, ángulo ≥ 25° y anclajes "
                f"(pasos de {step * 1e3:.0f} mm desde {h0:.2f} m)", f"h = {h:.2f} m"))
            trace.append(TraceStep("Parrilla inferior x", "C-A.4, C.15.4, C.10.5.4", lx2[1], f"{lx2[0].n}{lx2[0].bar}"))
            trace.append(TraceStep("Parrilla inferior y", "C-A.4, C.15.4, C.10.5.4", ly2[1], f"{ly2[0].n}{ly2[0].bar}"))
            res = evaluate(inp_h, result, demands, opts, extra_trace=tuple(trace), extra_warnings=tuple(warnings))
            node = [c for c in res.checks if c.id == "cap.stm.node_column" and not c.passes]
            if node:
                w = (*res.warnings, "El nodo bajo la columna no cumple (C-A.5.2) y no depende de h: aumentar la "
                                    "columna/pedestal o el f'c del dado")
                res = replace(res, warnings=w, status=DesignResult.status_from(res.checks, w))
            return res
        # no se encontró h ≤ h_max
        h = h_max
        inp_h = replace(inp, geometry=inp.geometry.with_thickness(h))
        rx = _Reactions(inp_h, service, factored, company)
        dp = depths(h, inp.cover_bottom_mm, gx, gy)
        lx = _design_layer(inp_h, "x", dp, rx, opts)
        ly = _design_layer(inp_h, "y", dp, rx, opts)
        reinf = CapReinforcement(lx[0] if lx else BarLayer("#8", 20), ly[0] if ly else BarLayer("#8", 20),
                                 _design_top(inp_h, "x", dp, rx, opts), _design_top(inp_h, "y", dp, rx, opts), "x",
                                 strut_ok)
        warnings.append(f"Ningún espesor ≤ {h_max:.2f} m cumple ({', '.join(sorted(set(last_fail)))}): revisar "
                        "disposición de pilotes, columna o f'c")
        return evaluate(inp_h, reinf, demands, opts, extra_trace=tuple(trace), extra_warnings=tuple(warnings))

