"""Semáforo «Datos requeridos» por tipo de elemento (docs/product/flujo-proyecto.md §4).

Dos partes:
- `gather_inventory(db, revision)` (async): cuenta lo que hay en la revisión — elementos del
  modelo, tablas de resultados cargadas, combinaciones clasificadas, datos base del proyecto.
- `evaluate_type(...)` (puro): evalúa cada `Requirement` del tipo contra ese inventario.

Estados por requisito:
    satisfied   el dato está (o se sobrescribe con `params`)
    partial     está incompleto (p. ej. 48/52 columnas con fuerzas) o hay solo una alternativa
    missing     falta
    input       lo digita el ingeniero en el formulario del módulo (entrada manual / decisión de
                diseño) y no se pasó en `params`; no bloquea
Estado del tipo:
    blocked              falta algún requisito obligatorio (para el nivel de disipación pedido)
    ready_with_warnings  todo lo obligatorio está, pero hay parciales / por digitar / opcionales
                         del modelo o del proyecto que faltan
    ready                todo satisfecho

Datos base del proyecto (fase 1): `project_design_settings(project)` resuelve
`Project.design_settings` con `services.design_settings`; la evaluación aplica la misma herencia
que /element-designs (`inherit`), así que un requisito `project_setting` queda satisfecho si
viene de `params` o de los datos base. Sin datos base se reporta
`project_settings_available = False`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models.building import BuildingRevision
from ..models.element import Element
from ..models.element_force import ElementForce
from ..models.loads import Combination
from ..models.results import JointReaction, PierForce, ResultPackage
from ..models.structure import Level, Node

# ------------------------------------------------------------------ catálogo (worker, misma imagen)


def requirements_for(element_type: str) -> tuple[str, list[Any]]:
    """(source, requisitos) del tipo. source = 'model' | 'manual'."""
    try:
        from civilcode_worker.design_adapters import get_adapter, manual_requirements_for
    except Exception:  # noqa: BLE001 - API sin el paquete del worker
        return "manual", []
    a = get_adapter(element_type)
    if a is not None:
        return "model", list(a.requirements)
    return "manual", list(manual_requirements_for(element_type))


def requirement_json(r: Any) -> dict[str, Any]:
    return r.to_json() if hasattr(r, "to_json") else dict(r)


# ------------------------------------------------------------------ datos base del proyecto (fase 1)


@dataclass
class ProjectSettings:
    """Datos base resueltos del proyecto (services.design_settings): valores y fuente por ruta."""

    raw: dict[str, Any]
    values: dict[str, Any]
    sources: dict[str, str]

    def get(self, path: str) -> tuple[Any, str | None]:
        node: Any = self.values
        for part in path.split("."):
            if not isinstance(node, dict) or part not in node:
                return None, None
            node = node[part]
        src = self.sources.get(path)
        if node in (None, "", {}, []) or src == "sin definir":
            return None, src
        return node, src


def project_design_settings(project: Any) -> ProjectSettings | None:
    """Datos base del proyecto resueltos (Project.design_settings + services.design_settings), o None
    si el proyecto no los tiene o el servicio no está disponible."""
    raw = getattr(project, "design_settings", None) if project is not None else None
    if not isinstance(raw, dict) or not raw:
        return None
    try:
        from . import design_settings as ds

        resolved = ds.resolve(raw)["resuelto"]
        return ProjectSettings(raw, ds.values_of(resolved), ds.sources_of(resolved))
    except Exception:  # noqa: BLE001 - datos base inválidos: se reportan como no disponibles
        return None


def inherited_request(element_type: str, settings: ProjectSettings | None, params: dict[str, Any],
                      dissipation: str | None) -> tuple[dict[str, Any], str | None, dict[str, str]]:
    """(params efectivos, disipación efectiva, origen) con la misma herencia que /element-designs."""
    if settings is None:
        return dict(params), dissipation, {}
    try:
        from .design_settings import inherit

        eff = inherit(element_type, settings.raw, {"params": params, "dissipation": dissipation})
        return eff["params"] or {}, eff["dissipation"], eff["snapshot"].get("origen", {})
    except Exception:  # noqa: BLE001
        return dict(params), dissipation, {}


# ------------------------------------------------------------------ inventario


@dataclass
class Inventory:
    has_revision: bool = False
    revision_status: str = ""
    beams: int = 0
    beams_with_section: int = 0
    beams_with_forces: int = 0
    columns: int = 0
    columns_with_section: int = 0
    columns_with_axes: int = 0
    columns_with_forces: int = 0
    walls: int = 0
    walls_with_pier: int = 0
    piers: set[str] = field(default_factory=set)
    piers_with_forces: set[str] = field(default_factory=set)
    base_columns: int = 0
    base_columns_with_forces: int = 0
    base_nodes: int = 0
    base_nodes_with_reactions: int = 0
    reaction_rows: int = 0
    reaction_joints: int = 0
    pier_force_rows: int = 0
    element_force_rows: int = 0
    combos: int = 0
    combos_service: list[str] = field(default_factory=list)
    combos_factored: list[str] = field(default_factory=list)
    combos_seismic: list[str] = field(default_factory=list)
    gravity_suggestion: str | None = None
    package_tables: dict[str, Any] = field(default_factory=dict)  # tabla → resumen del último paquete
    settings: ProjectSettings | None = None

    def tables_loaded(self) -> dict[str, dict[str, Any]]:
        def t(loaded: bool, detail: str, **kw: Any) -> dict[str, Any]:
            return {"loaded": loaded, "detail": detail, **kw}

        out = {
            "Element Forces - Beams": t(self.beams_with_forces > 0,
                                        f"{self.beams_with_forces}/{self.beams} vigas con fuerzas"),
            "Element Forces - Columns": t(self.columns_with_forces > 0,
                                          f"{self.columns_with_forces}/{self.columns} columnas con fuerzas"),
            "Pier Forces": t(self.pier_force_rows > 0,
                             f"{len(self.piers_with_forces & self.piers) if self.piers else len(self.piers_with_forces)}"
                             f"/{len(self.piers)} piers con fuerzas · {self.pier_force_rows} filas"),
            "Joint Reactions": t(self.reaction_rows > 0,
                                 f"{self.reaction_joints} nudos · {self.reaction_rows} filas · "
                                 f"{self.base_nodes_with_reactions}/{self.base_nodes} nudos de base"),
        }
        for name in ("Story Drifts", "Diaphragm Center of Mass Displacements"):
            info = self.package_tables.get(name)
            out[name] = t(bool(info), f"{info.get('rows', 0)} filas (detectada)" if info else "no cargada")
        for name, info in out.items():
            pk = self.package_tables.get(name)
            if pk:
                info["package"] = pk
        return out


def _close(a: float | None, b: float) -> bool:
    return a is not None and abs(a - b) < 1e-3


def gravity_suggestion(classes: dict[str, dict[str, Any]]) -> str | None:
    """Combinación gravitacional asociada al sismo (1.2D + 1.0L, NSR-10 B.2.4) entre las clasificadas."""
    best = None
    for name, c in classes.items():
        if c.get("envelope") or c.get("seismic") or c.get("wind") or c.get("role") != "factored":
            continue
        if _close(c.get("dead_factor"), 1.2) and _close(c.get("live_factor"), 1.0):
            return name
        if best is None and _close(c.get("dead_factor"), 1.2) and c.get("live_factor") is not None \
                and 0 < c["live_factor"] <= 1.0 + 1e-3:
            best = name
    return best


async def gather_inventory(db: AsyncSession, revision: BuildingRevision | None,
                           settings: ProjectSettings | None = None) -> Inventory:
    from engine.building.load_combinations import effective_classification

    inv = Inventory(settings=settings)
    if revision is None:
        return inv
    rid: UUID = revision.id
    inv.has_revision = True
    inv.revision_status = revision.status

    els = (await db.execute(
        select(Element.tag, Element.kind, Element.section_id, Element.properties, Element.node_i_id, Element.node_j_id)
        .where(Element.building_revision_id == rid, Element.kind.in_(("beam", "column", "wall")))
    )).all()
    forced_tags = set((await db.execute(
        select(ElementForce.element_tag).where(ElementForce.building_revision_id == rid).distinct()
    )).scalars())
    inv.element_force_rows = int((await db.execute(
        select(func.count(ElementForce.id)).where(ElementForce.building_revision_id == rid))).scalar_one())
    pier_forced = set((await db.execute(
        select(PierForce.pier).where(PierForce.building_revision_id == rid).distinct())).scalars())
    inv.piers_with_forces = {str(p) for p in pier_forced}
    inv.pier_force_rows = int((await db.execute(
        select(func.count(PierForce.id)).where(PierForce.building_revision_id == rid))).scalar_one())

    columns = []
    for tag, kind, sec, props, ni, nj in els:
        props = props or {}
        if kind == "beam":
            inv.beams += 1
            inv.beams_with_section += sec is not None or bool((props.get("geometry") or {}).get("height"))
            inv.beams_with_forces += str(tag) in forced_tags
        elif kind == "column":
            inv.columns += 1
            inv.columns_with_section += sec is not None or bool((props.get("geometry") or {}).get("height"))
            inv.columns_with_axes += "local_axis_angle_deg" in props
            inv.columns_with_forces += str(tag) in forced_tags
            columns.append((str(tag), ni, nj))
        else:
            inv.walls += 1
            pier = str(props.get("pier") or "")
            if pier:
                inv.walls_with_pier += 1
                inv.piers.add(pier)

    # columnas de base: su nudo inferior no es el nudo superior de otra columna
    node_ids = {n for _, ni, nj in columns for n in (ni, nj) if n}
    nodes = {n.id: n for n in (await db.execute(select(Node).where(Node.id.in_(node_ids)))).scalars()} if node_ids else {}
    bottoms, tops = {}, set()
    for tag, ni, nj in columns:
        a, b = nodes.get(ni), nodes.get(nj)
        if a is None or b is None:
            continue
        lo, hi = (a, b) if a.z <= b.z else (b, a)
        bottoms[tag] = lo
        tops.add(hi.id)
    base = {tag: n for tag, n in bottoms.items() if n.id not in tops}
    inv.base_columns = len(base)
    inv.base_columns_with_forces = sum(1 for t in base if t in forced_tags)
    base_nodes = {n.id: n for n in base.values()}
    inv.base_nodes = len(base_nodes)

    reac = (await db.execute(
        select(JointReaction.node_id, JointReaction.story, JointReaction.joint_label, JointReaction.unique_name)
        .where(JointReaction.building_revision_id == rid).distinct()
    )).all()
    inv.reaction_rows = int((await db.execute(
        select(func.count(JointReaction.id)).where(JointReaction.building_revision_id == rid))).scalar_one())
    inv.reaction_joints = len({(s, lbl or u) for _, s, lbl, u in reac})
    if base_nodes and reac:
        levels = {lv.id: lv.name for lv in (await db.execute(
            select(Level).where(Level.building_revision_id == rid))).scalars()}
        by_id = {nid for nid, *_ in reac if nid}
        by_label = {(s, lbl) for _, s, lbl, _u in reac if lbl}
        inv.base_nodes_with_reactions = sum(
            1 for n in base_nodes.values()
            if n.id in by_id or (n.label and (levels.get(n.level_id), n.label) in by_label)
        )

    classes = {
        c.name: effective_classification(c.classification, c.override)
        for c in (await db.execute(select(Combination).where(Combination.building_revision_id == rid))).scalars()
        if c.classification
    }
    inv.combos = len(classes)
    inv.combos_service = [n for n, c in classes.items() if c.get("role") == "service" and not c.get("envelope")]
    inv.combos_factored = [n for n, c in classes.items() if c.get("role") == "factored" and not c.get("envelope")]
    inv.combos_seismic = [n for n, c in classes.items() if c.get("seismic")]
    inv.gravity_suggestion = gravity_suggestion(classes)

    pkgs = (await db.execute(
        select(ResultPackage).where(ResultPackage.building_revision_id == rid).order_by(ResultPackage.created_at)
    )).scalars()
    for p in pkgs:
        for name, info in (p.tables or {}).items():
            if info.get("status") in ("loaded", "detected"):
                inv.package_tables[name] = {**info, "package_id": str(p.id), "filename": p.filename}
    return inv


# ------------------------------------------------------------------ evaluación (pura)


def _ratio(n: int, total: int, what: str, table: str) -> tuple[str, str]:
    detail = f"{table}: {n}/{total} {what}"
    if total == 0:
        return "missing", f"{table}: el modelo no tiene {what.split(' con ')[0]}"
    if n == 0:
        return "missing", detail
    return ("satisfied" if n >= total else "partial"), detail


def _param(params: dict[str, Any], keys: tuple[str, ...] | list[str]) -> Any:
    for k in keys:
        v = params.get(k)
        if v not in (None, "", [], {}):
            return v
    return None


def evaluate_requirement(r: Any, inv: Inventory, dissipation: str | None,
                         params: dict[str, Any], origin: dict[str, str] | None = None) -> dict[str, Any]:
    """`params` = efectivos (solicitud + heredados del proyecto); `origin` = rutas heredadas."""
    origin = origin or {}
    rid = r.id
    status, detail, extra = "missing", "", {}
    pv = _param(params, r.params) if r.params else None
    if rid == "model.beams":
        status, detail = _ratio(inv.beams_with_section, inv.beams, "vigas con sección", "Modelo")
    elif rid == "model.columns":
        status, detail = _ratio(inv.columns_with_section, inv.columns, "columnas con sección", "Modelo")
    elif rid == "model.local_axes":
        status, detail = _ratio(inv.columns_with_axes, inv.columns, "columnas con ángulo de ejes locales", "Modelo")
    elif rid == "model.piers":
        status, detail = _ratio(inv.walls_with_pier, inv.walls, "shells de muro con pier", "Modelo")
        if inv.piers:
            detail += f" · {len(inv.piers)} piers"
    elif rid == "model.base_columns":
        status = "satisfied" if inv.base_columns else "missing"
        detail = f"{inv.base_columns} columnas de base" if inv.base_columns else "No hay columnas de base en el modelo"
    elif rid == "model.combinations":
        if inv.combos:
            status = "satisfied"
            detail = (f"{inv.combos} combinaciones: {len(inv.combos_service)} de servicio, "
                      f"{len(inv.combos_factored)} mayoradas, {len(inv.combos_seismic)} sísmicas")
        elif pv is not None:
            status, detail = "satisfied", "Combinaciones sísmicas indicadas en params.seismic_combos"
        else:
            detail = "Sin definiciones del .e2k: las combinaciones sísmicas se infieren por el nombre"
    elif rid == "model.service_factored_combos":
        s_p, f_p = _param(params, ("service_combos",)), _param(params, ("factored_combos",))
        n_s = len(s_p) if s_p else len(inv.combos_service)
        n_f = len(f_p) if f_p else len(inv.combos_factored)
        status = "satisfied" if n_s and n_f else ("partial" if n_s or n_f else "missing")
        detail = (f"{n_s} de servicio ({'params' if s_p else '.e2k'}), "
                  f"{n_f} mayoradas ({'params' if f_p else '.e2k'})")
    elif rid == "results.element_forces_beams":
        status, detail = _ratio(inv.beams_with_forces, inv.beams, "vigas con fuerzas", "Element Forces - Beams")
    elif rid == "results.element_forces_columns":
        status, detail = _ratio(inv.columns_with_forces, inv.columns, "columnas con fuerzas", "Element Forces - Columns")
    elif rid == "results.pier_forces":
        n = len(inv.piers_with_forces & inv.piers)
        status, detail = _ratio(n, len(inv.piers), "piers con fuerzas", "Pier Forces")
    elif rid == "results.base_reactions":
        status, detail = _ratio(inv.base_nodes_with_reactions, inv.base_nodes, "nudos de base con reacciones",
                                "Joint Reactions")
        if status != "satisfied" and inv.base_columns_with_forces:
            status = "partial"
            detail += (f" · se usarán las fuerzas de la base de las columnas (Element Forces - Columns: "
                       f"{inv.base_columns_with_forces}/{inv.base_columns})")
    elif rid == "results.joint_reactions":
        status = "satisfied" if inv.reaction_rows else "missing"
        detail = f"Joint Reactions: {inv.reaction_joints} nudos" if inv.reaction_rows else "Joint Reactions no cargada"
    elif r.kind == "user_param":
        if pv is not None:
            status, detail = "satisfied", f"params.{next(k for k in r.params if params.get(k) not in (None, '', [], {}))}"
        elif rid == "param.gravity_combo" and inv.gravity_suggestion:
            status = "partial"
            detail = f"Sugerida desde el .e2k: «{inv.gravity_suggestion}» (confírmela en params.gravity_combo)"
            extra["suggestion"] = {"gravity_combo": inv.gravity_suggestion}
        elif rid == "param.delta_u" and str(params.get("eb_method") or "").lower() == "stress":
            status, detail = "satisfied", "No se requiere con eb_method = 'stress'"
        else:
            status = "input"
            detail = "Se indica al diseñar"
            if rid == "param.delta_u":
                loaded = [t for t in r.etabs_tables if t in inv.package_tables]
                if loaded:
                    detail += f" (referencia cargada: {', '.join(loaded)})"
    elif r.kind == "project_setting":
        inherited = [k for k in r.params if f"params.{k}" in origin
                     or any(o.startswith(f"params.{k}.") for o in origin)]
        found = [(p, *inv.settings.get(p)) for p in r.settings] if inv.settings is not None else []
        found = [(p, v, src) for p, v, src in found if v is not None]
        if rid == "setting.dissipation" and dissipation:
            status = "satisfied"
            detail = dissipation + (" (datos base del proyecto)" if origin.get("dissipation", "").startswith("proyecto")
                                    else "")
        elif pv is not None and not inherited:
            status, detail = "satisfied", "Sobrescrito en params"
        elif inherited or found:
            status = "satisfied"
            detail = "Heredado de los datos base del proyecto"
            if found:
                p, v, src = found[0]
                detail += f" ({p} = {v if not isinstance(v, dict) else '…'}; fuente: {src})"
        else:
            detail = ("Falta en los datos base del proyecto (o indíquelo en params)" if inv.settings is not None
                      else "El proyecto no tiene datos base de diseño: complételos o indíquelo en params")
    elif r.kind == "manual_input":
        status, detail = "input", "Se digita en el formulario del módulo"
    else:
        detail = "Requisito sin evaluador"
    req = r.required_for(dissipation)
    return {**r.to_json(), "required": req, "status": status, "detail": detail, **extra}


def overall(items: list[dict[str, Any]], dissipation: str | None) -> tuple[str, list[dict[str, str]], list[dict[str, str]]]:
    missing, warnings = [], []
    for it in items:
        if it["status"] == "satisfied":
            continue
        lvl = it.get("required_by_level") or {}
        not_needed_here = dissipation is not None and lvl.get(dissipation) is False and not it["required"]
        entry = {"id": it["id"], "label": it["label"], "status": it["status"], "detail": it["detail"]}
        if it["required"] and it["status"] == "missing":
            missing.append(entry)
        elif not not_needed_here and (it["required"] or it["kind"] in ("model_table", "results_table", "project_setting")):
            warnings.append(entry)
    status = "blocked" if missing else ("ready_with_warnings" if warnings else "ready")
    return status, missing, warnings


def evaluate_type(element_type: str, inv: Inventory, dissipation: str | None,
                  params: dict[str, Any] | None = None) -> dict[str, Any]:
    """Evalúa los requisitos del tipo. `params` = los de la solicitud (sin herencia): aquí se
    aplica la herencia de los datos base del proyecto igual que en /element-designs."""
    source, reqs = requirements_for(element_type)
    eff_params, eff_diss, origin = inherited_request(element_type, inv.settings, params or {}, dissipation)
    eff_diss = (eff_diss or "DES").upper()
    items = [evaluate_requirement(r, inv, eff_diss, eff_params, origin) for r in reqs]
    status, missing, warnings = overall(items, eff_diss)
    return {"element_type": element_type, "source": source, "dissipation": eff_diss,
            "dissipation_source": origin.get("dissipation") or ("solicitud" if dissipation else "por defecto"),
            "status": status, "requirements": items, "missing": missing, "warnings": warnings}
