"""Adapter de zapatas aisladas → `engine.design.footing.FootingInput` + DemandSet.

Unidad de diseño: una columna de base (frame kind='column' cuyo nudo inferior no recibe
otra columna). El alcance puede ser `element_ids` de columnas o `level_id`; vacío = todas
las columnas de base de la revisión.

Mapeo (θ = Element.properties.local_axis_angle_deg de la columna, convención CSI; ver
engine.building.local_axes):
    column.cx_m / cy_m   ← lados de la columna en X / Y globales. CSI: t3 (h_m, Depth) va a lo
                           largo del eje local 2 y t2 (b_m, Width) a lo largo del eje 3; en planta
                           e2 = (cosθ, sinθ), e3 = (−sinθ, cosθ):
                               θ = 0 / 180  → cx = t3, cy = t2
                               θ = 90 / 270 → cx = t2, cy = t3
                           θ no múltiplo de 90° en sección rectangular: el módulo de zapatas no
                           admite columna girada respecto a la zapata ⇒ AdapterError, salvo que
                           `input_overrides.column` fije cx_m/cy_m (decisión del ingeniero).
                           Circular: cx = D = t3 (independiente de θ).
    column.clear_height_m ← luz libre de la columna de base (misma regla que el adapter de
                           columnas): ubica el empalme dovela–columna en DES/DMO
    Demandas             ← 1) tabla ETABS «Joint Reactions» del nudo de base (si se subió en un
                           paquete de resultados): la reacción R es la fuerza del apoyo SOBRE la
                           estructura en ejes globales; la acción sobre la zapata es −R:
                               P = +FZ, Mx = −MX, My = −MY, Vx = −FX, Vy = −FY, T = −MZ
                           (incluye todo lo que llega al nudo: columna, muros, vigas de amarre
                           modeladas, cargas puntuales).
                           2) si no hay reacciones: fuerzas internas de la columna en la estación de la base (estación
                           mínima; el frame debe ir de abajo hacia arriba). Son las acciones de
                           la columna SOBRE la zapata (cara positiva del corte), en ejes locales,
                           giradas a ejes globales de la zapata:
                           P_motor = −P_ETABS (compresión > 0)
                           Mx = M2·cosθ − M3·sinθ;   My = M2·sinθ + M3·cosθ
                           Vx = V2·cosθ − V3·sinθ;   Vy = V2·sinθ + V3·cosθ
                           T sin cambio (eje 1 = Z). Motor: M2 ≡ Mx, M3 ≡ My, V2 ≡ Vx, V3 ≡ Vy;
                           aplica ey = −Mx/P, ex = +My/P. Con θ = 0: Mx = M2, My = M3.
    soil, Df_m           ← params (obligatorios: el modelo no los trae)
    service_combos, factored_combos ← params; si faltan, las combinaciones clasificadas como
                           servicio / mayoradas en el .e2k que tengan datos en el nudo

Parámetros: soil {q_adm_static_kPa, gamma_kN_m3, q_adm_seismic_kPa?, q_adm_is_net?, mu_base?},
Df_m, service_combos, factored_combos, seismic_combos, Aa, constraints, fc_MPa / fy_MPa,
input_overrides.
"""

from __future__ import annotations

from typing import Any

from dataclasses import dataclass

from sqlalchemy import select

from civilcode_api.models.element import Element
from civilcode_api.models.results import JointReaction
from civilcode_api.models.structure import Level
from engine.building.local_axes import column_local_to_global, column_plan_extents, is_orthogonal

from .requirements import FOOTING as REQ_FOOTING
from .base import (
    AdapterContext,
    AdapterError,
    BuiltInput,
    DesignAdapter,
    DesignUnit,
    build_demand_set,
    column_clear_height_m,
    combo_key,
    demand_json,
    elements_at_nodes,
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

_REQUIRED = ("soil", "Df_m", "service_combos", "factored_combos")


@dataclass
class _Reaction:
    combo: str
    FX: float
    FY: float
    FZ: float
    MX: float
    MY: float
    MZ: float


class FootingAdapter(DesignAdapter):
    element_type = "footing"
    source = "model"
    description = "Zapatas aisladas bajo las columnas de base del modelo ETABS."
    requirements = REQ_FOOTING
    params_doc = {
        "soil": "SoilParams {q_adm_static_kPa, gamma_kN_m3, q_adm_seismic_kPa, q_adm_is_net, mu_base}",
        "Df_m": "profundidad de desplante (m); soil, Df_m, Aa y fy_MPa se heredan de los datos base del proyecto",
        "service_combos": "combinaciones de servicio (suelo); def. las clasificadas como servicio en el .e2k",
        "factored_combos": "combinaciones mayoradas (diseño estructural); def. las clasificadas como mayoradas",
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
        classes = ctx.combo_classes()
        if classes:  # servicio / mayoradas desde la clasificación del .e2k
            missing = [k for k in missing if k not in ("service_combos", "factored_combos")]
        if missing:
            raise AdapterError(
                f"Zapatas: faltan parámetros {missing} (el modelo no trae el suelo; las combinaciones de servicio / "
                "mayoradas salen del .e2k o de params.service_combos / factored_combos)"
            )
        notes: list[str] = []
        col: Element = unit.data["column"]
        sec = section_of(db, col)
        t2, t3, shape = section_dims_m(sec, col)
        mats = materials_json(db, sec, params, notes)
        theta = local_axis_angle(col)
        column = self._column_plan(col.tag, t2, t3, shape, theta, params, notes)
        # luz libre de la columna: ubicación del empalme dovela–columna (DES/DMO)
        ln_m, note = column_clear_height_m(db, ctx.revision_id, col)
        column["clear_height_m"] = round(ln_m, 4)
        notes.append(note)
        service = list(params.get("service_combos") or [])
        factored = list(params.get("factored_combos") or [])
        auto = {"service": not service, "factored": not factored}
        if auto["service"]:
            service = classes.names(role="service")
        if auto["factored"]:
            factored = classes.names(role="factored")

        demands = manual_demands(ctx)
        if demands is None:
            nodes = nodes_by_id(db, [col.node_i_id, col.node_j_id])
            ni, nj = nodes.get(col.node_i_id), nodes.get(col.node_j_id)
            if ni is None or nj is None:
                raise AdapterError(f"La columna {col.tag} no tiene nodos resueltos")
            bottom = ni if ni.z <= nj.z else nj
            is_seismic = seismic_resolver(params, notes, ctx)
            reactions = self._reactions(ctx, bottom, service + factored)
            if reactions:
                present = list(dict.fromkeys(r.combo for r in reactions))
                demands = build_demand_set(ctx.spec, [self._reaction_action(r, is_seismic(r.combo)) for r in reactions])
                notes.append(
                    f"Demandas de Joint Reactions en el nudo de base {bottom.label or bottom.tag} (ejes globales): acción "
                    "sobre la zapata = −reacción ⇒ P = +FZ, Mx = −MX, My = −MY, Vx = −FX, Vy = −FY, T = −MZ "
                    "(incluye todo lo que llega al nudo)"
                )
            else:
                if ni.z > nj.z:
                    raise AdapterError(
                        f"La columna {col.tag} está dibujada de arriba hacia abajo: la conversión de las fuerzas de "
                        "la base a acciones sobre la zapata no es la estándar; suba Joint Reactions o envíe `demands`."
                    )
                rows = load_forces(db, ctx.revision_id, [col.tag], service + factored)
                if not rows:
                    raise AdapterError(
                        f"No hay reacciones (Joint Reactions) en la base de {col.tag} ni fuerzas de la columna para las "
                        "combinaciones pedidas"
                    )
                s_base = min(r.station_m for r in rows)
                base_rows = [r for r in rows if abs(r.station_m - s_base) < 1e-6]
                present = list(dict.fromkeys(r.combo for r in base_rows))
                demands = build_demand_set(ctx.spec, [self._base_action(r, theta, is_seismic(r.combo)) for r in base_rows])
                if theta == 0.0:
                    rot = "Mx = M2, My = M3, Vx = V2, Vy = V3 (ejes locales con ángulo 0)"
                else:
                    rot = (f"ejes locales girados θ = {theta:g}° ⇒ Mx = M2·cosθ − M3·sinθ, My = M2·sinθ + M3·cosθ, "
                           "Vx = V2·cosθ − V3·sinθ, Vy = V2·sinθ + V3·cosθ")
                notes.append(f"Demandas en la base de {col.tag} (estación {s_base:.3f} m; sin Joint Reactions): "
                             f"P = −P_ETABS; {rot}")
        else:
            present = list(demands.combos)
        # Envolventes Max/Min: "ENV" pedido ⇒ "ENV (Max)" y "ENV (Min)" en la lista que corresponda.
        service = self._expand(service, present, only_present=auto["service"])
        factored = self._expand(factored, present, only_present=auto["factored"])
        for role, names in (("service", service), ("factored", factored)):
            if not names:
                raise AdapterError(
                    f"Zapata {col.tag}: no hay combinaciones de {'servicio' if role == 'service' else 'diseño (mayoradas)'} "
                    "con datos; indique params.service_combos / params.factored_combos o corrija la clasificación"
                )
            if auto[role]:
                notes.append(
                    f"Combinaciones {'de servicio' if role == 'service' else 'mayoradas'} tomadas de la clasificación "
                    f"del .e2k: {names}"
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
    def _column_plan(tag: str, t2: float, t3: float, shape: str, theta: float, params: dict[str, Any],
                     notes: list[str]) -> dict[str, Any]:
        """Columna en planta (ejes globales de la zapata) según θ. Ver docstring del módulo."""
        if shape == "circ":
            return {"cx_m": t3, "shape": "circular"}
        if not is_orthogonal(theta):
            ov = (params.get("input_overrides") or {}).get("column") or {}
            if ov.get("cx_m") is None:
                raise AdapterError(
                    f"La columna {tag} tiene ejes locales girados θ = {theta:g}° (no múltiplo de 90°): el módulo "
                    "de zapatas supone la columna alineada con los lados de la zapata. Fije los lados con "
                    "input_overrides.column {cx_m, cy_m} o envíe la entrada manual."
                )
            notes.append(
                f"Columna {tag} girada θ = {theta:g}°: lados de la columna tomados de input_overrides.column; "
                "las fuerzas sí se giran a ejes globales"
            )
            cx, cy = column_plan_extents(t2, t3, theta)  # caja envolvente; el override la reemplaza
            return {"cx_m": round(cx, 6), "cy_m": round(cy, 6), "shape": "rect"}
        cx, cy = column_plan_extents(t2, t3, theta)
        notes.append(
            f"Columna {tag}: θ = {theta:g}°, t2 = {t2:.3f} m (eje 3), t3 = {t3:.3f} m (eje 2) ⇒ "
            f"cx = {cx:.3f} m (X), cy = {cy:.3f} m (Y)"
        )
        return {"cx_m": round(cx, 6), "cy_m": round(cy, 6), "shape": "rect"}

    @staticmethod
    def _base_action(r: Any, theta: float, seismic: bool) -> dict[str, Any]:
        """Fila ETABS en la base → acción sobre la zapata en ejes globales (convención del motor)."""
        mx, my = column_local_to_global(theta, r.M2, r.M3)
        vx, vy = column_local_to_global(theta, r.V2, r.V3)
        return demand_json(r.combo, 0.0, seismic, P=-r.P, V2=vx, V3=vy, T=r.T, M2=mx, M3=my)

    @staticmethod
    def _expand(listed: list[str], present: list[str], *, only_present: bool = False) -> list[str]:
        out: list[str] = []
        for name in listed:
            hits = [c for c in dict.fromkeys(present) if c == name or c.rsplit(" (", 1)[0] == name]
            out.extend(hits or ([] if only_present else [name]))
        return list(dict.fromkeys(out))

    @staticmethod
    def _reactions(ctx: AdapterContext, bottom: Any, combos: list[str]) -> list[Any]:
        """Joint Reactions del nudo de base (por node_id; o por piso + etiqueta de punto ETABS)."""
        q = select(JointReaction).where(JointReaction.building_revision_id == ctx.revision_id)
        rows = list(ctx.db.execute(q.where(JointReaction.node_id == bottom.id)).scalars())
        if not rows and bottom.label:
            lv = ctx.db.get(Level, bottom.level_id) if bottom.level_id else None
            if lv is not None:
                rows = list(ctx.db.execute(q.where(JointReaction.story == lv.name,
                                                   JointReaction.joint_label == bottom.label)).scalars())
        wanted = set(combos) if combos else None
        out = []
        for r in rows:
            key = combo_key(r.output_case, r.step_type)
            if wanted is not None and key not in wanted and r.output_case not in wanted:
                continue
            out.append(_Reaction(key, r.fx_kn, r.fy_kn, r.fz_kn, r.mx_knm, r.my_knm, r.mz_knm))
        return out

    @staticmethod
    def _reaction_action(r: Any, seismic: bool) -> dict[str, Any]:
        """Reacción del apoyo (sobre la estructura, ejes globales) → acción sobre la zapata = −R.

        P (compresión > 0) = −(−FZ) = +FZ; Mx = −MX; My = −MY; Vx = −FX; Vy = −FY; T = −MZ.
        Motor de zapatas: M2 ≡ Mx, M3 ≡ My, V2 ≡ Vx, V3 ≡ Vy."""
        return demand_json(r.combo, 0.0, seismic, P=r.FZ, V2=-r.FX, V3=-r.FY, T=-r.MZ, M2=-r.MX, M3=-r.MY)


register_adapter(FootingAdapter())
