"""design()/check() del muro de sótano apoyado en losas — NSR-10 H.6, B.2.4, C.10, C.11, C.12, C.14.

design() verifica/aumenta el espesor de cada tramo (pasos de 50 mm) hasta que el cortante sin
estribos y la flexión controlada por tracción funcionen, y propone por tramo la barra vertical de
cada cara (cara libre: momento positivo de vano; cara del terreno: momentos negativos de apoyos
continuos, empotramiento y voladizo) y la barra horizontal por cara. Reporta las reacciones que el
muro transmite a cada losa y las longitudes de traslapo. check() verifica un refuerzo dado.

Correcciones respecto a ARCO (07_no_estructurales.md §3.B, D-8…D-12):
- La cara de tracción sale del signo físico del momento (M < 0 ⇒ cara del terreno, con su
  recubrimiento de 75 mm), no de una etiqueta invertida (D-8).
- Empuje en reposo K0 (H.6.4.4) en vez de Ka; incremento sísmico por H.6.8 (Wood / Seed-Whitman) con
  kh de H.5.2.5, combinado con 1.6H según B.2.4-7 (ARCO: Ka·1.3 con EH = 1.0) (D-11).
- Cuantías mínimas de muro C.14.3 (no la de vigas) y temperatura verificada y propuesta (D-9, D-10).
- Envolvente de todos los casos, incluido el sísmico, en todos los resúmenes (D-12).
- Control de fisuración C.10.6.4 y separación C.14.3.5 en ambas caras.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from ..common.checks import cd_check, min_check, ratio_check
from ..common.cover import min_clear_spacing_mm
from ..common.development import ld_general, ldh, splice_tension
from ..common.flexure import as_required_rect, phi_mn_rect, rho_max_flexure
from ..common.phi import PHI_SHEAR
from ..common.rebar import Bar, bar, bars
from ..common.shear import vc_simple
from ..types import Check, DemandSet, DesignOptions, DesignResult, ElementType, TraceStep
from .beam_fem import BeamResult, solve
from .earth_pressure import SERVICE, Combo, LoadCases, combined, load_cases, strength_combos
from .inputs import (
    BasementWallGeometry,
    BasementWallInput,
    BasementWallReinforcement,
    FaceBars,
    SpanReinforcement,
    SupportKind,
    SupportReaction,
)
from .levels import BasementLevelRules, level_rules

VERSION = "0.1.0"
T_MIN_M = 0.19  # C.14.5.3.2: muros exteriores de sótano ≥ 190 mm
T_STEP_M = 0.05
DEFAULT_VERTICAL = ("#4", "#5", "#6", "#7", "#8")
DEFAULT_HORIZONTAL = ("#3", "#4", "#5")
SPACINGS_M = tuple(round(0.30 - 0.025 * k, 3) for k in range(10))  # 300 … 75 mm


@dataclass(frozen=True)
class SpanEnvelope:
    span: int
    M_pos: float
    M_pos_combo: str
    M_pos_y: float
    M_neg: float  # magnitud
    M_neg_combo: str
    M_neg_y: float
    V: float
    V_combo: str


@dataclass(frozen=True)
class Analysis:
    geometry: BasementWallGeometry
    loads: LoadCases
    combos: tuple[Combo, ...]
    results: dict[str, BeamResult]
    service: BeamResult
    envelopes: tuple[SpanEnvelope, ...]


def analyze(inp: BasementWallInput, geo: BasementWallGeometry) -> Analysis:
    lc = load_cases(inp)
    combos = strength_combos(inp)
    Ec = inp.materials.Ec_MPa
    res = {c.name: solve(geo, combined(lc, c), Ec, lc.breakpoints) for c in combos}
    svc = solve(geo, combined(lc, SERVICE), Ec, lc.breakpoints)
    envs: list[SpanEnvelope] = []
    for i in range(geo.n_spans):
        mp = (0.0, "", 0.0)
        mn = (0.0, "", 0.0)
        vv = (0.0, "")
        for name, r in res.items():
            for s in r.stations:
                if s.span != i:
                    continue
                if s.M > mp[0]:
                    mp = (s.M, name, s.y)
                if -s.M > mn[0]:
                    mn = (-s.M, name, s.y)
                if abs(s.V) > vv[0]:
                    vv = (abs(s.V), name)
        envs.append(SpanEnvelope(i, mp[0], mp[1], mp[2], mn[0], mn[1], mn[2], vv[0], vv[1]))
    return Analysis(geo, lc, combos, res, svc, tuple(envs))


def reactions(an: Analysis) -> tuple[SupportReaction, ...]:
    out: list[SupportReaction] = []
    geo = an.geometry
    for k, sup in enumerate(geo.supports):
        if sup.kind == SupportKind.FREE:
            continue
        label = sup.label or f"A{k}"
        best = max(an.results.items(), key=lambda kv: abs(kv[1].reactions[k][0]))
        name, r = best
        M = _moment_at(r, sup.elevation_m) if sup.kind == SupportKind.FIXED else 0.0
        out.append(SupportReaction(label, sup.elevation_m, name, -r.reactions[k][0], M))
        Ms = _moment_at(an.service, sup.elevation_m) if sup.kind == SupportKind.FIXED else 0.0
        out.append(SupportReaction(label, sup.elevation_m, SERVICE.name, -an.service.reactions[k][0], Ms))
    return tuple(out)


def _moment_at(r: BeamResult, y: float) -> float:
    s = min(r.stations, key=lambda st: abs(st.y - y))
    return s.M


# ------------------------------------------------------------------------------ reglas de refuerzo


def rho_v_min(b: Bar, fy: float, rules: BasementLevelRules) -> float:
    """C.14.3.2 (total en ambas caras) o C.21.9.2.1 si el muro es parte del sistema sísmico."""
    if rules.rho_v_min is not None:
        return rules.rho_v_min
    return 0.0012 if b.number <= 5 and fy >= 420 else 0.0015


def rho_h_min(b: Bar, fy: float, rules: BasementLevelRules) -> float:
    """C.14.3.3 (total en ambas caras)."""
    if rules.rho_h_min is not None:
        return rules.rho_h_min
    return 0.0020 if b.number <= 5 and fy >= 420 else 0.0025


def s_max_mm(t_m: float, rules: BasementLevelRules) -> float:
    base = min(3.0 * t_m * 1000.0, 450.0)  # C.14.3.5
    return min(base, rules.s_max_mm) if rules.s_max_mm is not None else base


def s_crack_mm(cc_mm: float, fy: float) -> float:
    """C.10.6.4 con fs = 2/3·fy: s ≤ 380(280/fs) − 2.5cc ≤ 300(280/fs)."""
    fs = 2.0 / 3.0 * fy
    return min(380.0 * 280.0 / fs - 2.5 * cc_mm, 300.0 * 280.0 / fs)


def d_face(t_m: float, cover_mm: float, b: Bar) -> float:
    return t_m * 1000.0 - cover_mm - b.db_mm / 2.0


# ------------------------------------------------------------------------------ verificaciones


def evaluate(inp: BasementWallInput, an: Analysis, r: BasementWallReinforcement, opts: DesignOptions,
             rules: BasementLevelRules) -> tuple[list[Check], list[TraceStep], list[str], dict[str, float]]:
    mat = inp.materials
    fy = mat.fy_MPa
    um = opts.umbral_cd
    checks: list[Check] = []
    trace: list[TraceStep] = []
    warnings: list[str] = []
    laps: dict[str, float] = {}
    rho_max = rho_max_flexure(mat).value
    for sr in r.spans:
        i = sr.span
        env = an.envelopes[i]
        t = an.geometry.thicknesses_m[i]
        if abs(t - sr.thickness_m) > 1e-9:
            raise ValueError(f"Tramo {i + 1}: el espesor del refuerzo ({sr.thickness_m}) no coincide con la geometría ({t})")
        tag = f"bw.S{i + 1}"
        checks.append(min_check(f"{tag}.t_min", "C.14.5.3.2", "Espesor mínimo de muro exterior de sótano",
                                t * 1000.0, T_MIN_M * 1000.0, unit="mm"))
        faces = (("interior", sr.interior, inp.interior_face_cover_mm, env.M_pos, env.M_pos_combo, env.M_pos_y),
                 ("soil", sr.soil, inp.soil_face_cover_mm, env.M_neg, env.M_neg_combo, env.M_neg_y))
        ds = []
        for fname, fb, cov, Mu, combo, y in faces:
            b = bar(fb.bar)
            d = d_face(t, cov, b)
            ds.append(d)
            As = fb.area_mm2_per_m
            label = "cara libre (M+)" if fname == "interior" else "cara del terreno (M−)"
            if Mu > 0:
                pm = phi_mn_rect(As, 1000.0, d, mat)
                checks.append(cd_check(f"{tag}.flex.{fname}", "C.10.2, C.10.3, C.9.3.2", f"Flexión {label}",
                                       pm.value, Mu, umbral=um, unit="kN·m/m", combo=combo,
                                       equation=f"y = {y:.2f} m; d = {d:.0f} mm; As = {As:.0f} mm²/m; {pm.equation}"))
            checks.append(ratio_check(f"{tag}.rho_max.{fname}", "C.10.3.5", f"Tracción controlada {label} (εt ≥ 0.004)",
                                      As / (1000.0 * d), rho_max))
            checks.append(ratio_check(f"{tag}.s_max.{fname}", "C.14.3.5" + (", C.21.9.2.1" if rules.s_max_mm else ""),
                                      f"Separación vertical {label}", fb.spacing_m * 1000.0, s_max_mm(t, rules),
                                      unit="mm"))
            if Mu > 0:
                checks.append(ratio_check(f"{tag}.crack.{fname}", "C.10.6.4 (C.10-4)", f"Control de fisuración {label}",
                                          fb.spacing_m * 1000.0, s_crack_mm(cov, fy), unit="mm",
                                          equation=f"s ≤ 380·280/fs − 2.5·cc ≤ 300·280/fs, fs = 2fy/3, cc = {cov:.0f} mm"))
            checks.append(min_check(f"{tag}.s_min.{fname}", "C.7.6.1", f"Separación libre mínima {label}",
                                    fb.spacing_m * 1000.0 - b.db_mm, min_clear_spacing_mm(b, opts.aggregate_max_mm),
                                    unit="mm"))
            cb = min(cov + b.db_mm / 2.0, fb.spacing_m * 500.0)
            ld = ld_general(b, mat, cb_mm=cb)
            lap = splice_tension(ld.value * rules.ld_factor)
            laps[f"S{i + 1}.{fname}"] = lap.value
            trace.append(TraceStep(f"[S{i + 1}] Traslapo {label} {fb.bar}", f"{ld.clause}, {rules.splice_clause}",
                                   ld.equation + (f" ×{rules.ld_factor}" if rules.ld_factor != 1.0 else ""),
                                   f"ls = {lap.value:.0f} mm"))
        bi, bs = bar(sr.interior.bar), bar(sr.soil.bar)
        rv = max(rho_v_min(bi, fy, rules), rho_v_min(bs, fy, rules))
        checks.append(min_check(f"{tag}.rho_v", rules.rho_clause, "Cuantía vertical mínima (ambas caras)",
                                sr.interior.area_mm2_per_m + sr.soil.area_mm2_per_m, rv * 1000.0 * t * 1000.0,
                                unit="mm²/m", equation=f"ρ = {rv} sobre b·t"))
        bh = bar(sr.horizontal.bar)
        rh = rho_h_min(bh, fy, rules)
        checks.append(min_check(f"{tag}.rho_h", rules.rho_clause.replace("C.14.3.2, ", "") or "C.14.3.3",
                                "Cuantía horizontal mínima (retracción y temperatura, ambas caras)",
                                2.0 * sr.horizontal.area_mm2_per_m, rh * 1000.0 * t * 1000.0, unit="mm²/m",
                                equation=f"ρ = {rh} sobre b·t; dos capas"))
        checks.append(ratio_check(f"{tag}.s_max.horizontal", "C.14.3.5", "Separación del refuerzo horizontal",
                                  sr.horizontal.spacing_m * 1000.0, s_max_mm(t, rules), unit="mm"))
        dv = min(ds)
        vc = vc_simple(1000.0, dv, mat)
        checks.append(cd_check(f"{tag}.shear", "C.11.2.1.1, C.9.3.2.3", "Cortante sin estribos φVc ≥ Vu",
                               PHI_SHEAR * vc.value, env.V, umbral=um, unit="kN/m", combo=env.V_combo,
                               equation=f"φVc = 0.75·{vc.equation}; Vu en el eje del apoyo (conservador)"))
    base = an.geometry.supports[0]
    if base.kind == SupportKind.FIXED:
        bs = bar(r.spans[0].soil.bar)
        lh = ldh(bs, mat)
        if inp.footing_thickness_m is None:
            warnings.append("Base empotrada: dar footing_thickness_m para verificar el anclaje con gancho de las barras "
                            "de la cara del terreno en la cimentación (C.12.5).")
        else:
            avail = inp.footing_thickness_m * 1000.0 - 75.0
            checks.append(min_check("bw.base.anchorage", lh.clause, "Anclaje con gancho en la cimentación (empotramiento)",
                                    avail, lh.value, unit="mm", equation=lh.equation))
    return checks, trace, warnings, laps


def _trace_loads(inp: BasementWallInput, an: Analysis) -> list[TraceStep]:
    lc = an.loads
    s = inp.soil
    out = [TraceStep("Coeficiente de empuje en reposo", "H.6.4.3, H.6.4.4", s.K0_equation, f"K0 = {lc.K0:.4f}")]
    base = inp.geometry.base
    out.append(TraceStep("Presión de tierras + agua en la base (servicio)", "H.6.4.2, H.6.5",
                         f"pH(base) = K0·σ'v + γw·hw", f"{lc.H(base + 1e-9):.2f} kPa"))
    if inp.seismic is not None:
        Hs = s.ground_elev_m - base
        dP = (1.0 if inp.seismic.method.value == "wood" else 0.375) * lc.kh * s.gamma_kN_m3 * Hs**2
        out.append(TraceStep("Incremento sísmico", "H.6.8, H.5.2.5 (Tabla H.5.2-1)",
                             f"kh = {inp.seismic.kh_ratio}·{inp.seismic.a_max_g} = {lc.kh:.4f}; método "
                             f"{inp.seismic.method}; Hs = {Hs:.2f} m", f"ΔPE = {dP:.2f} kN/m"))
    for c in an.combos:
        out.append(TraceStep("Combinación", c.clause, c.name, "sísmica" if c.seismic else "estática"))
    for e in an.envelopes:
        out.append(TraceStep(f"[S{e.span + 1}] Envolvente", "B.2.4.2",
                             f"M+ = {e.M_pos:.2f} ({e.M_pos_combo}, y = {e.M_pos_y:.2f}); M− = {e.M_neg:.2f} "
                             f"({e.M_neg_combo}, y = {e.M_neg_y:.2f}); V = {e.V:.2f} ({e.V_combo})",
                             "kN·m/m, kN/m"))
    return out


# ------------------------------------------------------------------------------ diseño


def _select_face(Mu: float, t: float, cover: float, other_min: float, mat, cands: tuple[Bar, ...],
                 rules: BasementLevelRules, aggregate: float, vertical: bool, s_limit: float | None = None
                 ) -> FaceBars | None:
    best: tuple[float, float, FaceBars] | None = None
    for b in cands:
        d = d_face(t, cover, b)
        need = 0.0
        if Mu > 0:
            req = as_required_rect(Mu, 1000.0, d, mat).value
            if not math.isfinite(req):
                continue
            need = req
        rmin = rho_v_min(b, mat.fy_MPa, rules) if vertical else rho_h_min(b, mat.fy_MPa, rules)
        need = max(need, rmin * 1000.0 * t * 1000.0 / 2.0, other_min)
        smax = s_max_mm(t, rules)
        if vertical and Mu > 0:
            smax = min(smax, s_crack_mm(cover, mat.fy_MPa))
        if s_limit is not None:
            smax = min(smax, s_limit)
        for s in SPACINGS_M:
            if s * 1000.0 > smax + 1e-9 or s * 1000.0 - b.db_mm < min_clear_spacing_mm(b, aggregate):
                continue
            As = b.area_mm2 / s
            if As + 1e-9 < need:
                continue
            if Mu > 0 and phi_mn_rect(As, 1000.0, d, mat).value < Mu - 1e-9:
                continue
            if Mu > 0 and As / (1000.0 * d) > rho_max_flexure(mat).value:
                continue
            key = (As, -s)
            if best is None or key < best[:2]:
                best = (As, -s, FaceBars(b.label, s))
            break
    return best[2] if best else None


def _design_spans(inp: BasementWallInput, an: Analysis, opts: DesignOptions, rules: BasementLevelRules
                  ) -> tuple[list[SpanReinforcement | None], list[int]]:
    mat = inp.materials
    vcands = bars(opts.allowed_bars) if opts.allowed_bars else bars(DEFAULT_VERTICAL)
    hcands = bars(DEFAULT_HORIZONTAL) if not opts.allowed_bars else bars(opts.allowed_bars)
    out: list[SpanReinforcement | None] = []
    grow: list[int] = []
    for e in an.envelopes:
        t = an.geometry.thicknesses_m[e.span]
        fi = _select_face(e.M_pos, t, inp.interior_face_cover_mm, 0.0, mat, vcands, rules, opts.aggregate_max_mm, True)
        fs = _select_face(e.M_neg, t, inp.soil_face_cover_mm, 0.0, mat, vcands, rules, opts.aggregate_max_mm, True)
        fh = _select_face(0.0, t, inp.interior_face_cover_mm, 0.0, mat, hcands, rules, opts.aggregate_max_mm, False)
        shear_ok = True
        if fi and fs:
            dv = min(d_face(t, inp.interior_face_cover_mm, bar(fi.bar)), d_face(t, inp.soil_face_cover_mm, bar(fs.bar)))
            shear_ok = PHI_SHEAR * vc_simple(1000.0, dv, mat).value >= e.V - 1e-9
        if fi is None or fs is None or fh is None or not shear_ok:
            out.append(None)
            grow.append(e.span)
        else:
            out.append(SpanReinforcement(e.span, t, fi, fs, fh))
    return out, grow


class BasementWallModule:
    element_type = ElementType.BASEMENT_WALL
    code = "NSR-10"
    version = VERSION

    def _rules(self, inp: BasementWallInput, opts: DesignOptions) -> BasementLevelRules:
        rules = level_rules(opts, inp.sfrs_member)
        if rules.seismic_required and inp.seismic is None:
            raise ValueError("H.6.8: el empuje sísmico es obligatorio; dar `seismic` (SeismicEarth) con a_max del sitio")
        return rules

    def design(self, inp: BasementWallInput, demands: DemandSet | None, opts: DesignOptions) -> DesignResult:
        rules = self._rules(inp, opts)
        t_max = float(opts.company.get("basement_t_max_m", 0.60))  # type: ignore[arg-type]
        warnings: list[str] = []
        th = [max(t, T_MIN_M) for t in inp.geometry.thicknesses_m]
        if any(a > b + 1e-9 for a, b in zip(th, inp.geometry.thicknesses_m)):
            warnings.append(f"Espesor llevado al mínimo de {T_MIN_M * 1000:.0f} mm (C.14.5.3.2).")
        sols: list[SpanReinforcement | None] = []
        an = analyze(inp, inp.geometry.with_thicknesses(tuple(th)))
        for _ in range(30):
            an = analyze(inp, inp.geometry.with_thicknesses(tuple(th)))
            sols, grow = _design_spans(inp, an, opts, rules)
            grow = [i for i in grow if th[i] + T_STEP_M <= t_max + 1e-9]
            if not grow:
                break
            for i in grow:
                th[i] = round(th[i] + T_STEP_M, 3)
        changed = [i + 1 for i, (a, b) in enumerate(zip(th, inp.geometry.thicknesses_m)) if a > b + 1e-9]
        if changed:
            warnings.append(f"Espesor aumentado en los tramos {changed}: " +
                            ", ".join(f"S{i} = {th[i - 1]:.2f} m" for i in changed))
        final: list[SpanReinforcement] = []
        for i, s in enumerate(sols):
            if s is None:
                warnings.append(f"Tramo S{i + 1}: no se encontró refuerzo que cumpla con t ≤ {t_max} m.")
                t = th[i]
                big = bars(DEFAULT_VERTICAL)[-1].label
                s = SpanReinforcement(i, t, FaceBars(big, 0.10), FaceBars(big, 0.10), FaceBars("#4", 0.20))
            final.append(s)
        r = BasementWallReinforcement(tuple(final), reactions(an))
        checks, trace, w2, laps = evaluate(inp, an, r, opts, rules)
        r = BasementWallReinforcement(r.spans, r.reactions, laps)
        warnings += w2
        trace = _trace_loads(inp, an) + trace
        if inp.sfrs_member:
            warnings.append("El muro hace parte del sistema sísmico: diseñarlo en su plano con engine.design.wall.")
        tc = tuple(checks)
        return DesignResult(ElementType.BASEMENT_WALL, VERSION, DesignResult.status_from(tc, tuple(warnings)), tc, r,
                            tuple(warnings), tuple(trace))

    def check(self, inp: BasementWallInput, provided: BasementWallReinforcement, demands: DemandSet | None,
              opts: DesignOptions) -> DesignResult:
        rules = self._rules(inp, opts)
        if len(provided.spans) != inp.geometry.n_spans:
            raise ValueError("Se requiere un SpanReinforcement por tramo")
        an = analyze(inp, inp.geometry)
        checks, trace, warnings, laps = evaluate(inp, an, provided, opts, rules)
        r = BasementWallReinforcement(provided.spans, reactions(an), laps)
        tc = tuple(checks)
        return DesignResult(ElementType.BASEMENT_WALL, VERSION, DesignResult.status_from(tc, tuple(warnings)), tc, r,
                            tuple(warnings), tuple(_trace_loads(inp, an) + trace))
