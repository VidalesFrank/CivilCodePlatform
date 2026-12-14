"""Esbeltez — NSR-10 C.10.10 (método de magnificación de momentos).

Por eje de flexión (3 ⇒ M3/Mx con r sobre t3; 2 ⇒ M2/My con r sobre t2):

- r = 0.30·h (rectangular, h en la dirección de flexión) o 0.25·D (C.10.10.1.2).
- Pórtico sin desplazamiento: se desprecia si k·lu/r ≤ 34 − 12·M1/M2 ≤ 40 (C.10-7).
  M1/M2 > 0 en curvatura simple. Con fuerzas internas de ETABS (diagrama de momento
  interno) curvatura simple ⇔ los momentos de ambos extremos tienen el mismo signo.
- Magnificación (C.10.10.6): Mc = δns·M2, δns = Cm/(1 − Pu/(0.75·Pc)) ≥ 1,
  Pc = π²·EI/(k·lu)², EI = 0.4·Ec·Ig/(1 + βdns) (C.10-15), Cm = 0.6 + 0.4·M1/M2 (C.10-16)
  o 1.0 con cargas transversales; M2 ≥ M2,min = Pu·(15 + 0.03h) mm (C.10-17, entonces Cm = 1).
  Pu ≥ 0.75·Pc ⇒ inestabilidad: la verificación `col.slenderness.stability_*` falla.
- Pórtico con desplazamiento (opción `sway`): el usuario entrega δs o Q (δs = 1/(1 − Q),
  C.10-20). Como el `DemandSet` trae momentos totales por combinación (no separa Mns y Ms),
  δs se aplica al momento TOTAL de extremo de las combinaciones marcadas `seismic`
  (conservador frente a C.10-18/19). Luego se revisa la magnificación a lo largo del
  elemento con esos momentos de extremo.
"""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass

from ..common.checks import cd_check
from ..common.materials import Materials
from ..types import Check, Demand, DemandSet, TraceStep
from .flexure_axial import DesignPoint
from .inputs import ColumnGeometry, Shape, SlendernessInput


@dataclass(frozen=True)
class AxisSlenderness:
    axis: str  # "3" | "2"
    combo: str
    klu_r: float
    limit: float
    slender: bool
    Pu: float
    M1: float
    M2: float
    Cm: float = 1.0
    Pc: float = math.inf
    delta: float = 1.0
    M2min: float = 0.0
    Mc: float = 0.0


@dataclass(frozen=True)
class SlendernessResult:
    points: tuple[DesignPoint, ...]
    axes: tuple[AxisSlenderness, ...]
    checks: tuple[Check, ...]
    trace: tuple[TraceStep, ...]
    warnings: tuple[str, ...]


def _axis_props(geom: ColumnGeometry, axis: str) -> tuple[float, float, float]:
    """(h en la dirección de flexión, r, Ig) en mm, mm, mm⁴."""
    if geom.shape == Shape.CIRC:
        D = geom.D_mm
        return D, 0.25 * D, math.pi * D**4 / 64.0
    h = geom.dim_y if axis == "3" else geom.dim_x  # M3 flecta sobre t3 (y)
    b = geom.dim_x if axis == "3" else geom.dim_y
    return h, 0.30 * h, b * h**3 / 12.0


def delta_s(sl: SlendernessInput, axis: str) -> float:
    ds = sl.delta_s3 if axis == "3" else sl.delta_s2
    if ds is not None:
        return max(ds, 1.0)
    Q = sl.Q3 if axis == "3" else sl.Q2
    if Q is None:
        raise ValueError(f"sway=True requiere delta_s{axis} o Q{axis} (C.10.10.7)")
    if Q >= 1.0:
        return math.inf
    return max(1.0 / (1.0 - Q), 1.0)


def _comp(d: Demand, axis: str) -> float:
    return d.M3 if axis == "3" else d.M2


def evaluate(geom: ColumnGeometry, mat: Materials, demands: DemandSet, sl: SlendernessInput) -> SlendernessResult:
    lu = sl.lu_mm if sl.lu_mm is not None else geom.clear_height_mm
    warnings: list[str] = []
    trace: list[TraceStep] = []
    ds = {ax: (delta_s(sl, ax) if sl.sway else 1.0) for ax in ("3", "2")}

    by_combo: dict[str, list[Demand]] = defaultdict(list)
    for d in demands.demands:
        by_combo[d.combo].append(d)

    points: list[DesignPoint] = []
    axes: list[AxisSlenderness] = []
    for combo, ds_list in by_combo.items():
        ds_list = sorted(ds_list, key=lambda d: d.station_m)
        seismic = any(d.seismic for d in ds_list)

        def amp(ax: str, m: float, *, _seismic: bool = seismic) -> float:
            return m * ds[ax] if (sl.sway and _seismic) else m

        for i, d in enumerate(ds_list):
            st = "inf" if i == 0 else ("sup" if i == len(ds_list) - 1 else f"{d.station_m:.2f} m")
            points.append(DesignPoint(combo, f"{st}", d.P, amp("3", d.M3), amp("2", d.M2), d.seismic))

        Pu = max(d.P for d in ds_list)
        bot, top = ds_list[0], ds_list[-1]
        mc: dict[str, float] = {}
        any_slender = False
        for ax in ("3", "2"):
            h, r, Ig = _axis_props(geom, ax)
            k = sl.k3 if ax == "3" else sl.k2
            klu_r = k * lu / r
            mb, mt = amp(ax, _comp(bot, ax)), amp(ax, _comp(top, ax))
            M2v, M1v = (mb, mt) if abs(mb) >= abs(mt) else (mt, mb)
            if abs(M2v) < 1e-9:
                ratio = 1.0
            else:
                same = (M1v >= 0) == (M2v >= 0)
                ratio = (1.0 if same else -1.0) * abs(M1v) / abs(M2v)
            limit = min(34.0 - 12.0 * ratio, 40.0)
            slender = klu_r > limit and Pu > 0
            if not slender:
                axes.append(AxisSlenderness(ax, combo, klu_r, limit, False, Pu, M1v, M2v))
                mc[ax] = M2v
                continue
            any_slender = True
            EI = 0.4 * mat.Ec_MPa * Ig / (1.0 + sl.beta_dns)  # N·mm²
            Pc = math.pi**2 * EI / (k * lu) ** 2 / 1e3  # kN
            M2min = Pu * (15.0 + 0.03 * h) / 1e3  # kN·m
            if sl.transverse_load or abs(M2v) < M2min:
                Cm = 1.0
            else:
                Cm = 0.6 + 0.4 * ratio
            M2eff = max(abs(M2v), M2min)
            if Pu >= 0.75 * Pc:
                delta = math.inf
            else:
                delta = max(Cm / (1.0 - Pu / (0.75 * Pc)), 1.0)
            Mc = delta * M2eff
            sign = 1.0 if M2v >= 0 else -1.0
            mc[ax] = sign * Mc
            axes.append(AxisSlenderness(ax, combo, klu_r, limit, True, Pu, M1v, M2v, Cm, Pc, delta, M2min, Mc))
        if any_slender and all(math.isfinite(v) for v in mc.values()):
            points.append(DesignPoint(combo, "Mc (C.10.10)", Pu, mc["3"], mc["2"], seismic))

    checks: list[Check] = []
    for ax in ("3", "2"):
        sl_ax = [a for a in axes if a.axis == ax and a.slender]
        h, r, _ = _axis_props(geom, ax)
        k = sl.k3 if ax == "3" else sl.k2
        klu_r = k * lu / r
        if klu_r > 100:
            warnings.append(f"Eje {ax}: k·lu/r = {klu_r:.0f} > 100: se recomienda análisis de segundo orden (C.10.10)")
        if not sl_ax:
            trace.append(TraceStep(
                f"Esbeltez eje {ax}", "C.10.10.1",
                f"k·lu/r = {k:.2f}·{lu:.0f}/{r:.1f} = {klu_r:.1f} ≤ 34 − 12·M1/M2 (≤ 40) en todas las combinaciones",
                "se desprecia"))
            continue
        worst = max(sl_ax, key=lambda a: a.Pu / a.Pc if math.isfinite(a.Pc) else 0.0)
        checks.append(cd_check(
            f"col.slenderness.stability_{ax}", "C.10.10.6",
            f"Estabilidad de la columna esbelta (eje {ax}): Pu < 0.75·Pc",
            0.75 * worst.Pc, worst.Pu, umbral=1.0, unit="kN", combo=worst.combo,
            equation=f"0.75·Pc = 0.75·π²·EI/(k·lu)² = {0.75 * worst.Pc:.1f} kN; Pu = {worst.Pu:.1f} kN",
        ))
        gov = max(sl_ax, key=lambda a: a.Mc if math.isfinite(a.Mc) else math.inf)
        trace.append(TraceStep(
            f"Magnificación de momentos eje {ax}", "C.10.10.6",
            f"k·lu/r = {gov.klu_r:.1f} > {gov.limit:.1f}; EI = 0.4·Ec·Ig/(1+βdns); Pc = {gov.Pc:.1f} kN; "
            f"Cm = {gov.Cm:.3f}; δns = Cm/(1 − Pu/(0.75Pc)) = {gov.delta:.3f}; "
            f"M2 = max(|{gov.M2:.1f}|, M2,min = {gov.M2min:.1f})",
            f"Mc = {gov.Mc:.1f} kN·m ({gov.combo})"))
    if sl.sway:
        trace.append(TraceStep("Magnificación por desplazamiento lateral", "C.10.10.7",
                               f"δs,3 = {ds['3']:.3f}, δs,2 = {ds['2']:.3f} aplicados a combinaciones sísmicas",
                               "momentos de extremo magnificados"))
    return SlendernessResult(tuple(points), tuple(axes), tuple(checks), tuple(trace), tuple(warnings))
