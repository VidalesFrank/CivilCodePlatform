"""Componentes metálicos reutilizables — placa base y conexiones soldadas.

Replica los detalles del P20, P21 y P22 del paquete CDI Chigorodó para los
kioskos y las cubiertas con perfilería PTE A500. Son bloques auto-contenidos
que se dibujan una vez y se pegan en cualquier plano futuro.

Piezas:
- `draw_base_plate_detail` — planta + elevación de placa base con pernos
  de anclaje y grout.
- `draw_welded_connection_detail` — dos perfiles PTE encontrándose con
  cordones de filete o CJP, con cartelas opcionales.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from ezdxf.enums import TextEntityAlignment
from ezdxf.layouts import Modelspace

from .details import _draw_block_frame, _draw_hatch_concrete, _dim_arrow_line
from .document import LAYERS, TEXT_STYLE, TEXT_HEIGHT, TEXT_HEIGHT_BIG


# ─────────────────────────── Placa base

@dataclass
class BasePlateData:
    """Parámetros de una placa base con pernos de anclaje."""

    name: str = "PB-1"
    plate_Lx_mm: float = 300.0             # dimensión en X
    plate_Ly_mm: float = 300.0             # dimensión en Y
    plate_t_mm: float = 19.0               # espesor (típ. 12.7, 19, 25 mm)
    plate_material: str = "ASTM A36"
    column_section: str = "PTE 150×150×4.5"
    column_size_mm: float = 150.0          # lado del tubo (para dibujar)
    bolt_count: int = 4                     # 4 u 8 pernos
    bolt_diameter_mm: float = 19.0          # Ø 5/8" = 15.9, Ø 3/4" = 19.0
    bolt_edge_distance_mm: float = 50.0     # distancia al borde
    bolt_length_mm: float = 500.0           # longitud de anclaje dentro del pedestal
    bolt_grade: str = "ASTM F1554 Gr. 36"
    grout_thickness_mm: float = 30.0        # mortero de nivelación
    pedestal_size_mm: float = 500.0         # dimensión del pedestal (para la vista)
    weld_size_mm: float = 6.0               # cordón de filete columna → placa
    weld_notes: str = "Soldadura de filete E70XX todo el perímetro"
    notes: list[str] = field(default_factory=list)


def draw_base_plate_detail(
    msp: Modelspace,
    data: BasePlateData | None = None,
    *,
    origin: tuple[float, float] = (0.0, 0.0),
) -> tuple[float, float]:
    """Planta (izquierda) + elevación (derecha) de la placa base."""
    data = data or BasePlateData()
    x0, y0 = origin
    W, H = 10.0, 6.00
    y_sep = _draw_block_frame(
        msp, x0, y0, W, H,
        title=f"DETALLE PLACA BASE · {data.name}",
        subtitle=f"{data.column_section} → {data.plate_Lx_mm:.0f}×{data.plate_Ly_mm:.0f}×{data.plate_t_mm:.0f} mm",
    )

    # Áreas
    area_w = W / 2 - 0.30
    area_h = H - 1.50
    x_planta = x0 + 0.20
    x_elev = x0 + W / 2 + 0.10
    y_area_top = y_sep - 0.20

    # Separador vertical entre las dos vistas
    msp.add_line(
        (x0 + W / 2, y_sep), (x0 + W / 2, y0),
        dxfattribs={"layer": LAYERS.PROYECCION},
    )

    # Títulos de cada vista
    for xc, title in ((x_planta + area_w / 2, "PLANTA"),
                       (x_elev + area_w / 2, "ELEVACIÓN")):
        msp.add_text(
            title,
            dxfattribs={"layer": LAYERS.TITULO, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.9},
        ).set_placement(
            (xc, y_sep - 0.15),
            align=TextEntityAlignment.MIDDLE_CENTER,
        )

    # ── Planta
    _draw_base_plate_planta(
        msp, data,
        x0=x_planta, y_top=y_area_top - 0.25,
        area_w=area_w, area_h=area_h - 0.35,
    )

    # ── Elevación
    _draw_base_plate_elevacion(
        msp, data,
        x0=x_elev, y_top=y_area_top - 0.25,
        area_w=area_w, area_h=area_h - 0.35,
    )

    # Notas al pie
    notes = list(data.notes) or [
        f"Placa: {data.plate_Lx_mm:.0f}×{data.plate_Ly_mm:.0f}×{data.plate_t_mm:.0f} mm  ·  "
        f"{data.plate_material}",
        f"Pernos: {data.bolt_count} × Ø{data.bolt_diameter_mm:.0f} mm · L = {data.bolt_length_mm:.0f} mm · {data.bolt_grade}",
        f"Grout: mortero expansivo de alta resistencia, espesor {data.grout_thickness_mm:.0f} mm",
        data.weld_notes,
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


def _draw_base_plate_planta(
    msp: Modelspace,
    data: BasePlateData,
    x0: float, y_top: float,
    area_w: float, area_h: float,
) -> None:
    """Dibuja la vista en planta de la placa con pernos."""
    scale = min(area_w / data.plate_Lx_mm, area_h / data.plate_Ly_mm) * 700.0  # mm -> dibujo
    plate_w = data.plate_Lx_mm / 1000.0 * scale
    plate_h = data.plate_Ly_mm / 1000.0 * scale
    cx = x0 + area_w / 2
    cy = y_top - area_h / 2

    # Placa (polyline cerrado + hatch)
    plate_verts = [
        (cx - plate_w / 2, cy - plate_h / 2),
        (cx + plate_w / 2, cy - plate_h / 2),
        (cx + plate_w / 2, cy + plate_h / 2),
        (cx - plate_w / 2, cy + plate_h / 2),
        (cx - plate_w / 2, cy - plate_h / 2),
    ]
    msp.add_lwpolyline(plate_verts, dxfattribs={"layer": LAYERS.COLUMNAS, "closed": 1})

    # Columna sobre la placa (tubo cuadrado)
    col_s = data.column_size_mm / 1000.0 * scale
    msp.add_lwpolyline(
        [
            (cx - col_s / 2, cy - col_s / 2),
            (cx + col_s / 2, cy - col_s / 2),
            (cx + col_s / 2, cy + col_s / 2),
            (cx - col_s / 2, cy + col_s / 2),
            (cx - col_s / 2, cy - col_s / 2),
        ],
        dxfattribs={"layer": LAYERS.TITULO, "closed": 1},
    )

    # Pernos
    edge = data.bolt_edge_distance_mm / 1000.0 * scale
    bolt_r = (data.bolt_diameter_mm / 2) / 1000.0 * scale
    positions: list[tuple[float, float]] = []
    if data.bolt_count == 4:
        positions = [
            (cx - plate_w / 2 + edge, cy - plate_h / 2 + edge),
            (cx + plate_w / 2 - edge, cy - plate_h / 2 + edge),
            (cx + plate_w / 2 - edge, cy + plate_h / 2 - edge),
            (cx - plate_w / 2 + edge, cy + plate_h / 2 - edge),
        ]
    elif data.bolt_count == 8:
        # 4 esquinas + 4 medios lados
        positions = [
            (cx - plate_w / 2 + edge, cy - plate_h / 2 + edge),
            (cx + plate_w / 2 - edge, cy - plate_h / 2 + edge),
            (cx + plate_w / 2 - edge, cy + plate_h / 2 - edge),
            (cx - plate_w / 2 + edge, cy + plate_h / 2 - edge),
            (cx, cy - plate_h / 2 + edge),
            (cx, cy + plate_h / 2 - edge),
            (cx - plate_w / 2 + edge, cy),
            (cx + plate_w / 2 - edge, cy),
        ]
    else:
        # Distribución proporcional en el perímetro
        for i in range(data.bolt_count):
            angle = 2 * 3.1416 * i / data.bolt_count
            import math as _m
            positions.append((
                cx + plate_w / 2 * 0.85 * _m.cos(angle),
                cy + plate_h / 2 * 0.85 * _m.sin(angle),
            ))
    for bx, by in positions:
        msp.add_circle((bx, by), max(bolt_r, 0.03),
                       dxfattribs={"layer": LAYERS.REFUERZO})

    # Cotas del borde
    _dim_arrow_line(
        msp,
        (cx - plate_w / 2, cy - plate_h / 2 - 0.20),
        (cx + plate_w / 2, cy - plate_h / 2 - 0.20),
        f"{data.plate_Lx_mm:.0f}",
    )
    # Cota de distancia al borde
    _dim_arrow_line(
        msp,
        (cx - plate_w / 2, cy + plate_h / 2 + 0.15),
        (cx - plate_w / 2 + edge, cy + plate_h / 2 + 0.15),
        f"{data.bolt_edge_distance_mm:.0f}",
    )


def _draw_base_plate_elevacion(
    msp: Modelspace,
    data: BasePlateData,
    x0: float, y_top: float,
    area_w: float, area_h: float,
) -> None:
    """Vista lateral: columna → placa → grout → pedestal con pernos anclados."""
    scale = min(area_w / (data.plate_Lx_mm + 200), area_h / 600) * 400
    plate_w = data.plate_Lx_mm / 1000.0 * scale
    plate_t_vis = max(0.05, data.plate_t_mm / 1000.0 * scale * 3)
    grout_t_vis = max(0.04, data.grout_thickness_mm / 1000.0 * scale * 2)
    bolt_L_vis = min(area_h * 0.55, data.bolt_length_mm / 1000.0 * scale * 2.5)

    cx = x0 + area_w / 2
    # Niveles verticales
    y_bottom_bolt = y_top - area_h + 0.25
    y_pedestal_top = y_bottom_bolt + bolt_L_vis
    y_grout_bot = y_pedestal_top
    y_grout_top = y_grout_bot + grout_t_vis
    y_plate_bot = y_grout_top
    y_plate_top = y_plate_bot + plate_t_vis

    # Pedestal de concreto (hatch)
    ped_w = plate_w * 1.4
    ped_verts = [
        (cx - ped_w / 2, y_bottom_bolt),
        (cx + ped_w / 2, y_bottom_bolt),
        (cx + ped_w / 2, y_pedestal_top),
        (cx - ped_w / 2, y_pedestal_top),
        (cx - ped_w / 2, y_bottom_bolt),
    ]
    msp.add_lwpolyline(ped_verts, dxfattribs={"layer": LAYERS.COLUMNAS, "closed": 1})
    _draw_hatch_concrete(msp, ped_verts[:-1])

    # Grout
    msp.add_lwpolyline(
        [
            (cx - plate_w / 2, y_grout_bot),
            (cx + plate_w / 2, y_grout_bot),
            (cx + plate_w / 2, y_grout_top),
            (cx - plate_w / 2, y_grout_top),
            (cx - plate_w / 2, y_grout_bot),
        ],
        dxfattribs={"layer": LAYERS.PROYECCION, "closed": 1},
    )
    msp.add_text(
        f"Grout {data.grout_thickness_mm:.0f} mm",
        dxfattribs={"layer": LAYERS.TEXTO, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.65},
    ).set_placement(
        (cx + plate_w / 2 + 0.08, (y_grout_bot + y_grout_top) / 2),
        align=TextEntityAlignment.MIDDLE_LEFT,
    )

    # Placa
    msp.add_lwpolyline(
        [
            (cx - plate_w / 2, y_plate_bot),
            (cx + plate_w / 2, y_plate_bot),
            (cx + plate_w / 2, y_plate_top),
            (cx - plate_w / 2, y_plate_top),
            (cx - plate_w / 2, y_plate_bot),
        ],
        dxfattribs={"layer": LAYERS.TITULO, "closed": 1},
    )

    # Columna (tubo PTE)
    col_w = data.column_size_mm / 1000.0 * scale
    col_h_vis = area_h * 0.30
    msp.add_lwpolyline(
        [
            (cx - col_w / 2, y_plate_top),
            (cx + col_w / 2, y_plate_top),
            (cx + col_w / 2, y_plate_top + col_h_vis),
            (cx - col_w / 2, y_plate_top + col_h_vis),
            (cx - col_w / 2, y_plate_top),
        ],
        dxfattribs={"layer": LAYERS.TITULO, "closed": 1},
    )
    # Cordón de soldadura: triángulo en la unión columna/placa (a cada lado)
    weld_size_vis = max(0.04, data.weld_size_mm / 1000.0 * scale * 2)
    for sign in (-1, 1):
        msp.add_lwpolyline(
            [
                (cx + sign * col_w / 2, y_plate_top),
                (cx + sign * (col_w / 2 + weld_size_vis), y_plate_top),
                (cx + sign * col_w / 2, y_plate_top + weld_size_vis),
                (cx + sign * col_w / 2, y_plate_top),
            ],
            dxfattribs={"layer": LAYERS.REFUERZO, "closed": 1},
        )

    # Pernos de anclaje (2 verticales visibles en la elevación)
    edge = data.bolt_edge_distance_mm / 1000.0 * scale
    bolt_r = 0.03
    for sign in (-1, 1):
        bx = cx + sign * (plate_w / 2 - edge)
        # Parte dentro del pedestal
        msp.add_line((bx, y_bottom_bolt + 0.05), (bx, y_plate_top),
                     dxfattribs={"layer": LAYERS.REFUERZO})
        # Doblez de anclaje (gancho a 90°)
        msp.add_line((bx, y_bottom_bolt + 0.05),
                     (bx + sign * 0.10, y_bottom_bolt + 0.05),
                     dxfattribs={"layer": LAYERS.REFUERZO})
        # Tuerca + arandela encima
        msp.add_lwpolyline(
            [
                (bx - 0.05, y_plate_top),
                (bx + 0.05, y_plate_top),
                (bx + 0.05, y_plate_top + 0.08),
                (bx - 0.05, y_plate_top + 0.08),
                (bx - 0.05, y_plate_top),
            ],
            dxfattribs={"layer": LAYERS.TITULO, "closed": 1},
        )

    # Etiquetas verticales
    msp.add_text(
        data.column_section,
        dxfattribs={"layer": LAYERS.TITULO, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.78},
    ).set_placement((cx, y_plate_top + col_h_vis + 0.05),
                    align=TextEntityAlignment.BOTTOM_CENTER)

    # Cota del grout + placa
    _dim_arrow_line(
        msp,
        (cx - plate_w / 2 - 0.20, y_plate_bot),
        (cx - plate_w / 2 - 0.20, y_plate_top),
        f"t = {data.plate_t_mm:.0f}",
    )


# ─────────────────────────── Conexión soldada típica

@dataclass
class WeldedConnectionData:
    """Parámetros de una conexión soldada entre dos perfiles tubulares."""

    section_a: str = "PTE 200×100×3.0"
    section_b: str = "PTE 150×50×3.0"
    weld_type: str = "filete"                # "filete" | "CJP"
    weld_size_mm: float = 6.0                # tamaño del cordón de filete
    electrode: str = "E70XX"
    with_stiffener: bool = False
    stiffener_description: str = "PL 9.5×100×210"
    notes: list[str] = field(default_factory=list)


def draw_welded_connection_detail(
    msp: Modelspace,
    data: WeldedConnectionData | None = None,
    *,
    origin: tuple[float, float] = (0.0, 0.0),
) -> tuple[float, float]:
    """Vista lateral de la unión entre dos perfiles con cordón soldado."""
    data = data or WeldedConnectionData()
    x0, y0 = origin
    W, H = 6.50, 5.00
    y_sep = _draw_block_frame(
        msp, x0, y0, W, H,
        title=f"CONEXIÓN SOLDADA · {data.weld_type.upper()}",
        subtitle=f"{data.section_a}  +  {data.section_b}",
    )

    area_x = x0 + 0.20
    area_y_top = y_sep - 0.20
    area_w = W - 0.40
    area_h = H - 1.20

    # Centro del área
    cx = area_x + area_w / 2
    cy = area_y_top - area_h / 2

    # Sección A horizontal (más grande, encima)
    A_w = area_w * 0.70
    A_h = 0.50
    msp.add_lwpolyline(
        [
            (cx - A_w / 2, cy + A_h / 2),
            (cx + A_w / 2, cy + A_h / 2),
            (cx + A_w / 2, cy - A_h / 2),
            (cx - A_w / 2, cy - A_h / 2),
            (cx - A_w / 2, cy + A_h / 2),
        ],
        dxfattribs={"layer": LAYERS.TITULO, "closed": 1},
    )

    # Sección B diagonal (más pequeña, llegando desde abajo-izquierda)
    B_angle_deg = 35
    import math as _m
    B_angle = _m.radians(B_angle_deg)
    B_len = area_w * 0.45
    B_h = 0.30
    # Punto de encuentro
    meet_x = cx - A_w / 4
    meet_y = cy - A_h / 2
    # Vértices del perfil B rotado
    cos_a, sin_a = _m.cos(B_angle), _m.sin(B_angle)
    corners = [
        (0, -B_h / 2),
        (-B_len, -B_h / 2),
        (-B_len, B_h / 2),
        (0, B_h / 2),
    ]
    rot_verts = []
    for ex, ey in corners:
        rx = meet_x + ex * cos_a - ey * sin_a
        ry = meet_y + ex * sin_a + ey * cos_a
        rot_verts.append((rx, ry))
    rot_verts.append(rot_verts[0])
    msp.add_lwpolyline(rot_verts, dxfattribs={"layer": LAYERS.TITULO, "closed": 1})

    # Cordón de soldadura: triángulo en el punto de encuentro
    weld_vis = max(0.05, data.weld_size_mm / 1000.0 * 10)
    msp.add_lwpolyline(
        [
            (meet_x, meet_y),
            (meet_x - weld_vis, meet_y),
            (meet_x, meet_y - weld_vis),
            (meet_x, meet_y),
        ],
        dxfattribs={"layer": LAYERS.REFUERZO, "closed": 1},
    )
    # Flecha hacia el cordón con label
    msp.add_line(
        (meet_x + 0.5, meet_y + 0.4), (meet_x + 0.1, meet_y + 0.05),
        dxfattribs={"layer": LAYERS.COTAS},
    )
    label = (
        f"▽ {data.weld_size_mm:.0f} mm filete"
        if data.weld_type == "filete"
        else "▽ CJP"
    )
    msp.add_text(
        label,
        dxfattribs={"layer": LAYERS.COTAS, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.78},
    ).set_placement(
        (meet_x + 0.55, meet_y + 0.45),
        align=TextEntityAlignment.BOTTOM_LEFT,
    )

    # Cartela opcional (PL)
    if data.with_stiffener:
        stiff_x = meet_x - 0.35
        stiff_y = meet_y + 0.10
        msp.add_lwpolyline(
            [
                (meet_x + 0.02, meet_y + 0.02),
                (stiff_x, meet_y - 0.05),
                (stiff_x, stiff_y + 0.05),
                (meet_x + 0.02, stiff_y),
                (meet_x + 0.02, meet_y + 0.02),
            ],
            dxfattribs={"layer": LAYERS.PROYECCION, "closed": 1},
        )
        msp.add_text(
            f"Cartela {data.stiffener_description}",
            dxfattribs={"layer": LAYERS.TEXTO, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.72},
        ).set_placement(
            (stiff_x, meet_y - 0.15),
            align=TextEntityAlignment.MIDDLE_LEFT,
        )

    # Etiquetas de los perfiles
    msp.add_text(
        data.section_a,
        dxfattribs={"layer": LAYERS.TITULO, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.8},
    ).set_placement(
        (cx + A_w / 2 - 0.10, cy + A_h / 2 + 0.05),
        align=TextEntityAlignment.BOTTOM_RIGHT,
    )
    msp.add_text(
        data.section_b,
        dxfattribs={"layer": LAYERS.TITULO, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.78},
    ).set_placement(
        rot_verts[1],
        align=TextEntityAlignment.BOTTOM_LEFT,
    )

    # Notas
    notes = list(data.notes) or [
        f"Soldadura: {data.weld_type}  ·  tamaño {data.weld_size_mm:.0f} mm  ·  electrodo {data.electrode}",
        f"Perfiles: {data.section_a} y {data.section_b} (A500 Gr. C)",
        "Inspección visual todos los cordones + prueba por líquidos penetrantes 10 %",
    ]
    if data.with_stiffener:
        notes.append(f"Cartela de refuerzo: {data.stiffener_description} (A36)")
    y_note = y0 + 0.40
    for note in notes[:4]:
        msp.add_text(
            note,
            dxfattribs={"layer": LAYERS.TEXTO, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.72},
        ).set_placement((x0 + 0.15, y_note),
                        align=TextEntityAlignment.BOTTOM_LEFT)
        y_note -= 0.17

    return (x0 + W, y0 + H)
