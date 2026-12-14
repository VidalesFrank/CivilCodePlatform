"""Viga continua vertical Euler-Bernoulli (2 GDL por nodo: v, θ) con carga lineal por elemento.

Los nodos se colocan en los apoyos y en todos los quiebres de la carga (superficie del terreno,
nivel freático), de modo que la carga es exactamente lineal en cada elemento: desplazamientos
nodales y diagramas M, V son exactos (sin la aproximación trapezoidal por tramo de ARCO).

Convención: y hacia arriba; v y la carga w positivas hacia el lado libre (empuje del terreno).
M > 0 ⇒ tracción en la cara LIBRE (interior); M < 0 ⇒ tracción en la cara CONTRA EL TERRENO.
(Verificado: apoyado-apoyado M(L/2) = +wL²/8; empotrado M(0) = −wL²/12; voladizo M(base) = −wL²/2.)
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from .inputs import BasementWallGeometry, SupportKind

EPS = 1e-9


@dataclass(frozen=True)
class Station:
    y: float
    span: int
    M: float  # kN·m/m
    V: float  # kN/m


@dataclass(frozen=True)
class BeamResult:
    stations: tuple[Station, ...]
    reactions: tuple[tuple[float, float], ...]  # por apoyo: (fuerza del apoyo sobre el muro, momento)


def _mesh(geo: BasementWallGeometry, breaks: tuple[float, ...], n_sub: int) -> tuple[list[float], list[int]]:
    keys = sorted({s.elevation_m for s in geo.supports} | {b for b in breaks if geo.base < b < geo.top})
    ys: list[float] = []
    for a, b in zip(keys, keys[1:]):
        for k in range(n_sub):
            ys.append(a + (b - a) * k / n_sub)
    ys.append(keys[-1])
    sup_y = [s.elevation_m for s in geo.supports]
    span_of: list[int] = []
    for a, b in zip(ys, ys[1:]):
        mid = (a + b) / 2
        span_of.append(next(i for i in range(len(sup_y) - 1) if sup_y[i] <= mid <= sup_y[i + 1]))
    return ys, span_of


def solve(geo: BasementWallGeometry, w: Callable[[float], float], Ec_MPa: float, breaks: tuple[float, ...] = (),
          n_sub: int = 8, samples: int = 10) -> BeamResult:
    ys, span_of = _mesh(geo, breaks, n_sub)
    n = len(ys)
    K = np.zeros((2 * n, 2 * n))
    F = np.zeros(2 * n)
    elems = []
    for e in range(n - 1):
        L = ys[e + 1] - ys[e]
        t = geo.thicknesses_m[span_of[e]]
        EI = Ec_MPa * 1e3 * t**3 / 12.0  # kN·m²/m
        k = EI / L**3 * np.array([[12, 6 * L, -12, 6 * L], [6 * L, 4 * L**2, -6 * L, 2 * L**2],
                                  [-12, -6 * L, 12, -6 * L], [6 * L, 2 * L**2, -6 * L, 4 * L**2]])
        w1, w2 = w(ys[e] + EPS), w(ys[e + 1] - EPS)
        fe = np.array([L * (7 * w1 + 3 * w2) / 20, L**2 * (3 * w1 + 2 * w2) / 60,
                       L * (3 * w1 + 7 * w2) / 20, -(L**2) * (2 * w1 + 3 * w2) / 60])
        idx = [2 * e, 2 * e + 1, 2 * e + 2, 2 * e + 3]
        K[np.ix_(idx, idx)] += k
        F[idx] += fe
        elems.append((idx, k, fe, L, w1, w2, ys[e], span_of[e]))
    fixed: list[int] = []
    node_of_support = [ys.index(s.elevation_m) for s in geo.supports]
    for s, nd in zip(geo.supports, node_of_support):
        if s.kind in (SupportKind.PINNED, SupportKind.FIXED):
            fixed.append(2 * nd)
        if s.kind == SupportKind.FIXED:
            fixed.append(2 * nd + 1)
    free = [i for i in range(2 * n) if i not in fixed]
    Kff = K[np.ix_(free, free)]
    if np.linalg.matrix_rank(Kff) < len(free):
        raise ValueError("Sistema de apoyos inestable: se requiere al menos un empotramiento o dos apoyos")
    u = np.zeros(2 * n)
    u[free] = np.linalg.solve(Kff, F[free])
    R = K @ u - F
    stations: list[Station] = []
    for idx, k, fe, L, w1, w2, y0, sp in elems:
        f = k @ u[idx] - fe
        f1, m1 = f[0], f[1]
        for j in range(samples + 1):
            x = L * j / samples
            M = m1 - f1 * x - (w1 * x**2 / 2 + (w2 - w1) * x**3 / (6 * L))
            V = -f1 - (w1 * x + (w2 - w1) * x**2 / (2 * L))
            stations.append(Station(y0 + x, sp, float(M), float(V)))
    reactions = tuple((float(R[2 * nd]), float(R[2 * nd + 1])) for nd in node_of_support)
    return BeamResult(tuple(stations), reactions)
