"""Generación de DXF para el despiece/cuadro de diseño de vigas.

Un solo DXF con un cuadro tabular por cada viga: sección transversal con
barras arriba/abajo + notación de estribos + resumen de dimensiones.
"""

from __future__ import annotations

import io
import math
from typing import Any

import ezdxf
from ezdxf.enums import TextEntityAlignment


# Diámetros comerciales (mm) — mismo mapping que el worker
BAR_DB = {
    "#3": 9.52,
    "#4": 12.7,
    "#5": 15.9,
    "#6": 19.05,
    "#7": 22.22,
    "#8": 25.4,
}


def _draw_beam_section(
    msp,
    origin: tuple[float, float],
    b_cm: float,
    h_cm: float,
    cover_mm: float,
    bars_top: dict[str, Any],
    bars_bottom: dict[str, Any],
    stirrup_bar: str,
    label: str,
    layer: str = "VIGAS",
) -> None:
    """Dibuja una sección transversal de viga a escala real (cm).

    Origin es la esquina inferior-izquierda. El eje X es b, Y es h.
    """
    x0, y0 = origin

    # Contorno de hormigón
    msp.add_lwpolyline(
        [(x0, y0), (x0 + b_cm, y0), (x0 + b_cm, y0 + h_cm), (x0, y0 + h_cm), (x0, y0)],
        dxfattribs={"layer": layer, "color": 7},
    )

    # Recubrimiento (línea discontinua auxiliar)
    c = cover_mm / 10.0  # cm
    msp.add_lwpolyline(
        [(x0 + c, y0 + c), (x0 + b_cm - c, y0 + c), (x0 + b_cm - c, y0 + h_cm - c), (x0 + c, y0 + h_cm - c), (x0 + c, y0 + c)],
        dxfattribs={"layer": layer, "color": 9, "linetype": "DASHED"},
    )

    # Estribo (rectángulo interior cerca de la cara)
    s = c + 0.5  # inside stirrup center-line ~0.5 cm adentro del recubrimiento
    msp.add_lwpolyline(
        [(x0 + s, y0 + s), (x0 + b_cm - s, y0 + s), (x0 + b_cm - s, y0 + h_cm - s), (x0 + s, y0 + h_cm - s), (x0 + s, y0 + s)],
        dxfattribs={"layer": "ESTRIBOS", "color": 3},
        close=True,
    )

    # Barras longitudinales
    def _place_bars(count: int, bar_name: str, y: float, layer_: str = "BARRAS") -> None:
        if count <= 0:
            return
        db_mm = BAR_DB.get(bar_name, 12.7)
        r_cm = db_mm / 20.0  # mm → cm, radio
        x_start = x0 + c + r_cm + 0.8  # un poco adentro del recubrimiento
        x_end = x0 + b_cm - (c + r_cm + 0.8)
        if count == 1:
            xs = [(x_start + x_end) / 2]
        else:
            step = (x_end - x_start) / (count - 1)
            xs = [x_start + i * step for i in range(count)]
        for x in xs:
            msp.add_circle((x, y), r_cm, dxfattribs={"layer": layer_, "color": 1})

    # Posición vertical de capas (centroides a ~cover + r + 0.3)
    db_top = BAR_DB.get(bars_top["bar"], 12.7) / 20.0
    db_bot = BAR_DB.get(bars_bottom["bar"], 12.7) / 20.0
    y_top = y0 + h_cm - c - 0.6 - db_top
    y_bot = y0 + c + 0.6 + db_bot
    _place_bars(int(bars_top["n"]), bars_top["bar"], y_top)
    _place_bars(int(bars_bottom["n"]), bars_bottom["bar"], y_bot)

    # Texto de etiqueta + datos
    text_x = x0 + b_cm + 3
    text_y = y0 + h_cm
    msp.add_text(
        label,
        dxfattribs={"layer": "TEXTO", "height": 1.5, "color": 7},
    ).set_placement((text_x, text_y), align=TextEntityAlignment.TOP_LEFT)

    msp.add_text(
        f"{int(b_cm)}x{int(h_cm)} cm",
        dxfattribs={"layer": "TEXTO", "height": 1.0, "color": 7},
    ).set_placement((text_x, text_y - 2), align=TextEntityAlignment.TOP_LEFT)

    msp.add_text(
        f"As sup: {bars_top['n']}{bars_top['bar']} ({bars_top['as_prov_cm2']:.2f} cm2)",
        dxfattribs={"layer": "TEXTO", "height": 1.0, "color": 1},
    ).set_placement((text_x, text_y - 4), align=TextEntityAlignment.TOP_LEFT)

    msp.add_text(
        f"As inf: {bars_bottom['n']}{bars_bottom['bar']} ({bars_bottom['as_prov_cm2']:.2f} cm2)",
        dxfattribs={"layer": "TEXTO", "height": 1.0, "color": 1},
    ).set_placement((text_x, text_y - 5.5), align=TextEntityAlignment.TOP_LEFT)

    msp.add_text(
        f"Estribo: E{stirrup_bar}",
        dxfattribs={"layer": "TEXTO", "height": 1.0, "color": 3},
    ).set_placement((text_x, text_y - 7), align=TextEntityAlignment.TOP_LEFT)


def generate_beam_design_dxf(design: dict[str, Any], elements: list[dict[str, Any]]) -> bytes:
    """Genera un DXF con el cuadro de despiece completo del diseño."""
    doc = ezdxf.new(dxfversion="R2010", setup=True)
    doc.layers.add("VIGAS", color=7)
    doc.layers.add("BARRAS", color=1)
    doc.layers.add("ESTRIBOS", color=3)
    doc.layers.add("TEXTO", color=7)
    doc.layers.add("TITULO", color=5)

    msp = doc.modelspace()

    # Título
    name = design.get("name", "Diseño de vigas")
    config = design.get("config", {})
    title = f"{name}  |  f'c={config.get('fc_mpa')} MPa  fy={config.get('fy_mpa')} MPa  rec={config.get('cover_mm')} mm"
    msp.add_text(title, dxfattribs={"layer": "TITULO", "height": 3.0, "color": 5}).set_placement(
        (0, 0), align=TextEntityAlignment.BOTTOM_LEFT
    )

    # Grid de secciones: columnas de 35 cm (sección 30 + label 15 margen)
    col_w = 35.0
    row_h = 40.0
    per_row = 6
    x0 = 0.0
    y0 = -15.0  # debajo del título

    for i, el in enumerate(elements):
        if not el or el.get("error"):
            continue
        row = i // per_row
        col = i % per_row
        ox = x0 + col * col_w
        oy = y0 - row * row_h

        geom = el.get("geom", {})
        cap = el.get("capacity", {})
        shear = el.get("shear") or {}
        stirrup = (shear.get("stirrup") or {}).get("bar", "#3")

        _draw_beam_section(
            msp,
            origin=(ox, oy - geom.get("h_cm", 25)),
            b_cm=float(geom.get("b_cm", 20)),
            h_cm=float(geom.get("h_cm", 25)),
            cover_mm=float(config.get("cover_mm", 40)),
            bars_top=cap.get("bar_apoyo", {"bar": "#3", "n": 2, "as_prov_cm2": 1.4}),
            bars_bottom=cap.get("bar_centro", {"bar": "#3", "n": 2, "as_prov_cm2": 1.4}),
            stirrup_bar=str(stirrup),
            label=f"V-{el.get('tag', '?')}",
        )

    # Serialize a bytes
    buf = io.StringIO()
    doc.write(buf)
    return buf.getvalue().encode("utf-8")


# ═══════════════════════════════════════════════════════════════════════════
# DXF para columnas
# ═══════════════════════════════════════════════════════════════════════════

BAR_DB_COL = {
    "#3": 9.525, "#4": 12.70, "#5": 15.875, "#6": 19.05,
    "#7": 22.225, "#8": 25.4, "#9": 28.65, "#10": 32.26,
}


def _draw_column_cross_section(
    msp,
    origin: tuple[float, float],
    b_cm: float,
    h_cm: float,
    cover_mm: float,
    bars_positions: list[dict],
    continuous_bar: str,
    ductility: str,
    label: str,
) -> None:
    """Dibuja sección transversal de columna a escala real (cm).

    Origin = esquina inferior-izquierda de la sección. Las barras se colocan
    según las posiciones (x_cm, y_cm) centradas en el centro de la sección.
    """
    x0, y0 = origin
    cx = x0 + b_cm / 2.0
    cy = y0 + h_cm / 2.0

    # Contorno hormigón
    msp.add_lwpolyline(
        [(x0, y0), (x0 + b_cm, y0), (x0 + b_cm, y0 + h_cm), (x0, y0 + h_cm), (x0, y0)],
        close=True,
        dxfattribs={"layer": "COLUMNA", "color": 7},
    )

    c = cover_mm / 10.0  # cm
    # Estribo (rectángulo interior, con linea más gruesa)
    msp.add_lwpolyline(
        [
            (x0 + c, y0 + c),
            (x0 + b_cm - c, y0 + c),
            (x0 + b_cm - c, y0 + h_cm - c),
            (x0 + c, y0 + h_cm - c),
        ],
        close=True,
        dxfattribs={"layer": "ESTRIBOS_COL", "color": 2, "lineweight": 50},
    )

    # Marcar gancho del estribo según ductilidad
    hook_sz = 1.2
    if ductility.upper() == "DES":
        # Gancho 135° en esquina SW
        msp.add_line(
            (x0 + c + 0.2, y0 + c + 0.2),
            (x0 + c + 0.2 + hook_sz, y0 + c + 0.2 + hook_sz),
            dxfattribs={"layer": "ESTRIBOS_COL", "color": 2},
        )
    else:
        msp.add_line(
            (x0 + c + 0.2, y0 + c + 0.2),
            (x0 + c + 0.2 + hook_sz, y0 + c + 0.2),
            dxfattribs={"layer": "ESTRIBOS_COL", "color": 2},
        )

    # Barras longitudinales con posiciones reales
    db_mm = BAR_DB_COL.get(continuous_bar, 15.875)
    r_cm = db_mm / 20.0
    for bar in bars_positions:
        x = cx + float(bar.get("x_cm", 0))
        y = cy + float(bar.get("y_cm", 0))
        msp.add_circle((x, y), r_cm, dxfattribs={"layer": "BARRAS_COL", "color": 1})
        # Relleno pequeño (hatch solid)
        try:
            h = msp.add_hatch(color=1, dxfattribs={"layer": "BARRAS_COL"})
            h.paths.add_polyline_path(
                [(x - r_cm, y), (x, y - r_cm), (x + r_cm, y), (x, y + r_cm)],
                is_closed=True,
            )
        except Exception:
            pass

    # Cotas y label
    tx = x0 + b_cm + 3
    ty = y0 + h_cm
    msp.add_text(
        label,
        dxfattribs={"layer": "TEXTO_COL", "height": 1.8, "color": 7},
    ).set_placement((tx, ty), align=TextEntityAlignment.TOP_LEFT)
    msp.add_text(
        f"{int(b_cm)}x{int(h_cm)} cm · {ductility}",
        dxfattribs={"layer": "TEXTO_COL", "height": 1.1, "color": 7},
    ).set_placement((tx, ty - 2.2), align=TextEntityAlignment.TOP_LEFT)
    msp.add_text(
        f"{len(bars_positions)}{continuous_bar} continuas",
        dxfattribs={"layer": "TEXTO_COL", "height": 1.1, "color": 1},
    ).set_placement((tx, ty - 4.0), align=TextEntityAlignment.TOP_LEFT)


def _draw_column_elevation_schematic(
    msp,
    origin: tuple[float, float],
    total_height_m: float,
    b_cm: float,
    story_heights_m: list[float],
    story_labels: list[str],
    continuous_bar: str,
    continuous_count: int,
    stirrup_bands: list[dict],
    label: str,
    scale: float = 2.0,
) -> None:
    """Alzado esquemático del stack, scale = cm_output / m_input.

    Representa: contorno de columna, líneas de losas, barras laterales rojas,
    estribos horizontales a spacing, etiquetas por piso.
    """
    x0, y0 = origin
    b_out = b_cm  # ancho en cm en el dibujo
    total_h_cm = total_height_m * 100 * (scale / 100)  # m → cm × scale factor
    # Más simple: trabajar en cm con scale para la altura
    H = total_height_m * scale * 10  # en "cm" del dibujo (scale=2 → 1m = 20 unidades)
    # Nota: ezdxf unidades son arbitrarias, quedan OK si son consistentes
    # Contorno
    msp.add_lwpolyline(
        [(x0, y0), (x0 + b_out, y0), (x0 + b_out, y0 + H), (x0, y0 + H), (x0, y0)],
        close=True,
        dxfattribs={"layer": "ELEVACION", "color": 7},
    )
    # Losas por piso
    z = 0.0
    for i, hs in enumerate(story_heights_m):
        z += hs * scale * 10
        if z < H - 1e-6:
            msp.add_line(
                (x0 - 2, y0 + z),
                (x0 + b_out + 2, y0 + z),
                dxfattribs={"layer": "ELEVACION", "color": 8, "linetype": "DASHED"},
            )
        # Label piso
        label_i = story_labels[i] if i < len(story_labels) else f"L{i+1}"
        msp.add_text(
            label_i,
            dxfattribs={"layer": "TEXTO_COL", "height": 0.9, "color": 8},
        ).set_placement(
            (x0 - 4, y0 + (z - hs * scale * 10 / 2)),
            align=TextEntityAlignment.MIDDLE_RIGHT,
        )
    # Barras laterales (2 líneas rojas en el perímetro visible)
    c_in = 1.5  # inset
    for side_x in (x0 + c_in, x0 + b_out - c_in):
        msp.add_line(
            (side_x, y0),
            (side_x, y0 + H),
            dxfattribs={"layer": "BARRAS_COL", "color": 1, "lineweight": 35},
        )
    # Estribos: representar cada banda como líneas horizontales equiespaciadas
    for band in stirrup_bands:
        sp_mm = float(band.get("spacing_mm", 150))
        sp_cm_scaled = (sp_mm / 10.0) * scale * 10 / 100  # mm → m → scale
        z_start = float(band.get("z_start_m", 0)) * scale * 10
        z_end = float(band.get("z_end_m", 0)) * scale * 10
        kind = band.get("kind", "general")
        color = 2 if kind != "general" else 8
        z = z_start
        while z <= z_end + 1e-6:
            msp.add_line(
                (x0 + 0.5, y0 + z),
                (x0 + b_out - 0.5, y0 + z),
                dxfattribs={
                    "layer": "ESTRIBOS_COL",
                    "color": color,
                    "linetype": "CONTINUOUS" if kind != "general" else "DASHED",
                },
            )
            z += max(sp_cm_scaled, 0.3)

    # Label del stack arriba
    msp.add_text(
        f"{label}  ·  {continuous_count}{continuous_bar}",
        dxfattribs={"layer": "TITULO", "height": 1.4, "color": 5},
    ).set_placement((x0, y0 + H + 2), align=TextEntityAlignment.BOTTOM_LEFT)


def generate_column_design_dxf(
    design: dict,
    results: list[dict],
    mode: str,
) -> bytes:
    """Genera un DXF con el cuadro de despiece de columnas.

    Para cada result (stack o columna individual), dibuja la sección
    transversal + (si es stack) un alzado esquemático al lado.
    """
    doc = ezdxf.new(dxfversion="R2010", setup=True)
    doc.layers.add("COLUMNA", color=7)
    doc.layers.add("BARRAS_COL", color=1)
    doc.layers.add("ESTRIBOS_COL", color=2)
    doc.layers.add("ELEVACION", color=7)
    doc.layers.add("TEXTO_COL", color=7)
    doc.layers.add("TITULO", color=5)

    msp = doc.modelspace()

    # Título
    name = design.get("name", "Diseño de columnas")
    config = design.get("config", {})
    title = (
        f"{name}  |  Modo: {mode.upper()}  |  f'c={config.get('fc_mpa')} MPa  "
        f"fy={config.get('fy_mpa')} MPa  rec={config.get('cover_mm')} mm  "
        f"ductilidad={config.get('ductility')}"
    )
    msp.add_text(
        title,
        dxfattribs={"layer": "TITULO", "height": 3.0, "color": 5},
    ).set_placement((0, 0), align=TextEntityAlignment.BOTTOM_LEFT)

    # Grid de secciones + alzados
    col_w = 90.0  # ancho por item (sección 30-50 + alzado 30 + margen)
    row_h = 80.0
    per_row = 3
    x0 = 0.0
    y0 = -15.0

    for i, r in enumerate(results):
        if not r or r.get("error"):
            # Dibujar label de error
            row = i // per_row
            col = i % per_row
            ox = x0 + col * col_w
            oy = y0 - row * row_h
            msp.add_text(
                f"{r.get('stack_id', r.get('tag', f'?-{i}'))}: {r.get('error','?')[:40]}",
                dxfattribs={"layer": "TEXTO_COL", "height": 1.5, "color": 1},
            ).set_placement((ox, oy), align=TextEntityAlignment.TOP_LEFT)
            continue
        row = i // per_row
        col = i % per_row
        ox = x0 + col * col_w
        oy = y0 - row * row_h

        geom = r.get("geom") or {}
        b_cm = float(geom.get("b_cm", 40))
        h_cm = float(geom.get("h_cm", 40))
        layout = r.get("layout") or {}
        bars_positions = layout.get("bars_positions") or []
        longitudinal = r.get("longitudinal") or {}
        continuous_bar = longitudinal.get("bar", "#5")
        label_id = r.get("stack_id") or r.get("tag") or f"COL-{i+1}"

        # Sección transversal
        _draw_column_cross_section(
            msp,
            origin=(ox, oy - h_cm),
            b_cm=b_cm,
            h_cm=h_cm,
            cover_mm=float(config.get("cover_mm", 40)),
            bars_positions=bars_positions,
            continuous_bar=continuous_bar,
            ductility=str(config.get("ductility", "DMO")),
            label=label_id,
        )

        # Alzado si es stack con elementos
        elements = r.get("elements") or []
        story_heights = []
        story_labels = []
        if isinstance(elements, list):
            for e in elements:
                if isinstance(e, dict):
                    lm = e.get("length_m")
                    if isinstance(lm, (int, float)) and lm > 0:
                        story_heights.append(float(lm))
                        story_labels.append(e.get("level_name") or f"L{len(story_labels)+1}")
        total_h_m = r.get("total_height_m")
        if story_heights and total_h_m:
            stirrup_bands = layout.get("stirrup_bands") or []
            _draw_column_elevation_schematic(
                msp,
                origin=(ox + b_cm + 25, oy - h_cm),
                total_height_m=float(total_h_m),
                b_cm=b_cm,
                story_heights_m=story_heights,
                story_labels=story_labels,
                continuous_bar=continuous_bar,
                continuous_count=int(longitudinal.get("n", 4)),
                stirrup_bands=stirrup_bands,
                label=label_id,
                scale=0.5,
            )

    buf = io.StringIO()
    doc.write(buf)
    return buf.getvalue().encode("utf-8")
