"""Cuadro de columnas por tramo — estilo CDI Chigorodó.

Replica el formato del plano P03 del paquete real:
- Cada tipo de columna (C-1, C-2) se dibuja como una tabla vertical con:
    · Sección transversal a la izquierda (contorno + barras + estribo).
    · Columna lateral de datos: dimensiones, f'c, fy, recubrimiento.
    · Filas: un tramo por fila (fundación → piso 2 → cubierta) con refuerzo
      longitudinal, estribo base, gancho suplementario G y espaciamiento.
- Isométrico esquemático del nudo + localización típica.
- Resumen en pie con cuantía ρ y ALR.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from ezdxf.enums import TextEntityAlignment
from ezdxf.layouts import Modelspace

from .document import LAYERS, TEXT_STYLE, TEXT_HEIGHT, TEXT_HEIGHT_BIG


@dataclass
class ColumnTramo:
    """Un tramo del alzado de la columna."""

    nombre: str                     # "Fundación → Piso 2", "Piso 2 → Cubierta"
    longitudinal: str              # "8#6 + 6#5"
    estribo_base: str              # "E#3@0.10"
    gancho_supl: str = ""          # "G#3@0.10" (gancho adicional C.21.6.4)
    so_mm: int = 100               # espaciamiento en zona de confinamiento
    s_central_mm: int = 150        # espaciamiento central
    lo_mm: int = 500               # longitud de confinamiento lo
    phi_Mn_kNm: float | None = None
    phi_Pn_max_kN: float | None = None
    cd_pm: float | None = None     # C/D flexo-compresión gobernante


@dataclass
class ColumnTypeData:
    """Datos de un tipo de columna (p. ej. C-1)."""

    nombre: str                     # "C-1"
    seccion_b_m: float              # 0.40
    seccion_h_m: float              # 0.50
    fc_MPa: float = 28.0
    fy_MPa: float = 420.0
    cover_mm: float = 40.0
    tramos: list[ColumnTramo] = field(default_factory=list)
    descripcion: str = ""           # "Columna principal pórtico DES"


# ─────────────────────────── Dimensiones (m)
TABLE_W = 7.00
ROW_H = 0.85
HEADER_H = 1.40
SECTION_W = 1.80  # ancho del cajetín de sección transversal

# Alturas de texto y paddings.
PAD = 0.10


def draw_column_schedule(
    msp: Modelspace,
    columns: list[ColumnTypeData],
    *,
    origin: tuple[float, float] = (0.0, 0.0),
) -> tuple[float, float]:
    """Dibuja el cuadro de columnas para 1..N tipos de columna.

    Cada tipo ocupa un bloque (cabecera + sección + filas de tramos). Devuelve
    la esquina superior derecha del cuadro completo.
    """
    x0, y_top = origin
    y_cursor = y_top

    msp.add_text(
        "CUADRO DE COLUMNAS",
        dxfattribs={"layer": LAYERS.TITULO, "style": TEXT_STYLE, "height": TEXT_HEIGHT_BIG},
    ).set_placement(
        (x0 + TABLE_W / 2, y_cursor + 0.10),
        align=TextEntityAlignment.BOTTOM_CENTER,
    )
    y_cursor -= 0.30

    for col in columns:
        y_cursor = _draw_single_column_type(msp, col, x0, y_cursor)
        y_cursor -= 0.40  # separación entre tipos

    return (x0 + TABLE_W, y_top)


def _draw_single_column_type(
    msp: Modelspace,
    col: ColumnTypeData,
    x0: float,
    y_top: float,
) -> float:
    """Dibuja un tipo de columna y devuelve el y donde acaba (para siguiente)."""
    n_rows = len(col.tramos)
    block_h = HEADER_H + n_rows * ROW_H

    # Marco exterior del bloque
    msp.add_lwpolyline(
        [
            (x0, y_top),
            (x0 + TABLE_W, y_top),
            (x0 + TABLE_W, y_top - block_h),
            (x0, y_top - block_h),
            (x0, y_top),
        ],
        dxfattribs={"layer": LAYERS.TITULO, "closed": 1},
    )

    # Cabecera del tipo (nombre + sección + materiales)
    y_cursor = y_top - PAD
    msp.add_text(
        col.nombre,
        dxfattribs={"layer": LAYERS.TITULO, "style": TEXT_STYLE, "height": TEXT_HEIGHT_BIG * 1.1},
    ).set_placement((x0 + PAD, y_cursor - TEXT_HEIGHT_BIG),
                    align=TextEntityAlignment.BOTTOM_LEFT)

    info = (
        f"{col.seccion_b_m * 100:.0f}×{col.seccion_h_m * 100:.0f} cm   ·   "
        f"f'c = {col.fc_MPa:.0f} MPa   ·   fy = {col.fy_MPa:.0f} MPa   ·   "
        f"rec = {col.cover_mm:.0f} mm"
    )
    msp.add_text(
        info,
        dxfattribs={"layer": LAYERS.TEXTO, "style": TEXT_STYLE, "height": TEXT_HEIGHT},
    ).set_placement((x0 + PAD, y_cursor - TEXT_HEIGHT_BIG - 0.26),
                    align=TextEntityAlignment.BOTTOM_LEFT)

    if col.descripcion:
        msp.add_text(
            col.descripcion,
            dxfattribs={"layer": LAYERS.TEXTO, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.85},
        ).set_placement((x0 + PAD, y_cursor - TEXT_HEIGHT_BIG - 0.52),
                        align=TextEntityAlignment.BOTTOM_LEFT)

    # Línea separadora de la cabecera
    y_head_sep = y_top - HEADER_H
    msp.add_line((x0, y_head_sep), (x0 + TABLE_W, y_head_sep),
                 dxfattribs={"layer": LAYERS.TITULO})

    # Cajetín de sección transversal a la IZQUIERDA (ocupa todos los tramos)
    _draw_column_cross_section(
        msp, col,
        origin=(x0 + 0.20, y_head_sep - PAD),
        area_w=SECTION_W - 0.40,
        area_h=n_rows * ROW_H - 2 * PAD,
    )
    # Separador vertical entre sección y filas
    msp.add_line(
        (x0 + SECTION_W, y_head_sep),
        (x0 + SECTION_W, y_top - block_h),
        dxfattribs={"layer": LAYERS.TITULO},
    )

    # Columnas de la tabla (encabezados y filas)
    col_widths = (1.00, 1.60, 1.10, 1.00, 0.50)  # Tramo | Longitudinal | Estribo | Gancho | lo/s
    assert abs(sum(col_widths) - (TABLE_W - SECTION_W)) < 1e-6
    headers = ("Tramo", "Longitudinal", "Estribo base", "Gancho supl.", "lo / so (mm)")

    # Encabezados
    hx = x0 + SECTION_W
    y_header = y_head_sep - 0.22
    for w, h in zip(col_widths, headers, strict=True):
        msp.add_text(
            h,
            dxfattribs={"layer": LAYERS.TITULO, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.9},
        ).set_placement((hx + w / 2, y_header),
                        align=TextEntityAlignment.MIDDLE_CENTER)
        hx += w
    # Línea divisoria bajo headers
    msp.add_line(
        (x0 + SECTION_W, y_header - 0.12),
        (x0 + TABLE_W, y_header - 0.12),
        dxfattribs={"layer": LAYERS.TITULO},
    )

    # Filas: un tramo por fila
    y_row_top = y_header - 0.12
    for i, tramo in enumerate(col.tramos):
        y_row_cursor = y_row_top - i * ROW_H
        _draw_column_row(msp, tramo, x0 + SECTION_W, y_row_cursor, col_widths)
        if i > 0:
            # Separador entre filas
            msp.add_line(
                (x0 + SECTION_W, y_row_cursor),
                (x0 + TABLE_W, y_row_cursor),
                dxfattribs={"layer": LAYERS.PROYECCION},
            )

    return y_top - block_h


def _draw_column_cross_section(
    msp: Modelspace,
    col: ColumnTypeData,
    *,
    origin: tuple[float, float],
    area_w: float,
    area_h: float,
) -> None:
    """Dibuja un croquis de la sección transversal escalado a `(area_w, area_h)`."""
    # Factor de escala para que la sección quepa en el cajetín, dejando margen.
    scale = min(area_w / col.seccion_b_m, area_h / col.seccion_h_m) * 0.70

    cx = origin[0] + area_w / 2
    cy = origin[1] - area_h / 2
    w = col.seccion_b_m * scale
    h = col.seccion_h_m * scale

    # Rectángulo de la sección
    msp.add_lwpolyline(
        [
            (cx - w / 2, cy - h / 2),
            (cx + w / 2, cy - h / 2),
            (cx + w / 2, cy + h / 2),
            (cx - w / 2, cy + h / 2),
            (cx - w / 2, cy - h / 2),
        ],
        dxfattribs={"layer": LAYERS.COLUMNAS, "closed": 1},
    )
    # Estribo interno (offset = cover + db_est/2)
    off = (col.cover_mm / 1000.0) * scale
    msp.add_lwpolyline(
        [
            (cx - w / 2 + off, cy - h / 2 + off),
            (cx + w / 2 - off, cy - h / 2 + off),
            (cx + w / 2 - off, cy + h / 2 - off),
            (cx - w / 2 + off, cy + h / 2 - off),
            (cx - w / 2 + off, cy - h / 2 + off),
        ],
        dxfattribs={"layer": LAYERS.ESTRIBOS, "closed": 1},
    )
    # Barras longitudinales en las 4 esquinas y cada media cara (simplificado)
    radius = max(0.02, 0.012 * scale)
    for sx in (-1, 1):
        for sy in (-1, 1):
            msp.add_circle(
                (cx + sx * (w / 2 - 1.5 * off), cy + sy * (h / 2 - 1.5 * off)),
                radius,
                dxfattribs={"layer": LAYERS.REFUERZO},
            )
    # Etiqueta b×h
    msp.add_text(
        f"{col.seccion_b_m * 100:.0f} × {col.seccion_h_m * 100:.0f}",
        dxfattribs={"layer": LAYERS.TEXTO, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.85},
    ).set_placement((cx, origin[1] - area_h + 0.04),
                    align=TextEntityAlignment.BOTTOM_CENTER)


def _draw_column_row(
    msp: Modelspace,
    tramo: ColumnTramo,
    x0: float,
    y_top: float,
    col_widths: tuple[float, ...],
) -> None:
    """Dibuja una fila de la tabla de tramos."""
    y_mid = y_top - ROW_H / 2
    hx = x0
    fields = (
        tramo.nombre,
        tramo.longitudinal,
        tramo.estribo_base,
        tramo.gancho_supl or "—",
        f"lo = {tramo.lo_mm} / so = {tramo.so_mm} / sm = {tramo.s_central_mm}",
    )
    for w, text in zip(col_widths, fields, strict=True):
        msp.add_text(
            text,
            dxfattribs={"layer": LAYERS.TEXTO, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.85},
        ).set_placement((hx + w / 2, y_mid),
                        align=TextEntityAlignment.MIDDLE_CENTER)
        hx += w
