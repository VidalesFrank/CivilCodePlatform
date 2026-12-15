"""Cotas `AcDbAlignedDimension` editables en AutoCAD — estilos CC_DIM y CC_DIM_SPLICE."""

from __future__ import annotations

import math

from ezdxf.layouts import Modelspace

from .document import DIM_STYLES, LAYERS


def _perpendicular_distance(
    p1: tuple[float, float],
    p2: tuple[float, float],
    through: tuple[float, float],
) -> float:
    """Distancia perpendicular con signo desde la línea p1→p2 al punto `through`."""
    dx = p2[0] - p1[0]
    dy = p2[1] - p1[1]
    length = math.hypot(dx, dy)
    if length < 1e-9:
        return 0.0
    # Perpendicular unitaria (gira dx,dy 90° CCW → -dy, dx).
    nx, ny = -dy / length, dx / length
    return (through[0] - p1[0]) * nx + (through[1] - p1[1]) * ny


def aligned_dim(
    msp: Modelspace,
    p1: tuple[float, float],
    p2: tuple[float, float],
    dim_line_through: tuple[float, float],
    *,
    override_text: str | None = None,
) -> None:
    """Cota alineada entre p1 y p2 con la línea de cota pasando por `dim_line_through`.

    `override_text`:
        - `None`: texto automático (medida calculada).
        - `"TR L=0.90"` o cualquier string: texto fijo.
    """
    distance = _perpendicular_distance(p1, p2, dim_line_through)
    dim = msp.add_aligned_dim(
        p1=p1,
        p2=p2,
        distance=distance,
        text="<>" if override_text is None else override_text,
        dimstyle=DIM_STYLES.DEFAULT,
        dxfattribs={"layer": LAYERS.COTAS},
    )
    dim.render()


def splice_dim(
    msp: Modelspace,
    p1: tuple[float, float],
    p2: tuple[float, float],
    dim_line_through: tuple[float, float],
    text: str,
) -> None:
    """Cota de traslapo: línea con texto fijo (p. ej. `TR L=0.90`) sobre la línea de cota."""
    distance = _perpendicular_distance(p1, p2, dim_line_through)
    dim = msp.add_aligned_dim(
        p1=p1,
        p2=p2,
        distance=distance,
        text=text,
        dimstyle=DIM_STYLES.SPLICE,
        dxfattribs={"layer": LAYERS.COTAS},
    )
    dim.render()
