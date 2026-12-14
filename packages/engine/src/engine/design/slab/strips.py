"""Refuerzo distribuido "barra @ s" para losas y escaleras (por metro de ancho).

Compartido por `slab`, `stair` y la loseta de `joist` (propuesta para
`engine.design.common.bar_spacing`). Corrección frente a ARCO: `s = A_b·b/As` vale para
cualquier ancho de franja `b` (ARCO suponía b = 1 m).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from ..common.calc import Calc
from ..common.flexure import rho_temperature
from ..common.rebar import Bar, bar

S_STEP_MM = 10.0  # separaciones redondeadas hacia abajo a múltiplos de 10 mm
S_MIN_MM = 100.0  # [EMPRESA] separación mínima práctica entre barras de losa


@dataclass(frozen=True)
class BarSpacing:
    """Una capa de barras `#N @ s` (s en mm, centro a centro)."""

    bar: str
    s_mm: float

    @property
    def area_per_m(self) -> float:
        """mm²/m."""
        return bar(self.bar).area_mm2 * 1000.0 / self.s_mm

    def area_in(self, width_mm: float) -> float:
        return self.area_per_m * width_mm / 1000.0

    @property
    def label(self) -> str:
        return f"{self.bar} @ {self.s_mm:.0f} mm"


def as_temperature_per_m(h_mm: float, fy_MPa: float) -> Calc:
    """C.7.12.2.1: As,ret = ρ·b·h con b = 1000 mm (sobre el área BRUTA)."""
    rho = rho_temperature(fy_MPa)
    val = rho * 1000.0 * h_mm
    return Calc(val, "mm²/m", "C.7.12.2.1", f"As = {rho:.4f}·1000·{h_mm:.0f}")


def s_max_temperature(h_mm: float) -> Calc:
    """C.7.12.2.2: s ≤ min(5h, 450 mm)."""
    return Calc(min(5.0 * h_mm, 450.0), "mm", "C.7.12.2.2", f"s ≤ min(5·{h_mm:.0f}, 450)")


def s_max_flexure_one_way(h_mm: float) -> Calc:
    """C.7.6.5: refuerzo principal de losas y muros, s ≤ min(3h, 450 mm)."""
    return Calc(min(3.0 * h_mm, 450.0), "mm", "C.7.6.5", f"s ≤ min(3·{h_mm:.0f}, 450)")


def s_max_flexure_two_way(h_mm: float) -> Calc:
    """C.13.3.2: losas en dos direcciones, secciones críticas: s ≤ min(2h, 450 mm)."""
    return Calc(min(2.0 * h_mm, 450.0), "mm", "C.13.3.2", f"s ≤ min(2·{h_mm:.0f}, 450)")


def select_bar_spacing(As_req_per_m: float, s_max_mm: float, candidates: tuple[Bar, ...], *,
                       s_min_mm: float = S_MIN_MM, step_mm: float = S_STEP_MM) -> BarSpacing:
    """Barra @ s de MENOR área por metro con As ≥ As_req y s ≤ s_max.

    Determinista: empate en área → mayor separación → barra menor. Lanza ValueError si
    ninguna barra cabe con s ≥ s_min (hay que aumentar espesor o usar barras mayores).
    """
    best: tuple[float, float, int, BarSpacing] | None = None
    for b in candidates:
        s_req = b.area_mm2 * 1000.0 / As_req_per_m if As_req_per_m > 0 else math.inf
        s = min(s_req, s_max_mm)
        s = math.floor(s / step_mm + 1e-9) * step_mm
        if s < s_min_mm - 1e-9:
            continue
        lay = BarSpacing(b.label, s)
        key = (round(lay.area_per_m, 6), -s, b.number, lay)
        if best is None or key[:3] < best[:3]:
            best = key
    if best is None:
        raise ValueError(
            f"Ninguna barra de {[b.label for b in candidates]} da As = {As_req_per_m:.0f} mm²/m "
            f"con s ≥ {s_min_mm:.0f} mm: aumentar el espesor"
        )
    return best[3]
