"""Análisis de losas macizas en una dirección (franja de 1 m).

- "end"/"interior": coeficientes aproximados de NSR-10 **C.8.3.3** (normativos), con sus
  condiciones de aplicación verificadas (≥ 2 vanos, luces adyacentes ≤ 1.2 veces, L ≤ 3D).
- "simple": estática de viga simplemente apoyada (wu·ln²/8).
- "cantilever": estática de voladizo (wu·ln²/2).

Los mismos coeficientes multiplicados por la carga de SERVICIO dan los momentos de servicio
para deflexiones (aproximación usual; Ie con Ma de servicio, C.9.5.2.3).
"""

from __future__ import annotations

from dataclasses import dataclass

from ..types import TraceStep
from .inputs import OneWaySlabInput
from .twoway import factored_load


@dataclass(frozen=True)
class OneWayMoments:
    """Momentos por metro (magnitudes ≥ 0) y cortante de diseño en la cara (kN/m)."""

    M_neg_start: float
    M_pos: float
    M_neg_end: float
    V_face_start: float
    V_face_end: float
    clause: str
    note: str


def coefficients_c833(inp: OneWaySlabInput, w: float, *, check_limits: bool = True,
                      qD: float = 0.0, qL: float = 0.0) -> OneWayMoments:
    ln = inp.ln_m
    st = inp.span_type
    if st == "simple":
        return OneWayMoments(0.0, w * ln**2 / 8.0, 0.0, w * ln / 2.0, w * ln / 2.0,
                             "estática", "simplemente apoyada: wu·ln²/8")
    if st == "cantilever":
        return OneWayMoments(w * ln**2 / 2.0, 0.0, 0.0, w * ln, 0.0, "estática", "voladizo: wu·ln²/2")
    if check_limits:
        errs = []
        if inp.n_spans is None or inp.n_spans < 2:
            errs.append("C.8.3.3(a): se requieren ≥ 2 vanos (n_spans)")
        adj = inp.adjacent_ln_m if inp.adjacent_ln_m is not None else ln
        if max(adj, ln) / min(adj, ln) > 1.2 + 1e-9:
            errs.append(f"C.8.3.3(b): luces adyacentes difieren más de 20 % ({ln:.2f} vs {adj:.2f})")
        if qL > 3.0 * qD + 1e-9:
            errs.append(f"C.8.3.3(d): L = {qL:.2f} > 3D = {3 * qD:.2f} kN/m²")
        if errs:
            raise ValueError("Coeficientes C.8.3.3 no aplicables: " + "; ".join(errs)
                             + ". Analizar el sistema (C.8.3.1) y usar el módulo con demandas.")
    adj = inp.adjacent_ln_m if inp.adjacent_ln_m is not None else ln
    ln_neg = (ln + adj) / 2.0  # C.8.3.3: ln para M− = promedio de luces libres adyacentes
    short = ln <= 3.0 and adj <= 3.0
    if st == "end":
        ext = inp.exterior_support
        neg_s = {"unrestrained": 0.0, "spandrel": w * ln**2 / 24.0, "column": w * ln**2 / 16.0}[ext]
        pos = w * ln**2 / (11.0 if ext == "unrestrained" else 14.0)
        if short:
            neg_e, k_e = w * ln_neg**2 / 12.0, "12"
        else:
            k = 9.0 if inp.n_spans == 2 else 10.0
            neg_e, k_e = w * ln_neg**2 / k, f"{k:g}"
        if short and ext != "unrestrained":
            neg_s = max(neg_s, w * ln**2 / 12.0)
        note = (f"vano extremo ({ext}): M−ext = {neg_s:.2f}, M+ = wu·ln²/{11 if ext == 'unrestrained' else 14}, "
                f"M−int = wu·ln²/{k_e}; V = 1.15·wu·ln/2 en el primer apoyo interior")
        return OneWayMoments(neg_s, pos, neg_e, w * ln / 2.0, 1.15 * w * ln / 2.0, "C.8.3.3", note)
    # interior
    k_s = 12.0 if short else (10.0 if inp.next_to_end_span and (inp.n_spans or 0) > 2 else 11.0)
    k_e = 12.0 if short else 11.0
    neg_s = w * ln_neg**2 / k_s
    neg_e = w * ln_neg**2 / k_e
    v_s = (1.15 if inp.next_to_end_span else 1.0) * w * ln / 2.0
    note = f"vano interior: M− = wu·ln²/{k_s:g} y /{k_e:g}, M+ = wu·ln²/16"
    return OneWayMoments(neg_s, w * ln**2 / 16.0, neg_e, v_s, w * ln / 2.0, "C.8.3.3", note)


def analyze_one_way(inp: OneWaySlabInput, h_m: float) -> tuple[OneWayMoments, float, str, float, list[TraceStep]]:
    """Devuelve (momentos mayorados, wu, combo, qD total, traza)."""
    sw = inp.loads.gamma_kN_m3 * h_m
    qD = sw + inp.loads.qD_super_kN_m2
    qL = inp.loads.qL_kN_m2
    wu, combo = factored_load(qD, qL)
    m = coefficients_c833(inp, wu, qD=qD, qL=qL)
    trace = [
        TraceStep("Cargas", "B.3.2, B.2.4.2",
                  f"qD = γ·h + qD,sup = {inp.loads.gamma_kN_m3:.1f}·{h_m:.3f} + {inp.loads.qD_super_kN_m2:.2f} = {qD:.3f}; qL = {qL:.2f}",
                  f"wu = {wu:.3f} kN/m² ({combo})"),
        TraceStep("Momentos y cortantes", m.clause, m.note,
                  f"M− inicio = {m.M_neg_start:.2f}, M+ = {m.M_pos:.2f}, M− fin = {m.M_neg_end:.2f} kN·m/m; "
                  f"V cara = {m.V_face_start:.2f} / {m.V_face_end:.2f} kN/m"),
    ]
    return m, wu, combo, qD, trace


def service_diagram(inp: OneWaySlabInput, w: float, n: int = 200) -> tuple[list[float], list[float]]:
    """Diagrama de momento de servicio por estática con los M− de extremo de C.8.3.3.

    M(x) = w·x(ln − x)/2 − M−i(1 − x/ln) − M−j·x/ln (vano), o −w(ln − x)²/2 (voladizo).
    """
    ln = inp.ln_m
    xs = [ln * i / n for i in range(n + 1)]
    if inp.span_type == "cantilever":
        return xs, [-w * (ln - x) ** 2 / 2.0 for x in xs]
    m = coefficients_c833(inp, w, check_limits=False)
    Ms, Me = m.M_neg_start, m.M_neg_end
    return xs, [w * x * (ln - x) / 2.0 - Ms * (1 - x / ln) - Me * x / ln for x in xs]
