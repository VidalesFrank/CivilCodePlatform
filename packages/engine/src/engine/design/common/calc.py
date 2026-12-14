"""Resultado de cálculo con trazabilidad para la memoria."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Calc:
    value: float
    unit: str
    clause: str
    equation: str

    def __float__(self) -> float:
        return float(self.value)

    def __str__(self) -> str:
        return f"{self.equation} = {self.value:.4g} {self.unit} ({self.clause})"
