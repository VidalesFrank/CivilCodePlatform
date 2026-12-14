"""Datos base del proyecto: resolución con fuentes, CRUD + validación + permisos, referencia y herencia."""

from __future__ import annotations

from uuid import UUID

import pytest

from civilcode_api.schemas.design_settings import DesignSettingsInput
from civilcode_api.services.design_settings import deep_merge, inherit, resolve, values_of

STAIR_INPUT = {  # sin f'c: lo pone el proyecto (losas)
    "materials": {},
    "geometry": {"tread_m": 0.28, "riser_m": 0.175, "n_steps": 10, "landing_top_m": 1.2},
    "loads": {"finish_kN_m2": 1.5, "live_kN_m2": 3.0},
}

SETTINGS = {
    "sismo": {"municipio_codigo": "05001", "perfil_suelo": "D", "grupo_uso": "II",
              "sistema_estructural": "Pórtico de concreto resistente a momentos", "R0": 5.0},
    "materiales": {"fc_MPa": {"columnas": 28, "vigas": 21, "losas": 21, "cimentacion": 21},
                   "fy_MPa": 420, "recubrimiento_mm": {"vigas": 40}},
    "suelo": {"q_adm_static_kPa": 150, "q_adm_seismic_kPa": 200, "gamma_kN_m3": 18, "Df_m": 1.5,
              "mu_base": 0.45, "phi_deg": 30, "K0": 0.5},
    "empresa": {"umbral_cd": 0.95, "allowed_bars": ["#4", "#5", "#6"], "preferencias": {"estribo_min": "#3"}},
}


# =============================================================================== resolución (sin BD)


def test_resolve_municipio_tablas_y_defectos():
    r = resolve(SETTINGS)
    s, m, e = r["resuelto"]["sismo"], r["resuelto"]["materiales"], r["resuelto"]["empresa"]
    assert s["Aa"] == {"valor": 0.15, "fuente": "municipio"}
    assert s["Av"]["valor"] == 0.20 and s["Ae"]["valor"] == 0.13 and s["Ad"]["valor"] == 0.07
    assert s["zona"] == {"valor": "intermedia", "fuente": "municipio"}
    # Tabla A.2.4-3 perfil D, Aa = 0.15 → 1.5 ; Tabla A.2.4-4 perfil D, Av = 0.20 → 2.0
    assert s["Fa"]["valor"] == pytest.approx(1.5) and s["Fa"]["fuente"] == "tabla"
    assert s["Fv"]["valor"] == pytest.approx(2.0) and s["Fv"]["fuente"] == "tabla"
    assert s["I"] == {"valor": 1.10, "fuente": "tabla", "nota": "Tabla A.2.5-1"}
    assert s["disipacion"]["valor"] == "DMO" and s["disipacion"]["fuente"] == "por defecto"
    assert s["R0"] == {"valor": 5.0, "fuente": "usuario"}
    assert m["fc_MPa"]["columnas"] == {"valor": 28, "fuente": "usuario"}
    assert m["fc_MPa"]["muros"]["fuente"] == "sin definir"
    assert m["fyt_MPa"]["valor"] == 420 and m["fyt_MPa"]["fuente"] == "por defecto"
    assert m["recubrimiento_mm"]["vigas"]["valor"] == 40
    assert m["recubrimiento_mm"]["columnas"] == {"valor": None, "fuente": "por defecto",
                                                  "nota": "el del módulo según C.7.7.1"}
    assert e["umbral_cd"]["valor"] == 0.95 and e["aggregate_max_mm"]["fuente"] == "por defecto"
    assert r["advertencias"] == []
    assert r["municipio"]["municipio"] == "Medellín"


def test_resolve_usuario_gana_y_advierte():
    r = resolve({"sismo": {"municipio_codigo": "05001", "Aa": 0.25, "zona": "baja", "Fa": 1.3,
                           "microzonificacion": "Microzonificación de Medellín 2008", "perfil_suelo": "D",
                           "disipacion": "DMI", "grupo_uso": "IV", "I": 1.25}})
    s = r["resuelto"]["sismo"]
    assert s["Aa"] == {"valor": 0.25, "fuente": "usuario"}
    assert s["Av"]["fuente"] == "municipio"
    assert s["zona"]["fuente"] == "usuario"
    assert s["Fa"]["fuente"] == "usuario" and "Microzonificación" in s["Fa"]["nota"]
    assert s["Fv"]["fuente"] == "tabla"
    w = " | ".join(r["advertencias"])
    assert "Aa = 0.25 difiere" in w and "Zona 'baja'" in w and "Disipación DMI" in w and "I = 1.25" in w


def test_resolve_perfil_f_y_capital_con_diferencia():
    r = resolve({"sismo": {"municipio_codigo": "54001", "perfil_suelo": "F"}})
    s = r["resuelto"]["sismo"]
    assert s["Fa"]["valor"] is None and "A.2.10" in s["Fa"]["nota"]
    # Hoja de la empresa: Av = 0.30; el Apéndice A-4 da 0.25 (queda como nota).
    assert s["Av"]["valor"] == 0.30 and "Apéndice A-4" in s["Av"]["nota"] and "0.25" in s["Av"]["nota"]
    assert any("Cúcuta" in w for w in r["advertencias"])
    # Hoja menor que el A-4 y con cambio de zona: aviso explícito de lado no conservador.
    w = " ".join(resolve({"sismo": {"municipio_codigo": "18150"}})["advertencias"])
    assert "no conservador" in w and "intermedia en el A-4" in w
    assert any("Fa:" in w for w in r["advertencias"])


def test_resolve_vacio_todo_sin_definir_o_defecto():
    r = resolve({})
    s = r["resuelto"]["sismo"]
    assert all(s[k]["fuente"] == "sin definir" for k in ("Aa", "Av", "zona", "Fa", "I", "disipacion"))
    assert r["resuelto"]["materiales"]["fy_MPa"] == {"valor": 420.0, "fuente": "por defecto"}


def test_input_validacion():
    with pytest.raises(ValueError):
        DesignSettingsInput.model_validate({"materiales": {"fc_MPa": {"vigas": 12}}})
    with pytest.raises(ValueError):
        DesignSettingsInput.model_validate({"empresa": {"allowed_bars": ["#4", "#99"]}})
    with pytest.raises(ValueError):
        DesignSettingsInput.model_validate({"sismo": {"Aa": 1.5}})
    with pytest.raises(ValueError):
        DesignSettingsInput.model_validate({"sismo": {"municipio_codigo": "Medellín"}})
    with pytest.raises(ValueError):
        DesignSettingsInput.model_validate({"sismo": {"perfil": "D"}})  # campo desconocido


# =============================================================================== herencia (sin BD)


def test_inherit_precedencia_solicitud_gana():
    out = inherit("footing", SETTINGS, {
        "dissipation": None,
        "options": {"umbral_cd": 0.9},
        "params": {"soil": {"q_adm_static_kPa": 250}, "service_combos": ["D+L"]},
        "input": None,
    })
    assert out["dissipation"] == "DMO"
    assert out["options"] == {"umbral_cd": 0.9, "aggregate_max_mm": 19.0, "allowed_bars": ["#4", "#5", "#6"],
                              "company": {"estribo_min": "#3"}}
    p = out["params"]
    assert p["soil"] == {"q_adm_static_kPa": 250, "q_adm_seismic_kPa": 200, "q_adm_is_net": False,
                         "gamma_kN_m3": 18, "mu_base": 0.45}
    assert p["Df_m"] == 1.5 and p["Aa"] == 0.15 and p["fc_default_MPa"] == 21 and p["fy_MPa"] == 420
    assert "fyt_MPa" not in p  # fyt por defecto = fy: lo decide el motor
    assert p["service_combos"] == ["D+L"]
    o = out["snapshot"]["origen"]
    assert o["dissipation"] == "proyecto:sismo.disipacion"
    assert "options.umbral_cd" not in o and o["options.allowed_bars"] == "proyecto:empresa.allowed_bars"
    assert "params.soil.q_adm_static_kPa" not in o
    assert o["params.soil.gamma_kN_m3"] == "proyecto:suelo.gamma_kN_m3"
    assert out["snapshot"]["solicitud"]["params"]["soil"] == {"q_adm_static_kPa": 250}
    assert out["snapshot"]["proyecto"]["sismo"]["Aa"]["fuente"] == "municipio"


def test_inherit_entrada_manual_completa_faltantes():
    out = inherit("stair", SETTINGS, {"dissipation": "DES", "options": {}, "params": {},
                                      "input": {**STAIR_INPUT, "materials": {"fy_MPa": 280}}})
    assert out["dissipation"] == "DES" and out["snapshot"]["origen"]["dissipation"] == "solicitud"
    assert out["input"]["materials"] == {"fc_MPa": 21, "fy_MPa": 280}
    assert out["input"]["geometry"] == STAIR_INPUT["geometry"]
    assert out["snapshot"]["origen"]["input.materials.fc_MPa"] == "proyecto:materiales.fc_MPa.losas"
    assert "input.materials.fy_MPa" not in out["snapshot"]["origen"]

    # Objetos opcionales: solo se completan si la entrada ya los trae.
    rw = inherit("retaining_wall", SETTINGS, {"input": {"backfill": {"theory": "rankine"}}})
    assert rw["input"]["backfill"] == {"theory": "rankine", "phi_deg": 30, "gamma_kN_m3": 18}
    assert "foundation" not in rw["input"]
    nsw = inherit("nonstructural_wall", SETTINGS, {"input": {"site": {"Sa_g": 0.5}}})
    assert nsw["input"]["site"] == {"Sa_g": 0.5, "Aa": 0.15, "Av": 0.20, "Fa": pytest.approx(1.5),
                                    "I": 1.10, "use_group": "II"}
    assert "materials" not in nsw["input"]


def test_inherit_sin_datos_base_no_inventa():
    out = inherit("column", {}, {"options": {}, "params": {}, "input": None})
    assert out["dissipation"] == "DES" and out["snapshot"]["origen"]["dissipation"] == "por defecto"
    assert "fc_default_MPa" not in out["params"]
    assert out["params"] == {"fy_MPa": 420.0}
    assert set(out["options"]) == {"umbral_cd", "aggregate_max_mm"}


def test_deep_merge():
    assert deep_merge({"a": {"b": 1, "c": 2}, "d": 1}, {"a": {"b": 3}, "d": None}) == {"a": {"b": 3, "c": 2}, "d": None}


# =============================================================================== API


def _url(team, suffix=""):
    return f"/api/v1/projects/{team.project_id}/design-settings{suffix}"


def test_settings_crud(api_client, team):
    r = api_client.get(_url(team))
    assert r.status_code == 200, r.text
    assert r.json()["entrada"]["sismo"]["municipio_codigo"] is None
    assert r.json()["resuelto"]["sismo"]["Aa"]["fuente"] == "sin definir"

    r = api_client.put(_url(team), json=SETTINGS)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["municipio"]["codigo"] == "05001"
    assert body["resuelto"]["sismo"]["Fv"]["valor"] == pytest.approx(2.0)
    assert body["entrada"]["materiales"]["fc_MPa"]["columnas"] == 28

    again = api_client.get(_url(team)).json()
    assert again["resuelto"] == body["resuelto"]

    # PUT reemplaza: lo omitido vuelve a «sin definir» / por defecto.
    r = api_client.put(_url(team), json={"sismo": {"municipio_codigo": "76001"}})
    assert r.status_code == 200
    assert r.json()["resuelto"]["sismo"]["Aa"]["valor"] == 0.25
    assert r.json()["resuelto"]["materiales"]["fc_MPa"]["columnas"]["fuente"] == "sin definir"


def test_settings_validacion(api_client, team):
    assert api_client.put(_url(team), json={"sismo": {"municipio_codigo": "99999"}}).status_code == 422
    assert api_client.put(_url(team), json={"materiales": {"fc_MPa": {"vigas": 5}}}).status_code == 422
    assert api_client.put(_url(team), json={"suelo": {"q_adm_static_kPa": -1}}).status_code == 422
    assert api_client.put(_url(team), json={"otro": {}}).status_code == 422


def test_settings_permisos(api_client, team):
    api_client.state["user"] = team.outsider_id
    assert api_client.get(_url(team)).status_code == 403
    assert api_client.put(_url(team), json={}).status_code == 403
    r = api_client.post(f"/api/v1/projects/{team.project_id}/element-designs",
                        json={"element_type": "stair", "input": STAIR_INPUT, "run": False})
    assert r.status_code == 403


def test_reference_endpoints(api_client):
    r = api_client.get("/api/v1/reference/municipios", params={"q": "medellin"})
    assert r.status_code == 200 and r.json()[0]["codigo"] == "05001"
    assert api_client.get("/api/v1/reference/municipios/11001").json()["Aa"] == 0.15
    assert api_client.get("/api/v1/reference/municipios/00000").status_code == 404

    r = api_client.get("/api/v1/reference/seismic", params={"municipio": "68001", "perfil": "D", "grupo_uso": "III"})
    assert r.status_code == 200, r.text
    d = r.json()
    # Bucaramanga Aa = Av = 0.25: Fa = 1.3 (A.2.4-3, D), Fv = 1.9 (A.2.4-4, D); I = 1.25 (A.2.5-1)
    assert d["municipio"]["municipio"] == "Bucaramanga"
    assert d["Fa"] == pytest.approx(1.3) and d["Fv"] == pytest.approx(1.9) and d["I"] == 1.25
    assert d["disipacion_sugerida"] == "DES"
    assert api_client.get("/api/v1/reference/seismic", params={"municipio": "Medellín"}).json()["Fa"] is None
    assert api_client.get("/api/v1/reference/seismic", params={"municipio": "Armenia"}).status_code == 409
    assert api_client.get("/api/v1/reference/seismic", params={"municipio": "Narnia"}).status_code == 404
    f = api_client.get("/api/v1/reference/seismic", params={"municipio": "11001", "perfil": "F"}).json()
    assert f["Fa"] is None and any("A.2.10" in n for n in f["notas"])
    cucuta = api_client.get("/api/v1/reference/seismic", params={"municipio": "54001"}).json()
    assert cucuta["municipio"]["Av"] == 0.30
    assert any("Apéndice A-4" in n and "0.25" in n for n in cucuta["notas"])


def test_element_design_hereda_y_guarda_copia(api_client, team):
    assert api_client.put(_url(team), json=SETTINGS).status_code == 200
    base = f"/api/v1/projects/{team.project_id}/element-designs"
    r = api_client.post(base, json={"element_type": "stair", "input": STAIR_INPUT, "options": {"umbral_cd": 0.9},
                                    "run": False})
    assert r.status_code == 202, r.text
    did = r.json()["designs"][0]["id"]
    d = api_client.get(f"/api/v1/element-designs/{did}").json()
    assert d["dissipation"] == "DMO"
    assert d["options"]["umbral_cd"] == 0.9 and d["options"]["allowed_bars"] == ["#4", "#5", "#6"]
    assert d["manual_input"]["materials"] == {"fc_MPa": 21, "fy_MPa": 420}
    snap = d["settings_snapshot"]
    assert snap["heredado"] is True
    assert snap["origen"]["input.materials.fc_MPa"] == "proyecto:materiales.fc_MPa.losas"
    assert "options.umbral_cd" not in snap["origen"]
    assert snap["solicitud"]["input"]["materials"] == {}
    assert values_of(snap["proyecto"])["sismo"]["Aa"] == 0.15

    # Cambian los datos base: el diseño guardado no cambia hasta re-ejecutarlo.
    changed = {**SETTINGS, "materiales": {**SETTINGS["materiales"], "fc_MPa": {"losas": 28}}}
    assert api_client.put(_url(team), json=changed).status_code == 200
    assert api_client.get(f"/api/v1/element-designs/{did}").json()["manual_input"]["materials"]["fc_MPa"] == 21

    # Re-ejecutar con la copia guardada: sigue 21.
    r = api_client.post(f"/api/v1/element-designs/{did}/run", json={"refresh_project_settings": False})
    assert r.status_code == 202, r.text
    assert r.json()["manual_input"]["materials"]["fc_MPa"] == 21
    # Re-ejecutar con los datos base actuales: 28; la solicitud original (umbral 0.9) se conserva.
    r = api_client.post(f"/api/v1/element-designs/{did}/run", json={})
    assert r.status_code == 202
    d = r.json()
    assert d["manual_input"]["materials"]["fc_MPa"] == 28 and d["options"]["umbral_cd"] == 0.9
    # Cambios en el re-run ganan sobre el proyecto.
    r = api_client.post(f"/api/v1/element-designs/{did}/run",
                        json={"dissipation": "DES", "input": {**STAIR_INPUT, "materials": {"fc_MPa": 35}}})
    d = r.json()
    assert d["dissipation"] == "DES" and d["manual_input"]["materials"]["fc_MPa"] == 35
    assert d["settings_snapshot"]["origen"]["dissipation"] == "solicitud"
    assert len(api_client.dispatched) == 3


def test_element_design_sin_herencia(api_client, team):
    assert api_client.put(_url(team), json=SETTINGS).status_code == 200
    base = f"/api/v1/projects/{team.project_id}/element-designs"
    r = api_client.post(base, json={"element_type": "stair", "input": STAIR_INPUT, "run": False,
                                    "inherit_project_settings": False})
    # Sin f'c (ni del proyecto) la entrada no es válida: 422 antes de encolar.
    assert r.status_code == 422 and "fc_MPa" in r.text
    body = {"element_type": "stair", "input": {**STAIR_INPUT, "materials": {"fc_MPa": 21}}, "run": False,
            "inherit_project_settings": False}
    r = api_client.post(base, json=body)
    assert r.status_code == 202
    d = api_client.get(f"/api/v1/element-designs/{r.json()['designs'][0]['id']}").json()
    assert d["dissipation"] == "DES" and d["options"] == {} and d["settings_snapshot"]["heredado"] is False


def test_element_design_ejecuta_con_datos_heredados(api_client, team, api_sessions):
    """De punta a punta con el worker en línea: la escalera sin f'c se diseña con el f'c del proyecto."""
    worker = pytest.importorskip("civilcode_worker.tasks.design_elements")
    from civilcode_api import tasks as api_tasks

    async def _run(design_id: str) -> str:
        with api_sessions() as s:
            worker.execute_design(s, UUID(design_id))
        return "inline"

    api_tasks.dispatch_element_design = _run  # monkeypatch del fixture lo restaura
    assert api_client.put(_url(team), json=SETTINGS).status_code == 200
    r = api_client.post(f"/api/v1/projects/{team.project_id}/element-designs",
                        json={"element_type": "stair", "input": STAIR_INPUT})
    assert r.status_code == 202, r.text
    d = r.json()["designs"][0]
    assert d["status"] in ("ok", "warn", "fail"), d
    full = api_client.get(f"/api/v1/element-designs/{d['id']}").json()
    assert full["input"]["materials"]["fc_MPa"] == 21 and full["dissipation"] == "DMO"
