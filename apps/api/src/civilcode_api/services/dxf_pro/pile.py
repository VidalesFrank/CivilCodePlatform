"""Cuadro de pilas excavadas tipo P-1 / P-2 — estilo CDI Chigorodó (P02).

Cada tipo se dibuja como:
- Columna izquierda: alzado esquemático con las 3 zonas de confinamiento
  (lo superior, central, lo inferior) y el dado de cabeza.
- Columna central: sección transversal (circular) con barras longitudinales
  perimetrales y estribo.
- Columna derecha: cuadro de datos (df, dc, Hmín, Lmín, As1, As3, estribos
  por zona, f'c).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from ezdxf.enums import TextEntityAlignment
from ezdxf.layouts import Modelspace

from .document import LAYERS, TEXT_STYLE, TEXT_HEIGHT, TEXT_HEIGHT_BIG


@dataclass
class PileStirrupZone:
    """Una de las 3 zonas de estribos de la pila (superior / central / inferior)."""

    nombre: str                  # "Zona 1 (superior)" / "Central" / "Zona 3 (inferior)"
    longitud_m: float            # Longitud de esta zona del alzado
    estribo: str                 # "E#3@0.10" (cerrado) o "Esp#3@0.08" (espiral)
    cantidad: int = 0            # Cantidad total de ramas/vueltas


@dataclass
class PileTypeData:
    """Datos de un tipo de pila (P-1, P-2…)."""

    nombre: str                  # "P-1"
    df_m: float                  # diámetro de fundación (pila)
    dc_m: float                  # diámetro del dado o columna
    H_min_m: float               # altura mínima (Df)
    L_min_m: float               # longitud mínima total
    as1: str                     # refuerzo longitudinal principal, ej "12#7"
    as3: str = "—"               # refuerzo adicional (gancho suplementario)
    fc_MPa: float = 28.0
    fy_MPa: float = 420.0
    cover_mm: float = 75.0
    zonas: list[PileStirrupZone] = field(default_factory=list)
    descripcion: str = ""


# ─────────────────────────── Layout (metros)

TABLE_W = 7.50
HEADER_H = 1.30
BLOCK_H = 6.00         # altura de la ficha por pila (alzado + sección + cuadro)
ALZADO_W = 2.40
SECCION_W = 2.00
CUADRO_W = 3.10
PAD = 0.10


def draw_pile_schedule(
    msp: Modelspace,
    piles: list[PileTypeData],
    *,
    origin: tuple[float, float] = (0.0, 0.0),
) -> tuple[float, float]:
    """Dibuja el cuadro de pilas para 1..N tipos. Devuelve esquina sup-der."""
    x0, y_top = origin
    y_cursor = y_top

    msp.add_text(
        "CUADRO DE PILAS",
        dxfattribs={"layer": LAYERS.TITULO, "style": TEXT_STYLE, "height": TEXT_HEIGHT_BIG},
    ).set_placement(
        (x0 + TABLE_W / 2, y_cursor + 0.10),
        align=TextEntityAlignment.BOTTOM_CENTER,
    )
    y_cursor -= 0.30

    for pile in piles:
        y_cursor = _draw_single_pile(msp, pile, x0, y_cursor)
        y_cursor -= 0.40

    return (x0 + TABLE_W, y_top)


def _draw_single_pile(msp: Modelspace, pile: PileTypeData, x0: float, y_top: float) -> float:
    """Dibuja una ficha de pila y devuelve el y donde termina."""
    total_h = HEADER_H + BLOCK_H

    # Marco exterior del bloque
    msp.add_lwpolyline(
        [
            (x0, y_top),
            (x0 + TABLE_W, y_top),
            (x0 + TABLE_W, y_top - total_h),
            (x0, y_top - total_h),
            (x0, y_top),
        ],
        dxfattribs={"layer": LAYERS.TITULO, "closed": 1},
    )

    # Cabecera
    msp.add_text(
        pile.nombre,
        dxfattribs={"layer": LAYERS.TITULO, "style": TEXT_STYLE, "height": TEXT_HEIGHT_BIG * 1.1},
    ).set_placement((x0 + PAD, y_top - PAD - TEXT_HEIGHT_BIG),
                    align=TextEntityAlignment.BOTTOM_LEFT)

    info = (
        f"Df = Ø{pile.df_m * 100:.0f} cm   ·   "
        f"Dado Ø{pile.dc_m * 100:.0f} cm   ·   "
        f"H ≥ {pile.H_min_m:.1f} m   ·   "
        f"L ≥ {pile.L_min_m:.1f} m   ·   "
        f"f'c = {pile.fc_MPa:.0f} MPa"
    )
    msp.add_text(
        info,
        dxfattribs={"layer": LAYERS.TEXTO, "style": TEXT_STYLE, "height": TEXT_HEIGHT},
    ).set_placement((x0 + PAD, y_top - PAD - TEXT_HEIGHT_BIG - 0.26),
                    align=TextEntityAlignment.BOTTOM_LEFT)

    if pile.descripcion:
        msp.add_text(
            pile.descripcion,
            dxfattribs={"layer": LAYERS.TEXTO, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.85},
        ).set_placement((x0 + PAD, y_top - PAD - TEXT_HEIGHT_BIG - 0.52),
                        align=TextEntityAlignment.BOTTOM_LEFT)

    # Línea separadora cabecera
    y_head_sep = y_top - HEADER_H
    msp.add_line((x0, y_head_sep), (x0 + TABLE_W, y_head_sep),
                 dxfattribs={"layer": LAYERS.TITULO})

    # Separadores verticales de las 3 columnas
    x_alzado = x0
    x_seccion = x0 + ALZADO_W
    x_cuadro = x_seccion + SECCION_W
    msp.add_line((x_seccion, y_head_sep), (x_seccion, y_top - total_h),
                 dxfattribs={"layer": LAYERS.TITULO})
    msp.add_line((x_cuadro, y_head_sep), (x_cuadro, y_top - total_h),
                 dxfattribs={"layer": LAYERS.TITULO})

    # Encabezados de cada columna
    for x_col, w, title in (
        (x_alzado, ALZADO_W, "Alzado"),
        (x_seccion, SECCION_W, "Sección"),
        (x_cuadro, CUADRO_W, "Refuerzo y datos"),
    ):
        msp.add_text(
            title,
            dxfattribs={"layer": LAYERS.TITULO, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.9},
        ).set_placement((x_col + w / 2, y_head_sep - 0.22),
                        align=TextEntityAlignment.MIDDLE_CENTER)

    # Dibujar alzado (zona superior lo, central, zona inferior lo + dado)
    _draw_pile_elevation(msp, pile, x_alzado + PAD, y_head_sep - 0.45,
                         area_w=ALZADO_W - 2 * PAD, area_h=BLOCK_H - 0.70)

    # Dibujar sección transversal (círculo + barras)
    _draw_pile_cross_section(msp, pile, x_seccion + PAD, y_head_sep - 0.45,
                             area_w=SECCION_W - 2 * PAD, area_h=BLOCK_H - 0.70)

    # Cuadro de refuerzo y datos
    _draw_pile_data_table(msp, pile, x_cuadro + PAD, y_head_sep - 0.35,
                          area_w=CUADRO_W - 2 * PAD, area_h=BLOCK_H - 0.50)

    return y_top - total_h


def _draw_pile_elevation(
    msp: Modelspace,
    pile: PileTypeData,
    x0: float, y_top: float,
    area_w: float, area_h: float,
) -> None:
    """Alzado esquemático con las 3 zonas de confinamiento y el dado."""
    # Alturas relativas de las zonas (sobre `area_h` descontando dado de cabeza).
    dado_h = min(0.35, area_h * 0.08)
    body_h = area_h - dado_h
    total_zonas = sum(z.longitud_m for z in pile.zonas) or pile.L_min_m
    scale = body_h / max(total_zonas, 0.1)

    # Ancho de la pila en el alzado (proporcional a df).
    pile_w = min(area_w * 0.5, pile.df_m * scale)
    cx = x0 + area_w / 2
    y_cursor = y_top - dado_h

    # Dado de cabeza (más ancho que la pila)
    dado_w = min(area_w * 0.9, pile_w * 1.6)
    msp.add_lwpolyline(
        [
            (cx - dado_w / 2, y_top),
            (cx + dado_w / 2, y_top),
            (cx + dado_w / 2, y_top - dado_h),
            (cx - dado_w / 2, y_top - dado_h),
            (cx - dado_w / 2, y_top),
        ],
        dxfattribs={"layer": LAYERS.COLUMNAS, "closed": 1},
    )
    msp.add_text(
        "Dado",
        dxfattribs={"layer": LAYERS.TEXTO, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.75},
    ).set_placement((cx, y_top - dado_h / 2),
                    align=TextEntityAlignment.MIDDLE_CENTER)

    # Cuerpo de la pila: dibuja zona a zona
    for zona in pile.zonas:
        zh = zona.longitud_m * scale
        y_bot = y_cursor - zh
        msp.add_lwpolyline(
            [
                (cx - pile_w / 2, y_cursor),
                (cx + pile_w / 2, y_cursor),
                (cx + pile_w / 2, y_bot),
                (cx - pile_w / 2, y_bot),
                (cx - pile_w / 2, y_cursor),
            ],
            dxfattribs={"layer": LAYERS.COLUMNAS, "closed": 1},
        )
        # Marcar separadores entre zonas con líneas internas discontinuas
        msp.add_line(
            (cx - pile_w / 2, y_bot),
            (cx + pile_w / 2, y_bot),
            dxfattribs={"layer": LAYERS.PROYECCION},
        )
        # Etiqueta de la zona a la izquierda
        msp.add_text(
            f"{zona.nombre}\n{zona.estribo}\n({zona.longitud_m:.2f} m)",
            dxfattribs={"layer": LAYERS.TEXTO, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.75},
        ).set_placement(
            (cx + pile_w / 2 + 0.08, (y_cursor + y_bot) / 2),
            align=TextEntityAlignment.MIDDLE_LEFT,
        )
        y_cursor = y_bot

    # Barra longitudinal esquemática (línea azul por el centro)
    msp.add_line(
        (cx, y_top - dado_h),
        (cx, y_cursor),
        dxfattribs={"layer": LAYERS.REFUERZO},
    )


def _draw_pile_cross_section(
    msp: Modelspace,
    pile: PileTypeData,
    x0: float, y_top: float,
    area_w: float, area_h: float,
) -> None:
    """Sección transversal (círculo + barras + estribo)."""
    cx = x0 + area_w / 2
    cy = y_top - area_h / 2
    scale = min(area_w, area_h) / (pile.df_m * 1.2)
    R = pile.df_m / 2 * scale
    cover_r = (pile.cover_mm / 1000.0) * scale
    r_inner = R - cover_r

    # Círculo exterior (concreto)
    msp.add_circle((cx, cy), R, dxfattribs={"layer": LAYERS.COLUMNAS})
    # Estribo (circular)
    msp.add_circle((cx, cy), r_inner, dxfattribs={"layer": LAYERS.ESTRIBOS})

    # Barras longitudinales distribuidas uniformemente
    # Intenta extraer cantidad del string as1 "12#7" → 12.
    n_bars = 8
    bar_label = pile.as1
    try:
        parts = pile.as1.replace("Ø", "").split("#")
        if len(parts) == 2 and parts[0].strip().isdigit():
            n_bars = int(parts[0].strip())
            bar_label = f"#{parts[1].strip()}"
    except Exception:  # noqa: BLE001
        pass

    bar_radius = max(0.015, 0.012 * scale)
    r_bar = r_inner - bar_radius - 0.01
    for i in range(n_bars):
        theta = (2 * math.pi * i / n_bars) + math.pi / 2
        bx = cx + r_bar * math.cos(theta)
        by = cy + r_bar * math.sin(theta)
        msp.add_circle((bx, by), bar_radius, dxfattribs={"layer": LAYERS.REFUERZO})

    # Etiquetas
    msp.add_text(
        f"Ø{pile.df_m * 100:.0f} cm",
        dxfattribs={"layer": LAYERS.TEXTO, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.9},
    ).set_placement((cx, cy - R - 0.14),
                    align=TextEntityAlignment.MIDDLE_CENTER)
    msp.add_text(
        pile.as1,
        dxfattribs={"layer": LAYERS.REFUERZO, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.9},
    ).set_placement((cx, cy + R + 0.08),
                    align=TextEntityAlignment.BOTTOM_CENTER)


def _draw_pile_data_table(
    msp: Modelspace,
    pile: PileTypeData,
    x0: float, y_top: float,
    area_w: float, area_h: float,
) -> None:
    """Tabla de datos clave de la pila, estilo cuadro de ingeniería."""
    rows = [
        ("Df (pila)", f"Ø{pile.df_m * 100:.0f} cm"),
        ("Dc (dado)", f"Ø{pile.dc_m * 100:.0f} cm"),
        ("H mínima", f"{pile.H_min_m:.2f} m"),
        ("L mínima", f"{pile.L_min_m:.2f} m"),
        ("As1 (longitudinal)", pile.as1),
        ("As3 (adicional)", pile.as3),
        ("f'c", f"{pile.fc_MPa:.0f} MPa"),
        ("fy", f"{pile.fy_MPa:.0f} MPa"),
        ("Recubrimiento", f"{pile.cover_mm:.0f} mm"),
    ]
    # Añadir cada zona como fila "Estribos zona X"
    for i, zona in enumerate(pile.zonas, 1):
        rows.append((f"Estribos zona {i}", f"{zona.estribo} ({zona.longitud_m:.2f} m)"))

    row_h = min(0.35, area_h / max(len(rows), 1))
    y = y_top
    for label, value in rows:
        msp.add_text(
            label,
            dxfattribs={"layer": LAYERS.TEXTO, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.78},
        ).set_placement((x0, y - row_h / 2),
                        align=TextEntityAlignment.MIDDLE_LEFT)
        msp.add_text(
            value,
            dxfattribs={"layer": LAYERS.REFUERZO, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.78},
        ).set_placement((x0 + area_w, y - row_h / 2),
                        align=TextEntityAlignment.MIDDLE_RIGHT)
        y -= row_h
        # Línea divisoria tenue
        msp.add_line(
            (x0, y), (x0 + area_w, y),
            dxfattribs={"layer": LAYERS.PROYECCION},
        )
