"""Flexo-compresión de pilas y pilotes circulares (macizos o huecos) — NSR-10 C.10.2, C.10.3.6, C.9.3.2.

Todo el P-M sale de `engine.design.common.interaction` (bloque de Whitney, φ variable,
meseta 0.80/0.85·P₀, hueco descontado). La demanda es el vector (M3, M2): el contorno de
carga a Pu constante da la capacidad en la dirección de la resultante, así que
√(M2² + M3²) aparece de forma natural (corrige ARCO, que usaba max(|MX|, |MY|)).

`CircularEvaluator` reproduce `check_biaxial` pero calcula solo las curvas de un sector:
con N barras equiespaciadas y un polígono de vértices múltiplo de N la sección es
invariante a una rotación de 360°/N, y la curva a θ + k·360/N es la de θ con los momentos
rotados. Así 72 ángulos cuestan ⌈72/N⌉ curvas.

Dos C/D, ambos verificaciones (ARCO E5, gobierna el menor; ver duda 5 de la metodología):
  pier.pm.horizontal — corte a Pu constante: φMn(Pu) en la dirección de Mu / Mu.
  pier.pm.radial     — rayo origen→(Mu, Pu) en el plano P-M de la dirección de Mu.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

from ..common.checks import cd_check
from ..common.interaction import (
    PMCurve,
    PMResult,
    Section,
    _ray_scale,  # privada en common: ver propuesta al núcleo compartido en el informe
    check_radial,
    circle,
    circular_bars,
    pm_curve,
)
from ..common.materials import Materials
from ..common.rebar import Bar
from ..types import Check

MIN_VERTICES = 96


@dataclass(frozen=True)
class PMPoint:
    """Demanda mayorada para P-M: P (+ compresión), Mx ≡ M3, My ≡ M2 (kN, kN·m)."""

    combo: str
    station_m: float
    P: float
    Mx: float
    My: float

    @property
    def Mu(self) -> float:
        return math.hypot(self.Mx, self.My)


def cover_to_center_mm(clear_cover_mm: float, tie: Bar, long_db_mm: float) -> float:
    """rc = recubrimiento libre + d_transversal + db/2 (ARCO fijaba 75 mm al centroide, E7)."""
    return clear_cover_mm + tie.db_mm + long_db_mm / 2.0


def n_vertices(n_bars: int) -> int:
    return n_bars * math.ceil(MIN_VERTICES / n_bars)


def build_section(D_mm: float, hole_D_mm: float | None, n_bars: int, b: Bar, tie: Bar, clear_cover_mm: float,
                  spiral: bool) -> Section:
    nv = n_vertices(n_bars)
    rc = cover_to_center_mm(clear_cover_mm, tie, b.db_mm)
    holes = (circle(hole_D_mm, nv),) if hole_D_mm else ()
    return Section(circle(D_mm, nv), circular_bars(D_mm, rc, n_bars, b.area_mm2), holes=holes, spiral=spiral)


class CircularEvaluator:
    """`check_biaxial` para secciones circulares con simetría rotacional de orden N."""

    def __init__(self, sec: Section, mat: Materials, n_bars: int, n_angles: int = 72, n: int = 60) -> None:
        self.sec, self.mat, self.n_bars = sec, mat, n_bars
        m = math.ceil(n_angles / n_bars)
        self.n_angles = m * n_bars
        self.step = 360.0 / self.n_angles
        self.m = m
        self.base: tuple[PMCurve, ...] = tuple(pm_curve(sec, mat, i * self.step, n=n) for i in range(m))
        c0 = self.base[0]
        self.P0, self.phiPn_max, self.phiPnt = c0.P0_kN, c0.phiPn_max_kN, c0.phiPnt_kN

    def contour(self, Pu_kN: float) -> list[tuple[float, float]] | None:
        base = []
        for c in self.base:
            mm = c.moment_at(Pu_kN)
            if mm is None:
                return None
            base.append(mm)
        pts: list[tuple[float, float]] = []
        for k in range(self.n_angles):
            j, r = divmod(k, self.m)
            mx, my = base[r]
            a = math.radians(j * 360.0 / self.n_bars)
            # (My, Mx) = Σ F·(x, y) rota con la sección
            my2 = my * math.cos(a) - mx * math.sin(a)
            mx2 = my * math.sin(a) + mx * math.cos(a)
            pts.append((mx2, my2))
        pts.sort(key=lambda p: math.atan2(p[1], p[0]))
        return pts

    def check(self, Pu_kN: float, Mx_kNm: float, My_kNm: float) -> PMResult:
        """Misma lógica que `interaction.check_biaxial` (Pu fuera ⇒ C/D < 1, nunca sentinela 0)."""
        if Pu_kN > self.phiPn_max:
            cd = self.phiPn_max / Pu_kN
            return PMResult(cd, "outside_compression", 0.0, "contour",
                            f"Pu = {Pu_kN:.0f} kN > φPn,max = {self.phiPn_max:.0f} kN ⇒ C/D = {cd:.3f}")
        if Pu_kN < self.phiPnt:
            cd = self.phiPnt / Pu_kN
            return PMResult(cd, "outside_tension", 0.0, "contour",
                            f"Pu = {Pu_kN:.0f} kN < φPnt = {self.phiPnt:.0f} kN ⇒ C/D = {cd:.3f}")
        Mu = math.hypot(Mx_kNm, My_kNm)
        if Mu < 1e-9:
            return PMResult(math.inf, "inside", 0.0, "contour", "Momento nulo")
        contour = self.contour(Pu_kN)
        if contour is None:
            return PMResult(1.0, "inside", 0.0, "contour", "Pu en el límite φPn,max")
        lam = _ray_scale(contour, Mx_kNm, My_kNm)
        return PMResult(lam, "inside", lam * Mu, "contour",
                        f"Contorno a Pu = {Pu_kN:.0f} kN: φMn en la dirección de Mu = {lam * Mu:.1f} kN·m; "
                        f"Mu = √(M3² + M2²) = {Mu:.1f} kN·m")

    def radial(self, Pu_kN: float, Mx_kNm: float, My_kNm: float) -> PMResult:
        """C/D radial en el plano P-M de la dirección de la resultante (Mx comprime +y, My +x)."""
        ang = math.degrees(math.atan2(Mx_kNm, My_kNm)) if math.hypot(Mx_kNm, My_kNm) > 1e-9 else 90.0
        return check_radial(pm_curve(self.sec, self.mat, ang, n=60), Pu_kN, math.hypot(Mx_kNm, My_kNm))


@dataclass(frozen=True)
class Governing:
    point: PMPoint
    result: PMResult


def governing(ev: CircularEvaluator, points: Sequence[PMPoint], *, radial: bool = False,
              stop_below: float | None = None) -> Governing | None:
    best: Governing | None = None
    for p in points:
        r = ev.radial(p.P, p.Mx, p.My) if radial else ev.check(p.P, p.Mx, p.My)
        if best is None or r.cd < best.result.cd:
            best = Governing(p, r)
            if stop_below is not None and r.cd < stop_below:
                break
    return best


def _pm_check(id_: str, desc: str, g: Governing, umbral: float) -> Check:
    p, r = g.point, g.result
    if r.status == "inside":
        demand, capacity, unit = p.Mu, r.phiMn_at_Pu_kNm, "kN·m"
    else:
        demand, capacity, unit = abs(p.P), abs(r.cd * p.P), "kN"
    return Check(
        id=id_, clause="C.10.2, C.10.3.6, C.9.3.2.2", description=desc, kind="cd", value=r.cd, limit=umbral,
        passes=r.cd >= umbral, demand=demand, capacity=capacity, unit=unit, governing_combo=p.combo,
        equation=(f"[z = {p.station_m:.2f} m] Pu = {p.P:.1f} kN, M3 = {p.Mx:.1f}, M2 = {p.My:.1f} ⇒ "
                  f"Mu = √(M3² + M2²) = {p.Mu:.1f} kN·m. {r.equation}"),
        note=r.status,
    )


def pm_checks(ev: CircularEvaluator, points: Sequence[PMPoint], umbral: float, prefix: str = "pier") -> list[Check]:
    out: list[Check] = []
    if not points:
        return out
    g = governing(ev, points)
    assert g is not None
    out.append(_pm_check(f"{prefix}.pm.horizontal",
                         "Flexo-compresión con momento resultante: corte a Pu constante (contorno de carga)", g, umbral))
    gr = governing(ev, points, radial=True)
    assert gr is not None
    out.append(_pm_check(f"{prefix}.pm.radial", "Flexo-compresión con momento resultante: C/D radial en el plano P-M",
                         gr, umbral))
    comp = [p for p in points if p.P > 0]
    if comp:
        pmax = max(comp, key=lambda p: p.P)
        k = "0.85" if ev.sec.spiral else "0.80"
        out.append(cd_check(
            f"{prefix}.pm.axial_max", "C.10.3.6, C.9.3.2.2", "Compresión máxima φPn,max", ev.phiPn_max, pmax.P,
            umbral=umbral, unit="kN", combo=pmax.combo,
            equation=f"φPn,max = φ·{k}·P₀ = {ev.phiPn_max:.1f} kN (P₀ = {ev.P0:.1f} kN); Pu = {pmax.P:.1f} kN"))
    return out
