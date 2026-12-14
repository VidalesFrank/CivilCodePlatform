"""Paquetes de tablas de resultados ETABS por revisión y las tablas que se persisten.

Un paquete = un `.xlsx` exportado de ETABS con una o varias tablas (una hoja por tabla, con el
nombre exacto de ETABS). El worker detecta qué tablas trae (`ResultPackage.tables`) y persiste:

- *Element Forces - Beams / Columns* → `element_forces` (tabla existente; reemplaza las filas
  de los elementos que vienen en el paquete).
- *Pier Forces* → `pier_forces`.
- *Joint Reactions* → `joint_reactions`.
- *Story Drifts*, *Diaphragm Center of Mass Displacements*: se detectan y cuentan (sin persistir
  filas todavía).

Todas las fuerzas se guardan en la convención y unidades de ETABS (kN, kN·m), sin tocar signos:
los adapters de diseño convierten (ver `civilcode_worker.design_adapters`).
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import Float, ForeignKey, Index, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base


class ResultPackage(Base):
    """Un `.xlsx` de resultados ETABS subido a una revisión."""

    __tablename__ = "result_packages"

    building_revision_id: Mapped[UUID] = mapped_column(
        ForeignKey("building_revisions.id", ondelete="CASCADE"), index=True, nullable=False
    )
    uploaded_by_user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    filename: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    file_key: Mapped[str] = mapped_column(String(512), nullable=False)
    # estados: "queued", "importing", "loaded", "invalid"
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="queued")
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    # {"Pier Forces": {"sheet": "Pier Forces", "rows": 480, "status": "loaded", "detail": "…"}, …}
    tables: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)


class PierForce(Base):
    """Fila de la tabla ETABS *Pier Forces* (convención ETABS: P > 0 tracción; ejes locales
    del pier: 1 vertical hacia arriba, 2 horizontal en el plano del muro, 3 normal al plano)."""

    __tablename__ = "pier_forces"
    __table_args__ = (Index("ix_pier_forces_rev_pier", "building_revision_id", "pier"),)

    building_revision_id: Mapped[UUID] = mapped_column(
        ForeignKey("building_revisions.id", ondelete="CASCADE"), index=True, nullable=False
    )
    package_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("result_packages.id", ondelete="SET NULL"), nullable=True
    )
    story: Mapped[str] = mapped_column(String(64), nullable=False)
    pier: Mapped[str] = mapped_column(String(64), nullable=False)
    output_case: Mapped[str] = mapped_column(String(128), nullable=False)
    case_type: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    step_type: Mapped[str] = mapped_column(String(16), nullable=False, default="")
    location: Mapped[str] = mapped_column(String(16), nullable=False)  # "Top" | "Bottom"
    p_kn: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    v2_kn: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    v3_kn: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    t_knm: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    m2_knm: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    m3_knm: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)


class JointReaction(Base):
    """Fila de la tabla ETABS *Joint Reactions*: fuerza que el apoyo ejerce SOBRE la estructura,
    en ejes globales (FX, FY, FZ, MX, MY, MZ; F1…M3 en exportaciones viejas, iguales a los
    globales en nudos sin ejes locales girados)."""

    __tablename__ = "joint_reactions"
    __table_args__ = (Index("ix_joint_reactions_rev_joint", "building_revision_id", "story", "joint_label"),)

    building_revision_id: Mapped[UUID] = mapped_column(
        ForeignKey("building_revisions.id", ondelete="CASCADE"), index=True, nullable=False
    )
    package_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("result_packages.id", ondelete="SET NULL"), nullable=True
    )
    node_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("nodes.id", ondelete="SET NULL"), index=True, nullable=True
    )
    story: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    joint_label: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    unique_name: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    output_case: Mapped[str] = mapped_column(String(128), nullable=False)
    case_type: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    step_type: Mapped[str] = mapped_column(String(16), nullable=False, default="")
    fx_kn: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    fy_kn: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    fz_kn: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    mx_knm: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    my_knm: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    mz_knm: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
