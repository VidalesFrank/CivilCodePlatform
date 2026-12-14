"""Deflexión de paneles en dos direcciones — método de vigas cruzadas (franjas).

NSR-10 C.9.5.3.4 permite espesores menores que los de C.9.5.3 si las deflexiones calculadas
(con Ie de C.9.5.2.3 y λΔ de C.9.5.2.5) no exceden la Tabla C.9.5(b). El procedimiento no
está prescrito; CivilCode usa el método de vigas cruzadas sobre el pórtico equivalente
(Nilson; ACI 435R-95 §4.3):

    δ_centro = ½·[(δ_columna,x + δ_central,y) + (δ_columna,y + δ_central,x)]

donde cada δ es la flecha en el centro de la luz libre de la franja, obtenida por doble
integración de su curvatura κ = M/(Ec·Ie). El diagrama de momento de cada franja se
reconstruye por estática con los momentos de franja del análisis (M−inicio, M+, M−fin):
M(ξ) = −M−i(1−ξ) − M−j·ξ + 4·(M+ + (M−i + M−j)/2)·ξ(1−ξ), que reproduce exactamente los tres
valores. Ie se calcula por región de signo con el momento de SERVICIO de cada región
(escala q_servicio/qu sobre los momentos mayorados; análisis lineal).

En franjas de columna con vigas (αf > 0) la viga aporta rigidez: EI = Ec·(Ie,losa + αf·Is·Ie/Ig),
con Is = inercia bruta de la losa en el ancho l2 (definición de αf, C.13.0) y la misma relación
de fisuración que la losa (aproximación documentada; la viga se diseña en su propio módulo).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Literal

from .serviceability import deflection_from_curvature
from .twoway import PanelAnalysis, PanelGeometry, StripMoments

Region = Literal["pos", "start", "end"]
# ie_fn(direction, strip, region, Ma_service_per_m [kN·m/m]) -> (Ie, Ig) en mm⁴ por metro
IeFn = Callable[[str, str, Region, float], tuple[float, float]]

N_STATIONS = 120


def strip_diagram(sm: StripMoments, ln_m: float, scale: float = 1.0) -> tuple[list[float], list[float]]:
    xs = [ln_m * i / N_STATIONS for i in range(N_STATIONS + 1)]
    Mi, Mp, Mj = sm.M_neg_start * scale, sm.M_pos * scale, sm.M_neg_end * scale
    k = 4.0 * (Mp + (Mi + Mj) / 2.0)
    Ms = [-Mi * (1 - x / ln_m) - Mj * x / ln_m + k * (x / ln_m) * (1 - x / ln_m) for x in xs]
    return xs, Ms


def strip_deflection_mm(sm: StripMoments, ln_m: float, scale: float, Ec_MPa: float, ie_fn: IeFn,
                        beam_alpha: float = 0.0, Is_beam_ref: float = 0.0) -> tuple[float, dict[str, float]]:
    """Flecha en el centro de la luz de la franja (mm) bajo momentos de servicio."""
    xs, Ms = strip_diagram(sm, ln_m, scale)
    half = ln_m / 2.0
    Mpos = max(max(Ms), 0.0)
    Mi = max(max((-m for x, m in zip(xs, Ms) if x <= half), default=0.0), 0.0)
    Mj = max(max((-m for x, m in zip(xs, Ms) if x > half), default=0.0), 0.0)
    ies = {"pos": ie_fn(sm.direction, sm.strip, "pos", Mpos), "start": ie_fn(sm.direction, sm.strip, "start", Mi),
           "end": ie_fn(sm.direction, sm.strip, "end", Mj)}
    EI = {}
    for reg, (Ie, Ig) in ies.items():
        I = Ie * sm.width_m  # mm⁴ en el ancho de la franja
        if beam_alpha > 0.0 and Ig > 0:
            I += beam_alpha * Is_beam_ref * Ie / Ig
        EI[reg] = Ec_MPa * I  # N·mm²
    kap = []
    for x, m in zip(xs, Ms):
        reg = "pos" if m >= 0 else ("start" if x <= half else "end")
        kap.append(m * sm.width_m * 1e6 / EI[reg] * 1e3)  # 1/m (momento total de la franja)
    ys = deflection_from_curvature(xs, kap)
    mid = ys[len(ys) // 2] * 1e3
    return mid, {f"Ie_{k}": v[0] for k, v in ies.items()} | {"Ma+": Mpos, "Ma-i": Mi, "Ma-j": Mj}


@dataclass(frozen=True)
class PanelDeflection:
    delta_mm: float
    parts: dict[str, float]
    equation: str


def panel_deflection_mm(an: PanelAnalysis, g: PanelGeometry, scale: float, Ec_MPa: float, ie_fn: IeFn,
                        Is_per_m_mm4: float) -> PanelDeflection:
    """δ en el centro del panel (vigas cruzadas). scale = q_servicio/qu.

    Is_per_m_mm4: inercia bruta de la losa por metro (para la rigidez de vigas vía αf·Is·l2).
    """
    d: dict[str, float] = {}
    for dirn in ("x", "y"):
        other = "y" if dirn == "x" else "x"
        for s in ("column", "middle"):
            sm = an.strip(dirn, s)  # type: ignore[arg-type]
            alpha = g.alpha(dirn) if s == "column" else 0.0  # type: ignore[arg-type]
            Is_ref = Is_per_m_mm4 * g.L(other)  # type: ignore[arg-type]
            d[f"{s}_{dirn}"], _ = strip_deflection_mm(sm, an.ln[dirn], scale, Ec_MPa, ie_fn, alpha, Is_ref)
    a = d["column_x"] + d["middle_y"]
    b = d["column_y"] + d["middle_x"]
    delta = 0.5 * (a + b)
    eq = (f"δ = ½[(δc,x + δm,y) + (δc,y + δm,x)] = ½[({d['column_x']:.2f} + {d['middle_y']:.2f}) + "
          f"({d['column_y']:.2f} + {d['middle_x']:.2f})] = {delta:.2f} mm")
    return PanelDeflection(delta, d, eq)
