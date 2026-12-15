"""Detalle de nudo viga-columna — NSR-10 C.21.6.2 + C.21.7.

Replica el detalle del P03 del paquete CDI Chigorodó. En lugar de un
isométrico real (difícil de leer en papel y pesado en DXF), se usan dos
vistas ortogonales:

1. **Elevación** — columna vertical con sus barras longitudinales continuas
   atravesando el nudo, dos vigas horizontales entrando por los lados con
   barras superiores e inferiores continuando o terminando con gancho a 90°,
   y los estribos del nudo (zona sombreada) más apretados que fuera.

2. **Sección horizontal del nudo** (planta) — rectángulo de la columna con
   barras en las esquinas y centro de caras + marcado de las vigas entrando
   por X y Y con sus barras.

Más un pequeño cuadro lateral con el armado y el espaciado del nudo
(estribos, ganchos G, etc.).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from ezdxf.enums import TextEntityAlignment
from ezdxf.layouts import Modelspace

from .document import LAYERS, TEXT_STYLE, TEXT_HEIGHT, TEXT_HEIGHT_BIG


@dataclass
class BeamAtJoint:
    """Una viga que entra al nudo por una dirección dada."""

    name: str                  # "V-A" o "V-5"
    b_m: float                 # ancho de la viga
    h_m: float                 # altura de la viga
    top_bars: str              # "3#5"
    bottom_bars: str           # "3#5"
    direccion: str = "x"       # "x" (eje 3/M3) | "y" (eje 2/M2)


@dataclass
class JointDetailData:
    """Datos del detalle de nudo."""

    name: str                             # "N-1" o "Nudo viga-columna tipo A"
    col_b_m: float                        # dimensión de columna en x (b)
    col_h_m: float                        # dimensión de columna en y (h)
    col_long: str                         # "8#6 + 4#7"
    col_est_normal: str                   # "E#3@0.10"
    col_est_nudo: str                     # "E#3@0.08" (más apretado por C.21.7.3)
    joint_est_rows: int = 3               # cantidad de estribos dentro del nudo
    gancho_supl: str = "G#3"
    beams: list[BeamAtJoint] = field(default_factory=list)
    fc_MPa: float = 28.0
    fy_MPa: float = 420.0
    cover_mm: float = 40.0
    descripcion: str = "Nudo viga-columna interior (C.21.7)"


# ─────────────────────────── Layout
BLOCK_W = 10.0
BLOCK_H = 7.00
ELEVACION_W = 4.00    # ancho de la vista en elevación
SECCION_W = 2.60      # ancho de la sección horizontal
CUADRO_W = 3.40       # cuadro lateral con datos


def draw_joint_detail(
    msp: Modelspace,
    data: JointDetailData,
    *,
    origin: tuple[float, float] = (0.0, 0.0),
) -> tuple[float, float]:
    """Dibuja el detalle de nudo viga-columna. Devuelve esquina sup-der."""
    x0, y0 = origin
    y_top = y0 + BLOCK_H

    # Marco exterior
    msp.add_lwpolyline(
        [
            (x0, y0),
            (x0 + BLOCK_W, y0),
            (x0 + BLOCK_W, y_top),
            (x0, y_top),
            (x0, y0),
        ],
        dxfattribs={"layer": LAYERS.TITULO, "closed": 1},
    )

    # Encabezado
    msp.add_text(
        f"DETALLE DE NUDO VIGA-COLUMNA · {data.name}",
        dxfattribs={"layer": LAYERS.TITULO, "style": TEXT_STYLE, "height": TEXT_HEIGHT_BIG},
    ).set_placement(
        (x0 + BLOCK_W / 2, y_top - 0.30),
        align=TextEntityAlignment.MIDDLE_CENTER,
    )
    msp.add_text(
        data.descripcion,
        dxfattribs={"layer": LAYERS.TEXTO, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.85},
    ).set_placement(
        (x0 + BLOCK_W / 2, y_top - 0.48),
        align=TextEntityAlignment.MIDDLE_CENTER,
    )

    y_sep = y_top - 0.62
    msp.add_line((x0, y_sep), (x0 + BLOCK_W, y_sep),
                 dxfattribs={"layer": LAYERS.TITULO})

    # 3 columnas visuales: Elevación | Sección | Cuadro
    x_elev = x0 + 0.20
    x_sec = x_elev + ELEVACION_W
    x_cuadro = x_sec + SECCION_W

    # Separadores verticales
    msp.add_line((x_sec, y_sep), (x_sec, y0),
                 dxfattribs={"layer": LAYERS.PROYECCION})
    msp.add_line((x_cuadro, y_sep), (x_cuadro, y0),
                 dxfattribs={"layer": LAYERS.PROYECCION})

    # Títulos de cada vista
    for xc, w, title in (
        (x_elev, ELEVACION_W, "ELEVACIÓN"),
        (x_sec, SECCION_W, "SECCIÓN A-A"),
        (x_cuadro, CUADRO_W, "ARMADO Y DATOS"),
    ):
        msp.add_text(
            title,
            dxfattribs={"layer": LAYERS.TITULO, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.85},
        ).set_placement((xc + w / 2, y_sep - 0.22),
                        align=TextEntityAlignment.MIDDLE_CENTER)

    _draw_elevation(msp, data, x_elev + 0.10, y_sep - 0.40,
                    area_w=ELEVACION_W - 0.20, area_h=BLOCK_H - 1.20)
    _draw_section(msp, data, x_sec + 0.10, y_sep - 0.40,
                  area_w=SECCION_W - 0.20, area_h=BLOCK_H - 1.20)
    _draw_data_box(msp, data, x_cuadro + 0.15, y_sep - 0.40,
                   area_w=CUADRO_W - 0.30, area_h=BLOCK_H - 1.20)

    return (x0 + BLOCK_W, y_top)


# ─────────────────────────── Elevación

def _draw_elevation(
    msp: Modelspace,
    data: JointDetailData,
    x0: float, y_top: float,
    area_w: float, area_h: float,
) -> None:
    """Columna vertical con viga(s) horizontal(es) entrando. Nudo sombreado."""
    # Dimensiones visibles de la columna (escalado para que llene el área).
    scale = min(area_w / (data.col_b_m + 3.0), area_h / (data.col_h_m + 2.0))
    scale = max(scale, 0.3)

    col_w = data.col_b_m * scale
    # Altura visible de la columna (se asume 2 tramos de ~1.5 m visuales)
    col_total_h = min(area_h * 0.92, 4.0 * scale)

    cx = x0 + area_w / 2
    cy_top = y_top
    cy_bot = cy_top - col_total_h

    # Contorno de columna
    msp.add_lwpolyline(
        [
            (cx - col_w / 2, cy_top),
            (cx + col_w / 2, cy_top),
            (cx + col_w / 2, cy_bot),
            (cx - col_w / 2, cy_bot),
            (cx - col_w / 2, cy_top),
        ],
        dxfattribs={"layer": LAYERS.COLUMNAS, "closed": 1},
    )

    # Altura visible de la viga = h real × scale
    beam_h_visible = 0.0
    beam_x: BeamAtJoint | None = next((b for b in data.beams if b.direccion == "x"), None)
    if beam_x is not None:
        beam_h_visible = beam_x.h_m * scale

    # Nudo = zona de intersección columna/viga (altura = hb_viga) a ~mitad.
    cy_joint_top = cy_top - col_total_h * 0.40
    cy_joint_bot = cy_joint_top - max(beam_h_visible, col_w * 0.9)

    # Vigas horizontales entrando por ambos lados
    if beam_x is not None:
        beam_left_end = x0 + 0.05
        beam_right_end = x0 + area_w - 0.05

        for x_in, x_out, side in (
            (beam_left_end, cx - col_w / 2, "left"),
            (cx + col_w / 2, beam_right_end, "right"),
        ):
            msp.add_lwpolyline(
                [
                    (x_in, cy_joint_top),
                    (x_out, cy_joint_top),
                    (x_out, cy_joint_bot),
                    (x_in, cy_joint_bot),
                    (x_in, cy_joint_top),
                ],
                dxfattribs={"layer": LAYERS.VIGAS, "closed": 1},
            )
            # Barras de viga: top y bottom, continuando hasta el eje de columna
            bar_y_top = cy_joint_top - 0.06
            bar_y_bot = cy_joint_bot + 0.06
            msp.add_line(
                (x_in + 0.05, bar_y_top),
                (cx + (col_w / 2 if side == "left" else -col_w / 2), bar_y_top),
                dxfattribs={"layer": LAYERS.REFUERZO},
            )
            msp.add_line(
                (x_in + 0.05, bar_y_bot),
                (cx + (col_w / 2 if side == "left" else -col_w / 2), bar_y_bot),
                dxfattribs={"layer": LAYERS.REFUERZO},
            )
            # Gancho a 90° al terminar dentro del nudo
            hook_depth = 0.15
            hook_x = cx + (col_w / 2 if side == "left" else -col_w / 2) - (0.0 if side == "left" else 0.0)
            # Pata vertical hacia abajo (desde top) y hacia arriba (desde bot)
            if side == "left":
                msp.add_line((cx + col_w / 2 - 0.01, bar_y_top),
                             (cx + col_w / 2 - 0.01, bar_y_top - hook_depth),
                             dxfattribs={"layer": LAYERS.REFUERZO})
                msp.add_line((cx + col_w / 2 - 0.01, bar_y_bot),
                             (cx + col_w / 2 - 0.01, bar_y_bot + hook_depth),
                             dxfattribs={"layer": LAYERS.REFUERZO})
            else:
                msp.add_line((cx - col_w / 2 + 0.01, bar_y_top),
                             (cx - col_w / 2 + 0.01, bar_y_top - hook_depth),
                             dxfattribs={"layer": LAYERS.REFUERZO})
                msp.add_line((cx - col_w / 2 + 0.01, bar_y_bot),
                             (cx - col_w / 2 + 0.01, bar_y_bot + hook_depth),
                             dxfattribs={"layer": LAYERS.REFUERZO})
            # Etiqueta de la viga en el centro
            msp.add_text(
                beam_x.name,
                dxfattribs={"layer": LAYERS.TITULO, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.8},
            ).set_placement(
                ((x_in + x_out) / 2, (cy_joint_top + cy_joint_bot) / 2),
                align=TextEntityAlignment.MIDDLE_CENTER,
            )

    # Barras longitudinales de la columna (2 líneas a la izq y der + continuas en el nudo)
    for sign in (-1, 1):
        x_bar = cx + sign * (col_w / 2 - 0.06)
        msp.add_line(
            (x_bar, cy_top - 0.03), (x_bar, cy_bot + 0.03),
            dxfattribs={"layer": LAYERS.REFUERZO},
        )

    # Estribos del nudo: líneas horizontales a espaciado más apretado
    nudo_h = cy_joint_top - cy_joint_bot
    n = max(data.joint_est_rows, 2)
    for i in range(n):
        frac = (i + 0.5) / n
        y_est = cy_joint_bot + frac * nudo_h
        msp.add_line(
            (cx - col_w / 2 + 0.03, y_est),
            (cx + col_w / 2 - 0.03, y_est),
            dxfattribs={"layer": LAYERS.ESTRIBOS},
        )

    # Estribos normales (menos apretados) fuera del nudo
    for y_est in [cy_top - col_total_h * 0.1,
                  cy_top - col_total_h * 0.2,
                  cy_bot + col_total_h * 0.1,
                  cy_bot + col_total_h * 0.2]:
        if cy_joint_bot - 0.02 < y_est < cy_joint_top + 0.02:
            continue
        msp.add_line(
            (cx - col_w / 2 + 0.03, y_est),
            (cx + col_w / 2 - 0.03, y_est),
            dxfattribs={"layer": LAYERS.ESTRIBOS},
        )

    # Etiqueta de la columna
    msp.add_text(
        f"Columna {data.col_b_m*100:.0f}x{data.col_h_m*100:.0f}",
        dxfattribs={"layer": LAYERS.TEXTO, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.75},
    ).set_placement(
        (cx, cy_top + 0.08),
        align=TextEntityAlignment.BOTTOM_CENTER,
    )


# ─────────────────────────── Sección horizontal del nudo

def _draw_section(
    msp: Modelspace,
    data: JointDetailData,
    x0: float, y_top: float,
    area_w: float, area_h: float,
) -> None:
    """Sección A-A del nudo: planta mostrando ambas direcciones."""
    scale = min(area_w, area_h) * 0.55 / max(data.col_b_m, data.col_h_m)
    cx = x0 + area_w / 2
    cy = y_top - area_h / 2
    w = data.col_b_m * scale
    h = data.col_h_m * scale

    # Contorno de la columna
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
    # Estribo interno (offset = recubrimiento al eje de la barra)
    off = (data.cover_mm / 1000.0) * scale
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

    # Barras longitudinales: 4 esquinas + 4 caras (intermedias) — simplificado
    r_bar = max(0.025, 0.012 * scale)
    for sx in (-1, 1):
        for sy in (-1, 1):
            msp.add_circle(
                (cx + sx * (w / 2 - 1.5 * off), cy + sy * (h / 2 - 1.5 * off)),
                r_bar,
                dxfattribs={"layer": LAYERS.REFUERZO},
            )
    # Intermedias (una en cada cara, en el eje)
    for x in (cx - w / 2 + 1.5 * off, cx + w / 2 - 1.5 * off):
        msp.add_circle((x, cy), r_bar,
                       dxfattribs={"layer": LAYERS.REFUERZO})
    for y in (cy - h / 2 + 1.5 * off, cy + h / 2 - 1.5 * off):
        msp.add_circle((cx, y), r_bar,
                       dxfattribs={"layer": LAYERS.REFUERZO})

    # Vigas entrando por X (izq y der) como proyecciones punteadas
    beam_x = next((b for b in data.beams if b.direccion == "x"), None)
    beam_y = next((b for b in data.beams if b.direccion == "y"), None)
    if beam_x:
        beam_h_vis = beam_x.h_m * scale
        for xside in (-1, 1):
            msp.add_lwpolyline(
                [
                    (cx + xside * w / 2, cy - beam_h_vis / 2),
                    (cx + xside * (w / 2 + 0.6), cy - beam_h_vis / 2),
                    (cx + xside * (w / 2 + 0.6), cy + beam_h_vis / 2),
                    (cx + xside * w / 2, cy + beam_h_vis / 2),
                ],
                dxfattribs={"layer": LAYERS.PROYECCION, "closed": 0},
            )
    if beam_y:
        beam_h_vis = beam_y.h_m * scale
        for yside in (-1, 1):
            msp.add_lwpolyline(
                [
                    (cx - beam_h_vis / 2, cy + yside * h / 2),
                    (cx - beam_h_vis / 2, cy + yside * (h / 2 + 0.6)),
                    (cx + beam_h_vis / 2, cy + yside * (h / 2 + 0.6)),
                    (cx + beam_h_vis / 2, cy + yside * h / 2),
                ],
                dxfattribs={"layer": LAYERS.PROYECCION, "closed": 0},
            )

    # Etiqueta
    msp.add_text(
        f"{data.col_b_m*100:.0f}×{data.col_h_m*100:.0f}",
        dxfattribs={"layer": LAYERS.TEXTO, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.8},
    ).set_placement((cx, cy - h / 2 - 0.14),
                    align=TextEntityAlignment.MIDDLE_CENTER)


# ─────────────────────────── Cuadro lateral de datos

def _draw_data_box(
    msp: Modelspace,
    data: JointDetailData,
    x0: float, y_top: float,
    area_w: float, area_h: float,
) -> None:
    """Cuadro con armado y espaciamientos del nudo."""
    rows: list[tuple[str, str]] = [
        ("Columna", f"{data.col_b_m*100:.0f}×{data.col_h_m*100:.0f} cm"),
        ("Long. columna", data.col_long),
        ("Estribo normal", data.col_est_normal),
        ("Estribo del nudo", data.col_est_nudo),
        ("# estribos nudo", str(data.joint_est_rows)),
        ("Gancho supl.", data.gancho_supl),
        ("f'c", f"{data.fc_MPa:.0f} MPa"),
        ("fy", f"{data.fy_MPa:.0f} MPa"),
        ("Recubrimiento", f"{data.cover_mm:.0f} mm"),
    ]
    for i, b in enumerate(data.beams, 1):
        rows.append((f"Viga {b.direccion.upper()} {b.name}",
                     f"{b.b_m*100:.0f}×{b.h_m*100:.0f} · {b.top_bars} / {b.bottom_bars}"))

    row_h = min(0.30, area_h / max(len(rows), 1))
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
        msp.add_line(
            (x0, y), (x0 + area_w, y),
            dxfattribs={"layer": LAYERS.PROYECCION},
        )
