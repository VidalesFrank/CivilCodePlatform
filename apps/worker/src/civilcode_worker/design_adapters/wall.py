"""Adapter de muros estructurales → `engine.design.wall.WallDesignInput` + DemandSet.

Unidad de diseño: un pier de ETABS (todas las shells kind='wall' con la misma etiqueta
`properties.pier`, en todos los pisos). Muros rectangulares (sin aletas): si un pier tiene
shells no colineales en un piso, use `input` (con `flange_neg/pos`).

Mapeo por piso (una `WallSection` por nivel, de abajo hacia arriba):
    tw_mm          ← thickness_m de la sección de muro ETABS (máximo de las shells del piso)
    lw_mm          ← extensión en planta de los nudos de las shells del piso (máxima distancia
                     horizontal entre nudos)
    z_bot/z_top    ← z mínima / máxima de esos nudos
    story          ← nombre del nivel
    hw_m           ← altura TOTAL del pier (z_top máx − z_bot mín), no la del piso (corrige el
                     bug del worker viejo: αc con hw de un piso)
Demandas: el import actual no trae "Pier Forces" de ETABS ⇒ se toman de `demands` (lista de
`WallDemand` con `story` y `location` top/bottom, convención del motor: P > 0 compresión,
M3 > 0 comprime el extremo `pos` = extremo D/derecho del pier ETABS). Pendiente: importar
"Pier Forces" (Top/Bottom por piso) y convertirlas aquí con P = −P_ETABS.

Parámetros: delta_u_m (δu de diseño en el tope, requerido por el método de deformaciones),
eb_method (displacement | stress | both), fc_MPa / fy_MPa, input_overrides.
"""

from __future__ import annotations

import math
from collections import defaultdict
from typing import Any

from sqlalchemy import select

from civilcode_api.models.element import Element
from civilcode_api.models.section import Section
from civilcode_api.models.structure import Node

from .base import (
    AdapterContext,
    AdapterError,
    BuiltInput,
    DesignAdapter,
    DesignUnit,
    level_names,
    manual_demands,
    materials_json,
    register_adapter,
    scope_elements,
)


class WallAdapter(DesignAdapter):
    element_type = "wall"
    source = "model"
    description = "Piers de muro del modelo ETABS (shells kind='wall' agrupadas por etiqueta de pier)."
    params_doc = {
        "delta_u_m": "desplazamiento de diseño en el tope del muro (m), método de deformaciones C.21.9.6.2",
        "eb_method": "displacement | stress | both (def. both)",
        "fc_MPa / fy_MPa": "materiales (f'c obligatorio: las shells no traen material)",
        "input_overrides": "fusión sobre el JSON de WallDesignInput",
        "(body) demands": "WallDemand[] con story/location; obligatorio mientras no se importen Pier Forces",
    }

    def plan(self, ctx: AdapterContext) -> list[DesignUnit]:
        shells = scope_elements(ctx, ("wall",))
        if not shells:
            raise AdapterError("No hay muros (shells kind='wall') en el alcance pedido")
        piers = sorted({str((s.properties or {}).get("pier") or "") for s in shells})
        if "" in piers:
            raise AdapterError(
                "Hay shells de muro sin etiqueta de pier: asigne piers en ETABS o use `input` manual"
            )
        # El pier completo (todos los pisos), aunque el alcance sea un nivel.
        all_walls = list(ctx.db.execute(
            select(Element).where(Element.building_revision_id == ctx.revision_id, Element.kind == "wall")
        ).scalars())
        units = []
        for p in piers:
            members = [w for w in all_walls if str((w.properties or {}).get("pier") or "") == p]
            units.append(DesignUnit(key=f"wall:{p}", label=f"Pier {p}", element_ids=[str(w.id) for w in members],
                                    data={"pier": p, "shells": members}))
        return units

    def build(self, ctx: AdapterContext, unit: DesignUnit) -> BuiltInput:
        db, params = ctx.db, ctx.params
        notes: list[str] = []
        shells: list[Element] = unit.data["shells"]
        tags = {str(j) for s in shells for j in (s.properties or {}).get("joints") or []}
        nodes = {n.tag: n for n in db.execute(
            select(Node).where(Node.building_revision_id == ctx.revision_id, Node.tag.in_(tags))
        ).scalars()} if tags else {}
        levels = level_names(db, [s.level_id for s in shells])

        by_level: dict[Any, list[Element]] = defaultdict(list)
        for s in shells:
            by_level[s.level_id].append(s)
        sections = []
        for lid, group in by_level.items():
            pts = [nodes[str(j)] for s in group for j in (s.properties or {}).get("joints") or [] if str(j) in nodes]
            if len(pts) < 2:
                raise AdapterError(f"{unit.label}: shells sin nudos resueltos en el nivel {lid}")
            lw = max(math.dist((a.x, a.y), (b.x, b.y)) for a in pts for b in pts)
            tw = max(float((s.properties or {}).get("thickness_m") or 0.0) for s in group)
            if tw <= 0:
                tw = self._thickness_from_section(db, ctx, group)
            if tw <= 0:
                raise AdapterError(f"{unit.label}: espesor de muro desconocido (thickness_m)")
            self._check_collinear(unit.label, pts, notes)
            lv = levels.get(lid)
            sections.append({
                "story": lv.name if lv else str(lid),
                "z_bot_m": round(min(p.z for p in pts), 4),
                "z_top_m": round(max(p.z for p in pts), 4),
                "tw_mm": round(tw * 1000.0, 1),
                "lw_mm": round(lw * 1000.0, 1),
            })
        sections.sort(key=lambda s: s["z_bot_m"])
        hw = sections[-1]["z_top_m"] - sections[0]["z_bot_m"]
        mats = materials_json(db, None, params, notes)
        data: dict[str, Any] = {"label": unit.data["pier"], "sections": sections, "materials": mats,
                                "hw_m": round(hw, 4)}
        if params.get("delta_u_m") is not None:
            data["delta_u_m"] = float(params["delta_u_m"])
        if params.get("eb_method"):
            data["eb_method"] = params["eb_method"]
        inp = self.decode_input(ctx, data)

        demands = manual_demands(ctx)
        if demands is None:
            raise AdapterError(
                f"{unit.label}: el modelo no tiene fuerzas de pier (Pier Forces no se importan aún); envíe "
                "`demands` como WallDemand con story y location (P > 0 compresión)."
            )
        return BuiltInput(inp=inp, demands=demands, notes=notes)

    @staticmethod
    def _thickness_from_section(db, ctx: AdapterContext, group: list[Element]) -> float:
        names = {str((s.properties or {}).get("section") or "") for s in group} - {""}
        if not names:
            return 0.0
        for sec in db.execute(select(Section).where(Section.building_revision_id == ctx.revision_id,
                                                    Section.name.in_(names))).scalars():
            t = (sec.params or {}).get("thickness_m")
            if t:
                return float(t)
        return 0.0

    @staticmethod
    def _check_collinear(label: str, pts: list[Node], notes: list[str]) -> None:
        a, b = max(((p, q) for p in pts for q in pts), key=lambda pq: math.dist((pq[0].x, pq[0].y), (pq[1].x, pq[1].y)))
        L = math.dist((a.x, a.y), (b.x, b.y))
        if L <= 0:
            return
        off = max(abs((b.x - a.x) * (a.y - p.y) - (a.x - p.x) * (b.y - a.y)) / L for p in pts)
        if off > 0.05:
            raise AdapterError(
                f"{label}: el pier no es recto en planta (desvío {off:.2f} m): muros T/L/C requieren "
                "`input` con aletas (flange_neg / flange_pos)"
            )


register_adapter(WallAdapter())
