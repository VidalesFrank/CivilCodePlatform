"""Catálogo de «Datos requeridos» por tipo de elemento (docs/product/flujo-proyecto.md §4).

Cada adapter (y `ManualAdapter` por tipo) declara una lista de `Requirement`. El catálogo se
expone en la API (`GET /design-types/{type}/requirements`) y alimenta el semáforo de
preparación (`GET /buildings/revisions/{id}/design-readiness`): cada requisito se evalúa por su
`id` en `civilcode_api.services.design_readiness`.

kind:
    model_table      dato del modelo `.e2k` importado (geometría, secciones, piers, combinaciones)
    results_table    tabla de resultados ETABS subida en un paquete `.xlsx` (nombres exactos ETABS)
    project_setting  dato base del proyecto (heredado; se puede sobrescribir con `params`)
    user_param       decisión del ingeniero en el diseño (`params` de la petición)
    manual_input     entrada del módulo digitada (`input` / `demands` de la petición)

required: True/False, o por nivel de disipación en `required_by_level` (p. ej. la combinación
gravitacional de vigas solo se exige en DES/DMO).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

Kind = Literal["model_table", "results_table", "project_setting", "user_param", "manual_input"]
LEVELS = ("DES", "DMO", "DMI")

ETABS_SHOW_TABLES = (
    "ETABS: Display > Show Tables… → en los resultados de análisis marque «{table}» → elija las "
    "combinaciones (Load Patterns/Cases/Combos) → exporte la tabla a Excel desde la ventana de tablas. "
    "Unidades kN y m. Suba el .xlsx como paquete de resultados de la revisión (puede traer varias tablas)."
)
E2K_HINT = "Viene del modelo: ETABS File > Export > ETABS .e2k Text File, e impórtelo como revisión del edificio."


@dataclass(frozen=True)
class Requirement:
    id: str
    kind: Kind
    label: str
    how_to: str
    etabs_tables: tuple[str, ...] = ()
    required: bool = True
    required_by_level: dict[str, bool] | None = None
    params: tuple[str, ...] = ()  # claves de `params` que lo satisfacen (sobrescritura)
    settings: tuple[str, ...] = ()  # rutas en los datos base del proyecto (services.design_settings, p. ej. "suelo.Df_m")
    note: str = ""

    def required_for(self, dissipation: str | None) -> bool:
        if self.required_by_level and dissipation:
            return bool(self.required_by_level.get(dissipation.upper(), self.required))
        return self.required

    def to_json(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "kind": self.kind,
            "label": self.label,
            "etabs_tables": list(self.etabs_tables),
            "required": self.required,
            "required_by_level": dict(self.required_by_level) if self.required_by_level else
            {lv: self.required for lv in LEVELS},
            "params": list(self.params),
            "settings": list(self.settings),
            "how_to": self.how_to,
            "note": self.note,
        }


def _tables_hint(*tables: str) -> str:
    return ETABS_SHOW_TABLES.format(table="», «".join(tables))


# =============================================================================== piezas comunes

COMBINATIONS = Requirement(
    "model.combinations", "model_table", "Definiciones de combinaciones de carga (.e2k)",
    E2K_HINT + " El .e2k trae $ LOAD COMBINATIONS; CivilCode las clasifica en servicio / mayoradas / "
    "sísmicas (corregible en la revisión).",
    required=False, params=("seismic_combos",),
    note="Sin definiciones, las combinaciones sísmicas se infieren por el nombre.",
)
FY = Requirement(
    "setting.fy", "project_setting", "Acero de refuerzo fy (y fyt)",
    "Datos base del proyecto → materiales por defecto, o params.fy_MPa. El modelo ETABS no trae el acero "
    "de refuerzo.",
    required=False, params=("fy_MPa",), settings=("materiales.fy_MPa",),
    note="Si falta se usa fy = 420 MPa y se anota en la memoria.",
)
DISSIPATION = Requirement(
    "setting.dissipation", "project_setting", "Nivel de disipación de energía (DES/DMO/DMI)",
    "Datos base del proyecto → sistema estructural (NSR-10 A.3), o el campo `dissipation` del diseño.",
    required=False, settings=("sismo.disipacion",),
)
SOIL = Requirement(
    "setting.soil", "project_setting", "Estudio de suelos: q admisible (estática y sísmica), γ del suelo",
    "Datos base del proyecto → estudio de suelos (Título H), o params.soil "
    "{q_adm_static_kPa, gamma_kN_m3, q_adm_seismic_kPa}.",
    params=("soil",), settings=("suelo.q_adm_static_kPa",),
)
DF = Requirement(
    "setting.Df", "project_setting", "Profundidad de desplante Df",
    "Datos base del proyecto → estudio de suelos, o params.Df_m.",
    params=("Df_m",), settings=("suelo.Df_m",),
)
SEISMIC_SETTINGS = Requirement(
    "setting.seismic", "project_setting", "Amenaza sísmica: Aa, Av, Fa, coeficiente de importancia I",
    "Datos base del proyecto → municipio (NSR-10 Apéndice A-4), perfil de suelo y grupo de uso.",
    params=("Aa",), settings=("sismo.Aa",),
)
JOINT_REACTIONS_OPT = Requirement(
    "results.joint_reactions", "results_table", "Reacciones en la base (Joint Reactions)",
    _tables_hint("Joint Reactions") + " Mientras no se arme desde el modelo, digite las cargas en el formulario.",
    etabs_tables=("Joint Reactions",), required=False,
)
DSD = {"DES": True, "DMO": True, "DMI": False}


def _manual(demands_required: bool) -> tuple[Requirement, ...]:
    out = [Requirement(
        "manual.input", "manual_input", "Entrada del módulo (geometría, materiales y datos propios)",
        "Formulario del módulo (o `input` JSON, esquema en GET /design-types/{type}).",
    )]
    if demands_required:
        out.append(Requirement(
            "manual.demands", "manual_input", "Demandas por combinación (P > 0 compresión)",
            "Digitadas o pegadas desde Excel en el formulario (`demands`).",
        ))
    return tuple(out)


# =============================================================================== por tipo (modelo)

BEAM = (
    Requirement("model.beams", "model_table", "Vigas del modelo: geometría, secciones y apoyos", E2K_HINT),
    Requirement("results.element_forces_beams", "results_table", "Fuerzas en vigas (Element Forces - Beams)",
                _tables_hint("Element Forces - Beams"), etabs_tables=("Element Forces - Beams",)),
    COMBINATIONS,
    Requirement(
        "param.gravity_combo", "user_param", "Combinación gravitacional para el cortante por capacidad",
        "Nombre de la combinación (p. ej. 1.2D+1.0L) en params.gravity_combo, o carga params.wu_kN_m. "
        "CivilCode sugiere una a partir de las combinaciones del .e2k.",
        required=False, required_by_level=DSD, params=("gravity_combo", "wu_kN_m"),
    ),
    FY,
    DISSIPATION,
)

COLUMN = (
    Requirement("model.columns", "model_table", "Columnas del modelo: geometría y secciones", E2K_HINT),
    Requirement("model.local_axes", "model_table", "Ejes locales de las columnas (ángulo)",
                E2K_HINT + " Revisiones importadas antes de guardar el ángulo: reimporte el modelo.",
                required=False, note="Sin ángulo se supone θ = 0."),
    Requirement("results.element_forces_columns", "results_table", "Fuerzas en columnas (Element Forces - Columns)",
                _tables_hint("Element Forces - Columns"), etabs_tables=("Element Forces - Columns",)),
    COMBINATIONS,
    Requirement("param.slenderness", "user_param", "Esbeltez: factores k y pórtico desplazable o no",
                "params.slenderness {k2, k3, sway, …}; sin él no se evalúa la esbeltez (C.10.10).",
                required=False, params=("slenderness",)),
    FY,
    DISSIPATION,
)

WALL = (
    Requirement("model.piers", "model_table", "Muros con etiqueta de pier y espesor",
                E2K_HINT + " Asigne piers en ETABS (Assign > Shell > Pier Label)."),
    Requirement("results.pier_forces", "results_table", "Fuerzas de pier (Pier Forces, Top/Bottom por piso)",
                _tables_hint("Pier Forces"), etabs_tables=("Pier Forces",),
                note="Alternativa: `demands` (WallDemand con story y location)."),
    Requirement(
        "param.delta_u", "user_param", "Desplazamiento de diseño δu en el tope (método de deformaciones)",
        "params.delta_u_m. Referencia: tablas «Story Drifts» o «Diaphragm Center of Mass Displacements» "
        "del paquete de resultados.",
        etabs_tables=("Story Drifts", "Diaphragm Center of Mass Displacements"),
        required=False, required_by_level=DSD, params=("delta_u_m",),
        note="No se exige si params.eb_method = 'stress'.",
    ),
    Requirement("setting.fc_wall", "project_setting", "f'c de los muros",
                "Datos base del proyecto → f'c por tipo de elemento, o params.fc_MPa (las shells del .e2k "
                "no traen el material al diseño).",
                params=("fc_MPa", "fc_default_MPa"), settings=("materiales.fc_MPa.muros",)),
    COMBINATIONS,
    FY,
    DISSIPATION,
)

FOOTING = (
    Requirement("model.base_columns", "model_table", "Columnas que llegan a la base", E2K_HINT),
    Requirement(
        "results.base_reactions", "results_table", "Reacciones en la base (Joint Reactions)",
        _tables_hint("Joint Reactions") + " Si falta, se usan las fuerzas de la base de las columnas "
        "(Element Forces - Columns).",
        etabs_tables=("Joint Reactions", "Element Forces - Columns"),
    ),
    Requirement(
        "model.service_factored_combos", "model_table", "Combinaciones de servicio (suelo) y mayoradas (concreto)",
        "Se toman de la clasificación de combinaciones del .e2k, o params.service_combos / params.factored_combos.",
        params=("service_combos", "factored_combos"),
    ),
    SOIL,
    DF,
    Requirement("setting.Aa", "project_setting", "Aa (fuerza de vigas de amarre)",
                "Datos base del proyecto → amenaza sísmica, o params.Aa.", required=False,
                params=("Aa",), settings=("sismo.Aa",)),
    COMBINATIONS,
    FY,
)

# =============================================================================== tipos manuales

def manual_requirements(element_type: str, demands_required: bool = True) -> tuple[Requirement, ...]:
    base = _manual(demands_required)
    extra: tuple[Requirement, ...] = ()
    if element_type in ("pier", "pile_cap"):
        extra = (SOIL, JOINT_REACTIONS_OPT)
    elif element_type == "grade_beam":
        extra = (
            JOINT_REACTIONS_OPT,
            Requirement("param.settlement", "manual_input", "Asentamiento diferencial entre zapatas",
                        "Dato del estudio de suelos: `settlement` en la entrada del módulo.", required=False),
            SEISMIC_SETTINGS,
        )
    elif element_type in ("retaining_wall", "basement_wall"):
        extra = (Requirement(
            "setting.soil_pressure", "project_setting", "Suelo: φ, γ, K₀/empujes, q admisible, nivel freático",
            "Datos base del proyecto → estudio de suelos (Título H); se copian a la entrada del muro.",
            settings=("suelo.phi_deg",),
        ),)
    elif element_type in ("nonstructural_wall", "stair"):
        extra = (SEISMIC_SETTINGS,) if element_type == "nonstructural_wall" else ()
    return base + extra + (DISSIPATION,)


def catalog_json(reqs: tuple[Requirement, ...] | list[Requirement]) -> list[dict[str, Any]]:
    return [r.to_json() for r in reqs]


__all__ = [
    "BEAM",
    "COLUMN",
    "FOOTING",
    "Requirement",
    "WALL",
    "catalog_json",
    "manual_requirements",
]
