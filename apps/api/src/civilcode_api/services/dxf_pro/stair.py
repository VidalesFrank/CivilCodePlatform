"""Despiece de escalera — estilo CDI Chigorodó (P16).

El patrón real del plano P16:
- Tramos rectos con descanso intermedio.
- Refuerzo superior (negativo) a lo largo del descanso y de los apoyos.
- Refuerzo inferior (positivo) a lo largo del tramo.
- Bastones de anclaje en los apoyos.
- Peldaños: refuerzo transversal a cada huella.
- Cotas de longitudes de corte.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from ezdxf.enums import TextEntityAlignment
from ezdxf.layouts import Modelspace

from .dims import aligned_dim
from .document import LAYERS, TEXT_STYLE, TEXT_HEIGHT, TEXT_HEIGHT_BIG


@dataclass
class StairFlight:
    """Un tramo de la escalera (p. ej. piso 1 → descanso)."""

    nombre: str
    length_m: float            # Longitud inclinada total del tramo
    rise_m: float              # Elevación vertical total del tramo
    thickness_m: float = 0.15  # Espesor de la losa
    top_bars: str = ""         # ej. "7#4@0.20 L=4.80"
    bottom_bars: str = ""      # ej. "7#4@0.20 L=2.20"
    peldanos_bars: str = ""    # ej. "12#3@0.25"
    bastones: list[tuple[float, float, str]] = field(default_factory=list)


@dataclass
class StairDetailData:
    """Datos para el despiece completo de una escalera."""

    name: str                       # "E-1"
    descanso_length_m: float = 1.20
    fc_MPa: float = 21.0
    fy_MPa: float = 420.0
    cover_mm: float = 25.0
    flights: list[StairFlight] = field(default_factory=list)


# ─────────────────────────── Layout
TITLE_W = 2.00
Y_BASE = 0.60         # Y de referencia de la escalera
X_PAD = 0.50          # margen izquierdo


def draw_stair_detail(
    msp: Modelspace,
    stair: StairDetailData,
    *,
    origin: tuple[float, float] = (0.0, 0.0),
) -> tuple[float, float]:
    """Dibuja la escalera en `origin`. Devuelve esquina sup-der."""
    ox, oy = origin
    # Cuadro de título
    total_length = sum(f.length_m for f in stair.flights) + stair.descanso_length_m
    total_rise = sum(f.rise_m for f in stair.flights)
    ymax = oy + Y_BASE + total_rise + 0.80

    msp.add_lwpolyline(
        [
            (ox, oy),
            (ox + TITLE_W, oy),
            (ox + TITLE_W, ymax),
            (ox, ymax),
            (ox, oy),
        ],
        dxfattribs={"layer": LAYERS.TITULO, "closed": 1},
    )
    msp.add_text(
        stair.name,
        dxfattribs={"layer": LAYERS.TITULO, "style": TEXT_STYLE, "height": TEXT_HEIGHT_BIG},
    ).set_placement(
        (ox + TITLE_W / 2, oy + Y_BASE + 0.40),
        align=TextEntityAlignment.MIDDLE_CENTER,
    )
    for i, line in enumerate((
        "Escalera",
        f"f'c = {stair.fc_MPa:.0f} MPa",
        f"fy = {stair.fy_MPa:.0f} MPa",
        f"rec = {stair.cover_mm:.0f} mm",
        f"Descanso {stair.descanso_length_m:.2f} m",
    )):
        msp.add_text(
            line,
            dxfattribs={"layer": LAYERS.TEXTO, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.85},
        ).set_placement(
            (ox + TITLE_W / 2, oy + Y_BASE - 0.20 - i * 0.22),
            align=TextEntityAlignment.MIDDLE_CENTER,
        )

    # Dibujar tramos: tramo 1 (inclinado) → descanso (horizontal) → tramo 2 (inclinado)
    x_cursor = ox + TITLE_W + X_PAD
    y_cursor = oy + Y_BASE
    for i, flight in enumerate(stair.flights):
        x_end = x_cursor + flight.length_m
        y_end = y_cursor + flight.rise_m
        # Losa inclinada (rectángulo simple con esquina sup-izq y sup-der como línea)
        t = flight.thickness_m
        msp.add_lwpolyline(
            [
                (x_cursor, y_cursor),
                (x_end, y_end),
                (x_end, y_end + t),
                (x_cursor, y_cursor + t),
                (x_cursor, y_cursor),
            ],
            dxfattribs={"layer": LAYERS.VIGAS, "closed": 1},
        )
        # Refuerzo inferior
        msp.add_line(
            (x_cursor + 0.05, y_cursor + 0.04),
            (x_end - 0.05, y_end + 0.04),
            dxfattribs={"layer": LAYERS.REFUERZO},
        )
        # Refuerzo superior
        msp.add_line(
            (x_cursor + 0.05, y_cursor + t - 0.04),
            (x_end - 0.05, y_end + t - 0.04),
            dxfattribs={"layer": LAYERS.REFUERZO},
        )

        mid_x = (x_cursor + x_end) / 2
        mid_y = (y_cursor + y_end) / 2 + t / 2

        # Etiquetas de armado
        if flight.top_bars:
            msp.add_text(
                f"Sup: {flight.top_bars}",
                dxfattribs={"layer": LAYERS.REFUERZO, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.85},
            ).set_placement((mid_x, mid_y + t + 0.08),
                            align=TextEntityAlignment.BOTTOM_CENTER)
        if flight.bottom_bars:
            msp.add_text(
                f"Inf: {flight.bottom_bars}",
                dxfattribs={"layer": LAYERS.REFUERZO, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.85},
            ).set_placement((mid_x, mid_y - t - 0.08),
                            align=TextEntityAlignment.TOP_CENTER)
        if flight.peldanos_bars:
            msp.add_text(
                f"Peldaños: {flight.peldanos_bars}",
                dxfattribs={"layer": LAYERS.TEXTO, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.75},
            ).set_placement((mid_x, mid_y),
                            align=TextEntityAlignment.MIDDLE_CENTER)

        # Cota de la proyección horizontal del tramo
        aligned_dim(
            msp,
            (x_cursor, y_cursor),
            (x_end, y_cursor),
            (mid_x, y_cursor - 0.25),
        )

        # Descanso después de cada tramo, excepto el último.
        if i < len(stair.flights) - 1:
            x_desc_start = x_end
            x_desc_end = x_desc_start + stair.descanso_length_m
            msp.add_lwpolyline(
                [
                    (x_desc_start, y_end),
                    (x_desc_end, y_end),
                    (x_desc_end, y_end + t),
                    (x_desc_start, y_end + t),
                    (x_desc_start, y_end),
                ],
                dxfattribs={"layer": LAYERS.VIGAS, "closed": 1},
            )
            # Refuerzo superior y inferior horizontales en el descanso
            msp.add_line(
                (x_desc_start + 0.05, y_end + 0.04),
                (x_desc_end - 0.05, y_end + 0.04),
                dxfattribs={"layer": LAYERS.REFUERZO},
            )
            msp.add_line(
                (x_desc_start + 0.05, y_end + t - 0.04),
                (x_desc_end - 0.05, y_end + t - 0.04),
                dxfattribs={"layer": LAYERS.REFUERZO},
            )
            msp.add_text(
                "Descanso",
                dxfattribs={"layer": LAYERS.TEXTO, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.8},
            ).set_placement(
                ((x_desc_start + x_desc_end) / 2, y_end + t / 2),
                align=TextEntityAlignment.MIDDLE_CENTER,
            )
            x_cursor = x_desc_end
            y_cursor = y_end
        else:
            x_cursor = x_end
            y_cursor = y_end

    return (x_cursor + 0.30, ymax)
