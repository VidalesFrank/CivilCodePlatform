from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field

Dissipation = Literal["DES", "DMO", "DMI"]
Confianza = Literal["baja", "normal", "alta"]
Fuente = Literal["manual", "import", "plano"]


class CreateElementDesignRequest(BaseModel):
    """Crea un diseño genérico (POST /projects/{id}/element-designs).

    - Tipos con adapter de modelo (beam, column, wall, footing): `building_revision_id` +
      alcance (`element_ids` o `level_id`; vacío = toda la revisión). El worker puede expandir
      el alcance en varias filas (mismo `batch_id`).
    - Cualquier tipo: `input` (JSON de la clase de entrada del motor, ver GET /design-types)
      + `demands` (convención del motor: P > 0 compresión) ⇒ entrada manual.
    - `reinforcement`: si viene, se verifica ese refuerzo (`check`) en vez de diseñar.
    - Datos base del proyecto (`inherit_project_settings`, por defecto sí): `dissipation`, `options`,
      `params` e `input` se completan con los datos base (GET /projects/{id}/design-settings); lo que
      venga en la solicitud gana. La fila guarda lo resuelto y `settings_snapshot` (origen de cada campo).
    """

    element_type: str = Field(min_length=1, max_length=32)
    building_revision_id: UUID | None = None
    element_ids: list[UUID] = Field(default_factory=list)
    level_id: UUID | None = None
    label: str = Field(default="", max_length=128)
    dissipation: Dissipation | None = Field(
        default=None, description="Por defecto: la de los datos base del proyecto; si no hay, DES"
    )
    inherit_project_settings: bool = Field(default=True, description="Completar con los datos base del proyecto")
    options: dict[str, Any] = Field(
        default_factory=dict,
        description="engine.design.DesignOptions sin dissipation: umbral_cd, allowed_bars, clear_cover_mm, "
        "aggregate_max_mm, company",
    )
    params: dict[str, Any] = Field(
        default_factory=dict,
        description="Parámetros del adapter (combos, seismic_combos, fc_MPa, gravity_combo, soil, "
        "input_overrides…); ver GET /design-types/{type}",
    )
    input: dict[str, Any] | None = None
    demands: list[dict[str, Any]] | None = None
    reinforcement: dict[str, Any] | None = None
    # Tags de revisión: sólo relevantes cuando se envía `reinforcement` (modo check).
    confianza: Confianza | None = Field(
        default=None,
        description="Confiabilidad del refuerzo capturado del plano (baja/normal/alta). "
                    "Sólo usado si viene `reinforcement`.",
    )
    fuente: Fuente | None = Field(
        default=None,
        description="Origen del refuerzo: manual (formulario), import (plantilla CSV/JSON), "
                    "plano (extracción desde PDF/imagen). Sólo usado si viene `reinforcement`.",
    )
    plano_ref: str | None = Field(
        default=None, max_length=128,
        description="Referencia del plano as-built (nombre, código o hipervínculo). Trazabilidad.",
    )
    run: bool = Field(default=True, description="Encolar el diseño de inmediato")


class RerunElementDesignRequest(BaseModel):
    """Re-ejecuta un diseño; los campos presentes reemplazan los de la solicitud original.

    Si el diseño hereda datos base, se vuelven a fusionar con los datos base ACTUALES del proyecto
    (`refresh_project_settings`=true) o con la copia guardada al crearlo (false).
    """

    dissipation: Dissipation | None = None
    options: dict[str, Any] | None = None
    params: dict[str, Any] | None = None
    input: dict[str, Any] | None = None
    demands: list[dict[str, Any]] | None = None
    reinforcement: dict[str, Any] | None = None
    clear_reinforcement: bool = False
    refresh_project_settings: bool = True
    confianza: Confianza | None = None
    fuente: Fuente | None = None
    plano_ref: str | None = Field(default=None, max_length=128)


class ElementDesignSummary(BaseModel):
    id: UUID
    batch_id: UUID
    project_id: UUID
    building_revision_id: UUID | None
    element_type: str
    label: str
    group_key: str | None
    element_ids: list[Any]
    mode: str
    dissipation: str
    status: str
    governing: dict[str, Any] | None = None
    n_checks: int = 0
    n_failed: int = 0
    n_warnings: int = 0
    module_version: str | None
    error: str | None
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime
    # Tags de revisión (null en diseño).
    confianza: Confianza | None = None
    fuente: Fuente | None = None
    plano_ref: str | None = None


class ElementDesignPublic(ElementDesignSummary):
    created_by_user_id: UUID
    scope: dict[str, Any]
    options: dict[str, Any]
    params: dict[str, Any]
    manual_input: dict[str, Any] | None
    manual_demands: list[Any] | None
    provided_reinforcement: dict[str, Any] | None
    input: dict[str, Any] | None
    demands: list[Any] | None
    result: dict[str, Any] | None
    adapter_notes: list[Any]
    module_name: str | None
    module_code: str | None
    task_id: str | None
    settings_snapshot: dict[str, Any] | None = None


class CreateElementDesignResponse(BaseModel):
    batch_id: UUID
    designs: list[ElementDesignSummary]
    task_id: str | None = None


class DesignTypeSummary(BaseModel):
    element_type: str
    code: str
    module_version: str
    module: str
    source: Literal["model", "manual"]
    description: str = ""
    demands_required: bool
    input_variants: list[str]
    reinforcement_variants: list[str]
    params: dict[str, str] = Field(default_factory=dict)
    # Datos y tablas ETABS que necesita el tipo (id, kind, label, etabs_tables, required, how_to…)
    requirements: list[dict[str, Any]] = Field(default_factory=list)


class DesignTypeDetail(DesignTypeSummary):
    input_schema: dict[str, Any]
    reinforcement_schema: dict[str, Any]
    demand_schema: dict[str, Any]
    options_schema: dict[str, Any]
