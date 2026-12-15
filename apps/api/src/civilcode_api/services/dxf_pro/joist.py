"""Despiece de nervio (N-T 0.10×0.40, N-B 0.15×0.40) — estilo CDI Chigorodó.

Más compacto que el de viga porque el patrón real en los planos P07/P08/P11
muestra los nervios con:
- Nombre y sección a la izquierda (cuadro sencillo).
- Elevación con refuerzo longitudinal superior / inferior.
- Un bloque de estribos "Es 1" (a veces E#2 en nervios).
- Cotas de longitudes y, cuando aplica, bastones.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from ezdxf.enums import TextEntityAlignment
from ezdxf.layouts import Modelspace

from .blocks import insert_estribo
from .dims import aligned_dim
from .document import LAYERS, TEXT_STYLE, TEXT_HEIGHT, TEXT_HEIGHT_BIG


@dataclass
class JoistDetailData:
    """Datos para el despiece de un nervio."""

    name: str                      # "N-C'A" o "NB-B1"
    story: str                     # "Piso 2"
    section_type: str              # "N-T" | "N-B"
    width_m: float                 # 0.10 o 0.15
    height_m: float                # 0.40
    fc_MPa: float = 21.0
    fy_MPa: float = 420.0
    cover_mm: float = 25.0
    top_bars: str = "1#5"
    bottom_bars: str = "1#5"
    length_m: float = 4.0
    stirrup_qty: int = 20
    stirrup_spec: str = "E#3@0.25"
    bastones_sup: list[tuple[float, float, str]] = field(default_factory=list)


# ─────────────────────────── Layout
TITLE_W = 1.60
NERVIO_H = 0.50
Y_BOT = 1.00
Y_TOP = Y_BOT + NERVIO_H
Y_DT = Y_TOP + 0.20
Y_DB = Y_BOT - 0.25

BAR_OFF_TOP = 0.08
BAR_OFF_BOT = 0.08


def draw_joist_detail(
    msp: Modelspace,
    joist: JoistDetailData,
    *,
    origin: tuple[float, float] = (0.0, 0.0),
) -> tuple[float, float]:
    """Dibuja un nervio en `origin` (esquina inferior izquierda del título)."""
    ox, oy = origin

    # Cuadro de título
    msp.add_lwpolyline(
        [
            (ox, oy),
            (ox + TITLE_W, oy),
            (ox + TITLE_W, oy + Y_DT + 0.30),
            (ox, oy + Y_DT + 0.30),
            (ox, oy),
        ],
        dxfattribs={"layer": LAYERS.TITULO, "closed": 1},
    )
    msp.add_text(
        joist.name,
        dxfattribs={"layer": LAYERS.TITULO, "style": TEXT_STYLE, "height": TEXT_HEIGHT_BIG},
    ).set_placement(
        (ox + TITLE_W / 2, oy + Y_TOP),
        align=TextEntityAlignment.MIDDLE_CENTER,
    )
    info_lines = [
        f"{joist.section_type} {joist.width_m * 100:.0f}×{joist.height_m * 100:.0f}",
        f"f'c = {joist.fc_MPa:.0f} MPa",
        f"rec = {joist.cover_mm:.0f} mm",
        f"Piso: {joist.story}",
    ]
    y_info = oy + Y_BOT + 0.05
    for line in info_lines:
        msp.add_text(
            line,
            dxfattribs={"layer": LAYERS.TEXTO, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.85},
        ).set_placement(
            (ox + TITLE_W / 2, y_info),
            align=TextEntityAlignment.MIDDLE_CENTER,
        )
        y_info -= TEXT_HEIGHT * 1.3

    # Nervio: contorno
    x_start = ox + TITLE_W + 0.25
    x_end = x_start + joist.length_m
    msp.add_lwpolyline(
        [
            (x_start, oy + Y_BOT),
            (x_end, oy + Y_BOT),
            (x_end, oy + Y_TOP),
            (x_start, oy + Y_TOP),
            (x_start, oy + Y_BOT),
        ],
        dxfattribs={"layer": LAYERS.VIGAS, "closed": 1},
    )

    # Barras sup / inf
    y_top_bar = oy + Y_TOP - BAR_OFF_TOP
    y_bot_bar = oy + Y_BOT + BAR_OFF_BOT
    msp.add_line(
        (x_start + 0.05, y_top_bar), (x_end - 0.05, y_top_bar),
        dxfattribs={"layer": LAYERS.REFUERZO},
    )
    msp.add_line(
        (x_start + 0.05, y_bot_bar), (x_end - 0.05, y_bot_bar),
        dxfattribs={"layer": LAYERS.REFUERZO},
    )

    # Textos de armado
    x_mid = (x_start + x_end) / 2
    msp.add_text(
        joist.top_bars,
        dxfattribs={"layer": LAYERS.REFUERZO, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.9},
    ).set_placement(
        (x_mid, oy + Y_TOP + 0.04),
        align=TextEntityAlignment.BOTTOM_CENTER,
    )
    msp.add_text(
        joist.bottom_bars,
        dxfattribs={"layer": LAYERS.REFUERZO, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.9},
    ).set_placement(
        (x_mid, oy + Y_BOT - 0.05),
        align=TextEntityAlignment.TOP_CENTER,
    )

    # Un solo óvalo de estribos central
    insert_estribo(
        msp,
        (x_mid, oy + Y_BOT - 0.20),
        f"{joist.stirrup_qty} est.",
        joist.stirrup_spec,
    )

    # Bastones superiores
    for length_m, offset_m, caption in joist.bastones_sup:
        xc = x_start + offset_m
        y_baston = y_top_bar + 0.04
        msp.add_line(
            (xc - length_m / 2, y_baston), (xc + length_m / 2, y_baston),
            dxfattribs={"layer": LAYERS.REFUERZO},
        )
        if caption:
            msp.add_text(
                caption,
                dxfattribs={"layer": LAYERS.REFUERZO, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.75},
            ).set_placement((xc, y_baston + 0.03),
                            align=TextEntityAlignment.BOTTOM_CENTER)

    # Cota total
    aligned_dim(
        msp,
        (x_start, oy + Y_BOT),
        (x_end, oy + Y_BOT),
        (x_mid, oy + Y_DB),
    )

    return (x_end + 0.30, oy + Y_DT + 0.30)
