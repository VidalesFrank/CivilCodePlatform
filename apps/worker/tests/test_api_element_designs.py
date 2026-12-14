"""Router genérico /element-designs: crear → ejecutar (worker en línea) → consultar.

Va en los tests del worker porque cruza API + worker: el dispatch a Celery se reemplaza por
`execute_design` sobre la BD de pruebas. Autenticación: override de `get_current_user`.
"""

from __future__ import annotations

from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from civilcode_api import tasks as api_tasks
from civilcode_api.auth.dependencies import get_current_user
from civilcode_api.db import get_db
from civilcode_api.main import app
from civilcode_api.models import User
from civilcode_worker.tasks.design_elements import execute_design

from conftest import GRAV, STAIR_JSON, TEST_ASYNC_URL


@pytest.fixture
def client(model, session_factory, monkeypatch):
    engine = create_async_engine(TEST_ASYNC_URL, poolclass=NullPool)
    maker = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async def _db():
        async with maker() as s:
            yield s

    state = {"user": model.user_id}

    async def _user():
        with session_factory() as s:
            return s.get(User, state["user"])

    async def _dispatch(design_id: str) -> str:
        with session_factory() as s:
            execute_design(s, UUID(design_id))
        return f"inline-{design_id[:8]}"

    monkeypatch.setattr(api_tasks, "dispatch_element_design", _dispatch)
    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[get_current_user] = _user
    with TestClient(app) as c:
        c.state = state  # type: ignore[attr-defined]
        yield c
    app.dependency_overrides.clear()


def test_design_types(client):
    r = client.get("/api/v1/design-types")
    assert r.status_code == 200
    by = {t["element_type"]: t for t in r.json()}
    assert by["beam"]["source"] == "model" and by["stair"]["source"] == "manual"
    assert len(by) >= 13
    d = client.get("/api/v1/design-types/slab").json()
    assert set(d["input_schema"]) == {"OneWaySlabInput", "TwoWaySlabInput"}
    assert "DesignOptions" in d["options_schema"]["definitions"]
    assert client.get("/api/v1/design-types/nope").status_code == 404


def test_design_types_incluyen_requisitos(client):
    """Cada tipo dice qué datos y qué tablas ETABS necesita (panel «Datos requeridos» de la web)."""
    by = {t["element_type"]: t for t in client.get("/api/v1/design-types").json()}
    assert all(by[t]["requirements"] for t in by)
    tablas = {tbl for r in by["column"]["requirements"] for tbl in (r.get("etabs_tables") or [])}
    assert "Element Forces - Columns" in tablas
    tablas_muro = {tbl for r in by["wall"]["requirements"] for tbl in (r.get("etabs_tables") or [])}
    assert "Pier Forces" in tablas_muro
    assert client.get("/api/v1/design-types/footing").json()["requirements"]


def test_create_run_get_rerun_delete(client, model):
    base = f"/api/v1/projects/{model.project_id}/element-designs"
    body = {
        "element_type": "column",
        "building_revision_id": str(model.revision_id),
        "level_id": str(model.level_ids["P1"]),
        "dissipation": "DMO",
        "options": {"umbral_cd": 0.9},
    }
    r = client.post(base, json=body)
    assert r.status_code == 202, r.text
    out = r.json()
    assert len(out["designs"]) == 2 and out["task_id"].startswith("inline-")
    assert all(d["status"] in ("ok", "warn", "fail") for d in out["designs"])
    assert all(d["governing"]["clause"] for d in out["designs"])

    lst = client.get(base, params={"element_type": "column", "batch_id": out["batch_id"]}).json()
    assert len(lst) == 2
    did = lst[0]["id"]
    full = client.get(f"/api/v1/element-designs/{did}").json()
    assert full["result"]["checks"] and full["result"]["trace"] and full["input"]["variant"] == "ColumnInput"
    assert full["module_code"] == "NSR-10" and full["batch_id"] == out["batch_id"]

    # Re-run en modo check con el refuerzo propuesto y otro nivel de disipación.
    reinf = {"variant": full["result"]["reinforcement_type"], **full["result"]["reinforcement"]}
    rr = client.post(f"/api/v1/element-designs/{did}/run", json={"dissipation": "DES", "reinforcement": reinf})
    assert rr.status_code == 202, rr.text
    after = client.get(f"/api/v1/element-designs/{did}").json()
    assert after["mode"] == "check" and after["dissipation"] == "DES"
    assert after["status"] in ("ok", "warn", "fail"), after["error"]

    assert client.delete(f"/api/v1/element-designs/{did}").status_code == 204
    assert client.get(f"/api/v1/element-designs/{did}").status_code == 404
    assert client.delete(f"/api/v1/element-designs/{lst[1]['id']}", params={"batch": True}).status_code == 204
    assert client.get(base, params={"batch_id": out["batch_id"]}).json() == []


def test_beam_and_manual_types(client, model):
    base = f"/api/v1/projects/{model.project_id}/element-designs"
    r = client.post(base, json={
        "element_type": "beam", "building_revision_id": str(model.revision_id),
        "element_ids": [str(model.el["B1"]), str(model.el["B2"])], "params": {"gravity_combo": GRAV},
    })
    assert r.status_code == 202 and r.json()["designs"][0]["status"] == "ok", r.text
    r = client.post(base, json={"element_type": "stair", "dissipation": "DMI", "input": STAIR_JSON})
    assert r.status_code == 202 and r.json()["designs"][0]["status"] in ("ok", "warn", "fail")


def test_validation_errors(client, model):
    base = f"/api/v1/projects/{model.project_id}/element-designs"
    # input mal tipado ⇒ 422 con la ruta del campo
    bad = {**STAIR_JSON, "geometry": {**STAIR_JSON["geometry"], "tread_m": "x"}}
    r = client.post(base, json={"element_type": "stair", "input": bad})
    assert r.status_code == 422 and "geometry.tread_m" in r.text
    # tipo sin adapter y sin input
    assert client.post(base, json={"element_type": "pier"}).status_code == 422
    # tipo de modelo sin revisión
    assert client.post(base, json={"element_type": "beam"}).status_code == 422
    # elemento de otra revisión
    r = client.post(base, json={"element_type": "beam", "building_revision_id": str(model.revision_id),
                                "element_ids": [str(uuid4())]})
    assert r.status_code == 400
    assert client.post(base, json={"element_type": "nope"}).status_code == 404


def test_membership_is_enforced(client, model, db):
    base = f"/api/v1/projects/{model.project_id}/element-designs"
    r = client.post(base, json={"element_type": "stair", "dissipation": "DMI", "input": STAIR_JSON})
    did = r.json()["designs"][0]["id"]
    other = User(email=f"o{uuid4().hex[:8]}@test.local", password_hash="x", full_name="Otro")
    db.add(other)
    db.commit()
    client.state["user"] = other.id
    assert client.get(base).status_code == 403
    assert client.get(f"/api/v1/element-designs/{did}").status_code == 403
    assert client.post(f"/api/v1/element-designs/{did}/run").status_code == 403
    assert client.delete(f"/api/v1/element-designs/{did}").status_code == 403
