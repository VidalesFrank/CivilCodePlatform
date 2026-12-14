# Contrato de módulos de diseño — `engine.design`

> Estado: **borrador v0.1** (2026-12-14). Objetivo: que añadir un tipo de elemento
> (viga, columna, muro, pila, nervio, losa, escalera, zapata, muro de contención…)
> sea escribir **un módulo del motor + sus tests**, sin tocar API, worker ni UI
> genérica.

## Principios

1. **El motor es puro.** `packages/engine` no conoce la base de datos, Celery,
   HTTP ni el sistema de archivos. Recibe datos y devuelve datos (dataclasses
   o Pydantic congelados). Toda la lógica normativa vive aquí, no en el worker.
2. **El worker solo orquesta**: carga de BD → arma el `DesignInput` → llama
   `module.design(input)` → persiste el `DesignResult`.
3. **Unidades SI internas**: kN, m, MPa, mm para diámetros y recubrimientos,
   mm² para áreas de barra. Conversiones solo en los bordes.
4. **Trazabilidad normativa**: cada verificación cita el artículo NSR-10
   (p. ej. `C.21.6.4.1`) y deja la ecuación con valores sustituidos para la
   memoria de cálculo.
5. **Convención C/D** (heredada de ARCO): `cd = capacidad / demanda`.
   Cumple si `cd >= UMBRAL_CD` (0.90 por defecto, configurable por proyecto).
   Las relaciones que no son C/D (p. ej. ALR) se reportan como `ratio` con su
   propio límite y nunca se mezclan con C/D.
6. **DES, DMO y DMI son de primera clase** en todos los elementos (decisión del
   ingeniero, 2026-12-14). Cada módulo implementa los requisitos explícitos de
   cada nivel (p. ej. C.21.3 para DMO, C.21.5/C.21.6/C.21.7/C.21.9 para DES,
   C.1–C.20 para DMI); prohibidos los atajos "DES o no-DES". Cada módulo
   documenta una matriz requisito × nivel y tiene tests para los tres niveles.
7. **Determinismo**: misma entrada ⇒ misma salida. Sin aleatoriedad ni estado global.

## Interfaz

```python
class DesignModule(Protocol):
    element_type: ElementType          # "beam" | "column" | "wall" | "pier" | "joist" | ...
    code: str                          # "NSR-10"
    version: str                       # semver del algoritmo, persistido con cada resultado

    def design(self, inp: DesignInput, opts: DesignOptions) -> DesignResult: ...
    def check(self, inp: DesignInput, provided: Reinforcement, opts: DesignOptions) -> DesignResult: ...
```

- `design` propone refuerzo; `check` verifica un refuerzo dado (importado de
  planos o editado por el ingeniero). Ambos devuelven el mismo `DesignResult`.
- Los módulos se registran en `engine.design.registry` por `element_type`.

## Tipos comunes (`engine.design.types`)

| Tipo | Contenido |
|---|---|
| `Materials` | `fc_MPa`, `fy_MPa`, `fyt_MPa`, `Es_MPa`, `lambda_` (concreto liviano) |
| `Geometry` | específica por elemento (sección, luces, alturas, espesores…) |
| `DemandSet` | lista de `Demand(combo, station, P, V2, V3, T, M2, M3)` + metadatos de combinación (sísmica sí/no, Ω₀ si aplica) |
| `DesignOptions` | `dissipation: "DES" \| "DMO" \| "DMI"`, `umbral_cd`, catálogo de barras permitido, recubrimientos, criterios de empresa |
| `Reinforcement` | longitudinal + transversal, específica por elemento |
| `Check` | `id`, `clause`, `description`, `demand`, `capacity`, `cd` o `ratio`, `limit`, `passes`, `governing_combo`, `equation` (texto con valores) |
| `DesignResult` | `status: "ok" \| "warn" \| "fail"`, `reinforcement`, `checks: list[Check]`, `governing: Check`, `warnings`, `trace` (pasos para la memoria), `module_version` |

## Estructura de un módulo

```
engine/design/<elemento>/
  __init__.py        # expone el DesignModule y lo registra
  inputs.py          # Geometry/Reinforcement específicos
  flexure.py, shear.py, detailing.py, ...   # verificaciones puras
  designer.py        # design() / check()
tests/design/<elemento>/
  test_*.py          # casos de referencia (fixtures de ARCO con valores esperados)
```

## ARCO es referencia, no el estándar

Decisión del ingeniero (2026-12-14): **CivilCode debe quedar por encima de ARCO**.
ARCO aporta conocimiento (criterios de empresa, flujo, casos reales), pero:

- La fuente de verdad es la **NSR-10**. Los tests validan contra valores
  normativos (cálculo a mano documentado, ejemplos de referencia); un caso de
  ARCO solo entra como fixture si coincide con la norma.
- No existe "modo compatible con ARCO". Cada divergencia se documenta en la
  metodología del elemento como corrección.
- Donde ARCO solo verifica, CivilCode también **diseña** (propone refuerzo) y
  **despieza**; y cubre lo que ARCO omite (esbeltez, traslapos, ganchos,
  φ = 0.60 sísmico, cortante por capacidad, carga lateral en pilotes…).
- Tolerancia por defecto en tests: 1 % en capacidades, igualdad exacta en
  selección de barras.

Las metodologías por elemento están en [`methodology/`](./methodology/).
