"""Flexo-compresión biaxial de columnas — NSR-10 C.10.2, C.10.3.6, C.9.3.2.2.

Todo el cálculo P-M sale del núcleo `engine.design.common.interaction` (contorno de carga,
compatibilidad de deformaciones en cualquier ángulo, φ variable, meseta 0.80/0.85·P₀, A1
corregido). Este archivo solo:

- arma la `Section` del tramo a partir de la geometría y el armado (ejes de inputs.py);
- cachea las 72 curvas P-M de la sección (`BiaxialEvaluator`) para evaluar muchas
  combinaciones sin recalcularlas: reproduce EXACTAMENTE `check_biaxial` (mismos ángulos,
  misma discretización), lo que se verifica en los tests;
- construye las verificaciones `col.pm.*`.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

from ..common.checks import cd_check
from ..common.interaction import (
    PMCurve,
    PMResult,
    RebarPoint,
    Section,
    _ray_scale,  # ver propuesta P1 del informe: hacerla pública o aceptar curvas precalculadas
    circle,
    circular_bars,
    pm_curve,
    rect_perimeter_bars,
    rectangle,
)
from ..common.materials import Materials
from ..common.rebar import Bar
from ..types import Check
from .inputs import ColumnGeometry, LongitudinalBars, Shape, TransverseType

CIRCLE_VERTICES = 96  # polígono inscrito: error de área 0.07 %


@dataclass(frozen=True)
class DesignPoint:
    """Punto de demanda para P-M: P (kN, + compresión), Mx = M3, My = M2 (kN·m)."""

    combo: str
    station: str
    P: float
    Mx: float
    My: float
    seismic: bool = False


def cover_to_center_mm(clear_cover_mm: float, tie: Bar, long_db_mm: float) -> float:
    """Recubrimiento libre al estribo + estribo + db/2 (no el 0.05 m fijo de ARCO, E6)."""
    return clear_cover_mm + tie.db_mm + long_db_mm / 2.0


def bar_points(geom: ColumnGeometry, lb: LongitudinalBars, cover_c_mm: float) -> tuple[RebarPoint, ...]:
    if geom.shape == Shape.CIRC:
        return circular_bars(geom.D_mm, cover_c_mm, lb.n_circ, lb.main.area_mm2)
    return rect_perimeter_bars(
        geom.dim_x, geom.dim_y, cover_c_mm, lb.n_x, lb.n_y, lb.main.area_mm2,
        corner_area_mm2=lb.corner.area_mm2,
    )


def build_section(
    geom: ColumnGeometry, lb: LongitudinalBars, tie: Bar, clear_cover_mm: float,
    transverse_type: TransverseType,
) -> Section:
    cc = cover_to_center_mm(clear_cover_mm, tie, lb.db_max_mm)
    outer = rectangle(geom.dim_x, geom.dim_y) if geom.shape == Shape.RECT else circle(geom.D_mm, CIRCLE_VERTICES)
    return Section(outer, bar_points(geom, lb, cc), spiral=transverse_type == TransverseType.SPIRAL)


class BiaxialEvaluator:
    """`check_biaxial` con las curvas P-M precalculadas una sola vez por sección."""

    def __init__(self, sec: Section, mat: Materials, n_angles: int = 72, n: int = 60) -> None:
        self.sec = sec
        self.mat = mat
        self.n_angles = n_angles
        self.curves: tuple[PMCurve, ...] = tuple(
            pm_curve(sec, mat, 360.0 * i / n_angles, n=n) for i in range(n_angles)
        )
        c0 = self.curves[0]
        self.P0 = c0.P0_kN
        self.phiPn_max = c0.phiPn_max_kN
        self.phiPnt = c0.phiPnt_kN

    def contour(self, Pu_kN: float) -> list[tuple[float, float]] | None:
        pts: list[tuple[float, float]] = []
        for c in self.curves:
            m = c.moment_at(Pu_kN)
            if m is None:
                return None
            pts.append(m)
        pts.sort(key=lambda p: math.atan2(p[1], p[0]))
        return pts

    def check(self, Pu_kN: float, Mx_kNm: float, My_kNm: float) -> PMResult:
        """Misma lógica y mismos textos que `interaction.check_biaxial`."""
        if Pu_kN > self.phiPn_max:
            cd = self.phiPn_max / Pu_kN
            return PMResult(cd, "outside_compression", 0.0, "contour",
                            f"Pu = {Pu_kN:.0f} kN > φPn,max = {self.phiPn_max:.0f} kN ⇒ C/D = {cd:.3f}")
        if Pu_kN < self.phiPnt:
            cd = self.phiPnt / Pu_kN
            return PMResult(cd, "outside_tension", 0.0, "contour",
                            f"Pu = {Pu_kN:.0f} kN < φPnt = {self.phiPnt:.0f} kN ⇒ C/D = {cd:.3f}")
        contour = self.contour(Pu_kN)
        if contour is None:
            return PMResult(1.0, "inside", 0.0, "contour", "Pu en el límite φPn,max")
        Mu = math.hypot(Mx_kNm, My_kNm)
        if Mu < 1e-9:
            return PMResult(math.inf, "inside", 0.0, "contour", "Momento nulo")
        lam = _ray_scale(contour, Mx_kNm, My_kNm)
        return PMResult(lam, "inside", lam * Mu, "contour",
                        f"Contorno a Pu = {Pu_kN:.0f} kN: φMn en la dirección de Mu = {lam * Mu:.1f} kN·m; "
                        f"Mu = {Mu:.1f} kN·m")


@dataclass(frozen=True)
class GoverningPM:
    point: DesignPoint
    result: PMResult


def governing_pm(ev: BiaxialEvaluator, points: Sequence[DesignPoint],
                 stop_below: float | None = None) -> GoverningPM | None:
    """Punto con menor C/D. stop_below: corta en cuanto un punto cae bajo ese C/D (búsqueda)."""
    best: GoverningPM | None = None
    for p in points:
        r = ev.check(p.P, p.Mx, p.My)
        if best is None or r.cd < best.result.cd:
            best = GoverningPM(p, r)
            if stop_below is not None and r.cd < stop_below:
                break
    return best


def pm_checks(ev: BiaxialEvaluator, points: Sequence[DesignPoint], umbral: float) -> list[Check]:
    """col.pm.biaxial (todas las combinaciones y estaciones) + límites axiales."""
    out: list[Check] = []
    g = governing_pm(ev, points)
    if g is not None:
        p, r = g.point, g.result
        if r.status == "inside":
            Mu = math.hypot(p.Mx, p.My)
            demand, capacity, unit = Mu, r.phiMn_at_Pu_kNm, "kN·m"
        else:
            demand, capacity, unit = abs(p.P), abs(r.cd * p.P), "kN"
        out.append(Check(
            id="col.pm.biaxial",
            clause="C.10.2, C.10.3.6, C.9.3.2.2",
            description="Flexo-compresión biaxial por contorno de carga (compatibilidad de deformaciones)",
            kind="cd", value=r.cd, limit=umbral, passes=r.cd >= umbral,
            demand=demand, capacity=capacity, unit=unit, governing_combo=p.combo,
            equation=f"[{p.station}] Pu = {p.P:.1f} kN, Mux(M3) = {p.Mx:.1f}, Muy(M2) = {p.My:.1f} kN·m. "
                     f"{r.equation}",
            note=r.status,
        ))
    comp = [p for p in points if p.P > 0]
    if comp:
        pmax = max(comp, key=lambda p: p.P)
        k = "0.85" if ev.sec.spiral else "0.80"
        out.append(cd_check(
            "col.pm.axial_max", "C.10.3.6", "Compresión máxima φPn,max", ev.phiPn_max, pmax.P,
            umbral=umbral, unit="kN", combo=pmax.combo,
            equation=f"φPn,max = φ·{k}·P₀ = {ev.phiPn_max:.1f} kN (P₀ = {ev.P0:.1f} kN); Pu = {pmax.P:.1f} kN",
        ))
    tens = [p for p in points if p.P < 0]
    if tens:
        pmin = min(tens, key=lambda p: p.P)
        out.append(cd_check(
            "col.pm.axial_tension", "C.10.3, C.9.3.2.1", "Tracción máxima φPnt = 0.9·fy·Ast",
            abs(ev.phiPnt), abs(pmin.P), umbral=umbral, unit="kN", combo=pmin.combo,
            equation=f"φPnt = 0.9·fy·Ast = {abs(ev.phiPnt):.1f} kN; Tu = {abs(pmin.P):.1f} kN",
        ))
    return out
