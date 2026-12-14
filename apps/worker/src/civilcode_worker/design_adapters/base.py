"""Base de los adapters BD → entrada de los módulos de `engine.design`.

Un adapter traduce datos del modelo (elementos, secciones, nodos, fuerzas ETABS) a la
entrada (`Input` + `DemandSet`) de UN módulo del motor. No contiene matemática NSR-10:
solo geometría de ensamble (caras de apoyo, luces libres), selección de combinaciones y
conversión de signos/unidades. Toda verificación normativa la hace el motor.

Flujo (lo ejecuta `tasks.design_elements.run_element_design`):
    units = adapter.plan(ctx)          # expande el alcance pedido en unidades de diseño
    built = adapter.build(ctx, unit)   # arma el Input (JSON → dataclass) y el DemandSet

Convenciones ETABS → motor (comunes):
    P_motor = −P_ETABS     (ETABS: tracción > 0; motor: compresión > 0)
    Fuerzas en kN y momentos en kN·m tal como quedaron en `element_forces` (el import no
    convierte unidades: el modelo debe exportarse en kN-m).
    Ejes locales: `Element.properties["local_axis_angle_deg"]` (θ, "Angle" de ETABS, CSI:
    rotación de los ejes 2-3 alrededor del eje 1, antihoraria con el eje 1 hacia el observador;
    ver `engine.building.local_axes`). Ausente ⇒ 0 (revisiones importadas antes de que el
    import lo guardara: reimportar el modelo para tenerlo). En secciones rectangulares t3
    (Depth) va a lo largo del eje 2 y t2 (Width) a lo largo del eje 3; una columna con θ = 0
    tiene t3 a lo largo de X global y t2 a lo largo de Y.
    Combinaciones envolvente con StepType Max/Min → dos combinaciones "NOMBRE (Max)" y
    "NOMBRE (Min)" (no simultáneas, igual que ARCO).

Parámetros comunes (`ElementDesign.params`):
    combos: list[str]            combinaciones a usar (por defecto, todas las importadas)
    seismic_combos: list[str]    combinaciones sísmicas (por defecto se infiere del nombre)
    fc_MPa, fy_MPa, fyt_MPa      materiales (f'c por defecto del material ETABS; fy 420)
    fc_default_MPa               f'c de los datos base del proyecto (respaldo si la sección no
                                 trae material ETABS); fy_MPa, soil, Df_m y Aa también pueden
                                 venir heredados de los datos base del proyecto
    input_overrides: dict        se fusiona (deep-merge) sobre la entrada JSON que arma el
                                 adapter antes de decodificarla: permite completar datos que
                                 el modelo no trae (p. ej. `slenderness`, `delta_u_m`).
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any, ClassVar
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from civilcode_api.engine_bridge.catalog import TypeSpec, decode_variant
from civilcode_api.models.element import Element
from civilcode_api.models.element_design import ElementDesign
from civilcode_api.models.element_force import ElementForce
from civilcode_api.models.section import Material, Section
from civilcode_api.models.structure import Level, Node
from engine.building.local_axes import normalize_angle_deg
from engine.design import Demand, DemandSet


class AdapterError(ValueError):
    """Faltan datos en el modelo/parámetros para armar la entrada del módulo."""


@dataclass
class DesignUnit:
    """Una llamada al módulo del motor (una viga continua, un tramo de columna, un pier…)."""

    key: str
    label: str
    element_ids: list[str]
    data: dict[str, Any] = field(default_factory=dict)  # solo en memoria (plan → build)


@dataclass
class BuiltInput:
    inp: Any
    demands: DemandSet | None
    notes: list[str] = field(default_factory=list)


@dataclass
class AdapterContext:
    db: Session
    row: ElementDesign
    spec: TypeSpec
    _combo_classes: Any = field(default=None, repr=False)

    @property
    def params(self) -> dict[str, Any]:
        return dict(self.row.params or {})

    @property
    def revision_id(self) -> UUID:
        if self.row.building_revision_id is None:
            raise AdapterError(
                f"El tipo '{self.row.element_type}' toma datos del modelo: indique building_revision_id "
                "(o envíe la entrada manual en `input`)."
            )
        return self.row.building_revision_id

    @property
    def scope(self) -> dict[str, Any]:
        return dict(self.row.scope or {})

    def combo_classes(self):
        """Clasificación de combinaciones del .e2k de la revisión (vacía si no hay definiciones)."""
        if self._combo_classes is None:
            from civilcode_worker.services.load_definitions import ComboClasses, load_combo_classes

            rev = self.row.building_revision_id
            self._combo_classes = load_combo_classes(self.db, rev) if rev is not None else ComboClasses({}, {})
        return self._combo_classes


class DesignAdapter:
    element_type: ClassVar[str] = ""
    source: ClassVar[str] = "model"  # "model" | "manual"
    description: ClassVar[str] = ""
    params_doc: ClassVar[dict[str, str]] = {}
    # «Datos requeridos» (ver design_adapters.requirements); el semáforo los evalúa por id.
    requirements: ClassVar[tuple[Any, ...]] = ()

    def plan(self, ctx: AdapterContext) -> list[DesignUnit]:  # pragma: no cover - interfaz
        raise NotImplementedError

    def build(self, ctx: AdapterContext, unit: DesignUnit) -> BuiltInput:  # pragma: no cover
        raise NotImplementedError

    # ------------------------------------------------------------------ utilidades
    def decode_input(self, ctx: AdapterContext, data: dict[str, Any], variant: str | None = None) -> Any:
        """Fusiona `params.input_overrides` y decodifica con la clase de entrada del motor."""
        merged = deep_merge(data, ctx.params.get("input_overrides") or {})
        if variant:
            merged = {"variant": variant, **merged}
        return decode_variant(ctx.spec.input_variants, merged, "input")


# =============================================================================== registro

_ADAPTERS: dict[str, DesignAdapter] = {}


def register_adapter(adapter: DesignAdapter) -> DesignAdapter:
    if not adapter.element_type:
        raise ValueError("adapter sin element_type")
    _ADAPTERS[adapter.element_type] = adapter
    return adapter


def get_adapter(element_type: str) -> DesignAdapter | None:
    return _ADAPTERS.get(element_type)


def registered_adapters() -> dict[str, DesignAdapter]:
    return dict(_ADAPTERS)


# =============================================================================== helpers


def deep_merge(base: dict[str, Any], over: dict[str, Any]) -> dict[str, Any]:
    out = dict(base)
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def as_uuid_list(values: Iterable[Any]) -> list[UUID]:
    out = []
    for v in values:
        try:
            out.append(v if isinstance(v, UUID) else UUID(str(v)))
        except ValueError as exc:
            raise AdapterError(f"id de elemento inválido: {v!r}") from exc
    return out


def scope_elements(ctx: AdapterContext, kinds: tuple[str, ...]) -> list[Element]:
    """Elementos del alcance: `scope.element_ids`, o `scope.level_id`, o toda la revisión."""
    rev = ctx.revision_id
    scope = ctx.scope
    q = select(Element).where(Element.building_revision_id == rev, Element.kind.in_(kinds))
    if scope.get("element_ids"):
        ids = as_uuid_list(scope["element_ids"])
        q = q.where(Element.id.in_(ids))
    elif scope.get("level_id"):
        q = q.where(Element.level_id == as_uuid_list([scope["level_id"]])[0])
    elems = list(ctx.db.execute(q.order_by(Element.tag)).scalars())
    if scope.get("element_ids"):
        found = {e.id for e in elems}
        missing = [str(i) for i in as_uuid_list(scope["element_ids"]) if i not in found]
        if missing:
            raise AdapterError(f"Elementos no encontrados o de otro tipo ({'/'.join(kinds)}): {missing[:5]}")
    return elems


def nodes_by_id(db: Session, ids: Iterable[UUID | None]) -> dict[UUID, Node]:
    ids = {i for i in ids if i}
    if not ids:
        return {}
    return {n.id: n for n in db.execute(select(Node).where(Node.id.in_(ids))).scalars()}


def section_of(db: Session, el: Element) -> Section | None:
    return db.get(Section, el.section_id) if el.section_id else None


def section_dims_m(sec: Section | None, el: Element | None = None) -> tuple[float, float, str]:
    """(t2 = b_m, t3 = h_m, forma) de la sección ETABS. Circular: t3 = diámetro."""
    params: dict[str, Any] = dict(sec.params or {}) if sec else {}
    b = params.get("b_m")
    h = params.get("h_m")
    shape = str(params.get("shape") or (sec.shape if sec else "") or "").lower()
    if (not b or not h) and el is not None:
        g = (el.properties or {}).get("geometry") or {}
        b = b or g.get("base")
        h = h or g.get("height")
        shape = shape or str(g.get("shape") or "").lower()
    try:
        bf, hf = float(b or 0.0), float(h or 0.0)
    except (TypeError, ValueError):
        bf = hf = 0.0
    if "circ" in shape and hf > 0 and bf <= 0:
        bf = hf
    if bf <= 0 or hf <= 0:
        name = sec.name if sec else "(sin sección)"
        raise AdapterError(f"La sección {name} no tiene dimensiones t2/t3 (b_m/h_m) utilizables")
    return bf, hf, ("circ" if "circ" in shape else "rect")


def local_axis_angle(el: Element) -> float:
    """θ de ejes locales del frame (grados, [0, 360)); 0 si el import no lo trae."""
    return normalize_angle_deg((el.properties or {}).get("local_axis_angle_deg"))


def materials_json(db: Session, sec: Section | None, params: dict[str, Any], notes: list[str]) -> dict[str, Any]:
    """`engine.design.common.materials.Materials` en JSON.

    f'c: `params.fc_MPa` (forzado por el usuario) > material ETABS de la sección >
         `params.fc_default_MPa` (heredado de los datos base del proyecto); nunca se supone.
    fy: `params.fy_MPa` o 420 MPa (el import de ETABS no trae el acero de refuerzo; se anota).
    """
    fc = params.get("fc_MPa")
    if fc is None and sec is not None and sec.material_id:
        mat = db.get(Material, sec.material_id)
        if mat is not None and mat.fc:
            fc = float(mat.fc)
    if fc is None and params.get("fc_default_MPa") is not None:
        fc = params["fc_default_MPa"]
        notes.append(f"f'c = {float(fc):g} MPa de los datos base del proyecto (la sección no trae material ETABS con f'c)")
    if fc is None:
        raise AdapterError(
            "f'c desconocido: la sección no tiene material con f'c y el proyecto no define f'c para este tipo; "
            "indique params.fc_MPa"
        )
    fy = params.get("fy_MPa")
    if fy is None:
        fy = 420.0
        notes.append("fy = 420 MPa por defecto (el modelo ETABS no trae el acero de refuerzo; usar params.fy_MPa)")
    out: dict[str, Any] = {"fc_MPa": float(fc), "fy_MPa": float(fy)}
    if params.get("fyt_MPa") is not None:
        out["fyt_MPa"] = float(params["fyt_MPa"])
    return out


def level_names(db: Session, ids: Iterable[UUID | None]) -> dict[UUID, Level]:
    ids = {i for i in ids if i}
    if not ids:
        return {}
    return {lv.id: lv for lv in db.execute(select(Level).where(Level.id.in_(ids))).scalars()}


def elements_at_nodes(db: Session, revision_id: UUID, node_ids: Iterable[UUID], kinds: tuple[str, ...]) -> list[Element]:
    node_ids = list({n for n in node_ids if n})
    if not node_ids:
        return []
    return list(
        db.execute(
            select(Element).where(
                Element.building_revision_id == revision_id,
                Element.kind.in_(kinds),
                or_(Element.node_i_id.in_(node_ids), Element.node_j_id.in_(node_ids)),
            )
        ).scalars()
    )


def column_clear_height_m(db: Session, revision_id: UUID, el: Element) -> tuple[float, str]:
    """Luz libre ln de un tramo de columna: |z_j − z_i| − h máxima de las vigas que llegan al nudo
    superior (geometría pura, sin criterio normativo). Devuelve (ln, nota para la memoria)."""
    nodes = nodes_by_id(db, [el.node_i_id, el.node_j_id])
    ni, nj = nodes.get(el.node_i_id), nodes.get(el.node_j_id)
    if ni is None or nj is None:
        raise AdapterError(f"La columna {el.tag} no tiene nodos resueltos")
    top = ni if ni.z > nj.z else nj
    length = abs(nj.z - ni.z)
    beams = elements_at_nodes(db, revision_id, [top.id], ("beam",))
    hmax = 0.0
    for b in beams:
        try:
            hmax = max(hmax, section_dims_m(section_of(db, b), b)[1])
        except AdapterError:
            continue
    ln = length - hmax
    if beams:
        return ln, f"ln de {el.tag} = {length:.3f} − {hmax:.3f} (h máx. de vigas en el nudo superior) = {ln:.3f} m"
    return ln, f"ln de {el.tag} = altura del frame = {length:.3f} m (sin vigas en el nudo superior)"


# --------------------------------------------------------------------------- combinaciones

_SEISMIC_TOKENS = {
    "e", "ex", "ey", "ez", "eq", "eqx", "eqy", "sx", "sy", "sz", "fhe", "fhex", "fhey", "spx", "spy",
    "specx", "specy", "ortx", "orty", "din", "dinx", "diny", "sis", "sisx", "sisy",
}


def looks_seismic(combo: str) -> bool:
    """Heurística por nombre: 'Sismo', 'Quake', 'Espectro', 'Spec', o un término Sx/Ex/EQ/FHE…"""
    low = combo.lower()
    if any(w in low for w in ("sism", "seism", "quake", "espectr", "spec")):
        return True
    tokens = (re.sub(r"^[\d.]+", "", t) for t in re.split(r"[^0-9a-z.]+", low))
    return any(t in _SEISMIC_TOKENS for t in tokens if t)


def combo_key(output_case: str, step_type: str) -> str:
    st = (step_type or "").strip()
    return f"{output_case} ({st})" if st else output_case


def seismic_resolver(params: dict[str, Any], notes: list[str], ctx: AdapterContext | None = None):
    """Devuelve f(combo) → bool.

    1. `params.seismic_combos` explícito.
    2. Clasificación de las combinaciones del `.e2k` (automática + correcciones del usuario,
       ver `engine.building.load_combinations`): una combinación es sísmica si contiene un
       patrón sísmico o un caso espectral / de historia en el tiempo.
    3. Respaldo: heurística por nombre (Sismo/Sx/Ex/EQ/espectro…), con nota.
    """
    explicit = params.get("seismic_combos")
    if explicit is not None:
        sset = set(explicit)
        return lambda c: c in sset or c.rsplit(" (", 1)[0] in sset
    classes = ctx.combo_classes() if ctx is not None else None
    if classes:
        notes.append(
            "Combinaciones sísmicas según las definiciones de carga del .e2k (patrón sísmico o caso "
            "espectral; clasificación corregible por el usuario)"
        )

        def _by_class(c: str) -> bool:
            cl = classes.get(c)
            if cl is not None:
                return bool(cl.get("seismic"))
            notes.append(f"'{c}' no está en las definiciones del .e2k: sísmica inferida por el nombre")
            return looks_seismic(c)

        return _by_class
    notes.append(
        "Combinaciones sísmicas inferidas por el nombre (sismo/Sx/Ex/EQ/espectro…): el modelo no trae "
        "definiciones de combinaciones del .e2k; fíjelas con params.seismic_combos"
    )
    return looks_seismic


@dataclass
class ForceRow:
    tag: str
    combo: str
    station_m: float
    P: float
    V2: float
    V3: float
    T: float
    M2: float
    M3: float


def load_forces(db: Session, revision_id: UUID, tags: Iterable[str], combos: list[str] | None) -> list[ForceRow]:
    """Filas de `element_forces` (convención ETABS, sin tocar signos) con clave de combo."""
    tags = list(set(tags))
    if not tags:
        return []
    rows = db.execute(
        select(ElementForce).where(
            ElementForce.building_revision_id == revision_id, ElementForce.element_tag.in_(tags)
        ).order_by(ElementForce.element_tag, ElementForce.output_case, ElementForce.step_type, ElementForce.station_m)
    ).scalars()
    wanted = set(combos) if combos else None
    out: list[ForceRow] = []
    for r in rows:
        key = combo_key(r.output_case, r.step_type)
        if wanted is not None and key not in wanted and r.output_case not in wanted:
            continue
        out.append(ForceRow(r.element_tag, key, float(r.station_m), float(r.p_kn), float(r.v2_kn),
                            float(r.v3_kn), float(r.t_knm), float(r.m2_knm), float(r.m3_knm)))
    return out


def demand_json(combo: str, station_m: float, seismic: bool, *, P: float = 0.0, V2: float = 0.0,
                V3: float = 0.0, T: float = 0.0, M2: float = 0.0, M3: float = 0.0, **extra: Any) -> dict[str, Any]:
    return {"combo": combo, "station_m": round(station_m, 6), "P": P, "V2": V2, "V3": V3, "T": T,
            "M2": M2, "M3": M3, "seismic": seismic, **extra}


def build_demand_set(spec: TypeSpec, rows: list[dict[str, Any]]) -> DemandSet:
    from civilcode_api.engine_bridge.catalog import build_demands

    return build_demands(spec.demand_cls, rows)


def manual_demands(ctx: AdapterContext) -> DemandSet | None:
    """Demandas manuales del cuerpo de la petición (convención del motor)."""
    if ctx.row.manual_demands is None:
        return None
    return build_demand_set(ctx.spec, list(ctx.row.manual_demands))


__all__ = [
    "AdapterContext",
    "AdapterError",
    "BuiltInput",
    "Demand",
    "DesignAdapter",
    "DesignUnit",
    "ForceRow",
    "build_demand_set",
    "column_clear_height_m",
    "combo_key",
    "deep_merge",
    "demand_json",
    "elements_at_nodes",
    "get_adapter",
    "level_names",
    "local_axis_angle",
    "looks_seismic",
    "load_forces",
    "manual_demands",
    "materials_json",
    "nodes_by_id",
    "register_adapter",
    "registered_adapters",
    "scope_elements",
    "section_dims_m",
    "section_of",
    "seismic_resolver",
]
