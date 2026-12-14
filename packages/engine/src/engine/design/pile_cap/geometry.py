"""Geometría plana del dado: polígono, cuerdas, distancias y perímetros críticos recortados."""

from __future__ import annotations

import math
from collections.abc import Sequence

Point = tuple[float, float]


def area_centroid(poly: Sequence[Point]) -> tuple[float, float, float]:
    a = cx = cy = 0.0
    n = len(poly)
    for i in range(n):
        x0, y0 = poly[i]
        x1, y1 = poly[(i + 1) % n]
        cr = x0 * y1 - x1 * y0
        a += cr
        cx += (x0 + x1) * cr
        cy += (y0 + y1) * cr
    a *= 0.5
    return abs(a), cx / (6.0 * a), cy / (6.0 * a)


def bbox(poly: Sequence[Point]) -> tuple[float, float, float, float]:
    xs = [p[0] for p in poly]
    ys = [p[1] for p in poly]
    return min(xs), max(xs), min(ys), max(ys)


def contains(poly: Sequence[Point], x: float, y: float) -> bool:
    inside = False
    n = len(poly)
    for i in range(n):
        x0, y0 = poly[i]
        x1, y1 = poly[(i + 1) % n]
        if (y0 > y) != (y1 > y):
            xi = x0 + (y - y0) * (x1 - x0) / (y1 - y0)
            if x < xi:
                inside = not inside
    return inside


def _seg_dist(px: float, py: float, a: Point, b: Point) -> float:
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    L2 = dx * dx + dy * dy
    t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / L2))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def edge_distance(poly: Sequence[Point], x: float, y: float) -> float:
    """Distancia mínima del punto al borde (positiva si está dentro, negativa fuera)."""
    d = min(_seg_dist(x, y, poly[i], poly[(i + 1) % len(poly)]) for i in range(len(poly)))
    return d if contains(poly, x, y) else -d


def edges_within(poly: Sequence[Point], x: float, y: float, r: float) -> int:
    return sum(1 for i in range(len(poly)) if _seg_dist(x, y, poly[i], poly[(i + 1) % len(poly)]) < r - 1e-9)


def _line_crossings(poly: Sequence[Point], axis: str, c: float) -> list[float]:
    """Coordenadas (en el otro eje) donde la recta axis = c corta el contorno."""
    out: list[float] = []
    n = len(poly)
    i_, j_ = (0, 1) if axis == "x" else (1, 0)
    for k in range(n):
        p, q = poly[k], poly[(k + 1) % n]
        if (p[i_] > c) != (q[i_] > c):
            t = (c - p[i_]) / (q[i_] - p[i_])
            out.append(p[j_] + t * (q[j_] - p[j_]))
    return sorted(out)


def chord(poly: Sequence[Point], axis: str, c: float) -> float:
    """Longitud de la intersección del dado con la recta axis = c (axis 'x' ⇒ recta vertical x = c)."""
    xs = _line_crossings(poly, axis, c)
    return sum(xs[k + 1] - xs[k] for k in range(0, len(xs) - 1, 2))


def ray_to_edge(poly: Sequence[Point], x: float, y: float, dx: float, dy: float) -> float:
    """Distancia desde (x, y) hasta el borde siguiendo la dirección unitaria (dx, dy)."""
    best = math.inf
    n = len(poly)
    for k in range(n):
        (x1, y1), (x2, y2) = poly[k], poly[(k + 1) % n]
        ex, ey = x2 - x1, y2 - y1
        den = dx * ey - dy * ex
        if abs(den) < 1e-15:
            continue
        t = ((x1 - x) * ey - (y1 - y) * ex) / den
        u = ((x1 - x) * dy - (y1 - y) * dx) / den
        if t > 1e-12 and -1e-9 <= u <= 1 + 1e-9:
            best = min(best, t)
    return best


def arc_inside(poly: Sequence[Point], cx: float, cy: float, r: float, n: int = 720) -> float:
    """Longitud del círculo de radio r alrededor de (cx, cy) que queda dentro del dado."""
    k = sum(1 for i in range(n) if contains(poly, cx + r * math.cos(2 * math.pi * (i + 0.5) / n),
                                            cy + r * math.sin(2 * math.pi * (i + 0.5) / n)))
    return 2 * math.pi * r * k / n


def rect_signed_distance(px: float, py: float, cx: float, cy: float, hx: float, hy: float) -> float:
    """Distancia con signo del punto al contorno del rectángulo (centro c, semilados h): + fuera, − dentro."""
    dx, dy = abs(px - cx) - hx, abs(py - cy) - hy
    if dx > 0 or dy > 0:
        return math.hypot(max(dx, 0.0), max(dy, 0.0))
    return max(dx, dy)


def c1554_fraction(signed_dist: float, Dp: float) -> float:
    """C.15.5.4: fracción de la reacción del pilote que cuenta como cortante en la sección.

    centro a ≥ Dp/2 FUERA de la sección ⇒ 1; a ≥ Dp/2 DENTRO ⇒ 0; lineal entre ambos.
    """
    return max(0.0, min(1.0, (signed_dist + Dp / 2.0) / Dp))


def layer_positions(lo: float, hi: float, cover_m: float, db_m: float, n: int) -> list[float]:
    """Posiciones de n barras uniformes entre lo + rec + db/2 y hi − rec − db/2."""
    a, b = lo + cover_m + db_m / 2.0, hi - cover_m - db_m / 2.0
    if n == 1:
        return [(a + b) / 2.0]
    return [a + (b - a) * k / (n - 1) for k in range(n)]
