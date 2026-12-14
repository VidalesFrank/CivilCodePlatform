"""Infra de tests de la API que usan base de datos.

Misma BD de PRUEBA que los tests del worker (`<db>_test` o `TEST_DATABASE_URL`; el nombre debe
terminar en `_test`). El esquema se recrea con `Base.metadata` al inicio de la sesión.

    docker compose run --rm --no-deps -w /app migrate python -m pytest apps/api/tests apps/worker/tests -q
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool


def _test_url() -> str:
    from civilcode_api.config import get_settings

    url = os.getenv("TEST_DATABASE_URL")
    if url:
        return url
    u = make_url(get_settings().database_url)
    return u.set(database=f"{u.database}_test").render_as_string(hide_password=False)


@pytest.fixture(scope="session")
def api_sync_engine():
    from civilcode_api.models import Base

    url = make_url(_test_url().replace("+asyncpg", "+psycopg"))
    assert url.database and url.database.endswith("_test"), "La BD de pruebas debe terminar en _test"
    admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT", future=True)
    with admin.connect() as c:
        if not c.execute(text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": url.database}).scalar():
            c.execute(text(f'CREATE DATABASE "{url.database}"'))
    admin.dispose()
    eng = create_engine(url, future=True)
    Base.metadata.drop_all(eng)
    Base.metadata.create_all(eng)
    yield eng
    eng.dispose()


@pytest.fixture(scope="session")
def api_sessions(api_sync_engine):
    return sessionmaker(api_sync_engine, expire_on_commit=False, future=True)


@dataclass
class Team:
    """Dos usuarios: `owner` (miembro de la organización del proyecto) y `outsider` (no miembro)."""

    owner_id: UUID
    outsider_id: UUID
    org_id: UUID
    project_id: UUID


@pytest.fixture
def team(api_sessions) -> Team:
    from civilcode_api.models import Membership, Organization, Project, User

    sfx = uuid4().hex[:8]
    with api_sessions() as s:
        owner = User(email=f"o{sfx}@test.local", password_hash="x", full_name="Dueño")
        outsider = User(email=f"x{sfx}@test.local", password_hash="x", full_name="Externo")
        s.add_all([owner, outsider])
        s.flush()
        org = Organization(name="Org", slug=f"org-{sfx}")
        org2 = Organization(name="Otra", slug=f"otra-{sfx}")
        s.add_all([org, org2])
        s.flush()
        s.add(Membership(user_id=owner.id, organization_id=org.id, role="owner"))
        s.add(Membership(user_id=outsider.id, organization_id=org2.id, role="owner"))
        project = Project(organization_id=org.id, created_by_user_id=owner.id, code=f"P-{sfx}", name="Proyecto")
        s.add(project)
        s.commit()
        return Team(owner.id, outsider.id, org.id, project.id)


@pytest.fixture
def api_client(team, api_sessions, monkeypatch):
    """TestClient autenticado como `team.owner` (cambiar con `client.state["user"] = ...`).

    El dispatch a Celery se reemplaza por un registro en `client.dispatched` (no se ejecuta)."""
    from civilcode_api import tasks as api_tasks
    from civilcode_api.auth.dependencies import get_current_user
    from civilcode_api.db import get_db
    from civilcode_api.main import app
    from civilcode_api.models import User

    engine = create_async_engine(_test_url(), poolclass=NullPool)
    maker = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async def _db():
        async with maker() as s:
            yield s

    state: dict = {"user": team.owner_id}
    dispatched: list[str] = []

    async def _user():
        with api_sessions() as s:
            return s.get(User, state["user"])

    async def _dispatch(design_id: str) -> None:
        dispatched.append(design_id)
        return None

    monkeypatch.setattr(api_tasks, "dispatch_element_design", _dispatch)
    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[get_current_user] = _user
    with TestClient(app) as c:
        c.state = state  # type: ignore[attr-defined]
        c.dispatched = dispatched  # type: ignore[attr-defined]
        yield c
    app.dependency_overrides.clear()
