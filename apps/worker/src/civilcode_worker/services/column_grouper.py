"""Wrapper del agrupador puro (engine.building.column_stacking) con lookup DB.

Carga elementos kind='column' + nodos + nivel + sección desde la DB y delega
al agrupador puro para formar ColumnStacks verticales.
"""
from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from civilcode_api.models.element import Element
from civilcode_api.models.section import Section
from civilcode_api.models.structure import Level, Node

from engine.building.column_stacking import (
    ColumnFrameIn,
    ColumnStack,
    ElementInStack,
    group_columns,
)

__all__ = ["ColumnStack", "ElementInStack", "stack_columns"]


def stack_columns(
    db: Session,
    revision_id: UUID,
    xy_tol_m: float = 0.30,
) -> list[ColumnStack]:
    """Carga todas las columnas de una revisión y devuelve stacks verticales."""
    elements = (
        db.query(Element)
        .filter(Element.building_revision_id == revision_id, Element.kind == "column")
        .all()
    )
    if not elements:
        return []

    # Carga nodos relacionados
    node_ids: set[UUID] = set()
    for e in elements:
        if e.node_i_id:
            node_ids.add(e.node_i_id)
        if e.node_j_id:
            node_ids.add(e.node_j_id)
    nodes = db.query(Node).filter(Node.id.in_(node_ids)).all() if node_ids else []
    node_by_id: dict[UUID, Node] = {n.id: n for n in nodes}

    # Carga section names
    section_ids = {e.section_id for e in elements if e.section_id}
    sections: dict[UUID, Section] = {}
    if section_ids:
        rows = db.query(Section).filter(Section.id.in_(section_ids)).all()
        sections = {s.id: s for s in rows}

    # Carga niveles
    level_ids = {e.level_id for e in elements if e.level_id}
    levels: dict[UUID, Level] = {}
    if level_ids:
        rows = db.query(Level).filter(Level.id.in_(level_ids)).all()
        levels = {lv.id: lv for lv in rows}

    frames: list[ColumnFrameIn] = []
    for e in elements:
        if not e.node_i_id or not e.node_j_id:
            continue
        ni = node_by_id.get(e.node_i_id)
        nj = node_by_id.get(e.node_j_id)
        if ni is None or nj is None:
            continue
        sec = sections.get(e.section_id) if e.section_id else None
        lv = levels.get(e.level_id) if e.level_id else None
        frames.append(
            ColumnFrameIn(
                id=e.id,
                tag=str(e.tag),
                level_id=e.level_id,
                level_name=lv.name if lv else None,
                section_name=sec.name if sec else None,
                ni_id=e.node_i_id,
                nj_id=e.node_j_id,
                ni=(float(ni.x), float(ni.y), float(ni.z)),
                nj=(float(nj.x), float(nj.y), float(nj.z)),
            )
        )

    return group_columns(frames, xy_tol_m=xy_tol_m)


def get_section_dims(db: Session, section_id: UUID | None) -> tuple[float, float] | None:
    """Devuelve (b_m, h_m) de una sección, o None si no se puede determinar."""
    if not section_id:
        return None
    sec = db.get(Section, section_id)
    if not sec or not sec.params:
        return None
    b = sec.params.get("b_m") or sec.params.get("B") or sec.params.get("base") or 0.0
    h = sec.params.get("h_m") or sec.params.get("D") or sec.params.get("depth") or 0.0
    try:
        bf, hf = float(b), float(h)
    except (TypeError, ValueError):
        return None
    if bf <= 0 or hf <= 0:
        return None
    return bf, hf
