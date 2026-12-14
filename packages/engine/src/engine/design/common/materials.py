"""Materiales de diseño — NSR-10 C.8.5, C.8.6, C.10.2.7.3, C.12.1.2."""

from __future__ import annotations

import math
from dataclasses import dataclass

ES_MPA = 200_000.0  # C.8.5.2
EPS_CU = 0.003  # C.10.2.3
SQRT_FC_MAX = 25.0 / 3.0  # √f'c ≤ 8.3 MPa (C.11.1.2, C.12.1.2)


@dataclass(frozen=True)
class Materials:
    fc_MPa: float
    fy_MPa: float = 420.0
    fyt_MPa: float | None = None  # refuerzo transversal; None = fy
    Es_MPa: float = ES_MPA
    lambda_: float = 1.0  # 1.0 normal, 0.75 liviano (C.8.6.1)

    def __post_init__(self) -> None:
        if not 10.0 <= self.fc_MPa <= 100.0:
            raise ValueError(f"f'c fuera de rango: {self.fc_MPa} MPa")
        if not 200.0 <= self.fy_MPa <= 700.0:
            raise ValueError(f"fy fuera de rango: {self.fy_MPa} MPa")
        if not 0.75 <= self.lambda_ <= 1.0:
            raise ValueError("λ debe estar entre 0.75 y 1.0")

    @property
    def fyt(self) -> float:
        return self.fyt_MPa if self.fyt_MPa is not None else self.fy_MPa

    @property
    def Ec_MPa(self) -> float:
        """C.8.5.1: Ec = 4700·√f'c (concreto de peso normal)."""
        return 4700.0 * math.sqrt(self.fc_MPa)

    @property
    def sqrt_fc(self) -> float:
        """√f'c con el tope de 8.3 MPa de C.11.1.2 / C.12.1.2."""
        return min(math.sqrt(self.fc_MPa), SQRT_FC_MAX)

    @property
    def eps_y(self) -> float:
        return self.fy_MPa / self.Es_MPa

    @property
    def beta1(self) -> float:
        return beta1(self.fc_MPa)

    @property
    def fr_MPa(self) -> float:
        """Módulo de ruptura C.9.5.2.3: fr = 0.62·λ·√f'c."""
        return 0.62 * self.lambda_ * math.sqrt(self.fc_MPa)


def beta1(fc_MPa: float) -> float:
    """C.10.2.7.3: 0.85 hasta 28 MPa; −0.05 por cada 7 MPa; mínimo 0.65."""
    return max(0.65, min(0.85, 0.85 - 0.05 * (fc_MPa - 28.0) / 7.0))
