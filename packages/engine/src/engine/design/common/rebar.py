"""Catálogo único de barras corrugadas — NSR-10 C.3.5 (designación en octavos de pulgada).

Decisión 2026-12-14: áreas nominales de la tabla NSR (enteras, como el código de
ARCO), completadas con #9, #11 y #14. Una barra desconocida LANZA error: nunca
devuelve 0 (bug A2 de ARCO: `AreaRefuerzo("#9") = 0`).
"""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True, order=True)
class Bar:
    number: int  # designación #N
    db_mm: float
    area_mm2: float

    @property
    def label(self) -> str:
        return f"#{self.number}"

    @property
    def weight_kg_m(self) -> float:
        return self.area_mm2 * 1e-6 * 7850.0


BARS: dict[str, Bar] = {
    b.label: b
    for b in (
        Bar(2, 6.4, 32),
        Bar(3, 9.5, 71),
        Bar(4, 12.7, 129),
        Bar(5, 15.9, 199),
        Bar(6, 19.1, 284),
        Bar(7, 22.2, 387),
        Bar(8, 25.4, 510),
        Bar(9, 28.7, 645),
        Bar(10, 32.3, 819),
        Bar(11, 35.8, 1006),
        Bar(14, 43.0, 1452),
    )
}

_LABEL_RE = re.compile(r"^\s*(?:#|N[°ºo]?\s*)?(\d{1,2})\s*$", re.IGNORECASE)


def bar(label: str | int) -> Bar:
    """Devuelve la barra por designación ('#5', '5', 5, 'N5'). Error si no existe."""
    if isinstance(label, int):
        key = f"#{label}"
    else:
        m = _LABEL_RE.match(label)
        if not m:
            raise KeyError(f"Designación de barra no reconocida: {label!r}")
        key = f"#{int(m.group(1))}"
    try:
        return BARS[key]
    except KeyError:
        raise KeyError(f"Barra {key} no está en el catálogo NSR-10 C.3.5") from None


def bars(allowed: tuple[str, ...] | None = None) -> tuple[Bar, ...]:
    """Barras permitidas, ordenadas de menor a mayor."""
    if allowed is None:
        return tuple(sorted(BARS.values()))
    return tuple(sorted(bar(lbl) for lbl in allowed))


def area_of(layout: dict[str, int]) -> float:
    """Área total (mm²) de un conjunto {'#5': 3, '#6': 2}."""
    return sum(bar(lbl).area_mm2 * n for lbl, n in layout.items())
