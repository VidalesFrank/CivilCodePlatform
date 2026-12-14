"""Adapter de columnas → `engine.design.column.ColumnInput` + DemandSet.

Unidad de diseño: un tramo de columna (un frame kind='column' = un piso), como pide el
módulo (methodology/02_columnas.md: un armado por tramo, no por stack).

Mapeo:
    t2_mm (dimensión en x, eje local 3)  ← b_m de la sección ETABS (t2, "Width")
    t3_mm (dimensión en y, eje local 2)  ← h_m de la sección ETABS (t3, "Depth")
    circular                             ← D = t3
    clear_height_mm (ln)                 ← |z_j − z_i| − máxima altura h de las vigas que llegan
                                           al nudo superior (o params.clear_height_m)
    story                                ← nivel del frame
    P                                    ← −P_ETABS (compresión > 0)
    V2, V3, T, M2, M3                    ← sin cambio (ejes locales ETABS; Mx = +M3, My = +M2)
    station_m                            ← estación ETABS (desde el nudo I)

Ángulo de ejes locales θ (properties.local_axis_angle_deg, CSI): el módulo de columnas trabaja
en el plano local 2-3 de la sección, así que geometría y fuerzas NO se giran: t3 sigue el eje 2
y t2 el eje 3 para cualquier θ (sus direcciones globales son e2 = (cosθ, sinθ) y
e3 = (−sinθ, cosθ)). θ solo cambia la orientación en planta (visor, vigas que llegan: los
`beams_m3/beams_m2` de input_overrides deben asignarse por eje LOCAL); se anota en la memoria.

Parámetros: clear_height_m; slenderness (dict SlendernessInput); transverse_type; combos;
seismic_combos; fc_MPa/fy_MPa/fyt_MPa; input_overrides (p. ej. beams_m3, scwb_sum_mnb_m3_kNm).
"""

from __future__ import annotations

from typing import Any

from civilcode_api.models.element import Element

from .requirements import COLUMN as REQ_COLUMN
from .base import (
    AdapterContext,
    AdapterError,
    BuiltInput,
    DesignAdapter,
    DesignUnit,
    build_demand_set,
    demand_json,
    column_clear_height_m,
    level_names,
    load_forces,
    local_axis_angle,
    manual_demands,
    materials_json,
    nodes_by_id,
    register_adapter,
    scope_elements,
    section_dims_m,
    section_of,
    seismic_resolver,
)


class ColumnAdapter(DesignAdapter):
    element_type = "column"
    source = "model"
    description = "Tramos de columna del modelo ETABS (un frame kind='column' por diseño)."
    requirements = REQ_COLUMN
    params_doc = {
        "clear_height_m": "luz libre ln (def. altura del frame − h de la viga más alta en el nudo superior)",
        "slenderness": "SlendernessInput (k2, k3, sway, delta_s…)",
        "transverse_type": "ties | spiral",
        "combos / seismic_combos / fc_MPa / fy_MPa / fyt_MPa / input_overrides": "ver base",
    }

    def plan(self, ctx: AdapterContext) -> list[DesignUnit]:
        cols = scope_elements(ctx, ("column",))
        if not cols:
            raise AdapterError("No hay columnas en el alcance pedido")
        levels = level_names(ctx.db, [c.level_id for c in cols])
        units = []
        for c in cols:
            lv = levels.get(c.level_id) if c.level_id else None
            label = f"{c.tag} · {lv.name}" if lv else c.tag
            units.append(DesignUnit(key=f"column:{c.tag}", label=label, element_ids=[str(c.id)],
                                    data={"element": c, "level": lv.name if lv else ""}))
        return units

    def build(self, ctx: AdapterContext, unit: DesignUnit) -> BuiltInput:
        db, params = ctx.db, ctx.params
        el: Element = unit.data["element"]
        notes: list[str] = []
        sec = section_of(db, el)
        t2, t3, shape = section_dims_m(sec, el)
        mats = materials_json(db, sec, params, notes)

        nodes = nodes_by_id(db, [el.node_i_id, el.node_j_id])
        ni, nj = nodes.get(el.node_i_id), nodes.get(el.node_j_id)
        if ni is None or nj is None:
            raise AdapterError(f"La columna {el.tag} no tiene nodos resueltos")
        if params.get("clear_height_m") is not None:
            ln_m = float(params["clear_height_m"])
        else:
            ln_m, note = column_clear_height_m(db, ctx.revision_id, el)
            notes.append(note)
        if ni.z > nj.z:
            notes.append("Frame dibujado de arriba hacia abajo: estaciones ETABS medidas desde el nudo superior")
        theta = local_axis_angle(el)
        if theta != 0.0:
            notes.append(
                f"Ejes locales girados θ = {theta:g}°: diseño en ejes locales sin girar (t3 ∥ eje 2, t2 ∥ eje 3; "
                "M2/M3/V2/V3 de ETABS tal cual). En planta: eje 2 = (cosθ, sinθ), eje 3 = (−sinθ, cosθ)"
            )

        geometry: dict[str, Any] = {"shape": shape, "clear_height_mm": round(ln_m * 1000.0, 1),
                                    "label": el.tag, "story": unit.data.get("level", "")}
        if shape == "circ":
            geometry["D_mm"] = round(t3 * 1000.0, 1)
        else:
            geometry["t2_mm"] = round(t2 * 1000.0, 1)
            geometry["t3_mm"] = round(t3 * 1000.0, 1)
        data: dict[str, Any] = {"geometry": geometry, "materials": mats}
        if params.get("slenderness"):
            data["slenderness"] = params["slenderness"]
        if params.get("transverse_type"):
            data["transverse_type"] = params["transverse_type"]
        inp = self.decode_input(ctx, data)

        demands = manual_demands(ctx)
        if demands is None:
            is_seismic = seismic_resolver(params, notes, ctx)
            rows = load_forces(db, ctx.revision_id, [el.tag], params.get("combos"))
            if not rows:
                raise AdapterError(
                    f"No hay fuerzas (element_forces) para la columna {el.tag}: importe Element Forces - "
                    "Columns o envíe `demands`."
                )
            demands = build_demand_set(ctx.spec, [
                demand_json(r.combo, r.station_m, is_seismic(r.combo), P=-r.P, V2=r.V2, V3=r.V3, T=r.T,
                            M2=r.M2, M3=r.M3)
                for r in rows
            ])
        return BuiltInput(inp=inp, demands=demands, notes=notes)


register_adapter(ColumnAdapter())
