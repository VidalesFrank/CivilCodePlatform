"""Demandas de un tramo de nervio a partir de estaciones de ETABS (por combinación).

- M− en la zona de cada apoyo: máximo momento negativo entre la cara y el centro del tramo
  (incluye la cara interpolada; ARCO solo miraba la cara).
- M+: máximo positivo entre caras (estaciones + caras interpoladas).
- Vu a distancia d de la cara (C.11.1.3.1), interpolado.
- Redistribución opcional (C.8.4) aplicada por `redistribute()` con εt real.
Nunca inventa cargas: combos ausentes o sin estaciones ⇒ ValueError.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..types import Demand, DemandSet
from .inputs import JoistGeometry


@dataclass(frozen=True)
class Value:
    value: float
    combo: str | None


@dataclass(frozen=True)
class SpanDemands:
    neg_i: Value
    pos: Value
    neg_j: Value
    Vu_i: Value
    Vu_j: Value
    seismic: bool


def _series(ds: tuple[Demand, ...]) -> tuple[list[float], list[float], list[float]]:
    pts = sorted(ds, key=lambda d: d.station_m)
    return [p.station_m for p in pts], [p.M3 for p in pts], [p.V2 for p in pts]


def interp(xs: list[float], ys: list[float], x: float) -> float:
    if x <= xs[0]:
        return ys[0]
    if x >= xs[-1]:
        return ys[-1]
    for k in range(1, len(xs)):
        if x <= xs[k]:
            x0, x1 = xs[k - 1], xs[k]
            if x1 - x0 < 1e-12:
                return ys[k]
            return ys[k - 1] + (ys[k] - ys[k - 1]) * (x - x0) / (x1 - x0)
    return ys[-1]  # pragma: no cover


def combo_series(demands: DemandSet, combo: str) -> tuple[list[float], list[float], list[float]]:
    ds = demands.by_combo(combo)
    if not ds:
        raise ValueError(f"La combinación '{combo}' no tiene demandas en el DemandSet")
    return _series(ds)


def _max_in(xs: list[float], ms: list[float], a: float, b: float, sign: float) -> float:
    vals = [sign * interp(xs, ms, a), sign * interp(xs, ms, b)]
    vals += [sign * m for x, m in zip(xs, ms) if a - 1e-9 <= x <= b + 1e-9]
    return max(0.0, max(vals))


def span_demands(g: JoistGeometry, demands: DemandSet, combos: tuple[str, ...], d_i_m: float,
                 d_j_m: float) -> SpanDemands:
    if not demands.demands:
        raise ValueError("DemandSet vacío: el nervio no tiene demandas")
    if not combos:
        raise ValueError("Faltan las combinaciones mayoradas de diseño (factored_combos)")
    xi, xj = g.x_i, g.x_j
    mid = 0.5 * (xi + xj)
    best = {k: Value(0.0, None) for k in ("ni", "p", "nj", "vi", "vj")}
    seismic = False
    for c in combos:
        xs, ms, vs = combo_series(demands, c)
        seismic = seismic or any(d.seismic for d in demands.by_combo(c))
        if g.cantilever:
            vals = {"ni": _max_in(xs, ms, xi, xj, -1.0), "p": _max_in(xs, ms, xi, xj, 1.0), "nj": 0.0,
                    "vi": abs(interp(xs, vs, min(xi + d_i_m, xj))), "vj": 0.0}
        else:
            vals = {
                "ni": _max_in(xs, ms, xi, mid, -1.0),
                "p": _max_in(xs, ms, xi, xj, 1.0),
                "nj": _max_in(xs, ms, mid, xj, -1.0),
                "vi": abs(interp(xs, vs, min(xi + d_i_m, mid))),
                "vj": abs(interp(xs, vs, max(xj - d_j_m, mid))),
            }
        for k, v in vals.items():
            if v > best[k].value:
                best[k] = Value(v, c)
    return SpanDemands(best["ni"], best["p"], best["nj"], best["vi"], best["vj"], seismic)


def redistribute(sd: SpanDemands, f_i: float, f_j: float) -> SpanDemands:
    """C.8.4: reduce M− en (1 − f) y, por equilibrio con carga uniforme, aumenta M+ en el
    promedio de las reducciones (f_i·M_i + f_j·M_j)/2. La admisibilidad (εt ≥ 0.0075,
    f ≤ min(1000εt %, 20 %)) la verifica el diseñador con el refuerzo real."""
    if f_i == 0 and f_j == 0:
        return sd
    dpos = 0.5 * (f_i * sd.neg_i.value + f_j * sd.neg_j.value)
    return SpanDemands(
        Value(sd.neg_i.value * (1 - f_i), sd.neg_i.combo),
        Value(sd.pos.value + dpos, sd.pos.combo),
        Value(sd.neg_j.value * (1 - f_j), sd.neg_j.combo),
        sd.Vu_i, sd.Vu_j, sd.seismic,
    )
