"""Fases 2–3: requisitos por tipo, semáforo, combinaciones clasificadas, paquetes de tablas de
resultados (Pier Forces, Joint Reactions) y su mapeo a los adapters. Valores revisados a mano.

Modelo semilla: conftest.seed_model (columnas C1/C2 con nudos de base "1"/"2" en Base, vigas
B1/B2, pier PM1 en P1–P2).
"""

from __future__ import annotations

from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from civilcode_api.auth.dependencies import get_current_user
from civilcode_api.db import get_db
from civilcode_api.main import app
from civilcode_api.models import Combination, ElementForce, JointReaction, Node, PierForce, ResultPackage, User
from civilcode_api.services.design_readiness import Inventory, evaluate_type
from civilcode_worker.design_adapters import adapter_for, requirements_for
from civilcode_worker.design_adapters.base import materials_json
from civilcode_worker.results_tables import detect_tables, parse_joint_reactions, parse_pier_forces, read_sheet, unit_factor
from civilcode_worker.tasks.import_results import import_package

from conftest import GRAV, SEIS, SERV, SERV_S, TEST_ASYNC_URL
from test_design_adapters import ctx_for, make_row

SOIL = {"q_adm_static_kPa": 250.0, "gamma_kN_m3": 18.0, "q_adm_seismic_kPa": 330.0}


# =============================================================================== catálogo


def _ids(reqs):
    return {r.id: r for r in reqs}


def test_requirement_catalog_per_type():
    beam = _ids(requirements_for("beam"))
    assert beam["results.element_forces_beams"].etabs_tables == ("Element Forces - Beams",)
    g = beam["param.gravity_combo"]
    assert (g.required_for("DES"), g.required_for("DMO"), g.required_for("DMI")) == (True, True, False)
    assert g.to_json()["required_by_level"] == {"DES": True, "DMO": True, "DMI": False}
    col = _ids(requirements_for("column"))
    assert col["results.element_forces_columns"].etabs_tables == ("Element Forces - Columns",)
    wall = _ids(requirements_for("wall"))
    assert wall["results.pier_forces"].etabs_tables == ("Pier Forces",) and wall["results.pier_forces"].required
    assert "Story Drifts" in wall["param.delta_u"].etabs_tables and not wall["param.delta_u"].required_for("DMI")
    foot = _ids(requirements_for("footing"))
    assert foot["results.base_reactions"].etabs_tables[0] == "Joint Reactions"
    assert foot["setting.soil"].kind == "project_setting" and foot["setting.soil"].params == ("soil",)
    # manuales: escalera sin demandas obligatorias; dado con suelo; muro de contención con empujes
    stair = _ids(requirements_for("stair"))
    assert "manual.input" in stair and "manual.demands" not in stair
    assert {"manual.input", "manual.demands", "setting.soil"} <= set(_ids(requirements_for("pile_cap")))
    assert "setting.soil_pressure" in _ids(requirements_for("retaining_wall"))
    for t in ("beam", "column", "wall", "footing", "stair", "grade_beam"):
        for r in requirements_for(t):
            j = r.to_json()
            assert j["kind"] in ("model_table", "results_table", "project_setting", "user_param", "manual_input")
            assert j["label"] and j["how_to"]


# =============================================================================== semáforo (puro)


def _st(res, rid):
    return next(r for r in res["requirements"] if r["id"] == rid)


def test_readiness_states_pure():
    inv = Inventory(has_revision=True, columns=52, columns_with_section=52, columns_with_axes=52,
                    columns_with_forces=48, combos=10, combos_service=["D+L"], combos_factored=["U1"])
    r = evaluate_type("column", inv, "DES")
    f = _st(r, "results.element_forces_columns")
    assert f["status"] == "partial" and f["detail"] == "Element Forces - Columns: 48/52 columnas con fuerzas"
    assert r["status"] == "ready_with_warnings"
    inv.columns_with_forces = 52
    r = evaluate_type("column", inv, "DES", {"slenderness": {"k3": 1.0}, "fy_MPa": 420})
    assert r["status"] == "ready", r["warnings"]
    inv.columns_with_forces = 0
    r = evaluate_type("column", inv, "DES")
    assert r["status"] == "blocked" and [m["id"] for m in r["missing"]] == ["results.element_forces_columns"]

    # vigas: combinación gravitacional por nivel; sugerencia desde el .e2k
    inv = Inventory(has_revision=True, beams=4, beams_with_section=4, beams_with_forces=4, combos=3,
                    gravity_suggestion="1.2D+1.0L")
    des = evaluate_type("beam", inv, "DES")
    g = _st(des, "param.gravity_combo")
    assert g["status"] == "partial" and g["suggestion"] == {"gravity_combo": "1.2D+1.0L"} and g["required"]
    assert des["status"] == "ready_with_warnings"
    inv.gravity_suggestion = None
    assert _st(evaluate_type("beam", inv, "DES"), "param.gravity_combo")["status"] == "input"
    dmi = evaluate_type("beam", inv, "DMI", {"fy_MPa": 420})
    assert not _st(dmi, "param.gravity_combo")["required"] and dmi["status"] == "ready"

    # zapatas: sin suelo bloquea; con reacciones parciales y fuerzas de columnas, parcial
    inv = Inventory(has_revision=True, columns=2, base_columns=2, base_nodes=2, base_nodes_with_reactions=1,
                    base_columns_with_forces=2, combos=4, combos_service=["D+L"], combos_factored=["U1"])
    r = evaluate_type("footing", inv, "DES")
    assert r["status"] == "blocked" and {m["id"] for m in r["missing"]} == {"setting.soil", "setting.Df"}
    rr = _st(r, "results.base_reactions")
    assert rr["status"] == "partial" and "1/2" in rr["detail"] and "Element Forces - Columns: 2/2" in rr["detail"]
    r = evaluate_type("footing", inv, "DES", {"soil": SOIL, "Df_m": 1.5})
    assert r["status"] == "ready_with_warnings"

    # muros sin Pier Forces: bloqueado; manual: no bloquea (se digita en el formulario)
    inv = Inventory(has_revision=True, walls=2, walls_with_pier=2, piers={"PM1"})
    r = evaluate_type("wall", inv, "DES", {"fc_MPa": 28})
    assert r["status"] == "blocked" and [m["id"] for m in r["missing"]] == ["results.pier_forces"]
    inv.piers_with_forces = {"PM1"}
    assert _st(evaluate_type("wall", inv, "DES", {"fc_MPa": 28, "eb_method": "stress"}),
               "param.delta_u")["status"] == "satisfied"
    stair = evaluate_type("stair", Inventory(), "DES")
    assert stair["status"] == "ready_with_warnings" and _st(stair, "manual.input")["status"] == "input"


def test_readiness_inherits_project_settings():
    """Datos base del proyecto (fase 1): suelo, Df y disipación heredados satisfacen los requisitos."""
    from civilcode_api.services.design_readiness import project_design_settings

    class P:
        design_settings = {"suelo": {"q_adm_static_kPa": 200, "gamma_kN_m3": 18, "Df_m": 1.2},
                           "sismo": {"disipacion": "DMO"}}

    settings = project_design_settings(P())
    if settings is None:
        pytest.skip("datos base del proyecto no disponibles en este árbol")
    inv = Inventory(has_revision=True, columns=2, base_columns=2, base_nodes=2, base_nodes_with_reactions=2,
                    combos=4, combos_service=["D+L"], combos_factored=["U1"], settings=settings)
    r = evaluate_type("footing", inv, None)
    assert r["dissipation"] == "DMO"
    assert _st(r, "setting.soil")["status"] == "satisfied" and _st(r, "setting.Df")["status"] == "satisfied"
    assert "Heredado" in _st(r, "setting.Df")["detail"]


# =============================================================================== tablas: detección y lectura


def _sheet(wb, name, title, cols, units, rows):
    ws = wb.create_sheet(name)
    ws.append([f"TABLE:  {title}"])
    ws.append(cols)
    ws.append(units)
    for r in rows:
        ws.append(r)


PIER_COLS = ["Story", "Pier", "Output Case", "Case Type", "Step Type", "Location", "P", "V2", "V3", "T", "M2", "M3"]
PIER_UNITS = [None, None, None, None, None, None, "kN", "kN", "kN", "kN-m", "kN-m", "kN-m"]
JR_COLS = ["Story", "Joint Label", "Unique Name", "Output Case", "Case Type", "Step Type",
           "FX", "FY", "FZ", "MX", "MY", "MZ"]


def results_xlsx(path, *, jr_units=("tonf", "tonf-m")):
    wb = Workbook()
    wb.remove(wb.active)
    _sheet(wb, "Pier Forces", "Pier Forces", PIER_COLS, PIER_UNITS, [
        ["P2", "PM1", SEIS, "Combination", "", "Top", -500.0, 250.0, 3.0, 1.0, 4.0, 200.0],
        ["P2", "PM1", SEIS, "Combination", "", "Bottom", -600.0, 250.0, 3.0, 1.0, 5.0, 1200.0],
        ["P1", "PM1", SEIS, "Combination", "", "Top", -1100.0, 450.0, 6.0, 2.0, 7.0, 1300.0],
        ["P1", "PM1", SEIS, "Combination", "", "Bottom", -1200.0, 450.0, 6.0, 2.0, 8.0, -2600.0],
        ["P1", "PM1", "ENV", "Combination", "Max", "Bottom", -900.0, 300.0, 0.0, 0.0, 0.0, 1000.0],
        ["P1", "PM1", GRAV, "Combination", "", "Bottom", 1500.0, 0.0, 0.0, 0.0, 0.0, 0.0],  # tracción
    ])
    f, m = jr_units
    _sheet(wb, "Joint Reactions", "Joint Reactions", JR_COLS, [None] * 6 + [f, f, f, m, m, m], [
        ["Base", "J1", 101, SERV, "Combination", "", 1.0, -2.0, 60.0, 3.0, -4.0, 0.5],
        ["Base", "J1", 101, GRAV, "Combination", "", 0.0, 0.0, 90.0, 0.0, 0.0, 0.0],
        ["Base", "J2", 102, SERV, "Combination", "", 0.0, 0.0, 50.0, 0.0, 0.0, 0.0],
    ])
    _sheet(wb, "Story Drifts", "Story Drifts", ["Story", "Output Case", "Case Type", "Direction", "Drift"],
           [None, None, None, None, None], [["P2", SEIS, "Combination", "X", 0.004]])
    # Excel corta el nombre de la hoja a 31 caracteres: se reconoce por el título
    _sheet(wb, "Diaphragm Center Of Mass Dis", "Diaphragm Center of Mass Displacements",
           ["Story", "Diaphragm", "Output Case", "UX", "UY"], [None, None, None, "m", "m"], [["P2", "D1", SEIS, 0.03, 0.01]])
    ws = wb.create_sheet("Notas")
    ws.append(["algo que no es una tabla"])
    wb.save(path)
    return path


def test_detect_tables_and_parse(tmp_path):
    path = str(results_xlsx(tmp_path / "r.xlsx"))
    found = detect_tables(path)
    assert found == {"Pier Forces": "Pier Forces", "Joint Reactions": "Joint Reactions",
                     "Story Drifts": "Story Drifts",
                     "Diaphragm Center of Mass Displacements": "Diaphragm Center Of Mass Dis"}
    pf = parse_pier_forces(read_sheet(path, "Pier Forces"))
    assert len(pf) == 6
    assert pf[3] == {"story": "P1", "pier": "PM1", "output_case": SEIS, "case_type": "Combination", "step_type": "",
                     "location": "Bottom", "p_kn": -1200.0, "v2_kn": 450.0, "v3_kn": 6.0, "t_knm": 2.0,
                     "m2_knm": 8.0, "m3_knm": -2600.0}
    jr = parse_joint_reactions(read_sheet(path, "Joint Reactions"))
    # tonf → kN (× 9.80665); tonf-m → kN·m
    assert jr[0]["joint_label"] == "J1" and jr[0]["unique_name"] == "101" and jr[0]["story"] == "Base"
    assert jr[0]["fz_kn"] == pytest.approx(60.0 * 9.80665) and jr[0]["my_knm"] == pytest.approx(-4.0 * 9.80665)
    assert unit_factor("kN-mm", "moment") == pytest.approx(1e-3) and unit_factor("kgf", "force") == pytest.approx(9.80665e-3)


# =============================================================================== import + adapters


@pytest.fixture
def loaded(db, model, tmp_path):
    """Paquete con Pier Forces + Joint Reactions (kN) importado sobre el modelo semilla."""
    nodes = {n.tag: n for n in db.execute(select(Node).where(Node.building_revision_id == model.revision_id)).scalars()}
    nodes["1"].label, nodes["2"].label = "J1", "J2"
    db.commit()
    path = str(results_xlsx(tmp_path / "r.xlsx", jr_units=("kN", "kN-m")))
    pkg = ResultPackage(id=uuid4(), building_revision_id=model.revision_id, filename="r.xlsx", file_key="k",
                        status="importing", tables={})
    db.add(pkg)
    db.flush()
    tables = import_package(db, pkg, path)
    db.commit()
    return model, tables, nodes


def test_import_package_persists_tables(db, loaded):
    model, tables, nodes = loaded
    assert tables["Pier Forces"]["rows"] == 6 and tables["Pier Forces"]["piers"] == 1
    assert tables["Joint Reactions"] == {**tables["Joint Reactions"], "rows": 3, "joints": 2, "linked_rows": 3}
    assert tables["Story Drifts"]["status"] == "detected"
    jr = db.execute(select(JointReaction).where(JointReaction.building_revision_id == model.revision_id,
                                                JointReaction.joint_label == "J1")).scalars().all()
    assert {r.node_id for r in jr} == {nodes["1"].id}
    assert db.execute(select(PierForce).where(PierForce.building_revision_id == model.revision_id)).scalars().first()


def test_package_element_forces_replace_only_their_elements(db, model, tmp_path):
    wb = Workbook()
    wb.remove(wb.active)
    _sheet(wb, "Element Forces - Columns", "Element Forces - Columns",
           ["Story", "Column", "Unique Name", "Output Case", "Case Type", "Step Type", "Station", "P", "V2", "V3",
            "T", "M2", "M3"], [None] * 6 + ["m", "kN", "kN", "kN", "kN-m", "kN-m", "kN-m"],
           [["P1", "C1", "C1", "NUEVA", "Combination", "", 0.0, -100.0, 1, 2, 0, 3, 4]])
    path = str(tmp_path / "c.xlsx")
    wb.save(path)
    pkg = ResultPackage(id=uuid4(), building_revision_id=model.revision_id, filename="c.xlsx", file_key="k", tables={})
    db.add(pkg)
    db.flush()
    tables = import_package(db, pkg, path)
    db.commit()
    assert tables["Element Forces - Columns"]["rows"] == 1
    rows = db.execute(select(ElementForce).where(ElementForce.building_revision_id == model.revision_id)).scalars().all()
    by_tag = {}
    for r in rows:
        by_tag.setdefault(r.element_tag, set()).add(r.output_case)
    assert by_tag["C1"] == {"NUEVA"}  # reemplazadas
    assert GRAV in by_tag["C2"] and GRAV in by_tag["B1"]  # intactas


def test_wall_adapter_uses_pier_forces(db, loaded):
    model, *_ = loaded
    row = make_row(db, model, "wall", params={"fc_MPa": 28.0, "delta_u_m": 0.03})
    ctx = ctx_for(db, row)
    (unit,) = adapter_for("wall").plan(ctx)
    built = adapter_for("wall").build(ctx, unit)
    ds = {(d.combo, d.story, d.location): d for d in built.demands.demands}
    d = ds[(SEIS, "P1", "bottom")]
    # P = −P_ETABS; V2, V3, T, M2, M3 sin cambio
    assert (d.P, d.V2, d.V3, d.T, d.M2, d.M3) == (1200.0, 450.0, 6.0, 2.0, 8.0, -2600.0)
    assert d.station_m == 0.0 and ds[(SEIS, "P1", "top")].station_m == 3.0
    assert ds[(GRAV, "P1", "bottom")].P == -1500.0  # tracción ETABS → P < 0 en el motor
    assert ("ENV (Max)", "P1", "bottom") in ds  # envolventes como las demás tablas
    assert d.seismic and not ds[(GRAV, "P1", "bottom")].seismic  # sin .e2k: por nombre
    assert any("Pier Forces" in n for n in built.notes)


def test_footing_adapter_prefers_joint_reactions(db, loaded):
    model, *_ = loaded
    row = make_row(db, model, "footing", scope={"element_ids": [str(model.el["C1"])]},
                   params={"soil": SOIL, "Df_m": 1.5, "service_combos": [SERV], "factored_combos": [GRAV]})
    ctx = ctx_for(db, row)
    (unit,) = adapter_for("footing").plan(ctx)
    built = adapter_for("footing").build(ctx, unit)
    d = next(x for x in built.demands.demands if x.combo == SERV)
    # R = (FX, FY, FZ, MX, MY, MZ) = (1, −2, 60, 3, −4, 0.5) sobre la estructura ⇒ acción −R sobre la
    # zapata: P = +FZ = 60; Vx = −FX = −1; Vy = −FY = 2; Mx = −MX = −3; My = −MY = 4; T = −MZ = −0.5
    assert (d.P, d.V2, d.V3, d.M2, d.M3, d.T) == (60.0, -1.0, 2.0, -3.0, 4.0, -0.5)
    assert next(x for x in built.demands.demands if x.combo == GRAV).P == 90.0
    assert any("Joint Reactions" in n for n in built.notes)


def _classify(db, model, classes):
    for name, c in classes.items():
        db.add(Combination(building_revision_id=model.revision_id, name=name, kind="linear_add", factors=[],
                           classification={"envelope": False, **c}))
    db.commit()


def test_footing_combos_and_seismic_from_classification(db, model):
    _classify(db, model, {
        SERV: {"role": "service", "seismic": False}, SERV_S: {"role": "service", "seismic": True},
        GRAV: {"role": "factored", "seismic": False}, SEIS: {"role": "factored", "seismic": True},
        "NO-HAY-DATOS": {"role": "service", "seismic": False},
    })
    row = make_row(db, model, "footing", scope={"element_ids": [str(model.el["C1"])]},
                   params={"soil": SOIL, "Df_m": 1.5})
    ctx = ctx_for(db, row)
    (unit,) = adapter_for("footing").plan(ctx)
    built = adapter_for("footing").build(ctx, unit)  # sin Joint Reactions ⇒ fuerzas de la columna
    assert set(built.inp.service_combos) == {SERV, SERV_S}  # solo las que tienen datos
    assert set(built.inp.factored_combos) == {GRAV, SEIS}
    assert any("clasificación" in n for n in built.notes)


def test_seismic_flag_from_classification_with_override(db, model):
    # el nombre "1.2D+1.0L+1.0Ex" parece sísmico; el ingeniero lo corrige a no sísmico
    _classify(db, model, {SEIS: {"role": "factored", "seismic": True}, GRAV: {"role": "factored", "seismic": False},
                          SERV: {"role": "service", "seismic": False}})
    c = db.execute(select(Combination).where(Combination.building_revision_id == model.revision_id,
                                             Combination.name == SEIS)).scalar_one()
    c.override = {"seismic": False}
    db.commit()
    row = make_row(db, model, "column", scope={"element_ids": [str(model.el["C1"])]})
    ctx = ctx_for(db, row)
    (unit,) = adapter_for("column").plan(ctx)
    built = adapter_for("column").build(ctx, unit)
    flags = {d.combo: d.seismic for d in built.demands.demands}
    assert flags[SEIS] is False and flags[GRAV] is False and flags[SERV] is False
    # SERV_S no está en las definiciones ⇒ respaldo por nombre (Ex ⇒ sísmica), con nota
    assert flags[SERV_S] is True
    assert any(f"'{SERV_S}' no está en las definiciones" in n for n in built.notes)


def test_materials_fc_default_from_project(db, model):
    notes: list[str] = []
    m = materials_json(db, None, {"fc_default_MPa": 35.0}, notes)
    assert m["fc_MPa"] == 35.0 and any("datos base del proyecto" in n for n in notes)
    # el material ETABS de la sección tiene prioridad; params.fc_MPa es el valor forzado
    from civilcode_api.models import Section

    sec = db.execute(select(Section).where(Section.building_revision_id == model.revision_id,
                                           Section.name == "C40x50")).scalar_one()
    assert materials_json(db, sec, {"fc_default_MPa": 35.0}, [])["fc_MPa"] == 28.0
    assert materials_json(db, sec, {"fc_default_MPa": 35.0, "fc_MPa": 42.0}, [])["fc_MPa"] == 42.0
    with pytest.raises(Exception, match="f'c desconocido"):
        materials_json(db, None, {}, [])


# =============================================================================== API


@pytest.fixture
def client(model, session_factory):
    engine = create_async_engine(TEST_ASYNC_URL, poolclass=NullPool)
    maker = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async def _db():
        async with maker() as s:
            yield s

    async def _user():
        with session_factory() as s:
            return s.get(User, model.user_id)

    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[get_current_user] = _user
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def test_api_requirements_readiness_and_combos(client, db, model):
    r = client.get("/api/v1/design-types/beam/requirements")
    assert r.status_code == 200 and r.json()["source"] == "model"
    assert any(x["id"] == "param.gravity_combo" for x in r.json()["requirements"])
    assert len(client.get("/api/v1/design-requirements").json()) >= 13

    rid = model.revision_id
    r = client.get(f"/api/v1/buildings/revisions/{rid}/design-readiness", params={"types": "beam,wall,footing,column"})
    assert r.status_code == 200, r.text
    body = r.json()
    by = {t["element_type"]: t for t in body["types"]}
    assert by["wall"]["status"] == "blocked"
    assert by["footing"]["status"] == "blocked"  # suelo y Df
    f = _st(by["column"], "results.element_forces_columns")
    assert f["status"] == "satisfied" and f["detail"] == "Element Forces - Columns: 2/2 columnas con fuerzas"
    assert _st(by["beam"], "results.element_forces_beams")["status"] == "satisfied"
    assert body["tables"]["Pier Forces"]["loaded"] is False and body["combinations"]["defined"] == 0
    r = client.get(f"/api/v1/buildings/revisions/{rid}/design-readiness",
                   params={"types": "footing", "params": '{"soil": {"q_adm_static_kPa": 200}, "Df_m": 1.5, '
                                                    '"service_combos": ["D+L"], "factored_combos": ["1.2D+1.6L"]}',
                           "dissipation": "DMI"})
    foot = r.json()["types"][0]
    assert foot["dissipation"] == "DMI" and foot["status"] != "blocked"

    _classify(db, model, {SEIS: {"role": "factored", "seismic": True}})
    r = client.patch(f"/api/v1/buildings/revisions/{rid}/combinations",
                     json={"overrides": {SEIS: {"seismic": False}}})
    assert r.status_code == 200, r.text
    (c,) = r.json()["combinations"]
    assert c["effective"]["seismic"] is False and c["classification"]["seismic"] is True
    assert c["effective"]["overridden"] == ["seismic"]
    r = client.patch(f"/api/v1/buildings/revisions/{rid}/combinations", json={"overrides": {SEIS: None}})
    assert r.json()["combinations"][0]["effective"]["seismic"] is True
    assert client.patch(f"/api/v1/buildings/revisions/{rid}/combinations",
                        json={"overrides": {"NO": {"seismic": True}}}).status_code == 404

    r = client.get(f"/api/v1/projects/{model.project_id}/design-readiness")
    assert r.status_code == 200
    types = {t["element_type"] for t in r.json()["types"]}
    assert "stair" in types and "beam" not in types
    assert client.get(f"/api/v1/buildings/revisions/{rid}/results").json()["packages"] == []


def test_api_results_upload_dispatches(client, model, monkeypatch, tmp_path):
    from civilcode_api import tasks as api_tasks
    from civilcode_api.routers import design_readiness as router_mod

    sent = {}

    async def _dispatch(pid: str) -> str:
        sent["pid"] = pid
        return "t"

    monkeypatch.setattr(api_tasks, "dispatch_results_import", _dispatch)
    monkeypatch.setattr(router_mod, "put_object", lambda *a, **k: None)
    path = results_xlsx(tmp_path / "r.xlsx")
    with open(path, "rb") as fh:
        r = client.post(f"/api/v1/buildings/revisions/{model.revision_id}/results",
                        files={"file": ("r.xlsx", fh, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})
    assert r.status_code == 202, r.text
    assert r.json()["status"] == "queued" and UUID(sent["pid"]) == UUID(r.json()["id"])
    r = client.post(f"/api/v1/buildings/revisions/{model.revision_id}/results", files={"file": ("x.csv", b"a", "text/csv")})
    assert r.status_code == 400
