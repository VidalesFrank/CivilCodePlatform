"""Adapter de vigas de pórtico → `engine.design.beam.BeamInput` + DemandSet.

Unidad de diseño: una viga continua (cadena de frames colineales, `engine.building.beam_grouping`).

Mapeo:
    b_m, h_m          ← t2 (b_m) y t3 (h_m) de la sección ETABS (todos los frames iguales)
    materials         ← f'c del material ETABS (o params.fc_MPa); fy params.fy_MPa o 420
    apoyos            ← en cada nudo de la cadena: columna (COLUMN, c1/c2 = proyección de su
                        sección sobre el eje de la viga d y su normal n en planta, con los ejes
                        locales de la columna girados θ = local_axis_angle_deg (CSI: t3 ∥ eje 2
                        = (cosθ, sinθ), t2 ∥ eje 3 = (−sinθ, cosθ)):
                            c1 = |d·e2|·t3 + |d·e3|·t2,   c2 = |n·e2|·t3 + |n·e3|·t2
                        θ = 0 y viga en X ⇒ c1 = t3, c2 = t2; θ = 90 ⇒ c1 = t2, c2 = t3),
                        muro (WALL, c1 desconocido), otra viga
                        que llega al nudo (BEAM, c1 = su b), extremo sin nada (FREE). Un nudo
                        interior sin columna/muro/viga no es apoyo (el vano continúa).
    vanos             ← entre apoyos consecutivos; caras = posición del nudo ∓ c1/2
    station_m         ← eje único de la viga: offset del frame + estación ETABS (si el frame
                        está recorrido al revés: offset + L − estación)
    M3                ← sin cambio (ETABS: M3 > 0 tracciona la fibra inferior; no depende del
                        sentido I→J del frame)
    V2, V3, T, M2     ← cambian de signo en frames recorridos al revés (eje 1 invertido)
    P                 ← −P_ETABS (compresión > 0)
    θ de la viga      ← local_axis_angle_deg del frame: 0 (eje 2 hacia arriba) o 180 (eje 2 hacia
                        abajo: M3, V2, M2, V3 cambian de signo; b/h no cambian). 90/270 u otro
                        ⇒ AdapterError (la sección quedaría "acostada": use `input`).

Parámetros: gravity_combo (combinación gravitacional asociada al sismo, p. ej. "1.2D+1.0L")
o wu_kN_m — obligatorio en DES/DMO para el cortante por capacidad (el motor no lo supone);
lateral_system (bool, def. True); combos; seismic_combos; fc_MPa/fy_MPa/fyt_MPa; input_overrides.
"""

from __future__ import annotations

import math
from typing import Any

from sqlalchemy import select

from civilcode_api.models.element import Element
from civilcode_worker.services.beam_grouper import group_beams
from engine.building.local_axes import column_plan_axes, is_orthogonal

from .requirements import BEAM as REQ_BEAM
from .base import (
    AdapterContext,
    AdapterError,
    BuiltInput,
    DesignAdapter,
    DesignUnit,
    build_demand_set,
    demand_json,
    elements_at_nodes,
    local_axis_angle,
    load_forces,
    manual_demands,
    materials_json,
    nodes_by_id,
    register_adapter,
    scope_elements,
    section_dims_m,
    section_of,
    seismic_resolver,
)


class BeamAdapter(DesignAdapter):
    element_type = "beam"
    source = "model"
    description = "Vigas continuas del modelo ETABS (frames kind='beam' agrupados por colinealidad)."
    requirements = REQ_BEAM
    params_doc = {
        "gravity_combo": "combinación gravitacional para el cortante por capacidad (DES/DMO)",
        "wu_kN_m": "alternativa: carga uniforme mayorada (kN/m) para el cortante por capacidad",
        "lateral_system": "la viga hace parte del sistema de resistencia sísmica (def. true)",
        "combos": "combinaciones a usar (def. todas las importadas)",
        "seismic_combos": "combinaciones sísmicas (def. inferidas del nombre)",
        "fc_MPa / fy_MPa / fyt_MPa": "materiales (fy y f'c por defecto heredables de los datos base del proyecto)",
        "input_overrides": "fusión sobre el JSON de BeamInput",
    }

    def plan(self, ctx: AdapterContext) -> list[DesignUnit]:
        beams = scope_elements(ctx, ("beam",))
        if not beams:
            raise AdapterError("No hay vigas en el alcance pedido")
        groups = group_beams(ctx.db, [e.id for e in beams])
        if not groups:
            raise AdapterError("Las vigas del alcance no tienen nodos resueltos (no se pudieron agrupar)")
        units = []
        for g in groups:
            tags = [eg.tag for eg in g.elements]
            label = tags[0] if len(tags) == 1 else f"{tags[0]}…{tags[-1]} ({len(tags)} frames)"
            units.append(DesignUnit(key="beam:" + "-".join(tags), label=label,
                                    element_ids=[str(eg.element_id) for eg in g.elements], data={"group": g}))
        return units

    # ------------------------------------------------------------------ build
    def build(self, ctx: AdapterContext, unit: DesignUnit) -> BuiltInput:
        db, params = ctx.db, ctx.params
        rev = ctx.revision_id
        g = unit.data["group"]
        notes: list[str] = []
        els = {e.id: e for e in db.execute(select(Element).where(Element.id.in_([eg.element_id for eg in g.elements]))).scalars()}

        # sección única
        dims = set()
        sec0 = None
        for eg in g.elements:
            el = els[eg.element_id]
            sec = section_of(db, el)
            sec0 = sec0 or sec
            b, h, _ = section_dims_m(sec, el)
            dims.add((round(b, 4), round(h, 4)))
        if len(dims) > 1:
            raise AdapterError(
                f"La viga {unit.label} cambia de sección {sorted(dims)}: el módulo diseña una sección "
                "por viga continua; diseñe los tramos por separado o use `input`."
            )
        b_m, h_m = dims.pop()
        flipped_axes = []
        for eg in g.elements:
            th = local_axis_angle(els[eg.element_id])
            if th not in (0.0, 180.0):
                raise AdapterError(
                    f"La viga {eg.tag} tiene ejes locales girados θ = {th:g}°: el módulo supone el eje 2 vertical "
                    "(θ = 0 o 180); diseñe con `input`."
                )
            if th == 180.0:
                flipped_axes.append(eg.tag)
        if flipped_axes:
            notes.append(f"Vigas con θ = 180° (eje 2 hacia abajo): M3, V2, M2, V3 con signo invertido en {flipped_axes}")
        mats = materials_json(db, sec0, params, notes)

        # nudos de la cadena en orden, con su posición sobre el eje del grupo
        chain: list[tuple[Any, float]] = []
        for k, eg in enumerate(g.elements):
            el = els[eg.element_id]
            start, end = (el.node_j_id, el.node_i_id) if eg.flipped else (el.node_i_id, el.node_j_id)
            if k == 0:
                chain.append((start, eg.offset_m))
            chain.append((end, eg.offset_m + eg.length_m))
        own_ids = set(els)
        dx, dy = g.direction[0], g.direction[1]
        node_ids = [n for n, _ in chain]
        at_nodes = [e for e in elements_at_nodes(db, rev, node_ids, ("beam", "column")) if e.id not in own_ids]
        wall_nodes = self._wall_node_tags(ctx)
        nodes = nodes_by_id(db, node_ids)

        supports: list[tuple[float, dict[str, Any], float]] = []  # (pos, Support JSON, c1_m)
        for idx, (nid, pos) in enumerate(chain):
            is_end = idx in (0, len(chain) - 1)
            cols = [e for e in at_nodes if e.kind == "column" and nid in (e.node_i_id, e.node_j_id)]
            other_beams = [e for e in at_nodes if e.kind == "beam" and nid in (e.node_i_id, e.node_j_id)]
            node = nodes.get(nid)
            if cols:
                t2, t3, shape = section_dims_m(section_of(db, cols[0]), cols[0])
                if shape == "circ":
                    c1 = c2 = t3
                else:
                    theta = local_axis_angle(cols[0])
                    c1, c2 = self._column_c1_c2(t2, t3, theta, dx, dy)
                    if theta != 0.0:
                        notes.append(
                            f"Apoyo en la columna {cols[0].tag} con ejes locales girados θ = {theta:g}°: "
                            f"c1 = {c1:.3f} m, c2 = {c2:.3f} m"
                            + ("" if is_orthogonal(theta) else " (proyección de la sección girada sobre el eje de la viga)")
                        )
                supports.append((pos, {"kind": "column", "c1_mm": round(c1 * 1000, 1), "c2_mm": round(c2 * 1000, 1)}, c1))
            elif node is not None and node.tag in wall_nodes:
                supports.append((pos, {"kind": "wall"}, 0.0))
                notes.append(f"Apoyo en muro en el nudo {node.tag}: cara tomada en el eje del nudo (c1 desconocido)")
            elif other_beams:
                bb, _, _ = section_dims_m(section_of(db, other_beams[0]), other_beams[0])
                supports.append((pos, {"kind": "beam", "c1_mm": round(bb * 1000, 1)}, bb))
            elif is_end:
                supports.append((pos, {"kind": "free"}, 0.0))
        if len(supports) < 2:
            raise AdapterError(f"La viga {unit.label} no tiene dos apoyos identificables")

        tag_ranges = [(eg.offset_m, eg.offset_m + eg.length_m, eg.tag) for eg in g.elements]
        spans = []
        for k, ((pa, sa, ca), (pb, sb, cb)) in enumerate(zip(supports, supports[1:], strict=False)):
            fi = pa + (ca / 2.0 if sa["kind"] != "free" else 0.0)
            fj = pb - (cb / 2.0 if sb["kind"] != "free" else 0.0)
            tags = [t for a, z, t in tag_ranges if z > pa + 1e-6 and a < pb - 1e-6]
            span: dict[str, Any] = {"id": "-".join(tags) or f"V{k + 1}", "face_i_m": round(fi, 4), "face_j_m": round(fj, 4)}
            if params.get("gravity_combo"):
                span["gravity_combo"] = params["gravity_combo"]
            elif params.get("wu_kN_m") is not None:
                span["wu_kN_m"] = float(params["wu_kN_m"])
            spans.append(span)

        data = {
            "b_m": b_m,
            "h_m": h_m,
            "materials": mats,
            "spans": spans,
            "supports": [s for _, s, _ in supports],
            "lateral_system": bool(params.get("lateral_system", True)),
            "name": unit.label,
        }
        inp = self.decode_input(ctx, data)

        demands = manual_demands(ctx)
        if demands is None:
            demands = self._demands(ctx, g, notes)
        return BuiltInput(inp=inp, demands=demands, notes=notes)

    @staticmethod
    def _column_c1_c2(t2: float, t3: float, theta: float, dx: float, dy: float) -> tuple[float, float]:
        """c1 (a lo largo de la viga) y c2 (transversal) de una columna rectangular girada θ."""
        (e2x, e2y), (e3x, e3y) = column_plan_axes(theta)
        c1 = abs(dx * e2x + dy * e2y) * t3 + abs(dx * e3x + dy * e3y) * t2
        c2 = abs(-dy * e2x + dx * e2y) * t3 + abs(-dy * e3x + dx * e3y) * t2
        return c1, c2

    def _wall_node_tags(self, ctx: AdapterContext) -> set[str]:
        rows = ctx.db.execute(
            select(Element.properties).where(Element.building_revision_id == ctx.revision_id, Element.kind == "wall")
        ).scalars()
        out: set[str] = set()
        for p in rows:
            out.update(str(j) for j in (p or {}).get("joints") or [])
        return out

    def _demands(self, ctx: AdapterContext, g: Any, notes: list[str]):
        params = ctx.params
        is_seismic = seismic_resolver(params, notes, ctx)
        rows = load_forces(ctx.db, ctx.revision_id, [eg.tag for eg in g.elements], params.get("combos"))
        if not rows:
            raise AdapterError(
                "No hay fuerzas (element_forces) para estas vigas y combinaciones: importe el XLSX de "
                "Element Forces o envíe `demands`."
            )
        by_tag = {eg.tag: eg for eg in g.elements}
        theta_by_tag = {
            e.tag: local_axis_angle(e)
            for e in ctx.db.execute(select(Element).where(Element.id.in_([eg.element_id for eg in g.elements]))).scalars()
        }
        out = []
        for r in rows:
            eg = by_tag[r.tag]
            sgn = -1.0 if eg.flipped else 1.0
            rot = -1.0 if theta_by_tag.get(r.tag, 0.0) == 180.0 else 1.0  # eje 2 hacia abajo
            s = eg.offset_m + (max(0.0, eg.length_m - r.station_m) if eg.flipped else r.station_m)
            out.append(demand_json(r.combo, s, is_seismic(r.combo), P=-r.P, V2=sgn * rot * r.V2,
                                   V3=sgn * rot * r.V3, T=sgn * r.T, M2=sgn * rot * r.M2, M3=rot * r.M3))
        if any(math.isnan(d["M3"]) for d in out):
            raise AdapterError("Fuerzas con NaN en element_forces")
        return build_demand_set(ctx.spec, out)


register_adapter(BeamAdapter())
