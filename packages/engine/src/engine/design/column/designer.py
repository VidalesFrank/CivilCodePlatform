"""`design()` y `check()` de columnas NSR-10 (un tramo/piso por llamada).

check(): verifica un armado dado con todas las verificaciones del módulo.

design():
1. Enumera armados longitudinales doblemente simétricos con barra en cada esquina:
   rectangular (calibre, n_x, n_y) con n ≥ 2 por cara; circular (calibre, n ≥ 6). Filtra
   por ρmin ≤ ρ ≤ ρmax, separación libre (C.7.6.3) y, en DES, paso ≤ 350 mm (para poder
   cumplir hx). Ordena por (Ast, número de barras, desbalance de pasos entre caras).
2. Recorre la lista y se queda con el PRIMER armado que cumple P-M biaxial (y, donde la
   matriz lo exige, columna fuerte – viga débil) en todas las
   combinaciones y estaciones (más los puntos Mc de esbeltez): filtro axial exacto (φPn,max),
   luego contorno grueso de 24 ángulos y por último el contorno completo de 72 ángulos
   (idéntico a `check_biaxial`).
3. Diseña el refuerzo transversal: calibre mínimo C.7.10.5.1 (sube a #4/#5 si hace falta),
   ramas mínimas para soporte lateral/hx, y la separación = mínimo de so, Ash, cortante por
   capacidad (Ve) y del análisis, redondeada hacia abajo a `company["s_step_mm"]` (25 mm).
   Si la separación queda < `company["s_min_mm"]` (75 mm) agrega ramas y luego sube calibre.
4. Ejecuta check() con el armado propuesto (traslapo incluido) y lo devuelve.
Si ningún armado cumple P-M, devuelve el de mayor capacidad con status "fail" y una
advertencia (la sección debe crecer o el f'c subir).
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, replace

from ..common.rebar import Bar, bar, bars
from ..common.shear import s_max_shear, vc_with_axial
from ..types import Check, DemandSet, DesignOptions, DesignResult, Dissipation, ElementType, TraceStep
from . import slenderness as slender_mod
from .confinement import (
    ash_coefs,
    confinement_checks,
    faces,
    hx_of,
    legs_required,
    lo_required,
    rho_s_required,
    s_mid_max,
    so_max,
    tie_bar_min,
)
from .detailing import (
    alr_check,
    bar_pitch_max,
    bar_pitch_min,
    detailing_checks,
    scwb_checks,
    min_clear_spacing,
    rho_limits,
    splice_design,
)
from .flexure_axial import BiaxialEvaluator, DesignPoint, build_section, cover_to_center_mm, governing_pm, pm_checks
from .levels import LevelRules, dmo_axial_limit_kN, frame_rules, rules
from .inputs import (
    ColumnInput,
    ColumnReinforcement,
    LongitudinalBars,
    Shape,
    TransverseBars,
    TransverseType,
)
from .shear import capacity_shear, phi_for, s_for_shear, shear_checks, shear_sections, vu_of

MODULE_VERSION = "0.1.0"
DEFAULT_CLEAR_COVER_MM = 40.0  # C.7.7.1(c): vigas y columnas no expuestas, al estribo
DEFAULT_LONG_BARS = ("#5", "#6", "#7", "#8", "#9", "#10")
TIE_BARS = ("#3", "#4", "#5")


def _clear_cover(opts: DesignOptions) -> float:
    return opts.clear_cover_mm if opts.clear_cover_mm is not None else DEFAULT_CLEAR_COVER_MM


def _company(opts: DesignOptions, key: str, default: float) -> float:
    return float(opts.company.get(key, default))  # type: ignore[arg-type]


def _validate(inp: ColumnInput, lb: LongitudinalBars, demands: DemandSet) -> None:
    if not demands.demands:
        raise ValueError("El DemandSet de la columna está vacío")
    if inp.geometry.shape == Shape.RECT and (lb.n_x < 2 or lb.n_y < 2):
        raise ValueError("Rectangular: n_x y n_y deben ser ≥ 2 (incluyen esquinas)")
    if inp.geometry.shape == Shape.CIRC and lb.n_circ < 3:
        raise ValueError("Circular: n_circ debe ser ≥ 3")


def _frame_rules(inp: ColumnInput, demands: DemandSet, opts: DesignOptions) -> LevelRules:
    """Reglas del tramo: nivel de disipación y, en DMO, C.21.3.2 con el Pu máximo de las combinaciones."""
    Pu_max = max((d.P for d in demands.demands), default=0.0)
    return frame_rules(opts.dissipation, Pu_max, inp.geometry.Ag_mm2, inp.materials.fc_MPa)


def _frame_rules_step(inp: ColumnInput, demands: DemandSet, R: LevelRules) -> TraceStep | None:
    if not R.variant:
        return None
    Pu_max = max((d.P for d in demands.demands), default=0.0)
    lim = dmo_axial_limit_kN(inp.geometry.Ag_mm2, inp.materials.fc_MPa)
    return TraceStep("Alcance del detallado DMO", "C.21.3.2",
                     f"Pu,max = {Pu_max:.0f} kN vs Ag·f'c/10 = {inp.geometry.Ag_mm2:.0f}·{inp.materials.fc_MPa:g}/10 "
                     f"= {lim:.0f} kN", R.variant)


# =============================================================================== check


def evaluate(inp: ColumnInput, reinf: ColumnReinforcement, demands: DemandSet, opts: DesignOptions,
             *, extra_trace: Sequence[TraceStep] = (), extra_warnings: Sequence[str] = ()) -> DesignResult:
    lb, tb = reinf.longitudinal, reinf.transverse
    _validate(inp, lb, demands)
    geom, mat = inp.geometry, inp.materials
    cover = _clear_cover(opts)
    umbral = opts.umbral_cd
    dis = _frame_rules(inp, demands, opts)  # LevelRules del nivel (DMO: C.21.3.2)
    company = opts.company
    warnings: list[str] = list(extra_warnings)
    trace: list[TraceStep] = list(extra_trace)
    step = _frame_rules_step(inp, demands, dis)
    if step is not None:
        trace.append(step)

    sec = build_section(geom, lb, tb.tie, cover, inp.transverse_type)
    cc = cover_to_center_mm(cover, tb.tie, lb.db_max_mm)
    Ast = lb.area_mm2(geom.shape)
    trace.append(TraceStep(
        "Sección y armado", "C.7.7.1, C.10.2",
        f"{'t2 × t3 = ' + f'{geom.t2_mm:.0f} × {geom.t3_mm:.0f}' if geom.shape == Shape.RECT else f'D = {geom.D_mm:.0f}'} mm; "
        f"{lb.describe(geom.shape)}; Ast = {Ast:.0f} mm²; rec. libre {cover:.0f} mm, al eje {cc:.1f} mm; "
        f"estribo {tb.bar} ramas x/y = {tb.legs_x}/{tb.legs_y} @ {tb.s_lo_mm:.0f} (lo) / {tb.s_mid_mm:.0f} mm",
        f"ρ = {Ast / geom.Ag_mm2:.4f}"))

    sl = slender_mod.evaluate(geom, mat, demands, inp.slenderness)
    warnings += sl.warnings
    trace += sl.trace

    ev = BiaxialEvaluator(sec, mat)
    checks: list[Check] = []
    checks += pm_checks(ev, sl.points, umbral)
    checks += sl.checks
    checks += detailing_checks(geom, mat, lb, inp.transverse_type, dis, cc, opts.aggregate_max_mm, company)
    checks += scwb_checks(inp, sec, demands.demands, dis)
    if rules(dis).scwb_factor is not None and inp.scwb_sum_mnb_m3_kNm is None and inp.scwb_sum_mnb_m2_kNm is None:
        warnings.append(f"{rules(dis).scwb_clause}: columna fuerte – viga débil no verificada (faltan ΣMn de vigas)")
    alr = alr_check(geom, mat, demands.demands, company, opts.dissipation)
    if alr is not None:
        checks.append(alr)

    sh = shear_checks(inp, sec, lb, tb, demands.demands, dis, cover, umbral, company)
    checks += sh.checks
    trace += sh.trace
    for cap in sh.caps:
        if cap.applies and dis.capacity != "mpr":
            vb = inp.shear_amplified_e_v2_kN if cap.axis in ("2", "r") else inp.shear_amplified_e_v3_kN
            if vb is None:
                warnings.append(f"{dis.level}: sin cortante de las combinaciones con 2.0·E (C.21.3.3(b)) en el eje "
                                f"{cap.axis}; Ve se tomó de Mn (opción (a), conservador)")

    conf = confinement_checks(geom, mat, lb, tb, inp.transverse_type, dis, cover, cc)
    checks += conf.checks
    trace += conf.trace

    splice, sp_checks, sp_step = splice_design(geom, mat, lb, tb, dis, cover, cc, conf.lo_prov_mm)
    checks += sp_checks
    trace.append(sp_step)

    out_checks = tuple(checks)
    return DesignResult(
        element_type=ElementType.COLUMN,
        module_version=MODULE_VERSION,
        status=DesignResult.status_from(out_checks, tuple(warnings)),
        checks=out_checks,
        reinforcement=replace(reinf, splice=splice, transverse=replace(tb, lo_mm=conf.lo_prov_mm)),
        warnings=tuple(warnings),
        trace=tuple(trace),
    )


# =============================================================================== design: longitudinal


@dataclass(frozen=True)
class _Candidate:
    lb: LongitudinalBars
    As: float
    n: int
    imbalance: float


def _long_bar_set(opts: DesignOptions) -> tuple[Bar, ...]:
    if opts.allowed_bars is None:
        return tuple(bar(b) for b in DEFAULT_LONG_BARS)
    return tuple(b for b in bars(opts.allowed_bars) if 5 <= b.number <= 11)


def _tie_set(opts: DesignOptions, lb: LongitudinalBars) -> tuple[Bar, ...]:
    pool = TIE_BARS if opts.allowed_bars is None else tuple(b for b in opts.allowed_bars if bar(b).label in TIE_BARS)
    nmin = tie_bar_min(lb)
    out = tuple(b for b in sorted({bar(x) for x in pool}) if b.number >= nmin)
    return out or (bar(f"#{nmin}"),)


def candidates(inp: ColumnInput, opts: DesignOptions, demands: DemandSet | None = None) -> list[_Candidate]:
    geom = inp.geometry
    cover = _clear_cover(opts)
    rmin, rmax = rho_limits(opts.company)
    Ag = geom.Ag_mm2
    R = _frame_rules(inp, demands, opts) if demands is not None else rules(opts.dissipation)
    hx_max = R.hx_max_mm  # paso > hx_max haría imposible cumplir hx
    pitch_cap = hx_max if math.isfinite(hx_max) else _company(opts, "max_bar_pitch_mm", math.inf)
    out: list[_Candidate] = []
    for b in _long_bar_set(opts):
        tie = bar(f"#{4 if b.number >= 11 else 3}")
        cc = cover_to_center_mm(cover, tie, b.db_mm)
        if geom.shape == Shape.RECT:
            x0, y0 = geom.dim_x / 2 - cc, geom.dim_y / 2 - cc
            if x0 <= 0 or y0 <= 0:
                continue
            for nx in range(2, 40):
                for ny in range(2, 40):
                    lb = LongitudinalBars(b.label, n_x=nx, n_y=ny)
                    As = lb.area_mm2(Shape.RECT)
                    rho = As / Ag
                    if rho > rmax or rho < rmin:
                        continue
                    if bar_pitch_min(geom, lb, cc) - b.db_mm < min_clear_spacing(lb, opts.aggregate_max_mm):
                        continue
                    if bar_pitch_max(geom, lb, cc) > pitch_cap:
                        continue
                    px, py = 2 * x0 / (nx - 1), 2 * y0 / (ny - 1)
                    out.append(_Candidate(lb, As, lb.count(Shape.RECT), abs(px - py) / max(px, py)))
        else:
            nmin = 6
            for n in range(nmin, 60):
                lb = LongitudinalBars(b.label, n_circ=n)
                As = n * b.area_mm2
                if As / Ag > rmax:
                    break
                if As / Ag < rmin:
                    continue
                if bar_pitch_min(geom, lb, cc) - b.db_mm < min_clear_spacing(lb, opts.aggregate_max_mm):
                    break
                if bar_pitch_max(geom, lb, cc) > pitch_cap:
                    continue
                out.append(_Candidate(lb, As, n, 0.0))
    out.sort(key=lambda c: (round(c.As, 3), c.n, round(c.imbalance, 6), -c.lb.main.number))
    return out


def _phi_pn_max(inp: ColumnInput, As: float, Ag_sec: float) -> float:
    mat = inp.materials
    spiral = inp.transverse_type == TransverseType.SPIRAL
    P0 = (0.85 * mat.fc_MPa * (Ag_sec - As) + mat.fy_MPa * As) / 1e3
    return (0.75 * 0.85 if spiral else 0.65 * 0.80) * P0


# =============================================================================== design: transversal


def _floor_step(v: float, step: float) -> float:
    if math.isinf(v):
        return v
    return math.floor(v / step + 1e-9) * step


def _design_transverse(inp: ColumnInput, lb: LongitudinalBars, demands: DemandSet, opts: DesignOptions,
                       trace: list[TraceStep]) -> TransverseBars:
    geom, mat = inp.geometry, inp.materials
    dis = _frame_rules(inp, demands, opts)
    cover = _clear_cover(opts)
    company = opts.company
    fyt = mat.fyt
    spiral = inp.transverse_type == TransverseType.SPIRAL
    step = 5.0 if spiral else _company(opts, "s_step_mm", 25.0)
    s_min = 25.0 if spiral else _company(opts, "s_min_mm", 75.0)
    lo = lo_required(geom, dis)
    lo_prov = math.ceil(lo.value / 50.0) * 50.0 if lo else None
    ds = demands.demands
    last: tuple[TransverseBars, str] | None = None

    for tie in _tie_set(opts, lb):
        sec = build_section(geom, lb, tie, cover, inp.transverse_type)
        cc = cover_to_center_mm(cover, tie, lb.db_max_mm)
        if geom.shape == Shape.RECT:
            fx, fy = faces(geom, lb, cc)
            hx_max = rules(dis).hx_max_mm
            ly0 = legs_required(fx, lb.db_min_mm, hx_max)
            lx0 = legs_required(fy, lb.db_min_mm, hx_max)
            extra_max = max(lb.n_x - ly0, lb.n_y - lx0, 0)
        else:
            ly0 = lx0 = 2
            extra_max = 0
        caps = {ss.axis: capacity_shear(inp, sec, ss.axis, ds, dis)
                for ss in shear_sections(geom, lb, TransverseBars(tie.label, 100, 100, lx0, ly0), cover)}
        for extra in range(extra_max + 1):
            legs_y = min(ly0 + extra, lb.n_x) if geom.shape == Shape.RECT else 2
            legs_x = min(lx0 + extra, lb.n_y) if geom.shape == Shape.RECT else 2
            probe = TransverseBars(tie.label, 100.0, 100.0, legs_x, legs_y)
            hx = hx_of(geom, lb, probe, cc)
            lim_lo: dict[str, float] = {}
            lim_mid: dict[str, float] = {}
            so = so_max(geom, dis, lb.db_min_mm, tie, hx, cc)
            lim_lo[f"so ({so.clause})"] = so.value
            sm = s_mid_max(geom, dis, lb.db_min_mm, tie, cover_c_mm=cc)
            lim_mid[f"s fuera de lo ({sm.clause})"] = sm.value
            for co in ash_coefs(geom, mat, dis, cover):
                legs = legs_y if co.axis == "x" else legs_x
                lim_lo[f"Ash_{co.axis}"] = legs * tie.area_mm2 / co.k_per_s
            rs = rho_s_required(geom, mat, dis, inp.transverse_type, cover)
            if rs is not None:
                Dc = geom.D_mm - 2 * cover
                lim_lo["ρs"] = 4.0 * tie.area_mm2 / (Dc * rs.value)
            if spiral:
                lim_lo["paso espiral ≤ 75 libre"] = 75.0 + tie.db_mm
            for ss in shear_sections(geom, lb, probe, cover):
                cap = caps[ss.axis]

                def s_need(V: float, Vc: float, seismic: bool, _ss=ss, _cap=cap) -> float:
                    s = s_for_shear(V, 0.75, Vc, _ss.Av_mm2, _ss.d_mm, fyt)
                    Vn = Vc + (0.0 if math.isinf(s) else _ss.Av_mm2 * fyt * _ss.d_mm / s / 1e3)
                    if phi_for(Vn, _cap, seismic, dis, company) < 0.75:
                        s = s_for_shear(V, 0.60, Vc, _ss.Av_mm2, _ss.d_mm, fyt)
                    return s

                s_an = min((s_need(vu_of(d, ss.axis), vc_with_axial(ss.bw_mm, ss.d_mm, geom.Ag_mm2, d.P, mat).value,
                                   d.seismic) for d in ds), default=math.inf)
                lim_mid[f"cortante análisis {ss.axis}"] = s_an
                if cap.applies:
                    Vc_n = vc_with_axial(ss.bw_mm, ss.d_mm, geom.Ag_mm2, cap.Nu_kN, mat).value
                    lim_lo[f"Ve {ss.axis} en lo"] = s_need(cap.Ve_kN, 0.0 if cap.vc_zero_lo else Vc_n, True)
                    lim_mid[f"Ve {ss.axis} fuera de lo"] = s_need(cap.Ve_kN, Vc_n, True)
                # C.11.4.5.1/3 con el Vs requerido (φ = 0.60 si la regla C.9.3.4 puede aplicar: conservador)
                phi_c = 0.60 if rules(dis).phi_060 == "yes" else 0.75
                terms = [(vu_of(d, ss.axis), vc_with_axial(ss.bw_mm, ss.d_mm, geom.Ag_mm2, d.P, mat).value) for d in ds]
                if cap.applies:
                    terms.append((cap.Ve_kN, 0.0 if cap.vc_zero_lo else
                                  vc_with_axial(ss.bw_mm, ss.d_mm, geom.Ag_mm2, cap.Nu_kN, mat).value))
                vs_req = max((V / phi_c - Vc for V, Vc in terms), default=0.0)
                smx = s_max_shear(ss.d_mm, max(vs_req, 0.0), ss.bw_mm, mat)
                lim_mid[f"{smx.clause} ({ss.axis})"] = smx.value
            s_mid = _floor_step(min(lim_mid.values()), step)
            s_lo = _floor_step(min(min(lim_lo.values()), s_mid), step)
            if rules(dis).s_mid_rule == "dmo":  # C.21.3.5.11: fuera de lo s ≤ 2·s(lo)
                s_mid = min(s_mid, _floor_step(s_mid_max(geom, dis, lb.db_min_mm, tie, s_lo, cc).value, step))
            if spiral or lo is None:
                s_mid = s_lo  # espiral de paso constante / sin zona confinada (DMI): separación única
            gov_lo = min(lim_lo, key=lambda k: lim_lo[k])
            tb = TransverseBars(tie.label, s_lo, s_mid, legs_x, legs_y, lo_prov, rules(dis).hook_required)
            last = (tb, gov_lo)
            if s_lo >= s_min:
                trace.append(TraceStep(
                    "Diseño del refuerzo transversal", "C.21.6.4, C.21.6.5, C.11.4",
                    "límites en lo: " + ", ".join(f"{k} = {v:.0f}" for k, v in lim_lo.items() if math.isfinite(v))
                    + "; fuera de lo: " + ", ".join(f"{k} = {v:.0f}" for k, v in lim_mid.items() if math.isfinite(v)),
                    f"{tie.label} ramas x/y = {legs_x}/{legs_y} @ {s_lo:.0f} mm en lo ({gov_lo}), @ {s_mid:.0f} mm fuera"))
                return tb
    assert last is not None
    tb, gov = last
    tb = replace(tb, s_lo_mm=max(tb.s_lo_mm, step), s_mid_mm=max(tb.s_mid_mm, step))
    trace.append(TraceStep("Diseño del refuerzo transversal", "C.21.6.4, C.21.6.5",
                           f"No se alcanzó s ≥ {s_min:.0f} mm con el calibre y ramas máximos (gobierna {gov})",
                           f"{tb.bar} @ {tb.s_lo_mm:.0f} mm"))
    return tb


# =============================================================================== módulo


class ColumnModule:
    element_type = ElementType.COLUMN
    code = "NSR-10"
    version = MODULE_VERSION

    def check(self, inp: ColumnInput, provided: ColumnReinforcement, demands: DemandSet,
              opts: DesignOptions) -> DesignResult:
        return evaluate(inp, provided, demands, opts)

    def design(self, inp: ColumnInput, demands: DemandSet, opts: DesignOptions) -> DesignResult:
        if not demands.demands:
            raise ValueError("El DemandSet de la columna está vacío")
        geom, mat = inp.geometry, inp.materials
        cover = _clear_cover(opts)
        umbral = opts.umbral_cd
        sl = slender_mod.evaluate(geom, mat, demands, inp.slenderness)
        points: list[DesignPoint] = list(sl.points)
        Pu_max = max(p.P for p in points)
        cands = candidates(inp, opts, demands)
        trace: list[TraceStep] = []
        warnings: list[str] = []
        if not cands:
            raise ValueError(
                "No hay armados longitudinales factibles (ρ, separación libre, paso) para esta sección; "
                "revise dimensiones o calibres permitidos")

        tried = 0

        def attempt(cand: _Candidate) -> DesignResult | None:
            """Diseña con el candidato; None si no cumple P-M / C/D o columna fuerte–viga débil."""
            nonlocal tried
            lb = cand.lb
            tie = bar(f"#{tie_bar_min(lb)}")
            sec = build_section(geom, lb, tie, cover, inp.transverse_type)
            if Pu_max > 0 and _phi_pn_max(inp, cand.As, sec.Ag_mm2) / Pu_max < umbral:
                return None
            tried += 1
            coarse = BiaxialEvaluator(sec, mat, n_angles=24, n=30)
            g = governing_pm(coarse, points, stop_below=0.85 * umbral)
            if g is None or g.result.cd < 0.85 * umbral:
                if g is not None:  # el punto crítico primero para el siguiente candidato
                    points.remove(g.point)
                    points.insert(0, g.point)
                return None
            full = BiaxialEvaluator(sec, mat)
            g = governing_pm(full, points, stop_below=umbral)
            if g is None or g.result.cd < umbral:
                if g is not None:
                    points.remove(g.point)
                    points.insert(0, g.point)
                return None
            trace.append(TraceStep(
                "Selección del refuerzo longitudinal", "C.10.2, C.10.9",
                f"{len(cands)} armados candidatos ordenados por Ast; {tried} evaluados a P-M; "
                f"elegido: {lb.describe(geom.shape)} (Ast = {cand.As:.0f} mm², ρ = {cand.As / geom.Ag_mm2:.4f})",
                f"C/D P-M = {g.result.cd:.3f} ({g.point.combo}, {g.point.station})"))
            tb = _design_transverse(inp, lb, demands, opts, trace)
            res = evaluate(inp, ColumnReinforcement(lb, tb), demands, opts, extra_trace=trace)
            trace.pop()
            trace.pop()
            if not all(c.passes for c in res.checks if c.id.startswith(("col.pm", "col.scwb"))):
                return None  # P-M (estribo definitivo) o columna fuerte–viga débil
            return res

        def splice_ok(res: DesignResult) -> bool:
            return all(c.passes for c in res.checks if c.id == "col.splice.fit")

        # Fase 1: el armado de MENOR Ast que cumple (búsqueda ordenada por Ast).
        best: tuple[_Candidate, DesignResult] | None = None
        splice_fallback: DesignResult | None = None
        for cand in cands:
            res = attempt(cand)
            if res is None:
                continue
            if splice_ok(res):
                best = (cand, res)
                break
            # cumple P-M pero el traslapo no cabe: se guarda y se busca un calibre menor
            if splice_fallback is None:
                splice_fallback = res

        if best is not None:
            # Fase 2 [EMPRESA] preferencia «más barras delgadas»: entre los candidatos con
            # Ast ≤ Ast_min·(1 + tol), el de menor calibre que también cumpla.
            pref = str(opts.company.get("long_bar_preference", "thin"))
            tol = _company(opts, "long_bar_as_tolerance", 0.05)
            c0, r0 = best
            if pref == "thin" and tol > 0:
                alt = sorted((c for c in cands if c.lb.main.number < c0.lb.main.number
                              and c.As <= c0.As * (1.0 + tol) + 1e-6),
                             key=lambda c: (c.lb.main.number, c.As, round(c.imbalance, 6)))
                for cand in alt:
                    res = attempt(cand)
                    if res is not None and splice_ok(res):
                        w = (f"[EMPRESA] Preferencia de barras delgadas: {cand.lb.describe(geom.shape)} "
                             f"(Ast {cand.As:.0f} mm²) en lugar del mínimo {c0.lb.describe(geom.shape)} "
                             f"(Ast {c0.As:.0f} mm², +{(cand.As / c0.As - 1) * 100:.1f} %; tolerancia {tol:.0%})")
                        return replace(res, trace=(*res.trace, TraceStep(
                            "Preferencia de armado", "[EMPRESA] long_bar_preference = thin", w,
                            cand.lb.describe(geom.shape))))
            return r0

        if splice_fallback is not None:
            w = ("Ningún armado más económico permite traslapo clase B en la zona permitida: "
                 "usar empalmes mecánicos tipo 2 (C.21.1.6) o revisar la luz libre")
            return replace(splice_fallback, warnings=(*splice_fallback.warnings, w),
                           status=DesignResult.status_from(splice_fallback.checks, (*splice_fallback.warnings, w)))

        # Ningún armado cumple P-M: se entrega el de mayor Ast para que el ingeniero vea cuánto falta.
        lb = max(cands, key=lambda c: (c.As, -c.n)).lb
        warnings.append("Ningún armado con ρ ≤ ρmax cumple flexo-compresión: aumentar la sección o f'c")
        tb = _design_transverse(inp, lb, demands, opts, trace)
        return evaluate(inp, ColumnReinforcement(lb, tb), demands, opts, extra_trace=trace,
                        extra_warnings=warnings)

