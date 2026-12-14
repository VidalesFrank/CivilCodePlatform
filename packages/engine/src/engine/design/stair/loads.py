"""Cargas de escaleras por unidad de longitud HORIZONTAL y ancho de diseño b (kN/m).

Corrección frente a ARCO (bug 🐞 §3.3.2 de la metodología): se incluye el peso de los
PELDAÑOS (triángulos de concreto, γ·R/2 por m² horizontal). ARCO lo omitía.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..types import TraceStep
from .inputs import StairInput


@dataclass(frozen=True)
class Segment:
    """Tramo de carga uniforme sobre la proyección horizontal [x0, x1] (m)."""

    name: str
    x0: float
    x1: float
    D: float  # kN/m (servicio, muerta)
    L: float  # kN/m (servicio, viva)

    @property
    def length(self) -> float:
        return self.x1 - self.x0


@dataclass(frozen=True)
class FlightLoads:
    waist: float  # kN/m² horizontal
    steps: float
    finish: float

    @property
    def D(self) -> float:
        return self.waist + self.steps + self.finish


def flight_dead_kN_m2(inp: StairInput, h_m: float) -> FlightLoads:
    g, ld = inp.geometry, inp.loads
    waist = ld.gamma_kN_m3 * h_m / g.cos_theta  # losa inclinada proyectada
    steps = ld.gamma_kN_m3 * g.riser_m / 2.0  # peldaños (ARCO lo omitía)
    k = (g.tread_m + g.riser_m) / g.tread_m if ld.finish_on_riser else 1.0
    return FlightLoads(waist, steps, ld.finish_kN_m2 * k)


def segments(inp: StairInput, h_m: float) -> tuple[list[Segment], list[TraceStep]]:
    g, ld = inp.geometry, inp.loads
    b = g.b_m
    fl = flight_dead_kN_m2(inp, h_m)
    D_land = ld.gamma_kN_m3 * h_m + ld.finish_kN_m2
    segs: list[Segment] = []
    x = 0.0
    if g.landing_bottom_m > 0:
        segs.append(Segment("descanso inferior", x, x + g.landing_bottom_m, D_land * b, ld.live_kN_m2 * b))
        x += g.landing_bottom_m
    segs.append(Segment("tramo inclinado", x, x + g.flight, fl.D * b, ld.live_kN_m2 * b))
    x += g.flight
    if g.landing_top_m > 0:
        segs.append(Segment("descanso superior", x, x + g.landing_top_m, D_land * b, ld.live_kN_m2 * b))
    fin = "×(T+R)/T [EMPRESA E8]" if ld.finish_on_riser else ""
    trace = [
        TraceStep("Peso unitario del concreto", "B.3.2", f"γ = {ld.gamma_kN_m3:.1f} kN/m³", ""),
        TraceStep(
            "Carga muerta del tramo inclinado (proyección horizontal)", "B.3.2",
            f"γh/cosθ + γR/2 + acabado{fin} = {ld.gamma_kN_m3:.1f}·{h_m:.3f}/{g.cos_theta:.4f} + "
            f"{ld.gamma_kN_m3:.1f}·{g.riser_m:.3f}/2 + {fl.finish:.3f}",
            f"{fl.waist:.3f} + {fl.steps:.3f} (peldaños) + {fl.finish:.3f} = {fl.D:.3f} kN/m²",
        ),
        TraceStep("Carga muerta del descanso", "B.3.2",
                  f"γh + acabado = {ld.gamma_kN_m3:.1f}·{h_m:.3f} + {ld.finish_kN_m2:.2f}", f"{D_land:.3f} kN/m²"),
        TraceStep("Carga viva", "B.4.2.1", f"L = {ld.live_kN_m2:.2f} kN/m² (dato del proyecto)", ""),
    ]
    return segs, trace


COMBOS: tuple[tuple[str, float, float], ...] = (("1.4D", 1.4, 0.0), ("1.2D+1.6L", 1.2, 1.6))
"""B.2.4.2 (Ec. B.2.4-1 y B.2.4-2): combinaciones de gravedad."""
