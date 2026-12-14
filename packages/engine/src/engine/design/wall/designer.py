"""design() / check() de muros estructurales NSR-10.

`check` verifica un `WallReinforcement` dado; `design` propone malla del alma (ρl, ρt, cortinas,
separaciones), refuerzo concentrado de borde por flexo-compresión y elementos de borde
especiales (longitud, barras, estribos, extensión vertical) y luego llama al mismo verificador,
de modo que el resultado de `design` está verificado con exactamente las mismas reglas.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from ..common.checks import cd_check, min_check, ratio_check
from ..common.development import ld_simplified
from ..common.interaction import PMCurve, Section
from ..common.materials import Materials
from ..common.rebar import Bar, bar
from ..types import Check, Demand, DemandSet, DesignOptions, DesignResult, Dissipation, ElementType, TraceStep
from .boundary import (
    HX_MAX_MM,
    S_NONSPECIAL_MAX_MM,
    GrossProps,
    ash_required,
    c_limit,
    core_dims,
    eb_height_displacement,
    eb_length_required,
    eb_tolerance,
    eb_spacing_max,
    edge_stress,
    gross_props,
)
from .detailing import (
    DEFAULT_EDGE_BARS,
    DEFAULT_HOOP_BARS,
    DEFAULT_MESH_BARS,
    bar_pitch_mm,
    candidate_bars,
    ceil_step,
    design_hoops,
    edge_rho,
    floor_step,
    horizontal_anchorage,
    rho_l,
    rho_t,
    select_mesh,
)
from .flexure_axial import (
    PMDemandResult,
    build_section,
    check_pm,
    compressed_end,
    curves,
    neutral_axis_for_P,
    nominal_moment_at,
    outline,
)
from .inputs import (
    ENDS,
    BoundaryElement,
    EBMethod,
    End,
    SpliceDetail,
    SpliceType,
    StoryReinforcement,
    WallDesignInput,
    WallInputError,
    WallReinforcement,
    WallSection,
    WebReinforcement,
    demands_by_story,
)
from .levels import DMO_REF, LevelRules, level_rules
from .splices import lap_required, yield_zone_height
from .shear import (
    ShearCapacity,
    aspect_ratio,
    curtains_required,
    phi_shear_wall,
    rho_minimums,
    shear_capacity,
    spacing_limits,
)

MODULE_VERSION = "0.1.0"
DEFAULT_COVER_MM = 20.0  # C.7.7.1(c): muros no expuestos, barras ≤ #11
MAX_EDGE_PAIRS = 14


# =========================================================================== utilidades


def _cover(inp: WallDesignInput, opts: DesignOptions) -> float:
    if inp.clear_cover_mm is not None:
        return inp.clear_cover_mm
    if opts.clear_cover_mm is not None:
        return opts.clear_cover_mm
    return DEFAULT_COVER_MM


def _uses(inp: WallDesignInput, m: EBMethod) -> bool:
    return inp.eb_method in (m, EBMethod.BOTH)


def _validate(inp: WallDesignInput, opts: DesignOptions) -> list[str]:
    warnings: list[str] = []
    lr = level_rules(opts)
    if not lr.special_eb:  # DMI: sin elementos de borde especiales (C.14)
        return warnings
    if _uses(inp, EBMethod.DISPLACEMENT):
        if not inp.continuous_single_critical:
            if inp.eb_method == EBMethod.DISPLACEMENT:
                raise WallInputError(
                    f"{inp.label}: C.21.9.6.2 solo aplica a muros continuos con una sección crítica; "
                    "usar eb_method='stress'"
                )
            warnings.append("Muro no continuo / varias secciones críticas: EB solo por esfuerzos (C.21.9.6.3).")
        elif inp.delta_u_m is None:
            raise WallInputError(
                f"{inp.label}: el método de deformaciones (C.21.9.6.2) requiere δu (delta_u_m) explícito"
            )
    if lr.note:
        warnings.append(lr.note)
    return warnings


@dataclass(frozen=True)
class _Story:
    s: WallSection
    mat: Materials
    demands: tuple[Demand, ...]
    Vu: float
    Vu_combo: str


def _stories(inp: WallDesignInput, demands: DemandSet) -> list[_Story]:
    dmap = demands_by_story(inp, demands)
    out = []
    for s in inp.sections:
        ds = dmap[s.story]
        gov = max(ds, key=lambda d: abs(d.V2))
        out.append(_Story(s, inp.materials_for(s), ds, abs(gov.V2), gov.combo))
    return out


def _c_demands(inp: WallDesignInput, ds: tuple[Demand, ...]) -> tuple[tuple[Demand, ...], str | None]:
    if inp.c_combos is not None:
        sel = tuple(d for d in ds if d.combo in inp.c_combos)
        if not sel:
            raise WallInputError(f"{inp.label}: ninguna demanda de la sección crítica en c_combos")
        return sel, None
    sel = tuple(d for d in ds if d.seismic)
    if sel:
        return sel, None
    return ds, "Ninguna combinación marcada como sísmica: c (C.21.9.6.2) se evaluó con todas."


# =========================================================================== análisis de una sección


@dataclass
class _State:
    sec: Section
    curves: dict[End, PMCurve]
    pm: list[PMDemandResult]
    props: GrossProps
    c_all: dict[End, tuple[float, Demand | None]]
    sigma: dict[End, tuple[float, Demand | None]]
    _c_cache: dict[tuple[End, float], float] = field(default_factory=dict)

    @property
    def pm_min(self) -> PMDemandResult:
        return min(self.pm, key=lambda r: r.result.cd)


def _c_of(st: _State, mat: Materials, end: End, P: float) -> float:
    key = (end, round(P, 6))
    if key not in st._c_cache:
        st._c_cache[key] = neutral_axis_for_P(st.sec, mat, end, P)
    return st._c_cache[key]


def _analyze(inp: WallDesignInput, sto: _Story, r: StoryReinforcement, cover: float,
             full: bool = True) -> _State:
    sec = build_section(sto.s, r, inp.hw_m, cover)
    cv = curves(sec, sto.mat)
    pm = [check_pm(sec, sto.mat, cv, d, inp.biaxial) for d in sto.demands]
    props = gross_props(outline(sto.s, inp.hw_m))
    st = _State(sec, cv, pm, props, {}, {})
    if not full:
        return st
    for e in ENDS:
        best: tuple[float, Demand | None] = (0.0, None)
        sbest: tuple[float, Demand | None] = (-math.inf, None)
        for d in sto.demands:
            sig = edge_stress(props, d.P, d.M3, e)
            if sig > sbest[0]:
                sbest = (sig, d)
            if compressed_end(d) != e:
                continue
            c = _c_of(st, sto.mat, e, d.P)
            if c > best[0]:
                best = (c, d)
        st.c_all[e] = best
        st.sigma[e] = sbest
    return st


def _pm_ok(st: _State, umbral: float) -> bool:
    return all(r.result.cd >= umbral for r in st.pm)


def _phi_shear(inp: WallDesignInput, sto: _Story, st: _State, cap: ShearCapacity, dis: LevelRules):
    """φ de C.9.3.4(a) con el cortante asociado a Mn nominal en las combinaciones sísmicas."""
    seis = [d for d in sto.demands if d.seismic]
    if not dis.phi_060 or not seis:
        return phi_shear_wall(dis, cap.Vn_kN, None), None
    mmax = max(abs(d.M3) for d in seis)
    v_mn = 0.0
    for d in seis:
        if abs(d.M3) < 0.01 * mmax or abs(d.M3) < 1e-9:
            continue
        Mn = nominal_moment_at(st.curves[compressed_end(d)], d.P)
        v_mn = max(v_mn, abs(d.V2) * Mn / abs(d.M3))
    return phi_shear_wall(dis, cap.Vn_kN, v_mn if v_mn > 0 else None), v_mn


# =========================================================================== requisitos de EB


@dataclass
class _EBReq:
    required: bool = False
    reasons: list[str] = field(default_factory=list)
    c_mm: float = 0.0
    L_req: object | None = None  # Calc
    disp_ratio: float | None = None
    sigma_ratio: float | None = None


@dataclass
class _DispInfo:
    c_mm: float
    demand: Demand | None
    c_lim: object  # Calc
    h_req: object | None  # Calc
    required: bool
    ratio: float


def _requirements(inp: WallDesignInput, stories: list[_Story], states: dict[str, _State],
                  opts: DesignOptions, prm: LevelRules
                  ) -> tuple[dict[tuple[str, End], _EBReq], dict[End, _DispInfo]]:
    req: dict[tuple[str, End], _EBReq] = {(s.s.story, e): _EBReq() for s in stories for e in ENDS}
    disp: dict[End, _DispInfo] = {}
    if not prm.special_eb:
        return req, disp
    lim_ratio = 1.0 / eb_tolerance(opts)
    crit = inp.critical
    z0 = crit.z_bot_m
    z_end = max(s.z_top_m for s in inp.sections)

    if _uses(inp, EBMethod.DISPLACEMENT) and inp.continuous_single_critical and inp.delta_u_m is not None:
        sto = next(s for s in stories if s.s.story == crit.story)
        st = states[crit.story]
        cdem, _ = _c_demands(inp, sto.demands)
        clim = c_limit(crit.lw_mm, inp.delta_u_m, inp.hw_m, prm.drift_min)
        for e in ENDS:
            best: tuple[float, Demand | None] = (0.0, None)
            for d in cdem:
                if compressed_end(d) != e:
                    continue
                c = _c_of(st, sto.mat, e, d.P)
                if c > best[0]:
                    best = (c, d)
            c, d = best
            ratio = c / clim.value
            required = ratio > lim_ratio
            h_req = None
            if required and d is not None:
                h_req = eb_height_displacement(crit.lw_mm, d.M3, d.V2)
            disp[e] = _DispInfo(c, d, clim, h_req, required, ratio)
            if not required:
                continue
            top = z0 + min(h_req.value / 1000.0 if h_req else 0.0, z_end - z0)
            for s in stories:
                if s.s.z_top_m > z0 + 1e-6 and s.s.z_bot_m < top - 1e-6:
                    rq = req[(s.s.story, e)]
                    rq.required = True
                    rq.reasons.append("deformaciones C.21.9.6.2")
                    rq.c_mm = max(rq.c_mm, c)
                    rq.disp_ratio = ratio

    if _uses(inp, EBMethod.STRESS):
        for e in ENDS:
            ratios = []
            for s in stories:
                sig = states[s.s.story].sigma[e][0]
                ratios.append(sig / (prm.sigma_require * s.mat.fc_MPa))
            flags = [r > lim_ratio for r in ratios]
            # continuidad: se puede descontinuar solo donde σ < σ_desc (C.21.9.6.3)
            cont = [states[s.s.story].sigma[e][0] >= prm.sigma_discontinue * s.mat.fc_MPa for s in stories]
            changed = True
            while changed:
                changed = False
                for i in range(len(stories)):
                    if flags[i] or not cont[i]:
                        continue
                    if (i > 0 and flags[i - 1]) or (i + 1 < len(stories) and flags[i + 1]):
                        flags[i] = True
                        changed = True
            for i, s in enumerate(stories):
                rq = req[(s.s.story, e)]
                rq.sigma_ratio = ratios[i]
                if flags[i]:
                    rq.required = True
                    rq.reasons.append("esfuerzos C.21.9.6.3")
                    rq.c_mm = max(rq.c_mm, states[s.s.story].c_all[e][0])

    for s in stories:
        for e in ENDS:
            rq = req[(s.s.story, e)]
            if rq.required:
                rq.L_req = eb_length_required(rq.c_mm, s.s.lw_mm, s.s.flange(e))
    return req, disp


# =========================================================================== verificación


def _evaluate(inp: WallDesignInput, stories: list[_Story], reinf: WallReinforcement,
              opts: DesignOptions, warnings: list[str], trace: list[TraceStep]) -> DesignResult:
    prm = level_rules(opts)
    dis = prm
    tol = eb_tolerance(opts)
    umbral = opts.umbral_cd
    cover = _cover(inp, opts)
    checks: list[Check] = []
    states = {s.s.story: _analyze(inp, s, reinf.for_story(s.s.story), cover) for s in stories}
    req, disp = _requirements(inp, stories, states, opts, prm)

    if prm.special_eb and _uses(inp, EBMethod.DISPLACEMENT) and inp.c_combos is None:
        crit = next(s for s in stories if s.s.story == inp.critical.story)
        _, w = _c_demands(inp, crit.demands)
        if w:
            warnings.append(w)
    if not inp.biaxial and any(abs(d.M2) > 1e-6 for s in stories for d in s.demands):
        warnings.append("M2 (fuera del plano) presente e ignorado: activar biaxial=True para incluirlo.")

    hp, z0 = _yield_zone(inp, stories, prm)
    if hp is not None:
        trace.append(TraceStep("Zona de fluencia probable del refuerzo longitudinal", hp.clause, hp.equation,
                               f"empalmes del vertical con base entre z = {z0:.2f} y {z0 + hp.value / 1000:.2f} m"))
    for sto in stories:
        s, mat, story = sto.s, sto.mat, sto.s.story
        r = reinf.for_story(story)
        st = states[story]
        tag = f"[{story}]"
        web = r.web
        bv, bh = bar(web.vertical_bar), bar(web.horizontal_bar)
        rl, rt = rho_l(web, s.tw_mm), rho_t(web, s.tw_mm)

        # ---- flexo-compresión
        g = st.pm_min
        checks.append(cd_check(
            "W-FLX-DI", prm.flexure_clause,
            f"{tag} Flexo-compresión P-M (extremo {g.end} comprimido)",
            g.result.cd, 1.0, umbral=umbral, combo=g.demand.combo,
            equation=f"Pu = {g.demand.P:.0f} kN, Mu = {g.demand.M3:.0f} kN·m: {g.result.equation}",
            note=g.result.status,
        ))

        # ---- cortante
        cap = shear_capacity(inp, s, mat, rt, dis)
        phi, v_mn = _phi_shear(inp, sto, st, cap, dis)
        trace.append(TraceStep(f"{tag} Cortante", cap.clause, cap.equation, f"φ = {phi.value:.2f} ({phi.equation})"))
        checks.append(cd_check(
            "W-SH-VN", f"{cap.clause}, {phi.clause}", f"{tag} Cortante en el plano φVn ≥ Vu",
            phi.value * cap.Vn_kN, sto.Vu, umbral=umbral, unit="kN", combo=sto.Vu_combo,
            equation=f"{cap.equation}; φVn = {phi.value:.2f}·min({cap.Vn_raw_kN:.0f}, {cap.Vn_max_kN:.0f}) = "
                     f"{phi.value * cap.Vn_kN:.0f} kN; Vu = {sto.Vu:.0f} kN",
        ))
        checks.append(cd_check(
            "W-SH-MAX", cap.clause,
            f"{tag} Tope de cortante de la sección (0.83√f'c·Acv)",
            phi.value * cap.Vn_max_kN, sto.Vu, umbral=umbral, unit="kN", combo=sto.Vu_combo,
            equation=f"φ·Vn,max = {phi.value:.2f}·{cap.Vn_max_kN:.0f} = {phi.value * cap.Vn_max_kN:.0f} kN",
            note="Si no cumple, aumentar espesor o f'c (no se resuelve con refuerzo).",
        ))

        # ---- cuantías, cortinas, separaciones
        rmin = rho_minimums(inp, s, mat, sto.Vu, bv, bh, dis, rt)
        checks.append(min_check("W-RHO-L", rmin.clause, f"{tag} Cuantía vertical del alma ρl ≥ ρl,min",
                                rl, rmin.rho_l, equation=f"ρl = {rl:.5f}; {rmin.equation}"))
        checks.append(min_check("W-RHO-T", rmin.clause, f"{tag} Cuantía horizontal ρt ≥ ρt,min",
                                rt, rmin.rho_t, equation=f"ρt = {rt:.5f}; {rmin.equation}"))
        ratio = aspect_ratio(inp, s).value
        if prm.rho_l_ge_rho_t and ratio <= 2.0:
            checks.append(min_check("W-RHO-LT", _cl(prm, "C.21.9.4.3"), f"{tag} hw/lw = {ratio:.2f} ≤ 2 ⇒ ρl ≥ ρt",
                                    rl, rt, equation=f"ρl = {rl:.5f} vs ρt = {rt:.5f}"))
        nc = curtains_required(s, mat, sto.Vu, dis)
        checks.append(min_check("W-CURT", nc.clause, f"{tag} Número de cortinas", web.curtains, nc.value,
                                equation=nc.equation))
        sv, sh = spacing_limits(s, dis)
        checks.append(ratio_check("W-SPC-V", sv.clause, f"{tag} Separación del vertical",
                                  web.vertical_spacing_mm / sv.value, 1.0, equation=f"s = {web.vertical_spacing_mm:.0f} mm; {sv.equation} = {sv.value:.0f}"))
        checks.append(ratio_check("W-SPC-H", sh.clause, f"{tag} Separación del horizontal",
                                  web.horizontal_spacing_mm / sh.value, 1.0, equation=f"s = {web.horizontal_spacing_mm:.0f} mm; {sh.equation} = {sh.value:.0f}"))

        # ---- empalmes
        sc, sw = _splice_checks(prm, sto, r, _in_zone(sto.s, hp, z0), tag)
        checks.extend(sc)
        if sw:
            warnings.append(sw)

        # ---- bordes
        v_hook = 0.083 * mat.lambda_ * mat.sqrt_fc * s.Acv_mm2 / 1e3
        for e in ENDS:
            be = r.end(e)
            rq = req[(story, e)]
            etag = f"{tag}[{e}]"
            if not prm.special_eb:  # DMI: borde con refuerzo concentrado según C.14.3.6
                if be is not None and prm.nonspecial_edge == "C.14.3.6":
                    rho_e = edge_rho(be, s.tw_mm)
                    if rho_e > 0.01:  # C.14.3.6 → C.7.10
                        lb = bar(be.bar)
                        dbt = bar(be.hoop_bar).db_mm if be.hoop_bar else 0.0
                        smax = min(16 * lb.db_mm, 48 * dbt, s.tw_mm) if be.hoop_bar else 0.0
                        sp = be.hoop_spacing_mm or math.inf
                        checks.append(ratio_check(
                            "W-EB-TIES", "C.14.3.6, C.7.10.5.2", f"{etag} Borde con ρ = {rho_e:.4f} > 0.01 requiere estribos",
                            sp / smax if smax else math.inf, 1.0,
                            equation=f"s = {sp:.0f} mm ≤ min(16db, 48dbt, tw) = {smax:.0f} mm"))
                continue

            if _uses(inp, EBMethod.DISPLACEMENT) and story == inp.critical.story and e in disp:
                di = disp[e]
                special_ok = be is not None and be.special
                checks.append(_info_ratio(
                    "W-EB-DEF", _cl(prm, "C.21.9.6.2"), f"{etag} EB por deformaciones: c/c_lim",
                    di.ratio, 1.0 / tol, di.required, special_ok,
                    combo=di.demand.combo if di.demand else None,
                    equation=f"c = {di.c_mm:.0f} mm (Pu = {di.demand.P if di.demand else 0:.0f} kN, Mn nominal); "
                             f"{di.c_lim.equation}",
                    note=prm.note,
                ))
            if _uses(inp, EBMethod.STRESS) and rq.sigma_ratio is not None:
                sig, sd = st.sigma[e]
                special_ok = be is not None and be.special
                checks.append(_info_ratio(
                    "W-EB-ESF", _cl(prm, "C.21.9.6.3"), f"{etag} EB por esfuerzos: σ/({prm.sigma_require}f'c)",
                    rq.sigma_ratio, 1.0 / tol, rq.required and "esfuerzos C.21.9.6.3" in rq.reasons,
                    special_ok, combo=sd.combo if sd else None,
                    equation=f"σ = Pu/Ag + Mu·y/I = {sig:.2f} MPa; límite {prm.sigma_require}·{mat.fc_MPa:.0f} = "
                             f"{prm.sigma_require * mat.fc_MPa:.2f} MPa; descontinuar si σ < "
                             f"{prm.sigma_discontinue * mat.fc_MPa:.2f} MPa",
                    note=prm.note,
                ))

            if rq.required:
                checks.extend(_special_eb_checks(inp, s, mat, r, e, be, rq, prm, cover, umbral, etag))
            elif be is not None and prm.nonspecial_edge == "C.21.9.6.5":
                rho_e = edge_rho(be, s.tw_mm)
                lim = 2.8 / mat.fy_MPa
                if rho_e > lim:
                    sp = be.hoop_spacing_mm if be.hoop_bar and be.hoop_spacing_mm else math.inf
                    checks.append(ratio_check(
                        "W-EB-NOESP", _cl(prm, "C.21.9.6.5(a)"), f"{etag} Borde no especial con ρ = {rho_e:.4f} > 2.8/fy",
                        sp / S_NONSPECIAL_MAX_MM, 1.0,
                        equation=f"ρ = {rho_e:.4f} > {lim:.4f} ⇒ refuerzo transversal (C.21.6.4.2) con s = "
                                 f"{sp:.0f} ≤ 200 mm"))
            if prm.hook_rule and not rq.required and sto.Vu >= v_hook:
                checks.append(min_check(
                    "W-H-HOOK", _cl(prm, "C.21.9.6.5(b)"), f"{etag} Horizontal con gancho estándar en el extremo",
                    1.0 if web.horizontal_hooked else 0.0, 1.0,
                    equation=f"Vu = {sto.Vu:.0f} ≥ 0.083λ√f'c·Acv = {v_hook:.0f} kN ⇒ gancho o estribo en U"))

    # ---- extensión vertical por deformaciones
    if disp:
        crit = inp.critical
        z0 = crit.z_bot_m
        z_end = max(s.z_top_m for s in inp.sections)
        for e, di in disp.items():
            if not di.required or di.h_req is None:
                continue
            prov = 0.0
            for sto in stories:
                if sto.s.z_bot_m < z0 - 1e-6:
                    continue
                be = reinf.for_story(sto.s.story).end(e)
                if be is None or not be.special:
                    break
                prov += sto.s.height_m
            need = min(di.h_req.value / 1000.0, z_end - z0)
            if di.h_req.value / 1000.0 > z_end - z0 + 1e-6:
                warnings.append(f"[{e}] La extensión vertical requerida del EB ({di.h_req.value / 1000:.2f} m) supera "
                                f"los pisos incluidos ({z_end - z0:.2f} m): continuar el EB en los pisos superiores.")
            checks.append(cd_check(
                "W-EB-LV", _cl(prm, "C.21.9.6.2(b)"), f"[{crit.story}][{e}] Extensión vertical del EB especial",
                prov, need, umbral=1.0, unit="m", combo=di.demand.combo if di.demand else None,
                equation=f"provista {prov:.2f} m; requerida {di.h_req.equation} (≤ altura disponible) = {need:.2f} m"))

    # ---- extensión del confinamiento en el apoyo (C.21.9.6.4d)
    crit_sto = inp.critical
    if prm.support_ext_rule and crit_sto.story == inp.sections[0].story:
        r0 = reinf.for_story(crit_sto.story)
        sp = [r0.end(e) for e in ENDS if r0.end(e) is not None and r0.end(e).special]
        if sp:
            need = _support_extension(inp, crit_sto, sp)
            if reinf.support_extension_mm is None:
                warnings.append(f"Extensión del confinamiento en el apoyo no indicada; requerida {need.value:.0f} mm "
                                f"({need.equation}).")
            else:
                checks.append(min_check("W-EB-DEV-V", _cl(prm, "C.21.9.6.4(d)"), "Extensión del confinamiento del EB en el apoyo",
                                        reinf.support_extension_mm, need.value, unit="mm", equation=need.equation))

    # ---- ALR (criterio de empresa, ratio)
    alr_lim = float(opts.company.get("wall_alr_limit", 0.35))
    alr_alert = float(opts.company.get("wall_alr_alert", 0.25))
    crit = next(s for s in stories if s.s.story == inp.critical.story)
    Ag = states[crit.s.story].props.A_mm2
    dmax = max(crit.demands, key=lambda d: d.P)
    alr = max(dmax.P, 0.0) * 1e3 / (crit.mat.fc_MPa * Ag)
    checks.append(ratio_check(
        "W-ALR", "Criterio de empresa (03_muros.md §3.7)", f"[{crit.s.story}] Relación de carga axial Pu/(f'c·Ag)",
        alr, alr_lim, combo=dmax.combo,
        equation=f"ALR = {max(dmax.P, 0):.0f}e3/({crit.mat.fc_MPa:.0f}·{Ag:.0f}) = {alr:.4f} ≤ {alr_lim}",
        note="ratio, no C/D; solo compresión"))
    if alr_alert < alr <= alr_lim:
        warnings.append(f"ALR = {alr:.3f} supera el nivel de alerta {alr_alert}.")

    # ---- pilas que comparten fuerza lateral
    if inp.pier_group is not None and prm.pier_group_cap:
        pg = inp.pier_group
        m = crit.mat
        cap = 0.66 * m.sqrt_fc * pg.Acv_total_mm2 / 1e3
        phi_g = min(_phi_shear(inp, sto, states[sto.s.story],
                               shear_capacity(inp, sto.s, sto.mat, rho_t(reinf.for_story(sto.s.story).web, sto.s.tw_mm), dis),
                               dis)[0].value for sto in stories)
        checks.append(cd_check("W-SH-GRP", "C.21.9.4.4", "Pilas con fuerza lateral común: Vn ≤ 0.66√f'c·ΣAcv",
                               phi_g * cap, pg.Vu_total_kN, umbral=umbral, unit="kN", combo=pg.combo,
                               equation=f"φ·0.66·{m.sqrt_fc:.3f}·{pg.Acv_total_mm2:.0f}/1e3 = {phi_g * cap:.0f} kN"))
    if any(s.is_pier for s in inp.sections) and inp.pier_group is None and prm.pier_group_cap:
        warnings.append("Segmento de muro (pila) sin PierGroup: el tope conjunto 0.66√f'c·ΣAcv (C.21.9.4.4) no se verificó.")

    for e, di in disp.items():
        trace.append(TraceStep(f"[{inp.critical.story}][{e}] c para C.21.9.6.2", "C.21.9.6.2",
                               di.c_lim.equation, f"c = {di.c_mm:.0f} mm; c/c_lim = {di.ratio:.3f} ⇒ "
                               f"{'requiere' if di.required else 'no requiere'} EB especial"))
    ws = tuple(dict.fromkeys(warnings))
    cks = tuple(checks)
    return DesignResult(ElementType.WALL, MODULE_VERSION, DesignResult.status_from(cks, ws), cks, reinf, ws,
                        tuple(trace))


def _yield_zone(inp: WallDesignInput, stories: list[_Story], prm: LevelRules):
    """(hp, z0): zona de fluencia probable sobre la sección crítica; None si el nivel no la usa."""
    z0 = inp.critical.z_bot_m
    if prm.ld_yield_factor <= 1.0 and prm.mech_t1_in_yield_zone:
        return None, z0
    crit = next(s for s in stories if s.s.story == inp.critical.story)
    ds = [d for d in crit.demands if d.seismic] or list(crit.demands)
    d = max(ds, key=lambda x: abs(x.M3))
    return yield_zone_height(inp.critical.lw_mm, d.M3, d.V2), z0


def _in_zone(s: WallSection, hp, z0: float) -> bool:
    return hp is not None and z0 - 1e-6 <= s.z_bot_m < z0 + hp.value / 1000.0 - 1e-6


def _splice_requirements(prm: LevelRules, sto: _Story, r: StoryReinforcement, zone: bool, frac: float = 1.0):
    mat = sto.mat
    v = lap_required(bar(r.web.vertical_bar), mat, prm, in_yield_zone=zone, longitudinal=True, fraction_spliced=frac)
    h = lap_required(bar(r.web.horizontal_bar), mat, prm, in_yield_zone=zone, longitudinal=False,
                     fraction_spliced=frac)
    ebs = [r.end(e) for e in ENDS if r.end(e) is not None]
    eb = None
    if ebs:
        big = max((bar(b.bar) for b in ebs), key=lambda b: b.number)
        eb = lap_required(big, mat, prm, in_yield_zone=zone, longitudinal=True, fraction_spliced=frac)
    return v, eb, h


def _splice_checks(prm: LevelRules, sto: _Story, r: StoryReinforcement, zone: bool, tag: str
                   ) -> tuple[list[Check], str | None]:
    sp = r.splices
    zt = "en zona de fluencia" if zone else "fuera de zona de fluencia"
    if sp is None:
        v, eb, h = _splice_requirements(prm, sto, r, zone)
        txt = f"vertical {v.value:.0f} mm" + (f", borde {eb.value:.0f} mm" if eb else "") + f", horizontal {h.value:.0f} mm"
        return [], f"{tag} Empalmes no indicados ({zt}); traslapos requeridos: {txt}."
    v, eb, h = _splice_requirements(prm, sto, r, zone, sp.fraction_spliced)
    out: list[Check] = []
    if sp.vertical_type == SpliceType.LAP:
        if sp.web_vertical_lap_mm is not None:
            out.append(cd_check("W-SPL-V", v.clause, f"{tag} Traslapo del vertical del alma {r.web.vertical_bar} ({zt})",
                                sp.web_vertical_lap_mm, v.value, umbral=1.0, unit="mm", equation=v.equation))
        if sp.boundary_lap_mm is not None and eb is not None:
            out.append(cd_check("W-SPL-EB", eb.clause, f"{tag} Traslapo del refuerzo de borde ({zt})",
                                sp.boundary_lap_mm, eb.value, umbral=1.0, unit="mm", equation=eb.equation))
    else:
        restricted = sp.vertical_type in (SpliceType.MECHANICAL_T1, SpliceType.WELDED)
        bad = restricted and zone and not prm.mech_t1_in_yield_zone
        clause = "C.12.14.3" if prm.level == Dissipation.DMI else prm.splice_clause
        if bad:
            eq = "tipo 1 / soldado no permitido donde la fluencia es probable (C.21.1.6.1, C.21.1.7.1)"
        elif prm.level == Dissipation.DMI:
            eq = "ubicación libre; el empalme debe desarrollar 1.25fy (C.12.14.3)"
        else:
            eq = "ubicación permitida; tipo 1 desarrolla 1.25fy, tipo 2 la resistencia especificada de la barra"
        out.append(min_check("W-SPL-MECH", clause, f"{tag} Empalme {sp.vertical_type} del vertical ({zt})",
                             0.0 if bad else 1.0, 1.0, equation=eq))
    if sp.horizontal_lap_mm is not None:
        out.append(cd_check("W-SPL-H", h.clause, f"{tag} Traslapo del horizontal {r.web.horizontal_bar}",
                            sp.horizontal_lap_mm, h.value, umbral=1.0, unit="mm", equation=h.equation))
    return out, None


def _cl(prm: LevelRules, clause: str) -> str:
    """Cita del artículo según el nivel: DMO remite a sus disposiciones (C.21.4) antes que a C.21.9."""
    return clause if prm.level == Dissipation.DES else f"{DMO_REF} → {clause}"


def _info_ratio(id_: str, clause: str, desc: str, value: float, limit: float, required: bool,
                special_ok: bool, *, combo: str | None, equation: str, note: str) -> Check:
    """Chequeo de 'requiere EB': cumple si no se requiere o si hay EB especial colocado."""
    txt = ("requiere EB especial" if required else "no requiere EB especial")
    if required:
        txt += " — colocado" if special_ok else " — NO colocado"
    return Check(id=id_, clause=clause, description=desc, kind="ratio", value=value, limit=limit,
                 passes=(not required) or special_ok, governing_combo=combo, equation=equation,
                 note="; ".join(x for x in (txt, note) if x))


def _support_extension(inp: WallDesignInput, s: WallSection, ebs: list[BoundaryElement]):
    from ..common.calc import Calc

    if inp.base_on_footing:
        return Calc(300.0, "mm", "C.21.9.6.4(d)", "EB termina en zapata/losa de cimentación ⇒ 300 mm")
    big = max((bar(b.bar) for b in ebs), key=lambda b: b.number)
    ld = ld_simplified(big, inp.materials_for(s), favorable=True)
    return Calc(ld.value, "mm", "C.21.9.6.4(d)", f"ld de la barra mayor {big.label}: {ld.equation}")


def _special_eb_checks(inp: WallDesignInput, s: WallSection, mat: Materials, r: StoryReinforcement, e: End,
                       be: BoundaryElement | None, rq: _EBReq, prm: LevelRules, cover: float, umbral: float,
                       etag: str) -> list[Check]:
    out: list[Check] = []
    L_req = rq.L_req
    provided = be.length_mm if (be is not None and be.special) else 0.0
    out.append(cd_check("W-EB-LH", L_req.clause, f"{etag} Longitud horizontal del EB especial ({', '.join(rq.reasons)})",
                        provided, L_req.value, umbral=1.0, unit="mm",
                        equation=f"L = {provided:.0f} mm; requerida {L_req.equation}"))
    if be is None or not be.special:
        return out
    hb, lb = bar(be.hoop_bar), bar(be.bar)
    s_h = be.hoop_spacing_mm
    cdm = core_dims(be.length_mm, s.tw_mm, cover, be.legs_across, be.legs_along)
    smax = eb_spacing_max(min(s.tw_mm, be.length_mm), lb.db_mm, cdm.hx_mm, prm.eb_spacing_model, hb.db_mm)
    out.append(ratio_check("W-EB-S", _cl(prm, smax.clause), f"{etag} Separación de estribos del EB", s_h / smax.value, 1.0,
                           equation=f"s = {s_h:.0f} mm; {smax.equation}"))
    if prm.hx_max_mm is not None:
        out.append(ratio_check("W-EB-HX", _cl(prm, "C.21.6.4.2"), f"{etag} Separación entre ramas hx ≤ {prm.hx_max_mm:.0f} mm",
                               cdm.hx_mm / prm.hx_max_mm, 1.0, equation=f"hx = {cdm.hx_mm:.0f} mm"))
    for idn, legs, bc, lab in (("W-EB-ASH-L", be.legs_across, cdm.bc_long_mm, "ramas a través del espesor"),
                               ("W-EB-ASH-T", be.legs_along, cdm.bc_thick_mm, "ramas a lo largo del muro")):
        rq_a = ash_required(prm.ash_coef, s_h, bc, mat.fc_MPa, mat.fyt)
        prov = legs * hb.area_mm2
        out.append(cd_check(idn, _cl(prm, rq_a.clause), f"{etag} Confinamiento Ash ({lab})", prov, rq_a.value, umbral=1.0,
                            unit="mm²", equation=f"Ash = {legs}·{hb.area_mm2:.0f} = {prov:.0f} mm²; {rq_a.equation}",
                            note=prm.note))
    if not prm.anchorage_rule:
        return out
    # anclaje del horizontal en el núcleo confinado
    bh = bar(r.web.horizontal_bar)
    avail = be.length_mm - cover - hb.db_mm
    _, ld, lh = horizontal_anchorage(bh, mat, avail)
    need = lh if r.web.horizontal_hooked else ld
    out.append(cd_check("W-EB-DEV-H", _cl(prm, "C.21.9.6.4(e)") + ", " + need.clause,
                        f"{etag} Desarrollo del horizontal {bh.label} dentro del núcleo del EB "
                        f"({'con gancho' if r.web.horizontal_hooked else 'recto'})",
                        avail, need.value, umbral=1.0, unit="mm",
                        equation=f"disponible L − rec − dbe = {avail:.0f} mm; {need.equation}"))
    return out


# =========================================================================== diseño


def _design_web(inp: WallDesignInput, sto: _Story, phi: float, opts: DesignOptions) -> WebReinforcement:
    s, mat, dis = sto.s, sto.mat, level_rules(opts)
    curt = int(curtains_required(s, mat, sto.Vu, dis).value)
    curt = max(curt, int(opts.company.get("wall_min_curtains", 1)))
    sv, sh = spacing_limits(s, dis)
    cands = candidate_bars(opts.allowed_bars, tuple(opts.company.get("wall_mesh_bars", DEFAULT_MESH_BARS)))
    cap0 = shear_capacity(inp, s, mat, 0.0, dis)  # Vc
    cap1 = shear_capacity(inp, s, mat, 1.0, dis)  # Vs por unidad de ρt
    rho_shear = max(0.0, (sto.Vu / phi - cap0.Vc_kN) / cap1.Vs_kN)

    def req_t(b: Bar) -> float:
        rm = rho_minimums(inp, s, mat, sto.Vu, b, b, dis, rho_shear)
        return max(rm.rho_t, rho_shear)

    h = select_mesh(req_t, s.tw_mm, curt, sh.value, cands)
    ratio = aspect_ratio(inp, s).value

    def req_l(b: Bar) -> float:
        rm = rho_minimums(inp, s, mat, sto.Vu, b, h.bar, dis, h.rho)
        need = rm.rho_l
        if dis.rho_l_ge_rho_t and ratio <= 2.0:
            need = max(need, h.rho)  # C.21.9.4.3 (DES, DMO)
        return need

    v = select_mesh(req_l, s.tw_mm, curt, sv.value, cands)
    return WebReinforcement(curt, v.bar.label, v.spacing_mm, h.bar.label, h.spacing_mm)


@dataclass
class _EndPlan:
    min_len: float = 0.0
    special: bool = False


def _edge_candidates(opts: DesignOptions) -> list[tuple[Bar, int] | None]:
    eb = candidate_bars(opts.allowed_bars, tuple(opts.company.get("wall_edge_bars", DEFAULT_EDGE_BARS)))
    out: list[tuple[Bar, int] | None] = [None]
    for p in range(1, MAX_EDGE_PAIRS + 1):
        for b in eb:  # primero aumentar calibre, luego número (03_muros.md §5.3)
            out.append((b, p))
    return out


def _build_story(inp: WallDesignInput, sto: _Story, web: WebReinforcement, cand: tuple[Bar, int] | None,
                 plans: dict[End, _EndPlan], opts: DesignOptions, cover: float, prm: LevelRules
                 ) -> StoryReinforcement:
    s, mat = sto.s, sto.mat
    hoops = candidate_bars(opts.allowed_bars, DEFAULT_HOOP_BARS)
    ends: dict[End, BoundaryElement | None] = {}
    hooked = False
    v_hook = 0.083 * mat.lambda_ * mat.sqrt_fc * s.Acv_mm2 / 1e3
    for e in ENDS:
        pl = plans[e]
        if cand is None and not pl.special:
            ends[e] = None
            if prm.hook_rule and sto.Vu >= v_hook:
                hooked = True
            continue
        b, pairs = cand if cand is not None else (candidate_bars(opts.allowed_bars, DEFAULT_EDGE_BARS)[0], 2)
        off = cover + hoops[0].db_mm + b.db_mm / 2.0
        zone = 2 * off + (pairs - 1) * bar_pitch_mm(b, opts.aggregate_max_mm)
        L = ceil_step(max(zone, pl.min_len, s.tw_mm))
        if not pl.special:
            be = BoundaryElement(L, b.label, 2 * pairs)
            if prm.nonspecial_edge == "C.21.9.6.5" and edge_rho(be, s.tw_mm) > 2.8 / mat.fy_MPa:
                hb = hoops[0]
                be = BoundaryElement(L, b.label, 2 * pairs, False, hb.label, floor_step(S_NONSPECIAL_MAX_MM), 2, 2)
            elif prm.nonspecial_edge == "C.14.3.6" and edge_rho(be, s.tw_mm) > 0.01:
                hb = hoops[0]
                sp = floor_step(min(16 * b.db_mm, 48 * hb.db_mm, s.tw_mm))
                be = BoundaryElement(L, b.label, 2 * pairs, False, hb.label, sp, 2, 2)
            if prm.hook_rule and sto.Vu >= v_hook:
                hooked = True
            ends[e] = be
            continue
        # EB especial: anclaje del horizontal y estribos
        bh = bar(web.horizontal_bar)
        for _ in range(10):
            hd = design_hoops(L, s.tw_mm, cover, b.db_mm, mat, prm.ash_coef, hoops, prm.eb_spacing_model,
                              prm.hx_max_mm or HX_MAX_MM)
            avail = L - cover - bar(hd.hoop_bar).db_mm
            need_hook, ld, lh = horizontal_anchorage(bh, mat, avail)
            if need_hook and prm.anchorage_rule:
                hooked = True
                if lh.value > avail:
                    L = ceil_step(lh.value + cover + bar(hd.hoop_bar).db_mm)
                    continue
            break
        pairs_eb = max(pairs, hd.legs_across)
        if pairs_eb > pairs:
            zone = 2 * off + (pairs_eb - 1) * bar_pitch_mm(b, opts.aggregate_max_mm)
            if zone > L:
                L = ceil_step(zone)
                hd = design_hoops(L, s.tw_mm, cover, b.db_mm, mat, prm.ash_coef, hoops, prm.eb_spacing_model,
                                  prm.hx_max_mm or HX_MAX_MM)
                pairs_eb = max(pairs_eb, hd.legs_across)
        ends[e] = BoundaryElement(L, b.label, 2 * pairs_eb, True, hd.hoop_bar, hd.spacing_mm,
                                  hd.legs_across, hd.legs_along)
    if hooked:
        web = WebReinforcement(web.curtains, web.vertical_bar, web.vertical_spacing_mm, web.horizontal_bar,
                               web.horizontal_spacing_mm, True)
    return StoryReinforcement(s.story, web, ends["neg"], ends["pos"])


def design(inp: WallDesignInput, demands: DemandSet, opts: DesignOptions) -> DesignResult:
    warnings = _validate(inp, opts)
    stories = _stories(inp, demands)
    cover = _cover(inp, opts)
    prm = level_rules(opts)
    umbral = opts.umbral_cd
    cands = _edge_candidates(opts)
    trace: list[TraceStep] = []

    phi: dict[str, float] = {s.s.story: 0.75 for s in stories}
    webs = {s.s.story: _design_web(inp, s, phi[s.s.story], opts) for s in stories}
    idx = {s.s.story: 0 for s in stories}
    plans: dict[str, dict[End, _EndPlan]] = {s.s.story: {e: _EndPlan() for e in ENDS} for s in stories}
    reinf: dict[str, StoryReinforcement] = {}

    for _ in range(6):
        changed = False
        for sto in stories:
            k = sto.s.story
            # flexo-compresión: primer candidato (desde el actual) que cumple en todas las combinaciones
            while True:
                r = _build_story(inp, sto, webs[k], cands[idx[k]], plans[k], opts, cover, prm)
                st = _analyze(inp, sto, r, cover, full=False)
                if _pm_ok(st, umbral) or idx[k] == len(cands) - 1:
                    break
                idx[k] += 1
                changed = True
            # φ de cortante (C.9.3.4a) con la flexión resultante
            cap = shear_capacity(inp, sto.s, sto.mat, rho_t(webs[k], sto.s.tw_mm), prm)
            ph = _phi_shear(inp, sto, st, cap, prm)[0].value
            if ph < phi[k] - 1e-9:
                phi[k] = ph
                webs[k] = _design_web(inp, sto, ph, opts)
                r = _build_story(inp, sto, webs[k], cands[idx[k]], plans[k], opts, cover, prm)
                changed = True
            if reinf.get(k) != r:
                reinf[k] = r
        # elementos de borde con el refuerzo actual
        states = {s.s.story: _analyze(inp, s, reinf[s.s.story], cover) for s in stories}
        req, _ = _requirements(inp, stories, states, opts, prm)
        for sto in stories:
            k = sto.s.story
            for e in ENDS:
                rq = req[(k, e)]
                pl = plans[k][e]
                new_len = max(pl.min_len, ceil_step(rq.L_req.value)) if rq.required else pl.min_len
                new_special = pl.special or rq.required
                if new_len != pl.min_len or new_special != pl.special:
                    plans[k][e] = _EndPlan(new_len, new_special)
                    changed = True
            if changed:
                reinf[k] = _build_story(inp, sto, webs[k], cands[idx[k]], plans[k], opts, cover, prm)
        if not changed:
            break
    else:
        warnings.append("El diseño no convergió en 6 iteraciones; revisar resultados.")

    hp, z0 = _yield_zone(inp, stories, prm)
    for sto in stories:
        k = sto.s.story
        r = reinf[k]
        v, eb, h = _splice_requirements(prm, sto, r, _in_zone(sto.s, hp, z0))
        reinf[k] = StoryReinforcement(k, r.web, r.end_neg, r.end_pos, SpliceDetail(
            SpliceType.LAP, ceil_step(v.value), ceil_step(eb.value) if eb else None, ceil_step(h.value)))

    support = None
    r0 = reinf[inp.sections[0].story]
    sp = [r0.end(e) for e in ENDS if r0.end(e) is not None and r0.end(e).special]
    if sp and inp.critical.story == inp.sections[0].story:
        support = ceil_step(_support_extension(inp, inp.critical, sp).value)
    out = WallReinforcement(tuple(reinf[s.s.story] for s in stories), support)
    for sto in stories:
        k = sto.s.story
        w = webs[k]
        trace.append(TraceStep(
            f"[{k}] Malla propuesta", "C.21.9.2, C.21.9.4",
            f"{w.curtains} cortina(s): vertical {w.vertical_bar} c/{w.vertical_spacing_mm:.0f} mm "
            f"(ρl = {rho_l(w, sto.s.tw_mm):.5f}); horizontal {w.horizontal_bar} c/{w.horizontal_spacing_mm:.0f} mm "
            f"(ρt = {rho_t(w, sto.s.tw_mm):.5f}); φ cortante = {phi[k]:.2f}",
            "propuesta"))
    return _evaluate(inp, stories, out, opts, warnings, trace)


def check(inp: WallDesignInput, provided: WallReinforcement, demands: DemandSet, opts: DesignOptions) -> DesignResult:
    warnings = _validate(inp, opts)
    stories = _stories(inp, demands)
    for s in stories:
        provided.for_story(s.s.story)  # error explícito si falta
    return _evaluate(inp, stories, provided, opts, warnings, [])
