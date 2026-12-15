"""Despiece de viga (elevación + sección transversal) con estilo CC_*.

Replica el formato del paquete CDI Chigorodó:
- Contorno de viga en `CC_VIGAS`.
- **Barras longitudinales** con **ganchos integrados** como LWPOLYLINE con
  bulges (arcos de 90°). Pata del gancho 12·db según NSR-10 C.7.1.
- **Bastones** (barras superiores cortas) apilados sobre las barras corridas
  con cota de longitud.
- **Traslapos** como `splice_dim` con texto `TR L=0.xx`.
- Estribos como óvalos (block `CC_B_Estribo_A/B`) con cantidad y especificación
  editables vía ATTDEFs.
- Cotas aligned editables (`CC_COTAS`).
- Ejes por tramo con block `CC_B_Eje`.
- Marco de título compacto con nombre de la viga y resumen f'c / fy / recubrimiento.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from ezdxf.enums import TextEntityAlignment
from ezdxf.layouts import Modelspace

from .blocks import insert_eje, insert_estribo
from .dims import aligned_dim, splice_dim
from .document import LAYERS, TEXT_STYLE, TEXT_HEIGHT, TEXT_HEIGHT_BIG


# ─────────────────────────── Helpers de refuerzo con ganchos

# Longitud de pata del gancho por calibre (m). NSR-10 C.7.1: extensión = 12·db
# para barras longitudinales. Redondeado a 5 cm comercial por calibre.
_HOOK_LEG_BY_BAR: dict[str, float] = {
    "#3": 0.15, "#4": 0.20, "#5": 0.25, "#6": 0.30,
    "#7": 0.35, "#8": 0.40, "#9": 0.45, "#10": 0.50,
}
# Radio interno del doblez (m) — aproxima 6·db para longitudinales.
_HOOK_RADIUS_BY_BAR: dict[str, float] = {
    "#3": 0.06, "#4": 0.08, "#5": 0.10, "#6": 0.12,
    "#7": 0.14, "#8": 0.16, "#9": 0.18, "#10": 0.20,
}


def _bar_polyline_with_hooks(
    msp,
    x_start: float, y: float, x_end: float,
    *,
    hook_down_at_start: bool = True,
    hook_down_at_end: bool = True,
    bar_label: str = "#5",
    layer: str = LAYERS.REFUERZO,
) -> None:
    """Dibuja una barra como LWPOLYLINE con ganchos a 90° integrados.

    Los ganchos apuntan hacia abajo si `hook_down_at_start/end=True` (barras
    superiores). Si fuesen inferiores se dibujaría con `False` y el gancho
    apuntaría hacia arriba — ezdxf no requiere más que invertir el signo de la
    pata.
    """
    leg = _HOOK_LEG_BY_BAR.get(bar_label, 0.20)
    sign = -1.0 if hook_down_at_start else 1.0
    # Vértices con bulges de 1 (arco de 90° CCW cuando la polyline va en +x).
    # La convención ezdxf: bulge > 0 gira CCW; en el extremo izquierdo el bulge
    # debe ser negativo para que el arco quede hacia abajo.
    sign_end = -1.0 if hook_down_at_end else 1.0
    verts = [
        (x_start, y + sign * leg, 0, 0, 0),            # fin del gancho izquierdo
        (x_start, y, 0, 0, sign),                       # esquina sup del arco CI
        (x_end, y, 0, 0, sign_end),                     # esquina sup del arco CD
        (x_end, y + sign_end * leg, 0, 0, 0),           # fin del gancho derecho
    ]
    msp.add_lwpolyline(
        verts,
        format="xyseb",
        dxfattribs={"layer": layer},
    )


def _draw_baston(
    msp,
    x_center: float, y: float,
    length_m: float, caption: str,
) -> None:
    """Dibuja un bastón (barra corta) sobre las barras corridas con su cota."""
    x_a = x_center - length_m / 2
    x_b = x_center + length_m / 2
    # Pequeño offset vertical sobre la línea de las barras corridas
    y_baston = y + 0.07
    msp.add_line((x_a, y_baston), (x_b, y_baston),
                 dxfattribs={"layer": LAYERS.REFUERZO})
    if caption:
        msp.add_text(
            caption,
            dxfattribs={"layer": LAYERS.REFUERZO, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.85},
        ).set_placement(
            (x_center, y_baston + 0.03),
            align=TextEntityAlignment.BOTTOM_CENTER,
        )
    # Cota de la longitud por debajo del bastón
    aligned_dim(
        msp,
        (x_a, y_baston),
        (x_b, y_baston),
        (x_center, y_baston - 0.12),
    )


# ─────────────────────────── Modelo de datos

@dataclass
class BeamSpan:
    """Un vano de la viga."""

    length_m: float
    axis_label_left: str   # etiqueta del eje izquierdo (p. ej. "A")
    axis_label_right: str  # etiqueta del eje derecho
    # Textos de armado por tramo (información legible).
    top_bars: str = ""       # descripción, ej. "2#5 + 1#5 (bastón)"
    bottom_bars: str = ""    # ej. "3#5"
    # Estribos: cantidad y especificación por zona (lo_left / central / lo_right).
    stirrups_lo_left: tuple[int, str] = (0, "")   # (qty, "E#3@10cm")
    stirrups_central: tuple[int, str] = (0, "")
    stirrups_lo_right: tuple[int, str] = (0, "")
    # Bastones (barras superiores cortas) con su longitud y posición relativa.
    # Lista de (longitud_m, offset_desde_apoyo_izq_m, caption). Si vacía, no se dibujan.
    bastones_sup: list[tuple[float, float, str]] = field(default_factory=list)
    # Traslapos de barras corridas sup/inf (lista de (x_centro_m, L_traslapo_m, caption)).
    traslapos_sup: list[tuple[float, float, str]] = field(default_factory=list)
    traslapos_inf: list[tuple[float, float, str]] = field(default_factory=list)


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

    # Barras longitudinales (polyline con ganchos a 90° integrados).
    y_bar_top = oy + Y_TOP - BAR_OFF_TOP
    y_bar_bot = oy + Y_BOT + BAR_OFF_BOT
    # Corridas superiores: ganchos hacia abajo
    _bar_polyline_with_hooks(
        msp,
        x_cursor + 0.05, y_bar_top, beam_x_end - 0.05,
        hook_down_at_start=True, hook_down_at_end=True,
        bar_label="#5",
    )
    # Corridas inferiores: ganchos hacia arriba
    _bar_polyline_with_hooks(
        msp,
        x_cursor + 0.05, y_bar_bot, beam_x_end - 0.05,
        hook_down_at_start=False, hook_down_at_end=False,
        bar_label="#5",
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

        # Bastones superiores del tramo (longitud + caption)
        for length_m, offset_m, caption in span.bastones_sup:
            x_center_baston = x_cur + offset_m
            _draw_baston(msp, x_center_baston, y_bar_top + 0.02, length_m, caption)

        # Traslapos: splice_dim con texto TR L=xx
        for x_offset, L, caption in span.traslapos_sup:
            x_mid = x_cur + x_offset
            splice_dim(
                msp,
                (x_mid - L / 2, y_bar_top),
                (x_mid + L / 2, y_bar_top),
                (x_mid, y_bar_top + 0.14),
                caption or f"TR L={L:.2f}",
            )
        for x_offset, L, caption in span.traslapos_inf:
            x_mid = x_cur + x_offset
            splice_dim(
                msp,
                (x_mid - L / 2, y_bar_bot),
                (x_mid + L / 2, y_bar_bot),
                (x_mid, y_bar_bot - 0.14),
                caption or f"TR L={L:.2f}",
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
