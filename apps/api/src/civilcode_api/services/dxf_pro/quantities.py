"""Cuadro de cantidades de acero y concreto por nivel.

Pensado como mejora sobre el paquete CDI Chigorodó: el paquete real no tiene
este cuadro consolidado para el edificio principal (sólo en los kioskos),
y es exactamente lo que el contratista / presupuestador necesita para
cotizar con precisión.

Estructura:
- Secciones: **Concreto** (por tipo de elemento × nivel, m³) y **Acero**
  (por calibre × nivel, kg).
- Columna adicional "Total" por fila; fila "Total" por columna.
- Desperdicio configurable (5-10% por defecto, aplicado al acero).
- Densidad del concreto: 2400 kg/m³ (dato informativo al pie).
- Pesos lineales del acero en kg/m según NSR-10 / catálogo comercial.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from ezdxf.enums import TextEntityAlignment
from ezdxf.layouts import Modelspace

from .document import LAYERS, TEXT_STYLE, TEXT_HEIGHT, TEXT_HEIGHT_BIG


# ─────────────────────────── Pesos lineales del acero NSR-10 C.3.5 / norma AISI
# kg/m — valores nominales del catálogo comercial.
REBAR_WEIGHT_KG_M: dict[str, float] = {
    "#2": 0.249,
    "#3": 0.560,
    "#4": 0.994,
    "#5": 1.552,
    "#6": 2.235,
    "#7": 3.042,
    "#8": 3.973,
    "#9": 5.060,
    "#10": 6.404,
    "#11": 7.907,
}

DEFAULT_REBAR_SET: tuple[str, ...] = (
    "#3", "#4", "#5", "#6", "#7", "#8", "#9", "#10", "#11",
)

CONCRETE_DENSITY_KG_M3 = 2400.0
DEFAULT_DESPERDICIO_PCT = 0.07  # 7 % como punto medio de la práctica 5-10 %


@dataclass
class QuantitiesLevelRow:
    """Un nivel con sus cantidades por tipo de concreto y calibre de acero."""

    name: str                           # "N -0.20", "N +3.10", "N +6.20"
    # m³ por tipo de elemento (keys libres: "Cimentación", "Columnas", "Vigas",
    # "Nervios", "Losas", "Muros"…). Si una key falta se asume 0.
    concrete_by_type_m3: dict[str, float] = field(default_factory=dict)
    # Metros lineales de barra por calibre (keys = labels "#3"…"#11").
    rebar_by_bar_m: dict[str, float] = field(default_factory=dict)


@dataclass
class QuantitiesTableData:
    """Datos para el cuadro consolidado del proyecto."""

    title: str = "CUADRO DE CANTIDADES — CONCRETO Y ACERO"
    subtitle: str = ""
    levels: list[QuantitiesLevelRow] = field(default_factory=list)
    # Tipos de concreto a incluir como columnas de la sección "Concreto".
    concrete_types: tuple[str, ...] = (
        "Cimentación", "Columnas", "Vigas", "Nervios", "Losas",
    )
    rebar_bars: tuple[str, ...] = DEFAULT_REBAR_SET
    desperdicio_pct: float = DEFAULT_DESPERDICIO_PCT
    footnotes: list[str] = field(default_factory=list)


# ─────────────────────────── Layout (metros)

ROW_H = 0.32
HEADER_H = 0.45
TITLE_H = 0.55
NAME_COL_W = 2.20
VALUE_COL_W = 1.15
TOTAL_COL_W = 1.35
PAD = 0.12


def draw_quantities_table(
    msp: Modelspace,
    data: QuantitiesTableData,
    *,
    origin: tuple[float, float] = (0.0, 0.0),
) -> tuple[float, float]:
    """Dibuja el cuadro de cantidades. Devuelve esquina superior derecha.

    Layout:
        TITULO
        -----------
        SECCIÓN CONCRETO (m³)
          Encabezado: [Nivel | Cim. | Col. | Vigas | Nervios | Losas | Total]
          N filas (una por nivel)
          Fila Total
        SECCIÓN ACERO (kg, con desperdicio)
          Encabezado: [Nivel | #3 | #4 | ... | Total]
          N filas
          Fila Total
        Notas al pie
    """
    ox, oy = origin
    n_levels = len(data.levels)
    n_concrete_cols = len(data.concrete_types)
    n_rebar_cols = len(data.rebar_bars)

    # Ancho total
    total_w = (
        NAME_COL_W
        + max(n_concrete_cols, n_rebar_cols) * VALUE_COL_W
        + TOTAL_COL_W
    )

    # Alto total
    concrete_section_h = HEADER_H + (n_levels + 1) * ROW_H + 0.40
    rebar_section_h = HEADER_H + (n_levels + 1) * ROW_H + 0.40
    total_h = (
        TITLE_H
        + concrete_section_h
        + rebar_section_h
        + 0.60 * (max(1, len(data.footnotes)))
    )
    y_cursor = oy + total_h

    # Marco exterior
    msp.add_lwpolyline(
        [
            (ox, oy),
            (ox + total_w, oy),
            (ox + total_w, oy + total_h),
            (ox, oy + total_h),
            (ox, oy),
        ],
        dxfattribs={"layer": LAYERS.TITULO, "closed": 1},
    )

    # Título
    msp.add_text(
        data.title,
        dxfattribs={"layer": LAYERS.TITULO, "style": TEXT_STYLE, "height": TEXT_HEIGHT_BIG},
    ).set_placement(
        (ox + total_w / 2, y_cursor - 0.34),
        align=TextEntityAlignment.MIDDLE_CENTER,
    )
    if data.subtitle:
        msp.add_text(
            data.subtitle,
            dxfattribs={"layer": LAYERS.TEXTO, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.9},
        ).set_placement(
            (ox + total_w / 2, y_cursor - 0.52),
            align=TextEntityAlignment.MIDDLE_CENTER,
        )
    y_cursor -= TITLE_H
    msp.add_line(
        (ox, y_cursor), (ox + total_w, y_cursor),
        dxfattribs={"layer": LAYERS.TITULO},
    )

    # ── Sección CONCRETO
    _draw_section_header(msp, ox, y_cursor, total_w, "CONCRETO (m³)")
    y_cursor -= 0.40

    concrete_cols = [("Nivel", NAME_COL_W)] + [
        (c, VALUE_COL_W) for c in data.concrete_types
    ] + [("Total", TOTAL_COL_W)]
    _draw_table_header(msp, ox, y_cursor, concrete_cols)
    y_cursor -= HEADER_H

    totals_by_type: dict[str, float] = {t: 0.0 for t in data.concrete_types}
    grand_total_concrete = 0.0
    for lvl in data.levels:
        values = [lvl.concrete_by_type_m3.get(t, 0.0) for t in data.concrete_types]
        row_total = sum(values)
        grand_total_concrete += row_total
        for t, v in zip(data.concrete_types, values, strict=True):
            totals_by_type[t] += v
        _draw_data_row(
            msp, ox, y_cursor,
            [lvl.name] + [_fmt(v, 2) for v in values] + [_fmt(row_total, 2, bold=True)],
            [NAME_COL_W] + [VALUE_COL_W] * n_concrete_cols + [TOTAL_COL_W],
        )
        y_cursor -= ROW_H

    # Fila Total concreto
    _draw_totals_row(
        msp, ox, y_cursor,
        ["TOTAL"] + [_fmt(totals_by_type[t], 2) for t in data.concrete_types] + [_fmt(grand_total_concrete, 2)],
        [NAME_COL_W] + [VALUE_COL_W] * n_concrete_cols + [TOTAL_COL_W],
    )
    y_cursor -= ROW_H + 0.20

    # ── Sección ACERO
    _draw_section_header(msp, ox, y_cursor, total_w, f"ACERO (kg · desperdicio {data.desperdicio_pct * 100:.0f} %)")
    y_cursor -= 0.40

    rebar_cols = [("Nivel", NAME_COL_W)] + [
        (b, VALUE_COL_W) for b in data.rebar_bars
    ] + [("Total", TOTAL_COL_W)]
    _draw_table_header(msp, ox, y_cursor, rebar_cols)
    y_cursor -= HEADER_H

    totals_by_bar: dict[str, float] = {b: 0.0 for b in data.rebar_bars}
    grand_total_rebar = 0.0
    desp = 1.0 + data.desperdicio_pct
    for lvl in data.levels:
        kg_values: list[float] = []
        for b in data.rebar_bars:
            m = lvl.rebar_by_bar_m.get(b, 0.0)
            kg = m * REBAR_WEIGHT_KG_M.get(b, 0.0) * desp
            kg_values.append(kg)
            totals_by_bar[b] += kg
        row_total = sum(kg_values)
        grand_total_rebar += row_total
        _draw_data_row(
            msp, ox, y_cursor,
            [lvl.name] + [_fmt(v, 1) for v in kg_values] + [_fmt(row_total, 0, bold=True)],
            [NAME_COL_W] + [VALUE_COL_W] * n_rebar_cols + [TOTAL_COL_W],
        )
        y_cursor -= ROW_H

    # Fila Total acero
    _draw_totals_row(
        msp, ox, y_cursor,
        ["TOTAL"] + [_fmt(totals_by_bar[b], 1) for b in data.rebar_bars] + [_fmt(grand_total_rebar, 0)],
        [NAME_COL_W] + [VALUE_COL_W] * n_rebar_cols + [TOTAL_COL_W],
    )
    y_cursor -= ROW_H + 0.15

    # Notas al pie
    footnotes = list(data.footnotes) or [
        f"Densidad del concreto: {CONCRETE_DENSITY_KG_M3:.0f} kg/m³  ·  "
        f"Pesos lineales según catálogo comercial NSR-10 C.3.5",
    ]
    for note in footnotes:
        msp.add_text(
            note,
            dxfattribs={"layer": LAYERS.TEXTO, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.7},
        ).set_placement((ox + PAD, y_cursor - 0.14),
                        align=TextEntityAlignment.BOTTOM_LEFT)
        y_cursor -= 0.20

    return (ox + total_w, oy + total_h)


# ─────────────────────────── Helpers

def _draw_section_header(msp: Modelspace, ox: float, y_top: float, total_w: float, text: str) -> None:
    """Fondo + texto para separar secciones (Concreto / Acero)."""
    # Línea destacada arriba y abajo
    msp.add_line(
        (ox, y_top - 0.40), (ox + total_w, y_top - 0.40),
        dxfattribs={"layer": LAYERS.TITULO},
    )
    msp.add_text(
        text,
        dxfattribs={"layer": LAYERS.TITULO, "style": TEXT_STYLE, "height": TEXT_HEIGHT_BIG * 0.9},
    ).set_placement((ox + total_w / 2, y_top - 0.22),
                    align=TextEntityAlignment.MIDDLE_CENTER)


def _draw_table_header(msp: Modelspace, ox: float, y_top: float, cols: list[tuple[str, float]]) -> None:
    """Fila de encabezado con etiquetas de columnas."""
    hx = ox
    y_mid = y_top - HEADER_H / 2
    for label, w in cols:
        msp.add_text(
            label,
            dxfattribs={"layer": LAYERS.TITULO, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.82},
        ).set_placement((hx + w / 2, y_mid),
                        align=TextEntityAlignment.MIDDLE_CENTER)
        hx += w
    # Línea bajo el header
    total_w = sum(w for _, w in cols)
    msp.add_line(
        (ox, y_top - HEADER_H), (ox + total_w, y_top - HEADER_H),
        dxfattribs={"layer": LAYERS.TITULO},
    )


def _draw_data_row(
    msp: Modelspace,
    ox: float, y_top: float,
    texts: list[str],
    widths: list[float],
) -> None:
    """Fila normal de datos con separadores tenues."""
    hx = ox
    y_mid = y_top - ROW_H / 2
    for text, w in zip(texts, widths, strict=True):
        msp.add_text(
            text,
            dxfattribs={"layer": LAYERS.TEXTO, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.78},
        ).set_placement((hx + w / 2, y_mid),
                        align=TextEntityAlignment.MIDDLE_CENTER)
        hx += w
    # Línea divisoria tenue bajo la fila
    total_w = sum(widths)
    msp.add_line(
        (ox, y_top - ROW_H), (ox + total_w, y_top - ROW_H),
        dxfattribs={"layer": LAYERS.PROYECCION},
    )


def _draw_totals_row(
    msp: Modelspace,
    ox: float, y_top: float,
    texts: list[str],
    widths: list[float],
) -> None:
    """Fila de totales — negrita visual + línea destacada arriba."""
    total_w = sum(widths)
    # Línea destacada ANTES de la fila (sobre la última fila de datos)
    msp.add_line(
        (ox, y_top), (ox + total_w, y_top),
        dxfattribs={"layer": LAYERS.TITULO},
    )
    hx = ox
    y_mid = y_top - ROW_H / 2
    for text, w in zip(texts, widths, strict=True):
        msp.add_text(
            text,
            dxfattribs={"layer": LAYERS.TITULO, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.85},
        ).set_placement((hx + w / 2, y_mid),
                        align=TextEntityAlignment.MIDDLE_CENTER)
        hx += w
    # Línea destacada bajo la fila de totales
    msp.add_line(
        (ox, y_top - ROW_H), (ox + total_w, y_top - ROW_H),
        dxfattribs={"layer": LAYERS.TITULO},
    )


def _fmt(v: float, decimals: int, *, bold: bool = False) -> str:
    """Formato numérico; si bold se usa en celdas de total (pero el peso va por layer)."""
    if v == 0:
        return "—"
    return f"{v:,.{decimals}f}".replace(",", " ")
