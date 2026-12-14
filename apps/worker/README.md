# apps/worker — Celery

Workers asíncronos para tareas largas: importación ETABS, análisis modal/espectral/NLTH/IDA, diseño, generación de DXF/PDF, cálculo de cantidades.

Usa `os.fork()` para OpenSees (no thread-safe). Ejecuta obligatoriamente en Linux (Docker en Windows está OK).

## Colas (propuestas Fase 2)

| Cola | Workers | Trabajos |
|---|---|---|
| `import` | 2 | `import_etabs`, `validate_building` |
| `analysis` | 2-4 | `modal`, `spectral`, `nlth`, `ida` |
| `design` | 2-4 | `design_beams`, `design_joists`, `design_columns`, `design_walls` |
| `rendering` | 1-2 | `render_drawing_dxf`, `render_memoria_pdf`, `render_3d_snapshot` |

## Dev (futuro)

```bash
cd apps/worker
uv sync
uv run celery -A worker.celery_app worker --loglevel=info -Q analysis,design
```

## Diseño genérico (Fase 3)

`tasks/design_elements.py` (`civilcode_worker.tasks.design.run_element_design`) solo orquesta:
fila `element_designs` → adapter del tipo (`design_adapters/<tipo>.py`) → `engine.design.registry.get(tipo).design(...)`
(o `.check(...)` si la fila trae refuerzo) → `DesignResult` serializado en la fila. Sin matemática NSR-10 en el worker.

- Adapters de modelo: `beam`, `column`, `wall`, `footing`. Los demás tipos usan `ManualAdapter`
  (entrada JSON del módulo en la petición). Añadir un adapter = añadir un archivo en `design_adapters/`
  (se descubre solo).
- Las tasks `design_beams/columns/walls/footings.py` quedan **deprecadas** (las usa la UI vieja).

## Tests

Usan una BD aparte `civilcode_test` en el mismo Postgres (la crean si no existe; nunca tocan la BD de
desarrollo). Desde la raíz del repo, con el stack arriba:

```bash
MSYS_NO_PATHCONV=1 docker compose run --rm --no-deps -w /app migrate \
  python -m pytest apps/api/tests apps/worker/tests -q
```

(`apps/api/tests`: serialización y catálogo, sin BD. `apps/worker/tests`: adapters, task de punta a punta y
router `/element-designs` con el worker en línea.)
