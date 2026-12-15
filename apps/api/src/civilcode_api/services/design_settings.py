"""Datos base del proyecto: resolución (con fuente de cada valor) y herencia hacia los diseños.

Resolución (`resolve`): cada dato toma el primer valor disponible de
    usuario  →  municipio (hoja empresa; Ae/Ad A-4)  →  tabla NSR-10 (zona A.2.3, Fa/Fv A.2.4, I A.2.5-1)
             →  por defecto (motor / A.3.1.3)  →  sin definir

Herencia (`inherit`): para un diseño de elemento, las capas son
    proyecto (valores resueltos)  →  solicitud (lo que envía el usuario en el POST / re-run)
y la solicitud gana clave por clave (fusión profunda de dicts). El resultado se guarda en la fila
(`options`, `params`, `manual_input`, `dissipation`) junto con una copia de los datos del proyecto
usados y el origen de cada campo heredado (`element_designs.settings_snapshot`), de modo que el
diseño es reproducible aunque los datos base cambien después.
"""

from __future__ import annotations

import copy
from typing import Any

from ..reference import municipios
from ..reference.nsr10_a2 import (
    DISIPACION_MINIMA,
    PerfilFError,
    coeficiente_importancia,
    fa,
    fv,
    zona_amenaza,
)
from ..reference.nsr10_a3 import calcular_R, get_system, validar_sistema_zona
from ..schemas.design_settings import FAMILIAS, DesignSettingsInput

_ORDEN_DISIPACION = {"DMI": 0, "DMO": 1, "DES": 2}
FY_DEFECTO_MPA = 420.0  # engine.design.common.materials.Materials.fy_MPa
AGREGADO_DEFECTO_MM = 19.0  # engine.design.DesignOptions.aggregate_max_mm


def _umbral_cd_defecto() -> float:
    from engine.design.common.checks import UMBRAL_CD

    return float(UMBRAL_CD)


def _v(valor: Any, fuente: str, nota: str | None = None) -> dict[str, Any]:
    if valor is None and fuente != "por defecto":
        fuente = "sin definir"
    out: dict[str, Any] = {"valor": valor, "fuente": fuente}
    if nota:
        out["nota"] = nota
    return out


def _user_or(valor: Any, fallback: dict[str, Any] | None = None) -> dict[str, Any]:
    if valor is not None:
        return _v(valor, "usuario")
    return fallback or _v(None, "sin definir")


# =============================================================================== resolución


def resolve(inp: DesignSettingsInput | dict[str, Any] | None) -> dict[str, Any]:
    """Devuelve {"resuelto": {grupo: {campo: {valor, fuente, nota?}}}, "advertencias": [...], "municipio": {...}|None}."""
    if not isinstance(inp, DesignSettingsInput):
        inp = DesignSettingsInput.model_validate(inp or {})
    warns: list[str] = []
    s = inp.sismo
    mun = municipios.get(s.municipio_codigo) if s.municipio_codigo else None
    if s.municipio_codigo and mun is None:
        warns.append(f"Municipio {s.municipio_codigo} no está en la lista de municipios")

    sismo: dict[str, Any] = {}
    sismo["municipio"] = (_v(f"{mun.municipio} ({mun.departamento})", "usuario") if mun
                          else _v(None, "sin definir"))
    sismo["municipio_codigo"] = _v(mun.codigo if mun else None, "usuario")
    a4 = municipios.a4_difference(mun.codigo) if mun else None
    for k in ("Aa", "Av", "Ae", "Ad"):
        if getattr(s, k) is not None:
            sismo[k] = _v(getattr(s, k), "usuario")
            if mun is not None and getattr(s, k) != getattr(mun, k):
                warns.append(f"{k} = {getattr(s, k)} difiere del valor de referencia para {mun.municipio} "
                             f"({getattr(mun, k)})")
        elif mun is not None:
            nota = None
            if a4 and k in ("Aa", "Av") and a4[k] != getattr(mun, k):
                nota = f"Hoja de la empresa; el Apéndice A-4 da {k} = {a4[k]}"
            sismo[k] = _v(getattr(mun, k), "municipio", nota)
        else:
            sismo[k] = _v(None, "sin definir")
    Aa, Av = sismo["Aa"]["valor"], sismo["Av"]["valor"]
    if a4 and s.Aa is None and s.Av is None:
        menor = mun.Aa < a4["Aa"] or mun.Av < a4["Av"]
        warns.append(f"{mun.municipio}: se usan Aa = {mun.Aa}, Av = {mun.Av} de la hoja de la empresa; "
                     f"el Apéndice A-4 da Aa = {a4['Aa']}, Av = {a4['Av']}"
                     + (" (la hoja es MENOR: lado no conservador, confirme el valor)" if menor else "")
                     + (f"; la zona cambia ({a4['zona']} en el A-4)" if a4["zona"] != mun.zona else ""))

    zona_calc = zona_amenaza(Aa, Av) if Aa is not None and Av is not None else None
    if s.zona is not None:
        sismo["zona"] = _v(s.zona, "usuario")
        if zona_calc and zona_calc != s.zona:
            warns.append(f"Zona '{s.zona}' no corresponde a Aa = {Aa}, Av = {Av} (A.2.3: '{zona_calc}')")
    elif mun is not None and s.Aa is None and s.Av is None:
        sismo["zona"] = _v(mun.zona, "municipio")
    elif zona_calc:
        sismo["zona"] = _v(zona_calc, "tabla", "A.2.3 con Aa y Av")
    else:
        sismo["zona"] = _v(None, "sin definir")

    sismo["perfil_suelo"] = _user_or(s.perfil_suelo)
    for key, func, a, tabla in (("Fa", fa, Aa, "A.2.4-3"), ("Fv", fv, Av, "A.2.4-4")):
        user = getattr(s, key)
        if user is not None:
            nota = f"microzonificación: {s.microzonificacion}" if s.microzonificacion else None
            sismo[key] = _v(user, "usuario", nota)
        elif s.perfil_suelo is not None and a is not None:
            try:
                sismo[key] = _v(func(s.perfil_suelo, a), "tabla", f"Tabla {tabla}, perfil {s.perfil_suelo}")
            except PerfilFError as exc:
                sismo[key] = _v(None, "sin definir", str(exc))
                warns.append(f"{key}: {exc}")
        else:
            sismo[key] = _v(None, "sin definir", "requiere perfil de suelo y coeficiente de aceleración")
    sismo["microzonificacion"] = _user_or(s.microzonificacion)

    sismo["grupo_uso"] = _user_or(s.grupo_uso)
    if s.I is not None:
        sismo["I"] = _v(s.I, "usuario")
        if s.grupo_uso and abs(coeficiente_importancia(s.grupo_uso) - s.I) > 1e-9:
            warns.append(f"I = {s.I} difiere de la Tabla A.2.5-1 para el grupo {s.grupo_uso} "
                         f"({coeficiente_importancia(s.grupo_uso)})")
    elif s.grupo_uso:
        sismo["I"] = _v(coeficiente_importancia(s.grupo_uso), "tabla", "Tabla A.2.5-1")
    else:
        sismo["I"] = _v(None, "sin definir")
    sismo["sistema_estructural"] = _user_or(s.sistema_estructural)
    zona = zona_calc or sismo["zona"]["valor"]  # la que corresponde a Aa/Av manda para el mínimo

    # ── Sistema estructural del catálogo (NSR-10 Título A, Tablas A.3-1 a A.3-4)
    sistema_catalogo = None
    if s.sistema_id is not None:
        try:
            sistema_catalogo = get_system(s.sistema_id)
        except ValueError as exc:
            warns.append(str(exc))
    if sistema_catalogo is not None:
        sismo["sistema_id"] = _v(sistema_catalogo.id, "usuario",
                                 f"{sistema_catalogo.descripcion} ({sistema_catalogo.tabla})")
        if zona:
            warn_zona = validar_sistema_zona(sistema_catalogo.id, zona)
            if warn_zona:
                warns.append(warn_zona)
    else:
        sismo["sistema_id"] = _v(None, "sin definir")

    # R0 — usuario gana; si no, del sistema del catálogo; si no, sin definir.
    if s.R0 is not None:
        sismo["R0"] = _v(s.R0, "usuario")
        if sistema_catalogo and abs(sistema_catalogo.R0 - s.R0) > 1e-6:
            warns.append(
                f"R0 = {s.R0} difiere del valor tabulado para {sistema_catalogo.id} "
                f"({sistema_catalogo.R0}, {sistema_catalogo.tabla})"
            )
    elif sistema_catalogo is not None:
        sismo["R0"] = _v(sistema_catalogo.R0, "tabla", f"{sistema_catalogo.tabla}")
    else:
        sismo["R0"] = _v(None, "sin definir")

    # Factores de irregularidad y redundancia (A.3.3)
    sismo["phi_a"] = _user_or(s.phi_a, _v(1.0, "por defecto", "sin irregularidad en altura (A.3.3.1)"))
    sismo["phi_p"] = _user_or(s.phi_p, _v(1.0, "por defecto", "sin irregularidad en planta (A.3.3.2)"))
    sismo["phi_r"] = _user_or(s.phi_r, _v(1.0, "por defecto", "3 o más líneas de resistencia (A.3.3.3)"))

    # R = R0 · φa · φp · φr
    R0_val = sismo["R0"]["valor"]
    phi_a_val = sismo["phi_a"]["valor"]
    phi_p_val = sismo["phi_p"]["valor"]
    phi_r_val = sismo["phi_r"]["valor"]
    if R0_val is not None and phi_a_val is not None and phi_p_val is not None and phi_r_val is not None:
        try:
            R_val = calcular_R(R0_val, phi_a_val, phi_p_val, phi_r_val)
            sismo["R"] = _v(R_val, "tabla",
                            f"R = R0·φa·φp·φr = {R0_val:.2f}·{phi_a_val:.2f}·{phi_p_val:.2f}·{phi_r_val:.2f}"
                            f" (A.3.3)")
        except ValueError as exc:
            sismo["R"] = _v(None, "sin definir", str(exc))
            warns.append(str(exc))
    else:
        sismo["R"] = _v(None, "sin definir",
                        "Requiere sistema_id (o R0) y los tres factores φa, φp, φr")

    # Disipación: usuario gana; si no, la del sistema; si no, la mínima usual por zona.
    if s.disipacion is not None:
        sismo["disipacion"] = _v(s.disipacion, "usuario")
        if zona and _ORDEN_DISIPACION[s.disipacion] < _ORDEN_DISIPACION[DISIPACION_MINIMA[zona]]:
            warns.append(f"Disipación {s.disipacion} menor que la mínima usual en zona {zona} para concreto "
                         f"reforzado ({DISIPACION_MINIMA[zona]}; A.3.1.3, Tablas A.3-1 a A.3-4)")
    elif sistema_catalogo is not None:
        sismo["disipacion"] = _v(sistema_catalogo.disipacion, "tabla",
                                 f"heredada del sistema {sistema_catalogo.id} ({sistema_catalogo.tabla})")
    elif zona:
        sismo["disipacion"] = _v(DISIPACION_MINIMA[zona], "por defecto",
                                 f"mínima usual en zona {zona} para concreto reforzado (A.3.1.3); "
                                 "confirme según el sistema estructural")
    else:
        sismo["disipacion"] = _v(None, "sin definir")

    m = inp.materiales
    fy = m.fy_MPa
    materiales: dict[str, Any] = {
        "fc_MPa": {k: _user_or(getattr(m.fc_MPa, k)) for k in FAMILIAS},
        "fy_MPa": _user_or(fy, _v(FY_DEFECTO_MPA, "por defecto")),
        "fyt_MPa": _user_or(m.fyt_MPa, _v(fy if fy is not None else FY_DEFECTO_MPA, "por defecto", "igual a fy")),
        "recubrimiento_mm": {
            k: _user_or(getattr(m.recubrimiento_mm, k),
                        _v(None, "por defecto", "el del módulo según C.7.7.1"))
            for k in FAMILIAS
        },
    }

    g = inp.suelo
    suelo = {k: _user_or(getattr(g, k)) for k in SUELO_KEYS}
    if g.q_adm_is_net is None:
        suelo["q_adm_is_net"] = _v(False, "por defecto", "capacidad admisible bruta")
    if g.q_adm_static_kPa is not None and g.q_adm_seismic_kPa is not None and g.q_adm_seismic_kPa < g.q_adm_static_kPa:
        warns.append("q_adm sísmica menor que la estática: verifique el estudio de suelos")
    if g.gamma_sat_kN_m3 is not None and g.gamma_kN_m3 is not None and g.gamma_sat_kN_m3 < g.gamma_kN_m3:
        warns.append("γ saturado menor que γ: verifique el estudio de suelos")

    e = inp.empresa
    empresa = {
        "umbral_cd": _user_or(e.umbral_cd, _v(_umbral_cd_defecto(), "por defecto")),
        "allowed_bars": _user_or(e.allowed_bars, _v(None, "por defecto", "todo el catálogo de barras")),
        "aggregate_max_mm": _user_or(e.aggregate_max_mm, _v(AGREGADO_DEFECTO_MM, "por defecto")),
        "preferencias": _v(e.preferencias, "usuario") if e.preferencias else _v({}, "por defecto"),
    }
    return {
        "resuelto": {"sismo": sismo, "materiales": materiales, "suelo": suelo, "empresa": empresa},
        "advertencias": warns,
        "municipio": mun.as_dict() if mun else None,
    }


SUELO_KEYS = ("estudio", "q_adm_static_kPa", "q_adm_seismic_kPa", "q_adm_is_net", "gamma_kN_m3",
              "gamma_sat_kN_m3", "mu_base", "Df_m", "phi_deg", "K0", "nivel_freatico_m", "a_max_g")


def values_of(resuelto: dict[str, Any]) -> dict[str, Any]:
    """{grupo: {campo: valor}} (familias anidadas) a partir de la estructura con fuentes."""
    def unwrap(node: Any) -> Any:
        if isinstance(node, dict) and "fuente" in node and "valor" in node:
            return node["valor"]
        if isinstance(node, dict):
            return {k: unwrap(v) for k, v in node.items()}
        return node
    return unwrap(resuelto)


def sources_of(resuelto: dict[str, Any], prefix: str = "") -> dict[str, str]:
    """{"sismo.Aa": "municipio", "materiales.fc_MPa.columnas": "usuario", ...}."""
    out: dict[str, str] = {}
    for k, node in resuelto.items():
        path = f"{prefix}{k}"
        if isinstance(node, dict) and "fuente" in node and "valor" in node:
            out[path] = node["fuente"]
        elif isinstance(node, dict):
            out.update(sources_of(node, path + "."))
    return out


# =============================================================================== herencia

# Familia de materiales de cada tipo de elemento (f'c y recubrimiento).
FAMILIA_POR_TIPO: dict[str, str | None] = {
    "beam": "vigas",
    "column": "columnas",
    "wall": "muros",
    "footing": "cimentacion",
    "pile_cap": "cimentacion",
    "pier": "cimentacion",
    "grade_beam": "cimentacion",
    "retaining_wall": "muros",
    "basement_wall": "muros",
    "slab": "losas",
    "joist": "losas",
    "stair": "losas",
    "nonstructural_wall": None,  # mampostería: el f'c que usa es el de la losa de anclaje
}
# Tipos cuyo recubrimiento va en la entrada (no en DesignOptions.clear_cover_mm).
_COVER_IN_INPUT = {"footing": "cover_mm", "pier": "cover_mm", "grade_beam": "clear_cover_mm"}

# Rutas de la entrada manual que se completan con datos del proyecto, por tipo:
#   (ruta en la entrada, ruta en los datos resueltos, crear el objeto padre si falta)
# Regla: se completan claves FALTANTES; los objetos opcionales solo se completan si la entrada ya
# los trae (no se activan verificaciones que el usuario no pidió).
_SOIL_FOOTING = [
    ("soil.q_adm_static_kPa", "suelo.q_adm_static_kPa", True),
    ("soil.q_adm_seismic_kPa", "suelo.q_adm_seismic_kPa", True),
    ("soil.q_adm_is_net", "suelo.q_adm_is_net", True),
    ("soil.gamma_kN_m3", "suelo.gamma_kN_m3", True),
    ("soil.mu_base", "suelo.mu_base", True),
]
INPUT_MAP: dict[str, list[tuple[str, str, bool]]] = {
    "footing": _SOIL_FOOTING + [("Df_m", "suelo.Df_m", True), ("Aa", "sismo.Aa", True)],
    "pile_cap": [("Df_m", "suelo.Df_m", True), ("gamma_soil_kN_m3", "suelo.gamma_kN_m3", True),
                 ("Aa", "sismo.Aa", True)],
    "grade_beam": [("tie.Aa", "sismo.Aa", False)],
    "retaining_wall": [
        ("foundation.phi_deg", "suelo.phi_deg", False),
        ("foundation.gamma_kN_m3", "suelo.gamma_kN_m3", False),
        ("foundation.q_adm_static_kPa", "suelo.q_adm_static_kPa", False),
        ("foundation.q_adm_seismic_kPa", "suelo.q_adm_seismic_kPa", False),
        ("foundation.q_adm_is_net", "suelo.q_adm_is_net", False),
        ("foundation.mu_base", "suelo.mu_base", False),
        ("backfill.phi_deg", "suelo.phi_deg", False),
        ("backfill.gamma_kN_m3", "suelo.gamma_kN_m3", False),
        ("backfill.gamma_sat_kN_m3", "suelo.gamma_sat_kN_m3", False),
    ],
    "basement_wall": [
        ("soil.gamma_kN_m3", "suelo.gamma_kN_m3", True),
        ("soil.phi_deg", "suelo.phi_deg", True),
        ("soil.K0", "suelo.K0", True),
        ("soil.gamma_sat_kN_m3", "suelo.gamma_sat_kN_m3", True),
        ("seismic.a_max_g", "suelo.a_max_g", False),
    ],
    "nonstructural_wall": [
        ("site.Aa", "sismo.Aa", True),
        ("site.Av", "sismo.Av", True),
        ("site.Fa", "sismo.Fa", True),
        ("site.I", "sismo.I", True),
        ("site.use_group", "sismo.grupo_uso", True),
        ("masonry.fy_MPa", "materiales.fy_MPa", False),
        ("anchor_slab.fc_MPa", "materiales.fc_MPa.losas", False),
    ],
}
_HAS_MATERIALS = {t for t, fam in FAMILIA_POR_TIPO.items() if fam is not None}

# Parámetros de los adapters de modelo (worker) que se heredan, por tipo.
PARAMS_MAP: dict[str, list[tuple[str, str]]] = {
    "footing": [
        ("soil.q_adm_static_kPa", "suelo.q_adm_static_kPa"),
        ("soil.q_adm_seismic_kPa", "suelo.q_adm_seismic_kPa"),
        ("soil.q_adm_is_net", "suelo.q_adm_is_net"),
        ("soil.gamma_kN_m3", "suelo.gamma_kN_m3"),
        ("soil.mu_base", "suelo.mu_base"),
        ("Df_m", "suelo.Df_m"),
        ("Aa", "sismo.Aa"),
    ],
}


def _get(d: dict[str, Any], path: str) -> Any:
    cur: Any = d
    for p in path.split("."):
        if not isinstance(cur, dict) or p not in cur:
            return None
        cur = cur[p]
    return cur


def _has(d: dict[str, Any], path: str) -> bool:
    cur: Any = d
    for p in path.split("."):
        if not isinstance(cur, dict) or p not in cur:
            return False
        cur = cur[p]
    return True


def _set(d: dict[str, Any], path: str, value: Any) -> None:
    parts = path.split(".")
    cur = d
    for p in parts[:-1]:
        cur = cur.setdefault(p, {})
    cur[parts[-1]] = value


def deep_merge(base: dict[str, Any], over: dict[str, Any]) -> dict[str, Any]:
    """`over` gana clave por clave; los dicts se fusionan recursivamente."""
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def _leaf_paths(d: dict[str, Any], prefix: str = "") -> list[str]:
    out: list[str] = []
    for k, v in d.items():
        p = f"{prefix}{k}"
        if isinstance(v, dict) and v:
            out.extend(_leaf_paths(v, p + "."))
        else:
            out.append(p)
    return out


def project_layer(element_type: str, resolved: dict[str, Any], *, manual_input: dict[str, Any] | None
                  ) -> tuple[dict[str, Any], dict[str, str]]:
    """Capa «proyecto» para un tipo de elemento.

    Devuelve ({"dissipation", "options", "params", "input"}, {ruta destino: ruta en datos base}).
    Solo incluye valores definidos (nunca inventa: lo «sin definir» no se hereda).
    `manual_input` (la entrada de la solicitud) decide qué objetos opcionales completar.
    """
    vals = values_of(resolved)
    src = sources_of(resolved)
    layer: dict[str, Any] = {"options": {}, "params": {}, "input": {}}
    origin: dict[str, str] = {}

    def put(section: str, path: str, settings_path: str) -> None:
        v = _get(vals, settings_path)
        if v is None or src.get(settings_path) == "sin definir":
            return
        if settings_path == "materiales.fyt_MPa" and src.get(settings_path) == "por defecto":
            return  # el motor ya toma fyt = fy
        _set(layer[section], path, copy.deepcopy(v))
        origin[f"{section}.{path}"] = settings_path

    if _get(vals, "sismo.disipacion"):
        layer["dissipation"] = vals["sismo"]["disipacion"]
        origin["dissipation"] = "sismo.disipacion"

    # DesignOptions: criterios de empresa y recubrimiento de la familia.
    put("options", "umbral_cd", "empresa.umbral_cd")
    put("options", "aggregate_max_mm", "empresa.aggregate_max_mm")
    put("options", "allowed_bars", "empresa.allowed_bars")
    if vals["empresa"].get("preferencias"):
        put("options", "company", "empresa.preferencias")
    fam = FAMILIA_POR_TIPO.get(element_type)
    if fam and element_type not in _COVER_IN_INPUT:
        put("options", "clear_cover_mm", f"materiales.recubrimiento_mm.{fam}")

    # Parámetros de los adapters de modelo.
    if fam:
        put("params", "fy_MPa", "materiales.fy_MPa")
        put("params", "fyt_MPa", "materiales.fyt_MPa")
        # f'c del proyecto = respaldo: el material ETABS de la sección tiene prioridad en el adapter.
        put("params", "fc_default_MPa", f"materiales.fc_MPa.{fam}")
    for dst, sp in PARAMS_MAP.get(element_type, []):
        put("params", dst, sp)
    if element_type == "footing":
        put("params", "cover_mm", "materiales.recubrimiento_mm.cimentacion")

    # Entrada manual: se completan claves faltantes.
    if manual_input is not None:
        if element_type in _HAS_MATERIALS:
            put("input", "materials.fc_MPa", f"materiales.fc_MPa.{fam}")
            put("input", "materials.fy_MPa", "materiales.fy_MPa")
            put("input", "materials.fyt_MPa", "materiales.fyt_MPa")
        for dst, sp, create in INPUT_MAP.get(element_type, []):
            parent = dst.rsplit(".", 1)[0] if "." in dst else None
            if parent and not create and not isinstance(_get(manual_input, parent), dict):
                continue
            put("input", dst, sp)
        if element_type in _COVER_IN_INPUT:
            put("input", _COVER_IN_INPUT[element_type], f"materiales.recubrimiento_mm.{fam}")
    return layer, origin


def inherit(
    element_type: str,
    settings: dict[str, Any] | None,
    request: dict[str, Any],
    *,
    resolved: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Fusiona proyecto → solicitud. `request` = {"dissipation", "options", "params", "input"} (None = no enviado).

    Devuelve {"dissipation", "options", "params", "input", "snapshot"} donde `snapshot` es lo que se
    guarda en `element_designs.settings_snapshot`:
        heredado: bool
        proyecto: datos base resueltos usados ({grupo: {campo: {valor, fuente, nota?}}})
        solicitud: la capa del usuario (para re-ejecutar con otros datos base)
        origen:   {"options.umbral_cd": "proyecto:empresa.umbral_cd", "params.fy_MPa": ..., "dissipation": ...}
                  campos de la fila que vienen del proyecto (lo demás vino de la solicitud o del motor)
    """
    if resolved is None:
        resolved = resolve(settings)["resuelto"]
    manual = request.get("input")
    layer, origin = project_layer(element_type, resolved, manual_input=manual)

    req_opts = request.get("options") or {}
    req_params = request.get("params") or {}
    options = deep_merge(layer["options"], req_opts)
    params = deep_merge(layer["params"], req_params)
    inp = deep_merge(layer["input"], manual) if manual is not None else None

    used: dict[str, str] = {}
    for dst, sp in origin.items():
        section, _, path = dst.partition(".")
        if section == "dissipation":
            continue
        req = {"options": req_opts, "params": req_params, "input": manual or {}}[section]
        if section == "input" and manual is None:
            continue
        if not _has(req, path) and not any(_has(req, p) and not isinstance(_get(req, p), dict)
                                           for p in _prefixes(path)):
            used[dst] = f"proyecto:{sp}"
    if request.get("dissipation"):
        dissipation, d_origin = request["dissipation"], "solicitud"
    elif layer.get("dissipation"):
        dissipation, d_origin = layer["dissipation"], f"proyecto:{origin['dissipation']}"
    else:
        dissipation, d_origin = "DES", "por defecto"
    used["dissipation"] = d_origin

    snapshot = {
        "heredado": True,
        "proyecto": copy.deepcopy(resolved),
        "solicitud": {k: copy.deepcopy(request.get(k)) for k in ("dissipation", "options", "params", "input")},
        "origen": used,
    }
    return {"dissipation": dissipation, "options": options, "params": params, "input": inp, "snapshot": snapshot}


def _prefixes(path: str) -> list[str]:
    """Rutas padre que, si la solicitud define como no-dict, tapan la ruta (p. ej. 'soil' = None)."""
    parts = path.split(".")
    return [".".join(parts[:i]) for i in range(1, len(parts))]


def no_inheritance(request: dict[str, Any]) -> dict[str, Any]:
    """La solicitud tal cual (datos base desactivados)."""
    return {
        "dissipation": request.get("dissipation") or "DES",
        "options": copy.deepcopy(request.get("options") or {}),
        "params": copy.deepcopy(request.get("params") or {}),
        "input": copy.deepcopy(request.get("input")),
        "snapshot": {
            "heredado": False,
            "solicitud": {k: copy.deepcopy(request.get(k)) for k in ("dissipation", "options", "params", "input")},
            "origen": {"dissipation": "solicitud" if request.get("dissipation") else "por defecto"},
        },
    }
