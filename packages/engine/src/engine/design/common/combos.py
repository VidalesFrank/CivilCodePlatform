"""Combinaciones de carga para diseño por resistencia — NSR-10 B.2.4.2 y A.3.6.3.

E son las fuerzas sísmicas reducidas (Fs/R). La regla 100/30 (A.3.6.3) combina el
100 % del sismo en una dirección con el 30 % en la ortogonal, con todos los signos.
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Combo:
    name: str
    factors: dict[str, float] = field(hash=False)
    seismic: bool = False
    clause: str = ""

    def apply(self, cases: dict[str, float]) -> float:
        """Combina valores escalares por caso de carga (casos ausentes = 0)."""
        return sum(f * cases.get(c, 0.0) for c, f in self.factors.items())


def nsr10_strength_combos(
    *,
    has_live_roof: bool = False,
    has_wind: bool = False,
    seismic: bool = True,
    orthogonal_100_30: bool = True,
    live_factor_seismic: float = 1.0,
) -> list[Combo]:
    """Genera las combinaciones B.2.4.2 para los casos D, L, Lr, W, Ex, Ey.

    live_factor_seismic: B.2.4.2 permite 0.5·L en (5) cuando L ≤ 4.8 kN/m² salvo garajes y
    zonas de reunión pública (nota B.2.4.2). Por defecto 1.0 (conservador).
    """
    out: list[Combo] = [Combo("1.4D", {"D": 1.4}, clause="B.2.4-1")]
    lr = {"Lr": 0.5} if has_live_roof else {}
    out.append(Combo("1.2D+1.6L" + ("+0.5Lr" if lr else ""), {"D": 1.2, "L": 1.6, **lr}, clause="B.2.4-2"))
    if has_live_roof:
        out.append(Combo("1.2D+1.6Lr+1.0L", {"D": 1.2, "Lr": 1.6, "L": 1.0}, clause="B.2.4-3"))
    if has_wind:
        out.append(Combo("1.2D+1.6Lr+0.8W", {"D": 1.2, "Lr": 1.6, "W": 0.8}, clause="B.2.4-3"))
        out.append(Combo("1.2D+1.6W+1.0L" + ("+0.5Lr" if lr else ""), {"D": 1.2, "W": 1.6, "L": 1.0, **lr}, clause="B.2.4-4"))
        out.append(Combo("0.9D+1.6W", {"D": 0.9, "W": 1.6}, clause="B.2.4-6"))
    if seismic:
        for ex, ey in _seismic_pairs(orthogonal_100_30):
            e = {k: v for k, v in (("Ex", ex), ("Ey", ey)) if v}
            tag = "".join(f"{v:+.1f}{k}" for k, v in e.items())
            out.append(Combo(f"1.2D+{live_factor_seismic:.1f}L{tag}",
                             {"D": 1.2, "L": live_factor_seismic, **e}, seismic=True, clause="B.2.4-5, A.3.6.3"))
            out.append(Combo(f"0.9D{tag}", {"D": 0.9, **e}, seismic=True, clause="B.2.4-7, A.3.6.3"))
    return out


def _seismic_pairs(orthogonal: bool) -> list[tuple[float, float]]:
    if not orthogonal:
        return [(1.0, 0.0), (-1.0, 0.0), (0.0, 1.0), (0.0, -1.0)]
    pairs = []
    for main, other in ((1.0, 0.3), (0.3, 1.0)):
        for sx, sy in itertools.product((1, -1), repeat=2):
            pairs.append((sx * main, sy * other))
    return pairs
