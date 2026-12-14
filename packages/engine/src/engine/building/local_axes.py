"""Ejes locales de frames ETABS (convención CSI) — geometría pura, sin criterio normativo.

Convención CSI (ETABS, "Assign > Frame > Local Axes"; CSI Analysis Reference Manual,
"Frame Element / Local Coordinate System"):

    Eje 1: a lo largo del frame, del nudo I al nudo J.
    Orientación por defecto (ángulo 0):
        frame vertical  → eje 2 con la dirección de +X global; eje 3 = 1 × 2
                          (columna dibujada de abajo hacia arriba: 1 = +Z, 2 = +X, 3 = +Y)
        frame no vertical → plano 1-2 vertical con el eje 2 hacia arriba (+Z);
                          eje 3 = 1 × 2 (horizontal)
    Ángulo θ ("Angle" de "Frame Assignments - Local Axes", ANG del LINEASSIGN del .e2k):
        rota los ejes 2 y 3 alrededor del eje 1; positivo = antihorario mirando con el eje 1
        apuntando hacia el observador (regla de la mano derecha):
            e2 = cosθ·e2₀ + sinθ·e3₀
            e3 = −sinθ·e2₀ + cosθ·e3₀
        Columna (1 = +Z) vista en planta desde arriba: e2 = (cosθ, sinθ), e3 = (−sinθ, cosθ).

Secciones rectangulares (CSI): t3 ("Depth") se mide a lo largo del eje 2 y t2 ("Width") a
lo largo del eje 3 (methodology/02_columnas.md: "t3 = Depth ∥ eje 2 resiste M3/V2").
Por tanto una columna con θ = 0 tiene t3 a lo largo de X global y t2 a lo largo de Y.

Fuerzas internas: M2/V2 son componentes según el eje 2 y M3/V3 según el eje 3, así que en
planta (columna 1 = +Z):
    Mx = M2·cosθ − M3·sinθ        My = M2·sinθ + M3·cosθ
    Vx = V2·cosθ − V3·sinθ        Vy = V2·sinθ + V3·cosθ
"""

from __future__ import annotations

import math

Vec3 = tuple[float, float, float]

# CSI considera vertical un frame cuyo eje 1 forma con Z un ángulo de seno < 1e-3.
_VERTICAL_SIN_TOL = 1e-3
# Tolerancia (grados) para considerar un ángulo múltiplo de 90°.
ORTHOGONAL_TOL_DEG = 0.01


def normalize_angle_deg(angle_deg: float | None) -> float:
    """Ángulo en [0, 360). None/NaN/no numérico ⇒ 0 (orientación por defecto)."""
    try:
        a = float(angle_deg) if angle_deg is not None else 0.0
    except (TypeError, ValueError):
        return 0.0
    if not math.isfinite(a):
        return 0.0
    a = math.fmod(a, 360.0)
    if a < 0:
        a += 360.0
    if abs(a - 360.0) < 1e-9 or abs(a) < 1e-9:
        return 0.0
    return a


def is_orthogonal(angle_deg: float, tol_deg: float = ORTHOGONAL_TOL_DEG) -> bool:
    """True si el ángulo es múltiplo de 90° (0, 90, 180, 270)."""
    r = normalize_angle_deg(angle_deg) % 90.0
    return r < tol_deg or 90.0 - r < tol_deg


def _cos_sin(angle_deg: float) -> tuple[float, float]:
    """cos/sin con los múltiplos de 90° exactos (evita 6e-17 en vez de 0)."""
    a = normalize_angle_deg(angle_deg)
    for k, cs in enumerate(((1.0, 0.0), (0.0, 1.0), (-1.0, 0.0), (0.0, -1.0))):
        if abs(a - 90.0 * k) < 1e-9:
            return cs
    r = math.radians(a)
    return math.cos(r), math.sin(r)


def _unit(v: Vec3) -> Vec3:
    n = math.sqrt(v[0] ** 2 + v[1] ** 2 + v[2] ** 2)
    if n < 1e-12:
        raise ValueError("vector nulo")
    return (v[0] / n, v[1] / n, v[2] / n)


def _cross(a: Vec3, b: Vec3) -> Vec3:
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def frame_local_axes(p_i: Vec3, p_j: Vec3, angle_deg: float = 0.0) -> tuple[Vec3, Vec3, Vec3]:
    """(e1, e2, e3) globales de un frame ETABS de p_i a p_j con ángulo `angle_deg`."""
    e1 = _unit((p_j[0] - p_i[0], p_j[1] - p_i[1], p_j[2] - p_i[2]))
    horiz = math.hypot(e1[0], e1[1])
    if horiz < _VERTICAL_SIN_TOL:
        e2_0: Vec3 = (1.0, 0.0, 0.0)
        e3_0 = _cross(e1, e2_0)
    else:
        e3_0 = _unit(_cross(e1, (0.0, 0.0, 1.0)))
        e2_0 = _cross(e3_0, e1)
    c, s = _cos_sin(angle_deg)
    e2 = tuple(c * a + s * b for a, b in zip(e2_0, e3_0, strict=True))
    e3 = tuple(-s * a + c * b for a, b in zip(e2_0, e3_0, strict=True))
    return e1, e2, e3  # type: ignore[return-value]


def column_plan_axes(angle_deg: float) -> tuple[tuple[float, float], tuple[float, float]]:
    """Ejes locales 2 y 3 en planta (X, Y) de una columna dibujada de abajo hacia arriba."""
    c, s = _cos_sin(angle_deg)
    return (c, s), (-s, c)


def column_local_to_global(angle_deg: float, a2: float, a3: float) -> tuple[float, float]:
    """Componentes (2, 3) de un vector local (momento o cortante) → (X, Y) globales.

    Columna de abajo hacia arriba (eje 1 = +Z): X = a2·cosθ − a3·sinθ, Y = a2·sinθ + a3·cosθ.
    """
    c, s = _cos_sin(angle_deg)
    return a2 * c - a3 * s, a2 * s + a3 * c


def column_plan_extents(t2: float, t3: float, angle_deg: float) -> tuple[float, float]:
    """Extensión (ancho de la proyección) en X y en Y de una sección rectangular t2 × t3.

    t3 va a lo largo del eje 2 y t2 a lo largo del eje 3 (CSI). Con θ múltiplo de 90° es el
    lado exacto de la sección en cada eje; con θ arbitrario es la caja envolvente.
        θ = 0   → (t3, t2)      θ = 90 → (t2, t3)
    """
    c, s = _cos_sin(angle_deg)
    return abs(c) * t3 + abs(s) * t2, abs(s) * t3 + abs(c) * t2


__all__ = [
    "ORTHOGONAL_TOL_DEG",
    "column_local_to_global",
    "column_plan_axes",
    "column_plan_extents",
    "frame_local_axes",
    "is_orthogonal",
    "normalize_angle_deg",
]
