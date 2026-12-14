"""Verificaciones de los pilotes: geotécnicas (servicio) y estructurales (mayoradas).

Geotecnia, POR PILOTE con su propio tipo (ARCO usaba el tipo del primer pilote para el
agregado del dado):
    compresión  C/D = Qc,adm / R_i,máx          (Qc sísmica en combos sísmicos si se declara)
    tracción    C/D = Qt,adm / |R_i,mín|        (Qt = 0 con tracción ⇒ C/D = 0, no cumple)
    lateral     C/D = Qlat,adm / V_i,  V_i = √(Vx² + Vy²)/n (dado rígido, pilotes iguales).
                ARCO ignoraba VX/VY; sin Qlat declarado se reporta V_i como advertencia.

Estructural, por TIPO de pilote con las reacciones mayoradas (peso del dado ×1.2 / ×0.9):
reutiliza `engine.design.pier` (P-M con momento resultante, tracción, cortante con Nu con
signo, detallado y confinamiento por nivel de la Tabla C.15.11-1 / C.21.12.4) y, con las
reacciones de servicio y mayoradas, los esfuerzos axiales de C.15.11.3 (C.15-2 a C.15-5;
company["pier_axial_coefs"] solo los hace más estrictos). Momento en la cabeza por carga lateral con cabeza
empotrada: Mu = Vu,i·Lf/2 (Lf = longitud equivalente de empotramiento del tipo; sin Lf se
advierte que no se verificó). Corrige ARCO: φ fijo 0.65 y Pn = Pu (no el diagrama de diseño).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from ..common.checks import cd_check
from ..pier import axial as pier_axial
from ..pier.detailing import confinement_checks, fc_check, longitudinal_checks
from ..pier.flexure import CircularEvaluator, PMPoint, build_section, pm_checks
from ..pier.inputs import PierGeometry, PierReinforcement, TransverseKind
from ..pier.shear import shear_checks, shear_section
from ..types import Check, Demand, DesignOptions, TraceStep
from .group import Reactions
from .inputs import PileCapInput, PileType


def geotech_checks(inp: PileCapInput, service: list[Reactions], umbral: float) -> tuple[list[Check], list[str]]:
    out: list[Check] = []
    warnings: list[str] = []
    if not service:
        return out, warnings
    n = len(inp.piles)
    for i, slot in enumerate(inp.piles):
        pt = inp.ptype(slot.type_name)
        tag = f"P{i + 1}({slot.x_m:+.2f},{slot.y_m:+.2f})"
        best: tuple[float, Reactions, float, float] | None = None
        for r in service:
            Qc = pt.Qc_allow_seismic_kN if (r.seismic and pt.Qc_allow_seismic_kN is not None) else pt.Qc_allow_kN
            if r.R[i] > 0:
                c = Qc / r.R[i]
                if best is None or c < best[0]:
                    best = (c, r, Qc, r.R[i])
        if best is not None:
            _, r, Qc, R = best
            out.append(cd_check(f"pile.geotech.compression[{tag}]", "Título H (admisible)",
                                f"Compresión de servicio en el pilote {tag} ({pt.name})", Qc, R, umbral=umbral,
                                unit="kN", combo=r.combo, equation=f"Qc,adm = {Qc:.0f} kN; R = {R:.1f} kN"))
        rmin = min(service, key=lambda r: r.R[i])
        if rmin.R[i] < 0:
            out.append(cd_check(f"pile.geotech.tension[{tag}]", "Título H (admisible)",
                                f"Tracción de servicio en el pilote {tag} ({pt.name})", pt.Qt_allow_kN, -rmin.R[i],
                                umbral=umbral, unit="kN", combo=rmin.combo,
                                equation=f"Qt,adm = {pt.Qt_allow_kN:.0f} kN; T = {-rmin.R[i]:.1f} kN",
                                note="" if pt.Qt_allow_kN > 0 else "El tipo no admite tracción (Qt = 0)"))
    # lateral (igual para todos los pilotes)
    rv = max(service, key=lambda r: math.hypot(r.Vx, r.Vy))
    V = math.hypot(rv.Vx, rv.Vy) / n
    if V > 1e-9:
        for pt in {inp.ptype(p.type_name).name: inp.ptype(p.type_name) for p in inp.piles}.values():
            if pt.Qlat_allow_kN is not None:
                out.append(cd_check(f"pile.geotech.lateral[{pt.name}]", "Título H (admisible)",
                                    f"Carga lateral de servicio por pilote ({pt.name})", pt.Qlat_allow_kN, V,
                                    umbral=umbral, unit="kN", combo=rv.combo,
                                    equation=f"V = √(Vx² + Vy²)/n = √({rv.Vx:.1f}² + {rv.Vy:.1f}²)/{n} = {V:.1f} kN; "
                                             f"Qlat,adm = {pt.Qlat_allow_kN:.0f} kN"))
            else:
                warnings.append(f"Pilote {pt.name}: carga lateral de servicio {V:.1f} kN/pilote ({rv.combo}) sin "
                                "Qlat admisible declarado — no verificada (Título H)")
    return out, warnings


@dataclass(frozen=True)
class PileStructOutcome:
    checks: tuple[Check, ...]
    warnings: tuple[str, ...]
    trace: tuple[TraceStep, ...]


def _pier_view(pt: PileType) -> tuple[PierGeometry, PierReinforcement | None, bool]:
    g = PierGeometry(pt.D_m, pt.length_m, fixity_depth_m=pt.fixity_depth_m, label=pt.name)
    if pt.n_bars is None or pt.bar is None:
        return g, None, False
    has_t = pt.transverse_bar is not None and pt.pitch_mm is not None
    r = PierReinforcement(pt.n_bars, pt.bar, pt.transverse_bar or "#3",
                          pt.pitch_conf_mm or pt.pitch_mm or 1e9, pt.pitch_mm or 1e9)
    return g, r, has_t


def structural_checks(inp: PileCapInput, comp: list[Reactions], tens: list[Reactions], opts: DesignOptions,
                      service: list[Reactions] | None = None) -> PileStructOutcome:
    """comp: reacciones mayoradas con peso ×máx; tens: con peso ×mín (mismas combinaciones);
    service: reacciones de servicio (esfuerzos axiales de C.15.11.3; None ⇒ no se verifican)."""
    umbral, level = opts.umbral_cd, opts.dissipation
    out: list[Check] = []
    warnings: list[str] = []
    trace: list[TraceStep] = []
    n = len(inp.piles)
    for pt in {inp.ptype(p.type_name).name: inp.ptype(p.type_name) for p in inp.piles}.values():
        idx = [i for i, p in enumerate(inp.piles) if p.type_name == pt.name]
        mat = pt.materials or inp.materials
        geom, reinf, has_trans = _pier_view(pt)
        prefix = f"pile[{pt.name}]"
        # demandas por pilote: (P, V, M) con M = V·Lf/2 si se conoce Lf
        demands: list[Demand] = []
        points: list[PMPoint] = []
        lat_unchecked = False
        for rc, rt in zip(comp, tens, strict=True):
            Vp = math.hypot(rc.Vx, rc.Vy) / n
            Mp = Vp * pt.fixity_depth_m / 2.0 if pt.fixity_depth_m is not None else 0.0
            if Vp > 1e-9 and pt.fixity_depth_m is None:
                lat_unchecked = True
            for i in idx:
                for P in (rc.R[i], rt.R[i]):
                    demands.append(Demand(rc.combo, 0.0, P, V2=Vp, seismic=rc.seismic))
                    points.append(PMPoint(rc.combo, 0.0, P, Mp, 0.0))
        coefs = pier_axial.company_coefs(opts.company)
        if coefs is not None and service is not None:
            svc_d = [Demand(r.combo, 0.0, r.R[i], seismic=r.seismic) for r in service for i in idx]
            out += pier_axial.stress_checks(geom.Ag_mm2, mat, svc_d, demands, coefs, umbral, prefix=prefix)
        out.append(fc_check(mat, level, prefix=prefix))
        if lat_unchecked:
            warnings.append(f"Pilote {pt.name}: sin longitud de empotramiento (fixity_depth_m) — el momento en la "
                            "cabeza por carga lateral no se verificó")
        if reinf is None:
            out.append(Check(f"{prefix}.long.rho_min", "Tabla C.15.11-1",
                             f"Pilote {pt.name} sin refuerzo longitudinal declarado", "cd", 0.0, 1.0, False,
                             note="Declarar n_bars y bar del tipo de pilote"))
            continue
        spiral = pt.transverse_kind == TransverseKind.SPIRAL
        sec = build_section(geom.D_mm, None, reinf.n_bars, reinf.main, reinf.tie, pt.cover_mm, spiral)
        ev = CircularEvaluator(sec, mat, reinf.n_bars)
        out += pm_checks(ev, points, umbral, prefix=prefix)
        out += pier_axial.tension_check(reinf.Ast_mm2, mat, demands, umbral, prefix=prefix)
        out += longitudinal_checks(geom, reinf, level, pt.cover_mm, opts.aggregate_max_mm, opts.company, prefix=prefix,
                                   kind=pt.transverse_kind)
        ss = shear_section(geom.D_mm, None, geom.Ag_mm2, reinf.tie)
        if not has_trans:
            ss = type(ss)(ss.bw_mm, ss.d_mm, ss.Ag_mm2, 0.0)
            warnings.append(f"Pilote {pt.name}: sin refuerzo transversal declarado — cortante solo con Vc y "
                            f"confinamiento ({level}) no verificado (Tabla C.15.11-1)")
        s_cap = reinf.pitch_conf_mm
        out += shear_checks(ss, mat, [d for d in demands if d.V2 > 0], lambda z, s=s_cap: s, umbral, prefix=prefix)
        if has_trans:
            out += confinement_checks(geom, mat, reinf, pt.transverse_kind, level, pt.cover_mm, prefix=prefix,
                                      hinge=pt.head_plastic_hinge).checks
        trace.append(TraceStep(f"Pilote {pt.name}", "C.10.2, C.11, C.15.11",
                               f"Ø{pt.D_m:.2f} m, {reinf.n_bars}{reinf.bar}; {len(idx)} pilotes de este tipo",
                               f"Pu,máx = {max(p.P for p in points):.1f} kN; Pu,mín = {min(p.P for p in points):.1f} kN"))
    return PileStructOutcome(tuple(out), tuple(warnings), tuple(trace))
