"""Flexión de zapatas — NSR-10 C.15.4.2, C.15.4.4, C.10.2, C.10.5.4, C.7.12.2.1.

Momento en la cara de la columna (C.15.4.2(a); circular ⇒ cuadrado equivalente, C.15.3)
integrando el campo de presión mayorado en cada voladizo, en ambas direcciones; se toma el
mayor de los dos lados. Peralte: d de la ZAPATA en la capa correspondiente (no el
"hd = h_pedestal − 0.075" de ARCO).

Refuerzo mínimo de zapatas de espesor uniforme: C.10.5.4 ⇒ C.7.12.2.1 (0.0018·b·h con
fy = 420) sobre la sección bruta, colocado en la parrilla inferior; s ≤ min(3h, 450 mm).
Banda C.15.4.4.2 en la dirección corta: γs·As en un ancho igual al lado corto, centrado en
la columna, γs = 2/(β + 1).
"""

from __future__ import annotations

from ..common.checks import cd_check, min_check
from ..common.flexure import as_required_rect, phi_mn_rect, rho_temperature
from ..common.materials import Materials
from ..types import Check
from .inputs import Column, FootingGeometry
from .soil import PressureField


def face_moments(fld: PressureField, g: FootingGeometry, col: Column, direction: str) -> tuple[float, float]:
    """(Mu−, Mu+) en kN·m en las caras de la columna para voladizos en `direction`."""
    cx, cy = col.eq_dims
    B2, L2 = g.B_m / 2, g.L_m / 2
    if direction == "x":
        xp, xn = g.col_x_m + cx / 2, g.col_x_m - cx / 2
        F, Fx, _ = fld.integrate(xp, B2, -L2, L2) if xp < B2 else (0.0, 0.0, 0.0)
        mp = Fx - xp * F
        F, Fx, _ = fld.integrate(-B2, xn, -L2, L2) if xn > -B2 else (0.0, 0.0, 0.0)
        mn = xn * F - Fx
    else:
        yp, yn = g.col_y_m + cy / 2, g.col_y_m - cy / 2
        F, _, Fy = fld.integrate(-B2, B2, yp, L2) if yp < L2 else (0.0, 0.0, 0.0)
        mp = Fy - yp * F
        F, _, Fy = fld.integrate(-B2, B2, -L2, yn) if yn > -L2 else (0.0, 0.0, 0.0)
        mn = yn * F - Fy
    return max(mn, 0.0), max(mp, 0.0)


def width_for(g: FootingGeometry, direction: str) -> float:
    """Ancho de la sección que resiste los voladizos en `direction` (m)."""
    return g.L_m if direction == "x" else g.B_m


def as_min_mm2(g: FootingGeometry, direction: str, mat: Materials) -> tuple[float, str]:
    rho = rho_temperature(mat.fy_MPa)
    b = width_for(g, direction) * 1e3
    h = g.h_m * 1e3
    return rho * b * h, f"As,min = {rho:.4f}·b·h = {rho:.4f}·{b:.0f}·{h:.0f} = {rho * b * h:.0f} mm²"


def as_required_mm2(Mu: float, g: FootingGeometry, direction: str, d_mm: float, mat: Materials) -> float:
    if Mu <= 0:
        return 0.0
    return as_required_rect(Mu, width_for(g, direction) * 1e3, d_mm, mat).value


def flexure_check(Mu: float, As: float, g: FootingGeometry, direction: str, d_mm: float, mat: Materials,
                  combo: str, umbral: float) -> Check:
    b = width_for(g, direction) * 1e3
    cap = phi_mn_rect(As, b, d_mm, mat)
    return cd_check(
        f"FTG-FLEX-{direction.upper()}", "C.15.4.2, C.10.2, C.9.3.2",
        f"Flexión en la cara de la columna (barras paralelas a {direction})",
        cap.value, Mu, umbral=umbral, unit="kN·m", combo=combo,
        equation=f"Mu = {Mu:.1f} kN·m; b = {b:.0f} mm, d = {d_mm:.0f} mm, As = {As:.0f} mm²; {cap.equation}",
    )


def as_min_check(As: float, g: FootingGeometry, direction: str, mat: Materials) -> Check:
    req, eq = as_min_mm2(g, direction, mat)
    return min_check(
        f"FTG-ASMIN-{direction.upper()}", "C.10.5.4, C.7.12.2.1",
        f"Refuerzo mínimo (barras paralelas a {direction})", As, req, unit="mm²",
        equation=f"{eq}; As,prov = {As:.0f} mm²",
    )


def band_factor(g: FootingGeometry) -> float:
    """γs = 2/(β+1), β = lado largo/lado corto (C.15.4.4.2)."""
    beta = max(g.B_m, g.L_m) / min(g.B_m, g.L_m)
    return 2.0 / (beta + 1.0)


def short_direction(g: FootingGeometry) -> str | None:
    """Dirección de las barras cortas (paralelas al lado corto) o None si es cuadrada."""
    if abs(g.B_m - g.L_m) < 1e-9:
        return None
    return "x" if g.B_m < g.L_m else "y"


def band_check(As_band: float, As_total_req: float, g: FootingGeometry, direction: str) -> Check:
    gs = band_factor(g)
    req = gs * As_total_req
    return min_check(
        "FTG-BAND", "C.15.4.4.2",
        f"Refuerzo en la banda central de ancho = lado corto (barras paralelas a {direction})",
        As_band, req, unit="mm²",
        equation=(f"β = {max(g.B_m, g.L_m) / min(g.B_m, g.L_m):.3f}; γs = 2/(β+1) = {gs:.3f}; "
                  f"As,banda ≥ γs·As,req = {gs:.3f}·{As_total_req:.0f} = {req:.0f} mm²; "
                  f"provisto {As_band:.0f} mm²"),
    )
