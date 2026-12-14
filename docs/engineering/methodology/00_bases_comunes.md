# 00 — Bases comunes de diseño (NSR-10) para todos los módulos

> Fuente: ARCO (VB.NET) y su `CLAUDE.md`. Estado: extracción, 2026-12-14.
> Objetivo: fijar **una sola** definición de barras, materiales, φ, desarrollo/ganchos/traslapos,
> recubrimientos, cuantías, combinaciones, C/D y convenciones ETABS para `engine.design.common`.
> Las rutas `file:line` son relativas a `ARCO_Programa/DiagramaInteracción/` salvo indicación.
> "Criterio de empresa" = decisión de EstrucMed que no sale de la norma; se parametriza, no se "corrige".

---

## 1. Catálogo de barras y áreas

### 1.1 Lo que ARCO usa de verdad

`AreaRefuerzo(barra)` (`Servicios/Funciones_Refuerzo.vb:5-29`) — función **sin tipo de retorno** (Object), áreas enteras en mm²:

| Barra | Área ARCO (mm²) | db ARCO `DiametroRefuerzo` (m) = n·25.4/8000 | db en `BarraDb` (mm) | NSR-10 C.3.5 (Tabla de barras) área / db |
|---|---|---|---|---|
| #2 | 32 | 0.00635 | 6.4 | 32 / 6.4 |
| #3 | 71 | 0.009525 | 9.5 | 71 / 9.5 |
| #4 | 129 | 0.0127 | 12.7 | 129 / 12.7 |
| #5 | 199 | 0.015875 | 15.9 | 199 / 15.9 |
| #6 | 284 | 0.01905 | 19.1 | 284 / 19.1 |
| #7 | 387 | 0.022225 | 22.2 | 387 / 22.2 |
| #8 | 510 | 0.0254 | 25.4 | 510 / 25.4 |
| #9 | **0** (no soportada) | 0 | — | 645 / 28.7 |
| #10 | 819 | **0.03175** | 32.3 | 819 / 32.3 |
| #11 | **0** (no soportada) | 0 | — | 1006 / 35.8 |
| "None"/otro | 0 | 0 | — | — |

Mallas electrosoldadas: enum `MallaTipo` D-84…D-335 (`eNum/eNum.vb:96-107`), fy malla **490 MPa** (`MuroService.FY_MALLA`, ARCO `CLAUDE.md:208`).

### 1.2 Inconsistencias del catálogo en ARCO

- **`CLAUDE.md` de ARCO está desactualizado**: dice `#2=32.3, #3=71.0, #4=129.4, #5=199.7, #6=284.3, #7=387.1, #8=509.7, #10=817.4` (`CLAUDE.md:69`) — son π·db²/4 con diámetros nominales en pulgadas. El código devuelve los valores enteros de la tabla NSR. Las pruebas de MNE pasan `71.0` y `129.4` (`ARCO.Tests/ServiciosModulosMenoresTests.vb:116-117`), mezclando ambas.
- `DiametroRefuerzo("#10")` = 31.75 mm vs 32.3 mm en `BarraDb` y en NSR (#9–#11 no son n/8").
- Tablas duplicadas: `eNum/eDiccionarios.vb:106-126` (`BarraAreas`, `BarraDb`), `Form_00_PaginaPrincipal.vb:57-72`, `Formularios/14_Pilotes/Services/DadoChequeosService.vb:224-237` (db en mm, #9/#11 = 0), `Formularios/08_VigasFundacion/Form_08_VigasFundacion.vb:947-960` (cm; desconocida → 1.27), `MuroService.vb:237-254` (db = √(4A/π)), Zapatas db fijo **15.9 mm** sea cual sea la barra (`ZapataService.vb:1224,1228`).
- **#9 en vigas**: `Form_09_Vigas.vb:2386` ofrece #9 y la importación de refuerzo lo acepta para vigas (`Funciones/RefuerzoImportService.vb:35`), pero `AreaRefuerzo("#9") = 0` → **As subestimado en silencio** (`VigaService.vb:906,2244,2251`). En columnas #9/#11 se reportan "no importables" (`RefuerzoImportService.vb:36,546-557`).

### 1.3 Propuesta CivilCode

Un único catálogo inmutable `engine.design.common.rebar.BARS` con la tabla NSR (columna derecha), #2–#11 + mallas, área en mm², db en mm. Cualquier barra desconocida **lanza error** (nunca 0). Opción `allowed_bars` en `DesignOptions` (p. ej. columnas sin #9/#11 como criterio de empresa).

---

## 2. Materiales y factores φ

### 2.1 Materiales

| Propiedad | ARCO | Norma | Dónde |
|---|---|---|---|
| fy barras | 420 MPa (fijo en import de frames, MNE, columnas) | — | `Funciones_DataTransformationETABS.vb:487`, `MNEService.vb:79`, `ColumnaService.vb:1224-1233` |
| fy malla | 490 MPa | — | `MuroService.FY_MALLA` |
| Es | 200 000 MPa (repetido en ≥ 7 sitios) | C.8.5.2 | `PilaService.vb:239`, `MuroService.vb:365`, `EscaleraService.vb:91`, … |
| Ec | 4700·√f'c MPa (en todos lados; nunca 3900) | C.8.5.1 | `Funciones_DataTransformationETABS.vb:451`, `MuroCortinaService.vb:199`, `EscaleraService.vb:71` |
| G | E/(2·(1+0.2)) | ν = 0.2 | `Funciones_DataTransformationETABS.vb:452` |
| f'c desde ETABS | `Fc/1000` (ETABS en kN/m² → MPa) | — | `Funciones_DataTransformationETABS.vb:449` |
| β1 | `max(0.65, min(0.85, 0.85 − 0.05·(f'c−28)/7))` | C.10.2.7.3 | `Diagrama_Interaccion_Rectangular.vb:322`, `Funciones_10_AnalisisSeccion.vb:305,489`, `VigaService.vb:89-92` |
| λ (liviano) | **no implementado** (=1) | C.8.6.1 | solo comentario en `NervioService.vb:608` |
| εcu | 0.003 | C.10.2.3 | motores DI |

Divergencias β1: Nervios β1 = 0.85 fijo (`NervioService.vb:510`); Escaleras ρb con 0.85 fijo (`EscaleraService.vb:128`); `DiseñoFlexion` usa `0.7225 − 0.04·(f'c−28)/7` (= 0.85·0.047, no 0.85·0.05) y sin piso 0.65 (`Funciones_00_Varias.vb:74-80`).

### 2.2 Factores φ (NSR-10 C.9.3)

| Acción | Norma | ARCO | Observaciones |
|---|---|---|---|
| Flexión controlada por tracción | 0.90 (C.9.3.2.1) | 0.90 en Vigas `VigaService.vb:545`, Nervios `NervioService.vb:486`, `DiseñoFlexion` `:98`, Contención `MuroContencionService.vb:25`, Zapatas `Funciones_Zapatas.vb:480` | Coherente. |
| Flexo-compresión (transición) | 0.65 estribos / 0.75 espiral → 0.90 con εt de εy a 0.005 (C.9.3.2.2) | **Única** `PhiFlexoCompresion(εt, εy, espiral)` (`Diagrama_Interaccion_Rectangular.vb:302-309`), εt con signo | Pilotes usa `Const phi = 0.65F` fijo sin transición (`PiloteService.vb:665`). El motor rectangular siempre estribos. |
| Pn,max | 0.80·P₀ estribos / 0.85·P₀ espiral (C.10.3.6) | meseta horizontal en 0.8·P₀ por bisección de c\* | ARCO `CLAUDE.md:176-192`. |
| Tracción axial | 0.90 | `PilaService.vb:102`, `Diagrama_Interaccion_Rectangular.vb:360` | |
| Cortante y torsión | 0.75 (C.9.3.2.3) | 0.75 en **todos** los módulos de concreto | — |
| Cortante sísmico | **0.60** si Vn < cortante asociado a Mn (C.9.3.4, muros/columnas/diafragmas; nudos 0.85) | **no se usa en ningún módulo** | Muros con 0.75 (`MuroService.vb:40-41`). Ver §8. |
| Aplastamiento | 0.65 (C.9.3.2.4) | no implementado | |
| Puntal-tensor | 0.75 | `STMService.vb:19` | |
| Mampostería, cortante | 0.60 (Título D) | `MNEService.vb:122` | Único 0.6 del programa. |

### 2.3 Cortante de concreto (resumen de fórmulas usadas)

- Vigas/losas/pantallas: `Vc = 0.17·√f'c·b·d` (C.11.2.1.1, λ = 1) (`MuroContencionService.vb:682`, `MuroCortinaService.vb:557`). Vs = Av·fy·d/s. Sin tope Vs ≤ 0.66·√f'c·bw·d (C.11.4.7.9) ni Av,min (C.11.4.6.3) en ningún módulo.
- Vc = 0 en DES solo en Vigas (`VigaService.vb:1529-1544`, |Ve| ≥ 0.5·Vu y Pu < Ag·f'c/20, C.21.5.4.2). Columnas, muros y nervios no lo aplican.
- Columnas: tope `Vc2 = 0.29·√f'c·Ae·√(1+0.29·Pu/Ae)` **sin φ** comparado con valores con φ (`ColumnaService.vb:20`); Pilas usa `0.29·Nu/(1000·Ag)` (`PilaService.vb:328`).
- Muros: αc fijo 0.17 (no 0.25 para hw/lw ≤ 1.5, C.21.9.4.1); el tope 0.83·Acv·√f'c solo aparece como línea de gráfica (`MurosFichaService.vb:48`).

---

## 3. Longitudes de desarrollo, ganchos y traslapos

### 3.1 Estado en ARCO

**No existe una implementación común.** Barrido completo (todos los módulos):

- `ld` solo en `Formularios/14_Pilotes/Services/DadoChequeosService.vb:165-176`:
  ```
  ld [m] = factor · fy · db / √f'c / 1000,   factor = 0.055 si db ≤ 19.1 mm, 0.075 si db > 19.1 mm
  ```
  **Probable bug**: NSR-10 C.12.2.2 da factores 1/2.1 = 0.476 (#6 y menores) y 1/1.7 = 0.588 (#7 y mayores). Ejemplo #8, fy 420, f'c 28: ARCO 0.151 m; norma ≈ 1.19 m (×7.9). Sin ψt, ψe, ψs, λ. La longitud disponible se toma como `bordeDado − ejePilote − Recub_Lat` (`:191-221`) y el factor 0.7 de gancho se aplica "a mano" (`:188-189`).
- `ldh`, ganchos estándar, diámetros de doblado, traslapos (clase A/B), empalmes a compresión: **no implementados en ningún módulo**. "empalme" solo aparece en comentarios de cotas (`RefuerzoImportService.vb:173,197`); `ReporteRevisionService.vb:605` pide verificar ganchos de EB a mano.

### 3.2 Ecuaciones normativas a implementar (NSR-10, SI: MPa, mm)

`√f'c ≤ 8.3 MPa` (C.12.1.2). λ = 1.0 normal, 0.75 liviano.

**Desarrollo a tracción, barras rectas** (C.12.2):

| Caso (C.12.2.2) | #6 y menores | #7 y mayores |
|---|---|---|
| Separación libre ≥ db, recubrimiento libre ≥ db, estribos ≥ mínimo (o sep. libre ≥ 2db y rec ≥ db) | `ld = fy·ψt·ψe / (2.1·λ·√f'c) · db` | `ld = fy·ψt·ψe / (1.7·λ·√f'c) · db` |
| Otros casos | `ld = fy·ψt·ψe / (1.4·λ·√f'c) · db` | `ld = fy·ψt·ψe / (1.1·λ·√f'c) · db` |

General (C.12.2.3): `ld = [fy / (1.1·λ·√f'c)] · [ψt·ψe·ψs / ((cb + Ktr)/db)] · db`, con `(cb+Ktr)/db ≤ 2.5`, `Ktr = 40·Atr/(s·n)`.
Factores (C.12.2.4): ψt = 1.3 barras superiores (> 300 mm de concreto fresco debajo), 1.0 otras; ψe = 1.5 epóxico con rec < 3db o sep < 6db, 1.2 otro epóxico, 1.0 sin recubrimiento; ψt·ψe ≤ 1.7; ψs = 0.8 #6 y menores, 1.0 #7+. **ld ≥ 300 mm**. Reducción por exceso de refuerzo (C.12.2.5) `As,req/As,prov` — **no** en zonas sísmicas DES (criterio a confirmar).

**Compresión** (C.12.3): `ldc = max(0.24·fy/(λ·√f'c), 0.043·fy) · db ≥ 200 mm`.

**Ganchos a tracción** (C.12.5): `ldh = 0.24·ψe·fy/(λ·√f'c) · db ≥ max(8·db, 150 mm)`; ×0.7 por recubrimiento (#11 y menores, rec lateral ≥ 65 mm y, en 90°, rec en la extensión ≥ 50 mm); ×0.8 por estribos que encierran el gancho (C.12.5.3).
**Ganchos en nudos DES** (C.21.7.5.1): `ldh = fy·db / (5.4·λ·√f'c) ≥ max(8·db, 150 mm)`; rectas: 2.5·ldh (≤ 300 mm de concreto debajo) o 3.25·ldh (C.21.7.5.2).

**Gancho estándar** (C.7.1) y doblado (C.7.2):

| Tipo | Extensión | Diámetro interior mínimo |
|---|---|---|
| 180° (longitudinal) | 4·db ≥ 65 mm | #3–#8: 6db; #9–#11: 8db |
| 90° (longitudinal) | 12·db | idem |
| Estribo 90° #5 y menores | 6·db | 4·db |
| Estribo 90° #6–#8 | 12·db | 6·db |
| Estribo 135° #8 y menores | 6·db | 4·db (#5-) |
| Gancho sísmico (C.21.1) | 135° (90° en ganchos suplementarios alternados), 6·db ≥ 75 mm | — |

**Traslapos a tracción** (C.12.15): clase A = 1.0·ld, clase B = 1.3·ld, ≥ 300 mm. Clase A solo si As,prov ≥ 2·As,req **y** ≤ 50 % empalmado en la longitud de traslapo; si no, B. (ld sin la reducción C.12.2.5.)
**Traslapos a compresión** (C.12.16): `0.071·fy·db` (fy ≤ 420) / `(0.13·fy − 24)·db` (fy > 420), ≥ 300 mm; ×1.33 si f'c < 21 MPa.
**Ubicación sísmica**: vigas DES fuera de nudos, de 2h desde la cara y de zonas de rótula, con estribos a ≤ min(d/4, 100 mm) (C.21.5.2.3); columnas DES en la mitad central, clase B (C.21.6.3.3); muros con EB, según C.21.9.6.4/C.21.9.2.3 (a confirmar con el ingeniero).

### 3.3 Tabla rápida (ld simplificado C.12.2.2, condición favorable, ψt = ψe = λ = 1, fy = 420)

| Barra | db (mm) | f'c 21 | f'c 28 | f'c 35 | ldh f'c 21 | ldh f'c 28 |
|---|---|---|---|---|---|---|
| #3 | 9.5 | 415 | 359 | 321 | 209 | 181 |
| #4 | 12.7 | 554 | 480 | 429 | 279 | 242 |
| #5 | 15.9 | 694 | 601 | 538 | 350 | 303 |
| #6 | 19.1 | 834 | 722 | 646 | 420 | 364 |
| #7 | 22.2 | 1 197 | 1 037 | 927 | 488 | 423 |
| #8 | 25.4 | 1 369 | 1 186 | 1 061 | 559 | 484 |
| #10 | 32.3 | 1 741 | 1 508 | 1 349 | 710 | 615 |

(mm, sin redondear; ld ≥ 300, ldh ≥ max(8db, 150). Valores para fixtures de `engine.design.common.development`.)

---

## 4. Recubrimientos y cuantías mínimas/máximas por elemento

### 4.1 Recubrimientos

Norma (C.7.7.1, concreto vaciado en sitio, recubrimiento libre): contra el suelo 75 mm; expuesto a suelo/intemperie 50 mm (#6–#18) / 40 mm (#5 y menores); no expuesto: losas, muros, viguetas 20 mm (#11-); vigas y columnas 40 mm (a estribo).

| Elemento | ARCO (valor y significado) | Dónde |
|---|---|---|
| Vigas (frames ETABS) | 0.05 m por defecto, override global en cm | `Funciones_DataTransformationETABS.vb:482`, `VigaService.vb:109-113` |
| Nervios | 0.04 m | `Clases/Nervios/cNervios.vb:233`, `NervioService.vb:139` |
| Losas | r = 20 mm en `DiseñoFlexion`; `−0.02` en ρ | `Form_03_Losas.vb:257-270` |
| Escaleras | 0.03 m (entrada) | `Form_04_Escaleras.Designer.vb:1070` |
| Columnas | cortante d = H − 0.04; confinamiento bc = B − 0.08; despiece 0.05; DI `REC = 0.05` | `ColumnaService.vb:16-17, 37-38, 437-438`; `Form_02_02_DiagramaColumna.vb:11` |
| Columnas circulares | confinamiento 0.04; DI 0.05 | `ColumnaService.vb:581, 634` |
| Muros | núcleo EB tw − 0.08; malla a 0.025 de la cara; `REC_MALLA` 0.05 en extremos; c/σ 0.04 | `MuroService.vb:150,183,259-267`; `MuroCService.vb:289,447` |
| Pilas, pilotes, dados, zapatas | 0.075 | `PilaService.vb:241`, `TipoPilote.vb:45`, `Form_07_Pag_Zapatas.vb:1083` |
| Zapatas (flexión) | `hd = h − 0.075` fijo, ignora `z.rec` (confirmado intencional, ARCO `CLAUDE.md:603`) | `Funciones_Zapatas.vb:414` |
| Vigas de fundación | 0.05 | `cVigasFundacion.vb:29,84` |
| Contención / pantalla | 0.05 (libre) / 0.075 (suelo) | `MuroCortina.vb:192-200` |

**Ojo**: en ARCO "recubrimiento" casi siempre es **distancia de la cara al centroide** del refuerzo (d = h − rec), no recubrimiento libre. CivilCode debe separar `clear_cover_mm` (norma) de `d` calculado (`h − cover − d_estribo − db/2`).

### 4.2 Cuantías

| Elemento | Mínimo ARCO | Máximo ARCO | Norma | Dónde |
|---|---|---|---|---|
| Vigas | `max(1.4/fy, 0.25√f'c/fy)`; si menor, `1.33ρ` con piso 0.0018 | ρ(εt = 0.005) = 0.85β1(f'c/fy)(0.003/0.008); alerta ρ > 0.025 (C.21.5.2.1) | C.10.5.1/3; C.10.3.5 | `VigaService.vb:79-95, 547-548, 594-611` |
| Nervios | `max(1.4/fy, 0.25√f'c/fy)` **sin** regla 1.33 ni 0.0018 | εt = **0.004**, β1 = 0.85 fijo | idem | `NervioService.vb:503-510` |
| `DiseñoFlexion` (Losas, Escaleras, MNE) | según argumentos; regla `min(ρmin, 1.33ρ)` | `0.75ρb` calculado **y no aplicado** | — | `Funciones_00_Varias.vb:68-109` |
| Losas | 0.002 / 0.002 | — | C.7.12.2.1 (0.0018 con fy 420) | `Form_03_Losas.vb` |
| Escaleras | `1.4/fy`, 0.0033; temperatura 0.0018 (fy ≥ 420) / 0.002 | ρb con β1 0.85 | C.7.12 | `EscaleraService.vb:55,128,134` |
| Muros | ρl = ρt = 0.0025; si `0.083·tw·Lw·√f'c ≥ Vu` → ρl 0.0012, ρt 0.0020 | — | C.21.9.2.1 / C.14.3 | `MuroService.vb:15-27` |
| Columnas | **no se verifica 0.01–0.04** | — | C.10.9.1 / C.21.6.3.1 | — |
| Vigas fundación | 0.0033 por cara sobre b·(H−rec) | — | — | `VigaFundacionService.vb:80` |
| Dados | 0.0018 por cara sobre b·h | — | — | `DadoChequeosService.vb:16` |
| Pilotes | 1 % – 8 % (solo aviso) | | | `PiloteService.vb:410-413` |
| Zapatas | sin ρmin; `0.9·ρreq ≤ ρprov` | | C.15.10.4 / C.7.12 | `Funciones_Zapatas.vb:486-487` |
| Contención / pantalla | ρmin de vigas + 1.33; temperatura 0.0018/0.0020·b·h | | | `MuroContencionService.vb:705-724` |

**Separaciones**: columnas So = min(8db, 16dbe, min(B,H)/3, 0.15) no-DES; DES min(min(B,H)/4, 6db, 0.15); Lo con altura libre **fija 2.3 m** y en DES pierde la dimensión de la sección (`ColumnaService.vb:52-60, 597-602`) — bug probable. Muros EB `s0 = min(8dbl, 16dbe, tw/2, 150)` en **mm** con respaldo en m (`MuroService.vb:257, 268`). Vigas: d/4 en 2h, d/2 al centro, sin 6db/24dbe/150 mm (`VigaService.vb:1694-1697`). Escaleras solo 0.45 m. Nadie verifica separación libre mínima (C.7.6.1: max(25 mm, db, 4/3·tamaño agregado)).

---

## 5. Combinaciones de carga y su selección

### 5.1 Lo que hace ARCO

- **No genera combinaciones**: usa las de ETABS por **nombre**. Cada módulo tiene sus propias listas, elegidas a mano en `Formularios/Complementos/Form_Opciones_Combinaciones.vb:102-148`:

| Módulo | Listas | Clase |
|---|---|---|
| Vigas | Design, Cortante, CortantePlastico | `cVigas.vb:73-76` |
| Columnas | ALR, Gráfico ALR, `ListA_Combinaciones_Design`, Cortante | `cColumnas.vb:24-29` |
| Muros | Muros, ALR, Design, **Sismo**, EB, ALR_G/ALR_D, **C_X/C_Y** | `cMuros.vb:30-52` |
| Nervios | Design | `cNervios.vb:13-14` |
| Pilas | Gravitacionales/Sísmicas × Servicio/Diseño + Tracción | `cPilas.vb:20-28` |
| Pilotes, Zapatas | Estáticas / Dinámicas (servicio vs último: `TipoCombinacion` ServicioEstatica/ServicioDinamica/UltimaEstatica/UltimaDinamica) | `cPilotes.vb:21-27`, `cZapatas.vb:17-20`, `eNum.vb:130-135` |

- **Regla**: las combinaciones solo existen tras abrir el diálogo; todo cálculo que dependa de ellas va en `Obtencion_Macroparametros()` o en "Guardar", nunca en el bucle de carga (ARCO `CLAUDE.md:66`).
- **Clasificación sísmica por nombre, solo en Muros** (`Formularios/06_Muros/MuroCombinacionesCService.vb:40-110`): quita prefijo de numeración `(27_d) `, sufijo `(Max)/(Min)`; parte términos `k·etiqueta`; etiqueta sísmica `^(ORT|SISMO|SIS|SPEC|SP|EQ|FHE|FH|S|E)[ _]?([XY])\d*$`; la dirección la decide el **mayor coeficiente**; excluye envolventes y viento. Convención de empresa: `OrtX = 1.0·SX + 0.3·SY` (100/30, A.3.6.3). El usuario valida en `Form_Muros_CombinacionesC`.
- Uso: EB por deformaciones (C.21.9.6.2) solo combos con sismo principal en la dirección del muro; EB por esfuerzos (C.21.9.6.3) todas las de diseño; `Vmax_S` con `ListA_Combinaciones_Sismo` en la dirección (ARCO `CLAUDE.md:220-247, 444-446`). Trampa: en `DetalleCombinaciones_UnLado` lista vacía = "todas".
- Vigas no clasifican por nombre: deciden "controlado por sismo" por la forma de la envolvente de momentos (`VigaService.vb:42-61`). Factor de sobrerresistencia del acero para Mpr: `fy_factor = 1.25` DES, 1.0 DMO, solo vigas (`Form_09_Vigas.vb` → `VigaService.vb:1386`).
- Gravitacional detectada por `Contains("CM") And Contains("CV")` (`Form_06_PagMuros.vb:1445`).
- Normalización de claves E17/E23: `"X Max"` → `"X (Max)"` (`Funciones_00_Varias.NormalizarClaveCombo`, `Funciones/Funciones_00_Varias.vb:31-40`); E23 arma `OutputCase & " (" & StepType & ")"` (`Funciones_DataTransformationETABS.vb:278-288`).
- Combinaciones propias (no ETABS) solo en contención/pantalla (tabla residencial/vial/sísmica, `MuroCortinaService.vb:482-492`) y MNE (Fp ya mayorado; antepecho 1.6).

### 5.2 Norma de referencia (NSR-10 B.2.4.2)

B.2.4-1 `1.4D` · B.2.4-2 `1.2D + 1.6L + 0.5(Lr ó G ó Le)` · B.2.4-3 `1.2D + 1.6(Lr ó G ó Le) + (L ó 0.5W)` · B.2.4-4 `1.2D + 1.0W + 1.0L + 0.5(Lr…)` · **B.2.4-5 `1.2D + 1.0E + 1.0L`** · B.2.4-6 `0.9D + 1.0W` · **B.2.4-7 `0.9D + 1.0E`**. E = Fs/R (espectral reducido); dirección ortogonal 100 % + 30 % (A.3.6.3). Ω₀ para elementos que lo exijan (A.3.3.9, columnas bajo discontinuidades, etc.).

### 5.3 Propuesta

`DemandSet` debe llevar por combinación: `name`, `is_seismic`, `principal_dir ∈ {X, Y, None}`, `factors` (si vienen de CivilCode), `is_envelope`, `step ∈ {Max, Min, None}`, `limit_state ∈ {ultimate, service}`, `omega0`. Un clasificador único `engine.design.common.combos.classify(name)` que porte la regex de Muros, usado por todos los módulos; las listas por módulo son **selecciones** sobre ese set, no listas sueltas.

---

## 6. Convenciones C/D, umbral, ALR

- **C/D = capacidad/demanda**, ≥ umbral cumple. Internamente columnas guardan D/C (`F_Interaccion`, Bresler lineal) y muestran `1/F` (ARCO `CLAUDE.md:55-58`); el 3D colorea con D/C elíptico `√((M3/φMn3)² + (M2/φMn2)²)`.
- **`UMBRAL_CD = 0.895`** (`Funciones/Funciones_00_Varias.vb:28`), no 0.90: equivale a redondear a 2 decimales y comparar con 0.90 (0.8984 se muestra "0.90" y cumple). El contrato de CivilCode dice 0.90 por defecto — **decidir**: o `umbral_cd = 0.895`, o redondear `cd` a 2 decimales antes de comparar (Pilas lo hace explícito: `MinChequeoEsfuerzos` redondea a 2, ARCO `CLAUDE.md:572-575`).
- Sentinelas (no mezclar): Pilas `C/D = 0` = "no aplica"; Nervios `NaN` = no aplica y `0` = demanda sin refuerzo → no cumple, `99` = Mu/Vu ≈ 0; Dashboards `Valor < 0` = sin cálculo. En CivilCode: `cd: float | None` con `None` = no aplica, y `status` explícito.
- **ALR no es C/D**: límites del proyecto 20 / 25 / 35 % en muros (`MurosFichaService.LimitesALR.De`), 0.30 columnas, 0.35 muros en el resumen (ARCO `CLAUDE.md:76-78, 424`). Se reportan como `ratio` con su límite.
- Flexo de muros: factor **definitivo** entre ρcol/ρreq y C/D del DI (menor si ambos cumplen, el que cumple si uno, mayor si ninguno; ARCO `CLAUDE.md:159-170`).
- Umbrales locales que **no** usan `UMBRAL_CD` (deuda de ARCO, ver §8): Pilas (0.9), Columnas resultados (`< 0.9`) y 3D (`≥ 1.0`), Nervios (bandas 1.0/0.9), Vigas de fundación, Zapatas (`0.9·qmax ≤ q_adm`, `0.9·Vu ≤ φVc`, `0.9·ρreq ≤ ρprov`), Losas, Escaleras, Pilotes UI, Muros `esf_max/0.9` (criterio de empresa explícito, `MuroService.vb:107`). MNE compara `Vu < φVn` estricto.

---

## 7. Convenciones de importación ETABS que afectan diseño

| Tema | Convención | Dónde |
|---|---|---|
| Versiones | E17 y E23 detectadas por nombre de hoja; `ResolverNombreHoja` prueba candidatos (E23 primero) y si no encuentra devuelve el primero | `Servicios/Funciones_ExcelETABSImport.vb:80-117` |
| Hojas | Joints: "Joint Coordinates" / "Objects and Elements - Joints"; Frames: "Connectivity - Frame" / "Objects and Elements - Frames"; Secciones: "Frame Assignments - Sections" / "Frame Assigns - Sect Prop"; Vigas: "Beam Forces" / "Element Forces - Beams"; Columnas: "Column Forces" / "Element Forces - Columns"; Muros: "Pier Forces" (columnas distintas), "Shear Wall Pier Summary" / "Pier Dgn Sum" | ARCO `CLAUDE.md:84-98` |
| Índices E23 columnas | Story 0, Column 1, UniqueName 2, OutputCase 3, CaseType 4, StepType 5, StepNum 6, Station 7, **P 8, V2 9, V3 10, T 11, M2 12, M3 13** (bug off-by-one corregido jul-2026) | ARCO `CLAUDE.md:100-129` |
| Índices Pier Forces | Story 0, Pier 1, OutputCase 2, CaseType 3, StepType 4, Location 5, **P 6 … M3 11** | idem |
| Búsqueda de columnas | Exacta sin espacios primero, luego subcadena (evita que "P" case con "Step Type") | `Funciones_DataTransformationETABS.vb:10-20` |
| Números | `TryParse` invariante y luego cultura local; vacío → 0 (silencioso) | `:28-38` |
| **Unidades** | Tablas ETABS **siempre en metros y kN** (confirmado 2026-11-27); f'c llega en kN/m² → /1000. No se lee la fila de unidades. | ARCO `CLAUDE.md:515-517`; `:449` |
| **Signo de P (muros)** | ETABS Pier Forces P < 0 = compresión; se invierte **una sola vez** con `MuroCService.PDesdeETABS`; luego compresión > 0 y tracción < 0 (`P_ConSigno`) | ARCO `CLAUDE.md:236-242` |
| **Signo en Pilas** | FZ > 0 = compresión; Pier Forces se invierte (`FZ = −P`) para coincidir con Joint Reactions | `Funciones_00_Varias.vb:578-582` |
| Ejes en Pilas desde Pier | FX = V2, FY = V3, MX = M3, MY = M2, MZ = T (ejes **locales** del pier mezclados con reacciones globales) | `Funciones_00_Varias.vb:579-583` — revisar |
| Joints | `Object Label` (lo referencia Joint Reactions) ≠ `Element Name` (lo referencian los frames); etiqueta repetida por piso → usar el nodo de **menor Z** | ARCO `CLAUDE.md:682-704` |
| Sección de frames | b = Width (t2), h = Depth (t3), rec 0.05, fy 420 fijo | `Funciones_DataTransformationETABS.vb:408-505` |
| Muros: geometría | `Hw` = máx Z sup − mín Z inf (no la cota); `Ar = Hw/Lw`; dirección por `AxisAngle` (|sen| vs |cos|); extremo I = negativo del eje local, **M3 > 0 comprime D** | ARCO `CLAUDE.md:244-246, 475-477, 510-514` |
| Vu muros | `max |V2|` sobre combinaciones de diseño | ARCO `CLAUDE.md:518-522` |
| Beam Forces grandes | lectura streaming; filtra casos modales; aviso si llega a 1 048 576 filas | `Funciones_ExcelETABSImport.vb:119-240` |
| Estaciones | mínimo 5 output stations por frame recomendado | `Documentacion/manual/02_importacion_etabs.html` |
| Parámetros sísmicos | JSON del plugin NSR-10 (`*.nsr10.arco.json`, schema 1.0/1.1, claves camelCase) → `cParametrosSismicos` (Aa, Av, Fa, Fv, I, R0, φa/φp/φr, H, Ct, α, Cu, T por dirección) | `Funciones/ParametrosSismicosImport.vb:21-160` |
| Derivas | valores ETABS **sin amplificar**; fisuradas ×0.7 (límite agrietado = elástico/0.7) | ARCO `CLAUDE.md:429-432, 499-501` |
| Pisos | `proyecto.Info.NPisos` no se asigna nunca: usar `MurosMacroService.NumeroPisos` | ARCO `CLAUDE.md:441-443` |

---

## 8. Inconsistencias entre módulos de ARCO (no corregidas; para decidir en el port)

1. **Áreas de barra**: código (enteros NSR) vs `CLAUDE.md` (π·db²/4); #10 db 31.75 vs 32.3; #9 = 0 en vigas → As perdido (§1.2).
2. **ld en dados ≈ 8× menor que C.12.2.2** (`DadoChequeosService.vb:171-176`). No hay ld/ldh/traslapos/ganchos en el resto.
3. **φ cortante sísmico 0.60 (C.9.3.4)** no aplicado en muros ni columnas DES.
4. **β1**: tres variantes (fórmula con piso; 0.85 fijo en Nervios/Escaleras; decremento 0.04 sin piso en `DiseñoFlexion`).
5. **ρmax**: Vigas εt = 0.005 con β1 variable; Nervios εt = 0.004 con β1 = 0.85; `DiseñoFlexion` calcula 0.75ρb y no lo usa.
6. **ρmin**: regla 1.33 + piso 0.0018 en Vigas; sin regla en Nervios; `min(ρmin, 1.33ρ)` sin piso en `DiseñoFlexion` y contención; ρmin de vigas aplicado a muros de contención, pantallas y mampostería.
7. **Recubrimiento**: Losas 0.02, Escaleras 0.03, Nervios 0.04, Vigas 0.05; Columnas 0.04 (cortante/confinamiento) vs 0.05 (DI y despiece); casi siempre al centroide, no libre.
8. **Cortante en columnas**: tope `Vc2` sin φ frente a valores con φ; fórmula distinta en Pilas.
9. **Muros**: αc fijo 0.17, sin tope 0.83·Acv·√f'c; `s0` mezcla mm y m.
10. **Columnas**: Lo con altura libre fija 2.3 m; en DES omite max(B,H); sin verificación 1 %–4 %.
11. **Pilotes**: φ flexo-compresión fijo 0.65.
12. **Umbrales**: `UMBRAL_CD = 0.895` vs 0.9/1.0 locales en ≥ 10 formularios (§6).
13. **Combinaciones**: clasificador sísmico por nombre solo en Muros; Vigas por forma de envolvente; resto manual.
14. **fy**: 420 fijo en import de frames, columnas y MNE; 490 en malla; ningún módulo lee fy del material ETABS.
15. **λ** inexistente en todo el programa.
16. **Zapatas**: db fijo 15.9 mm; `hd = h − 0.075` (intencional).
17. Bug aislado: área de pila hueca `Math.PI * (D ^ 2 ^ -D2 ^ 2) / 4` (exponenciación encadenada, no `D² − D2²`) (`PilaService.vb:311`).

---

## 9. Comparación con CivilCode y propuesta de `engine.design.common`

### 9.1 Estado actual de CivilCode

| Tema | CivilCode hoy | Problema |
|---|---|---|
| Catálogo de barras | **Cuatro** tablas distintas: `building/design/rebar_selector.py:25-35` (#4 = **127**, #5 = **200**); `sections/reinforcement.py:17-20` (129/199, NSR); `apps/worker/.../_rc_helpers.py:21-30` (área = π·db²/4 con db 9.52…32.26 → 817.4 para #10, sin #2); diámetros repetidos en `building/nonlinear/element_data.py:45`, `nl_spec_builder.py:33`, `reinforcement_validator.py:27`, `reinforcement_recommender.py:50`, `sections/compiler.py:49` (db exactos 9.525…), `apps/api/.../dxf_export.py:20` | El mismo diseño da As distinto según el camino. |
| Unidades | `_rc_helpers` en **cm/cm²** (`:1-14`); `rebar_selector` mm internos, cm² en interfaz | Contrato pide mm/mm². |
| φ | `PHI_FLEX 0.90`, `PHI_SHEAR 0.75`, `PHI_AXIAL 0.65/0.75` (`_rc_helpers.py:33-36`); `beam_check.py:169,198` hardcodea 0.90 | Sin 0.60 sísmico, sin transición εt fuera del DI. |
| β1, ρb, ρmax | `_rc_helpers.beta1/rho_balance/rho_max` (0.75ρb, criterio NSR-98/ACI-99) | NSR-10 limita por εt ≥ 0.004 (C.10.3.5). |
| ρmin | `as_min_flex_cm2` cita "C.9.6.1.2" (numeración ACI 318-14) | NSR-10: C.10.5.1. Falta regla 1.33 y mínimos de losa/muro/columna. |
| Vc | `vc_kN` cita "C.22.5.5" (concreto simple) | NSR-10: C.11.2.1.1; falta λ y Vc = 0 DES. |
| λ, Es, Ec | `materials/steel.py` Es = 200 000 (para OpenSees); `materials/concrete.py` modelos Mander | No hay `Materials` de diseño (λ, Ec 4700√f'c). |
| ld / ldh / traslapos / ganchos | **No existen** | — |
| Recubrimiento | `beam_designer.py:63` 0.040; `beam_check.py:135` **0.065**; `design_beams.py:369,390` `d = h − cover − 1 cm`; `design_columns.py:166` `−1.2 cm` | Tres convenciones de d. |
| C/D | `beam_check.py:207-273`, `beam_designer.py:150-158,313` usan **D/C ≤ 1.0** (`dcr`); `design_columns.py:187` `≤ 1.0` | Contrato: C/D ≥ umbral (0.90/0.895). |
| Combinaciones | `building/design/combinations.py` genera 10 combos (1.4D, 1.2D+1.6L, 1.2D+1.0L±E, 0.9D±E) y cita "B.3.4-5/7" | NSR-10: **B.2.4-5 / B.2.4-7**. Sin 100/30 (A.3.6.3), sin Ω₀, sin combos ETABS por nombre ni clasificación. |
| Import ETABS | `apps/worker/.../import_etabs.py:99-148, 426-589`: solo nombres E23 de "Element Forces - Beams/Columns", lee la fila de unidades | Sin E17, sin Pier Forces ni Joint Reactions, sin regla de signo de P, sin `(Max)/(Min)`. |
| Datos sísmicos | `seismic/nsr10_data.py` (Aa/Av/Fa/Fv, municipios, microzonificación) y `spectrum.py` | Buena base; falta modelo de proyecto equivalente a `cParametrosSismicos`. |

### 9.2 Propuesta `engine.design.common`

```
engine/design/common/
  units.py          # helpers de conversión en los bordes (kN, m, MPa, mm, mm²); prohibido cm dentro del motor
  rebar.py          # BARS (NSR C.3.5, #2–#11, mallas), bar(label)->Bar(db_mm, area_mm2), error si desconocida
  materials.py      # Materials(fc, fy, fyt, Es=200000, lambda_=1.0); Ec=4700√fc; beta1(fc) con piso 0.65; eps_y
  phi.py            # PHI_* constantes + phi_flexo_compression(eps_t, eps_y, spiral) + phi_shear(seismic_ctrl: bool)
  flexure.py        # as_req_rect(Mu, b, d, mat) -> (As, rho); rho_min_beam(), rho_min_slab(), rho_min_wall(), rule_133
  shear.py          # vc_beam(), vs(), vs_max(), av_min(), vc_zero_des()
  development.py    # ld_straight(…ψ…), ld_general(cb, Ktr), ldc(), ldh(), ldh_seismic(), splice_tension(class), splice_compression()
  hooks.py          # standard_hook(db, kind) -> extension, bend_diameter; seismic_hook()
  cover.py          # clear_cover(element, exposure, bar) (C.7.7.1) + effective_depth(h, cover, d_tie, db)
  spacing.py        # min_clear_spacing(db, agg), max_spacing_* por elemento
  combos.py         # Combo dataclass + classify(name) (regex ARCO) + NSR B.2.4 generator + orthogonal_100_30 + omega0
  checks.py         # make_check(id, clause, demand, capacity, kind="cd"|"ratio", limit, eq) ; passes(cd, umbral) con regla de redondeo
  company.py        # CompanyCriteria (umbral 0.895 vs 0.90, fy malla 490, esf_max/0.9 muros, %Vb t·Lw², …)
```

Reglas: (1) ningún módulo define su propia tabla de barras, φ ni umbral; (2) `Check.cd` siempre C/D, con `None` = no aplica; (3) cada función devuelve también la ecuación sustituida para la memoria; (4) fixtures: tabla §3.3, casos de `00_bases` y los de cada metodología, tolerancia 1 %; (5) **sin modo compatible con ARCO** (decisión 2026-12-14): ARCO es solo referencia.

Migración sugerida: reemplazar `_rc_helpers.py` y `rebar_selector.BARS` por `common.rebar`/`common.flexure`; convertir `dcr` → `cd`; corregir citas (C.11.2.1.1, C.10.5.1, B.2.4-5/7).

### 9.3 Dudas abiertas

- **Q-1** ¿Umbral 0.895 (ARCO) o 0.90 + redondeo a 2 decimales? El contrato dice 0.90.
- **Q-2** ¿Se aplica φ = 0.60 (C.9.3.4) en muros/columnas DES/DMO en CivilCode aunque ARCO no lo haga?
- **Q-3** ¿#9 y #11 permitidos por defecto? (ARCO los excluye en columnas y los pierde en vigas.)
- **Q-4** Recubrimiento: ¿se define libre (norma) y CivilCode calcula d, o se mantiene "rec al centroide" de ARCO?
- **Q-5** ¿Reducción C.12.2.5 (exceso de refuerzo) permitida en ld? ¿Traslapos siempre clase B (criterio común de despiece)?
- **Q-6** ρmax: ¿εt ≥ 0.004 (C.10.3.5) o 0.005 (vigas ARCO) como criterio de empresa? ¿Unificar nervios?
- **Q-7** Combinaciones: ¿CivilCode genera las NSR (con 100/30) o importa las de ETABS por nombre como ARCO? ¿Ambas?
- **Q-8** Ejes locales del pier mapeados a FX/FY/MX/MY en Pilas: ¿intencional?
- **Q-9** Unidades: ¿se exige export ETABS en kN-m (ARCO) o se lee la fila de unidades (CivilCode)?

---

## 10. Referencias `file:line` (ARCO)

| Tema | Archivo:línea |
|---|---|
| `UMBRAL_CD = 0.895` | `Funciones/Funciones_00_Varias.vb:11-28` |
| `NormalizarClaveCombo` | `Funciones/Funciones_00_Varias.vb:31-40` |
| `DiseñoFlexion` | `Funciones/Funciones_00_Varias.vb:68-109` |
| FZ por elemento / pilas | `Funciones/Funciones_00_Varias.vb:142-209, 519-590` |
| `AreaRefuerzo`, `DiametroRefuerzo` | `Servicios/Funciones_Refuerzo.vb:5-53` |
| `BarraAreas`, `BarraDb` | `eNum/eDiccionarios.vb:104-126` |
| Enums (disipación, combinaciones, mallas, barras) | `eNum/eNum.vb:27-31, 96-135, 185-188` |
| Lectura Excel, hojas | `Servicios/Funciones_ExcelETABSImport.vb:10-240` |
| DataTable → dominio, f'c, Ec, rec 0.05, fy 420 | `Servicios/Funciones_DataTransformationETABS.vb:10-38, 239-358, 408-505` |
| Pisos únicos | `Funciones/PisosUnicosService.vb:1-148` |
| Parámetros sísmicos JSON | `Funciones/ParametrosSismicosImport.vb:21-160, 356-366` |
| φ flexo-compresión única | `Funciones/Diagrama_Interaccion_Rectangular.vb:302-360` |
| β1 | `Funciones/Diagrama_Interaccion_Rectangular.vb:322`; `Formularios/09_Vigas/VigaService.vb:86-95` |
| ρmin/ρmax vigas | `Formularios/09_Vigas/VigaService.vb:79-95, 545-611` |
| Vc = 0 DES, cortante plástico | `Formularios/09_Vigas/VigaService.vb:1204, 1282, 1386, 1529-1544` |
| Nervios ρ, φ | `Formularios/11_Nervios/NervioService.vb:486, 503-510, 613` |
| Columnas cortante, confinamiento | `Formularios/02_Columnas/ColumnaService.vb:16-60, 557-602` |
| Muros cuantías, cortante, EB | `Formularios/06_Muros/MuroService.vb:15-41, 107, 150-268` |
| Clasificador de combinaciones | `Formularios/06_Muros/MuroCombinacionesCService.vb:40-110` |
| ld (dados) | `Formularios/14_Pilotes/Services/DadoChequeosService.vb:165-221` |
| Contención: φ, flexión, temperatura | `Formularios/12_MurosContencion/MuroContencionService.vb:25-26, 682-724` |
| Selección de combinaciones (UI) | `Formularios/Complementos/Form_Opciones_Combinaciones.vb:102-148` |
| Convenciones generales | ARCO `CLAUDE.md:53-104, 159-247, 441-522, 554-582, 724-739` |
