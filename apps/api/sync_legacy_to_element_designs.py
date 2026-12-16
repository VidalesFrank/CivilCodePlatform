"""One-shot sync: BeamDesign/ColumnDesign/FootingDesign → ElementDesign rows.

Para que la UI nueva (DesignHub) y el motor consolidado vean los diseños
legacy sin tener que volver a correrlos. Idempotente por proyecto: borra
las proyecciones previas antes de recrearlas (identificadas por el prefijo
`[LEGACY]` en el label).

Uso:
    python sync_legacy_to_element_designs.py <project_id>
"""

from __future__ import annotations

import sys
from uuid import UUID, uuid4

from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

# Importa los modelos
from civilcode_api.models.base import Base  # noqa
from civilcode_api.models.design import BeamDesign  # noqa
from civilcode_api.models.column_design import ColumnDesign  # noqa
from civilcode_api.models.footing_design import FootingDesign  # noqa
from civilcode_api.models.element_design import ElementDesign  # noqa
from civilcode_api.models.building import Building, BuildingRevision  # noqa
from civilcode_api.config import get_settings
settings = get_settings()


def _summarize_checks(result_summary: dict) -> tuple[list[dict], dict | None]:
    """Extrae lista de checks (uno por elemento o grupo) desde el result_summary legacy.

    Maneja dos formatos:
    - Tributary / per-element: result_summary.elements[] con {tag, ok, warnings}
    - Envelope / per-group: result_summary.groups[] con {group_id, ok, n_spans, total_length_m, warnings}
    - Stacks (columnas): result_summary.stacks[] con {stack_id, ok, n_elements, worst_cd}
    """
    rs = result_summary or {}
    checks: list[dict] = []

    # 1) Per-element (tributary)
    for e in rs.get("elements") or []:
        ok = e.get("ok", True)
        tag = e.get("tag") or e.get("element_id", "?")
        checks.append({
            "id": f"legacy.element.{tag}",
            "clause": "legacy",
            "description": f"Elemento {tag}: {'cumple' if ok else 'no cumple'}",
            "kind": "cd",
            "value": 1.0 if ok else 0.5,
            "limit": 0.9,
            "passes": bool(ok),
            "unit": "",
            "equation": f"Diseño legacy — {len(e.get('warnings', []))} warnings",
        })

    # 2) Per-group (vigas envelope)
    for g in rs.get("groups") or []:
        ok = g.get("ok", True)
        gid = g.get("group_id") or "?"
        n_spans = g.get("n_spans", 0)
        L = g.get("total_length_m", 0)
        warns = len(g.get("warnings", []) or [])
        checks.append({
            "id": f"legacy.group.{gid}",
            "clause": "legacy/envolvente",
            "description": f"Grupo {gid}: {n_spans} tramos, L = {L:.2f} m",
            "kind": "cd",
            "value": 1.0 if ok else 0.5,
            "limit": 0.9,
            "passes": bool(ok),
            "unit": "",
            "equation": f"Diseño por envolvente — {warns} warnings",
        })

    # 3) Per-stack (columnas envelope)
    for st in rs.get("stacks") or []:
        ok = st.get("ok", True)
        sid = st.get("stack_id") or st.get("id") or "?"
        n_el = st.get("n_elements", 0)
        warns = len(st.get("warnings", []) or [])
        checks.append({
            "id": f"legacy.stack.{sid}",
            "clause": "legacy/stack",
            "description": f"Stack {sid}: {n_el} columnas",
            "kind": "cd",
            "value": 1.0 if ok else 0.5,
            "limit": 0.9,
            "passes": bool(ok),
            "unit": "",
            "equation": f"Diseño por stack — {warns} warnings",
        })

    worst = min(checks, key=lambda c: c["value"]) if checks else None
    return checks, worst


def main(project_id: UUID) -> None:
    sync_url = str(settings.database_url).replace("+asyncpg", "+psycopg2").replace("postgresql+asyncpg", "postgresql+psycopg2")
    engine = create_engine(sync_url, future=True)
    Session = sessionmaker(bind=engine, future=True)
    with Session() as db:
        # Obtener edificios del proyecto
        buildings = db.execute(
            text("SELECT id FROM buildings WHERE project_id = :pid"),
            {"pid": str(project_id)},
        ).fetchall()
        if not buildings:
            print(f"Sin edificios para {project_id}")
            return
        building_ids = [b[0] for b in buildings]

        # Borrar proyecciones previas
        n_deleted = db.execute(
            text("DELETE FROM element_designs WHERE project_id = :pid AND label LIKE '[LEGACY]%'"),
            {"pid": str(project_id)},
        ).rowcount
        print(f"Borradas {n_deleted} proyecciones previas")

        # Primer usuario
        user_id = db.execute(text("SELECT id FROM users LIMIT 1")).scalar_one()

        created = {"beam": 0, "column": 0, "footing": 0}

        # Beams
        rows = db.execute(text("""
            SELECT bd.id, bd.name, bd.building_revision_id, bd.status, bd.result_summary, bd.element_ids
            FROM beam_designs bd
            WHERE bd.building_revision_id IN (
                SELECT id FROM building_revisions WHERE building_id = ANY(:bids)
            )
        """), {"bids": building_ids}).fetchall()
        for r in rows:
            checks, governing = _summarize_checks(r.result_summary or {})
            # Status en element_designs: ok, warn, fail
            legacy_status = r.status or "completed"
            if legacy_status == "completed":
                es_status = "ok"
            elif legacy_status == "completed_with_warnings":
                es_status = "warn"
            else:
                es_status = "fail"
            db.execute(text("""
                INSERT INTO element_designs (
                    id, project_id, building_revision_id, created_by_user_id, batch_id,
                    element_type, label, mode, dissipation,
                    scope, element_ids, options, params,
                    status, result, adapter_notes, created_at, updated_at
                ) VALUES (
                    :id, :pid, :rid, :uid, :bid,
                    :et, :lbl, 'design', 'DMO',
                    '{}'::jsonb, :eids, '{}'::jsonb, '{}'::jsonb,
                    :st, :res, '[]'::jsonb, NOW(), NOW()
                )
            """), {
                "id": str(uuid4()),
                "pid": str(project_id),
                "rid": str(r.building_revision_id),
                "uid": str(user_id),
                "bid": str(uuid4()),
                "et": "beam",
                "lbl": f"[LEGACY] {r.name}",
                "eids": __import__("json").dumps([str(e) for e in (r.element_ids or [])]),
                "st": es_status,
                "res": __import__("json").dumps({
                    "element_type": "beam",
                    "module_version": "legacy/0.1.0",
                    "status": es_status,
                    "checks": checks,
                    "governing": governing,
                    "warnings": [],
                    "trace": [],
                    "reinforcement": r.result_summary or {},
                    "reinforcement_type": "legacy_summary",
                }),
            })
            created["beam"] += 1

        # Columns
        rows = db.execute(text("""
            SELECT cd.id, cd.name, cd.building_revision_id, cd.status, cd.result_summary, cd.element_ids
            FROM column_designs cd
            WHERE cd.building_revision_id IN (
                SELECT id FROM building_revisions WHERE building_id = ANY(:bids)
            )
        """), {"bids": building_ids}).fetchall()
        for r in rows:
            checks, governing = _summarize_checks(r.result_summary or {})
            legacy_status = r.status or "completed"
            if legacy_status == "completed":
                es_status = "ok"
            elif legacy_status == "completed_with_warnings":
                es_status = "warn"
            else:
                es_status = "fail"
            db.execute(text("""
                INSERT INTO element_designs (
                    id, project_id, building_revision_id, created_by_user_id, batch_id,
                    element_type, label, mode, dissipation,
                    scope, element_ids, options, params,
                    status, result, adapter_notes, created_at, updated_at
                ) VALUES (
                    :id, :pid, :rid, :uid, :bid,
                    :et, :lbl, 'design', 'DMO',
                    '{}'::jsonb, :eids, '{}'::jsonb, '{}'::jsonb,
                    :st, :res, '[]'::jsonb, NOW(), NOW()
                )
            """), {
                "id": str(uuid4()),
                "pid": str(project_id),
                "rid": str(r.building_revision_id),
                "uid": str(user_id),
                "bid": str(uuid4()),
                "et": "column",
                "lbl": f"[LEGACY] {r.name}",
                "eids": __import__("json").dumps([str(e) for e in (r.element_ids or [])]),
                "st": es_status,
                "res": __import__("json").dumps({
                    "element_type": "column",
                    "module_version": "legacy/0.1.0",
                    "status": es_status,
                    "checks": checks,
                    "governing": governing,
                    "warnings": [],
                    "trace": [],
                    "reinforcement": r.result_summary or {},
                    "reinforcement_type": "legacy_summary",
                }),
            })
            created["column"] += 1

        # Footings
        rows = db.execute(text("""
            SELECT fd.id, fd.name, fd.building_revision_id, fd.status, fd.result_summary, fd.element_ids
            FROM footing_designs fd
            WHERE fd.building_revision_id IN (
                SELECT id FROM building_revisions WHERE building_id = ANY(:bids)
            )
        """), {"bids": building_ids}).fetchall()
        for r in rows:
            checks, governing = _summarize_checks(r.result_summary or {})
            legacy_status = r.status or "completed"
            if legacy_status == "completed":
                es_status = "ok"
            elif legacy_status == "completed_with_warnings":
                es_status = "warn"
            else:
                es_status = "fail"
            db.execute(text("""
                INSERT INTO element_designs (
                    id, project_id, building_revision_id, created_by_user_id, batch_id,
                    element_type, label, mode, dissipation,
                    scope, element_ids, options, params,
                    status, result, adapter_notes, created_at, updated_at
                ) VALUES (
                    :id, :pid, :rid, :uid, :bid,
                    :et, :lbl, 'design', 'DMO',
                    '{}'::jsonb, :eids, '{}'::jsonb, '{}'::jsonb,
                    :st, :res, '[]'::jsonb, NOW(), NOW()
                )
            """), {
                "id": str(uuid4()),
                "pid": str(project_id),
                "rid": str(r.building_revision_id),
                "uid": str(user_id),
                "bid": str(uuid4()),
                "et": "footing",
                "lbl": f"[LEGACY] {r.name}",
                "eids": __import__("json").dumps([str(e) for e in (r.element_ids or [])]),
                "st": es_status,
                "res": __import__("json").dumps({
                    "element_type": "footing",
                    "module_version": "legacy/0.1.0",
                    "status": es_status,
                    "checks": checks,
                    "governing": governing,
                    "warnings": [],
                    "trace": [],
                    "reinforcement": r.result_summary or {},
                    "reinforcement_type": "legacy_summary",
                }),
            })
            created["footing"] += 1

        db.commit()
        print(f"Sync completo:")
        print(f"  beams:    {created['beam']} lotes")
        print(f"  columns:  {created['column']} lotes")
        print(f"  footings: {created['footing']} lotes")
        print(f"  TOTAL: {sum(created.values())} rows nuevas en element_designs")


if __name__ == "__main__":
    pid = UUID(sys.argv[1] if len(sys.argv) > 1 else "64a2788d-557d-4334-adce-31cb3d3825cf")
    main(pid)
