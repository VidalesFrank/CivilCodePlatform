# Metodologías de diseño — extraídas de ARCO

Extracción realizada el 2026-12-14 por 7 agentes en paralelo, leyendo ARCO
(`04_ARCO/ARCO_Programa`, VB.NET, solo lectura) y comparando con CivilCode.
Todas siguen el [contrato de módulos de diseño](../design-module-contract.md).

| Doc | Elementos | Módulo propuesto |
|---|---|---|
| [00_bases_comunes](./00_bases_comunes.md) | Barras, materiales, φ, ld/ganchos/traslapos, combinaciones, convenciones | `engine.design.common` |
| [01_vigas](./01_vigas.md) | Vigas + columna fuerte / viga débil | `engine.design.beam` |
| [02_columnas](./02_columnas.md) | Columnas + análisis de sección / diagramas P-M | `engine.design.column`, `engine.design.common.interaction` |
| [03_muros](./03_muros.md) | Muros estructurales (EB, ALR, LV, derivas) | `engine.design.wall` |
| [04_pilas_pilotes](./04_pilas_pilotes.md) | Pilas preexcavadas, pilotes y dados | `engine.design.pier`, `engine.design.pile_cap` |
| [05_nervios_losas_escaleras](./05_nervios_losas_escaleras.md) | Nervios, losas, escaleras | `engine.design.joist`, `.slab`, `.stair` |
| [06_cimentaciones](./06_cimentaciones.md) | Zapatas, vigas de fundación, muros de contención | `engine.design.footing`, `.grade_beam`, `.retaining_wall` |
| [07_no_estructurales](./07_no_estructurales.md) | Muros no estructurales (A.9), muro de sótano ("muro cortina" en ARCO) | `engine.design.nonstructural_wall`, `.basement_wall` |

**Advertencia sobre los casos de referencia:** salvo los marcados como
tomados de `ARCO.Tests`, los valores numéricos se obtuvieron replicando en
Python las fórmulas de ARCO o calculando a mano; ARCO no se ejecutó. Deben
confirmarse antes de fijarlos como fixtures. Las citas NSR-10 marcadas
"verificar" se escribieron de memoria.

## Decisiones ya resueltas

- **Criterio rector (decidido 2026-12-14):** donde ARCO y la NSR-10 difieren,
  CivilCode implementa la **NSR-10 correcta**; cada diferencia se documenta y
  los casos de referencia afectados se ajustan al valor normativo.
- **Catálogo de barras único:** tabla NSR-10 C.3.5 (áreas enteras como en el
  código de ARCO) completada con #9 = 645, #11 = 1006, #14 = 1452 mm².
- **Umbral C/D = 0.895** (`Funciones_00_Varias.vb:28`) es intencional: equivale
  a redondear a 2 cifras y comparar con 0.90. CivilCode adopta la misma regla.

## Hallazgos transversales

1. **Núcleo de interacción compartido.** Columnas, muros y pilas necesitan el
   mismo diagrama P-M normativo (Whitney, εcu = 0.003, φ variable, meseta
   0.8/0.85·P₀; secciones rectangular, circular y hueca). CivilCode hoy no lo
   tiene: el motor de fibras no aplica φ ni el tope de P₀, y el worker usa φMn a P = 0.
2. **No existe una base común de detallado** en ninguno de los dos programas:
   ld, ldh, ganchos y traslapos faltan o están mal (ARCO: ld ≈ 8× corto en dados;
   CivilCode: traslapo = 1.3·ld de compresión, divisor 2.1 en #7-#8).
3. **Catálogos de barras inconsistentes**: ARCO devuelve área 0 para #9, #11 y #14
   (confirmado en `Servicios/Funciones_Refuerzo.vb`); CivilCode tiene 4 tablas
   distintas (una con #4 = 127, #5 = 200).
4. **Numeración normativa**: ambos citan artículos ACI 318-19 como si fueran NSR-10.
5. **Convención C/D**: CivilCode reporta D/C ≤ 1.0 en varios módulos; ARCO usa C/D.
6. **CivilCode diseña con demandas ficticias** en muros (500/150/200 kN de config)
   y zapatas (`Pu_kN` global) cuando no hay datos reales, y puede reportar "ok".
7. **La lógica de diseño de CivilCode vive en el worker**, duplicando (y
   contradiciendo) el motor: debe migrar a `engine.design.*`.

## Errores críticos (del lado inseguro)

### ARCO (para corregir en ARCO; no se tocó)
| # | Elemento | Error | Estado |
|---|---|---|---|
| A1 | Columnas | Pu fuera del diagrama ⇒ φMn = 0 ⇒ D/C = 0: una columna sobrecargada parece sin demanda (`ColumnaService.vb:310-325, 410-415`) | **Confirmado** |
| A2 | Todos | `AreaRefuerzo` devuelve 0 para #9/#11/#14: el acero se pierde sin aviso | **Confirmado** |
| A3 | Pilas/dados | ld con coeficiente 0.055 en vez de 0.476 (64 mm vs 554 mm); un test fija el valor erróneo | Por confirmar |
| A4 | Pilas | Usa max(|MX|,|MY|) en vez de la resultante | Por confirmar |
| A5 | Muros | La flexión final acepta la lectura que pase de dos alternativas; DMI recibe valores DES | Por confirmar |
| A6 | Cimentaciones | El umbral 0.895 se aplica a FS geotécnicos (acepta FS volcamiento 2.69 vs 3.0); zapata sin acero puede salir "cumple" | Por confirmar |
| A7 | Losas | Coeficiente 0.66 donde la tabla clásica da 0.066 (caso 4, m = 0.85) | Por confirmar |
| A8 | Escaleras | Omite peso de peldaños; Ie con Mu mayorado subestima deflexión | Por confirmar |

### CivilCode (se corrigen al migrar al motor)
| Elemento | Error |
|---|---|
| Vigas | Cortante por capacidad: acero superior en ambos extremos, L en vez de Ln, gravedad inventada, sin DMO; separación confinada con db del estribo; longitud confinada DES con regla de columnas |
| Columnas | Sin P-M normativo; sin Mpr ni Ash; un armado por stack completo; ρmax DES 6 % (debe ser 4 %) |
| Muros | hw = altura de un piso ⇒ αc 0.25 en vez de 0.17 (Vc +47 %); umbral de EB 10× bajo; demandas por defecto |
| Zapatas | Presión mayorada vs q_adm; punzonamiento sin αs y solo zapata central; ignora momentos; Pu global |

## Estado de implementación

| Fase | Alcance | Estado |
|---|---|---|
| 0 | `engine.design` (tipos, registro) + `engine.design.common` (barras C.3.5, materiales, φ, C/D, ld/ldh/traslapos, ganchos, flexión, cortante, recubrimientos, combinaciones B.2.4 + 100/30, núcleo P-M poligonal biaxial) | ✅ 2026-12-14 — 49 tests |
| 1 | Vigas, columnas, muros, zapatas (reemplazan la lógica del worker) | ✅ con matriz DES/DMO/DMI |
| 2 | Pilas y dados, nervios/losas/escaleras, vigas de fundación, muros de contención, no estructurales, muro de sótano | ✅ con matriz por nivel |
| 2.5 | Resolver citas «verificar texto NSR-10» contra el texto oficial; respuestas del ingeniero | ✅ 2026-12-14: las 111 marcas resueltas contra los Títulos B, C y H (vigas, columnas, muros y cimentaciones). Hubo reglas corregidas en vigas DMO/DES, columnas DMO (s fuera de lo ≤ 2·s(lo), ρs de aro circular con C.10-5, φ 0.60, traslapo en la mitad central, ΣMnc ≥ 1.2ΣMnb, hx ≤ 350), muros DMO (EB: s del borde, φ 0.60), empalme dovela–columna DMO y vigas de amarre DMI. Segunda pasada (2026-12-14, con el Título A): fuerza de amarre A.3.6.4.2 confirmada (≥ 0.25·Aa·P, en los tres niveles y en toda zona, también amenaza baja; factor ≥ 0.25; P mayorada como interpretación conservadora); sin Ω₀ en zapatas aisladas (A.3.7.2(a), A.3.3.9); C.21.9.2.2 implementado en muros DES/DMO con `BuildingUse` (A.2.5.1); columnas DMO con Pu ≤ Ag·f'c/10 detalladas por C.21.3.4 (C.21.3.2) y columnas DMI con ln ≤ 5·c1 con el cortante de C.21.3.3 (C.21.2.3); muros de contención con B.2.4-5 literal (sin H) y γH opcional [EMPRESA] `rw_b245_gamma_H`. Pilas y dados rehechos por nivel con la Tabla C.15.11-1, C.21.12.4 (solo DES) y el anclaje a tracción de C.15.11.2; los límites axiales 0.25/0.33/0.35·f'c resultaron ser C.15.11.3 (normativos). Quedan para el ingeniero: rótula en la cabeza de pilotes DES por defecto, C.21.12.4.6 sin implementar, la altura de la zona de fluencia de C.21.9.2.4(c) en muros (criterio CivilCode). Decisiones del ingeniero: ver abajo |
| 3 | Worker solo orquesta (`registry.get(tipo).design(...)`), persistencia y UI genéricas por tipo | Pendiente |

## Decisiones del ingeniero (2026-12-14)

| Tema | Decisión | Dónde |
|---|---|---|
| Signo de momentos ETABS en zapatas | ey = −Mx/P (M2), ex = +My/P (M3) | `footing/inputs.py`, `footing/designer.py` |
| Contacto mínimo zapata–suelo | 100 % con servicio estático, 75 % con sismo [EMPRESA] | `footing/soil.py` (`min_contact_static/seismic`) |
| Deslizamiento en muros de contención | FS estático **1.60**: lo exige la Tabla H.6.9-1. Se había preguntado 1.5, pero queda el mínimo NSR-10. Con sismo 1.05 | `retaining_wall/inputs.py` (`StabilityLimits`) |
| Empuje pasivo en deslizamiento | 50 % del pasivo de Rankine [EMPRESA] | `retaining_wall/inputs.py` (`passive_fraction`) |
| Esfuerzos axiales de pilas 0.25/0.33/0.35·f'c | Se mantienen. Al revisar el texto resultaron ser **NSR-10 C.15.11.3** (ecs. C.15-2 a C.15-5), no un criterio de ARCO: son obligatorios y la empresa solo puede hacerlos más estrictos | `pier/axial.py` (`pier_axial_coefs`) |
| Armado longitudinal de columnas | Se prefieren más barras delgadas: entre los armados con Ast ≤ Ast_min·(1 + 5 %) se toma el de menor calibre que cumpla [EMPRESA] | `column/designer.py` (`long_bar_preference` = `thin`/`min_as`, `long_bar_as_tolerance`) |
| Empuje sísmico de tierras | Mononobe-Okabe en muros de contención típicos (en voladizo, el muro cede). Wood por defecto en muros cortina o de sótano (apoyados en las losas, no ceden; Seed-Whitman solo si el estudio de suelos justifica flexibilidad) | `retaining_wall/pressure.py`; `basement_wall/inputs.py` (`SeismicEarth.method`) |
| Zona de apoyo en vigas sin dato | Ln/4 (con advertencia) | `beam/designer.py` |
| B.2.4-5 en muros de contención | Con **1.6H** por defecto [EMPRESA], más estricto que la NSR-10 literal (sin H): el empuje estático siempre existe cuando actúa el incremento sísmico; práctica ASCE 7-10 y posteriores. `rw_b245_gamma_H` = 0 da la lectura literal | `retaining_wall/analysis.py` |
| Rótula en la cabeza de pilotes DES | **Sí** por defecto (confinamiento C.21.6.4.2 a C.21.6.4.4, como el ACI 318-08 de origen y CR21.12.4.4); se puede declarar que no | `pier/levels.py` (`head_plastic_hinge`) |
| Exención C.21.12.4.6 (pilotes de edificaciones de 1–2 pisos con muros de carga livianos) | Implementada como dato a declarar; no se supone | `pier/inputs.py` |
| Fuerza de amarre A.3.6.4.2 | Con la carga **mayorada**: lo exige A.3.7.2(a) (diseño de la cimentación con fuerzas al nivel de resistencia) | `grade_beam`, `footing`, `pile_cap` |
| Aa, Av y zona por municipio | De la **hoja de la empresa** `AjusteFHE_V02.xlsx` (Ae, Ad del Apéndice A-4). Difiere del A-4 en 29 municipios (en Cúcuta, Villavicencio y Montería coincide con la Tabla A.2.3-2); el valor del A-4 se muestra como nota y, si la hoja es menor (13 municipios), se avisa como lado no conservador; el ingeniero confirmó usar la hoja también en esos 13 | `apps/api/scripts/apply_municipios_empresa.py`, `reference/nsr10_municipios.json` |

Por qué Wood en los muros cortina: Mononobe-Okabe supone una cuña activa, que solo se forma si el muro
se desplaza (Tabla H.6.4-1). Un muro apoyado en las losas no cede (H.6.4.4 ya exige K₀ en el caso
estático). Con H = 4 m, γ = 18 kN/m³ y kh = 0.15, Wood da un momento sísmico en la base de 86 kN·m/m;
Mononobe-Okabe (aprox. Seed-Whitman) da 39 kN·m/m.

Tests: `docker compose exec api python -m pytest /app/packages/engine/tests -q`
(1 fallo preexistente ajeno: `tests/test_seismic.py::test_bogota_suelo_D_spectral_params`, tolerancia 1e-6 sobre un dato redondeado a 4 cifras).
