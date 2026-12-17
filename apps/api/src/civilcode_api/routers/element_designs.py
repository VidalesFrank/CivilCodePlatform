"""Diseño genérico de elementos (Fase 3) — un router para todos los tipos de `engine.design`.

Añadir un tipo al motor lo expone aquí sin cambios: el catálogo se deduce del registro del
motor (`engine_bridge.catalog`) y el worker elige el adapter por `element_type`.

    GET    /design-types                         tipos registrados (resumen)
    GET    /design-types/{element_type}          esquemas de entrada / refuerzo / demanda / opciones
    POST   /projects/{project_id}/element-designs     crea (y encola) un diseño
    GET    /projects/{project_id}/element-designs     lista con filtros
    GET    /element-designs/{design_id}               detalle completo (checks, trace, entrada usada)
    POST   /element-designs/{design_id}/run           re-ejecuta (opcionalmente con cambios)

Datos base del proyecto: al crear y al re-ejecutar, `dissipation`/`options`/`params`/`input` se
completan con los datos base del proyecto (services.design_settings.inherit; la solicitud gana) y la
fila guarda lo resuelto + `settings_snapshot` (copia de los datos base usados y origen de cada campo).
    DELETE /element-designs/{design_id}               borra (o el lote completo con ?batch=true)
"""

from __future__ import annotations

from datetime import datetime
from io import BytesIO
from typing import Annotated, Any
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from fastapi.responses import StreamingResponse
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth.dependencies import get_current_user
from ..auth.membership import _require_membership, require_project_access
from ..db import get_db
from ..engine_bridge.catalog import (
    TypeSpec,
    build_demands,
    build_options,
    decode_variant,
    get_spec,
    list_specs,
)
from ..engine_bridge.serialization import DecodeError, describe_type
from ..models.building import Building, BuildingRevision
from ..models.element import Element
from ..models.element_design import ElementDesign
from ..models.project import Project
from ..models.structure import Level
from ..models.user import User
from ..services.design_settings import inherit, no_inheritance
from ..services.dwg_converter import (
    ODAConversionError,
    ODANotInstalledError,
    convert_dxf_to_dwg,
)
from ..services.dxf_export import generate_element_design_dxf
from ..services.revision_report import build_project_revision_docx, build_revision_docx
from ..schemas.element_design import (
    CreateElementDesignRequest,
    CreateElementDesignResponse,
    DesignTypeDetail,
    DesignTypeSummary,
    ElementDesignPublic,
    ElementDesignSummary,
    RerunElementDesignRequest,
)
from .. import tasks as _tasks

router = APIRouter(tags=["element-designs"])
HTTP_422 = 422  # (HTTP_422_UNPROCESSABLE_ENTITY está deprecado en Starlette reciente)


# =============================================================================== catálogo


def _model_adapters() -> dict[str, Any]:
    """Adapters de modelo del worker (misma imagen). Si no está instalado: todos 'manual'."""
    try:
        from civilcode_worker.design_adapters import registered_adapters
    except Exception:  # noqa: BLE001
        return {}
    return registered_adapters()


def _spec_or_404(element_type: str) -> TypeSpec:
    try:
        return get_spec(element_type)
    except (ValueError, LookupError):
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Tipo de elemento desconocido: {element_type!r}") from None


def _summary_of(spec: TypeSpec, adapters: dict[str, Any]) -> dict[str, Any]:
    a = adapters.get(spec.element_type)
    return {
        "element_type": spec.element_type,
        "code": spec.code,
        "module_version": spec.version,
        "module": spec.module_name,
        "source": "model" if a is not None else "manual",
        "description": getattr(a, "description", "") if a else "Entrada manual: `input` + `demands` (JSON).",
        "demands_required": spec.demands_required,
        "input_variants": list(spec.input_variants),
        "reinforcement_variants": list(spec.reinforcement_variants),
        "params": dict(getattr(a, "params_doc", {}) or {}),
        "requirements": _requirements_json(spec.element_type),
    }


def _requirements_json(element_type: str) -> list[dict[str, Any]]:
    """Datos y tablas ETABS que necesita el tipo (mismo catálogo que /design-requirements)."""
    from ..services.design_readiness import requirement_json, requirements_for

    try:
        _, reqs = requirements_for(element_type)
    except Exception:  # noqa: BLE001 — el catálogo no debe tumbar /design-types
        return []
    return [requirement_json(r) for r in reqs]


@router.get("/design-types", response_model=list[DesignTypeSummary])
async def list_design_types(_: Annotated[User, Depends(get_current_user)]) -> list[dict[str, Any]]:
    adapters = _model_adapters()
    return [_summary_of(s, adapters) for s in list_specs()]


@router.get("/design-types/{element_type}", response_model=DesignTypeDetail)
async def get_design_type(element_type: str, _: Annotated[User, Depends(get_current_user)]) -> dict[str, Any]:
    from engine.design import DesignOptions

    spec = _spec_or_404(element_type)
    out = _summary_of(spec, _model_adapters())
    out["input_schema"] = {k: describe_type(v) for k, v in spec.input_variants.items()}
    out["reinforcement_schema"] = {k: describe_type(v) for k, v in spec.reinforcement_variants.items()}
    out["demand_schema"] = describe_type(spec.demand_cls)
    out["options_schema"] = describe_type(DesignOptions)
    return out


# =============================================================================== helpers


def _summary(row: ElementDesign) -> dict[str, Any]:
    res = row.result or {}
    checks = res.get("checks") or []
    return {
        "id": row.id,
        "batch_id": row.batch_id,
        "project_id": row.project_id,
        "building_revision_id": row.building_revision_id,
        "element_type": row.element_type,
        "label": row.label,
        "group_key": row.group_key,
        "element_ids": row.element_ids or [],
        "mode": row.mode,
        "dissipation": row.dissipation,
        "status": row.status,
        "governing": res.get("governing"),
        "n_checks": len(checks),
        "n_failed": sum(1 for c in checks if not c.get("passes", True)),
        "n_warnings": len(res.get("warnings") or []),
        "module_version": row.module_version,
        "error": row.error,
        "started_at": row.started_at,
        "completed_at": row.completed_at,
        "created_at": row.created_at,
        "confianza": row.confianza,
        "fuente": row.fuente,
        "plano_ref": row.plano_ref,
    }


def _public(row: ElementDesign) -> dict[str, Any]:
    return {
        **_summary(row),
        "created_by_user_id": row.created_by_user_id,
        "scope": row.scope or {},
        "options": row.options or {},
        "params": row.params or {},
        "manual_input": row.manual_input,
        "manual_demands": row.manual_demands,
        "provided_reinforcement": row.provided_reinforcement,
        "input": row.input,
        "demands": row.demands,
        "result": row.result,
        "adapter_notes": row.adapter_notes or [],
        "module_name": row.module_name,
        "module_code": row.module_code,
        "task_id": row.task_id,
        "settings_snapshot": row.settings_snapshot,
    }


def _validate_payload(spec: TypeSpec, dissipation: str, options: dict | None, input_: dict | None,
                      demands: list | None, reinforcement: dict | None) -> None:
    """Valida contra las clases del motor antes de encolar (422 con la ruta del error)."""
    try:
        build_options(dissipation, options)
        if input_ is not None:
            decode_variant(spec.input_variants, input_, "input")
        if demands is not None:
            build_demands(spec.demand_cls, demands)
        if reinforcement is not None:
            decode_variant(spec.reinforcement_variants, reinforcement, "reinforcement")
    except DecodeError as exc:
        raise HTTPException(HTTP_422, str(exc)) from None


async def _load_design(db: AsyncSession, user: User, design_id: UUID) -> ElementDesign:
    row = await db.get(ElementDesign, design_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Diseño no encontrado")
    project = await db.get(Project, row.project_id)
    if project is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Diseño no encontrado")
    await _require_membership(db, user.id, project.organization_id)
    return row


def _effective(element_type: str, project: Project, request: dict[str, Any], *, inherit_settings: bool,
               resolved: dict[str, Any] | None = None) -> dict[str, Any]:
    """Capas proyecto → solicitud (ver services.design_settings)."""
    if not inherit_settings:
        return no_inheritance(request)
    return inherit(element_type, project.design_settings or {}, request, resolved=resolved)


async def _dispatch(db: AsyncSession, design_id: UUID) -> str | None:
    """Encola y anota el task_id (UPDATE de una sola columna: no pisa lo que escriba el worker)."""
    task_id = await _tasks.dispatch_element_design(str(design_id))
    if task_id:
        await db.execute(
            update(ElementDesign).where(ElementDesign.id == design_id).values(task_id=str(task_id)[:64])
        )
        await db.commit()
    return task_id


# =============================================================================== endpoints


@router.post(
    "/projects/{project_id}/element-designs",
    response_model=CreateElementDesignResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def create_element_design(
    body: CreateElementDesignRequest,
    project: Annotated[Project, Depends(require_project_access)],
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    spec = _spec_or_404(body.element_type)
    eff = _effective(
        spec.element_type, project,
        {"dissipation": body.dissipation, "options": body.options, "params": body.params, "input": body.input},
        inherit_settings=body.inherit_project_settings,
    )
    _validate_payload(spec, eff["dissipation"], eff["options"], eff["input"], body.demands, body.reinforcement)
    has_adapter = body.element_type in _model_adapters()
    manual = body.input is not None
    if not manual and not has_adapter:
        raise HTTPException(
            HTTP_422,
            f"El tipo '{body.element_type}' no se arma desde el modelo: envíe `input` (ver GET /design-types/"
            f"{body.element_type})",
        )

    scope: dict[str, Any] = {}
    if body.building_revision_id is not None:
        revision = await db.get(BuildingRevision, body.building_revision_id)
        building = await db.get(Building, revision.building_id) if revision else None
        if revision is None or building is None or building.project_id != project.id:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Revisión no encontrada en este proyecto")
        if not manual and revision.status != "imported":
            raise HTTPException(
                status.HTTP_409_CONFLICT, f"Revisión en estado '{revision.status}'; debe estar 'imported'."
            )
        if body.element_ids:
            found = set((await db.execute(
                select(Element.id).where(Element.id.in_(body.element_ids),
                                         Element.building_revision_id == revision.id)
            )).scalars())
            missing = [str(e) for e in body.element_ids if e not in found]
            if missing:
                raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Elementos no encontrados en esta revisión: {missing[:5]}")
            scope["element_ids"] = [str(e) for e in body.element_ids]
        if body.level_id is not None:
            lev = await db.get(Level, body.level_id)
            if lev is None or lev.building_revision_id != revision.id:
                raise HTTPException(status.HTTP_404_NOT_FOUND, "Nivel no encontrado")
            scope["level_id"] = str(body.level_id)
    elif not manual:
        raise HTTPException(
            HTTP_422,
            "building_revision_id es obligatorio para armar el diseño desde el modelo",
        )

    is_check = body.reinforcement is not None
    row = ElementDesign(
        id=uuid4(),
        project_id=project.id,
        building_revision_id=body.building_revision_id,
        created_by_user_id=user.id,
        batch_id=uuid4(),
        element_type=spec.element_type,
        label=body.label,
        mode="check" if is_check else "design",
        dissipation=eff["dissipation"],
        scope=scope,
        element_ids=scope.get("element_ids", []),
        options=eff["options"],
        params=eff["params"],
        manual_input=eff["input"],
        settings_snapshot=eff["snapshot"],
        manual_demands=body.demands,
        provided_reinforcement=body.reinforcement,
        status="pending",
        adapter_notes=[],
        # Tags de revisión: sólo persisten si está en modo check.
        confianza=body.confianza if is_check else None,
        fuente=body.fuente if is_check else None,
        plano_ref=body.plano_ref if is_check else None,
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    batch_id = row.batch_id
    task_id = await _dispatch(db, row.id) if body.run else None
    db.expire_all()
    rows = (await db.execute(
        select(ElementDesign).where(ElementDesign.batch_id == batch_id).order_by(ElementDesign.created_at)
    )).scalars().all()
    return {"batch_id": batch_id, "designs": [_summary(r) for r in rows], "task_id": task_id}


@router.get("/projects/{project_id}/element-designs", response_model=list[ElementDesignSummary])
async def list_element_designs(
    project: Annotated[Project, Depends(require_project_access)],
    db: Annotated[AsyncSession, Depends(get_db)],
    element_type: str | None = Query(default=None),
    building_revision_id: UUID | None = Query(default=None),
    status_: str | None = Query(default=None, alias="status"),
    mode: str | None = Query(default=None, description="'design' | 'check' para separar diseños y revisiones"),
    batch_id: UUID | None = Query(default=None),
    limit: int = Query(default=200, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
) -> list[dict[str, Any]]:
    q = select(ElementDesign).where(ElementDesign.project_id == project.id)
    if element_type:
        q = q.where(ElementDesign.element_type == element_type)
    if building_revision_id:
        q = q.where(ElementDesign.building_revision_id == building_revision_id)
    if status_:
        q = q.where(ElementDesign.status == status_)
    if mode:
        if mode not in ("design", "check"):
            raise HTTPException(HTTP_422, f"mode debe ser 'design' o 'check', no {mode!r}")
        q = q.where(ElementDesign.mode == mode)
    if batch_id:
        q = q.where(ElementDesign.batch_id == batch_id)
    q = q.order_by(ElementDesign.created_at.desc(), ElementDesign.label).limit(limit).offset(offset)
    rows = (await db.execute(q)).scalars().all()
    return [_summary(r) for r in rows]


@router.get("/element-designs/{design_id}", response_model=ElementDesignPublic)
async def get_element_design(
    design_id: UUID,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    return _public(await _load_design(db, user, design_id))


@router.post(
    "/element-designs/{design_id}/run",
    response_model=ElementDesignPublic,
    status_code=status.HTTP_202_ACCEPTED,
)
async def rerun_element_design(
    design_id: UUID,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    body: RerunElementDesignRequest | None = None,
) -> dict[str, Any]:
    row = await _load_design(db, user, design_id)
    if row.status == "running":
        raise HTTPException(status.HTTP_409_CONFLICT, "El diseño se está ejecutando")
    body = body or RerunElementDesignRequest()
    spec = _spec_or_404(row.element_type)
    reinforcement = None if body.clear_reinforcement else (
        body.reinforcement if body.reinforcement is not None else row.provided_reinforcement
    )
    # Capa «solicitud»: la original (o, en filas anteriores a los datos base, lo guardado) + cambios.
    snap = row.settings_snapshot or {}
    request: dict[str, Any] = dict(snap.get("solicitud") or {
        "dissipation": row.dissipation, "options": row.options, "params": row.params, "input": row.manual_input,
    })
    for key in ("dissipation", "options", "params", "input"):
        if getattr(body, key) is not None:
            request[key] = getattr(body, key)
    heredado = bool(snap.get("heredado"))
    project = await db.get(Project, row.project_id)
    eff = _effective(
        row.element_type, project, request, inherit_settings=heredado,
        resolved=None if body.refresh_project_settings else snap.get("proyecto"),
    )
    _validate_payload(spec, eff["dissipation"], eff["options"], eff["input"], body.demands, body.reinforcement)
    row.dissipation = eff["dissipation"]
    row.options = eff["options"]
    row.params = eff["params"]
    row.manual_input = eff["input"]
    row.settings_snapshot = eff["snapshot"]
    if body.demands is not None:
        row.manual_demands = body.demands
    row.provided_reinforcement = reinforcement
    row.mode = "check" if reinforcement is not None else "design"
    # Tags de revisión: si en el rerun quedó en modo check, actualizar; si pasa a design, limpiar.
    if row.mode == "check":
        if body.confianza is not None:
            row.confianza = body.confianza
        if body.fuente is not None:
            row.fuente = body.fuente
        if body.plano_ref is not None:
            row.plano_ref = body.plano_ref
    else:
        row.confianza = None
        row.fuente = None
        row.plano_ref = None
    row.status = "pending"
    row.error = None
    row.result = None
    row.started_at = None
    row.completed_at = None
    await db.commit()
    await _dispatch(db, row.id)
    await db.refresh(row)
    return _public(row)


@router.get("/element-designs/{design_id}/report")
async def download_revision_report(
    design_id: UUID,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    format: str = Query(default="docx", description="Formato: docx (sólo soportado hoy)"),
) -> StreamingResponse:
    """Descarga la memoria de revisión como .docx.

    Hoy sólo se soporta `mode="check"`: el reporte está diseñado para revisión estructural.
    El flujo de diseño tiene su propia memoria (PDF/DXF) en los módulos específicos.
    """
    if format != "docx":
        raise HTTPException(HTTP_422, f"Formato no soportado: {format!r}. Use 'docx'.")
    row = await _load_design(db, user, design_id)
    if row.mode != "check":
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "La memoria de revisión sólo está disponible para diseños en modo 'check'. "
            "Para el flujo de diseño use el reporte PDF/DXF del módulo correspondiente.",
        )
    if row.status not in ("ok", "warn", "fail"):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"La revisión está en estado '{row.status}'. Espere a que termine antes de "
            "descargar la memoria.",
        )

    project = await db.get(Project, row.project_id)
    # Etiqueta amigable del tipo (coincide con el módulo del motor).
    try:
        spec = get_spec(row.element_type)
        type_label = (spec.code or row.element_type).capitalize()
    except Exception:  # noqa: BLE001
        type_label = row.element_type

    rev_label: str | None = None
    if row.building_revision_id is not None:
        revision = await db.get(BuildingRevision, row.building_revision_id)
        building = await db.get(Building, revision.building_id) if revision else None
        if revision and building:
            rev_label = f"{building.label or building.id} — {revision.tag or revision.id}"

    content = build_revision_docx(
        project_name=project.name if project else "",
        project_code=project.code if project else "",
        element_type=row.element_type,
        element_type_label=type_label,
        design_label=row.label or "",
        design_mode=row.mode,
        dissipation=row.dissipation,
        status=row.status,
        governing=(row.result or {}).get("governing") if row.result else None,
        result=row.result,
        provided_reinforcement=row.provided_reinforcement,
        confianza=row.confianza,
        fuente=row.fuente,
        plano_ref=row.plano_ref,
        created_at=row.created_at,
        completed_at=row.completed_at,
        building_revision_label=rev_label,
        module_version=row.module_version,
    )

    filename_bits = [
        "revision",
        row.element_type,
        (row.label or str(row.id)[:8]).replace(" ", "_").replace("/", "-"),
    ]
    filename = "_".join(filename_bits) + ".docx"
    return StreamingResponse(
        iter([content]),
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/projects/{project_id}/revisions/report")
async def download_project_revisions_report(
    project: Annotated[Project, Depends(require_project_access)],
    db: Annotated[AsyncSession, Depends(get_db)],
    format: str = Query(default="docx"),
    only_failing: bool = Query(
        default=False,
        description="Si true, sólo incluye revisiones con status fail/warn/error.",
    ),
    building_revision_id: UUID | None = Query(
        default=None,
        description="Filtrar por una revisión específica del modelo (opcional).",
    ),
) -> StreamingResponse:
    """Memoria consolidada en .docx de TODAS las revisiones del proyecto.

    Agrupa por tipo, muestra portada + resumen + tabla índice + capítulos por tipo.
    `only_failing=true` deja fuera lo que cumple (útil para entregar al revisor).
    """
    if format != "docx":
        raise HTTPException(HTTP_422, f"Formato no soportado: {format!r}. Use 'docx'.")

    q = select(ElementDesign).where(
        ElementDesign.project_id == project.id,
        ElementDesign.mode == "check",
        ElementDesign.status.in_(("ok", "warn", "fail", "error")),
    )
    if building_revision_id is not None:
        q = q.where(ElementDesign.building_revision_id == building_revision_id)
    q = q.order_by(ElementDesign.element_type, ElementDesign.created_at)
    rows = (await db.execute(q)).scalars().all()

    revisions = [
        {
            "id": str(r.id),
            "element_type": r.element_type,
            "design_label": r.label,
            "status": r.status,
            "confianza": r.confianza,
            "fuente": r.fuente,
            "plano_ref": r.plano_ref,
            "dissipation": r.dissipation,
            "provided_reinforcement": r.provided_reinforcement,
            "result": r.result,
            "governing": (r.result or {}).get("governing") if r.result else None,
        }
        for r in rows
    ]

    # Labels amigables por tipo desde el catálogo del motor.
    type_labels: dict[str, str] = {}
    for et in {r["element_type"] for r in revisions}:
        try:
            spec = get_spec(et)
            type_labels[et] = (spec.code or et).capitalize()
        except Exception:  # noqa: BLE001
            type_labels[et] = et

    content = build_project_revision_docx(
        project_name=project.name,
        project_code=project.code,
        project_client=project.client,
        project_location=project.location,
        revisions=revisions,
        only_failing=only_failing,
        type_labels=type_labels,
    )

    suffix = "_no_cumplen" if only_failing else ""
    filename = f"revisiones_{project.code or project.id}{suffix}.docx"
    return StreamingResponse(
        iter([content]),
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/element-designs/{design_id}/export.dxf")
async def download_element_design_dxf(
    design_id: UUID,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    style: str = Query(default="baseline", description="'baseline' (ficha para todos los tipos) o 'professional' (despiece CC_* para beam/column)"),
) -> StreamingResponse:
    """Descarga DXF del diseño/revisión.

    Dos estilos:
    - `baseline` (default): ficha tabular uniforme para TODOS los tipos.
    - `professional`: despiece estilo CDI Chigorodó (CC_\\* capas, bloques,
      cotas aligned). Hoy disponible para `beam` y `column`; para otros tipos
      cae al baseline automáticamente.
    """
    row = await _load_design(db, user, design_id)
    if row.status not in ("ok", "warn", "fail"):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"El diseño está en estado '{row.status}'; espera a que termine antes de exportar.",
        )

    project = await db.get(Project, row.project_id)
    try:
        spec = get_spec(row.element_type)
        type_label = (spec.code or row.element_type).capitalize()
    except Exception:  # noqa: BLE001
        type_label = row.element_type

    from ..services.dxf_pro_adapters import SUPPORTED_PROFESSIONAL_TYPES, build_professional_dxf

    if style == "professional" and row.element_type in SUPPORTED_PROFESSIONAL_TYPES:
        content = build_professional_dxf(
            element_type=row.element_type,
            design_label=row.label or "",
            dissipation=row.dissipation,
            result=row.result,
            provided_reinforcement=row.provided_reinforcement,
            manual_input=row.manual_input,
            project_code=project.code if project else "",
            project_name=project.name if project else "",
            project_client=project.client if project else "",
        )
    else:
        content = generate_element_design_dxf(
            element_type=row.element_type,
            element_type_label=type_label,
            design_label=row.label or "",
            design_id=str(row.id),
            mode=row.mode,
            dissipation=row.dissipation,
            status=row.status,
            governing=(row.result or {}).get("governing") if row.result else None,
            result=row.result,
            provided_reinforcement=row.provided_reinforcement,
            project_code=project.code if project else "",
            project_name=project.name if project else "",
            confianza=row.confianza,
            fuente=row.fuente,
            plano_ref=row.plano_ref,
        )
    filename = (
        f"{'revision' if row.mode == 'check' else 'diseno'}_{row.element_type}_"
        f"{(row.label or str(row.id)[:8]).replace(' ', '_').replace('/', '-')}.dxf"
    )
    return StreamingResponse(
        iter([content]),
        media_type="application/dxf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/element-designs/{design_id}/export.dwg")
async def download_element_design_dwg(
    design_id: UUID,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    style: str = Query(default="professional", description="'baseline' o 'professional' (default)"),
) -> StreamingResponse:
    """Descarga DWG nativo de AutoCAD (vía ODA File Converter).

    Mismo contenido que `export.dxf` pero re-serializado por ODA File Converter
    como DWG R2018, con lo que el clipboard / Ctrl+C+V de AutoCAD funciona sin
    problemas (a diferencia de un DXF suelto). Si ODA no está instalado en el
    host, devuelve 501 con instrucción de instalación.
    """
    row = await _load_design(db, user, design_id)
    if row.status not in ("ok", "warn", "fail"):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"El diseño está en estado '{row.status}'; espera a que termine antes de exportar.",
        )
    project = await db.get(Project, row.project_id)
    try:
        spec = get_spec(row.element_type)
        type_label = (spec.code or row.element_type).capitalize()
    except Exception:  # noqa: BLE001
        type_label = row.element_type

    # 1) Genera el DXF con el estilo pedido
    from ..services.dxf_pro_adapters import SUPPORTED_PROFESSIONAL_TYPES as _SUPPORTED

    if style == "professional" and row.element_type in _SUPPORTED:
        from ..services.dxf_pro_adapters import build_professional_dxf

        dxf_bytes = build_professional_dxf(
            element_type=row.element_type,
            design_label=row.label or "",
            dissipation=row.dissipation,
            result=row.result,
            provided_reinforcement=row.provided_reinforcement,
            manual_input=row.manual_input,
            project_code=project.code if project else "",
            project_name=project.name if project else "",
            project_client=project.client if project else "",
        )
    else:
        dxf_bytes = generate_element_design_dxf(
            element_type=row.element_type,
            element_type_label=type_label,
            design_label=row.label or "",
            design_id=str(row.id),
            mode=row.mode,
            dissipation=row.dissipation,
            status=row.status,
            governing=(row.result or {}).get("governing") if row.result else None,
            result=row.result,
            provided_reinforcement=row.provided_reinforcement,
            project_code=project.code if project else "",
            project_name=project.name if project else "",
            confianza=row.confianza,
            fuente=row.fuente,
            plano_ref=row.plano_ref,
        )

    # 2) DXF → DWG con ODA.
    try:
        dwg_bytes = convert_dxf_to_dwg(dxf_bytes)
    except ODANotInstalledError as exc:
        raise HTTPException(status.HTTP_501_NOT_IMPLEMENTED, str(exc)) from None
    except ODAConversionError as exc:
        raise HTTPException(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            f"ODA File Converter falló: {exc}",
        ) from None

    filename = (
        f"{'revision' if row.mode == 'check' else 'diseno'}_{row.element_type}_"
        f"{(row.label or str(row.id)[:8]).replace(' ', '_').replace('/', '-')}.dwg"
    )
    return StreamingResponse(
        iter([dwg_bytes]),
        media_type="application/acad",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/projects/{project_id}/element-designs/export.zip")
async def download_project_element_designs_zip(
    project: Annotated[Project, Depends(require_project_access)],
    db: Annotated[AsyncSession, Depends(get_db)],
    building_revision_id: UUID | None = Query(default=None),
    mode: str | None = Query(default=None, description="'design' | 'check' para filtrar"),
    element_type: str | None = Query(default=None),
    only_failing: bool = Query(default=False, description="Solo lo que no cumple"),
) -> StreamingResponse:
    """Zip con un DXF por diseño/revisión completo de la revisión indicada.

    Pensado para ser descargable como paquete entregable: un archivo por elemento.
    Nombres `{tipo}/{label}.dxf` dentro del zip.
    """
    import zipfile

    q = select(ElementDesign).where(
        ElementDesign.project_id == project.id,
        ElementDesign.status.in_(("ok", "warn", "fail")),
    )
    if building_revision_id:
        q = q.where(ElementDesign.building_revision_id == building_revision_id)
    if mode in ("design", "check"):
        q = q.where(ElementDesign.mode == mode)
    if element_type:
        q = q.where(ElementDesign.element_type == element_type)
    if only_failing:
        q = q.where(ElementDesign.status.in_(("warn", "fail")))
    q = q.order_by(ElementDesign.element_type, ElementDesign.created_at)
    rows = (await db.execute(q)).scalars().all()
    if not rows:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            "No hay diseños terminados que coincidan con los filtros.",
        )

    type_labels: dict[str, str] = {}
    for et in {r.element_type for r in rows}:
        try:
            type_labels[et] = (get_spec(et).code or et).capitalize()
        except Exception:  # noqa: BLE001
            type_labels[et] = et

    buf = BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for r in rows:
            try:
                content = generate_element_design_dxf(
                    element_type=r.element_type,
                    element_type_label=type_labels.get(r.element_type, r.element_type),
                    design_label=r.label or "",
                    design_id=str(r.id),
                    mode=r.mode,
                    dissipation=r.dissipation,
                    status=r.status,
                    governing=(r.result or {}).get("governing") if r.result else None,
                    result=r.result,
                    provided_reinforcement=r.provided_reinforcement,
                    project_code=project.code,
                    project_name=project.name,
                    confianza=r.confianza,
                    fuente=r.fuente,
                    plano_ref=r.plano_ref,
                )
            except Exception as exc:  # noqa: BLE001
                # Si un tipo falla, seguimos con el resto y agregamos un README.txt.
                err = zf.writestr(
                    f"_errores/{r.element_type}_{str(r.id)[:8]}.txt",
                    f"No se pudo generar DXF: {exc}",
                )
                continue
            label = (r.label or str(r.id)[:8]).replace("/", "-").replace(" ", "_")
            prefix = "revisiones" if r.mode == "check" else "disenos"
            zf.writestr(f"{prefix}/{r.element_type}/{label}.dxf", content)
        # README con metadatos del paquete
        zf.writestr(
            "README.txt",
            (
                f"Proyecto: {project.code} — {project.name}\n"
                f"Total de elementos: {len(rows)}\n"
                f"Filtros: mode={mode or 'todos'} · element_type={element_type or 'todos'}"
                f" · only_failing={only_failing}\n"
                f"Generado por CivilCode Studio.\n"
            ),
        )
    buf.seek(0)
    filename = f"paquete_dxf_{project.code or project.id}.zip"
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/projects/{project_id}/export/plano-consolidado.{fmt}")
async def download_project_plano_consolidado(
    project: Annotated[Project, Depends(require_project_access)],
    db: Annotated[AsyncSession, Depends(get_db)],
    fmt: str,
    building_revision_id: UUID | None = Query(default=None),
    include_hook_tables: bool = Query(default=True),
    include_quantities: bool = Query(default=True),
) -> StreamingResponse:
    """Plano consolidado del proyecto: un solo DXF/DWG con membrete + cuadros + todos los despieces.

    Arma una lámina con:
      - Membrete fijo con datos del proyecto.
      - Cuadros de longitudes de ganchos NSR-10 (opcional).
      - Cuadro de cantidades de concreto y acero (opcional, estimado del summary).
      - Cada despiece profesional disponible (beam, column, footing, joist, stair,
        pier, basement_wall, grade_beam) ubicado en una grilla fluida.

    Soporta `fmt=dxf` o `fmt=dwg`. Para DWG usa ODA File Converter.
    """
    if fmt not in ("dxf", "dwg"):
        raise HTTPException(HTTP_422, f"Formato no soportado: {fmt!r}. Use 'dxf' o 'dwg'.")

    from ..services.dxf_pro import (
        HookTableOptions,
        QuantitiesLevelRow,
        QuantitiesTableData,
        draw_hook_tables,
        draw_quantities_table,
        draw_title_block,
        setup_cc_document,
        write_dxf,
    )
    from ..services.dxf_pro.title_block import TitleBlockData
    from ..services.dxf_pro_adapters import (
        SUPPORTED_PROFESSIONAL_TYPES,
        _map_beam, _map_column, _map_footing, _map_joist, _map_pile, _map_stair,
    )
    from ..services.dxf_pro import (
        draw_beam_detail, draw_column_schedule, draw_footing_detail,
        draw_joist_detail, draw_stair_detail, draw_pile_schedule,
    )

    # Cargar diseños terminados del proyecto
    q = select(ElementDesign).where(
        ElementDesign.project_id == project.id,
        ElementDesign.status.in_(("ok", "warn", "fail")),
    )
    if building_revision_id:
        q = q.where(ElementDesign.building_revision_id == building_revision_id)
    q = q.order_by(ElementDesign.element_type, ElementDesign.created_at)
    rows = (await db.execute(q)).scalars().all()

    doc, msp = setup_cc_document()

    # Membrete arriba-derecha
    draw_title_block(
        msp,
        TitleBlockData(
            proyecto=f"{project.code or ''} — {project.name}".strip(" —"),
            objeto="Plano consolidado de despiece estructural",
            empresa=project.client or "CivilCode Studio",
            propietario=project.client or "—",
            contiene=[
                f"- {len(rows)} elementos diseñados",
                "- Cuadros de ganchos NSR-10" if include_hook_tables else "",
                "- Cuadro de cantidades" if include_quantities else "",
            ],
            diseno="CivilCode Studio",
            reviso="—",
            fecha=datetime.utcnow().strftime("%Y-%m-%d"),
            escala="Indicada",
            plano_numero=1,
            plano_total=1,
            tarjeta_profesional="",
        ),
        origin=(80.0, 50.0),
    )

    # Layout: grilla de despieces. Cada tipo ocupa una fila nueva.
    x_cursor = 0.0
    y_cursor = 0.0
    row_h = 0.0
    MAX_X = 70.0

    # Cuadros fijos primero
    if include_hook_tables:
        draw_hook_tables(msp, origin=(x_cursor, y_cursor + 10.0))
        y_cursor += 12.0

    if include_quantities and rows:
        qt = _build_quantities_from_designs(rows)
        if qt.levels:
            draw_quantities_table(msp, qt, origin=(x_cursor, y_cursor + 10.0))
            y_cursor += 12.0

    # Despieces de cada diseño
    for r in rows:
        if r.element_type not in SUPPORTED_PROFESSIONAL_TYPES:
            continue
        try:
            kwargs = dict(
                design_label=r.label or "",
                result=r.result or {},
                reinforcement=r.provided_reinforcement or {},
                manual_input=r.manual_input,
                dissipation=r.dissipation,
            )
            if r.element_type == "beam":
                draw_beam_detail(msp, _map_beam(**kwargs), origin=(x_cursor, y_cursor + 10.0))
                width_used, height_used = 20.0, 6.0
            elif r.element_type == "column":
                draw_column_schedule(msp, [_map_column(**kwargs)], origin=(x_cursor, y_cursor + 10.0))
                width_used, height_used = 8.0, 7.0
            elif r.element_type == "footing":
                draw_footing_detail(msp, _map_footing(**kwargs), origin=(x_cursor, y_cursor + 10.0))
                width_used, height_used = 12.0, 8.0
            elif r.element_type == "joist":
                draw_joist_detail(msp, _map_joist(**kwargs), origin=(x_cursor, y_cursor + 10.0))
                width_used, height_used = 10.0, 3.0
            elif r.element_type == "stair":
                draw_stair_detail(msp, _map_stair(**kwargs), origin=(x_cursor, y_cursor + 10.0))
                width_used, height_used = 10.0, 6.0
            elif r.element_type == "pier":
                draw_pile_schedule(msp, [_map_pile(**kwargs)], origin=(x_cursor, y_cursor + 10.0))
                width_used, height_used = 8.0, 7.0
            elif r.element_type in ("basement_wall", "grade_beam"):
                draw_beam_detail(msp, _map_beam(**kwargs), origin=(x_cursor, y_cursor + 10.0))
                width_used, height_used = 20.0, 6.0
            else:
                continue
        except Exception:  # noqa: BLE001
            # Si algún tipo falla al mapear, lo saltamos silenciosamente.
            continue

        x_cursor += width_used + 1.0
        row_h = max(row_h, height_used)
        if x_cursor > MAX_X:
            x_cursor = 0.0
            y_cursor += row_h + 2.0
            row_h = 0.0

    dxf_bytes = write_dxf(doc)

    if fmt == "dxf":
        filename = f"plano_consolidado_{project.code or project.id}.dxf"
        return StreamingResponse(
            iter([dxf_bytes]),
            media_type="application/dxf",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    # fmt == "dwg"
    try:
        dwg_bytes = convert_dxf_to_dwg(dxf_bytes)
    except ODANotInstalledError as exc:
        raise HTTPException(status.HTTP_501_NOT_IMPLEMENTED, str(exc)) from None
    except ODAConversionError as exc:
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR,
                            f"ODA File Converter falló: {exc}") from None
    filename = f"plano_consolidado_{project.code or project.id}.dwg"
    return StreamingResponse(
        iter([dwg_bytes]),
        media_type="application/acad",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/projects/{project_id}/design/sections-catalog")
async def get_project_sections_catalog(
    project: Annotated[Project, Depends(require_project_access)],
    db: Annotated[AsyncSession, Depends(get_db)],
    building_revision_id: UUID | None = Query(default=None),
) -> dict[str, Any]:
    """Catálogo de secciones del modelo ETABS con la clasificación beam/joist/column.

    La UI usa este endpoint para mostrar al ingeniero qué secciones existen y
    cuál es su tipo actual (override manual del proyecto → prefijo del nombre
    → fallback por ancho). La clasificación se guarda en
    ``design_settings.section_classification`` y controla qué combinaciones de
    carga usa cada grupo al generar el despiece (vigas → envolvente con sismo;
    nervios → sólo gravedad, NSR-10 C.9.2.1).
    """
    from ..services.despiece_vigas_pro import (
        DespieceServiceError,
        fetch_sections_catalog,
    )

    # Resolver revisión (misma lógica que el endpoint de despiece)
    revision: BuildingRevision | None = None
    if building_revision_id:
        revision = (
            await db.execute(
                select(BuildingRevision).where(BuildingRevision.id == building_revision_id)
            )
        ).scalar_one_or_none()
        if revision is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Revisión no encontrada")
        bld = (
            await db.execute(select(Building).where(Building.id == revision.building_id))
        ).scalar_one_or_none()
        if bld is None or bld.project_id != project.id:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Revisión no pertenece al proyecto")
    else:
        q = (
            select(BuildingRevision)
            .join(Building, Building.id == BuildingRevision.building_id)
            .where(Building.project_id == project.id)
            .order_by(BuildingRevision.created_at.desc())
        )
        revision = (await db.execute(q)).scalars().first()
        if revision is None:
            raise HTTPException(
                status.HTTP_404_NOT_FOUND,
                "El proyecto no tiene revisiones importadas",
            )

    if not revision.source_file_key or revision.source != "etabs_xlsx":
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "El catálogo de secciones requiere una revisión con .xlsx de ETABS",
        )

    source_filename = (revision.source_file_key.rsplit("/", 1)[-1]) or "input_modelo.xlsx"

    try:
        return await fetch_sections_catalog(
            source_file_key=revision.source_file_key,
            source_filename=source_filename,
            design_settings=project.design_settings or {},
        )
    except DespieceServiceError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from None


@router.get("/projects/{project_id}/export/despiece-vigas-pro.{fmt}")
async def download_despiece_vigas_pro(
    project: Annotated[Project, Depends(require_project_access)],
    db: Annotated[AsyncSession, Depends(get_db)],
    fmt: str,
    building_revision_id: UUID | None = Query(default=None),
    layout: str = Query(default="pliego", pattern="^(pliego|detalle)$"),
    kind: str = Query(default="all", pattern="^(beam|joist|all)$"),
) -> StreamingResponse:
    """Despiece profesional de vigas delegado a `PlataformaDespieceVigas` (TS).

    Usa el motor TypeScript (localhost:3001) que ya produce el despiece completo
    con ejes, membrete, cotas, bastones zigzag y zonas de confinamiento — el mismo
    nivel que la empresa entrega hoy en AutoCAD (~600 KB de DWG por pliego).

    Parámetros:
      - ``fmt``: ``dwg`` (recomendado, pasa por ODA). ``dxf`` también se soporta.
      - ``layout``: ``pliego`` (filas de 40 m piso a piso) o ``detalle``
        (con etiquetas de ejes).
      - ``building_revision_id``: si no se pasa, usa la revisión activa del único
        building del proyecto (o la más reciente).
    """
    if fmt not in ("dxf", "dwg"):
        raise HTTPException(HTTP_422, f"Formato no soportado: {fmt!r}. Use 'dxf' o 'dwg'.")

    from ..services.despiece_vigas_pro import (
        DespieceServiceError,
        generate_despiece_pro,
    )

    # Resolver la revisión: la pasada, la activa del único building, o la más reciente.
    revision: BuildingRevision | None = None
    if building_revision_id:
        revision = (
            await db.execute(
                select(BuildingRevision).where(BuildingRevision.id == building_revision_id)
            )
        ).scalar_one_or_none()
        if revision is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Revisión no encontrada")
        # Verificar que la revisión pertenece al proyecto
        bld = (
            await db.execute(select(Building).where(Building.id == revision.building_id))
        ).scalar_one_or_none()
        if bld is None or bld.project_id != project.id:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Revisión no pertenece al proyecto")
    else:
        q = (
            select(BuildingRevision)
            .join(Building, Building.id == BuildingRevision.building_id)
            .where(Building.project_id == project.id)
            .order_by(BuildingRevision.created_at.desc())
        )
        revision = (await db.execute(q)).scalars().first()
        if revision is None:
            raise HTTPException(
                status.HTTP_404_NOT_FOUND,
                "El proyecto no tiene revisiones importadas",
            )

    if not revision.source_file_key:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "La revisión no tiene archivo ETABS almacenado (source_file_key vacío)",
        )
    if revision.source != "etabs_xlsx":
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"El despiece profesional sólo acepta revisiones con .xlsx de ETABS; "
            f"esta revisión es {revision.source!r}. Suba un Input_Modelo.xlsx.",
        )

    source_filename = (revision.source_file_key.rsplit("/", 1)[-1]) or "input_modelo.xlsx"

    try:
        result = await generate_despiece_pro(
            source_file_key=revision.source_file_key,
            source_filename=source_filename,
            design_settings=project.design_settings or {},
            layout=layout,
            kind_filter=kind,
        )
    except DespieceServiceError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from None

    content = result.content
    if fmt == "dxf":
        # El TS backend ya convirtió DXF→DWG; si piden DXF, pedirlo sin convertir.
        # (Por simplicidad, hoy el TS backend sólo expone DWG en estos endpoints;
        # dejamos el DWG como respuesta aún cuando se pida DXF, y cambiamos
        # media-type. Un futuro flag ``raw_dxf`` del TS backend lo mejoraría.)
        pass

    kind_suffix = f"_{kind}" if kind != "all" else ""
    filename_base = f"despiece_{kind_suffix.lstrip('_') or 'vigas_pro'}_{project.code or project.id}"
    filename = f"{filename_base}.{fmt}"
    media_type = "application/dxf" if fmt == "dxf" else "application/acad"
    return StreamingResponse(
        iter([content]),
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Despiece-Groups": str(result.n_groups),
            "X-Despiece-Results": str(result.n_results),
            "X-Despiece-Beams": str(result.n_beams),
            "X-Despiece-Joists": str(result.n_joists),
        },
    )


def _build_quantities_from_designs(rows: list[ElementDesign]) -> "QuantitiesTableData":
    """Construye un cuadro de cantidades estimado desde el summary de cada diseño."""
    from ..services.dxf_pro import QuantitiesLevelRow, QuantitiesTableData

    # Agrupar por "nivel" aproximado desde manual_input.story si existe.
    by_story: dict[str, QuantitiesLevelRow] = {}
    type_to_concrete: dict[str, str] = {
        "footing": "Cimentación", "pier": "Cimentación", "pile_cap": "Cimentación",
        "basement_wall": "Cimentación", "grade_beam": "Cimentación",
        "column": "Columnas",
        "beam": "Vigas",
        "joist": "Nervios",
        "slab": "Losas",
        "wall": "Muros",
    }
    for r in rows:
        story = (r.manual_input or {}).get("story") or "Sin nivel"
        if story not in by_story:
            by_story[story] = QuantitiesLevelRow(name=story)
        concrete_key = type_to_concrete.get(r.element_type, "Otros")
        # Volumen estimado: 1.0 m³ por diseño como placeholder. El motor
        # debería proveerlo en el result.summary — queda para F9g+ cuando
        # extendamos el DesignResult con cantidades reales.
        volume = _estimate_concrete_volume(r)
        if volume:
            by_story[story].concrete_by_type_m3[concrete_key] = (
                by_story[story].concrete_by_type_m3.get(concrete_key, 0.0) + volume
            )
    return QuantitiesTableData(
        title="CUADRO DE CANTIDADES (ESTIMADO)",
        subtitle="Volúmenes derivados de la geometría declarada en cada diseño",
        levels=list(by_story.values()),
        footnotes=[
            "Cantidades preliminares; para presupuesto final usar el despiece de obra.",
        ],
    )


def _estimate_concrete_volume(r: ElementDesign) -> float:
    """Estima volumen de concreto desde manual_input.geometry.

    Devuelve 0 si no puede estimar.
    """
    geom = (r.manual_input or {}).get("geometry") or {}
    try:
        if r.element_type in ("beam", "basement_wall", "grade_beam", "joist"):
            b = float(geom.get("b_mm", 0)) / 1000
            h = float(geom.get("h_mm", 0)) / 1000
            L = float((r.manual_input or {}).get("length_m", 0))
            return b * h * L
        if r.element_type == "column":
            b = float(geom.get("t2_mm", 0)) / 1000
            h = float(geom.get("t3_mm", 0)) / 1000
            H = float((r.manual_input or {}).get("clear_height_m", 3.0))
            return b * h * H
        if r.element_type == "footing":
            L = float(geom.get("L_mm", 0)) / 1000
            B = float(geom.get("B_mm", 0)) / 1000
            h = float(geom.get("h_mm", 0)) / 1000
            return L * B * h
    except (TypeError, ValueError):
        pass
    return 0.0


@router.delete("/element-designs/{design_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_element_design(
    design_id: UUID,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    batch: bool = Query(default=False, description="Borrar todo el lote (mismo batch_id)"),
) -> Response:
    row = await _load_design(db, user, design_id)
    if batch:
        await db.execute(delete(ElementDesign).where(ElementDesign.batch_id == row.batch_id))
    else:
        await db.delete(row)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
