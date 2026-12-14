"""Envolventes por vano a partir del DemandSet (sin step_type: max/min sobre todas las combinaciones).

Corrige los bugs de la metodología §3.2: no depende de filas MAX/MIN (combos simples funcionan),
las caras se interpolan en su estación real y las ventanas se miden desde la cara i.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

from ..types import Demand, DemandSet
from .inputs import BeamSpan

_TOL = 1e-9


def _interp_points(pts: list[tuple[float, float]], x: float) -> list[float]:
    """Valores de una combinación en x: todos los de la estación si coincide; si no, interpolación
    lineal (constante fuera del rango reportado)."""
    exact = [v for s, v in pts if abs(s - x) < 1e-6]
    if exact:
        return exact
    lo = None
    hi = None
    for s, v in pts:
        if s < x:
            lo = (s, v)
        elif s > x and hi is None:
            hi = (s, v)
    if lo is None and hi is None:
        return []
    if lo is None:
        return [hi[1]]  # type: ignore[index]
    if hi is None:
        return [lo[1]]
    t = (x - lo[0]) / (hi[0] - lo[0])
    return [lo[1] + t * (hi[1] - lo[1])]


def interp(xs: tuple[float, ...], ys: tuple[float, ...], x: float) -> float:
    if x <= xs[0]:
        return ys[0]
    if x >= xs[-1]:
        return ys[-1]
    for k in range(1, len(xs)):
        if x <= xs[k]:
            x0, x1 = xs[k - 1], xs[k]
            if x1 - x0 < _TOL:
                return max(ys[k - 1], ys[k])
            return ys[k - 1] + (x - x0) / (x1 - x0) * (ys[k] - ys[k - 1])
    return ys[-1]


@dataclass(frozen=True)
class SpanEnvelope:
    """Envolvente en coordenada local x (m) desde la cara i (0 … Ln)."""

    Ln_m: float
    x: tuple[float, ...]
    m_pos: tuple[float, ...]  # ≥ 0, tracción inferior
    m_neg: tuple[float, ...]  # ≥ 0 (magnitud), tracción superior
    v: tuple[float, ...]  # |V2| máximo
    m_pos_combo: tuple[str, ...]
    m_neg_combo: tuple[str, ...]
    v_combo: tuple[str, ...]
    p_comp_max_kN: float  # máxima compresión (P > 0)
    p_tens_max_kN: float  # máxima tracción (magnitud)
    t_max_kNm: float

    def at(self, values: tuple[float, ...], x: float) -> float:
        return interp(self.x, values, x)

    def max_in(self, values: tuple[float, ...], x0: float, x1: float) -> tuple[float, float]:
        """(máximo, x del máximo) en [x0, x1] incluyendo extremos interpolados."""
        x0 = max(0.0, min(x0, self.Ln_m))
        x1 = max(0.0, min(x1, self.Ln_m))
        if x1 < x0:
            x0, x1 = x1, x0
        cands = [(self.at(values, x0), x0), (self.at(values, x1), x1)]
        cands += [(v, xx) for xx, v in zip(self.x, values) if x0 - _TOL <= xx <= x1 + _TOL]
        return max(cands, key=lambda t: t[0])

    def combo_at(self, combos: tuple[str, ...], x: float) -> str:
        k = min(range(len(self.x)), key=lambda i: abs(self.x[i] - x))
        return combos[k]

    def last_above_from_left(self, values: tuple[float, ...], limit: float, x_end: float) -> float:
        """Mayor x en [0, x_end] con valor > limit (interpolando el cruce); 0 si ninguno."""
        return _last_above(self.x, values, limit, x_end)

    def last_above_from_right(self, values: tuple[float, ...], limit: float, x_end: float) -> float:
        """Mayor distancia desde la cara j (en [0, Ln − x_end]) con valor > limit; 0 si ninguno."""
        xr = tuple(self.Ln_m - xx for xx in reversed(self.x))
        vr = tuple(reversed(values))
        return _last_above(xr, vr, limit, self.Ln_m - x_end)


def _last_above(xs: tuple[float, ...], vs: tuple[float, ...], limit: float, x_end: float) -> float:
    """Mayor x en [0, x_end] donde el valor (lineal por tramos) supera limit; 0 si ninguno."""
    best = 0.0
    for k in range(len(xs)):
        x0 = xs[k]
        if x0 > x_end + _TOL:
            break
        v0 = vs[k]
        if v0 > limit + 1e-12:
            best = max(best, x0)
        if k + 1 < len(xs):
            x1 = min(xs[k + 1], x_end)
            if x1 <= x0:
                continue
            v1 = interp(xs, vs, x1)
            if v1 > limit + 1e-12:
                best = max(best, x1)
            elif v0 > limit + 1e-12:
                best = max(best, x0 + (v0 - limit) / (v0 - v1) * (x1 - x0))
    return best


def build_envelope(demands: DemandSet, span: BeamSpan, *, sagging_positive: bool = True) -> SpanEnvelope:
    sgn = 1.0 if sagging_positive else -1.0
    fi, fj = span.face_i_m, span.face_j_m
    by_combo: dict[str, list[Demand]] = defaultdict(list)
    for d in demands.demands:
        by_combo[d.combo].append(d)
    for lst in by_combo.values():
        lst.sort(key=lambda d: d.station_m)

    grid = {fi, fj}
    for d in demands.demands:
        if fi < d.station_m < fj:
            grid.add(d.station_m)
    xs = sorted(grid)

    m_pos, m_neg, v = [], [], []
    m_pos_c, m_neg_c, v_c = [], [], []
    for s in xs:
        bp, bn, bv = (0.0, "—"), (0.0, "—"), (0.0, "—")
        for combo, lst in by_combo.items():
            mm = _interp_points([(d.station_m, sgn * d.M3) for d in lst], s)
            vv = _interp_points([(d.station_m, abs(d.V2)) for d in lst], s)
            for m in mm:
                if m > bp[0]:
                    bp = (m, combo)
                if -m > bn[0]:
                    bn = (-m, combo)
            for q in vv:
                if q > bv[0]:
                    bv = (q, combo)
        m_pos.append(bp[0]); m_pos_c.append(bp[1])
        m_neg.append(bn[0]); m_neg_c.append(bn[1])
        v.append(bv[0]); v_c.append(bv[1])

    in_span = [d for d in demands.demands if fi - 1e-6 <= d.station_m <= fj + 1e-6] or list(demands.demands)
    p_comp = max((d.P for d in in_span), default=0.0)
    p_tens = max((-d.P for d in in_span), default=0.0)
    t_max = max((abs(d.T) for d in in_span), default=0.0)
    return SpanEnvelope(
        Ln_m=fj - fi,
        x=tuple(s - fi for s in xs),
        m_pos=tuple(m_pos), m_neg=tuple(m_neg), v=tuple(v),
        m_pos_combo=tuple(m_pos_c), m_neg_combo=tuple(m_neg_c), v_combo=tuple(v_c),
        p_comp_max_kN=max(p_comp, 0.0), p_tens_max_kN=max(p_tens, 0.0), t_max_kNm=t_max,
    )


def combo_abs_shear(demands: DemandSet, combo: str, span: BeamSpan, x_local_m: float) -> float:
    """|V2| de una combinación en x (desde la cara i). Error si la combinación no existe."""
    pts = [(d.station_m, abs(d.V2)) for d in sorted(demands.by_combo(combo), key=lambda d: d.station_m)]
    if not pts:
        raise ValueError(f"La combinación gravitacional '{combo}' no está en el DemandSet")
    vals = _interp_points(pts, span.face_i_m + x_local_m)
    return max(vals) if vals else 0.0
