"""Capacidad geotécnica de la pila (punta + fuste) con cargas de SERVICIO — NSR-10 Título H.

Capacidades admisibles (el FS del Título H ya está en q y f):
    Q_punta = q_punta · A_punta          A_punta = π·Dc²/4 (campana) o π·D²/4 sin campana
    Q_fuste = f_fuste · π·D·L_f          (corrige ARCO: sin campana ARCO tomaba A_punta = 0)
    C/D = (Q_punta + Q_fuste) / Ps,máx   (estática: combos de servicio no sísmicos;
                                          sísmica: combos de servicio con Demand.seismic)
    Tracción: C/D = (f_up·π·D·L_f [+ W]) / |Ps,mín|; sin f_up declarado la capacidad es 0.
El umbral es el C/D del proyecto (0.90 [EMPRESA], duda 2 de la metodología).
"""

from __future__ import annotations

import math
from collections.abc import Sequence

from ..common.checks import cd_check
from ..types import Check, Demand, TraceStep
from .inputs import GeotechParams, PierGeometry


def self_weight_kN(geom: PierGeometry, gp: GeotechParams) -> float:
    return gp.gamma_c_kN_m3 * geom.Ag_mm2 * 1e-6 * geom.length_m if gp.include_self_weight else 0.0


def capacities(geom: PierGeometry, gp: GeotechParams, seismic: bool) -> tuple[float, float, str]:
    q = gp.q_tip_seismic_kPa if (seismic and gp.q_tip_seismic_kPa is not None) else gp.q_tip_static_kPa
    f = gp.f_shaft_seismic_kPa if (seismic and gp.f_shaft_seismic_kPa is not None) else gp.f_shaft_kPa
    Lf = gp.friction_length_m if gp.friction_length_m is not None else geom.length_m
    At = geom.tip_area_m2
    Qt = q * At
    Qf = f * math.pi * geom.D_m * Lf
    dt = geom.bell_D_m if geom.bell_D_m is not None else geom.D_m
    eq = (f"Q_punta = q·π·{dt:.2f}²/4 = {q:.0f}·{At:.4f} = {Qt:.1f} kN; "
          f"Q_fuste = f·π·D·L = {f:.0f}·π·{geom.D_m:.2f}·{Lf:.2f} = {Qf:.1f} kN")
    return Qt, Qf, eq


def geotech_checks(geom: PierGeometry, gp: GeotechParams, service: Sequence[Demand],
                   umbral: float) -> tuple[list[Check], list[TraceStep]]:
    out: list[Check] = []
    trace: list[TraceStep] = []
    W = self_weight_kN(geom, gp)
    for seismic, cid, label in ((False, "pier.geotech.static", "estática"), (True, "pier.geotech.seismic", "sísmica")):
        fam = [d for d in service if d.seismic == seismic]
        if not fam:
            continue
        dmax = max(fam, key=lambda d: d.P)
        Ps = dmax.P + W
        Qt, Qf, eq = capacities(geom, gp, seismic)
        if Ps > 0:
            out.append(cd_check(
                cid, "Título H (capacidad admisible)", f"Capacidad geotécnica a compresión ({label}), cargas de servicio",
                Qt + Qf, Ps, umbral=umbral, unit="kN", combo=dmax.combo,
                equation=f"{eq}; Ps = {dmax.P:.1f}{f' + W = {W:.1f}' if W else ''} kN"))
            trace.append(TraceStep(f"Geotecnia {label}", "Título H", eq, f"Qadm = {Qt + Qf:.1f} kN"))
    if service:
        dmin = min(service, key=lambda d: d.P)
        T = -(dmin.P + W)
        if T > 0:
            Lf = gp.friction_length_m if gp.friction_length_m is not None else geom.length_m
            fu = gp.f_shaft_uplift_kPa
            Qu = (fu * math.pi * geom.D_m * Lf) if fu is not None else 0.0
            out.append(cd_check(
                "pier.geotech.uplift", "Título H (capacidad admisible a tracción)",
                "Capacidad geotécnica a tracción (arrancamiento), cargas de servicio", Qu, T, umbral=umbral, unit="kN",
                combo=dmin.combo,
                equation=(f"Q_arr = f_up·π·D·L = {fu:.0f}·π·{geom.D_m:.2f}·{Lf:.2f} = {Qu:.1f} kN" if fu is not None
                          else "Sin f_shaft_uplift_kPa declarado: capacidad a tracción = 0")
                + f"; Ts = {T:.1f} kN",
                note="" if fu is not None else "El estudio de suelos debe dar la fricción a tracción."))
    return out, trace


def bell_diameter_required_m(geom: PierGeometry, gp: GeotechParams, Ps_kN: float, seismic: bool,
                             umbral: float) -> float | None:
    """Diámetro de campana que haría cumplir C/D ≥ umbral (para la advertencia de design())."""
    q = gp.q_tip_seismic_kPa if (seismic and gp.q_tip_seismic_kPa is not None) else gp.q_tip_static_kPa
    _, Qf, _ = capacities(geom, gp, seismic)
    need = umbral * Ps_kN - Qf
    if q <= 0:
        return None
    if need <= 0:
        return geom.D_m
    return max(geom.D_m, math.sqrt(4.0 * need / (math.pi * q)))
