# Metodología de diseño — Muros estructurales de concreto (NSR-10)

> Fuente: ARCO (VB.NET), módulo 06_Muros, estado a 2026-12-14 (último commit `19dc591`).
> Destino: `engine.design.wall` de CivilCode Studio, según
> [`design-module-contract.md`](../design-module-contract.md).
> Convenciones de este documento: unidades SI (kN, m, MPa; mm² para áreas de barra, mm
> para diámetros). **P > 0 = compresión** salvo que se diga lo contrario. Las referencias
> `archivo:línea` son relativas a `ARCO_Programa/DiagramaInteracción/` salvo que empiecen
> por `ARCO.Tests/` o `docs/`.
>
> Marcas usadas: **[EMPRESA]** = criterio de empresa, no normativo · **[BUG-ARCO]** /
> **[BUG-CC]** = posible error en ARCO / CivilCode (no corregido) · **[VERIFICAR]** =
> artículo o valor que hay que confirmar contra el texto oficial de NSR-10.

---

## 1. Alcance

### 1.1 Qué es un "muro" en ARCO
- **Muro** = conjunto de secciones de un *pier* de ETABS agrupadas por etiqueta
  (`Clases/Muros/Muros.vb`). **SeccionMuro** = una sección por piso con estaciones
  **Top** y **Bot** (`Clases/Muros/SeccionMuro.vb`).
- Sección **rectangular** `tw × Lw` (sin alas). La dirección del muro (X/Y) se deduce del
  `AxisAngle` de ETABS (`MuroCombinacionesCService.vb:119-122`, |sen| vs |cos|).
- Refuerzo **introducido por el ingeniero** (ARCO solo *verifica*; no propone refuerzo):
  barras verticales por calibre (#2…#10, sin #9), malla electrosoldada D-xxx (capas),
  refuerzo horizontal (barra, separación, capas) y elementos de borde I/D (longitud,
  barras, ramas, separación). Concepto de **sección patrón** (`S_Patron`) y secciones
  "similares" que copian el refuerzo (`Form_06_00_PagInfoMuros.vb:904-915`).

### 1.2 Estados límite que cubre ARCO
| Estado | Dónde |
|---|---|
| Flexo-compresión en el plano (P–M3 uniaxial, compatibilidad de deformaciones) | `MuroService.ActualizarDiagramaYFactor` |
| Cortante en el plano | `MuroService.FuncionCortante` |
| Cuantías mínimas ρh/ρv según nivel de cortante | `MuroService.FuncionCorteLimite` |
| Elementos de borde especiales: método de deformaciones (C.21.9.6.2) y de esfuerzos (C.21.9.6.3) | `Form_06_00_PagInfoMuros.VerificarMuro` |
| Longitud horizontal y vertical (LV) del EB; Ash de confinamiento; EB no especial | ídem + `MuroCService` |
| ALR (relación de carga axial) gravitacional y dinámica | `Form_06_PagMuros.Obtencion_Macroparametros` |
| Indicadores globales: %Vbasal, muros protagónicos, densidad, IM, derivas, torsión | `MurosMacroService`, `MurosAlturaService`, `MurosTorsionService` |
| Laboratorio de EB (métodos A–G, **experimental, no alimenta el diseño**) | `Formularios/06_Muros/LaboratorioEB/` |

### 1.3 Capacidad de disipación
| | DES | DMO | DMI |
|---|---|---|---|
| δu/hw mínimo (c_lim) | 0.007 (C.21.9.6.2) | 0.0035 (NSR-10 C.21.4.4.1) | sin rama propia → usa DES **[BUG-ARCO]** |
| σ límite EB (requiere / descontinuar) | 0.20 f'c / 0.15 f'c (C.21.9.6.3) | 0.30 f'c / 0.22 f'c (NSR-10 C.21.4.4.2) | → DES |
| Ash (coef. de la ec. sin Ag/Ach) | 0.09 (C.21-8) | 0.06 (NSR-10 C.21.4.4.3 → C.21-3) | → DES |
| Cortante, cuantías, DI | sin diferencia | sin diferencia | sin diferencia |

La disipación sale de `proyecto.ParametrosSismicos.NDE` (enum `eDisipasion {DES, DMO, DMI}`,
`eNum/eNum.vb:27-31`). Las funciones solo preguntan `If Dis = DMO`, así que **DMI recibe los
valores de DES** (`MuroService.vb:82, 98, 273`) — conservador pero no normativo (los muros DMI
se rigen por C.14 / C.11.9, sin elementos de borde especiales).

### 1.4 Qué NO cubre ARCO
- Flexión fuera del plano (M2, V3), esbeltez/pandeo fuera del plano (C.14.5/C.14.8), muros
  con alas (T, L, C) y ancho efectivo de ala (C.21.9.5.2), segmentos verticales/horizontales
  (*wall piers*, C.21.9.8), **vigas de acople** (C.21.9.7), juntas de construcción/cortante por
  fricción (C.21.9.9 / C.11.6), muros de baja altura (hw/lw < 2) con reglas propias,
  amplificación dinámica del cortante (no existe en NSR-10; sí en ACI 318-19 §18.10.3).
- **Despiece**: no genera traslapos, longitudes de desarrollo, ganchos ni cartillas de muros.
- **Diseño** (propuesta automática de refuerzo): no existe; solo verificación.
- Muros de contención/cortina y no estructurales: módulos aparte (12, 13, 05), fuera de alcance.

---

## 2. Entradas mapeadas al contrato

### 2.1 `Materials`
| Campo contrato | ARCO | Nota |
|---|---|---|
| `fc_MPa` | `SeccionMuro.fc` (por sección) | Se lee del nombre del material ETABS con `Mid(material,1,2)` (`Form_06_PagMuros.vb:204`) — frágil **[BUG-ARCO]** (p. ej. "4000Psi" → 40). |
| `fy_MPa` | 420 fijo (`VerificarMuro`, `Form_06_00_PagInfoMuros.vb:954`; `MuroService.FY_DIAGRAMA_MUROS`, `MuroService.vb:332`) | `cMuros.Opt_fy_Diseno` existe en Opciones pero **no se usa** **[BUG-ARCO]**. |
| `fyt_MPa` | = fy (420) | Ash usa `seccion.fy`. |
| `fy_malla_MPa` (nuevo) | 490 (`MuroService.FY_MALLA`, `MuroService.vb:350`) **[EMPRESA]** | Solo en DI y eje neutro; cortante usa 420 para toda ρh. |
| `Es_MPa` | 200 000 | |
| `lambda_` | no existe (=1.0) | |

### 2.2 `Geometry` → `WallGeometry` (propuesta)
```
WallGeometry
  label: str                     # Muro.Label / Name (pier ETABS)
  direction: "X" | "Y"           # DireccionPorAngulo(AxisAngle)
  axis_angle_deg: float          # para ubicar I/D en planta
  hw_m: float                    # altura real = máx z_top − mín z_bot (MurosMacroService.vb:89-94)
  sections: list[WallStorySection]
WallStorySection
  story: str
  z_bot_m, z_top_m: float        # Coor_Z_Bot / Coor_Z_Top
  tw_m, lw_m: float              # tw_Planos / Lw_Planos (editables; Model = de ETABS)
  fc_MPa: float
  is_pattern: bool; similar_to: str | None   # S_Patron / S_Similar
```
- `tw = min(B,H)`, `Lw = max(B,H)` de la tabla de secciones (`Form_06_PagMuros.vb:200-203`).
- **Hw** = altura total real del muro, no la del piso (decisión 2026-11-27,
  `MurosMacroService.ActualizarAlturaYEsbeltez`). Entra en δu/hw, en hw/lw y en el tope de LV.
- Sección crítica/base = menor `z_bot` (`MurosFichaService.SeccionBase`, `:94-97`).

### 2.3 `DemandSet`
- Fuente: ETABS "Pier Forces" (P, V2, V3, T, M2, M3 en Top y Bot por combinación). ARCO
  usa **solo P, V2 y M3**.
- **Signo**: ETABS P < 0 = compresión → se invierte **una sola vez** al importar
  (`MuroCService.PDesdeETABS`, `MuroCService.vb:94-96`; `Form_06_PagMuros.vb:337-344`).
  Campos legados `.P/.V2/.M3` = máximo absoluto entre Top y Bot (`Form_06_PagMuros.vb:332-336`).
- **Max/Min**: ETABS entrega dos filas por combinación envolvente ("(Max)", "(Min)").
  ARCO agrupa por nombre base (`MuroCService.NombreBase`, `:374-385`) y arma una envolvente
  conservadora **no simultánea** (Pu máx + M con signo del instante de mayor |M| + Vu máx,
  `MuroCService.vb:313-317`).
- `Demand(combo, station ∈ {Top, Bot}, P, V2, V3, T, M2, M3)`; metadatos por combinación que
  ARCO necesita y el contrato debe permitir (propuesta: `Combo.tags: set[str]`):

| Conjunto | ARCO | Uso |
|---|---|---|
| `design` | `ListA_Combinaciones_Design` | flexo, cortante, σ de EB, Vu |
| `seismic` | `ListA_Combinaciones_Sismo` | Vmax_S (%Vbasal, protagónicos) |
| `c_X`, `c_Y` | `Lista_Combinaciones_C_X/_Y` (subconjunto de design, propuesto por nombre y validado por el usuario) | c del método de deformaciones |
| `alr_G`, `alr_D` | `Lista_Combinaciones_ALR_G/_D` | ALR gravitacional / dinámico |
| `principal_dir` | `MuroCombinacionesCService.ClasificarCombinacion` | X / Y / Ninguno / Ambiguo |

  Regla de clasificación por nombre (`MuroCombinacionesCService.vb:56-104`): quita prefijo
  "(27_d) ", sufijo Max/Min y paréntesis internos; "envolvente/envelope" → Ninguno;
  `OrtX`/`OrtY` mandan (convención empresa: OrtX = 1.0·Sx + 0.3·Sy); si no, gana el mayor
  coeficiente de términos `SismoX|Sx|Ex|EQx|FHEx|SPx|SPECx|…`; empate → Ambiguo. En CivilCode
  esto debería venir **del análisis** (factores del caso por combinación), no del nombre.

### 2.4 Parámetros sísmicos y de desplazamiento (parte de `DesignOptions` o de un `SeismicContext`)
| Dato | ARCO | Nota |
|---|---|---|
| Disipación | `ParametrosSismicos.NDE` | DES/DMO/DMI |
| δu techo por dirección | `cMuros.D_Techo_X/_Y` (m) **escrito a mano** | `Opt_DuX/Y_YaAmplificado` se guarda pero **no se aplica** al c_lim **[BUG-ARCO]** (solo lo lee el laboratorio, `LabEB_Proyecto.vb:74-75`). |
| Perfil de desplazamientos por piso | `TablasEtabs.TablaDesplazPiso` (Story Max Over Avg / Diaphragm CM) | Derivas, torsión y laboratorio; no entra al diseño normativo. |
| Aa, Av, Fa, Fv, I, R₀, φa/φp/φr, Ct, α, Cu, T | `cParametrosSismicos` (+ import JSON plugin NSR-10, `Funciones/ParametrosSismicosImport.vb`, esquemas 1.0/1.1) | Solo informes (índice de rigidez H/Tcr); no entra a los chequeos de muro. |
| Límite de deriva | `cMuros.Opt_Deriva_Limite` (0.01) y `Opt_Deriva_Limite_Fis` (0 = elástico/0.7) | `MurosAlturaService.LimitesDeriva` (`:18-60`). |

### 2.5 `DesignOptions` (campos específicos de muro, con defaults de ARCO)
| Opción | Default | Fuente |
|---|---|---|
| `dissipation` | del proyecto | |
| `umbral_cd` | **0.895** (= redondear a 2 decimales y comparar con 0.90) | `Funciones/Funciones_00_Varias.vb:28` |
| `eb_method` | `Ambos` (`Deformaciones`/`Esfuerzos`/`Ambos`) | `cMuros.vb:9-13, 162-178` |
| `c_source` | `ARCO` (alternativa `ETABS`: C Depth de "Pier Design Summary") | `cMuros.vb:21-24` |
| `c_check_mode` | `SoloSeccionCritica` (solo informativo hoy) | `cMuros.vb:15-19` |
| `factor_clim` | 0.9 **[EMPRESA]** | `cMuros.Opt_Factor_CLim` |
| `apply_lw_mu4vu` | True | `Opt_Aplicar_LwMu4Vu` |
| `lv_por_demanda` | False (solo con método Deformaciones) | `Opt_LV_Reporte_Demanda`, `cMuros.vb:181-183` |
| `discontinue_015fc` | True (**sin efecto**, ver §3.6) | `Opt_Descontinuar_015fc` |
| `alr_limits` | moderado 0.20 / alerta 0.25 / límite 0.35 **[EMPRESA]** | `MurosFichaService.vb:28-45` |
| `protagonist_rule` | mínimo 0.40 / tope 0.80 / salto 0.75 + incluidos/excluidos **[EMPRESA]** | `MurosMacroService.vb:132-200` |
| `drift_limit` | 0.01 elástico; fisurado = 0.01/0.7 | `MurosAlturaService.vb:18-50` |
| `fy_malla` | 490 MPa **[EMPRESA]** | `MuroService.vb:350` |

### 2.6 `Reinforcement` → `WallReinforcement` (por sección y estación)
```
WallReinforcement (por WallStorySection)
  vertical_bars_top / _bot: dict[bar, count]   # #2..#10 (sin #9), total de la sección
  mesh: {type: "D-84".."D-335", layers: 0|1|2}  # mm²/m por capa (eDiccionarios.vb:91-102)
  horizontal: {bar, spacing_m, layers}
  boundary: {I_top, I_bot, D_top, D_bot}: BoundaryElement
BoundaryElement
  length_m (L_EB; Top=Bot), bars: dict[bar, count],
  hoop_bar ("#3".. o "User" con As equivalente), legs (ramas), spacing_m (s)
```
Áreas: ARCO tiene **dos tablas** — `BarraData.BarraAreas` (#2=32, #3=71, #4=129, #5=199,
#6=284, #7=387, #8=510, #10=819 mm²; db 6.4…32.3 mm, `eNum/eDiccionarios.vb:105-126`) y
`AreaRefuerzo` (#2=32.3 … #10=817.4, `Servicios/Funciones_Refuerzo.vb:5`). Diferencias < 0.3 %
pero rompen la "igualdad exacta" del contrato **[BUG-ARCO menor]** → CivilCode debe fijar una
sola tabla (sugerido: NSR-10 Tabla C.3.5.3-1, = `BarraData`).

---

## 3. Metodología paso a paso

### 3.0 Preparación de demandas (`Obtencion_Macroparametros`, `Form_06_PagMuros.vb:1426-1512`)
1. `Hw`, `Ar = Hw/Lw` reales.
2. **Vu de la sección** = máx |V2| entre las combinaciones `design` (`:1473-1478`). V2 legado =
   máx(|V2_top|, |V2_bot|) ⇒ un solo Vu por sección (Top y Bot comparten).
3. **Vmax_S** (base) = máx |V2| entre combinaciones `seismic` con sismo principal en la
   dirección del muro; si no hay, las `c_dir` (`MurosMacroService.vb:102-118`).
4. **ALR** (ver §3.7).
5. %Vbasal sísmico = Vmax_S / Σ Vmax_S (misma dirección); %Vbasal geométrico
   = t·Lw² / Σ t·Lw² **[EMPRESA]** (`:1483, 1491-1503`).

### 3.1 Refuerzo de la sección para el diagrama (`Form_06_00_PagInfoMuros.vb:583-900`)
- **Cuantía vertical colocada**: `As_v = Σ n_i·A_i + A_malla·capas·Lw`;
  `ρv,col[%] = As_v / (tw·Lw·10⁶) · 100` (`:592-599`).
- **Cuantía horizontal** (`MuroService.CalculoCuantia`, `:55-73`):
  `ρh = capas_malla·A_malla[mm²/m]/(tw·10⁶) + capas_h·(1/s_h)·A_barra/(tw·10⁶)` (tw en m,
  s en m). La malla D-xxx se asume cuadrada (misma área en ambas direcciones).
- **Ubicación de barras verticales** (`:774-842`): número de capas
  `CapasVerticales(capas_h, capas_malla, n_total)` (`MuroService.vb:342-347`: horizontal →
  malla → 2 si par → 1). Líneas `N = n_total / capas`, **equiespaciadas** a lo largo de Lw:
  `y_k = −Lw/2 + 0.02 + db/2 + k·(Lw − 0.04 − db_ref)/(N−1)`; asignación exterior→interior
  `[0, N−1, 1, N−2, …]` en orden de calibre (mayor primero). x = ±(tw/2 − 0.02 − db/2) (2 capas)
  o 0 (1 capa). Barras que no se reparten exactamente en las capas se truncan con aviso.
  **Observación**: las barras de la tabla de EB **no** entran al DI ni a c; el DI ve las barras
  totales repartidas uniformemente (no concentradas en los bordes). **[VERIFICAR con el ingeniero]**
- **Malla en el DI** (`MuroService.BarrasMalla`, `:164-194`): alambres virtuales cada
  0.15 m (`SEP_ALAMBRE_MALLA`), recubrimiento 0.05 m a los extremos, 0.025 m a las caras;
  `n = max(2, round((Lw−0.10)/0.15)+1)`; `As_total = A_malla·capas·Lw`; cada alambre con
  fy = 490 MPa.

### 3.2 Flexo-compresión — diagrama de interacción (`Funciones/Diagrama_Interaccion_Rectangular.vb:311-454`)
Sección rectangular B = tw, H = Lw, flexión alrededor del eje fuerte (M3). Hipótesis C.10.2:
- εcu = 0.003; bloque de Whitney `a = min(β1·c, H)`; `β1 = clamp(0.85 − 0.05(f'c−28)/7, 0.65, 0.85)` (C.10.2.7.3, `:322`).
- Acero elastoplástico por barra con su propio fy: `fs_i = clamp(Es·ε_i, ±fy_i)`,
  `ε_i = 0.003(c − d_i)/c`. Barras dentro del bloque comprimido descuentan `0.85 f'c`
  (`:384-386`).
- `Pn(c) = 0.85 f'c·B·a + Σ F_i` [kN]; `Mn(c) = |Cc·(H/2 − a/2) + Σ F_i·y_i|` [kN·m] respecto al centroide.
- **P₀** = 0.85 f'c (Ag − Ast) + Σ fy_i·As_i; **Pn,máx = 0.80·P₀** (C.10.3.6.2, estribos);
  **φPn,máx = 0.65·0.80·P₀** (`:350-356`). **Pmin = −Σ fy_i As_i**, φPmin = 0.9·Pmin (`:359-360`).
- **φ(εt)** único (`PhiFlexoCompresion`, `:302-309`, C.9.3.2.2/C.10.3.4): εt con signo de la
  barra más traccionada (la de menor y); εt ≤ εy → 0.65; εt ≥ 0.005 → 0.90; lineal entre.
  εy = fy_extrema/Es (fy de la barra extrema: malla → 490/200000).
- **Meseta horizontal** a 0.8·P₀: bisección de c* ∈ [H, 50H] con Pn(c*) = 0.8 P₀; punto
  (Mn(c*), 0.8 P₀), 9 puntos entre c* y H, luego barrido de c = H → 0.04 m en 50 pasos y cierre
  en tracción pura (`:410-449`). Salida: (φMn, φPn, Mn, Pn).
- Se arman **dos diagramas** por sección (Top y Bot) porque el refuerzo vertical puede diferir
  (`MuroService.ActualizarDiagramaYFactor`, `:361-381`).

### 3.3 Flexo-compresión — C/D
- Demanda por combinación `design` y estación: `(Mu, Pu) = (|M3_est|, P_est con signo)`
  (`MuroService.DemandaPM`, `:393-399`). Mu en valor absoluto ⇒ se supone refuerzo simétrico.
- **C/D radial**: `t` tal que `(t·Mu, t·Pu)` corta la curva φ (`FactorInteraccionDireccion`,
  `:299-328`); `C/D_DI = mín_combo t` (centinela 100 si no hay demanda). Nota: aquí el factor
  guardado **ya es C/D** (no D/C como en columnas).
- **C/D por cuantía** **[EMPRESA]**: `ρv,col / ρv,req(ETABS)` donde ρreq viene de "Shear Wall
  Pier Summary/Pier Dgn Sum" (`Form_06_PagMuros.vb:110-111`; `MurosResumenService.RelacionCuantia`).
- **Factor definitivo** **[EMPRESA]** (`MurosResumenService.FactorFlexoDefinitivo`, `:172-186`),
  comparando a 2 decimales contra `UMBRAL_CD`:
  ambos cumplen → mínimo; **solo uno cumple → el que cumple**; ninguno → máximo; uno NaN → el
  otro. ⚠ La regla "solo uno cumple → el que cumple" es **no conservadora**: si el DI de ARCO da
  0.70 y ETABS dice que basta, el muro pasa. Ver §10.

### 3.4 Cortante en el plano (`MuroService.vb:16-53`)
- Acv = tw·Lw (bruta, m²).
- **Umbral de cuantías mínimas reducidas** (C.21.9.2.1 → C.14.3):
  `V_lim = 0.083·√f'c·Acv·1000` [kN]. Si `Vu ≤ V_lim` → ρv,min = 0.0012, ρh,min = 0.0020 (C.14.3.2/3);
  si no → ρv,min = ρh,min = 0.0025 (C.21.9.2.1). ARCO no distingue barras > #5 (ρv,min = 0.0015).
- **Resistencia** (C.21.9.4.1, con φ = 0.75 de C.9.3.4 ya incluido):
  `φVc = 0.75·0.17·√f'c·Acv·1000`, `φVs = 0.75·ρh·fy·Acv·1000` (fy = 420), `φVn = φVc + φVs`,
  `C/D = φVn / Vu`.
  - **αc fijo = 0.17** (no aplica 0.25 para hw/lw ≤ 1.5) — conservador **[difiere de la norma]**.
  - **No** se verifica `Vn ≤ 0.83·√f'c·Acv` (C.21.9.4.4) en el veredicto; solo se dibuja la línea
    0.62 = 0.75·0.83 en el mapa ALR–cortante (`MurosFichaService.vb:48`).
  - Sin λ, sin amplificación de Vu.
- **Refuerzo horizontal mínimo**: `AsH,req = ρh,min[%]·tw·10⁴` [mm²/m]; `AsH,col = ρh·tw·10⁶`;
  C/D = AsH,col/AsH,req (`Form_06_00_PagInfoMuros.vb:974`, `Form_06_01_ResultadosMuros.vb:151-161`).
- ρv,min se muestra pero **no se verifica** (el veredicto vertical sale del ρreq de ETABS).

### 3.5 Elementos de borde — método de deformaciones (C.21.9.6.2)
1. **Combinaciones**: solo `c_dir` (sismo principal en la dirección del muro). Lista vacía ⇒
   no se calcula c de ARCO (cae a ETABS si existe) (`MuroCService.vb:205-215`; trampa
   documentada: en `DetalleCombinaciones_UnLado` la lista vacía significa "todas").
2. **c por combinación** (`MuroCService.DetalleCombinaciones_UnLado`, `:272-370`): por grupo de
   combinación base, `Pu = máx P_est` (con signo) y c = eje neutro que equilibra `Pn(c) = Pu`
   con la resistencia nominal (`AnalisisSeccionV2Service.CalcularEjeNeutroDadoP`, bisección
   80 iter., tolerancia 2·10⁻⁵ m, `Formularios/10_AnalisisSeccion/AnalisisSeccionV2Service.vb:42-132`).
   c depende **solo de Pu**. `c_max` = mayor c entre combinaciones; se asigna **el mismo c a I y D**
   (supone simetría).
3. **Límite**: `c_lim = Lw / (600 · máx(δu/Hw, r_min))`, r_min = 0.007 DES, 0.0035 DMO **[EMPRESA]**
   (`MuroService.EB_C`, `:75-91`). δu = `D_Techo_X/Y` (techo, del usuario); Hw = altura total.
4. **Requiere EB especial** si `c > c_lim / factor_clim` (0.9) **[EMPRESA: tolerancia]**
   (`Form_06_00_PagInfoMuros.vb:1096-1122`). Se evalúa en **todas** las secciones Top/Bot.
5. **Longitud horizontal requerida** (C.21.9.6.4(a)): `L_EB,req = máx(c − 0.1·Lw, c/2)`.
6. **Longitud vertical requerida (LV)** (`AcumularLVEB`, `:1278-1334`):
   - Por defecto: suma de alturas de pisos **contiguos desde el primero que requiere**
     (`AcumularAlturasContiguas`, `:1344-1363`; altura de piso = z_top − z_bot).
   - Si `apply_lw_mu4vu`: `LV = máx(LV_suma, LvPorDemanda)` cuando algún piso requiere.
   - `LvPorDemanda` (C.21.9.6.2(b)) = `máx(Lw, Mu/(4·Vu))` con Mu, Vu de la combinación que
     gobierna c en la sección de base; ignora Mu/4Vu si `Vu ≤ máx(1 kN, 0.01·Vmax_S)`; tope Hw
     (`MuroCService.vb:139-150`).
   - Con `lv_por_demanda` (solo método Deformaciones): LV requerido = LvPorDemanda en vez de la
     suma (`:160-175`). Veredicto `LV_col/LV_req ≥ UMBRAL_CD` (`CumpleLv`, `:178-182`).
   - LV colocado = alturas contiguas donde el EB colocado clasifica como "Especial".

### 3.6 Elementos de borde — método de esfuerzos (C.21.9.6.3)
1. Combinaciones: **todas** las `design`, por separado.
2. Esfuerzo elástico lineal de sección bruta por borde (`MuroCService.vb:338-344`):
   `σ_D = Pu/Ag + 6·M⁺máx/(tw·Lw²)`, `σ_I = Pu/Ag + 6·|M⁻|máx/(tw·Lw²)` [kPa → /1000 MPa],
   con Pu = máx del grupo Max/Min (envolvente no simultánea). Convención: **M3 > 0 comprime D**.
   σ por estación = máximo entre combinaciones (`Form_06_00_PagInfoMuros.vb:1005-1021`).
   Fuente alternativa: σ de ETABS (`SigmaChequeo`, `MuroCService.vb:118-128`).
3. **Requiere** si `σ > σ_máx / 0.9`, `σ_máx = 0.2 f'c` (DES) / 0.3 f'c (DMO) (`EB_Esf`, `:93-118`).
   El /0.9 es tolerancia **[EMPRESA]**.
4. Longitud horizontal: misma `máx(c − 0.1 Lw, c/2)` con el c del paso 3.5 (c de deformaciones).
5. **Descontinuación a 0.15 f'c (C.21.9.6.3)**: `σ_lim = 0.15 f'c` se calcula pero **no se usa**;
   `Opt_Descontinuar_015fc` no tiene efecto (comentario en `:1307-1312`) **[BUG-ARCO / pendiente]**.
   LV por esfuerzos = suma de pisos contiguos donde σ requiere.

### 3.7 ALR (relación de carga axial) **[EMPRESA]**
- `ALR_G = Pmax_G / (f'c·1000·Lw_Model·tw_Model)`, `ALR_D = Pmax_D / (…)`, en la **sección de
  base**, `Pmax = máx |P|` entre las combinaciones `alr_G` (servicio sin sismo) / `alr_D` (con
  sismo; si no hay lista, las `design`) (`Form_06_PagMuros.vb:1457-1482`).
- Límites del proyecto (`MurosFichaService.LimitesALR.De`): moderado 0.20, alerta 0.25, **límite
  0.35**. Solo los **protagónicos** deciden el veredicto del Reporte Inicial
  (`docs/informe-estado-muros.md:88, 122`). No es C/D: se reporta como `ratio`.
- Observaciones: |P| incluye tracción **[BUG-ARCO menor]**; usa dimensiones del modelo, no de
  planos.

### 3.8 Muros protagónicos **[EMPRESA]** (`MurosMacroService.NumeroProtagonicos`, `:162-183`)
Por dirección, ordenar por %Vb sísmico descendente; acumular. Con `acum ≥ tope (0.80)` se para
(motivo Tope). Desde que `acum ≥ mínimo (0.40)`, si `%Vb_i / %Vb_{i−1} ≤ salto (0.75)` se para
(motivo Salto). Muros con %Vb = 0 nunca entran. Ajustes manuales `Prot_Incluidos/Excluidos`
mandan sobre la regla.

### 3.9 Chequeos globales (informativos; no deciden el C/D del muro)
- **Derivas**: Δu/h por piso desde la tabla de desplazamientos (base del muro en u = 0); límite
  1 % (A.6.4.1); fisurado = elástico/0.7 (A.6.4.1.2). Valores de ETABS **sin amplificar**
  (`MurosAlturaService`, `docs`/CLAUDE.md).
- **Torsión** (Tabla A.3-6): Δmáx/Δprom de entrepiso (de la tabla *Story Max Over Avg*), > 1.2
  irregular (1aP), > 1.4 extrema (1bP); solo casos sísmicos en la dirección; pisos con
  Δprom < 10 % del máximo se ignoran (`MurosTorsionService.vb:4-33`).
- **Densidad** = ΣAg base / área de planta; **IM** = densidad / número de pisos con muros; sin
  umbral (`MurosMacroService.vb:46-53`).
- **Mapa ALR–cortante**: `v/√f'c = Vu/(Acv·1000·√f'c)` contra ALR, coloreado por hw/lw
  (≤ 1.5, 1.5–2, ≥ 2); líneas 0.083, 0.17, 0.62 (`MurosFichaService.vb:107-117`).

### 3.10 Laboratorio EB (experimental — no normativo, no alimenta el diseño)
`docs/laboratorio-eb.md`. Métodos: **A** NSR-10 (c_lim de 3.5, índice Cnom/Clim sin tolerancia);
**B** altura restante `r_i = |u_H − u_i|/(H − z_i)`; **C** deriva de entrepiso; **D** curvatura por
diferencias finitas, `Clim,φ = ε_lim/|φ|`; **E** curvatura por rotaciones (regresión, R²);
**F** reconstrucción elástica + plástica (`φe0 = 3δe/H²`, `δp = φp0(H·Lp/2 − Lp²/6)`);
**G** fibras extremas (`IDε = εc/ε_lim`). Cdemanda por fibras (Mander/Popovics no confinado).
Útil como *backlog* de investigación para CivilCode (ya hay `engine.analysis.moment_curvature`).

---

## 4. Tabla de verificaciones

C/D = capacidad/demanda (cumple si ≥ `umbral_cd`). "ratio" = relación con límite propio.

| id | Artículo | Demanda | Capacidad / límite | Métrica | Cumple si | En ARCO |
|---|---|---|---|---|---|---|
| `W-FLX-DI` | C.10.2, C.10.3, C.9.3.2.2, C.21.9.5 | (Pu, Mu) por combo y estación | curva φPn–φMn | C/D radial `t` | ≥ 0.895 | Sí |
| `W-FLX-RHO` | — **[EMPRESA]** | ρv,req (ETABS) | ρv,col | C/D | ≥ 0.895 | Sí |
| `W-FLX-DEF` | — **[EMPRESA]** | — | regla de §3.3 | C/D | ≥ 0.895 | Sí |
| `W-SH-VN` | C.21.9.4.1, C.9.3.4 | Vu = máx\|V2\| | φ(αc√f'c + ρh fy)Acv | C/D | ≥ 0.895 | Sí (αc = 0.17 fijo) |
| `W-SH-MAX` | C.21.9.4.4 | Vu | φ·0.83√f'c·Acv (segmento) / 0.66 conjunto (confirmado C.21.9.4.4) | C/D | ≥ 0.895 | **No** |
| `W-RHO-H` | C.21.9.2.1 / C.14.3.3 | ρh,min (0.0020 / 0.0025) | ρh,col | C/D | ≥ 0.895 | Sí |
| `W-RHO-V` | C.21.9.2.1 / C.14.3.2 | ρv,min (0.0012 / 0.0025) | ρv,col | C/D | ≥ 0.895 | Solo se muestra |
| `W-RHO-VH` | C.21.9.4.3 | ρh (si hw/lw ≤ 2) | ρv | ratio ρv/ρh | ≥ 1 | **No** |
| `W-CURT` | C.21.9.2.3, C.14.3.4 | Vu > 0.17√f'c Acv ó tw > 0.25 m | nº de cortinas | bool | ≥ 2 | **No** |
| `W-SPC` | C.21.9.2.1, C.14.3.5 | s_v, s_h | 450 mm; 3·tw | ratio | ≤ 1 | **No** |
| `W-EB-DEF` | C.21.9.6.2 | c (combos c_dir) | c_lim = Lw/(600·máx(δu/hw, 0.007)) | ratio c/c_lim | req. si > 1/0.9 | Sí |
| `W-EB-ESF` | C.21.9.6.3 | σ = P/A + 6M/(tw Lw²) | 0.2 f'c (DES) | ratio σ/0.2f'c | req. si > 1/0.9 | Sí |
| `W-EB-LH` | C.21.9.6.4(a) | máx(c − 0.1Lw, c/2) | L_EB colocada | C/D | ≥ 0.895 (índice) | Sí |
| `W-EB-LV` | C.21.9.6.2(b) | máx(Lw, Mu/4Vu) o Σ pisos | LV colocada | C/D | ≥ 0.895 | Sí |
| `W-EB-ASH` | C.21.9.6.4(c) → C.21.6.4.4 ec. C.21-8 | 0.09·s·bc·f'c/fyt | Ash = A_rama·nº ramas | C/D | ≥ 0.895 | Sí (una dirección) |
| `W-EB-S` | C.21.9.6.4(c) → C.21.6.4.3 | s colocado | s0 (ver §5.2) | ratio | ≤ 1 | Parcial (fórmula DMO) |
| `W-EB-NOESP` | C.21.9.6.5 | ρ_borde > 2.8/fy | refuerzo transversal, s ≤ 200 mm (confirmado C.21.9.6.5(a)) | — | — | Parcial **[EMPRESA]** |
| `W-EB-DEV` | C.21.9.6.4(d) | — | extensión en apoyo ≥ ld | — | — | **No** |
| `W-ALR` | — **[EMPRESA]** | Pmax/(f'c·Ag) | 0.35 (proyecto) | ratio | ≤ 1 | Sí (protagónicos) |
| `W-DRIFT` | A.6.4.1 | Δ/h por piso | 0.01 (fisurado /0.7) | ratio | ≤ 1 | Informativo |
| `W-TORS` | A.3.3.4 Tabla A.3-6 | Δmáx/Δprom | 1.2 / 1.4 | ratio | — | Informativo |

**Estado global del muro** en ARCO (`MurosResumenService.CalcularFila`, `:21-68`): cumple si
flexo ≥ 0.9 **y** cortante ≥ 0.9 **y** ningún EB requerido. Nótese: usa `0.9F` literal en vez de
`UMBRAL_CD` y declara "no cumple" a un muro que **requiere** EB aunque esté bien colocado
**[BUG-ARCO]** (las vistas de planta usan en cambio `MurosEBPlantaService.Indice`).

---

## 5. Selección de refuerzo, detallado y despiece

### 5.1 Lo que ARCO hace hoy
No selecciona refuerzo. Clasifica el EB **colocado** y calcula el Ash requerido:

**`MuroService.AceroH_EB`** (`:232-284`):
- `db_l` = **menor** calibre presente en el EB; `db_e` = diámetro del estribo.
- `s0 = mín(8·db_l, 16·db_e, tw/2, 150 mm)` — es la forma de **columnas DMO** (C.21.3.5.6),
  **no** la de DES (C.21.9.6.4(c) → C.21.6.4.3 con b/3: mín(b/3, 6·db, s0 = 100 + (350 − hx)/3 ∈
  [100,150])) **[BUG-ARCO]**. Tampoco es exactamente la de DMO: C.21.4.4.3 lleva el límite (c) a
  b/2 pero sin tomarlo menor que 150 mm (ARCO usa tw/2 sin ese piso: conservador).
- `bc = tw − 0.08`, `hc = L_EB − 0.08` (40 mm por lado a borde exterior del estribo).
- Si no hay separación y el EB es especial: `hc = L_EB,req − 0.08`, `s = mín(tw/2, 0.15)`.
- `Ash,req = 0.09·s·hc·f'c/fyt` (DES, C.21-8) ó `0.06·…` (DMO, C.21-3) [m² → ×10⁶ mm²]. Ec. con
  (Ag/Ach − 1) omitida (C.21-7 en DES según C.21.9.6.4(c); C.21-2 en DMO según C.21.4.4.3). Solo se verifica la dirección de las ramas **a través del espesor**
  (bc = hc a lo largo del muro); la dirección perpendicular (bc = tw − 0.08) no se chequea.
- Ash colocado = `A_estribo · ramas` (o "User" = As equivalente).
- **Clasificación del EB colocado** (`Form_06_00_PagInfoMuros.vb:1180-1222`): "Especial" si
  `0 < s ≤ s0`; "No especial" si `s ≥ s0`. **[BUG-ARCO]** en I-Bot, D-Top y D-Bot el segundo
  `ElseIf` compara contra `Ash_H_EBI_Top(0)` (s0 del EB I-Top) en lugar del suyo (`:1193, 1204, 1215`).
- **EB no especial** (C.21.9.6.5): si no requiere especial y `ρ_EB > 2.8·100/fy` [%]
  (`:1224-1244`), `RefH_Req = (round(L_EB/0.35) + 1)·32` mm² **[EMPRESA]** (≈ ramas #2 cada
  0.35 m). En `Button4` hay una versión previa que compara % contra fracción (2.8/420) y marca
  casi todo como "No especial"; queda sobrescrita en `VerificarMuro` (`:1068-1086`) **[BUG-ARCO
  inocuo / código muerto]**.
- **Índice del EB** (`MurosEBPlantaService.Indice`, `:76-84`): `mín(Ash,col/Ash,req, L_col/L_req)`;
  requerido sin colocar = 0. Estado "Corto" compara L sin tolerancia (`:49`) mientras el índice sí
  la usa **[inconsistencia menor]**.

### 5.2 Reglas que el módulo nuevo debe implementar (normativas)
- **Malla del alma**: ρv, ρh ≥ mínimos de §3.4; s ≤ 450 mm (y ≤ 3·tw en C.14); 2 cortinas si
  `Vu > 0.17·λ·√f'c·Acv` (C.21.9.2.3) o tw > 250 mm (C.14.3.4); ρv ≥ ρh si hw/lw ≤ 2 (C.21.9.4.3).
- **EB especial** (C.21.9.6.4): longitud horizontal `máx(c − 0.1Lw, c/2)` (+ ala efectiva y 300 mm
  en el alma si hay alas); ρ longitudinal del EB — ARCO documenta ≥ 0.005 (manual
  `criterios/03_muros.html` §6) pero **no lo verifica** (C.21.9.6.4 no fija cuantía mínima del EB:
  no es requisito NSR-10); confinamiento según C.21.6.4.2–C.21.6.4.4 excepto ec. C.21-7; hx ≤ 350 mm
  (C.21.6.4.2; en DMO C.21.3.5.8); extensión vertical
  ≥ máx(Lw, Mu/4Vu) (método deformaciones) o hasta σ < 0.15 f'c (método esfuerzos); extensión en el
  apoyo ≥ ld de la barra mayor (C.21.9.6.4(d)); refuerzo horizontal anclado en el núcleo
  confinado (C.21.9.6.4(e)).
- **EB no especial** (C.21.9.6.5): si ρ_borde > 2.8/fy, ganchos/estribos según C.21.6.4.2 con
  s ≤ 200 mm; gancho estándar (o estribos en U) del horizontal en extremos **salvo** que
  `Vu < 0.083 λ√f'c Acv` (C.21.9.6.5(b)).
- **Desarrollo y empalmes** (C.21.9.2.4): refuerzo desarrollado o empalmado para fy en tracción;
  donde la fluencia del longitudinal es probable, ld × 1.25 (C.21.9.2.4(c)); empalmes mecánicos y
  soldados según C.21.1.6 / C.21.1.7 (C.21.9.2.4(d)): tipo 1 y soldados no en la zona de fluencia. ARCO no tiene nada de esto.

### 5.3 Propuesta de algoritmo `design()` (no existe en ARCO; para revisión del ingeniero)
1. Espesor fijo (dato). Malla mínima por cortante: elegir (barra, s, cortinas) del catálogo que
   cumpla ρh ≥ máx(ρh,min, (Vu/φ − αc√f'c Acv)/(fy Acv)) y s ≤ s_max; ρv ≥ máx(ρv,min, ρh si hw/lw ≤ 2).
2. Flexo: iterar refuerzo concentrado en bordes (n barras por EB) hasta C/D_DI ≥ umbral en Top y
   Bot de todas las combinaciones; preferir aumentar calibre antes que número (criterio a definir).
3. EB: con c del refuerzo resultante, L_EB = redondeo hacia arriba a 0.05 m de máx(c − 0.1Lw, c/2,
   L mínima constructiva **[EMPRESA, por definir]**); estribos #3/#4 con s = mín(s0 DES, …) y ramas
   hasta Ash ≥ requerido en ambas direcciones; LV según §3.5/3.6.
4. Uniformizar por tramos de pisos (sección patrón) — criterio de empresa a confirmar.

---

## 6. Criterios de empresa (no normativos)

| # | Criterio | Valor | Dónde |
|---|---|---|---|
| E1 | Umbral único C/D | 0.895 (≡ 0.90 a 2 decimales) | `Funciones_00_Varias.vb:28` |
| E2 | Tolerancia en c_lim | requiere si c > c_lim/0.9 | `Opt_Factor_CLim`; `Form_06_00_PagInfoMuros.vb:1060, 1096` |
| E3 | Tolerancia en σ | requiere si σ > 0.2 f'c / 0.9 | `MuroService.vb:105-109` |
| E4 | δu/hw mínimo DMO | 0.0035 (es norma: C.21.4.4.1) | `MuroService.vb:77-85` |
| E5 | σ límite DMO / Ash DMO | 0.30 f'c (desc. 0.22 f'c) / 0.06 | `MuroService.vb:98-101, 273-275` (es norma: C.21.4.4.2, C.21.4.4.3) |
| E6 | fy malla electrosoldada | 490 MPa | `MuroService.vb:350` |
| E7 | Factor de flexo definitivo (ρ ETABS + DI ARCO) | regla mín/el que cumple/máx | `MurosResumenService.vb:172-186` |
| E8 | ALR | 0.20 / 0.25 / **0.35**, editable; solo protagónicos | `MurosFichaService.vb:28-45` |
| E9 | Protagónicos | 40 % mín., salto 75 %, tope 80 % + ajustes | `MurosMacroService.vb:132-200` |
| E10 | %Vbasal geométrico | t·Lw² / Σ t·Lw² (no t·Lw³ ni t·Lw) | `Form_06_PagMuros.vb:1483` |
| E11 | Ash EB no especial | (round(L/0.35)+1)·32 mm² | `Form_06_00_PagInfoMuros.vb:1227` |
| E12 | LV por demanda | máx(Lw, Mu/4Vu) en la base, ignorar si Vu ≤ máx(1 kN, 1 % Vmax_S), tope Hw | `MuroCService.vb:139-150` |
| E13 | Envolvente Max/Min no simultánea para c y σ | Pu máx + M máx | `MuroCService.vb:253-318` |
| E14 | Combinaciones de c por dirección (OrtX = 1.0Sx + 0.3Sy) | | `MuroCombinacionesCService.vb` |
| E15 | Densidad sin umbral; derivas límite 1 % editable con sustento | | `cMuros.vb:106-110` |
| E16 | Recubrimientos fijos en DI: 20 mm + db/2 (barras), 50 mm / 25 mm (malla) | | `Form_06_00_PagInfoMuros.vb:823-825`, `MuroService.vb:150, 183` |

---

## 7. Casos de referencia para tests

Tolerancia: 1 % salvo que se indique. Unidades: kN, m, MPa.

| # | Caso | Entrada | Esperado | Fuente |
|---|---|---|---|---|
| R1 | Cortante ARCO | tw 0.20, Lw 4.00, f'c 28, fy 420, ρh 0.0025, Vu 600 | φVc = 539.73; φVs = 630.00; φVn = 1169.73; C/D = 1.950; V_lim = 351.36 → ρmin 0.25 %/0.25 % | `MuroService.vb:16-53` (cálculo propio) |
| R2 | Cuantía horizontal | tw 0.20; malla D-188, 1 capa; #3 c/0.20 m, 2 capas | ρh = 0.00094 + 0.00355 = 0.00449 | `MuroService.CalculoCuantia` |
| R3 | c_lim DES | Lw 4.0, δu 0.285, Hw 30 | δu/hw = 0.0095 → c_lim = 0.701754 | `ARCO.Tests/LaboratorioEBTests.vb:40` |
| R4 | c_lim con mínimo | Lw 4.0, δu 0 (DES) | c_lim = 4/(600·0.007) = 0.952381 | `LaboratorioEBTests.vb:52, 136` |
| R5 | c_lim DMO | Lw 4.0, δu 0.05, Hw 30 | 0.001667 < 0.0035 → c_lim = 1.904762 | `MuroService.EB_C` |
| R6 | Eje neutro (Cnom) | tw 0.25, Lw 4.0, f'c 28, fy 420; por borde 3 pares #6 a 0.05/0.15/0.25 m del borde; alma #4 c/0.25 m en 2 cortinas de y = −1.5 a +1.5 (38 barras, As = 6762 mm²); Pu = 3000 | c = 0.80736 (±0.0005); a = 0.68626; Cc = 4083.2; Mn = 9804.9 (±5) kN·m; εt = 0.01168 → φ = 0.90 | `docs/laboratorio-eb.md` §4.4; `LaboratorioEBTests.vb:263-272` |
| R7 | Longitud EB | c 0.80736, Lw 4.0 | L_EB,req = máx(0.40736, 0.40368) = 0.4074 | `LaboratorioEBTests.vb:272` |
| R8 | Índice EB normativo | R6 + R3 | c/c_lim = 1.1505 → requiere (también con 0.9: 0.8074 > 0.7797) | `LaboratorioEBTests.vb:307` |
| R9 | σ y EB por esfuerzos | Pu 3000, M 9000, tw 0.25, Lw 4.0, f'c 28, DES | σ = 3.0 + 13.5 = 16.5 MPa > 0.2·28/0.9 = 6.222 → requiere | `MuroCService.vb:342`, `EB_Esf` |
| R10 | Umbral σ | f'c 28 DES; σ = 6.0 / 6.3 | 6.0 → "No requiere"; 6.3 → "Requiere" (límite 6.222) | `EB_Esf` |
| R11 | Ash EB | DES, tw 0.25, L_EB 0.60, EB con #6, estribo #3, s 0.10, f'c 28, fyt 420 | db_l 19.03, db_e 9.51 → s0 = 125 mm; Ash,req = 312 mm² (DMO 208) | `MuroService.AceroH_EB` |
| R12 | LV por demanda | Lw 4.0, Mu 9000, Vu 500, Hw 30 | máx(4.0, 4.5) = 4.5 m | `MuroCService.LvPorDemanda` |
| R13 | ALR | Pmax_D 6000, f'c 28, Lw 4.0, tw 0.25 | 0.2143 (< 0.35) | `Form_06_PagMuros.vb:1482` |
| R14 | Malla en DI | D-188, 2 capas, Lw 3.0 | As = 188·2·3 = 1128 mm², dos caras, |y| ≤ 1.5; φPmin = −0.9·490·As/1000 | `ARCO.Tests/MuroMallaDiagramaTests.vb:42-57, 121-126` |
| R15 | Capas verticales | (h, malla, n) | (2,0,8)→2; (1,2,8)→1; (0,2,8)→2; (0,0,8)→2; (0,0,7)→1; (0,0,0)→1 | `MuroMallaDiagramaTests.vb:129-136` |
| R16 | Factor definitivo | (ρ, DI) | (1.1,1.6)→1.1; (1.4,0.95)→0.95; (1.2,0.7)→1.2; (0.6,1.05)→1.05; (0.85,0.5)→0.85; (0.8999,1.5)→0.8999; (0.894,1.5)→1.5; (NaN,0.7)→0.7 | `ARCO.Tests/MuroFlexoDefinitivoTests.vb:20-51` |
| R17 | Signo de P en DI | misma |M|, P = −1200 vs +1200 (bajo balanceado) | C/D tracción < C/D compresión | `MuroFlexoDefinitivoTests.vb:122-140` |
| R18 | Protagónicos | %Vb = (0.25, 0.10, 0.09, 0.05, 0.05) | 3 (Salto); 10×0.10 → 8 (Tope); (0.2, 0.2, 0.15, 0.1) → 2 (Salto, 0.15/0.20 = 0.75) | `ARCO.Tests/MurosProtagonicosTests.vb:37-52` |
| R19 | Hw real | secciones con base en z ≠ 0 | Hw = 36.0, Ar = 6.0 | `ARCO.Tests/MurosMacroTests.vb:95-110` |
| R20 | Clasificación de combos | "(27_d) 1.2CM+1.0OrtX+1.0CV+1.6H" → X; "1.2CM+1.0SismoX+0.3SismoY" → X; "Envolvente" → Ninguno | | `ARCO.Tests/MuroCombinacionesCTests.vb` |
| R21 | Métodos del laboratorio (solo si se porta) | φ1 = 1.622222e-3 → Clim,φ = 1.849315; F: φe0 = 3.325e-4, φp0 = 6.31534e-3, Clim = 0.45127 | | `LaboratorioEBTests.vb:60-79` |

Caso a construir con ARCO (falta fixture end-to-end): un muro de 3 pisos con Pier Forces reales
exportando `MurosExportBaseService` (P/M/V gobernantes de c y σ por extremo) para validar el flujo
completo.

---

## 8. Comparación con CivilCode actual

Archivos: `apps/worker/src/civilcode_worker/tasks/design_walls.py` (DW),
`apps/worker/.../_rc_helpers.py` (RC), `packages/engine/src/engine/sections/nsr10_check.py` (NC),
`packages/engine/src/engine/analysis/interaction.py` (IA), `apps/api/.../models/wall_design.py`.

### 8.1 Existe / falta / difiere
| Tema | ARCO | CivilCode | Estado |
|---|---|---|---|
| Demandas por combinación (Pier Forces) | Sí, Top/Bot con signo | `Pu/Vu/Mu` de `config` con defaults 500/150/200 (DW:104-106) | **Falta** |
| Geometría Lw, hw | Por piso; Hw total real | `Lw` default 300 cm; `hw` = longitud del elemento (DW:119-121) | **Difiere / error** |
| Diagrama P–M NSR-10 | Whitney, φ(εt), 0.8P₀, fy por barra | IA: fibras OpenSees, momento **pico** M–φ, sin φ, sin 0.8P₀, εcu no fijado en 0.003 | **Difiere** (no apto como capacidad normativa) |
| Flexo-compresión C/D | Radial por combo | Solo `φPn,máx` vs Pu (DW:148-155) | **Falta** |
| Cortante | φ(0.17√f'c + ρh fy)Acv | φ(αc√f'c + ρh fy)Acv con αc interpolado y tope 0.83 (DW:137-146) | **Existe** (mejor en αc y tope) |
| Cuantías mínimas | 0.0012/0.0020 ó 0.0025 según Vu | Siempre 0.0025 (DW:108-109); NC usa ρ total para ρh | Difiere |
| Cortinas, s_max | No | s_max = mín(3t, 45 cm) sí; cortinas no | Parcial |
| EB por deformaciones | Sí | **No** | **Falta** |
| EB por esfuerzos | Sí | Proxy `Pu/Ag > 0.2f'c/100` (DW:158) | **Error** |
| L_EB, LV, Ash, s0 | Sí | `L = Lw/10` fijo (DW:159) | **Falta** |
| ALR, protagónicos, %Vb, derivas, torsión | Sí | No | **Falta** |
| Trazabilidad (`Check` con artículo y ecuación) | Parcial (tooltips) | No (warnings sueltos) | Falta |
| Diseño (proponer refuerzo) | No | Malla por ρ objetivo (DW:54-94) | Solo CivilCode |

### 8.2 Posibles errores en CivilCode **[BUG-CC]**
1. **Unidades del proxy de EB** (DW:158): `Pu/Ag_cm2` está en kN/cm²; `0.2·fc` MPa = `0.02·fc`
   kN/cm², pero el código usa `0.2·fc/100 = 0.002·fc` → umbral **10 veces menor**: casi todo muro
   "requiere EB". Además ignora el momento (σ debe incluir M·y/I) y el segundo criterio
   `Mu > 0.5·φPn,máx·Lw` no es normativo.
2. **hw del piso en αc** (DW:121, 126, 137): `hw = |z_j − z_i|` es la altura del elemento (un piso),
   no la del muro. Un muro de 30 m con Lw = 3 m y piso de 3 m da hw/Lw = 1 → αc = 0.25 en lugar de
   0.17: **sobrestima Vc ~47 %** (no conservador).
3. **Demandas por defecto**: si no hay overrides, verifica con 500/150/200 kN y reporta "ok"
   (DW:104-106, 181) — resultado engañoso. Debe fallar sin demandas reales.
4. **Mensaje de Vn máx invertido** (DW:170-171): "Vn requerido excede Vn_max" se dispara cuando la
   *capacidad* calculada supera el tope (situación normal en muros muy reforzados); la verificación
   correcta es `Vu ≤ φ·0.83√f'c·Acv`.
5. **Espesor desde `b_m`** (DW:122-123): para una sección de muro ETABS, `b_m` puede ser Lw; no se
   aplica `tw = min(B,H)` como en ARCO.
6. **Una sola cortina implícita** en `_select_wall_mesh` (ρ = A_b/(s·t)) sin verificar C.21.9.2.3.
7. **NC `_checks_muro`** (NC:203-273): usa `rho = steel_area/gross_area` tanto para ρv como para ρh
   (ρh no se puede inferir de la sección transversal); aplica 0.0012 con fy ≥ 420 sin verificar
   barra ≤ #5; aplica 0.0025 también a DMO (correcto: C.21.4.4 → C.21.9.2.1).
8. `cover_mm` se lee y no se usa (DW:100). Áreas de barra = π·db²/4 (RC:41-43), distintas de la tabla
   NSR-10 de ARCO (p. ej. #4: 126.7 vs 129 mm²) → rompe "igualdad exacta" con fixtures de ARCO.
9. `phi_Pn_max` (DW:150-155) usa `Ast = ρv·Ag` con ρv de la malla elegida, sin las barras de borde.

### 8.3 Posibles errores en ARCO (resumen; detalle en §3, §5) **[BUG-ARCO]**
| # | Descripción | Ref. |
|---|---|---|
| A1 | Clasificación del EB colocado de I-Bot/D-Top/D-Bot compara contra s0 de I-Top | `Form_06_00_PagInfoMuros.vb:1193, 1204, 1215` |
| A2 | `Button4`: ρ_EB en % comparado con 2.8/420 en fracción (sobrescrito luego; código muerto) | `:673, 685, 752, 765` |
| A3 | fy = 420 fijo; `Opt_fy_Diseno` sin efecto | `:954, 968`; `cMuros.vb:90` |
| A4 | `Opt_DuX/Y_YaAmplificado` y `Opt_Descontinuar_015fc` sin efecto en el diseño | `cMuros.vb:85-89`; `:1307-1312` |
| A5 | DMI cae en los valores de DES (EB_C, EB_Esf, AceroH_EB) | `MuroService.vb:82, 98, 273` |
| A6 | s0 del EB con fórmula de columna DMO (8db, 16dbe, b/2, 150) en vez de C.21.6.4.3 | `MuroService.vb:257` |
| A7 | Ash solo en una dirección | `MuroService.vb:259-277` |
| A8 | αc = 0.17 fijo y sin tope 0.83√f'c en el veredicto | `MuroService.vb:40-45` |
| A9 | Factor definitivo de flexo no conservador cuando solo una lectura cumple | `MurosResumenService.vb:183-184` |
| A10 | Estado global: `0.9F` literal y EB requerido ⇒ "no cumple" aunque esté colocado | `MurosResumenService.vb:63-66` |
| A11 | Barras de EB no entran al DI (barras totales equiespaciadas); mismo c en I y D | `Form_06_00_PagInfoMuros.vb:793-842`; `MuroCService.vb:18-20` |
| A12 | ALR con |P| (tracción cuenta como compresión) y dimensiones del modelo | `Form_06_PagMuros.vb:1460-1482` |
| A13 | f'c leído de los 2 primeros caracteres del material | `Form_06_PagMuros.vb:204` |
| A14 | Fallback silencioso al c de ETABS (calculado con todas las combinaciones) cuando no hay combos en la dirección | `Form_06_00_PagInfoMuros.vb:995-999, 1056-1059` |
| A15 | Documentación HTML desactualizada (δu/hw 0.0075, "Bresler", C/D = 1/Factor) | `Documentacion/criterios/03_muros.html` |
| A16 | Dos tablas de áreas de barra | `eNum/eDiccionarios.vb:106-115` vs `Servicios/Funciones_Refuerzo.vb:5` |
| A17 | `RefH_W_Col.Acero_T = (1/s + 1)·A·capas` (fórmula rara, no se usa) | `Form_06_00_PagInfoMuros.vb:605` |
| A18 | Estado "Corto" sin tolerancia vs índice con tolerancia | `MurosEBPlantaService.vb:49, 79-82` |

---

## 9. Propuesta del módulo `engine.design.wall`

### 9.1 Núcleo compartido con columnas: `engine.design.common.interaction`
Portar el motor de ARCO como **función pura** (sin OpenSees) — es la que da capacidad normativa:
```
interaction.py
  Bar(y_m, z_m, area_mm2, fy_MPa | None)            # fy por barra (malla 490)
  RectSection(b_m, h_m, fc_MPa, bars, Es=200000)
  beta1(fc) -> float                                 # C.10.2.7.3
  phi_flexo_compresion(eps_t, eps_y, spiral=False)   # C.9.3.2.2 (εt con signo)
  eval_c(section, c, theta=0) -> (Pn, Mn, phi, eps_t)   # Whitney + compatibilidad, descuento 0.85f'c
  diagram(section, theta=0, n=50) -> Diagram         # meseta 0.8·P0 por bisección de c*, barrido, tracción
  cd_radial(diagram, Mu, Pu) -> (t, punto)           # FactorInteraccionDireccion
  c_for_P(section, Pu) -> NeutralAxisState           # CalcularEjeNeutroDadoP (bisección)
```
Columnas usan `theta ≠ 0` / biaxial; muros usan `theta = 0` sobre (tw, Lw). Tests: R6, R14, R17 y
los de columnas. `engine.analysis.interaction` (fibras) queda para análisis no lineal / laboratorio.

### 9.2 Estructura
```
engine/design/wall/
  __init__.py      # WallDesignModule(element_type="wall", code="NSR-10", version="0.1.0"); registro
  inputs.py        # WallGeometry, WallStorySection, WallReinforcement, BoundaryElement,
                   # WallOptions (extiende DesignOptions: §2.5), SeismicContext (δu, perfiles)
  demands.py       # agrupación Max/Min, envolvente no simultánea (E13), filtros por tags,
                   # clasificación de dirección; Vu por sección; Vmax_S
  layout.py        # barras → coordenadas (CapasVerticales, malla virtual, EB en sus bordes*)
  flexure.py       # W-FLX-DI (usa common.interaction); W-FLX-RHO/DEF opcional (E7) detrás de flag
  shear.py         # W-SH-VN (αc normativo, opción αc=0.17 "modo ARCO"), W-SH-MAX, W-RHO-*, W-CURT, W-SPC
  boundary.py      # c por combinación (c_for_P), c_lim, σ, W-EB-DEF/ESF/LH/LV/ASH/S/NOESP
  axial.py         # W-ALR (ratio) — y protagonistas
  global_checks.py # derivas, torsión, densidad/IM (nivel edificio, no por muro)
  designer.py      # design()/check(); agrega checks por sección/estación/borde → DesignResult
tests/design/wall/
  test_interaction_wall.py (R6, R14, R17) · test_shear.py (R1, R2) · test_boundary.py (R3–R12)
  test_axial.py (R13, R18) · test_demands.py (R20) · test_arco_parity.py (modo "ARCO")
```
\* Decidir con el ingeniero si las barras de EB se ubican en los bordes (correcto) o se replica el
reparto uniforme de ARCO para paridad (A11). Propuesta: correcto por defecto + flag `arco_compat`.

### 9.3 Salida (`DesignResult`)
- Un `Check` por (sección, estación Top/Bot, borde I/D cuando aplique, verificación) con
  `governing_combo` y `equation` sustituida, p. ej.
  `"c_lim = 4.00/(600·max(0.285/30.0, 0.007)) = 0.702 m; c = 0.807 m (combo 27_d) → requiere EB"`.
- Las tolerancias de empresa (E2, E3) se reportan **aparte** de la relación cruda
  (`ratio = c/c_lim = 1.15`, `limit = 1/0.9`), como hace el laboratorio.
- `status`: fail si algún C/D < umbral o algún EB requerido no está colocado/corto/Ash insuficiente;
  warn para ALR > alerta, derivas, torsión, opciones "modo ARCO".
- `trace`: c por combinación, σ por borde, LV acumulada por piso (para la memoria).

### 9.4 Orquestación (worker)
`design_walls.py` debe quedar como: cargar Pier Forces por combinación (Top/Bot, P con signo
compresión > 0), secciones por piso del pier, refuerzo (si `check`), opciones del proyecto →
`WallDesignModule.check/design` → persistir. Eliminar los defaults de demanda y geometría.

---

## 10. Dudas para el ingeniero

1. **Factor definitivo de flexo (E7)**: ¿se mantiene "si solo una lectura cumple, vale la que
   cumple"? Con el DI propio de CivilCode, ¿se elimina la lectura de ρreq de ETABS?
2. **DMO**: ¿de dónde salen δu/hw ≥ 0.0035, σ ≤ 0.30 f'c (0.22 f'c) y Ash con 0.06? ¿Son de NSR-10
   (qué artículo) o de la empresa? ¿Qué hacer con **DMI** (hoy recibe DES)?
3. **Tolerancias 0.9** sobre c_lim y σ: ¿se conservan en CivilCode? ¿Se reportan como C/D o como
   veredicto "requiere"?
4. **δu**: ¿se automatiza desde el análisis (desplazamiento de techo de diseño en la dirección del
   muro, con o sin amplificación)? ¿Qué significa exactamente "ya amplificado"?
5. **Barras del EB en el DI** (A11): ¿se modelan en los bordes? ¿c distinto para I y D con refuerzo
   asimétrico?
6. **αc**: ¿adoptar 0.25–0.17 normativo (CivilCode) o mantener 0.17 fijo (ARCO)? ¿Cortante por
   combinación o Vu máx de la sección?
7. **s0 del EB** (A6): confirmar la fórmula a usar para DES (C.21.6.4.3) y si se exige ρ_EB ≥ 0.005.
8. **Ash en dos direcciones** (A7): ¿se verifica también bc = tw − 2·rec?
9. **Descontinuación 0.15 f'c**: ¿implementarla para la LV por esfuerzos?
10. **Sección crítica**: con `SoloSeccionCritica`, ¿el método de deformaciones debe aplicarse solo en
    la base (como la norma) en lugar de todas las secciones? Hoy se evalúa en todas.
11. **ALR**: ¿Pmax con signo (solo compresión)? ¿Dimensiones de planos o modelo? ¿Límite 0.35 solo
    para protagónicos?
12. **EB no especial** (E11): ¿la fórmula (round(L/0.35)+1)·32 mm² es un criterio vigente?
13. **Despiece**: ¿criterios de empresa para traslapos de verticales (zona de traslapo por piso,
    % de barras empalmadas por sección), longitudes mínimas de EB y uniformización por tramos?
14. **Fuera de plano** y **vigas de acople**: ¿entran en el alcance de la primera versión?

---

## 11. Índice de referencias a código ARCO

Rutas relativas a `ARCO_Programa/DiagramaInteracción/` (salvo `ARCO.Tests/` y `docs/`).

| Tema | Referencia |
|---|---|
| Umbral C/D | `Funciones/Funciones_00_Varias.vb:28` |
| φ flexo-compresión | `Funciones/Diagrama_Interaccion_Rectangular.vb:302-309` |
| Diagrama de interacción rectangular | `Funciones/Diagrama_Interaccion_Rectangular.vb:311-454` (β1 `:322`, P₀ `:350-356`, Pmin `:359`, evaluación `:371-393`, meseta `:410-433`, barrido `:436-445`) |
| Eje neutro dado P | `Formularios/10_AnalisisSeccion/AnalisisSeccionV2Service.vb:42-132, 160-200` |
| Cuantías mínimas / V_lim | `Formularios/06_Muros/MuroService.vb:16-34` |
| Cortante | `Formularios/06_Muros/MuroService.vb:36-53` |
| Cuantía ρh | `Formularios/06_Muros/MuroService.vb:55-73` |
| c_lim | `Formularios/06_Muros/MuroService.vb:75-91` |
| σ límite | `Formularios/06_Muros/MuroService.vb:93-118` |
| Malla en DI | `Formularios/06_Muros/MuroService.vb:146-207` |
| Ash / s0 EB | `Formularios/06_Muros/MuroService.vb:232-284` |
| C/D radial | `Formularios/06_Muros/MuroService.vb:299-328, 393-433` |
| Capas verticales, fy malla | `Formularios/06_Muros/MuroService.vb:332-350` |
| DI + C/D por sección | `Formularios/06_Muros/MuroService.vb:361-381` |
| Signo P | `Formularios/06_Muros/MuroCService.vb:88-96` |
| σ de chequeo | `Formularios/06_Muros/MuroCService.vb:113-128` |
| LV por demanda | `Formularios/06_Muros/MuroCService.vb:130-182` |
| c por dirección / detalle combos | `Formularios/06_Muros/MuroCService.vb:184-370` |
| Clasificación de combinaciones, dirección | `Formularios/06_Muros/MuroCombinacionesCService.vb:56-122` |
| Lectura de refuerzo, cuantías, EB | `Formularios/06_Muros/Form_06_00_PagInfoMuros.vb:448-770` |
| Ubicación de barras | `Formularios/06_Muros/Form_06_00_PagInfoMuros.vb:772-900` |
| Verificación del muro | `Formularios/06_Muros/Form_06_00_PagInfoMuros.vb:948-1251` |
| LV acumulada | `Formularios/06_Muros/Form_06_00_PagInfoMuros.vb:1278-1363` |
| Índices de columnas EB | `Formularios/06_Muros/Form_06_00_PagInfoMuros.vb:232-271` |
| Importación (geometría, dirección, signos) | `Formularios/06_Muros/Form_06_PagMuros.vb:60-133, 190-231, 330-344` |
| Macroparámetros (Vu, ALR, %Vb) | `Formularios/06_Muros/Form_06_PagMuros.vb:1426-1512` |
| Resultados (tablas y veredictos) | `Formularios/06_Muros/Form_06_01_ResultadosMuros.vb:80-200` |
| Factor definitivo, estado global | `Formularios/06_Muros/MurosResumenService.vb:21-83, 166-200` |
| Índice EB en planta | `Formularios/06_Muros/MurosEBPlantaService.vb:28-84` |
| ALR límites, mapa | `Formularios/06_Muros/MurosFichaService.vb:24-148` |
| Densidad, Hw, protagónicos | `Formularios/06_Muros/MurosMacroService.vb:27-218` |
| Torsión | `Formularios/06_Muros/MurosTorsionService.vb:4-33` |
| Límites de deriva | `Formularios/06_Muros/MurosAlturaService.vb:14-60` |
| Opciones de diseño | `Clases/Muros/cMuros.vb:9-24, 76-117, 147-197`; `Formularios/06_Muros/Form_Muros_Opciones.vb:236-248, 388-440` |
| Enum disipación | `eNum/eNum.vb:27-31` |
| Áreas de malla y barras | `eNum/eDiccionarios.vb:91-126`; `Servicios/Funciones_Refuerzo.vb:5` |
| Parámetros sísmicos (import plugin) | `Funciones/ParametrosSismicosImport.vb` |
| Laboratorio EB | `Formularios/06_Muros/LaboratorioEB/LabEB_Modelos.vb:141-152`, `LabEB_Detallado.vb:13`, `docs/laboratorio-eb.md` |
| Export base (σ ↔ deformaciones) | `Formularios/06_Muros/MurosExportBaseService.vb` |
| Documentación de criterios (desactualizada) | `Documentacion/criterios/03_muros.html`, `Documentacion/manual/05_muros.html` |
| Reporte Inicial: criterios | `docs/informe-estado-muros.md:88-166` |
| Tests | `ARCO.Tests/LaboratorioEBTests.vb`, `MuroFlexoDefinitivoTests.vb`, `MuroMallaDiagramaTests.vb`, `MurosMacroTests.vb`, `MurosProtagonicosTests.vb`, `MuroCombinacionesCTests.vb`, `MurosEBPlantaServiceTests.vb`, `MurosExportBaseServiceTests.vb` |

---

## 12. Matriz de requisitos por nivel de disipación

Regla 6 del contrato: DES, DMO y DMI son de primera clase. Implementación única en
`engine/design/wall/levels.py` (`LevelRules`, una entrada explícita por nivel; ningún otro archivo
decide "DMI vs resto"). Tests: `tests/design/wall/test_wall_levels.py` (una prueba por fila y nivel +
punta a punta `design()`/`check()` del mismo muro en los tres niveles).
Artículos y valores contrastados con el texto oficial NSR-10, Título C (2026-12-14). DMO: C.21.4.4
exige a los muros DMO vaciados en sitio **y a sus vigas de acople** todo C.21.9 con cuatro excepciones
(C.21.4.4.1 δu/hw ≥ 0.0035; C.21.4.4.2 σ 0.30/0.22f'c; C.21.4.4.3 confinamiento del EB según
C.21.3.5; C.21.4.4.4 no se exige C.21.9.9); por eso las filas "Igual que DES" se citan como
"C.21.4.4 → C.21.9.x". Los valores normativos DMO que la empresa puede sustituir llevan su clave de
`opts.company`; si se sustituyen, el chequeo/diseño emite una nota con el valor NSR-10.
Numeración de ecuaciones NSR-10 (no la de ACI 318): Ash DES C.21-7/C.21-8; Ash DMO C.21-2/C.21-3.

| Requisito | DES | DMO | DMI |
|---|---|---|---|
| Flexo-compresión P-M | C.10.2, C.10.3.6, C.9.3.2.2, C.21.9.5 (εcu 0.003, φ(εt), 0.8P₀, aletas efectivas) | Igual que DES (C.21.4.4 → C.21.9.5) | C.14.4 → C.10 (mismo núcleo P-M) |
| ρl, ρt mínimos | C.21.9.2.1: 0.0025 si Vu > 0.083λ√f'c·Acv; si no C.14.3 (0.0012/0.0020 barras ≤ #5 con fy ≥ 420; 0.0015/0.0025 otras) | Igual que DES (C.21.4.4 → C.21.9.2.1) | C.11.9.8–9: si Vu > 0.5φVc ⇒ ρt ≥ 0.0025 y ρl ≥ 0.0025 + 0.5(2.5 − hw/lw)(ρt − 0.0025) ≥ 0.0025 (≤ ρt); si no C.14.3 |
| Excepción de vivienda (`WallDesignInput.building`) | C.21.9.2.2: Grupo de Uso I (A.2.5.1.4, ocupación normal), hasta 3 pisos y solo vivienda ⇒ cuantías de C.14.3 aunque Vu > 0.083λ√f'c·Acv; sin `BuildingUse` declarado no se aplica | Igual (C.21.4.4 → C.21.9.2.2) | No aplica: DMI no usa C.21.9.2.1 y la excepción no releva el refuerzo por cortante de C.11.9.9 |
| ρl ≥ ρt si hw/lw ≤ 2 | C.21.9.4.3 | Igual (C.21.4.4 → C.21.9.4.3) | No aplica (sustituido por la ec. de C.11.9.9.4) |
| Número de cortinas | 2 si Vu > 0.17λ√f'c·Acv (C.21.9.2.3) o tw > 250 mm (C.14.3.4) | Igual que DES (C.21.4.4 → C.21.9.2.3) | 2 solo si tw > 250 mm (C.14.3.4) |
| Separación del refuerzo distribuido | ≤ min(3tw, 450 mm) (C.21.9.2.1, C.14.3.5) | Igual que DES (C.21.4.4 → C.21.9.2.1) | sl ≤ min(lw/3, 3h, 450); st ≤ min(lw/5, 3h, 450) (C.11.9.9.3/5, C.14.3.5) |
| Resistencia a cortante Vn | Acv(αc λ√f'c + ρt fy), αc 0.25 (hw/lw ≤ 1.5) → 0.17 (≥ 2), hw total; segmentos: mayor hw/lw (C.21.9.4.1-2) | Igual que DES (C.21.4.4 → C.21.9.4.1-2) | Vc + Vs con d = 0.8lw: 0.17λ√f'c·h·d + ρt fy h d (C.11.9.4, C.11.9.5, C.11.9.9) |
| Topes de cortante | 0.83√f'c·Acv por segmento; 0.66√f'c·ΣAcv pilas con fuerza común (C.21.9.4.4) | Igual que DES (C.21.4.4 → C.21.9.4.4) | 0.83√f'c·h·d (C.11.9.3); sin tope de grupo |
| φ cortante | 0.60 si Vn < V(Mn) (C.9.3.4a), si no 0.75 | Igual que DES — C.9.3.4 rige estructuras DMO y DES (no es opcional) | 0.75 (C.9.3.2.3) |
| EB especial — método de deformaciones | c ≥ lw/(600·max(δu/hw, 0.007)) (C.21.9.6.2) | δu/hw mínimo 0.0035 (C.21.4.4.1; `wall_dmo_drift_min`) | No aplica (sin EB especiales) |
| EB especial — método de esfuerzos | σ > 0.20f'c; descontinuar si σ < 0.15f'c (C.21.9.6.3) | σ > 0.30f'c; descontinuar si σ < 0.22f'c (C.21.4.4.2; `wall_dmo_sigma_require/_discontinue`) | No aplica |
| Longitud horizontal del EB | max(c − 0.1lw, c/2); con aleta ≥ tf + 300 mm (C.21.9.6.4a-b) | Igual que DES (C.21.4.4 → C.21.9.6.4a-b) | No aplica |
| Ash (dos direcciones) | 0.09·s·bc·f'c/fyt (C.21-8), sin ec. C.21-7 (C.21.9.6.4c → C.21.6.4.4(b)) | 0.06·s·bc·f'c/fyt (C.21-3), sin ec. C.21-2 (C.21.4.4.3 → C.21.3.5.7; `wall_dmo_ash_coef`) | No aplica |
| Separación de estribos del EB | min(b/3, 6db, s0), s0 = 100 + (350 − hx)/3 ∈ [100, 150] (C.21.9.6.4c sustituye el b/4 de C.21.6.4.3(a) por b/3) | min(8db, 16dbe, max(b/2, 150), 150 mm) = min(8db, 16dbe, 150 mm) (C.21.4.4.3 → C.21.3.5.6(a)-(d): el límite (c) es b/2 sin necesidad de tomarlo menor de 150 mm) | No aplica |
| hx entre ramas | ≤ 350 mm (C.21.9.6.4c → C.21.6.4.2) | ≤ 350 mm (C.21.4.4.3 → C.21.3.5.8) | No aplica |
| Extensión vertical del EB | ≥ max(lw, Mu/4Vu) desde la sección crítica (C.21.9.6.2b); por esfuerzos hasta σ < 0.15f'c | Igual con σ < 0.22f'c (C.21.4.4.2) | No aplica |
| Extensión del confinamiento en el apoyo | ld de la barra mayor; 300 mm en zapata/losa (C.21.9.6.4d) | Igual (C.21.4.4 → C.21.9.6.4d) | No aplica |
| Anclaje del horizontal en el núcleo del EB | Desarrollar fy dentro del núcleo: ld recto o ldh con gancho (C.21.9.6.4e, C.12.2/C.12.5) | Igual (C.21.4.4 → C.21.9.6.4e) | No aplica |
| Borde no especial | ρ_borde > 2.8/fy ⇒ estribos (C.21.6.4.2, C.21.9.6.4a) con s ≤ 200 mm (C.21.9.6.5a) | Igual (C.21.4.4 → C.21.9.6.5a) | ρ_borde > 0.01 ⇒ estribos C.7.10, s ≤ min(16db, 48dbe, tw) (C.14.3.6) |
| Gancho del horizontal en extremos sin EB | Si Vu ≥ 0.083λ√f'c·Acv (C.21.9.6.5b) | Igual (C.21.4.4 → C.21.9.6.5b) | No se exige |
| Zona de fluencia probable (empalmes) | Desde la sección crítica hasta max(lw, Mu/4Vu) (C.21.9.2.4c) *(pendiente: C.21.9.2.4(c) no fija la altura de la zona donde la fluencia es probable; se adopta la de C.21.9.6.2(b) como criterio CivilCode)* | Igual (mismo pendiente) | No aplica |
| Traslapo del vertical del alma y del borde | Clase B: 1.3·(1.25·ld) en zona de fluencia, 1.3·ld fuera (C.21.9.2.4c, C.12.15.1, C.12.2.2) — `W-SPL-V`, `W-SPL-EB` | Igual con factor 1.25 (C.21.4.4 → C.21.9.2.4c; `wall_dmo_ld_factor`) | 1.3·ld en toda la altura (C.14.3, C.12.15.1) |
| Traslapo del horizontal | 1.3·ld con ψt = 1.3 (barra superior), sin factor 1.25 (C.12.15.1, C.12.2.4) — `W-SPL-H` | Igual | Igual |
| Empalmes mecánicos / soldados del vertical | Tipo 1 y soldados prohibidos en la zona de fluencia (C.21.9.2.4d → C.21.1.6.2, C.21.1.7.1); tipo 2 en cualquier sitio — `W-SPL-MECH` | Igual (C.21.4.4 → C.21.9.2.4d; `wall_dmo_mech_t1_in_yield_zone`) | Sin restricción de ubicación; desarrollar 1.25fy (C.12.14.3) |
| ALR | ≤ 0.35 [EMPRESA] (`wall_alr_limit`), ratio | Igual | Igual |
| Vigas de acople | C.21.9.7 — fuera de alcance v0.1 | C.21.9.7 (C.21.4.4 incluye las vigas de acople de muros DMO) — fuera de alcance | No aplica (vigas C.10/C.11) |

**Diferencias de un mismo muro entre niveles** (test de punta a punta; tw 250, lw 4000, hw 30 m,
P 2000, Vu 1000, M ±3000 kN·m, σ = 6.5 MPa): DES requiere EB especial (6.5 > 5.6 MPa) y usa 2
cortinas #3@225 con φVn/Vu = 1.470; DMO usa la misma malla pero no requiere EB (6.5 < 8.4 MPa); DMI usa C.11.9 (Vc = 719.6 kN con d = 0.8lw), 1 cortina #4@200, sin
chequeos de EB ni de gancho.

C.21.9.2.2 (resuelto 2026-12-14 con A.2.5.1): `BuildingUse(use_group, stories, housing_only)`; el
Grupo de Uso lo clasifica el ingeniero según A.2.5.1 (I = ocupación normal, lo no incluido en II, III ni
IV). La excepción solo cambia ρl,min y ρt,min; siguen rigiendo la separación ≤ 450 mm, las dos cortinas
de C.21.9.2.3 y ρl ≥ ρt de C.21.9.4.3. Test: `test_rho_min_c21922_by_level`. Fuera de alcance:
C.21.4.1-3 (muros DMO prefabricados).

Empalmes (`wall/splices.py`): `SpliceDetail` por piso (tipo de empalme del vertical, traslapos colocados, fracción empalmada); `design()` propone traslapos clase B redondeados a 50 mm según la zona; `check()` sin `SpliceDetail` emite aviso con las longitudes requeridas. Tests: `tests/design/wall/test_wall_splices.py`.
