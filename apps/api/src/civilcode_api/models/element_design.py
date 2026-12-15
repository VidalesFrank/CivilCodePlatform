from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, Index, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base


class ElementDesign(Base):
    """Diseño genérico de un elemento (Fase 3): una fila = una llamada a un módulo del motor.

    El worker solo orquesta: adapter(element_type) arma la entrada del módulo
    `engine.design.registry.get(element_type)` desde la BD (o desde `manual_input`),
    llama `design()` o `check()` y persiste el `DesignResult` serializado en `result`.

    - `scope`: lo que pidió el usuario ({"element_ids": [...]} o {"level_id": ...}). Si el
      adapter lo expande en varias unidades (p. ej. varias vigas continuas de un nivel), la
      fila original toma la primera y se crean filas hermanas con el mismo `batch_id`.
    - `element_ids` / `group_key`: la unidad concreta diseñada (vigas de un eje, un tramo de
      columna, un pier, la columna de una zapata).
    - `options`: `engine.design.DesignOptions` (sin `dissipation`, que va en su columna).
    - `params`: parámetros del adapter (combinaciones, materiales, suelo…).
    - `manual_input` / `manual_demands`: entrada del módulo en JSON (tipos sin adapter de modelo,
      o para forzar la entrada en tipos con adapter). Convención del motor.
    - `provided_reinforcement`: si existe, se ejecuta `check()` en vez de `design()`.
    - `settings_snapshot`: herencia de los datos base del proyecto (services.design_settings):
      datos del proyecto usados, la solicitud original y el origen de cada campo heredado.
    - `input` / `demands`: lo que efectivamente recibió el módulo (trazabilidad / memoria).
    - `result`: `DesignResult` serializado (checks, governing, reinforcement, warnings, trace).
    """

    __tablename__ = "element_designs"
    __table_args__ = (
        Index("ix_element_designs_project_type", "project_id", "element_type"),
    )

    project_id: Mapped[UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True, nullable=False
    )
    building_revision_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("building_revisions.id", ondelete="CASCADE"), index=True, nullable=True
    )
    created_by_user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    batch_id: Mapped[UUID] = mapped_column(nullable=False, index=True)

    element_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    label: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    mode: Mapped[str] = mapped_column(String(16), nullable=False, default="design")  # design | check
    dissipation: Mapped[str] = mapped_column(String(8), nullable=False, default="DES")

    scope: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    element_ids: Mapped[list[Any]] = mapped_column(JSONB, nullable=False, default=list)
    group_key: Mapped[str | None] = mapped_column(String(128), nullable=True)

    options: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    params: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    manual_input: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    manual_demands: Mapped[list[Any] | None] = mapped_column(JSONB, nullable=True)
    provided_reinforcement: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    settings_snapshot: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)

    input: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    demands: Mapped[list[Any] | None] = mapped_column(JSONB, nullable=True)

    # pending | running | ok | warn | fail | error
    status: Mapped[str] = mapped_column(String(32), nullable=False, index=True, default="pending")
    result: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    adapter_notes: Mapped[list[Any]] = mapped_column(JSONB, nullable=False, default=list)

    module_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    module_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    module_code: Mapped[str | None] = mapped_column(String(32), nullable=True)
    task_id: Mapped[str | None] = mapped_column(String(64), nullable=True)

    # Tags de REVISIÓN (mode="check"): confiabilidad del refuerzo capturado y origen.
    # Null en el flujo de diseño. "confianza" replica el score ARCO (plugin JSON v1.0).
    # "fuente": manual (formulario) | import (plantilla) | plano (extracción futura).
    confianza: Mapped[str | None] = mapped_column(String(16), nullable=True)
    fuente: Mapped[str | None] = mapped_column(String(16), nullable=True)
    plano_ref: Mapped[str | None] = mapped_column(String(128), nullable=True)

    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
