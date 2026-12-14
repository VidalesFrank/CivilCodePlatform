"""Infra de tests del worker / diseño genérico (Fase 3).

Usa una base de datos de PRUEBA aparte (`<db>_test` en el mismo servidor Postgres, o
`TEST_DATABASE_URL`). Nunca toca la base de desarrollo: el nombre debe terminar en `_test`.
El esquema se recrea con `Base.metadata` al inicio de la sesión.

Ejecutar (dentro del contenedor, ver apps/worker/README.md):
    docker compose run --rm --no-deps migrate python -m pytest /app/apps/worker/tests /app/apps/api/tests -q
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from uuid import UUID, uuid4

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

from civilcode_api.config import get_settings
from civilcode_api.models import (
    Base,
    Building,
    BuildingRevision,
    Element,
    ElementForce,
    Level,
    Material,
    Membership,
    Node,
    Organization,
    Project,
    Section,
    User,
)


def _test_url() -> str:
    url = os.getenv("TEST_DATABASE_URL")
    if url:
        return url
    u = make_url(get_settings().database_url)
    return u.set(database=f"{u.database}_test").render_as_string(hide_password=False)


TEST_ASYNC_URL = _test_url()
TEST_SYNC_URL = TEST_ASYNC_URL.replace("+asyncpg", "+psycopg")


@pytest.fixture(scope="session")
def sync_engine():
    url = make_url(TEST_SYNC_URL)
    assert url.database and url.database.endswith("_test"), "La BD de pruebas debe terminar en _test"
    admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT", future=True)
    with admin.connect() as c:
        exists = c.execute(text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": url.database}).scalar()
        if not exists:
            c.execute(text(f'CREATE DATABASE "{url.database}"'))
    admin.dispose()
    eng = create_engine(url, future=True)
    Base.metadata.drop_all(eng)
    Base.metadata.create_all(eng)
    yield eng
    eng.dispose()


@pytest.fixture(scope="session")
def session_factory(sync_engine):
    return sessionmaker(sync_engine, expire_on_commit=False, future=True)


@pytest.fixture
def db(session_factory):
    with session_factory() as s:
        yield s


# =============================================================================== modelo semilla


@dataclass
class Model:
    user_id: UUID
    project_id: UUID
    building_id: UUID
    revision_id: UUID
    level_ids: dict[str, UUID]
    el: dict[str, UUID] = field(default_factory=dict)  # tag → element id


GRAV = "1.2D+1.6L"
SEIS = "1.2D+1.0L+1.0Ex"
SERV = "D+L"
SERV_S = "D+L+0.7Ex"

STAIR_JSON = {
    "materials": {"fc_MPa": 21.0},
    "geometry": {"tread_m": 0.28, "riser_m": 0.175, "n_steps": 10, "landing_top_m": 1.2},
    "loads": {"finish_kN_m2": 1.5, "live_kN_m2": 3.0},
}


def _beam_forces(tag: str, x0: float, flipped: bool):
    """Fuerzas ETABS (convención ETABS) de una viga de 6 m (caras a 0.25 y 5.75: c1 = t3 = 0.50 de las columnas con θ = 0) partida en dos frames.

    En coordenada global x (0…6): gravedad w = 30 kN/m empotrada M(x) = −w/12·(L² − 6Lx + 6x²),
    V(x) = w(L/2 − x). Sismo: momento antisimétrico ±150 kN·m (lineal), V = −50 kN.
    Cada frame mide 3 m. Si el frame está invertido (I en x = 6), la estación s ↦ x = x0 − s y el
    cortante local cambia de signo.
    """
    w, L = 30.0, 6.0
    rows = []
    for s in (0.0, 1.5, 3.0):
        x = x0 - s if flipped else x0 + s
        mg = -w / 12.0 * (L * L - 6 * L * x + 6 * x * x)
        vg = w * (L / 2 - x)
        me = 150.0 * (1 - 2 * x / L)
        ve = -50.0
        sgn = -1.0 if flipped else 1.0
        rows.append((tag, GRAV, s, -5.0, sgn * vg, mg))
        rows.append((tag, SEIS, s, -5.0, sgn * (0.75 * vg + ve), 0.75 * mg + me))
    return rows


def seed_model(db: Session, *, user_id: UUID | None = None, project_id: UUID | None = None,
               building_id: UUID | None = None) -> Model:
    """Pórtico de un vano (6 m) + muro con pier 'PM1' en dos pisos. Ver docstrings de fuerzas.

    Con `user_id/project_id/building_id` existentes solo crea la revisión y el modelo (smoke test
    contra la BD de desarrollo sin importar un ETABS)."""
    if building_id is None:
        sfx = uuid4().hex[:8]
        user = User(email=f"t{sfx}@test.local", password_hash="x", full_name="Test")
        db.add(user)
        db.flush()
        org = Organization(name="Org test", slug=f"org-{sfx}")
        db.add(org)
        db.flush()
        db.add(Membership(user_id=user.id, organization_id=org.id, role="owner"))
        project = Project(organization_id=org.id, created_by_user_id=user.id, code=f"T-{sfx}", name="Proyecto test")
        db.add(project)
        db.flush()
        building = Building(project_id=project.id, name="Torre")
        db.add(building)
        db.flush()
        user_id, project_id = user.id, project.id
    else:
        building = db.get(Building, building_id)
        assert building is not None and building.project_id == project_id
    rev = BuildingRevision(building_id=building.id, created_by_user_id=user_id, status="imported",
                           source="manual", forces_status="loaded")
    db.add(rev)
    db.flush()
    building.active_revision_id = rev.id
    R = rev.id

    levels = {"Base": Level(building_revision_id=R, name="Base", elevation=0.0, height=None),
              "P1": Level(building_revision_id=R, name="P1", elevation=3.0, height=3.0),
              "P2": Level(building_revision_id=R, name="P2", elevation=6.0, height=3.0)}
    db.add_all(levels.values())
    mat = Material(building_revision_id=R, name="C28", kind="concrete", fc=28.0)
    db.add(mat)
    db.flush()
    col_sec = Section(building_revision_id=R, material_id=mat.id, name="C40x50", shape="custom",
                      params={"shape": "Rectangular", "b_m": 0.4, "h_m": 0.5, "material": "C28"})
    beam_sec = Section(building_revision_id=R, material_id=mat.id, name="V30x50", shape="custom",
                       params={"shape": "Rectangular", "b_m": 0.3, "h_m": 0.5})
    db.add_all([col_sec, beam_sec])
    db.flush()

    def node(tag, x, y, z, lv):
        n = Node(building_revision_id=R, tag=tag, x=x, y=y, z=z, level_id=levels[lv].id)
        db.add(n)
        return n

    n1, n2 = node("1", 0, 0, 0, "Base"), node("2", 6, 0, 0, "Base")
    n3, n4, n5 = node("3", 0, 0, 3, "P1"), node("4", 6, 0, 3, "P1"), node("5", 3, 0, 3, "P1")
    for tag, x, z, lv in (("W1", 10, 0, "Base"), ("W2", 13, 0, "Base"), ("W3", 10, 3, "P1"),
                          ("W4", 13, 3, "P1"), ("W5", 10, 6, "P2"), ("W6", 13, 6, "P2")):
        node(tag, x, 0, z, lv)
    db.flush()

    m = Model(user_id, project_id, building.id, R, {k: v.id for k, v in levels.items()})

    def elem(tag, kind, sec, ni, nj, lv, props=None):
        e = Element(building_revision_id=R, tag=tag, kind=kind, section_id=sec.id if sec else None,
                    level_id=levels[lv].id, node_i_id=ni.id if ni else None, node_j_id=nj.id if nj else None,
                    properties=props or {})
        db.add(e)
        db.flush()
        m.el[tag] = e.id
        return e

    elem("C1", "column", col_sec, n1, n3, "P1")
    elem("C2", "column", col_sec, n2, n4, "P1")
    elem("B1", "beam", beam_sec, n3, n5, "P1")
    elem("B2", "beam", beam_sec, n4, n5, "P1")  # invertida: I en x = 6
    elem("W-a", "wall", None, None, None, "P1",
         {"joints": ["W1", "W2", "W4", "W3"], "thickness_m": 0.2, "pier": "PM1"})
    elem("W-b", "wall", None, None, None, "P2",
         {"joints": ["W3", "W4", "W6", "W5"], "thickness_m": 0.2, "pier": "PM1"})

    forces = []
    for tag, combo, s, p, v2, m3 in _beam_forces("B1", 0.0, False) + _beam_forces("B2", 6.0, True):
        forces.append(ElementForce(building_revision_id=R, element_id=m.el[tag], element_tag=tag, output_case=combo,
                                   case_type="Combination", station_m=s, p_kn=p, v2_kn=v2, m3_knm=m3))
    # Columnas: P ETABS < 0 (compresión). Estación 0 = base (dibujadas de abajo hacia arriba).
    col_cases = {
        GRAV: dict(p=-900.0, m2=10.0, m3=25.0, v2=12.0, v3=-6.0),
        SEIS: dict(p=-700.0, m2=60.0, m3=140.0, v2=80.0, v3=-30.0),
        SERV: dict(p=-650.0, m2=7.0, m3=18.0, v2=8.0, v3=-4.0),
        SERV_S: dict(p=-560.0, m2=40.0, m3=95.0, v2=55.0, v3=-20.0),
    }
    for tag in ("C1", "C2"):
        for combo, f in col_cases.items():
            for s, k in ((0.0, 1.0), (1.5, 0.0), (3.0, -1.0)):
                forces.append(ElementForce(
                    building_revision_id=R, element_id=m.el[tag], element_tag=tag, output_case=combo,
                    case_type="Combination", station_m=s, p_kn=f["p"], m2_knm=k * f["m2"], m3_knm=k * f["m3"],
                    v2_kn=f["v2"], v3_kn=f["v3"],
                ))
    db.add_all(forces)
    db.commit()
    return m


@pytest.fixture
def model(db) -> Model:
    return seed_model(db)
