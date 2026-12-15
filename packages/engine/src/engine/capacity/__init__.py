"""Capacidad de elementos as-built — NSR-10.

Motor de capacidad *dado el refuerzo*: toma geometría + refuerzo + materiales y devuelve
la capacidad estructural (P-M biaxial, cortante, ALR, confinamiento provisto). NO propone
refuerzo — eso es `engine.design`.

Público objetivo: el flujo de **revisión estructural** (`element_reviews`), donde el
usuario carga lo que leyó del plano y pregunta "¿cumple con las demandas de ETABS?".

Submódulos:
- `column` — columnas (rect y circ) con 72 contornos P-M-M, cortante por eje y ALR.

Convenciones heredadas de `engine.design`:
- P > 0 compresión (kN). Mx = M3, My = M2 (kN·m). Ejes en mm.
- Sign-convention documentado en cada dataclass público.
- Umbral C/D singleton en `engine.design.common.UMBRAL_CD` — este módulo devuelve C/D
  crudo; el consumidor compara contra el umbral.
"""
