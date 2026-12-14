"""Demandas de la viga de fundación: fuerza de amarre, viga de enlace (strap), asentamiento
diferencial y fuerzas internas de análisis. Nada se inventa: cada fuente es una entrada explícita.

Viga de enlace (zapata medianera en x = 0, zapata interior concéntrica en x = L):
    a = −c1/2 (lindero), e = B1/2 − c1/2, q1 = R1/B1 sobre [a, a + B1]
    ΣM respecto a la columna interior:  R1 = (P1·L + M1)/(L − e)
    ΔP = R1 − P1 = (P1·e + M1)/(L − e)   (alivio de la zapata interior)
    M(x) = q1·s·(x − a − s/2) − P1·x − M1 ,  s = clip(x − a, 0, B1)   (positivo = tracción abajo)
    V(x) = q1·s − P1                         ⇒ entre zapatas V = ΔP y M(L) = 0.
Asentamiento diferencial Δ (empotrada-empotrada): M = ±6·Ec·Ie·Δ/L²·(1 − 2x/L), V = 12·Ec·Ie·Δ/L³.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..types import Demand, DemandSet
from .inputs import DifferentialSettlement, GradeBeamInput, StrapAction, StrapLoad, StrapReaction


@dataclass(frozen=True)
class StationForce:
    combo: str
    x_m: float
    P_kN: float  # > 0 compresión
    M_kNm: float  # > 0 tracción abajo
    V_kN: float
    seismic: bool
    source: str


# --------------------------------------------------------------------------- viga de enlace


def strap_reaction(strap: StrapAction, load: StrapLoad, L: float) -> tuple[float, float]:
    """(R1, ΔP) por equilibrio de la viga de enlace."""
    e = strap.e_m
    if e >= L:
        raise ValueError("La excentricidad de la zapata medianera debe ser menor que la luz")
    R1 = (load.P_kN * L + load.M_kNm) / (L - e)
    return R1, R1 - load.P_kN


def strap_MV(strap: StrapAction, load: StrapLoad, L: float, x: float) -> tuple[float, float]:
    R1, _ = strap_reaction(strap, load, L)
    a = -strap.col_width_m / 2.0
    B1 = strap.footing_length_m
    q1 = R1 / B1
    s = min(max(x - a, 0.0), B1)
    M = q1 * s * (x - a - s / 2.0) - load.P_kN * x - load.M_kNm
    V = q1 * s - load.P_kN
    return M, V


def strap_summary(strap: StrapAction, load: StrapLoad, L: float) -> StrapReaction:
    R1, dP = strap_reaction(strap, load, L)
    a = -strap.col_width_m / 2.0
    q1 = R1 / strap.footing_length_m
    # V = 0 dentro de la zapata: q1·(x − a) = P1 ⇒ x* = a + P1/q1 (si cae dentro de [0, a + B1])
    cand = [0.0, a + strap.footing_length_m]
    if q1 > 0:
        xs = a + load.P_kN / q1
        if 0.0 <= xs <= a + strap.footing_length_m:
            cand.append(xs)
    best = min(cand, key=lambda x: strap_MV(strap, load, L, x)[0])
    return StrapReaction(load.combo, R1, dP, strap_MV(strap, load, L, best)[0], best)


# --------------------------------------------------------------------------- asentamiento


def settlement_MV(st: DifferentialSettlement, inp: GradeBeamInput, x: float) -> tuple[float, float, float]:
    """(M0 extremo, M(x), V) sin mayorar, para un Δ positivo (signo ± lo aplica quien llama)."""
    g = inp.geometry
    Ec_kPa = inp.materials.Ec_MPa * 1e3
    Ie = st.I_factor * g.b_m * g.h_m**3 / 12.0
    L = g.span_m
    M0 = 6.0 * Ec_kPa * Ie * st.delta_m / L**2
    V = 12.0 * Ec_kPa * Ie * st.delta_m / L**3
    return M0, M0 * (1.0 - 2.0 * x / L), V


# --------------------------------------------------------------------------- análisis


def _interp(ds: list[Demand], x: float) -> tuple[float, float, float] | None:
    """(P, M3, V2) interpolados linealmente; None fuera del rango de estaciones o si hay una sola
    estación distinta de x (una sola estación se evalúa solo en esa estación)."""
    pts = sorted(ds, key=lambda d: d.station_m)
    if len(pts) == 1:
        d = pts[0]
        return (d.P, d.M3, d.V2) if abs(d.station_m - x) < 1e-9 else None
    if x < pts[0].station_m - 1e-9 or x > pts[-1].station_m + 1e-9:
        return None
    for p, q in zip(pts, pts[1:], strict=False):
        if p.station_m - 1e-9 <= x <= q.station_m + 1e-9:
            dx = q.station_m - p.station_m
            r = 0.0 if dx < 1e-12 else (x - p.station_m) / dx
            return (p.P + r * (q.P - p.P), p.M3 + r * (q.M3 - p.M3), p.V2 + r * (q.V2 - p.V2))
    return None  # pragma: no cover


def faces(inp: GradeBeamInput) -> tuple[float, float]:
    """Caras de las columnas (x_i, x_j). Con strap la cara i está en c1/2; si no, luz libre centrada."""
    g = inp.geometry
    if inp.strap is not None:
        x0 = inp.strap.col_width_m / 2.0
        return x0, min(x0 + g.clear_span_m, g.span_m)
    x0 = (g.span_m - g.clear_span_m) / 2.0
    return x0, x0 + g.clear_span_m


def stations(inp: GradeBeamInput, demands: DemandSet, n: int = 24) -> list[float]:
    x0, x1 = faces(inp)
    xs = {round(x0 + (x1 - x0) * i / n, 6) for i in range(n + 1)}
    for d in demands.demands:
        if x0 - 1e-9 <= d.station_m <= x1 + 1e-9:
            xs.add(round(d.station_m, 6))
    if inp.strap is not None:
        a = -inp.strap.col_width_m / 2.0
        edge = a + inp.strap.footing_length_m
        if x0 <= edge <= x1:
            xs.add(round(edge, 6))
        for ld in inp.strap.loads:
            s = strap_summary(inp.strap, ld, inp.geometry.span_m)
            if x0 <= s.x_Mmax_m <= x1:
                xs.add(round(s.x_Mmax_m, 6))
    return sorted(xs)


def combo_table(inp: GradeBeamInput, demands: DemandSet) -> dict[str, bool]:
    """Combinaciones mayoradas → sísmica sí/no. Exige coherencia entre DemandSet y strap."""
    combos: dict[str, bool] = {}
    for d in demands.demands:
        combos[d.combo] = combos.get(d.combo, False) or d.seismic
    if inp.strap is not None:
        strap_c = {ld.combo: ld.seismic for ld in inp.strap.loads}
        if demands.demands:
            missing = set(combos) ^ set(strap_c)
            if missing:
                raise ValueError(
                    "Las combinaciones del DemandSet y de las cargas de la viga de enlace deben coincidir; "
                    f"diferencias: {sorted(missing)}"
                )
            for c, s in strap_c.items():
                if s != combos[c]:
                    raise ValueError(f"Combinación {c}: marca sísmica distinta en DemandSet y en strap")
        combos = {**strap_c, **combos}
    return combos


def station_forces(inp: GradeBeamInput, demands: DemandSet) -> list[StationForce]:
    """Fuerzas mayoradas por combinación y estación. Las combinaciones sísmicas se evalúan con
    ±T (fuerza de amarre simultánea, G10); las gravitacionales con ±asentamiento (G-asent.)."""
    combos = combo_table(inp, demands)
    xs = stations(inp, demands)
    L = inp.geometry.span_m
    T = inp.tie.T_kN if inp.tie else 0.0
    strap_loads = {ld.combo: ld for ld in inp.strap.loads} if inp.strap else {}
    out: list[StationForce] = []
    for combo, seismic in combos.items():
        ds = [d for d in demands.demands if d.combo == combo]
        for x in xs:
            P = M = V = 0.0
            src: list[str] = []
            if ds:
                r = _interp(ds, x)
                if r is not None:
                    P, M, V = r
                    src.append("análisis")
            if combo in strap_loads:
                m, v = strap_MV(inp.strap, strap_loads[combo], L, x)  # type: ignore[arg-type]
                M += m
                V += v
                src.append("strap")
            if not src:
                continue
            variants: list[tuple[float, float, float, str]] = [(P, M, V, "+".join(src))]
            if seismic and T > 0:
                variants = [(P + T, M, V, "+".join(src) + "+T(comp)"), (P - T, M, V, "+".join(src) + "+T(trac)")]
            elif not seismic and inp.settlement is not None:
                _, ms, vs = settlement_MV(inp.settlement, inp, x)
                f = inp.settlement.load_factor
                variants = [(P, M + s * f * ms, V + s * f * vs, "+".join(src) + f"{'+' if s > 0 else '−'}Δ")
                            for s in (1.0, -1.0)]
            out.extend(StationForce(combo, x, p, m, v, seismic, s) for p, m, v, s in variants)
    if inp.settlement is not None and not any(not s for s in combos.values()):
        # Asentamiento sin combinaciones gravitacionales: se evalúa solo (1.2·Δ), sin inventar cargas.
        for x in xs:
            _, ms, vs = settlement_MV(inp.settlement, inp, x)
            f = inp.settlement.load_factor
            for s in (1.0, -1.0):
                out.append(StationForce(f"{f}Δ", x, 0.0, s * f * ms, s * f * vs, False, "Δ"))
    return out
