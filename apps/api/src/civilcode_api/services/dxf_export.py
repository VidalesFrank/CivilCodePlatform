"""Generación de DXF para el despiece/cuadro de diseño.

Dos salidas:
- `generate_beam_design_dxf` / `generate_column_design_dxf`: generadores legacy
  (schema del modelo `BeamDesign`/`ColumnDesign` antiguos) con sección transversal,
  barras y estribos.
- `generate_element_design_dxf`: generador genérico para cualquier `ElementDesign`
  (motor genérico, Fase 3+): produce una ficha tabular con metadatos + tabla de
  chequeos + refuerzo renderizado. Pensado como baseline visual para TODOS los
  tipos; el detalle profesional por tipo llega en F8b (title block, ejes, etc.).
"""

from __future__ import annotations

import io
import json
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


# ─────────────────────────────────────────────────────────────────────────────
# Generador genérico para ElementDesign (motor Fase 3)
# ─────────────────────────────────────────────────────────────────────────────

_STATUS_COLOR = {"ok": 3, "warn": 2, "fail": 1, "error": 1}  # AutoCAD ACI
_FUENTE_LABEL = {"manual": "Manual", "import": "Import", "plano": "Plano"}
_CONFIANZA_LABEL = {"alta": "Alta", "normal": "Normal", "baja": "Baja"}


def generate_element_design_dxf(
    *,
    element_type: str,
    element_type_label: str,
    design_label: str,
    design_id: str,
    mode: str,
    dissipation: str,
    status: str,
    governing: dict[str, Any] | None,
    result: dict[str, Any] | None,
    provided_reinforcement: dict[str, Any] | None,
    project_code: str = "",
    project_name: str = "",
    confianza: str | None = None,
    fuente: str | None = None,
    plano_ref: str | None = None,
) -> bytes:
    """Ficha DXF uniforme para cualquier `ElementDesign` del motor Fase 3+.

    Produce un layout tabular de UNA hoja con:
      - Cabecera: tipo / label / modo / disipación / estado.
      - Metadatos del proyecto + trazabilidad (si viene de una revisión).
      - Gobernante: cláusula, demanda, capacidad, C/D, ecuación.
      - Refuerzo as-built o diseñado (renderizado como texto jerárquico).
      - Tabla de chequeos con ID, cláusula, demanda, capacidad, C/D, estado.

    Unidades de dibujo: milímetros de papel (1 unidad DXF = 1 mm). La escala a
    sheet real se hace en el CAD. Esto NO es un plano: es una ficha legible por
    el revisor en AutoCAD. F8b especializará beam/column con secciones reales.
    """
    doc = ezdxf.new(dxfversion="R2010", setup=True)
    for name, color in (
        ("TITULO", 5),
        ("HEADER", 5),
        ("TEXTO", 7),
        ("TEXTO_MONO", 8),
        ("VALOR", 7),
        ("CHECK_OK", 3),
        ("CHECK_FAIL", 1),
        ("CHECK_WARN", 2),
        ("TABLA", 9),
        ("REFUERZO", 1),
        ("TRAZABILIDAD", 8),
    ):
        if name not in doc.layers:
            doc.layers.add(name, color=color)
    msp = doc.modelspace()

    # Dimensiones (todo en mm). Hoja A4 "virtual" apaisada 297×210.
    page_w, page_h = 297.0, 210.0
    margin = 10.0
    cursor_y = page_h - margin

    # Marco exterior
    msp.add_lwpolyline(
        [(margin, margin), (page_w - margin, margin),
         (page_w - margin, page_h - margin), (margin, page_h - margin), (margin, margin)],
        dxfattribs={"layer": "TABLA", "color": 9},
    )

    # ── Título
    status_color = _STATUS_COLOR.get(status, 7)
    title = f"REVISIÓN · {element_type_label}" if mode == "check" else f"DISEÑO · {element_type_label}"
    msp.add_text(
        title,
        dxfattribs={"layer": "TITULO", "height": 5.0, "color": status_color},
    ).set_placement((margin + 2, cursor_y - 7), align=TextEntityAlignment.BOTTOM_LEFT)
    cursor_y -= 10

    status_txt = {
        "ok": "CUMPLE", "warn": "CUMPLE CON OBSERVACIONES",
        "fail": "NO CUMPLE", "error": "ERROR", "pending": "PENDIENTE", "running": "EN CURSO",
    }.get(status, status.upper())
    msp.add_text(
        f"Estado: {status_txt}   ·   NSR-10 {dissipation}   ·   ID {design_id[:8]}",
        dxfattribs={"layer": "HEADER", "height": 2.0, "color": status_color},
    ).set_placement((margin + 2, cursor_y - 3), align=TextEntityAlignment.BOTTOM_LEFT)
    cursor_y -= 6

    # Línea separadora
    msp.add_line(
        (margin + 2, cursor_y), (page_w - margin - 2, cursor_y),
        dxfattribs={"layer": "TABLA", "color": 9},
    )
    cursor_y -= 5

    # ── Metadatos
    lines: list[tuple[str, str]] = [("Proyecto", f"{project_code}  —  {project_name}")]
    if design_label:
        lines.append(("Etiqueta", design_label))
    if confianza:
        lines.append(("Confianza del refuerzo", _CONFIANZA_LABEL.get(confianza, confianza)))
    if fuente:
        lines.append(("Fuente", _FUENTE_LABEL.get(fuente, fuente)))
    if plano_ref:
        lines.append(("Plano de referencia", plano_ref))

    for k, v in lines:
        msp.add_text(
            f"{k}:",
            dxfattribs={"layer": "TEXTO", "height": 1.8, "color": 8},
        ).set_placement((margin + 2, cursor_y - 2.5), align=TextEntityAlignment.BOTTOM_LEFT)
        msp.add_text(
            str(v),
            dxfattribs={"layer": "VALOR", "height": 1.8, "color": 7},
        ).set_placement((margin + 48, cursor_y - 2.5), align=TextEntityAlignment.BOTTOM_LEFT)
        cursor_y -= 4.5

    cursor_y -= 2

    # ── Gobernante
    if governing:
        msp.add_text(
            "VERIFICACIÓN GOBERNANTE",
            dxfattribs={"layer": "HEADER", "height": 2.2, "color": 5},
        ).set_placement((margin + 2, cursor_y - 3), align=TextEntityAlignment.BOTTOM_LEFT)
        cursor_y -= 5

        unit = governing.get("unit") or ""
        g_rows: list[tuple[str, str]] = [
            ("Cláusula", str(governing.get("clause") or "—")),
            ("Descripción", str(governing.get("description") or "—")),
            ("Combinación", str(governing.get("governing_combo") or "—")),
            ("Demanda", f"{_fmt(governing.get('demand'))} {unit}".strip()),
            ("Capacidad", f"{_fmt(governing.get('capacity'))} {unit}".strip()),
            ("C/D", f"{_fmt(governing.get('value'))}"),
        ]
        for k, v in g_rows:
            msp.add_text(
                f"{k}:",
                dxfattribs={"layer": "TEXTO", "height": 1.7, "color": 8},
            ).set_placement((margin + 4, cursor_y - 2.2), align=TextEntityAlignment.BOTTOM_LEFT)
            msp.add_text(
                v,
                dxfattribs={"layer": "VALOR", "height": 1.7, "color": 7},
            ).set_placement((margin + 40, cursor_y - 2.2), align=TextEntityAlignment.BOTTOM_LEFT)
            cursor_y -= 4.2
        eq = governing.get("equation")
        if eq:
            msp.add_text(
                eq[:140],
                dxfattribs={"layer": "TEXTO_MONO", "height": 1.4, "color": 8},
            ).set_placement((margin + 4, cursor_y - 2), align=TextEntityAlignment.BOTTOM_LEFT)
            cursor_y -= 4
        cursor_y -= 2

    # ── Refuerzo (bloque derecho si cabe, si no continúa)
    if provided_reinforcement:
        msp.add_text(
            "REFUERZO",
            dxfattribs={"layer": "HEADER", "height": 2.2, "color": 5},
        ).set_placement((margin + 2, cursor_y - 3), align=TextEntityAlignment.BOTTOM_LEFT)
        cursor_y -= 5
        text = _render_reinforcement_text(provided_reinforcement)
        for line in text.splitlines():
            if cursor_y < margin + 20:
                break
            msp.add_text(
                line,
                dxfattribs={"layer": "REFUERZO", "height": 1.6, "color": 1},
            ).set_placement((margin + 4, cursor_y - 2.1), align=TextEntityAlignment.BOTTOM_LEFT)
            cursor_y -= 4

    # ── Tabla de chequeos (solo si queda espacio; si no, sólo los no-conformes)
    checks = (result or {}).get("checks") or []
    if checks and cursor_y > margin + 25:
        cursor_y -= 2
        msp.add_text(
            f"CHEQUEOS ({len(checks)})",
            dxfattribs={"layer": "HEADER", "height": 2.2, "color": 5},
        ).set_placement((margin + 2, cursor_y - 3), align=TextEntityAlignment.BOTTOM_LEFT)
        cursor_y -= 5

        # Header
        col_x = [margin + 4, margin + 60, margin + 90, margin + 130, margin + 170, margin + 200]
        headers = ["Verificación", "Cláusula", "Demanda", "Capacidad", "C/D", "Estado"]
        for x, h in zip(col_x, headers, strict=True):
            msp.add_text(
                h,
                dxfattribs={"layer": "TEXTO", "height": 1.5, "color": 8},
            ).set_placement((x, cursor_y - 2), align=TextEntityAlignment.BOTTOM_LEFT)
        cursor_y -= 3
        msp.add_line(
            (margin + 2, cursor_y), (page_w - margin - 2, cursor_y),
            dxfattribs={"layer": "TABLA", "color": 9},
        )
        cursor_y -= 1

        shown = checks if cursor_y > margin + 20 else [c for c in checks if not c.get("passes", True)]
        for chk in shown:
            if cursor_y < margin + 6:
                break
            passes = bool(chk.get("passes", True))
            layer = "CHECK_OK" if passes else "CHECK_FAIL"
            color = 3 if passes else 1
            unit = chk.get("unit") or ""
            row = [
                str(chk.get("description") or chk.get("id", ""))[:36],
                str(chk.get("clause") or "")[:18],
                f"{_fmt(chk.get('demand'))} {unit}".strip()[:22],
                f"{_fmt(chk.get('capacity'))} {unit}".strip()[:22],
                _fmt(chk.get("value")),
                "CUMPLE" if passes else "NO CUMPLE",
            ]
            for x, txt in zip(col_x, row, strict=True):
                msp.add_text(
                    txt,
                    dxfattribs={"layer": layer, "height": 1.4, "color": color},
                ).set_placement((x, cursor_y - 1.8), align=TextEntityAlignment.BOTTOM_LEFT)
            cursor_y -= 3.2

    # ── Pie
    footnote = (
        f"Generado por CivilCode Studio  ·  {element_type}  ·  "
        f"ficha baseline (plano profesional detallado en próximo hito)"
    )
    msp.add_text(
        footnote,
        dxfattribs={"layer": "TRAZABILIDAD", "height": 1.3, "color": 8},
    ).set_placement((margin + 2, margin + 2), align=TextEntityAlignment.BOTTOM_LEFT)

    buf = io.StringIO()
    doc.write(buf)
    return buf.getvalue().encode("utf-8")


def _fmt(v: Any) -> str:
    if v is None:
        return "—"
    if isinstance(v, bool):
        return "Sí" if v else "No"
    if isinstance(v, (int, float)):
        if not math.isfinite(v):
            return "∞"
        a = abs(v)
        if a >= 1000:
            return f"{v:.0f}"
        if a >= 100:
            return f"{v:.1f}"
        if a >= 1:
            return f"{v:.2f}"
        if a > 0:
            return f"{v:.3g}"
        return "0"
    return str(v)[:22]


def _render_reinforcement_text(data: dict[str, Any], level: int = 0, out: list[str] | None = None) -> str:
    """Renderiza el JSON de refuerzo como texto indentado legible en DXF."""
    if out is None:
        out = []
    indent = "  " * level
    for key, val in data.items():
        if key == "variant":
            continue
        label = _humanize_key(key)
        if isinstance(val, dict):
            out.append(f"{indent}{label}:")
            _render_reinforcement_text(val, level + 1, out)
        elif isinstance(val, list):
            out.append(f"{indent}{label}: {len(val)} elemento(s)")
            if val and isinstance(val[0], dict):
                for i, item in enumerate(val[:4]):
                    out.append(f"{indent}  [{i + 1}]")
                    _render_reinforcement_text(item, level + 2, out)
                if len(val) > 4:
                    out.append(f"{indent}  … (+{len(val) - 4})")
            else:
                out.append(f"{indent}  {', '.join(str(x) for x in val)}")
        else:
            out.append(f"{indent}{label}: {_fmt_val_simple(val)}")
    return "\n".join(out) if level == 0 else ""


def _humanize_key(key: str) -> str:
    label = key.replace("_", " ")
    for suffix in ("mm2", "mm", "MPa", "kN", "kNm", "deg"):
        if label.endswith(f" {suffix}"):
            label = label[: -(len(suffix) + 1)] + f" ({suffix})"
            break
    return label[:1].upper() + label[1:]


def _fmt_val_simple(v: Any) -> str:
    if v is None:
        return "—"
    if isinstance(v, bool):
        return "Sí" if v else "No"
    if isinstance(v, (int, float)):
        return _fmt(v)
    return str(v)[:40]
