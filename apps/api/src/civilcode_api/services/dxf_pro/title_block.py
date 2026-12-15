"""Membrete / caja de título con los 10 cajetines fijos que usa la empresa.

Convención leída del paquete de planos del CDI Chigorodó (empresa Diseño y
Construcciones MYE SAS):

    ┌─────────────────────────┐
    │ PROYECTO                │
    │ OBJETO                  │
    │ EMPRESA                 │
    │ PROPIETARIO             │
    │ CONTIENE                │
    │ DISEÑÓ            (firma)│
    │ REVISÓ                  │
    │ MODIFICACIONES          │
    │ FECHA                   │
    │ ESCALA                  │
    │ PLANO       nn/NN       │
    └─────────────────────────┘

Dimensiones en metros (unidad nativa del dibujo).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from ezdxf.enums import TextEntityAlignment
from ezdxf.layouts import Modelspace

from .document import LAYERS, TEXT_STYLE, TEXT_HEIGHT, TEXT_HEIGHT_BIG


@dataclass
class TitleBlockData:
    """Datos para los 10 cajetines del membrete. Todos opcionales."""

    proyecto: str = ""
    objeto: str = ""
    empresa: str = ""
    propietario: str = ""
    contiene: list[str] = field(default_factory=list)
    diseno: str = ""
    reviso: str = ""
    modificaciones: list[tuple[str, str]] = field(default_factory=list)  # (desc, fecha)
    fecha: str = ""
    escala: str = "Indicada"
    plano_numero: int = 1
    plano_total: int = 1
    tarjeta_profesional: str = ""  # p. ej. "T.P. 011037-0517080 ANT"


# Dimensiones del membrete (metros).
WIDTH = 4.00
PADDING = 0.08


def draw_title_block(
    msp: Modelspace,
    data: TitleBlockData,
    *,
    origin: tuple[float, float],
) -> tuple[float, float]:
    """Dibuja el membrete en `origin` (esquina superior izquierda del bloque).

    Devuelve la esquina inferior izquierda — útil para encadenar con la
    siguiente pieza del layout.
    """
    x0, y_top = origin
    # Lista de cajetines con (titulo, alturas_relativas, lines_fn).
    # Se dibujan de arriba hacia abajo.
    cells: list[tuple[str, float, list[str]]] = [
        ("PROYECTO:", 0.85, [data.proyecto]),
        ("OBJETO:", 0.60, [data.objeto]),
        ("EMPRESA:", 0.85, [data.empresa]),
        ("PROPIETARIO:", 0.70, [data.propietario]),
        ("CONTIENE:", 1.30, data.contiene or [""]),
        ("DISEÑÓ:", 1.30, [data.diseno] + ([data.tarjeta_profesional] if data.tarjeta_profesional else [])),
        ("REVISÓ:", 0.60, [data.reviso]),
        (
            "MODIFICACIONES:",
            max(0.60, 0.25 * (len(data.modificaciones) + 1)),
            [f"{d} — {f}" for d, f in data.modificaciones] or ["—"],
        ),
    ]
    # Fecha, escala, plano son más compactos — van en el mismo grupo final.
    bottom_group_h = 0.55 * 3  # 3 filas de ~0.55m

    total_h = sum(h for _, h, _ in cells) + bottom_group_h
    y = y_top

    # Marco exterior
    msp.add_lwpolyline(
        [
            (x0, y_top),
            (x0 + WIDTH, y_top),
            (x0 + WIDTH, y_top - total_h),
            (x0, y_top - total_h),
            (x0, y_top),
        ],
        dxfattribs={"layer": LAYERS.TITULO, "closed": 1},
    )

    for title, h, lines in cells:
        y -= 0  # posición inicial de este cajetín
        # línea divisoria superior (excepto la primera)
        if y < y_top:
            msp.add_line(
                (x0, y), (x0 + WIDTH, y),
                dxfattribs={"layer": LAYERS.TITULO},
            )
        # título del cajetín (negrita visual mediante altura y estilo)
        msp.add_text(
            title,
            dxfattribs={"layer": LAYERS.TITULO, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.9},
        ).set_placement((x0 + PADDING, y - PADDING - TEXT_HEIGHT * 0.9),
                        align=TextEntityAlignment.BOTTOM_LEFT)
        # contenido
        text_y = y - PADDING - TEXT_HEIGHT * 0.9 - PADDING - TEXT_HEIGHT
        for line in lines:
            if text_y < y - h + PADDING:
                break
            msp.add_text(
                line,
                dxfattribs={"layer": LAYERS.TEXTO, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.95},
            ).set_placement(
                (x0 + PADDING, text_y),
                align=TextEntityAlignment.BOTTOM_LEFT,
            )
            text_y -= TEXT_HEIGHT * 1.3
        y -= h

    # Grupo final: FECHA, ESCALA, PLANO
    for label, value in (
        ("FECHA:", data.fecha or "—"),
        ("ESCALA:", data.escala or "—"),
        ("PLANO:", f"{data.plano_numero:02d}/{data.plano_total:02d}"),
    ):
        msp.add_line(
            (x0, y), (x0 + WIDTH, y),
            dxfattribs={"layer": LAYERS.TITULO},
        )
        msp.add_text(
            label,
            dxfattribs={"layer": LAYERS.TITULO, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.9},
        ).set_placement((x0 + PADDING, y - PADDING - TEXT_HEIGHT * 0.9),
                        align=TextEntityAlignment.BOTTOM_LEFT)
        msp.add_text(
            value,
            dxfattribs={
                "layer": LAYERS.TEXTO,
                "style": TEXT_STYLE,
                "height": TEXT_HEIGHT_BIG if label == "PLANO:" else TEXT_HEIGHT,
            },
        ).set_placement(
            (x0 + WIDTH - PADDING, y - 0.55 + PADDING),
            align=TextEntityAlignment.BOTTOM_RIGHT,
        )
        y -= 0.55

    return (x0, y_top - total_h)
