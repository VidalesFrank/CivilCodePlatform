"""design()/check() de muros no estructurales de mampostería — NSR-10 A.9 + Título D + Apéndice C-D.

design() decide, por paño: si basta mampostería no reforzada (cuando la Tabla A.9.5-1 la permite),
o la barra vertical y su separación (inyectando solo las celdas reforzadas, o todas si el cortante lo
exige), el refuerzo de junta (fachadas reforzadas), y las dovelas de anclaje (barra, separación y
empotramiento para lograr el tipo de anclaje que exige el grado de desempeño). Para todo el muro
decide la estrategia de A.9.4.1 (separado con holgura ≥ deriva, o adosado si se da su capacidad de
deriva). check() verifica una solución dada con las mismas funciones.

Supuestos explícitos (ver 07_no_estructurales.md §12):
- Paño apoyado arriba y abajo: viga simple con carga uniforme Fp/h: Mu = Fp·h/8, Vu = R = Fp/2;
  ax en el apoyo SUPERIOR (el mayor de los dos, A.9.4.2.1).
- Voladizo: Mu = Fp·h/2 (+ carga lineal en la corona), Vu = R = Fp (+ P); ax en la base.
- Fp no lleva factor de carga (A.9.4-1 ya está a nivel de resistencia, B.2.4.2.4). Flexión con la
  carga axial mínima 0.9D (B.2.4-7) a media altura (apoyado) o en la base (voladizo).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace

from ..common.checks import cd_check, min_check, ratio_check
from ..common.development import ldh
from ..common.materials import Materials
from ..common.rebar import Bar, bar, bars
from ..types import Check, DemandSet, DesignOptions, DesignResult, ElementType, TraceStep
from .anchorage import anchorage_type, dowel_capacity_per_m, max_hef_mm
from .inputs import (
    AnchorageType,
    AnchorSlab,
    Dowel,
    GroutFill,
    HazardZone,
    JointReinforcement,
    NSWallInput,
    NSWallKind,
    NSWallReinforcement,
    Panel,
    PanelReinforcement,
    PerformanceGrade,
    Separation,
    UseGroup,
)
from .levels import MIN_GRADE, LevelRules, level_rules, table_row, unreinforced_permitted
from .masonry import flexure_reinforced, ft_allowable, ld_grout, shear_capacity, unreinforced_stress
from .seismic_force import ax_at, fp

VERSION = "0.1.0"
DEFAULT_BARS = ("#3", "#4", "#5")
SPACINGS_M = (0.2, 0.4, 0.6, 0.8, 1.0, 1.2, 1.6, 2.0, 2.4)
JOINT_WIRES_MM = (4.0, 5.0, 6.0)
JOINT_SPACINGS_M = (0.6, 0.4, 0.2)  # D.7.3.3(a): ≤ 600 mm


# ------------------------------------------------------------------------------ demandas


@dataclass(frozen=True)
class Case:
    """Una combinación para el paño. Mu, Vu a nivel de resistencia; M_asd para la no reforzada."""

    name: str
    clause: str
    Mu: float  # kN·m/m
    Vu: float  # kN/m (= reacción en el apoyo crítico)
    R_anchor: float  # kN/m demanda en las dovelas (incluye 3.0 de A.9.4.10 / 1.4 de A.9.5.4)
    kD_strength: float  # factor de D para la carga axial favorable (0.9 / 1.2)
    M_asd: float  # momento en servicio para esfuerzos admisibles
    kD_asd: float


@dataclass(frozen=True)
class PanelAnalysis:
    panel: Panel
    hx_m: float
    ax: float
    ap: float
    Rp: float
    Wp: float  # kN/m
    Fp: float  # kN/m
    Fp_min_governs: bool
    h_eff_m: float
    P_crit_D: float  # kN/m peso propio sobre la sección crítica (sin factor)
    cases: tuple[Case, ...]
    trace: tuple[TraceStep, ...]


def analyze_panel(inp: NSWallInput, p: Panel, Rp: float, ap: float) -> PanelAnalysis:
    site, m, kind = inp.site, inp.masonry, inp.kind
    cant = kind.cantilever
    hx = p.support_elev_m if cant else p.support_elev_m + p.height_m
    ax_c = ax_at(site, hx)
    Wp = m.gamma_kN_m3 * m.t_m * p.height_m
    fp_c, gov_min = fp(site, ax_c.value, ap, Rp, Wp)
    Fp, h = fp_c.value, p.height_m
    conn = 3.0 if kind.facade else 1.0  # A.9.4.10: pernos, tornillos y espigos de fachadas para 3.0·Fp
    P = inp.top_line_load_kN_m or 0.0
    cases: list[Case] = []
    if cant:
        P_D = Wp
        cases.append(Case("1.0E + 1.0L", "B.2.4-5, A.9.4-1", Fp * h / 2 + P * h, Fp + P, conn * Fp + P, 0.9,
                          0.7 * Fp * h / 2, 0.6))
        if P > 0:
            cases.append(Case("1.6L", "B.2.4-2", 1.6 * P * h, 1.6 * P, 1.6 * P, 1.2, P * h, 1.0))
    else:
        P_D = Wp / 2.0
        cases.append(Case("1.0E", "B.2.4-7, A.9.4-1", Fp * h / 8, Fp / 2, conn * Fp / 2, 0.9, 0.7 * Fp * h / 8, 0.6))
    trace = [
        TraceStep("Aceleración en el apoyo", ax_c.clause, ax_c.equation, f"ax = {ax_c.value:.4f} g (hx = {hx:.2f} m)"),
        TraceStep("Peso del paño", "A.9.4.2", f"Wp = γ·t·h = {m.gamma_kN_m3}·{m.t_m}·{h}", f"{Wp:.3f} kN/m"),
        TraceStep("Fuerza sísmica Fp", fp_c.clause, fp_c.equation,
                  f"Fp = {Fp:.3f} kN/m" + (" (gobierna el mínimo Aa·I/2)" if gov_min else "")),
    ]
    q = inp.wind_pressure_kPa
    if q is not None and q > 0:
        Fw = q * h
        if Fw > 0.7 * Fp:  # A.9.5.4
            if cant:
                cases.append(Case("1.6W", "B.2.4-4, A.9.5.4", 1.6 * Fw * h / 2, 1.6 * Fw, 1.4 * Fw, 0.9,
                                  Fw * h / 2, 0.6))
            else:
                cases.append(Case("1.6W", "B.2.4-6, A.9.5.4", 1.6 * Fw * h / 8, 1.6 * Fw / 2, 1.4 * Fw / 2, 0.9,
                                  Fw * h / 8, 0.6))
        trace.append(TraceStep("Viento en fachada", "A.9.5.4", f"Fw = q·h = {q}·{h} = {Fw:.3f} kN/m; 0.7·Fp = "
                               f"{0.7 * Fp:.3f}", "gobierna el viento" if Fw > 0.7 * Fp else "no gobierna"))
    return PanelAnalysis(p, hx, ax_c.value, ap, Rp, Wp, Fp, gov_min, (2.0 if cant else 1.0) * h, P_D,
                         tuple(cases), tuple(trace))


# ------------------------------------------------------------------------------ verificaciones


@dataclass
class PanelEval:
    checks: list[Check] = field(default_factory=list)
    trace: list[TraceStep] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def ok(self, target: float = 1.0) -> bool:
        for c in self.checks:
            if c.kind == "cd" and c.value < max(target, c.limit) - 1e-9:
                return False
            if c.kind == "ratio" and not c.passes:
                return False
        return True


def _slab_for(inp: NSWallInput, p: Panel) -> AnchorSlab:
    """Concreto de anclaje del paño (el espesor del paño, si se da, manda: p. ej. viga de borde)."""
    if p.slab_thickness_mm is None:
        return inp.anchor_slab
    return replace(inp.anchor_slab, slab_thickness_mm=p.slab_thickness_mm)


def _ap(inp: NSWallInput, reinforced: bool) -> float:
    return inp.ap_override if inp.ap_override is not None else table_row(inp.kind, reinforced).ap


def evaluate_panel(inp: NSWallInput, pr: PanelReinforcement, grade: PerformanceGrade, rules: LevelRules,
                   opts: DesignOptions) -> tuple[PanelEval, PanelAnalysis]:
    p = next(x for x in inp.panels if x.name == pr.panel)
    m, kind, tag = inp.masonry, inp.kind, f"ns.{p.name}"
    slab = _slab_for(inp, p)
    reinforced = pr.bar is not None
    row = table_row(kind, reinforced)
    a_type = anchorage_type(pr.dowel)
    an = analyze_panel(inp, p, a_type.Rp, _ap(inp, reinforced))
    ev = PanelEval(trace=list(an.trace))
    um = opts.umbral_cd

    # Tabla A.9.5-1: elemento permitido y anclaje mínimo para el grado
    req = row.anchorage(grade)
    if req is None:
        ev.checks.append(min_check(f"{tag}.permitted", "A.9.5.3, Tabla A.9.5-1",
                                   f"{row.label}: no se permite con grado {grade}", 0.0, 1.0))
    else:
        ev.checks.append(ratio_check(f"{tag}.anchor_type", f"Tabla A.9.5-1, {req.clause}",
                                     f"Anclaje provisto ({a_type}) ≥ requerido ({req}) para grado {grade}",
                                     float(max(0, req.rank - a_type.rank)), 0.0,
                                     equation=f"déficit de categoría = max(0, {req.rank} − {a_type.rank}); "
                                              f"Rp = {a_type.Rp} ({a_type.clause})"))
    if a_type == AnchorageType.WET:
        ev.warnings.append(f"Paño {p.name}: anclaje húmedo (sin anclaje mecánico). A.9.4.5 exige un amarre que "
                           "resista tracción y compresión sin contar con fricción ni con la adherencia del mortero.")

    for c in an.cases:
        P_u = c.kD_strength * an.P_crit_D
        if reinforced:
            b = bar(pr.bar)  # type: ignore[arg-type]
            fl = flexure_reinforced(m, pr.grout, b, pr.spacing_m, P_u, an.h_eff_m)  # type: ignore[arg-type]
            ev.checks.append(cd_check(f"{tag}.flex[{c.name}]", "D.5.7.2 (D.5.7-1), D.5.1.5.1",
                                      "Flexión fuera del plano φ·Re·Mn ≥ Mu", fl.phi_Re_Mn, c.Mu, umbral=um,
                                      unit="kN·m/m", combo=c.name, equation=fl.equation))
        else:
            ft_net, fb, eq = unreinforced_stress(m, pr.grout, c.M_asd, c.kD_asd * an.P_crit_D)
            Ft = ft_allowable(m, pr.grout)
            ev.checks.append(cd_check(f"{tag}.flex_urm[{c.name}]", f"D.9.3.1, {Ft.clause}, A.9.4.7",
                                      "Mampostería no reforzada: tracción por flexión ≤ Ft (esfuerzos admisibles)",
                                      Ft.value, max(ft_net, 0.0), umbral=um, unit="MPa", combo=c.name,
                                      equation=f"{eq}; {Ft.equation}"))
        phiV = shear_capacity(m, pr.grout)
        ev.checks.append(cd_check(f"{tag}.shear[{c.name}]", phiV.clause, "Cortante fuera del plano φVn ≥ Vu",
                                  phiV.value, c.Vu, umbral=um, unit="kN/m", combo=c.name, equation=phiV.equation))

    if reinforced:
        b = bar(pr.bar)  # type: ignore[arg-type]
        P_u = 0.9 * an.P_crit_D
        fl = flexure_reinforced(m, pr.grout, b, pr.spacing_m, P_u, an.h_eff_m)  # type: ignore[arg-type]
        ev.checks.append(ratio_check(f"{tag}.rho_max", "D.5.7.2", "ρ ≤ 0.5·ρb", fl.rho, 0.5 * fl.rho_b,
                                     equation=f"ρ = As/(b·d) = {fl.rho:.5f}; ρb = {fl.rho_b:.5f}"))
        Ae = 1000.0 * m.t_net(pr.grout) * 1000.0
        ev.checks.append(ratio_check(f"{tag}.axial", "D.5.7.2", "Pu < 0.10·f'm·Ae (fuera de este rango aplica D.5.7.3)",
                                     1.2 * an.P_crit_D * 1e3, 0.10 * m.fm_MPa * Ae, unit="N/m"))
        ev.checks.append(ratio_check(f"{tag}.s_max", rules.detailing_clause, "Separación del refuerzo vertical",
                                     pr.spacing_m, rules.reinforced_s_max_m, unit="m"))  # type: ignore[arg-type]
        if kind.facade:
            Ag = m.t_m * 1000.0 * 1000.0
            rho_v = b.area_mm2 / pr.spacing_m / Ag * 1000.0  # type: ignore[operator]
            rho_h = pr.joint.area_mm2_per_m / Ag * 1000.0 if pr.joint else 0.0
            ev.checks.append(min_check(f"{tag}.rho_v", "D.7.3.1(a)", "Cuantía vertical mínima (mampostería reforzada)",
                                       rho_v, rules.reinforced_rho_min))
            ev.checks.append(min_check(f"{tag}.rho_h", "D.7.3.1(a), D.7.3.3(a)",
                                       "Cuantía horizontal mínima (mampostería reforzada)", rho_h, rules.reinforced_rho_min))
            ev.checks.append(min_check(f"{tag}.rho_sum", "D.7.3.1(b)", "ρv + ρh ≥ 0.0020", rho_v + rho_h,
                                       rules.reinforced_rho_sum))
            ev.checks.append(min_check(f"{tag}.rho_v_half", "D.7.3.1(c)", "ρv ≥ ρh/2", rho_v, rho_h / 2.0))
        lg = ld_grout(b, m)
        ev.trace.append(TraceStep("Traslapo dovela–barra en el mortero de relleno", lg.clause, lg.equation,
                                  f"ls = ld = {lg.value:.0f} mm (D.4.2.5.3)"))

    # Anclaje (dovelas)
    R = max(c.R_anchor for c in an.cases)
    gov = max(an.cases, key=lambda c: c.R_anchor).name
    if pr.dowel is not None:
        cap, _dc = dowel_capacity_per_m(pr.dowel, slab, rules)
        ev.checks.append(cd_check(f"{tag}.anchor", cap.clause + ", A.9.4.5" + (", A.9.4.10" if kind.facade else ""),
                                  "Dovelas: cortante de diseño ≥ reacción del paño", cap.value, R, umbral=um,
                                  unit="kN/m", combo=gov, equation=cap.equation))
        hmax = max_hef_mm(slab)
        if hmax is not None:
            ev.checks.append(ratio_check(f"{tag}.hef", "C-D.8.5", "Empotramiento de la dovela vs espesor de losa",
                                         pr.dowel.hef_mm, hmax, unit="mm"))
        if kind.cantilever:
            t_slab = slab.slab_thickness_mm
            if t_slab is None:
                raise ValueError(f"Paño {p.name}: el voladizo requiere slab_thickness_mm para desarrollar las "
                                 "dovelas que transmiten el momento (C.12.5)")
            db = bar(pr.dowel.bar)
            mat = Materials(max(slab.fc_MPa, 10.0), slab.fya_MPa)
            l_h = ldh(db, mat)
            avail = t_slab - 20.0  # recubrimiento libre inferior de losa (C.7.7.1)
            ev.checks.append(min_check(f"{tag}.dowel_dev", l_h.clause, "Desarrollo con gancho de la dovela en la losa",
                                       avail, l_h.value, unit="mm", equation=l_h.equation))
            if not reinforced:
                ev.warnings.append(f"Paño {p.name}: voladizo no reforzado; las dovelas solo transmiten cortante.")
        ev.trace.append(TraceStep("Demanda en dovelas", "A.9.4.5" + (", A.9.4.10" if kind.facade else ""),
                                  ("3.0·" if kind.facade else "") + "reacción del paño", f"R = {R:.3f} kN/m ({gov})"))
    return ev, an


def drift_checks(inp: NSWallInput, sep: Separation, gap_mm: float | None, grade: PerformanceGrade) -> list[Check]:
    out: list[Check] = []
    lim = inp.site.drift_limit
    for p in inp.panels:
        tag = f"ns.{p.name}"
        out.append(ratio_check(f"{tag}.drift_a64", "A.6.4.1 (Tabla A.6.4-1), A.9.4.3",
                               "Deriva de diseño del piso ≤ límite de la estructura", p.drift_ratio, lim))
        delta = p.drift_ratio * p.hpi * 1000.0
        if sep == Separation.SEPARATED:
            out.append(min_check(f"{tag}.gap", "A.9.4.1(a), A.9.4.3, A.9.4.10",
                                 "Holgura de separación ≥ desplazamiento relativo del piso", gap_mm or 0.0, delta,
                                 unit="mm", equation=f"Δ = deriva·hpi = {p.drift_ratio}·{p.hpi * 1000:.0f} = {delta:.1f} mm"))
        else:
            cap = inp.drift_capacity_ratio
            if cap is None:
                raise ValueError("Muro adosado (A.9.4.1(b)): drift_capacity_ratio (capacidad de deriva del muro para "
                                 f"su grado de desempeño) es obligatorio — grado {grade}")
            out.append(min_check(f"{tag}.drift_cap", "A.9.4.1(b), A.9.5.6, Tabla A.9.5-1 notas 1-2",
                                 "Capacidad de deriva del muro adosado ≥ deriva de diseño", cap, p.drift_ratio))
    return out


def _resolve_grade(inp: NSWallInput) -> tuple[PerformanceGrade, Check]:
    gmin = MIN_GRADE[inp.site.use_group]
    g = inp.grade or gmin
    return g, _grade_check(g, gmin, inp.site.use_group)


def _grade_check(g: PerformanceGrade, gmin: PerformanceGrade, group: UseGroup) -> Check:
    rk = {PerformanceGrade.BAJO: 1, PerformanceGrade.BUENO: 2, PerformanceGrade.SUPERIOR: 3}
    return ratio_check("ns.grade", "A.9.2.3 (Tabla A.9.2-1)",
                       f"Grado de desempeño {g} ≥ mínimo {gmin} (grupo {group})", float(max(0, rk[gmin] - rk[g])),
                       0.0, equation=f"déficit de grado = max(0, {rk[gmin]} − {rk[g]})")


def _exempt(inp: NSWallInput) -> bool:
    return inp.site.zone == HazardZone.BAJA and inp.site.use_group in (UseGroup.I, UseGroup.II)


def _exempt_result() -> DesignResult:
    chk = ratio_check("ns.exempt", "A.9.1.3", "Edificación de grupo I/II en zona de amenaza baja: exenta de A.9",
                      0.0, 1.0)
    return DesignResult(ElementType.NONSTRUCTURAL_WALL, VERSION, "warn", (chk,), None,
                        ("Exenta del Capítulo A.9 (A.9.1.3); verificar otras solicitaciones del Título B (A.9.4.6).",),
                        (TraceStep("Exención", "A.9.1.3", "grupo de uso I o II y zona de amenaza sísmica baja",
                                   "no requiere diseño sísmico"),))


# ------------------------------------------------------------------------------ diseño


def _candidate_bars(opts: DesignOptions) -> tuple[Bar, ...]:
    return bars(opts.allowed_bars) if opts.allowed_bars else bars(DEFAULT_BARS)


def _design_dowel(inp: NSWallInput, p: PanelReinforcement, required: AnchorageType, grade: PerformanceGrade,
                  rules: LevelRules, opts: DesignOptions, cands: tuple[Bar, ...]) -> PanelReinforcement | None:
    """Dovela mínima (acero por metro) que cumple el tipo requerido y la resistencia."""
    want = AnchorageType.NON_DUCTILE if required.rank < AnchorageType.NON_DUCTILE.rank else required
    panel = next(x for x in inp.panels if x.name == p.panel)
    hmax = max_hef_mm(_slab_for(inp, panel))
    best: tuple[float, PanelReinforcement] | None = None
    spacings = (p.spacing_m,) if p.spacing_m is not None else SPACINGS_M[:6]
    if inp.kind.cantilever and p.bar is not None:  # la dovela continúa la barra vertical: transmite su tracción
        cands = tuple(b for b in cands if b.area_mm2 >= bar(p.bar).area_mm2)
    for b in cands:
        if want.rank >= AnchorageType.DUCTILE.rank:
            hefs = [math.floor(8 * b.db_mm / 5) * 5 + 5 + 25 * k for k in range(12)]
        else:
            hefs = [math.floor(8 * b.db_mm / 5) * 5]
        for s in spacings:
            for hef in hefs:
                if hmax is not None and hef > hmax + 1e-9:
                    break
                cand = PanelReinforcement(p.panel, p.grout, p.bar, p.spacing_m, Dowel(b.label, s, hef), p.joint)
                if anchorage_type(cand.dowel).rank < want.rank:
                    continue
                ev, _ = evaluate_panel(inp, cand, grade, rules, opts)
                anchor_ok = all(c.passes and (c.kind != "cd" or c.value >= 1.0) for c in ev.checks
                                if c.id.endswith((".anchor", ".hef", ".dowel_dev")))
                if anchor_ok:
                    key = b.area_mm2 / s + hef * 1e-6
                    if best is None or key < best[0]:
                        best = (key, cand)
                    break
    return best[1] if best else None


def _joint_for(inp: NSWallInput, b: Bar, s: float, rules: LevelRules) -> JointReinforcement | None:
    Ag = inp.masonry.t_m * 1e6
    rho_v = b.area_mm2 / s / Ag * 1000.0
    need = max(rules.reinforced_rho_min, rules.reinforced_rho_sum - rho_v)
    if rho_v < need / 2.0 - 1e-12:  # D.7.3.1(c)
        need = 2.0 * rho_v
    for sp in JOINT_SPACINGS_M:
        for w in JOINT_WIRES_MM:
            j = JointReinforcement(w, sp)
            if j.area_mm2_per_m / Ag * 1000.0 >= need - 1e-12:
                return j
    return None


def design_panel(inp: NSWallInput, p: Panel, grade: PerformanceGrade, rules: LevelRules,
                 opts: DesignOptions) -> tuple[PanelReinforcement | None, PanelEval | None]:
    m, kind = inp.masonry, inp.kind
    cands = _candidate_bars(opts)
    base_grout = m.grout
    options: list[tuple[GroutFill, bool]] = []
    if unreinforced_permitted(kind, grade):
        options.append((GroutFill.NONE if base_grout != GroutFill.FULL else GroutFill.FULL, False))
    for g in ((GroutFill.FULL,) if base_grout == GroutFill.FULL else (GroutFill.REINFORCED_CELLS, GroutFill.FULL)):
        options.append((g, True))
    for grout, reinforced in options:
        if grout != GroutFill.FULL and m.t_eff_m is None:
            continue
        if reinforced and kind == NSWallKind.FACADE_CONFINED:
            continue
        row = table_row(kind, reinforced)
        req = row.anchorage(grade)
        if req is None:
            continue
        if not reinforced:
            trial = PanelReinforcement(p.name, grout)
            sol = _design_dowel(inp, trial, req, grade, rules, opts, cands)
            if sol is None:
                continue
            ev, _ = evaluate_panel(inp, sol, grade, rules, opts)
            if ev.ok():
                return sol, ev
            continue
        best: tuple[float, PanelReinforcement, PanelEval] | None = None
        for b in cands:
            for s in reversed(SPACINGS_M):
                if s > rules.reinforced_s_max_m + 1e-9:
                    continue
                joint = _joint_for(inp, b, s, rules) if kind.facade else None
                if kind.facade and joint is None:
                    continue
                trial = PanelReinforcement(p.name, grout, b.label, s, None, joint)
                sol = _design_dowel(inp, trial, req, grade, rules, opts, cands)
                if sol is None:
                    continue
                ev, _ = evaluate_panel(inp, sol, grade, rules, opts)
                if ev.ok():
                    key = b.area_mm2 / s + (sol.dowel.hef_mm * 1e-6 if sol.dowel else 0.0)
                    if best is None or key < best[0] - 1e-9:
                        best = (key, sol, ev)
                    break  # de mayor a menor separación: la primera que cumple es la de menos acero
        if best is not None:
            return best[1], best[2]
    return None, None


def _choose_separation(inp: NSWallInput) -> tuple[Separation, float | None, list[str]]:
    notes: list[str] = []
    attached_only = inp.kind == NSWallKind.FACADE_CONFINED
    if attached_only:
        return Separation.ATTACHED, None, ["Fachada confinada por la estructura: muro adosado (A.9.4.1(b))."]
    if inp.kind == NSWallKind.PARTITION_PARTIAL:
        notes.append("Divisorio de altura parcial: separarlo de las columnas (columna cautiva, A.9.5.2(h)).")
    cap = inp.drift_capacity_ratio
    if (cap is not None and all(p.drift_ratio <= cap for p in inp.panels) and not inp.kind.facade
            and inp.kind != NSWallKind.PARTITION_PARTIAL):
        return Separation.ATTACHED, None, notes
    gap = max(math.ceil(p.drift_ratio * p.hpi * 1000.0 / 5.0) * 5.0 for p in inp.panels)
    notes.append(f"Separación de la estructura con holgura ≥ {gap:.0f} mm y conexión superior que permita el "
                 "movimiento en el plano (A.9.4.1(a), A.9.4.10).")
    return Separation.SEPARATED, gap, notes


def _assemble(inp: NSWallInput, r: NSWallReinforcement, opts: DesignOptions, grade: PerformanceGrade,
              grade_chk: Check, extra_warn: list[str]) -> DesignResult:
    rules = level_rules(opts)
    checks: list[Check] = [grade_chk]
    trace: list[TraceStep] = [
        TraceStep("Grado de desempeño", "A.9.2", f"grupo de uso {inp.site.use_group}, zona {inp.site.zone}",
                  f"{grade}"),
        TraceStep("Nivel de disipación de la estructura", rules.anchor_clause, f"{rules.level}",
                  "anclajes con requisitos sísmicos C-D.3.3" if rules.anchor_seismic else "anclajes sin C-D.3.3"),
    ]
    warnings = list(extra_warn)
    trace += [TraceStep("Estrategia frente a la deriva", "A.9.4.1", f"{r.separation}", n) for n in r.notes]
    for p in inp.panels:
        ev, _ = evaluate_panel(inp, r.for_panel(p.name), grade, rules, opts)
        checks += ev.checks
        trace += [TraceStep(f"[{p.name}] {t.title}", t.clause, t.equation, t.result) for t in ev.trace]
        warnings += ev.warnings
    checks += drift_checks(inp, r.separation, r.gap_mm, grade)
    tc = tuple(checks)
    return DesignResult(ElementType.NONSTRUCTURAL_WALL, VERSION, DesignResult.status_from(tc, tuple(warnings)),
                        tc, r, tuple(warnings), tuple(trace))


class NonstructuralWallModule:
    element_type = ElementType.NONSTRUCTURAL_WALL
    code = "NSR-10"
    version = VERSION

    def design(self, inp: NSWallInput, demands: DemandSet | None, opts: DesignOptions) -> DesignResult:
        """`demands` no se usa: las fuerzas salen de A.9.4 con los datos del proyecto."""
        if _exempt(inp):
            return _exempt_result()
        grade, gchk = _resolve_grade(inp)
        rules = level_rules(opts)
        sep, gap, notes = _choose_separation(inp)
        if sep == Separation.ATTACHED and inp.drift_capacity_ratio is None:
            raise ValueError("Muro adosado (A.9.4.1(b), Tabla A.9.5-1 notas 1-2): drift_capacity_ratio (capacidad de "
                             f"deriva del muro para el grado {grade}) es obligatorio")
        sols: list[PanelReinforcement] = []
        warn: list[str] = []
        for p in inp.panels:
            sol, _ = design_panel(inp, p, grade, rules, opts)
            if sol is None:
                warn.append(f"Paño {p.name}: no se encontró solución con las barras/espesor dados; aumentar el "
                            "espesor, inyectar todas las celdas o disponer elementos de confinamiento (columnetas).")
                big = _candidate_bars(opts)[-1].label
                if inp.kind == NSWallKind.FACADE_CONFINED:
                    sol = PanelReinforcement(p.name, inp.masonry.grout, dowel=Dowel(big, 0.2, 200.0))
                else:
                    sol = PanelReinforcement(p.name, GroutFill.FULL if inp.masonry.grout == GroutFill.FULL
                                             else GroutFill.REINFORCED_CELLS, big, 0.2, Dowel(big, 0.2, 200.0))
            sols.append(sol)
        r = NSWallReinforcement(tuple(sols), sep, gap, grade, tuple(notes))
        return _assemble(inp, r, opts, grade, gchk, warn)

    def check(self, inp: NSWallInput, provided: NSWallReinforcement, demands: DemandSet | None,
              opts: DesignOptions) -> DesignResult:
        if _exempt(inp):
            return _exempt_result()
        grade, gchk = _resolve_grade(inp)
        if provided.grade is not None and provided.grade != grade:
            grade = provided.grade
            gchk = _grade_check(grade, MIN_GRADE[inp.site.use_group], inp.site.use_group)
        return _assemble(inp, provided, opts, grade, gchk, [])
