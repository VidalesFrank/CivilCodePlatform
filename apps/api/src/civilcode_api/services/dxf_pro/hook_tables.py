"""Cuadros fijos de longitudes de ganchos NSR-10 C.7.1 - C.7.3.

Tres tablas estándar que aparecen en casi todos los planos estructurales
colombianos:

1. **Gancho estándar 180°** (C.7.1.a) para barras longitudinales a tracción:
   Diámetro interno del doblez `D` = max(6·db, …) según C.7.2.
   Extensión recta del gancho al final del semicírculo: max(4·db, 65 mm).

2. **Gancho estándar 90°** (C.7.1.b) para barras longitudinales y estribos
   cerrados (anclaje recto después del doblez = 12·db para #3-#8, mayor para
   #9-#11).

3. **Gancho 135° sísmico** (C.7.1.c, C.21.5.3.2) para estribos de elementos
   con responsabilidad sísmica (DES/DMO): extensión = max(6·db, 75 mm).

Datos de diámetros nominales iguales a `engine.design.common.rebar.py`.
Diámetros internos del doblez por C.7.2 Tabla C.7-2:
    #3 a #8   → 6·db
    #9, #10, #11 → 8·db
    #14, #18 → 10·db

Las extensiones siguen C.7.3.

El cuadro se dibuja con un croquis isométrico/esquemático arriba y una tabla
abajo con una fila por calibre.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from ezdxf.enums import TextEntityAlignment
from ezdxf.layouts import Modelspace

from .document import LAYERS, TEXT_STYLE, TEXT_HEIGHT, TEXT_HEIGHT_BIG


# ─────────────────────────── Catálogo de barras NSR-10 C.3.5
# db en mm. El valor debe coincidir con engine.design.common.rebar.py
_BAR_DB: dict[str, float] = {
    "#3": 9.5,
    "#4": 12.7,
    "#5": 15.9,
    "#6": 19.1,
    "#7": 22.2,
    "#8": 25.4,
    "#9": 28.7,
    "#10": 32.3,
    "#11": 35.8,
}

# Diámetros tabulados que entran al cuadro por defecto (sin #14 ni #18 que
# rara vez se usan en edificaciones comunes).
_DEFAULT_BAR_SET: tuple[str, ...] = ("#3", "#4", "#5", "#6", "#7", "#8", "#9", "#10", "#11")


def _d_internal_doblez_mm(bar: str) -> float:
    """C.7.2 Tabla C.7-2: diámetro interno del doblez."""
    db = _BAR_DB[bar]
    if bar in ("#9", "#10", "#11"):
        return 8 * db
    # #3 a #8
    return 6 * db


def _ext_180_mm(bar: str) -> float:
    """C.7.1.a: extensión mínima del gancho 180° = max(4·db, 65 mm)."""
    db = _BAR_DB[bar]
    return max(4 * db, 65.0)


def _ext_90_long_mm(bar: str) -> float:
    """C.7.1.b: extensión recta del gancho 90° de barras longitudinales = 12·db."""
    db = _BAR_DB[bar]
    return 12 * db


def _ext_90_stirrup_mm(bar: str) -> float:
    """C.7.1.c: gancho 90° de estribos = 6·db (#3, #4, #5) ó 12·db (#6, #7, #8)."""
    db = _BAR_DB[bar]
    if bar in ("#3", "#4", "#5"):
        return 6 * db
    return 12 * db


def _ext_135_stirrup_mm(bar: str) -> float:
    """C.7.1.c, C.21.5.3.2: gancho 135° sísmico = max(6·db, 75 mm)."""
    db = _BAR_DB[bar]
    return max(6 * db, 75.0)


def _l_total_180_mm(bar: str) -> float:
    """Longitud total consumida por el gancho 180°.

    = π · (D + db) / 2  (semicírculo) + extensión recta.
    """
    D = _d_internal_doblez_mm(bar)
    db = _BAR_DB[bar]
    return math.pi * (D + db) / 2 + _ext_180_mm(bar)


def _l_total_90_mm(bar: str, which: str) -> float:
    """Longitud consumida por un gancho 90°.

    = π · (D + db) / 4  (cuarto de círculo) + extensión recta.
    `which`: "long" o "stirrup".
    """
    D = _d_internal_doblez_mm(bar)
    db = _BAR_DB[bar]
    ext = _ext_90_long_mm(bar) if which == "long" else _ext_90_stirrup_mm(bar)
    return math.pi * (D + db) / 4 + ext


def _l_total_135_mm(bar: str) -> float:
    """Longitud consumida por gancho 135° sísmico.

    = π · (D + db) · 135/360 + extensión.
    """
    D = _d_internal_doblez_mm(bar)
    db = _BAR_DB[bar]
    return math.pi * (D + db) * 135 / 360 + _ext_135_stirrup_mm(bar)


# ─────────────────────────── Layout (metros)
BOARD_W_PER_TABLE = 4.60  # ancho de cada una de las 3 tablas
BOARD_GAP = 0.40           # separación entre tablas
SKETCH_H = 1.50            # altura reservada para el croquis
ROW_H = 0.30               # alto de cada fila
HEADER_H = 0.40            # alto del header de la tabla
TITLE_H = 0.50


@dataclass
class HookTableOptions:
    """Opciones de qué cuadros y qué calibres incluir."""

    include_180: bool = True
    include_90_long: bool = True   # gancho 90° de barras longitudinales
    include_135: bool = True        # gancho 135° estribos sísmicos
    bars: tuple[str, ...] = _DEFAULT_BAR_SET


def draw_hook_tables(
    msp: Modelspace,
    *,
    origin: tuple[float, float] = (0.0, 0.0),
    options: HookTableOptions | None = None,
) -> tuple[float, float]:
    """Dibuja los cuadros de ganchos en `origin`. Devuelve esquina superior derecha."""
    opts = options or HookTableOptions()
    x0, y_top = origin

    tables_to_draw: list[tuple[str, callable, str]] = []
    if opts.include_180:
        tables_to_draw.append(("Gancho 180° (C.7.1.a)", _draw_180_sketch, "180"))
    if opts.include_90_long:
        tables_to_draw.append(("Gancho 90° longitudinal (C.7.1.b)", _draw_90_sketch, "90L"))
    if opts.include_135:
        tables_to_draw.append(("Gancho 135° estribos sísmicos (C.7.1.c)", _draw_135_sketch, "135"))

    if not tables_to_draw:
        return (x0, y_top)

    # Título global
    msp.add_text(
        "CUADROS DE GANCHOS — NSR-10 C.7.1",
        dxfattribs={"layer": LAYERS.TITULO, "style": TEXT_STYLE, "height": TEXT_HEIGHT_BIG},
    ).set_placement(
        (x0 + len(tables_to_draw) * (BOARD_W_PER_TABLE + BOARD_GAP) / 2, y_top + 0.10),
        align=TextEntityAlignment.BOTTOM_CENTER,
    )
    y_header = y_top - 0.30

    xc = x0
    for title, sketch_fn, kind in tables_to_draw:
        _draw_single_hook_table(msp, title, sketch_fn, kind, xc, y_header, opts.bars)
        xc += BOARD_W_PER_TABLE + BOARD_GAP

    return (x0 + len(tables_to_draw) * (BOARD_W_PER_TABLE + BOARD_GAP), y_top)


def _draw_single_hook_table(
    msp: Modelspace,
    title: str,
    sketch_fn: callable,
    kind: str,
    x0: float,
    y_top: float,
    bars: tuple[str, ...],
) -> None:
    """Dibuja un cuadro: título + croquis + tabla."""
    total_h = TITLE_H + SKETCH_H + HEADER_H + len(bars) * ROW_H

    # Marco exterior
    msp.add_lwpolyline(
        [
            (x0, y_top),
            (x0 + BOARD_W_PER_TABLE, y_top),
            (x0 + BOARD_W_PER_TABLE, y_top - total_h),
            (x0, y_top - total_h),
            (x0, y_top),
        ],
        dxfattribs={"layer": LAYERS.TITULO, "closed": 1},
    )

    # Título
    msp.add_text(
        title,
        dxfattribs={"layer": LAYERS.TITULO, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.95},
    ).set_placement(
        (x0 + BOARD_W_PER_TABLE / 2, y_top - 0.30),
        align=TextEntityAlignment.MIDDLE_CENTER,
    )
    msp.add_line(
        (x0, y_top - TITLE_H), (x0 + BOARD_W_PER_TABLE, y_top - TITLE_H),
        dxfattribs={"layer": LAYERS.TITULO},
    )

    # Croquis
    sketch_fn(msp, x0 + 0.10, y_top - TITLE_H - 0.10,
              BOARD_W_PER_TABLE - 0.20, SKETCH_H - 0.20)

    msp.add_line(
        (x0, y_top - TITLE_H - SKETCH_H),
        (x0 + BOARD_W_PER_TABLE, y_top - TITLE_H - SKETCH_H),
        dxfattribs={"layer": LAYERS.TITULO},
    )

    # Tabla: 4 columnas (Calibre, db, D doblez, Ext + L total)
    y_table_top = y_top - TITLE_H - SKETCH_H
    col_widths = (0.85, 0.95, 1.30, 1.50)
    assert abs(sum(col_widths) - BOARD_W_PER_TABLE) < 1e-6
    headers = ("Calibre", "db (mm)", "D doblez (mm)", "L extensión / L total (mm)")

    # Header row
    hx = x0
    y_hdr_mid = y_table_top - HEADER_H / 2
    for w, h in zip(col_widths, headers, strict=True):
        msp.add_text(
            h,
            dxfattribs={"layer": LAYERS.TITULO, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.78},
        ).set_placement((hx + w / 2, y_hdr_mid),
                        align=TextEntityAlignment.MIDDLE_CENTER)
        hx += w
    msp.add_line(
        (x0, y_table_top - HEADER_H),
        (x0 + BOARD_W_PER_TABLE, y_table_top - HEADER_H),
        dxfattribs={"layer": LAYERS.TITULO},
    )

    # Filas por calibre
    y_row = y_table_top - HEADER_H
    for bar in bars:
        db = _BAR_DB[bar]
        D = _d_internal_doblez_mm(bar)
        if kind == "180":
            ext = _ext_180_mm(bar)
            L = _l_total_180_mm(bar)
        elif kind == "90L":
            ext = _ext_90_long_mm(bar)
            L = _l_total_90_mm(bar, "long")
        else:  # 135
            ext = _ext_135_stirrup_mm(bar)
            L = _l_total_135_mm(bar)

        row = (bar, f"{db:.1f}", f"{D:.0f}", f"{ext:.0f}  /  {L:.0f}")
        hx = x0
        y_row_mid = y_row - ROW_H / 2
        for w, text in zip(col_widths, row, strict=True):
            msp.add_text(
                text,
                dxfattribs={"layer": LAYERS.TEXTO, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.75},
            ).set_placement((hx + w / 2, y_row_mid),
                            align=TextEntityAlignment.MIDDLE_CENTER)
            hx += w
        y_row -= ROW_H
        # Línea tenue entre filas
        msp.add_line(
            (x0, y_row), (x0 + BOARD_W_PER_TABLE, y_row),
            dxfattribs={"layer": LAYERS.PROYECCION},
        )


# ─────────────────────────── Croquis esquemáticos (unidades: metros dentro del área)

def _draw_180_sketch(msp, x0: float, y_top: float, w: float, h: float) -> None:
    """Dibuja un gancho 180° esquemático: barra recta + semicírculo + extensión corta."""
    # Barra recta larga a la izquierda
    cx = x0 + w / 2
    cy = y_top - h / 2
    R = min(w, h) * 0.18
    bar_y = cy
    bar_left_x = cx - w * 0.35
    # Tramo recto
    msp.add_line((bar_left_x, bar_y), (cx + w * 0.12, bar_y),
                 dxfattribs={"layer": LAYERS.REFUERZO})
    # Semicírculo (180°)
    msp.add_arc(
        center=(cx + w * 0.12, bar_y - R),
        radius=R,
        start_angle=0,
        end_angle=180,
        dxfattribs={"layer": LAYERS.REFUERZO},
    )
    # Extensión al final del semicírculo
    msp.add_line(
        (cx + w * 0.12 - R, bar_y - R),
        (cx + w * 0.12 - R - w * 0.12, bar_y - R),
        dxfattribs={"layer": LAYERS.REFUERZO},
    )
    # Label "4·db ó 65 mm" bajo la extensión
    msp.add_text(
        "max(4·db, 65 mm)",
        dxfattribs={"layer": LAYERS.COTAS, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.65},
    ).set_placement(
        (cx + w * 0.12 - R - w * 0.06, bar_y - R - 0.08),
        align=TextEntityAlignment.TOP_CENTER,
    )
    # Label "D" en el semicírculo
    msp.add_text(
        "D doblez",
        dxfattribs={"layer": LAYERS.COTAS, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.65},
    ).set_placement(
        (cx + w * 0.12 + 0.05, bar_y - R / 2),
        align=TextEntityAlignment.MIDDLE_LEFT,
    )


def _draw_90_sketch(msp, x0: float, y_top: float, w: float, h: float) -> None:
    """Dibuja un gancho 90° esquemático: barra recta + 1/4 de arco + extensión vertical."""
    cx = x0 + w / 2
    cy = y_top - h / 2
    R = min(w, h) * 0.15
    bar_y = cy + h * 0.1

    bar_left_x = cx - w * 0.30
    bar_right_x = cx + w * 0.10

    # Tramo recto horizontal
    msp.add_line((bar_left_x, bar_y), (bar_right_x, bar_y),
                 dxfattribs={"layer": LAYERS.REFUERZO})
    # Cuarto de arco (90°)
    msp.add_arc(
        center=(bar_right_x, bar_y - R),
        radius=R,
        start_angle=0,
        end_angle=90,
        dxfattribs={"layer": LAYERS.REFUERZO},
    )
    # Extensión vertical hacia abajo
    msp.add_line(
        (bar_right_x + R, bar_y - R),
        (bar_right_x + R, bar_y - R - h * 0.35),
        dxfattribs={"layer": LAYERS.REFUERZO},
    )
    msp.add_text(
        "12·db (longitudinal)",
        dxfattribs={"layer": LAYERS.COTAS, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.65},
    ).set_placement(
        (bar_right_x + R + 0.05, bar_y - R - h * 0.18),
        align=TextEntityAlignment.MIDDLE_LEFT,
    )
    msp.add_text(
        "D doblez",
        dxfattribs={"layer": LAYERS.COTAS, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.65},
    ).set_placement(
        (bar_right_x + 0.05, bar_y - 0.05),
        align=TextEntityAlignment.TOP_LEFT,
    )


def _draw_135_sketch(msp, x0: float, y_top: float, w: float, h: float) -> None:
    """Dibuja un gancho 135° (estribo sísmico): barra + 3/8 de arco + extensión diagonal."""
    cx = x0 + w / 2
    cy = y_top - h / 2
    R = min(w, h) * 0.15
    bar_y = cy + h * 0.08

    bar_left_x = cx - w * 0.30
    bar_right_x = cx + w * 0.08

    msp.add_line((bar_left_x, bar_y), (bar_right_x, bar_y),
                 dxfattribs={"layer": LAYERS.REFUERZO})
    # 135° de arco (de 0° a -135° en convención AutoCAD requiere girar frame).
    # Usamos arco de 0° a 135° y colocamos el centro debajo de bar_right_x.
    msp.add_arc(
        center=(bar_right_x, bar_y - R),
        radius=R,
        start_angle=0,
        end_angle=135,
        dxfattribs={"layer": LAYERS.REFUERZO},
    )
    # Extensión diagonal hacia abajo-izquierda
    # El fin del arco a 135° está en (bar_right_x + R·cos(135°), bar_y - R + R·sin(135°))
    import math as _m
    end_x = bar_right_x + R * _m.cos(_m.radians(135))
    end_y = bar_y - R + R * _m.sin(_m.radians(135))
    ext_len = h * 0.35
    ext_x = end_x + ext_len * _m.cos(_m.radians(135 + 90))
    ext_y = end_y + ext_len * _m.sin(_m.radians(135 + 90))
    msp.add_line((end_x, end_y), (ext_x, ext_y),
                 dxfattribs={"layer": LAYERS.REFUERZO})
    msp.add_text(
        "max(6·db, 75 mm)",
        dxfattribs={"layer": LAYERS.COTAS, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.65},
    ).set_placement(
        ((end_x + ext_x) / 2, (end_y + ext_y) / 2 - 0.08),
        align=TextEntityAlignment.TOP_CENTER,
    )
