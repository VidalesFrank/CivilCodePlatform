# Metodología — Vigas de pórtico + relación viga-columna (NSR-10)

> Estado: **borrador v0.1** (2026-12-14). Extraído de ARCO (VB.NET, solo lectura) para
> portar a `engine.design.beam` según [`../design-module-contract.md`](../design-module-contract.md).
> Convención de referencias: `ARCO:<ruta relativa a DiagramaInteracción/>:<línea>`;
> `CC:<ruta relativa al repo>:<línea>` para CivilCode.
>
> Leyenda: **[NORMA]** requisito NSR-10 · **[EMPRESA]** criterio de empresa (no normativo) ·
> **[ARCO≠NORMA]** ARCO difiere de la norma · **[BUG?]** posible error (no corregido) ·
> **[VERIFICAR]** cita de memoria; contrastar con el texto oficial antes de implementar.

---

## 1. Alcance

### 1.1 Qué cubre ARCO (módulo 09 Vigas + módulo 15 Relación Viga-Columna)

| Tema | ARCO | Dónde |
|---|---|---|
| Agrupación de frames ETABS en vigas continuas (mismo piso, colineales, contiguos) | Sí | `VigaService.GenerarVigas` (VigaService.vb:119) |
| Envolvente de M3 por frame a partir de combos envolvente (Max/Min) | Sí | `ConstruirEnvolventeAnalisis` (:383) |
| "Envolvente NSR-10" de demanda (M⁺ apoyo ≥ \|M⁻\|/3, \|M\| ≥ Mref/5) | Sí, factores fijos DMO | `EnvolventeNSR10` (:435) |
| Tres zonas de flexión por frame: Izquierda / Centro / Derecha | Sí | `CalcularEnvolventesVigas` (:193) |
| Redistribución de momentos (gravitacional y "sísmica diagonal") | Sí, manual, ≤ 20 % | `AplicarRedistribucion` (:649), Form_09_Vigas.vb:3927 |
| As requerido por zona (sup/inf) con ρmin, regla 4/3 y piso 0.0018 | Sí | `DesignZona` (:537), `CalcularRho` (:594) |
| Verificación de flexión **As_prov / As_req** (no φMn/Mu) | Sí | `CalcularFlexionViga` (:823) |
| Banderas ρ > ρmax(εt=0.005) y ρ > 0.025 | Sí (solo marca) | `RhoMaxViga` (:86), `DesignZona` (:575-590) |
| Cortante convencional φ(Vc+Vs) por zona (Vu a d de la cara y en borde de zona confinada) | Sí | `CalcularEnvolventeCortante` (:955), `CalcularCapacidadCortante` (:1202) |
| Cortante por capacidad (plástico) Ve = (Mn⁻+Mn⁺)/Ln, fy×1.25 en DES | Sí | `CalcularCortantePlastico` (:1276) |
| Vc = 0 en 2h (DES) | Sí | `VcEfectivo` (:1529) |
| Envolvente "C/D Def" típico ⊕ plástico por zona | Sí ([EMPRESA]) | `CDDefZona` (:2326) |
| Relaciones de capacidad Mn⁺/Mn⁻ (1/2,1/4 DES; 1/3,1/5 DMO) sobre refuerzo colocado | Sí, solo advertencia | `ValidarC21_5_2` (:1564) |
| Estribos automáticos (2h, d/4, d/2, #3, 2–3 ramas) | Sí | `AsignarRefuerzoTransversalAutomatico` (:1681) |
| Preferencias de estribos por sección | Sí | `AsignarRefuerzoDesdePreferencias` (:1744) |
| Columna fuerte–viga débil ΣMnc ≥ 1.2 ΣMnv | Sí | `RelacionVigaColumnaService` (15_RelacionVigaColumna) |

### 1.2 Qué NO cubre ARCO (gaps a resolver en el port)

- **No propone refuerzo longitudinal** (número/calibre de barras): el ingeniero lo ingresa o lo importa
  (`Form_09_ImportarRefuerzo`). Solo propone estribos.
- **No hay despiece**: ni longitudes de desarrollo, ni ganchos, ni traslapos, ni bastones, ni corte de barras.
- No verifica límites geométricos DES/DMO (bw ≥ 0.3h y ≥ 250 mm, ln ≥ 4d, Pu ≤ 0.1·Ag·f'c, bw ≤ ancho de columna + …).
- No verifica separación máxima de estribos por 8·db / 24·dbe / 300 mm, ni Av,min, ni Vs ≤ 0.66√f'c·bw·d,
  ni separación máxima d/4 cuando Vs > 0.33√f'c·bw·d, ni ramas/soporte lateral de barras.
- No verifica separación libre entre barras ni si caben en una capa; no maneja 2 capas (d = h − r fijo).
- No considera acero a compresión en Mn (sección simplemente reforzada).
- No considera torsión, ni vigas T (ancho efectivo de aleta), ni vigas de gran altura (C.10.7), ni deflexiones/fisuración.
- En RVC no incluye el refuerzo de la losa dentro del ancho efectivo en Mnv (ver §3.9).
- DMI: no hay tratamiento diferenciado (el selector solo ofrece DMO/DES, Form_09_Vigas.vb:1166-1199).

### 1.3 Subtipos y sistemas

- **Subtipo único**: viga rectangular de pórtico (frame ETABS cuyo `ObjectLabel` empieza por "B"),
  sección `b × h` tomada de ETABS (t2, t3). Vigas de fundación (módulo 08) y nervios (módulo 07)
  son módulos aparte y quedan fuera de este documento.
- **Capacidad de disipación**: `Proyecto.Elementos.Vigas.NivelDisipacion ∈ {"DMO","DES"}`, default `"DMO"`
  (Clases/cVigas.vb:79). Afecta: fy_factor del cortante plástico (1.0/1.25), Vc=0 en 2h (solo DES),
  factores de `ValidarC21_5_2` (1/3,1/5 vs 1/2,1/4) y umbral RVC (1.0 informativo vs 1.2).
  **No** afecta: envolvente de demanda (siempre 1/3 y 1/5), estribos automáticos, flexión.

---

## 2. Entradas mapeadas al contrato

| Contrato | Campo | Origen ARCO | Notas |
|---|---|---|---|
| `Materials` | `fc_MPa` | material ETABS (`cSeccion.fc`) | RVC usa 21 si fc ≤ 0 (RelacionVigaColumnaService.vb:598) |
| | `fy_MPa` | **420 fijo** (Servicios/Funciones_DataTransformationETABS.vb:494) | — |
| | `fyt_MPa` | = fy (Vs usa `sec.fy`, VigaService.vb:1230) | CivilCode debe separarlo |
| | `Es_MPa` | no se usa (bloque rectangular) | 200 000 |
| | `lambda_` | no existe (concreto normal) | 1.0 |
| `Geometry` (BeamGeometry) | `b_m`, `h_m` | t2, t3 de ETABS | |
| | `cover_to_centroid_m` | `cSeccion.recubrimiento` = 0.05 por defecto (Funciones_DataTransformationETABS.vb:482); global opcional (`AplicarRecubrimientoGlobal`, VigaService.vb:109) | **Es distancia de la fibra extrema al centroide del acero**: d = h − r (Clases/cFrame.vb:246-249). La doc HTML dice d = h − rec − Øest − Øb/2: **[BUG?] doc ≠ código** |
| | `L_frame_m` | distancia JointI–JointJ (`Distancia_fj`) | |
| | `Ln_m` | sLast − sFirst de las estaciones ETABS reportadas (VigaService.vb:1353-1355) | Supone que las estaciones extremas = caras de apoyo ([VERIFICAR] con rigid offsets) |
| | `spans` | frames ordenados por proyección sobre la dirección de la viga (`OrdenarFramesViga`, :179) | Cada **frame** es un "vano" con apoyos en sus nudos, aunque el nudo no tenga columna ([VERIFICAR]) |
| `DemandSet` | `Demand(combo, station, P, V2, M3)` + `step_type` | "Element Forces - Beams" (E23) / "Beam Forces" (E17) | **Falta `step_type` en el contrato**: la flexión solo lee filas `MAX`/`MIN` (combos envolvente), ignora las demás (VigaService.vb:398-415) |
| | roles de combos | 3 listas: flexión (`Lista_Combinaciones_Design`), cortante (`Lista_Combinaciones_Cortante`), gravitacional para plástico (`Lista_Combinaciones_CortantePlastico`) (Form_09_Vigas.vb:360-398) | Proponer `Demand.roles: set[{"flexure","shear","capacity_gravity"}]` |
| | `Pu` axial | todas las combos (no solo las seleccionadas) para la condición (b) de Vc=0 (VigaService.vb:1301-1305) | compresión = P negativo en ETABS |
| `DesignOptions` | `dissipation` | `NivelDisipacion` | |
| | `umbral_cd` | `UMBRAL_CD = 0.895` (Funciones/Funciones_00_Varias.vb:28) | El contrato dice 0.90: ARCO usa 0.895 a propósito (= redondear a 2 cifras y comparar con 0.90) |
| | catálogo de barras | `AreaRefuerzo` (Servicios/Funciones_Refuerzo.vb:5) | ver §5.1 |
| | `redistribution` | factores por zona (0…0.20) + `EsControladoPorSismo` | entrada manual |
| | `stirrup_prefs` | `PreferenciasEstribosSeccion` por nombre de sección (Clases/cVigas.vb:55) | |
| `Reinforcement` (BeamReinforcement) | longitudinal | por frame y zona {Izq, Cen, Der}: `Dictionary("#N" → cantidad)` sup e inf (`cRefuerzoTramo`, cFrame.vb:143) | As = Σ n·A(#N) |
| | transversal | por frame y zona: `NumeroBarra`, `CantEstribos` (= **ramas**), `Separacion` (m), `NumEstribos` (cuenta) (cFrame.vb:255-260; defaults #3, 2 ramas, 0.10 m, 10) | Nombre engañoso: `CantEstribos` son ramas |

---

## 3. Metodología paso a paso

Unidades internas de ARCO: b, h, d, L en **m**; As en **mm²**; f'c, fy en **MPa**; M en **kN·m**; V en **kN**.

### 3.1 Agrupación y geometría [EMPRESA]

1. `GenerarVigas` (VigaService.vb:119-176): semilla = primer frame pendiente; añade frames del **mismo piso**
   que compartan nudo con alguno de la viga **o** sean "continuos" con tolerancia `tol = 1.5 m`, que estén en la
   misma línea (`tol_col = 0.01`) y sean colineales con la dirección de la viga. Repite hasta no añadir.
2. `OrdenarFramesViga` (:179): orden por `dot(punto_medio, dirección)`.
3. Agrupaciones manuales y grupos de réplica (patrón/similares) son de flujo de trabajo, no de cálculo (:1834-2257).

### 3.2 Envolvente de momentos por frame

1. `ConstruirEnvolventeAnalisis` (:383-433): por estación, `envMax = max(M3 | step=MAX)`, `envMin = min(M3 | step=MIN)`
   sobre las combinaciones de flexión. Estación sin dato → 0. **[BUG?]** filas sin `StepType` (combos no envolvente) se ignoran:
   si el usuario elige combos simples la demanda queda en cero.
2. `EnvolventeNSR10` (:435-488) — ajuste de **demanda** (no de capacidad):
   - Apoyos: `M⁺₁ = max(M⁺₁, |M⁻₁|/3)`, `M⁺₃ = max(M⁺₃, |M⁻₃|/3)`.
   - `Mref = max(|M⁻₁|, |M⁺₁|, |M⁻₃|, |M⁺₃|, M⁺₂,max)`; `Mlim = Mref/5`.
   - Estaciones interiores: `envMax ≥ Mlim`, `envMin ≤ −Mlim`.
   - **[ARCO≠NORMA]** (a) La norma pone estas relaciones sobre la **resistencia** Mn (C.21.3.4.4 DMO / C.21.5.2.2 DES), no sobre Mu;
     ARCO las aplica a la demanda como recurso de diseño. (b) Factores fijos 1/3 y 1/5 (DMO) también en DES, donde son 1/2 y 1/4.
     (c) `Mref` incluye el positivo del vano (`M2p`); la norma habla del máximo **en la cara de los nudos**.
     (d) Para DMI no deberían aplicarse.
   - `AplicarEnvolventeNSR` (:614-646) es código muerto (no se llama).
3. Zonas (`CalcularEnvolventesVigas`, :250-331):
   - **Izquierda**: estación `i = 0` → `M⁺ = envMax(0)`, `M⁻ = envMin(0)`.
   - **Centro**: ventana `x ∈ [0.3·L, 0.7·L]` con `L = estaciones.Last()` → `M⁺ = max envMax`, `M⁻ = min envMin` [EMPRESA].
     **[BUG?]** si la primera estación ≠ 0 la ventana no está centrada en el vano (debería ser `sFirst + 0.3·(sLast−sFirst)`).
   - **Derecha**: última estación.
   - `ResultadoBase` = análisis; `ResultadoActual` = después de redistribución.
4. `ClasificarControlPorSismo` (:42-61) [EMPRESA]: frame "controlado por sismo" si `max(|M⁺apoyo|/|M⁻apoyo|) ≥ 0.30`
   o `max|M⁺apoyos| / |M⁺centro| ≥ 0.50` (umbrales calibrados con el ingeniero el 2026-11-04). Solo decide el esquema de redistribución.

### 3.3 Redistribución de momentos [EMPRESA, con base en C.8.4]

Entrada manual por zona, recortada a `0 ≤ f ≤ 0.20` (Form_09_Vigas.vb:3927-3928). Siempre se parte de `ResultadoBase`.

- **Gravitacional** (`RecalcularRedistribucionGravitacional`, :746-776):
  `M⁻izq' = M⁻izq(1−f_izq)`, `M⁻der' = M⁻der(1−f_der)`,
  `M⁺cen' = M⁺cen(1−f_cen) + |M⁻izq·f_izq| + |M⁻der·f_der|`, y `M⁻izq' −= M⁺cen·f_cen/2`, `M⁻der' −= M⁺cen·f_cen/2`.
  Bloqueo si el apoyo opuesto tiene |M⁻| < 5 kN·m (voladizo) (:682-693).
- **Sísmica diagonal** (`RecalcularRedistribucionSismica`, :794-821): cuatro transferencias desde BASE
  `M⁻izq→M⁺der`, `M⁻der→M⁺izq`, `M⁺izq→M⁻der`, `M⁺der→M⁻izq`; centro no participa.
- **[ARCO≠NORMA]** C.8.4 limita el porcentaje a `1000·εt` (máx. 20 %) y exige `εt ≥ 0.0075` en la sección donde se reduce el momento;
  ARCO solo aplica el tope de 20 %, no verifica εt ni el equilibrio estático del vano (el esquema por mitades es una aproximación).
  Después de redistribuir se lanza `ValidarC21_5_2` como advertencia (Form_09_Vigas.vb:3969-3975).

### 3.4 Flexión — acero requerido (`DesignZona`, :537-592)

Para cada zona y cada cara (sup con |M⁻|, inf con M⁺), con `φ = 0.90`, `d = h − r`:

```
ρ_min  = max(1.4/fy, 0.25·√f'c/fy)                      [NORMA C.10.5.1]
den    = 0.85·φ·b·d²·(f'c·1000)                         [kN·m]
ρ      = (0.85·f'c/fy)·(1 − √max(0, 1 − 2·Mu/den))       (Whitney, cerrado)
```

`CalcularRho` (:594-611):

```
ρ_dis = max(ρ, ρ_min)
si 1.33·ρ ≤ 0.0018          → ρ_req = 0.0018          [EMPRESA: piso 0.0018]
si 0.0018 < 1.33·ρ < ρ_dis → ρ_req = 1.33·ρ            [NORMA C.10.5.3, regla 4/3]
si no                       → ρ_req = ρ_dis
As_req = ρ_req·b·d·10⁶                                 [mm²]
```

- **[ARCO≠NORMA]** El piso 0.0018 no es el mínimo de vigas (es el de retracción/temperatura de losas, C.7.12). Con Mu → 0 ARCO pide
  0.0018·b·d en lugar de ρ_min·b·d. Texto NSR-10 (2026-12): en DES C.21.5.2.1 conserva
  la excepción de C.10.5.3 ("excepto por lo dispuesto en C.10.5.3"); en DMO C.21.3.4.3 exige la ec. C.10-3 arriba y abajo en
  cualquier sección, sin excepción (ver §12).
- **[BUG?]** Si `1 − 2Mu/den < 0` (sección insuficiente) se recorta a 0 y ρ = 0.85·f'c/fy sin avisar.
- Banderas (no afectan el C/D): `SobreRhoMax = ρ_bruto > ρ_max` con
  `ρ_max = 0.85·β1·(f'c/fy)·(0.003/0.008)` (εt = 0.005, :86-95; β1 = 0.85 si f'c ≤ 28; si no `max(0.65, 0.85 − 0.05(f'c−28)/7)`).
  `RhoExcesivo = ρ_bruto > 0.025` (C.21.5.2.1). NSR-10 C.10.3.5 solo exige εt ≥ 0.004; ARCO usa 0.005 (más estricto) [EMPRESA].

### 3.5 Flexión — verificación (`CalcularFlexionViga`, :823-883)

```
Ratio = min(As_prov / As_req, 9.99);   Cumple = As_prov ≥ UMBRAL_CD·As_req
```

Se calcula para Base y para Actual (redistribuido). C/D de flexión del frame = mínimo de los ratios válidos (As_req > 0), redondeado a 2 decimales
(`CDFlexionFrame`, :2558). **[ARCO≠doc]** La doc (criterios/01_vigas.html §4) dice C/D = φMn/Mu, pero el código compara **áreas**.
No es lo mismo: As_req ya incluye mínimos y la regla 4/3, así que un C/D < 1 puede ser "falta de mínimo", no de resistencia. Recomendación:
en CivilCode reportar **dos** checks separados (resistencia φMn/Mu y cuantía mínima).

### 3.6 Cortante convencional

**Demanda** (`CalcularEnvolventeCortante`, :955-1050), combos de cortante:
- Por estación: `|V2|max` sobre todas las combos y step types (`InterpolarCortanteEnEstacion`, :1110-1146), interpolación lineal.
- `sFirst`, `sLast` = estaciones extremas reportadas (= caras de apoyo, supuesto).
- Longitud de zona confinada: `Lzc = 0.05 + (NumEstribos − 1)·s` si hay estribos; si no `2h`.
- **Izq**: `Vu = V(sFirst + d)`; **Der**: `Vu = V(sLast − d)` [NORMA C.11.1.3.1, sección crítica a d].
- **Centro**: `Vu = max(V(sFirst + Lzc,izq), V(sLast − Lzc,der))`; si las ZC se solapan no se crea zona centro.

**Capacidad** (`CalcularCapacidadCortante`, :1202-1249), `φ = 0.75`:

```
Vc  = 0.17·√f'c·b·d·1000                         [kN]   NORMA C.11.2.1.1 (λ=1)
Av  = ramas·A(#N)                                 [mm²]
Vs  = Av·fy·d / s / 1000                          [kN]   NORMA C.11.4.7.2 (usa fy, no fyt)
φVn = 0.75·(Vc + Vs);   Factor = min(φVn/Vu, 9.99);   Cumple = Factor ≥ UMBRAL_CD
```

Faltan en ARCO **[ARCO≠NORMA]**: `Vs ≤ 0.66√f'c·b·d` (C.11.4.7.9), `s ≤ d/2 ≤ 600` o `d/4 ≤ 300` si `Vs > 0.33√f'c·b·d` (C.11.4.5),
`Av ≥ Av,min = max(0.062√f'c, 0.35)·b·s/fyt` (C.11.4.6.3).

### 3.7 Cortante por capacidad ("plástico") — `CalcularCortantePlastico` (:1276-1504)

Aplica solo a frames con al menos una barra arriba **y** abajo (`TieneRefuerzoFlexion`, :2400). Combos = las gravitacionales elegidas por el usuario.

```
fy_dis = fy·fy_factor;  fy_factor = 1.25 (DES) | 1.00 (DMO)       Form_09_Vigas.vb:1363-1364
Mn(As) = As·fy_dis·(d − a/2)/10⁶,  a = As·fy_dis/(0.85·f'c·b)       (φ = 1; :1632-1637)
Mn⁻izq = Mn(As_sup,izq)  Mn⁺izq = Mn(As_inf,izq)  Mn⁻der = Mn(As_sup,der)  Mn⁺der = Mn(As_inf,der)
Ln = sLast − sFirst
Ve_A = (Mn⁻izq + Mn⁺der)/Ln     (volteo →)
Ve_B = (Mn⁺izq + Mn⁻der)/Ln     (volteo ←)
Vg_izq = V2(sFirst + d), Vg_der = V2(sLast − d)  — con signo, el de mayor |V2| (:1640-1666)
Zona izq: Vu = max(|Ve_A + Vg_izq|, |−Ve_B + Vg_izq|);  zona der análogo con Vg_der
Zona centro: Vu = max |{Ve_A, −Ve_B} + {Vg(borde ZC izq), Vg(borde ZC der)}|
```

Vc efectivo (`VcEfectivo`, :1529-1544) — **[NORMA C.21.5.4.2], solo DES**: dentro de `2h` desde la cara,
`Vc = 0` si `|Ve| ≥ 0.5·Vu` **y** `Pu,comp < Ag·f'c/20` (Pu = max compresión sobre **todas** las combos). La distancia evaluada es
`d` para Izq/Der y `Lzc` del borde que gobierna para Centro. En DMO Vc íntegro (C.21.3.4 no lo exige, corregido 2026-11-05).

`Vs` igual que §3.6 con los estribos de la zona; `Factor = min(φVn/Vu, 9.99)`.

- En DES coincide con C.21.5.4.1 (Mpr con 1.25fy, φ=1, + cortante gravitacional mayorado).
- En DMO ARCO usa Mn (fy·1.0) + gravedad, que corresponde a la opción (a) de C.21.3.3; **no** implementa la opción (b) "Vu con E duplicado"
  ni toma "el menor de (a) y (b)" (C.21.3.3 de NSR-10 confirmado: "el menor de (a) y (b)", (b) con E igual al doble del Título A).
- Mn sin acero de compresión y con d único: aproximación conservadora para Ve (subestima Mpr levemente → **no** conservador para Ve) [BUG?, menor].

### 3.8 C/D definitivo de cortante [EMPRESA] — `CDDefZona` (:2326-2380)

| Típico cumple | Plástico cumple | C/D_Def | Estado |
|---|---|---|---|
| sí | sí | min(típ, plás) | Cumple |
| sí | no | típ | Cumple |
| no | sí | plás | CumplePlastico |
| no | no | max(típ, plás) | NoCumple |
| — (sin plástico) | | típ | según típ |

Frame/viga = mínimo C/D_Def; etiqueta "Revisar" si alguna zona NoCumple (`EvaluarCDDefFrame` :2435, `EvaluarCDDefViga` :2498).
**[ARCO≠NORMA]** En DES/DMO la norma exige que el refuerzo resista **el cortante por capacidad** (C.21.5.4.1 / C.21.3.3); un "rescate" en el
que el típico falla y el plástico cumple es aceptable solo si Ve es la demanda normativa, pero el caso "cumple típico y falla plástico → Cumple"
**no** cumple DES. Esta regla debe quedar como criterio de empresa explícito y configurable, no como verificación normativa.

### 3.9 Relación viga–columna (columna fuerte / viga débil) — 15_RelacionVigaColumna

Requisito **[NORMA C.21.6.2.2]** (DES): `ΣMnc ≥ (6/5)·ΣMnb` en cada nudo y dirección. ARCO: `RATIO_DES = 1.2`, `RATIO_DMO = 1.0`
"informativo" [EMPRESA] (RelacionVigaColumnaService.vb:306-308).

1. **Nudos** (`ConstruirNodos`, :379-498): Z de cada piso = moda de GlobalZ de los joints (redondeo 1 cm). Cada tramo de columna siembra
   un nudo en su tope (ColumnaAbajo) y en la base del piso inferior (ColumnaArriba); el primer piso no siembra nudo base. Vigas
   (solo con refuerzo arriba y abajo e incluidas en revisión) se asocian si su joint cae dentro del rectángulo rotado de la columna
   `H_Plano × B_Plano` + margen 0.05 m (`PuntoEnFootprint`, :535-547), fallback centroide ±1 cm.
2. **Mnb** (`CalcularMnViga`, :586-615): rectangular simplemente reforzada, φ = 1, **fy nominal** (sin 1.25), `d = h − r`,
   As de la zona Izquierda si el nudo es JointI o Derecha si es JointJ. Aporte de la viga = `max(Mn⁻, Mn⁺)` [EMPRESA, conservador:
   Σmax ≥ Mn⁻(un lado) + Mn⁺(otro lado)].
3. **Proyección** de vigas al sistema local del nudo (LL ∥ eje 2 de la columna de referencia = arriba si existe):
   `proy_LL = |cos(θ − α)|`, `proy_LC = |sin(θ − α)|`; se descartan proyecciones < 0.05 [EMPRESA].
4. **Mnc** (`CalcularMnColumna`, :647-673): interpola el DI **nominal** (sin φ) de cada tramo en `Pu = −Pu_Gob_DI` (combo que gobernó
   Bresler en columnas, ColumnaService.vb:404-421); `Mnc_LL = √((Mn3·cosΔα)² + (Mn2·sinΔα)²)`, `Mnc_LC = √((Mn3·sinΔα)² + (Mn2·cosΔα)²)`.
5. **Ratio** = ΣMnc/ΣMnv por dirección; 0 si ΣMnv = 0 ("no evaluable"). Nudo cumple DES si todas las direcciones con dato ≥ 1.2.

Diferencias con la norma:
- **[ARCO≠NORMA]** C.21.6.2.2 exige incluir en Mnb el refuerzo de la losa dentro del ancho efectivo (C.8.12) cuando la losa trabaja a
  tracción → ARCO **sobrestima** el ratio (no conservador).
- **[ARCO≠NORMA]** Mnc debe tomarse con la carga axial mayorada, consistente con la dirección del sismo, que dé la **menor** resistencia a
  flexión; ARCO usa un único Pu (el de Bresler) para ambas direcciones y ambas columnas.
- `InterpolarMnEnPu` devuelve 0 si Pu sale del rango del DI (ColumnaService.vb:310-325) → Mnc = 0 silencioso.
- No implementa la consecuencia de C.21.6.2.3 (si no cumple, ignorar la columna en resistencia/rigidez lateral y confinarla en toda su altura).
- Nudos de cubierta (solo columna abajo) se evalúan igual [VERIFICAR si el ingeniero los exime].

### 3.10 Diferencias por capacidad de disipación (resumen normativo para el port)

| Requisito | DMI | DMO | DES |
|---|---|---|---|
| Mn⁺cara ≥ k·Mn⁻cara | — | 1/3 (C.21.3.4.4) | 1/2 (C.21.5.2.2) |
| Mn(cualquier sección) ≥ k·Mn,max cara | — | 1/5 (C.21.3.4.4) | 1/4 (C.21.5.2.2) |
| ρmin arriba y abajo | C.10.5.1 con excepción 4/3 (C.10.5.3) | ec. C.10-3 en **toda** sección, sin excepción 4/3 (C.21.3.4.3) | C.10-3 y 1.4bwd/fy, excepto C.10.5.3 (C.21.5.2.1) |
| ρ ≤ 0.025, ≥ 2 barras continuas arriba y abajo | — | sí; las continuas ≥ Nº 4 (1/2") ó 12M (C.21.3.4.3) | sí (C.21.5.2.1) |
| Zona de confinamiento | — | estribos cerrados ≥ Nº 3 en 2h desde la cara, 1er estribo ≤ 50 mm (C.21.3.4.6) | 2h (C.21.5.3.1) + zonas de rótula |
| s₀ en zona confinada | — | min(d/4, 8db,min, 24dbe, 300 mm) (C.21.3.4.6) | min(d/4, 8db,min, 24dbe, 300 mm) (C.21.5.3.2; = ACI 318-08) |
| Soporte lateral de barras (C.7.10.5.3) | — | sí, donde hay estribos cerrados (C.21.3.4.7) | sí (C.21.5.3.3) |
| s fuera de zona | d/2 (C.11.4.5) | d/2, estribos con gancho sísmico en toda la luz (C.21.3.4.8) | d/2 (C.21.5.3.4) |
| Cortante de diseño | análisis | menor de (a) Mn-based + grav, (b) 2E (C.21.3.3) | Mpr (1.25fy, φ=1) + grav (C.21.5.4.1) |
| Vc = 0 en 2h | no | no | si Ve ≥ ½Vu y Pu < Ag·f'c/20 (C.21.5.4.2) |
| Traslapos | C.12.15 | C.12.15; no dentro de los nudos (C.21.3.4.5) | fuera de nudos y de 2h, con estribos s ≤ min(d/4, 100 mm) (C.21.5.2.3) |
| Límites geométricos | — | Pu ≤ Ag·f'c/10 (C.21.3.2); bw ≥ 200 mm (C.21.3.4.1); excentricidad viga–columna ≤ 25 % del ancho del apoyo (C.21.3.4.2, no implementada) | Pu ≤ Ag·f'c/10, ln ≥ 4d, bw ≥ min(0.3h, 250 mm), bw ≤ c2 + … (C.21.5.1) |
| Columna fuerte–viga débil | — | ΣMnc ≥ 1.2ΣMnb (C.21.3.6.2) o C.21.3.6.3 (nuevo en NSR-10 para DMO; módulo de columnas/nudos) | ΣMnc ≥ 1.2ΣMnb (C.21.6.2.2) |

---

## 4. Tabla de verificaciones (propuesta para `engine.design.beam`)

C/D = capacidad/demanda (cumple si ≥ `umbral_cd`); `ratio` = relación con límite propio. "ARCO" indica si existe hoy.

| id | Artículo | Demanda | Capacidad / límite | Tipo | Límite | ARCO |
|---|---|---|---|---|---|---|
| BEAM-FLX-NEG-{I,C,J} | C.10.2, C.9.3.2.1 | Mu⁻ (Actual) | φMn⁻ con As_prov,sup | C/D | umbral_cd | Parcial (As_prov/As_req) |
| BEAM-FLX-POS-{I,C,J} | C.10.2 | Mu⁺ | φMn⁺ con As_prov,inf | C/D | umbral_cd | Parcial |
| BEAM-RHO-MIN | C.10.5.1 / C.10.5.3 | As_req,min | As_prov | C/D | umbral_cd | Mezclado en As_req |
| BEAM-RHO-MAX | C.10.3.5 (εt ≥ 0.004) [+EMPRESA 0.005] | ρ_prov | ρ_max | ratio | ≤ 1 | Bandera sobre ρ_req |
| BEAM-RHO-025 | C.21.5.2.1 | ρ_prov | 0.025 | ratio | ≤ 1 | Bandera sobre ρ_req |
| BEAM-CONT-2B | C.21.5.2.1 | — | ≥ 2 barras continuas sup/inf | bool | — | No |
| BEAM-MN-FACE | C.21.3.4.4 / C.21.5.2.2 | Mn⁻cara/k | Mn⁺cara | C/D | 1.0 | Advertencia |
| BEAM-MN-ANY | C.21.3.4.4 / C.21.5.2.2 | Mn,max cara/k | Mn(sección) | C/D | 1.0 | Advertencia (solo centro) |
| BEAM-SHR-{I,C,J} | C.11.1.1, C.11.2.1.1, C.11.4.7.2 | Vu (a d / borde ZC) | φ(Vc+Vs) | C/D | umbral_cd | Sí |
| BEAM-SHR-CAP-{I,C,J} | C.21.5.4 / C.21.3.3 | Ve + Vg | φ(Vc,ef + Vs) | C/D | umbral_cd | Sí |
| BEAM-VS-MAX | C.11.4.7.9 | Vs | 0.66√f'c·b·d | C/D | 1.0 | No |
| BEAM-AV-MIN | C.11.4.6.3 | Av,min | Av | C/D | 1.0 | No |
| BEAM-S-MAX-GEN | C.11.4.5.1/.3 | s | d/2 ≤ 600 (o d/4 ≤ 300) | C/D (=s_max/s) | 1.0 | No (auto usa d/2) |
| BEAM-S-MAX-CONF | C.21.3.4.6 / C.21.5.3.2 | s₀ | min(d/4, 8db, 24dbe, 300) | C/D | 1.0 | No (auto usa d/4) |
| BEAM-LO | C.21.3.4.6 / C.21.5.3.1 | 2h | Lzc = 0.05 + (n−1)s | C/D | 1.0 | No (ver bug §5.4) |
| BEAM-FIRST-HOOP | C.21.5.3.2 | 1er estribo | ≤ 50 mm | bool | — | Implícito (0.05) |
| BEAM-GEOM-DES | C.21.5.1.1–.4 | Pu, ln, bw | 0.1Ag·f'c, 4d, min(0.3h, 250) | ratio | — | No |
| BEAM-SPACING-LONG | C.7.6.1 | separación libre | ≥ max(db, 25 mm, 4/3 tmáx) | C/D | 1.0 | No |
| BEAM-LD / BEAM-LAP | C.12.2, C.12.5, C.12.15, C.21.5.2.3 | longitud provista | ld, ldh, 1.3ld | C/D | 1.0 | No |
| JOINT-SCWB-{LL,LC} | C.21.6.2.2 | 1.2·ΣMnb | ΣMnc | ratio | ≥ 1.2 (DES) | Sí |

Para la memoria (`Check.equation`), cada check debe guardar la ecuación con valores sustituidos (p. ej.
`φVn = 0.75·(121.4 + 268.4) = 292.4 kN ≥ 0.895·97.1`).

---

## 5. Selección de refuerzo, detallado y despiece

### 5.1 Catálogo de barras

| Barra | ARCO `AreaRefuerzo` (mm²) Funciones_Refuerzo.vb:5-28 | ARCO CLAUDE.md (mm²) | CC engine `BARS` rebar_selector.py:25 | db ARCO (m) |
|---|---|---|---|---|
| #2 | 32 | 32.3 | — | 2·25.4/8000 |
| #3 | 71 | 71.0 | 71 | 0.009525 |
| #4 | 129 | 129.4 | **127** | 0.0127 |
| #5 | 199 | 199.7 | **200** | 0.015875 |
| #6 | 284 | 284.3 | 284 | 0.01905 |
| #7 | 387 | 387.1 | 387 | 0.022225 |
| #8 | 510 | 509.7 | 510 | 0.0254 |
| #9 | **no existe (0)** | — | 645 | — |
| #10 | 819 | **817.4** | 819 | 0.03175 (nominal ≠ 32.3 mm real) |
| #11 | no existe | — | 1006 | — |

- **[BUG?]** CLAUDE.md de ARCO y el código no coinciden (#10: 817.4 vs 819). Para la validación cruzada usar el **código** (`AreaRefuerzo`).
- **[BUG?]** `AreaRefuerzo("#9")` devuelve 0 silenciosamente.
- **[BUG?]** `DiametroRefuerzo("#10") = 10·25.4/8 = 31.75 mm` (fórmula de octavos), la barra NSR #10 mide 32.3 mm.
- En CivilCode hay **tres** catálogos distintos: engine (127/200), worker `design_beams.REBAR_DB` (área = π·d²/4 con d=9.52, 12.7…
  → #4 = 126.7, #5 = 198.6), `beam_rebar_layout._BAR_AREA` (π·d²/4 con 9.525…). Unificar en `engine.design.bars` con la tabla de ARCO
  (decisión del ingeniero, §10).

### 5.2 Refuerzo longitudinal

ARCO **no selecciona barras**: el usuario define por frame y zona {Izq, Cen, Der} un diccionario `#N → cantidad` (puede mezclar calibres).
As_prov = Σ n·A(#N). No se verifica que quepan en el ancho ni capas.

Algoritmo propuesto para CivilCode (a validar con el ingeniero; hoy solo existe en CivilCode, §8):
1. Por zona y cara: `As_obj = max(As_req,resistencia, As_min, As por relaciones Mn de §3.10)`.
2. Barras corridas: ≥ 2 por cara en toda la viga (DES/DMO), calibre ≥ #4 (normativo en DMO, C.21.3.4.3; [EMPRESA] en DES), con As corrido que cubra
   `Mn ≥ Mn,max cara/k` en toda sección.
3. Bastones en apoyos/vano para la diferencia, mismo calibre o menor [EMPRESA].
4. Verificar separación libre ≥ max(db, 25 mm) (C.7.6.1) en una capa; si no cabe, 2 capas con 25 mm entre capas (C.7.6.2) y recalcular d.

### 5.3 Estribos automáticos (ARCO) [EMPRESA, inspirado en C.21]

`AsignarRefuerzoTransversalAutomatico` (:1681-1731):

```
Zonas Izq/Der:  barra #3,  ramas = 2 si b ≤ 0.45 m, 3 si b > 0.45 m
                s₀ = round(d/4, 3)   n₀ = max(ceil(2h/s₀), 1)   Lzc = 0.05 + (n₀ − 1)·s₀
Centro:         barra #3, 2 ramas,  s = round(d/2, 3)
                Lcen = L_frame − 2·Lzc   n_cen = max(1, floor(Lcen/s) − 1) si Lcen > s, si no 0
```

`RecalcularNumEstribosCentro` (:1175) rehace n_cen al editar zonas. Preferencias por sección permiten fijar barra, ramas, n₀, s₀ y s.

### 5.4 Errores detectados en el detallado ARCO

- **[BUG?] Lzc < 2h**: con `n₀ = ceil(2h/s₀)`, `Lzc = 0.05 + (n₀−1)s₀` puede quedar corto. Ej.: h = 0.50, d = 0.45 → s₀ = 0.113,
  n₀ = 9, **Lzc = 0.954 m < 2h = 1.00 m**; h = 0.60, d = 0.54 → s₀ = 0.135, n₀ = 9, Lzc = 1.13 < 1.20. Correcto:
  `n₀ = ceil((2h − 0.05)/s₀) + 1`.
- **[BUG?]** `round(d/4, 3)` puede redondear **hacia arriba** (0.1125 → 0.113 > d/4).
- **[ARCO≠NORMA]** s₀ no considera 8·db,long, 24·dbe ni 300 mm; ramas no verifican soporte lateral de barras (C.7.10.5.3: toda barra
  de esquina y alternas; ninguna barra a más de 150 mm libres de una soportada) — el criterio b ≤ 0.45 m es de empresa.
- Ganchos sísmicos de estribos (135°, 6db ≥ 75 mm) no se modelan.

### 5.5 Desarrollo, ganchos y traslapos (no existe en ARCO — base normativa para CivilCode)

| Ítem | Fórmula NSR-10 (SI, mm, MPa) | Artículo |
|---|---|---|
| ld recta, tracción (simplificada, separación/recubrimiento "buenos") | `ld = fy·ψt·ψe/(2.1·λ·√f'c)·db` para **#6 y menores**; `/(1.7·λ·√f'c)` para **#7 y mayores**; ≥ 300 mm | C.12.2.2, C.12.2.1 |
| ψt | 1.3 si hay > 300 mm de concreto fresco bajo la barra (barras superiores de vigas con h > 300 mm + 50) | C.12.2.4 |
| ldh gancho estándar | `ldh = 0.24·ψe·fy/(λ√f'c)·db ≥ max(8db, 150 mm)` | C.12.5.2 |
| ldh en nudos DES (barras #3–#11, gancho 90°) | `ldh = fy·db/(5.4√f'c) ≥ max(8db, 150 mm)`; gancho dentro del núcleo confinado | C.21.7.5.1 |
| Gancho estándar 90° | doblez + extensión 12db | C.7.1.2 |
| Diámetro interior de doblez | 6db (#3–#8), 8db (#9–#11) | C.7.2.1 |
| Estribos | 90° + 6db (#5 y menores) / 135° + 6db; sísmico 135° + 6db ≥ 75 mm | C.7.1.3, C.21.1 |
| Traslapo a tracción | Clase A = 1.0ld (As_prov/As_req ≥ 2 y ≤ 50 % traslapado), Clase B = 1.3ld; ≥ 300 mm | C.12.15.1–.2 |
| Traslapos DES | estribos en la longitud de traslapo con s ≤ min(d/4, 100 mm); prohibido en nudos, en 2h desde la cara y donde se espere fluencia | C.21.5.2.3 |
| Corte de barras negativas | ≥ 1/3 del As⁻ se extiende más allá del punto de inflexión ≥ max(d, 12db, ln/16) | C.12.12.3 |
| Barras positivas | ≥ 1/4 del As⁺ (continuas) entra ≥ 150 mm al apoyo | C.12.11.1 |

Todos con [VERIFICAR] de numeración exacta en la edición NSR-10 vigente.

---

## 6. Criterios de empresa (no normativos) — deben ser opciones configurables

| # | Criterio | Valor ARCO | Ubicación |
|---|---|---|---|
| E1 | Umbral de cumplimiento | `UMBRAL_CD = 0.895` (≈ 0.90 redondeado) | Funciones_00_Varias.vb:28 |
| E2 | Piso de cuantía requerida | 0.0018 | VigaService.vb:548, 603-604 |
| E3 | ρ_max con εt = 0.005 (en vez de 0.004) | bandera | :86-95 |
| E4 | Ventana de momento positivo del centro | 0.3L–0.7L | :261-265 |
| E5 | Momento de apoyo = estación extrema (cara supuesta) | — | :252-255 |
| E6 | Envolvente de demanda 1/3 y 1/5 (siempre) | — | :456-486 |
| E7 | Clasificación "controlado por sismo" | 0.30 / 0.50 | :24, :30 |
| E8 | Esquemas de redistribución (por mitades / diagonal), tope 20 %, bloqueo voladizo 5 kN·m | — | :746-821, :683, Form_09_Vigas.vb:3928 |
| E9 | Estribos auto: #3, d/4 y d/2, 2 ramas (3 si b > 0.45 m), 1er estribo a 0.05 m | — | :1694-1704 |
| E10 | Lzc por defecto = 2h si no hay estribos | — | :993-999 |
| E11 | Envolvente C/D Def (típico ⊕ plástico, "rescate") | — | :2326-2380 |
| E12 | Cortante plástico solo si hay barras arriba y abajo | — | :2400-2412 |
| E13 | Recubrimiento al centroide por defecto 0.05 m; fy = 420 MPa fijo | — | DataTransformationETABS.vb:482, 494 |
| E14 | Agrupación: tol continuidad 1.5 m, colinealidad 0.01 | — | :125-126 |
| E15 | RVC: Mnb = max(Mn⁻, Mn⁺) por viga; umbral DMO 1.0; proyección mínima 0.05; margen footprint 0.05 m | — | RelacionVigaColumnaService.vb:135-139, 308, 545, 727 |
| E16 | Factor C/D tope 9.99; sentinela 0 = sin dato | — | VigaService.vb:846, 1237 |

---

## 7. Casos de referencia para tests

Tolerancia: 1 % en capacidades (contrato); los valores se reproducen a mano con las ecuaciones de §3.

**R1 — Mn nominal (ARCO.Tests/CalculoTests.vb:104-108).** As = 1136 mm² (4#6), fy_dis = 525, f'c = 21, b = 300 mm, d = 440 mm →
a = 111.3725 mm, **Mn = 229.2047 kN·m**. As = 0 o d = 0 → 0. Mn crece con As (284…1420).

**R2 — Cortante plástico (fixture de ARCO.Tests/CortantePlasticoTests.vb:16-90; números calculados a mano).**
b = 0.30, h = 0.50, r = 0.05 (d = 0.45), f'c = 28, fy = 420; As_sup = 1000 mm², As_inf = 600 mm² en ambos apoyos;
estribos #3, 2 ramas, s = 0.10, n = 10 en las 3 zonas; estaciones 0 / 2.5 / 5.0 con V2 = −40 kN, P = 0 → Ln = 5.0.

| | DMO (fy×1.0) | DES (fy×1.25) |
|---|---|---|
| Mn⁻ / Mn⁺ (kN·m) | 176.647 / 108.953 | 216.949 / 134.801 |
| Ve_A = Ve_B (kN) | 57.120 | 70.350 |
| Vu zona izq = \|−Ve − 40\| | 97.120 | 110.350 |
| Vc (kN) | 121.44 | **0** (Ve/Vu = 0.64 ≥ 0.5, d = 0.45 ≤ 2h) |
| Vs (kN) | 268.38 | 268.38 |
| φVn (kN) | 292.37 | 201.29 |
| C/D | **3.010** | **1.824** |

La zona centro (Lzc = 0.05 + 9·0.10 = 0.95 ≤ 2h) da el mismo Vu y, en DES, también Vc = 0. ARCO asserts: Vc > 0 en DMO, Vc = 0 en DES.

**R3 — Vc efectivo DES (CalculoTests.vb:137-176).** Vc = 102.8, h = 0.50, Ag = 0.15, f'c = 21 (Ag·f'c/20 = 157.5 kN):
dist 1.40 (> 2h) → 102.8; dist 1.0, Ve 68, Vu 128 → **0**; dist 0.44, Ve 68, Vu 144.8 (0.47) → 102.8; Pu = 200 → 102.8; Vu = 0 → 102.8;
DMO con el caso que anulaba → 102.8.

**R4 — As requerido (`DesignZona`), b = 0.30, d = 0.45, f'c = 21, fy = 420** (ρ_min = 0.003333 → 450 mm²):

| Mu (kN·m) | ρ Whitney | regla | ρ_req | As_req (mm²) |
|---|---|---|---|---|
| 150 | 0.007130 | ρ ≥ ρmin | 0.007130 | 962.58 |
| 40 | 0.001779 | 4/3·ρ = 0.002366 | 0.002366 | 319.44 |
| 10 | 0.000438 | piso | 0.0018 | 243.00 |
| 0 | 0 | piso | 0.0018 | 243.00 |

**R5 — ρ_max (εt = 0.005), fy = 420**: f'c 21 → 0.013547; 28 → 0.018063; 35 → 0.021250 (β1 = 0.80).

**R6 — EnvolventeNSR10.** envMax = [20, 60, 90, 70, 10], envMin = [−150, −40, −5, −30, −120] →
M⁺₁ = 50, M⁺₃ = 40, Mref = 150, Mlim = 30 → envMax = [50, 60, 90, 70, 40], envMin = [−150, −40, **−30**, −30, −120].

**R7 — Redistribución (ARCO.Tests/RedistribucionDiagonalTests.vb).**
Gravitacional (M⁻ = −100/−100, M⁺cen = 80): f_izq = 0.2 → M⁻izq = −80, M⁺cen = 100, M⁻der = −100 (:49-62); f_cen = 0.25 sobre M⁺cen = 80
→ M⁺cen = 60, M⁻ apoyos −110/−110 (:65-77; nótese que el servicio acepta 0.25, el tope 0.20 solo existe en la UI). Sísmica, 4 factores (M⁻izq −200, M⁺izq 100, M⁻der −180, M⁺der 80; f = 0.1/0.2/0.1/0.1) →
izq (−188, 98), der (−182, 92) (:141-163).

**R8 — Relaciones Mn (ARCO.Tests/ValidarC21_5_2Tests.vb).** Sección 0.30×0.50, r 0.05, f'c 28: sup/inf 1000/600 en apoyos → DES sin
advertencia; izq 1500/200 → DES advierte "Apoyo izq"; 600/250 → DMO pasa (≈ 0.42 ≥ 1/3), DES falla; centro 200/100 con apoyos 2000/1200
→ DES advierte "Centro".

**R9 — C/D Def (ARCO.Tests/CDDefCortanteTests.vb).** típ/plás (1.10/1.05) → 1.05 Cumple; (1.10/0.80) → 1.10 Cumple; (0.80/1.10) → 1.10
CumplePlastico; (0.70/0.80) → 0.80 NoCumple; frontera 0.90 → Cumple (umbral 0.9 en el test).

**R10 — Estribos automáticos** b = 0.30, h = 0.50, d = 0.45, L_frame = 6.0: s₀ = 0.113, n₀ = 9, Lzc = 0.954 (< 2h, bug §5.4),
s_cen = 0.225, Lcen = 4.092, n_cen = 17. Usar como test de **regresión del bug**: el port debe dar Lzc ≥ 1.00.

**R11 — RVC (a mano).** Vigas b = 300, d = 450, f'c = 28, fy = 420: Mn(1000) = 176.647, Mn(600) = 108.953, Mn(1200) = 209.012,
Mn(800) = 143.294, Mn(400) = 73.624 kN·m. Nudo con dos vigas colineales en LL (sup/inf 1000/600 y 1200/600) y una perpendicular
(800/400): ΣMnv,LL = 176.647 + 209.012 = 385.659; ΣMnv,LC = 143.294. Con columnas arriba/abajo Mn3 = 240 c/u → ratio LL = 480/385.659 =
**1.245 ≥ 1.2 cumple DES**; con Mn3 = 220 c/u → 1.141 no cumple.

---

## 8. Comparación con CivilCode actual

Archivos: `CC:packages/engine/src/engine/building/design/beam_designer.py` (BD), `beam_check.py` (BC), `rebar_selector.py` (RS),
`CC:apps/worker/src/civilcode_worker/tasks/design_beams.py` (DB), `services/beam_envelope.py` (BE), `beam_rebar_layout.py` (BL),
`CC:packages/engine/src/engine/sections/shear.py` (SH), `nsr10_check.py` (NC).

### 8.1 Problema de arquitectura

- **Dos implementaciones paralelas**: el engine (`BeamDesigner`) **no se usa** desde el worker (ningún import fuera de su paquete);
  el worker `design_beams.py` tiene su propia flexión, cortante y selección. Viola el principio 1 del contrato (lógica normativa en el worker).
- Unidades mezcladas (cm, cm², kN/cm²) y `dcr = D/C` (BD:137, BC:199) contra la convención `cd = C/D` del contrato; "ok" con 1.0 en vez de `umbral_cd`.
- Referencias normativas con numeración **ACI 318-19** (C.18.6.x, C.9.7.x, C.26.4.2.1, C.22.5) — en NSR-10 C.18 es preesforzado. Hay que
  re-citar a C.21 / C.11 / C.10 / C.7 (BD:23-24, 71, 103, 106, 131, 194, 208, 221, 229, 235; RS:392, 423, 543, 556; BC:140-142, 232-237).

### 8.2 Existe / falta / difiere

| Tema | ARCO | CivilCode | Estado |
|---|---|---|---|
| Envolvente por estación (Max/Min) | step_type MAX/MIN | max/min sobre combos, sin step_type (BE:95-145) | Existe, difiere (OK para combos simples) |
| Envolvente NSR (1/3, 1/5) | Sí (demanda) | No | **Falta** |
| Zonas I/C/J | estación extrema + ventana 0.3–0.7L | worker grupo: ventanas fijas de **0.5 m** en apoyos y tercio central (DB:600-603); por elemento: primer punto y tercio central (BE:49-68) | Difiere |
| Redistribución | Sí | No | Falta |
| Flexión As_req | Whitney cerrado + ρmin + 4/3 + 0.0018 | BC: Whitney + ρmin, sin 4/3; DB: Whitney en cm | Difiere |
| ρ_max | εt = 0.005 (bandera) | BC: εt = 0.004 (c = 3d/7, BC:157-160); DB: **0.75·ρb** (DB:97-98) | **Difiere; 0.75ρb no es NSR-10** |
| Verificación flexión | As_prov/As_req | φMn/Mu (BD:273-281) con d_eff heurístico | Difiere (mejor en CC, pero d_eff estimado) |
| Mn⁺ ≥ k·Mn⁻ | advertencia 1/2-1/4, 1/3-1/5 sobre Mn | BD:471-474 As_bot ≥ As_req(end_i)/2 para **todas** las zonas y sin distinguir DMO/DES; BL:388-399 As_bot,apoyo ≥ As_top/**4** | **Difiere / [BUG?]** (BL mezcla la regla de cara 1/2 con la de sección 1/4) |
| Cortante típico φ(Vc+Vs) | por zona, Vu a d por interpolación | BD: Vu de demanda zonal; DB: **Vu a d por triángulo** `Vu·(1 − 2d/L)` (DB:289) | **[BUG?] DB no conservador** con cortante sísmico casi constante |
| Cortante por capacidad | (Mn⁻izq+Mn⁺der)/Ln ± Vg real, DMO y DES | DB solo DES: `2·Mpr(As_top)/L + wu·L/2` con wu = 1.2·peso propio + 2 kN/m (DB:426-439, 635-641) | **[BUG?]** usa As superior en ambos extremos, L entre nudos (no Ln), gravedad inventada; falta DMO |
| Vc = 0 en 2h (DES) | Sí | No | Falta |
| s₀ zona confinada | d/4 (auto) | DB: DES `min(d/4, 6·0.952 cm, 15)` → **usa db del estribo #3 = 5.7 cm** (DB:228, 304); DMO `min(d/4, 8·0.952, 24 cm)` = 7.6 cm (DB:231, 307); BD: DES `min(d/4, 6·15.9, 150)` con db fijo #5 (BD:105) | **[BUG?] grave**: separaciones de 5.7/7.6 cm por confundir db longitudinal con db de estribo; 6db/150 es ACI 318-14+, no NSR-10 (SH:226-230 también) |
| Longitud zona confinada | 2h (con bug Lzc) | DB DES: `max(2h, L/6, 45 cm)` (DB:229, 305) | **[BUG?]** criterio de columna (Lo) aplicado a viga |
| Vs ≤ 0.66√f'c·b·d, Av,min, s_max d/4 | No | SH los tiene (SH:199-258) pero BD/DB no lo usan; DB s_max sí (DB:188-193) | Parcial |
| C/D Def (rescate) | Sí [EMPRESA] | No | Falta (decidir si se porta) |
| Estribos: 1er estribo 50 mm, ramas por ancho | Sí | No | Falta |
| Selección de barras | No (manual) | RS:373-504 (una/dos capas, puntaje) y DB:131-149 (otra) | Solo CC |
| Separación libre | No | RS:422 `clear = (avail − n·db)/(n−1)` | **[BUG?]** `avail` ya es distancia entre centros extremos: correcto `avail/(n−1) − db` (resta db/(n−1) de más, conservador) |
| d efectivo | h − r (r al centroide) | BC/BD: h − cover − 20 mm (BD:455) para diseño y `_compute_d_eff` para verificar; DB: h − cover − 1 cm; BD shear: h − cover (BD:78) | Inconsistente dentro de CC |
| Despiece / ld / traslapos | No | BL:51-62 ld con **2.1 para todas las barras** (docstring dice 1.7) y sin mínimo 300 mm; gancho = 16db; traslapo 1.3ld; piezas de 9 m sin controlar ubicación de traslapos | **[BUG?]** ld no conservador para #7–#8; traslapos pueden caer en zona de rótula/nudo (C.21.5.2.3) |
| Bastones | No | BL: top ±L/3 desde el apoyo usando el **mayor** vano adyacente (comentario dice menor, BL:235-237); bot con retiro L/5 | [EMPRESA] sin chequeo C.12.12.3 |
| Clasificación sísmica | Por usuario (DMO/DES global) | BD:29-51 por topología (extremo en nudo de columna) o ancho ≥ 20 cm | Solo CC |
| Ancho mínimo sísmico | No | BD: 20 cm "C.18.6.2" | Difiere (DES: ≥ 250 mm y 0.3h) |
| Columna fuerte–viga débil | Sí | NC:101-110 solo "info" | **Falta** |
| Modo estimado `wu·L²/10`, `L²/14` | — | DB:748-859 con cargas supuestas | [EMPRESA] de pre-dimensionamiento; no debe reportarse como diseño |
| Catálogo de barras | `AreaRefuerzo` | 3 catálogos distintos | Difiere |
| Umbral | 0.895 | 1.0 | Difiere |

### 8.3 Top-3 gaps funcionales en CivilCode

1. **Diseño por capacidad sísmico correcto** (Ve con Mn⁻/Mn⁺ de extremos opuestos, Ln, gravedad real; DMO y DES; Vc = 0 en 2h) y
   **s₀/Lo de vigas** según NSR-10 (hoy con errores graves de unidades/criterio).
2. **Requisitos de C.21 sobre capacidades** (Mn⁺/Mn⁻ por cara y por sección, 2 barras continuas, ρ ≤ 0.025, límites geométricos) y
   la **verificación columna fuerte–viga débil** (inexistente).
3. **Un solo motor** en `engine.design.beam` (contrato C/D, unidades SI, catálogo único, d consistente) que sustituya la lógica del worker,
   incluyendo envolvente NSR y despiece con ld/ldh/traslapos normativos y ubicación de traslapos.

---

## 9. Propuesta del módulo `engine.design.beam`

```
packages/engine/src/engine/design/
  bars.py                       # catálogo único (#3…#11): area_mm2, db_mm, masa; fuente = AreaRefuerzo ARCO
  beam/
    __init__.py                 # BeamModule (element_type="beam", code="NSR-10", version="0.1.0"); registry.register
    inputs.py                   # dataclasses congeladas (abajo)
    envelope.py                 # envolvente por estación y por zona; reglas NSR de demanda (opcional, E6)
    redistribution.py           # esquemas gravitacional / sísmico (E8) + chequeo εt (C.8.4)
    flexure.py                  # ρ, As_req, Mn, φMn, β1, ρ_max, εt, checks FLX/RHO
    shear.py                    # Vu a d, Vc, Vs, Vs_max, Av_min, s_max, capacidad Ve, Vc_efectivo, checks SHR
    seismic.py                  # relaciones Mn (C.21.3.4.4/C.21.5.2.2), geometría DES, 2 barras continuas
    detailing.py                # zonas de estribos (Lo, s0, 1er estribo, ramas), auto-estribos (E9) corregidos
    selection.py                # selección de barras por cara (separación libre, capas, d real)
    development.py              # ld, ldh (C.12, C.21.7.5), ganchos, traslapos A/B
    layout.py                   # despiece: corridas, bastones, cortes, piezas comerciales, ubicación de traslapos
    designer.py                 # design() / check()
  joint/
    strong_column.py            # JOINT-SCWB: ΣMnc ≥ 1.2ΣMnb (requiere DI nominal de columnas + losa efectiva)
tests/design/beam/
  test_flexure.py (R1, R4, R5) · test_shear_capacity.py (R2, R3) · test_envelope.py (R6) · test_redistribution.py (R7)
  test_seismic_ratios.py (R8) · test_cd_def.py (R9) · test_detailing.py (R10) · test_strong_column.py (R11)
```

Firmas (esbozo; tipos comunes de `engine.design.types`):

```python
# inputs.py
@dataclass(frozen=True)
class BeamSpan:
    id: str; L_m: float; Ln_m: float; face_i_station_m: float; face_j_station_m: float
    support_i_is_column: bool; support_j_is_column: bool

@dataclass(frozen=True)
class BeamGeometry:
    b_m: float; h_m: float; cover_clear_mm: float; spans: tuple[BeamSpan, ...]
    slab_effective_width_m: float | None = None      # para Mnb en RVC

Zone = Literal["I", "C", "J"]

@dataclass(frozen=True)
class FaceBars:            # una cara de una zona
    bars: Mapping[str, int]                          # {"#5": 3, "#4": 1}
    layers: int = 1

@dataclass(frozen=True)
class StirrupZone:
    bar: str; legs: int; s_mm: float; count: int; first_mm: float = 50.0

@dataclass(frozen=True)
class BeamReinforcement:
    top: Mapping[tuple[str, Zone], FaceBars]; bottom: Mapping[tuple[str, Zone], FaceBars]
    stirrups: Mapping[tuple[str, Zone], StirrupZone]

# envelope.py
def station_envelope(demands: DemandSet, role: str) -> StationEnvelope: ...
def nsr10_demand_envelope(env: StationEnvelope, dissipation: Dissipation) -> StationEnvelope: ...   # E6, opcional
def zone_moments(env: StationEnvelope, span: BeamSpan, center_window=(0.3, 0.7)) -> dict[Zone, ZoneMoments]: ...

# flexure.py
def beta1(fc_MPa: float) -> float: ...
def as_required_mm2(Mu_kNm: float, b_m: float, d_m: float, fc: float, fy: float, phi=0.90) -> float: ...
def as_min_mm2(b_m, d_m, fc, fy, As_strength_mm2, opts) -> float: ...           # C.10.5.1/.3 (+E2 opcional)
def mn_rect_kNm(As_mm2, fy, fc, b_mm, d_mm) -> float: ...                       # R1
def rho_max(fc, fy, eps_t=0.004) -> float: ...                                   # 0.005 si opts.company
def check_flexure(...) -> list[Check]: ...

# shear.py
def vu_at(env: StationEnvelope, station_m: float) -> float: ...                 # interpolación |V2|max
def vc_kN(fc, b_m, d_m, lam=1.0) -> float: ...
def vs_kN(Av_mm2, fyt, d_m, s_m) -> float: ...
def capacity_shear(mn: EndMoments, Ln_m: float, vg_signed: ZoneShears) -> CapacityShear: ...   # R2
def vc_effective(Vc, dist_face_m, h_m, Ve, Vu, Pu_comp_kN, Ag_m2, fc, dissipation) -> float: ...  # R3
def check_shear(...) -> list[Check]: ...

# seismic.py
def check_moment_ratios(mn_by_zone, dissipation) -> list[Check]: ...           # R8
def check_geometry(geom, Pu_max_kN, fc, dissipation) -> list[Check]: ...

# detailing.py
def confinement_zone(h_m, d_m, db_long_min_mm, db_tie_mm, dissipation) -> tuple[float, float]: ...  # (Lo, s0_max)
def auto_stirrups(geom, span, opts) -> dict[Zone, StirrupZone]: ...             # R10 corregido

# development.py
def ld_mm(bar, fy, fc, top: bool, psi_e=1.0, lam=1.0) -> float: ...
def ldh_mm(bar, fy, fc, seismic_joint: bool) -> float: ...
def lap_mm(bar, fy, fc, top: bool, lap_class: Literal["A","B"]) -> float: ...

# designer.py
class BeamModule:
    element_type = "beam"; code = "NSR-10"; version = "0.1.0"
    def design(self, inp: DesignInput, opts: DesignOptions) -> DesignResult: ...
    def check(self, inp: DesignInput, provided: BeamReinforcement, opts: DesignOptions) -> DesignResult: ...

# joint/strong_column.py
def strong_column_check(node: JointInput, opts: DesignOptions) -> list[Check]: ...   # R11
```

Cambios sugeridos al contrato: `Demand.step: Literal["max","min"] | None`; roles de combinación en `DemandSet`
(`flexure`, `shear`, `capacity_gravity`, `seismic`); `DesignOptions.company_criteria` con los flags E1–E16; un `ElementType="joint"`
para la verificación de nudos que cruza módulos (necesita DI de columnas).

---

## 10. Dudas para el ingeniero

1. **Umbral**: ¿0.895 (ARCO) o 0.90 (contrato)? ¿Aplica igual al ratio RVC (hoy ≥ 1.2 estricto)?
2. **Recubrimiento**: ¿el 0.05 m de ARCO es "al centroide" (d = h − 0.05)? ¿En CivilCode pasamos a recubrimiento libre + Øestribo + Øb/2 (o capas)?
3. **Piso 0.0018** en vigas y la regla 4/3: ¿se mantienen? ¿También en DES/DMO, o allí siempre ρmin?
4. **Envolvente de demanda 1/3–1/5**: ¿se conserva como criterio de diseño? ¿Con 1/2–1/4 en DES? ¿Mref con o sin el positivo del vano?
5. **C/D Def "rescate por plástico"**: ¿es intencional que "típico cumple / plástico falla" se reporte Cumple en DES?
6. **DMO cortante (C.21.3.3)**: ¿implementamos la opción (b) con E×2 y tomamos el menor? Texto NSR-10 confirmado (2026-12): "el menor de (a) y (b)"; implementado.
7. **s₀ en zona confinada**: texto NSR-10 confirmado (2026-12): `min(d/4, 8db, 24dbe, 300)` en DES (C.21.5.3.2) y en DMO (C.21.3.4.6). CivilCode usaba 6db/150 (ACI 318-14+); corregido al texto NSR-10. Si la empresa quiere el criterio más estricto debe ser una opción `[EMPRESA]` explícita.
8. **Estaciones ETABS**: ¿las estaciones extremas reportadas son las caras de los apoyos (rigid offsets activos en todos los modelos)?
9. **Frames vs vanos**: un vano partido en varios frames por una viga secundaria, ¿debe tratarse como un solo vano (apoyos solo en columnas)?
10. **Combos de flexión**: ¿siempre se usan combos envolvente de ETABS (Max/Min)? Si no, la flexión de ARCO queda en cero.
11. **Ramas**: ¿criterio b ≤ 0.45 m → 2 ramas es de empresa? ¿Implementamos el soporte lateral de C.7.10.5.3?
12. **Catálogo**: ¿usar áreas de `AreaRefuerzo` (71/129/199/284/387/510/819) como estándar? ¿Agregar #9 y #11?
13. **RVC**: ¿incluir el refuerzo de losa en Mnb (ancho efectivo C.8.12)? ¿Qué Pu usar para Mnc (el que minimiza Mn por dirección)? ¿Se evalúan nudos de cubierta?
14. **Redistribución**: ¿verificar εt ≥ 0.0075 y límite 1000·εt %? ¿Se permite redistribuir en vigas DES?
15. **Despiece** (no existe en ARCO): ¿longitud comercial 6, 9 o 12 m? ¿Bastones a L/3 y L/5 son estándar de la oficina? ¿Clase de traslapo por defecto B?
16. **Clasificación** sismorresistente/secundaria por topología (CivilCode): ¿se acepta, o la decide el ingeniero como en ARCO?

---

## 11. Índice de referencias ARCO (file:line)

Rutas relativas a `C:\00_PERSONALES\00_PROGRAMAS\04_ARCO\ARCO_Programa\DiagramaInteracción\` salvo indicación.

| Tema | Referencia |
|---|---|
| Umbral C/D | Funciones/Funciones_00_Varias.vb:28 |
| Áreas y diámetros de barras | Servicios/Funciones_Refuerzo.vb:5-28, 30-54 |
| Defaults de sección (r = 0.05, fy = 420) | Servicios/Funciones_DataTransformationETABS.vb:482, 494 |
| d = h − r | Clases/cFrame.vb:246-249 |
| Modelo de refuerzo (cRefuerzoTramo, cRefuerzoTransversalZona) | Clases/cFrame.vb:143-149, 255-260 |
| NivelDisipacion, listas de combos plástico | Clases/cVigas.vb:76, 79, 82; PreferenciasEstribos :55 |
| Control por sismo (0.30 / 0.50) | Formularios/09_Vigas/VigaService.vb:24, 30, 42-68 |
| ρ excesivo 0.025, ρ_max | VigaService.vb:79, 86-95 |
| Agrupación de vigas | VigaService.vb:119-176, 179-191 |
| Envolvente de momentos y zonas | VigaService.vb:193-344, 383-433 |
| EnvolventeNSR10 | VigaService.vb:435-488 |
| AplicarEnvolventeNSR (muerto) | VigaService.vb:614-646 |
| Diseño a flexión (DesignZona, CalcularRho) | VigaService.vb:513-611 |
| Redistribución | VigaService.vb:649-821; límite 0.2 en Formularios/Form_09_Vigas.vb:3927-3928 |
| Verificación flexión (ratios) | VigaService.vb:823-883 |
| Guardar refuerzo / As_prov | VigaService.vb:885-935 |
| Envolvente de cortante y zonas | VigaService.vb:955-1050, 1110-1146 |
| Nº estribos centro | VigaService.vb:1175-1200 |
| Capacidad cortante | VigaService.vb:1202-1249 |
| Cortante plástico | VigaService.vb:1251-1504; fy_factor en Form_09_Vigas.vb:1363-1364 |
| Vc efectivo C.21.5.4.2 | VigaService.vb:1506-1544 |
| ValidarC21_5_2 | VigaService.vb:1546-1629; uso en Form_09_Vigas.vb:3969-3975 |
| Mn nominal | VigaService.vb:1631-1637 |
| Estribos automáticos / preferencias | VigaService.vb:1668-1801 |
| C/D Def | VigaService.vb:2267-2529 |
| C/D para planta | VigaService.vb:2543-2621 |
| Flujo Calcular | Form_09_Vigas.vb:174-205 |
| Selección de combos (cortante, plástico) | Form_09_Vigas.vb:360-398 |
| Recubrimiento global | Form_09_Vigas.vb:1660-1690 |
| RVC: doc de convenciones | Formularios/15_RelacionVigaColumna/RelacionVigaColumnaService.vb:3-73 |
| RVC: Mn chequeo max(Mn⁻,Mn⁺), proyecciones | RelacionVigaColumnaService.vb:122-172 |
| RVC: veredictos | RelacionVigaColumnaService.vb:232-300 |
| RVC: constantes 1.2 / 1.0 | RelacionVigaColumnaService.vb:305-311 |
| RVC: nudos y asociación | RelacionVigaColumnaService.vb:379-581 |
| RVC: Mnb | RelacionVigaColumnaService.vb:586-635 |
| RVC: Mnc y Pu | RelacionVigaColumnaService.vb:647-691; Formularios/02_Columnas/ColumnaService.vb:310-325, 398-421 |
| RVC: evaluación | RelacionVigaColumnaService.vb:697-738 |
| Doc criterios / manual | Documentacion/criterios/01_vigas.html; Documentacion/manual/03_vigas.html |
| Tests | `ARCO.Tests/` CalculoTests.vb:95-176 · CortantePlasticoTests.vb · CDDefCortanteTests.vb · ValidarC21_5_2Tests.vb · RedistribucionDiagonalTests.vb · ControlPorSismoTests.vb · VigaCDPlantaTests.vb · AplicarGruposManualTests.vb |

---

## 12. Matriz de requisitos por nivel de disipación

> Regla 6 del contrato: DES, DMO y DMI son de primera clase. Esta tabla es normativa para
> `engine.design.beam`; su versión ejecutable es `engine/design/beam/rules.py` (`RULES[nivel]`), que es
> la **única** fuente de decisiones por nivel en el código (sin ramas "DES o no-DES"). Cada fila
> dependiente del nivel tiene una prueba por nivel en `tests/design/beam/test_beam_levels.py`.
> Vigas fuera del sistema sísmico (`lateral_system=False`) usan la columna DMI (C.21.13 no implementado, se advierte).
> "—" = no aplica. Id del check entre corchetes.

| Requisito | DES (C.21.5, C.21.7) | DMO (C.21.3) | DMI (C.1–C.20: C.7, C.9–C.12) |
|---|---|---|---|
| Carga axial [GEOM-PU] | Pu ≤ Ag·f'c/10 — C.21.5.1.1 | Pu ≤ Ag·f'c/10 (si no, detallar como columna, C.21.3.5) — C.21.3.2 | — |
| Luz libre [GEOM-LN] | Ln ≥ 4d — C.21.5.1.2 | — | — |
| Ancho [GEOM-BW] | bw ≥ min(0.3h, 250 mm) («el más pequeño de») — C.21.5.1.3 | bw ≥ 200 mm — C.21.3.4.1 | — |
| Excentricidad viga–columna | — | ≤ 25 % del ancho del apoyo — C.21.3.4.2 (no implementada: la entrada no tiene excentricidad; se reporta como pendiente) | — |
| Ancho vs. apoyo [GEOM-BW-SUPPORT] | bw ≤ c2 + 2·min(c2, 0.75c1) — C.21.5.1.4 | — | — |
| ρmin [RHO-MIN] | As ≥ min(As,min, 4/3·As,req), arriba y abajo — C.10.5.1, C.10.5.3, C.21.5.2.1 | As ≥ As,min (ec. C.10-3) arriba y abajo en **toda** sección, sin la excepción 4/3 (también donde Mu = 0); design() exige As corrido ≥ As,min — C.10.5.1, C.21.3.4.3 | As ≥ min(As,min, 4/3·As,req) donde hay demanda — C.10.5.1, C.10.5.3 |
| ρmax por deformación [EPS-T] | εt ≥ 0.004 — C.10.3.5 | εt ≥ 0.004 — C.10.3.5 | εt ≥ 0.004 — C.10.3.5 |
| ρmax absoluto [RHO-025] | ρ ≤ 0.025 — C.21.5.2.1 | ρ ≤ 0.025 — C.21.3.4.3 | — |
| Barras continuas [CONT-2B] | ≥ 2 arriba y abajo — C.21.5.2.1 | ≥ 2 arriba y abajo de diámetro ≥ Nº 4 (1/2") ó 12M (solo cuentan esas) — C.21.3.4.3 | — |
| Mn⁺ cara ≥ k·Mn⁻ cara [MN-FACE] | k = 1/2 — C.21.5.2.2 | k = 1/3 — C.21.3.4.4 | — |
| Mn cualquier sección ≥ k·Mn,máx cara [MN-ANY] | k = 1/4 — C.21.5.2.2 | k = 1/5 — C.21.3.4.4 | — |
| Cortante de diseño [SHR-CAP] | Ve = (Mpr⁻ + Mpr⁺)/Ln + Vg, Mpr con 1.25fy y φ = 1, extremos opuestos — C.21.5.4.1 | menor de (a) (Mn⁻ + Mn⁺)/Ln + Vg con fy y (b) Vg + 2·VE (si se da `ve_E_kN`) — C.21.3.3 | cortante de análisis — C.11 |
| Vc = 0 en 2h [en SHR/SHR-CAP I/J] | si Ve,sismo ≥ ½Vu y Pu < Ag·f'c/20 — C.21.5.4.2 | Vc íntegro | Vc íntegro — C.11.2.1.1 |
| φ cortante | 0.75; 0.60 si Vn < V(Mn) — C.9.3.4(a) (en DES lo garantiza el diseño por capacidad) | 0.75; 0.60 si Vn < V(Mn) — C.9.3.4(a) (el artículo cubre explícitamente DMO y DES) | 0.75 — C.9.3.2.3 |
| Longitud confinada [LO] | 2h desde cada cara — C.21.5.3.1 | 2h desde cada cara — C.21.3.4.6 | — (las zonas I/J de estribos son solo partición de despiece) |
| Primer estribo [FIRST-HOOP] | ≤ 50 mm de la cara — C.21.5.3.2 | ≤ 50 mm — C.21.3.4.6 | — |
| s₀ en zona confinada [S-MAX-I/J] | min(d/4, 8·db,long,mín, 24·db,estribo, 300 mm) — C.21.5.3.2 (texto NSR-10 = ACI 318-08; el 6db/150 de ACI 318-14 no aplica) | min(d/4, 8·db,long,mín, 24·db,estribo, 300 mm) — C.21.3.4.6 | — |
| s fuera de zona confinada [S-MAX-C] | d/2 en toda la luz (estribos con gancho sísmico) — C.21.5.3.4; d/4 ≤ 300 si Vs > 0.33√f'c·bw·d — C.11.4.5.3 | d/2 en toda la luz, estribos con gancho sísmico — C.21.3.4.8; C.11.4.5.3 | d/2 ≤ 600 — C.11.4.5.1; C.11.4.5.3 |
| Av,min [AV-MIN] | en toda la luz — C.11.4.6.3 | en toda la luz — C.11.4.6.3 | solo si Vu > ½φVc — C.11.4.6.1, C.11.4.6.3 |
| Soporte lateral / ramas [LEGS] | esquinas + alternas, ≤ 150 mm libres — C.21.5.3.3, C.7.10.5.3 | ídem en la zona de estribos cerrados — C.21.3.4.7, C.7.10.5.3 | — |
| Gancho de estribos (detallado) | cerrado, sísmico 135° + 6db ≥ 75 mm — C.21.1, C.21.5.3.6 | estribos cerrados de confinamiento ≥ Nº 3 en 2h (C.21.3.4.6; ganchos sísmicos por definición, C.2); fuera de 2h estribos con gancho sísmico en ambos extremos (C.21.3.4.8) | estándar 90°/135° — C.7.1.3 |
| Anclaje en apoyo extremo [ANCH] | gancho 90°: ldh = fy·db/(5.4λ√f'c) ≥ max(8db, 150) — C.21.7.5.1 | ldh = 0.24ψe·fy/(λ√f'c)·db — C.12.5 | ídem — C.12.5 |
| Nudo interior [JOINT-20DB] | c1 ≥ 20·db de barras pasantes — C.21.7.2.3 | — | — |
| Traslapo: clase [LAP-LEN] | clase B 1.3ld — C.12.15.1 | clase B — C.12.15.1 | clase B — C.12.15.1 |
| Traslapo: ubicación [LAP-LOC] | fuera de nudos y de 2h desde la cara — C.21.5.2.3 | fuera de los nudos (penetración en el nudo = 0) — C.21.3.4.5 | — |
| Traslapo: estribos [LAP-STIRRUPS] | s ≤ min(d/4, 100 mm) — C.21.5.2.3 | — | — |
| Corte de barras [CUTOFF], 1/4 As⁺ al apoyo [POS-INTO-SUPPORT] | C.12.10.3, C.12.12.3, C.12.11.1 | ídem | ídem |
