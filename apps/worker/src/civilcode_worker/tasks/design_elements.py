"""Task Celery — diseño genérico de elementos (Fase 3).

El worker solo orquesta (docs/engineering/design-module-contract.md):

    fila element_designs → adapter(element_type).plan/build → Input + DemandSet
    → engine.design.registry.get(element_type).design(...)   (o .check(...) con refuerzo dado)
    → persistir DesignResult serializado (checks, governing, refuerzo, warnings, trace)

Aquí no hay matemática NSR-10. Si el adapter expande el alcance en varias unidades (p. ej.
todas las vigas continuas de un nivel), la fila original toma la primera y se crean filas
hermanas con el mismo `batch_id`; cada una queda con `scope = {"element_ids": [...]}` para
que un re-run diseñe exactamente esa unidad.
"""

from __future__ import annotations

import traceback
from datetime import UTC, datetime
from functools import lru_cache
from typing import Any
from uuid import UUID, uuid4

from celery import Task
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from civilcode_api.config import get_settings
from civilcode_api.engine_bridge.catalog import build_options, decode_variant, get_spec
from civilcode_api.engine_bridge.serialization import DecodeError, result_to_json, to_jsonable
from civilcode_api.models.element_design import ElementDesign
from engine.design import registry

from ..celery_app import app
from ..design_adapters import AdapterContext, AdapterError, DesignUnit, adapter_for

TASK_NAME = "civilcode_worker.tasks.design.run_element_design"
_COPY_FIELDS = (
    "project_id", "building_revision_id", "created_by_user_id", "batch_id", "element_type", "mode",
    "dissipation", "options", "params", "manual_demands", "provided_reinforcement", "settings_snapshot",
)


@lru_cache
def _default_session_factory() -> sessionmaker[Session]:
    settings = get_settings()
    sync_url = settings.database_url.replace("+asyncpg", "+psycopg")
    return sessionmaker(create_engine(sync_url, future=True, pool_pre_ping=True), expire_on_commit=False, future=True)


# Inyectable desde los tests.
session_factory = _default_session_factory


def _now() -> datetime:
    return datetime.now(UTC)


def _input_json(inp: Any) -> dict[str, Any]:
    data = to_jsonable(inp)
    return {"variant": type(inp).__name__, **data} if isinstance(data, dict) else {"value": data}


def _run_unit(db: Session, row: ElementDesign, ctx: AdapterContext, adapter: Any, unit: DesignUnit) -> None:
    """Arma la entrada, llama al módulo y persiste. Nunca lanza: los errores quedan en la fila."""
    row.started_at = row.started_at or _now()
    row.status = "running"
    row.group_key = unit.key
    row.label = row.label or unit.label
    row.element_ids = unit.element_ids
    row.error = None
    row.result = None
    try:
        spec = ctx.spec
        module = registry.get(row.element_type)
        row.module_name = spec.module_name
        row.module_version = getattr(module, "version", None)
        row.module_code = getattr(module, "code", None)
        opts = build_options(row.dissipation, row.options)
        built = adapter.build(ctx, unit)
        row.adapter_notes = list(dict.fromkeys(built.notes))
        row.input = _input_json(built.inp)
        row.demands = to_jsonable(built.demands.demands) if built.demands is not None else None
        if row.provided_reinforcement is not None:
            provided = decode_variant(spec.reinforcement_variants, row.provided_reinforcement, "reinforcement")
            row.mode = "check"
            result = module.check(built.inp, provided, built.demands, opts)
        else:
            row.mode = "design"
            result = module.design(built.inp, built.demands, opts)
        row.result = result_to_json(result)
        row.status = result.status
    except (AdapterError, DecodeError) as exc:
        row.status = "error"
        row.error = str(exc)
    except (ValueError, TypeError, KeyError, LookupError) as exc:
        # Errores del motor por datos insuficientes o incoherentes (nunca inventa valores).
        row.status = "error"
        row.error = f"{type(exc).__name__}: {exc}"
    except Exception as exc:  # noqa: BLE001
        row.status = "error"
        row.error = f"{type(exc).__name__}: {exc}\n{traceback.format_exc(limit=8)}"
    row.completed_at = _now()


def execute_design(db: Session, design_id: UUID) -> list[UUID]:
    """Ejecuta el diseño de una fila (y sus hermanas si el alcance se expande). Devuelve los ids."""
    row = db.get(ElementDesign, design_id)
    if row is None:
        raise LookupError(f"element_design {design_id} no existe")
    row.status = "running"
    row.started_at = _now()
    row.completed_at = None
    db.commit()

    try:
        spec = get_spec(row.element_type)
        ctx = AdapterContext(db=db, row=row, spec=spec)
        adapter = adapter_for(row.element_type, manual=row.manual_input is not None)
        units = adapter.plan(ctx)
        if not units:
            raise AdapterError("El alcance no produjo ninguna unidad de diseño")
    except Exception as exc:  # noqa: BLE001
        row.status = "error"
        row.error = str(exc) if isinstance(exc, (AdapterError, DecodeError, ValueError, LookupError)) else (
            f"{type(exc).__name__}: {exc}\n{traceback.format_exc(limit=8)}"
        )
        row.completed_at = _now()
        db.commit()
        return [row.id]

    original_scope = dict(row.scope or {})
    pairs: list[tuple[ElementDesign, DesignUnit]] = [(row, units[0])]
    for u in units[1:]:
        sib = ElementDesign(id=uuid4(), **{f: getattr(row, f) for f in _COPY_FIELDS})
        sib.label = u.label
        sib.status = "pending"
        sib.scope = {"element_ids": u.element_ids, "expanded_from": original_scope}
        sib.element_ids = u.element_ids
        sib.group_key = u.key
        sib.adapter_notes = []
        db.add(sib)
        pairs.append((sib, u))
    if len(units) > 1:
        row.scope = {"element_ids": units[0].element_ids, "expanded_from": original_scope}
        row.label = units[0].label
    db.commit()

    for r, u in pairs:
        _run_unit(db, r, AdapterContext(db=db, row=r, spec=spec), adapter, u)
        db.commit()
    return [r.id for r, _ in pairs]


@app.task(name=TASK_NAME, bind=True)
def run_element_design(self: Task, design_id: str) -> dict:
    with session_factory()() as db:
        ids = execute_design(db, UUID(design_id))
        rows = [db.get(ElementDesign, i) for i in ids]
        return {"design_id": design_id, "units": [{"id": str(r.id), "status": r.status} for r in rows if r]}
