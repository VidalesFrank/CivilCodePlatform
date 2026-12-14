"""Verificaciones estructurales del dado con las reacciones MAYORADAS debidas a la columna.

Punzonamiento por columna (C.11.11.2.1, C.15.5.4): perímetro a d/2 de la columna; cada pilote
aporta su reacción × fracción de C.15.5.4 (centro ≥ Dp/2 fuera ⇒ 1, ≥ Dp/2 dentro ⇒ 0,
lineal; ARCO usaba todo o nada por el centro). Reacciones de UNA combinación (no envolventes).
Punzonamiento de pilote (esquina/borde, NO EN ARCO): círculo a d/2 de la cara del pilote
recortado por los bordes del dado; αs = 40/30/20 según 0/1/≥2 bordes cortados (C.11.11.2.1).
Cortante en una dirección (C.15.5.2 → C.11.11.1.1(a), C.15.5.4): sección a d de la cara de
la columna, ancho = cuerda del polígono, Vc = 0.17λ√f'c·b·d (NO EN ARCO).
Flexión en la cara de la columna (C.15.4.2): Mu = Σ R_i·(x_i − cara) de los pilotes más allá;
As efectivo = As de la capa × cuerda/ancho total (NO EN ARCO). Las reacciones de compresión y de
tracción se acumulan por separado (Mu⁺ inferior, Mu⁻ superior): un pilote a tracción produce
flexión negativa local en su franja aunque el momento neto de la sección completa sea positivo
(criterio conservador CivilCode).

Puntal-tensor (Apéndice C-A; ARCO citaba "C.23"):
  brazo z = d de la capa del tensor; θ_i = atan(z / r_i), r_i = distancia horizontal
  columna–pilote; ángulo ≥ 25° (C-A.2.5).
  Puntal en el nodo del pilote (CCT): A = π/4·Dp²·sinθ + Dp·h_t·cosθ (h_t = 2(h − d)),
  f_ce = 0.85·min(βs, βn = 0.80)·f'c, βs = 0.75 con refuerzo C-A.3.3, si no 0.60λ
  (C-A.3.2); φ = 0.75 (C.9.3.2.6). ARCO tomaba el espesor del puntal = h del dado.
  Nodo bajo la columna (CCC, βn = 1.0) y nodo sobre el pilote (CCT, βn = 0.80) (C-A.5.2).
  Tensores POR FRANJA (corrige ARCO, que comparaba TODO el acero inferior contra UN tensor):
  los pilotes se agrupan en filas (misma y ⇒ tensor en x) y columnas (misma x ⇒ tensor en y);
  T_franja = máx_i R_i·|x_i − xc|/z; As,req = T/(φ·fy); As,prov = barras de la capa uniforme
  dentro de la franja de ancho Dp + d centrada en la fila (company "tie_band_extra_m" cambia d).
  Anclaje (C-A.4.3.2): desde la cara interior del pilote al extremo de la barra
  (borde − rec. lateral); requerido ldh (gancho, C.12.5) o ld (recta, C.12.2.2) de common.development
  (ARCO: ld = 0.055·fy·db/√f'c, ~8.7× corto).
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

from ..common.checks import cd_check, min_check, ratio_check
from ..common.cover import min_clear_spacing_mm
from ..common.development import ld_simplified, ldh
from ..common.flexure import phi_mn_rect, rho_temperature
from ..common.materials import Materials
from ..common.phi import PHI_SHEAR, PHI_STRUT_TIE
from ..types import Check, TraceStep
from .geometry import (
    arc_inside,
    bbox,
    c1554_fraction,
    chord,
    contains,
    edge_distance,
    edges_within,
    layer_positions,
    ray_to_edge,
    rect_signed_distance,
)
from .group import Reactions
from .inputs import BarLayer, CapReinforcement, PileCapInput

MIN_STRUT_ANGLE_DEG = 25.0  # C-A.2.5
MIN_DEPTH_ABOVE_BOTTOM_MM = 300.0  # C.15.7


@dataclass(frozen=True)
class Depths:
    h_mm: float
    d_x_mm: float  # barras paralelas a x
    d_y_mm: float

    @property
    def d_avg_mm(self) -> float:
        return 0.5 * (self.d_x_mm + self.d_y_mm)


def depths(h_m: float, cover_bottom_mm: float, db_x: float, db_y: float, bottom_first: str = "x") -> Depths:
    h = h_m * 1e3
    if bottom_first == "x":
        return Depths(h, h - cover_bottom_mm - db_x / 2, h - cover_bottom_mm - db_x - db_y / 2)
    return Depths(h, h - cover_bottom_mm - db_y - db_x / 2, h - cover_bottom_mm - db_y / 2)


def _vc2_MPa(beta: float, alpha_s: float, b0_m: float, d_m: float, mat: Materials) -> tuple[float, str]:
    sq = mat.lambda_ * mat.sqrt_fc
    a = 0.17 * (1 + 2 / beta) * sq
    b = 0.083 * (alpha_s * d_m / b0_m + 2) * sq
    c = 0.33 * sq
    v = min(a, b, c)
    return v, (f"vc = min(0.17(1+2/β) = {a:.3f}, 0.083(αs·d/b0 + 2) = {b:.3f}, 0.33 = {c:.3f})·λ√f'c ⇒ "
               f"{v:.3f} MPa (β = {beta:.2f}, αs = {alpha_s:.0f})")


# --------------------------------------------------------------------------- punzonamiento


def punching_column(inp: PileCapInput, dp: Depths, R0: Sequence[Reactions], umbral: float
                    ) -> tuple[list[Check], list[str]]:
    g, mat = inp.geometry, inp.materials
    bx, by = g.column_eq
    d = dp.d_avg_mm / 1e3
    hx, hy = bx / 2 + d / 2, by / 2 + d / 2
    b0 = 2 * (bx + d) + 2 * (by + d)
    warnings: list[str] = []
    corners = [(g.col_x_m + sx * hx, g.col_y_m + sy * hy) for sx in (-1, 1) for sy in (-1, 1)]
    if not all(contains(g.polygon_m, x, y) for x, y in corners):
        warnings.append("El perímetro crítico de la columna sale del dado: punzonamiento como columna interior "
                        "(revisar geometría)")
    vc, veq = _vc2_MPa(max(bx, by) / min(bx, by), 40.0, b0, d, mat)
    phiVc = PHI_SHEAR * vc * b0 * d * 1e3
    worst: tuple[float, Reactions, float] | None = None
    for r in R0:
        Vu = 0.0
        for i, p in enumerate(inp.piles):
            sd = rect_signed_distance(p.x_m, p.y_m, g.col_x_m, g.col_y_m, hx, hy)
            Vu += c1554_fraction(sd, inp.pile_D(i)) * max(r.R[i], 0.0)
        c = math.inf if Vu < 1e-9 else phiVc / Vu
        if worst is None or c < worst[0]:
            worst = (c, r, Vu)
    if worst is None or worst[2] < 1e-9:
        return [], warnings
    _, r, Vu = worst
    return [cd_check("cap.punching.column", "C.11.11.2.1, C.15.5.4", "Punzonamiento alrededor de la columna",
                     phiVc, Vu, umbral=umbral, unit="kN", combo=r.combo,
                     equation=f"d = {dp.d_avg_mm:.0f} mm; b0 = 2(bx + d) + 2(by + d) = {b0:.3f} m; {veq}; "
                              f"φVc = 0.75·vc·b0·d = {phiVc:.1f} kN; Vu = Σ fᵢ·Rᵢ (C.15.5.4) = {Vu:.1f} kN")], warnings


def punching_piles(inp: PileCapInput, dp: Depths, R0: Sequence[Reactions], umbral: float
                   ) -> tuple[list[Check], list[str]]:
    g, mat = inp.geometry, inp.materials
    d = dp.d_avg_mm / 1e3
    bx, by = g.column_eq
    warnings: list[str] = []
    worst: tuple[float, int, Reactions, float, float, str] | None = None
    for i, p in enumerate(inp.piles):
        Dp = inp.pile_D(i)
        rp = Dp / 2 + d / 2
        # si el perímetro del pilote toca la columna, la carga pasa directo (no hay punzonamiento del pilote)
        if rect_signed_distance(p.x_m, p.y_m, g.col_x_m, g.col_y_m, bx / 2, by / 2) < rp:
            continue
        b0 = arc_inside(g.polygon_m, p.x_m, p.y_m, rp)
        if b0 <= 1e-6:
            continue
        ne = edges_within(g.polygon_m, p.x_m, p.y_m, rp)
        alpha = 40.0 if ne == 0 else (30.0 if ne == 1 else 20.0)
        vc, veq = _vc2_MPa(1.0, alpha, b0, d, mat)
        phiVc = PHI_SHEAR * vc * b0 * d * 1e3
        for j, q in enumerate(inp.piles):
            if j > i and math.hypot(q.x_m - p.x_m, q.y_m - p.y_m) < rp + inp.pile_D(j) / 2 + d / 2:
                warnings.append(f"Perímetros de punzonamiento de los pilotes P{i + 1} y P{j + 1} se traslapan "
                                "(revisar perímetro combinado)")
        rmax = max(R0, key=lambda r: r.R[i])
        Vu = rmax.R[i]
        if Vu <= 0:
            continue
        c = phiVc / Vu
        if worst is None or c < worst[0]:
            worst = (c, i, rmax, Vu, phiVc, f"b0 = arco a d/2 dentro del dado = {b0:.3f} m ({ne} bordes); {veq}")
    if worst is None:
        return [], warnings
    _, i, r, Vu, phiVc, eq = worst
    return [cd_check("cap.punching.pile", "C.11.11.2.1, C.11.11.1.2", f"Punzonamiento del pilote P{i + 1} (borde/esquina)",
                     phiVc, Vu, umbral=umbral, unit="kN", combo=r.combo,
                     equation=f"{eq}; φVc = {phiVc:.1f} kN; Vu = R = {Vu:.1f} kN")], warnings


# --------------------------------------------------------------------------- cortante en una dirección


def one_way_shear(inp: PileCapInput, dp: Depths, R0: Sequence[Reactions], umbral: float) -> list[Check]:
    g, mat = inp.geometry, inp.materials
    bx, by = g.column_eq
    out: list[Check] = []
    for axis, half, d_mm, c0 in (("x", bx / 2, dp.d_x_mm, g.col_x_m), ("y", by / 2, dp.d_y_mm, g.col_y_m)):
        d = d_mm / 1e3
        worst: tuple[float, str, float, float, float] | None = None
        for sgn in (1, -1):
            xs = c0 + sgn * (half + d)
            b = chord(g.polygon_m, axis, xs)
            if b <= 1e-6:
                continue
            phiVc = PHI_SHEAR * 0.17 * mat.lambda_ * mat.sqrt_fc * b * d * 1e3
            for r in R0:
                Vu = 0.0
                for i, p in enumerate(inp.piles):
                    pc = p.x_m if axis == "x" else p.y_m
                    Vu += c1554_fraction(sgn * (pc - xs), inp.pile_D(i)) * max(r.R[i], 0.0)
                if Vu < 1e-9:
                    continue
                c = phiVc / Vu
                if worst is None or c < worst[0]:
                    worst = (c, r.combo, Vu, phiVc, b)
        if worst is None:
            continue
        _, combo, Vu, phiVc, b = worst
        out.append(cd_check(f"cap.shear.one_way_{axis}", "C.15.5.2, C.11.11.1.1(a), C.11.2.1.1, C.15.5.4",
                            f"Cortante en una dirección a d de la cara de la columna (sección ⟂ {axis})", phiVc, Vu,
                            umbral=umbral, unit="kN", combo=combo,
                            equation=f"b = {b:.3f} m, d = {d_mm:.0f} mm; φVc = 0.75·0.17λ√f'c·b·d = {phiVc:.1f} kN; "
                                     f"Vu = Σ fᵢ·Rᵢ = {Vu:.1f} kN"))
    return out


# --------------------------------------------------------------------------- flexión


@dataclass(frozen=True)
class FaceMoment:
    axis: str
    Mu_bottom: float
    Mu_top: float
    b_m: float
    combo_b: str
    combo_t: str


def face_moments(inp: PileCapInput, R0: Sequence[Reactions]) -> list[FaceMoment]:
    g = inp.geometry
    bx, by = g.column_eq
    out: list[FaceMoment] = []
    for axis, half, c0 in (("x", bx / 2, g.col_x_m), ("y", by / 2, g.col_y_m)):
        best_b = (0.0, "", 0.0)
        best_t = (0.0, "", 0.0)
        for sgn in (1, -1):
            xf = c0 + sgn * half
            b = chord(g.polygon_m, axis, xf)
            for r in R0:
                mb = mt = 0.0
                for i, p in enumerate(inp.piles):
                    pc = p.x_m if axis == "x" else p.y_m
                    lev = sgn * (pc - xf)
                    if lev > 0:
                        mb += max(r.R[i], 0.0) * lev
                        mt += max(-r.R[i], 0.0) * lev
                if mb > best_b[0]:
                    best_b = (mb, r.combo, b)
                if mt > best_t[0]:
                    best_t = (mt, r.combo, b)
        out.append(FaceMoment(axis, best_b[0], best_t[0], best_b[2] or best_t[2] or chord(g.polygon_m, axis, c0),
                              best_b[1], best_t[1]))
    return out


def plan_width(inp: PileCapInput, bars_axis: str) -> float:
    """Ancho en el que se reparten las barras paralelas a `bars_axis` (extensión del dado en el otro eje)."""
    x0, x1, y0, y1 = bbox(inp.geometry.polygon_m)
    return (y1 - y0) if bars_axis == "x" else (x1 - x0)


def flexure_checks(inp: PileCapInput, dp: Depths, reinf: CapReinforcement, R0: Sequence[Reactions],
                   umbral: float) -> list[Check]:
    mat = inp.materials
    out: list[Check] = []
    for fm in face_moments(inp, R0):
        layer = reinf.bottom_x if fm.axis == "x" else reinf.bottom_y
        d = dp.d_x_mm if fm.axis == "x" else dp.d_y_mm
        W = plan_width(inp, fm.axis)
        frac = min(fm.b_m / W, 1.0)
        if fm.Mu_bottom > 0:
            As = layer.area_mm2 * frac
            cap = phi_mn_rect(As, fm.b_m * 1e3, d, mat)
            out.append(cd_check(f"cap.flexure_{fm.axis}", "C.15.4.2, C.10.2, C.9.3.2",
                                f"Flexión en la cara de la columna (barras en {fm.axis})", cap.value, fm.Mu_bottom,
                                umbral=umbral, unit="kN·m", combo=fm.combo_b,
                                equation=f"Mu = Σ Rᵢ·(xᵢ − cara) = {fm.Mu_bottom:.1f} kN·m; b = {fm.b_m:.3f} m; "
                                         f"As = {As:.0f} mm²; d = {d:.0f}; {cap.equation} = {cap.value:.1f}"))
        if fm.Mu_top > 0:
            top = reinf.top_x if fm.axis == "x" else reinf.top_y
            As = top.area_mm2 * frac if top else 0.0
            d_top = dp.h_mm - inp.cover_top_mm - (top.b.db_mm / 2 if top else 8.0)
            cap_v = phi_mn_rect(As, fm.b_m * 1e3, d_top, mat).value if As > 0 else 0.0
            out.append(cd_check(f"cap.flexure_top_{fm.axis}", "C.15.4.1, C.10.2",
                                f"Flexión negativa por pilotes a tracción (barras superiores en {fm.axis})", cap_v,
                                fm.Mu_top, umbral=umbral, unit="kN·m", combo=fm.combo_t,
                                equation=f"Mu⁻ = Σ |Tᵢ|·brazo = {fm.Mu_top:.1f} kN·m; As,sup = {As:.0f} mm², "
                                         f"d = {d_top:.0f} mm",
                                note="" if top else "Sin refuerzo superior: no cumple"))
    return out


# --------------------------------------------------------------------------- puntal-tensor


def beta_s(reinf_ok: bool, mat: Materials) -> tuple[float, str]:
    if reinf_ok:
        return 0.75, "βs = 0.75 (refuerzo C-A.3.3)"
    return 0.60 * mat.lambda_, "βs = 0.60λ (sin refuerzo C-A.3.3)"


def _row_groups(coords: list[float], tol: float) -> list[list[int]]:
    order = sorted(range(len(coords)), key=lambda i: coords[i])
    groups: list[list[int]] = []
    for i in order:
        if groups and abs(coords[i] - coords[groups[-1][0]]) <= tol:
            groups[-1].append(i)
        else:
            groups.append([i])
    return groups


@dataclass(frozen=True)
class TieBand:
    axis: str  # dirección del tensor (barras paralelas a este eje)
    center_m: float  # coordenada de la fila en el otro eje
    width_m: float
    piles: tuple[int, ...]
    T_kN: float
    combo: str

    @property
    def label(self) -> str:
        other = "y" if self.axis == "x" else "x"
        return f"{self.axis}@{other}={self.center_m:+.2f}"


def tie_bands(inp: PileCapInput, dp: Depths, R0: Sequence[Reactions], company: dict) -> tuple[list[TieBand], list[str]]:
    g = inp.geometry
    x0, x1, y0, y1 = bbox(g.polygon_m)
    tol = max(0.05, 0.05 * max(x1 - x0, y1 - y0))
    out: list[TieBand] = []
    warnings: list[str] = []
    for axis in ("x", "y"):
        z = (dp.d_x_mm if axis == "x" else dp.d_y_mm) / 1e3
        other = [p.y_m if axis == "x" else p.x_m for p in inp.piles]
        along = [p.x_m if axis == "x" else p.y_m for p in inp.piles]
        c0 = g.col_x_m if axis == "x" else g.col_y_m
        extra = float(company.get("tie_band_extra_m", z))
        for grp in _row_groups(other, tol):
            best = (0.0, "")
            for r in R0:
                for i in grp:
                    H = max(r.R[i], 0.0) * abs(along[i] - c0) / z
                    if H > best[0]:
                        best = (H, r.combo)
            if best[0] <= 1e-9:
                continue
            sides = {math.copysign(1, along[i] - c0) for i in grp if abs(along[i] - c0) > 1e-6}
            if len(sides) < 2:
                warnings.append(f"Tensor {axis} en la fila {sum(other[i] for i in grp) / len(grp):+.2f}: sin pilote al "
                                "otro lado de la columna (disposición no reticular) — tensor anclado más allá de la "
                                "columna, modelo aproximado")
            Dmax = max(inp.pile_D(i) for i in grp)
            out.append(TieBand(axis, sum(other[i] for i in grp) / len(grp), Dmax + extra, tuple(grp), best[0], best[1]))
    return out, warnings


def bars_in_band(inp: PileCapInput, layer: BarLayer, axis: str, band: TieBand) -> int:
    x0, x1, y0, y1 = bbox(inp.geometry.polygon_m)
    lo, hi = (y0, y1) if axis == "x" else (x0, x1)
    pos = layer_positions(lo, hi, inp.cover_side_mm / 1e3, layer.b.db_mm / 1e3, layer.n)
    a, b = band.center_m - band.width_m / 2, band.center_m + band.width_m / 2
    return sum(1 for p in pos if a - 1e-9 <= p <= b + 1e-9)


@dataclass(frozen=True)
class StrutOutcome:
    checks: list[Check]
    trace: list[TraceStep]
    warnings: list[str]


def stm_struts_nodes(inp: PileCapInput, dp: Depths, R0: Sequence[Reactions], strut_reinf_ok: bool,
                     umbral: float) -> StrutOutcome:
    """Ángulo, puntales en el nodo del pilote y nodos (no dependen de las barras salvo por d)."""
    g, mat = inp.geometry, inp.materials
    fc = mat.fc_MPa
    z = dp.d_avg_mm / 1e3
    ht = 2 * (dp.h_mm - dp.d_avg_mm) / 1e3
    bs, bs_txt = beta_s(strut_reinf_ok, mat)
    out: list[Check] = []
    trace: list[TraceStep] = []
    th_min: tuple[float, int] | None = None
    strut_worst: tuple[float, int, Reactions, float, float, str] | None = None
    node_p_worst: tuple[float, int, Reactions, float, float] | None = None
    for i, p in enumerate(inp.piles):
        Dp = inp.pile_D(i)
        r_h = math.hypot(p.x_m - g.col_x_m, p.y_m - g.col_y_m)
        th = math.atan2(z, r_h)
        rmax = max(R0, key=lambda r: r.R[i])
        R = rmax.R[i]
        if R <= 0:
            continue
        if th_min is None or th < th_min[0]:
            th_min = (th, i)
        s, c = math.sin(th), math.cos(th)
        A = math.pi / 4 * Dp**2 * s + Dp * ht * c
        fce = 0.85 * min(bs, 0.80) * fc
        cap = PHI_STRUT_TIE * fce * A * 1e3
        F = R / s
        cd = cap / F
        if strut_worst is None or cd < strut_worst[0]:
            strut_worst = (cd, i, rmax, F, cap,
                           f"θ = {math.degrees(th):.1f}°; F = R/sinθ = {R:.1f}/{s:.4f} = {F:.1f} kN; A = π/4·Dp²·sinθ + "
                           f"Dp·h_t·cosθ = {A:.4f} m² (h_t = {ht * 1e3:.0f} mm); f_ce = 0.85·min({bs:.2f}, 0.80)·f'c = "
                           f"{fce:.2f} MPa ({bs_txt}); φFns = 0.75·f_ce·A = {cap:.1f} kN")
        capn = PHI_STRUT_TIE * 0.85 * 0.80 * fc * math.pi / 4 * Dp**2 * 1e3
        if node_p_worst is None or capn / R < node_p_worst[0]:
            node_p_worst = (capn / R, i, rmax, R, capn)
    if th_min is not None:
        th, i = th_min
        out.append(min_check("cap.stm.strut_angle", "C-A.2.5", f"Ángulo puntal–tensor ≥ 25° (pilote P{i + 1})",
                             math.degrees(th), MIN_STRUT_ANGLE_DEG, unit="°",
                             equation=f"θ = atan(z/r) = atan({z:.3f}/{math.hypot(inp.piles[i].x_m - g.col_x_m, inp.piles[i].y_m - g.col_y_m):.3f}) "
                                      f"= {math.degrees(th):.1f}° ≥ 25°"))
    if strut_worst is not None:
        cd, i, r, F, cap, eq = strut_worst
        out.append(cd_check("cap.stm.strut", "C-A.3.1, C-A.3.2, C.9.3.2.6", f"Puntal columna–pilote P{i + 1} (extremo CCT)",
                            cap, F, umbral=umbral, unit="kN", combo=r.combo, equation=eq))
    if node_p_worst is not None:
        cd, i, r, R, capn = node_p_worst
        out.append(cd_check("cap.stm.node_pile", "C-A.5.2 (CCT, βn = 0.80)", f"Nodo sobre el pilote P{i + 1}", capn, R,
                            umbral=umbral, unit="kN", combo=r.combo,
                            equation=f"φFnn = 0.75·0.85·0.80·f'c·π·Dp²/4 = {capn:.1f} kN; R = {R:.1f} kN"))
    # nodo bajo la columna: suma de reacciones de UNA combinación
    Acol = g.column_area_m2
    capc = PHI_STRUT_TIE * 0.85 * 1.0 * fc * Acol * 1e3
    rc = max(R0, key=lambda r: sum(max(x, 0.0) for x in r.R))
    S = sum(max(x, 0.0) for x in rc.R)
    if S > 0:
        out.append(cd_check("cap.stm.node_column", "C-A.5.2 (CCC, βn = 1.0)", "Nodo bajo la columna", capc, S,
                            umbral=umbral, unit="kN", combo=rc.combo,
                            equation=f"φFnn = 0.75·0.85·f'c·A_col = 0.75·0.85·{fc:.0f}·{Acol:.4f}·1000 = {capc:.1f} kN; "
                                     f"ΣR⁺ = {S:.1f} kN"))
    return StrutOutcome(out, trace, [])


def stm_ties(inp: PileCapInput, dp: Depths, reinf: CapReinforcement, R0: Sequence[Reactions], umbral: float,
             company: dict) -> tuple[list[Check], list[TraceStep], list[str]]:
    mat = inp.materials
    bands, warnings = tie_bands(inp, dp, R0, company)
    out: list[Check] = []
    trace: list[TraceStep] = []
    anch_worst: dict[str, tuple[float, Check]] = {}
    for band in bands:
        layer = reinf.bottom_x if band.axis == "x" else reinf.bottom_y
        z = (dp.d_x_mm if band.axis == "x" else dp.d_y_mm) / 1e3
        req = band.T_kN * 1e3 / (PHI_STRUT_TIE * mat.fy_MPa)
        nb = bars_in_band(inp, layer, band.axis, band)
        prov = nb * layer.b.area_mm2
        out.append(cd_check(f"cap.stm.tie[{band.label}]", "C-A.4.1, C.9.3.2.6",
                            f"Tensor {band.axis} en la franja {band.label} (ancho {band.width_m:.2f} m)", prov, req,
                            umbral=umbral, unit="mm²", combo=band.combo,
                            equation=f"T = máx Rᵢ·|eᵢ|/z = {band.T_kN:.1f} kN (z = {z:.3f} m); As,req = T/(0.75·fy) = "
                                     f"{req:.0f} mm²; As,prov = {nb}·{layer.b.area_mm2:.0f} = {prov:.0f} mm² en la franja"))
        trace.append(TraceStep(f"Tensor {band.label}", "C-A.4.1", f"T = {band.T_kN:.1f} kN", f"As,req = {req:.0f} mm²"))
        # anclaje en cada extremo de la franja
        for i in band.piles:
            p = inp.piles[i]
            c0 = inp.geometry.col_x_m if band.axis == "x" else inp.geometry.col_y_m
            e = (p.x_m if band.axis == "x" else p.y_m) - c0
            if abs(e) < 1e-6:
                continue
            sgn = 1.0 if e > 0 else -1.0
            dx, dy = (sgn, 0.0) if band.axis == "x" else (0.0, sgn)
            edge = ray_to_edge(inp.geometry.polygon_m, p.x_m, p.y_m, dx, dy)
            avail = (edge + inp.pile_D(i) / 2) * 1e3 - inp.cover_side_mm
            need = ldh(layer.b, mat, side_cover_ok=inp.cover_side_mm >= 65.0) if layer.hooked else ld_simplified(layer.b, mat)
            chk = min_check(f"cap.stm.anchorage_{band.axis}", f"C-A.4.3.2, {need.clause}",
                            f"Anclaje del tensor {band.axis} más allá de la zona nodal (pilote P{i + 1})", avail,
                            need.value, unit="mm",
                            equation=f"Disponible = borde − eje = {edge * 1e3:.0f} + Dp/2 − rec. lat = {avail:.0f} mm ≥ "
                                     f"{'ldh' if layer.hooked else 'ld'} {need.equation} = {need.value:.0f} mm")
            prev = anch_worst.get(band.axis)
            if prev is None or chk.value < prev[0]:
                anch_worst[band.axis] = (chk.value, chk)
    out += [c for _, c in anch_worst.values()]
    return out, trace, warnings


# --------------------------------------------------------------------------- detallado


def detailing_checks(inp: PileCapInput, dp: Depths, reinf: CapReinforcement, aggregate_mm: float) -> list[Check]:
    mat = inp.materials
    out: list[Check] = []
    dmin = min(dp.d_x_mm, dp.d_y_mm)
    out.append(min_check("cap.min_depth", "C.15.7", "Altura sobre el refuerzo inferior ≥ 300 mm (dados sobre pilotes)",
                         dmin, MIN_DEPTH_ABOVE_BOTTOM_MM, unit="mm", equation=f"d = {dmin:.0f} mm ≥ 300 mm"))
    rho_t = rho_temperature(mat.fy_MPa)
    for axis, layer in (("x", reinf.bottom_x), ("y", reinf.bottom_y)):
        W = plan_width(inp, axis)
        req = rho_t * W * 1e3 * dp.h_mm
        out.append(min_check(f"cap.rho_min_{axis}", "C.15.4, C.10.5.4, C.7.12.2.1",
                             f"Refuerzo inferior mínimo (barras en {axis})", layer.area_mm2, req, unit="mm²",
                             equation=f"As ≥ {rho_t:.4f}·b·h = {rho_t:.4f}·{W * 1e3:.0f}·{dp.h_mm:.0f} = {req:.0f} mm²; "
                                      f"{layer.n}{layer.bar} = {layer.area_mm2:.0f}"))
        s = spacing_mm(inp, layer, axis)
        smax = min(3 * dp.h_mm, 450.0)
        out.append(ratio_check(f"cap.spacing_max_{axis}", "C.10.5.4, C.7.6.5", f"Separación máxima barras {axis}",
                               s / smax, 1.0, equation=f"s = {s:.0f} mm ≤ min(3h, 450) = {smax:.0f} mm"))
        smin = min_clear_spacing_mm(layer.b, aggregate_mm)
        out.append(min_check(f"cap.spacing_min_{axis}", "C.7.6.1", f"Separación libre mínima barras {axis}",
                             s - layer.b.db_mm, smin, unit="mm",
                             equation=f"s − db = {s - layer.b.db_mm:.0f} mm ≥ {smin:.0f} mm"))
    return out


def spacing_mm(inp: PileCapInput, layer: BarLayer, axis: str) -> float:
    W = plan_width(inp, axis) * 1e3
    return (W - 2 * inp.cover_side_mm - layer.b.db_mm) / max(layer.n - 1, 1)


def geometry_checks(inp: PileCapInput, company: dict) -> list[Check]:
    g = inp.geometry
    out: list[Check] = []
    edge_min = float(company.get("pile_edge_clear_min_m", 0.15))
    k = float(company.get("pile_spacing_factor", 3.0))
    worst_e: tuple[float, int] | None = None
    for i, p in enumerate(inp.piles):
        clear = edge_distance(g.polygon_m, p.x_m, p.y_m) - inp.pile_D(i) / 2
        if worst_e is None or clear < worst_e[0]:
            worst_e = (clear, i)
    if worst_e is not None:
        clear, i = worst_e
        out.append(min_check("cap.geometry.edge", "[EMPRESA] E10 (borde libre desde la cara del pilote)",
                             f"Borde libre del dado (pilote P{i + 1})", clear, edge_min, unit="m",
                             equation=f"distancia al borde − Dp/2 = {clear:.3f} m ≥ {edge_min:.2f} m"))
    worst_s: tuple[float, int, int, float] | None = None
    n = len(inp.piles)
    for i in range(n):
        for j in range(i + 1, n):
            pi, pj = inp.piles[i], inp.piles[j]
            s = math.hypot(pi.x_m - pj.x_m, pi.y_m - pj.y_m)
            req = k * max(inp.pile_D(i), inp.pile_D(j))
            if worst_s is None or s / req < worst_s[0]:
                worst_s = (s / req, i, j, s)
    if worst_s is not None:
        _, i, j, s = worst_s
        req = k * max(inp.pile_D(i), inp.pile_D(j))
        out.append(min_check("cap.geometry.spacing", "[EMPRESA] E10 / Título H (verificar)",
                             f"Separación entre ejes de pilotes P{i + 1}–P{j + 1}", s, req, unit="m",
                             equation=f"s = {s:.3f} m ≥ {k:.1f}·Dmax = {req:.3f} m"))
    return out
