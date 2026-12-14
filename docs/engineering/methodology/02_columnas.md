# Metodología de diseño — Columnas y análisis de sección (diagramas de interacción)

> Estado: **extracción v0.1** (2026-12-14) desde ARCO (VB.NET, solo lectura) para
> portar a `engine.design.column` + núcleo compartido `engine.design.section`.
> Contrato de destino: [`../design-module-contract.md`](../design-module-contract.md).
>
> Convenciones de este documento:
> - **[ARCO]** = lo que hace el código ARCO hoy (con `archivo:línea`).
> - **[NSR-10]** = lo que exige la norma. Las citas de columnas DES/DMO/DMI se contrastaron
>   con el texto oficial del Título C (2026-12-14); lo que queda abierto va marcado
>   *(pendiente: motivo)*.
> - **[EMPRESA]** = criterio de empresa, no normativo.
> - **⚠ BUG / ⚠ DIFIERE** = posible error o divergencia ARCO↔norma o CivilCode↔norma. **No se corrigió nada**; se documenta.
> - Rutas ARCO relativas a `ARCO_Programa/DiagramaInteracción/` salvo que se indique `ARCO.Tests/`.
> - Los números de la sección 7 se obtuvieron **reproduciendo en Python el algoritmo ARCO
>   línea por línea** (no se ejecutó ARCO, que es de solo lectura). Antes de fijarlos como
>   fixtures, confirmarlos corriendo ARCO con los mismos datos.

---

## 1. Alcance

### 1.1 Qué cubre ARCO (módulo 02 Columnas + módulo 10 Análisis de sección)

| Tema | Cubre | Dónde |
|---|---|---|
| Columnas rectangulares (ETABS *Frame*) | Sí | `Formularios/02_Columnas/Form_02_PagColumnas.vb:49-226` |
| Columnas modeladas como *Pier* | Sí (mismo flujo, otros índices de tabla) | `Form_02_PagColumnas.vb:228-…`, `ColumnaService.vb:132-187` |
| Columnas circulares | Sí (espiral o estribo cerrado) | `ColumnaService.vb:513-690` |
| Diagrama P–M uniaxial por eje (M3 fuerte, M2 débil), bloque de Whitney | Sí | `Funciones/Diagrama_Interaccion_Rectangular.vb:311-454` |
| Verificación biaxial (Bresler lineal, α = 1) | Sí — **es el criterio que decide** | `ColumnaService.vb:349-429` |
| Criterio elíptico (α = 2) | Solo visual (DI 3D) | `Form_02_03_DI_3D.vb:200-241` |
| Cortante (Vc con axial + Vs), por eje | Sí, con demanda del análisis | `ColumnaService.vb:8-33` |
| Cortante por capacidad (Ve con Mpr) | **No** | — |
| Confinamiento Ash, s₀, L₀ (DMO; DES existe pero no se usa) | Sí | `ColumnaService.vb:34-74`, `:1200-1218` |
| ALR = Pu/(f'c·Ag) | Sí (criterio de empresa) | `ColumnaService.vb:76-98`, `:1253-1268` |
| Cuantía ρ mín./máx. | **No se encontró chequeo en código** (la doc dice que alerta) | — |
| Columna fuerte–viga débil | Sí, módulo aparte (15) | `Formularios/15_RelacionVigaColumna/RelacionVigaColumnaService.vb:1-70` |
| Esbeltez (C.10.10) | **No** | — |
| Traslapos / despiece longitudinal | **No** (solo L₀ provisto) | — |
| Importación de refuerzo desde planos (JSON) | Sí | `Funciones/RefuerzoImportService.vb` |
| Análisis de sección libre (θ rotado, circular, punto balanceado, eje neutro dado P, M–κ Mander) | Sí, módulo 10 | `Funciones/Funciones_10_AnalisisSeccion.vb`, `Formularios/10_AnalisisSeccion/AnalisisSeccionV2Service.vb` |

### 1.2 Capacidad de disipación

- **[ARCO]** El cálculo completo `RecalcularColumnaCompleta` **fija "DMO"** para confinamiento
  (`ColumnaService.vb:1163, 1203, 1211, 1213`). Las ramas DES de `FuncionConfinamiento`
  y `FuncionConfinamientoCircular` existen (`:55-61`, `:591, 600-603`) pero no se llaman
  desde el flujo de cálculo. DMI no tiene rama propia.
- Flexo-compresión, cortante y ALR no dependen de la disipación en ARCO.
- El módulo 15 (relación viga-columna) sí distingue: 1.2 (DES) / 1.0 (DMO, informativo)
  (`RelacionVigaColumnaService.vb:12-13, 306`). ⚠ **DIFIERE**: NSR-10 C.21.3.6.2 exige 1.2
  también en DMO (ec. C.21-4).

### 1.3 Qué NO cubre ARCO (y debe decidirse para CivilCode)

1. Cortante por capacidad (C.21.6.5.1 DES / C.21.3.3 DMO) y Vc = 0 en DES (C.21.6.5.2).
2. Límite Vs ≤ 0.66·√f'c·bw·d (C.11.4.7.9).
3. Esbeltez / magnificación de momentos (C.10.10).
4. Cuantías ρ (C.10.9.1, C.21.6.3.1) y nº mínimo de barras (C.10.9.2).
5. Dimensiones mínimas sísmicas (C.21.6.1.1-2 DES, C.21.3.5.1 DMO).
6. Separación máxima fuera de L₀ (zona no confinada).
7. Traslapos (C.21.6.3.2 DES, C.21.3.5.3 DMO, C.12.16/C.12.17) y despiece.
8. Superficie biaxial verdadera (rotación del eje neutro con iteración del ángulo del momento).

---

## 2. Entradas mapeadas al contrato

Unidades internas del contrato: kN, m, MPa, mm (diámetros, recubrimientos), mm² (áreas).
ARCO usa: m para geometría, mm² para áreas de barra, kN y kN·m para fuerzas, MPa.

### 2.1 `Materials`

| Campo contrato | ARCO | Notas |
|---|---|---|
| `fc_MPa` | `Tramo_Columna.fc` | Se lee de los **2 primeros caracteres** del nombre del material ETABS (`Form_02_PagColumnas.vb:120`). ⚠ frágil ("4000Psi" → 40). |
| `fy_MPa` | **420 fijo** | `ColumnaService.vb:1224-1233` (DI) y `:1185-1213` (cortante/confinamiento). |
| `fyt_MPa` | **420 fijo** | Igual. |
| `Es_MPa` | 200 000 fijo | `ColumnaService.vb:1224-1233`. |
| `lambda_` | no existe (λ = 1) | — |

### 2.2 `Geometry` (específica de columna)

| Campo propuesto | ARCO | Notas |
|---|---|---|
| `shape: "rect" \| "circ"` | `EsCircular` | Circular se detecta si la sección no está en la tabla rectangular (`Form_02_PagColumnas.vb:123-142`). |
| `b_m`, `h_m` | `B_Plano`, `H_Plano` | **Convención ARCO: B ≤ H siempre**: `B_Modelo = min(Depth, Width)`, `H_Modelo = max(…)` (`Form_02_PagColumnas.vb:94-119`). M3 se asocia a H y M2 a B (`ColumnaService.vb:379-385`). ⚠ ver BUG A7. |
| `D_m` | `Diametro` | |
| `cover_to_bar_center_m` | **0.05 fijo** para ubicar barras | `DistribuirBarrasConEsquinas` (`ColumnaService.vb:468-469`), circular `0.05F` (`:634, 1085`). |
| `cover_to_hoop_m` | **0.04 fijo** | d = H − 0.04 en cortante (`:16-17`), bc = B − 0.08 en confinamiento (`:37-38`), Dc = D − 0.08 (`:581-582`). |
| `clear_height_m` (ln) | **2.3 m fijo** | `ColumnaService.vb:53, 60, 598, 602` ⚠ BUG A4. |
| `story`, `label`, `stack_id`, `z_bot/z_top` | `Piso`, `Name_Elemento`, `Coordenadas` | `Coordenadas` "no lo llena ningún flujo" (CLAUDE.md ARCO). |
| `local_axis_angle_deg` | `AnguloOrientacion` | Solo visual (`Elemento_Columna.vb:154-159`). |
| `transverse_type: "ties" \| "spiral"` | `TipoTransversal` ("Espiral"/"Estribos") | Rectangular siempre estribos. |

### 2.3 `DemandSet`

- `Demand(combo, station, P, V2, V3, T, M2, M3)` — ARCO lee de ETABS E23
  *Element Forces – Columns* (P=8, V2=9, V3=10, T=11, M2=12, M3=13) o *Pier Forces*
  (P=7…M3=12), con detección por encabezado (`ColumnaService.vb:132-220`).
- **Signo**: ETABS P < 0 = compresión. El DI usa compresión positiva → `Pu_dia = −combo.P`
  (`ColumnaService.vb:406`).
- **Clave de combinación**: `"OutputCase (StepType)"`; normaliza E17 `"Env Max"` → `"Env (Max)"`
  (`ColumnaService.vb:249-260`).
- **Estaciones**: ⚠ ARCO **no conserva estaciones**. Para cada (tramo, combo) guarda la
  envolvente **componente por componente** de |valor| sobre todas las estaciones
  (`Form_02_PagColumnas.vb:203-209`, también `:404-409`, `:1250-1256`). Top y Bottom se
  evalúan luego con **las mismas** fuerzas; solo cambia el refuerzo. ⚠ BUG A8.
- **Listas de combinaciones independientes** (metadatos del `DemandSet`):
  - `ListA_Combinaciones_Design` → flexo-compresión (DI/Bresler).
  - `Lista_Combinaciones_Cortante` → cortante: para cada eje se toma el combo con
    máx |V| y su P **solo si es compresión** (`Form_02_PagColumnas.vb:1423-1466`).
  - `Lista_Combinaciones_ALR` → ALR (`ColumnaService.vb:1255`).
  Propuesta: `Demand.tags: set[str]` con `{"flexure","shear","alr","seismic"}`.

### 2.4 `DesignOptions`

| Campo | ARCO | Comentario |
|---|---|---|
| `dissipation` | fijo "DMO" en el cálculo | debe ser real (DES/DMO/DMI). |
| `umbral_cd` | `UMBRAL_CD = 0.895` (`Funciones/Funciones_00_Varias.vb:28`) | 0.895 = "redondear a 2 cifras y comparar con 0.90". **[EMPRESA]** |
| `bar_catalog` | #2…#8, #10 (sin #9, #11) | `Servicios/Funciones_Refuerzo.vb:5-29`; el importador rechaza #9/#11 en columnas. |
| `alr_limit` | 0.30 (planta) / 0.35 (reporte) | inconsistente, ver §6. |
| `flexure_envelope_with_etabs_As` | siempre activo | `CDFlexoEnvolvente` (§6). |
| `biaxial_method` | Bresler lineal | propuesta: `"bresler_linear" \| "load_contour" \| "pmm_surface"`. |

### 2.5 `Reinforcement` (columna)

| Campo propuesto | ARCO |
|---|---|
| `longitudinal_top`, `longitudinal_bottom`: conteo por calibre | `Refuerzo_Col_Top/Bottom.Barras_2…Barras_10` (`Elemento_Columna.vb:191-200`) |
| `bars: list[Bar(x, y, area, fy)]` opcional (distribución personalizada) | `Distribucion_Personalizada` + `Lista_Barras_Seccion` (`Elemento_Columna.vb:129-130`) — **si existe, se usa la misma para Top y Bottom** (`ColumnaService.vb:357-366, 1228-1229`). |
| `tie_bar` | `Numero_Barras_Estribo` ("#N" o "User") |
| `tie_area_long_mm2`, `tie_area_short_mm2` | `As_Sent_Largo/Corto` (si "User") |
| `legs_long`, `legs_short` | `Num_Ramas_Largo/Corto` (semántica ambigua, ver ⚠ A6 y §10) |
| `s_confined_m`, `s_general_m` | `Separacion_Estribos`, `Separacion_Estribos_ZNC` |
| `n_hoops_confined` | `Num_Estribos_ZC` |

---

## 3. Metodología paso a paso

Notación: B ≤ H (m); fc, fy, Es (MPa); áreas de barra Ab (mm²); fuerzas kN; momentos kN·m.
Los factores `·1000` y `/1000` de ARCO convierten MPa·m² → kN y MPa·mm² → kN.

### Paso 0 — Derivados del refuerzo (`ColumnaService.CalcularDerivadosRefuerzo`, `:1048-1125`)

1. `As_col = Σ nᵢ·AreaRefuerzo(#i)` por extremo (mm²) (`:1053-1063`).
2. `N = Σ nᵢ`; `ρ = As_col / (Ag·10⁶)` (`:1065-1074`).
3. **Área equivalente por barra**: `As_eq = As_col / N`; **todas** las barras del DI tienen
   `As_eq` y `db = √(4·As_eq/π)` (`:1076-1077, 1127-1135`). ⚠ DIFIERE: si se mezclan
   calibres (p. ej. 4#8 esquinas + 4#6), ARCO los promedia y pierde la posición real de las barras grandes.
4. Coordenadas: `DistribuirBarrasConEsquinas(B, H, N)` (rect.) o
   `DistribuirBarrasEnCirculo(D, 0.05, N)` (circ.) — ver §5.1.
5. `Barra_Long_Min` = barra más pequeña **del Top** (`:1104, 1139-1148`).
6. `Ash_Col_Largo = Num_Ramas_Largo·As_Sent_Largo`; `Ash_Col_Corto = Num_Ramas_Corto·As_Sent_Corto` (`:1123-1124`).

### Paso 1 — Diagrama de interacción uniaxial (núcleo compartido)

`Funcion_Diagrama_Interaccion(B, H, barras, fc, fy, Es, θ=0)` (`Diagrama_Interaccion_Rectangular.vb:311-454`).
Lo usan columnas, muros, vigas de fundación, módulo 10 (θ = 0) y `SRectangular`.

Hipótesis (NSR-10 C.10.2):
- εcu = 0.003 en la fibra extrema comprimida (C.10.2.3).
- Acero elastoplástico: fsᵢ = clip(Es·εsᵢ, −fyᵢ, +fyᵢ); fyᵢ por barra (`RefuerzoSimple.FyEfectivo`, malla 490 MPa en muros) (`:331-339, 380`).
- Bloque de Whitney: a = min(β₁·c, H); **β₁ = clip(0.85 − 0.05·(fc − 28)/7, 0.65, 0.85)** (C.10.2.7.3) (`:322, 372`).
- Momentos respecto al **centroide geométrico** (y = 0).

Para un eje neutro c (m), con fibra comprimida en Y_top = H/2 y dᵢ = Y_top − yᵢ:

```
εsᵢ = 0.003·(c − dᵢ)/c                                  (+ compresión)
Cc  = 0.85·fc·B·a·1000                       [kN]
Fsᵢ = (fsᵢ − 0.85·fc)·Abᵢ/1000  si dᵢ < c   [kN]   (descuenta concreto desplazado)
Fsᵢ =  fsᵢ·Abᵢ/1000              si dᵢ ≥ c
Pn  = Cc + ΣFsᵢ
Mn  = |Cc·(Y_top − a/2) + ΣFsᵢ·yᵢ|           [kN·m]
εt  = 0.003·(d_t − c)/c ,  d_t = Y_top − y_min  (barra más traccionada, CON signo)
```
(`:371-393`). ⚠ BUG A9: el descuento 0.85·fc se aplica si dᵢ < **c**; debería ser dᵢ < **a**
(solo las barras dentro del bloque desplazan concreto contado). Error pequeño y conservador.

**φ único** `PhiFlexoCompresion(εt, εy, espiral)` (`:302-309`, C.9.3.2.2, C.10.3.3, C.10.3.4):
```
φc = 0.65 (estribos) | 0.75 (espiral)
εt ≤ εy            → φ = φc
εt ≥ 0.005         → φ = 0.90
intermedio         → φ = φc + (0.90 − φc)·(εt − εy)/(0.005 − εy)
```
con εy = fy_extrema/Es (fy de la barra más traccionada) (`:333, 338, 392`).

**Compresión pura y meseta** (C.10.3.6.2 estribos; C.10.3.6.1 espiral):
```
P₀      = 0.85·fc·(Ag − Ast)·1000 + Σ fyᵢ·Abᵢ/1000          [kN]
Pn,max  = 0.80·P₀            (circular con espiral: 0.85·P₀)
φPn,max = 0.65·Pn,max        (espiral: 0.75·0.85·P₀)
```
(`:350-356`; circular `Funciones_10_AnalisisSeccion.vb:525-528`).
La meseta es **horizontal**: primer punto (M=0, Pn,max); luego se busca por bisección
c* ∈ [H, 50H] con Pn(c*) = Pn,max (61 iteraciones, tol 1e-5·H) y se agregan 9 puntos de c* a H
(`:410-433`). Cada punto se recorta: `Pn = min(Pn, Pn,max)`, `φPn = min(φ·Pn, φPn,max)`, `φMn = φ·Mn` (`:395-401`).

**Barrido**: c de H a 0.04 m en 50 pasos (51 puntos) (`:436-445`), y punto final
de tracción pura (M = 0, Pmin = −Σfyᵢ·Abᵢ/1000, φPmin = 0.9·Pmin) (`:358-360, 448-449`).
Salida: `(φMn, φPn, Mn, Pn)` ordenadas de compresión a tracción.

Notas del motor:
- Solo calcula **una rama de momento** (|M|). Con armado asimétrico (distribución
  personalizada) la otra cara no se evalúa. ⚠ DIFIERE.
- El parámetro `Angulo` solo rota las barras; el bloque sigue siendo B·a (rectángulo no rotado):
  **solo válido con θ = 0**. Para θ ≠ 0 se usa `DI_Rectangular10` con grilla (Paso 8).
- Tramo final c = 0.04 m → tracción pura se une con una recta (conservador).

### Paso 2 — Diagramas por eje de la columna (`FuncionDiagramaColumna`, `ColumnaService.vb:349-396`)

- **M3 (eje fuerte)**: `Funcion_Diagrama_Interaccion(B, H, barras(x, y))` — flexión con
  profundidad H.
- **M2 (eje débil)**: `Funcion_Diagrama_Interaccion(H, B, barras(y, x))` — intercambia X↔Y.
- Barras: si hay distribución personalizada se usa esa (misma para Top y Bottom); si no,
  `Lista_Detalles_Refuerzo_Top` o `_Bottom` según la estación.

### Paso 3 — Verificación biaxial: Bresler lineal (`ColumnaService.vb:398-428`)

Para cada combinación de diseño (filtrada por `ListA_Combinaciones_Design`):
```
Pu   = −P_ETABS                         (compresión +)
φMn3(Pu) = InterpolarMnEnPu(φPn_M3, φMn_M3, Pu)
φMn2(Pu) = InterpolarMnEnPu(φPn_M2, φMn_M2, Pu)
D/C  = |M3u|/φMn3(Pu) + |M2u|/φMn2(Pu)          (cada término solo si φMn > 0.001)
```
- `InterpolarMnEnPu` (`:310-325`): recorre la lista buscando P₁ ≥ Pu ≥ P₂, interpola lineal;
  si |P₁−P₂| < 0.001 devuelve M₁; **si Pu está fuera del rango devuelve 0**.
  ⚠ **BUG A1 (crítico)**: con Pu > φPn,max (columna sobrecargada) o Pu < φPmin, ambos φMn = 0,
  los dos términos se omiten y **D/C = 0** → la combinación no puede gobernar y si es la única
  el tramo queda como "sin cálculo" (`CDFlexoBiaxial` devuelve 0, `:748`), de modo que la
  envolvente cae en "Rel. aceros". Además, con Pu **exactamente** = φPn,max la meseta tiene
  dos puntos con igual P y devuelve M₁ = 0 → mismo efecto. Verificado numéricamente (§7, R1-e).
- Gobierna el **máximo D/C**; se guarda `F_Interaccion = round(maxDC, 3)`, combo, Pu, M3u, M2u.
- Se ejecuta Top y Bottom y `F_Interaccion = max(D/C_Top, D/C_Bottom)` (`:1231-1234`).
- Usuario ve **C/D = 1/F_Interaccion** (`:746-751`). Cumple si C/D ≥ `UMBRAL_CD`.
- ⚠ DOC: `criterios/02_columnas.html §2.2` escribe `F = Mu3/φMn3 + Mu2/φMn2 − 1.0`; el código **no** resta 1. La doc está mal.

**Circular** (`FuncionDiagramaColumnaCircular`, `:621-690`): isótropo, Mu = √(M3² + M2²),
D/C = Mu/φMn(Pu). Diagrama vía `PilaService.DiagramaInteraccionCircular` → `DI_Circular10`
con `espiral = (TipoTransversal = "Espiral")`. Barras: N barras de la **barra dominante**
(la mayor presente) en corona de radio D/2 − 0.05 (`:532-541, 632-639`).

### Paso 4 — Criterio elíptico (solo visual, `Form_02_03_DI_3D.vb`)

```
DC_e = √((M3u/φMn3(Pu))² + (M2u/φMn2(Pu))²)       (`:236-241`)
verde ≤ 1.0 ; naranja ≤ 1.1 ; rojo > 1.1          (criterios §3.2)
```
- ⚠ DIFIERE de la doc: la "superficie 3D" **no** se calcula rotando el eje neutro; es una
  elipse interpolada entre φMn3 y φMn2 a cada nivel de P (`:200-207`:
  `m3 = φMn3·cosθ`, `m2 = φMn2·sinθ`). α = 2 es **no conservador** frente a la superficie real
  de secciones rectangulares (exponente real típicamente 1.15–1.5) y frente a Bresler lineal.
- ⚠ El veredicto del formulario usa `dc <= 1.0` (`:261`) y no `UMBRAL_CD`.

### Paso 5 — Cortante (`FuncionCortante`, `ColumnaService.vb:8-33`)

Llamadas (`:1190-1197`):
- **Dirección 2**: `FuncionCortante(B, H, fc, 420, s, estribo, Num_Ramas_Largo, |V2|, |Pu_V2|)`
- **Dirección 3**: `FuncionCortante(H, B, fc, 420, s, estribo, Num_Ramas_Corto, |V3|, |Pu_V3|)`

Con (b, h) = (primer, segundo) argumento, d = h − 0.04 (m), Ae = b·d (m²):
```
Vs  = 0.75·n·Av·fyt·d/(s·1000)                                 [kN] (φ incluido; Av mm², s m)
Vc0 = 0.17·0.75·√fc·Ae·1000                                    C.11-3
Vc1 = 0.17·0.75·(1 + Pu/(14000·Ae))·√fc·Ae·1000                C.11-4
Vc2 = 0.29·√fc·Ae·1000·√(1 + 0.29·Pu/Ae)                       C.11-7 (tope)
Vc  = min(max(Vc0, Vc1), Vc2)
C/D = (Vc + Vs)/Vu
```
- s = `Separacion_Estribos` (zona confinada). La zona no confinada **no se verifica**. ⚠ A16.
- Demanda: por eje, combo de `Lista_Combinaciones_Cortante` con máx |V|; Pu de ese combo **solo si es compresión**, si no Pu = 0 (`Form_02_PagColumnas.vb:1452-1462`).
- ⚠ **BUG A2**: en Vc2 `0.29·Pu/Ae` mezcla kN con m² (kPa) en lugar de MPa (falta `/1000`) y le falta φ = 0.75 → Vc2 ≈ 100× mayor que el real, **nunca gobierna** (ej. 15 152 kN, §7 R2).
- ⚠ **BUG A2b**: C.11-4 usa Nu/(14·**Ag**); ARCO usa **Ae = b·d** (< Ag) → Vc1 algo mayor (no conservador, ~7 % en el término axial).
- ⚠ **BUG A2c**: tracción ignorada (Pu = 0 → Vc0). NSR-10 C.11.2.2.3 (C.11-8): Vc = 0.17(1 + 0.29·Nu/Ag)λ√fc·bw·d con Nu < 0. No conservador para columnas en tracción.
- ⚠ Falta Vs ≤ 0.66·√fc·bw·d (C.11.4.7.9) y Vc = 0 (DES, C.21.6.5.2). ⚠ Falta φ = 0.60 (C.9.3.4-a) cuando la resistencia nominal a cortante es menor que la asociada a Mn.
- **[NSR-10] no implementado en ARCO — cortante de diseño sísmico:**
  - DES (C.21.6.5.1): `Ve = (Mpr,sup + Mpr,inf)/ln`, Mpr con fs = 1.25·fy, φ = 1.0, al Pu que
    maximiza Mpr (del diagrama nominal con 1.25fy); Ve ≥ cortante del análisis; Ve no necesita exceder
    el asociado a Mpr de las vigas que llegan al nudo.
  - DES (C.21.6.5.2): Vc = 0 en L₀ si (a) cortante sísmico ≥ ½ del máximo requerido y (b) Pu < Ag·fc/20.
  - DMO (C.21.3.3): φVn ≥ menor de (a) cortante asociado a Mn en los extremos con el Pu más
    desfavorable y (b) cortante máximo de las combinaciones de diseño con E tomado como el **doble**
    del prescrito por el Título A (factor 2.0, no Ω₀; p. ej. U = 1.2D + 2.0E + 1.0L — C.21.3.3(b)).

**Circular** (`FuncionCortanteCircular`, `:546-571`): d = 0.8·D, Ae = D·d,
`Vc0 = 0.17·0.75·√fc·Ag·1000` (con **Ag**), `Vc1` con Ae, **Vc = min(Vc1, Vc0)** → el axial
nunca ayuda (⚠ DIFIERE del rectangular), `Vs = 0.75·2·Asp·fy·d/(s·1000)` (2 ramas),
Vu = max(V2, V3) (no vectorial).

### Paso 6 — Confinamiento (`FuncionConfinamiento`, `ColumnaService.vb:34-74`)

Llamadas (`:1210-1217`): dirección L con `(B, H)`, dirección C con `(H, B)`; siempre **"DMO"**.
Con (b, h) = argumentos (m), bc = b − 0.08, hc = h − 0.08, Ag = b·h, Ach = bc·hc:

| | DMO (ARCO = NSR-10 C.21.3.5.6-7 ✓) | DES (ARCO) | DES (NSR-10 C.21.6.4) |
|---|---|---|---|
| Ash₁ | 0.20·s·bc·fc·(Ag/Ach − 1)/fyt (C.21-2) ✓ | 0.30·s·bc·fc·(Ag/Ach − 1)/fyt | 0.3·s·bc·fc/fyt·(Ag/Ach − 1) (C.21-7) ✓ |
| Ash₂ | 0.06·s·bc·fc/fyt (C.21-3) ✓ | 0.09·s·bc·fc/fyt | 0.09·s·bc·fc/fyt (C.21-8) ✓ |
| s₀ | min(8·db,long,min, 16·db,estribo, min(b,h)/3, 0.15 m) ✓ | min(min(b,h)/4, 6·db, 0.15 m) | min(b_min/4, 6·db, so = 100 + (350 − hx)/3 ∈ [100, 150] mm) ⚠ |
| L₀ | max(ln/6, max(b,h), 0.50 m), **ln = 2.3 m fijo** ⚠ | max(ln/6, 0.45), **sin h** ⚠ | max(h, ln/6, 450 mm) (C.21.6.4.1) |

```
Ash      = max(Ash₁, Ash₂)·10⁶       [mm²]
Ramas_req = Ash / Ab,estribo
F_Ash    = Ash_Col / Ash             (C/D, `:1216-1217`)
```
- ⚠ **BUG A4**: ln = 2.3 m fijo en L₀ (`:53, 60`) — debe ser la luz libre real.
- ⚠ **BUG A4b**: L₀ DES omite max(b, h). (Hoy no se usa porque el flujo fija DMO.)
- ⚠ **A4c**: s₀ DES usa 150 mm fijo en vez de so(hx); y no se verifica hx ≤ 350 mm (C.21.6.4.2).
- ⚠ **A6 (semántica de ramas)**: el cortante V2 (d en H) y el Ash con bc = B − 0.08 usan **ambos** `Num_Ramas_Largo`. Para cortante cuentan las ramas paralelas a la fuerza (paralelas a H); para Ash con bc = B cuentan las ramas paralelas a bc (paralelas a B). Uno de los dos chequeos usa el conjunto de ramas equivocado según como se defina "ramas largo". Confirmar con el ingeniero (§10).
- **L₀ provisto** **[EMPRESA]**: `L0_Prov = 0.05 + Num_Estribos_ZC·s + 0.05`; `F_L0 = L0_Prov / max(L0_L, L0_C)` (`:1239-1241`).
- Nota en reporte: si `R_Ash_Min < 1` y fc,max ≤ 35 MPa sugiere la alternativa C.21.3.5.9 (`Form_02_01_ResultadosColumnas.vb:342-346`).

**Circular** (`FuncionConfinamientoCircular`, `:577-611`): Dc = D − 0.08,
`ρs,a = 0.45·(Ag/Ach − 1)·fc/fy` (solo espiral, C.10-5), `ρs,b = 0.12·fc/fy` (DES, C.21-6) o
`0.08·fc/fy` (DMO, C.21-1), `Asp,req = ρs·Dc·s/4·10⁶` mm².
⚠ **DIFIERE**: en NSR-10 la ec. C.10-5 se exige también a los aros circulares (no solo a la espiral)
tanto en DES (C.21.6.4.4(a)) como en DMO (C.21.3.5.5).
s₀ = min(D/4, 6db, 0.15) (DMO) / 0.10 (DES); L₀ como el rectangular.
⚠ **A5**: el Asp provisto se toma como `Ash_Col_Largo + Ash_Col_Corto` (= (ramas_L + ramas_C)·Ab)
(`:1206-1207`) — para una espiral el área es **una** barra; sobrestima por 2–4×.
⚠ s₀ DMO circular (D/4, 6db) no coincide con el DMO rectangular (8db, 16dbe, 1/3, 150).

### Paso 7 — ALR **[EMPRESA]** (`ColumnaService.vb:76-98, 1253-1268`)

```
ALR = |P| / (fc · Ag · 1000)
```
- Solo para las combinaciones de `Lista_Combinaciones_ALR`, **solo en el último tramo** de la
  lista (por el orden ETABS, el piso más bajo) (`:1257`). Peor ALR = máximo (`PeorALR`).
- Usa |P|: una tracción cuenta como compresión. ⚠
- La doc de `PeorALR` dice "NSR-10 C.21.6.3.1 limita ALR a 0.30" — **falso**: C.21.6.3.1 es
  la cuantía. El 0.30 es criterio de empresa (probablemente inspirado en ACI 318-19 §18.7.5.3,
  que endurece el confinamiento si Pu > 0.3·Ag·fc). NSR-10 solo usa Ag·fc/10 para clasificar
  el elemento como columna (C.21.6.1) y Ag·fc/20 para Vc = 0 (C.21.6.5.2).

### Paso 8 — Módulo 10: análisis de sección (`Funciones_10_AnalisisSeccion.vb`)

- `DI_Rectangular10(B, H, barras, fc, fy, Es, rec, θ)` (`:288-396`):
  θ = 0 → delega en `Funcion_Diagrama_Interaccion`; θ ≠ 0 → grilla 2D de celdas de concreto
  (`ConstruirGrillaRectangular10`), proyección p = x·sinθ + y·cosθ, bloque = celdas con
  p > projMax − a, a = min(β₁c, 2·projMax), barrido c de 2·projMax a 0.04 (50 pasos) +
  meseta (`AgregarTramoMeseta`, `:405-423`). ⚠ Solo devuelve la componente del momento
  **sobre el eje θ** (|Mcc + Mst| proyectado); con θ ≠ 0 en una sección rectangular el
  vector momento no es paralelo al eje neutro, y la componente ortogonal se ignora
  (método "ángulo de eje neutro", no "ángulo de momento").
- Punto balanceado: c_bal = 0.003/(0.003 + εy)·(2·projMax) (`:388-393`, `CalcBalanceRect` `:425-475`).
  ⚠ usa la profundidad total, no d_t.
- `DI_Circular10` (`:477-584`): segmento circular exacto (`SegCircular`, `:272-284`),
  tope 0.85P₀/φ0.75 (espiral) u 0.80P₀/φ0.65 (estribos), barrido c de D a 0.02 (60 pasos).
- `CalcularEjeNeutroDadoP` (`AnalisisSeccionV2Service.vb:42-132`): bisección de c para un Pn dado
  (nominal, sin φ), con εs y fs por barra y clasificación de zona (C.10.3.4).
- `MomentoCurvatura10` (`:636-…`) con Mander simplificado (`CalcularMander10`, `:207-245`:
  ke = 0.75, fl = 0.75·(ρx + ρy)/2·fyh, fcc = fc(−1.254 + 2.254√(1 + 7.94fl/fc) − 2fl/fc),
  εcc = 0.002(1 + 5(fcc/fc − 1)), εcu = max(0.003, 0.004 + 1.4ρs·fyh·0.12/fcc)). Informativo; no entra a verificaciones.
- ⚠ A15: `DistribuirBarrasRectangular10` (`:135-137`) divide `DiametroRefuerzo` (ya en **m**) por 2000 → el offset db/2 desaparece.

### Paso 9 — Envolventes y C/D global del tramo

- `CDFlexoBiaxial = 1/F_Interaccion` (0 = sin cálculo) (`:746-751`).
- `CDFlexoAceros` = peor de `F_Flexo_Top/Bottom = As_col/As_req,ETABS` (`:753-762, 1180-1181`).
- `CDFlexoEnvolvente = max(biaxial, aceros)` **[EMPRESA]** (`:764-769`).
- `CDCortanteTramo = min(F_Cortante_2, F_Cortante_3)` descartando 0 y ≥ 99 (`:805-812`).
- `PeorCDGlobalTramo = min(flexo envolvente, cortante)`; ALR no se mezcla (`:818-826`).
- Por columna: `Lista_F = {peor flexo, peor V2, peor V3}` + piso (`:1243-1251`).

---

## 4. Tabla de verificaciones

| id | artículo | demanda | capacidad | C/D o ratio | límite | ARCO |
|---|---|---|---|---|---|---|
| `col.pm.biaxial` | C.10.2, C.10.3; Bresler (criterio de diseño) | (Pu, M3u, M2u) por combo y extremo | φMn3(Pu), φMn2(Pu) | C/D = 1/(M3u/φMn3 + M2u/φMn2) | ≥ umbral_cd | ✓ (A1) |
| `col.pm.axial_max` | C.10.3.6 | Pu | φPn,max = 0.65·0.80·P₀ (0.75·0.85 espiral) | C/D = φPn,max/Pu | ≥ umbral_cd | ✗ implícito (y roto por A1) |
| `col.pm.axial_tension` | C.10.3 | −Pu | 0.9·fy·Ast | C/D | ≥ umbral_cd | ✗ (A1) |
| `col.pm.elliptic` | — (visual) | idem | idem | 1/DC_e | 1.0/1.1 | visual |
| `col.flex.as_ratio` | **[EMPRESA]** | As_req ETABS | As colocado | As_col/As_req | ≥ umbral_cd | ✓ |
| `col.shear.2`, `col.shear.3` | C.11.1.1, C.11.2.1.2, C.11.2.2, C.11.4.7.2 | Vu (análisis) | φ(Vc + Vs) | C/D | ≥ umbral_cd | ✓ (A2) |
| `col.shear.vs_max` | C.11.4.7.9 | Vs | 0.66√fc·bw·d | C/D | ≥ 1 | ✗ |
| `col.shear.capacity` | C.21.6.5.1 (DES), C.21.3.3 (DMO) | Ve (Mpr o Mn) | φVn | C/D | ≥ umbral_cd | ✗ |
| `col.conf.ash_L`, `col.conf.ash_C` | C.21.6.4.4 / C.21.3.5.7 | Ash req | Ash colocado | C/D | ≥ umbral_cd | ✓ (DMO fijo) |
| `col.conf.spiral` | C.10.9.3, C.21.6.4.4(a) | ρs req | ρs colocado | C/D | ≥ umbral_cd | ✓ (A5) |
| `col.conf.s0` | C.21.6.4.3 / C.21.3.5.6 | s colocado | s₀ | s₀/s | ≥ 1 | calculado, comparado solo en UI |
| `col.conf.hx` | C.21.6.4.2 | hx | 350 mm | ratio | ≤ 1 | ✗ |
| `col.conf.l0` | C.21.6.4.1 / C.21.3.5.6 | L₀ req | L₀ provisto | C/D | ≥ umbral_cd | ✓ (A4) |
| `col.s_outside_l0` | C.21.6.4.5 / C.7.10.5 | s ZNC | 6db, 150 mm (DES) | ratio | ≥ 1 | ✗ |
| `col.rho.min`, `col.rho.max` | C.10.9.1, C.21.6.3.1 (DES 4 %) | ρ | 1 %, 8 % / 4 % | ratio | — | ✗ (la doc dice que sí) |
| `col.bars.min` | C.10.9.2 | N | 4 (rect.), 6 (circ.) | ratio | ≥ 1 | ✗ |
| `col.alr` | **[EMPRESA]** | |Pu|/(fc·Ag) | — | ratio | 0.30 (planta) / 0.35 (reporte) | ✓ |
| `col.dims` | C.21.6.1.1-2 / C.21.3.5.1 | b_min, b/h | 300 mm, 0.4 (DES) | ratio | — | ✗ |
| `col.slenderness` | C.10.10 | klu/r | 22 / 34 − 12·M1/M2 | ratio | — | ✗ |
| `col.scwb` | C.21.6.2.2 | ΣMnb | ΣMnc | ΣMnc/ΣMnb | 1.2 (DES) | ✓ módulo 15 |
| `col.splice` | C.21.6.3.2, C.12.16, C.12.17 | — | — | — | — | ✗ |

---

## 5. Selección de refuerzo, detallado y despiece

### 5.1 Distribución de barras — `DistribuirBarrasConEsquinas(B, H, N)` (`ColumnaService.vb:463-511`)

```
N := max(N, 4)
Bci = B/2 − 0.05 ;  Hci = H/2 − 0.05          (eje de barra a 5 cm de la cara)
Lx = 2·Bci ;  Ly = 2·Hci
nRem = N − 4 ;  nPares = nRem \ 2
nL = Round(nPares·Ly/(Lx + Ly))   ← intermedias por CADA cara vertical (paralela a H)
nC = nPares − nL                  ← intermedias por CADA cara horizontal (paralela a B)
esquinas: (−Bci, Hci), (Bci, Hci), (Bci, −Hci), (−Bci, −Hci)
caras B:  x_k = −Bci + k·2Bci/(nC+1), y = ±Hci        k = 1..nC
caras H:  y_k = −Hci + k·2Hci/(nL+1), x = ±Bci        k = 1..nL
si N impar: barras extra en (0, Hci)              ⚠ (asimétrico; dos barras pueden coincidir)
```
- `Math.Round` de VB.NET es **redondeo bancario** (½ → par). Reproducirlo para igualdad exacta.
- **Usar esta y no `DistribuirBarrasPerimetro`** (espaciado uniforme en perímetro, sin garantizar esquinas, `:434-458`) ni `CoordenadasBarras` (legado, `:692-729`).
- Módulo 10 tiene variantes con recubrimiento real: `DistribuirBarrasRectangular10` (`Funciones_10:129-183`, mismo algoritmo) y `DistribuirBarrasPorLados` (`:64-123`, calibre distinto por esquina/superior/inferior/lateral).
- Circular: N barras a radio D/2 − 0.05, empezando arriba (`ColumnaService.vb:519-529`).

### 5.2 Estribos y confinamiento

- Sugerencias de UI **[EMPRESA]**: s ZC sugerida = min(B, H)/3; s ZNC sugerida = 2·s ZC
  (`Form_02_00_PagInfoColumnas.vb:81-87`).
- ARCO **no diseña** estribos: verifica Ash, s₀ y L₀ con los datos ingresados.
- Ramas: el importador gira ramas si `B_Plano > H_Plano` para mantener B ≤ H (`RamasGiradas`, CLAUDE.md ARCO §Importador).

### 5.3 Traslapos y despiece

- ARCO: **no** calcula traslapos ni despiece de columnas.
- [NSR-10] DES: empalmes por traslapo solo en la **mitad central** de la luz y diseñados como
  **empalmes de tracción** (C.21.6.3.2); traslapo a tracción clase B = 1.3·ld (C.12.15).
  Compresión: ls = 0.071·fy·db (fy ≤ 420) ≥ 300 mm (C.12.16.1); requisitos especiales de columnas en C.12.17.
  En toda la longitud del traslapo, refuerzo transversal según C.21.6.4.2-3.

### 5.4 Cambios de sección por piso

- ARCO trata cada **tramo** (piso) independiente: su propia sección (B, H), refuerzo Top/Bottom y combos.
- El importador de planos empareja por `Story|Label`, luego por cotas, y completa tramos
  sin dato con vecinos: **barras = tramo de arriba** (si no, abajo); **estribos y ramas = tramo de abajo** (si no, arriba); no extrapola (`RefuerzoImportService.vb:371-447`). **[EMPRESA]**
- El armado de un extremo es una unidad (no mezcla calibres viejos y nuevos).
- Sin chequeo de pendiente de doblado (1:6) ni de barras de arranque en cambios de sección.

### 5.5 Áreas de barra

`AreaRefuerzo` (`Servicios/Funciones_Refuerzo.vb:5-29`): #2=32, #3=71, #4=129, #5=199, #6=284,
#7=387, #8=510, #10=819 mm². `DiametroRefuerzo` = n·25.4/8 mm, devuelto en **metros** (`:31-53`).
⚠ CLAUDE.md de ARCO documenta otras áreas (32.3/71/129.4/199.7/284.3/387.1/509.7/817.4) — el código no las usa. Decidir el catálogo oficial (§10).

---

## 6. Criterios de empresa (no normativos)

| # | Criterio | Fuente |
|---|---|---|
| E1 | C/D ≥ 0.90 cumple; umbral efectivo 0.895 (redondeo a 2 cifras). Único para todo. | `Funciones_00_Varias.vb:14-28` |
| E2 | `F_Interaccion` guarda D/C; la UI muestra C/D = 1/D/C. 0 = "sin cálculo". | `ColumnaService.vb:426, 746-751` |
| E3 | Bresler **lineal** (α = 1) como criterio de decisión biaxial; el elíptico solo colorea. | `ColumnaService.vb:345-346` |
| E4 | **Envolvente de flexo = max(C/D Bresler, As_col/As_req ETABS)**: "cumple si cualquiera pasa". As_req viene de *Conc Col Sum – ACI 318-14* de ETABS. ⚠ No conservador: un Bresler que no cierra se compensa con el diseño uniaxial de ETABS. | `ColumnaService.vb:731-769` |
| E5 | Envolvente por estación: máx |·| de cada componente por combo (no concurrente). | `Form_02_PagColumnas.vb:203-209` |
| E6 | Barras al eje a 0.05 m de la cara; recubrimiento a estribo 0.04 m. | §2.2 |
| E7 | Todas las barras con área media As/N. | `ColumnaService.vb:1076-1077` |
| E8 | ALR = |P|/(fc·Ag) en el tramo inferior, combos ALR. Planta: <0.10 / 0.10–0.20 / 0.20–0.30 ámbar / >0.30 rojo. Reporte: ≤0.35 OK, ≤0.40 Alerta, >0.40 Revisar. **Inconsistente.** | `Form_Planta_Columnas.vb:565-576`, `Form_02_Reporte_Columnas.vb:468, 481, 746` |
| E9 | L₀ provisto = 0.05 + n·s + 0.05. | `ColumnaService.vb:1239` |
| E10 | s ZC sugerida = min(B,H)/3; s ZNC = 2·s ZC. | `Form_02_00_PagInfoColumnas.vb:81-87` |
| E11 | Convención B ≤ H y M3 ↔ H. | `Form_02_PagColumnas.vb:116-119` |
| E12 | Colores elípticos: ≤1.0 verde, ≤1.1 naranja (10 % de tolerancia). | criterios §3.2 |
| E13 | Relación viga-columna: 1.2 DES, 1.0 DMO informativo; Mnv con φ = 1, fy = 420, Mn de viga = max(Mn⁻, Mn⁺); proyección cuadrática de Mnc si la columna gira. | `RelacionVigaColumnaService.vb:4-70` |
| E14 | Importador: completar con vecinos (barras arriba, estribos abajo). | `RefuerzoImportService.vb:371-447` |
| E15 | fy = fyt = 420 MPa y Es = 200 000 MPa fijos. | `ColumnaService.vb:1185-1233` |
| E16 | Disipación "DMO" fija en confinamiento. | `ColumnaService.vb:1163` |

---

## 7. Casos de referencia para tests

> Calculados reproduciendo el algoritmo ARCO (incluidos sus defectos) en
> `scratchpad/arco_ref.py` (no versionado). **Confirmar con ARCO** antes de fijar como
> fixtures. Para CivilCode, separar: (a) tests de "paridad ARCO" donde ARCO es correcto y
> (b) tests normativos donde ARCO tiene bug (A1, A2, A4…), con el valor correcto.

### R1 — Columna 0.40 × 0.60 m, f'c 28, fy 420, 10 #6 (Ab = 284 mm²)

**R1-a Distribución** (`DistribuirBarrasConEsquinas(0.40, 0.60, 10)`): nPares = 3,
3·0.50/0.80 = 1.875 → **nL = 2, nC = 1**. Coordenadas (m):
`(−0.15, 0.25) (0.15, 0.25) (0.15, −0.25) (−0.15, −0.25) (0, 0.25) (0, −0.25) (−0.15, −0.083) (0.15, −0.083) (−0.15, 0.083) (0.15, 0.083)`.

**R1-b Puntos clave** (eje M3):
P₀ = 6 837.2 kN · Pn,max = 5 469.8 · **φPn,max = 3 555.3** · Pmin = −1 192.8 · φPmin = −1 073.5 kN.
Extremo de meseta: M3: Mn = 305.2, φMn = 198.4 kN·m; M2: Mn = 204.4, φMn = 132.9 kN·m.
Máx φMn3 = 490.6; máx φMn2 = 323.0 kN·m. 53 puntos por curva.

**R1-c φMn(Pu)** interpolado (kN·m):

| Pu (kN) | −300 | 0 | 500 | 1000 | 1500 | 2000 | 2500 | 3000 |
|---|---|---|---|---|---|---|---|---|
| φMn3 | 204.0 | 277.4 | 384.1 | 460.0 | 444.4 | 385.0 | 350.7 | 296.2 |
| φMn2 | 130.8 | 177.0 | 249.1 | 308.9 | 293.7 | 260.3 | 236.2 | 198.8 |

**R1-d Bresler** (P en convención ETABS):

| combo | P | M3 | M2 | φMn3 | φMn2 | D/C | C/D | DC_e |
|---|---|---|---|---|---|---|---|---|
| C1 | −1500 | 180 | 60 | 444.4 | 293.7 | 0.609 | 1.641 | 0.454 |
| C2 | −800 | 220 | 90 | 431.4 | 287.2 | **0.823** | **1.215** | 0.599 |
| C3 | −2900 | 50 | 20 | 309.0 | 207.5 | 0.258 | 3.873 | 0.188 |
| C4 | −3500 | 10 | 5 | 216.7 | 144.6 | 0.081 | 12.39 | 0.058 |
| C5 | +200 | 80 | 20 | 228.9 | 146.3 | 0.486 | 2.057 | 0.375 |

Gobierna C2: `F_Interaccion = 0.823`, C/D = 1.215.

**R1-e Bug A1** (debe fallar en CivilCode; ARCO da 0):
Pu = 3 700 kN (> φPn,max) → φMn3 = φMn2 = 0 → D/C = 0. Pu = −1 100 kN (< φPmin) → 0.
Pu = 3 555.348 (= φPn,max exacto) → 0. Pu = 3 555.0 → φMn3 = 198.5, φMn2 = 133.0.
**Esperado normativo**: C/D axial = 3 555.3/3 700 = 0.961 < 1 (y la combinación falla en P–M).

**R1-f Envolvente E4**: As_col = 2 840 mm²; si As_req ETABS = 2 400 → 1.18; envolvente = max(1.215, 1.18) = 1.215 ("Bresler biaxial").

### R2 — Cortante (misma columna; estribo #3, s = 0.10 m, Pu = 1 500 kN)

| Dirección | b | h | ramas | Vu | Vc0 | Vc1 | Vc2 (bug) | Vc | φVs | φVn | C/D |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 2 | 0.40 | 0.60 | 3 | 250 | 151.1 | 223.4 | 15 151.6 | 223.4 | 375.7 | 599.1 | 2.40 |
| 3 | 0.60 | 0.40 | 2 | 150 | 145.7 | 218.0 | 14 878.4 | 218.0 | 161.0 | 379.0 | 2.53 |

Esperado normativo dirección 2 (C.11-4 con Ag, mismo d = 560 mm): φVc = 0.75·0.17·(1 + 1 500 000/(14·240 000))·√28·400·560/1000 = **218.6 kN**
(vs 223.4 de ARCO); tope C.11-7 con φ: 0.75·0.29·√28·400·560·√(1 + 0.29·1 500 000/240 000)/1000 = **432.3 kN** (no gobierna).

### R3 — Confinamiento (misma columna, #3 @ 0.10, barra longitudinal mín. #6)

| Caso | bc (m) | Ash₁ | Ash₂ | Ash (mm²) | ramas req (#3) | s₀ (m) | L₀ (m) |
|---|---|---|---|---|---|---|---|
| DMO, L (b = 0.40) | 0.32 | 188.7 | 128.0 | **188.7** | 2.66 | 0.1333 | 0.60 |
| DMO, C (b = 0.60) | 0.52 | 306.7 | 208.0 | **306.7** | 4.32 | 0.1333 | 0.60 |
| DES, L (código ARCO) | 0.32 | 283.1 | 192.0 | **283.1** | 3.99 | 0.10 | 0.45 ⚠ |

s₀ DMO = min(8·19.05 = 152.4, 16·9.525 = 152.4, 400/3 = 133.3, 150) mm. L₀ DES normativo = max(0.60, ln/6, 0.45) = 0.60 (con ln ≤ 3.6 m).
L₀ provisto con 6 estribos @ 0.10: 0.70 m → F_L0 = 0.70/0.60 = 1.17.

### R4 — ALR

Pu = 1 500 kN, 0.40 × 0.60, f'c 28: ALR = 1500/(0.24·28·1000) = **0.223** (ámbar en planta).

### R5 — φ (de `ARCO.Tests/DiagramaModulo10MesetaTests.vb:18-30, 95-99`)

εy = 0.0021: φ(−0.003) = 0.65; φ(εy) = 0.65; φ(0.005) = 0.90; φ((εy + 0.005)/2) = **0.775**;
φ(0.0052) = 0.90. Espiral: 0.75, 0.75, 0.90, medio = **0.825**.

### R6 — Meseta (de `ARCO.Tests/DiagramaInteraccionMesetaTests.vb`, `DiagramaModulo10MesetaTests.vb`, `PilaDiagramaCircularTests.vb`)

- Muro 0.20 × 3.00, fc 28, #5 @ 0.20 en dos capas (x = ±0.06): Pn(0) = Pn(1) = 0.8·P₀ (±1 kN), Mn(0) = 0, Mn(1) > 0, φPn(0) = φPn(1) = 0.65·0.8·P₀, Pn monótono no creciente.
- Rectangular 0.40 × 0.60, θ = 30°: mismas propiedades; θ = 0.5° ≈ θ = 0 (φMn máx ±5 %).
- Circular D = 0.80, 12 #6: espiral → Pn,max = 0.85P₀, φ = 0.75; estribos → 0.80P₀, φ = 0.65; Pmin = −fy·Ast, φPmin = 0.9·Pmin; ≥ 40 puntos.

### R7 — Parsing ETABS (de `ARCO.Tests/ColumnaServiceTests.vb:52-140`)

Columna partida en sub-frames (mismo Story|Label, varios UniqueName) = **un** tramo; As_req Bottom = primera fila, Top = última (m² → mm², ×10⁶).

---

## 8. Comparación con CivilCode actual

Hay **tres implementaciones paralelas** de columnas en CivilCode; solo la del worker está conectada:

| Implementación | Archivo | ¿Se usa? |
|---|---|---|
| W: worker Celery (Bresler con φMn a P = 0) | `apps/worker/src/civilcode_worker/tasks/design_columns.py` + `services/column_*.py` + `tasks/_rc_helpers.py` | **Sí** (`civilcode_worker.tasks.design.run_column_design`, `design_columns.py:641`) |
| D: `ColumnDesigner` (curva 2 capas, check 4 puntos) | `packages/engine/src/engine/building/design/column_designer.py`, `column_check.py` | No (sin llamadores) |
| F: diseño inverso con fibras OpenSees | `packages/engine/src/engine/sections/design.py` + `analysis/interaction.py` | No desde el worker |

### 8.1 Existe / falta / difiere

| Tema | ARCO | CivilCode | Estado |
|---|---|---|---|
| DI por compatibilidad con barras reales (Whitney, φ variable, meseta 0.8P₀) | ✓ | D: 2 capas As/2 (`column_designer.py:58-161`); F: fibras **sin φ ni meseta**; W: ninguno | **Falta** núcleo correcto |
| Biaxial Bresler con φMn(Pu) por eje | ✓ | W: Bresler con **φMn a P = 0** (`design_columns.py:175-183, 281-286`); D: √(M2² + M3²) contra capacidad uniaxial (`column_designer.py:309`); F: DCR al ángulo de la demanda | **Difiere** |
| Evaluación por combinación | ✓ (todas) | W: máximos P, M3, M2 de **combos, estaciones y pisos distintos** (`design_columns.py:440-452`); D: solo el combo de mayor |M| (`column_designer.py:453-483`) | **Difiere** |
| Sección por piso | ✓ por tramo | W: **una sección (primer tramo válido) y un As para todo el stack** (`design_columns.py:384-470`) | **Difiere** |
| Cortante con axial | ✓ (A2) | `sections/shear.py:107-135` correcto (C.11-4 con Ag, C.11-8 tracción), **no usado por el worker**; W: Vc = 0.17√fc·b·d sin axial (`_rc_helpers.py:127-129`) | Parcial |
| Cortante por capacidad (Mpr) | ✗ | ✗ | **Falta en ambos** |
| Ash / ρs | ✓ | ✗ (solo separaciones) | **Falta** |
| s₀, L₀ | ✓ (A4) | W: `column_rebar_layout.py:74-98`; D: `column_designer.py:198-244` | Difiere (ver bugs) |
| ALR | ✓ empresa | ✗ | Falta |
| ρ mín/máx | ✗ | W: 1–4 %; `nsr10_check.py:55` y F: 6 % DES/DMO | Difiere entre módulos |
| Traslapos / despiece | ✗ | W: ld_c, "clase B = 1.3·ld_c", piezas de 9 m (`column_rebar_layout.py:58-71, 400-470`) | CivilCode adelante, con errores |
| Distribución con esquinas | ✓ | `rebar_selector.py:83-153`, `column_rebar_layout.py:178-237`, `sections/design.py:134-160` | Existe, 3 versiones |
| Circular | ✓ | F: sí; W/D: no | Parcial |
| Esbeltez | ✗ | ✗ | Falta |
| Columna fuerte–viga débil | ✓ módulo 15 | `nsr10_check.py:103-112` solo "info" | Falta |
| Superficie PMM | elipse visual | `analysis/pmm_surface.py` (rotación de eje neutro, nominal) | CivilCode adelante (sin φ) |
| Convención C/D y umbral | ✓ 0.895 | W/D usan D/C ≤ 1.0 | Difiere del contrato |

### 8.2 Posibles errores en CivilCode

- **C1** `design_columns._required_as_biaxial` (`design_columns.py:148-196`): la capacidad a flexión es
  `phi_mn_kNm(As/2, …)` de viga (φ = 0.90, sin axial). Por encima del balanceado la capacidad real
  es menor que Mn(P=0) → **no conservador** para columnas cargadas; por debajo, ignora el aumento por compresión.
  Además `d_x = h − cover − 1.2` cm y `d_y = b − cover − 1.2` usan Mux con b·d_x sin justificar qué eje es "x".
- **C2** Demanda no concurrente: `pu_worst`, `mux_worst`, `muy_worst` son máximos independientes sobre combos, estaciones y **pisos** (`design_columns.py:440-452`).
- **C3** Una sola sección/armado por stack: toma la primera geometría válida (base) y la usa para todo el alzado (`design_columns.py:384-397, 455-470`). Ignora cambios de sección.
- **C4** `column_rebar_layout.py:69-71`: traslapo = 1.3·ld_**compresión** mezcla la clase B (tracción) con ld de compresión; NSR-10 C.21.6.3.2 (DES) exige empalmes **de tracción** y en la **mitad** central (el docstring dice "tercio central", `:14`).
- **C5** `column_rebar_layout.py:88-96`: DMO s₀ = min(8db, b/4, 150) — NSR-10 C.21.3.5.6 es min(8db, 16dbe, ⅓·b_min, 150); DES fija 100 mm (conservador vs so(hx)); usa `b_cm/4` y no min(b,h)/4; s fuera de L₀ = min(16db, 48dbe, b, h, 150) para todas las disipaciones (DES: 6db y 150). Gancho 90° en DMO (`:367, 381, 392`) — los estribos cerrados de confinamiento requieren gancho sísmico de 135° (definición en C.2; C.21.3.5.8 los exige en DMO). `max(50, floor(s/25)·25)` puede dejar s > s₀ si s₀ < 50.
- **C6** `column_designer.design_column_stirrups` (`column_designer.py:198-244`): cita artículos **ACI 318-19 (C.18.x)** que no existen en NSR-10 (que usa C.21); DMO con 24·dbt, b/2 y 300 mm (ACI IMF), L₀ DMO 450 mm (NSR-10 DMO: 500 mm); `round(s/10)·10` puede **exceder** s_max (8·15.9 = 127.2 → 130) (`:230-231`); DMI con L₀ = 1.5·h inventado.
- **C7** `column_designer.column_checks` (`column_designer.py:313-318`): `shear_ok = Vu ≤ 2·φVc` (criterio inventado, sin Vs); d = max(b,h) − cover con bw = min(b,h) para ambos ejes.
- **C8** `column_check.pm_capacity` (`column_check.py:49-129`) + `check_pm` (`:134-181`): curva lineal de 4 puntos con φ = 0.65 en el balanceado y 0.90 en P = 0 (salto de φ); `cover_m` documentado "al centroide del acero" pero los llamadores pasan 0.040 (recubrimiento libre) → d sobrestimado; `pm_curve_points` usa φPn,max con **Ag** en vez de Ag − Ast (`column_designer.py:80`).
- **C9** `sections/design.py` + `analysis/interaction.py:209-237`: la capacidad es el **máximo momento del M–κ de fibras** (nominal, materiales Kent–Park/Mander), **sin φ, sin tope 0.80P₀, sin εcu = 0.003**; el DCR resultante es ~1/0.65 no conservador en compresión. El ángulo del eje neutro se toma igual al ángulo del vector demanda (`design.py:208-213`), que en secciones rectangulares no coincide. Fuera de rango P → DCR = ∞ (correcto, a diferencia de ARCO).
- **C10** ρmax DES = 6 % en `sections/design.py:339` y `nsr10_check.py:55` — NSR-10 C.21.6.3.1 limita DES a **4 %** (6 % es ACI 318 §18.7.4.1). El worker usa 4 % (`design_columns.py:158`): inconsistencia interna.
- **C11** `sections/shear.py:216-242`: columna DMO cita "C.21.4.4.3" (no existe en NSR-10 para columnas DMO; es C.21.3.5.6) y usa dim/4, 300 mm, sin 16dbe; falta el tope C.11-5/C.11-7; el artículo de tracción es C.11.2.2.3 (no C.11.2.1.3).
- **C12** `column_check.parse_section`: f'c por defecto 21 MPa si el nombre no lo trae; `ColumnDesigner._geometry` cae a 0.30 × 0.30 si no parsea (`column_designer.py:421`) — valores silenciosos.

### 8.3 Lo que CivilCode tiene y ARCO no (conservar)

Superficie PMM real por rotación del eje neutro (`analysis/pmm_surface.py`), cortante con axial correcto
(`sections/shear.py`), stacks verticales (`building/column_stacking.py`), despiece con ld y piezas comerciales,
M–κ con OpenSees.

---

## 9. Propuesta: `engine.design.section` (núcleo) + `engine.design.column`

### 9.1 Núcleo compartido `engine/design/section/` (columnas, muros, pilas, vigas de fundación)

```
engine/design/section/
  __init__.py
  types.py        # SectionShape (Rect|Circ|Polygon), Bar(x_m, y_m, area_mm2, fy_MPa|None),
                  # PMPoint(c, Pn, Mn, phi, phiPn, phiMn, eps_t), PMCurve, PMMSurface
  phi.py          # phi_flexo_compresion(eps_t, eps_y, spiral)  (= ARCO PhiFlexoCompresion)
  whitney.py      # pm_curve(shape, bars, mat, theta=0, *, spiral, n_sweep=50, c_end=0.04)
                  #   - Whitney exacto (rect analítico θ=0; polígono/grilla θ≠0; circ segmento exacto)
                  #   - meseta horizontal 0.80/0.85 P0 con bisección de c*
                  #   - ambas ramas de momento (+/−) para armados asimétricos
                  #   - descuento 0.85fc solo si d_i < a (corrige A9; flag `arco_compat`)
  capacity.py     # phi_Mn_at(curve, Pu) -> float | None   (None si fuera de rango; nunca 0)
                  # neutral_axis_for(P, ...)                (= CalcularEjeNeutroDadoP)
                  # balanced_point(...)
  biaxial.py      # bresler_linear(Mu3, Mu2, phiMn3, phiMn2)
                  # load_contour(alpha), bresler_reciprocal(Pnx, Pny, P0)
                  # pmm_surface(shape, bars, mat, n_theta) con iteración de ángulo de momento
                  # cd_on_surface(Pu, Mu3, Mu2, surface)   (radial, para verificación "exacta")
  probable.py     # Mpr(P) con fs=1.25fy, φ=1 (cortante por capacidad, nudos, muros)
  confinement.py  # mander(...) (informativo, para M–κ)
```
Reglas: puro, determinista, SI, cada función devuelve también los valores intermedios para la `trace`.
El motor OpenSees (`analysis/interaction.py`) queda para análisis no lineal, **no** para diseño.

### 9.2 Módulo `engine/design/column/`

```
engine/design/column/
  __init__.py     # ColumnModule(element_type="column", code="NSR-10", version="0.1.0"); registry
  inputs.py       # ColumnGeometry(shape, b_m, h_m, D_m, cover_hoop_mm, clear_height_m,
                  #                story, stack_id, local_axis_deg, depth_axis: "2"|"3")
                  # ColumnReinforcement(ends: {top, bottom}: list[Bar] | counts,
                  #                     tie_bar, legs_parallel_2, legs_parallel_3,
                  #                     s_confined_mm, s_general_mm, n_hoops_confined,
                  #                     transverse_type)
  layout.py       # distribute_with_corners(b, h, n, cover_to_center)  (paridad ARCO, Round bancario)
                  # distribute_circle(D, cover, n)
  flexure.py      # checks: col.pm.biaxial (por combo y extremo, con estación real),
                  #         col.pm.axial_max, col.pm.axial_tension, col.flex.as_ratio [empresa, opcional]
  shear.py        # col.shear.2/3 (C.11-4/-5/-7/-8 con Ag), col.shear.vs_max,
                  # col.shear.capacity (DES C.21.6.5 con Mpr; DMO C.21.3.3), Vc=0 DES
  confinement.py  # col.conf.ash_* / spiral, s0, hx, l0 (ln real), s fuera de L0
  detailing.py    # col.rho.*, col.bars.min, col.dims, splices (mitad central, tracción en DES)
  alr.py          # col.alr (ratio, límite de DesignOptions; nunca mezclado con C/D)
  slenderness.py  # col.slenderness (fase 2)
  designer.py     # check(inp, provided, opts) ; design(inp, opts):
                  #   1) ρ mínimo → enumerar (n, #) con esquinas, ρ ≤ ρmax(disipación)
                  #   2) evaluar check(); primer candidato con todos los C/D ≥ umbral
                  #   3) transversal: ramas por hx ≤ 350, s = min(s0, s_shear), Ash
```
- **Demandas**: mantener `station` (Top/Bottom) y evaluar cada extremo con **sus** fuerzas y **su** refuerzo (corrige A8). Las tres listas de combos de ARCO → `Demand.tags`.
- **Ejes**: no asumir B ≤ H ↔ M3. Usar `depth_axis` desde ETABS (t3 = Depth ∥ eje 2 resiste M3/V2) (corrige A7). Para paridad, un flag `arco_axis_convention`.
- **C/D**: `cd = capacidad/demanda`; para biaxial `cd = 1/(Σ Mu/φMn)`; para axial fuera de diagrama `cd = φPn,max/Pu` (corrige A1). `governing` = mínimo C/D.
- **Criterios de empresa** como `DesignOptions.company`: `flexure_envelope_with_etabs_As` (E4, default **off** salvo que el ingeniero lo pida), `alr_limit` (default 0.30), `bar_center_offset_m` (0.05), `uniform_bar_area` (E7, default off), `l0_provided_rule`, `long_bar_preference` (`thin` por defecto, decisión del ingeniero 2026-12-14: entre los armados con Ast ≤ Ast_min·(1 + `long_bar_as_tolerance`, 0.05) se elige el de menor calibre que cumpla P-M, columna fuerte–viga débil y traslapo; `min_as` = solo el mínimo Ast).
- **Version**: persistir `module_version` y el flag `arco_compat` usado, para poder comparar con fixtures de ARCO.
- **Tests**: `tests/design/column/test_layout.py` (R1-a), `test_pm_curve.py` (R1-b/c, R5, R6), `test_biaxial.py` (R1-d, R1-e con valor normativo), `test_shear.py` (R2 normativo + paridad), `test_confinement.py` (R3), `test_alr.py` (R4).

---

## 10. Dudas para el ingeniero

1. **Envolvente de flexo E4** (max(Bresler, As_col/As_req ETABS), "cumple si cualquiera"): ¿se mantiene en CivilCode? Es no conservadora. ¿Opción por proyecto con default apagado?
2. **Bresler lineal vs superficie PMM**: ¿Bresler lineal sigue siendo el criterio de decisión, o se acepta verificación sobre la superficie real (menos conservadora y exacta)? ¿El elíptico (α = 2) se elimina incluso como visual?
3. **ALR**: ¿límite 0.30 (planta) o 0.35/0.40 (reporte)? ¿Con P de compresión solamente? ¿En todos los pisos o solo el inferior? ¿Aplica igual a DMO?
4. **Semántica de `Num_Ramas_Largo/Corto`**: ¿"ramas largo" son las ramas **paralelas** al lado largo (que trabajan a cortante V2 y confinan bc = B) o las **distribuidas a lo largo** del lado largo? Hoy ARCO usa la misma cantidad para cortante en H y para Ash con bc = B (A6).
5. **Ejes**: ¿siempre se modela Depth (t3) ≥ Width (t2) en ETABS? Si no, ARCO asigna M3 al lado largo aunque ETABS diga otra cosa (A7). ¿Se toma la orientación real de ETABS?
6. **Estaciones**: ¿aceptan cambiar la envolvente por componente (E5) por evaluación por estación (Top con fuerzas de Top)? Cambia resultados.
7. **Disipación**: ARCO fija DMO. En proyectos DES ¿se ha estado revisando a mano Ash 0.3/0.09, L₀ con h y s₀(hx)?
8. **ln**: ¿de dónde tomar la luz libre (altura de piso − altura de viga más alta que llega)? ARCO usa 2.3 m fijo.
9. **Cortante por capacidad**: ¿se implementa Ve con Mpr (DES) y Mn (DMO) desde la fase 1? (Resuelto el factor de DMO C.21.3.3(b): E se toma como 2.0·E, no Ω₀.)
10. **Áreas de barra**: ¿catálogo oficial = áreas nominales NTC 2289 (71, 129, 199, 284, 387, 510, 645, 819, 1006 mm²) o las de CLAUDE.md ARCO (284.3, 509.7, 817.4…)? ¿Se habilitan #9 y #11?
11. **Barras mixtas**: ¿se acepta dejar de promediar As/N (E7) y ubicar cada calibre (esquinas grandes)?
12. **fy/fyt**: ¿hay proyectos con fyt ≠ 420 (p. ej. estribos 280, malla 490)?
13. **ρmax**: confirmar 4 % para DES (C.21.6.3.1) y valor para DMO/DMI en la práctica de la empresa.
14. **Umbral C/D**: ¿se conserva 0.895 efectivo o 0.90 exacto en CivilCode?
15. **Circular**: ¿el "estribo cerrado" circular usa solo 0.08/0.12·fc/fy (como ARCO) o también 0.45(Ag/Ach − 1)?
16. **Nota C.21.3.5.9** del reporte (fc ≤ 35 MPa): ¿qué alternativa aplica la empresa exactamente?

---

## 11. Índice de referencias a código ARCO

Rutas relativas a `C:\00_PERSONALES\00_PROGRAMAS\04_ARCO\ARCO_Programa\DiagramaInteracción\` salvo indicación.

| Tema | Archivo:línea |
|---|---|
| Umbral C/D 0.895 | `Funciones/Funciones_00_Varias.vb:14-28` |
| Áreas y diámetros de barra | `Servicios/Funciones_Refuerzo.vb:5-29, 31-53` |
| Cortante rectangular | `Formularios/02_Columnas/ColumnaService.vb:8-33` |
| Confinamiento rectangular | `ColumnaService.vb:34-74` |
| ALR, PeorALR | `ColumnaService.vb:76-98` |
| Índices de tablas ETABS (E17/E23, Frame/Pier) | `ColumnaService.vb:100-293` |
| Clave de combo | `ColumnaService.vb:249-260` |
| InterpolarMnEnPu (A1) | `ColumnaService.vb:310-325` |
| AdaptarRefuerzoDI (swap X↔Y) | `ColumnaService.vb:329-343` |
| FuncionDiagramaColumna + Bresler | `ColumnaService.vb:349-429` |
| DistribuirBarrasPerimetro (no usar) | `ColumnaService.vb:434-458` |
| DistribuirBarrasConEsquinas | `ColumnaService.vb:463-511` |
| Circular: distribución, cortante, confinamiento, ALR, DI | `ColumnaService.vb:519-529, 546-571, 577-611, 613-616, 621-690` |
| CoordenadasBarras (legado) | `ColumnaService.vb:692-729` |
| Envolvente flexo (E4) y C/D global | `ColumnaService.vb:731-826` |
| Ángulos de orientación | `ColumnaService.vb:839-931` |
| Parseo *Conc Col Sum* (sub-frames) | `ColumnaService.vb:970-1011` |
| Derivados del refuerzo | `ColumnaService.vb:1048-1148` |
| Cálculo completo por columna (DMO fijo, fy 420) | `ColumnaService.vb:1165-1269` |
| Motor DI rectangular + φ único + meseta | `Funciones/Diagrama_Interaccion_Rectangular.vb:302-309, 311-454` |
| Motor DI legado (comentado) | `Funciones/Diagrama_Interaccion_Rectangular.vb:3-181` |
| Módulo 10: tipos, distribuciones, Mander | `Funciones/Funciones_10_AnalisisSeccion.vb:14-245` |
| Módulo 10: DI rectangular θ, meseta, balanceado | `Funciones_10_AnalisisSeccion.vb:288-475` |
| Módulo 10: DI circular | `Funciones_10_AnalisisSeccion.vb:477-584` |
| Módulo 10: M–κ | `Funciones_10_AnalisisSeccion.vb:636-…` |
| Eje neutro dado P, zonas | `Formularios/10_AnalisisSeccion/AnalisisSeccionV2Service.vb:42-132, 160-231` |
| Tramo_Columna (campos) | `Clases/Columnas/Elemento_Columna.vb:4-205` |
| Importación ETABS, B ≤ H, envolvente por estación | `Formularios/02_Columnas/Form_02_PagColumnas.vb:49-226, 94-121, 203-209` |
| Demanda de cortante por selección | `Form_02_PagColumnas.vb:1423-1466` |
| UI refuerzo: sugerencias s ZC/ZNC | `Formularios/02_Columnas/Form_02_00_PagInfoColumnas.vb:81-87` |
| DI 3D: elipse, DC_e, veredicto 1.0 | `Formularios/02_Columnas/Form_02_03_DI_3D.vb:200-207, 230-246, 257-266` |
| Umbrales ALR planta | `Formularios/02_Columnas/Form_Planta_Columnas.vb:565-576` |
| Umbrales ALR reporte | `Formularios/02_Columnas/Form_02_Reporte_Columnas.vb:468, 481, 746` |
| Nota C.21.3.5.9 | `Formularios/02_Columnas/Form_02_01_ResultadosColumnas.vb:342-346` |
| Relación viga-columna | `Formularios/15_RelacionVigaColumna/RelacionVigaColumnaService.vb:1-70, 306` |
| Importador de refuerzo (emparejar, vecinos) | `Funciones/RefuerzoImportService.vb:34-35, 108-157, 176-233, 371-447` |
| Tests columnas | `ARCO.Tests/ColumnaServiceTests.vb`, `DiagramaInteraccionMesetaTests.vb`, `DiagramaModulo10MesetaTests.vb`, `PilaDiagramaCircularTests.vb`, `ActualizadorColumnasTests.vb`, `RefuerzoImportTests.vb` |
| Documentación | `Documentacion/criterios/02_columnas.html`, `Documentacion/manual/04_columnas.html` |

### Resumen de hallazgos ARCO (ids usados arriba)

A1 interpolación fuera de rango → D/C = 0 · A2 Vc2 unidades/φ, A2b Ag vs Ae, A2c tracción ·
A4 ln = 2.3 fijo, A4b L₀ DES sin h, A4c s₀ DES sin hx · A5 Asp espiral sumando ramas ·
A6 ramas largo usadas en cortante y Ash · A7 M3 ↔ lado largo siempre · A8 envolvente no concurrente,
mismas fuerzas Top/Bottom · A9 descuento 0.85fc con c en vez de a · A15 db/2000 en módulo 10 ·
A16 zona no confinada sin cortante · doc: "−1.0" en Bresler, artículos C.22.4.2/C.21.2.2, chequeo de ρ inexistente,
superficie 3D descrita como rotación de eje neutro · 3D usa 1.0 en vez de UMBRAL_CD · ALR "NSR-10 C.21.6.3.1" falso.

---

## 12. Matriz de requisitos por nivel de disipación

> Regla 6 del contrato: DES, DMO y DMI son de primera clase. Esta tabla es la fuente de
> `engine/design/column/levels.py` (`RULES`); ningún otro archivo del módulo ramifica por nivel.
> Tests: `tests/design/column/test_column_levels.py` (una prueba por fila y nivel con cálculo a mano,
> más `design()` + `check()` extremo a extremo en los tres niveles).
> Artículos y ecuaciones contrastados con el texto oficial NSR-10, Título C (2026-12-14).
> Numeración de ecuaciones NSR-10 (no la de ACI 318): C.21-1 a C.21-3 (DMO), C.21-4 (columna
> fuerte – viga débil, DES y DMO), C.21-5 a C.21-8 (DES).

La columna DMO de esta tabla es la de **Pu > Ag·f'c/10** (C.21.3.2 → C.21.3.5). Con Pu ≤ Ag·f'c/10
rige C.21.3.4 (detallado tipo viga): ver la tabla «DMO con carga axial baja» a continuación.
`levels.frame_rules()` elige el juego con el Pu máximo de las combinaciones y lo deja en la memoria
(paso «Alcance del detallado DMO», C.21.3.2).

| Requisito | DES | DMO | DMI |
|---|---|---|---|
| Dimensión mínima / relación de lados (`col.dims.*`) | b_min ≥ 300 mm; b_min/b_max ≥ 0.4 — C.21.6.1.1, C.21.6.1.2 (T, C, I: 250 mm y A ≥ 0.09 m², no modelado) | b_min ≥ 250 mm — C.21.3.5.1 (T, C, I: 200 mm y A ≥ 0.0625 m², no modelado); sin relación de lados | sin requisito |
| Cuantía ρ (`col.rho.*`) | 0.01 ≤ ρ ≤ 0.04 — C.21.6.3.1 | 0.01 ≤ ρ ≤ 0.04 — C.21.3.5.2 | 0.01 ≤ ρ ≤ 0.04 — C.10.9.1 |
| Nº mínimo de barras, separación libre | 4 (estribos) / 6 (espiral) C.10.9.2; libre ≥ max(1.5db, 40, 4/3·agr.) C.7.6.3 | igual | igual |
| P-M biaxial y φPn,max (`col.pm.*`) | C.10.2, C.10.3.6 (0.80/0.85·P₀), φ C.9.3.2.2 | igual | igual |
| Esbeltez (`col.slenderness.*`) | C.10.10 | C.10.10 | C.10.10 |
| Cortante del análisis (`col.shear.{2,3}`) | Vc con axial C.11.2.1.2 / C.11.2.2.3; Vs C.11.4.7.2; Vs ≤ 0.66√f'c·bw·d C.11.4.7.9; s ≤ d/2 ó d/4 C.11.4.5 | igual | igual |
| Cortante de diseño sísmico (`col.shear.capacity_*`) | Ve = (Mpr,sup + Mpr,inf)/ln, Mpr con 1.25fy y φ = 1 en el rango de Pu, limitado por Mpr de vigas, Ve ≥ Vu — C.21.6.5.1 | φVn ≥ menor de (a) (Mn,sup + Mn,inf)/ln y (b) cortante máximo de las combinaciones con 2.0·E — C.21.3.3 ((b) lo entrega el usuario) | solo en los ejes con ln ≤ 5·c1 (c1 = dimensión en la dirección de la luz, C.2: t3 para V2, t2 para V3, D en circulares): C.21.2.3 → C.21.3.3 como en DMO; si ln > 5·c1, solo C.11 |
| Vc en lo | Vc = 0 si Ve sísmico ≥ ½Ve y Pu < Ag·f'c/20 — C.21.6.5.2 | Vc normal (C.11.2) | Vc normal (C.11.2) |
| φ = 0.60 si Vn < V@Mn | sí — C.9.3.4(a) | sí — C.9.3.4(a) (rige estructuras DMO y DES) | no (φ = 0.75, C.9.3.2.3) |
| Longitud lo (`col.conf.lo`) | max(h, ln/6, 450 mm) — C.21.6.4.1 | max(h, ln/6, 500 mm) — C.21.3.5.6(e)-(g) | no hay lo |
| Separación en lo, so (`col.conf.s_lo`) | min(b_min/4, 6db, 100 + (350 − hx)/3 ∈ [100, 150]) — C.21.6.4.3 | min(8db, 16dbe, b_min/3, 150 mm) — C.21.3.5.6(a)-(d) | min(16db, 48dbe, b_min) — C.7.10.5.2 (separación única) |
| Separación fuera de lo (`col.conf.s_mid`) | min(6db, 150 mm) — C.21.6.4.5 | s ≤ 2·s(lo), misma disposición — C.21.3.5.11; y C.7.10.5.2 (+ C.11.4.5.1) | C.7.10.5.2 (+ C.11.4.5.1) |
| Ash rectangular (`col.conf.ash_*`) | max(0.3·s·bc·f'c/fyt·(Ag/Ach − 1), 0.09·s·bc·f'c/fyt) — C.21.6.4.4(b), C.21-7, C.21-8 | max(0.20·s·bc·f'c/fyt·(Ag/Ach − 1), 0.06·s·bc·f'c/fyt) — C.21.3.5.7, C.21-2, C.21-3 (alternativa prescriptiva C.21.3.5.9 no implementada) | no aplica (C.7.10.5) |
| ρs espiral / aro circular (`col.conf.spiral`) | max(0.45(Ag/Ach − 1)f'c/fyt, 0.12f'c/fyt), espiral y aro — C.21.6.4.4(a), C.10-5, C.21-6 | max(0.45(Ag/Ach − 1)f'c/fyt, 0.08f'c/fyt), espiral y aro — C.21.3.5.5, C.21-1, C.10-5 | espiral: C.10-5 (C.10.9.3); aro: no aplica |
| Paso de espiral | libre 25–75 mm — C.7.10.4.3 | igual | igual |
| hx (`col.conf.hx`) y soporte lateral (`col.ties.support_*`) | hx ≤ 350 mm — C.21.6.4.2; esquinas y alternas, ≤ 150 mm libres — C.7.10.5.3 | hx ≤ 350 mm — C.21.3.5.8; y C.7.10.5.3 | solo C.7.10.5.3 |
| Calibre del estribo (`col.ties.size`) | #3 (long. ≤ #10), #4 (#11, #14) — C.7.10.5.1 | igual | igual |
| Gancho (`col.ties.hook`) | sísmico 135°, 6db ≥ 75 mm — C.2 (estribo cerrado de confinamiento, gancho sísmico), C.21.6.4.2 | sísmico 135°, 6db ≥ 75 mm — C.2, C.21.3.5.8 (estribos cerrados de confinamiento) | estándar de estribo 90°/135° — C.7.1.3 |
| Traslapo: ubicación / clase (`col.splice.fit`) | mitad central de ln, tracción clase B, con s ≤ so en todo el traslapo — C.21.6.3.2, C.12.15.1 | mitad central de ln, empalme de tracción clase B — C.21.3.5.3, C.12.15.1 (sin exigencia de so en el traslapo) | clase B, sin restricción de zona — C.12.15.1, C.12.17 |
| Columna fuerte – viga débil (`col.scwb.*`) | ΣMnc ≥ 1.2·ΣMnb, Mnc mínimo en el rango de Pu — C.21.6.2.2 (C.21-4); alternativa C.21.6.2.3 | igual — C.21.3.6.2 (C.21-4); alternativa C.21.3.6.3 (columna ignorada en rigidez/resistencia, confinada hasta la cimentación, ≤ 10 % de las columnas del piso) — se informa en la nota del chequeo | no aplica |
| ALR (`col.alr`) | **[EMPRESA]** límite `alr_limit_DES` → `alr_limit` → 0.30 | **[EMPRESA]** `alr_limit_DMO` → `alr_limit` → 0.30 | **[EMPRESA]** `alr_limit_DMI` → `alr_limit` → 0.30 |

**DMO con carga axial baja (Pu ≤ Ag·f'c/10, C.21.3.2 → C.21.3.4)** — filas que cambian respecto a la
columna DMO de arriba (las demás, iguales: P-M, esbeltez, cortante del análisis, C.21.3.3, φ = 0.60 de
C.9.3.4, columna fuerte – viga débil C.21.3.6.2, calibre C.7.10.5.1, ALR):

| Requisito | DMO, Pu ≤ Ag·f'c/10 |
|---|---|
| Dimensión mínima (`col.dims.min`) | b_min ≥ 200 mm — C.21.3.4.1 |
| Cuantía ρ (`col.rho.*`) | 0.01 ≤ ρ ≤ 0.04 — C.10.9.1 (la columna sigue siendo elemento a compresión; los límites de C.21.3.4.3 se formulan para el refuerzo superior e inferior de una viga — interpretación CivilCode) |
| Longitud confinada (`col.conf.lo`) | 2h desde la cara del apoyo — C.21.3.4.6, con h = mayor dimensión de la sección (conservador) |
| Separación en 2h (`col.conf.s_lo`) | min(d/4, 8db, 24dbe, 300 mm) — C.21.3.4.6(a)-(d), d = menor altura efectiva (conservador) |
| Separación fuera de 2h (`col.conf.s_mid`) | min(d/2 (C.21.3.4.8), C.7.10.5.2) |
| Ash / ρs de aro / hx | no aplican; soporte lateral C.7.10.5.3 (C.21.3.4.7); espiral C.10-5 (C.10.9.3) |
| Gancho (`col.ties.hook`) | sísmico 135° — C.21.3.4.6 (estribos cerrados de confinamiento), C.21.3.4.8 |
| Traslapo (`col.splice.fit`) | clase B en cualquier punto de ln (C.21.3.4.5 solo lo prohíbe dentro del nudo), C.12.15.1 |

Notas de implementación:
- El diseño (`design()`) también sigue la matriz: el paso máximo entre barras se limita a hx solo
  donde hay hx (DES); el gancho propuesto es el mínimo exigido por el nivel; en DMI la separación es
  única (no hay zona lo); columna fuerte – viga débil es criterio de aceptación del armado
  longitudinal en DES y DMO.
- En DES y DMO, si no se entregan ΣMnb de las vigas, C.21.6.2.2 / C.21.3.6.2 no se verifica y se emite advertencia.
- En DMO la separación fuera de lo del diseño se limita a 2·s(lo) (C.21.3.5.11).
- En DMO, si no se entrega el cortante de las combinaciones con 2.0·E, Ve = opción (a) y se emite advertencia.
- C.21.3.2 (resuelto 2026-12-14): en DMO, si el Pu mayorado máximo de las combinaciones no excede
  Ag·f'c/10 (igualdad incluida) el detallado es el de C.21.3.4 (`DMO_LOW_AXIAL`); si lo excede, el de
  C.21.3.5. C.21.3.3 y C.21.3.6 rigen en ambos casos. Tests: `test_alcance_c2132_por_nivel`,
  `test_umbral_c2132_dmo`, `test_design_dmo_carga_axial_baja_c2134`.
- C.21.2.3 (resuelto 2026-12-14): en DMI, cada eje de cortante con ln ≤ 5·c1 se diseña con el
  cortante de C.21.3.3 (opción (a) con Mn, o (b) con 2.0·E si se entrega `shear_amplified_e_*`;
  sin (b) se advierte). φ sigue en 0.75 (C.9.3.4 no rige DMI). Tests:
  `test_capacidad_columna_corta_por_nivel`, `test_capacidad_dmi_columna_corta_valores`.
