"""Límites geométricos de losas nervadas (NSR-10 C.8.13) y ancho efectivo de ala (C.8.12.2).

Valores NSR-10 marcados "(verificar)": la redacción colombiana de C.8.13 difiere de ACI 318-08
(separaciones máximas mayores, altura ≤ 5·bw). Los factores son configurables por
`DesignOptions.company` y se listan como dudas en la metodología.
"""

from __future__ import annotations

from ..common.calc import Calc
from ..common.checks import min_check, ratio_check
from ..types import Check, DesignOptions
from .inputs import RibSection, System

BW_MIN_MM = 100.0  # C.8.13.2
DEPTH_FACTOR_NSR = 5.0  # C.8.13.2 NSR-10 (ACI 318-08: 3.5) — verificar
CLEAR_SPACING_FOR_VC_BONUS_M = 0.75  # C.8.13.3 ACI; condición conservadora para 1.1·Vc


def effective_flange_m(sec: RibSection, span_m: float) -> Calc:
    """C.8.12.2: be ≤ L/4; ala sobresaliente a cada lado ≤ 8·hf y ≤ sw/2.

    Corrección frente a ARCO: ARCO usaba ln/8 por lado (ACI 318-14/19, Tabla 6.3.2.1).
    """
    a = span_m / 4.0
    b = sec.bw_m + 16.0 * sec.tf_m
    c = sec.bw_m + sec.clear_spacing_m  # = separación c-c
    val = min(a, b, c)
    return Calc(val, "m", "C.8.12.2",
                f"be = min(L/4 = {a:.3f}, bw + 16hf = {b:.3f}, bw + sw = {c:.3f})")


def max_spacing_m(sec: RibSection, system: System) -> Calc:
    """C.8.13.3 NSR-10 (verificar): c-c ≤ min(2.5h, 1.20 m) en una dirección;
    ≤ min(3.5h, 1.50 m) en dos direcciones."""
    if system == "one_way":
        v = min(2.5 * sec.h_m, 1.20)
        return Calc(v, "m", "C.8.13.3 (verificar)", f"s ≤ min(2.5h, 1.20) = min({2.5 * sec.h_m:.3f}, 1.20)")
    v = min(3.5 * sec.h_m, 1.50)
    return Calc(v, "m", "C.8.13.3 (verificar)", f"s ≤ min(3.5h, 1.50) = min({3.5 * sec.h_m:.3f}, 1.50)")


def topping_min_mm(sec: RibSection) -> Calc:
    """Loseta mínima (verificar numeración NSR-10):
    formaleta removible: ≥ max(sw/12, 50 mm) (C.8.13.6.1);
    aligeramiento permanente: ≥ max(sw/20, 45 mm) (C.8.13.5.2)."""
    sw = sec.clear_spacing_m * 1e3
    if sec.forms == "removable":
        return Calc(max(sw / 12.0, 50.0), "mm", "C.8.13.6.1 (verificar)", f"tf ≥ max(sw/12 = {sw / 12:.1f}, 50)")
    return Calc(max(sw / 20.0, 45.0), "mm", "C.8.13.5.2 (verificar)", f"tf ≥ max(sw/20 = {sw / 20:.1f}, 45)")


def dimension_checks(sec: RibSection, system: System, opts: DesignOptions,
                     cross_rib_clear_spacing_m: float | None = None) -> tuple[list[Check], list[str]]:
    """joist.dims.* + joist.cross_ribs + joist.topping.thickness. Devuelve (checks, avisos)."""
    checks: list[Check] = []
    warnings: list[str] = []
    bw = sec.bw_m * 1e3
    checks.append(min_check("joist.dims.bw", "C.8.13.2", "Ancho mínimo del nervio", bw, BW_MIN_MM,
                            unit="mm", equation=f"bw = {bw:.0f} ≥ {BW_MIN_MM:.0f} mm"))
    k = float(opts.company.get("joist_depth_factor", DEPTH_FACTOR_NSR))  # type: ignore[arg-type]
    hc = (sec.h_m - sec.tf_m) * 1e3
    checks.append(ratio_check("joist.dims.depth", "C.8.13.2 (verificar factor NSR-10)",
                              "Altura libre del nervio (bajo la loseta) / bw", hc / bw, k,
                              equation=f"(h − tf)/bw = {hc:.0f}/{bw:.0f} = {hc / bw:.2f} ≤ {k:g}"))
    smax = max_spacing_m(sec, system)
    checks.append(ratio_check("joist.dims.spacing", smax.clause, "Separación c-c de nervios",
                              sec.spacing_m / smax.value, 1.0, unit="-",
                              equation=f"s = {sec.spacing_m:.3f} m; {smax.equation} = {smax.value:.3f} m"))
    if system == "one_way":
        lim = min(10.0 * sec.h_m, 4.0)
        if cross_rib_clear_spacing_m is None:
            warnings.append("C.8.13 (riostras): separación de nervios transversales no informada; no verificada")
        else:
            checks.append(ratio_check("joist.cross_ribs", "C.8.13 riostras (verificar numeración NSR-10)",
                                      "Separación libre de nervios transversales de repartición",
                                      cross_rib_clear_spacing_m / lim, 1.0,
                                      equation=f"{cross_rib_clear_spacing_m:.2f} ≤ min(10h, 4.0) = {lim:.2f} m"))
    tmin = topping_min_mm(sec)
    checks.append(min_check("joist.topping.thickness", tmin.clause, "Espesor mínimo de loseta",
                            sec.tf_m * 1e3, tmin.value, unit="mm",
                            equation=f"tf = {sec.tf_m * 1e3:.0f} mm; {tmin.equation} = {tmin.value:.1f} mm"))
    return checks, warnings


def vc_bonus_applies(sec: RibSection, dims: list[Check]) -> bool:
    """C.8.13.8: 1.1·Vc solo si el sistema cumple C.8.13 (bw, h/bw, separación) y, como
    criterio conservador (ACI 318-08 C.8.13.3), separación LIBRE ≤ 750 mm (duda abierta)."""
    ok = all(c.passes for c in dims if c.id.startswith("joist.dims."))
    return ok and sec.clear_spacing_m <= CLEAR_SPACING_FOR_VC_BONUS_M + 1e-9
