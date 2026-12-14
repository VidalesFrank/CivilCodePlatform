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
Demandas: tabla ETABS «Pier Forces» del paquete de resultados (`pier_forces`, filas Top/Bottom
por piso y combinación) si existe; si no, `demands` de la petición. Conversión ETABS → motor:
    P      ← −P_ETABS (ETABS: tracción > 0; motor: compresión > 0)
    V2, V3, T, M2, M3 ← sin cambio
    story  ← Story de ETABS (= nombre del nivel); location ← "top" | "bottom"
    station_m ← 0 en Bottom, altura del piso en Top
    combo  ← Output Case (+ " (Max)"/" (Min)" en envolventes, como las demás tablas)
Ejes locales de un pier en ETABS (Shear Wall Design Manual / CSI Analysis Reference): 1 vertical
hacia arriba, 2 horizontal en el plano del pier (orientado por el «axis angle» del pier) y
3 = 1 × 2 normal al plano. Las fuerzas del pier son resultantes de sección con la misma
convención que las de un frame (acciones sobre la cara positiva, la de abajo de la parte de
arriba): +M3 comprime el extremo del pier en la dirección +2. El motor (wall/inputs.py) usa
«M3 > 0 comprime el extremo pos» con pos = extremo +2 (D) ⇒ M3 sin cambio. En muros rectangulares
simétricos el signo de M3 y V2 no cambia el diseño; en muros con aletas use `input` y verifique.

Parámetros: delta_u_m (δu de diseño en el tope, requerido por el método de deformaciones),
eb_method (displacement | stress | both), fc_MPa / fy_MPa, input_overrides.
"""

from __future__ import annotations

import math
from collections import defaultdict
from typing import Any

from sqlalchemy import select

from civilcode_api.models.element import Element
from civilcode_api.models.results import PierForce
from civilcode_api.models.section import Section
from civilcode_api.models.structure import Node

from .requirements import WALL as REQ_WALL
from .base import (
    AdapterContext,
    AdapterError,
    BuiltInput,
    DesignAdapter,
    DesignUnit,
    build_demand_set,
    combo_key,
    demand_json,
    level_names,
    manual_demands,
    materials_json,
    register_adapter,
    scope_elements,
    seismic_resolver,
)


class WallAdapter(DesignAdapter):
    element_type = "wall"
    source = "model"
    description = "Piers de muro del modelo ETABS (shells kind='wall' agrupadas por etiqueta de pier)."
    requirements = REQ_WALL
    params_doc = {
        "delta_u_m": "desplazamiento de diseño en el tope del muro (m), método de deformaciones C.21.9.6.2",
        "eb_method": "displacement | stress | both (def. both)",
        "fc_MPa / fy_MPa": "materiales (las shells no traen material: f'c de params.fc_MPa o heredado del proyecto)",
        "input_overrides": "fusión sobre el JSON de WallDesignInput",
        "combos / seismic_combos": "combinaciones de Pier Forces a usar / sísmicas (def. clasificación del .e2k)",
        "(body) demands": "WallDemand[] con story/location; reemplaza a Pier Forces",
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
            demands = self._pier_demands(ctx, unit.data["pier"], sections, notes)
        return BuiltInput(inp=inp, demands=demands, notes=notes)

    def _pier_demands(self, ctx: AdapterContext, pier: str, sections: list[dict[str, Any]], notes: list[str]):
        """Pier Forces (convención ETABS) → WallDemand (convención del motor). Ver docstring."""
        params = ctx.params
        rows = list(ctx.db.execute(
            select(PierForce).where(PierForce.building_revision_id == ctx.revision_id, PierForce.pier == pier)
            .order_by(PierForce.story, PierForce.output_case, PierForce.step_type, PierForce.location)
        ).scalars())
        if not rows:
            raise AdapterError(
                f"Pier {pier}: no hay fuerzas de pier. Suba un paquete de resultados con la tabla «Pier Forces» "
                "de ETABS o envíe `demands` como WallDemand con story y location (P > 0 compresión)."
            )
        wanted = set(params.get("combos") or []) or None
        height = {s["story"]: s["z_top_m"] - s["z_bot_m"] for s in sections}
        is_seismic = seismic_resolver(params, notes, ctx)
        out, skipped = [], set()
        for r in rows:
            key = combo_key(r.output_case, r.step_type)
            if wanted is not None and key not in wanted and r.output_case not in wanted:
                continue
            if r.story not in height:
                skipped.add(r.story)
                continue
            loc = "top" if r.location.strip().lower().startswith("t") else "bottom"
            out.append(demand_json(key, height[r.story] if loc == "top" else 0.0, is_seismic(key),
                                   P=-r.p_kn, V2=r.v2_kn, V3=r.v3_kn, T=r.t_knm, M2=r.m2_knm, M3=r.m3_knm,
                                   story=r.story, location=loc))
        if skipped:
            notes.append(f"Pier {pier}: Pier Forces de pisos sin shells del pier ignoradas: {sorted(skipped)}")
        if not out:
            raise AdapterError(f"Pier {pier}: ninguna fila de Pier Forces coincide con las combinaciones pedidas")
        notes.append(f"Demandas de Pier Forces ({len(out)} filas): P = −P_ETABS; V2, V3, T, M2, M3 sin cambio")
        return build_demand_set(ctx.spec, out)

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
