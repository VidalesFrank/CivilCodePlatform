"""Cortante en una dirección — NSR-10 C.15.5.2, C.11.1.3.1, C.11.2.1.1.

Sección crítica a d de la cara de la columna (circular ⇒ cuadrado equivalente, C.15.3),
en AMBAS direcciones y a ambos lados; Vu = ∫q en el voladizo más allá de la sección,
sobre todo el ancho (campo de presión real). CivilCode solo revisaba la dirección x.
"""

from __future__ import annotations

from ..common.checks import cd_check
from ..common.materials import Materials
from ..common.phi import PHI_SHEAR
from ..common.shear import vc_simple
from ..types import Check
from .inputs import Column, FootingGeometry
from .soil import PressureField


def one_way_shears(fld: PressureField, g: FootingGeometry, col: Column, d: float, direction: str
                   ) -> tuple[float, float]:
    """(Vu−, Vu+) en kN para las secciones a d de las caras en la dirección indicada."""
    cx, cy = col.eq_dims
    B2, L2 = g.B_m / 2, g.L_m / 2
    if direction == "x":
        xs_p, xs_n = g.col_x_m + cx / 2 + d, g.col_x_m - cx / 2 - d
        vp = fld.integrate(xs_p, B2, -L2, L2)[0] if xs_p < B2 else 0.0
        vn = fld.integrate(-B2, xs_n, -L2, L2)[0] if xs_n > -B2 else 0.0
    else:
        ys_p, ys_n = g.col_y_m + cy / 2 + d, g.col_y_m - cy / 2 - d
        vp = fld.integrate(-B2, B2, ys_p, L2)[0] if ys_p < L2 else 0.0
        vn = fld.integrate(-B2, B2, -L2, ys_n)[0] if ys_n > -L2 else 0.0
    return vn, vp


def one_way_check(fld: PressureField, g: FootingGeometry, col: Column, mat: Materials, d: float,
                  direction: str, combo: str, umbral: float) -> Check:
    """direction = "x": voladizos en x, sección de ancho L; "y": voladizos en y, ancho B."""
    vn, vp = one_way_shears(fld, g, col, d, direction)
    Vu = max(vn, vp)
    side = ("+" if vp >= vn else "−") + direction
    width = g.L_m if direction == "x" else g.B_m
    vc = vc_simple(width * 1e3, d * 1e3, mat)
    phivc = PHI_SHEAR * vc.value
    if Vu > 1e-9:
        eq = (f"Vu({side}) = ∫q más allá de la sección = {Vu:.1f} kN (−: {vn:.1f}, +: {vp:.1f}); "
              f"φVc = {PHI_SHEAR}·{vc.equation} = {phivc:.1f} kN")
    else:
        Vu, eq = 0.0, "La sección crítica cae fuera de la zapata o sin presión: no aplica"
    return cd_check(
        f"FTG-V1-{direction.upper()}", "C.15.5.2, C.11.1.3.1, C.11.2.1.1",
        f"Cortante en una dirección a d de la cara (voladizos en {direction})",
        phivc, Vu, umbral=umbral, unit="kN", combo=combo, equation=eq,
    )
