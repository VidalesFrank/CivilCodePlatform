"""Adapter de `ElementDesign.result` → dxf_pro.draw_*.

Puente entre el `DesignResult` serializado del motor Python y los dataclasses
del motor DXF profesional (`dxf_pro.beam.BeamDetailData`, etc.). Hoy soporta
`beam` y `column`; cuando falte información para un tipo, cae en el baseline
de `dxf_export.generate_element_design_dxf`.

Separado del generador para no acoplar `dxf_pro` con la capa de persistencia.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from .dxf_pro import (
    BeamDetailData,
    ColumnTramo,
    ColumnTypeData,
    FootingDetailData,
    JoistDetailData,
    PileStirrupZone,
    PileTypeData,
    StairDetailData,
    StairFlight,
    draw_beam_detail,
    draw_column_schedule,
    draw_footing_detail,
    draw_joist_detail,
    draw_pile_schedule,
    draw_stair_detail,
    draw_title_block,
    setup_cc_document,
    write_dxf,
)
from .dxf_pro.beam import BeamSpan
from .dxf_pro.title_block import TitleBlockData


SUPPORTED_PROFESSIONAL_TYPES: tuple[str, ...] = (
    "beam", "column", "footing", "joist", "stair", "pier",
    "basement_wall", "grade_beam",
)


def build_professional_dxf(
    *,
    element_type: str,
    design_label: str,
    dissipation: str,
    result: dict[str, Any] | None,
    provided_reinforcement: dict[str, Any] | None,
    manual_input: dict[str, Any] | None,
    project_code: str,
    project_name: str,
    project_client: str = "",
) -> bytes:
    """Construye un DXF profesional CC_* para `beam` o `column`.

    Si el tipo no está soportado o faltan datos críticos, lanza `NotImplementedError`
    para que el router decida el fallback.
    """
    doc, msp = setup_cc_document()

    title = TitleBlockData(
        proyecto=f"{project_code} — {project_name}".strip(" —"),
        objeto=f"Despiece de {element_type}",
        empresa=project_client or "CivilCode Studio",
        propietario=project_client or "—",
        contiene=[f"- {element_type.capitalize()} {design_label}"],
        diseno="CivilCode Studio",
        reviso="—",
        fecha=datetime.utcnow().strftime("%Y-%m-%d"),
        escala="Indicada",
        plano_numero=1,
        plano_total=1,
        tarjeta_profesional="",
    )
    # Membrete a la derecha, lejos del área de dibujo.
    draw_title_block(msp, title, origin=(22.0, 12.0))

    kwargs = dict(
        design_label=design_label,
        result=result or {},
        reinforcement=provided_reinforcement or {},
        manual_input=manual_input,
        dissipation=dissipation,
    )
    if element_type == "beam":
        draw_beam_detail(msp, _map_beam(**kwargs), origin=(0.0, 0.0))
    elif element_type == "column":
        draw_column_schedule(msp, [_map_column(**kwargs)], origin=(0.0, 5.0))
    elif element_type == "footing":
        draw_footing_detail(msp, _map_footing(**kwargs), origin=(0.0, 0.0))
    elif element_type == "joist":
        draw_joist_detail(msp, _map_joist(**kwargs), origin=(0.0, 0.0))
    elif element_type == "stair":
        draw_stair_detail(msp, _map_stair(**kwargs), origin=(0.0, 0.0))
    elif element_type == "pier":
        draw_pile_schedule(msp, [_map_pile(**kwargs)], origin=(0.0, 0.0))
    elif element_type in ("basement_wall", "grade_beam"):
        # Comparten el patrón de viga continua; usamos draw_beam_detail.
        draw_beam_detail(msp, _map_beam(**kwargs), origin=(0.0, 0.0))
    else:
        raise NotImplementedError(
            f"Despiece profesional CC_* aún no disponible para tipo {element_type!r}"
        )

    return write_dxf(doc)


# ─────────────────────────── Mappers específicos

def _map_beam(
    *,
    design_label: str,
    result: dict[str, Any],
    reinforcement: dict[str, Any],
    manual_input: dict[str, Any] | None,
    dissipation: str,
) -> BeamDetailData:
    """Convierte el result + refuerzo + input del motor a BeamDetailData.

    Para vigas del motor genérico, el result esperado tiene:
      - reinforcement con `top`, `bottom`, `stirrups` (si es diseño).
      - manual_input con `geometry.b_mm`, `geometry.h_mm`, `materials.fc_MPa`,
        `materials.fy_MPa`, `spans=[{length_m, axis_label_left, axis_label_right}, ...]`.
    Primera versión: si falta algo, usa defaults razonables para no romper.
    """
    geom = _dig(manual_input or {}, "geometry", default={})
    mats = _dig(manual_input or {}, "materials", default={})
    b_mm = _num(geom.get("b_mm"), default=300.0)
    h_mm = _num(geom.get("h_mm"), default=500.0)

    # Spans: si no hay información explícita, construye un único vano con la
    # longitud total del grupo.
    spans_data = _dig(manual_input or {}, "spans", default=None)
    if not spans_data:
        total_length = _num(_dig(manual_input or {}, "length_m"), default=5.0)
        spans_data = [
            {
                "length_m": total_length,
                "axis_label_left": "A",
                "axis_label_right": "B",
            }
        ]

    # Refuerzo global simplificado (los módulos de viga del motor guardan por tramo,
    # esta versión queda como placeholder hasta F9c polish por tipo).
    top_desc = _reinforcement_description(reinforcement, "top")
    bottom_desc = _reinforcement_description(reinforcement, "bottom")
    stirrup_desc = _stirrups_description(reinforcement)

    spans: list[BeamSpan] = []
    for s in spans_data:
        length = _num(s.get("length_m"), default=4.0)
        spans.append(BeamSpan(
            length_m=length,
            axis_label_left=str(s.get("axis_label_left") or "?"),
            axis_label_right=str(s.get("axis_label_right") or "?"),
            top_bars=top_desc,
            bottom_bars=bottom_desc,
            stirrups_lo_left=(max(1, int(length // 0.5)), stirrup_desc),
            stirrups_central=(max(1, int(length // 0.75)), stirrup_desc),
            stirrups_lo_right=(max(1, int(length // 0.5)), stirrup_desc),
        ))

    return BeamDetailData(
        name=design_label or "VIGA",
        story=str(_dig(manual_input or {}, "story", default="—")),
        section_width_m=b_mm / 1000.0,
        section_height_m=h_mm / 1000.0,
        fc_MPa=_num(mats.get("fc_MPa"), default=21.0),
        fy_MPa=_num(mats.get("fy_MPa"), default=420.0),
        cover_mm=_num(mats.get("cover_mm"), default=40.0),
        spans=spans,
    )


def _map_column(
    *,
    design_label: str,
    result: dict[str, Any],
    reinforcement: dict[str, Any],
    manual_input: dict[str, Any] | None,
    dissipation: str,
) -> ColumnTypeData:
    """Convierte el result + refuerzo + input de una columna a ColumnTypeData.

    Esta primera versión crea 1 tramo con los datos del motor. Cuando el worker
    produzca varios tramos por columna (stacks), se expande aquí a varios tramos.
    """
    geom = _dig(manual_input or {}, "geometry", default={})
    mats = _dig(manual_input or {}, "materials", default={})
    long_r = _dig(reinforcement or {}, "longitudinal", default={})
    trans = _dig(reinforcement or {}, "transverse", default={})

    tramo_desc = _column_longitudinal_desc(long_r)
    estribo_desc = _column_transverse_desc(trans)

    tramo = ColumnTramo(
        nombre=str(_dig(manual_input or {}, "tramo", default="Tramo único")),
        longitudinal=tramo_desc,
        estribo_base=estribo_desc,
        gancho_supl="—",
        so_mm=int(_num(trans.get("s_lo_mm"), default=100.0)),
        s_central_mm=int(_num(trans.get("s_mid_mm"), default=150.0)),
        lo_mm=int(_num(trans.get("lo_mm"), default=500.0)),
        phi_Mn_kNm=_num((result or {}).get("governing", {}).get("capacity")),
        cd_pm=_num((result or {}).get("governing", {}).get("value")),
    )

    # Geometría: usa t2_mm/t3_mm si están; si no, 40×50 por defecto (C-1 del CDI).
    b_mm = _num(geom.get("t2_mm"), default=400.0)
    h_mm = _num(geom.get("t3_mm"), default=500.0)

    return ColumnTypeData(
        nombre=design_label or "COLUMNA",
        seccion_b_m=b_mm / 1000.0,
        seccion_h_m=h_mm / 1000.0,
        fc_MPa=_num(mats.get("fc_MPa"), default=28.0),
        fy_MPa=_num(mats.get("fy_MPa"), default=420.0),
        cover_mm=_num(mats.get("cover_mm"), default=40.0),
        descripcion=f"Disipación {dissipation}",
        tramos=[tramo],
    )


# ─────────────────────────── Helpers

def _dig(obj: Any, *path: str, default: Any = None) -> Any:
    cur = obj
    for p in path:
        if not isinstance(cur, dict):
            return default
        cur = cur.get(p)
        if cur is None:
            return default
    return cur


def _num(v: Any, *, default: float | None = None) -> float:
    if v is None:
        return default if default is not None else 0.0
    try:
        return float(v)
    except (TypeError, ValueError):
        return default if default is not None else 0.0


def _reinforcement_description(reinforcement: dict[str, Any], face: str) -> str:
    """Resumen de refuerzo para la cara `top` / `bottom` de una viga."""
    data = reinforcement.get(face) if isinstance(reinforcement, dict) else None
    if isinstance(data, dict):
        bar = data.get("bar") or "?"
        n = data.get("n")
        if n:
            return f"{n}{bar}"
        return str(bar)
    if isinstance(data, list) and data:
        parts = []
        for item in data:
            if isinstance(item, dict):
                bar = item.get("bar") or "?"
                n = item.get("n") or 0
                parts.append(f"{n}{bar}")
        return " + ".join(parts) if parts else "—"
    return "—"


def _stirrups_description(reinforcement: dict[str, Any]) -> str:
    stirrups = reinforcement.get("stirrups") if isinstance(reinforcement, dict) else None
    if isinstance(stirrups, dict):
        bar = stirrups.get("bar") or "#3"
        s = stirrups.get("s_mm") or stirrups.get("s_mid_mm")
        if s:
            return f"E{bar}@{int(s) / 100:.2f} m"
        return f"E{bar}"
    return "E#3@0.15"


def _column_longitudinal_desc(longitudinal: dict[str, Any]) -> str:
    """'4#8 + 8#6 (3×4)' estilo PlataformaDespieceVigas."""
    if not isinstance(longitudinal, dict):
        return "—"
    bar = longitudinal.get("bar") or "?"
    corner = longitudinal.get("corner_bar")
    n_x = longitudinal.get("n_x") or 0
    n_y = longitudinal.get("n_y") or 0
    n_circ = longitudinal.get("n_circ") or 0
    if n_circ:
        return f"{n_circ}{bar}"
    if n_x and n_y:
        total = 2 * int(n_x) + 2 * int(n_y) - 4
        if corner and corner != bar:
            return f"4{corner} + {total - 4}{bar} ({n_x}×{n_y})"
        return f"{total}{bar} ({n_x}×{n_y})"
    return str(bar)


def _column_transverse_desc(transverse: dict[str, Any]) -> str:
    if not isinstance(transverse, dict):
        return "—"
    bar = transverse.get("bar") or "?"
    s_lo = transverse.get("s_lo_mm")
    if s_lo:
        return f"E{bar}@{int(s_lo) / 1000:.2f} m"
    return f"E{bar}"


# ─────────────────────────── Mappers nuevos (footing / joist / stair / pile)

def _map_footing(
    *,
    design_label: str,
    result: dict[str, Any],
    reinforcement: dict[str, Any],
    manual_input: dict[str, Any] | None,
    dissipation: str,
) -> FootingDetailData:
    geom = _dig(manual_input or {}, "geometry", default={})
    mats = _dig(manual_input or {}, "materials", default={})
    # Refuerzo típico del motor: {"top_x": {...}, "top_y": {...}, "bottom_x": {...}, "bottom_y": {...}}
    bot_x = _reinforcement_description(reinforcement, "bottom_x")
    bot_y = _reinforcement_description(reinforcement, "bottom_y")
    if bot_x == "—":
        bot_x = _reinforcement_description(reinforcement, "rebar_x")
    if bot_y == "—":
        bot_y = _reinforcement_description(reinforcement, "rebar_y")

    return FootingDetailData(
        name=design_label or "Z-1",
        L_m=_num(geom.get("L_mm"), default=2000.0) / 1000.0,
        B_m=_num(geom.get("B_mm"), default=2000.0) / 1000.0,
        h_m=_num(geom.get("h_mm"), default=500.0) / 1000.0,
        Df_m=_num(geom.get("Df_m"), default=1.50),
        column_b_m=_num(geom.get("column_b_mm"), default=400.0) / 1000.0,
        column_h_m=_num(geom.get("column_h_mm"), default=500.0) / 1000.0,
        rebar_x=bot_x,
        rebar_y=bot_y,
        column_anchor=_dig(reinforcement, "column_anchor", default="Anclado con gancho 90°"),
        fc_MPa=_num(mats.get("fc_MPa"), default=21.0),
        fy_MPa=_num(mats.get("fy_MPa"), default=420.0),
        cover_mm=_num(mats.get("cover_mm"), default=75.0),
        descripcion=f"Disipación {dissipation}",
    )


def _map_joist(
    *,
    design_label: str,
    result: dict[str, Any],
    reinforcement: dict[str, Any],
    manual_input: dict[str, Any] | None,
    dissipation: str,
) -> JoistDetailData:
    geom = _dig(manual_input or {}, "geometry", default={})
    mats = _dig(manual_input or {}, "materials", default={})
    b_mm = _num(geom.get("b_mm"), default=100.0)
    h_mm = _num(geom.get("h_mm"), default=400.0)
    # N-T si es rectangular delgado (b ≤ 0.12), N-B si más ancho
    section_type = "N-T" if b_mm <= 120 else "N-B"
    stirrups_desc = _stirrups_description(reinforcement)
    length_m = _num(_dig(manual_input or {}, "length_m"), default=4.0)

    return JoistDetailData(
        name=design_label or "N-1",
        story=str(_dig(manual_input or {}, "story", default="—")),
        section_type=section_type,
        width_m=b_mm / 1000.0,
        height_m=h_mm / 1000.0,
        fc_MPa=_num(mats.get("fc_MPa"), default=21.0),
        fy_MPa=_num(mats.get("fy_MPa"), default=420.0),
        cover_mm=_num(mats.get("cover_mm"), default=25.0),
        top_bars=_reinforcement_description(reinforcement, "top"),
        bottom_bars=_reinforcement_description(reinforcement, "bottom"),
        length_m=length_m,
        stirrup_qty=max(1, int(length_m / 0.25)),
        stirrup_spec=stirrups_desc,
    )


def _map_stair(
    *,
    design_label: str,
    result: dict[str, Any],
    reinforcement: dict[str, Any],
    manual_input: dict[str, Any] | None,
    dissipation: str,
) -> StairDetailData:
    geom = _dig(manual_input or {}, "geometry", default={})
    mats = _dig(manual_input or {}, "materials", default={})
    flights_input = _dig(manual_input or {}, "flights", default=None)
    thickness_m = _num(geom.get("thickness_mm"), default=150.0) / 1000.0

    if not flights_input:
        flights_input = [
            {"nombre": "Tramo 1", "length_m": 3.0, "rise_m": 1.55},
            {"nombre": "Tramo 2", "length_m": 3.0, "rise_m": 1.55},
        ]

    top_bars = _reinforcement_description(reinforcement, "top")
    bot_bars = _reinforcement_description(reinforcement, "bottom")
    peldanos = _dig(reinforcement, "peldanos", default="")
    if isinstance(peldanos, dict):
        peldanos = f"{peldanos.get('n', 0)}{peldanos.get('bar', '#3')}"

    return StairDetailData(
        name=design_label or "E-1",
        descanso_length_m=_num(geom.get("descanso_length_mm"), default=1200.0) / 1000.0,
        fc_MPa=_num(mats.get("fc_MPa"), default=21.0),
        fy_MPa=_num(mats.get("fy_MPa"), default=420.0),
        cover_mm=_num(mats.get("cover_mm"), default=25.0),
        flights=[
            StairFlight(
                nombre=str(f.get("nombre") or f"Tramo {i + 1}"),
                length_m=_num(f.get("length_m"), default=3.0),
                rise_m=_num(f.get("rise_m"), default=1.5),
                thickness_m=thickness_m,
                top_bars=f"Sup: {top_bars}" if top_bars != "—" else "",
                bottom_bars=f"Inf: {bot_bars}" if bot_bars != "—" else "",
                peldanos_bars=str(peldanos) if peldanos else "",
            )
            for i, f in enumerate(flights_input)
        ],
    )


def _map_pile(
    *,
    design_label: str,
    result: dict[str, Any],
    reinforcement: dict[str, Any],
    manual_input: dict[str, Any] | None,
    dissipation: str,
) -> PileTypeData:
    geom = _dig(manual_input or {}, "geometry", default={})
    mats = _dig(manual_input or {}, "materials", default={})
    long_r = _dig(reinforcement or {}, "longitudinal", default={})
    trans = _dig(reinforcement or {}, "transverse", default={})

    # Barras longitudinales como texto "N#bar"
    bar_desc = _column_longitudinal_desc(long_r)
    est_desc = _column_transverse_desc(trans)

    df_m = _num(geom.get("df_mm"), default=1000.0) / 1000.0
    dc_m = _num(geom.get("dc_mm"), default=700.0) / 1000.0
    H_min = _num(geom.get("Hmin_m"), default=8.0)
    L_min = _num(geom.get("Lmin_m"), default=8.0)

    # Zonas típicas: lo sup / central / lo inf
    lo_m = max(H_min / 8, 1.0)
    central_m = max(H_min - 2 * lo_m, 1.0)
    return PileTypeData(
        nombre=design_label or "P-1",
        df_m=df_m,
        dc_m=dc_m,
        H_min_m=H_min,
        L_min_m=L_min,
        as1=bar_desc if bar_desc != "—" else "12#7",
        as3="—",
        fc_MPa=_num(mats.get("fc_MPa"), default=28.0),
        fy_MPa=_num(mats.get("fy_MPa"), default=420.0),
        cover_mm=_num(mats.get("cover_mm"), default=75.0),
        zonas=[
            PileStirrupZone("Zona 1 (sup)", lo_m, est_desc),
            PileStirrupZone("Central", central_m, est_desc),
            PileStirrupZone("Zona 3 (inf)", lo_m, est_desc),
        ],
        descripcion=f"Disipación {dissipation}",
    )
