"""Recubrimientos (NSR-10 C.7.7.1) y altura efectiva.

En ARCO "recubrimiento" casi siempre era cara→centroide del refuerzo. Aquí se separa:
`clear_cover_mm` es el recubrimiento libre normativo y `d` se calcula.
"""

from __future__ import annotations

from enum import StrEnum

from .rebar import Bar


class Exposure(StrEnum):
    CAST_AGAINST_EARTH = "cast_against_earth"  # vaciado contra el suelo
    EXPOSED = "exposed"  # expuesto a suelo o intemperie
    INTERIOR = "interior"  # no expuesto


class Member(StrEnum):
    BEAM_COLUMN = "beam_column"
    SLAB_WALL_JOIST = "slab_wall_joist"
    SHELL = "shell"


def min_clear_cover_mm(exposure: Exposure, member: Member, b: Bar) -> float:
    """C.7.7.1 — concreto vaciado en sitio (no presforzado)."""
    if exposure == Exposure.CAST_AGAINST_EARTH:
        return 75.0
    if exposure == Exposure.EXPOSED:
        return 50.0 if b.number >= 6 else 40.0
    if member == Member.BEAM_COLUMN:
        return 40.0
    if member == Member.SHELL:
        return 20.0 if b.number <= 5 else max(b.db_mm, 20.0)
    return 40.0 if b.number >= 14 else 20.0


def effective_depth_mm(h_mm: float, clear_cover_mm: float, main: Bar, tie: Bar | None = None,
                       layers_gap_mm: float = 0.0) -> float:
    """d = h − rec libre − d_estribo − db/2 (− separación adicional si hay más de una capa)."""
    d_tie = tie.db_mm if tie else 0.0
    return h_mm - clear_cover_mm - d_tie - main.db_mm / 2.0 - layers_gap_mm


def min_clear_spacing_mm(b: Bar, aggregate_max_mm: float = 19.0) -> float:
    """C.7.6.1 / C.3.3.2: separación libre ≥ max(25 mm, db, 4/3·tamaño máximo del agregado)."""
    return max(25.0, b.db_mm, 4.0 / 3.0 * aggregate_max_mm)
