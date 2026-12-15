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
    draw_beam_detail,
    draw_column_schedule,
    draw_title_block,
    setup_cc_document,
    write_dxf,
)
from .dxf_pro.beam import BeamSpan
from .dxf_pro.title_block import TitleBlockData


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

    if element_type == "beam":
        beam = _map_beam(
            design_label=design_label,
            result=result or {},
            reinforcement=provided_reinforcement or {},
            manual_input=manual_input,
            dissipation=dissipation,
        )
        draw_beam_detail(msp, beam, origin=(0.0, 0.0))
    elif element_type == "column":
        col = _map_column(
            design_label=design_label,
            result=result or {},
            reinforcement=provided_reinforcement or {},
            manual_input=manual_input,
            dissipation=dissipation,
        )
        draw_column_schedule(msp, [col], origin=(0.0, 5.0))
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
