"""Despiece de zapata aislada — planta + 2 cortes + cuadro de datos.

Formato tradicional para cimentaciones superficiales:
- Planta de la zapata con la parrilla de barras inferior en ambas direcciones
  y el pedestal/columna en el centro.
- Corte A-A transversal (por la dirección Y): zapata vista de perfil con la
  parrilla visible desde el lado largo, pedestal arriba con anclaje y cota
  de h de zapata + Df (profundidad de desplante).
- Corte B-B longitudinal (por la dirección X): la vista rotada 90°.
- Cuadro de datos a la derecha con L, B, h, Df, materiales y despiece.

Complemento del catálogo de cimentaciones. Las pilas excavadas ya están en
`pile.py`; esto es para zapatas aisladas (Z-1, Z-2, …) del tipo P02 del CDI
Chigorodó.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from ezdxf.enums import TextEntityAlignment
from ezdxf.layouts import Modelspace

from .details import _draw_hatch_concrete
from .dims import aligned_dim
from .document import LAYERS, TEXT_STYLE, TEXT_HEIGHT, TEXT_HEIGHT_BIG


@dataclass
class FootingDetailData:
    """Datos de una zapata aislada."""

    name: str = "Z-1"
    L_m: float = 2.00                # dimensión en X (larga)
    B_m: float = 2.00                # dimensión en Y (corta)
    h_m: float = 0.50                # altura de la zapata
    Df_m: float = 1.50               # profundidad de desplante
    column_b_m: float = 0.40         # columna que llega (en X)
    column_h_m: float = 0.50         # columna que llega (en Y)
    rebar_x: str = "12#5@0.15"       # parrilla sentido X (en cara inferior)
    rebar_y: str = "12#5@0.15"       # parrilla sentido Y
    column_anchor: str = "4#6 + 4#5 anclados"
    fc_MPa: float = 21.0
    fy_MPa: float = 420.0
    cover_mm: float = 75.0           # recubrimiento al fondo
    descripcion: str = "Zapata aislada - carga típica"


# ─────────────────────────── Layout
BLOCK_W = 11.0
BLOCK_H = 7.50


def draw_footing_detail(
    msp: Modelspace,
    data: FootingDetailData | None = None,
    *,
    origin: tuple[float, float] = (0.0, 0.0),
) -> tuple[float, float]:
    """Dibuja el despiece completo. Devuelve esquina sup-der."""
    data = data or FootingDetailData()
    x0, y0 = origin
    y_top = y0 + BLOCK_H

    # Marco exterior
    msp.add_lwpolyline(
        [(x0, y0), (x0 + BLOCK_W, y0),
         (x0 + BLOCK_W, y_top), (x0, y_top), (x0, y0)],
        dxfattribs={"layer": LAYERS.TITULO, "closed": 1},
    )

    # Cabecera
    msp.add_text(
        f"DESPIECE DE ZAPATA · {data.name}",
        dxfattribs={"layer": LAYERS.TITULO, "style": TEXT_STYLE, "height": TEXT_HEIGHT_BIG},
    ).set_placement(
        (x0 + BLOCK_W / 2, y_top - 0.30),
        align=TextEntityAlignment.MIDDLE_CENTER,
    )
    msp.add_text(
        f"{data.L_m * 100:.0f}×{data.B_m * 100:.0f}×{data.h_m * 100:.0f} cm   ·   "
        f"f'c = {data.fc_MPa:.0f} MPa   ·   fy = {data.fy_MPa:.0f} MPa   ·   "
        f"rec = {data.cover_mm:.0f} mm   ·   Df = {data.Df_m:.2f} m",
        dxfattribs={"layer": LAYERS.TEXTO, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.9},
    ).set_placement(
        (x0 + BLOCK_W / 2, y_top - 0.52),
        align=TextEntityAlignment.MIDDLE_CENTER,
    )
    y_sep = y_top - 0.65
    msp.add_line((x0, y_sep), (x0 + BLOCK_W, y_sep),
                 dxfattribs={"layer": LAYERS.TITULO})

    # Layout: 2×2 cuadrantes
    # Cuadrante 1 (sup-izq): PLANTA
    # Cuadrante 2 (sup-der): CORTE A-A
    # Cuadrante 3 (inf-izq): CORTE B-B
    # Cuadrante 4 (inf-der): CUADRO DE DATOS
    quad_w = (BLOCK_W - 0.40) / 2
    quad_h = (BLOCK_H - 0.80) / 2

    x_left = x0 + 0.20
    x_right = x_left + quad_w + 0.00
    y_upper = y_sep
    y_lower = y_sep - quad_h

    # Separadores internos
    msp.add_line((x0 + BLOCK_W / 2, y_sep), (x0 + BLOCK_W / 2, y0),
                 dxfattribs={"layer": LAYERS.PROYECCION})
    msp.add_line((x0, y_lower), (x0 + BLOCK_W, y_lower),
                 dxfattribs={"layer": LAYERS.PROYECCION})

    # Títulos de cada cuadrante
    for xc, yc, label in (
        (x_left + quad_w / 2, y_upper - 0.15, "PLANTA"),
        (x_right + quad_w / 2, y_upper - 0.15, "CORTE A-A  (trasversal)"),
        (x_left + quad_w / 2, y_lower - 0.15, "CORTE B-B  (longitudinal)"),
        (x_right + quad_w / 2, y_lower - 0.15, "CUADRO DE DATOS"),
    ):
        msp.add_text(
            label,
            dxfattribs={"layer": LAYERS.TITULO, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.85},
        ).set_placement(
            (xc, yc),
            align=TextEntityAlignment.MIDDLE_CENTER,
        )

    # Dibujar cada cuadrante
    _draw_footing_planta(
        msp, data,
        x_left + 0.15, y_upper - 0.30,
        quad_w - 0.30, quad_h - 0.45,
    )
    _draw_footing_corte_AA(
        msp, data,
        x_right + 0.15, y_upper - 0.30,
        quad_w - 0.30, quad_h - 0.45,
    )
    _draw_footing_corte_BB(
        msp, data,
        x_left + 0.15, y_lower - 0.30,
        quad_w - 0.30, quad_h - 0.45,
    )
    _draw_footing_data_table(
        msp, data,
        x_right + 0.20, y_lower - 0.30,
        quad_w - 0.40, quad_h - 0.45,
    )

    return (x0 + BLOCK_W, y_top)


# ─────────────────────────── Planta

def _draw_footing_planta(
    msp: Modelspace,
    data: FootingDetailData,
    x0: float, y_top: float,
    area_w: float, area_h: float,
) -> None:
    """Vista en planta con parrilla de barras y pedestal central."""
    scale = min(area_w / data.L_m, area_h / data.B_m) * 0.75
    L = data.L_m * scale
    B = data.B_m * scale
    col_w = data.column_b_m * scale
    col_h = data.column_h_m * scale

    cx = x0 + area_w / 2
    cy = y_top - area_h / 2

    # Contorno de la zapata
    foot_verts = [
        (cx - L / 2, cy - B / 2),
        (cx + L / 2, cy - B / 2),
        (cx + L / 2, cy + B / 2),
        (cx - L / 2, cy + B / 2),
        (cx - L / 2, cy - B / 2),
    ]
    msp.add_lwpolyline(foot_verts, dxfattribs={"layer": LAYERS.COLUMNAS, "closed": 1})

    # Columna central (visible como un cuadrado fuerte)
    msp.add_lwpolyline(
        [
            (cx - col_w / 2, cy - col_h / 2),
            (cx + col_w / 2, cy - col_h / 2),
            (cx + col_w / 2, cy + col_h / 2),
            (cx - col_w / 2, cy + col_h / 2),
            (cx - col_w / 2, cy - col_h / 2),
        ],
        dxfattribs={"layer": LAYERS.TITULO, "closed": 1},
    )
    # Hatch del pedestal
    hatch = msp.add_hatch(color=40, dxfattribs={"layer": LAYERS.TITULO})
    hatch.paths.add_polyline_path(
        [
            (cx - col_w / 2, cy - col_h / 2),
            (cx + col_w / 2, cy - col_h / 2),
            (cx + col_w / 2, cy + col_h / 2),
            (cx - col_w / 2, cy + col_h / 2),
        ],
        is_closed=True,
    )

    # Parrilla de barras: líneas finas en ambas direcciones.
    # Dirección X (barras paralelas a X) — líneas horizontales
    n_bars_y = _count_bars(data.rebar_y)
    cover_vis = max(0.03, (data.cover_mm / 1000.0) * scale)
    inset = cover_vis + 0.02
    for i in range(n_bars_y):
        frac = (i + 0.5) / n_bars_y
        y_bar = cy - B / 2 + inset + frac * (B - 2 * inset)
        msp.add_line(
            (cx - L / 2 + inset, y_bar), (cx + L / 2 - inset, y_bar),
            dxfattribs={"layer": LAYERS.REFUERZO},
        )
    # Dirección Y (barras paralelas a Y) — líneas verticales
    n_bars_x = _count_bars(data.rebar_x)
    for i in range(n_bars_x):
        frac = (i + 0.5) / n_bars_x
        x_bar = cx - L / 2 + inset + frac * (L - 2 * inset)
        msp.add_line(
            (x_bar, cy - B / 2 + inset), (x_bar, cy + B / 2 - inset),
            dxfattribs={"layer": LAYERS.REFUERZO},
        )

    # Cotas L y B
    aligned_dim(msp,
        (cx - L / 2, cy - B / 2),
        (cx + L / 2, cy - B / 2),
        (cx, cy - B / 2 - 0.30),
        override_text=f"L = {data.L_m * 100:.0f}",
    )
    aligned_dim(msp,
        (cx - L / 2, cy - B / 2),
        (cx - L / 2, cy + B / 2),
        (cx - L / 2 - 0.30, cy),
        override_text=f"B = {data.B_m * 100:.0f}",
    )

    # Marcas de corte A-A y B-B (líneas con flechas)
    # A-A: corte transversal (plano X-Z)
    msp.add_line((cx - L / 2 - 0.15, cy), (cx + L / 2 + 0.15, cy),
                 dxfattribs={"layer": LAYERS.EJES})
    msp.add_text("A", dxfattribs={"layer": LAYERS.TITULO, "style": TEXT_STYLE,
                                   "height": TEXT_HEIGHT * 0.9}).set_placement(
        (cx + L / 2 + 0.25, cy),
        align=TextEntityAlignment.MIDDLE_CENTER,
    )
    # B-B: corte longitudinal (plano Y-Z)
    msp.add_line((cx, cy - B / 2 - 0.15), (cx, cy + B / 2 + 0.15),
                 dxfattribs={"layer": LAYERS.EJES})
    msp.add_text("B", dxfattribs={"layer": LAYERS.TITULO, "style": TEXT_STYLE,
                                   "height": TEXT_HEIGHT * 0.9}).set_placement(
        (cx, cy + B / 2 + 0.25),
        align=TextEntityAlignment.MIDDLE_CENTER,
    )

    # Etiquetas de armado
    msp.add_text(
        f"{data.rebar_x}  (X)",
        dxfattribs={"layer": LAYERS.REFUERZO, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.75},
    ).set_placement((cx, cy + B / 2 + 0.45),
                    align=TextEntityAlignment.BOTTOM_CENTER)
    msp.add_text(
        f"{data.rebar_y}  (Y)",
        dxfattribs={"layer": LAYERS.REFUERZO, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.75},
    ).set_placement((cx + L / 2 + 0.45, cy),
                    align=TextEntityAlignment.MIDDLE_LEFT)


# ─────────────────────────── Corte A-A (transversal, por la dirección Y)

def _draw_footing_corte_AA(
    msp: Modelspace,
    data: FootingDetailData,
    x0: float, y_top: float,
    area_w: float, area_h: float,
) -> None:
    """Corte transversal: vista desde el eje Y mirando hacia X."""
    _draw_footing_corte(
        msp, data, x0, y_top, area_w, area_h,
        dim_lateral_m=data.L_m,       # ancho visible = L
        column_lateral_m=data.column_b_m,
        rebar_label=data.rebar_x,      # barras que atraviesan este corte
        is_corte_AA=True,
    )


# ─────────────────────────── Corte B-B (longitudinal, por la dirección X)

def _draw_footing_corte_BB(
    msp: Modelspace,
    data: FootingDetailData,
    x0: float, y_top: float,
    area_w: float, area_h: float,
) -> None:
    """Corte longitudinal: vista desde el eje X mirando hacia Y."""
    _draw_footing_corte(
        msp, data, x0, y_top, area_w, area_h,
        dim_lateral_m=data.B_m,       # ancho visible = B
        column_lateral_m=data.column_h_m,
        rebar_label=data.rebar_y,
        is_corte_AA=False,
    )


def _draw_footing_corte(
    msp: Modelspace,
    data: FootingDetailData,
    x0: float, y_top: float,
    area_w: float, area_h: float,
    *,
    dim_lateral_m: float,
    column_lateral_m: float,
    rebar_label: str,
    is_corte_AA: bool,
) -> None:
    """Dibuja un corte transversal/longitudinal. Compartido entre A-A y B-B."""
    # Escalar para que entre la zapata + pedestal.
    total_height_m = data.h_m + data.Df_m * 0.4 + 0.30  # aprox visible
    scale = min(area_w / dim_lateral_m, area_h / total_height_m) * 0.65

    foot_w_vis = dim_lateral_m * scale
    foot_h_vis = data.h_m * scale
    col_w_vis = column_lateral_m * scale
    pedestal_h_vis = 0.30 * scale * 0.6  # altura visible del pedestal (0.30 m típ.)

    cx = x0 + area_w / 2
    cy_foot_top = y_top - 0.80
    cy_foot_bot = cy_foot_top - foot_h_vis

    # Zapata
    foot_verts = [
        (cx - foot_w_vis / 2, cy_foot_bot),
        (cx + foot_w_vis / 2, cy_foot_bot),
        (cx + foot_w_vis / 2, cy_foot_top),
        (cx - foot_w_vis / 2, cy_foot_top),
        (cx - foot_w_vis / 2, cy_foot_bot),
    ]
    msp.add_lwpolyline(foot_verts, dxfattribs={"layer": LAYERS.COLUMNAS, "closed": 1})
    _draw_hatch_concrete(msp, foot_verts[:-1])

    # Pedestal/columna encima
    cy_col_bot = cy_foot_top
    cy_col_top = cy_col_bot + pedestal_h_vis + 0.30
    msp.add_lwpolyline(
        [
            (cx - col_w_vis / 2, cy_col_bot),
            (cx + col_w_vis / 2, cy_col_bot),
            (cx + col_w_vis / 2, cy_col_top),
            (cx - col_w_vis / 2, cy_col_top),
            (cx - col_w_vis / 2, cy_col_bot),
        ],
        dxfattribs={"layer": LAYERS.TITULO, "closed": 1},
    )

    # Parrilla inferior: 2 filas visibles de puntos (una en cada capa)
    n_bars = _count_bars(rebar_label)
    r_bar = 0.025
    cover_vis = max(0.04, (data.cover_mm / 1000.0) * scale)
    # Barras perpendiculares al corte — se ven como círculos en la cara inferior
    y_bars_1 = cy_foot_bot + cover_vis + r_bar
    y_bars_2 = y_bars_1 + 0.08  # separación entre capas
    inset = cover_vis + r_bar + 0.02
    for i in range(min(n_bars, 10)):
        frac = (i + 0.5) / max(min(n_bars, 10), 1)
        bx = cx - foot_w_vis / 2 + inset + frac * (foot_w_vis - 2 * inset)
        msp.add_circle((bx, y_bars_1), r_bar, dxfattribs={"layer": LAYERS.REFUERZO})
    # Barras longitudinales (paralelas al corte) — se ven como líneas horizontales
    msp.add_line(
        (cx - foot_w_vis / 2 + inset, y_bars_2),
        (cx + foot_w_vis / 2 - inset, y_bars_2),
        dxfattribs={"layer": LAYERS.REFUERZO},
    )

    # Barras longitudinales de la columna ancladas en la zapata (ganchos a 90°)
    for sign in (-1, 1):
        x_bar = cx + sign * (col_w_vis / 2 - 0.06)
        msp.add_line((x_bar, cy_col_top), (x_bar, cy_foot_bot + cover_vis + 0.15),
                     dxfattribs={"layer": LAYERS.REFUERZO})
        # Gancho a 90° al final
        msp.add_line(
            (x_bar, cy_foot_bot + cover_vis + 0.15),
            (x_bar + sign * 0.15, cy_foot_bot + cover_vis + 0.15),
            dxfattribs={"layer": LAYERS.REFUERZO},
        )

    # Nivel de terreno (línea de hatch)
    terreno_y = cy_col_top + 0.08
    msp.add_line(
        (x0 + 0.05, terreno_y), (x0 + area_w - 0.05, terreno_y),
        dxfattribs={"layer": LAYERS.PROYECCION},
    )
    msp.add_text(
        "N -0.20 (Nivel terreno)",
        dxfattribs={"layer": LAYERS.TEXTO, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.7},
    ).set_placement(
        (x0 + area_w - 0.10, terreno_y + 0.04),
        align=TextEntityAlignment.BOTTOM_RIGHT,
    )

    # Cotas h y lateral
    aligned_dim(msp,
        (cx - foot_w_vis / 2 - 0.25, cy_foot_bot),
        (cx - foot_w_vis / 2 - 0.25, cy_foot_top),
        (cx - foot_w_vis / 2 - 0.40, (cy_foot_bot + cy_foot_top) / 2),
        override_text=f"h = {data.h_m * 100:.0f}",
    )
    aligned_dim(msp,
        (cx - foot_w_vis / 2, cy_foot_bot - 0.15),
        (cx + foot_w_vis / 2, cy_foot_bot - 0.15),
        (cx, cy_foot_bot - 0.30),
        override_text=f"{dim_lateral_m * 100:.0f}",
    )

    # Df hacia abajo
    msp.add_line(
        (x0 + area_w - 0.30, terreno_y), (x0 + area_w - 0.30, cy_foot_bot),
        dxfattribs={"layer": LAYERS.COTAS},
    )
    msp.add_text(
        f"Df = {data.Df_m:.2f} m",
        dxfattribs={"layer": LAYERS.COTAS, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.78},
    ).set_placement(
        (x0 + area_w - 0.25, (terreno_y + cy_foot_bot) / 2),
        align=TextEntityAlignment.MIDDLE_LEFT,
    )

    # Etiqueta del armado
    msp.add_text(
        rebar_label,
        dxfattribs={"layer": LAYERS.REFUERZO, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.75},
    ).set_placement(
        (cx, cy_foot_bot - 0.45),
        align=TextEntityAlignment.BOTTOM_CENTER,
    )


# ─────────────────────────── Cuadro de datos

def _draw_footing_data_table(
    msp: Modelspace,
    data: FootingDetailData,
    x0: float, y_top: float,
    area_w: float, area_h: float,
) -> None:
    """Tabla con los datos clave de la zapata."""
    rows = [
        ("Zapata", data.name),
        ("Descripción", data.descripcion),
        ("L × B × h", f"{data.L_m * 100:.0f} × {data.B_m * 100:.0f} × {data.h_m * 100:.0f} cm"),
        ("Profundidad Df", f"{data.Df_m:.2f} m"),
        ("Columna que llega", f"{data.column_b_m * 100:.0f} × {data.column_h_m * 100:.0f} cm"),
        ("Refuerzo dir. X", data.rebar_x),
        ("Refuerzo dir. Y", data.rebar_y),
        ("Anclaje columna", data.column_anchor),
        ("f'c  /  fy", f"{data.fc_MPa:.0f} / {data.fy_MPa:.0f} MPa"),
        ("Recubrimiento", f"{data.cover_mm:.0f} mm al fondo"),
    ]
    row_h = min(0.28, area_h / max(len(rows), 1))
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


# ─────────────────────────── Helpers

def _count_bars(label: str) -> int:
    """Extrae la cantidad de barras del label '12#5@0.15' o '12#5'."""
    try:
        parts = label.strip().split("#")
        if len(parts) >= 2 and parts[0].strip().isdigit():
            return int(parts[0].strip())
    except Exception:  # noqa: BLE001
        pass
    return 8  # default sensato
