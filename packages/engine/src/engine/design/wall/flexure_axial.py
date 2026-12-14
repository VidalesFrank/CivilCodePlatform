"""Flexo-compresión de muros con el núcleo compartido `common.interaction` — NSR-10 C.10.2,
C.10.3.6, C.9.3.2.2, C.21.9.5.

- Sección poligonal (rectangular o con aletas T/L/C; ancho efectivo de aleta C.21.9.5.2).
- Barras reales: refuerzo de borde en sus extremos (corrige A11 de ARCO, que repartía todo
  uniformemente) y malla del alma/aletas a su separación.
- C/D radial por combinación y estación; el extremo comprimido sale del signo de M3.
- Eje neutro nominal dado Pu (para C.21.9.6.2) y Mn nominal a Pu (para φ de C.9.3.4).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from ..common.interaction import (
    PMCurve,
    PMResult,
    RebarPoint,
    Section,
    _state,
    check_biaxial,
    check_radial,
    pm_curve,
)
from ..common.materials import Materials
from ..common.rebar import bar
from ..types import Demand
from .inputs import ENDS, End, Flange, StoryReinforcement, WallSection

ANGLE = {"pos": 90.0, "neg": 270.0}  # vector n hacia el extremo comprimido


# --------------------------------------------------------------------------- geometría


def effective_flange(f: Flange, tw_mm: float, hw_m: float) -> tuple[float, float]:
    """(x_min, x_max) efectivos de la aleta: vuelo ≤ min(mitad al alma vecina, 0.25·hw) (C.21.9.5.2)."""
    a = f.offset_mm - f.width_mm / 2.0
    b = f.offset_mm + f.width_mm / 2.0
    if a > -tw_mm / 2.0 + 1e-6 or b < tw_mm / 2.0 - 1e-6:
        raise ValueError("La aleta debe contener el espesor del alma")
    cap = 0.25 * hw_m * 1000.0
    if f.max_overhang_mm is not None:
        cap = min(cap, f.max_overhang_mm)
    a = max(a, -tw_mm / 2.0 - cap)
    b = min(b, tw_mm / 2.0 + cap)
    return a, b


def outline(s: WallSection, hw_m: float) -> tuple[tuple[float, float], ...]:
    """Polígono antihorario del muro (mm). Alma en x ∈ [−tw/2, tw/2], y ∈ [−lw/2, lw/2]."""
    t, L = s.tw_mm / 2.0, s.lw_mm / 2.0
    fn, fp = s.flange_neg, s.flange_pos
    an, bn = effective_flange(fn, s.tw_mm, hw_m) if fn else (-t, t)
    ap, bp = effective_flange(fp, s.tw_mm, hw_m) if fp else (-t, t)
    tn = fn.thickness_mm if fn else 0.0
    tp = fp.thickness_mm if fp else 0.0
    if tn + tp >= s.lw_mm:
        raise ValueError("Las aletas ocupan toda la longitud del muro")
    pts = [
        (an, -L), (bn, -L), (bn, -L + tn), (t, -L + tn), (t, L - tp), (bp, L - tp),
        (bp, L), (ap, L), (ap, L - tp), (-t, L - tp), (-t, -L + tn), (an, -L + tn),
    ]
    out: list[tuple[float, float]] = []
    for p in pts:
        if not out or math.dist(out[-1], p) > 1e-6:
            out.append(p)
    if math.dist(out[0], out[-1]) <= 1e-6:
        out.pop()
    return tuple(out)


# --------------------------------------------------------------------------- barras


def _spread(a: float, b: float, s: float, include_a: bool, include_b: bool) -> list[float]:
    """Posiciones entre a y b con separación ≤ s; extremos opcionales."""
    if b - a <= 1e-6:
        return [a] if include_a or include_b else []
    n = max(1, math.ceil((b - a) / s - 1e-9))
    pts = [a + i * (b - a) / n for i in range(n + 1)]
    if not include_a:
        pts = pts[1:]
    if not include_b:
        pts = pts[:-1]
    return pts


def bar_layout(s: WallSection, r: StoryReinforcement, hw_m: float, cover_mm: float) -> tuple[RebarPoint, ...]:
    """Barras longitudinales de la sección (mm, mm²)."""
    web = r.web
    bv, bh = bar(web.vertical_bar), bar(web.horizontal_bar)
    t, L = s.tw_mm / 2.0, s.lw_mm / 2.0
    off_v = cover_mm + bh.db_mm + bv.db_mm / 2.0  # horizontal por fuera del vertical
    xs_web = (-(t - off_v), t - off_v) if web.curtains == 2 else (0.0,)
    pts: list[RebarPoint] = []

    # límites de la zona de malla del alma
    lim: dict[End, float] = {}
    free: dict[End, bool] = {}
    for e in ENDS:
        sign = -1.0 if e == "neg" else 1.0
        be = r.end(e)
        f = s.flange(e)
        inner = 0.0  # sin borde: la malla del alma llega hasta el extremo (atraviesa la aleta)
        if be:
            inner = be.length_mm
            bb = bar(be.bar)
            dbt = bar(be.hoop_bar).db_mm if be.hoop_bar else bh.db_mm
            off = cover_mm + dbt + bb.db_mm / 2.0
            pairs = be.n_bars // 2
            x = t - off
            y0 = off
            y1 = max(y0, be.length_mm - off)
            ys = [y0] if pairs == 1 else [y0 + k * (y1 - y0) / (pairs - 1) for k in range(pairs)]
            for yy in ys:
                for xx in (-x, x):
                    pts.append(RebarPoint(xx, sign * (L - yy), bb.area_mm2))
        free[e] = inner == 0.0
        lim[e] = sign * (L - (inner if inner else off_v))
        # malla de la aleta (paralela a x), sin la parte del alma
        if f:
            a, b = effective_flange(f, s.tw_mm, hw_m)
            ys_f = (
                (sign * (L - off_v), sign * (L - f.thickness_mm + off_v))
                if web.curtains == 2 else (sign * (L - f.thickness_mm / 2.0),)
            )
            # vuelos: barra en la punta libre, ninguna sobre la cara del alma (allí están las del alma/EB)
            for side_a, side_b, inc_a, inc_b in ((a + off_v, -t, True, False), (t, b - off_v, False, True)):
                if side_b - side_a < 1.0:
                    continue
                xs = _spread(side_a, side_b, web.vertical_spacing_mm, include_a=inc_a, include_b=inc_b)
                for xx in xs:
                    for yy in ys_f:
                        pts.append(RebarPoint(xx, yy, bv.area_mm2))

    ys_web = _spread(lim["neg"], lim["pos"], web.vertical_spacing_mm, free["neg"], free["pos"])
    for yy in ys_web:
        for xx in xs_web:
            pts.append(RebarPoint(xx, yy, bv.area_mm2))
    return tuple(pts)


def build_section(s: WallSection, r: StoryReinforcement, hw_m: float, cover_mm: float) -> Section:
    return Section(outline(s, hw_m), bar_layout(s, r, hw_m, cover_mm))


# --------------------------------------------------------------------------- análisis


@dataclass(frozen=True)
class PMDemandResult:
    demand: Demand
    end: End  # extremo comprimido por M3
    result: PMResult


def curves(sec: Section, mat: Materials) -> dict[End, PMCurve]:
    return {e: pm_curve(sec, mat, ANGLE[e], n=80) for e in ENDS}


def compressed_end(d: Demand) -> End:
    return "pos" if d.M3 >= 0 else "neg"


def check_pm(sec: Section, mat: Materials, cv: dict[End, PMCurve], d: Demand, biaxial: bool) -> PMDemandResult:
    e = compressed_end(d)
    if biaxial and abs(d.M2) > 1e-9:
        res = check_biaxial(sec, mat, d.P, d.M3, d.M2, n_angles=36)
    else:
        res = check_radial(cv[e], d.P, abs(d.M3))
    return PMDemandResult(d, e, res)


def nominal_moment_at(curve: PMCurve, Pu_kN: float) -> float:
    """Mn nominal (sin φ) del diagrama a Pn = Pu (C.9.3.4: cortante asociado a Mn). 0 fuera de rango."""
    pts = curve.points
    best = 0.0
    for p, q in zip(pts, pts[1:], strict=False):
        lo, hi = sorted((p.Pn_kN, q.Pn_kN))
        if lo - 1e-9 <= Pu_kN <= hi + 1e-9:
            dp = q.Pn_kN - p.Pn_kN
            r = 0.0 if abs(dp) < 1e-12 else (Pu_kN - p.Pn_kN) / dp
            m = abs(p.Mx_kNm + r * (q.Mx_kNm - p.Mx_kNm))
            best = max(best, m)
    return best


def neutral_axis_for_P(sec: Section, mat: Materials, end: End, Pu_kN: float) -> float:
    """Profundidad c (mm) del eje neutro con Pn(c) = Pu, extremo `end` comprimido (C.21.9.6.2).

    Bisección sobre la compatibilidad de deformaciones nominal (εcu = 0.003, Whitney).
    Devuelve inf si Pu supera la capacidad con la sección totalmente comprimida y 0 si Pu
    está por debajo de la tracción pura.
    """
    th = math.radians(ANGLE[end])
    nx, ny = math.cos(th), math.sin(th)
    proj = [nx * x + ny * y for x, y in sec.outer]
    h = max(proj) - min(proj)
    lo, hi = 1e-3 * h, 20.0 * h
    if _state(sec, mat, nx, ny, hi).Pn_kN < Pu_kN:
        return math.inf
    if _state(sec, mat, nx, ny, lo).Pn_kN > Pu_kN:
        return 0.0
    for _ in range(100):
        mid = 0.5 * (lo + hi)
        if _state(sec, mat, nx, ny, mid).Pn_kN < Pu_kN:
            lo = mid
        else:
            hi = mid
        if hi - lo < 1e-3:
            break
    return 0.5 * (lo + hi)
