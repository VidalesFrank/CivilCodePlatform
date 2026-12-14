# -----------------------------------------------------------------------------
# Imagen Python compartida por api, worker y migraciones.
# Build context: raíz del monorepo (el api importa `engine` y el worker importa
# `civilcode_api` + `engine`, así que los tres paquetes van en la misma imagen).
# -----------------------------------------------------------------------------
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    UV_SYSTEM_PYTHON=1 \
    UV_LINK_MODE=copy

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        build-essential \
        libpq-dev \
        libgomp1 \
        libgfortran5 \
        libblas3 \
        liblapack3 \
        curl \
    && rm -rf /var/lib/apt/lists/*

RUN pip install uv

WORKDIR /app

# Manifiestos primero (cache de capas): solo se reinstala si cambian deps.
# El pyproject raíz define el workspace uv (fuentes `workspace = true`).
# README vacío: el pyproject raíz lo declara, pero copiar el real invalidaría
# esta capa (y reinstalaría todas las deps) con cada edición de documentación.
COPY pyproject.toml ./
RUN touch README.md
COPY packages/engine/pyproject.toml packages/engine/README.md packages/engine/
COPY apps/api/pyproject.toml apps/api/
COPY apps/worker/pyproject.toml apps/worker/
RUN mkdir -p packages/engine/src/engine apps/api/src/civilcode_api apps/worker/src/civilcode_worker \
    && touch packages/engine/src/engine/__init__.py \
             apps/api/src/civilcode_api/__init__.py \
             apps/worker/src/civilcode_worker/__init__.py \
    && uv pip install --system -e packages/engine -e apps/api -e apps/worker \
    && uv pip install --system "pytest>=8.3,<9.0"

# Código fuente (en dev se sobreescribe con bind mounts para hot reload).
COPY packages/engine/src packages/engine/src
COPY apps/api/src apps/api/src
COPY apps/api/alembic apps/api/alembic
COPY apps/api/alembic.ini apps/api/alembic.ini
COPY apps/worker/src apps/worker/src

WORKDIR /app/apps/api
EXPOSE 8000

CMD ["uvicorn", "civilcode_api.main:app", "--host", "0.0.0.0", "--port", "8000"]
