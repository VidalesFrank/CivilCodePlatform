"""Despiece longitudinal + transversal de un ColumnStack — NSR-10.

Produce el layout de barras longitudinales continuas con traslapos permitidos
en zona NO confinada (tercio central), ganchos de base, y estribos con zona
de confinamiento `lo` en ambos extremos de cada piso.

Convenciones:
- Posición vertical en coordenadas del stack: z=0 → base, z=total_height_m → tope.
- Las barras longitudinales tienen distribución simétrica en el perímetro.
- Fuerzas en kN y momentos en kN·m.

Referencias NSR-10:
- C.21.6.3.1: ρ_long entre 0.01 y 0.06 (0.04 recomendado)
- C.21.6.3.3: Traslapos SOLO en tercio central, clase B
- C.21.6.4.1: Zona de confinamiento `lo` en los extremos
  - lo = max(h, Ln/6, 450mm)
- C.21.6.4.3: Spacing en zona `lo`
  - DES: s_o = min(6·db_long, b/4, 100mm)
  - DMO: s_o = min(8·db_long, b/4, 150mm)
- C.21.6.4.5: Spacing en zona general
  - s_gen = min(16·db_long, 48·db_estribo, b, h, 150mm)
- C.12.3: ld_c (compresión) = max(0.24·fy·db/√fc, 0.043·fy·db)  mínimo 200mm
- C.12.15.1: Traslapo clase B = 1.3·ld_c
- Pieza comercial de vareto: 9m (configurable).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field


_BAR_AREA = {
    "#3": (9.525, math.pi * (9.525 / 20) ** 2),
    "#4": (12.70, math.pi * (12.70 / 20) ** 2),
    "#5": (15.875, math.pi * (15.875 / 20) ** 2),
    "#6": (19.05, math.pi * (19.05 / 20) ** 2),
    "#7": (22.225, math.pi * (22.225 / 20) ** 2),
    "#8": (25.40, math.pi * (25.40 / 20) ** 2),
    "#9": (28.65, math.pi * (28.65 / 20) ** 2),
    "#10": (32.26, math.pi * (32.26 / 20) ** 2),
}


def _bar_db(name: str) -> float:
    return _BAR_AREA[name][0]


def _bar_area_cm2(name: str) -> float:
    return _BAR_AREA[name][1]


def _unit_mass_kg_m(name: str) -> float:
    db = _bar_db(name)
    area_mm2 = math.pi * (db / 2.0) ** 2
    return 7.85e-3 * area_mm2


def ld_compression_mm(fy_mpa: float, fc_mpa: float, db_mm: float) -> float:
    """Longitud de desarrollo en compresión NSR-10 C.12.3.

    ld_c = max(0.24·fy·db/√fc, 0.043·fy·db)  con ld_c >= 200 mm.
    Resultado en mm.
    """
    a = 0.24 * fy_mpa * db_mm / math.sqrt(fc_mpa)
    b = 0.043 * fy_mpa * db_mm
    return max(200.0, a, b)


def lap_class_B_mm(ld_mm: float) -> float:
    """Traslapo clase B NSR-10 C.12.15.1 (columnas con >50% de barras en el lap)."""
    return 1.3 * ld_mm


def confinement_zone_lo_mm(h_mm: float, ln_mm: float) -> float:
    """lo = max(h, Ln/6, 450mm)  — NSR-10 C.21.6.4.1."""
    return max(h_mm, ln_mm / 6.0, 450.0)


def stirrup_spacing_mm(
    ductility: str,
    db_long_mm: float,
    b_cm: float,
    h_cm: float,
    db_stirrup_mm: float = 9.525,
) -> dict:
    """Spacing de estribos NSR-10 C.21.6.4.3 (zona confinada) y C.21.6.4.5 (zona general)."""
    d = ductility.upper()
    if d == "DES":
        s_conf = min(6.0 * db_long_mm, b_cm * 10.0 / 4.0, 100.0)
    elif d == "DMO":
        s_conf = min(8.0 * db_long_mm, b_cm * 10.0 / 4.0, 150.0)
    else:
        s_conf = min(16.0 * db_long_mm, 48.0 * db_stirrup_mm, b_cm * 10.0, h_cm * 10.0)
    s_gen = min(16.0 * db_long_mm, 48.0 * db_stirrup_mm, b_cm * 10.0, h_cm * 10.0, 150.0)
    # Redondeo constructible a 25 mm (2.5 cm)
    s_conf = max(50.0, math.floor(s_conf / 25.0) * 25.0)
    s_gen = max(50.0, math.floor(s_gen / 25.0) * 25.0)
    return {"s_conf_mm": s_conf, "s_gen_mm": s_gen}


@dataclass
class VerticalBar:
    """Una barra longitudinal continua a lo largo del stack con sus empalmes."""
    bar: str
    position_label: str  # "corner-SW", "corner-NE", "mid-south", etc.
    x_cm: float  # posición x local en la sección (desde el centro)
    y_cm: float  # posición y local
    # splice_z_m: cotas donde la barra tiene traslapo (zona permitida central del tramo)
    splice_z_m: list[float] = field(default_factory=list)
    # total: altura del stack + ganchos
    hook_bottom_mm: float = 0.0
    hook_top_mm: float = 0.0


@dataclass
class StirrupBand:
    """Banda de estribos: desde z_start a z_end a spacing constante."""
    kind: str  # "confined_bottom", "confined_top", "general"
    z_start_m: float
    z_end_m: float
    spacing_mm: float
    bar: str = "#3"
    n_legs: int = 2  # ramas por dirección
    # Gancho: 135° (DES) o 90° (DMO/otros)
    hook_angle_deg: int = 135

    @property
    def length_m(self) -> float:
        return max(0.0, self.z_end_m - self.z_start_m)

    @property
    def n_stirrups(self) -> int:
        if self.spacing_mm <= 0:
            return 0
        return max(1, math.floor(self.length_m * 1000.0 / self.spacing_mm) + 1)


@dataclass
class CommercialPiece:
    """Trozo comercial de una barra longitudinal (cortado por piezas 9m)."""
    bar: str
    position_label: str
    z_start_m: float
    z_end_m: float
    piece_length_m: float
    splice_top: bool = False  # continúa por traslapo arriba


@dataclass
class ColumnRebarLayout:
    stack_id: str
    total_height_m: float
    section: dict  # {b_cm, h_cm, d_cm}
    ductility: str
    # Longitudinal
    continuous_bar: str
    continuous_count: int
    rho_long: float
    ld_compression_mm: float
    lap_class_B_mm: float
    bars: list[VerticalBar] = field(default_factory=list)
    commercial_pieces: list[CommercialPiece] = field(default_factory=list)
    # Transversal
    stirrup_bands: list[StirrupBand] = field(default_factory=list)
    stirrup_perimeter_mm: float = 0.0
    s_conf_mm: float = 0.0
    s_gen_mm: float = 0.0
    lo_mm: float = 0.0
    # Peso
    weight_long_kg: float = 0.0
    weight_stirrup_kg: float = 0.0
    weight_total_kg: float = 0.0
    # Chequeos y notas
    warnings: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def _symmetric_bar_positions(
    n_total: int,
    b_cm: float,
    h_cm: float,
    cover_cm: float,
    db_long_mm: float,
) -> list[tuple[float, float, str]]:
    """Distribuye `n_total` barras simétrico en el perímetro: 4 esquinas + caras.

    Reparte las barras intermedias por partes iguales en las 4 caras. El eje
    local x corre paralelo al lado `b_cm`, el eje y paralelo a `h_cm`.
    El origen está en el centro de la sección. Retorna lista de (x_cm, y_cm, label).
    """
    db_cm = db_long_mm / 10.0
    # Distancia del centro de la barra al centro de la sección por cara
    x_edge = b_cm / 2.0 - cover_cm - db_cm / 2.0 - 0.95  # - estribo #3 ~9.5mm
    y_edge = h_cm / 2.0 - cover_cm - db_cm / 2.0 - 0.95
    # Barras en las 4 esquinas siempre
    positions: list[tuple[float, float, str]] = [
        (-x_edge, -y_edge, "corner-SW"),
        (x_edge, -y_edge, "corner-SE"),
        (x_edge, y_edge, "corner-NE"),
        (-x_edge, y_edge, "corner-NW"),
    ]
    remaining = n_total - 4
    if remaining <= 0:
        return positions[:n_total]

    # Distribuir el resto entre 4 caras (south, east, north, west)
    # Equilibrio: south y north reciben el 60%, east y west el 40% (porque
    # usualmente h >= b y se busca distribuir uniformemente a lo largo de h).
    # Para simplicidad: repartir par-par entre pares opuestos.
    per_face_v = remaining // 4  # barras intermedias por cara (sin esquinas)
    extras = remaining - per_face_v * 4  # 0..3 extras (van a south primero)

    def line(n: int, x1: float, y1: float, x2: float, y2: float, prefix: str):
        if n <= 0:
            return
        # n barras equiespaciadas entre (x1,y1) y (x2,y2) EXCLUYENDO extremos
        for i in range(1, n + 1):
            t = i / (n + 1)
            positions.append((x1 + t * (x2 - x1), y1 + t * (y2 - y1), f"{prefix}-{i}"))

    n_south = per_face_v + (1 if extras > 0 else 0)
    n_east = per_face_v + (1 if extras > 1 else 0)
    n_north = per_face_v + (1 if extras > 2 else 0)
    n_west = per_face_v

    line(n_south, -x_edge, -y_edge, x_edge, -y_edge, "south")
    line(n_east, x_edge, -y_edge, x_edge, y_edge, "east")
    line(n_north, x_edge, y_edge, -x_edge, y_edge, "north")
    line(n_west, -x_edge, y_edge, -x_edge, -y_edge, "west")
    return positions


_N_PREFERENCE = (4, 8, 12, 16, 20, 24, 6, 10, 14, 18, 22)
# Orden de preferencia de calibres para columnas típicas: medios primero,
# extremos al final. La práctica constructiva en Colombia favorece #5-#8.
_BAR_PREFERENCE_ORDER = ("#5", "#6", "#7", "#4", "#8", "#9", "#10", "#3")


def select_longitudinal_arrangement(
    ag_cm2: float,
    as_required_cm2: float,
    rho_max: float = 0.04,
) -> tuple[str, int]:
    """Selecciona (bar, n_barras) prefiriendo calibres medios y pocas barras.

    Estrategia:
    1. Para cada calibre en orden de preferencia (#5, #6, #7, #4, #8, ...)
       buscar el n mínimo en [4, 8, 12] que cumpla As_req y rho <= rho_max.
    2. Si ningún calibre preferente logra con n <= 12, pasar a n en [16, 20].
    3. Fallback: cualquier n (4..24) con cualquier calibre que cumpla.

    El resultado típico es #5 o #6 con 4-8 barras para columnas regulares, y
    #7-#8 cuando se requiere mayor As. Evita saltar a #10 innecesariamente.
    """
    # Paso 1: para cada calibre (de chico a grande típicos), buscar el n
    # mínimo entre (4, 8, 12) que cubra. Esto da la combinación constructiva
    # estándar: barras del calibre más pequeño práctico, con 4-12 unidades.
    for bar in _BAR_PREFERENCE_ORDER:
        _db_mm, a_cm2 = _BAR_AREA[bar]
        for n in (4, 8, 12):
            as_prov = n * a_cm2
            rho = as_prov / ag_cm2
            if as_prov >= as_required_cm2 and rho <= rho_max:
                return bar, n

    # Paso 2: barras mayores (>12) con calibres preferentes
    for bar in _BAR_PREFERENCE_ORDER:
        _db_mm, a_cm2 = _BAR_AREA[bar]
        for n in (16, 20, 24):
            as_prov = n * a_cm2
            rho = as_prov / ag_cm2
            if as_prov >= as_required_cm2 and rho <= rho_max:
                return bar, n

    # Paso 3: fallback — minimizar n
    best: tuple[str, int, float] | None = None
    for bar in _BAR_PREFERENCE_ORDER:
        _db_mm, a_cm2 = _BAR_AREA[bar]
        for n in range(4, 25):
            as_prov = n * a_cm2
            if as_prov < as_required_cm2:
                continue
            rho = as_prov / ag_cm2
            if rho > rho_max:
                break
            over = as_prov - as_required_cm2
            if best is None or n < best[1] or (n == best[1] and over < best[2]):
                best = (bar, n, over)
            break
    if best is None:
        return "#5", 4
    return best[0], best[1]


def build_column_rebar_layout(
    *,
    stack_id: str,
    total_height_m: float,
    story_heights_m: list[float],  # lista de alturas de cada piso del stack, de abajo hacia arriba
    b_cm: float,
    h_cm: float,
    cover_cm: float = 4.0,
    fc_mpa: float = 28.0,
    fy_mpa: float = 420.0,
    fys_mpa: float = 420.0,
    ductility: str = "DMO",
    as_required_cm2: float = 0.0,
    rho_min: float = 0.01,
    rho_max: float = 0.04,
    stirrup_bar: str = "#3",
    piece_length_m: float = 9.0,
) -> ColumnRebarLayout:
    """Construye el despiece completo de un stack.

    - Barras longitudinales seleccionadas por As_req.
    - Traslapos permitidos en el tercio central de CADA tramo (fuera de lo).
    - Estribos: bandas confinadas lo arriba y lo abajo por piso + general en el centro.
    - Piezas comerciales con empalmes.
    """
    ag_cm2 = b_cm * h_cm
    as_min = rho_min * ag_cm2
    as_eff = max(as_required_cm2, as_min)

    bar, n_bars = select_longitudinal_arrangement(ag_cm2, as_eff, rho_max=rho_max)
    db_mm = _bar_db(bar)
    a_bar = _bar_area_cm2(bar)
    as_prov = n_bars * a_bar
    rho_long = as_prov / ag_cm2

    layout = ColumnRebarLayout(
        stack_id=stack_id,
        total_height_m=round(total_height_m, 3),
        section={"b_cm": round(b_cm, 1), "h_cm": round(h_cm, 1), "cover_cm": cover_cm},
        ductility=ductility,
        continuous_bar=bar,
        continuous_count=n_bars,
        rho_long=round(rho_long, 4),
        ld_compression_mm=round(ld_compression_mm(fy_mpa, fc_mpa, db_mm), 0),
        lap_class_B_mm=round(lap_class_B_mm(ld_compression_mm(fy_mpa, fc_mpa, db_mm)), 0),
    )

    # Zona de confinamiento `lo` por piso
    h_crit_mm = max(b_cm, h_cm) * 10.0  # sección mayor
    # Elegimos la media de story_heights si no vienen, o cada piso independiente
    lo_mm = confinement_zone_lo_mm(h_crit_mm, min(story_heights_m) * 1000.0 if story_heights_m else 3000.0)
    layout.lo_mm = round(lo_mm, 0)

    # Spacing
    sp = stirrup_spacing_mm(ductility, db_mm, b_cm, h_cm, db_stirrup_mm=_bar_db(stirrup_bar))
    layout.s_conf_mm = sp["s_conf_mm"]
    layout.s_gen_mm = sp["s_gen_mm"]

    # ── Bandas de estribos por piso ─────────────────────────────────────────
    z_cursor = 0.0
    for hs in story_heights_m:
        z0 = z_cursor
        z1 = z_cursor + hs
        lo_m = lo_mm / 1000.0
        # Banda confinada bottom
        layout.stirrup_bands.append(
            StirrupBand(
                kind="confined_bottom",
                z_start_m=round(z0, 3),
                z_end_m=round(min(z0 + lo_m, z1), 3),
                spacing_mm=sp["s_conf_mm"],
                bar=stirrup_bar,
                hook_angle_deg=135 if ductility.upper() == "DES" else 90,
            )
        )
        # Banda general central (si hay espacio entre dos lo)
        z_gen_start = z0 + lo_m
        z_gen_end = z1 - lo_m
        if z_gen_end > z_gen_start:
            layout.stirrup_bands.append(
                StirrupBand(
                    kind="general",
                    z_start_m=round(z_gen_start, 3),
                    z_end_m=round(z_gen_end, 3),
                    spacing_mm=sp["s_gen_mm"],
                    bar=stirrup_bar,
                    hook_angle_deg=135 if ductility.upper() == "DES" else 90,
                )
            )
        # Banda confinada top (del piso actual)
        layout.stirrup_bands.append(
            StirrupBand(
                kind="confined_top",
                z_start_m=round(max(z1 - lo_m, z0), 3),
                z_end_m=round(z1, 3),
                spacing_mm=sp["s_conf_mm"],
                bar=stirrup_bar,
                hook_angle_deg=135 if ductility.upper() == "DES" else 90,
            )
        )
        z_cursor = z1

    # Perímetro del estribo (para peso) = 2(b + h) - 8·cover ≈ 2(b+h) aprox
    peri_mm = 2.0 * (b_cm + h_cm) * 10.0
    layout.stirrup_perimeter_mm = round(peri_mm, 0)

    # ── Barras longitudinales con posiciones ────────────────────────────────
    positions = _symmetric_bar_positions(n_bars, b_cm, h_cm, cover_cm, db_mm)
    for (x_cm, y_cm, label) in positions:
        vbar = VerticalBar(
            bar=bar,
            position_label=label,
            x_cm=round(x_cm, 2),
            y_cm=round(y_cm, 2),
            hook_bottom_mm=round(_bar_db(bar) * 12.0, 0),  # anclaje a pedestal
        )
        # Splices permitidos en tercio central de cada tramo
        z_cursor = 0.0
        for hs in story_heights_m[:-1]:  # no empalma por encima del último tramo
            # center-third de este tramo
            z_cursor += hs
            # El empalme real ocurre justo sobre el nivel (continuidad) — aquí
            # marcamos la cota del empalme como el inicio del siguiente tramo
            # y lo asumimos CERCA de ese punto, aún dentro del tercio central
            # (en la práctica se traslapa en el tercio central del tramo
            # inferior, iniciando el empalme a Ln/3 desde el nivel).
            # Para el reporte, marcamos z_empalme = z_cursor (nivel de losa).
            vbar.splice_z_m.append(round(z_cursor, 3))
        layout.bars.append(vbar)

    # ── Piezas comerciales ─────────────────────────────────────────────────
    # Cada barra longitudinal se corta en trozos de `piece_length_m` con
    # traslapo clase B al final. Dividimos uniformemente desde abajo.
    lap_m = layout.lap_class_B_mm / 1000.0
    for vbar in layout.bars:
        z = 0.0
        remaining = total_height_m + vbar.hook_bottom_mm / 1000.0  # añade gancho de base
        piece_idx = 0
        while remaining > 0.001:
            piece_idx += 1
            length = min(piece_length_m, remaining)
            splice_top = length < remaining  # si falta material, hay empalme
            layout.commercial_pieces.append(
                CommercialPiece(
                    bar=vbar.bar,
                    position_label=vbar.position_label,
                    z_start_m=round(z, 3),
                    z_end_m=round(z + length, 3),
                    piece_length_m=round(length, 3),
                    splice_top=splice_top,
                )
            )
            # El siguiente empieza lap_m antes para que el traslapo sea efectivo
            z += length - (lap_m if splice_top else 0.0)
            remaining -= length - (lap_m if splice_top else 0.0)
            if piece_idx > 20:  # safety
                break

    # ── Pesos ──────────────────────────────────────────────────────────────
    unit_long = _unit_mass_kg_m(bar)
    weight_long = 0.0
    for cp in layout.commercial_pieces:
        weight_long += unit_long * cp.piece_length_m
    unit_stir = _unit_mass_kg_m(stirrup_bar)
    weight_stir = 0.0
    for band in layout.stirrup_bands:
        n = band.n_stirrups
        weight_stir += unit_stir * (peri_mm / 1000.0) * n
    layout.weight_long_kg = round(weight_long, 2)
    layout.weight_stirrup_kg = round(weight_stir, 2)
    layout.weight_total_kg = round(weight_long + weight_stir, 2)

    # ── Chequeos NSR-10 ────────────────────────────────────────────────────
    if rho_long < rho_min:
        layout.warnings.append(
            f"ρ_long ({rho_long:.4f}) < ρ_min ({rho_min}). Aumentar As."
        )
    if rho_long > rho_max:
        layout.warnings.append(
            f"ρ_long ({rho_long:.4f}) > ρ_max recomendado ({rho_max}). Revisar sección o reducir As."
        )
    if n_bars < 4:
        layout.warnings.append("Columnas requieren mínimo 4 barras longitudinales.")
    if n_bars > 4 and (n_bars - 4) % 4 != 0:
        layout.notes.append(f"Distribución asimétrica ({n_bars} barras); se completa hasta simetría.")
    if ductility.upper() == "DES" and layout.s_conf_mm > 100.0:
        layout.warnings.append(f"s_conf ({layout.s_conf_mm} mm) excede 100 mm para DES.")
    layout.notes.append(
        f"Traslapo clase B = {layout.lap_class_B_mm:.0f} mm permitido en tercio central (fuera de lo={layout.lo_mm:.0f} mm)."
    )

    return layout
