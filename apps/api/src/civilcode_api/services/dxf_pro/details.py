"""Detalles típicos reutilizables — catálogo de piezas que aparecen en todos los
proyectos estructurales.

Replica los detalles típicos del P17 del paquete CDI Chigorodó (anclaje epóxico,
cruces y traba de muros L/T, pasa-tubos). Son bloques auto-contenidos con marco
de título y notas: se pintan una vez con `origin` y quedan listos para pegarse
en cualquier plano futuro.

Detalles incluidos:
- `draw_epoxy_anchor_detail` — anclaje con químico (HIT-HY 200 / RE-500).
- `draw_wall_l_junction` — encuentro de muros en L.
- `draw_wall_t_junction` — encuentro de muros en T.
- `draw_pipe_through_detail` — pasa-tubos en muro o losa.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from ezdxf.enums import TextEntityAlignment
from ezdxf.layouts import Modelspace

from .document import LAYERS, TEXT_STYLE, TEXT_HEIGHT, TEXT_HEIGHT_BIG


# ─────────────────────────── Helpers compartidos

def _draw_block_frame(
    msp: Modelspace,
    x0: float, y0: float, w: float, h: float,
    title: str, subtitle: str = "",
) -> float:
    """Marco con título y subtítulo. Devuelve el y donde empieza el área útil."""
    # Marco exterior
    msp.add_lwpolyline(
        [(x0, y0), (x0 + w, y0), (x0 + w, y0 + h), (x0, y0 + h), (x0, y0)],
        dxfattribs={"layer": LAYERS.TITULO, "closed": 1},
    )
    # Título
    msp.add_text(
        title,
        dxfattribs={"layer": LAYERS.TITULO, "style": TEXT_STYLE, "height": TEXT_HEIGHT_BIG},
    ).set_placement(
        (x0 + w / 2, y0 + h - 0.30),
        align=TextEntityAlignment.MIDDLE_CENTER,
    )
    if subtitle:
        msp.add_text(
            subtitle,
            dxfattribs={"layer": LAYERS.TEXTO, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.85},
        ).set_placement(
            (x0 + w / 2, y0 + h - 0.50),
            align=TextEntityAlignment.MIDDLE_CENTER,
        )
    # Línea separadora
    y_sep = y0 + h - 0.62
    msp.add_line((x0, y_sep), (x0 + w, y_sep),
                 dxfattribs={"layer": LAYERS.TITULO})
    return y_sep


def _draw_hatch_concrete(msp: Modelspace, verts: list[tuple[float, float]]) -> None:
    """Hatch solid tenue para indicar concreto en los detalles."""
    hatch = msp.add_hatch(color=8, dxfattribs={"layer": LAYERS.PROYECCION})
    hatch.paths.add_polyline_path(verts, is_closed=True)


def _dim_arrow_line(msp: Modelspace, p1: tuple[float, float], p2: tuple[float, float],
                     label: str, *, above: bool = True) -> None:
    """Línea con etiqueta tipo cota corta (sin DIMSTYLE, solo rotulada)."""
    msp.add_line(p1, p2, dxfattribs={"layer": LAYERS.COTAS})
    # Ticks en los extremos
    tick = 0.08
    for p in (p1, p2):
        msp.add_line((p[0] - tick / 2, p[1] - tick / 2),
                     (p[0] + tick / 2, p[1] + tick / 2),
                     dxfattribs={"layer": LAYERS.COTAS})
    cx = (p1[0] + p2[0]) / 2
    cy = (p1[1] + p2[1]) / 2
    off = 0.08 if above else -0.08
    msp.add_text(
        label,
        dxfattribs={"layer": LAYERS.COTAS, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.75},
    ).set_placement(
        (cx, cy + off),
        align=TextEntityAlignment.BOTTOM_CENTER if above else TextEntityAlignment.TOP_CENTER,
    )


# ─────────────────────────── 1) Anclaje epóxico

@dataclass
class EpoxyAnchorData:
    """Parámetros del anclaje con químico."""

    bar: str = "#5"                      # calibre de la barra
    embed_depth_mm: float = 150.0        # profundidad de empotramiento (típ. 10·db)
    product: str = "HIT-HY 200"          # tipo de epóxico
    substrate: str = "Concreto f'c ≥ 21 MPa"
    cover_mm: float = 25.0               # cover al borde del muro/zapata
    notes: list[str] = field(default_factory=list)


def draw_epoxy_anchor_detail(
    msp: Modelspace,
    data: EpoxyAnchorData | None = None,
    *,
    origin: tuple[float, float] = (0.0, 0.0),
) -> tuple[float, float]:
    """Corte vertical de un anclaje epóxico. Devuelve esquina sup-der."""
    data = data or EpoxyAnchorData()
    x0, y0 = origin
    W, H = 4.80, 4.00
    y_sep = _draw_block_frame(
        msp, x0, y0, W, H,
        title=f"ANCLAJE EPÓXICO · {data.bar}",
        subtitle=f"{data.product} — {data.substrate}",
    )

    # Área útil
    area_x = x0 + 0.20
    area_y_top = y_sep - 0.15
    area_w = W - 0.40
    area_h = H - 1.10

    # Dibujamos el concreto de fondo (muro/elemento existente) a la izquierda,
    # y la barra con zona de epóxico entrando.
    concrete_x1 = area_x + 0.20
    concrete_x2 = concrete_x1 + area_w * 0.55
    concrete_y_top = area_y_top - 0.10
    concrete_y_bot = area_y_top - area_h + 0.10

    # Contorno del concreto existente
    msp.add_lwpolyline(
        [
            (concrete_x1, concrete_y_top),
            (concrete_x2, concrete_y_top),
            (concrete_x2, concrete_y_bot),
            (concrete_x1, concrete_y_bot),
            (concrete_x1, concrete_y_top),
        ],
        dxfattribs={"layer": LAYERS.COLUMNAS, "closed": 1},
    )
    _draw_hatch_concrete(msp, [
        (concrete_x1, concrete_y_top),
        (concrete_x2, concrete_y_top),
        (concrete_x2, concrete_y_bot),
        (concrete_x1, concrete_y_bot),
    ])

    # Etiqueta del substrate (vertical a la izquierda)
    msp.add_text(
        "Concreto existente",
        dxfattribs={"layer": LAYERS.TEXTO, "style": TEXT_STYLE,
                    "height": TEXT_HEIGHT * 0.78, "rotation": 90},
    ).set_placement(
        (concrete_x1 - 0.10, (concrete_y_top + concrete_y_bot) / 2),
        align=TextEntityAlignment.MIDDLE_CENTER,
    )

    # Perforación + barra: horizontal entrando desde el lado derecho del concreto
    bar_y = (concrete_y_top + concrete_y_bot) / 2
    bar_free_x_end = area_x + area_w - 0.15
    embed_m = data.embed_depth_mm / 1000.0
    embed_x_start = concrete_x2 - embed_m * 2.5  # factor visual para que se vea
    # (si embed_x_start < concrete_x1, recortamos)
    if embed_x_start < concrete_x1 + 0.05:
        embed_x_start = concrete_x1 + 0.05

    # Zona de epóxico (hatch alrededor de la perforación)
    hole_r = 0.04
    msp.add_lwpolyline(
        [
            (embed_x_start, bar_y + hole_r),
            (concrete_x2, bar_y + hole_r),
            (concrete_x2, bar_y - hole_r),
            (embed_x_start, bar_y - hole_r),
            (embed_x_start, bar_y + hole_r),
        ],
        dxfattribs={"layer": LAYERS.PROYECCION, "closed": 1},
    )
    # Hatch cruzado para distinguirlo del concreto
    hatch = msp.add_hatch(color=5, dxfattribs={"layer": LAYERS.REFUERZO})
    hatch.paths.add_polyline_path(
        [
            (embed_x_start, bar_y + hole_r),
            (concrete_x2, bar_y + hole_r),
            (concrete_x2, bar_y - hole_r),
            (embed_x_start, bar_y - hole_r),
        ],
        is_closed=True,
    )
    hatch.set_pattern_fill("ANSI31", scale=0.02)

    # La barra: línea central + extremos
    msp.add_line(
        (embed_x_start + 0.02, bar_y), (bar_free_x_end, bar_y),
        dxfattribs={"layer": LAYERS.REFUERZO},
    )
    # Cabeza de la barra (rosca o doblez)
    msp.add_line(
        (bar_free_x_end, bar_y + 0.05), (bar_free_x_end, bar_y - 0.05),
        dxfattribs={"layer": LAYERS.REFUERZO},
    )

    # Cota de profundidad de empotramiento
    _dim_arrow_line(
        msp,
        (embed_x_start, bar_y + 0.20),
        (concrete_x2, bar_y + 0.20),
        f"{data.embed_depth_mm:.0f} mm",
    )

    # Notas al pie
    notes = list(data.notes) or [
        f"Barra: {data.bar}  ·  Profundidad: {data.embed_depth_mm:.0f} mm  ·  Epóxico: {data.product}",
        f"Recubrimiento al eje: ≥ {data.cover_mm:.0f} mm",
        "Limpiar la perforación con cepillo y aire comprimido antes de inyectar el químico",
        "Respetar los tiempos de curado del fabricante antes de aplicar carga",
    ]
    y_note = y0 + 0.40
    for note in notes[:4]:
        msp.add_text(
            note,
            dxfattribs={"layer": LAYERS.TEXTO, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.72},
        ).set_placement((x0 + 0.15, y_note),
                        align=TextEntityAlignment.BOTTOM_LEFT)
        y_note -= 0.17

    return (x0 + W, y0 + H)


# ─────────────────────────── 2) Cruce de muros en L

@dataclass
class WallJunctionData:
    """Parámetros compartidos para cruces de muros."""

    wall_thickness_m: float = 0.15
    horizontal_rebar: str = "#4 @ 20 cm"   # refuerzo horizontal en ambos muros
    vertical_dowels: str = "#4 @ 20 cm"    # dovelas verticales en el encuentro
    corner_bars: str = "2#5"                # barras de amarre en la esquina
    cover_mm: float = 25.0


def draw_wall_l_junction(
    msp: Modelspace,
    data: WallJunctionData | None = None,
    *,
    origin: tuple[float, float] = (0.0, 0.0),
) -> tuple[float, float]:
    """Planta del encuentro en L de dos muros."""
    data = data or WallJunctionData()
    x0, y0 = origin
    W, H = 4.80, 4.00
    y_sep = _draw_block_frame(
        msp, x0, y0, W, H,
        title="ENCUENTRO DE MUROS EN L",
        subtitle="Planta — refuerzo de amarre en la esquina",
    )

    # Dibujar la L
    cx = x0 + W / 2
    cy = (y_sep + y0 + 0.80) / 2  # centrar en el área
    L_arm = 1.40
    t = data.wall_thickness_m * 3.0  # escala visual

    # Muro 1: horizontal (eje X) desde (cx, cy) hacia la derecha
    _draw_wall_strip(msp, (cx, cy), (cx + L_arm, cy), t, data)
    # Muro 2: vertical (eje Y) desde (cx, cy) hacia abajo
    _draw_wall_strip(msp, (cx, cy), (cx, cy - L_arm), t, data)

    # Esquina destacada con un rectángulo ligeramente mayor
    corner_size = t * 1.2
    msp.add_lwpolyline(
        [
            (cx - corner_size, cy + corner_size),
            (cx + corner_size, cy + corner_size),
            (cx + corner_size, cy - corner_size),
            (cx - corner_size, cy - corner_size),
            (cx - corner_size, cy + corner_size),
        ],
        dxfattribs={"layer": LAYERS.PROYECCION, "closed": 1},
    )

    # Barras de amarre (horizontales hacia la esquina) — 4 barras simétricas
    for dy in (-t * 0.3, t * 0.3):
        msp.add_line(
            (cx - corner_size * 0.9, cy + dy), (cx + corner_size * 0.9, cy + dy),
            dxfattribs={"layer": LAYERS.REFUERZO},
        )
    for dx in (-t * 0.3, t * 0.3):
        msp.add_line(
            (cx + dx, cy + corner_size * 0.9), (cx + dx, cy - corner_size * 0.9),
            dxfattribs={"layer": LAYERS.REFUERZO},
        )

    # Etiquetas
    msp.add_text(
        f"Dovelas: {data.vertical_dowels}",
        dxfattribs={"layer": LAYERS.TEXTO, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.72},
    ).set_placement((cx + L_arm * 0.5, cy + t + 0.10),
                    align=TextEntityAlignment.BOTTOM_CENTER)
    msp.add_text(
        f"Esquina: {data.corner_bars}",
        dxfattribs={"layer": LAYERS.TEXTO, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.72},
    ).set_placement((cx - L_arm * 0.3, cy - L_arm * 0.5),
                    align=TextEntityAlignment.MIDDLE_CENTER)

    # Cotas
    _dim_arrow_line(msp,
                    (cx - t / 2, cy + L_arm * 0.5),
                    (cx + t / 2, cy + L_arm * 0.5),
                    f"t = {int(data.wall_thickness_m * 100)} cm")

    # Notas al pie
    notes = [
        f"Muro t = {data.wall_thickness_m * 100:.0f} cm  ·  horizontal {data.horizontal_rebar}  ·  dovelas verticales {data.vertical_dowels}",
        f"Barras de amarre en esquina: {data.corner_bars}  ·  recubrimiento ≥ {data.cover_mm:.0f} mm",
        "Las dovelas se anclan en ambos muros con longitud ≥ 40·db",
    ]
    y_note = y0 + 0.40
    for note in notes[:3]:
        msp.add_text(
            note,
            dxfattribs={"layer": LAYERS.TEXTO, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.72},
        ).set_placement((x0 + 0.15, y_note),
                        align=TextEntityAlignment.BOTTOM_LEFT)
        y_note -= 0.17

    return (x0 + W, y0 + H)


def _draw_wall_strip(
    msp: Modelspace,
    p1: tuple[float, float], p2: tuple[float, float],
    thickness: float,
    data: WallJunctionData,
) -> None:
    """Dibuja una franja de muro desde p1 a p2 con thickness."""
    x1, y1 = p1
    x2, y2 = p2
    # Para esta primera versión solo manejamos muros alineados con los ejes.
    if abs(x2 - x1) > abs(y2 - y1):
        # Horizontal
        verts = [
            (min(x1, x2), y1 - thickness / 2),
            (max(x1, x2), y1 - thickness / 2),
            (max(x1, x2), y1 + thickness / 2),
            (min(x1, x2), y1 + thickness / 2),
            (min(x1, x2), y1 - thickness / 2),
        ]
    else:
        # Vertical
        verts = [
            (x1 - thickness / 2, min(y1, y2)),
            (x1 + thickness / 2, min(y1, y2)),
            (x1 + thickness / 2, max(y1, y2)),
            (x1 - thickness / 2, max(y1, y2)),
            (x1 - thickness / 2, min(y1, y2)),
        ]
    msp.add_lwpolyline(verts, dxfattribs={"layer": LAYERS.COLUMNAS, "closed": 1})
    _draw_hatch_concrete(msp, verts[:-1])


# ─────────────────────────── 3) Cruce de muros en T

def draw_wall_t_junction(
    msp: Modelspace,
    data: WallJunctionData | None = None,
    *,
    origin: tuple[float, float] = (0.0, 0.0),
) -> tuple[float, float]:
    """Planta del encuentro en T."""
    data = data or WallJunctionData()
    x0, y0 = origin
    W, H = 4.80, 4.00
    y_sep = _draw_block_frame(
        msp, x0, y0, W, H,
        title="ENCUENTRO DE MUROS EN T",
        subtitle="Planta — muro pasante + dovelas",
    )

    cx = x0 + W / 2
    cy = (y_sep + y0 + 0.80) / 2
    t = data.wall_thickness_m * 3.0
    L_arm = 1.40

    # Muro pasante (horizontal)
    _draw_wall_strip(msp, (cx - L_arm, cy), (cx + L_arm, cy), t, data)
    # Muro perpendicular hacia abajo
    _draw_wall_strip(msp, (cx, cy), (cx, cy - L_arm), t, data)

    # Esquina/encuentro destacado
    corner_size = t * 1.2
    msp.add_lwpolyline(
        [
            (cx - corner_size, cy + corner_size),
            (cx + corner_size, cy + corner_size),
            (cx + corner_size, cy - corner_size),
            (cx - corner_size, cy - corner_size),
            (cx - corner_size, cy + corner_size),
        ],
        dxfattribs={"layer": LAYERS.PROYECCION, "closed": 1},
    )

    # Refuerzo horizontal pasante
    for dy in (-t * 0.3, t * 0.3):
        msp.add_line(
            (cx - L_arm * 0.9, cy + dy), (cx + L_arm * 0.9, cy + dy),
            dxfattribs={"layer": LAYERS.REFUERZO},
        )
    # Dovelas verticales en el encuentro
    for dx in (-t * 0.3, t * 0.3):
        msp.add_line(
            (cx + dx, cy + corner_size * 0.9),
            (cx + dx, cy - L_arm * 0.9),
            dxfattribs={"layer": LAYERS.REFUERZO},
        )

    # Etiquetas
    msp.add_text(
        f"Horizontal pasante: {data.horizontal_rebar}",
        dxfattribs={"layer": LAYERS.TEXTO, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.72},
    ).set_placement((cx, cy + t + 0.10),
                    align=TextEntityAlignment.BOTTOM_CENTER)
    msp.add_text(
        f"Dovelas: {data.vertical_dowels}",
        dxfattribs={"layer": LAYERS.TEXTO, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.72},
    ).set_placement((cx + corner_size + 0.10, cy - L_arm * 0.5),
                    align=TextEntityAlignment.MIDDLE_LEFT)

    # Notas
    notes = [
        f"Muro pasante t = {data.wall_thickness_m * 100:.0f} cm  ·  horizontal {data.horizontal_rebar}",
        f"Dovelas en el muro perpendicular: {data.vertical_dowels}",
        "Longitud de anclaje de las dovelas ≥ 40·db en el muro pasante",
    ]
    y_note = y0 + 0.40
    for note in notes[:3]:
        msp.add_text(
            note,
            dxfattribs={"layer": LAYERS.TEXTO, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.72},
        ).set_placement((x0 + 0.15, y_note),
                        align=TextEntityAlignment.BOTTOM_LEFT)
        y_note -= 0.17

    return (x0 + W, y0 + H)


# ─────────────────────────── 4) Pasa-tubos

@dataclass
class PipeThroughData:
    """Parámetros del pasa-tubos en muro o losa."""

    host: str = "muro"                      # "muro" | "losa"
    host_thickness_m: float = 0.15
    pipe_diameter_mm: float = 150.0
    additional_bars: str = "2#4 arriba + 2#4 abajo"
    bar_spacing_mm: float = 50.0            # separación a la perforación


def draw_pipe_through_detail(
    msp: Modelspace,
    data: PipeThroughData | None = None,
    *,
    origin: tuple[float, float] = (0.0, 0.0),
) -> tuple[float, float]:
    """Corte vertical del pasa-tubos con refuerzo adicional alrededor."""
    data = data or PipeThroughData()
    x0, y0 = origin
    W, H = 4.80, 4.00
    y_sep = _draw_block_frame(
        msp, x0, y0, W, H,
        title=f"PASA-TUBOS EN {data.host.upper()}",
        subtitle=f"Corte — refuerzo adicional Ø{data.pipe_diameter_mm:.0f} mm",
    )

    area_x = x0 + 0.20
    area_y_top = y_sep - 0.15
    area_w = W - 0.40
    area_h = H - 1.10

    # Dibujamos el muro/losa como un rectángulo horizontal con hatch
    host_y = area_y_top - area_h / 2
    host_x1 = area_x + 0.10
    host_x2 = host_x1 + area_w - 0.20
    host_t_vis = max(0.40, data.host_thickness_m * 3.0)
    host_verts = [
        (host_x1, host_y - host_t_vis / 2),
        (host_x2, host_y - host_t_vis / 2),
        (host_x2, host_y + host_t_vis / 2),
        (host_x1, host_y + host_t_vis / 2),
        (host_x1, host_y - host_t_vis / 2),
    ]
    msp.add_lwpolyline(host_verts, dxfattribs={"layer": LAYERS.COLUMNAS, "closed": 1})
    _draw_hatch_concrete(msp, host_verts[:-1])

    # Tubo atravesando
    cx = (host_x1 + host_x2) / 2
    pipe_r_vis = max(0.15, data.pipe_diameter_mm / 500.0)
    msp.add_circle((cx, host_y), pipe_r_vis,
                   dxfattribs={"layer": LAYERS.PROYECCION})
    msp.add_text(
        f"Ø{data.pipe_diameter_mm:.0f} mm",
        dxfattribs={"layer": LAYERS.TEXTO, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.78},
    ).set_placement((cx, host_y),
                    align=TextEntityAlignment.MIDDLE_CENTER)

    # Refuerzo adicional (2 barras arriba del tubo y 2 abajo)
    sp = data.bar_spacing_mm / 1000.0
    for offset in (pipe_r_vis + sp, pipe_r_vis + sp * 2.5):
        for sign in (-1, 1):
            msp.add_line(
                (host_x1 + 0.08, host_y + sign * offset),
                (host_x2 - 0.08, host_y + sign * offset),
                dxfattribs={"layer": LAYERS.REFUERZO},
            )

    # Cotas
    _dim_arrow_line(
        msp,
        (host_x1, host_y - host_t_vis / 2 - 0.20),
        (host_x2, host_y - host_t_vis / 2 - 0.20),
        "Elemento (muro/losa)",
    )
    msp.add_text(
        f"t = {data.host_thickness_m * 100:.0f} cm",
        dxfattribs={"layer": LAYERS.COTAS, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.75},
    ).set_placement(
        (host_x2 + 0.15, host_y),
        align=TextEntityAlignment.MIDDLE_LEFT,
    )

    # Notas
    notes = [
        f"Diámetro del tubo: Ø{data.pipe_diameter_mm:.0f} mm  ·  elemento t = {data.host_thickness_m * 100:.0f} cm",
        f"Refuerzo adicional: {data.additional_bars}",
        "Separación mínima entre perforaciones ≥ 3·Ø del tubo",
        "No perforar el elemento a menos de 3·Ø del borde",
    ]
    y_note = y0 + 0.40
    for note in notes[:4]:
        msp.add_text(
            note,
            dxfattribs={"layer": LAYERS.TEXTO, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.72},
        ).set_placement((x0 + 0.15, y_note),
                        align=TextEntityAlignment.BOTTOM_LEFT)
        y_note -= 0.17

    return (x0 + W, y0 + H)
