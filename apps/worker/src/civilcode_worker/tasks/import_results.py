"""Task Celery — paquetes de tablas de resultados ETABS (un `.xlsx` con una o varias tablas).

    POST /buildings/revisions/{rev}/results  → ResultPackage(queued) → run_results_import(package_id)

Detecta las tablas por nombre de hoja / título (`results_tables.detect_tables`) y persiste:
    Element Forces - Beams / Columns → element_forces (reemplaza solo los elementos que trae)
    Pier Forces                      → pier_forces (reemplaza todas las de la revisión)
    Joint Reactions                  → joint_reactions (ídem; enlaza node_id por piso + etiqueta)
    Story Drifts, Diaphragm Center of Mass Displacements → solo se detectan y cuentan
El resumen por tabla queda en `ResultPackage.tables` (alimenta el semáforo de preparación).
"""

from __future__ import annotations

import tempfile
import traceback
from pathlib import Path
from typing import Any
from uuid import UUID

from celery import Task
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from civilcode_api.config import get_settings
from civilcode_api.models.building import BuildingRevision
from civilcode_api.models.results import JointReaction, PierForce, ResultPackage
from civilcode_api.models.structure import Level, Node

from ..celery_app import app
from ..results_tables import detect_tables, parse_joint_reactions, parse_pier_forces, read_sheet
from .import_etabs import (
    _parse_forces_sheet,
    _s3_client,
    _sync_session_factory,
    known_element_tags,
    persist_element_force_rows,
)

TASK_NAME = "civilcode_worker.tasks.import.run_results_import"


def _insert(db: Session, table: Any, rows: list[dict[str, Any]]) -> None:
    for i in range(0, len(rows), 2000):
        db.execute(table.__table__.insert(), rows[i:i + 2000])


def import_package(db: Session, package: ResultPackage, xlsx_path: str) -> dict[str, Any]:
    """Detecta y persiste las tablas del archivo. No hace commit. Devuelve `package.tables`."""
    import pandas as pd

    rev_id = package.building_revision_id
    found = detect_tables(xlsx_path)
    if not found:
        raise ValueError(
            "El archivo no trae tablas de resultados reconocidas (Element Forces - Beams/Columns, Pier Forces, "
            "Joint Reactions, Story Drifts, Diaphragm Center of Mass Displacements)."
        )
    tables: dict[str, Any] = {}

    # Element Forces (parser existente, compatible con el upload legacy)
    ef = [(t, found[t]) for t in ("Element Forces - Beams", "Element Forces - Columns") if t in found]
    if ef:
        tags = known_element_tags(db, rev_id)
        with pd.ExcelFile(xlsx_path) as xl:
            for name, sheet in ef:
                required = ("output_case", "station", "m3", "v2") if name.endswith("Beams") else ("output_case", "station", "p")
                try:
                    rows, id_col = _parse_forces_sheet(xl, sheet, tags, required=required)
                    st = persist_element_force_rows(db, rev_id, rows, replace_tags_only=True)
                    tables[name] = {"sheet": sheet, "rows": st["n_inserted"], "status": "loaded",
                                    "elements": len(st["tags"]), "cases": len(st["cases"]),
                                    "detail": f"col ID {id_col}; {st['n_unlinked']} filas sin elemento"
                                              + (f"; {st['n_skipped_modal']} modales ignoradas" if st["n_skipped_modal"] else "")}
                except ValueError as exc:
                    tables[name] = {"sheet": sheet, "rows": 0, "status": "invalid", "detail": str(exc)}

    if "Pier Forces" in found:
        sheet = found["Pier Forces"]
        try:
            rows = parse_pier_forces(read_sheet(xlsx_path, sheet))
            db.execute(delete(PierForce).where(PierForce.building_revision_id == rev_id))
            _insert(db, PierForce, [{**r, "building_revision_id": rev_id, "package_id": package.id} for r in rows])
            tables["Pier Forces"] = {"sheet": sheet, "rows": len(rows), "status": "loaded",
                                     "piers": len({r["pier"] for r in rows}),
                                     "cases": len({r["output_case"] for r in rows})}
        except ValueError as exc:
            tables["Pier Forces"] = {"sheet": sheet, "rows": 0, "status": "invalid", "detail": str(exc)}

    if "Joint Reactions" in found:
        sheet = found["Joint Reactions"]
        try:
            rows = parse_joint_reactions(read_sheet(xlsx_path, sheet))
            by_story_label, by_tag = _node_maps(db, rev_id)
            n_linked = 0
            for r in rows:
                nid = by_story_label.get((r["story"], r["joint_label"])) or by_tag.get(r["unique_name"])
                r["node_id"] = nid
                n_linked += nid is not None
            db.execute(delete(JointReaction).where(JointReaction.building_revision_id == rev_id))
            _insert(db, JointReaction, [{**r, "building_revision_id": rev_id, "package_id": package.id} for r in rows])
            joints = {(r["story"], r["joint_label"] or r["unique_name"]) for r in rows}
            tables["Joint Reactions"] = {"sheet": sheet, "rows": len(rows), "status": "loaded", "joints": len(joints),
                                         "linked_rows": n_linked, "cases": len({r["output_case"] for r in rows})}
        except ValueError as exc:
            tables["Joint Reactions"] = {"sheet": sheet, "rows": 0, "status": "invalid", "detail": str(exc)}

    for name in ("Story Drifts", "Diaphragm Center of Mass Displacements"):
        if name in found:
            t = read_sheet(xlsx_path, found[name])
            tables[name] = {"sheet": found[name], "rows": len(t.rows), "status": "detected",
                            "detail": "detectada (aún no se persiste: δu se indica en params.delta_u_m)"}
    package.tables = tables
    return tables


def _node_maps(db: Session, rev_id: UUID) -> tuple[dict[tuple[str, str], UUID], dict[str, UUID]]:
    levels = {lv.id: lv.name for lv in db.execute(select(Level).where(Level.building_revision_id == rev_id)).scalars()}
    by_story_label: dict[tuple[str, str], UUID] = {}
    by_tag: dict[str, UUID] = {}
    for n in db.execute(select(Node).where(Node.building_revision_id == rev_id)).scalars():
        by_tag[str(n.tag)] = n.id
        if n.label and n.level_id in levels:
            by_story_label[(levels[n.level_id], str(n.label))] = n.id
    return by_story_label, by_tag


def package_summary(tables: dict[str, Any]) -> str:
    parts = [f"{k}: {v.get('rows', 0)} filas ({v.get('status')})" for k, v in tables.items()]
    return " · ".join(parts)


@app.task(name=TASK_NAME, bind=True)
def run_results_import(self: Task, package_id: str) -> dict:
    SessionLocal = _sync_session_factory()
    db: Session = SessionLocal()
    pid = UUID(package_id)
    try:
        package = db.get(ResultPackage, pid)
        if package is None:
            raise ValueError(f"Paquete de resultados {package_id} no existe")
        package.status = "importing"
        package.notes = "Leyendo tablas…"
        db.commit()
        settings = get_settings()
        with tempfile.TemporaryDirectory() as tmpdir:
            local = Path(tmpdir) / (Path(package.file_key).name or "results.xlsx")
            _s3_client().download_file(settings.s3_bucket_sources, package.file_key, str(local))
            tables = import_package(db, package, str(local))
        loaded = [k for k, v in tables.items() if v.get("status") == "loaded"]
        package.status = "loaded" if loaded or any(v.get("status") == "detected" for v in tables.values()) else "invalid"
        package.notes = package_summary(tables)
        if any(k.startswith("Element Forces") for k in loaded):
            rev = db.get(BuildingRevision, package.building_revision_id)
            if rev is not None:
                rev.forces_status = "loaded"
                rev.forces_notes = f"Paquete de resultados {package.filename}: " + package_summary(
                    {k: v for k, v in tables.items() if k.startswith("Element Forces")})
        db.commit()
        return {"status": package.status, "tables": tables}
    except Exception as exc:
        db.rollback()
        try:
            package = db.get(ResultPackage, pid)
            if package is not None:
                package.status = "invalid"
                package.notes = f"Error: {exc}"
                db.commit()
        except Exception:
            pass
        raise RuntimeError(f"{exc}\n{traceback.format_exc()}") from exc
    finally:
        db.close()
