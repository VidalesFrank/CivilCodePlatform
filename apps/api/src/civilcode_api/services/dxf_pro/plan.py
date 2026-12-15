"""Plantas estructurales — motor genérico con ejes automáticos.

Replica el formato del paquete CDI Chigorodó (planos P02, P04, P09):
- Grilla de ejes con letras (A, B, C…) y números (1, 2, 3…) en los 4
  extremos del dibujo, usando el block CC_B_Eje.
- Líneas de eje DASHDOT atravesando toda la planta.
- Cotas aligned automáticas entre ejes consecutivos.
- Elementos estructurales dibujados en las coordenadas reales (metros):
  * Columnas como cuadrados sólidos (CC_COLUMNAS)
  * Vigas como líneas (CC_VIGAS)
  * Pilas/zapatas como círculos/cuadrados con etiqueta (CC_COLUMNAS)
  * Nervios como líneas finas en una dirección (CC_VIGAS)
- Título de la planta (p. ej. "PLANTA DE CIMENTACIÓN N-0.20").

Entrada: dataclasses `PlanData` con listas de `GridAxis`, `Column`, `BeamLine`,
`Foundation`, `Joist`. El dibujante no interpreta semántica — solo pinta lo
que recibe.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from ezdxf.enums import TextEntityAlignment
from ezdxf.layouts import Modelspace

from .blocks import insert_eje
from .dims import aligned_dim
from .document import LAYERS, TEXT_STYLE, TEXT_HEIGHT, TEXT_HEIGHT_BIG


# ─────────────────────────── Modelo de datos

@dataclass(frozen=True)
class GridAxisX:
    """Eje vertical (letra) en la coordenada x."""

    label: str
    x_m: float


@dataclass(frozen=True)
class GridAxisY:
    """Eje horizontal (número) en la coordenada y."""

    label: str
    y_m: float


@dataclass(frozen=True)
class ColumnInPlan:
    """Columna vista en planta: cuadrado centrado en (x, y)."""

    label: str
    x_m: float
    y_m: float
    width_m: float = 0.40
    height_m: float = 0.50


@dataclass(frozen=True)
class BeamLine:
    """Viga vista en planta: línea de (x1,y1) a (x2,y2) con etiqueta."""

    label: str
    x1_m: float
    y1_m: float
    x2_m: float
    y2_m: float
    width_m: float = 0.30
    # Si True, se dibuja un par de líneas paralelas (contorno de la viga).
    draw_outline: bool = True


@dataclass(frozen=True)
class JoistLine:
    """Nervio visto en planta — línea fina sin contorno, sólo etiqueta."""

    label: str
    x1_m: float
    y1_m: float
    x2_m: float
    y2_m: float


@dataclass(frozen=True)
class Foundation:
    """Cimentación en planta: pila (círculo) o zapata (rectángulo)."""

    label: str
    x_m: float
    y_m: float
    width_m: float
    height_m: float | None = None     # None → círculo (Ø=width)
    type_label: str = ""              # "P-1", "Z-1" para mostrar junto al label


@dataclass
class PlanData:
    """Datos para una planta estructural."""

    title: str                        # "PLANTA DE CIMENTACIÓN N-0.20"
    subtitle: str = ""                # "ESC 1:50"
    axes_x: list[GridAxisX] = field(default_factory=list)
    axes_y: list[GridAxisY] = field(default_factory=list)
    columns: list[ColumnInPlan] = field(default_factory=list)
    beams: list[BeamLine] = field(default_factory=list)
    joists: list[JoistLine] = field(default_factory=list)
    foundations: list[Foundation] = field(default_factory=list)
    # Margen alrededor de la bounding box para colocar ejes/cotas.
    margin_m: float = 1.80


# ─────────────────────────── Dibujante

def draw_plan(
    msp: Modelspace,
    plan: PlanData,
    *,
    origin: tuple[float, float] = (0.0, 0.0),
) -> tuple[float, float]:
    """Dibuja la planta en `origin`. Devuelve esquina superior derecha de la bbox incluyendo cotas y ejes."""
    ox, oy = origin

    # Compute bounding box del dibujo
    bbox = _compute_bbox(plan)
    if bbox is None:
        return (ox, oy)

    xmin, ymin, xmax, ymax = bbox
    # Pivote de todas las coordenadas: trasladamos a (ox + margin, oy + margin).
    tx = ox + plan.margin_m - xmin
    ty = oy + plan.margin_m - ymin
    # Dimensiones finales (incluyendo márgenes a ambos lados).
    total_w = (xmax - xmin) + 2 * plan.margin_m
    total_h = (ymax - ymin) + 2 * plan.margin_m

    # Título arriba
    msp.add_text(
        plan.title,
        dxfattribs={"layer": LAYERS.TITULO, "style": TEXT_STYLE, "height": TEXT_HEIGHT_BIG * 1.1},
    ).set_placement(
        (ox + total_w / 2, oy + total_h + 0.30),
        align=TextEntityAlignment.BOTTOM_CENTER,
    )
    if plan.subtitle:
        msp.add_text(
            plan.subtitle,
            dxfattribs={"layer": LAYERS.TEXTO, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.9},
        ).set_placement(
            (ox + total_w / 2, oy + total_h + 0.10),
            align=TextEntityAlignment.BOTTOM_CENTER,
        )

    # 1) Ejes verticales (letras) atravesando toda la altura
    axes_x_sorted = sorted(plan.axes_x, key=lambda a: a.x_m)
    for ax in axes_x_sorted:
        x = ax.x_m + tx
        # Línea de eje (DASHDOT viene por el layer CC_EJES)
        msp.add_line(
            (x, oy + 0.80), (x, oy + total_h - 0.80),
            dxfattribs={"layer": LAYERS.EJES},
        )
        # Marcadores superior e inferior
        insert_eje(msp, (x, oy + total_h - 0.40), ax.label)
        insert_eje(msp, (x, oy + 0.40), ax.label)

    # 2) Ejes horizontales (números)
    axes_y_sorted = sorted(plan.axes_y, key=lambda a: a.y_m)
    for ay in axes_y_sorted:
        y = ay.y_m + ty
        msp.add_line(
            (ox + 0.80, y), (ox + total_w - 0.80, y),
            dxfattribs={"layer": LAYERS.EJES},
        )
        insert_eje(msp, (ox + 0.40, y), ay.label)
        insert_eje(msp, (ox + total_w - 0.40, y), ay.label)

    # 3) Cotas automáticas entre ejes consecutivos — arriba y a la izquierda
    _draw_grid_dimensions(msp, axes_x_sorted, axes_y_sorted,
                          tx, ty, total_w, total_h, ox, oy)

    # 4) Elementos (orden: vigas → nervios → columnas → cimentaciones encima)
    for beam in plan.beams:
        _draw_beam_line(msp, beam, tx, ty)
    for joist in plan.joists:
        _draw_joist_line(msp, joist, tx, ty)
    for col in plan.columns:
        _draw_column_square(msp, col, tx, ty)
    for found in plan.foundations:
        _draw_foundation(msp, found, tx, ty)

    return (ox + total_w, oy + total_h)


# ─────────────────────────── Internos

def _compute_bbox(plan: PlanData) -> tuple[float, float, float, float] | None:
    xs: list[float] = []
    ys: list[float] = []
    for a in plan.axes_x:
        xs.append(a.x_m)
    for a in plan.axes_y:
        ys.append(a.y_m)
    for c in plan.columns:
        xs.extend((c.x_m - c.width_m / 2, c.x_m + c.width_m / 2))
        ys.extend((c.y_m - c.height_m / 2, c.y_m + c.height_m / 2))
    for b in plan.beams:
        xs.extend((b.x1_m, b.x2_m))
        ys.extend((b.y1_m, b.y2_m))
    for j in plan.joists:
        xs.extend((j.x1_m, j.x2_m))
        ys.extend((j.y1_m, j.y2_m))
    for f in plan.foundations:
        h = f.height_m if f.height_m is not None else f.width_m
        xs.extend((f.x_m - f.width_m / 2, f.x_m + f.width_m / 2))
        ys.extend((f.y_m - h / 2, f.y_m + h / 2))
    if not xs or not ys:
        return None
    return (min(xs), min(ys), max(xs), max(ys))


def _draw_grid_dimensions(
    msp: Modelspace,
    axes_x: list[GridAxisX],
    axes_y: list[GridAxisY],
    tx: float, ty: float,
    total_w: float, total_h: float,
    ox: float, oy: float,
) -> None:
    """Cotas entre ejes consecutivos — una tira arriba (X) y una a la derecha (Y)."""
    if len(axes_x) >= 2:
        y_dim = oy + total_h - 0.90       # debajo de la fila superior de ejes
        for i in range(len(axes_x) - 1):
            x_a = axes_x[i].x_m + tx
            x_b = axes_x[i + 1].x_m + tx
            aligned_dim(
                msp,
                (x_a, y_dim),
                (x_b, y_dim),
                ((x_a + x_b) / 2, y_dim + 0.20),
            )

    if len(axes_y) >= 2:
        x_dim = ox + total_w - 0.90
        for i in range(len(axes_y) - 1):
            y_a = axes_y[i].y_m + ty
            y_b = axes_y[i + 1].y_m + ty
            aligned_dim(
                msp,
                (x_dim, y_a),
                (x_dim, y_b),
                (x_dim + 0.20, (y_a + y_b) / 2),
            )


def _draw_beam_line(msp: Modelspace, beam: BeamLine, tx: float, ty: float) -> None:
    x1, y1 = beam.x1_m + tx, beam.y1_m + ty
    x2, y2 = beam.x2_m + tx, beam.y2_m + ty

    if beam.draw_outline and _distance(x1, y1, x2, y2) > 0.01:
        # Contorno paralelo: dos líneas a ±width/2 perpendiculares al eje
        dx, dy = x2 - x1, y2 - y1
        L = math.hypot(dx, dy)
        nx, ny = -dy / L, dx / L
        hw = beam.width_m / 2
        p1a = (x1 + nx * hw, y1 + ny * hw)
        p2a = (x2 + nx * hw, y2 + ny * hw)
        p1b = (x1 - nx * hw, y1 - ny * hw)
        p2b = (x2 - nx * hw, y2 - ny * hw)
        msp.add_line(p1a, p2a, dxfattribs={"layer": LAYERS.VIGAS})
        msp.add_line(p1b, p2b, dxfattribs={"layer": LAYERS.VIGAS})
    else:
        msp.add_line((x1, y1), (x2, y2), dxfattribs={"layer": LAYERS.VIGAS})

    # Etiqueta en el punto medio, ligeramente desplazada perpendicularmente
    xc, yc = (x1 + x2) / 2, (y1 + y2) / 2
    dx, dy = x2 - x1, y2 - y1
    L = math.hypot(dx, dy)
    if L > 0.01:
        nx, ny = -dy / L, dx / L
        xc += nx * (beam.width_m + 0.20)
        yc += ny * (beam.width_m + 0.20)

    # Rotación del texto para que vaya paralelo a la viga.
    angle = math.degrees(math.atan2(dy, dx)) if L > 0.01 else 0
    if angle > 90:
        angle -= 180
    elif angle < -90:
        angle += 180
    msp.add_text(
        beam.label,
        dxfattribs={
            "layer": LAYERS.TEXTO,
            "style": TEXT_STYLE,
            "height": TEXT_HEIGHT * 0.90,
            "rotation": angle,
        },
    ).set_placement((xc, yc), align=TextEntityAlignment.MIDDLE_CENTER)


def _draw_joist_line(msp: Modelspace, joist: JoistLine, tx: float, ty: float) -> None:
    x1, y1 = joist.x1_m + tx, joist.y1_m + ty
    x2, y2 = joist.x2_m + tx, joist.y2_m + ty
    msp.add_line((x1, y1), (x2, y2),
                 dxfattribs={"layer": LAYERS.PROYECCION})
    if joist.label:
        xc, yc = (x1 + x2) / 2, (y1 + y2) / 2
        dx, dy = x2 - x1, y2 - y1
        angle = math.degrees(math.atan2(dy, dx))
        if angle > 90:
            angle -= 180
        elif angle < -90:
            angle += 180
        msp.add_text(
            joist.label,
            dxfattribs={
                "layer": LAYERS.TEXTO,
                "style": TEXT_STYLE,
                "height": TEXT_HEIGHT * 0.75,
                "rotation": angle,
            },
        ).set_placement((xc, yc + 0.10), align=TextEntityAlignment.MIDDLE_CENTER)


def _draw_column_square(msp: Modelspace, col: ColumnInPlan, tx: float, ty: float) -> None:
    cx, cy = col.x_m + tx, col.y_m + ty
    w, h = col.width_m, col.height_m
    # Hatch solid del rectángulo
    verts = [
        (cx - w / 2, cy - h / 2),
        (cx + w / 2, cy - h / 2),
        (cx + w / 2, cy + h / 2),
        (cx - w / 2, cy + h / 2),
        (cx - w / 2, cy - h / 2),
    ]
    msp.add_lwpolyline(verts, dxfattribs={"layer": LAYERS.COLUMNAS, "closed": 1})
    # Hatch solid simple (relleno)
    hatch = msp.add_hatch(color=40, dxfattribs={"layer": LAYERS.COLUMNAS})
    hatch.paths.add_polyline_path(verts[:-1], is_closed=True)
    # Etiqueta al lado (arriba-derecha)
    if col.label:
        msp.add_text(
            col.label,
            dxfattribs={"layer": LAYERS.TEXTO, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.85},
        ).set_placement((cx + w / 2 + 0.12, cy + h / 2 + 0.05),
                        align=TextEntityAlignment.BOTTOM_LEFT)


def _draw_foundation(msp: Modelspace, f: Foundation, tx: float, ty: float) -> None:
    cx, cy = f.x_m + tx, f.y_m + ty
    if f.height_m is None:
        # Pila circular (Ø = width)
        msp.add_circle((cx, cy), f.width_m / 2,
                       dxfattribs={"layer": LAYERS.COLUMNAS})
        # Dado de columna (círculo interior)
        msp.add_circle((cx, cy), f.width_m / 2 * 0.65,
                       dxfattribs={"layer": LAYERS.PROYECCION})
    else:
        verts = [
            (cx - f.width_m / 2, cy - f.height_m / 2),
            (cx + f.width_m / 2, cy - f.height_m / 2),
            (cx + f.width_m / 2, cy + f.height_m / 2),
            (cx - f.width_m / 2, cy + f.height_m / 2),
            (cx - f.width_m / 2, cy - f.height_m / 2),
        ]
        msp.add_lwpolyline(verts, dxfattribs={"layer": LAYERS.COLUMNAS, "closed": 1})

    # Etiquetas: label grande + type_label debajo
    txt = f.label
    if f.type_label:
        txt += f"\n({f.type_label})"
    msp.add_text(
        f.label,
        dxfattribs={"layer": LAYERS.TITULO, "style": TEXT_STYLE, "height": TEXT_HEIGHT},
    ).set_placement((cx, cy), align=TextEntityAlignment.MIDDLE_CENTER)
    if f.type_label:
        msp.add_text(
            f.type_label,
            dxfattribs={"layer": LAYERS.TEXTO, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.7},
        ).set_placement((cx, cy - 0.15), align=TextEntityAlignment.TOP_CENTER)


def _distance(x1: float, y1: float, x2: float, y2: float) -> float:
    return math.hypot(x2 - x1, y2 - y1)
