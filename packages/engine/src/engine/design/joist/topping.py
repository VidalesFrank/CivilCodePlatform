"""Loseta de losas nervadas: refuerzo de retracción y temperatura y flexión entre nervios.

- C.8.13.6.2 / C.7.12.2.1: As ≥ ρ_ret·1000·tf por metro en CADA dirección; s ≤ min(5tf, 450).
- Flexión de la loseta entre nervios: **[método clásico]** franja continua sobre los nervios,
  Mu = wu·sw²/12 por metro, refuerzo a media altura (d = tf/2). No es fórmula de NSR-10; es la
  verificación tradicional de la loseta como losa en una dirección apoyada en las almas.
ARCO no tenía nada de esto.
"""

from __future__ import annotations

from ..common.checks import cd_check, min_check, ratio_check
from ..common.flexure import phi_mn_rect
from ..common.materials import Materials
from ..common.rebar import Bar
from ..slab.strips import BarSpacing, as_temperature_per_m, s_max_temperature, select_bar_spacing
from ..slab.twoway import factored_load
from ..types import Check
from .inputs import RibSection

GAMMA_RC = 24.0  # kN/m³, NSR-10 B.3 (Tabla B.3.2-1)


def topping_mu_kNm_per_m(sec: RibSection, qD_super: float, qL: float) -> tuple[float, str, float]:
    """(Mu, combo, wu) de la loseta: wu = max(1.4D, 1.2D+1.6L), D = γ·tf + D_sobre."""
    qD = GAMMA_RC * sec.tf_m + qD_super
    wu, combo = factored_load(qD, qL)
    sw = sec.clear_spacing_m
    return wu * sw**2 / 12.0, combo, wu


def topping_checks(sec: RibSection, mat: Materials, lay: BarSpacing | None, loads: tuple[float, float] | None,
                   umbral: float) -> tuple[list[Check], list[str]]:
    tf = sec.tf_m * 1e3
    checks: list[Check] = []
    warns: list[str] = []
    ast = as_temperature_per_m(tf, mat.fy_MPa)
    smax = s_max_temperature(tf)
    prov = lay.area_per_m if lay else 0.0
    checks.append(min_check("joist.topping.temp", "C.8.13.6.2, C.7.12.2.1",
                            "Refuerzo de retracción y temperatura de la loseta (cada dirección)",
                            prov, ast.value, unit="mm²/m",
                            equation=f"{lay.label if lay else 'sin refuerzo'} = {prov:.0f} ≥ {ast.equation} = {ast.value:.0f} mm²/m"))
    if lay:
        checks.append(ratio_check("joist.topping.s_max", "C.7.12.2.2", "Separación del refuerzo de la loseta",
                                  lay.s_mm / smax.value, 1.0,
                                  equation=f"s = {lay.s_mm:.0f}; {smax.equation} = {smax.value:.0f} mm"))
    if loads is None:
        warns.append("Flexión de la loseta entre nervios no verificada: faltan cargas superficiales (topping_loads)")
        return checks, warns
    Mu, combo, wu = topping_mu_kNm_per_m(sec, *loads)
    cap = phi_mn_rect(prov, 1000.0, tf / 2.0, mat).value if prov > 0 else 0.0
    checks.append(cd_check("joist.topping.flex", "[método clásico] loseta continua sobre nervios; C.10.2",
                           "Flexión de la loseta entre nervios (Mu = wu·sw²/12, d = tf/2)", cap, Mu,
                           umbral=umbral, unit="kN·m/m", combo=combo,
                           equation=f"Mu = {wu:.2f}·{sec.clear_spacing_m:.3f}²/12 = {Mu:.3f}; φMn = {cap:.3f} kN·m/m"))
    return checks, warns


def design_topping(sec: RibSection, mat: Materials, loads: tuple[float, float] | None,
                   candidates: tuple[Bar, ...], s_max_extra_mm: float | None = None) -> BarSpacing:
    tf = sec.tf_m * 1e3
    need = as_temperature_per_m(tf, mat.fy_MPa).value
    if loads is not None:
        Mu, _, _ = topping_mu_kNm_per_m(sec, *loads)
        # As por flexión (d = tf/2), iterando con φMn real
        As = need
        while phi_mn_rect(As, 1000.0, tf / 2.0, mat).value < Mu and As < 0.02 * 1000 * tf:
            As *= 1.02
        need = max(need, As)
    smax = s_max_temperature(tf).value
    if s_max_extra_mm is not None:
        smax = min(smax, s_max_extra_mm)
    return select_bar_spacing(need, smax, candidates)
