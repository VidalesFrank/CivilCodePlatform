"""Despiece de viga (elevación + sección transversal) con estilo CC_*.

Replica el formato del paquete CDI Chigorodó:
- Contorno de viga en `CC_VIGAS`.
- Barras longitudinales como LWPOLYLINE con ganchos integrados (`CC_REFUERZO`).
- Estribos como óvalos (block `CC_B_Estribo_A/B`) con cantidad y especificación
  editables vía ATTDEFs.
- Cotas aligned editables (`CC_COTAS`).
- Ejes por tramo con block `CC_B_Eje`.
- Marco de título compacto con nombre de la viga y resumen f'c / fy / recubrimiento.

Entrada: dataclass `BeamDetailData` que el adapter del motor rellena desde el
`DesignResult` del motor Python.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from ezdxf.enums import TextEntityAlignment
from ezdxf.layouts import Modelspace

from .blocks import insert_eje, insert_estribo
from .dims import aligned_dim
from .document import LAYERS, TEXT_STYLE, TEXT_HEIGHT, TEXT_HEIGHT_BIG


# ─────────────────────────── Modelo de datos

@dataclass
class BeamSpan:
    """Un vano de la viga."""

    length_m: float
    axis_label_left: str   # etiqueta del eje izquierdo (p. ej. "A")
    axis_label_right: str  # etiqueta del eje derecho
    # Bastones y barras corridas en cada tramo (ver layout abajo).
    top_bars: str = ""       # descripción, ej. "2#5 + 1#5 (bastón)"
    bottom_bars: str = ""    # ej. "3#5"
    # Estribos: cantidad y especificación por zona (lo_left / central / lo_right).
    stirrups_lo_left: tuple[int, str] = (0, "")   # (qty, "E#3@10cm")
    stirrups_central: tuple[int, str] = (0, "")
    stirrups_lo_right: tuple[int, str] = (0, "")


@dataclass
class BeamDetailData:
    """Datos para el despiece completo de una viga."""

    name: str
    story: str
    section_width_m: float
    section_height_m: float
    fc_MPa: float
    fy_MPa: float
    cover_mm: float
    spans: list[BeamSpan] = field(default_factory=list)


# ─────────────────────────── Layout (metros)

TITLE_W = 2.20
BEAM_H = 0.80  # altura visual de la viga en el dibujo; se ajusta para coincidir con la relación real
Y_BOT = 1.10
Y_TOP = Y_BOT + BEAM_H
Y_EJE = Y_TOP + 0.55                  # centros círculos de eje
Y_DT = Y_TOP + 0.25                   # cota superior (longitudes tramo)
Y_DB1 = Y_BOT - 0.25                  # cota inferior (apoyo + vano)
Y_DB2 = Y_BOT - 0.50                  # cota total

BAR_OFF_TOP = 0.12
BAR_OFF_BOT = 0.10


def draw_beam_detail(
    msp: Modelspace,
    data: BeamDetailData,
    *,
    origin: tuple[float, float] = (0.0, 0.0),
) -> tuple[float, float]:
    """Dibuja el despiece de una viga en `origin` (esquina inferior izquierda del título).

    Devuelve la esquina superior derecha del área dibujada — útil para apilar
    varias vigas en un pliego.
    """
    ox, oy = origin
    # 1) Marco del título (lateral izquierdo)
    msp.add_lwpolyline(
        [
            (ox, oy),
            (ox + TITLE_W, oy),
            (ox + TITLE_W, oy + Y_EJE + 0.3),
            (ox, oy + Y_EJE + 0.3),
            (ox, oy),
        ],
        dxfattribs={"layer": LAYERS.TITULO, "closed": 1},
    )
    # Nombre de la viga (grande)
    msp.add_text(
        data.name,
        dxfattribs={"layer": LAYERS.TITULO, "style": TEXT_STYLE, "height": TEXT_HEIGHT_BIG},
    ).set_placement(
        (ox + TITLE_W / 2, oy + Y_TOP),
        align=TextEntityAlignment.MIDDLE_CENTER,
    )
    # Sección + materiales
    info_lines = [
        f"{data.section_width_m * 100:.0f}×{data.section_height_m * 100:.0f} cm",
        f"f'c = {data.fc_MPa:.0f} MPa",
        f"fy = {data.fy_MPa:.0f} MPa",
        f"rec = {data.cover_mm:.0f} mm",
        f"Piso: {data.story}",
    ]
    y = oy + Y_BOT + 0.10
    for line in info_lines:
        msp.add_text(
            line,
            dxfattribs={"layer": LAYERS.TEXTO, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.9},
        ).set_placement((ox + TITLE_W / 2, y), align=TextEntityAlignment.MIDDLE_CENTER)
        y -= TEXT_HEIGHT * 1.4

    # 2) Dibujar la viga como una línea continua de vanos
    x_cursor = ox + TITLE_W + 0.30
    span_start = x_cursor
    total_length = sum(s.length_m for s in data.spans)
    beam_x_end = x_cursor + total_length

    # Contorno (rectángulo continuo desde el primer apoyo hasta el último)
    msp.add_lwpolyline(
        [
            (x_cursor, oy + Y_BOT),
            (beam_x_end, oy + Y_BOT),
            (beam_x_end, oy + Y_TOP),
            (x_cursor, oy + Y_TOP),
            (x_cursor, oy + Y_BOT),
        ],
        dxfattribs={"layer": LAYERS.VIGAS, "closed": 1},
    )

    # Barras longitudinales horizontales (una línea sup, una inf — simplificado)
    msp.add_line(
        (x_cursor + 0.10, oy + Y_TOP - BAR_OFF_TOP),
        (beam_x_end - 0.10, oy + Y_TOP - BAR_OFF_TOP),
        dxfattribs={"layer": LAYERS.REFUERZO},
    )
    msp.add_line(
        (x_cursor + 0.10, oy + Y_BOT + BAR_OFF_BOT),
        (beam_x_end - 0.10, oy + Y_BOT + BAR_OFF_BOT),
        dxfattribs={"layer": LAYERS.REFUERZO},
    )

    # 3) Por cada tramo: ejes + cotas + estribos + textos de armado
    x_cur = x_cursor
    for i, span in enumerate(data.spans):
        # Eje izquierdo (solo en el primer tramo)
        if i == 0:
            insert_eje(msp, (x_cur, oy + Y_EJE), span.axis_label_left)
            msp.add_line(
                (x_cur, oy + Y_BOT), (x_cur, oy + Y_EJE - 0.18),
                dxfattribs={"layer": LAYERS.EJES},
            )

        x_next = x_cur + span.length_m

        # Eje derecho (siempre)
        insert_eje(msp, (x_next, oy + Y_EJE), span.axis_label_right)
        msp.add_line(
            (x_next, oy + Y_BOT), (x_next, oy + Y_EJE - 0.18),
            dxfattribs={"layer": LAYERS.EJES},
        )

        # Cota superior del tramo
        aligned_dim(
            msp,
            (x_cur, oy + Y_TOP),
            (x_next, oy + Y_TOP),
            (((x_cur + x_next) / 2), oy + Y_DT),
        )

        # Estribos por zona: lo_left / central / lo_right
        lo = 0.10 + span.length_m * 0.25
        center_mid = (x_cur + x_next) / 2
        # Óvalo de zona lo_left
        if span.stirrups_lo_left[0] > 0:
            insert_estribo(
                msp,
                (x_cur + lo / 2, oy + Y_BOT - 0.20),
                f"{span.stirrups_lo_left[0]} est.",
                span.stirrups_lo_left[1] or "—",
            )
        if span.stirrups_central[0] > 0:
            insert_estribo(
                msp,
                (center_mid, oy + Y_BOT - 0.20),
                f"{span.stirrups_central[0]} est.",
                span.stirrups_central[1] or "—",
                block="CC_B_Estribo_B",
            )
        if span.stirrups_lo_right[0] > 0:
            insert_estribo(
                msp,
                (x_next - lo / 2, oy + Y_BOT - 0.20),
                f"{span.stirrups_lo_right[0]} est.",
                span.stirrups_lo_right[1] or "—",
            )

        # Textos de armado (top y bottom)
        if span.top_bars:
            msp.add_text(
                span.top_bars,
                dxfattribs={"layer": LAYERS.REFUERZO, "style": TEXT_STYLE, "height": TEXT_HEIGHT},
            ).set_placement(
                (center_mid, oy + Y_TOP + 0.05),
                align=TextEntityAlignment.BOTTOM_CENTER,
            )
        if span.bottom_bars:
            msp.add_text(
                span.bottom_bars,
                dxfattribs={"layer": LAYERS.REFUERZO, "style": TEXT_STYLE, "height": TEXT_HEIGHT},
            ).set_placement(
                (center_mid, oy + Y_BOT - 0.08),
                align=TextEntityAlignment.TOP_CENTER,
            )

        x_cur = x_next

    # Cota total (debajo de las de vanos)
    aligned_dim(
        msp,
        (x_cursor, oy + Y_BOT),
        (beam_x_end, oy + Y_BOT),
        (((x_cursor + beam_x_end) / 2), oy + Y_DB2),
    )

    return (beam_x_end + 0.30, oy + Y_EJE + 0.3)
