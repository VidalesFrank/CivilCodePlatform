"""Task `run_element_design` de punta a punta contra la BD de pruebas: adapter → motor → fila."""

from __future__ import annotations

import pytest
from sqlalchemy import select

from civilcode_api.models import ElementDesign
from civilcode_worker.tasks import design_elements
from civilcode_worker.tasks.design_elements import execute_design

from conftest import GRAV, STAIR_JSON
from test_design_adapters import FOOT_PARAMS, WALL_DEMANDS, make_row


def _assert_engine_result(row: ElementDesign, element_type: str):
    assert row.status in ("ok", "warn", "fail"), row.error
    res = row.result
    assert res["element_type"] == element_type
    assert res["checks"] and res["governing"] and res["trace"]
    assert res["governing"]["clause"]
    assert row.module_version == res["module_version"] and row.module_code == "NSR-10"
    assert row.input and row.input["variant"]
    assert row.completed_at is not None


@pytest.mark.parametrize("dissipation", ["DES", "DMO", "DMI"])
def test_column_design_each_level(db, model, dissipation):
    row = make_row(db, model, "column", scope={"element_ids": [str(model.el["C1"])]}, dissipation=dissipation)
    ids = execute_design(db, row.id)
    assert ids == [row.id]
    db.refresh(row)
    _assert_engine_result(row, "column")
    assert row.result["reinforcement_type"] == "ColumnReinforcement"
    assert row.demands[0]["P"] > 0  # convención del motor persistida


def test_beam_design_and_check_roundtrip(db, model):
    row = make_row(db, model, "beam", scope={"element_ids": [str(model.el["B1"]), str(model.el["B2"])]},
                   params={"gravity_combo": GRAV})
    execute_design(db, row.id)
    db.refresh(row)
    _assert_engine_result(row, "beam")
    assert row.mode == "design"
    # El refuerzo propuesto, serializado, vuelve a entrar como `check` (refuerzo dado).
    chk = make_row(db, model, "beam", scope=row.scope, params=row.params)
    chk.provided_reinforcement = {"variant": row.result["reinforcement_type"], **row.result["reinforcement"]}
    db.commit()
    execute_design(db, chk.id)
    db.refresh(chk)
    _assert_engine_result(chk, "beam")
    assert chk.mode == "check"
    assert {c["id"] for c in chk.result["checks"]} == {c["id"] for c in row.result["checks"]}


def test_beam_without_gravity_is_engine_error_not_crash(db, model):
    row = make_row(db, model, "beam", scope={"element_ids": [str(model.el["B1"]), str(model.el["B2"])]})
    execute_design(db, row.id)
    db.refresh(row)
    assert row.status == "error"
    assert "gravitacional" in row.error  # mensaje del motor: no inventa la carga
    assert row.result is None


def test_level_scope_expands_into_batch(db, model):
    row = make_row(db, model, "column", scope={"level_id": str(model.level_ids["P1"])}, dissipation="DMO")
    ids = execute_design(db, row.id)
    assert len(ids) == 2
    rows = db.execute(select(ElementDesign).where(ElementDesign.batch_id == row.batch_id)).scalars().all()
    assert len(rows) == 2 and {r.group_key for r in rows} == {"column:C1", "column:C2"}
    for r in rows:
        assert r.scope["expanded_from"] == {"level_id": str(model.level_ids["P1"])}
        assert len(r.scope["element_ids"]) == 1
        _assert_engine_result(r, "column")
    # Re-run de una hermana: diseña solo su unidad (no se vuelve a expandir).
    sib = next(r for r in rows if r.id != row.id)
    assert execute_design(db, sib.id) == [sib.id]


def test_footing_and_wall_end_to_end(db, model):
    f = make_row(db, model, "footing", scope={"element_ids": [str(model.el["C1"])]}, params=FOOT_PARAMS,
                 dissipation="DMO")
    execute_design(db, f.id)
    db.refresh(f)
    _assert_engine_result(f, "footing")
    w = make_row(db, model, "wall", params={"fc_MPa": 28.0, "delta_u_m": 0.03}, manual_demands=WALL_DEMANDS)
    execute_design(db, w.id)
    db.refresh(w)
    _assert_engine_result(w, "wall")
    assert w.input["hw_m"] == 6.0


def test_manual_type_without_revision(db, model):
    row = make_row(db, model, "stair", manual_input=STAIR_JSON, revision=False, dissipation="DMI")
    execute_design(db, row.id)
    db.refresh(row)
    _assert_engine_result(row, "stair")


def test_adapter_error_is_persisted(db, model):
    row = make_row(db, model, "pier", revision=False)  # sin adapter de modelo y sin `input`
    execute_design(db, row.id)
    db.refresh(row)
    assert row.status == "error" and "input" in row.error


def test_celery_task_wrapper_uses_injected_session(db, model, session_factory, monkeypatch):
    monkeypatch.setattr(design_elements, "session_factory", lambda: session_factory)
    row = make_row(db, model, "column", scope={"element_ids": [str(model.el["C2"])]}, dissipation="DMI")
    out = design_elements.run_element_design.run(str(row.id))
    assert out["units"][0]["status"] in ("ok", "warn", "fail")
