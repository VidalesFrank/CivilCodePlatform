"""Adapter de zapatas aisladas → `engine.design.footing.FootingInput` + DemandSet.

Unidad de diseño: una columna de base (frame kind='column' cuyo nudo inferior no recibe
otra columna). El alcance puede ser `element_ids` de columnas o `level_id`; vacío = todas
las columnas de base de la revisión.

Mapeo:
    column.cx_m / cy_m   ← t2 (b_m, eje local 2 = X global) / t3 (h_m, eje local 3 = Y global)
                           de la sección; circular: cx = D = t3
    column.clear_height_m ← luz libre de la columna de base (misma regla que el adapter de
                           columnas): ubica el empalme dovela–columna en DES/DMO
    Demandas             ← fuerzas internas de la columna en la estación de la base (estación
                           mínima; el frame debe ir de abajo hacia arriba). Son las acciones de
                           la columna SOBRE la zapata (cara positiva del corte, ejes locales):
                           P_motor = −P_ETABS (compresión > 0)
                           M2 (Mx, alrededor de X) = M2_ETABS;  M3 (My, alrededor de Y) = M3_ETABS
                           V2 (Vx) = V2_ETABS;  V3 (Vy) = V3_ETABS
                           Supone ejes locales por defecto de ETABS para columnas (ángulo 0:
                           1 = +Z, 2 = +X, 3 = +Y). El motor aplica ey = −Mx/P, ex = +My/P.
    soil, Df_m, service_combos, factored_combos ← params (obligatorios: el modelo no los trae)

Parámetros: soil {q_adm_static_kPa, gamma_kN_m3, q_adm_seismic_kPa?, q_adm_is_net?, mu_base?},
Df_m, service_combos, factored_combos, seismic_combos, Aa, constraints, fc_MPa / fy_MPa,
input_overrides.
"""

from __future__ import annotations

from typing import Any

from civilcode_api.models.element import Element

from .base import (
    AdapterContext,
    AdapterError,
    BuiltInput,
    DesignAdapter,
    DesignUnit,
    build_demand_set,
    column_clear_height_m,
    demand_json,
    elements_at_nodes,
    level_names,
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

_REQUIRED = ("soil", "Df_m", "service_combos", "factored_combos")


class FootingAdapter(DesignAdapter):
    element_type = "footing"
    source = "model"
    description = "Zapatas aisladas bajo las columnas de base del modelo ETABS."
    params_doc = {
        "soil": "SoilParams {q_adm_static_kPa, gamma_kN_m3, q_adm_seismic_kPa, q_adm_is_net, mu_base}",
        "Df_m": "profundidad de desplante (m)",
        "service_combos": "combinaciones de servicio (suelo)",
        "factored_combos": "combinaciones mayoradas (diseño estructural)",
        "seismic_combos": "cuáles de las de servicio son sísmicas (def. por nombre)",
        "Aa": "coeficiente de aceleración (fuerza de vigas de amarre)",
        "constraints": "PlanConstraints (linderos, relación L/B…)",
        "input_overrides": "fusión sobre el JSON de FootingInput",
    }

    def plan(self, ctx: AdapterContext) -> list[DesignUnit]:
        cols = scope_elements(ctx, ("column",))
        if not cols:
            raise AdapterError("No hay columnas en el alcance pedido")
        nodes = nodes_by_id(ctx.db, [n for c in cols for n in (c.node_i_id, c.node_j_id)])
        bottoms = {}
        for c in cols:
            ni, nj = nodes.get(c.node_i_id), nodes.get(c.node_j_id)
            if ni is None or nj is None:
                continue
            bottoms[c.id] = ni if ni.z <= nj.z else nj
        # columnas de base: ninguna otra columna llega a su nudo inferior por arriba
        above = elements_at_nodes(ctx.db, ctx.revision_id, [n.id for n in bottoms.values()], ("column",))
        explicit = bool(ctx.scope.get("element_ids"))
        units = []
        levels = level_names(ctx.db, [c.level_id for c in cols])
        for c in cols:
            bn = bottoms.get(c.id)
            if bn is None:
                continue
            below = [o for o in above if o.id != c.id and bn.id in (o.node_i_id, o.node_j_id)]
            if below and not explicit:
                continue
            lv = levels.get(c.level_id) if c.level_id else None
            units.append(DesignUnit(key=f"footing:{c.tag}", label=f"Zapata {c.tag}" + (f" · {lv.name}" if lv else ""),
                                    element_ids=[str(c.id)], data={"column": c, "bottom": bn}))
        if not units:
            raise AdapterError("No se encontraron columnas de base en el alcance pedido")
        return units

    def build(self, ctx: AdapterContext, unit: DesignUnit) -> BuiltInput:
        db, params = ctx.db, ctx.params
        missing = [k for k in _REQUIRED if params.get(k) in (None, [], {})]
        if missing:
            raise AdapterError(f"Zapatas: faltan parámetros {missing} (el modelo no trae suelo ni combinaciones de servicio)")
        notes: list[str] = []
        col: Element = unit.data["column"]
        sec = section_of(db, col)
        t2, t3, shape = section_dims_m(sec, col)
        mats = materials_json(db, sec, params, notes)
        column: dict[str, Any] = (
            {"cx_m": t3, "shape": "circular"} if shape == "circ" else {"cx_m": t2, "cy_m": t3, "shape": "rect"}
        )
        # luz libre de la columna: ubicación del empalme dovela–columna (DES/DMO)
        ln_m, note = column_clear_height_m(db, ctx.revision_id, col)
        column["clear_height_m"] = round(ln_m, 4)
        notes.append(note)
        service = list(params.get("service_combos") or [])
        factored = list(params.get("factored_combos") or [])

        demands = manual_demands(ctx)
        if demands is None:
            nodes = nodes_by_id(db, [col.node_i_id, col.node_j_id])
            ni, nj = nodes.get(col.node_i_id), nodes.get(col.node_j_id)
            if ni is None or nj is None:
                raise AdapterError(f"La columna {col.tag} no tiene nodos resueltos")
            if ni.z > nj.z:
                raise AdapterError(
                    f"La columna {col.tag} está dibujada de arriba hacia abajo: la conversión de las fuerzas de "
                    "la base a acciones sobre la zapata no es la estándar; envíe `demands`."
                )
            rows = load_forces(db, ctx.revision_id, [col.tag], service + factored)
            if not rows:
                raise AdapterError(f"No hay fuerzas de la columna {col.tag} para las combinaciones pedidas")
            s_base = min(r.station_m for r in rows)
            is_seismic = seismic_resolver(params, notes)
            base_rows = [r for r in rows if abs(r.station_m - s_base) < 1e-6]
            # Envolventes Max/Min: "ENV" pedido ⇒ "ENV (Max)" y "ENV (Min)" en la lista que corresponda.
            service = self._expand(service, [r.combo for r in base_rows])
            factored = self._expand(factored, [r.combo for r in base_rows])
            demands = build_demand_set(ctx.spec, [
                demand_json(r.combo, 0.0, is_seismic(r.combo), P=-r.P, V2=r.V2, V3=r.V3, T=r.T, M2=r.M2, M3=r.M3)
                for r in base_rows
            ])
            notes.append(
                f"Demandas en la base de {col.tag} (estación {s_base:.3f} m): P = −P_ETABS; Mx = M2, My = M3, "
                "Vx = V2, Vy = V3 (ejes locales por defecto, ángulo 0)"
            )

        data: dict[str, Any] = {
            "column": column,
            "materials": mats,
            "soil": params.get("soil"),
            "Df_m": params.get("Df_m"),
            "service_combos": service,
            "factored_combos": factored,
        }
        for k in ("Aa", "constraints", "cover_mm", "gamma_c_kN_m3"):
            if params.get(k) is not None:
                data[k] = params[k]
        inp = self.decode_input(ctx, data)
        return BuiltInput(inp=inp, demands=demands, notes=notes)

    @staticmethod
    def _expand(listed: list[str], present: list[str]) -> list[str]:
        out: list[str] = []
        for name in listed:
            hits = [c for c in dict.fromkeys(present) if c == name or c.rsplit(" (", 1)[0] == name]
            out.extend(hits or [name])
        return list(dict.fromkeys(out))


register_adapter(FootingAdapter())
