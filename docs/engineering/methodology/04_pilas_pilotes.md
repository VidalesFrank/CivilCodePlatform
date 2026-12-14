# 04 — Cimentaciones profundas: pilas preexcavadas, pilotes y cabezales (dados)

> Estado: **extracción de metodología v0.1** (2026-12-14), a partir de ARCO (VB.NET, solo lectura).
> Objetivo: re-implementar en `packages/engine` como `engine.design.pier` y
> `engine.design.pile_cap` según [`../design-module-contract.md`](../design-module-contract.md).
> Norma: NSR-10 Título C (C.9, C.10, C.11, C.12, C.15, C.21, Apéndice C-A) y Título H.
>
> Convenciones de este documento:
> - `ARCO:archivo:línea` → rutas relativas a `ARCO_Programa/DiagramaInteracción/` salvo que se indique `ARCO.Tests/`.
> - **[BUG?]** = código sospechoso o en desacuerdo con la norma. Se documenta, **no** se corrige en ARCO.
> - **[EMPRESA]** = criterio de empresa, no normativo.
> - **[NO EN ARCO]** = verificación que la norma exige o que es práctica estándar y ARCO no hace.
> - Artículos NSR-10 marcados *(verificar)* se citan de memoria y deben confirmarse con el texto oficial antes de congelarlos en el código.

---

## 1. Alcance

ARCO tiene **dos módulos independientes** que no comparten modelo de datos:

| Módulo ARCO | Carpeta | Elemento | Qué hace |
|---|---|---|---|
| **01 Pilas** | `Formularios/01_Pilas/`, `Clases/Pilas/` | Pila preexcavada circular individual (fuste Df, capitel/campana opcional Dc, maciza o hueca) bajo una columna o un muro (Pier) | **Solo verifica** (no diseña). 5 chequeos de esfuerzo axial en concreto/acero, capacidad geotécnica punta+fuste, diagrama P-M circular (2 métodos de C/D), cortante. |
| **14 Pilotes** | `Formularios/14_Pilotes/` (Services, ViewModels, Views), `Clases/Pilotes/` | Grupo de pilotes bajo un cabezal (dado) de planta poligonal arbitraria, con catálogo de `TipoPilote` y `TipoDado` | **Solo verifica**. Reparto de carga por cabezal rígido (tensor de inercia completo), C/D geotécnico por pilote (Qc/Qt admisibles), axial estructural del pilote, puntal-tensor del dado, punzonamiento por columna, longitud de desarrollo, cuantía mínima, rigidez del dado y flexo-compresión del pilote cuando el dado es flexible. |

Subtipos:
- **Pila** (`Elemento_Pila`): maciza o hueca (`Opcion_Hueca`, `Esp_Anillo`), con o sin capitel (`Dc`), transversal **espiral** o **estribos cerrados** (`cPilas.Transversal_Circular`, `ARCO:Clases/Pilas/cPilas.vb:45`). Origen de fuerzas: "Frame" (Joint Reactions / Element Forces), "Pier" (Pier Forces, Bottom) o "Punto".
- **Pilote** (`TipoPilote.Tipo`): `Perforado`, `Hincado`, `Micropilote` (`ARCO:Clases/Pilotes/TipoPilote.vb:62-66`). La diferencia práctica es solo `Qt_Admisible > 0` y que el micropilote no se verifica a flexión (sentinela roja).
- **Dado** (`TipoDado`): polígono CCW arbitrario (rectangular, regular de n lados, L…), pilotes en coordenadas locales, columna rectangular centrada (`LadoColumna_X/Y`).

**Lo que ARCO NO cubre** (huecos importantes para CivilCode):
- No **diseña** (no propone diámetro, número de barras, espiral ni acero del dado). Solo `check`.
- No calcula capacidad geotécnica a partir de perfil de suelo (en Pilas recibe σ_punta y τ_fuste uniformes; en Pilotes recibe Qc/Qt ya calculadas por el geotecnista). No hay eficiencia de grupo, asentamientos, fricción negativa ni factores de seguridad del Título H.
- No modela la pila/pilote a lo largo de su profundidad (solo fuerzas en la cabeza; sin interacción suelo-estructura, sin p-y, sin Mmax en profundidad, sin longitud de pandeo).
- No verifica **confinamiento**: ni cuantía volumétrica de espiral (C.10.9.3 / C.21.6.4.4), ni separaciones máximas/mínimas, ni requisitos sísmicos de pilotes (C.21.12.4), ni cuantía longitudinal mínima en pilas.
- No usa `VX`/`VY` del cabezal: **la carga lateral a los pilotes se ignora** (`Qlat_Admisible` "reservado v1.1", `ARCO:Clases/Pilotes/TipoPilote.vb:36`).
- Dado: no hay método seccional (flexión en cara de columna + cortante en una dirección C.15.5), no hay punzonamiento alrededor de pilotes individuales (esquina), no hay altura mínima C.15.7, ni chequeo de ángulo mínimo de puntal.
- No hay despiece (cartilla) de pilas ni de dados.

---

## 2. Entradas mapeadas a los tipos del contrato

### 2.1 Pila (`engine.design.pier`)

| Contrato | Campo propuesto | ARCO | Unidad SI interna | Notas |
|---|---|---|---|---|
| `Materials.fc_MPa` | `fc_MPa` | `Elemento_Pila.fc` (**Integer**, `Clases/Pilas/Elemento_Pila.vb:11`) | MPa | En ARCO f'c entero: 24.5 MPa se trunca. |
| `Materials.fy_MPa` | `fy_MPa` | `cPilas.Fy` (default 420 si ≤0, `PilaService.vb:238`) | MPa | Un solo fy para longitudinal y espiral. |
| `Materials.fyt_MPa` | `fyt_MPa` | — (usa `Fy`) | MPa | Separar en CivilCode. |
| `Materials.Es_MPa` | `Es_MPa` | `cPilas.ModuloE_Acero` (default 200 000) | MPa | |
| — | `eps_cu` | `cPilas.Def_Uni_ConcAs` | — | **[BUG?]** se lee pero `DI_Circular10` usa 0.003 fijo (`Funciones/Funciones_10_AnalisisSeccion.vb:524`). |
| `Geometry` | `PierGeometry.D_shaft_m` | `Df` | m (contrato: mm para recubrimientos/diámetros de barra; dimensiones de elemento en m) | |
| `Geometry` | `D_bell_m` (0 = sin campana) | `Dc` | m | Solo afecta área de punta. |
| `Geometry` | `length_m` | `L_Pila` | m | Solo afecta fricción. |
| `Geometry` | `hollow_wall_m` (None = maciza) | `Opcion_Hueca="Si"`, `Esp_Anillo` | m | DI ignora el hueco (ver §3.1.4). |
| `Geometry` | `cover_to_bar_center_mm` | **fijo 75 mm** (`PilaService.vb:241`, `Form_01_PagPilas.vb:122`) | mm | **[BUG?]** el usuario no puede cambiarlo; el contrato pide recubrimiento libre → convertir: r_c = rec_libre + d_t + d_b/2. |
| `Reinforcement` | `PierReinforcement(n_bars, bar, transverse_bar, pitch_mm, transverse_kind)` | `Cant_Barras_Long`, `N_Barra_Long`, `N_Barra_Trans`, `Separacion_Trans` (en **m** en la UI, `Form_01_PagPilas.Designer.vb:522,543`), `Transversal_Circular` | mm | El manual dice "[cm]" (`Documentacion/manual/06_pilas.html`) — **doc inconsistente**, el código usa m. |
| `DemandSet` | `Demand(combo, station="head", P, V2, V3, T, M2, M3)` + `category` | `cCombinacionPila(FZ, FX, FY, MX, MY, MZ)` | kN, kN·m | **P > 0 = compresión** en todo el módulo (ver 2.3). |
| `DemandSet` metadatos | `category ∈ {grav_service, seis_service, grav_ultimate, seis_ultimate, tension}` | 5 listas en `cPilas` (`Clases/Pilas/cPilas.vb:22-28`) | — | **El contrato solo tiene "sísmica sí/no"**; falta "servicio/último" y "tracción". Propuesta: `Demand.limit_state: "service" \| "ultimate"` + `seismic: bool`; la familia "tracción" se deriva (combos donde P < 0) o se mantiene como lista explícita como en ARCO. |
| `DesignOptions` | `transverse_kind: "spiral" \| "hoops"` | `cPilas.Transversal_Circular` (default estribos cerrados) | — | |
| `DesignOptions.company` | `allowable_axial_coefs=(0.25, 0.33, 0.35, 0.35)` | literales en `Form_01_00_PagInfoPilas.vb:121-124` | — | [EMPRESA] |
| (nuevo) `GeotechInput` | `q_tip_static_kPa`, `q_tip_dynamic_kPa`, `f_shaft_kPa` | `cPilas.Esf_Adm_Est`, `Esf_Adm_Din`, `Esf_Frccion` | kPa = kN/m² | **No existe en el contrato**: proponer `GeotechInput` opcional en `Geometry` o como argumento aparte. |
| `DesignOptions` | `manual_pm_override` | `Elemento_Pila.Factor_Manual_DI` (`Elemento_Pila.vb:41`; solo sube el C/D, `:73-83`) | — | [EMPRESA] "el manual rescata, no empeora". Recomendación: en CivilCode modelar como *override auditado* con justificación obligatoria, no como C/D. |

### 2.2 Grupo de pilotes + dado (`engine.design.pile_cap`)

| Contrato | Campo propuesto | ARCO | Unidad |
|---|---|---|---|
| `Materials` (dado) | `fc_MPa`, `fy_MPa` | `TipoDado.Fc` (21), `Fy` (420) | MPa |
| `Materials` (pilote) | por `PileType` | `TipoPilote.Fc` (21), `Fy` (420) | MPa |
| `Geometry` | `CapGeometry(polygon_m: list[(x,y)] CCW, thickness_m, cover_bottom_mm, cover_top_mm, cover_side_mm, column_bx_m, column_by_m, plan_angle_deg)` | `TipoDado.Poligono`, `Espesor` (0.8), `Recub_Inf/Sup/Lat` (75 mm), `LadoColumna_X/Y` (0.4), `Dado.AnguloPlanta` | m / mm |
| `Geometry` | `piles: list[PileSlot(x_m, y_m, pile_type)]` | `TipoDado.Pilotes: PilotePosicion(X_Local, Y_Local, NombreTipoPilote)` | m |
| `Geometry` | `PileType(name, kind, D_m, length_m, Qc_allow_kN, Qt_allow_kN, Qlat_allow_kN, n_bars, bar, cover_to_bar_center_mm)` | `TipoPilote` (`Clases/Pilotes/TipoPilote.vb`) | |
| `DesignOptions.company` | `min_spacing_factor=3.0`, `rigidity_lambda=0.5`, `beta_strut=0.75`, `use_stabilizing_weight`, `soil_unit_weight=18`, `embedment_depth=2.0` | `TipoDado.FactorSeparacionMinima`, `DadoChequeosService.UMBRAL_LAMBDA`, `TipoDado.Beta_Puntal`, `cPilotes.UsarPesoEstabilizante/DensidadSuelo/ProfundidadDesplante` | — |
| `Reinforcement` | `CapReinforcement(bottom_x, bottom_y, top_x, top_y: BarSet(n, bar); stirrups(bar, s, legs_v, legs_h); side_bars(n_x, n_y, bar))` | `TipoDado.NumBarras_Inf_X…`, `Diametro_Estribos`, `Separacion_Estribos`, `Ramas_*`, `NumBarras_Lat_*` (`Clases/Pilotes/TipoDado.vb:64-103`) | mm² / mm |
| `DemandSet` | `Demand(combo, station="joint", P=FZ, V2=VX, V3=VY, M2=MY, M3=MX)` (ejes **globales**) | `CombinacionDado(FZ, MX, MY, VX, VY)` (`Clases/Pilotes/Dado.vb:141-155`) | kN, kN·m |

### 2.3 Convención de signos (crítica)

- **P > 0 = compresión** en pilas y pilotes. Joint Reactions de ETABS ya da FZ > 0 cuando el apoyo empuja hacia arriba (compresión en la cimentación) → se usa directo (`Funciones/Funciones_00_Varias.vb:539`). Pier Forces y Element Forces dan P < 0 = compresión → **se invierte una sola vez** al importar (`Funciones_00_Varias.vb:576`, `:794`).
- **[BUG?] Ejes de momento inconsistentes entre fuentes**: Pier Forces → `MX = M3`, `MY = M2`, `FX = V2`, `FY = V3` (ejes **locales** del pier, `Funciones_00_Varias.vb:577-580`); Element Forces → `MX = M2`, `MY = M3` (`:797-798`); Joint Reactions → MX, MY globales. En Pilas no importa porque se toma `max(|MX|,|MY|)`, pero en Pilotes los momentos se rotan como si fueran globales (`PiloteService.vb:183`) → un dado bajo un muro Pier recibe momentos en ejes locales del muro tratados como globales.
- Reparto en el grupo (fijado por test `PiloteSTMTests.Modelo_PilotesEnTraccion_NoGeneranPuntales`): con `MX = +2000` se comprime la fila **+y**; con `MY > 0` se comprime el lado **+x** (`PiloteService.vb:105-112`). **[BUG?]** Con la regla de la mano derecha y el momento aplicado = −reacción, MX>0 comprime +y (coincide) pero MY>0 debería comprimir −x. Una de las dos direcciones tiene el signo opuesto a la física si MX, MY son reacciones de ETABS. En grupos doblemente simétricos con combinaciones ± sísmicas la envolvente no cambia, pero en grupos asimétricos (L, pentágono) y en la identificación de "qué pilote gobierna" sí. **Confirmar con un caso ETABS con momento conocido.**

---

## 3. Metodología paso a paso

### 3.1 Pila individual (módulo 01)

Flujo de `Form_01_00_PagInfoPilas.Button1_Click` (`Formularios/01_Pilas/Form_01_00_PagInfoPilas.vb:32-262`), por cada pila:

#### 3.1.1 Áreas

```
Ag_F = π·Df²/4                                  (maciza)
Ag_F = π·(Df² − (Df − 2·t)²)/4                  (hueca, t = Esp_Anillo)      [m²]   (:64-68)
Ag_C = π·Dc²/4                                                                [m²]   (:70)
ρ    = As_barra·N / (Ag_F·10⁶)                                                 (:71)  (solo se reporta)
```
- **[BUG?]** `Ag_C` usa siempre Dc. Si no hay campana (Dc = 0) → `Ag_C = 0` → Q_punta = 0 y `EsfE_Trans = Ps/0 = ∞` (`:133-134`). Los criterios dicen "Ag_C = π·Df²/4 si no hay capitel" (`Documentacion/criterios/04_pilas.html` §2); el código no lo hace.

#### 3.1.2 Demandas por familia de combinaciones

`ObtenerFZMaximoPorElemento(reacciones, lista, label, buscarMin)` (`Funciones_00_Varias.vb:142`) filtra por label y por combinación (normalizando "Envolvente Max/Min") y devuelve Max(FZ) o Min(FZ):

| Variable | Familia | Operación | Línea |
|---|---|---|---|
| `Ps_Estatica` | gravitacionales servicio | Max FZ | `:75-76` |
| `Ps_Dinamica` | sísmicas servicio | Max FZ | `:77-78` |
| `Pu_Estatica` | gravitacionales diseño | Max FZ | `:79-80` |
| `Pu_Dinamica` | sísmicas diseño | Max FZ | `:81-82` |
| `P_Traccion` | tracción | **Min** FZ (negativo = tracción) | `:83-84` |

Para P-M y cortante se arman listas con **todas** las combinaciones de diseño (grav. diseño ∪ sís. diseño) (`:92-114`):
```
Pu_i = FZ_i
Mu_i = max(|MX_i|, |MY_i|)          (:104)
V2_i = |FX_i| ,  V3_i = |FY_i|      (:108, :111)
```
- **[BUG?] (no conservador)** En sección circular la demanda es el **vector resultante**: Mu = √(MX² + MY²), Vu = √(FX² + FY²). Con MX = MY la demanda real es 41 % mayor que la que usa ARCO. Las mismas listas alimentan cortante (`Vuu = max(V2, V3)`, `PilaService.vb:336`).
- Solo se usan fuerzas en la **cabeza** (nodo base del modelo). Si la pila se modeló como frame con resortes, la importación por Element Forces toma, por combinación, la estación con mayor √(M2²+M3²) (`Funciones_00_Varias.vb:770-781`) — esa sí es la resultante, pero luego se descompone y se usa el máximo componente.

#### 3.1.3 Chequeos 1–5: esfuerzo axial [EMPRESA]

`PilaService.ChequeoCompresion` / `ChequeoTraccion` (`PilaService.vb:81-104`):

```
C/D_k = coef_k · f'c[MPa] · Ag_F[m²] · 1000 / P_k[kN]        k = 1..4
    coef = 0.25 (Ps estática) · 0.33 (Ps dinámica) · 0.35 (Pu estática) · 0.35 (Pu dinámica)
    si P_k ≤ 0 → C/D = 0 ("no aplica")

C/D_5 = 0.90 · fy · (N · Ab)[mm²] / (|P_Traccion|[kN] · 1000)
    si P_Traccion ≥ 0 → C/D = 0 ("no aplica")
```
- φ = 0.90 de tracción: NSR-10 **C.9.3.2.1** (secciones controladas por tracción). ARCO cita C.9.3.2.2 en el comentario (`PilaService.vb:91`) → cita errada.
- Los coeficientes 0.25/0.33/0.35·f'c **sí son de NSR-10**: C.15.11.3 (C.15-2 a C.15-5; contrastado con el texto oficial 2026-12-14). Nota original, superada: Su origen probable es el límite de esfuerzo en pilotes vaciados in situ de códigos de cimentaciones (p. ej. IBC 1810.3.2.6 / ACI 543R, ~0.33f'c en servicio) o NSR-10 Título H *(verificar)*. Tratar como **[EMPRESA]** configurable hasta que el ingeniero indique la fuente.
- `MinChequeoEsfuerzos` = mínimo de los que aplican (> 0, no ∞), **redondeado a 2 decimales** (`PilaService.vb:111-120`); `CumpleEsfuerzos` = mín > 0 y ≥ `UMBRAL_CD` (`:127-130`). Sin ningún chequeo → "Revisar".

#### 3.1.4 Capacidad geotécnica (punta + fuste)

`Form_01_00_PagInfoPilas.vb:129-143`:
```
Q_punta,E = σ_adm,est[kPa] · Ag_C[m²]          [kN]
Q_punta,D = σ_adm,din[kPa] · Ag_C
Q_fuste   = τ_fric[kPa] · π · Df · L_Pila       [kN]   (mismo para estático y dinámico)
C/D_suelo,E = (Q_punta,E + Q_fuste) / Ps_Estatica     (0 si Ps ≤ 0)
C/D_suelo,D = (Q_punta,D + Q_fuste) / Ps_Dinamica
EsfE_Trans = Ps_Estatica / Ag_C ;  EsfD_Trans = Ps_Dinamica / Ag_C     (solo reporte; ∞ si Dc = 0)
```
- Comparar contra cargas de **servicio** es coherente con esfuerzos admisibles del Título H (el FS ya está en σ_adm y τ). Aceptar C/D ≥ 0.90 en una verificación geotécnica admisible implica aceptar 11 % de sobre-esfuerzo → **[EMPRESA]**, confirmar.
- No descuenta peso propio de la pila ni suelo; no hay FS por tipo de combinación (NSR-10 H.4 / Tabla H.4.7-1 *(verificar)*).

#### 3.1.5 Diagrama de interacción circular (núcleo compartido con columnas)

Ruta única: `PilaService.CalcularDIyFlexo` (`PilaService.vb:237-283`) → `DiagramaInteraccionCircular` (`:196-211`) → `BarrasCirculares` (`:217-228`) → **`DI_Circular10`** (`Funciones/Funciones_10_AnalisisSeccion.vb:477-588`), el mismo motor del módulo 10 que usan columnas circulares.

Barras: N barras iguales en un círculo de radio `rb = D/2 − rc`, ángulo `2πi/N` (i = 0..N−1), `rc = 0.075 m` al centroide (fijo).

Constantes y tope (`Funciones_10_AnalisisSeccion.vb:489-503`):
```
β1   = clamp(0.85 − 0.05·(f'c − 28)/7, 0.65, 0.85)                         C.10.2.7.3
Ag   = π·R² ;  Ast = Σ Ab
P0   = 0.85·f'c·(Ag − Ast) + fy·Ast                              [kN]       C.10.3.6
Pn,max  = 0.85·P0 (espiral) | 0.80·P0 (estribos)                            C.10.3.6.1 / C.10.3.6.2
φPn,max = 0.75·Pn,max (espiral) | 0.65·Pn,max (estribos)                    C.9.3.2.2
Pmin = −fy·Ast ;  φPmin = 0.90·Pmin                                         C.9.3.2.1
```
Para cada profundidad de eje neutro c (medida desde la fibra extrema comprimida, flexión alrededor de un diámetro; por simetría θ = 0):
```
a = min(β1·c, D) ;  y0 = R − a
Segmento circular sobre y0 (SegCircular, :272-282):
    θs = acos(y0/R) ;  Ac = R²·(θs − sinθs·cosθs) ;  ȳc = 4R·sin³θs / (3·(2θs − sin2θs))
Cc = 0.85·f'c·Ac
Para cada barra (y_i desde el centro, d_i = R − y_i):
    ε_i = 0.003·(c − d_i)/c ;  f_i = clamp(Es·ε_i, −fy, fy)
    F_i = (f_i − 0.85·f'c)·Ab   si d_i < c   (descuenta concreto desplazado)
        =  f_i·Ab               si no
Pn = Cc + ΣF_i ;  Mn = |Cc·ȳc + ΣF_i·y_i|                                  [kN, kN·m]
εt = 0.003·(d_t − c)/c ,  d_t = R − min(y_i)  (barra más traccionada, con signo)
φ  = PhiFlexoCompresion(εt, εy, espiral)   (Diagrama_Interaccion_Rectangular.vb:302-308)
     = φc (0.75 esp | 0.65 est)            si εt ≤ εy
     = 0.90                                si εt ≥ 0.005
     = φc + (0.90 − φc)(εt − εy)/(0.005 − εy)   entre ambos                C.9.3.2.2
Pn* = min(Pn, Pn,max) ;  φPn = min(φ·Pn*, φPn,max) ;  φMn = φ·Mn
```
Barrido: punto (Pn,max, 0); si Pn(c = D) < Pn,max se busca por bisección c* tal que Pn(c*) = Pn,max y se agregan (Pn,max, Mn(c*)) + 9 puntos de transición (`AgregarTramoMeseta`, `:405-423`); luego 61 puntos con c de D a **0.02 m** (fijo, no relativo a D) (`:549-550`); cierre en (Pmin, 0). La meseta φPn queda **horizontal** (corregido 2026-11-27/28; antes diagonal desde P0 y φ = 0.65 fijo).

- **[BUG?] hueca**: el DI siempre es de sección **maciza** aunque `Opcion_Hueca = "Si"` (sobreestima P0 y Mn en pilas huecas).
- **[BUG?]** recubrimiento fijo 75 mm al centroide y εcu del proyecto ignorado (ver §2.1).

#### 3.1.6 C/D de flexo-compresión (dos métodos) [EMPRESA en la forma]

Para cada combinación de diseño i, con `Pu = FT·Pu_i` (FT = 1 siempre en el cálculo, `Form_01_00_PagInfoPilas.vb:38-43`), `Mu = Mu_i`:

1. **Diagonal / radial** `FDiagonal` (`PilaService.vb:373-426`): recta del origen al punto (Mu, Pu); se busca el tramo del φ-diagrama donde la pendiente P/M de la demanda queda entre P1/M1 y P2/M2 y se intersecta:
   ```
   m_sol = Pu/Mu ;  m = (P1−P2)/(M1−M2) ;  x = (P1 − m·M1)/(m_sol − m) ;  y = m_sol·x
   C/D_diag = √(x² + y²) / √(Pu² + Mu²)
   ```
   Si Mu = 0: m_sol = ±9999 y d_sol = Pu (con signo; luego `Abs`). Si no encuentra tramo: d_cap = |φPn(0)| (compresión) o |φPn(último)| (tracción).
2. **Corte horizontal** `FCorte` (`:429-463`): interpolación lineal de φMn al nivel Pu:
   ```
   C/D_corte = φMn(Pu) / Mu          (99 si Mu = 0;  0 si Pu fuera de [φPmin, φPn,max])
   ```
- Por pila se guarda el **mínimo** de cada método sobre todas las combinaciones y la combinación que lo gobierna (`:260-281`). `PeorCDFlexo` = mín de ambos (`:160-166`).
- **[BUG?]** Si **alguna** combinación tiene |Pu| > φPn,max, `F_Co` se pone en 0 y queda pegado en 0 (las comparaciones `|F_Co| > |RevCor|` nunca vuelven a ser verdaderas, `:270-278`). 0 es la sentinela "no aplica": la grilla de resumen lo pinta "Revisar" (`Form_01_00_PagInfoPilas.vb:236`) pero `PeorCDGlobal` lo descarta (`PilaService.vb:174-180`) y solo vota el diagonal. Además usa `Math.Abs(Pmax)`, de modo que una tracción grande también desactiva el corte. En CivilCode: Pu > φPn,max ⇒ C/D = φPn,max/Pu (falla explícita), nunca sentinela.
- **Recomendación normativa**: para sección circular el método de C/D del contrato debería ser **radial con Mu resultante** (o el corte horizontal, que es el más usado en la práctica colombiana); reportar ambos como hace ARCO pero declarar uno como gobernante.

#### 3.1.7 Cortante

`PilaService.ShearCheck` (`PilaService.vb:286-370`):
```
Ag = π·D²/4                       (hueca: fórmula con bug de precedencia, ver abajo)
Ae = 0.8·D·D                       [m²]   (bw·d con d = 0.8D)                C.11.2.3
Vc0 = 0.17·0.75·√f'c·Ag·1000       [kN]   ("C.11-3" con Ag ≠ bw·d)
Nu  = FT·Pu_i ,  FT = −1 salvo Opcion_Elemento = "Punto" (:299-303)
Vc1 = 0.17·0.75·(1 + Nu/(14000·Ag))·√f'c·Ae·1000   [kN]                      C.11-4 (C.11.2.1.2)
Vc  = min(Vc0, Vc1)
Vs  = 0.75·2·Ab_t·fy·(0.8·D)/(s·1000)   [kN]   (s en m; Av = 2·Ab)            C.11.4.7.2 + C.11.4.7.3
φVn = Vc + Vs     (φ = 0.75 ya incluido)                                       C.9.3.2.3
Vu_i = max(|V2_i|, |V3_i|) ;  C/D_V = min_i φVn/Vu_i  (combos con Vu = 0 se saltan)
```
Problemas:
- **[BUG?] signo de Nu**: FZ ya es positivo en compresión para Frame y Pier; `FT = −1` lo vuelve negativo → la compresión **reduce** Vc (C.11-4 se aplica al revés) y la tracción lo aumentaría (luego `min` lo limita a Vc0). Solo "Punto" usa FT = +1. Resultado: conservador en compresión (−18 % en el caso de referencia §7), no conservador en tracción (debería aplicarse C.11-8: Vc = 0.17(1 + 0.29·Nu/Ag)λ√f'c·bw·d, que puede llegar a 0).
- **[BUG?]** `min(Vc0, Vc1)` anula siempre el beneficio de la compresión; Vc0 usa Ag (0.785D²) en vez de bw·d = 0.8D² (diferencia −1.8 %).
- **[BUG?] hueca** (`:311`): `Math.PI * (D ^ 2 ^ -D2 ^ 2) / 4` → VB evalúa `((D²)^(−D2))²`; el Ag de pilas huecas en cortante es basura. Además `RelA_E` se calcula y la corrección de Vc está comentada (`:331-333`).
- `Vc2 = 0.29·√f'c·Ae·√(1 + 0.29Nu/Ag)` se calcula y no se usa (`:328`) — parece un intento de C.11-5.
- Vuu = máx componente en vez de resultante (ver §3.1.2).
- [NO EN ARCO] límite Vs ≤ 0.66√f'c·bw·d (C.11.4.7.9), Av,min (C.11.4.6.3), s_max (C.11.4.5), ni requisitos sísmicos de cortante por capacidad (C.21.12.4 / C.21.6.5).

#### 3.1.8 Veredicto global

`PeorCDGlobal = min(MinChequeoEsfuerzos, PeorCDSuelo, PeorCDCortante, PeorCDFlexo)` ignorando sentinelas 0 (`PilaService.vb:174-180`). Colores: ≥ 1.0 verde, 0.90–1.0 naranja ("cumple — adecuado"), < 0.90 rojo [EMPRESA].

### 3.2 Grupo de pilotes bajo dado (módulo 14)

Orden de evaluación (`ViewModels/PiloteOverviewVM.vb:183,513,610,785`):
`PiloteService.EvaluarTodos` → `STMService.EvaluarTodos` → `DadoChequeosService.EvaluarTodos`.

#### 3.2.1 Filtro de combinaciones y peso estabilizante

- Solo combinaciones en `ListA_Combinaciones_Design`; si la lista está vacía se usan **todas** (`PiloteService.vb:166-182`). No hay separación servicio/último: el mismo conjunto se compara contra Qc **admisible** (servicio) y contra φPn (último) — **[BUG?] mezcla de estados límite**, el código mismo lo advierte en el comentario.
- Peso opcional (`:150-158`), [EMPRESA]:
  ```
  W = A_dado·h·24 + A_dado·max(0, D_f − h)·γ_suelo        [kN]   (γc = 24 kN/m³, γs = 18, D_f = 2.0 m por defecto)
  P_combo = FZ + W
  ```
  Se suma **sin factor de carga** y también en combinaciones de levantamiento (reduce la tracción → no conservador; lo correcto sería 0.9·W en tracción y 1.2/1.4·W en compresión última, o W en servicio).

#### 3.2.2 Reparto por cabezal rígido (tensor de inercia completo)

`PiloteService.CalcularFuerzaPilotes` (`PiloteService.vb:88-116`) + `DadoGeometria.TensorInerciaGrupo` (`Services/DadoGeometria.vb:129-146`):
```
Momentos globales → locales del dado (AnguloPlanta α, antihorario):     (:124-131)
    Mx_L =  Mx·cosα + My·sinα
    My_L = −Mx·sinα + My·cosα
x̄ = mean(x_i), ȳ = mean(y_i) ;  u_i = x_i − x̄ ,  v_i = y_i − ȳ
Suu = Σu² , Svv = Σv² , Suv = Σuv ,  det = Suu·Svv − Suv²
a = (Svv·My_L − Suv·Mx_L)/det ;  b = (−Suv·My_L + Suu·Mx_L)/det
P_i = P/n + a·u_i + b·v_i            (P_i > 0 compresión)
Singular si Suu + Svv < 1e−12  o |det| < 1e−6·(Suu+Svv)²  → a = b = 0 (solo P/n)
```
- Supone que la columna (punto de aplicación) coincide con el **centroide del grupo** (no se traslada el momento si la columna está excéntrica respecto al grupo, ni si el centroide del polígono ≠ centroide de pilotes). [NO EN ARCO] P·e por excentricidad columna–grupo.
- Todos los pilotes con igual rigidez axial (no pondera por tipo/diámetro aunque se mezclen tipos).
- Ver §2.3 sobre el signo de My.

Por combinación: `Pu_Max = max_i P_i`, `Pu_Min = min_i P_i`; por dado: envolvente y combinación gobernante (`:179-210`); por pilote: máx/mín a lo largo de todas las combinaciones y su combinación (`:214-258`).

#### 3.2.3 C/D geotécnico por pilote

```
C/D_comp = Qc_adm / Pu_Max            (si Pu_Max > 0)                (:242-244, :261-263)
C/D_trac = Qt_adm / |Pu_Min|          (si Pu_Min < 0 y Qt > 0)
         = 0.01                       (si Pu_Min < 0 y Qt = 0)   ← sentinela "no cumple"   (:250, :274)
         = 0                          (si Pu_Min ≥ 0)            ← "no aplica"
```
- El agregado del dado usa el `TipoPilote` **del primer pilote** (`:305-308`) mientras el detalle por pilote usa el suyo: en dados con tipos mezclados el C/D del dado puede no ser el mínimo de los pilotes. **[BUG?]**
- Redondeo a 2 decimales antes de comparar con `PiloteService.UMBRAL_CD = 0.90` (`:11`) — umbral **local** que contradice la regla de umbral único (`Funciones_00_Varias.UMBRAL_CD = 0.895`, `Funciones/Funciones_00_Varias.vb:28`). Efecto práctico equivalente gracias al redondeo previo.
- [NO EN ARCO] eficiencia de grupo, Qlat vs VX/VY, fricción negativa, asentamiento.

#### 3.2.4 Chequeo estructural axial del pilote

`PiloteService.EvaluarEstructuralPilote` (`PiloteService.vb:376-438`):
```
Ag = π·D²/4 [mm²] ;  Ast = N·Ab ;  ρ = Ast/Ag
Advertencia si ρ < 1 % o ρ > 8 %   ("C.10.9.1")
φPn = 0.80 · 0.65 · (0.85·f'c·(Ag − Ast) + fy·Ast)/1000    [kN]    C.10.3.6.2 + C.9.3.2.2 (estribos, fijo)
φTn = 0.90 · fy · Ast/1000                                  [kN]    C.9.3.2.1
C/D_c = φPn/Pu_max  (si Pu_max > 0) ;  C/D_t = φTn/|Pu_min|  (si Pu_min < 0)
```
Agregado por dado: por cada `TipoPilote` presente, peor Pu_max y Pu_min del grupo de ese tipo; gobierna el mínimo entre tipos (`:446-485`).
- El 1 % de C.10.9.1 es para columnas; para pilotes y cajones vaciados en sitio la cuantía mínima es la de la Tabla C.15.11-1 (0.25 % DMI, 0.5 % DES/DMO) → la advertencia de ARCO es excesiva (el propio test de referencia tiene ρ = 0.42 %).
- No usa espiral aunque exista; no considera momento en la cabeza (solo en dado flexible, §3.2.8).

#### 3.2.5 Puntal-tensor del dado

`STMService` (`Services/STMService.vb`), modelo en `Services/STMModelo.vb`. ARCO cita "NSR-10 C.23"; **en NSR-10 el puntal-tensor es el Apéndice C-A** (C.23 es tanques/estructuras ambientales) *(verificar numeración)* — **[BUG?] cita errada**.

Geometría (`GenerarModelo`, `:48-128`):
```
d = max(0.01, h − r_inf)                                   (r_inf = Recub_Inf, 75 mm)
Nodo superior CCC en (0, 0, h), área = bx·by de la columna, βn = 1.0          (:62-68)
Nodo inferior CCT por pilote en (x_i, y_i, r_inf), área = π·D_p²/4, βn = 0.80   (:73-84)
Puntal i (solo si Pu_Max,i > 0):
    r_h = √(x_i² + y_i²) ;  L = √(r_h² + d²) ;  sinθ = d/L
    F_puntal = Pu_Max,i / sinθ                                              (:87-106)
Tensores: pilotes agrupados en filas (misma y ± tol) para tensores X y columnas (misma x ± tol) para Y,
    tol = max(0.05, 0.05·vano_max) ; un tensor entre pilotes consecutivos de la fila
    H_i = Pu_Max,i · |x_i| / d     (|y_i| para Y)
    F_tensor = max(H_A, H_B)                                               (:149-203)
L/h = vano_max / h ;  "esbelto" si L/h > 2  (solo advertencia)            (:117-125, :330-335) [EMPRESA]
```
Resistencias (`Evaluar`, `:210-338`), φ = 0.75 en todo (C.9.3.2.6):
```
Puntal:  fracX = |dx|/r_h ;  l_b = bx·fracX + by·(1 − fracX) ;  h_a = 2·r_inf
         w_s = l_b·sinθ + h_a·cosθ                     (geometría de nodo CCT, C-A fig. RA.1.6 aprox.)
         A_cs = w_s · h_dado          ← espesor del puntal = ESPESOR DEL DADO   [BUG?]
         f_cu = 0.85·βs·f'c  (βs = Beta_Puntal, 0.75 por defecto)             C-A.3.2
         φFns = 0.75·f_cu·A_cs·1000 ;  C/D = φFns/F_puntal
Tensor:  As_req [cm²] = F[kN]·10/(0.75·fy)   ;  As_req,X = máx sobre tensores X
         As_prov,X = N_inf,X · Ab (TODA la cara inferior)
         C/D_X = As_prov,X / As_req,X   (0.01 si hay demanda y As_prov = 0)
Nodos:   N_sup: F = Σ F_puntal·sinθ (= Σ Pu_Max,i) ; φFn = 0.75·0.85·1.0·f'c·bx·by·1000
         N_inf,i: F = Pu_Max,i ; φFn = 0.75·0.85·0.80·f'c·(π·D_p²/4)·1000            C-A.5.2
```
- **[BUG?] (no conservador, importante)** El tensor compara el acero **total** de la cara inferior contra el requerido por **un** tensor. Un dado 2×2 tiene 2 tensores X (uno por fila) y cada uno necesita As_req; además solo cuenta el acero dentro de la franja sobre los pilotes. En el caso de referencia (§7, S1) ARCO reporta C/D = 1.44 con 20#6 repartidas; el C/D real con barras uniformes es ≈ 0.72 o menos.
- **[BUG?]** El espesor del puntal fuera del plano se toma como el espesor del dado (h = 0.8 m), no como el ancho de la columna/pilote; el puntal real en 3D es aproximadamente prismático de ancho ≈ D_pilote o lado de columna. Sobreestima A_cs.
- Sumar Pu_Max de cada pilote (de combinaciones distintas) en el nodo superior es conservador pero no simultáneo.
- [NO EN ARCO] ángulo mínimo puntal–tensor 25° (C-A.2.5 *(verificar)*): el caso de referencia tiene θ = 29.7° (cerca del límite); refuerzo transversal mínimo para βs = 0.75 (C-A.3.3); anclaje de tensores más allá de la zona nodal extendida (C-A.4.3); verificación de caras nodales con la fuerza del puntal (no solo componente vertical); columna no centrada.

#### 3.2.6 Punzonamiento por columna

`DadoChequeosService.EvaluarPunzonamientoColumna` (`Services/DadoChequeosService.vb:117-160`):
```
d = max(0.01, h − r_inf) ;  b0 = 2(bx + d) + 2(by + d)          (columna interior, siempre)   (:90-93)
β = lado largo / lado corto de columna ;  αs = 40
Vc = min( 0.17(1 + 2/β)√f'c·b0·d ,  0.083(αs·d/b0 + 2)√f'c·b0·d ,  0.33√f'c·b0·d )·1000   [kN]   C.11.11.2.1
φVc = 0.75·Vc
Vu = Σ Pu_Max,i de los pilotes con |x_i| > (bx+d)/2  o  |y_i| > (by+d)/2      (centro del pilote)
C/D = φVc/Vu
```
- λ = 1 implícito (concreto normal).
- **[BUG?] / simplificación**: el criterio "dentro/fuera" usa el **centro** del pilote. NSR-10 **C.15.5.4** exige: pilote con centro a ≥ d_p/2 fuera de la sección → reacción completa; a ≥ d_p/2 dentro → cero; interpolación lineal entre ambos. Además Vu debería descontar el peso del dado/suelo dentro del perímetro y usar reacciones de una misma combinación (no la suma de envolventes).
- [NO EN ARCO] punzonamiento de pilote de esquina/borde (perímetro parcial alrededor del pilote), cortante en una dirección a d de la cara de la columna (C.15.5.2 / C.11.2) con la regla de C.15.5.4, cortante de elementos profundos (C.11.7) cuando el pilote está a menos de d de la cara, altura mínima sobre el refuerzo inferior **300 mm** para dados sobre pilotes (C.15.7), flexión en la cara de la columna (C.15.4).

#### 3.2.7 Longitud de desarrollo del tensor

`LdRequerida` (`DadoChequeosService.vb:171-176`) y `EvaluarLongitudDesarrollo` (`:191-221`):
```
ARCO: ld = k·fy·db/√f'c /1000 [m],  k = 0.055 (db ≤ 19.1 mm) | 0.075 (db > 19.1 mm)
ld_disp = max(0, x_borde_max − x_pilote_max − r_lat)    (bounding box del polígono, por dirección)
C/D = ld_disp / ld_req
```
- **[BUG?] GRAVE (no conservador ×8.7)**: NSR-10 **C.12.2.2** da `ld = fy·ψt·ψe/(2.1·λ·√f'c)·db` para #6 y menores (k = 0.476) y `/(1.7·λ·√f'c)` para #7 y mayores (k = 0.588), con ld ≥ 300 mm (C.12.2.1). ARCO usa 0.055/0.075. El test `ARCO.Tests/DadoChequeosTests.vb` (`LdRequerida_ParaBarraMedianaEnConcreto21`) **fija** el valor erróneo: #4, fy 420, f'c 21 → ARCO 0.064 m vs norma 0.554 m. No portar este test como fixture.
- En dados casi siempre se usa gancho estándar: `ldh = 0.24·ψe·fy·db/(λ√f'c)` ≥ 8db y ≥ 150 mm (C.12.5.2) — debería ser la verificación por defecto.
- ld_disp se mide desde el **eje** del pilote; C-A.4.3.2 mide desde el punto donde el centroide del tensor sale de la zona nodal extendida *(verificar)*.

#### 3.2.8 Cuantía mínima del dado

`EvaluarCuantiaMinima` (`DadoChequeosService.vb:256-290`):
```
As,min,X = 0.0018 · B_Y · h     (barras en X, B_Y = ancho total en Y del bounding box)      C.7.12.2.1 / C.10.5.4
C/D por cara = As_prov,cara / As,min ;  0 si la cara no tiene barras ;  C/D_dado = mín de las caras con barras
```
- Exige 0.0018·b·h **por cara** (inferior y superior); C.10.5.4 lo pide para el refuerzo en la dirección de la luz (tracción) — aplicar a la cara superior es [EMPRESA]/conservador.
- Cara sin barras = "no aplica" (no "no cumple"): un dado sin acero superior pasa.

#### 3.2.9 Rigidez del dado y flexo-compresión del pilote [EMPRESA]

`DadoChequeosService.vb:32-79, 316-372`:
```
λ = h / L_max   (L_max = máxima distancia centro a centro entre pilotes)
Rígido si λ ≥ 0.5  → βM = 0
βM = (0.5 − λ)/0.5  (λ < 0.5) ;  1 si λ ≤ 0
Momento residual por pilote (reparto uniforme, combinación gobernante a compresión):
    Mx_p = βM·Mx_L/n ;  My_p = βM·My_L/n
Si βM > 0:  micropilote → C/D = 0.01 (sentinela roja)
            otro → EvaluarFlexoCompresionBiaxial(tp, Pu_Max,i, Mx_p, My_p)
```
`EvaluarFlexoCompresionBiaxial` (`PiloteService.vb:649-687`): barras en círculo `D/2 − rec`, `CalcularEjeNeutroDadoP(P_nominal = Pu)` (`Formularios/10_AnalisisSeccion/AnalisisSeccionV2Service.vb:42`) → Mn, luego:
```
φMn = 0.65·Mn(Pn = Pu) ;  "Bresler" = √((Mx/φMn)² + (My/φMn)²) = M_res/φMn ;  C/D = 1/Bresler
```
- **[BUG?]** Busca el eje neutro con **Pn = Pu** (nominal) en lugar de φPn = Pu, y aplica φ = 0.65 fijo: no es el punto del diagrama de diseño. Por encima del balance sobreestima Mn (no conservador); por debajo φ = 0.65 es conservador. Debe usarse el mismo núcleo P-M de §3.1.5 con corte horizontal en φPn = Pu.
- El criterio λ = h/L ≥ 0.5 y el reparto βM lineal no son normativos. Lo "Bresler" aquí es en realidad la resultante (correcto para sección circular).
- No combina esta flexión con la carga lateral VX/VY (ignorada).

#### 3.2.10 Validación geométrica

`PiloteService.ValidarGeometria` (`PiloteService.vb:491-536`):
- Pilote dentro del polígono (ray casting) y distancia del **eje** del pilote al borde ≥ `D_p/2 + Recub_Lat` [EMPRESA: la práctica usual es borde libre ≥ 150 mm o ≥ D_p/2 desde la cara del pilote].
- Separación entre ejes ≥ `FactorSeparacionMinima · D_max` (3.0 por defecto; D_max ≥ 0.3 m) [EMPRESA; Título H suele pedir ≥ 2.5–3 D *(verificar)*].

---

## 4. Tabla de verificaciones

Convención: `cd = capacidad/demanda`, cumple si `cd ≥ umbral_cd` (0.90 [EMPRESA], contrato). "Sentinela" = valor que ARCO usa para "no aplica"; en CivilCode reemplazar por `Check.passes=None` / estado `"n/a"`.

### 4.1 Pila

| id | Artículo | Demanda | Capacidad | Tipo | Límite | Origen ARCO |
|---|---|---|---|---|---|---|
| `pier.axial.service_gravity` | [EMPRESA] (¿Título H?) | Ps_est = máx P (grav. servicio) | 0.25·f'c·Ag | cd | ≥ 0.90 | `Form_01_00_PagInfoPilas.vb:121` |
| `pier.axial.service_seismic` | [EMPRESA] | Ps_din = máx P (sís. servicio) | 0.33·f'c·Ag | cd | ≥ 0.90 | `:122` |
| `pier.axial.ultimate_gravity` | [EMPRESA] | Pu_est | 0.35·f'c·Ag | cd | ≥ 0.90 | `:123` |
| `pier.axial.ultimate_seismic` | [EMPRESA] | Pu_din | 0.35·f'c·Ag | cd | ≥ 0.90 | `:124` |
| `pier.axial.tension` | C.9.3.2.1 | \|mín P\| (familia tracción) si < 0 | 0.90·fy·Ast | cd | ≥ 0.90 | `PilaService.vb:98-104` |
| `pier.geotech.static` | Título H (admisibles) | Ps_est | σ_est·A_punta + τ·π·Df·L | cd | ≥ 0.90 [EMPRESA] | `Form_01_00_PagInfoPilas.vb:142` |
| `pier.geotech.dynamic` | Título H | Ps_din | σ_din·A_punta + τ·π·Df·L | cd | ≥ 0.90 [EMPRESA] | `:143` |
| `pier.pm.radial` | C.10.2, C.10.3, C.9.3.2 | (Pu, Mu) por combo de diseño | intersección radial con φ-diagrama | cd | ≥ 0.90 | `PilaService.vb:373-426` |
| `pier.pm.horizontal` | idem | Mu al nivel Pu | φMn(Pu) | cd | ≥ 0.90 | `PilaService.vb:429-463` |
| `pier.shear` | C.11.2.3, C.11.2.1.2, C.11.4.7.3 | Vu = máx(\|V2\|,\|V3\|) [BUG?] | Vc + Vs (φ incluido) | cd | ≥ 0.90 | `PilaService.vb:286-370` |
| `pier.rho_long` | C.10.9.1 / C.21.12.4 *(verificar)* | — | ρ | ratio | **[NO EN ARCO]** (solo reporta ρ) | `Form_01_00_PagInfoPilas.vb:71` |
| `pier.min_bars` | C.10.9.2 (6 barras con espiral/círculo) | — | N | ratio | **[NO EN ARCO]** | — |
| `pier.spiral_ratio` | C.10.9.3: ρs ≥ 0.45(Ag/Ach − 1)f'c/fyt; DES C.21.6.4.4: ρs ≥ 0.12 f'c/fyt | — | ρs | ratio | **[NO EN ARCO]** | — |
| `pier.spiral_spacing` | C.7.10.4.3 (25–75 mm libre) / C.21.12.4 zona superior *(verificar)* | — | s | ratio | **[NO EN ARCO]** | — |

### 4.2 Pilotes y dado

| id | Artículo | Demanda | Capacidad | Tipo | Límite | Origen ARCO |
|---|---|---|---|---|---|---|
| `pile.geotech.compression` | Título H (admisible) | Pu_Max del pilote (combos seleccionados) | Qc_adm | cd | ≥ 0.90 [EMPRESA] | `PiloteService.vb:242-244` |
| `pile.geotech.tension` | Título H | \|Pu_Min\| si < 0 | Qt_adm (0 ⇒ falla, 0.01) | cd | ≥ 0.90 | `:245-254` |
| `pile.struct.compression` | C.10.3.6.2, C.9.3.2.2 | Pu_Max (peor del tipo) | 0.80·0.65·P0 | cd | ≥ 0.90 | `:418-430` |
| `pile.struct.tension` | C.9.3.2.1 | \|Pu_Min\| | 0.90·fy·Ast | cd | ≥ 0.90 | `:425-435` |
| `pile.rho_long` | C.10.9.1 (ARCO) | — | 1 % ≤ ρ ≤ 8 % | advertencia | — | `:410-415` |
| `pile.pm.flexible_cap` | [EMPRESA] + C.10 | (Pu_Max, βM·M/n) | φMn (ver BUG) | cd | ≥ 0.90 | `PiloteService.vb:649-687` |
| `cap.geometry.inside` | [EMPRESA] | dist. eje-borde | D/2 + r_lat | bool | — | `PiloteService.vb:506-522` |
| `cap.geometry.spacing` | [EMPRESA] / Título H | dist. entre ejes | 3·D_max | bool | — | `:525-533` |
| `cap.stm.strut` | C-A.3.2, C.9.3.2.6 | F_puntal = Pu/sinθ | 0.75·0.85·βs·f'c·w_s·h | cd | ≥ 0.90 | `STMService.vb:226-252` |
| `cap.stm.tie_x` / `_y` | C-A.4.1 | As_req = F/(0.75 fy) (un tensor) | As inferior total [BUG?] | cd | ≥ 0.90 | `:257-292` |
| `cap.stm.node_top` | C-A.5.2 (CCC βn = 1.0) | Σ Pu_Max | 0.75·0.85·f'c·bx·by | cd | ≥ 0.90 | `:298-305` |
| `cap.stm.node_pile` | C-A.5.2 (CCT βn = 0.80) | Pu_Max,i | 0.75·0.85·0.8·f'c·π·Dp²/4 | cd | ≥ 0.90 | `:308-324` |
| `cap.stm.slender` | [EMPRESA] | L_max/h | 2.0 | advertencia | — | `:330-335` |
| `cap.punching.column` | C.11.11.2.1, C.15.5.4 (parcial) | Σ Pu_Max pilotes fuera de b0 | φVc | cd | ≥ 0.90 | `DadoChequeosService.vb:117-160` |
| `cap.anchorage_x` / `_y` | C.12.2.2 [BUG? coeficientes] | ld_req | ld_disp | cd | ≥ 0.90 | `:171-221` |
| `cap.rho_min` | C.7.12.2.1 / C.10.5.4 | 0.0018·b·h por cara | As cara | cd | ≥ 0.90 | `:256-290` |
| `cap.rigidity` | [EMPRESA] | — | λ = h/L_max | ratio | ≥ 0.5 rígido | `:32-58` |
| `cap.one_way_shear` | C.15.5.2, C.15.5.4, C.11.2 / C.11.7 | — | — | cd | **[NO EN ARCO]** | — |
| `cap.punching.pile` | C.11.11 (pilote de esquina/borde) | — | — | cd | **[NO EN ARCO]** | — |
| `cap.flexure` | C.15.4 | M en cara de columna | φMn | cd | **[NO EN ARCO]** (alternativa a STM) | — |
| `cap.min_depth` | C.15.7 (≥ 300 mm sobre refuerzo inf.) | — | — | ratio | **[NO EN ARCO]** | — |
| `cap.strut_angle` | C-A.2.5 (≥ 25°) *(verificar)* | θ | 25° | ratio | **[NO EN ARCO]** | — |
| `pile.lateral` | Título H / C.21.12.4 | VX, VY por pilote | Qlat_adm / φVn | cd | **[NO EN ARCO]** (VX/VY importados y no usados) | `Clases/Pilotes/Dado.vb:147-148` |

---

## 5. Selección de refuerzo, detallado y despiece

**ARCO no selecciona refuerzo** en ninguno de los dos módulos: el usuario fija barras, cantidad, espiral y acero del dado, y ARCO verifica. Lo único "generativo":
- `BarrasCirculares` / `GenerarBarrasCirculares`: N barras equiespaciadas a radio `D/2 − rc`, primera barra en θ = 0 (`PilaService.vb:217-228`, `PiloteService.vb:611-627`). (Para N pequeño la orientación importa: con N = 6 y flexión en y, ARCO no gira la sección a la orientación más desfavorable.)
- `GenerarLayoutRectangular(filas, columnas, s)`, `GenerarLayoutCircular(n, r)` (primer pilote en −90°), `GenerarPoligonoRegular(n, r)`, `GenerarPoligonoRectangular(a, b)` (`PiloteService.vb:543-598`).
- Catálogo de barras ARCO (`Servicios/Funciones_Refuerzo.vb:5-53`): Ab = #2 32, #3 71, #4 129, #5 199, #6 284, #7 387, #8 510, #10 819 mm²; db = N/8 pulgada (#10 = 31.75 mm). **Inconsistencias**: `CLAUDE.md` de ARCO lista 129.4/199.7/509.7/817.4; `DadoChequeosService.DiametroBarraEnMm` usa #10 = 32.3 mm; CivilCode `building/design/rebar_selector.py:23-34` usa #4 = 127, #5 = 200. **Definir un único catálogo NSR-10 (C.3.5 / Tabla C.3.5.3-2 *(verificar)*) en `engine.design.types`** y documentar que los fixtures de ARCO usan 510 mm² para #8.

Propuesta de diseño (`design()`) para CivilCode — **no existe en ARCO, a validar con el ingeniero**:

*Pila*
1. Diámetro dado (geotecnia/arquitectura); opcional: menor Df del catálogo que cumpla `pier.axial.*` y `pier.geotech.*`.
2. Longitudinal: recorrer N ∈ {6, 8, 10, 12, 14, 16, 20, 24…} × barra ∈ catálogo permitido; primer candidato (menor Ast) con `pm` ≥ umbral, ρ ≥ ρ_min, separación libre ≥ max(1.5 db, 40 mm, 4/3 tamaño agregado) (C.7.6.3) y ≤ s_max [EMPRESA].
3. Transversal: espiral si `transverse_kind = spiral`; paso s = mín(requerido por cortante, ρs de C.10.9.3 / C.21.6.4.4 en zona de confinamiento, 75 mm libre máx, 25 mm libre mín); fuera de la zona superior, separación de la norma para pilotes en DES/DMO *(verificar C.21.12.4)*.
4. Despiece: barras longitudinales con longitud = L + anclaje en dado (ldh con gancho o ld recto) + traslapos (C.12.15, clase B) cada 12 m [EMPRESA, longitud comercial]; espiral con 1.5 vueltas extra de anclaje en extremos (C.7.10.4.4); empalmes de espiral 48 db (C.7.10.4.5) *(verificar)*.

*Dado*
1. As por tensor = F/(φ·fy) concentrado en la franja sobre la línea de pilotes (ancho ≈ D_p + 2·rec o w_t de C-A); acero distribuido entre franjas ≥ 0.0018·b·h.
2. Anclaje con gancho estándar más allá del eje del pilote; verificar ldh.
3. Acero superior y lateral (C.10.6.7 piel si h > 900 mm *(verificar)*), estribos para βs = 0.75 (C-A.3.3).

---

## 6. Criterios de empresa (no normativos)

| # | Criterio | Valor | Dónde |
|---|---|---|---|
| E1 | Umbral de cumplimiento C/D | 0.90 (efectivo 0.895 = redondear a 2 decimales y comparar con 0.90) | `Funciones_00_Varias.vb:28`; `PiloteService.vb:11` (0.90 local); `Complementos/DashboardTheme.vb:85` |
| E2 | Semáforo: verde ≥ 1.0, naranja 0.90–1.0 "cumple — adecuado", rojo < 0.90 | — | `criterios/04_pilas.html` §5 |
| E3 | Límites de esfuerzo axial en pila: 0.25 f'c (serv. grav.), 0.33 f'c (serv. sísm.), 0.35 f'c (último) sobre Ag | — | `Form_01_00_PagInfoPilas.vb:121-124` |
| E4 | Geotecnia admisible aceptada con C/D ≥ 0.90 | — | `:218`, `PiloteService.vb` |
| E5 | Dos métodos de C/D P-M (radial y corte horizontal) y gobierna el menor; override manual que solo sube el C/D | — | `PilaService.vb:160-166`; `Elemento_Pila.vb:73-83` |
| E6 | Sentinelas: 0 = no aplica; 0.01 = "no cumple por ausencia" (Qt = 0 con tracción, tensor sin acero, micropilote con momento) | — | varios |
| E7 | Recubrimiento al centroide de barras de pila 75 mm fijo | 0.075 m | `PilaService.vb:241` |
| E8 | Rigidez del dado λ = h/L_max ≥ 0.5 ⇒ rígido; βM = (0.5 − λ)/0.5; reparto uniforme del momento residual | — | `DadoChequeosService.vb:15, 54-79` |
| E9 | Dado "esbelto" si L_max/h > 2 (advertencia, sigue usando STM) | 2.0 | `STMService.vb:330` |
| E10 | Separación mínima entre pilotes 3·D_max (D_max ≥ 0.30 m); borde ≥ D/2 + r_lat | 3.0 | `TipoDado.vb:38`; `PiloteService.vb:511, 525-530` |
| E11 | βs por defecto 0.75 (botella con refuerzo); βn: CCC 1.0, CCT 0.80 | — | `TipoDado.vb:61`; `STMService.vb:67,78` |
| E12 | Altura del nodo CCT h_a = 2·r_inf | — | `STMService.vb:240` |
| E13 | Peso estabilizante sin factor: γc = 24 kN/m³, γs = 18 kN/m³, D_f = 2.0 m | — | `PiloteService.vb:154`; `cPilotes.vb:33-39` |
| E14 | Cuantía mínima 0.0018·b·h en **cada** cara del dado | — | `DadoChequeosService.vb:16, 269-270` |
| E15 | Micropilotes no se verifican a flexión (C/D = 0.01 si hay momento residual) | — | `DadoChequeosService.vb:360-362` |
| E16 | Combinación "OrtX = 1.0 SismoX + 0.3 SismoY" (naming de combos) | — | ARCO `CLAUDE.md` |
| E17 | φPn del pilote siempre con estribos (0.65, 0.80) aunque tenga espiral | — | `PiloteService.vb:418-419` |

---

## 7. Casos de referencia para tests

Unidades: kN, m, MPa, mm². "ARCO" = valor que produce ARCO (fixture de validación cruzada); "NSR-10" = valor normativo cuando difiere. Los marcados **(réplica)** se calcularon con una réplica Python del algoritmo `DI_Circular10` (no ejecutando ARCO) — confirmar contra ARCO con tolerancia 1 % antes de congelarlos.

### P1 — Esfuerzos axiales de pila (de `ARCO.Tests/PilaServiceTests.vb`)
Df = 1.00 m (Ag = 0.7853982 m²), f'c = 21, fy = 420, 8 #8 con Ab = 509.7 (el test pasa el área explícita).
| Caso | Entrada | Esperado |
|---|---|---|
| C1 | coef 0.25, P = 2000 | **2.0617** |
| C2 | coef 0.33, P = 2000 | **2.7215** |
| C3/C4 | coef 0.35, P = 2000 | **2.8864** |
| T1 | P_trac = −800 | φTn = 1541.33 kN → **1.9267** |
| T2 | P_trac = −2000 | **0.7707** (no cumple) |
| T3 | P_trac = +500 o 0 | 0 / n.a. (nunca ∞ ni negativo) |
| U1 | C/D = 0.90 vs 0.89 | cumple / no cumple |

### P2 — Diagrama circular (de `ARCO.Tests/PilaDiagramaCircularTests.vb`)
D = 1.0 m, 16 #8 (Ab = 510), f'c = 28, fy = 420, Es = 200 000, rc = 0.075 m.
| Magnitud | Estribos | Espiral |
|---|---|---|
| P0 | **21 925.5** | 21 925.5 |
| Pn,max | 17 540.4 (0.80 P0) | 18 636.7 (0.85 P0) |
| φPn,max | **11 401.3** | **13 977.5** |
| Pmin / φPmin | −3 427.2 / −3 084.5 | idem |
| N.º de puntos | ≥ 40 (réplica: 63) | |
| φMn(Pu = 0) (réplica) | ≈ 1 208 kN·m | ≈ 1 208 |
| φMn(Pu = 3000) (réplica) | ≈ 1 988 kN·m | ≈ 1 988 (φ = 0.90 en ambos) |
| Pu = 3000, Mu = 800: C/D corte (réplica) | ≈ 2.49 | ≈ 2.49 |
| Pu = 3000, Mu = 800: C/D radial (réplica) | ≈ 2.16 | ≈ 2.49 (test: espiral > estribos) |

Propiedades a fijar: meseta φPn horizontal (puntos 1 y 2 iguales), φPn monótono decreciente, φMn con espiral > estribos en Pu = 0.3·P0, iguales (±6 %) en Pu = 0.

### P3 — DI pila D = 1.0, 8 #8, f'c = 21, estribos (réplica)
P0 = 15 660.1; φPn,max = 8 143.3; φMn(Pu = 2000) ≈ 1 224.8; (Pu = 2000, Mu = 500): C/D corte ≈ 2.45, radial ≈ 2.38.

### P4 — Cortante de pila (fórmula ARCO vs NSR-10)
D = 1.0, f'c = 21, fy = 420, espiral #4 (Ab = 129) paso s = 0.15 m.
| | ARCO | NSR-10 (C.11.2.3 + C.11.2.1.2, d = 0.8D, Av = 2Ab) |
|---|---|---|
| Nu = 0: φVc | 458.9 (usa Ag) | **467.4** |
| φVs | **433.4** | 433.4 |
| φVn | 892.3 | 900.9 |
| Vu = 600 → C/D | 1.487 | 1.501 |
| Nu = +2000 (compresión, origen Frame): φVc | **382.4** (FT = −1 invierte el signo) | **552.4** |
| Nu = −1000 (tracción): φVc | 458.9 (min con Vc0) | C.11-8: 0.75·0.17(1 − 0.29·1000/(785.4))·√21·0.8·10⁶ ⇒ **294.8** |

(φVc NSR-10 tracción: 1 − 0.29·1 000 000 N/785 398 mm² = 1 − 0.3693 = 0.6307; 467.4·0.6307 = 294.8 kN.)

### P5 — Geotecnia de pila
Df = 0.8, Dc = 1.2, L = 15, σ_est = 600 kPa, τ = 40 kPa, Ps = 2500 kN:
Ag_C = 1.130973 m²; Q_punta = 678.58; Q_fuste = 1507.96; Q_total = 2186.54; **C/D = 0.8746** (no cumple).
Mismo caso con Dc = 0: ARCO → Q_punta = 0, C/D = 0.6032, `EsfE_Trans = ∞` [BUG?]; criterio documentado (usar Df) → Ag = 0.502655, Q_punta = 301.59, C/D = 0.7238.

### G1 — Reparto 2×2 con momento (de `PiloteSTMTests`)
Pilotes (±0.9, ±0.9), FZ = 100, MX = 2000: Svv = 3.24 → P(y = +0.9) = **+580.56**, P(y = −0.9) = **−530.56**; solo 2 puntales.

### G2 — Reparto 2×2 biaxial (de `DadoChequeosTests`)
FZ = 4000, MX = 200, MY = 150: a = 46.296, b = 61.728 → P(+0.9,+0.9) = **1097.22**, P(−0.9,+0.9) = 1013.89, P(+0.9,−0.9) = 986.11, P(−0.9,−0.9) = **902.78**. (Con la convención física de §2.3, el valor máximo es el mismo pero aparece en otro pilote.)

### G3 — Grupo asimétrico (Suv ≠ 0)
Pilotes (0,0), (1.5,0), (0,1.5); P = 900, Mx = 0, My = 300. Centroide (0.5, 0.5); Suu = Svv = 1.5; Suv = −0.75; det = 1.6875; a = 266.667; b = 133.333 → P = **[100.0, 500.0, 300.0]**. Comprobaciones: ΣP = 900; ΣP·u = 300 = My; ΣP·v = 0 = Mx.

### G4 — Pilote estructural (de `PiloteServiceEstructuralTests`)
Ø0.60, f'c = 21, fy = 420, 6 #5 (Ab = 199): Ag = 282 743.3 mm², Ast = 1194, ρ = 0.42 % (advertencia < 1 %); φPn = 0.52·(0.85·21·281 549.3 + 420·1194)/1000 = **2 874.1 kN** (el comentario del test dice 2 871; el assert es 2800–2900); Pu = 2000 → **C/D = 1.44**; φTn = **451.3**; Pu_min = −200 → **2.26**.

### S1 — Puntal-tensor dado 4 pilotes (de `PiloteSTMTests`)
Dado 2.6×2.6, h = 0.8, r_inf = 0.075 (d = 0.725), pilotes Ø0.60 en (±0.9, ±0.9), columna 0.4×0.4, f'c = 21, fy = 420, βs = 0.75, FZ = 4000 (1000 por pilote).
| Magnitud | Valor |
|---|---|
| r_h, L_puntal | 1.2728, 1.4648 m |
| sinθ, θ | 0.49495, **29.67°** |
| F_puntal | **2020.4 kN** |
| w_s = 0.4·sinθ + 0.15·cosθ | 0.32832 m |
| A_cs (ARCO: × h = 0.8) | 0.26265 m² |
| φFns | 2637.2 kN → C/D puntal **1.31** |
| H por pilote = 1000·0.9/0.725 | **1241.4 kN** |
| As_req por tensor | **39.41 cm²** |
| 20 #6 (56.8 cm²) → C/D ARCO | **1.44** — [BUG?] correcto ≈ 56.8/(2·39.41) = 0.72 (o menos según franja) |
| 15 #6 (42.6) → ARCO | 1.08 |
| Nodo superior φFn = 0.75·0.85·21·0.16·1000 | **2142 kN** → C/D **0.54** |
| Nodo pilote φFn = 0.75·0.85·0.8·21·0.28274·1000 | 3028.2 kN → C/D 3.03 |
| L_max/h = 2.546/0.8 | 3.18 → "esbelto" |

### S2 — Chequeos adicionales del dado (de `DadoChequeosTests`, FZ = 4000, MX = 200, MY = 150, 10 #6 por dirección)
| Magnitud | Valor |
|---|---|
| λ = 0.8/2.5456 | **0.3143** (flexible) |
| βM | 0.3715 |
| M residual por pilote | Mx = 0.3715·200/4 = 18.57; My = 13.93 kN·m |
| Punzonamiento: d, b0 | 0.725, 4.50 m |
| Vc (gobierna 0.33√f'c b0 d) | 4 933.7 kN; φVc = **3 700.3** |
| Vu (4 pilotes fuera) | 4 000 → **C/D 0.93** (ARCO); con C.15.5.4 el resultado no cambia aquí (centros a 0.34 m > D_p/2 = 0.30 m fuera de b0) |
| ld #4 | ARCO **0.064 m** [BUG?] — NSR-10 C.12.2.2: 0.476·420·12.7/√21 = **0.554 m** |
| ld_disp X | 1.3 − 0.9 − 0.075 = **0.325 m** |
| As,min por cara = 0.0018·2.6·0.8 | 37.44 cm²; 10 #6 = 28.4 → C/D 0.76 |

---

## 8. Comparación con CivilCode actual

Estado (2026-12-14): **no hay** módulo de pilas, pilotes ni cabezales (roadmap Fase 5, `docs/product/roadmap.md:67-68`). No existe `engine/design/` (el contrato es borrador).

Reutilizable:
| Pieza | Dónde | Uso para pilas/pilotes | Limitación |
|---|---|---|---|
| `CircularSection`, `CircPatchSpec` | `packages/engine/src/engine/sections/geometry.py:29, 97-133` | Geometría de fibras circular (núcleo + recubrimiento) | Orientada a OpenSees, no a bloque de Whitney. |
| `CircShape` con hueco interno | `sections/section_properties.py:171-196` | Propiedades de sección **hueca** (pilas huecas) | — |
| Concreto confinado Mander circular (`is_spiral`, ke 0.95/1.0) | `materials/concrete.py:135-190` | Análisis no lineal / momento-curvatura de pilas | No es para diseño NSR-10. |
| Diagrama P-M por fibras (OpenSees) | `analysis/interaction.py:209-237` | Validación cruzada del núcleo de diseño | **Nominal**: sin φ, sin tope 0.80/0.85·P0, curva Concrete01/02 (no bloque rectangular C.10.2.7). `sections/design.py:231-300` lo usa para DCR de columnas con `M_dem/M_cap ≤ 1.0` → **no es apto como capacidad de diseño NSR-10** ni sigue `umbral_cd`. |
| Diseño de columna circular (anillos de 6–24 barras) | `sections/design.py:130-180, 311-400` | Patrón de búsqueda de candidatos para `pier.design()` | Mismo problema de φ; mín. 6 barras (C.10.9.2) ya existe en `sections/nsr10_check.py:75-76`. |
| Cortante NSR-10 (`_vc_nsr10`, C.11-4 y C.11-8 con signo correcto) | `sections/shear.py:107-140, 193-260` | Base para `pier.shear` | `ElementKind` = beam/column/wall con bw·d rectangular: falta caso circular (bw = D, d = 0.8D, Av = 2Ab). |
| Capacidad P-M analítica rectangular | `building/design/column_check.py:49-130` | — | Solo rectangular. |
| Catálogo de barras | `building/design/rebar_selector.py:23-34` | — | Áreas distintas a ARCO (#4 127 vs 129, #5 200 vs 199). |
| Combinaciones | `building/design/combinations.py` | Clasificación servicio/último/sísmica | Verificar que soporta familias de servicio (Título H). |

Falta:
- **Núcleo de interacción de diseño** (bloque de Whitney, compatibilidad de deformaciones, φ variable, meseta 0.80/0.85·P0) compartido por columnas rectangulares, circulares, huecas y pilas, con C/D radial y horizontal.
- Cortante de sección circular; confinamiento (ρs) y requisitos C.21.12.4.
- Todo el dominio de grupo de pilotes: tensor de inercia, rotación, peso, geotecnia admisible, STM 3D, punzonamiento con C.15.5.4, cortante en una dirección, anclaje con ganchos.
- Tipos `GeotechInput`, `limit_state` en `Demand`, `PileType`, `CapGeometry` en `engine.design.types`.

---

## 9. Propuesta de módulos según el contrato

### 9.1 Núcleo compartido `engine.design._core.interaction` (con columnas)

```
engine/design/_core/
  bars.py            # catálogo único de barras NSR-10 (Ab, db) — fuente única para todos los módulos
  phi.py             # phi_flexocompresion(eps_t, eps_y, spiral) ; PHI_SHEAR=0.75 ; PHI_TENSION=0.90 ; PHI_STM=0.75
  section_shapes.py  # Rect, Circle(D), Annulus(D, t), Polygon — área y centroide de la zona comprimida a profundidad a
  interaction.py     # pm_diagram(shape, bars, fc, fy, Es, spiral, theta=0) -> PMDiagram (Pn, Mn, phi, φPn, φMn, eps_t)
                     #   · β1 C.10.2.7.3 · εcu = 0.003 · concreto desplazado · meseta 0.80/0.85·P0 · c_min relativo a D
  pm_ratio.py        # cd_radial(diagram, Pu, Mu) ; cd_horizontal(diagram, Pu, Mu) ; Pu fuera de rango ⇒ cd = φPn,max/Pu (no sentinela)
```
- Para Circle/Annulus usar la fórmula cerrada de segmento circular (como `SegCircular`), y para el anillo: segmento(R) − segmento(R_i).
- Validar `interaction.pm_diagram` contra P2/P3 (réplica ARCO) y contra `analysis/interaction.py` (OpenSees) como chequeo de forma.
- Columnas circulares y pilas usan **exactamente** la misma función (como en ARCO tras 2026-11-28).

### 9.2 `engine.design.pier`

```
engine/design/pier/
  __init__.py      # PierModule(element_type="pier", code="NSR-10", version="0.1.0"); registry
  inputs.py        # PierGeometry(D_shaft_m, D_bell_m=0, length_m, hollow_wall_m=None, cover_clear_mm)
                   # PierReinforcement(n_bars, bar, transverse_bar, pitch_mm, transverse_kind)
                   # GeotechInput(q_tip_static_kPa, q_tip_dynamic_kPa, f_shaft_kPa) | None
                   # PierCompanyCriteria(axial_coefs=(0.25,0.33,0.35,0.35), geotech_accept_at_umbral=True)
  demands.py       # clasifica DemandSet por (limit_state, seismic); Mu = hypot(M2, M3); Vu = hypot(V2, V3)
  axial.py         # pier.axial.* y pier.axial.tension
  geotech.py       # pier.geotech.static/dynamic (área de punta = Dc o Df)
  flexure.py       # usa _core.interaction (sección Circle o Annulus) ; pier.pm.radial / pier.pm.horizontal
  shear.py         # bw = D, d = 0.8D, Av = 2Ab ; C.11-4 / C.11-8 con P>0 compresión ; Vs ≤ 0.66√f'c bw d
  detailing.py     # mín. 6 barras, ρ min/max, ρs C.10.9.3 / C.21.6.4.4, separaciones, C.21.12.4 (DES/DMO)
  designer.py      # check(): todas las verificaciones; design(): búsqueda (N, barra) + paso de espiral
```
Checks emitidos con los `id` de §4.1; `equation` con valores sustituidos; `trace` con el diagrama P-M.

### 9.3 `engine.design.pile_cap`

```
engine/design/pile_cap/
  __init__.py      # PileCapModule(element_type="pile_cap", ...)
  inputs.py        # CapGeometry(polygon_m, thickness_m, covers_mm, column_bx_m, column_by_m, column_offset_m=(0,0), plan_angle_deg)
                   # PileType(...), PileSlot(x_m, y_m, type_name), CapReinforcement(...), CapCompanyCriteria(...)
  group.py         # inertia_tensor(piles) ; rotate_moments(Mx, My, angle) ; pile_forces(P, Mx, My, ecc) ;
                   #   convención de signos documentada y testeada con G1–G3 ; peso con factor por limit_state
  geotech.py       # pile.geotech.compression/tension (solo combos de servicio)
  pile_struct.py   # pile.struct.* reutilizando engine.design.pier (sección del pilote = pila sin campana)
                   #   incluido P-M con momento en cabeza (rígido: VX/VY y M de empotramiento si se dan; flexible: βM [EMPRESA])
  stm.py           # modelo 3D: nodo bajo columna, nodos por pilote, puntales, tensores por franja ;
                   #   As por tensor vs As en la franja ; ángulo ≥ 25° ; anclaje C-A.4.3
  punching.py      # columna (C.11.11.2.1 + C.15.5.4 con interpolación por d_p/2) ; pilote de esquina/borde
  shear.py         # una dirección en sección crítica (C.15.5.2) con C.15.5.4 ; elemento profundo si aplica
  flexure.py       # método seccional C.15.4 (alternativa a STM cuando L/h > 2)
  detailing.py     # ρ_min 0.0018, h ≥ 300 mm sobre refuerzo, ldh con gancho C.12.5, separaciones, borde
  designer.py      # check() y design() (As por tensor, distribución, ganchos)
```
`element_type`: el contrato lista `"pier"`; proponer añadir `"pile_cap"` (y `"pile"` si se quiere reportar pilotes aparte del dado).

Fixtures: P1, P2, P4 (columna ARCO), G1–G4, S1 (excepto el C/D del tensor, que debe dar el valor corregido), S2 (excepto ld). Para los casos donde se corrige un bug de ARCO, el fixture guarda **ambos** valores (`arco_value`, `expected`) y la razón, para que la validación cruzada no se rompa en silencio.

---

## 10. Dudas para el ingeniero

1. ~~**Coeficientes 0.25 / 0.33 / 0.35·f'c**~~ Fuente encontrada: NSR-10 C.15.11.3, ecuaciones C.15-2 a C.15-5 (C.15-6 para la tracción). Se mantienen como criterio de empresa por defecto (decisión del ingeniero). Pregunta original: ¿cuál es la fuente (NSR-10 Título H, NSR-98, IBC/ACI 543, estudio de suelos)? ¿Se aplican sobre Ag del fuste aunque haya acero? ¿Se mantienen en CivilCode?
2. **Umbral 0.90 en verificaciones geotécnicas admisibles** (punta+fuste, Qc/Qt): ¿se acepta igual que en estructurales, o para geotecnia el límite debe ser 1.00?
3. **Mu y Vu resultantes**: ¿confirmas que se debe usar √(MX²+MY²) y √(FX²+FY²) en sección circular (ARCO usa el máximo componente)?
4. **Nu en cortante**: ¿la inversión `FT = −1` fue intencional (no contar la compresión) o es un error? ¿Usamos C.11-4 / C.11-8 con su signo?
5. **Método P-M gobernante**: ¿radial, corte horizontal o el mínimo de ambos (ARCO)? ¿Mantener el override manual?
6. **Recubrimiento de pilas**: ¿75 mm al centroide es criterio fijo o debe venir del proyecto (NSR-10 C.7.7.1: 75 mm libres contra suelo)?
7. **Pilas huecas**: ¿se usan en la práctica? Si sí, implementar DI y cortante de anillo; si no, eliminar el subtipo.
8. **Sin campana (Dc = 0)**: confirmar área de punta = π·Df²/4.
9. ~~**Requisitos sísmicos de pilotes (C.21.12.4)**~~ Resuelta con el texto oficial (2026-12-14): Tabla C.15.11-1 por nivel, C.21.12.4 solo DES y Nota de la Tabla para rótula en la cabeza — ver §12.1.
10. **Separación servicio/último en Pilotes**: ¿el usuario debe seleccionar dos listas (servicio para Qc/Qt, último para estructural/STM/punzonamiento), como en Pilas?
11. **Convención de signo de MY** en el reparto del grupo (§2.3) y ejes locales del Pier: ¿hay un caso ETABS de verificación?
12. **Peso del dado y suelo**: ¿con qué factor en compresión última, servicio y levantamiento (0.9D)?
13. **STM**: ¿qué ancho fuera del plano usar para el puntal (D del pilote, lado de columna)? ¿El acero del tensor se concentra en franjas sobre pilotes (práctica de la empresa)?
14. **Rigidez del dado λ ≥ 0.5 y βM lineal**: ¿de dónde sale? ¿Se reemplaza por un análisis de placa sobre pilotes o se mantiene como criterio?
15. **Carga lateral (VX, VY)**: ¿cómo se reparte entre pilotes y quién da Qlat / momento de empotramiento (geotecnista con p-y, o método de Broms)?
16. **Longitud de desarrollo en dados**: ¿por defecto gancho estándar (ldh) o barra recta?
17. **Cuantía mínima en cara superior del dado**: ¿0.0018·b·h también arriba, o solo temperatura con otro valor?
18. **Catálogo de barras**: ¿áreas nominales NSR-10 (129, 199, 284, 387, 510, 645, 819, 1006) y diámetros (#10 = 32.3 mm)? Hoy ARCO y CivilCode difieren.

---

## 11. Índice de referencias a código ARCO

Rutas relativas a `C:\00_PERSONALES\00_PROGRAMAS\04_ARCO\ARCO_Programa\`.

**Documentación**
- `CLAUDE.md` — umbral único (§"Umbral de cumplimiento"), φ único y espiral/estribos (§"Secciones circulares"), módulo Pilas (§"Módulo de Pilas": FZ+ compresión, 5 chequeos, sentinela 0).
- `DiagramaInteracción/Documentacion/criterios/04_pilas.html` — criterios (parcialmente desactualizados: Ag_C sin capitel, "C.15", min(Vc0,Vc1)).
- `DiagramaInteracción/Documentacion/manual/06_pilas.html` — flujo, unidades (dice cm para separación; el código usa m).

**Pilas** (`DiagramaInteracción/`)
- `Clases/Pilas/cPilas.vb:8-14` parámetros de suelo y materiales; `:22-28` 5 familias de combos; `:45-51` `Transversal_Circular` / `EsEspiral`.
- `Clases/Pilas/Elemento_Pila.vb:11` f'c Integer; `:41` `Factor_Manual_DI`; `:73-83` `F_*_Efectivo`.
- `Clases/Pilas/cCombinacionPila.vb` FZ, FX, FY, MX, MY, MZ + SourceType.
- `Formularios/01_Pilas/Form_01_00_PagInfoPilas.vb:38-43` FT; `:64-71` áreas y cuantía; `:74-84` demandas por familia; `:92-114` listas Pu/Mu/V (Mu = máx componente `:104`); `:121-126` chequeos 1–5; `:129-143` geotecnia; `:146-152` cortante; `:156` DI; `:218-236` veredictos con 0.9 + redondeo.
- `Formularios/01_Pilas/Form_01_PagPilas.vb:40-62` lectura de parámetros; `:122` R = 0.075; `:409-418` Opcion_Elemento; `:429-434` FT = −1 para Pier en gráficos.
- `Formularios/01_Pilas/Form_01_PagPilas.Designer.vb:522,543` separación transversal en m (default 0.075).
- `Formularios/01_Pilas/PilaService.vb:20-51` creación de secciones; `:81-87` ChequeoCompresion; `:98-104` ChequeoTraccion; `:111-130` Min/Cumple esfuerzos; `:136-180` peores C/D; `:196-211` DiagramaInteraccionCircular; `:217-228` BarrasCirculares; `:237-283` CalcularDIyFlexo (`:241` rc = 0.075, `:270-278` sentinela F_Co); `:286-370` ShearCheck (`:299-303` FT, `:311` Ag hueca [BUG], `:315-317` Ae/Vc0/Vs, `:327-329` Vc1/Vc2/min, `:336` Vuu); `:373-426` FDiagonal; `:429-463` FCorte.
- `Formularios/01_Pilas/Form_01_FactorManualPilas.vb:152-160` override manual.

**Núcleo P-M compartido**
- `Funciones/Funciones_10_AnalisisSeccion.vb:272-282` SegCircular; `:405-423` AgregarTramoMeseta; `:477-588` DI_Circular10 (`:489` β1, `:497` P0, `:501-503` topes y Pmin, `:519-526` fuerzas, `:549-550` barrido c ∈ [0.02, D], 61 pasos).
- `Funciones/Diagrama_Interaccion_Rectangular.vb:302-308` PhiFlexoCompresion.
- `Formularios/10_AnalisisSeccion/AnalisisSeccionV2Service.vb:42-110` CalcularEjeNeutroDadoP (Pn nominal = P).

**Utilidades**
- `Funciones/Funciones_00_Varias.vb:28` UMBRAL_CD = 0.895; `:142-200` ObtenerFZMaximoPorElemento; `:539` FZ Joint Reactions; `:575-580` Pier (inversión de P, ejes locales); `:794-798` Element Forces (inversión de P, MX = M2, MY = M3).
- `Servicios/Funciones_Refuerzo.vb:5-29` AreaRefuerzo; `:31-53` DiametroRefuerzo.
- `Formularios/Complementos/DashboardTheme.vb:85` UMBRAL_CD 0.895.

**Pilotes y dados** (`DiagramaInteracción/`)
- `Clases/Pilotes/cPilotes.vb:33-39` peso estabilizante y defaults.
- `Clases/Pilotes/TipoPilote.vb:16-45` propiedades (Qc, Qt, Qlat reservado, fc, fy, barras, rec); `:62-66` eTipoPilote.
- `Clases/Pilotes/PilotePosicion.vb:20-26` M residual y C/D flexo.
- `Clases/Pilotes/TipoDado.vb:26-111` geometría, βs, refuerzo, recubrimientos (defaults).
- `Clases/Pilotes/Dado.vb:25-123` resultados persistidos; `:141-155` CombinacionDado (VX, VY no usados).
- `Formularios/14_Pilotes/Services/PiloteService.vb:11` UMBRAL local 0.90; `:88-116` CalcularFuerzaPilotes; `:124-131` rotación; `:139-281` EvaluarDado (`:150-158` peso, `:166-182` filtro, `:242-254` C/D por pilote, `:261-278` agregado, `:274` sentinela 0.01); `:289-324` EvaluarTodos (tipo del primer pilote `:306`); `:376-438` estructural axial; `:446-485` agregado por tipo; `:491-536` ValidarGeometria; `:543-598` generadores de layout; `:611-627` barras circulares; `:649-687` flexo biaxial (φ 0.65 fijo `:665`, Pn = Pu `:669`).
- `Formularios/14_Pilotes/Services/DadoGeometria.vb:17-56` área y centroide del polígono; `:62-106` punto en polígono y distancia a borde; `:129-146` tensor de inercia; `:184-189` singularidad.
- `Formularios/14_Pilotes/Services/STMService.vb:19` φ; `:48-128` GenerarModelo; `:130-141` tolerancia; `:149-203` tensores; `:210-338` Evaluar (`:240-243` w_s, h_a, espesor del puntal; `:257-292` tensores vs As total; `:298-325` nodos; `:330` esbelto).
- `Formularios/14_Pilotes/Services/STMModelo.vb` clases ModeloSTM, NodoSTM, PuntalSTM, TensorSTM.
- `Formularios/14_Pilotes/Services/DadoChequeosService.vb:15-16` constantes; `:32-58` λ y βM; `:67-79` momento residual; `:90-160` punzonamiento; `:171-176` ld [BUG]; `:191-221` ld disponible; `:224-237` diámetros; `:256-290` cuantía mínima; `:301-384` orquestación.
- `Formularios/14_Pilotes/Services/PiloteImportService.vb:198-212` mapeo de reacciones a CombinacionDado.
- `Formularios/14_Pilotes/ViewModels/PiloteOverviewVM.vb:183, 513, 610, 785` orden de evaluación.

**Pruebas** (`ARCO.Tests/`)
- `PilaServiceTests.vb` — chequeos 1–5, sentinelas, umbral (caso P1).
- `PilaDiagramaCircularTests.vb` — topes 0.80/0.85·P0, φ 0.65/0.75, meseta, espiral vs estribos (caso P2).
- `PiloteServiceEstructuralTests.vb` — φPn, φTn, agregado por tipo (caso G4).
- `PiloteSTMTests.vb` — geometría STM, tensores, nodos, esbeltez (casos G1, S1).
- `DadoChequeosTests.vb` — λ, βM, punzonamiento, **ld (valor erróneo fijado)**, cuantía, flexo (casos G2, S2).
- `PiloteReporteExcelTests.vb` — exportación (no metodológico).

---

## 12. Matriz de requisitos por nivel de disipación

> Implementada en `engine.design.pier.levels` (filas R) y `engine.design.pile_cap.levels` (filas K).
> Regla 6 del contrato: cada fila tiene una rama explícita por nivel; los tests `test_pier_levels.py`
> y `test_pilecap_levels.py` cubren los tres niveles. **Rehecha el 2026-12-14 contra el texto oficial
> NSR-10**: los pilotes y cajones vaciados en sitio se rigen por la **Tabla C.15.11-1** (C.15.11.5.1),
> con una columna DMI y otra DES/DMO; C.21.12.4 rige **solo DES** (C.21.12.1.1). La versión anterior
> aplicaba en DMO reglas de columnas DMO por analogía (so, ρs, gancho sísmico, zona 5D) y ρmin
> = 0.5 % por C.10.8.4 en los tres niveles: sin base en el texto.
>
> **Rótula en la cabeza** (Nota de la Tabla C.15.11-1, columna DES/DMO): si el diseño prevé
> disipación inelástica en la zona superior se cumplen los requisitos del Capítulo C.21 en la zona
> confinada. Entrada `PierInput.head_plastic_hinge` / `PileType.head_plastic_hinge`; por defecto
> **sí en DES** (criterio CivilCode: la cabeza empotrada en el dado concentra el momento sísmico,
> CR21.12.4.4; ACI 318-08 §21.12.4.4 cita 21.6.4.2 a 21.6.4.4), **no en DMO**; en DMI la Nota no
> aplica (se ignora con advertencia).

### 12.1 Pilas y pilotes vaciados en sitio (sección del fuste) — `engine.design.pier`

| # | Requisito | DES | DMO | DMI |
|---|---|---|---|---|
| R1 | Cuantía longitudinal mínima | ρ ≥ 0.0050 (Tabla C.15.11-1) | 0.0050 (Tabla) | 0.0025 (Tabla) |
| R2 | Número mínimo de barras | 4 (Tabla); 6 con espiral (C.10.9.2) | ídem | ídem |
| R3 | f'c mínimo | 17.5 MPa (Tabla) | 17.5 MPa | 17.5 MPa |
| R4 | Zona superior de la Tabla | s ≤ 75 mm en los 1.20 m superiores | s ≤ 75 mm en 1.20 m | s ≤ 100 mm en los 0.60 m superiores |
| R5 | Zona sísmica superior | max(5D, 1.8 m) + tramo sin soporte lateral, refuerzo según C.21.6.4.2 (espiral C.7.10.4 o estribo cerrado de confinamiento) — C.21.12.4.4(a)(b) | no se exige (C.21.12.1.1) | no se exige |
| R6 | Rótula en la cabeza (Nota de la Tabla) — por defecto | sí: so = min(D/4, 6db, 100 + (350 − hx)/3 ∈ [100,150]) (C.21.6.4.3) y ρs ≥ max(0.12f'c/fyt, C.10-5) (C.21.6.4.4(a)) en la zona R5 | no; si se declara: so = min(8db, 16dbe, D/3, 150) (C.21.3.5.6(a)-(d)), ρs ≥ max(0.08f'c/fyt, C.10-5) (C.21.3.5.5), zona max(5D, 1.8 m) por analogía con C.21.12.4.4 *(criterio)* | no aplica |
| R7 | Longitud de la zona con `pitch_conf_mm` | max(R4, R5, R6) ≤ L | max(R4, R6) | R4 |
| R8 | Calibre mínimo de estribos | Nº3 hasta D = 750 mm, Nº4 mayores (Tabla) | ídem | Nº2 hasta D = 500 mm, Nº3 mayores (Tabla) |
| R9 | Separación en el resto de la zona armada | s ≤ 16 db (Tabla) | ídem | ídem |
| R10 | Longitud armada sin tracción | max(L/2, 6 m) (Tabla), zona R7, z(M=0) + ld (C.12.10.3), estación con momento + ld (C.15.11.4), longitud del estudio geotécnico | ídem | max(L/3, 4 m) (Tabla) + ídem |
| R11 | Longitud armada con tracción | toda la pila salvo que el estudio geotécnico defina una menor (C.15.11.3(c)) + continuidad C.21.12.4.2 | C.15.11.3(c) | C.15.11.3(c) |
| R12 | Gancho de aros | sísmico (C.21.12.4.4 → C.21.6.4.2) | 90° (C.7.1.3); sísmico con rótula (C.21.3.5.8) | 90° (C.7.1.3) |
| R13 | Esfuerzos axiales 0.25 / 0.33 / 0.35 / 0.35·f'c·Ag | C.15.11.3 (C.15-2 a C.15-5), igual en los tres niveles; normativos: company `pier_axial_coefs` solo los hace más estrictos y no se pueden desactivar | ídem | ídem |
| R14 | φ cortante | 0.75 (C.9.3.2.3); sin cortante por capacidad *(duda 20)* | 0.75 | 0.75 |

Comunes (no varían): P-M con momento resultante (contorno a Pu y radial, gobierna el menor),
tracción 0.9·fy·Ast (C.9.3.2.1, C.15-6), cortante con Vu resultante y Nu con signo (C.11-4 /
C.11-8, bw = D, d = 0.8D, Av = 2Ab), Av,min y s,max (C.11.4.6, C.11.4.5), Vs ≤ 0.66√f'c·bw·d,
ρ ≤ 0.08, separación libre C.7.6.3, espiral en toda la pila con ρs ≥ C.10-5 (C.10.9.3), paso libre
25–75 mm (C.7.10.4.3) y calibre ≥ 10 mm (C.7.10.4.2), geotecnia admisible con cargas de servicio
(punta con área de fuste si no hay campana, tracción solo con f_up declarada, H.4.4.1).

Simplificación: un solo paso `pitch_conf_mm` en toda la zona R7. En DES sin rótula declarada la
zona C.21.12.4.4 (≥ 1.8 m) queda con el paso de la Tabla (75 mm) también por debajo de 1.20 m:
conservador.

### 12.2 Dado y grupo — `engine.design.pile_cap`

| # | Requisito | DES | DMO | DMI |
|---|---|---|---|---|
| K1 | Anclaje de las barras de la columna en el dado | desarrolladas a tracción, gancho 90° (ldh, C.21.12.2.1) | [EMPRESA] criterio de C.21.12.2.1 (rige solo DES) | ldc a compresión (C.15.8.2); ldh si la columna tiene tracción (C.15.8.1.2(b)) |
| K2 | Refuerzo superior con levantamiento | As,sup ≥ 0.0018·b·h (C.21.12.2.4 → C.10.5) + flexión calculada | solo flexión calculada (C.15.4.1) | solo flexión calculada |
| K3 | Anclaje del refuerzo del pilote en el dado | ld a **tracción** sin reducción por exceso (C.15.11.2), con o sin tracción calculada; con tracción además C.21.12.4.2 | C.15.11.2; con tracción C.15.11.3(c) | ídem DMO |
| K4 | Vigas de amarre entre dados | C.15.13 + C.21.12.3 (refuerzo continuo, b ≥ luz/20 ≤ 450 mm, estribos ≤ min(b/2, 300)); fuerza ≥ 0.25·Aa·Pu (C.15.13.1(a) → A.3.6.4.2) — módulo `grade_beam`, el dado la reporta si se da `Aa` | C.15.13 + A.3.6.4.2 | C.15.13 + A.3.6.4.2 |
| P1–P14 | Pilotes del dado | filas R1–R14 con la sección de cada tipo (incluye esfuerzos axiales C.15.11.3 con las reacciones por pilote) | ídem | ídem |

Comunes (no varían): reparto rígido con tensor completo + excentricidad columna–grupo + V·h +
peso del dado/relleno (×1.0 servicio, ×1.2 / ×0.9 mayoradas); geotecnia por pilote con su tipo
(Qc, Qt, Qlat); punzonamiento de columna con C.15.5.4 interpolado y de pilotes de borde/esquina;
cortante en una dirección a d (C.15.5.2 + C.15.5.4); flexión en la cara (C.15.4.2); puntal-tensor
del Apéndice C-A (ángulo ≥ 25°, puntal en el nodo CCT con βs = 0.60λ salvo refuerzo C-A.3.3,
nodos CCC/CCT, **tensor por franja** con las barras dentro de la franja y anclaje C-A.4.3.2 con
`common.development`); d ≥ 300 mm (C.15.7); As inferior ≥ 0.0018·b·h y s ≤ min(3h, 450).

### 12.3 Correcciones de ARCO cubiertas por tests de regresión

| Bug ARCO (§3) | Valor ARCO | Valor CivilCode | Test |
|---|---|---|---|
| ld del tensor con 0.055/0.075 | #4: 0.064 m | 554.3 mm (C.12.2.2) | `test_pilecap_structural.py::test_regresion_arco_longitud_de_desarrollo_del_tensor` |
| Mu = max(\|MX\|, \|MY\|) | C/D 3.05 | C/D de √2·M (≈ 2.16) | `test_pier_flexure.py::test_regresion_arco_momento_resultante` |
| Vu = max componente | C/D 2.12 | 1.501 | `test_pier_shear_axial.py::test_regresion_arco_cortante_resultante` |
| Tensor contra TODO el acero inferior | C/D 1.44 | 0.5765 (8 barras en la franja) | `test_pilecap_structural.py::test_s1_tensor_por_franja_corrige_arco` |
| Signo de Nu en cortante (FT = −1) | φVc 382.4 (Nu = +2000) | 552.4 | `test_pier_shear_axial.py::test_regresion_arco_signo_de_nu_en_compresion` |
| Tracción con min(Vc0, Vc1) | φVc 458.9 (Nu = −1000) | 294.8 (C.11-8) | `test_pier_shear_axial.py::test_regresion_arco_traccion_usa_c11_8` |
| Área de pila hueca (cortante y DI) | basura / maciza | Ag = 0.5027 m², bw = 2t, P₀ con hueco | `test_pier_shear_axial.py::test_regresion_arco_pila_hueca_area_y_bw`, `test_pier_flexure.py::test_regresion_arco_pila_hueca_descuenta_el_hueco` |
| Punta sin campana = 0 | C/D 0.6032 | 0.7238 | `test_pier_geotech.py::test_regresion_arco_sin_campana_usa_area_del_fuste` |
| STM citado como "C.23" | — | Apéndice C-A en todas las cláusulas | `test_pilecap_structural.py` (ids `cap.stm.*`) |
| Tipo del primer pilote para el agregado | — | cada pilote con su tipo | `test_pilecap_piles.py::test_regresion_arco_tipos_mezclados_cada_pilote_con_su_tipo` |
| VX/VY ignorados | — | V·h en el reparto, Qlat y Mu = V·Lf/2 en el pilote | `test_pilecap_group.py`, `test_pilecap_piles.py` |

### 12.4 Desviaciones respecto a §9 y dudas nuevas

- Ancho de la franja del tensor = Dp + d (company `tie_band_extra_m`) y brazo z = d de la capa:
  criterio CivilCode a confirmar (duda 13). Con capas uniformes el diseño pone ~la mitad de las
  barras en cada franja; concentrar barras en franjas queda para una versión posterior.
- El extremo superior del puntal no se verifica aparte: con nodo hidrostático equivale a la
  verificación del nodo CCC bajo la columna (`cap.stm.node_column`).
- Disposiciones no reticulares (3 pilotes, polígonos): tensores por fila/columna de pilotes con
  advertencia de modelo aproximado.
- 19. ¿El momento por carga lateral en la cabeza del pilote se toma como V·Lf/2 (cabeza empotrada,
  longitud equivalente del geotecnista) o se exige un análisis p-y?
- 20. ¿Se exige cortante por capacidad (Ve con Mpr) en pilas DES, como en columnas (C.21.6.5)?
- 21. ~~ρmin por nivel~~ Resuelta con el texto oficial: Tabla C.15.11-1 (0.25 % DMI, 0.5 % DES/DMO).
- 22. ~~Rótula por defecto en DES~~ Resuelta (ingeniero, 2026-12-14): **sí** por defecto en DES, como
  el ACI 318-08 de origen (21.6.4.2 a 21.6.4.4) y CR21.12.4.4; se puede declarar `head_plastic_hinge=False`.
  En DMO con rótula declarada se mantiene la zona max(5D, 1.8 m) por analogía.
- 23. ~~C.21.12.4.6~~ Implementada (2026-12-14): `PierInput.light_building_exemption` (dato que declara
  el ingeniero, nunca se supone). En DES quita la zona C.21.12.4.4, el gancho sísmico y la rótula por
  defecto; la Tabla C.15.11-1 sigue rigiendo. En DMO/DMI no cambia nada (aviso).
