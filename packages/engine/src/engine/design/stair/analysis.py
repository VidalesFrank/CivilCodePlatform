"""Viga de un vano con carga uniforme a trozos sobre la proyección horizontal.

Convención: M > 0 = momento positivo (tracción abajo); momentos de extremo negativos si hay
empotramiento. Extremos "fixed" se resuelven por compatibilidad (giro nulo) con EI constante:
  A0 + MA·L/3 + MB·L/6 = 0 ;  B0 + MA·L/6 + MB·L/3 = 0,
con A0 = ∫M0·(1 − x/L)dx, B0 = ∫M0·(x/L)dx (M0 = momento isostático). Las integrales se
evalúan con Simpson por tramo (exacto: integrando cúbico por tramos).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from .loads import Segment

N_SUB = 200  # subdivisiones (pares) por tramo: malla determinista


@dataclass(frozen=True)
class BeamResult:
    L: float
    xs: tuple[float, ...]
    M: tuple[float, ...]  # kN·m
    V: tuple[float, ...]  # kN
    MA: float  # momento en x = 0 (≤ 0)
    MB: float  # momento en x = L (≤ 0)
    M_pos_max: float
    x_pos_max: float
    R_A: float
    R_B: float

    def V_at(self, x: float) -> float:
        return _interp(self.xs, self.V, x)

    def M_at(self, x: float) -> float:
        return _interp(self.xs, self.M, x)


def _interp(xs: Sequence[float], ys: Sequence[float], x: float) -> float:
    if x <= xs[0]:
        return ys[0]
    for i in range(1, len(xs)):
        if x <= xs[i]:
            t = (x - xs[i - 1]) / (xs[i] - xs[i - 1]) if xs[i] > xs[i - 1] else 0.0
            return ys[i - 1] + t * (ys[i] - ys[i - 1])
    return ys[-1]


def _simple(segs: Sequence[Segment], w: dict[str, float], L: float):
    """Devuelve funciones M0(x), V0(x) isostáticas y la reacción R_A."""
    loads = [(s.x0, s.x1, w[s.name]) for s in segs]
    RA = sum(q * (x1 - x0) * (L - (x0 + x1) / 2.0) for x0, x1, q in loads) / L

    def V0(x: float) -> float:
        return RA - sum(q * max(0.0, min(x, x1) - x0) for x0, x1, q in loads)

    def M0(x: float) -> float:
        m = RA * x
        for x0, x1, q in loads:
            ln = max(0.0, min(x, x1) - x0)
            if ln > 0:
                m -= q * ln * (x - (x0 + ln / 2.0))
        return m

    return M0, V0, RA


def solve(segs: Sequence[Segment], w: dict[str, float], fixed_start: bool, fixed_end: bool) -> BeamResult:
    """w: carga por nombre de tramo (kN/m). Extremos 'integral' se pasan como no empotrados."""
    L = segs[-1].x1 - segs[0].x0
    M0, V0, RA0 = _simple(segs, w, L)
    xs: list[float] = []
    for s in segs:
        h = s.length / N_SUB
        pts = [s.x0 + i * h for i in range(N_SUB + 1)]
        xs.extend(pts if not xs else pts[1:])
    # Simpson por tramo
    A0 = B0 = 0.0
    for s in segs:
        h = s.length / N_SUB
        for i in range(N_SUB + 1):
            x = s.x0 + i * h
            wt = 1 if i in (0, N_SUB) else (4 if i % 2 else 2)
            m = M0(x)
            A0 += wt * m * (1 - x / L) * h / 3.0
            B0 += wt * m * (x / L) * h / 3.0
    MA = MB = 0.0
    if fixed_start and fixed_end:
        # [L/3 L/6; L/6 L/3]·[MA MB] = −[A0 B0]
        det = (L / 3.0) ** 2 - (L / 6.0) ** 2
        MA = (-A0 * L / 3.0 + B0 * L / 6.0) / det
        MB = (-B0 * L / 3.0 + A0 * L / 6.0) / det
    elif fixed_start:
        MA = -3.0 * A0 / L
    elif fixed_end:
        MB = -3.0 * B0 / L
    dV = (MB - MA) / L
    M = tuple(M0(x) + MA * (1 - x / L) + MB * x / L for x in xs)
    V = tuple(V0(x) + dV for x in xs)
    # máximo positivo analítico: V = 0 dentro de un tramo (V lineal con pendiente −w)
    best_x, best_m = max(zip(xs, M), key=lambda t: t[1])
    for s in segs:
        q = w[s.name]
        va = V0(s.x0) + dV
        if q > 0 and va > 0:
            xr = s.x0 + va / q
            if s.x0 <= xr <= s.x1:
                mr = M0(xr) + MA * (1 - xr / L) + MB * xr / L
                if mr > best_m:
                    best_x, best_m = xr, mr
    return BeamResult(L, tuple(xs), M, V, MA, MB, max(best_m, 0.0), best_x, R_A=RA0 + dV, R_B=-V[-1])
