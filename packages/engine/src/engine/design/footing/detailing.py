"""Detallado de zapatas: separaciones, desarrollo, altura mínima, aplastamiento y dovelas.

NSR-10 C.10.5.4 (s ≤ 3h, 450 mm), C.7.6.1 (separación libre mínima), C.15.6 + C.12.2.3 /
C.12.5 (desarrollo desde la sección crítica), C.15.7 (d ≥ 150 mm), C.15.8.1.1 + C.10.14.1
(aplastamiento, φ = 0.65). Dovelas y requisitos por nivel de disipación: levels.py.
"""

from __future__ import annotations

import math

from ..common.checks import cd_check, min_check, ratio_check
from ..common.cover import min_clear_spacing_mm
from ..common.development import ld_general, ldh
from ..common.materials import Materials
from ..common.phi import PHI_BEARING
from ..common.rebar import bar
from ..types import Check
from .inputs import (
    BandLayout,
    Column,
    ColumnShape,
    DirectionBars,
    DirectionLayout,
    FootingGeometry,
    FootingReinforcement,
)


def layer_depths_mm(g: FootingGeometry, r: FootingReinforcement, cover_mm: float) -> tuple[float, float]:
    """(d_x, d_y): d de las barras paralelas a x y a y según cuál va abajo."""
    h = g.h_m * 1e3
    dbx, dby = bar(r.x.bar).db_mm, bar(r.y.bar).db_mm
    if r.bottom == "x":
        return h - cover_mm - dbx / 2, h - cover_mm - dbx - dby / 2
    return h - cover_mm - dby - dbx / 2, h - cover_mm - dby / 2


def band_geometry(g: FootingGeometry, direction: str) -> tuple[float, float, float, float]:
    """(ancho de banda, centro, ancho libre a cada lado) en m, en el eje de reparto de las barras."""
    if direction == "x":  # barras paralelas a x repartidas en y (L)
        W, wb, c0 = g.L_m, g.B_m, g.col_y_m
    else:
        W, wb, c0 = g.B_m, g.L_m, g.col_x_m
    center = min(max(c0, -W / 2 + wb / 2), W / 2 - wb / 2)
    w1 = center - wb / 2 + W / 2
    w2 = W / 2 - (center + wb / 2)
    return wb, center, w1, w2


def direction_layout(g: FootingGeometry, db: DirectionBars, direction: str, d_mm: float, cover_mm: float
                     ) -> DirectionLayout:
    b = bar(db.bar)
    W = (g.L_m if direction == "x" else g.B_m) * 1e3
    length = (g.B_m if direction == "x" else g.L_m) - 2 * cover_mm / 1e3
    if db.hooked:
        length += 2 * 12 * b.db_mm / 1e3  # C.7.1.2: extensión 12db del gancho de 90°
    if db.n_band is None:
        s = (W - 2 * cover_mm - b.db_mm) / (db.n - 1)
        return DirectionLayout(direction, d_mm, s, None, None, length, db.hooked)
    wb, center, w1, w2 = band_geometry(g, direction)
    s_band = wb * 1e3 / db.n_band
    n_out = db.n - db.n_band
    s_out = 0.0
    if w1 + w2 > 1e-9:
        n1 = round(n_out * w1 / (w1 + w2))
        n2 = n_out - n1
        for w, n in ((w1, n1), (w2, n2)):
            if w * 1e3 > cover_mm + 1e-6:
                s_out = max(s_out, (w * 1e3 - cover_mm) / n if n > 0 else math.inf)
    return DirectionLayout(direction, d_mm, s_band, s_out, BandLayout(wb, center, db.n_band), length, db.hooked)


def spacing_checks(lay: DirectionLayout, db: DirectionBars, g: FootingGeometry, agg_mm: float) -> list[Check]:
    b = bar(db.bar)
    s_max = min(3 * g.h_m * 1e3, 450.0)
    s = max(lay.spacing_mm, lay.spacing_outside_mm or 0.0)
    s_min_c = min(lay.spacing_mm, lay.spacing_outside_mm or math.inf)
    D = lay.direction.upper()
    clear_min = min_clear_spacing_mm(b, agg_mm)
    return [
        ratio_check(f"FTG-SMAX-{D}", "C.10.5.4", f"Separación máxima (barras paralelas a {lay.direction})",
                    s / s_max, 1.0, unit="mm",
                    equation=f"s = {s:.0f} mm ≤ min(3h, 450) = {s_max:.0f} mm"),
        min_check(f"FTG-SMIN-{D}", "C.7.6.1", f"Separación libre mínima (barras paralelas a {lay.direction})",
                  s_min_c - b.db_mm, clear_min, unit="mm",
                  equation=f"s − db = {s_min_c:.0f} − {b.db_mm:.1f} ≥ {clear_min:.1f} mm"),
    ]


def cantilevers_m(g: FootingGeometry, col: Column, direction: str) -> tuple[float, float]:
    cx, cy = col.eq_dims
    if direction == "x":
        return g.col_x_m - cx / 2 + g.B_m / 2, g.B_m / 2 - g.col_x_m - cx / 2
    return g.col_y_m - cy / 2 + g.L_m / 2, g.L_m / 2 - g.col_y_m - cy / 2


def development_required(db: DirectionBars, lay: DirectionLayout, mat: Materials, cover_mm: float,
                         bottom: bool, other_db_mm: float) -> tuple[float, str]:
    b = bar(db.bar)
    if db.hooked:
        c = ldh(b, mat, side_cover_ok=cover_mm >= 65.0)
        return c.value, c.equation + " (C.12.5, gancho 90°)"
    to_face = cover_mm + b.db_mm / 2 + (0.0 if bottom else other_db_mm)
    cb = min(to_face, lay.spacing_mm / 2)
    c = ld_general(b, mat, cb_mm=cb, ktr_mm=0.0, top=False)
    return c.value, f"cb = min({to_face:.0f}, s/2 = {lay.spacing_mm / 2:.0f}) = {cb:.0f} mm; " + c.equation


def development_check(g: FootingGeometry, col: Column, db: DirectionBars, lay: DirectionLayout,
                      mat: Materials, cover_mm: float, bottom: bool, other_db_mm: float) -> Check:
    req, eq = development_required(db, lay, mat, cover_mm, bottom, other_db_mm)
    lens = [lc for lc in cantilevers_m(g, col, lay.direction) if lc > 1e-3]
    avail = min(lens) * 1e3 - cover_mm if lens else math.inf
    D = lay.direction.upper()
    kind = "con gancho" if db.hooked else "recta"
    return min_check(
        f"FTG-LD-{D}", "C.15.6, " + ("C.12.5" if db.hooked else "C.12.2.3"),
        f"Desarrollo {kind} desde la cara de la columna (barras paralelas a {lay.direction})",
        avail, req, unit="mm",
        equation=f"Disponible = voladizo − rec = {avail:.0f} mm ≥ {'ldh' if db.hooked else 'ld'} = {req:.0f} mm; {eq}",
        note="Sin reducción por exceso de refuerzo (C.12.2.5).",
    )


def dmin_check(d_x: float, d_y: float) -> Check:
    d = min(d_x, d_y)
    return min_check("FTG-DMIN", "C.15.7", "Altura sobre el refuerzo inferior ≥ 150 mm", d, 150.0, unit="mm",
                     equation=f"d = min({d_x:.0f}, {d_y:.0f}) = {d:.0f} mm ≥ 150 mm")


def bearing_capacity_kN(g: FootingGeometry, col: Column, mat: Materials) -> tuple[float, str]:
    """φBn = min(columna, zapata con √(A2/A1) ≤ 2) — C.10.14.1, C.15.8.1.1."""
    A1 = col.area_m2
    bx, by = col.dims
    dists = (g.col_x_m - bx / 2 + g.B_m / 2, g.B_m / 2 - g.col_x_m - bx / 2,
             g.col_y_m - by / 2 + g.L_m / 2, g.L_m / 2 - g.col_y_m - by / 2)
    e = max(0.0, min(min(dists), 2 * g.h_m))  # tronco de pirámide con pendiente 1V:2H
    if col.shape == ColumnShape.CIRCULAR:
        A2 = math.pi * (bx / 2 + e) ** 2
    else:
        A2 = (bx + 2 * e) * (by + 2 * e)
    k = min(math.sqrt(A2 / A1), 2.0)
    fc_col = col.fc_MPa or mat.fc_MPa
    phi_ftg = PHI_BEARING * 0.85 * mat.fc_MPa * A1 * k * 1e3
    phi_col = PHI_BEARING * 0.85 * fc_col * A1 * 1e3
    eq = (f"A1 = {A1:.4f} m², A2 = {A2:.4f} m², √(A2/A1) = {k:.2f} (≤ 2); "
          f"zapata: 0.65·0.85·{mat.fc_MPa:.0f}·A1·{k:.2f} = {phi_ftg:.0f} kN; "
          f"columna: 0.65·0.85·{fc_col:.0f}·A1 = {phi_col:.0f} kN")
    return min(phi_ftg, phi_col), eq


def bearing_check(Pu: float, g: FootingGeometry, col: Column, mat: Materials, combo: str, umbral: float) -> Check:
    phiBn, eq = bearing_capacity_kN(g, col, mat)
    return cd_check("FTG-BEAR", "C.15.8.1.1, C.10.14.1, C.9.3.2.4", "Aplastamiento en la unión columna-zapata",
                    phiBn, max(Pu, 0.0), umbral=umbral, unit="kN", combo=combo,
                    equation=f"Pu = {Pu:.1f} kN; φBn = {eq}")
