"""Punzonamiento (cortante en dos direcciones) — NSR-10 C.15.5.2, C.11.11.1.2, C.11.11.2.1, C.11.11.7.

Sección crítica a d/2 de las caras de la columna (circular ⇒ cuadrado de igual área, C.15.3).
Los lados cuya sección caería fuera de la planta (borde a menos de d/2 de la cara) se
eliminan: el perímetro queda de 3 lados (borde, αs = 30) o 2 (esquina, αs = 20). Así la
posición interior/borde/esquina sale de la geometría y no de una etiqueta manual.

Vu = ∫q fuera del área crítica (campo de presión real, incluye contacto parcial).
Transferencia de momento (C.11.11.7.1-2, C.13.5.3.2): el momento desbalanceado respecto al
centroide G del perímetro crítico es M_sc = ∫q·(r − G) fuera del área crítica (equilibrio
del "tapón"); vu = Vu/(b0·d) + γv·M_sc·c/Jc en cada dirección.

Corrige: CivilCode omitía la expresión (b) con αs (no conservador para b0/d grande) y
ARCO/CivilCode ignoraban el momento (Vu con q promedio = P/A).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from ..common.checks import cd_check
from ..common.materials import Materials
from ..common.phi import PHI_SHEAR
from ..types import Check
from .inputs import Column, FootingGeometry
from .soil import PressureField

Segment = tuple[tuple[float, float], tuple[float, float]]


@dataclass(frozen=True)
class CriticalSection:
    x0: float
    x1: float
    y0: float
    y1: float
    segments: tuple[Segment, ...]
    d: float  # m
    b0: float  # m
    xG: float
    yG: float
    Jx: float  # "momento polar" para momento alrededor de x (variación en y), m⁴
    Jy: float  # para momento alrededor de y (variación en x), m⁴
    alpha_s: float
    location: str  # interior | borde | esquina


def critical_section(g: FootingGeometry, col: Column, d: float) -> CriticalSection:
    cx, cy = col.eq_dims
    ox, oy = g.col_x_m, g.col_y_m
    B2, L2 = g.B_m / 2, g.L_m / 2
    X0, X1 = ox - cx / 2 - d / 2, ox + cx / 2 + d / 2
    Y0, Y1 = oy - cy / 2 - d / 2, oy + cy / 2 + d / 2
    x0, x1, y0, y1 = max(X0, -B2), min(X1, B2), max(Y0, -L2), min(Y1, L2)
    segs: list[Segment] = []
    if X0 > -B2:
        segs.append(((x0, y0), (x0, y1)))
    if X1 < B2:
        segs.append(((x1, y0), (x1, y1)))
    if Y0 > -L2:
        segs.append(((x0, y0), (x1, y0)))
    if Y1 < L2:
        segs.append(((x0, y1), (x1, y1)))
    lens = [math.dist(p, q) for p, q in segs]
    b0 = sum(lens)
    if b0 <= 0:
        return CriticalSection(x0, x1, y0, y1, (), d, 0.0, ox, oy, 0.0, 0.0, 40.0, "sin perímetro")
    xG = sum(ln * (p[0] + q[0]) / 2 for ln, (p, q) in zip(lens, segs, strict=True)) / b0
    yG = sum(ln * (p[1] + q[1]) / 2 for ln, (p, q) in zip(lens, segs, strict=True)) / b0
    Jx = Jy = 0.0
    for ln, (p, q) in zip(lens, segs, strict=True):
        if abs(p[1] - q[1]) < 1e-12:  # segmento paralelo a x
            Jy += d * ((q[0] - xG) ** 3 - (p[0] - xG) ** 3) / 3 + ln * d**3 / 12
            Jx += ln * d * (p[1] - yG) ** 2
        else:  # paralelo a y
            Jx += d * ((q[1] - yG) ** 3 - (p[1] - yG) ** 3) / 3 + ln * d**3 / 12
            Jy += ln * d * (p[0] - xG) ** 2
    n = len(segs)
    alpha = {4: 40.0, 3: 30.0}.get(n, 20.0)
    loc = {4: "interior", 3: "borde"}.get(n, "esquina")
    return CriticalSection(x0, x1, y0, y1, tuple(segs), d, b0, xG, yG, abs(Jx), abs(Jy), alpha, loc)


def vc_two_way_MPa(cs: CriticalSection, col: Column, mat: Materials) -> tuple[float, str]:
    """C.11.11.2.1: vc = min(a, b, c)·λ√f'c (MPa)."""
    k = mat.lambda_ * mat.sqrt_fc
    va = 0.17 * (1 + 2 / col.beta) * k
    vb = 0.083 * (cs.alpha_s * cs.d / cs.b0 + 2) * k
    vc = 0.33 * k
    v = min(va, vb, vc)
    eq = (f"(a) 0.17(1+2/β)λ√f'c = {va:.3f}; (b) 0.083(αs·d/b0+2)λ√f'c = 0.083({cs.alpha_s:.0f}·"
          f"{cs.d * 1e3:.0f}/{cs.b0 * 1e3:.0f}+2)·{k:.3f} = {vb:.3f}; (c) 0.33λ√f'c = {vc:.3f} MPa")
    return v, eq


def punching_check(
    fld: PressureField, g: FootingGeometry, col: Column, mat: Materials, d: float, combo: str,
    umbral: float,
) -> Check:
    cs = critical_section(g, col, d)
    F_in, Fx_in, Fy_in = fld.integrate(cs.x0, cs.x1, cs.y0, cs.y1)
    Vu = fld.P - F_in
    clause = "C.15.5.2, C.11.11.2.1, C.11.11.7"
    if cs.b0 <= 0 or Vu <= 1e-9:
        return cd_check("FTG-PUNCH", clause, "Punzonamiento a d/2 (con transferencia de momento)",
                        math.inf, 0.0, umbral=umbral, unit="MPa", combo=combo,
                        equation=f"Vu = {Vu:.1f} kN ≤ 0: no aplica")
    # momento desbalanceado respecto a G (reacción fuera del área crítica)
    Msy = (fld.P * fld.ex - Fx_in) - cs.xG * Vu  # alrededor de y (palanca en x)
    Msx = (fld.P * fld.ey - Fy_in) - cs.yG * Vu  # palanca en y
    bx, by = cs.x1 - cs.x0, cs.y1 - cs.y0
    gvy = 1 - 1 / (1 + 2 / 3 * math.sqrt(bx / by))
    gvx = 1 - 1 / (1 + 2 / 3 * math.sqrt(by / bx))
    Ac = cs.b0 * cs.d
    v_max = -math.inf
    for p, q in cs.segments:
        for x, y in (p, q):
            v = Vu / Ac
            if cs.Jy > 0:
                v += gvy * Msy * (x - cs.xG) / cs.Jy
            if cs.Jx > 0:
                v += gvx * Msx * (y - cs.yG) / cs.Jx
            v_max = max(v_max, v)
    vu = v_max / 1e3  # kPa → MPa
    vc, eq_vc = vc_two_way_MPa(cs, col, mat)
    phivc = PHI_SHEAR * vc
    return cd_check(
        "FTG-PUNCH", clause, f"Punzonamiento a d/2 ({cs.location}, αs = {cs.alpha_s:.0f})",
        phivc, vu, umbral=umbral, unit="MPa", combo=combo,
        equation=(f"b0 = {cs.b0:.3f} m, d = {d * 1e3:.0f} mm; Vu = Pu − ∫q(A crítica) = {fld.P:.1f} − "
                  f"{F_in:.1f} = {Vu:.1f} kN; Msc,x = {Msx:.1f}, Msc,y = {Msy:.1f} kN·m; "
                  f"γv,x = {gvx:.3f}, γv,y = {gvy:.3f}; vu,max = Vu/(b0d) + γv·Msc·c/Jc = {vu:.3f} MPa; "
                  f"{eq_vc}; φvc = {PHI_SHEAR}·{vc:.3f} = {phivc:.3f} MPa"),
    )
