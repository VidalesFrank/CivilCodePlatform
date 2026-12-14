"""«Datos requeridos» por módulo, semáforo de preparación, combinaciones clasificadas y paquetes
de tablas de resultados ETABS (docs/product/flujo-proyecto.md §3–4, fases 2 y 3).

    GET   /design-requirements                                 catálogo de requisitos de todos los tipos
    GET   /design-types/{element_type}/requirements            requisitos de un tipo
    GET   /buildings/revisions/{revision_id}/design-readiness  semáforo por tipo (modelo + tablas + proyecto)
    GET   /projects/{project_id}/design-readiness              ídem sin revisión (tipos de entrada manual)
    GET   /buildings/revisions/{revision_id}/combinations      combinaciones del .e2k con su clasificación
    PATCH /buildings/revisions/{revision_id}/combinations      corrige role / seismic de combinaciones
    POST  /buildings/revisions/{revision_id}/results           sube un paquete .xlsx de tablas de resultados
    GET   /buildings/revisions/{revision_id}/results           paquetes subidos + tablas cargadas

Query de los semáforos: `dissipation` (DES/DMO/DMI; def. datos base del proyecto o DES),
`types` (lista separada por comas; def. todos / los manuales en la variante de proyecto),
`params` (JSON con los parámetros que el formulario ya tiene, p. ej. {"gravity_combo": "…"}).
"""

from __future__ import annotations

import json
from typing import Annotated, Any, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import tasks as _tasks
from ..auth.dependencies import get_current_user
from ..auth.membership import _require_membership, require_project_access
from ..config import get_settings
from ..db import get_db
from ..engine_bridge.catalog import list_specs
from ..models.building import Building, BuildingRevision
from ..models.loads import Combination
from ..models.project import Project
from ..models.results import ResultPackage
from ..models.user import User
from ..services.design_readiness import (
    evaluate_type,
    gather_inventory,
    project_design_settings,
    requirement_json,
    requirements_for,
)
from ..storage import put_object

router = APIRouter(tags=["design-readiness"])
RESULTS_ALLOWED_EXTS = {".xlsx", ".xlsm"}


# =============================================================================== helpers


async def _revision_access(db: AsyncSession, user: User, revision_id: UUID) -> tuple[BuildingRevision, Project]:
    rev = await db.get(BuildingRevision, revision_id)
    if rev is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Revisión no encontrada")
    building = await db.get(Building, rev.building_id)
    project = await db.get(Project, building.project_id) if building else None
    if project is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Proyecto no encontrado")
    await _require_membership(db, user.id, project.organization_id)
    return rev, project


def _all_types() -> list[str]:
    return [s.element_type for s in list_specs()]


def _parse_types(types: str | None, default: list[str]) -> list[str]:
    if not types:
        return default
    known = set(_all_types())
    out = [t.strip() for t in types.split(",") if t.strip()]
    bad = [t for t in out if t not in known]
    if bad:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Tipos desconocidos: {bad}")
    return out


def _parse_params(params: str | None) -> dict[str, Any]:
    if not params:
        return {}
    try:
        data = json.loads(params)
    except json.JSONDecodeError as exc:
        raise HTTPException(422, f"params no es JSON válido: {exc}") from None
    if not isinstance(data, dict):
        raise HTTPException(422, "params debe ser un objeto JSON")
    return data


def _dissipation(value: str | None) -> str | None:
    if value is None:
        return None
    v = value.upper()
    if v not in ("DES", "DMO", "DMI"):
        raise HTTPException(422, "dissipation debe ser DES, DMO o DMI")
    return v


# =============================================================================== catálogo


@router.get("/design-requirements")
async def list_requirements(_: Annotated[User, Depends(get_current_user)]) -> list[dict[str, Any]]:
    out = []
    for t in _all_types():
        source, reqs = requirements_for(t)
        out.append({"element_type": t, "source": source, "requirements": [requirement_json(r) for r in reqs]})
    return out


@router.get("/design-types/{element_type}/requirements")
async def type_requirements(element_type: str, _: Annotated[User, Depends(get_current_user)]) -> dict[str, Any]:
    if element_type not in _all_types():
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Tipo de elemento desconocido: {element_type!r}")
    source, reqs = requirements_for(element_type)
    return {"element_type": element_type, "source": source, "requirements": [requirement_json(r) for r in reqs]}


# =============================================================================== semáforo


def _readiness(inv: Any, types: list[str], dissipation: str | None, params: dict[str, Any]) -> list[dict[str, Any]]:
    return [evaluate_type(t, inv, dissipation, params) for t in types]


def _combo_summary(inv: Any) -> dict[str, Any]:
    return {"defined": inv.combos, "service": len(inv.combos_service), "factored": len(inv.combos_factored),
            "seismic": len(inv.combos_seismic), "gravity_suggestion": inv.gravity_suggestion,
            "source": "e2k" if inv.combos else "nombre (heurística)"}


@router.get("/buildings/revisions/{revision_id}/design-readiness")
async def revision_readiness(
    revision_id: UUID,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    dissipation: Annotated[str | None, Query()] = None,
    types: Annotated[str | None, Query(description="tipos separados por coma")] = None,
    params: Annotated[str | None, Query(description="JSON con params del formulario")] = None,
) -> dict[str, Any]:
    rev, project = await _revision_access(db, user, revision_id)
    settings = project_design_settings(project)
    inv = await gather_inventory(db, rev, settings)
    items = _readiness(inv, _parse_types(types, _all_types()), _dissipation(dissipation), _parse_params(params))
    return {
        "revision_id": str(rev.id), "project_id": str(project.id), "revision_status": rev.status,
        "project_settings_available": settings is not None,
        "tables": inv.tables_loaded(), "combinations": _combo_summary(inv),
        "summary": {s: sum(1 for i in items if i["status"] == s) for s in ("ready", "ready_with_warnings", "blocked")},
        "types": items,
    }


@router.get("/projects/{project_id}/design-readiness")
async def project_readiness(
    project: Annotated[Project, Depends(require_project_access)],
    db: Annotated[AsyncSession, Depends(get_db)],
    dissipation: Annotated[str | None, Query()] = None,
    types: Annotated[str | None, Query()] = None,
    params: Annotated[str | None, Query()] = None,
) -> dict[str, Any]:
    """Sin revisión: para tipos de entrada manual (y chequeos rápidos). Los requisitos de modelo /
    tablas de los tipos con adapter quedan en 'missing'."""
    settings = project_design_settings(project)
    inv = await gather_inventory(db, None, settings)
    default = [t for t in _all_types() if requirements_for(t)[0] == "manual"]
    items = _readiness(inv, _parse_types(types, default), _dissipation(dissipation), _parse_params(params))
    return {"project_id": str(project.id), "project_settings_available": settings is not None,
            "summary": {s: sum(1 for i in items if i["status"] == s) for s in ("ready", "ready_with_warnings", "blocked")},
            "types": items}


# =============================================================================== combinaciones


class ComboOverride(BaseModel):
    role: Literal["service", "factored", "component", "mixed", "unknown"] | None = None
    seismic: bool | None = None


class ComboOverridesRequest(BaseModel):
    # nombre → corrección; null = quitar la corrección (vuelve a la automática)
    overrides: dict[str, ComboOverride | None] = Field(default_factory=dict)


def _combo_json(c: Combination) -> dict[str, Any]:
    from engine.building.load_combinations import effective_classification

    eff = effective_classification(c.classification, c.override)
    return {"id": str(c.id), "name": c.name, "kind": c.kind, "members": c.factors,
            "classification": c.classification, "override": c.override,
            "effective": {k: eff.get(k) for k in ("role", "seismic", "wind", "envelope", "overridden")}}


async def _combos(db: AsyncSession, revision_id: UUID) -> list[Combination]:
    return list((await db.execute(
        select(Combination).where(Combination.building_revision_id == revision_id).order_by(Combination.name)
    )).scalars())


@router.get("/buildings/revisions/{revision_id}/combinations")
async def list_combinations(
    revision_id: UUID,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    await _revision_access(db, user, revision_id)
    combos = await _combos(db, revision_id)
    return {"source": "e2k" if combos else "none", "combinations": [_combo_json(c) for c in combos]}


@router.patch("/buildings/revisions/{revision_id}/combinations")
async def override_combinations(
    revision_id: UUID,
    body: ComboOverridesRequest,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    await _revision_access(db, user, revision_id)
    combos = {c.name: c for c in await _combos(db, revision_id)}
    unknown = [n for n in body.overrides if n not in combos]
    if unknown:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Combinaciones no definidas en la revisión: {unknown[:10]}")
    for name, ov in body.overrides.items():
        data = ov.model_dump(exclude_none=True) if ov is not None else {}
        combos[name].override = data or None
    await db.commit()
    return {"source": "e2k", "combinations": [_combo_json(c) for c in await _combos(db, revision_id)]}


# =============================================================================== paquetes de resultados


def _package_json(p: ResultPackage) -> dict[str, Any]:
    return {"id": str(p.id), "filename": p.filename, "status": p.status, "notes": p.notes, "tables": p.tables or {},
            "created_at": p.created_at.isoformat() if p.created_at else None}


@router.post("/buildings/revisions/{revision_id}/results", status_code=status.HTTP_202_ACCEPTED)
async def upload_results(
    revision_id: UUID,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    file: Annotated[UploadFile, File()],
) -> dict[str, Any]:
    """Sube un .xlsx exportado de ETABS con una o varias tablas de resultados y encola su lectura."""
    rev, _ = await _revision_access(db, user, revision_id)
    if rev.status != "imported":
        raise HTTPException(status.HTTP_409_CONFLICT,
                            f"La revisión debe estar 'imported' antes de cargar resultados (estado: '{rev.status}').")
    name = file.filename or "resultados.xlsx"
    ext = ("." + name.rsplit(".", 1)[-1].lower()) if "." in name else ""
    if ext not in RESULTS_ALLOWED_EXTS:
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            f"Extensión no soportada. Permitidas: {', '.join(sorted(RESULTS_ALLOWED_EXTS))}")
    key = f"buildings/{rev.building_id}/results-rev{rev.revision_number}-{uuid4().hex}{ext}"
    put_object(get_settings().s3_bucket_sources, key, file.file, file.content_type or "application/octet-stream")
    pkg = ResultPackage(building_revision_id=rev.id, uploaded_by_user_id=user.id, filename=name[:255], file_key=key,
                        status="queued", notes=f"Encolado: {name}", tables={})
    db.add(pkg)
    await db.commit()
    await db.refresh(pkg)
    await _tasks.dispatch_results_import(str(pkg.id))
    return _package_json(pkg)


@router.get("/buildings/revisions/{revision_id}/results")
async def list_results(
    revision_id: UUID,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    rev, project = await _revision_access(db, user, revision_id)
    pkgs = (await db.execute(
        select(ResultPackage).where(ResultPackage.building_revision_id == revision_id)
        .order_by(ResultPackage.created_at.desc())
    )).scalars()
    inv = await gather_inventory(db, rev, None)
    return {"packages": [_package_json(p) for p in pkgs], "tables": inv.tables_loaded(),
            "legacy_forces": {"status": rev.forces_status, "notes": rev.forces_notes}}
