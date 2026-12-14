"""design() / check() de vigas de fundación / amarre — NSR-10 C.15.13, C.21.12.3, C.10, C.11, C.12.

check(): con la geometría y el refuerzo dados evalúa todas las verificaciones (umbral C/D del
proyecto para resistencias; mínimos normativos con límite 1.0 exacto).

design():
1. Sección: si b × h no cumple las dimensiones del nivel (G2, G3) se proponen b y h mayores
   (múltiplos de 50 mm) y se advierte.
2. Refuerzo longitudinal: para cada barra permitida, el par (n_sup, n_inf) de menor área que
   cumple TODAS las verificaciones de flexo-axial, amarre, cuantía por cara y separación libre
   con C/D ≥ 1.0 (el diseño no usa la tolerancia del umbral). Momentos negativos grandes
   (viga de enlace) ⇒ más barras arriba que abajo.
3. Estribos cerrados #3 (luego #4) de 2 ramas con la mayor separación (múltiplo de 25 mm) que
   cumple cortante, Av,min y la separación máxima del nivel.
4. Si nada cumple se aumenta h en 50 mm (hasta company['h_max_m'], 1.5 m por defecto).
"""

from __future__ import annotations

import math
from dataclasses import replace

from ..common.development import SpliceClass, ld_simplified, splice_tension
from ..common.rebar import Bar, bar, bars
from ..types import Check, DemandSet, DesignOptions, DesignResult, ElementType, TraceStep
from .checks import (
    BeamSection,
    dim_checks,
    fit_checks,
    ld_check,
    ld_required,
    pm_check,
    rho_checks,
    shear_check,
    stirrup_checks,
    tie_checks,
)
from .demand import StationForce, station_forces, strap_summary
from .inputs import GradeBeamDesign, GradeBeamGeometry, GradeBeamInput, GradeBeamReinforcement, Stirrups
from .levels import GradeBeamRules, rules_for

VERSION = "0.1.0"
DEFAULT_BARS = ("#4", "#5", "#6", "#7", "#8")
STIRRUP_BARS = ("#3", "#4")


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


def _ceil(x: float, step: float = 0.05) -> float:
    return round(math.ceil(x / step - 1e-9) * step, 6)


def evaluate(inp: GradeBeamInput, g: GradeBeamGeometry, r: GradeBeamReinforcement, forces: list[StationForce],
             opts: DesignOptions, umbral: float, rules: GradeBeamRules) -> list[Check]:
    s = BeamSection(g, r, inp.materials, inp.clear_cover_mm)
    checks: list[Check] = []
    checks += dim_checks(g, rules)
    if inp.tie is not None:
        checks += tie_checks(s, inp.tie.T_kN, umbral)
    checks += [pm_check(s, f, umbral) for f in forces]
    checks += [shear_check(s, f, umbral) for f in forces]
    Vu_max = max((abs(f.V_kN) for f in forces), default=0.0)
    Pu_min = min((f.P_kN for f in forces), default=0.0)
    checks += stirrup_checks(s, rules, Vu_max, min(Pu_min, 0.0))
    checks += rho_checks(s, opts.company)
    checks += fit_checks(s, opts.aggregate_max_mm)
    ld = ld_check(s, inp, rules)
    if ld is not None:
        checks.append(ld)
    return govern(checks)


def _warnings(inp: GradeBeamInput, rules: GradeBeamRules, forces: list[StationForce]) -> list[str]:
    w: list[str] = []
    if inp.tie is None:
        w.append(f"Sin fuerza de amarre por decisión del ingeniero: {inp.tie_waiver}")
    if inp.part_of_frame:
        w.append(rules.frame_flexure)
    if inp.anchorage_available_mm is None:
        w.append("No se dio la longitud disponible de anclaje: GB-LD no se verifica (se reporta ld requerido).")
    if not forces and inp.tie is not None:
        w.append("Viga de amarre pura: solo fuerza axial T (sin momentos de enlace, asentamiento ni análisis).")
    return w


def _trace(inp: GradeBeamInput, rules: GradeBeamRules, forces: list[StationForce]) -> list[TraceStep]:
    tr: list[TraceStep] = []
    if inp.tie is not None:
        t = inp.tie
        tr.append(TraceStep("Fuerza de amarre", rules.tie_clause,
                            f"T = {t.factor}·Aa·Pu = {t.factor}·{t.Aa:.3f}·{t.Pu_max_column_kN:.1f}",
                            f"{t.T_kN:.1f} kN (tracción y compresión)"))
    if inp.strap is not None:
        for ld in inp.strap.loads:
            sr = strap_summary(inp.strap, ld, inp.geometry.span_m)
            tr.append(TraceStep(
                f"Viga de enlace — {ld.combo}", "Equilibrio estático",
                f"e = {inp.strap.e_m:.3f} m; R1 = (P1·L + M1)/(L − e) = ({ld.P_kN:.1f}·{inp.geometry.span_m:.2f} + "
                f"{ld.M_kNm:.1f})/({inp.geometry.span_m:.2f} − {inp.strap.e_m:.3f})",
                f"R1 = {sr.R_ext_kN:.1f} kN; ΔP = {sr.delta_P_int_kN:.1f} kN; Mmax = {sr.M_max_kNm:.1f} kN·m "
                f"en x = {sr.x_Mmax_m:.2f} m"))
    if inp.settlement is not None:
        st = inp.settlement
        tr.append(TraceStep("Asentamiento diferencial", "B.2.4-2 (T incluye el asentamiento diferencial, B.2.2; B.1.2.1.3(a))",
                            f"M = 6·Ec·Ie·Δ/L², V = 12·Ec·Ie·Δ/L³; Ie = {st.I_factor}·Ig; Δ = {st.delta_m * 1e3:.1f} mm",
                            f"factor {st.load_factor} en combinaciones gravitacionales"))
    tr.append(TraceStep("Estaciones evaluadas", "—", f"{len(forces)} pares (combinación, estación)", ""))
    return tr


def _design_detail(inp: GradeBeamInput, g: GradeBeamGeometry, r: GradeBeamReinforcement,
                   rules: GradeBeamRules, notes: list[str]) -> GradeBeamDesign:
    s = BeamSection(g, r, inp.materials, inp.clear_cover_mm)
    ld_req, _ = ld_required(s, inp)
    big = max(bar(r.top_bar), bar(r.bottom_bar))
    ld_straight = ld_simplified(big, inp.materials, top=True).value
    lap = splice_tension(ld_straight, SpliceClass.B).value
    straps = tuple(strap_summary(inp.strap, ld, g.span_m) for ld in inp.strap.loads) if inp.strap else ()
    return GradeBeamDesign(g, r, inp.tie.T_kN if inp.tie else None, straps, ld_req, lap, rules.stirrup_hook,
                           tuple(notes))


# --------------------------------------------------------------------------- selección


def _candidate_bars(opts: DesignOptions) -> tuple[Bar, ...]:
    return bars(opts.allowed_bars if opts.allowed_bars is not None else DEFAULT_BARS)


def _n_fit(g: GradeBeamGeometry, b: Bar, cover: float, dbt: float, agg: float) -> int:
    from ..common.cover import min_clear_spacing_mm

    w = g.b_m * 1e3 - 2.0 * (cover + dbt)
    sl = min_clear_spacing_mm(b, agg)
    return max(int(math.floor((w + sl) / (b.db_mm + sl))), 0)


LONG_IDS = ("GB-AX-T", "GB-AX-C", "GB-PM", "GB-RHO-TOP", "GB-RHO-BOT", "GB-FIT")


def _passes_design(c: Check) -> bool:
    """En diseño todo C/D debe ser ≥ 1.0 (sin la tolerancia del umbral)."""
    if c.kind == "cd":
        return c.value >= max(c.limit, 1.0) - 1e-9
    return c.passes


def _select_longitudinal(inp: GradeBeamInput, g: GradeBeamGeometry, forces: list[StationForce], opts: DesignOptions,
                         rules: GradeBeamRules, cands: tuple[Bar, ...]) -> GradeBeamReinforcement | None:
    best: tuple[float, int, GradeBeamReinforcement] | None = None
    st0 = Stirrups(STIRRUP_BARS[0], 2, 100.0)
    for b in cands:
        nmax = _n_fit(g, b, inp.clear_cover_mm, bar(st0.bar).db_mm, opts.aggregate_max_mm)
        if nmax < 2:
            continue
        pairs = sorted(((nt, nb) for nt in range(2, nmax + 1) for nb in range(2, nmax + 1)),
                       key=lambda p: (p[0] + p[1], abs(p[0] - p[1])))
        for nt, nb in pairs:
            total = (nt + nb) * b.area_mm2
            if best is not None and total >= best[0]:
                break
            r = GradeBeamReinforcement(b.label, nt, b.label, nb, st0)
            s = BeamSection(g, r, inp.materials, inp.clear_cover_mm)
            ok = True
            checks: list[Check] = []
            if inp.tie is not None:
                checks += tie_checks(s, inp.tie.T_kN, 1.0)
            checks += rho_checks(s, opts.company) + fit_checks(s, opts.aggregate_max_mm)
            if not all(_passes_design(c) for c in checks):
                continue
            for f in forces:
                if not _passes_design(pm_check(s, f, 1.0)):
                    ok = False
                    break
            if ok:
                best = (total, b.number, r)
                break
    return best[2] if best else None


def _select_stirrups(inp: GradeBeamInput, g: GradeBeamGeometry, r: GradeBeamReinforcement,
                     forces: list[StationForce], opts: DesignOptions, rules: GradeBeamRules) -> Stirrups | None:
    for lbl in STIRRUP_BARS:
        for s_mm in range(300, 74, -25):
            st = Stirrups(lbl, 2, float(s_mm))
            rr = replace(r, stirrups=st)
            sec = BeamSection(g, rr, inp.materials, inp.clear_cover_mm)
            Vu_max = max((abs(f.V_kN) for f in forces), default=0.0)
            Pu_min = min((f.P_kN for f in forces), default=0.0)
            checks = stirrup_checks(sec, rules, Vu_max, min(Pu_min, 0.0))
            checks += [shear_check(sec, f, 1.0) for f in forces]
            checks += fit_checks(sec, opts.aggregate_max_mm)  # el estribo más grueso reduce el ancho útil
            if all(_passes_design(c) for c in checks):
                return st
    return None


def _propose_section(g: GradeBeamGeometry, rules: GradeBeamRules) -> tuple[GradeBeamGeometry, list[str]]:
    notes: list[str] = []
    b, h = g.b_m, g.h_m
    ln = g.clear_span_m
    if rules.min_dim_clause:
        req = min(ln / 20.0, 0.45)
        if min(b, h) < req - 1e-9:
            b2, h2 = max(b, _ceil(req)), max(h, _ceil(req))
            notes.append(f"Sección {b:.2f}×{h:.2f} m no cumple dimensión menor ≥ {req:.3f} m (C.21.12.3.2): "
                         f"se propone {b2:.2f}×{h2:.2f} m.")
            b, h = b2, h2
    req = ln / rules.k_dim
    if max(b, h) < req - 1e-9:
        h2 = _ceil(req)
        notes.append(f"Dimensión mayor {max(b, h):.2f} m < ln/{rules.k_dim:.0f} = {req:.3f} m: se propone h = {h2:.2f} m.")
        h = h2
    return replace(g, b_m=b, h_m=h), notes


# --------------------------------------------------------------------------- módulo


class GradeBeamModule:
    element_type = ElementType.GRADE_BEAM
    code = "NSR-10"
    version = VERSION

    def check(self, inp: GradeBeamInput, provided: GradeBeamReinforcement, demands: DemandSet,
              opts: DesignOptions) -> DesignResult:
        rules = rules_for(opts.dissipation)
        forces = station_forces(inp, demands)
        checks = evaluate(inp, inp.geometry, provided, forces, opts, opts.umbral_cd, rules)
        warnings = _warnings(inp, rules, forces)
        detail = _design_detail(inp, inp.geometry, provided, rules, [])
        return DesignResult(ElementType.GRADE_BEAM, VERSION, DesignResult.status_from(tuple(checks), tuple(warnings)),
                            tuple(checks), detail, tuple(warnings), tuple(_trace(inp, rules, forces)))

    def design(self, inp: GradeBeamInput, demands: DemandSet, opts: DesignOptions) -> DesignResult:
        rules = rules_for(opts.dissipation)
        g, notes = _propose_section(inp.geometry, rules)
        cands = _candidate_bars(opts)
        h_max = float(opts.company.get("h_max_m", 1.5))  # type: ignore[arg-type]
        r: GradeBeamReinforcement | None = None
        while True:
            inp_g = replace(inp, geometry=g)
            forces = station_forces(inp_g, demands)  # el asentamiento depende de h
            rl = _select_longitudinal(inp_g, g, forces, opts, rules, cands)
            if rl is not None:
                st = _select_stirrups(inp_g, g, rl, forces, opts, rules)
                if st is not None:
                    r = replace(rl, stirrups=st)
                    break
            if g.h_m + 0.05 > h_max + 1e-9:
                break
            g = replace(g, h_m=round(g.h_m + 0.05, 6))
        warnings = _warnings(inp, rules, forces)
        if g.h_m > inp.geometry.h_m + 1e-9 and r is not None and not any("se propone h" in n for n in notes):
            notes.append(f"h aumentada a {g.h_m:.2f} m para que el refuerzo cumpla flexo-axial/cortante.")
        if r is None:
            warnings.append(f"No se encontró refuerzo que cumpla con h ≤ {h_max:.2f} m; se reporta el último intento.")
            b = cands[-1]
            r = GradeBeamReinforcement(b.label, 2, b.label, 2, Stirrups(STIRRUP_BARS[0], 2, 75.0))
        inp_g = replace(inp, geometry=g)
        checks = evaluate(inp_g, g, r, forces, opts, opts.umbral_cd, rules)
        warnings += notes
        detail = _design_detail(inp_g, g, r, rules, notes)
        trace = _trace(inp_g, rules, forces)
        trace.insert(0, TraceStep("Diseño", "C.15.13, C.21.12.3",
                                  "Sección por G2/G3; refuerzo de menor área con C/D ≥ 1.0; estribos de mayor s",
                                  f"{g.b_m:.2f}×{g.h_m:.2f} m; sup {r.n_top}{r.top_bar}, inf {r.n_bottom}{r.bottom_bar}, "
                                  f"E{r.stirrups.bar} c/{r.stirrups.s_mm:.0f} mm"))
        return DesignResult(ElementType.GRADE_BEAM, VERSION, DesignResult.status_from(tuple(checks), tuple(warnings)),
                            tuple(checks), detail, tuple(warnings), tuple(trace))
