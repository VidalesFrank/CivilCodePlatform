# Metodología 05 — Nervios, losas nervadas y escaleras (NSR-10)

> Estado: **borrador v0.1** (2026-12-14). Fuente: traslado de ARCO (VB.NET,
> solo lectura) a `engine.design`. Contrato de destino:
> [`../design-module-contract.md`](../design-module-contract.md).
>
> Convenciones de este documento:
> - **[ARCO]** = lo que hace el código de ARCO hoy (con `archivo:línea`).
> - **[NSR-10]** = lo que exige la norma. Cuando difieren se marca **⚠ DISCREPANCIA**.
> - **[EMPRESA]** = criterio de empresa, no normativo.
> - **🐞 POSIBLE BUG** = código que parece erróneo. **No se corrige aquí**: se documenta
>   y se le pregunta al ingeniero (sección 10).
> - Rutas ARCO relativas a `C:\00_PERSONALES\00_PROGRAMAS\04_ARCO\ARCO_Programa\DiagramaInteracción\`
>   salvo `ARCO.Tests\…`.
> - Los artículos NSR-10 se citan con la numeración de NSR-10 Título C (basada en
>   ACI 318-08). ARCO y CivilCode citan en varios sitios con la numeración de ACI 318-19
>   (p. ej. "C.9.6.1.2", "C.22.5.5.1", "§9.4.3.2"), que **no existe en NSR-10**; ver §10.
>   Los artículos marcados "(verificar)" deben confirmarse contra el texto oficial.

---

## 1. Alcance

| Elemento | Módulo ARCO | Qué hace ARCO | Tipo |
|---|---|---|---|
| **Nervio** (vigueta de losa nervada en una dirección, tramo de pórtico ETABS) | `Formularios/11_Nervios/` (`NervioService`), `Clases/Nervios/cNervios.vb` | **Revisión** (check) de refuerzo dado por el usuario: flexión negativa (rectangular `bw`), flexión positiva (sección T con `be`), cortante con incremento 10 % de `Vc`, redistribución de momentos opcional. Demandas = envolvente de `Element Forces - Beams` de ETABS sobre combinaciones de diseño seleccionadas. | `check` |
| **Losa nervada en dos direcciones** | `Formularios/03_Losas/` (`LosaService`), `Funciones/Funciones_03_Losa.vb` | **Análisis + diseño** de un panel aislado por el **método de coeficientes** (ACI 318-63 Método 3): momentos y cortantes por nervio en franja central y de borde, `As` requerido por nervio y número de barras propuesto. Entrada manual (no ETABS). | `design` |
| **Escalera** (losa inclinada + descanso, un vano simplemente apoyado) | `Formularios/04_Escaleras/` (`EscaleraService`), `Funciones/Funciones_04_Escalera.vb` | **Análisis + diseño**: cargas, diagramas M/V, `As` de flexión, `φVc`, acero de retracción/temperatura, doble capa, deflexión inmediata (Branson) y de largo plazo. Entrada manual. | `design` + verificación de separaciones colocadas |

**Fuera del alcance de ARCO (y por tanto aún sin metodología heredada):** losas macizas
en una o dos direcciones con ETABS/shells, losas planas (punzonamiento), voladizos,
escaleras con dos descansos o apoyos intermedios, escaleras autoportantes/helicoidales,
deflexiones de nervios, `h_min` de nervios y losas en dos direcciones, verificación
de dimensiones mínimas de losas nervadas (C.8.13), acero de la loseta. Se proponen en §9
como extensiones marcadas "nuevo".

Diseño **solo por cargas gravitacionales** en los tres casos (ningún módulo aplica
requisitos sísmicos del Capítulo C.21; los nervios no son parte del sistema de
resistencia sísmica). `DesignOptions.dissipation` no cambia nada en estos módulos.
**[CivilCode]** Esto es lo que hace ARCO; CivilCode SÍ distingue DES/DMO/DMI (regla 6 del
contrato): losas y losetas como diafragma (C.21.11), losa-columna (C.21.3.6 / C.21.13.6) y
compatibilidad de deformaciones (C.21.13). Ver la matriz del §12.

---

## 2. Entradas mapeadas a los tipos del contrato

Unidades internas del contrato: kN, m, MPa, mm (diámetros/recubrimientos), mm² (áreas).
ARCO mezcla m, mm y cm²; la conversión se indica.

### 2.1 Nervio (`element_type = "joist"`)

| Contrato | Campo | ARCO | Unidad ARCO → contrato | Notas |
|---|---|---|---|---|
| `Materials` | `fc_MPa`, `fy_MPa` | `cFrameNervio.fc`, `.fy` (de la sección ETABS; defecto 21 / 420) `NervioService.vb:137-138`, `cNervios.vb:229-231` | MPa | `fyt` = `fy` (ARCO usa el mismo `fy` para estribos, `NervioService.vb:644`). `lambda_` no existe en ARCO (=1). |
| `Geometry` | `bw_m`, `h_m` | `Bw`, `H` (t2, t3 de la sección ETABS) `NervioService.vb:134-135` | m | `h` = altura total (loseta incluida). |
| `Geometry` | `tf_m` (espesor loseta) | `cNervio.Tf_Losa` (defecto 0.05 m) `cNervios.vb:62,72` | m | Global por nervio, editable (`NudTf`). |
| `Geometry` | `spacing_m` (paso c-c) | `cNervio.Paso_Nervios` (0 = auto) `NervioService.vb:295-339` | m | Auto = menor distancia perpendicular > 0.05 m a otro nervio del mismo piso. |
| `Geometry` | `length_m` (eje a eje) | `Longitud` `NervioService.vb:136` | m | |
| `Geometry` | `support_half_width_i/j_m` | `B_Apoyo_I`, `B_Apoyo_D` = **semiancho** del frame no-nervio más perpendicular (perp ≥ 0.5) `NervioService.vb:188-233` | m | Editable en la tabla; 0 = no detectado (se pinta naranja). |
| `Geometry` | `is_T` | `EsSeccionT` (lo activa el usuario) `cNervios.vb:130` | bool | Si False, positivo también rectangular con `bw`. |
| `DesignOptions` | `cover_mm` | `Recubrimiento` (m; defecto 0.04; global del módulo si > 0) `NervioService.vb:139,699` | m → mm | **⚠ significado ambiguo**: el código lo usa como distancia a centroide (`d = h − rec`), el manual dice "recubrimiento libre hasta la cara exterior del estribo". Ver §10. |
| `DemandSet` | `Demand(combo, station, V2, M3)` | `cComboNervio.Estaciones/Momentos/Cortantes` desde `Element Forces - Beams` filtrado a las secciones de nervio y a `ListA_Combinaciones_Design` `NervioService.vb:427-462` | kN, kN·m, m | `M3 > 0` = momento positivo (tracción abajo), convención ETABS. |
| `Reinforcement` | longitudinal | `RefuerzoSuperior` (zonas Izq/Der), `RefuerzoInferior` (zona Centro): diccionario calibre→cantidad `cNervios.vb:143-144` | nº barras | `As = Σ n·AreaRefuerzo(#)` `NervioService.vb:569-574`. |
| `Reinforcement` | transversal | `RefuerzoTransversal`: por zona Izq/Der `CantEstribos` (= nº de ramas), `NumeroBarra`, `Separacion` (m) `NervioService.vb:638-645` | | Zona centro no se usa en el cálculo. Defecto UI: 2 ramas, 0.15 m `Form_11_Nervios.vb:824-825`. |
| `DesignOptions` | `redistribution` | `FactorRedist_I/D/C` ∈ [0, 0.20] `cNervios.vb:195-197` | fracción | |

### 2.2 Losa nervada en dos direcciones (`element_type = "slab"`, `method = "coefficients"`)

| Contrato | Campo | ARCO (`Proyecto_Losas`, `Form_03_Losas.vb:73-88`) | Unidad | Notas |
|---|---|---|---|---|
| `Materials` | `fc_MPa`, `fy_MPa` | `fc`, `fy` | MPa | |
| `Geometry` | `t_topping_m` | `e_losa` | m | |
| `Geometry` | `rib_height_m` | `H_Nervio` | m | **⚠ ambiguo** (§3.2.2 y §10): el peso propio lo trata como altura total y el diseño como altura bajo la loseta. |
| `Geometry` | `rib_width_m` | `tw_Nervio` | m | |
| `Geometry` | `spacing_x_m`, `spacing_y_m` | `Separacion_X` (`T_S_1`), `Separacion_Y` (`T_S_2`) | m | "Separación libre" entre nervios (el módulo usa `S + tw`): ver §3.2.2. |
| `Geometry` | `L_x_m`, `L_y_m` | `Longitud_X` (`T_L1`), `Longitud_Y` (`T_L2`) | m | `La = min`, `Lb = max`. Se usan como luces libres `Lna`, `Lnb`. |
| `Geometry` | `edges` (izq, sup, der, inf) | `Op_Continua_L/T/R/B` (casillas C/D) | enum `continuous/discontinuous` | |
| `DemandSet` | cargas superficiales | `C_Impuesta` (D adicional), `C_Viva` (L) | kN/m² | **No** usa combinaciones de ETABS: `DemandSet` lleva `D_sup`, `L_sup` como cargas de servicio. |
| `DesignOptions` | `cover_mm` | **fijo 20 mm** a centroide `Form_03_Losas.vb:257-260` | | [EMPRESA]/hardcode. |
| `Reinforcement` | barras por nervio y franja | combos `Op_Barra_*` (defecto índice 2) + nº propuesto | | ARCO no guarda refuerzo "colocado" para losas. |

### 2.3 Escalera (`element_type = "stair"`)

| Contrato | Campo | ARCO (`Proyecto_Escaleras`, `Form_04_Escaleras.vb:252-278`) | Unidad | Notas |
|---|---|---|---|---|
| `Materials` | `fc_MPa`, `fy_MPa` | `fc`, `fy` | MPa | |
| `Materials` | `gamma_rc_kN_m3`, `gamma_plain_kN_m3` | `P_ConR` (concreto reforzado), `P_Con` (concreto simple) | kN/m³ | **`P_Con` se lee y se guarda pero no se usa** (🐞 §3.3.2). |
| `Geometry` | `tread_m`, `riser_m`, `n_steps` | `Huella`, `Contrahuella`, `N_Peldanos` | m | `L_Peldanos = N·huella` (proyección horizontal) `Form_04_Escaleras.vb:228-244`. |
| `Geometry` | `L_flight_m`, `L_landing_m` | `L_Peldanos`, `L_Descanso`; `L_Total = suma` | m | Un único vano simplemente apoyado: tramo inclinado a la izquierda, descanso a la derecha. |
| `Geometry` | `width_m`, `design_width_m` | `A_Escalera` (no usado en cálculo), `A_Estudio` (= ancho `b` de la franja de cálculo, normalmente 1.0) | m | |
| `Geometry` | `h_m` | `h` (espesor de la losa medido perpendicular a la pendiente) | m | Sugerido = `L/20` redondeado (§3.3.1). |
| `DesignOptions` | `cover_mm` | `Recubrimiento` (m, usado como distancia a centroide: `d = h − rec`) | m → mm | |
| `DemandSet` | cargas superficiales | `C_Imp` (acabados, kN/m²), `C_Viv` (kN/m²) | kN/m² | Cargas de servicio; la combinación se hace dentro del módulo. |
| `DesignOptions` | `temp_ratio` | `T_CuantiaTemperatura` (usuario) → luego sobrescrita por `ρ_ret` (§3.3.6) | | |
| `DesignOptions` | `susceptible_partitions` | `ElementosSusceptibles` (L/480 vs L/240) | bool | Defecto UI = True (L/480). |
| `Reinforcement` | barra + separación colocada por capa | `C_BarraFlexion`/`T_SColocadaFlexion`, `C_BarraTemperatura`/`T_SColocadaTemperatura`, `C_RefSup_Barra`/`T_RefSup_SCol` | `#N`, m | |

---

## 3. Metodología paso a paso

Constantes comunes (ARCO):

| Símbolo | Valor | Fuente |
|---|---|---|
| φ flexión | 0.90 (siempre, sin verificar εt) | `NervioService.vb:486`, `Funciones_00_Varias.vb:98` |
| φ cortante | 0.75 | `NervioService.vb:613`, `EscaleraService.vb:62` |
| γ concreto losa | 24 kN/m³ (fijo) | `LosaService.vb:119` |
| Es | 200 000 MPa | `EscaleraService.vb:91` |
| Ec | 4700·√f'c MPa | `EscaleraService.vb:71` — [NSR-10 C.8.5.1] |
| fr | 0.62·√f'c MPa | `EscaleraService.vb:82` — [NSR-10 C.9.5.2.3, Ec. C.9-10] |
| Umbral C/D | `UMBRAL_CD = 0.895` (equivale a redondear a 2 cifras y comparar con 0.90) | `Funciones_00_Varias.vb:28` |
| Áreas de barra (`AreaRefuerzo`) | #2=32, #3=71, #4=129, #5=199, #6=284, #7=387, #8=510, #10=819 mm² | `Servicios/Funciones_Refuerzo.vb:5-27` (**⚠ difieren** de las del `CLAUDE.md` de ARCO: 32.3/71.0/129.4/199.7/284.3/387.1/509.7/817.4, y de CivilCode, §8) |

### 3.1 Nervios

#### 3.1.1 Agrupación y geometría [ARCO]
1. **Agrupación**: frames de sección "nervio" del mismo piso, colineales (tol 0.01) y
   contiguos (comparten nudo o separación ≤ 1.5 m) forman un nervio `NR-n`, ordenados
   por proyección sobre la dirección. `NervioService.vb:74-147`. Agrupación manual
   opcional `NervioService.vb:240-290`.
2. **Apoyos**: en cada nudo se busca el frame **no-nervio** más perpendicular
   (|sen θ| ≥ 0.5); `b_apoyo = b_sección/2` (semiancho). `NervioService.vb:153-233`.
3. **Paso automático** = mínima distancia perpendicular (> 0.05 m) desde el primer nudo
   del nervio al primer nudo de otro nervio del piso. `NervioService.vb:295-339`.
   No verifica paralelismo (un nervio perpendicular puede dar un "paso" espurio).

#### 3.1.2 Ancho efectivo de ala (sección T, solo M+)
[ARCO] `NervioService.vb:355-367`:

```
ln   = L − b_apoyo_I − b_apoyo_D            [m]  (b_apoyo ya es semiancho ⇒ luz libre)
       si ln ≤ 0 → ln = L
sw   = paso − bw                            [m]  (luz libre entre almas)
       si sw ≤ 0 → sw = 8·tf                (fallback sin paso)
vola = min(8·tf, sw/2, ln/8)
be   = bw + 2·vola
```

[NSR-10 C.8.12.2]: `be ≤ L/4` (L = luz del vano), ala sobresaliente a cada lado
`≤ 8·hf` y `≤ sw/2`. **⚠ DISCREPANCIA**: `ln/8` por lado es la regla de ACI 318-14/19
(Tabla 6.3.2.1); la de NSR-10 equivale a `vola ≤ (L/4 − bw)/2`. Diferencia pequeña
(ARCO usa luz libre y no resta `bw/2`), pero no es la regla de la norma. El
código cita "C.8.10.2", que en NSR-10 trata otro tema.

#### 3.1.3 Fuerzas en cara de apoyo y envolvente
[ARCO] `NervioService.vb:374-406, 427-476`. Por cada combinación de diseño y tramo:

```
x_I = b_apoyo_I ;  x_D = L − b_apoyo_D              (caras; b_apoyo = semiancho)
M_cara, V_cara  = interpolación lineal en las estaciones ETABS
V_d_I = V(x_I + d), V_d_D = V(x_D − d)   con d = h − rec  (si cabe; si no, V en cara)
M_max_pos = max(M(x_k)) para estaciones x_k ∈ [x_I, x_D]   (solo estaciones, sin interpolar)

Mu_neg_I = max_combos |min(M_cara_I, 0)|
Mu_pos_C = max_combos M_max_pos
Mu_neg_D = max_combos |min(M_cara_D, 0)|
Vu_I     = max_combos |V_d_I| ;  Vu_D = max_combos |V_d_D|
```

[NSR-10 C.11.1.3.1]: `Vu` a distancia `d` de la cara (apoyo que induce compresión).
OK. El código cita "§9.4.3.2" (ACI 318-19).
**Limitaciones**: el momento negativo solo se toma en las caras (un negativo máximo
dentro del vano, p. ej. junto a un voladizo, se ignora) y el positivo solo en
estaciones (no en la cara). Ver §10.

#### 3.1.4 Redistribución de momentos (opcional)
[ARCO] `NervioService.vb:651-674`:

```
fI, fD, fC ∈ [0, 0.20]
Mu_neg_I = Mu_neg_I_base·(1 − fI)
Mu_neg_D = Mu_neg_D_base·(1 − fD)
Mu_pos_C = Mu_pos_C_base + fI·Mu_neg_I_base + fD·Mu_neg_D_base
si fC > 0:  Mu_pos_C −= fC·Mu_pos_C_base ;  Mu_neg_I += fC·Mu_pos_C_base/2 ;  Mu_neg_D += ídem
```

[NSR-10 C.8.4]: el porcentaje máximo es `1000·εt` % con tope 20 %, y solo si
`εt ≥ 0.0075` en la sección donde se reduce el momento; los momentos redistribuidos
deben usarse para calcular los demás momentos del vano (equilibrio).
**⚠ DISCREPANCIA**: ARCO no calcula `εt`, solo limita a 20 %. El incremento de M+
como suma de ambos deltas es conservador (por estática, con carga uniforme el cambio
en el centro es ≈ (ΔM_I + ΔM_D)/2). `Vu` no se recalcula tras redistribuir.

#### 3.1.5 Flexión
[ARCO] `NervioService.vb:484-552`. Unidades: mm, N → kN·m.

```
d   = (h − rec)·1000                                [mm]   (rec defecto 40 mm)
ρmin = max(1.4/fy, 0.25·√f'c/fy)
As_min = ρmin·bw·d          (misma para M− y M+, ambos con bw)
c_max  = 0.003/(0.003+0.004)·d
As_max = 0.85·f'c·0.85·c_max·bw/fy                  (β1 = 0.85 fijo)

Negativo (rectangular bw):     a = As·fy/(0.85·f'c·bw);  φMn = 0.9·As·fy·(d − a/2)/1e6
Positivo:
  si no es T → igual con bw
  si es T:
    a_ala = As·fy/(0.85·f'c·be)
    a_ala ≤ tf  → φMn = 0.9·As·fy·(d − a_ala/2)/1e6
    a_ala > tf  → Cf = 0.85·f'c·(be − bw)·tf ;  Asw = As − Cf/fy
                  a_w = Asw·fy/(0.85·f'c·bw)
                  φMn = 0.9·[Asw·fy·(d − a_w/2) + Cf·(d − tf/2)]/1e6

As_req (Whitney):  (φ·fy²/(1.7·f'c·b))·As² − φ·fy·d·As + Mu = 0  → raíz menor
                   b = bw (M−) o be (M+ si es T). Si discriminante < 0 → 1.5·(φ·fy·d)/(φ·fy²/(1.7f'c b)) ("insuficiente")

C/D_M  (zona)  = φMn / Mu            (99 si Mu ≤ 0.001 → "no aplica")
C/D_As (zona)  = As_prov / max(As_req, As_min)   (informativo, NO entra al veredicto)
```

[NSR-10]: `As_min` C.10.5.1 (Ec. C.10-3); `As_max`/εt ≥ 0.004 C.10.3.5; φ = 0.90 solo
si `εt ≥ 0.005` (C.9.3.2.1 y C.10.3.4); β1 C.10.2.7.3; ala en tracción de T
estáticamente determinada C.10.5.2; excepción de 4/3·As_req C.10.5.3.
**⚠ DISCREPANCIAS**:
- `As_min` **no penaliza** el veredicto (el documento de criterios
  `criterios/05_nervios.html` §7 dice que sí: el código ganó, comentario en
  `NervioService.vb:525`).
- `As_max` se calcula pero no se verifica; `β1` fijo 0.85 sobreestima `As_max` para
  f'c > 28 MPa; φ = 0.9 sin chequear εt.
- `d = h − rec` (criterios dicen `h − rec − Øestribo − Ølong/2`).

#### 3.1.6 Cortante
[ARCO] `NervioService.vb:611-645`:

```
factor = 1.1  si 0 < paso ≤ 0.750 m,  si no 1.0        (paso c-c)
Vc  = factor·0.17·√f'c·bw·d/1000                      [kN]  (λ = 1)
Vs  = n_ramas·A_barra·fy·d/(s·1000)/1000              [kN]  (s en m → mm)
φVn = 0.75·(Vc + Vs)                                   (por extremo I y D)
C/D_V = φVn / Vu                                       (99 si Vu ≤ 0.001)
```

[NSR-10]: `Vc` C.11.2.1.1 (Ec. C.11-3); incremento del 10 % para viguetas de losas
nervadas **C.8.13.8**, aplicable solo a sistemas que cumplen C.8.13.1–C.8.13.3
(`bw ≥ 100 mm`, `h ≤ 3.5·bw` excluyendo loseta, **separación libre** entre nervios
≤ 750 mm — verificar valor y redacción NSR-10). `Vs` C.11.4.7.2; `Vs ≤ 0.66√f'c·bw·d`
C.11.4.7.9; `s ≤ d/2` C.11.4.5.1; las viguetas C.8.13 están exentas de `Av,min`
(C.11.4.6.1(b)).
**⚠ DISCREPANCIAS**: ARCO cita "C.13.3.5" y "C.22.5.5.1" (no son NSR-10); compara el
**paso c-c** (más estricto que la separación libre — conservador) y no verifica `bw`,
`h/bw`; no verifica `Vs,max` ni `s_max`.

#### 3.1.7 Veredicto del tramo
[ARCO] `NervioService.vb:726-730`:
`cumple = todas {C/D_M_I, C/D_M_C, C/D_M_D, C/D_V_I, C/D_V_D} ≥ UMBRAL_CD`.
Sentinelas: 99 = no aplica (cumple), 0 = demanda sin refuerzo (no cumple)
(`NervioReporteService.vb:72-106`). Agregación por nervio = mínimo de tramos
redondeado a 2 decimales (`NervioService.vb:775-831`). Sistema Patrón/Similar copia el
refuerzo del patrón a sus similares (`Form_11_Nervios.vb:2253-2271`).

#### 3.1.8 Lo que ARCO **no** hace en nervios (a cubrir en CivilCode — "nuevo")
- `h_min` [NSR-10 C.9.5.2.1, Tabla C.9.5(a)] para "vigas o losas nervadas en una
  dirección": simplemente apoyada `L/16`, un extremo continuo `L/18.5`, ambos `L/21`,
  voladizo `L/8`; factor `(0.4 + fy/700)` si fy ≠ 420.
- Deflexión con `Ie` de sección T (C.9.5.2.3/C.9.5.2.4) y límites Tabla C.9.5(b).
- Dimensiones C.8.13: `bw ≥ 100 mm`, `h ≤ 3.5·bw`, separación libre ≤ 750 mm,
  loseta `≥ max(sl/12, 50 mm)` (C.8.13.6.1; verificar mínimo NSR-10 — 45 o 50 mm),
  refuerzo de loseta perpendicular a los nervios ≥ retracción C.7.12 (C.8.13.6.2).
- Combinación `1.4D` (C.9.2.1, Ec. C.9-1): aquí no aplica porque las demandas vienen de
  ETABS con las combinaciones que el usuario seleccione.

### 3.2 Losa nervada en dos direcciones — método de coeficientes

#### 3.2.1 Caso de continuidad
[ARCO] `LosaService.DeterminarCaso` `LosaService.vb:39-100`. `La = min(L1, L2)`,
`Lb = max`; `ladoCortoEsX = (La = L1)` `Form_03_Losas.vb:93-112`.

| Caso ARCO | Bordes continuos | Comentario |
|---|---|---|
| 1 | ninguno | apoyo simple en los 4 bordes |
| 2 | los cuatro | |
| 3 | los dos bordes **cortos** (de longitud La) | solo hay M− en dirección b |
| 4 | dos bordes adyacentes | |
| 5 | los dos bordes **largos** | solo M− en dirección a |
| 6 | un borde (según orientación) | 3 discontinuos |
| 7 | un borde (el otro tipo) | 3 discontinuos |
| 8, 9 | tres bordes (uno discontinuo, largo o corto) | |
| 0 | algún borde sin marcar → **ningún caso** | 🐞 los coeficientes quedan en 0 sin aviso |

Equivalencia verificada contra la tabla original en las 162 combinaciones
(`ARCO.Tests/LosaServiceTests.vb:4-13`). La numeración coincide con la tabla clásica
ACI 318-63 (caso 1 = todos discontinuos, caso 2 = todos continuos).
**⚠ DISCREPANCIA de documentación**: `criterios/06_losas.html` §1.2 dice "Caso 1 =
cuatro bordes continuos, Caso 2 = discontinuos": es al revés; el código es el correcto.

#### 3.2.2 Cargas
[ARCO] `LosaService.vb:107-126`, `Form_03_Losas.vb:141-148`:

```
módulo_x = Sx + tw ;  módulo_y = Sy + tw                           [m]
V_loseta = e·módulo_x·módulo_y
V_nervios = tw·(Sx + Sy + tw)·(H_nervio − e)
pp = 24·(V_loseta + V_nervios)/(módulo_x·módulo_y)                 [kN/m²]
CM = C_impuesta + pp ;  CV = C_viva
Cu = 1.2·CM + 1.6·CV                                               [kN/m²]   (NSR-10 B.2.4 / C.9.2.1 Ec. C.9-2)
```

**🐞 / ⚠ `H_Nervio` inconsistente**: aquí `H_Nervio − e` (trata `H_Nervio` como altura
total), pero el diseño usa `h = H_Nervio + e_losa` (`Form_03_Losas.vb:257-260`) y el
tooltip dice "altura del nervio sin la loseta" (`Form_03_Losas.vb:287`). Con
`H_Nervio` = altura bajo loseta el peso propio queda subestimado en `24·tw·(Sx+Sy+tw)·e/A`.
**⚠** No se verifica `1.4·CM` (Ec. C.9-1), que gobierna si `CV < 0.125·CM`.
Los criterios HTML dan otra fórmula de peso propio (`tw·H/(Sx·Sy)`), desactualizada.

#### 3.2.3 Coeficientes
[ARCO] `Funciones_03_Losa.Coeficientes` `Funciones_03_Losa.vb:3-136`. Ocho tablas
(11 filas: m = 1.00, 0.95, …, 0.50 cada 0.05; columna 0 = m, columnas 1–9 = casos):
`Ca−, Cb−, CaD, CbD, CaL, CbL, qa, qb` (`qa`, `qb` = fracción de la carga que va en
cada dirección, `Wa`, `Wb` de ACI 318-63). Con `m = La/Lb`, interpolación lineal en el
intervalo `m_i ≥ m > m_{i+1}` (`Funciones_03_Losa.vb:106-131`, `Interpolar` :139-145).

- **🐞 Error de transcripción**: `Matriz_CaN` fila m = 0.85, caso 4 = **0.66**
  (`Funciones_03_Losa.vb:12`); la tabla ACI da **0.066** (la serie es 0.050, 0.055,
  0.060, 0.066, 0.071…). Afecta `Ca−` del caso 4 para 0.80 < m < 0.90: con m = 0.875
  ARCO da 0.360 en vez de 0.063 (≈ 5.7× el momento negativo en a).
- **🐞 m fuera de rango**: la condición estricta `m > m_{i+1}` hace que **m = 0.50
  exacto** no caiga en ningún intervalo; tampoco m < 0.5 (losa en una dirección). El
  arreglo queda en `Nothing` → coeficientes 0 → momentos 0 sin aviso.
- Se revisaron por muestreo las filas m = 1.0 y m = 0.5 de `CaN`, `CbN`, `CaD`, `qa`
  y coinciden con la tabla clásica. **Recomendación**: en CivilCode, transcribir de
  nuevo la tabla desde la fuente y probar las 11×9×8 celdas.

#### 3.2.4 Demandas por nervio
[ARCO] `LosaService.vb:146-182`. Con `Sa`, `Sb` las separaciones asociadas a cada
dirección (`Form_03_Losas.vb:150-155`: si `La = L1` → `Sa = S_1 = Sx`, `Sb = S_2 = Sy`;
si no, al revés) y anchos tributarios `ancho_a = Sa + tw`, `ancho_b = Sb + tw`:

```
Ma− = Ca−·Cu·La²·ancho_a                               [kN·m por nervio]
Mb− = Cb−·Cu·Lb²·ancho_b
Ma+ = (CaD·1.2·CM + CaL·1.6·CV)·La²·ancho_a
Mb+ = (CbD·1.2·CM + CbL·1.6·CV)·Lb²·ancho_b
Va  = qa·Cu·La/2·ancho_a                               [kN por nervio]
Vb  = qb·Cu·Lb/2·ancho_b
Franja de borde: todos /3   (ATercios, LosaService.vb:173-182)
```

Los momentos son **por nervio** (kN·m), no por metro como dicen los criterios HTML.
**⚠ Ancho tributario**: los nervios que trabajan en la dirección a (luz La) están
espaciados en la dirección **perpendicular**; si `Separacion_X` es la separación medida
a lo largo de X, el ancho tributario de los nervios que salvan la luz en X sería
`Sy + tw`, no `Sx + tw`. Depende de la definición de `T_S_1`; con `Sx = Sy` no importa.
Ver §10.

#### 3.2.5 Diseño a flexión por nervio
[ARCO] `Form_03_Losas.vb:257-270` con `DiseñoFlexion` (`Funciones_00_Varias.vb:68-109`):

```
b = tw·1000 ; H = (H_nervio + e)·1000 ; r = 20 mm ; d = H − r       [mm]
m  = fy/(0.85 f'c)
ρ  = [1 − √(1 − 2·m·Mu·1e6/(0.9·b·d²·fy))]/m
ρmin = max(0.002, 0.002)                     (losas: 0.002 fijo)
si ρ ≤ ρmin:  ρ = 1.33·ρ  si 1.33ρ < ρmin;   ρ = ρmin  si 1.33ρ > ρmin
As = ρ·b·d                                   [mm²]
```

Se diseñan **solo** las 4 demandas de la franja central: `Ma−`, `Ma+`, `Mb−`, `Mb+`
(T_As_C_LA, T_As_B_LA, T_As_C_LB, T_As_B_LB). La franja de borde y los cortantes
`Va`, `Vb` se reportan pero **no se diseñan ni verifican**. Positivo con sección
rectangular `bw` (conservador; ignora el ala). Cuantía mostrada = `As/(b·(h−20 mm))`.

[NSR-10]: losas nervadas → `As,min` de vigueta C.10.5.1 (`max(1.4/fy, 0.25√f'c/fy)`),
la excepción 4/3 C.10.5.3. **⚠ DISCREPANCIA**: ARCO usa 0.002 (ni 1.4/fy = 0.00333
ni la de losa maciza 0.0018 de C.10.5.4), y 1.33 en vez de 4/3. `pmax`
(0.75·ρb de ACI-95) se calcula y no se usa. Si el radicando es negativo (sección
insuficiente) el resultado es `NaN` sin aviso.

#### 3.2.6 Lo que ARCO no hace en losas (a cubrir — "nuevo")
- `h_min` losas en dos direcciones [NSR-10 C.9.5.3, Tabla C.9.5(c), Ec. C.9-12/C.9-13]
  y su aplicación a losas nervadas (inercia equivalente).
- Verificación de cortante del nervio con `Va`, `Vb` (C.11.2.1.1 + 10 % C.8.13.8).
- Diseño de la franja de borde y del acero de la loseta (C.8.13.6.2, C.7.12).
- El método de coeficientes (ACI 318-63 Método 3) **no** está en el articulado de
  NSR-10, que en C.13.5.1 admite cualquier procedimiento que cumpla equilibrio y
  compatibilidad (y C.13.6/C.13.7 para losas con vigas). Su uso es **[EMPRESA]**
  (práctica tradicional). Restricciones de aplicabilidad que sí cita el manual
  (`manual/08_losas.html`): bordes sobre vigas rígidas o muros, `0.5 ≤ m ≤ 1`,
  `CV ≤ 3·CM`; ARCO no las verifica.

### 3.3 Escaleras

#### 3.3.1 Espesor sugerido
[ARCO] `Form_04_Escaleras.vb:206-226, 679-689`:
`h_sugerido = múltiplo de 0.05 m más cercano a L_total/20` (busca entre 0.05 y 0.50).
[NSR-10 Tabla C.9.5(a)] losa maciza en una dirección simplemente apoyada: `L/20`
(fy = 420). **⚠** "Más cercano" puede redondear **hacia abajo** (L = 4.4 m → 0.22 →
0.20 < L/20). No hay verificación posterior de `h ≥ L/20` si el usuario cambia `h`.

#### 3.3.2 Cargas (por ancho de estudio `b`)
[ARCO] `EscaleraService.vb:19-31`:

```
θ        = atan(CH/huella)
PL       = h·γ_RC·b                                          [kN/m]
Imp_desc = C_imp·b
Imp_pelda= C_imp·b·(huella + CH)/huella          ([EMPRESA]: acabado de huella + contrahuella)
L        = C_viv·b
w_pp,incl = PL/cos θ + Imp_pelda
wu1 (tramo inclinado) = 1.2·w_pp,incl + 1.6·L
wu2 (descanso)        = 1.2·PL + 1.2·Imp_desc + 1.6·L
ws1 = w_pp,incl + L ;  ws2 = PL + Imp_desc + L               (servicio)
```

Todas las cargas en proyección horizontal. **🐞 Falta el peso de los peldaños**
(triángulos de concreto, `γ·CH/2` por m² horizontal ≈ 24·0.175/2 = 2.1 kN/m²); el
campo `P_Con` (peso del concreto simple) se lee del formulario y se guarda pero no
entra en ninguna fórmula. Salvo que el usuario lo incluya en `C_imp`, la carga muerta
del tramo inclinado queda subestimada. Solo `1.2D + 1.6L`; no se revisa `1.4D`.
Carga viva: NSR-10 Tabla B.4.2.1-1 según ocupación (el manual cita "4.8 kN/m², Tabla
A.5-1", referencia errónea).

#### 3.3.3 Modelo y diagramas
[ARCO] `Funciones_04_Escalera.vb:3-25`, `EscaleraService.vb:34-44`. Viga simplemente
apoyada de luz `L = L1 + L2` (horizontal), `wu1` en `[0, L1)`, `wu2` en `[L1, L]`:

```
R1 = [wu1·L1·(L2 + L1/2) + wu2·L2²/2]/L
M(x) = R1·x − wu1·x²/2                                   x < L1
M(x) = R1·x − wu1·L1·(x − L1/2) − wu2·(x − L1)²/2        x ≥ L1
V(x) = R1 − wu1·x  |  R1 − wu1·L1 − wu2·(x − L1)
```

Muestreo en `N_puntos + 1` divisiones (`For i = 0 To L Step L/(N+1)` con `Single`).
`Mu = round(max M(x_i), 2)` (máximo discreto); `Vu = max|V(x_i)|` = reacción mayor
(en el eje del apoyo, no a `d`: conservador frente a C.11.1.3.1).
**Hipótesis**: apoyo simple en ambos extremos (no hay continuidad ni descanso en ambos
extremos). Manual y criterios dicen que el usuario ingresa `wu1`, `wu2` y corrige por
`1/cos θ`; el código actual lo hace internamente (documentación desactualizada).

#### 3.3.4 Flexión
[ARCO] `EscaleraService.vb:53-57`:
`As = DiseñoFlexion(fy, f'c, b·1000, h·1000, rec·1000, Mu, 1.4/fy, 0.0033)` (§3.2.5,
ahora con `ρmin = max(1.4/fy, 0.0033)` = 0.00333 para fy = 420) y
`ρ = As/(b·(h − rec)·1e6)`. Separación requerida `s = min(0.45, A_barra/As)` [m]
(`Form_04_Escaleras.vb:328-340`) — **solo válida para b = 1.0 m**.
[NSR-10 C.10.5.4]: en losas de espesor uniforme `As,min` = acero de retracción
(C.7.12.2.1) y `s ≤ min(3h, 450 mm)` (C.7.6.5). **⚠** ARCO usa el `As,min` de vigas
(más exigente, **[EMPRESA]** de facto) y `s ≤ 450 mm` sin el `3h`.

#### 3.3.5 Cortante
[ARCO] `EscaleraService.vb:60-63`: `φVc = 0.75·0.17·√f'c·1000·(h − rec)·b` [kN]
(nombre de campo `Vc` pero ya incluye φ). Cumple si `φVc ≥ Vu`
(`Form_04_Escaleras.vb:466-474`) — umbral **1.0**, no `UMBRAL_CD`. Sin estribos
[NSR-10 C.11.2.1.1; losas exentas de `Av,min`, C.11.4.6.1(a)].

#### 3.3.6 Retracción y temperatura, doble capa
[ARCO] `EscaleraService.vb:47-50, 123-158`:

```
1) CalcularTemperatura: As_t = h·b·ρ_usuario·1e6                     (luego sobrescrito)
2) EvaluarDobleRefuerzo:
   doble = (h ≥ 0.20 m)  o  (ρ_flex > 0.5·ρ_bal),  ρ_bal = 0.85·0.85·(f'c/fy)·600/(600+fy)
   ρ_ret = 0.0018 si fy ≥ 420, si no 0.0020
   si doble:  As_temp = As_sup_req = (ρ_ret/2)·b·h·1e6    [mm²]   (por capa)
   si no:     As_temp = As_sup_req =  ρ_ret·b·h·1e6
   s_temp = min(0.45, A_barra_temp/As_temp)  ;  s_sup = min(0.45, A_barra_sup/As_sup_req)
```

[NSR-10 C.7.12.2.1]: ρ = 0.0020 (fy 280/350), 0.0018 (fy 420),
`0.0018·420/fy ≥ 0.0014` (fy > 420); `s ≤ min(5h, 450 mm)` (C.7.12.2.2).
**[EMPRESA]**: doble capa por `h ≥ 0.20 m` (el comentario cita ACI R.9.8.1; no es
requisito NSR-10 para losas) y por `ρ > 0.5ρ_bal` (β1 fijo 0.85).
**⚠/🐞**: (a) para fy > 420 usa 0.0018 en vez de `0.0018·420/fy`; (b) sin doble capa
igual exige `As_sup = ρ_ret·b·h` completo arriba (los criterios dicen que todo va
abajo); (c) la verificación de temperatura compara con `0.9·ρ_usuario·(0.5 si doble)`
(`Form_04_Escaleras.vb:346-353, 446-451`), es decir, con la cuantía **del usuario**,
no con `ρ_ret` usada para `As_temp`; (d) `s` asume `b = 1 m`; sin `5h`.

#### 3.3.7 Deflexiones
[ARCO] `EscaleraService.vb:66-116`, `Funciones_04_Escalera.vb:35-84`:

```
Ec = 4700√f'c [MPa] → ×1000 kN/m² ;  fr = 0.62√f'c ;  Ig = b·h³/12 ;  yt = h/2
Mcr = fr·1000·Ig/yt                                           [kN·m]  (C.9.5.2.3 Ec. C.9-9)
n = 200000/Ec ;  As = As_flex_requerido/1e6 [m²] ;  d = h − rec
c: b·c²/2 = n·As·(d − c) ;  Icr = b·c³/3 + n·As·(d − c)²
Ma = Mu  (¡momento MAYORADO!)
Ie = (Mcr/Ma)³·Ig + [1 − (Mcr/Ma)³]·Icr ≤ Ig   (Mcr/Ma ≤ 1)  (C.9.5.2.3 Ec. C.9-8)
w_eq = (ws1·L1 + ws2·L2)/L
δ_inm = 5/384·w_eq·L⁴/(Ec·Ie)·1000                             [mm]
δ_LP  = 2.0·δ_inm                                              (λΔ = 2 fijo)
Cumple: δ_inm ≤ L/360 ;  δ_LP ≤ L/480 (susceptible) o L/240
```

[NSR-10]: `Ie` con `Ma` **de servicio** (C.9.5.2.3); `λΔ = ξ/(1 + 50ρ')`, ξ = 2.0 a
5 años o más (C.9.5.2.5, Ec. C.9-11), aplicado a la deflexión por **carga sostenida**;
Tabla C.9.5(b): L/360 para la deflexión inmediata por **carga viva**; L/480 y L/240
para "la parte de la deflexión total que ocurre después de la unión de los elementos
no estructurales" (diferida por cargas sostenidas + inmediata por viva adicional).
**⚠ DISCREPANCIAS / 🐞**:
- `Ma = Mu` mayorado → `Ie` mayor de lo real (fisuración subestimada → deflexión
  **subestimada**, no conservador).
- `As` usado es el **requerido**, no el colocado.
- `δ_inm` incluye carga muerta + viva y se compara con L/360 (la norma limita solo la
  de carga viva → ARCO conservador ahí).
- `δ_LP = 2·δ_inm(total)` (multiplica también la viva no sostenida, y no suma la
  inmediata): no corresponde a la combinación de la Tabla C.9.5(b). Los criterios HTML
  dicen `λ = 2/(1 + 50ρ')`, el código no usa `ρ'`.
- `w_eq` promedio por longitud + fórmula de viga con carga uniforme: aproximación
  **[EMPRESA]**.

#### 3.3.8 Verificaciones con refuerzo colocado
[ARCO] `Form_04_Escaleras.vb:342-373, 405-424`:
`As_col = (b/s_col)·A_barra`; flexión cumple si `As_col ≥ 0.9·As_req`; refuerzo
superior si `As_sup_col ≥ 0.9·As_sup_req`; temperatura §3.3.6(c). **No** se calcula
`φMn/Mu` con el refuerzo colocado aunque los criterios lo describan.

---

## 4. Tabla de verificaciones

Convención: `cd = capacidad/demanda`, cumple si `cd ≥ UMBRAL_CD` (0.895 efectivo);
`ratio` con límite propio. "ARCO" indica si existe hoy; "nuevo" = propuesto.

### 4.1 Nervio

| id | Artículo NSR-10 | Demanda | Capacidad | C/D o ratio | Límite | ARCO |
|---|---|---|---|---|---|---|
| `joist.flex.neg.i` | C.10.2, C.9.3.2.1 | `Mu_neg_I` (cara) | `φMn` rect. `bw`, `As_sup_I` | cd | ≥ UMBRAL_CD | sí `NervioService.vb:513,526` |
| `joist.flex.pos.c` | C.10.2, C.8.12.2 | `Mu_pos_C` | `φMn` T (`be`, `tf`) o rect. | cd | ≥ UMBRAL_CD | sí :517-527 |
| `joist.flex.neg.d` | C.10.2 | `Mu_neg_D` | `φMn` `As_sup_D` | cd | ≥ UMBRAL_CD | sí :514,528 |
| `joist.shear.i` / `.d` | C.11.1.3.1, C.11.2.1.1, C.8.13.8 | `Vu` a `d` de la cara | `0.75·(1.1·Vc + Vs)` | cd | ≥ UMBRAL_CD | sí :611-635 |
| `joist.as_min.{i,c,d}` | C.10.5.1 (C.10.5.3) | `max(As_req, As_min)` | `As_prov` | ratio (ARCO lo llama C/D_As) | ≥ 1.0 (ARCO: informativo) | parcial :545-551 |
| `joist.as_max` / `joist.eps_t` | C.10.3.5, C.9.3.2 | `As_prov` | `As_max` (εt ≥ 0.004); φ según εt | ratio | ≤ 1.0 | calcula `As_max`, no verifica |
| `joist.vs_max` | C.11.4.7.9 | `Vs` | `0.66√f'c·bw·d` | ratio | ≤ 1.0 | nuevo |
| `joist.s_max` | C.11.4.5.1 | `s` | `min(d/2, 600)` | ratio | ≤ 1.0 | nuevo (si hay estribos) |
| `joist.dims` | C.8.13.2, C.8.13.3 | `bw`, `h/bw`, `sw` | 100 mm, 3.5, 750 mm | ratio | — | nuevo |
| `joist.topping` | C.8.13.6.1 | `tf` | `max(sw/12, 50 mm)` (verificar) | ratio | ≥ 1.0 | nuevo |
| `joist.h_min` | C.9.5.2.1, Tabla C.9.5(a) | `L/16…L/21` ·(0.4+fy/700) | `h` | ratio | ≥ 1.0 | nuevo |
| `joist.redistribution` | C.8.4 | `f` | `min(1000εt %, 20 %)`, εt ≥ 0.0075 | ratio | ≤ 1.0 | parcial (solo 20 %) |
| `joist.deflection` | C.9.5.2.3-5, Tabla C.9.5(b) | δ | L/360, L/480, L/240 | ratio | ≥ 1.0 | nuevo |

### 4.2 Losa nervada en dos direcciones (coeficientes)

| id | Artículo | Demanda | Capacidad | C/D o ratio | Límite | ARCO |
|---|---|---|---|---|---|---|
| `slab.method.applicability` | [EMPRESA] ACI 318-63 M3; C.13.5.1 | `m`, `CV/CM`, bordes definidos | 0.5 ≤ m ≤ 1, CV ≤ 3CM, caso ≠ 0 | flag | — | no (falla silenciosa) |
| `slab.flex.{a,b}.{neg,pos}.{central,edge}` | C.10.2, C.10.5.1/C.10.5.3 | `Ma±`, `Mb±` por nervio | `As_prov` vs `As_req` | ratio `As_prov/As_req` | ≥ 0.9 [EMPRESA] | sí, solo franja central, sugerencia de barras `Form_03_Losas.vb:290-332` |
| `slab.flex.cd` | C.10.2 | `M` | `φMn(As_prov)` | cd | ≥ UMBRAL_CD | nuevo (preferible a 0.9·As) |
| `slab.shear.{a,b}` | C.11.2.1.1, C.8.13.8 | `Va`, `Vb` por nervio (a `d`) | `0.75·1.1·Vc` | cd | ≥ UMBRAL_CD | nuevo (ARCO solo reporta V) |
| `slab.rho_max` | C.10.3.5 | `As` | `As_max` | ratio | ≤ 1.0 | nuevo (criterios citan 0.04, no implementado) |
| `slab.h_min` | C.9.5.3, Tabla C.9.5(c) | `h_min` | `h` equivalente | ratio | ≥ 1.0 | nuevo |
| `slab.topping.temp` | C.8.13.6.2, C.7.12.2.1 | `ρ_ret·b·tf` | `As` loseta | ratio | ≥ 1.0 | nuevo |
| `slab.load.1_4D` | C.9.2.1 Ec. C.9-1 | `1.4·CM` | — | gobierna si mayor | — | nuevo |

### 4.3 Escalera

| id | Artículo | Demanda | Capacidad | C/D o ratio | Límite | ARCO |
|---|---|---|---|---|---|---|
| `stair.h_min` | C.9.5.2.1, Tabla C.9.5(a) | `L/20` (·(0.4+fy/700)) | `h` | ratio | ≥ 1.0 | solo sugiere `h` `Form_04_Escaleras.vb:210` |
| `stair.flex.as` | C.10.2, C.10.5.4 | `As_req` | `As_col = b/s·A_b` | ratio | ≥ 0.9 [EMPRESA] | sí `Form_04_Escaleras.vb:365` |
| `stair.flex.cd` | C.10.2 | `Mu` | `φMn(As_col)` | cd | ≥ UMBRAL_CD | nuevo (criterios lo describen; código no) |
| `stair.shear` | C.11.2.1.1 | `Vu` (ARCO: en el eje) | `φVc` | cd | ARCO: ≥ 1.0 → contrato: UMBRAL_CD | sí `Form_04_Escaleras.vb:468` |
| `stair.temp` | C.7.12.2.1 | `ρ_ret` (/2 si doble capa) | `ρ_col` | ratio | ≥ 0.9 [EMPRESA] | sí (con la cuantía del usuario, §3.3.6) |
| `stair.top_layer` | [EMPRESA] | `As_sup_req` | `As_sup_col` | ratio | ≥ 0.9 [EMPRESA] | sí `Form_04_Escaleras.vb:414` |
| `stair.s_max.flex` | C.7.6.5 | `s` | `min(3h, 450 mm)` | ratio | ≤ 1.0 | parcial (solo 450) |
| `stair.s_max.temp` | C.7.12.2.2 | `s` | `min(5h, 450 mm)` | ratio | ≤ 1.0 | parcial (solo 450) |
| `stair.defl.immediate` | C.9.5.2.3, Tabla C.9.5(b) | `δ_inm` | `L/360` | ratio `δ_adm/δ` | ≥ 1.0 | sí (con D+L y Ma mayorado) |
| `stair.defl.long_term` | C.9.5.2.5, Tabla C.9.5(b) | `δ_LP` | `L/480` o `L/240` | ratio | ≥ 1.0 | sí (λ = 2 sobre total) |

---

## 5. Selección de refuerzo, detallado y despiece

### 5.1 Nervio
- **ARCO no propone refuerzo**: el usuario ingresa por zona (Izq/Centro/Der)
  calibre→cantidad y estribos (ramas, barra, separación). La UI ofrece `#2…#10`
  (`Form_11_Nervios.vb:26`); defecto estribos 2 ramas @ 0.15 m.
- Superior Izq/Der resisten M−; inferior Centro resiste M+. No hay cortes de barras,
  longitudes de desarrollo, ganchos ni continuidad de barras entre tramos.
- Patrón/Similar: copia refuerzo del nervio patrón a similares (`Form_11_Nervios.vb:2253`).
- **Propuesta CivilCode (`design`)**: por zona, menor nº de barras (1–3 por nervio,
  #3–#6) con `As ≥ max(As_req, As_min)` y `cd ≥ UMBRAL_CD`; barra inferior **continua**
  (al menos 1, C.12.11.1: 1/3 del As+ en vanos continuos llega al apoyo); estribo
  sencillo de 1 rama (gancho) o 2 ramas según `bw`; `s ≤ d/2`. Longitudes de corte por
  C.12.10/C.12.12 y desarrollo C.12.2 → fuera de ARCO ("nuevo").

### 5.2 Losa nervada (coeficientes)
`Form_03_Losas.vb:290-332`:
```
n = round(As_req/A_barra)          (redondeo bancario de .NET: 0.5 → 0)
si n·A_barra < 0.9·As_req → n = n + 1
```
Barra por defecto: índice 2 del combo (#4 si la lista es #2,#3,#4…; verificar en el
designer). Una barra por dirección por nervio; mismo `d` en ambas direcciones (no
resta la capa cruzada). **[EMPRESA]** tolerancia del 10 % (`As_prov ≥ 0.9·As_req`).

### 5.3 Escalera
- Refuerzo principal longitudinal inferior `#N @ s`, `s_req = min(0.45, A_b/As)`
  (barra por defecto índice 2); repartición/temperatura transversal `#N @ s`
  (defecto índice 1); capa superior si "doble".
- Detallado no modelado: anclaje en apoyos, quiebre del refuerzo inferior en el
  cambio de pendiente (ángulo entrante: el refuerzo debe cruzarse, no doblarse
  siguiendo la cara interior), acero negativo nominal en apoyos.
- **[EMPRESA]** criterio de doble capa (§3.3.6).

---

## 6. Criterios de empresa (no normativos)

| # | Criterio | Dónde | Comentario |
|---|---|---|---|
| E1 | `UMBRAL_CD = 0.895` (≈ 0.90 redondeado): C/D entre 0.90 y 1.0 = "Adecuado" | `Funciones_00_Varias.vb:28` | El contrato dice 0.90 configurable; ARCO usa 0.895 para que "0.90" impreso cumpla. Los colores de `Form_11_Nervios.vb:961, 1662, 2048, 2052` usan 0.9 literal. |
| E2 | Aceptar `As_prov ≥ 0.9·As_req` (losas, escaleras, temperatura, capa superior) | `Form_03_Losas.vb:293`, `Form_04_Escaleras.vb:349,365,414` | Justificación en `criterios/06_losas.html` §6. |
| E3 | Doble capa en escaleras si `h ≥ 0.20 m` o `ρ > 0.5·ρ_bal` | `EscaleraService.vb:126-131` | ACI R.9.8.1 citado; no es NSR-10. |
| E4 | `ρmin = max(1.4/fy, 0.0033)` en escaleras (losa maciza) | `EscaleraService.vb:55` | Más exigente que C.10.5.4. |
| E5 | `ρmin = 0.002` en nervios de losa por coeficientes | `Form_03_Losas.vb:257-260` | Ni C.10.5.1 ni C.10.5.4. |
| E6 | Regla `1.33·ρ` (≈ 4/3) | `Funciones_00_Varias.vb:100-106` | Basada en C.10.5.3. |
| E7 | Recubrimiento fijo 20 mm a centroide en losas por coeficientes | `Form_03_Losas.vb:257` | |
| E8 | Acabado de peldaño `C_imp·(huella + CH)/huella` | `EscaleraService.vb:23` | |
| E9 | Carga equivalente por longitud y deflexión con `5wL⁴/384EI` | `Funciones_04_Escalera.vb:71-84` | |
| E10 | `h_sugerido = L/20` redondeado a 0.05 m | `Form_04_Escaleras.vb:210,679` | |
| E11 | Incremento de `Vc` solo si **paso c-c** ≤ 750 mm | `NervioService.vb:620` | Más estricto que la norma (separación libre). |
| E12 | Redistribución M+ → apoyos (`FactorRedist_C`) repartida 50/50 | `NervioService.vb:667-673` | |
| E13 | Sentinelas: 99 = no aplica, 0 = demanda sin refuerzo; C/D de nervio redondeado a 2 decimales | `NervioService.vb:762-783`, `NervioReporteService.vb:72-106` | Mapear a `cd = None` (no aplica) en el contrato. |
| E14 | Estado de nervio Revisar › Pendiente › OK | `NervioReporteService.vb:158-235` | → `status: fail / warn / ok`. |
| E15 | Franja de borde = 1/3 de la central | `LosaService.vb:173` | Es parte del método ACI 318-63. |

---

## 7. Casos de referencia para tests (valores concretos)

Todos calculados replicando las fórmulas de ARCO (doble precisión; ARCO usa `Single`
en losas/escaleras → tolerancia 1 %). Áreas de `AreaRefuerzo` (#2 = 32, #4 = 129,
#5 = 199, #6 = 284 mm²).

### 7.1 Nervio — `J-1` (T, paso ≤ 750)
Entrada: `bw = 0.12`, `h = 0.45`, `rec = 0.04` (→ `d = 410 mm`), `f'c = 21`, `fy = 420`,
`tf = 0.05`, `paso = 0.70`, `L = 6.0`, `b_apoyo_I = b_apoyo_D = 0.15` (semianchos),
`EsSeccionT = True`. Refuerzo: sup I = 2#4 (258 mm²), inf C = 2#5 (398 mm²),
estribo zona I: 1 rama #2 @ 0.15. Demandas: `Mu_neg_I = 30`, `Mu_pos_C = 25` kN·m,
`Vu_I = 35` kN.

| Magnitud | Valor esperado |
|---|---|
| ρmin, As_min | 0.003333, 164.0 mm² |
| As_max (β1 = 0.85) | 761.7 mm² |
| ln, sw, vola, be | 5.70, 0.58, 0.29 (gobierna sw/2), **0.70 m** |
| M−: a, φMn, C/D | 50.59 mm, **37.52 kN·m**, **1.251** |
| M+: a_ala (≤ tf) , φMn, C/D | 13.38 mm, **60.68 kN·m**, **2.427** |
| As_req M− (b = bw) / M+ (b = be) | 203.5 / 162.4 mm² → C/D_As = 258/203.5 = 1.268; 398/164.0 = 2.427 |
| Vc (×1.1), φVc | 42.16, 31.62 kN |
| Vs, φVn, C/D | 36.74, **59.17 kN**, **1.691** |
| Veredicto | Cumple |

### 7.2 Nervio — `J-2` (eje neutro en el alma)
Mismos `bw, h, d, f'c, fy`, `be = 0.30`, `tf = 0.05`, inf = 3#6 (852 mm²):
`a_ala = 66.9 > 50` → `Cf = 160 650 N`, `Asw = 469.5 mm²`, `a_w = 92.06 mm`,
**`φMn = 120.26 kN·m`**.

### 7.3 Nervio — sentinelas y veredicto (de `ARCO.Tests/NervioCDPlantaTests.vb`, `NervioReporteServiceTests.vb`)
- `C/D = 99` se ignora (no aplica); `{1.1, 0.88, 99}` → C/D flexión del tramo 0.88.
- `Ref_Modificado = False` → C/D = 0 ("sin cálculo").
- C/D = 0 con demanda > 0 = no cumple (`ZonaCD_CeroEsDemandaSinRefuerzo_NoCumple`).

### 7.4 Losa — `S-1` (caso 2, m = 0.8)
Entrada: `e = 0.05`, `H_nervio = 0.30`, `tw = 0.10`, `Sx = Sy = 0.50`, `L1 = 4.0`,
`L2 = 5.0`, los 4 bordes continuos, `C_imp = 3.0`, `CV = 1.8 kN/m²`, `f'c = 21`,
`fy = 420`.

| Magnitud | Valor esperado |
|---|---|
| Caso, La, Lb, m | 2, 4.0, 5.0, 0.80 |
| Coef. (Ca−, Cb−, CaD, CbD, CaL, CbL, qa, qb) | 0.065, 0.027, 0.026, 0.011, 0.041, 0.017, 0.71, 0.29 |
| pp (fórmula ARCO) | 3.0333 kN/m² (`LosaServiceTests.vb:104-107`) |
| CM, Cu | 6.0333, 10.120 kN/m² |
| Ma−, Mb−, Ma+, Mb+ (por nervio, franja central) | **6.315, 4.099, 2.941, 1.929 kN·m** |
| Va, Vb | **8.622, 4.402 kN** |
| Franja de borde | /3 de cada valor |
| As (b = 100, h = 350, r = 20 → d = 330) Ma−, Ma+, Mb−, Mb+ | **66.0** (ρmin gobierna), **31.6**, **44.2**, **20.7 mm²** (regla 1.33ρ) |
| Barras #4 propuestas | 1 en las cuatro |

Pruebas existentes reutilizables: `LosaServiceTests.vb` (casos 1–9 por orientación,
pp = 3.0333, `CargaUltima(5,2) = 9.2`, demandas con coeficientes unitarios: Ma− = 88.32,
Va = 11.04, Mb− = 138.0, Ma+ (solo CaD) = 57.6).

### 7.5 Losa — `S-2` (regresión del bug de la tabla)
Caso 4, m = 0.875: ARCO da `Ca− = 0.360`; valor correcto de tabla **0.063**. El test
de CivilCode debe esperar 0.063 y dejar documentado que ARCO difiere.
Caso cualquiera, m = 0.50 exacto: ARCO devuelve 0; esperado = valores de la fila 0.50.

### 7.6 Escalera — `E-1` (fixture de `ServiciosModulosMenoresTests.vb:16-21`)
`f'c = 21`, `fy = 420`, `C_imp = 1.5`, `C_viv = 3`, `γ_RC = 24`, `huella = 0.28`,
`CH = 0.175`, `L1 = 2.8`, `L2 = 1.2`, `b = 1.0`, `rec = 0.03`, `h = 0.15`, `N_puntos = 50`.

| Magnitud | h = 0.15 | h = 0.20 |
|---|---|---|
| wu1, wu2 [kN/m] | 12.819, 10.920 | 14.517, 12.360 |
| R1, R2 [kN] | 25.297, 23.701 | 28.647, 26.834 |
| Mu (máx. discreto) [kN·m] | **24.96** | **28.26** |
| As [mm²/m], ρ | **583.7**, 0.00486 | **566.7**, 0.00333 (ρmin) |
| φVc vs Vu [kN] | **70.11** vs 25.30 → cumple | 99.33 vs 28.65 |
| Mcr [kN·m], Icr, Ie [m⁴] | 10.654, 5.286e-5, 7.062e-5 | 18.941, 1.100e-4, 2.776e-4 |
| w_eq [kN/m] | 9.208 | 10.559 |
| δ_inm / L/360 [mm] | **20.18 / 11.11 → no cumple** | 5.89 / 11.11 → cumple |
| δ_LP / L/480 / L/240 [mm] | 40.36 / 8.33 / 16.67 → no cumple | 11.77 / 8.33 / 16.67 → no cumple (L/480), cumple (L/240) |
| As_temp (capa única / doble por capa) [mm²] | 270 / — | — / **180** (h ≥ 0.20 → doble) |
| h_sugerido | 0.20 (L/20) | |

Fijados por ARCO: `Wu_Descanso = 1.2·3.6 + 1.2·1.5 + 1.6·3`; `φVc = 0.75·0.17·√21·1000·0.12`;
`δ_LP = 2·δ_inm`; `Delta_Adm_480 = 4/240·1000` con `ElementosSusceptibles = False`;
doble capa con `h = 0.22` → `As_temp = 0.0009·0.22·1e6 = 198 mm²`, `s = round(min(0.45, 71/198), 2) = 0.36`.

---

## 8. Comparación con CivilCode actual

| Pieza | CivilCode (`packages/engine/src/engine/…`) | Reutilizable para | Brecha |
|---|---|---|---|
| Flexión rectangular | `building/design/beam_check.py:129-216` `design_flexure` (As_req, As_min, As_max con β1 variable) | M− del nervio; franjas de losa con `b = 1 m`; escalera | Devuelve `dcr = Mu/φMn` (D/C, inverso al contrato) y `ok = dcr ≤ 1.0` (no `UMBRAL_CD`); `cover` = a centroide (65 mm por defecto); sin sección T; `As_min` de viga (no C.10.5.4 para losas); cita "C.9.6.1", "C.9.7.3.3" (numeración ACI-19). |
| Capacidad con barras reales | `beam_designer.py:256-282` (`_compute_d_eff`, `_phi_mn_placed`) | `check` de nervio | Solo rectangular; estribo #3 fijo. |
| Cortante simple | `beam_check.py:222-276` `design_shear` | — | Estribo #3/2 ramas y fy fijos, `Av,min` siempre (nervios y losas exentos), sin factor 1.1. |
| Cortante completo | `sections/shear.py:107-140, 261+` `compute_shear_check` (Vc C.11.2.1.1, Vs, Vs,max, s_max, Av,min) | Nervio y escalera | `ElementKind` sin `"joist"`/`"slab"`; agregar factor 1.1 (C.8.13.8) y exención de `Av,min`. |
| Servicio | `sections/serviceability.py:83-104, 205+` (Ec, fr, Icr numérico incluso para `TShape`, Ie Branson) | Deflexiones de escalera y nervio (Icr de T) | No calcula δ, λΔ, límites Tabla C.9.5(b) ni Ie promedio de vanos continuos. |
| Selección de barras | `building/design/rebar_selector.py:373+` `select_beam_bars` | Base para nervio | Mínimo 2 barras por cara (C.18.6.3, sísmico) y mínimo #4: no aplica a nervios (1 barra #3 es usual). Falta selector "barra @ s" para losas/escaleras. |
| Catálogo de barras | `rebar_selector.BARS` (#4 = 127, #5 = 200) vs `sections/reinforcement.BAR_AREAS_MM2` (#4 = 129, #5 = 199) | | **Dos catálogos distintos en CivilCode**, y distintos de ARCO `AreaRefuerzo` y del `CLAUDE.md` de ARCO. El contrato exige "igualdad exacta en selección de barras": hay que fijar uno. Falta #2 (32 mm², usado en estribos de nervio). |
| Combinaciones | `building/design/combinations.py` | Losa/escalera (`1.4D`, `1.2D+1.6L`) | |
| Losas, nervios, escaleras | — | — | No existe nada; tampoco `engine/design/types.py` ni `registry` del contrato. |

---

## 9. Propuesta de módulos según el contrato

Estructura común (contrato §"Estructura de un módulo"); todos con
`code = "NSR-10"`, `version = "0.1.0"`, gravitacionales (ignoran `dissipation`).
Funciones puras compartidas en `engine/design/common/` (nuevo):
`flexure.py` (rect./T, `As_req`, `φ(εt)`, β1), `shear.py` (envoltorio de
`sections/shear.py` con `joist_factor` y exención de `Av,min`), `deflection.py`
(Ie, δ, λΔ, límites), `temperature.py` (C.7.12.2.1), `bar_spacing.py` (barra @ s),
`hmin.py` (Tabla C.9.5(a)/(c)).

### 9.1 `engine.design.joist`
```
engine/design/joist/
  __init__.py        # JoistModule(element_type="joist"), registro
  inputs.py          # JoistGeometry(bw_m, h_m, tf_m, spacing_m, length_m,
                     #   support_half_width_i_m, support_half_width_j_m, is_T)
                     # JoistReinforcement(top_i, top_j, bottom_c: dict[bar,int],
                     #   stirrups_i/j: (bar, legs, s_m) | None)
                     # JoistOptions(redistribution_i/j/c, cover_to_centroid_mm, joist_factor_rule)
  demands.py         # cara de apoyo, V a d, M+ entre caras, envolvente, redistribución (C.8.4 con εt)
  geometry.py        # be (C.8.12.2 + opción ACI ln/8 configurable), límites C.8.13
  flexure.py         # checks joist.flex.*, as_min, as_max/eps_t
  shear.py           # joist.shear.* (factor 1.1), vs_max, s_max
  serviceability.py  # h_min, deflexión (nuevo)
  designer.py        # design(): propone barras por zona; check(): refuerzo dado
tests/design/joist/  # J-1, J-2, sentinelas (§7.1-7.3)
```
Salida: un `DesignResult` por **tramo**; el agregado por nervio (mínimo, gobierna,
Revisar/Pendiente/OK) se hace en el worker o en un helper `summarize_joist(results)`.

### 9.2 `engine.design.slab`
```
engine/design/slab/
  __init__.py
  inputs.py          # RibbedSlabGeometry(t_topping, rib_height_below_topping, rib_width,
                     #   spacing_x, spacing_y, Lx, Ly, edges: 4×{continuous,discontinuous})
  coefficients.py    # tablas ACI 318-63 M3 (transcribir de nuevo, 0.066 corregido),
                     #   determine_case(), interpolate(m) con m ∈ [0.5, 1.0] inclusivo
  loads.py           # peso propio (una sola definición de H), 1.4D y 1.2D+1.6L
  demands.py         # Ma±, Mb±, Va, Vb por nervio; franjas central y de borde
  designer.py        # As por nervio/franja (flexión del nervio, T opcional),
                     #   cortante, loseta, h_min; check(): cd con φMn real
tests/design/slab/   # S-1, S-2, + los de LosaServiceTests
```
`method` = `"coefficients"` (criterio de empresa explícito en el `trace`); dejar
espacio para `"fem_strips"` (franjas desde shells de ETABS) en el futuro.

### 9.3 `engine.design.stair`
```
engine/design/stair/
  __init__.py
  inputs.py          # StairGeometry(tread, riser, n_steps, L_flight, L_landing, h, b_design,
                     #   landing_side: "end" | "start" | "both")
  loads.py           # PL/cosθ, peldaños (γ·CH/2, opcional para reproducir ARCO),
                     #   acabados (factor (H+CH)/H), 1.4D / 1.2D+1.6L
  analysis.py        # viga simplemente apoyada a trozos: M(x), V(x), Mmax analítico
  designer.py        # As, φMn(As_col), φVc (Vu a d opcional), temperatura, doble capa [EMPRESA],
                     #   s_max (3h/5h/450), h_min, deflexión con Ma de servicio
tests/design/stair/  # E-1 (h = 0.15 y 0.20) en modo "compat ARCO" y en modo "NSR-10"
```
Para el contrato "misma entrada ⇒ misma salida" y la validación cruzada al 1 %, cada
discrepancia de §3 marcada ⚠/🐞 debe resolverse con el ingeniero (§10) y, si se
decide conservar el comportamiento ARCO, exponerlo como opción `arco_compat=True` en
`DesignOptions.company_criteria`, nunca como valor por defecto silencioso.

---

## 10. Dudas para el ingeniero

**Generales**
1. ¿Umbral C/D 0.895 (ARCO) o 0.90 (contrato)? ¿Aplicar también a escaleras/losas
   (hoy usan 1.0 en cortante y 0.9·As en flexión)?
2. Catálogo único de áreas: ¿ARCO `AreaRefuerzo` (129/199/510/819), `CLAUDE.md` de ARCO
   (129.4/199.7/509.7/817.4) o NSR-10 Tabla C.3.5.3-2? CivilCode tiene dos distintos.
3. ¿Citar siempre numeración NSR-10 (C.10.5.1, C.11.2.1.1, C.8.13.8, C.11.1.3.1,
   C.10.3.5)? ARCO y CivilCode citan numeración ACI 318-19.

**Nervios**
4. `Recubrimiento`: ¿es distancia a centroide (como calcula el código, d = h − 0.04) o
   recubrimiento libre (como dice el manual)? Si es libre, `d` está sobreestimado.
5. ¿Incremento 1.1 de `Vc` con paso c-c ≤ 750 (ARCO) o separación libre ≤ 750 (norma)?
   ¿Verificar `bw ≥ 100 mm` y `h ≤ 3.5bw` como condición para aplicarlo?
6. `be`: ¿regla NSR-10 C.8.12.2 (L/4) o la de ACI 318-19 (ln/8) que usa ARCO?
7. ¿Debe `As_min` entrar al veredicto (criterios HTML dicen sí, código no)?
8. Redistribución: ¿limitar a `1000·εt` % con εt ≥ 0.0075 (C.8.4)? ¿Mantener la
   redistribución M+ → apoyos (`FactorRedist_C`)?
9. ¿Agregar M− máximo dentro del vano (voladizos, inversión) y verificación de
   deflexiones y `h_min` (Tabla C.9.5(a): L/16, L/18.5, L/21, L/8)?
10. NSR-10 C.8.13: confirmar valores colombianos de loseta mínima (45 o 50 mm) y
    separación libre máxima, y si la empresa exige riostras/viguetas transversales.

**Losas (coeficientes)**
11. `H_Nervio`: ¿altura total o bajo la loseta? (peso propio y diseño hoy se contradicen.)
12. ¿`Separacion_X` es la separación medida a lo largo de X (y entonces el ancho
    tributario de `Ma` debería usar `Sy`) o la de los nervios paralelos a X?
13. Confirmar el bug `0.66 → 0.066` (caso 4, m = 0.85) y el tratamiento de m = 0.5 y
    m < 0.5 (¿avisar y pasar a una dirección?).
14. `ρmin = 0.002` y `rec = 20 mm` fijos: ¿criterio deliberado o se pasa a C.10.5.1 y
    recubrimiento configurable?
15. ¿Diseñar franja de borde, cortante del nervio y acero de loseta (hoy no)?
16. ¿Se mantiene el método de coeficientes como criterio de empresa o se migra a
    franjas desde ETABS?
17. Estado de proyecto: al recalcular en `Form_03_Losas` las listas de resultados no se
    limpian (`Form_03_Losas.vb:117-130, 168-172`) y el diseño lee los índices 0–5 del
    **primer** cálculo (🐞 posible). ¿Se observó en uso?

**Escaleras**
18. Peso de los peldaños: ¿se espera que el usuario lo incluya en `C_imp`? `P_Con` no se
    usa (🐞 posible).
19. Deflexiones: ¿usar `Ma` de servicio, `As` colocado, λΔ sobre carga sostenida y la
    combinación correcta de la Tabla C.9.5(b)? Hoy `Ma = Mu` mayorado (no conservador)
    y `δ_LP = 2·δ_inm(D+L)`.
20. Temperatura: ¿la verificación debe usar `ρ_ret` normativo (hoy usa la cuantía del
    usuario) y `0.0018·420/fy` para fy > 420? Sin doble capa, ¿hay acero superior?
21. `s_req = A_b/As` solo vale con `b = 1 m`: ¿se permite `A_Estudio ≠ 1`?
22. `h_sugerido` redondea al múltiplo de 0.05 **más cercano** (puede quedar < L/20):
    ¿redondear hacia arriba y verificar `h ≥ L/20`?
23. ¿Otros esquemas (descanso al inicio, dos descansos, apoyos con continuidad)?
24. ¿Mantener doble capa por `h ≥ 0.20 m` y `ρ > 0.5ρ_bal`?

---

## 11. Índice de referencias a código ARCO (file:line)

Base: `C:\00_PERSONALES\00_PROGRAMAS\04_ARCO\ARCO_Programa\`.

**Comunes**
- `CLAUDE.md:69` áreas de barra documentadas; `:73-80` umbral único; `:713-722` reporte de nervios; `:724-737` servicios de escaleras.
- `DiagramaInteracción/Funciones/Funciones_00_Varias.vb:28` `UMBRAL_CD = 0.895`; `:68-109` `DiseñoFlexion`.
- `DiagramaInteracción/Servicios/Funciones_Refuerzo.vb:5-27` `AreaRefuerzo`; `:29+` `DiametroRefuerzo`.

**Nervios**
- `DiagramaInteracción/Formularios/11_Nervios/NervioService.vb`
  - `:74-147` auto-agrupación; `:153-233` apoyos (semiancho); `:240-290` grupos manuales
  - `:295-339` paso automático; `:355-367` `CalcularBe`
  - `:374-406` fuerzas en cara y V a d; `:408-422` interpolación
  - `:427-476` envolventes y demandas
  - `:484-552` flexión; `:556-566` `AsRequerido`; `:569-574` `AreaZona`; `:577-583` φMn rect.; `:586-604` φMn T
  - `:611-635` cortante (factor 1.1 en `:620`); `:638-645` `VsZona`
  - `:651-674` redistribución; `:687-718` `DesignarNervios`; `:726-730` `CumpleTramo`
  - `:762-831` C/D agregados y sentinelas
- `DiagramaInteracción/Clases/Nervios/cNervios.vb:62-73` `Tf_Losa`, `Paso_Nervios`; `:84-232` `cFrameNervio`; `:211-221` `d_sup/d_inf`; `:224-232` defectos (fc 21, fy 420, rec 0.04); `:244-262` `cComboNervio`.
- `DiagramaInteracción/Formularios/11_Nervios/Form_11_Nervios.vb:26` calibres; `:355-360` paso auto + tf; `:495-511` Calcular; `:824-825` defectos de estribo; `:954-968` colores 0.9 literal; `:1138-1167` `RecalcularDemandas`; `:1185-1205` `RecalcularFrame`; `:1662, :2048-2052` 0.9 literal; `:2253-2271` Patrón→Similar.
- `DiagramaInteracción/Formularios/11_Nervios/NervioReporteService.vb:10-18, 72-106, 158-235`.
- `ARCO.Tests/NervioCDPlantaTests.vb:19-84`; `ARCO.Tests/NervioReporteServiceTests.vb:32-161`.
- Docs: `DiagramaInteracción/Documentacion/criterios/05_nervios.html`, `manual/07_nervios.html` (mencionan 5 puntos por vano y penalización por As_min que el código no hace).

**Losas**
- `DiagramaInteracción/Formularios/03_Losas/LosaService.vb:39-100` `DeterminarCaso`; `:107-121` `PesoPropioLosa`; `:124-126` `CargaUltima`; `:146-167` demandas franja central; `:173-182` `ATercios`.
- `DiagramaInteracción/Funciones/Funciones_03_Losa.vb:3-136` `Coeficientes` (tablas `:9-103`; **bug 0.66 en `:12`**; interpolación `:106-131`); `:139-145` `Interpolar`.
- `DiagramaInteracción/Formularios/03_Losas/Form_03_Losas.vb:60-186` `Button2_Click` (La/Lb `:93-104`, caso `:108-112`, listas sin limpiar `:117-130, 168-172`, Sa/Sb `:150-155`); `:240-277` `Rellenar` (diseño `:257-260`, cuantías `:267-270`); `:287` tooltip H_Nervio; `:290-332` nº de barras.
- `DiagramaInteracción/Clases/Losas/Proyecto_Losas.vb:9-40`.
- `ARCO.Tests/LosaServiceTests.vb:27-185`.
- Docs: `criterios/06_losas.html` (casos 1/2 invertidos, fórmula de pp y método iterativo distintos del código), `manual/08_losas.html`.

**Escaleras**
- `DiagramaInteracción/Formularios/04_Escaleras/EscaleraService.vb:19-31` cargas; `:34-44` diagramas; `:47-50` temperatura; `:53-57` flexión; `:60-63` cortante; `:66-116` deflexiones; `:123-158` doble capa/retracción.
- `DiagramaInteracción/Funciones/Funciones_04_Escalera.vb:3-13` `MomentoEscalera`; `:15-25` `CortanteEscalera`; `:35-37` `CalcularIg`; `:43-54` `CalcularIcr`; `:60-65` `CalcularIe`; `:71-74` `CalcularDeflexion`; `:80-84` `CargaEquivalente`.
- `DiagramaInteracción/Formularios/04_Escaleras/Form_04_Escaleras.vb:206-226` h sugerido; `:228-244` L_peldaños; `:250-308` `Button2_Click`; `:314-340` separaciones; `:342-357` verificación temperatura; `:359-373` verificación flexión; `:379-390` límite LP; `:392-424` capa superior; `:466-474` cortante; `:511-547` deflexiones (UI); `:679-689` `Funcion_Multiplo`.
- `DiagramaInteracción/Clases/Escaleras/Proyecto_Escaleras.vb:9-108` (`P_Con` `:14` sin uso).
- `ARCO.Tests/ServiciosModulosMenoresTests.vb:14-66`.
- Docs: `criterios/07_escaleras.html` (λ con ρ', φMn/Mu: no implementados), `manual/09_escaleras.html` (dice que el usuario ingresa wu y corrige 1/cosθ: desactualizado).

**CivilCode (para §8)** — base `C:\00_PERSONALES\00_PROGRAMAS\CivilCodePlatform\packages\engine\src\engine\`:
`building/design/beam_check.py:43-47, 129-216, 222-276`; `building/design/beam_designer.py:256-331`;
`building/design/rebar_selector.py:25-35, 373-400`; `sections/reinforcement.py:16-20`;
`sections/serviceability.py:83-104, 205+`; `sections/shear.py:107-140, 199-261`.

---

## 12. CivilCode — implementación NSR-10 y matriz de requisitos por nivel de disipación

> Estado: implementado en `engine.design.joist`, `engine.design.slab`, `engine.design.stair`
> (v0.1.0, 2026-12-14). ARCO es solo referencia: los tests validan contra cálculos a mano de
> la norma (`packages/engine/tests/design/{joist,slab,stair}/`).

### 12.1 Decisiones de implementación (correcciones frente a ARCO)

| Tema | ARCO | CivilCode (NSR-10) | Test de regresión |
|---|---|---|---|
| Coeficiente `Ca−` caso 4, m = 0.85 | 0.66 | **0.066** (m = 0.875 ⇒ 0.063) | `test_slab_coefficients`, `test_joist_*` |
| m = 0.50 exacto / m < 0.50 | ceros sin aviso | fila 0.50 (intervalo cerrado) / error "una dirección" | ídem |
| Bordes sin definir (caso 0) | ceros sin aviso | error | `test_borde_sin_definir_es_error_no_caso_cero` |
| Franja de borde del método de coeficientes | M/3 | promedio 2/3·M (de M a M/3 linealmente, ACI 318-63) | `test_caso_S1_de_la_metodologia_por_metro` |
| Método por defecto en dos direcciones | coeficientes ACI 318-63 | **Método Directo C.13.6** (verifica C.13.6.1; si no aplica ⇒ error explícito); coeficientes = `method="coefficients"` **[EMPRESA]** (C.13.5.1) rotulado en la memoria | `test_ddm_*`, `test_design_coeficientes_empresa_con_vigas` |
| Peso de peldaños | omitido | `γ·CH/2` por m² horizontal | `test_stair_*` |
| `Ie` | con `Mu` mayorado y `As` requerido | `Ma` de **servicio** (C.9.5.2.3) y `As` colocado; Ie por región de signo; flecha por doble integración de la curvatura | `test_regresion_arco_ie_con_momento_de_servicio_no_mayorado` (slab), stair, joist |
| `δ_LP` | 2·δ(D+L) | `λΔ·(δD + ψ·δL) + δL`, λΔ = ξ/(1+50ρ') solo sobre carga sostenida (C.9.5.2.5, Tabla C.9.5(b)) | ídem |
| `H_Nervio` | altura total en peso propio, bajo loseta en diseño | una sola definición: `h` total + `tf`; peso propio y `d` usan la misma `h` | `test_joist_*` |
| `h_min`, deflexión, C.8.13 | no existen | Tabla C.9.5(a)/(c), Ec. C.9-12/13, Tabla C.9.5(b); deflexión calculada también en dos direcciones (§12.4); límites geométricos C.8.13 | todos |
| Despiece | no existe | marcas con longitudes (C.12.10–C.12.12, Fig. C.13.3.8) en `design()` y verificación en `check()` (§12.3) | `test_*_detailing` |
| `As,min` en losas | 1.4/fy (escaleras), 0.002 (nervios por coeficientes) | losas y escaleras: C.10.5.4 (= C.7.12 sobre área bruta); nervios: C.10.5.1 con 4/3 (C.10.5.3) y entra al veredicto | |
| `s` del refuerzo | `A_b/As` (solo b = 1 m), ≤ 450 | `A_b·b/As`; ≤ min(3h, 450) C.7.6.5 (una dirección), ≤ min(2h, 450) C.13.3.2 (dos direcciones), ≤ min(5h, 450) temperatura C.7.12.2.2 | `test_stair_*` (b ≠ 1 m) |
| φ flexión | 0.90 fijo | según εt (C.9.3.2) y verificación εt ≥ 0.004 (C.10.3.5) | |
| Umbral | 1.0 / 0.9·As | `UMBRAL_CD` en `check()`; `design()` exige C/D ≥ 1.0 | |
| Diseño | nervios: solo revisión | `design()` propone barras por nervio/zona, estribos si hacen falta, malla de loseta; losas y escaleras eligen espesor y `#N @ s` de menor área | |

Funciones compartidas creadas en `engine/design/slab/` (usadas por `joist` y `stair`;
propuestas para `engine.design.common`): `serviceability.py` (h_min, Ig/Icr de T, Mcr, Ie,
λΔ, límites, integración de curvatura), `strips.py` (barra @ s, temperatura, s_max),
`twoway.py` (Método Directo y coeficientes por franja), `coefficients.py` (tablas ACI 318-63
transcritas de nuevo con pruebas de simetría y monotonía de las 9 × 7 columnas).

### 12.2 Matriz de requisitos por nivel de disipación

Regla 6 del contrato: cada fila tiene una rama explícita por nivel en `levels.py` de cada
módulo y tests para DES, DMO y DMI. Las filas "no varía" citan el numeral que lo justifica.

**Losas macizas (`slab/levels.py`)**

| Fila | Requisito | DES | DMO | DMI | Numeral |
|---|---|---|---|---|---|
| L1 | Espesor de losa que actúa como diafragma | ≥ 50 mm (check `slab.des.diaphragm.thickness`) | no aplica | no aplica | C.21.11.6 (C.21.11 rige para DES) |
| L2 | Refuerzo mínimo de diafragma | ρ ≥ C.7.12 en cada dirección, s ≤ 450 mm (`slab.des.diaphragm.rho.*`, `.s.*`) | solo C.7.12 / C.13.3.1 | solo C.7.12 / C.13.3.1 | C.21.11.7.1 |
| L3 | Losa-columna (sin vigas) como parte del sistema de resistencia sísmica | **no permitido** ⇒ error | C.21.3.6: γf·Msc en c2+3h, franja de columna resiste Msc, ≥ ½ del superior en c2+3h, ≥ ¼ continuo, inferior continuo ≥ ⅓ del superior, Vug ≤ 0.4φVc (`slab.dmo.*`); momentos sísmicos obligatorios (`Demand(seismic=True)`) o error | sin requisitos de C.21 (C.13) | Tabla A.3-3 (verificar), C.21.3.6.1–.8 (verificar numeración) |
| L4 | Conexión losa-columna NO parte del SRS | deriva Δx/hsx ≤ max(0.005, 0.035 − 0.05·Vug/φVc) o refuerzo de cortante (`slab.des.drift_punching`); deriva obligatoria o error | no aplica | no aplica | C.21.13.6 |
| L5 | Flexión, As,min, s_max, εt | no varía | no varía | no varía | C.10.2, C.10.3.5, C.10.5.4, C.13.3 |
| L6 | Cortante en una dirección y punzonamiento (gravedad) | no varía | no varía (+ L3 si SRS) | no varía | C.11.2.1.1, C.11.11, C.13.5.3 |
| L7 | h_min y deflexiones | no varía | no varía | no varía | C.9.5 |
| L8 | Retracción y temperatura | no varía | no varía | no varía | C.7.12 |

**Nervios y losas nervadas (`joist/levels.py`)**

| Fila | Requisito | DES | DMO | DMI | Numeral |
|---|---|---|---|---|---|
| JN1 | Espesor de loseta como diafragma | ≥ 50 mm | solo C.8.13 | solo C.8.13 | C.21.11.6 |
| JN2 | Refuerzo de loseta como diafragma | ρ ≥ C.7.12 en cada dirección, s ≤ 450 mm | solo C.8.13.6.2 | solo C.8.13.6.2 | C.21.11.7.1 |
| JN3 | Nervio que llega a columnas (fuera del SRS) | C.21.13: demanda sísmica obligatoria; ≥ 2 barras continuas arriba y abajo; estribos s ≤ d/2 en toda la luz | aviso: si es parte del pórtico, usar el módulo `beam` (C.21.3) | sin requisito adicional | C.21.13.3, C.21.5.2.1 |
| — | Flexión, cortante (1.1·Vc), h_min, deflexión, límites C.8.13 | no varía | no varía | no varía | C.8.13, C.9.5, C.10, C.11 |

**Escaleras (`stair/levels.py`)**

| Fila | Requisito | DES | DMO | DMI | Numeral |
|---|---|---|---|---|---|
| E1 | Flexión, cortante, retracción, separaciones, h_min, deflexión | no varía | no varía | no varía | C.7.6.5, C.7.12, C.9.5, C.10, C.11 (C.21 no regula escaleras) |
| E2 | φ cortante | 0.75 | 0.75 | 0.75 | C.9.3.2.3 (C.9.3.4(a) solo elementos del sistema sísmico) |
| E3 | Compatibilidad de deformaciones (escalera rígida en ambos extremos) | obligatoria: `Demand(seismic=True, P)` por la deriva de diseño o error; verificación axial de la losa (`stair.seismic.axial`) | aviso | aviso | C.21.13, A.3 |
| E4 | Escalera con junta deslizante en un extremo | no aplica (desacoplada) | no aplica | no aplica | C.21.13 |

### 12.3 Despiece (C.12.10–C.12.12, Fig. C.13.3.8) — `slab/cutoffs.py`, `*/detailing.py`

`design()` entrega marcas (`BarMark`: barra, cantidad o separación, x inicial/final desde la
cara del apoyo inicial, ganchos, continuidad sobre el apoyo, numeral) y `check()` verifica las
marcas dadas (ids `*.cutoff.*`, `*.anchorage.*`); sin marcas ⇒ aviso "despiece no verificado".
Envolventes mayoradas CON SIGNO (recortarlas en cero desplaza el punto de inflexión).

| Regla | Numeral | Dónde |
|---|---|---|
| Extensión max(d, 12db) más allá del punto teórico de corte | C.12.10.3 | grupos cortados (superior e inferior) |
| ld desde el punto de esfuerzo máximo; continuo con ld más allá del punto teórico del cortado | C.12.10.4 | todos |
| Corte en zona de tracción solo si Vu ≤ (2/3)φVn (si no, no se corta) | C.12.10.5.1 | `*.cutoff.shear_at_cut` |
| ≥ 1/3 (simple) o 1/4 (continuo) del As+ ≥ 150 mm dentro del apoyo (CivilCode: todo el inferior continuo salvo barras alternas) | C.12.11.1 | |
| Apoyo simple: ld ≤ 1.3·Mn/Vu + la (la = 0, conservador) | C.12.11.3 | `*.anchorage.*` |
| ≥ 1/3 del As− más allá de la inflexión max(d, 12db, ln/16); todo el As− ≥ ld desde la cara | C.12.12.2-3 | |
| Losa sin vigas: superior franja de columna 50 % ≥ 0.30ln (0.33ln con ábaco) y 50 % ≥ 0.20ln; central 100 % ≥ 0.22ln; inferior ≥ 150 mm dentro del apoyo; ≥ ld | Fig. C.13.3.8, C.13.3.8.5 | `slab` dos direcciones |
| Losa con vigas o coeficientes: C.12.12.3 sobre el diagrama de la franja | C.12.12 | |
| Losa en una dirección: envolvente por estática con M− de C.8.3.3 y patrones wu / 0.9·qD en el vano; barras alternas (@ 2s) si el grupo continuo cumple s_max y As,min | C.8.3.3, C.7.6.5, C.10.5.4 | |
| Escalera: esquina entrante tramo–descanso superior con dos barras inferiores que se cruzan ≥ ld; extremos "integral": max(regla C.12.12, ln/4 [EMPRESA]) con gancho | C.12.12, C.7.13 (práctica) | `stair` |
| Redondeo de longitudes hacia arriba a 50 mm | [EMPRESA] | todos |

### 12.4 Deflexión de sistemas en dos direcciones (C.9.5.3.4) — `slab/twoway_deflection.py`

Por defecto (`deflection="compute"`) se calcula la flecha en el centro del panel por **vigas
cruzadas** sobre el pórtico equivalente: δ = ½[(δc,x + δm,y) + (δc,y + δm,x)], con δ de cada
franja por doble integración de κ = M/(Ec·Ie); el diagrama de franja se reconstruye por
estática con (M−i, M+, M−j) del análisis; Ie de Branson por región de signo con el momento de
SERVICIO (C.9.5.2.3); vigas: EI += Ec·αf·Is·(Ie/Ig). δL = δ(D+L) − δ(D);
δ después de elementos no estructurales = λΔ(δD + ψδL) + δL (C.9.5.2.5); límites de la Tabla
C.9.5(b) con la luz libre mayor (verificar criterio de luz). Con deflexión calculada que cumple,
h < h_min es admisible (C.9.5.3.4) y `design()` puede bajar hasta 0.75·h_min.
`deflection="h_min"` conserva el camino de C.9.5.3 sin cálculo. Nervaduras en dos
direcciones: mismo método con la sección T por metro (`joist`).

### 12.5 Limitaciones conocidas (pendientes)
- Refuerzo de esquina C.13.3.6: solo aviso con el momento requerido.
- Losa en una dirección: momentos por C.8.3.3 o estática; aún no se aceptan demandas de
  franjas de ETABS (shells).
- Punzonamiento: momento desbalanceado interior con C.13.6.9.2 y luces adyacentes iguales;
  sin la reducción opcional de γv de C.13.5.3.3; sin diseño de refuerzo de cortante.
- Longitud total de barras superiores sobre apoyos continuos: cada vano reporta su extensión
  desde la cara (`continues_*`); el empalme de vanos vecinos lo hace el despiece del sistema.
- Numerales marcados "(verificar)" (C.8.13 colombianos, C.21.3.6.8, Tabla A.3-3) deben
  confirmarse contra el texto oficial de NSR-10.
