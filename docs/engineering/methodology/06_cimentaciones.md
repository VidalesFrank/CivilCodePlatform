# 06 — Cimentaciones superficiales y contención: zapatas aisladas, vigas de fundación, muros de contención

> Estado: **borrador v0.1** (2026-12-14). Extraído de ARCO (VB.NET, solo lectura) para
> re-implementar en `packages/engine` según [`../design-module-contract.md`](../design-module-contract.md).
> Norma: NSR-10, Títulos B (combinaciones), C (concreto) y H (geotecnia).
>
> Convenciones de este documento:
> - **[ARCO]** = lo que hace ARCO hoy, con `archivo:línea`.
> - **[NSR-10]** = lo que pide la norma. Donde cito un numeral del que no estoy 100 % seguro
>   lo marco *(verificar numeración)*.
> - **[EMPRESA]** = criterio de empresa, no normativo.
> - **⚠ BUG / ⚠ DIFIERE** = posible error o discrepancia ARCO↔norma. **No se corrigió nada**; se deja
>   para decisión del ingeniero (sección 10).
>
> Rutas ARCO relativas a `C:\00_PERSONALES\00_PROGRAMAS\04_ARCO\ARCO_Programa\DiagramaInteracción\`
> salvo las de `ARCO.Tests\` (relativas a `ARCO_Programa\`).

---

## 1. Alcance

### 1.1 Zapatas aisladas (ARCO módulo 07)
- Zapata rectangular `L_b × L_h × e` con pedestal `b × h` centrado, una por apoyo (joint) de ETABS.
- **Revisión** (no diseño): el ingeniero da geometría y refuerzo; ARCO calcula C/D. No hay
  dimensionamiento automático ni selección de barras.
- Cargas: reacciones de ETABS (`Joint Reactions`: FZ, MX, MY) separadas por el usuario en dos listas:
  **estáticas de servicio** y **dinámicas de servicio**. Las fuerzas de diseño estructural se obtienen
  multiplicando las de servicio por un factor único `FD = 1.5`.
- Revisiones: presión de contacto (4 esquinas), excentricidad, punzonamiento (con tipo de apoyo
  central/medianera/esquinera), cortante en una dirección (4 lados), flexión (2 direcciones).
- Peso estabilizante opcional (zapata + pedestal + suelo) solo para suelo/excentricidad.
- Grupos de zapatas (patrón + hijas), clasificación automática de tipo de apoyo por malla en planta.
- **Fuera de alcance en ARCO**: deslizamiento, desarrollo/anclaje de barras, transferencia
  columna-zapata (aplastamiento/dovelas), distribución en banda de zapatas rectangulares,
  cuantía mínima, contacto parcial, zapatas combinadas/medianeras con viga de enlace (aparte de
  la reducción del perímetro de punzonamiento).

### 1.2 Vigas de fundación / de amarre (ARCO módulo 08, "puntales")
- Sección rectangular `B × H`, luz `L`, 2 capas de barras (sup/inf), estribos.
- Demanda **solo axial**: `Pu = 0.25 · Aa · P_columna` (tracción o compresión).
- Revisiones: C/D compresión y tracción con el diagrama de interacción (M = 0), dimensión mínima
  `L/20`, cuantía ≥ 0.33 % por cara, separación de estribos.
- **Fuera de alcance en ARCO**: momentos (excentricidad de zapatas medianeras, asentamientos
  diferenciales, cargas de muros sobre la viga), cortante, pandeo, variación del límite L/20
  con la capacidad de disipación.

### 1.3 Muros de contención en voladizo (ARCO módulo 12)
- Muro cantilever de concreto reforzado: losa de base (puntera + talón), vástago (constante o
  ahusado con cara trasera vertical), llave de cortante opcional. Análisis por metro.
- Empujes: Rankine o Coulomb (α = β = 0), sobrecarga por altura equivalente (AASHTO para "Vial"),
  sismo por **Mononobe-Okabe** (incremento ΔPae a 0.6H), pasivo frontal.
- Estabilidad externa: volcamiento, deslizamiento, excentricidad, presión de contacto
  (trapezoidal / triangular de Meyerhof).
- Diseño interno: vástago, talón, puntera y llave: flexión (As por metro) y cortante del concreto;
  acero de temperatura; propuesta de barra/separación.
- Dos "normativas": **Residencial (NSR-10)** y **Vial (CCP-14/AASHTO LRFD)**.
- **Módulo 13 "Muro cortina"** (pantalla apoyada en losas, análisis matricial por tramos) existe en
  `Formularios/13_MuroCortina/MuroCortinaService.vb`; aquí solo se resume (ver 3.3.9) — merece
  su propia metodología.

---

## 2. Entradas mapeadas a los tipos del contrato

El contrato (`engine.design.types`) define `Materials`, `Geometry`, `DemandSet`, `DesignOptions`,
`Reinforcement`. Los tres elementos necesitan además **parámetros geotécnicos**, que el contrato
no tiene. Propuesta: un tipo común nuevo `SoilParams` en `engine.design.types` (ver §9) y extender
`DemandSet` con el **tipo de combinación** (servicio estática / servicio sísmica / última).

### 2.1 Zapata aislada

| Contrato | Campo propuesto (SI) | ARCO (`cZapata`, `Clases/cZapata.vb`) | Notas |
|---|---|---|---|
| `Materials` | `fc_MPa`, `fy_MPa`, `gamma_c_kN_m3` (24) | `fc`, `fy` (:29-30), `gammaConcreto` (:55, def. 24) | |
| `Geometry` | `B_m` (lado X), `L_m` (lado Y), `h_m` (espesor), `col_bx_m`, `col_by_m` (pedestal), `Df_m`, `cover_mm` | `L_b` (ancho, X), `L_h` (largo, Y), `e`, `b`, `h` (pedestal), `Df` (:48, def. 1.5 m en `Form_07_Pag_Zapatas.vb:905`), `rec` (def. 0.075 m) | ARCO usa `d = e − rec` (`Form_07_Pag_Zapatas.vb:1084`): `rec` es al **centroide** del acero, no recubrimiento libre. |
| `Geometry` | `support_position: "interior" \| "edge" \| "corner"` + `edge_side` | `TipoApoyo` Central/Medianera/Esquinera (:77) + `TipoApoyoManual` (:85) | Gobierna αs y b0 (C.11.11). |
| `SoilParams` (nuevo) | `q_adm_static_kPa`, `q_adm_seismic_kPa`, `gamma_soil_kN_m3`, `mu_base` | `qAdm_Est`, `qAdm_Din` (:35-36), `gammaSuelo` (:37, fijo 18 en `Form_07_Pag_Zapatas.vb:900`), `mu` (:38, **no se usa**) | |
| `DemandSet` | `Demand(combo, station="base", P=FZ, V2=FX, V3=FY, M2=MX, M3=MY)` + `kind ∈ {service_static, service_seismic, ultimate}` | `cCombinacionPila.FZ/MX/MY` de `Joint Reactions` (`Servicios/Funciones_DataTransformationETABS.vb:239-296`); listas estática/dinámica elegidas por el usuario | ARCO **no lee FX/FY**. Convención ARCO: `ey = Mx/P`, `ex = My/P` (`Funciones/Funciones_Zapatas.vb:217-218`); `L_b` paralelo a X global (no admite zapata rotada). |
| `DesignOptions` | `umbral_cd`, `load_factor_service_to_ultimate` (FD), `use_stabilizing_weight`, `ecc_limit_seismic_N` (4), `bar_catalog` | `FD` fijo 1.5 (`Funciones_Zapatas.vb:259,306,392`); `FD_E`, `FD_D` **existen pero no se usan** (`cZapata.vb:40-41`); `UsarPesoEstabilizante`, `LimiteExcentricidadDinamicaN` (`Clases/cZapatas.vb:30,37`) | |
| `Reinforcement` | por dirección: `bar`, `n`, `spacing_mm`, capa inf/sup | `cRefuerzo` (Direccion L1/L2, Tipo Inf/Sup, Diametro, AreaBarra, Cantidad, Espaciamiento) (`cZapata.vb:135-152`) | `Diametro_mm = 15.9` fijo para toda barra (`Form_07_Pag_Zapatas.vb:872,882`; `ZapataService.vb:1224,1228`) — ⚠ BUG menor. |

Nomenclatura de direcciones en ARCO (fuente frecuente de errores):
- **Barras L1**: paralelas a `L_b` (X), repartidas en el ancho `L_h`; resisten `Mu_L1` (voladizos en X).
- **Barras L2**: paralelas a `L_h` (Y), repartidas en `L_b`; resisten `Mu_L2`.
- ⚠ En `Form_07_Pag_Zapatas.vb:868-886` el control `Ref_L1/NumRef_L1` alimenta la barra con
  `Direccion = L2` y viceversa (las etiquetas de la UI están cruzadas respecto a la dirección).

### 2.2 Viga de fundación / amarre

| Contrato | Campo propuesto | ARCO (`cVigaFundacion`, `Clases/VigasFundacion/cVigasFundacion.vb`) |
|---|---|---|
| `Materials` | `fc_MPa`, `fy_MPa`, `Es_MPa`=200000 | `fc`, `fy` (:32-33); Es = 200000 en `VigaFundacionService.vb:48` |
| `Geometry` | `b_m`, `h_m`, `clear_span_m`, `cover_mm` | `B`, `H`, `L` (:26-28), `Recubrimiento` (:29, def. 0.05 m al centroide) |
| `DemandSet` | `Demand(combo, P=±Pu_tie, M3=Mu, V2=Vu)`; generador `tie_axial = 0.25·Aa·Pu_max_col` | `P_Columna`, `Aa_Tribu`, `Pu` (:36-38). ⚠ `Aa_Tribu` está documentado como "área tributaria (m²)" (:37 y `Form_08_VigasFundacion.vb:41,225`) pero se usa como el **coeficiente Aa** (adimensional) en `Pu = 0.25·Aa·P` |
| `DesignOptions` | `dissipation` (DES/DMO/DMI → L/20, L/30, L/40), `umbral_cd` | no existe; L/20 fijo |
| `Reinforcement` | `top: n×bar`, `bottom: n×bar`, `stirrup: bar, legs, s` | `BarraSup/CantSup`, `BarraInf/CantInf`, `BarraEstribo/SepEstribo/RamasEstribo` (:41-49) |

`Aa` debe venir de los parámetros sísmicos del proyecto (ARCO ya los importa en
`ParametrosSismicosImportService`), no de un campo libre.

### 2.3 Muro de contención en voladizo

| Contrato | Campo propuesto | ARCO (`Clases/MurosContencion/MuroContencion.vb`) |
|---|---|---|
| `Materials` | `fc_MPa`, `fy_MPa`, `fyt_MPa`, `gamma_c` (24), `cover_mm` (al centroide) | `PropsMateriales` (:238-247): Fc 21, Fy 420, FyEstribo 420, PesoConcreto 24, Recubrimiento 0.05 m "al centro de la barra" |
| `Geometry` | `H`, `h_base` (h1), `h_stem` (h2), `B`, `toe_m` (puntera, del pie a la cara frontal del vástago en la base), `t_stem_base` (e1), `t_stem_top` (e2), `key_b`, `key_h` | `GeometriaMuro` (:135-165): `H, h1, h2, B, b1, e1, e2, B_LL, H_LL`; `a` legado sin uso. ⚠ `b1` tiene **dos significados** (ver §8.3 B-M1) |
| `SoilParams` | relleno: `phi_deg`, `delta_deg`, `gamma`; fundación: `gamma_f`, `c_kPa`, `Df`, `q_adm_kPa`, `mu_base`; `theory: rankine\|coulomb`; `Ka/Kp/Ko` manuales; nivel freático (no existe en el módulo 12) | `PropsSuelo` (:170-197): Phi 30, Delta 20, GammaSuelo 18, GammaCimentacion 18, Cohesion 0 (**no se usa**), Df 1.0, CapacidadPortante 200, MuBase 0 (→ tan(2φ/3)), KaManual/KpManual/KoManual, Teoria |
| `SeismicParams` (nuevo) | `kh`, `kv`, origen (Aa, amax) | `PropsSueloSismico` (:202-214): IncluirSismo, Kh 0.15, Kv 0, Ks 1.5 (**no se usa**) |
| `SurchargeParams` | `q_kPa`, `Heq_m`, `traffic_distance_mm` | `PropsSobrecarga` (:219-233) |
| `DemandSet` | El muro genera sus propias cargas (no vienen de ETABS). `DemandSet` interno por "caso": `static_service`, `seismic_service`, `static_ultimate`, `seismic_ultimate` | `eCasoCargaMuro` Estatico/Sismico (:33-36) |
| `DesignOptions` | `code_profile: "NSR-10" \| "CCP-14"`, FS admisibles, `include_key`, `include_front_fill`, `umbral_cd`, catálogo de barras | `eNormativaMuro` Residencial/Vial (:23-31), `OpcionesAnalisisMuro` (:252-261) |
| `Reinforcement` | por elemento (vástago, talón, puntera, llave): `bar`, `spacing_mm`, + temperatura | `DisenoElementoMuro` (:485-561): BarraPrincipal, SeparacionCm, BarraTemperatura, SeparacionTempCm |

---

## 3. Metodología paso a paso

Unidades: m, kN, kPa (= kN/m²), MPa; en ARCO `fc·1000` convierte MPa→kPa.
Constantes: φ flexión 0.90 (C.9.3.2.1), φ cortante 0.75 (C.9.3.2.3), φ compresión con estribos 0.65
(C.9.3.2.2), β1 por C.10.2.7.3. `UMBRAL_CD = 0.895` (`Funciones/Funciones_00_Varias.vb:28`) —
**no 0.90 exacto**: es "0.90 tras redondear a 2 cifras". El contrato dice 0.90; decidir (§10).

### 3.1 Zapata aislada

Punto de entrada: `Funciones_Zapatas.EvaluarZapata(z, P, Mx, My, Op_Comb, usarPeso, N)`
(`Funciones/Funciones_Zapatas.vb:12-146`), llamado por `ZapataService.CalcularZapata`
(`Funciones/ZapataService.vb:1374-1392`) para cada combinación: primero estáticas, luego dinámicas.

Notación: `L1 = L_b` (X), `L2 = L_h` (Y), `A = L1·L2`, `b, h` pedestal (b en X, h en Y), `d = e − rec`.

**Paso 0 — Cargas de servicio vs mayoradas.**
- [ARCO] P, Mx, My son reacciones **de servicio** (el usuario elige qué combos de ETABS son
  "estáticas" y "dinámicas"). Para suelo y excentricidad se usan tal cual. Para punzonamiento,
  cortante y flexión se multiplican por `FD = 1.5` (default del parámetro opcional en
  `Funciones_Zapatas.vb:259,306,392`; `EvaluarZapata` no lo pasa, así que **siempre 1.5**, también en
  combinaciones sísmicas). **[EMPRESA]**.
- [NSR-10] C.15.2.2: área de la base con fuerzas **no mayoradas** y q_adm (H.4). C.15.2.1 / B.2.4:
  diseño estructural con fuerzas **mayoradas**. Un FD único es una simplificación; lo normativo es
  usar las reacciones de las combinaciones B.2.4 (ETABS ya las tiene).
- ⚠ `FD_E`/`FD_D` se capturan en la UI (`Form_07_Pag_Zapatas.vb:908-909`) y se copian entre
  patrón e hijas (`ZapataService.vb:892-893`) pero **no llegan al cálculo**. Incluso
  `ZapataCalculoTests.vb:195` fija `FD_E = 1.4, FD_D = 1.0` sin efecto.

**Paso 1 — Peso estabilizante (opcional, solo suelo y excentricidad).**
`ZapataService.CalcularPesosEstabilizantes` (`ZapataService.vb:742-760`):
```
h_sobre   = max(0, Df − e)
W_zapata  = L1·L2·e·γc
W_pedestal= b·h·h_sobre·γc
W_suelo   = (L1·L2 − b·h)·h_sobre·γs
P_ef = P + ΣW   (si UsarPesoEstabilizante)        Funciones_Zapatas.vb:36-38
```
Punzonamiento, cortante y flexión usan el P "reactivo" sin pesos (`Funciones_Zapatas.vb:25-29`): correcto,
porque el peso propio uniforme no genera cortante/flexión neta en la zapata.
⚠ Con el peso **desactivado** (default) la presión de contacto se compara contra q_adm **sin** el
peso propio de zapata + relleno: no conservador si q_adm es bruta (ver §10).

**Paso 2 — Presión de contacto (flexión biaxial, hipótesis de contacto total).**
`VerificarCapacidadSuelo` (`Funciones_Zapatas.vb:149-183`):
```
q(±,±) = P/A ± 6·Mx/(L1·L2²) ± 6·My/(L2·L1²)           [kPa]
g1 = + +, g2 = − +, g3 = − −, g4 = + −   (signo de Mx, signo de My)   :167-170
qMax = max(g1..g4) ; qMin = min(g1..g4)
Cumple ⇔ 0.9·qMax ≤ q_adm  y  qMin ≥ 0                                  :179
q_adm = qAdm_Est o qAdm_Din según la lista de la combinación              :46-49
```
- La fórmula lineal solo vale si toda la base está en compresión (núcleo central **rómbico**:
  `|ex|/L1 + |ey|/L2 ≤ 1/6`). ARCO no implementa contacto parcial: si qMin < 0 simplemente falla.
- `0.9·qMax ≤ q_adm` ⇔ `q_adm/qMax ≥ 0.9`: el umbral C/D se aplica a la presión → **admite
  sobrepasar q_adm hasta 11 %**. **[EMPRESA]**, no normativo (q_adm ya incluye el FS de H.4).
- ⚠ En `ZapataService.FactoresPorCombinacion` (`:1089-1090`) la C/D de suelo es solo `q_adm/qMax`:
  **ignora qMin < 0**, así que la planta/resumen puede mostrar "cumple" con tracción bajo la zapata,
  mientras `EvaluarZapata.CumpleCapacidad` dice "no cumple".
- `ResumenCalculoZapata.CumpleSueloEst/Din` usa `<` estricto y 0.9 literal (`ZapataService.vb:1288-1297`),
  `CumpleFlexion` usa `F_Momento > 0.9` (`:1298-1302`) — no `UMBRAL_CD` (contradice la regla de CLAUDE.md).

**Paso 3 — Excentricidad.** `VerificacionExcentricidad` (`Funciones_Zapatas.vb:194-252`):
```
ey = Mx/P ; ex = My/P                       (P = P_ef)
estático:  |ex| ≤ L1/6 , |ey| ≤ L2/6
dinámico:  |ex| ≤ L1/N , |ey| ≤ L2/N       N = 4 por defecto (proyecto), :229-233
C/D_exc = min(Lim_x/|ex|, Lim_y/|ey|)       ZapataService.vb:1092-1103
```
**[EMPRESA]** (análogo a NSR-10 Tabla H.6.9-1 para muros: e ≤ B/6 estático, ≤ B/4 sismo,
confirmado). ⚠ Incoherencia: en dinámico se admite `e` hasta L/4 pero el Paso 2 exige
`qMin ≥ 0`, que solo se cumple con `e ≤ L/6` → la relajación L/N **nunca** puede hacer cumplir la
revisión global (`CumpleGeneral`, `:137-142`). Además el chequeo es por eje (rectángulo), no el rombo
del núcleo biaxial.

**Paso 4 — Punzonamiento (cortante en dos direcciones).** `VerificarPunzonamiento` (`:255-299`) y
`ZapataService.CapacidadPunzonamiento` (`ZapataService.vb:74-92`).
```
Presión en las 4 esquinas del perímetro crítico (a d/2 de la cara):
g5..g8 = P/A ± 6·Mx·(h+d)/(L1·L2³) ± 6·My·(b+d)/(L2·L1³)          :273-276
q_prom = (g5+g6+g7+g8)/4          (= P/A siempre: los términos de momento se cancelan)
Vu = (P − q_prom·(b+d)·(h+d)) · FD                                 :281
b0 [ZapataService.PerimetroCritico :46-66]:
   Central    2(b+h) + 4d                (cerrado)
   Medianera  (h+d) + 2(b + d/2)         (3 lados; el borde libre es paralelo a h)
   Esquinera  (b + d/2) + (h + d/2)      (2 lados)
αs = 40 / 30 / 20                                                   :24-30
β = max(b,h)/min(b,h)
φVc1 = 0.75·0.17·(1+2/β)·√fc·b0·d·1000     [kN]   C.11.11.2.1(a)
φVc2 = 0.75·0.083·(αs·d/b0 + 2)·√fc·b0·d·1000      C.11.11.2.1(b)
φVc3 = 0.75·0.33·√fc·b0·d·1000                       C.11.11.2.1(c)
φVc  = min(φVc1, φVc2, φVc3) ;   Cumple ⇔ |Vu| ≤ φVc   (:295, sin el 0.9)
```
- [NSR-10] C.11.11.1.2 (b0 a d/2), C.11.11.2.1 (λ = 1 implícito), C.15.5.1.
- ⚠ Para medianera/esquinera el área descontada sigue siendo `(b+d)(h+d)` (:281), no la del perímetro
  abierto (`(b+d/2)(h+d)` medianera, `(b+d/2)(h+d/2)` esquinera). Error del lado conservador pequeño,
  pero inconsistente con b0.
- ⚠ **No se considera transferencia de momento por excentricidad del cortante** (C.11.11.7.1–7.2,
  γv = 1 − γf, γf = 1/(1 + (2/3)√(b1/b2))). Como q_prom = P/A, el momento **no afecta** Vu.
  En zapatas medianeras/esquineras (momento grande) esto es **no conservador**.
- ⚠ El check de punzonamiento **no** usa el umbral 0.9 pero `FactoresPorCombinacion` sí (C/D ≥ 0.895
  cumple en el resumen) → dos veredictos distintos para la misma zapata.
- Clasificación automática del tipo de apoyo: `ZapataService.AnalizarMalla` / `ClasificarApoyos`
  (`:348`, `:618-735`), "lados libres" en el marco de la malla. Documentado en CLAUDE.md de ARCO; es
  heurística de UI, no metodología normativa — se recomienda portar solo la clasificación manual al
  motor y dejar la heurística como servicio aparte.

**Paso 5 — Cortante en una dirección.** `VerificarCortante` (`:302-386`).
Sección crítica a `d` de la cara del pedestal (C.11.1.3.1, C.15.5.2). Para cada uno de los 4 voladizos se
promedian las presiones en las 4 esquinas del trapecio cargado (2 de borde + 2 en la sección crítica):
```
Lado 1 (+X): esquinas g1, g2 (borde) y gf, ga (en x = b/2 + d):
   gf/ga = P/A ∓ 6Mx/(L1·L2²) + 12·My·(b/2+d)/(L2·L1³)            :337-338
   Vu1 = prom(g1,g2,gf,ga) · L2 · (L1/2 − b/2 − d) · FD             :342
Lado 3 (−X): análogo con g3,g4,gk,gg                                :354-360
Lados 2/4 (±Y): análogo con (h/2 + d) y ancho L1                    :345-351, :363-368
φVc_L1 = 0.75·0.17·√fc·L1·d·1000  (resiste Vu2, Vu4)               :370
φVc_L2 = 0.75·0.17·√fc·L2·d·1000  (resiste Vu1, Vu3)               :371
Cumple ⇔ 0.9·Vu ≤ φVc                                               :373-376
```
- [NSR-10] C.11.2.1.1: `Vc = 0.17·λ·√fc·bw·d`. Correcto. El promedio de 4 esquinas = presión media
  exacta del trapecio (distribución lineal), así que Vu es exacto bajo contacto total.
- Si `L/2 − b/2 − d ≤ 0` Vu sale ≤ 0 (no aplica) — correcto.

**Paso 6 — Flexión.** `VerificarFlexion` (`:388-498`). Sección crítica en la cara del pedestal (C.15.4.2).
```
Lo1 = (L1 − b)/2 ; Lo2 = (L2 − h)/2                                  :418-419
Lado 1: q en el borde g1,g2 y en la cara ga,gf (x = b/2)
   R  = prom(g1,g2,gf,ga) · Lo1 · L2                                  :430
   x1 = Lo1·(ga + 2g1)/(3(ga+g1)) ; x2 = Lo1·(gf + 2g2)/(3(gf+g2))     (centroide del trapecio medido desde la cara)
   Mu1 = R · prom(x1,x2)                                              :431-434
Mu_L1 = max(Mu1, Mu3)·FD ; Mu_L2 = max(Mu2, Mu4)·FD                   :479-482
ρ_req = 0.85·fc/fy · [1 − √(1 − 2·Mu/(0.9·0.85·fc·1000·bw·hd²))]
   con bw = L2 para L1, bw = L1 para L2  y  hd = h − 0.075  ← h = LADO DEL PEDESTAL   :414, :480-483
ρ_col  = As(barras L1)/(L_h·d) ; As(barras L2)/(L_b·d)             ZapataService.vb:1243-1248
Cumple ⇔ 0.9·ρ_req ≤ ρ_col ;  C/D = ρ_col/ρ_req                    :486-487 ; ZapataService.vb:1115-1117
```
- ⚠ **Peralte de flexión `hd = h_pedestal − 0.075`** en vez de `d = e − rec` de la zapata. CLAUDE.md de
  ARCO: "No tocar … El ingeniero lo confirmó como intencional (2026-11-28)". Aun así: (a) dimensionalmente
  no tiene relación con la zapata (un pedestal de 0.40 da hd = 0.325 aunque la zapata tenga e = 0.80);
  (b) es **inconsistente** con ρ_col, que se divide por `d` de la zapata — se compara ρ_req(hd) contra
  ρ_col(d). Ver caso Z-A (§7): ρ_req = 0.00222 con hd vs 0.00128 con d. **Pregunta crítica §10.**
- ⚠ Si el radicando es negativo (sección insuficiente) `Rho = NaN`; `EvaluarZapata` lo marca no cumple
  pero `FactoresPorCombinacion` (`:1116-1117`, `If res.Rho_1 > 0`) lo **ignora** → el resumen puede
  decir "cumple".
- ⚠ Si ρ_col = 0 (sin refuerzo) la C/D es 0 y `FactoresCombinacion.Peor` (`ZapataService.vb:1026-1034`)
  **descarta los ceros** ("no aplica") → zapata sin acero no falla en el resumen/planta.
- No hay ρ_min ni s_max (C.15.4 → C.10.5.4 / C.7.12: 0.0018·b·h con fy = 420; s ≤ min(3h, 450 mm)),
  ni distribución en banda (C.15.4.4.2: `As_banda/As_total = 2/(β+1)`, β = lado largo/corto).
- No hay longitud de desarrollo (C.15.6, C.12.2, C.12.5) ni altura mínima (C.15.7: d ≥ 150 mm), ni
  transferencia en la base del pedestal (C.15.8, C.10.14: aplastamiento, dovelas ≥ 0.005·Ag).

**Paso 7 — Resumen / C/D gobernante.** `ZapataService.FactoresPorCombinacion` (`:1067-1127`):
5 relaciones por combinación (suelo, excentricidad, punzonamiento, cortante, flexión); `Resumir`
(`:1132-1149`) toma la peor sobre todas las combinaciones; cumple si `≥ UMBRAL_CD`.

### 3.1.1 Matriz de requisitos por nivel de disipación (zapata aislada)

Regla 6 del contrato: DES, DMO y DMI son de primera clase. Implementado en
`engine/design/footing/levels.py` con una rama explícita por nivel (sin atajos "DES o no-DES").
Base: NSR-10 C.21.12 (cimentaciones; **rige solo DES**, C.21.12.1.1 — confirmado contra el texto
oficial 2026-12), C.15.8 (transferencia columna-zapata), C.12 (desarrollo y empalmes), C.21.3.5.3
(empalmes de columnas DMO).
"No varía" = el requisito es idéntico en los tres niveles y se implementa una sola vez.

| # | Requisito | DES | DMO | DMI | Id(s) |
|---|---|---|---|---|---|
| N1 | Anclaje de las barras de la columna en la zapata | Desarrolladas **a tracción** en la interfaz; si requieren gancho, 90° cerca del fondo con el extremo libre hacia el centro de la columna (C.21.12.2.1, C.21.12.2.2); ldh por C.12.5 | Igual que DES como **criterio [EMPRESA] conservador**: C.21.12.2.1–2 rige solo DES (C.21.12.1.1); la norma en DMO solo exige C.15.8 | Solo dovelas a compresión: ldc recto (C.15.8.2, C.12.3; los ganchos no cuentan a compresión, C.12.5.5) | `FTG-COL-LDH` (DES/DMO), `FTG-DOWEL-LD` (todos; ldc reducido por C.12.3.3(a) con el área de transferencia a compresión de C.15.8, igual en los tres niveles) |
| N2 | Área de dovelas | max(0.005·Ag, exceso de aplastamiento, tracción) **y ≥ As de la columna** (todas las barras de la columna continúan, C.21.12.2.1) | Igual que DES como criterio [EMPRESA] conservador (C.21.12.2.1 rige solo DES) | max(0.005·Ag (C.15.8.2.1), (Pu − φBn)/(φfy) (C.15.8.1.2(a)), tracción \|Pu,min\|/(0.9fy) (C.15.8.1.2(b); C.15.8.1.3 es la transmisión de momentos → C.12.17)) | `FTG-DOWEL` |
| N3 | Empalme dovela–barra de columna: proyección de la dovela sobre la zapata ≥ longitud requerida (disponible = `Dowels.projection_mm`; la dovela total = h − rec − db,x − db,y + gancho 12db + proyección) | Traslapo **no en la base**: solo en la mitad central de la columna, a tracción (C.21.6.3.2) ⇒ proyección ≥ Lu/4 + 1.3·ld (clase B, C.12.15.1); sin Lu (`Column.clear_height_m`) no cumple | **Igual que DES** por C.21.3.5.3 (columnas DMO: "empalmes por traslapo … únicamente en la mitad central", a tracción) ⇒ Lu/4 + 1.3·ld; sin Lu no cumple. *Corregido 2026-12: antes 1.3·ld sobre la zapata.* | Según la demanda: si en todas las combinaciones mayoradas Pu > 0 y 6\|ex\|/cx + 6\|ey\|/cy ≤ 1 (barras a compresión) ⇒ compresión C.12.16.1; si no ⇒ tracción clase B (C.12.17.2) | `FTG-SPLICE`; design() propone la proyección (múltiplo de 50 mm) |
| N4 | Confinamiento de las barras de la columna dentro de la zapata (`FootingReinforcement.col_ties`) | Si el borde de la columna está a menos de h/2 del borde de la zapata: estribos con Ash ≥ max(0.3(Ag/Ach − 1), 0.09)·s·bc·f'c/fyt (C.21.6.4.4), s ≤ min(b/4, 6db, so) (C.21.6.4.3), extendidos min(h, ld) dentro de la zapata (C.21.12.2.3); design() propone #3 (#4 para barras #11+, C.7.10.5.1) | No exigido (C.21.12.2.3 rige solo DES, C.21.12.1.1) | No exigido | `FTG-CONF-AREA-X/Y`, `FTG-CONF-S`, `FTG-CONF-EXT` (solo DES cuando aplica) |
| N5 | Refuerzo superior por levantamiento (Pu < 0) | Flexión negativa calculada **y** As ≥ mínimo de C.10.5 (C.21.12.2.4) | Solo la flexión negativa calculada (C.15.4.1) | Solo la flexión negativa calculada (C.15.4.1) | `FTG-UPLIFT`, `FTG-FLEX-TOP-X/Y`, `FTG-ASMIN-TOP-X/Y` (DES) |
| N6 | Refuerzo mínimo de la parrilla inferior y s_max | **No varía**: C.10.5.4 → C.7.12.2.1 (0.0018·b·h), s ≤ min(3h, 450) | No varía | No varía | `FTG-ASMIN-*`, `FTG-SMAX-*` |
| N7 | Combinaciones sísmicas / Ω₀ | **No varía**: B.2.4 con E = Fs/R; para los elementos de cimentación A.3.7.2(a) remite a A.3.7.1 (fuerzas reducidas E con el R de la estructura) y Ω₀ solo se usa cuando el material lo exige (A.3.3.9, ec. A.3.3-2); el Título C no lo exige para zapatas ⇒ sin Ω₀. Las acciones por capacidad de A.3.7.2(a)(1)-(3) son evaluación particular opcional | No varía | No varía | entrada `factored_combos` |
| N8 | φ de cortante (punzonamiento / una dirección) | **No varía**: 0.75 (C.9.3.2.3); C.9.3.4(a) (φ = 0.60) es para muros, columnas y diafragmas, no zapatas | No varía | No varía | `FTG-PUNCH`, `FTG-V1-*` |
| N9 | Vigas de amarre (otro módulo; aquí solo se reporta) | Requeridas en dos direcciones (C.21.12.3, C.15.13); fuerza axial por C.15.13.1(a) → A.3.6.4.2: T ≥ 0.25·Aa·P del elemento más cargado (aquí con el Pu mayorado de esta zapata) | Requeridas (A.3.6.4.2, C.15.13; misma T) | Requeridas también en DMI y en amenaza sísmica baja: A.3.6.4.2 no distingue zona (a diferencia de A.3.6.12 y A.3.6.13); C.15.13.3.1 ln/40; misma T | `LevelDetail.tie_beam*` |
| N10 | Presión admisible y contacto mínimo bajo sismo | **No varía**: q_adm sísmica del estudio (H.4); contacto ≥ 0.75 en servicio sísmico [EMPRESA] — es geotecnia, no depende de la disipación | No varía | No varía | `FTG-BRG`, `FTG-CONTACT` |
| N11 | Peralte mínimo | **No varía** en la norma (C.15.7: d ≥ 150 mm); en la práctica DES/DMO exigen más h por N1 (ldh de la barra de la columna) | No varía | No varía | `FTG-DMIN` |

### 3.2 Viga de fundación / amarre

`VigaFundacionService.CalcularViga` (`Formularios/08_VigasFundacion/VigaFundacionService.vb:12-93`).

**Paso 1 — Demanda.**
```
Pu = 0.25 · Aa · P_columna        Form_08_VigasFundacion.vb:550 ; cVigasFundacion.vb:38
```
[NSR-10] C.15.13.1(a) remite a A.3.6.4.2 para la fuerza axial sísmica de las vigas de amarre (tracción o
compresión ≥ 0.25·Aa veces la «carga vertical total» del elemento más cargado de los que interconecta,
además de las fuerzas de la superestructura; verificado 2026-12-14). El numeral no dice si esa carga es
mayorada: CivilCode usa la **mayorada** (cota superior; la fuerza es de nivel de resistencia, A.3.6.2)
como interpretación conservadora, y `TieForce.factor` no puede bajar de 0.25. ARCO no exige que P sea mayorada
(campo "P_max (kN)").

**Paso 2 — Capacidad axial (diagrama de interacción, M = 0).**
Barras sup/inf en dos filas a `±(H/2 − rec)`, repartidas en `B − 2·rec` (`:22-45`).
`Funcion_Diagrama_Interaccion(B, H, barras, fc, fy, Es=200000, ángulo 0)`
(`Funciones/Diagrama_Interaccion_Rectangular.vb:311+`):
```
P0      = 0.85·fc·(Ag − Ast)·1000 + fy·Ast·1000                   :354
φPn_max = 0.65 · 0.80 · P0                (C.10.3.6.2)            :355-356
φPn_min = −0.90 · fy · Ast                (tracción pura)         :360
CD_comp = φPn_max / Pu ; CD_trac = |φPn_min| / Pu                VigaFundacionService.vb:57-63
(Pu ≤ 0.1 kN → 9.99 ambos)
```

**Paso 3 — Requisitos de detallado.**
```
Dim:      max(B,H) ≥ L/20                         :70-73     [NSR-10 C.15.13.3.1: L/20 DES, L/30 DMO, L/40 DMI]
Cuantía:  ρ_cara = As_cara/(B·(H − rec)) ≥ 0.0033 para la cara más débil   :76-81   [≈ 1.4/fy; ver §6]
Estribos: s ≤ min(min(B,H)/2, 0.30 m)             :84-86     [C.15.13.4 (todos los niveles); C.21.12.3.2 (DES)]
Cumple = CD_comp ≥ UMBRAL_CD ∧ CD_trac ≥ UMBRAL_CD ∧ Dim ∧ Cuantía ∧ Estribos   :89-91
```
- No hay pandeo (la viga en compresión con L/r grande; la norma lo cubre implícitamente con L/20),
  ni flexión, ni cortante. Si la viga de amarre además **equilibra momento de una zapata medianera**
  o recibe muros de mampostería, ARCO no lo modela (ver §10).

### 3.2.1 Matriz de requisitos por nivel de disipación (viga de fundación / amarre)

Implementado en `engine/design/grade_beam/levels.py` (una entrada explícita por nivel) y aplicado en
`checks.py` / `designer.py`. Base: NSR-10 C.15.13 (vigas de amarre; **los tres niveles**, C.15.13.3.1 da ln/20, /30, /40),
C.21.12.3 (vigas de fundación, **solo DES**, C.21.12.1.1), C.7.10.5 (amarres de elementos a
compresión), C.11, C.12. "No varía" = idéntico en los tres niveles, implementado una sola vez.

| # | Requisito | DES | DMO | DMI | Id(s) |
|---|---|---|---|---|---|
| G1 | Fuerza de amarre (tracción y compresión) | T = 0.25·Aa·Pu,máx de las columnas conectadas (C.15.13.1(a) → A.3.6.4.2; factor ≥ 0.25); Pu **mayorada** (interpretación conservadora: el numeral dice «carga vertical total»); Aa adimensional (A.2.2) | Igual (C.15.13.1(a) → A.3.6.4.2) | Igual: A.3.6.4.2 rige en toda zona de amenaza, también la baja | `GB-AX-T`, `GB-AX-C` |
| G2 | Dimensión mayor de la sección | ≥ ln/20 (C.15.13.3.1) | ≥ ln/30 (C.15.13.3.1) | ≥ ln/40 (C.15.13.3.1) | `GB-DIM` |
| G3 | Dimensión menor | ≥ min(ln/20, 450 mm) (C.21.12.3.2) — ARCO usaba max(B,H) | No exigida | No exigida | `GB-DIM-MIN` (solo DES) |
| G4 | Estribos cerrados en toda la longitud | s ≤ min(bmin/2, 300) (C.15.13.4, C.21.12.3.2) + C.7.10.5.2 + C.11.4.5; gancho sísmico 135° | s ≤ min(bmin/2, 300) (C.15.13.4) + C.7.10.5.2 + C.11.4.5; gancho 135° (sísmico solo si recibe flexión de columnas, C.15.13.4 → C.21.3.4) | s ≤ min(bmin/2, 300) (C.15.13.4, no distingue nivel) + C.7.10.5.2 + C.11.4.5; gancho estándar 135°. *Corregido 2026-12: antes DMI sin el límite bmin/2–300.* | `GB-STIR`, `GB-AVMIN` |
| G5 | Continuidad y anclaje del longitudinal | Continuo y desarrollado a tracción en/más allá de la columna o anclado en la zapata (C.21.12.3.1, C.15.13.2) | Continuo, capaz de desarrollar fy por anclaje en la columna exterior del vano final (C.15.13.2) | ídem (C.15.13.2) | `GB-LD` (si se da la longitud disponible) |
| G6 | Cuantía mínima por cara | **No varía**: C.10.5.1 en cada cara (la demanda alterna de signo); override `company['rho_face_min']` (ARCO 0.0033 [EMPRESA]) | No varía | No varía | `GB-RHO-TOP/BOT` |
| G7 | Flexión desde columnas del sistema sísmico | C.21.12.3.3 ⇒ diseñar como viga DES (C.21.5) con el módulo `beam` (advertencia) | C.15.13.4 → requisitos DMO de vigas (C.21.3.4) ⇒ módulo `beam` | C.9/C.10: se verifica aquí | advertencia `part_of_frame` |
| G8 | φ de cortante | **No varía**: 0.75 (C.9.3.2.3); Vc con Nu (C.11.2.1.2 / C.11.2.2.3, la tracción T reduce Vc) | No varía | No varía | `GB-V` |
| G9 | Traslapos | **No varía**: tracción clase B (C.12.15.1), reportado | No varía | No varía | `GradeBeamDesign.lap_splice_mm` |
| G10 | Simultaneidad | **No varía**: T (±) se suma a las combinaciones **sísmicas**; el asentamiento (1.2·T de B.2.4-2; T incluye asentamiento diferencial, B.2.2) solo a las gravitacionales (B.2.4-5/-7 no traen T) | No varía | No varía | `GB-PM`, `GB-V` |

Demandas (todas explícitas, nunca supuestas): fuerza de amarre; **viga de enlace** de zapata medianera
(`StrapAction`: c1, B1, cargas mayoradas P y M de la columna exterior por combinación) con
`R1 = (P1·L + M1)/(L − e)`, `ΔP = R1 − P1` (alivio de la zapata interior), M(x)/V(x) con la reacción
repartida sobre B1 y M(L) = 0; **asentamiento diferencial** Δ (M = 6EcIeΔ/L², Ie = 0.35Ig); fuerzas de
análisis por estación (interpoladas). `design()` propone b × h (G2/G3, +50 mm hasta que el refuerzo
quepa), barras sup/inf **asimétricas** de menor área con C/D ≥ 1.0 en P-M, y estribos de 2 ramas #3/#4
con la mayor separación múltiplo de 25 mm.

### 3.3 Muro de contención en voladizo

Entrada: `MuroContencionService.AnalizarMuro` (`Formularios/12_MurosContencion/MuroContencionService.vb:31-63`).
Ejes: X desde el pie (lado aire) hacia el talón; momentos respecto al pie.

**3.3.1 Coeficientes** (`:68-136`), con φ, δ en radianes:
```
Rankine:  Ka = tan²(45° − φ/2) ; Kp = tan²(45° + φ/2)                           :80-83
Coulomb (α=β=0):
  Ka = cos²φ / { cosδ · [1 + √(sin(φ+δ)·sinφ / cosδ)]² }                        :101-112
  Kp = cos²φ / { cosδ · [1 − √(sin(φ+δ)·sinφ / cosδ)]² }                        :114-122
Mononobe-Okabe (α=β=0):  θ = atan(kh/(1 − kv))
  Kae = cos²(φ−θ) / { cosθ·cos(δ+θ)·[1 + √(sin(φ+δ)·sin(φ−θ)/cos(δ+θ))]² }      :124-136
  (φ − θ ≤ 0 → Kae = 1.0 "licuación teórica")
Manual: Ka, Kp del usuario (si CalcularKsAutomatico = False)                     :75-77
```
- ⚠ M-O usa siempre `δ = Suelo.Delta` (`:71,97`) aunque la teoría estática sea Rankine (δ = 0) →
  ΔPae se calcula con un Kae (δ=20°) y un Pa (δ=0) incoherentes.
- ⚠ Coulomb pasivo con δ > 0 sobreestima mucho Kp (φ=30°, δ=20° → Kp = 6.1 vs 3.0 Rankine) y ese
  Ep entra **completo** al deslizamiento.

**3.3.2 Empujes** (`CalcularEmpujes`, `:141-187`), por metro:
```
Pa    = ½·γ·H²·Ka           (sobre toda la altura H, plano virtual en x = B)   :153
EaH   = Pa·cosδ_ef ; EaV = Pa·sinδ_ef   (δ_ef = 0 en Rankine, :845-848) ; brazo H/3
Esc   = Ka·γ·Heq·H , brazo H/2                                               :160-166
   Heq: Vial → AASHTO LRFD Tabla 3.11.6.4-2 (interpolada, :215-221); Residencial → Heq manual o q/γ (:195-206)
ΔPae  = max(0, ½·γ·H²·(1 − kv)·Kae − Pa) , brazo 0.6·H (Seed & Whitman)     :169-176
Ep    = ½·γ·hp²·Kp ,  hp = h1 (+ H_LL si hay llave), brazo hp/3            :179-184
```
- ⚠ Ep usa γ del **relleno**, no `GammaCimentacion`, y solo la profundidad h1 (+llave), aunque `Df` sea mayor.
- No hay **presión de agua** (módulo 12 asume relleno drenado; el módulo 13 sí la tiene).
- No hay **fuerza inercial del muro** (kh·W_muro + kh·W_suelo sobre el talón) en el caso sísmico.

**3.3.3 Pesos estabilizantes** (`CalcularPesos`, `:226-386`):
```
Zapata        B·h1·γc ,            x = B/2
Vástago       rectángulo e2·h2 (x = b1+e1−e2/2) + triángulo ½(e1−e2)·h2 (x = b1 + 2(e1−e2)/3)
Relleno       (B − b1 − e1)·h2·γ , x = b1+e1 + talón/2
Sobrecarga    talón·γ·Heq (como peso RESISTENTE)                     :317-332
Suelo pie     (b1 − e1/2)·(Df − h1)·γf , x = (b1 − e1/2)/2          :334-349
Llave         B_LL·H_LL·γc , x = b1 + e1/2
EaV           como "cuerpo" con x = B                               :365-383
```
- ⚠ La sobrecarga viva sobre el talón cuenta como **resistente** en volcamiento y deslizamiento. Práctica
  usual (y AASHTO 11.6.3) es no contarla como estabilizante. No conservador.
- ⚠ "Suelo sobre pie" usa `b1 − e1/2` (convención vieja: b1 = eje del vástago) mientras zapata/vástago/
  talón usan b1 = cara frontal (ver §8.3 B-M1).

**3.3.4 Estabilidad externa** (`ChequearCaso`, `:391-462`) con cargas **de servicio**:
```
W = Σ pesos ; MR = Σ W_i·x_i
FH = EaH (+ Esc) (+ ΔPae si sismo) ; MV = EaH·H/3 (+ Esc·H/2) (+ ΔPae·0.6H)
FS_vol = MR/MV
μ = MuBase o tan(2φ/3) ;  FS_des = (W·μ + Ep)/FH        (cohesión de base ignorada)
x̄ = (MR − MV)/W ; e = B/2 − x̄
|e| ≤ B/6:  q = W/B·(1 ± 6|e|/B)
|e| > B/6:  q_max = 2W/(3(B/2 − |e|)) , q_min = 0        (Meyerhof triangular)
Admisibles (AdmisiblesEstabilidad :771-793):
                 FS_vol  FS_des  e_adm
  Residencial E   3.0     1.6    B/6
  Residencial S   2.0     1.05   B/6
  Vial  E         1.0     1.5    B/3
  Vial  S         1.0     1.0    B/3
  q_adm = CapacidadPortante (igual en estático y sismo)
C/D:  FS/FS_adm ; e_adm/|e| ; q_adm/q_max   ≥ UMBRAL_CD      MuroContencion.vb:376-460 (ChequeoCaso)
```
- [NSR-10] Tabla H.6.9-1 (H.6.9, confirmada): deslizamiento 1.60 / 1.05; volcamiento M_R/M_A ≥ 3.0 / 2.0
  **y** e ≤ B/6 (estático) / **B/4** (sismo); capacidad portante según H.4. ARCO Residencial coincide salvo
  e_adm sísmico (usa B/6, conservador).
- ⚠ **El umbral 0.895 se aplica sobre FS/FS_adm**: FS_vol estático 2.69 "cumple" frente a 3.0 exigido
  (`MuroContencionTests.vb:258-266` lo fija: 2.76/3.0 = 0.92 cumple). Es una reducción del 10 % del FS
  normativo. **Pregunta crítica §10.**
- ⚠ Vial: estabilidad calculada con cargas **no** factorizadas pero comparada con FS_adm = 1.0 (concepto
  LRFD con cargas factorizadas). Mezcla de filosofías → muy no conservador para volcamiento.
- Los comentarios del enum (`MuroContencion.vb:24-25`: "FS volcamiento 2.0/1.5, deslizamiento 1.5/1.1")
  **no coinciden** con el código (3.0/2.0, 1.6/1.05).

**3.3.5 Factores de carga para el diseño interno** (`FactoresCarga`, `:801-811`):
```
                 EH    EV    LS    DC    EQ
Residencial E   1.60  1.20  1.60  1.20  0
Vial E          1.50  1.35  1.75  1.25  0
Sismo (ambas)   1.00  1.00  0.50  1.00  1.0
```
- [NSR-10] B.2.4.2 (confirmado): B.2.4-2 = 1.2(D+F+T) + 1.6(L+H) + 0.5(Lr ó G ó Le); sismo B.2.4-5 =
  1.2D + 1.0E + 1.0L (**sin H**) y B.2.4-7 = 0.9D + 1.0E + **1.6H**. ARCO sismo usa EH = 1.0 y DC/EV = 1.0 → ⚠ no corresponde a ninguna combinación B.2.4.

**3.3.6 Demandas por elemento** (envolvente max(estático, sísmico), `DisenarElementos :476-558`):
```
Vástago (sección en la base, d = e1 − rec):                        :561-592
   PaV = ½·γ·h2²·Ka·cosδ ;  Vu = PaV·EH (+Esc_v·LS) (+ΔPaeV·EQ)
   Mu = PaV·h2/3·EH (+Esc_v·h2/2·LS) (+ΔPaeV·0.6·h2·EQ)
Talón (voladizo desde la cara trasera, d = h1 − rec):              :595-623
   w_abajo = γ·h2·Lt·EV + γc·h1·Lt·DC + γ·Heq·Lt·LS
   w_arriba = q_prom_talón·Lt·EV       (q de servicio del Paso 3.3.4)
   Vu = max(w_abajo − w_arriba, 0) ; Mu = Vu·Lt/2
Puntera (d = h1 − rec):                                            :626-645
   Lp = b1 − e1/2  ⚠ ; Vu = max(q_prom_pie·Lp·EV − γc·h1·Lp·DC, 0) ; Mu = Vu·Lp/2
Llave (d = B_LL − rec):                                            :648-658
   Fp = ½·γ·H_LL²·Kp ; Vu = Fp·EH ; Mu = Fp·H_LL/3·EH
q_prom (PromedioPresionBajo :817-835): interpolación lineal de q_max (pie) a q_min (talón) sobre todo B.
```
- ⚠ La reacción del suelo es la presión **de servicio** × EV (1.2), no la presión producida por las cargas
  mayoradas (que incluyen EH × 1.6). Para el talón esto es no conservador cuando el empuje gobierna.
- ⚠ En distribución triangular (|e| > B/6) la interpolación sigue siendo sobre todo B, no sobre la longitud
  de contacto 3(B/2 − |e|) → presiones mal ubicadas.
- ⚠ `qCaraVast_desdeTalon` usa `(pieLargo + e1)/B` = `(b1 + e1/2)/B`, que no es la cara trasera
  (`b1 + e1`) en la convención actual.
- Mu del talón y de la puntera con carga uniforme equivalente (`Vu·L/2`) — aproximación aceptable
  si se usa la resultante; el brazo exacto del trapecio no se calcula.
- Cortante del vástago en la base (no a d) — conservador.

**3.3.7 Flexión y cortante de la sección** (`:675-723`), b = 1 m:
```
Rn = Mu/(0.9·b·d²) ; m = fy/(0.85fc) ; ρ = (1 − √(1 − 2·m·Rn/fy))/m            :690-711
ρ_min = max(1.4/fy, 0.25√fc/fy)   (C.10.5.1);  si ρ < ρ_min: ρ = min(1.33ρ, ρ_min)  (C.10.5.3)
   radicando < 0 → As = +∞ (sección insuficiente)
As_temp = 0.0018·b·h (fy ≥ 420) / 0.0020 (fy < 420)  total, "dos caras"  (C.7.12)   :718-723
φVc = 0.75·0.17·√fc·b·d·1000                                                        :682
C/D_flex = As_prov/As_req ; C/D_V = φVc/Vu ; C/D_temp = As_prov_t/As_req_t   (MuroContencion.vb:512-536)
CumpleTodo = flexión ∧ cortante (temperatura NO entra)                              (:556-560)
```
- [NSR-10] Para muros/losas de base, C.10.5.4 permite ρ_min = 0.0018 (temperatura) en vez de la de vigas;
  ARCO usa la de vigas con la regla 1.33 — [EMPRESA] conservador.
- ⚠ `AsProvTemperatura` (#4 c/20 = 645 mm²/m) se compara contra As_temp **total** (ambas caras), pero el
  comentario dice "por cara" (`MuroContencion.vb:509`) — ambigüedad de una cara vs dos.

**3.3.8 Propuesta de refuerzo** (`PropuestaRefuerzo :727-750`): prueba #4, #5, #6 en ese orden; separación
`s = floor(A_b·100/As_req / 2.5)·2.5` cm; descarta s < 7.5 cm; tope s = 20 cm. Temperatura #4 c/20 fijo.
⚠ Con `As_req = +∞` o muy grande ninguna barra sirve y queda el default "#5 c/20" con FactorFlexion < 1
(ok, falla), pero sin aviso explícito.

**3.3.9 Muro cortina (módulo 13, resumen).** `MuroCortinaService.vb`: viga continua vertical por tramos
(apoyos empotrado/simple/libre), carga `w(y) = Ka·γ·z (+ γ' bajo NF) + Ka·q + γw·(NF − y)`, factores
1.6 EH/LS (:23-24, :482-491); sismo = Ka·FactorSismico; diseño por tramo con `AreaAceroFlexion` y
`φVc = 0.75·0.17√fc·d` (:557). ⚠ Para un muro **arriostrado** por losas (no puede desplazarse) lo usual
es K0, no Ka (`CalcularKa :112-128`) — duda §10.

### 3.3.10 Matriz de requisitos por nivel de disipación (muro de contención en voladizo)

Implementado en `engine/design/retaining_wall/levels.py`. Un muro en voladizo independiente **no hace
parte del sistema de resistencia sísmica** (A.3, C.21.1.1): el sismo entra por kh/kv pseudo-estáticos
(H.6, sin dividir por R), no por la capacidad de disipación. Cada fila declara el requisito por nivel
de forma explícita aunque coincida; un muro de sótano / que soporta la edificación es **error de
entrada** (otro módulo).

| # | Requisito | DES | DMO | DMI | Id(s) |
|---|---|---|---|---|---|
| R1 | Caso sísmico | Obligatorio: `Seismic(kh, kv)` es dato (H.6.8 → H.5.2.5: kh ≤ amax, mínimos kh/amax de la Tabla H.5.2-1); sin él ⇒ error | Obligatorio (H.6.8) | Obligatorio: H.6.8 exige los empujes sísmicos según la zona de amenaza (A.2.3) sin exceptuar la baja; kh = 0 solo explícito (advertencia) | `RW-*-E` |
| R2 | Estabilidad | **No varía**: FS volcamiento 3.0 / 2.0, deslizamiento 1.6 / 1.05, \|e\| ≤ B/6 / B/4 (Tabla H.6.9-1), q ≤ q_adm (H.4) — comparación **exacta**, sin umbral C/D | No varía | No varía | `RW-OVT/SLD/ECC/BRG-S/E` |
| R3 | Combinaciones de diseño | **No varía**: B.2.4-2 (1.2D + 1.6L + 1.6H, con y sin L sobre el talón), B.2.4-5 **+ 1.6H por defecto** [EMPRESA] (NSR-10 literal: 1.2D + 1.0E + 1.0L, sin H; con y sin L sobre el talón), B.2.4-7 (0.9D + 1.0E + 1.6H; B.2.4.2.5 solo anula H si neutraliza E, y el empuje activo suma) — el caso sísmico con empuje estático lo cubre B.2.4-7. **[EMPRESA]** `company["rw_b245_gamma_H"]` = 1.6 por defecto (decisión del ingeniero 2026-12-14: el empuje estático siempre acompaña al incremento sísmico; práctica ASCE 7-10+); 0 = NSR-10 literal; E = ΔPae + inercias kh·W (+ kv) | No varía | No varía | `RW-ULT-BASE` y todos los `-M/-V` |
| R4 | φ de cortante | **No varía**: 0.75 (C.9.3.2.3); C.9.3.4(a) es para muros del sistema sísmico | No varía | No varía | `RW-STEM/HEEL/TOE/KEY-V` |
| R5 | Refuerzo mínimo | **No varía**: vástago C.14.3 (0.0012/0.0015 vertical total, cara libre ≥ ½; 0.0020/0.0025 horizontal); base C.10.5.4 → C.7.12.2.1 en la cara de tracción y temperatura longitudinal por cara | No varía | No varía | `RW-STEM-VMIN/VFRONT/HMIN`, `RW-BASE-ASMIN`, `RW-TEMP` |
| R6 | Anclaje del vástago en la base | **No varía**: gancho estándar 90° (C.12.5) sobre la parrilla inferior; ldh ≤ h_base − 75 − db | No varía | No varía | `RW-LDH` |
| R7 | Traslapo / corte de barras del vástago | **No varía**: traslapo clase B (C.12.15.1); corte de ½ barras con C.12.10.3 (max(d, 12db)), C.12.10.4 (ld) y C.12.10.5.1 (Vu ≤ ⅔φVn) | No varía | No varía | `RW-STEM-CUT*` |
| R8 | Alcance | Muro en voladizo independiente | Igual | Igual | `supports_building=True` ⇒ error |

Correcciones respecto a ARCO implementadas (§8.3): B-M1 (puntera = de la punta a la **cara** del vástago,
sin `b1 − e1/2`), B-M2 (FS exactos), B-M4 (KAE con el mismo δ y β de la teoría estática; M-O sin
solución ⇒ error en vez de Kae = 1), B-M5 (sobrecarga no estabilizante en volcamiento/deslizamiento, sí
en presión; pasivo Rankine con fracción `passive_fraction`, no Coulomb con δ), B-M6 (reacción del suelo
de las **mismas** cargas mayoradas, triangular sobre 3(B/2 − e)), B-M7 (combinaciones B.2.4 + inercia
del muro y del suelo sobre el talón; agua con γsat y subpresión lineal), B-M8 (adhesión solo si se da).
Caras de tracción: vástago en la cara del **suelo**, talón **arriba**, puntera **abajo** (las parrillas
superior e inferior corren todo B; si el signo se invierte se usa la otra parrilla). `design()`:
espesor del vástago por cortante sin estribos y ρ ≤ 0.5·ρ(εt = 0.005) [EMPRESA, `stem_rho_ratio`];
espesor de base desde ldh; planta de **menor B** (y menor concreto si conviene llave) con FS exactos;
barra/separación de menor As; ganchos en extremos libres si ld no cabe; corte de ½ barras del vástago.
Limitaciones: plano virtual vertical (α = 0), K0 solo con β = 0, sismo + nivel freático no implementado
(error), estabilidad global no verificada (geotecnista).

---

## 4. Tabla de verificaciones

C/D = capacidad/demanda (contrato). "ratio" cuando no es C/D. Límite = `UMBRAL_CD` salvo indicación.

### 4.1 Zapata aislada

| id | Artículo | Demanda | Capacidad | C/D o ratio | Límite | ARCO |
|---|---|---|---|---|---|---|
| `FTG-BRG` | H.4 / C.15.2.2 | q_max (servicio, por combo; P_ef si peso estab.) | q_adm (est./din.) | C/D = q_adm/q_max | ≥ UMBRAL_CD [EMPRESA]; normativo sería ≥ 1.0 | `Funciones_Zapatas.vb:149-183` |
| `FTG-TEN` | — [EMPRESA] | q_min | 0 | ratio `q_min ≥ 0` (bool) | qMin ≥ 0 | `:179` (y **ausente** en `FactoresPorCombinacion`) |
| `FTG-ECC-X/Y` | [EMPRESA] (≈ H.6.9-1) | \|e\| | L/6 (est.), L/N (din.) | C/D = Lim/\|e\| | ≥ UMBRAL_CD | `:194-252`; `ZapataService.vb:1092-1103` |
| `FTG-PUNCH` | C.11.11.2.1, C.15.5 | Vu = (P − q·A_in)·FD | φVc = min(a,b,c) con b0, αs por posición | C/D = φVc/\|Vu\| | ≥ UMBRAL_CD (resumen) / ≥ 1.0 (check) | `:255-299`; `ZapataService.vb:24-92` |
| `FTG-V1-X±` | C.11.2.1.1, C.15.5.2 | Vu1, Vu3 (a d de la cara) | 0.75·0.17√fc·L2·d | C/D | ≥ 0.9 | `:302-386` |
| `FTG-V1-Y±` | idem | Vu2, Vu4 | 0.75·0.17√fc·L1·d | C/D | ≥ 0.9 | idem |
| `FTG-FLEX-L1` | C.15.4.2, C.10.2 | ρ_req(Mu_L1, bw = L2, hd) | ρ_col (As_L1/(L_h·d)) | C/D = ρ_col/ρ_req | ≥ 0.9 | `:388-498`; `ZapataService.vb:1243-1248` |
| `FTG-FLEX-L2` | idem | ρ_req(Mu_L2, bw = L1, hd) | ρ_col (As_L2/(L_b·d)) | C/D | ≥ 0.9 | idem |
| `FTG-ASMIN` | C.15.4 → C.10.5.4, C.7.12 | 0.0018·b·h | As colocado | C/D | ≥ 1.0 | **falta** |
| `FTG-SMAX` | C.10.5.4 / C.7.6.5 | s | min(3h, 450 mm) | C/D | ≥ 1.0 | **falta** |
| `FTG-BAND` | C.15.4.4.2 | As_banda req = 2/(β+1)·As | As en banda | C/D | ≥ 1.0 | **falta** |
| `FTG-LD` | C.15.6, C.12.2/C.12.5 | ld (o ldh) | longitud disponible = Lo − rec | C/D | ≥ 1.0 | **falta** |
| `FTG-DMIN` | C.15.7 | 150 mm | d | ratio | d ≥ 150 mm | **falta** |
| `FTG-BEAR` | C.15.8.1, C.10.14 | Pu columna | φ·0.85·fc·A1·√(A2/A1) ≤ 2 | C/D | ≥ 1.0 | **falta** |
| `FTG-DOWEL` | C.15.8.2.1 | 0.005·Ag col | As dovelas | C/D | ≥ 1.0 | **falta** |
| `FTG-SLIDE` | H.4 (verificar) | ΣH | μ·P (+ pasivo) | C/D / FS | ≥ 1.5 (?) | **falta** (`mu` existe sin uso) |
| `FTG-PUNCH-M` | C.11.11.7 | vu con γv·Mu | φvc | C/D | ≥ 1.0 | **falta** |

### 4.2 Viga de fundación

| id | Artículo | Demanda | Capacidad | C/D | Límite | ARCO |
|---|---|---|---|---|---|---|
| `GB-AX-C` | C.15.13 (verif.), C.10.3.6.2 | Pu = 0.25·Aa·P | φPn,max = 0.52·P0 | C/D | ≥ UMBRAL_CD | `VigaFundacionService.vb:52-63` |
| `GB-AX-T` | idem | Pu | 0.9·fy·Ast | C/D | ≥ UMBRAL_CD | idem |
| `GB-DIM` | C.15.13 / C.21.12.3 (verif.) | L/20 (DES) | max(B,H) | ratio | ≥ 1.0 | `:70-73` (⚠ usa max, ver §8) |
| `GB-RHO` | ¿C.10.5.1? / [EMPRESA] | 0.0033 | ρ cara más débil | ratio | ≥ 1.0 | `:76-81` |
| `GB-STIR` | C.21.12.3 (verif.) | s | min(min(B,H)/2, 300 mm) | ratio | ≥ 1.0 | `:84-86` |
| `GB-PM` | C.10.3, C.15.13 | (Pu, Mu) | diagrama de interacción | C/D radial | ≥ UMBRAL_CD | **falta** (solo M = 0) |
| `GB-V` | C.11.2, C.21.5.4 si DES | Vu | φ(Vc + Vs) | C/D | ≥ UMBRAL_CD | **falta** |

### 4.3 Muro de contención

| id | Artículo | Demanda | Capacidad | C/D | Límite | ARCO |
|---|---|---|---|---|---|---|
| `RW-OVT-S/E` | H.6.9-1 (verif.) | FS_adm | FS = MR/MV | C/D = FS/FS_adm | ≥ UMBRAL_CD ⚠ (normativo ≥ 1.0) | `MuroContencionService.vb:418-421`; `MuroContencion.vb:376-460` ChequeoCaso |
| `RW-SLD-S/E` | H.6.9-1 | FS_adm | (Wμ + Ep)/FH | C/D | idem | `:423-429` |
| `RW-ECC-S/E` | H.6.9-1 | \|e\| | B/6 (Res.), B/3 (Vial) | C/D = e_adm/\|e\| | ≥ UMBRAL_CD | `:431-435` |
| `RW-BRG-S/E` | H.4 | q_max | q_adm | C/D | ≥ UMBRAL_CD | `:436-459` |
| `RW-STEM-M` | C.10.2/C.10.5 | As_req(Mu base) | As_prov | C/D | ≥ UMBRAL_CD | `:487-502`, `MuroContencion.vb:512-518` |
| `RW-STEM-V` | C.11.2.1.1 | Vu base | 0.75·0.17√fc·b·d | C/D | idem | `:682` |
| `RW-HEEL-M/V`, `RW-TOE-M/V`, `RW-KEY-M/V` | idem | ídem por elemento | ídem | C/D | idem | `:504-555` |
| `RW-TEMP` | C.7.12 | 0.0018·b·h | As_temp prov | C/D | idem (no entra en CumpleTodo) | `:679`, `:718-723` |
| `RW-LDH` | C.12.5 | ldh barras del vástago en la base | h1 − rec | C/D | ≥ 1.0 | **falta** |
| `RW-GLOBAL` | H.6.9-1 "estabilidad general" | — | — | FS | 1.5 / 1.05 | **falta** (geotecnista) |

---

## 5. Selección de refuerzo, detallado y despiece

### 5.1 Zapata
- [ARCO] No selecciona: la tabla trae barra y cantidad por dirección. `ArmarRefuerzoInferior`
  (`ZapataService.vb:1218-1231`) arma 2 `cRefuerzo` (L2 en L_b, L1 en L_h) con
  `s = (L − 2·rec)/n` — ⚠ debería ser `/(n − 1)` (n barras dejan n − 1 espacios; con rec al centroide
  la primera y última barra están a `rec` del borde). Fijado por test `ZapataCalculoTests.vb:166-167`.
- Solo malla inferior; la superior (`eTipoRefuerzo.Superior`) existe en el enum pero no se usa en el
  cálculo (útil si hay tracción en la cara superior por levantamiento — no revisado).
- Propuesta para CivilCode (no ARCO): por dirección,
  `As = max(As_req(Mu, b, d), 0.0018·b·h)` (C.10.5.4), elegir barra del catálogo con
  `s = floor((b − 2·cover − db)/(n−1))` redondeado a 25 mm, `s ≤ min(3h, 450 mm)`;
  en rectangulares β > 1: banda central de ancho = lado corto con `2/(β+1)` del As del lado corto
  (C.15.4.4.2); revisar `ld` recto disponible `Lo − cover ≥ ld` (C.12.2.2/C.12.2.3); si no, gancho
  estándar `ldh` (C.12.5) — despiece: barra recta o con gancho de 90° en ambos extremos.
- Dovelas columna-zapata: `As ≥ 0.005·Ag` (C.15.8.2.1), con `ldc` dentro de la zapata (C.12.3).

### 5.2 Viga de fundación
- [ARCO] Barras en 2 filas, reparto uniforme en `B − 2·rec` (`VigaFundacionService.vb:25-45`); estribos
  #3 ramas 2 c/0.15 por defecto (`cVigasFundacion.vb:47-49`).
- [NSR-10] refuerzo longitudinal **continuo** y anclado en las columnas/zapatas extremas (desarrollo a
  tracción completo, C.15.13.2 en todos los niveles; C.21.12.3.1 en DES); empalmes por traslapo clase B fuera de zonas de máxima
  demanda; estribos cerrados (gancho sísmico 135° en DES).
- Propuesta: simetría sup/inf (la fuerza alterna tracción/compresión), `As_total ≥ Pu/(0.9·fy)`,
  ρ por cara ≥ 0.0033 [EMPRESA].

### 5.3 Muro de contención
- [ARCO] Propuesta #4/#5/#6, s múltiplo de 2.5 cm entre 7.5 y 20 cm (`MuroContencionService.vb:727-750`);
  temperatura #4 c/20 fija; el usuario edita y `RecalcularAsProv` (`:756-766`) actualiza C/D.
- Faltan: corte de barras del vástago en altura (el Mu decrece con h³), anclaje con gancho de las barras
  del vástago en la losa (`ldh`), acero de la cara frontal del vástago, refuerzo superior del talón /
  inferior de la puntera (caras de tracción: **talón tracción arriba, puntera tracción abajo** — ARCO no
  dice en qué cara va cada As), llave anclada en la losa, juntas (contracción ~ cada 10 m, dilatación),
  drenes/lloraderos.

---

## 6. Criterios de empresa (no normativos)

| # | Criterio | Dónde | Comentario |
|---|---|---|---|
| E1 | `UMBRAL_CD = 0.895` para todo C/D (y FS/FS_adm, q_adm/q) | `Funciones_00_Varias.vb:28` | Aplicado a presiones y FS geotécnicos reduce en ~10 % márgenes que la norma da como mínimos. Contrato dice 0.90. |
| E2 | Factor único servicio→último `FD = 1.5` en zapatas, también en sismo | `Funciones_Zapatas.vb:259,306,392` | Alternativa normativa: reacciones de combos B.2.4. |
| E3 | Excentricidad en zapatas: L/6 estático, L/N dinámico (N = 4) | `Funciones_Zapatas.vb:222-233`; `cZapatas.vb:37` | Inspirado en H.6.9-1 (muros). |
| E4 | `qMin ≥ 0` obligatorio (no se admite contacto parcial) | `Funciones_Zapatas.vb:179` | Ver incoherencia con E3. |
| E5 | Peso estabilizante solo en suelo/excentricidad; Df = 1.5 m, γs = 18, γc = 24 por defecto | `ZapataService.vb:742-760`; `Form_07_Pag_Zapatas.vb:900-906` | |
| E6 | Peralte de flexión `hd = h_pedestal − 0.075` | `Funciones_Zapatas.vb:414` | "Confirmado intencional" en CLAUDE.md de ARCO; se pide re-confirmar (§10). |
| E7 | Tipo de apoyo por "lados libres"; 2 lados opuestos → esquinera | `ZapataService.vb:594-735` | Lado seguro. |
| E8 | Vigas de amarre: ρ ≥ 0.33 % por cara (≈ 1.4/420) | `VigaFundacionService.vb:76-81` | No encontré este valor en C.15.13; parece ρ_min de vigas a flexión. |
| E9 | Vigas de amarre: L/20 para cualquier capacidad de disipación | `:70-73` | Norma relaja a L/30, L/40 en DMO/DMI (C.15.13.3.1, confirmado). |
| E10 | Muros: ρ_min de vigas (1.4/fy) con regla 1.33 en vez de 0.0018 de losas | `MuroContencionService.vb:705-709` | Conservador. |
| E11 | Muros: μ = tan(2φ/3) si no se da | `:424-425` | Práctica usual. |
| E12 | Muros: e_adm sísmico B/6 (norma B/4) | `:778-779` | Conservador. |
| E13 | Muros: propuesta #4–#6, s ∈ [7.5, 20] cm múltiplo de 2.5; temperatura #4 c/20 | `:727-750` | |
| E14 | Muros: punto de aplicación de ΔPae a 0.6H | `:175` | Seed & Whitman; AASHTO actual admite 0.5H. |
| E15 | Muros "Vial": FS y factores tomados de la app interna "DesignPuentes" | `:773-775` | Sin referencia normativa en código. |
| E16 | Recubrimiento de zapatas 0.075 m **al centroide** del acero | `Form_07_Pag_Zapatas.vb:1083-1084` | C.7.7.1(a) pide 75 mm **libres** contra suelo → d real ≈ e − 75 − db/2 (− db en la capa superior). |

---

## 7. Casos de referencia para tests

Todos calculados replicando **exactamente** las fórmulas de ARCO (incluidos los defectos señalados),
con un script de verificación (Python) a partir de las ecuaciones de §3. Tolerancia sugerida 1 %.
Donde ARCO tiene un test propio se cita.

### 7.1 Zapata

**Z-PUNCH (de ARCO, `ARCO.Tests/ZapataServiceTests.vb:47-129`)**: pedestal 0.40×0.40, d = 0.45, fc = 21.
| Tipo | b0 (m) | φVc (kN) | gobierna |
|---|---|---|---|
| Central | 3.40 | 1735.3 | (c) 0.33 |
| Medianera | 2.10 | 1071.8 | — |
| Esquinera | 1.25 | 638.0 | — |
Relaciones 0.62 y 0.37 respecto a central (`:122-129`).

**Z-W (pesos, `ZapataServiceTests.vb:370-391`)**: 2×2, e = 0.5, pedestal 0.4×0.4, Df = 1.5, γc 24, γs 18 →
W_zap = 48.00, W_ped = 3.84, W_suelo = 69.12, total 120.96 kN.

**Z-ECC (`ZapataServiceTests.vb:504-547`)**: zapata 2×2 (fixture `ZapataParaEvaluar`, `:443-454`):
P = 1000, My = 200 → ex = 0.20 ≤ 0.333 cumple (EST); P = 1000, My = 400 → ex = 0.40: EST no cumple,
DIN con N = 3 cumple; P = 1000, My = 250 → C/D_exc = 1.333.

**Z-A** (nuevo): L_b = L_h = 2.0, e = 0.5, rec = 0.075 (d = 0.425), pedestal 0.4×0.4, fc 21, fy 420,
q_adm,est = 200, ρ_L1 = ρ_L2 = 0.003, Central. Combo EST: P = 500, Mx = 0, My = 100, sin peso estab., FD 1.5.
| Magnitud | Valor ARCO |
|---|---|
| g1, g2, g3, g4 (kPa) | 200.0, 200.0, 50.0, 50.0 |
| qMax / C/D suelo | 200.0 / 1.000 (cumple; 0.9·200 ≤ 200) |
| ex / C/D exc | 0.20 / 1.667 |
| b0, Vu_p, φVc1/φVc2/φVc3, φVc | 3.30 m, 622.38 kN, 2458.4 / 2861.2 / 1590.7, 1590.7 → C/D 2.556 |
| Vu1..Vu4 (kN) | 209.18, 140.63, 72.07, 140.63 |
| φVc_L1 = φVc_L2 | 496.6 kN → C/D cortante 2.374 |
| Mu_L1, Mu_L2 (×1.5) | 172.80, 120.00 kN·m |
| ρ_req L1/L2 con hd = 0.325 (ARCO) | 0.00222 / 0.00153 → C/D flexión 1.350 |
| ρ_req L1/L2 con d = 0.425 (alternativa) | 0.00128 / 0.00089 |

**Z-B** (nuevo): L_b = 2.0, L_h = 2.5, d = 0.425, pedestal b = 0.4 (X), h = 0.5 (Y), fc 21, fy 420,
**Medianera**. P = 800, Mx = 60, My = 40.
| Magnitud | Valor ARCO |
|---|---|
| g1..g4 | 212.8, 155.2, 107.2, 164.8 |
| b0 = (h+d)+2(b+d/2); φVc1/2/3 | 2.150; 1388.1 / 2067.1 / 1036.4 → φVc = 1036.4 |
| Vu_p | 1016.85 kN → C/D 1.019 |
| Vu1..Vu4 | 252.42, 237.75, 197.58, 314.25 |
| φVc_L1 / φVc_L2 | 496.6 / 620.8 → C/D 1.580 |
| Mu_L1 / Mu_L2 | 213.23 / 271.79 |
| ρ_req L1/L2 (hd = 0.5 − 0.075 = 0.425) | 0.00127 / 0.00204 |

**Z-C** (nuevo, caso que falla): Z-A con **Esquinera**, P = 1000, sin momentos.
b0 = 1.225, Vu_p = 1244.77, φVc = 590.5 (c) → **C/D punz = 0.474 (no cumple)**; Vu1..4 = 281.25,
φVc = 496.6 → C/D 1.766; Mu = 240.0; ρ_req (hd) = 0.00312 → C/D flex = 0.962 (cumple con 0.895);
con d = 0.425: ρ_req = 0.00180.

**Z-CAL (`ZapataCalculoTests.vb:156-207`)**: L_b = 2, L_h = 3, d = 0.425, 14 #5 en L1 y 10 #5 en L2 →
ρ_L1 = 14·199.7/(3.0·0.425·10⁶), ρ_L2 = 10·199.7/(2.0·0.425·10⁶) (⚠ el test usa 199.7 mm² pero
`AreaRefuerzo("#5")` devuelve 199 — ver §8.4).

### 7.2 Viga de fundación (`ARCO.Tests/ServiciosModulosMenoresTests.vb:127-149`)

**VF-1**: B = 0.30, H = 0.40, L = 6.0, rec = 0.05, fc 21, fy 420, 2#5 sup + 2#5 inf, Pu = 100 kN, s = 0.15.
Con `AreaRefuerzo("#5") = 199` mm²: Ast = 796 mm².
| Magnitud | Valor |
|---|---|
| P0 = 0.85·21·(0.12 − 0.000796)·1000 + 420·0.796 | 2127.8 + 334.3 = 2462.1 kN |
| φPn,max = 0.52·P0 | ≈ 1280.3 kN → CD_comp ≈ 12.80 |
| φPn,min = −0.9·420·796/1000 | −300.9 kN → CD_trac ≈ 3.009 |
| Dim: max(B,H) = 0.40 ≥ 6/20 = 0.30 | cumple |
| ρ por cara = 398/(0.30·0.35·10⁶) | 0.00379 ≥ 0.0033 cumple |
| s_max = min(0.15, 0.30) = 0.15 ≥ 0.15 | cumple |
(ARCO usa `Single`; tolerancia 0.5 kN en el test.)

**VF-0**: Pu = 0 → CD_comp = CD_trac = 9.99.

### 7.3 Muro de contención

Base común (fixture `MuroContencionTests.vb:17-40`): H = 4.0, h1 = 0.4, h2 = 3.6, B = 2.5, b1 = 0.55,
e1 = e2 = 0.30, φ = 30°, δ = 20°, γ = γf = 18, Df = 1.0, q_adm = 200, fc 21, fy 420, γc 24, rec 0.05,
Residencial, relleno frontal sí, sin llave, sin sobrecarga.

Tests ARCO existentes: Ka Rankine 0.3333, Kp 3.0 (`:46-55`); Ka Coulomb 0.297 ±0.005 (`:58-65`);
Pa Rankine 47.95 ±0.3 (`:94-105`; exacto 48.00); W_zapata 24.0 (`:185-193`); W_vástago 25.92 (`:195-202`);
FS_adm 3.0/1.6/B/6 (`:220-229`); Vial 1.0/B/3 (`:232-240`); `AreaAceroFlexion(1, 0.35, 100, 21, 420)` ≈ 1030
mm²/m (`:328-335`); `AceroTemperatura(1, 0.4, 420)` = 720 (`:358-361`).

Valores completos nuevos (réplica ARCO):

| Magnitud | RW-1 Rankine estático | RW-2 Coulomb estático | RW-3 Rankine + sismo kh = 0.15, kv = 0 |
|---|---|---|---|
| Ka / Kp / Kae | 0.3333 / 3.000 / — | 0.2973 / 6.105 / — | 0.3333 / 3.000 / 0.4070 (con δ = 20°) |
| Pa, EaH, EaV | 48.00, 48.00, 0 | 42.81, 40.23, 14.64 | 48.00, 48.00, 0 |
| ΔPae / Ep | — / 4.32 | — / 8.79 | 10.61 / 4.32 |
| Pesos (kN/m; brazo m) | zap 24.0 (1.25); vást 25.92 (0.70); relleno 106.92 (1.675); suelo pie 4.32 (0.20) | ídem + EaV 14.64 (2.50) | = RW-1 |
| W / MR / MV | 161.16 / 228.10 / 64.00 | 175.80 / 264.71 / 53.64 | 161.16 / 228.10 / 89.47 |
| FS_vol (C/D) | 3.564 (1.188) | 4.935 (1.645) | 2.550 (1.275) |
| μ / FS_des (C/D) | 0.3640 / 1.312 (**0.820 no cumple**) | 0.3640 / 1.809 (1.131) | 0.3640 / 1.074 (1.023) |
| e / q_max / q_min | 0.2318 / 100.32 / 28.61 | 0.0494 / 78.66 / 61.98 | 0.3898 / 124.77 / 4.16 |
| Vástago Vu / Mu / As_req (d = 0.25) | 62.21 / 74.65 / 833.3 (ρ_min) | 52.14 / 62.57 / 833.3 | 47.48 / 65.22 / 833.3 (envolvente final = la estática) |
| φVc vástago | 146.1 | 146.1 | 146.1 |
| Talón (L = 1.65) q_prom / Vu / Mu / As | 54.42 / 39.55 / 32.63 / 330.8 | 67.99 / 12.70 / 10.48 / 105.6 | 47.58 / 44.26 / 36.51 / 370.5 (envolvente: sísmico) |
| Puntera ARCO (L = b1 − e1/2 = 0.40 ⚠) q_prom / Vu / Mu / As | 94.58 / 40.79 / 8.16 / 82.2 | 77.33 / 32.51 / 6.50 / 65.5 | 115.12 / 42.21 / 8.44 / 85.0 |
| φVc losa (d = 0.35) | 204.5 | 204.5 | 204.5 |

Notas: (1) RW-3 ΔPae con kv = 0; las cargas del caso sísmico del diseño interno usan factores 1.0 (§3.3.5);
el valor estático gobierna el vástago. (2) Si se corrige B-M1 (puntera = b1 = 0.55, q a la cara x = 0.55),
en RW-1 la puntera queda q_prom ≈ 92.4 kPa, Vu ≈ 54.7 kN, Mu ≈ 15.0 kN·m — el doble del valor ARCO.
Estos casos deben entrar al motor como **dos fixtures**: "paridad ARCO" (marcada `xfail` o con flag de
compatibilidad) y "corregido" (tras decisión del ingeniero).

---

## 8. Comparación con CivilCode actual

Archivos: `apps/worker/src/civilcode_worker/tasks/design_footings.py` (280 líneas),
`apps/worker/src/civilcode_worker/tasks/_rc_helpers.py`, `apps/api/src/civilcode_api/models/footing_design.py`,
`apps/api/src/civilcode_api/schemas/footing_design.py`. **No existe** nada para vigas de fundación ni
muros de contención; no existe `packages/engine/src/engine/design/`. La lógica normativa vive hoy en el
worker (viola el principio 1 del contrato).

### 8.1 Zapatas — existe / falta / difiere

| Tema | CivilCode | ARCO | Estado |
|---|---|---|---|
| Origen de cargas | `Pu_kN`, `P_serv_kN` **globales del config**, iguales para todas las zapatas (`design_footings.py:70-71`; schema `Pu_kN = 800`) | Reacciones ETABS por joint y combo | ⚠ **Error funcional grave**: todas las zapatas del nivel se diseñan con la misma carga; las reacciones del análisis no se usan. |
| P de servicio | `P_serv = Pu/1.4` por defecto (`:71`) | combos de servicio reales | difiere |
| Momentos / excentricidad | ignorados (`:11-12`, `:158-160`) | biaxial, 4 esquinas | falta |
| Presión vs q_adm | `q_max = qu` (presión **mayorada**) comparada con q_adm (`:159-162`) | servicio vs q_adm | ⚠ **BUG**: mezcla mayorado con admisible (conservador ~1.4×, pero incorrecto). |
| q_adm neta | `q_adm − γ·Df` (`:90-91`) y no suma peso de zapata | opcional peso estab. (sumando) | difiere; criterio a unificar (§10). |
| Dimensionamiento | sí: cuadrada `L = √(P/q_net)` redondeada a 5 cm (`:93-100`) | no (revisión) | existe solo en CivilCode (`config.rectangular` mencionado en docstring `:11` **no implementado**). |
| Peralte | `h = max(L/10, 30 cm)`; +5 cm hasta 5 iteraciones solo por punzonamiento (`:103-127`) | dado | CivilCode no itera por cortante 1-D ni flexión. |
| d | `h − cover − 1.6 cm` (`:104`) | `e − rec` | CivilCode más correcto (cover libre). |
| Punzonamiento b0 | solo central `2(c1+d)+2(c2+d)` (`:110`) | central/medianera/esquinera | falta posición. |
| Punzonamiento Vc | `min(0.33, 0.17(1+2/β))` — **omite (b) αs·d/b0 + 2** "por conservación" (`:49-58`) | 3 expresiones | ⚠ **BUG**: omitir un candidato de un **mínimo** es **no conservador** (para b0/d grande, (b) gobierna; p. ej. b0/d > 20 con αs = 40). |
| Vu punzonamiento | `qu·(A − (c1+d)(c2+d))` (`:116`) | `(P − q·A_in)·1.5` | equivalente con carga uniforme. |
| Cortante 1-D | solo dirección X (`:129-133`) | 4 lados | falta Y. Variable `c_y` calculada y no usada en cortante. |
| Flexión | `qu·B·c²/2` en la cara, 2 direcciones (`:136-137`) | trapecio con momentos | equivalente sin momentos. |
| As_min | `0.0018·b·h` total (`:142-144`) | no existe | CivilCode correcto (C.10.5.4), ARCO falta. |
| Selección de barras | `select_longitudinal_bars` pensado para vigas: n ≤ 12, para en el primer n ≤ 6 (`_rc_helpers.py:100-125`) | dado | ⚠ inadecuado para zapatas: 6 barras en 2.5 m → s ≈ 47 cm > 45 cm; **no hay chequeo s_max**. |
| Espaciamiento | `(ancho − 2·7.5)/(n − 1)` (`:149-152`) | `(L − 2rec)/n` | CivilCode correcto; ARCO ⚠. |
| Área de barra | `π·db²/4` con db nominal (`_rc_helpers.py:41-43`) — #5 = 198.6 mm² | `AreaRefuerzo`: #5 = 199 (`Servicios/Funciones_Refuerzo.vb:5-29`); CLAUDE.md: 199.7 | ⚠ tres valores distintos; el contrato pide igualdad exacta en selección → fijar tabla única. |
| Banda C.15.4.4, ld, d_min, aplastamiento, dovelas, γv·M | — | — | faltan en ambos. |
| C/D | solo `ok` booleano y warnings | C/D por revisión | falta (contrato exige `Check` con C/D). |
| Referencias en código | `vc_kN` cita "C.22.5.5" (concreto **simple**) (`_rc_helpers.py:128-130`); `as_min_flex` cita "C.9.6.1.2" (numeración ACI 318-14) (`:52-53`); `rho_max = 0.75ρb` (`:63-64`, criterio ACI 318-99; NSR-10 usa εt ≥ 0.004, C.10.3.5) | — | ⚠ citas erróneas; corregir al portar. |

### 8.2 Vigas de fundación
Falta todo. Reutilizable de CivilCode: `packages/engine/src/engine/analysis/interaction.py` (verificar que
dé φPn,max = 0.65·0.8·P0 y φPn,min = −0.9·fy·Ast, y que admita fy por barra) y
`engine/building/design/combinations.py` para obtener la Pu máxima de columna.

### 8.3 Muros de contención
Falta todo en CivilCode. Defectos de ARCO a no portar a ciegas:

- **B-M1 (BUG)** — `b1` tiene dos significados. Pesos del vástago/talón, dibujo (`Form_12_MuroContencion.vb:1055-1058`)
  y `DemandaTalon` (`MuroContencionService.vb:602`) usan **b1 = puntera hasta la cara frontal del vástago**.
  `DemandaPie` (`:632`), `PromedioPresionBajo` (`:826`) y "Suelo sobre pie" (`:337`) usan **b1 − e1/2**
  (b1 = eje del vástago, convención vieja). La etiqueta de la UI dice "Puntera: eje vástago → pie b1"
  (`Form_12_MuroContencion.vb:366`). Efecto: puntera subdimensionada en Mu ~50 % (caso RW-1).
  Además `GeometriaMuro.TalonLargo/PieLargo` (`MuroContencion.vb:148-158`) usan `a` (legado).
- **B-M2** — UMBRAL_CD sobre FS geotécnicos (§3.3.4).
- **B-M3** — Vial: FS con cargas de servicio vs admisibles LRFD 1.0.
- **B-M4** — Kae con δ ≠ 0 en Rankine.
- **B-M5** — sobrecarga viva como peso resistente; Ep Coulomb completo en deslizamiento.
- **B-M6** — reacción del suelo de servicio × 1.2 para diseño de talón/puntera; interpolación sobre B
  completo en distribución triangular.
- **B-M7** — factores sísmicos 1.0/1.0/1.0 no corresponden a B.2.4; sin inercia del muro; sin agua.
- **B-M8** — `Ks = 1.5` y `Cohesion` capturados sin uso (`MuroContencion.vb:180,210`).
- Comentarios de FS en el enum contradicen el código (`MuroContencion.vb:24-25` vs `MuroContencionService.vb:777-782`).

### 8.4 Transversal
- `UMBRAL_CD` = 0.895 en ARCO vs 0.90 en el contrato.
- `AreaRefuerzo` devuelve enteros redondeados (#4 129, #5 199, #8 510, #10 819 —
  `Servicios/Funciones_Refuerzo.vb:5-29`) distintos de la tabla de CLAUDE.md de ARCO (129.4, 199.7, 509.7,
  817.4) y de `π·db²/4` de CivilCode. Las fixtures de paridad deben usar la tabla real de ARCO.

---

## 9. Propuesta de módulos según el contrato

Tipos comunes nuevos en `engine.design.types` (extensión del contrato, a aprobar):

```python
@dataclass(frozen=True)
class SoilParams:
    q_adm_static_kPa: float
    q_adm_seismic_kPa: float | None = None   # None → = estático
    q_adm_is_net: bool = False               # aclara si se resta γ·Df
    gamma_kN_m3: float = 18.0
    phi_deg: float | None = None             # relleno (muros)
    delta_deg: float | None = None
    c_kPa: float = 0.0
    mu_base: float | None = None             # None → tan(2φ/3) [EMPRESA]
    Df_m: float = 1.5
    water_table_m: float | None = None

class LoadKind(StrEnum):  # en Demand / DemandSet
    SERVICE_STATIC = "service_static"; SERVICE_SEISMIC = "service_seismic"; ULTIMATE = "ultimate"
```
`DesignOptions.company` (criterios de empresa, todos con default ARCO y trazados en `trace`):
`fd_service_to_ultimate=1.5 | None` (None = usar combos ULTIMATE), `ecc_seismic_N=4`,
`allow_partial_contact=False`, `flexure_depth="footing_d" | "arco_pedestal_hd"`,
`apply_umbral_to_geotech=True|False`, `stabilizing_weight=False`.

### 9.1 `engine.design.footing` (`element_type = "isolated_footing"`)
```
engine/design/footing/
  __init__.py      registra FootingModule (code="NSR-10", version="0.1.0")
  inputs.py        FootingGeometry(B, L, h, col_bx, col_by, col_offset=(0,0), position, edge_sides, cover_mm, Df)
                   FootingReinforcement(bottom_x, bottom_y, top_x=None, top_y=None, dowels=None)
  soil_pressure.py corners_linear(P, Mx, My) ; kern_check ; partial_contact(P, ex, ey) (numérico, malla)
                   → FTG-BRG, FTG-TEN, FTG-ECC
  punching.py      b0(position), alpha_s, vc_two_way(a,b,c), vu_punch(q-field, A_in por posición),
                   gamma_v·Mu (C.11.11.7) → FTG-PUNCH, FTG-PUNCH-M
  one_way.py       4 lados a d de la cara, integrando el campo de presión → FTG-V1-*
  flexure.py       Mu en cara por integración del campo (no el promedio de 4 esquinas), As_req, ρ_min,
                   banda C.15.4.4.2 → FTG-FLEX-*, FTG-ASMIN, FTG-BAND
  detailing.py     s_max, ld/ldh (C.12.2, C.12.5), d_min C.15.7, aplastamiento C.10.14, dovelas C.15.8
  sizing.py        design(): B×L por q_adm (servicio), h por punzonamiento/cortante/flexión, iterando
  designer.py      design() / check(); itera combos; SERVICE → suelo; ULTIMATE (o SERVICE×FD) → concreto
tests/design/footing/
  test_punching_arco.py (Z-PUNCH), test_weights_arco.py (Z-W), test_eccentricity_arco.py (Z-ECC),
  test_case_A_B_C.py (Z-A, Z-B, Z-C en modo paridad y modo corregido)
```
El campo de presión con integración (malla 50×50 o fórmula cerrada) permite tratar contacto parcial y da
exactamente los mismos números que ARCO bajo contacto total (el promedio de 4 esquinas es exacto para
un campo lineal sobre un rectángulo).

### 9.2 `engine.design.grade_beam` (`element_type = "grade_beam"`)
```
engine/design/grade_beam/
  inputs.py      GradeBeamGeometry(b, h, clear_span, cover_mm); GradeBeamReinforcement(top, bottom, stirrups)
  demand.py      tie_force(Aa, Pu_max_col) = 0.25·Aa·Pu ; + M/V opcionales (zapata medianera, muro encima)
  axial.py       φPn,max, φPn,min → GB-AX-C/T (reusar engine.analysis.interaction)
  pm.py          si hay M: C/D radial en el diagrama → GB-PM
  shear.py       → GB-V
  detailing.py   L/20|30|40 según dissipation, s_max estribos, ρ por cara (criterio empresa) → GB-DIM/STIR/RHO
  designer.py
tests/design/grade_beam/test_vf1_arco.py (VF-1, VF-0)
```
`Aa` se toma de los parámetros sísmicos del proyecto (no campo libre). Corregir la etiqueta "m²".

### 9.3 `engine.design.retaining_wall` (`element_type = "retaining_wall"`)
```
engine/design/retaining_wall/
  inputs.py         RetainingWallGeometry(H, h_base, h_stem, B, toe, t_base, t_top, key_b, key_h)  ← toe sin ambigüedad
                    SurchargeParams, SeismicParams(kh, kv, source="Aa"|"manual")
  coefficients.py   rankine, coulomb(α, β, δ), mononobe_okabe(α, β, δ, θ), K0
  pressures.py      Pa, Esc, ΔPae, Ep(reducción configurable), agua
  loads.py          casos: SERVICE_STATIC, SERVICE_SEISMIC, ULTIMATE (B.2.4 completos, incl. 0.9D+1.0E+1.6H)
  stability.py      volcamiento, deslizamiento, excentricidad, presión (Meyerhof) → RW-OVT/SLD/ECC/BRG
                    FS en `ratio` con límite = FS_adm (no C/D con 0.895, salvo opción de empresa explícita)
  internal.py       vástago (secciones a varias alturas para corte de barras), talón, puntera, llave,
                    con presiones de suelo de las cargas mayoradas
  section.py        As_req, ρ_min (opción losa 0.0018 / viga 1.4/fy+1.33), φVc
  detailing.py      ldh en la base, temperatura por cara, s_max
  profiles.py       "NSR-10" y "CCP-14" (FS y factores tabulados, con cita)
  designer.py
tests/design/retaining_wall/test_rw_arco_parity.py (RW-1..3, modo paridad) y test_rw_corrected.py
```

---

## 10. Dudas para el ingeniero

1. **Peralte de flexión de zapatas** `hd = h_pedestal − 0.075` (`Funciones_Zapatas.vb:414`): CLAUDE.md de ARCO
   dice que es intencional. ¿Cuál es la justificación? Con pedestal 0.40 y zapata e = 0.50 da hd = 0.325 vs
   d = 0.425; con pedestal 0.60 y e = 0.40 daría hd = 0.525 > e (no conservador). ¿Portamos `d` de la
   zapata (C.15.4.2/C.10.2) y dejamos `hd` como opción de paridad?
2. **UMBRAL_CD sobre geotecnia**: ¿se acepta q_max ≤ 1.11·q_adm y FS_vol = 2.69 frente a 3.0? ¿O en
   CivilCode los chequeos de suelo/estabilidad se reportan como `ratio` con límite 1.0 (como ALR)?
   Además: ¿0.895 o 0.90 exacto (el contrato dice 0.90)?
3. **FD = 1.5** fijo (también en sismo) vs usar las reacciones de combinaciones mayoradas de ETABS. Y ¿qué
   eran `FD_E`/`FD_D` (capturados y sin uso)? ¿Debían reemplazar el 1.5?
4. ¿Las combinaciones "dinámicas" de servicio son D + L + E (E sin dividir por R) o D + L + 0.7E? ¿q_adm,din
   la da el geotecnista con FS 1.5 (H.4, Tabla H.4.7-1 *(verificar)*)?
5. **Contacto parcial**: ¿se permite en sismo (e hasta L/4 o L/3) con la distribución de presión
   correspondiente, o se mantiene qMin ≥ 0 siempre? Hoy la relajación L/N no tiene efecto (§3.1 Paso 3).
6. **Peso propio y q_adm**: ¿q_adm del estudio es bruta o neta? CivilCode resta γ·Df; ARCO opcionalmente suma
   pesos. Hay que unificar.
7. **Punzonamiento con momento** (C.11.11.7, γv): ¿se incorpora? Relevante en medianeras/esquineras.
8. **Medianera**: ¿la zapata medianera es excéntrica respecto al pedestal (pedestal en el borde)? ARCO
   asume pedestal centrado siempre. ¿Se usan vigas de enlace (strap) para equilibrar el momento?
9. **Viga de amarre**: ¿P_columna es Pu (mayorada) o servicio? ¿Se deben revisar momentos (zapata medianera,
   asentamiento diferencial, muros encima)? ¿El 0.33 % por cara es criterio de empresa? ¿L/20 siempre o
   L/30 / L/40 en DMO/DMI?
10. **Muro — convención de b1**: confirmar b1 = puntera hasta la cara frontal del vástago (como dibuja la UI)
    y que la puntera debe usar `b1`, no `b1 − e1/2`.
11. **Muro — sismo**: ¿kh = f(Aa)? NSR-10 H.6.8 remite a H.5.2.5: kh ≤ amax (A.2 o microzonificación) con kh/amax mínimo de la Tabla H.5.2-1 (0.80 sin análisis de amplificación); ¿Se
    incluye la inercia del muro y del suelo sobre el talón? ¿ΔPae a 0.6H o 0.5H? ¿Qué combinación de B.2.4
    para diseño interno sísmico (hoy todo × 1.0)?
12. **Muro — sobrecarga como estabilizante** y **pasivo completo** en deslizamiento: ¿se mantienen? ¿Reducción
    de Kp (p. ej. 50 %) o ignorar el pasivo por encima de cierta profundidad?
13. **Muro — modo Vial**: ¿se mantiene? Si sí, la estabilidad debe hacerse con cargas factorizadas
    (AASHTO 11.6.3) y no con FS de servicio vs 1.0.
14. **Muro cortina** (módulo 13): ¿Ka o K0 para muros arriostrados por losas? → **Resuelto** (2026-12-14): K₀ estático (H.6.4.4); sismo por Wood por defecto (Seed-Whitman como alternativa), Mononobe-Okabe solo en muros de contención en voladizo. Módulo `basement_wall`.
15. **Tabla de áreas de barras**: ¿cuál es la oficial (199 / 199.7 / 198.6 mm² para #5)?
16. ¿Desarrollo/anclaje (ld/ldh) y aplastamiento columna-zapata deben ser parte del módulo desde la v1?

---

## 11. Índice de referencias a código ARCO (file:line)

Rutas relativas a `ARCO_Programa\DiagramaInteracción\` salvo indicación.

**Zapatas**
- `Funciones/Funciones_Zapatas.vb:12-146` EvaluarZapata (orquesta, peso estab. :30-38, q_adm est/din :46-49, CumpleGeneral :137-142)
- `Funciones/Funciones_Zapatas.vb:149-183` VerificarCapacidadSuelo (g1..g4 :167-170, criterio :179)
- `Funciones/Funciones_Zapatas.vb:194-252` VerificacionExcentricidad (ey/ex :217-218, límites :222-233)
- `Funciones/Funciones_Zapatas.vb:255-299` VerificarPunzonamiento (FD :259, g5..g8 :273-276, Vu :281, capacidad :288, cumple :295)
- `Funciones/Funciones_Zapatas.vb:302-386` VerificarCortante (Vu1..4 :342,:351,:360,:368; φVc :370-371; cumple :373-376)
- `Funciones/Funciones_Zapatas.vb:388-498` VerificarFlexion (hd :414, Lo :418-419, Mu :430-476, ρ :480-483, cumple :486-487)
- `Funciones/ZapataService.vb:24-30` AlfaS; `:46-66` PerimetroCritico; `:74-92` CapacidadPunzonamiento
- `Funciones/ZapataService.vb:348` AnalizarMalla; `:618-735` ClasificarApoyos (lados libres)
- `Funciones/ZapataService.vb:742-760` CalcularPesosEstabilizantes
- `Funciones/ZapataService.vb:868-926` SincronizarConPatron (FD_E/FD_D :892-893)
- `Funciones/ZapataService.vb:993-1048` FactoresCombinacion (Peor descarta ceros :1026-1034)
- `Funciones/ZapataService.vb:1067-1127` FactoresPorCombinacion; `:1132-1149` Resumir
- `Funciones/ZapataService.vb:1218-1231` ArmarRefuerzoInferior; `:1243-1248` ActualizarCuantiasColocadas
- `Funciones/ZapataService.vb:1276-1366` ResumenCalculoZapata (CumpleSuelo :1288-1297, CumpleFlexion :1298-1302, Acumular :1304)
- `Funciones/ZapataService.vb:1374-1392` CalcularZapata
- `Clases/cZapata.vb:6-133` (geometría :16-24, materiales :29-30, suelo :35-41, Df :48, γc :55, TipoApoyo :77)
- `Clases/cZapata.vb:135-152` cRefuerzo; `Clases/cZapatas.vb:30,37` UsarPesoEstabilizante, LimiteExcentricidadDinamicaN
- `Formularios/Form_07_Pag_Zapatas.vb:757-830` importación; `:832-956` generar (defaults γs 18 :900, Df 1.5 :905, FD :908-909, Diametro_mm 15.9 :872,:882); `:1052-1166` Calcular (rec/d :1083-1084)
- `Servicios/Funciones_DataTransformationETABS.vb:239-296` DataTableToReactions (FZ/MX/MY)
- `eNum/eNum.vb:130` TipoCombinacion; `:173` eTipoApoyoZapata

**Vigas de fundación**
- `Formularios/08_VigasFundacion/VigaFundacionService.vb:12-93` CalcularViga (barras :22-45, DI :48-53, C/D :56-63, L/20 :70-73, ρ :76-81, estribos :84-86, estado :89-92)
- `Clases/VigasFundacion/cVigasFundacion.vb:19-99` (Aa_Tribu :37, Pu :38)
- `Formularios/08_VigasFundacion/Form_08_VigasFundacion.vb:41,225,550,565` (Pu = 0.25·Aa·P, etiqueta m²)
- `Funciones/Diagrama_Interaccion_Rectangular.vb:311-360` Funcion_Diagrama_Interaccion (β1 :322, P0 :354, φPn,max :355-356, φPn,min :360)

**Muros de contención**
- `Clases/MurosContencion/MuroContencion.vb:23-36` enums normativa/caso; `:135-165` GeometriaMuro; `:170-197` PropsSuelo; `:202-214` PropsSueloSismico; `:219-233` PropsSobrecarga; `:238-247` PropsMateriales; `:376-460` ChequeoCaso (C/D y Cumple*); `:485-561` DisenoElementoMuro
- `Formularios/12_MurosContencion/MuroContencionService.vb:31-63` AnalizarMuro
- `:68-99` CalcularCoeficientes; `:101-112` CoulombKa; `:114-122` CoulombKp; `:124-136` MononobeOkabeKae
- `:141-187` CalcularEmpujes; `:195-206` ResolverHeq; `:215-221` HeqAASHTO
- `:226-386` CalcularPesos (suelo pie :334-349, EaV :365-383)
- `:391-462` ChequearCaso (FS :418-429, Meyerhof :431-452, admisibles :455-459)
- `:476-558` DisenarElementos; `:561-592` DemandaVastago; `:595-623` DemandaTalon; `:626-645` DemandaPie; `:648-658` DemandaLlave
- `:675-683` DisenarFlexionCortante; `:690-712` AreaAceroFlexion; `:718-723` AceroTemperatura; `:727-750` PropuestaRefuerzo; `:756-766` RecalcularAsProv
- `:771-793` AdmisiblesEstabilidad; `:801-811` FactoresCarga; `:817-835` PromedioPresionBajo; `:845-848` DeltaEfectivo
- `Formularios/12_MurosContencion/Form_12_MuroContencion.vb:366` (etiqueta b1), `:1055-1058` (geometría del dibujo)
- `Formularios/13_MuroCortina/MuroCortinaService.vb:10-30` (modelo), `:112-128` CalcularKa, `:132-172` CargaEnY, `:482-491` FactoresCarga, `:557` φVc

**Transversal**
- `Funciones/Funciones_00_Varias.vb:28` UMBRAL_CD = 0.895
- `Servicios/Funciones_Refuerzo.vb:5-29` AreaRefuerzo (enteros), `:31-53` DiametroRefuerzo (m)

**Tests ARCO** (`ARCO_Programa\ARCO.Tests\`)
- `ZapataServiceTests.vb:31-165` (αs, b0, φVc 1735.3/1071.8/638.0), `:370-435` (pesos 120.96), `:443-547` (peso estab., excentricidad)
- `ZapataCalculoTests.vb:121-148` (paridad ResumenCalculoZapata), `:156-207` (cuantías colocadas, CalcularZapata)
- `ZapataMallaTests.vb`, `ZapataUbicacionTests.vb`, `ZapataResumenTests.vb`, `ReporteZapatasTests.vb` (UI/planta/resumen)
- `ServiciosModulosMenoresTests.vb:127-149` (viga de fundación)
- `MuroContencionTests.vb:17-40` (fixture), `:46-136` (coeficientes/empujes), `:143-167` (Heq), `:175-202` (pesos), `:209-321` (estabilidad), `:328-361` (flexión/temperatura), `:368+` (integración)
- `MuroCortinaTests.vb` (módulo 13)

**CivilCode** (`C:\00_PERSONALES\00_PROGRAMAS\CivilCodePlatform\`)
- `apps/worker/src/civilcode_worker/tasks/design_footings.py:49-58` (Vc punz. sin (b)), `:70-71` (cargas globales), `:90-91` (q neta), `:107-116` (punz.), `:129-133` (1-D solo X), `:136-146` (flexión, As_min), `:159-162` (q mayorada vs q_adm)
- `apps/worker/src/civilcode_worker/tasks/_rc_helpers.py:41-43` (área barra), `:52-55` (cita C.9.6.1.2), `:63-64` (ρ_max 0.75ρb), `:100-125` (selector de barras), `:128-130` (cita C.22.5.5)
- `apps/api/src/civilcode_api/schemas/footing_design.py` (FootingDesignConfig: Pu_kN global)
