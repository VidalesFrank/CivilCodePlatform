"""Reparto de cargas a los pilotes por dado rígido (tensor de inercia completo del grupo).

Con u_i = x_i − x̄, v_i = y_i − ȳ (centroide de los pilotes, todos de igual rigidez axial):
    P_i = P_tot/n + a·u_i + b·v_i
    [Suu Suv; Suv Svv]·[a; b] = [Su; Sv]
    Su = Σ P_i·u_i = My + Vx·h + P·(xc − x̄) + W·(xA − x̄)
    Sv = Σ P_i·v_i = −Mx + Vy·h + P·(yc − ȳ) + W·(yA − ȳ)
(Mx, My acciones de la columna, mano derecha — ver inputs.py; Vx, Vy en la cara superior
trasladados a la cabeza de los pilotes con brazo h; excentricidad columna–grupo y peso del
dado + relleno W en el centroide de la planta: ARCO ignoraba los tres.)

Pilotes alineados (det ≈ 0): el momento perpendicular a la línea no lo resiste el grupo; se
reporta como `unresisted_kNm` (lo deben tomar vigas de amarre). Un solo pilote: ídem en ambos ejes.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from ..types import Demand
from .geometry import area_centroid
from .inputs import PileCapInput


@dataclass(frozen=True)
class GroupProps:
    xbar: float
    ybar: float
    Suu: float
    Svv: float
    Suv: float
    n: int

    @property
    def det(self) -> float:
        return self.Suu * self.Svv - self.Suv**2


def group_props(inp: PileCapInput) -> GroupProps:
    xs = [p.x_m for p in inp.piles]
    ys = [p.y_m for p in inp.piles]
    n = len(xs)
    xb, yb = sum(xs) / n, sum(ys) / n
    u = [x - xb for x in xs]
    v = [y - yb for y in ys]
    return GroupProps(xb, yb, sum(a * a for a in u), sum(b * b for b in v), sum(a * b for a, b in zip(u, v, strict=True)), n)


def weight_kN(inp: PileCapInput) -> float:
    g = inp.geometry
    A, _, _ = area_centroid(g.polygon_m)
    W = inp.gamma_c_kN_m3 * A * g.thickness_m
    if inp.Df_m is not None:
        W += inp.gamma_soil_kN_m3 * A * max(0.0, inp.Df_m - g.thickness_m)
    return W


@dataclass(frozen=True)
class Reactions:
    combo: str
    seismic: bool
    R: tuple[float, ...]  # kN, + compresión
    unresisted_kNm: float
    Vx: float
    Vy: float


def distribute(inp: PileCapInput, d: Demand, weight_factor: float) -> Reactions:
    g = inp.geometry
    gp = group_props(inp)
    h = g.thickness_m
    W = weight_kN(inp) * weight_factor if inp.include_weight else 0.0
    _, xA, yA = area_centroid(g.polygon_m)
    P = d.P
    Mx, My, Vx, Vy = d.M2, d.M3, d.V2, d.V3
    Su = My + Vx * h + P * (g.col_x_m - gp.xbar) + W * (xA - gp.xbar)
    Sv = -Mx + Vy * h + P * (g.col_y_m - gp.ybar) + W * (yA - gp.ybar)
    Ptot = P + W
    n = gp.n
    u = [p.x_m - gp.xbar for p in inp.piles]
    v = [p.y_m - gp.ybar for p in inp.piles]
    tr = gp.Suu + gp.Svv
    unres = 0.0
    if tr < 1e-12:
        a = b = 0.0
        unres = math.hypot(Su, Sv)
    elif abs(gp.det) < 1e-6 * tr * tr:
        # pilotes alineados: eje principal de la línea
        ang = 0.5 * math.atan2(2 * gp.Suv, gp.Suu - gp.Svv)
        ex, ey = math.cos(ang), math.sin(ang)
        s_ss = sum((ui * ex + vi * ey) ** 2 for ui, vi in zip(u, v, strict=True))
        Ms = Su * ex + Sv * ey
        k = Ms / s_ss
        a, b = k * ex, k * ey
        unres = abs(-Su * ey + Sv * ex)
    else:
        a = (gp.Svv * Su - gp.Suv * Sv) / gp.det
        b = (gp.Suu * Sv - gp.Suv * Su) / gp.det
    R = tuple(Ptot / n + a * ui + b * vi for ui, vi in zip(u, v, strict=True))
    return Reactions(d.combo, d.seismic, R, unres, Vx, Vy)
