# 07 — Muros no estructurales (NSR-10 A.9) y muro cortina (pantalla)

> Fuente: ARCO (VB.NET), módulos 05 (`MurosNoEstructurales`) y 13 (`MuroCortina`).
> Estado: extracción de metodología, 2026-12-14. Implementado en `engine.design.nonstructural_wall` y `engine.design.basement_wall` — ver §12 (matriz por nivel, decisiones y preguntas abiertas).
> Convenciones comunes (barras, φ, C/D, umbral) en [`00_bases_comunes.md`](./00_bases_comunes.md).
> Las rutas `file:line` son relativas a `ARCO_Programa/DiagramaInteracción/` salvo que se indique otra cosa.

---

## 1. Alcance

Este documento cubre **dos módulos independientes de ETABS** (el usuario escribe todo; no hay importación):

| Módulo ARCO | Qué es realmente | Norma |
|---|---|---|
| **05 — Muros No Estructurales (MNE)** | Muros divisorios de mampostería apoyados arriba y abajo en cada piso y antepechos en voladizo, solicitados **fuera del plano** por la fuerza sísmica de componente `Fp`. Verifica flexión (acero vertical por metro) y cortante de la mampostería. | NSR-10 **A.9.4** (fuerzas sísmicas en elementos no estructurales), Tabla **A.9.5-1** (ap, Rp). |
| **13 — Muro Cortina** | **No es una fachada de vidrio.** Es una **pantalla de contención en concreto reforzado** (muro de sótano) apoyada lateralmente por losas: viga Euler-Bernoulli continua de N tramos, empuje de tierras + agua + sobrecarga, diseño por tramo y por cara. Comparte helpers con el módulo 12 (muro de contención en voladizo). | NSR-10 Título C (flexión C.10, cortante C.11, muros C.14), factores de carga propios (residencial NSR-10 / vial CCP-14). |

Lo que **no** está en ARCO y quedaría fuera del primer port:

- Anclajes/conectores de muro a estructura (A.9.6 / A.9.4.8): ARCO no diseña el anclaje, solo el paño.
- Verificación de derivas admisibles para no estructurales (A.6.4 / A.9.4.?): no se revisa.
- Fachadas de vidrio/aluminio (lo que en otros contextos se llama "muro cortina"): no existe.
- Muros en el plano (cortante en el plano por deriva): no existe.
- Pantalla: no hay resortes de suelo (Winkler), empuje pasivo, empotramiento bajo excavación, ni estabilidad global.

---

## 2. Entradas (contrato)

### 2.1 MNE (`Proyecto_MNE`, `Clases/MurosNoEstructurales/Proyecto_MNE.vb:1-84`)

| Campo ARCO | Símbolo | Unidad | Default Designer | Notas |
|---|---|---|---|---|
| `Aa` | Aa | – | 0.15 (`Form_05…Designer.vb:428`) | Solo entra en el mínimo `Aa·I·Wm/2`. |
| `Av`, `Fv` | Av, Fv | – | 0.20 / 1.60 | **Se leen y guardan pero no se usan** en el cálculo. |
| `Fa` | Fa | – | 1.20 | Solo para `As = Aa·Fa` (`Form_05_MurosNoEstructurales.vb:130`). |
| `Imp` | I | – | 1.00 | Coeficiente de importancia. |
| `Sa` | Sa | g | **0.12** (`Designer.vb:318`) | Lo escribe el usuario (grupo "Análisis Dinámico"); no se calcula. Ver dudas. |
| `As_` | As | g | = Aa·Fa | Derivado. |
| `N_Pisos`, `Hx` | – | m | 25 / 2.95 | Hx = altura típica; alturas por piso editables (`Form_AlturasPisos`). |
| `Hn` | hn | m | 80.25 | Solo lectura en UI = Σ alturas (`Form_05…vb:19-21, 76`). |
| `Heq` | heq | m | 28 | Se autocompleta `0.75·Hn` al cambiar Hn (`Form_05…vb:109-113`), pero es editable. |
| `B` | t | m | 0.12 | Espesor nominal del bloque. |
| `B_Efect` | t_ef | m | f(B, inyección) | Ver §3.1. |
| `Peso_Especifico` | γm | kN/m³ | 15 | |
| `fm` | f'm | MPa | 3 | Resistencia de la mampostería. |
| `ap`, `Rp` | ap, Rp | – | 1.0 / 1.5 | Los cambia el radio de inyección (§3.2). |
| `Opcion_Barra_Flexion` | – | – | índice en `{#2…#10}` | La barra solo cambia la separación. |

Contrato propuesto (`engine.design.nonstructural_wall.inputs`):

```python
@dataclass(frozen=True)
class NSWallSite:            # debería venir del proyecto (cParametrosSismicos), no re-digitarse
    Aa: float; Fa: float; I: float
    Sa_g: float              # Sa(T) del edificio en g; ver duda D-1
    hn_m: float
    heq_m: float | None = None   # None => 0.75·hn

@dataclass(frozen=True)
class NSWallGeometry:
    storey_heights_m: list[float]      # de abajo hacia arriba
    t_m: float                          # espesor nominal
    grouted: bool                       # celdas inyectadas
    gamma_kN_m3: float
    fm_MPa: float

@dataclass(frozen=True)
class NSWallComponent:
    ap: float = 1.0
    Rp: float = 1.5
    parapet_line_load_kN_m: float = 1.0   # criterio de empresa, §6
    parapet_load_factor: float = 1.6
```

### 2.2 Muro cortina (`MuroCortina`, `Clases/MurosContencion/MuroCortina.vb:42-225`)

| Bloque | Campos | Unidades / defaults |
|---|---|---|
| `Tramos` (base → corona) | `Altura`, `Espesor`, `Nombre` | m; default 2.5 × 0.25 (`:121-123`), UI crea 2.5 × 0.20 (`Form_13_MuroCortina.vb:116`) |
| `Apoyos` (= Tramos+1) | `Tipo ∈ {Empotrado, SimplementeApoyado, Libre}`, `Nivel`, `Etiqueta` | Apoyos(0) = base |
| `Suelo` | `Phi`=30°, `Delta`=0°, `Gamma`=18, `GammaSat`=20 kN/m³, `Cohesion`=0 (**no se usa**), `CalcularKaAutomatico`, `KaManual`=0.333, `Teoria ∈ {Rankine, Coulomb}` | `:155-170` |
| `Sobrecarga` | `IncluirSobrecarga`=False, `SobrecargaKPa`=10 | `:176-180` |
| `Materiales` | `Fc`=21 MPa, `Fy`=420 MPa, `PesoConcreto`=24 (no se usa), `RecubrimientoExterior`=0.05 m, `RecubrimientoInterior`=0.075 m | `:187-202` |
| `Opciones` | `IncluirHidrostatica`, `NivelAguaFreatica` (m **medidos desde la base**), `IncluirSismo`, `FactorSismico`=1.3, `GammaAgua`=9.81 | `:208-225` |
| `Normativa` | `Residencial` (NSR-10) / `Vial` (CCP-14) | `:51` |

Unidades: m, kN, kPa, MPa; resultados por metro de muro (b = 1 m). Momentos kN·m/m, cortantes kN/m, áreas mm²/m.

---

## 3. Metodología paso a paso

### 3.A MNE — muros divisorios (fuera del plano)

Toda la lógica vive en `MNEService.Calcular` (`Formularios/05_MurosNoEstructurales/MNEService.vb:43-124`). Desde 2026-11-28 hay **un solo cálculo** (antes el cambio de barra recalculaba con otras fórmulas; ver cabecera `MNEService.vb:3-16` y ARCO `CLAUDE.md` "Módulos menores").

**3.1 Espesor efectivo** (`MNEService.vb:23-35`) — *criterio de empresa*:

| t nominal | sin inyectar | inyectado |
|---|---|---|
| 0.10 m | 0.066 m | 0.10 |
| 0.12 m | 0.071 m | 0.12 |
| 0.15 m | 0.090 m | 0.15 |
| otro | = t (sin reducción) | = t |

La comparación se hace contra `Format(B,"##,##0.00")` (cadena), frágil a la cultura (coma decimal). `t_ef` **solo** se usa en el cortante (§3.6) y en `Am` del antepecho (informativo).

**3.2 Parámetros del componente** (`Form_05_MurosNoEstructurales.vb:201-210`):

- Radio "Celdas inyectadas" → `ap = 1.0`, `Rp = 1.5`.
- Radio "Celdas sin inyectar" → `ap = 2.5`, `Rp = 1.5`.

⚠ Los handlers se llaman `Op_Divisiorio_CheckedChanged` / `Op_Antepecho_CheckedChanged` pero están enganchados a los radios de **inyección**: el `ap = 2.5` (valor típico de parapetos/antepechos en Tabla A.9.5-1) termina aplicándose a los **divisorios sin inyectar**, mientras los antepechos no usan `ap` en absoluto (§3.5). Ver D-3.

**3.3 Alturas y aceleración de piso** (NSR-10 A.9.4.2.1; `MNEService.vb:53-74`):

```
hx_i   = Σ_{k≤i} h_k                    (cota del piso i sobre la base)
As     = Aa·Fa                           (Form_05…vb:130)
heq    = 0.75·hn                         (Form_05…vb:113, editable)
ax(hx) = As + (Sa − As)·hx/heq           si hx ≤ heq
ax(hx) = Sa·hx/heq                       si hx > heq
```

El cálculo recorre los pisos de arriba hacia abajo (`For i = N_Pisos To 1 Step -1`, `:65`). Se usa `hx_i` = cota **del entrepiso superior del muro** (la losa que lo arriostra arriba), no la media altura — conservador.

**3.4 Fuerza, momento y cortante por piso** (NSR-10 A.9.4.2, ec. de Fp y su mínimo):

```
Wm = t · γm · hw                          [kN/m]   (peso por metro de muro; usa t NOMINAL)
Fp = max( ax·ap·Wm / Rp ,  Aa·I·Wm / 2 )  [kN/m]   (MNEService.vb:75)
Mu = Fp·hw / 8                            [kN·m/m] (biapoyado, carga uniforme Fp/hw)
Vu = Fp / 2                               [kN/m]
Presión = Fp / hw                         [kN/m²]  (informativa)
```

Notas: (a) `I` solo aparece en el mínimo; la rama principal no multiplica por I (ver D-2). (b) No hay factor de carga adicional: Fp ya es nivel de resistencia (E con coeficiente 1.0). (c) `Mu = Fp·hw/8` y `Vu = Fp/2` se aplican **siempre**, inyectado o no (decisión confirmada por el ingeniero, ARCO `CLAUDE.md:730-735`).

**3.5 Antepechos** (`MNEService.vb:105-120`) — *criterio de empresa*, no deriva de Fp:

```
para h = 0.60, 0.70, …, 2.00 m:
    Mu = 1.6 · h          [kN·m/m]   (= 1.6 × 1.0 kN/m aplicado en la corona, voladizo)
    Vu = 1.6              [kN/m]
    Am = 1 · t_ef         [m²/m]     (informativo)
```

Es decir, una carga lineal horizontal de **1.0 kN/m en el borde superior, mayorada por 1.6**, sin relación con ax, Wm ni Rp. El bucle `For i = 0.6 To 2.0 Step 0.1` acumula en coma flotante (la prueba `ServiciosModulosMenoresTests.vb:107` solo exige que la última altura sea > 1.85).

**3.6 Flexión — acero vertical requerido** (`MNEService.vb:79, 107` → `Funciones_00_Varias.DiseñoFlexion`, `Funciones/Funciones_00_Varias.vb:68-109`):

```
DiseñoFlexion(fy=420, fc=f'm, b=1000 mm, H=t·1000, r=0.5·t·1000, Mu, ρmin1=1.4/420, ρmin2=0.25·√f'm/420)

d   = H − r = t/2                     (barra centrada; usa t NOMINAL, no t_ef)
m   = fy / (0.85·f'm)
ρ   = [1 − √(1 − 2·m·Mu·10⁶ / (0.9·b·d²·fy))] / m      (φ = 0.9 interno)
ρmin = max(1.4/fy, 0.25·√f'm/fy)
si ρ ≤ ρmin:  ρ = min(1.33·ρ, ρmin)                     (regla C.10.5.3)
As  = ρ·b·d                           [mm²/m]
s   = A_barra / As                    [m]              (MNEService.vb:98, 117)
```

Observaciones (todas a revisar, no corregidas en ARCO):

- Bloque de Whitney con **0.85·f'm**; NSR-10 D.5.2 usa **0.80·f'm** para mampostería (ver D-4).
- **fy = 420 fijo**, no configurable.
- `ρmin` es la de **vigas de concreto** (C.10.5.1) aplicada a mampostería; NSR-10 D.4.3/D.4.5 da cuantías mínimas propias de mampostería reforzada.
- `ρmax` se calcula dentro de `DiseñoFlexion` (`:89`) pero **nunca se aplica**. Si el radicando es negativo, devuelve NaN sin aviso.
- **No hay separación máxima**: con Mu pequeño s sale > 1 m (ver §7). El criterio HTML dice `s_max = min(1200 mm, 3·B)` (D.4.3) pero el código no lo aplica.
- No se aplica `UMBRAL_CD`: la UI solo muestra As y s; no hay C/D de flexión.

**3.7 Cortante de la mampostería** (`MNEService.vb:122`, `Form_05…vb:363-374`):

```
φVn = 0.6 · t_ef · √f'm · 1000 / 6     [kN/m]   (φ = 0.6; Vn = (1/6)·√f'm·b·t_ef, b = 1000 mm)
Vu,máx = max( max_pisos Vu_divisorio , 1.6 )      (Form_05…vb:363)
Cumple  ⇔  Vu,máx < φVn                           (comparación estricta, sin UMBRAL_CD)
```

Un único veredicto para todo el edificio (no por piso). La etiqueta de UI es "ΦVn" (`Designer.vb:1233`) — el valor ya incluye φ = 0.6.

**3.8 Reporte PDF** (`Form_05…vb:475-697`): cita `ap = 1,0 (A.9.4.2.2, Tabla A.9.5-1)` y `Rp = 1,5 (A.9.4.9, Tabla A.9.5-1)` aunque el usuario haya puesto otros valores, y **la conclusión es fija**: "se concluye que para los dos tipos de muros se tiene un diseño adecuado" (`:685-686`), sin leer el veredicto. Bug de reporte (D-6).

### 3.B Muro cortina (pantalla de sótano)

Lógica en `Formularios/13_MuroCortina/MuroCortinaService.vb` (662 líneas, sin UI).

**3.9 Coeficiente de empuje** (`MuroCortinaService.vb:112-127`):

```
Rankine:  Ka = tan²(45° − φ/2)
Coulomb (muro vertical, relleno horizontal):
          Ka = cos²φ / { cos δ · [1 + √( sin(φ+δ)·sin φ / cos δ )]² }
Manual:   Ka = KaManual
Sísmico:  Ka,s = Ka · FactorSismico   (default 1.3; UI "típico 1.2–1.5")   (:47)
```

El factor sísmico es una **simplificación de Mononobe-Okabe** declarada (`MuroCortina.vb:219`) — *criterio de empresa*, sin kh/kv ni Aa. El módulo 12 sí usa Mononobe-Okabe (`Clases/MurosContencion/MuroContencion.vb:231-355`).

**3.10 Presión horizontal w(y)** por metro de muro (`MuroCortinaService.vb:132-170`), y = 0 en la base, H = Σ alturas, z = H − y:

```
suelo:      sin NF o y ≥ y_NF :  Ka·γ·z
            y < y_NF          :  Ka·[γ·(H − y_NF) + (γsat − γw)·(y_NF − y)]
sobrecarga: Ka·q                         (uniforme en toda la altura)
agua:       γw·(y_NF − y)  si y < y_NF
w(y) = γ_EH·(suelo + agua) + γ_LS·sobrecarga
```

`y_NF = NivelAguaFreatica` es la **altura del nivel freático medida desde la base** (`MuroCortina.vb:213-215`); 0 = sin agua.

**3.11 Factores de carga** (`MuroCortinaService.vb:482-492`) — *criterio de empresa* (misma tabla que el módulo 12):

| Caso | EH | LS | DC | EV | EQ |
|---|---|---|---|---|---|
| Estático, Residencial (NSR-10) | 1.60 | 1.60 | 1.20 | 1.20 | 0 |
| Estático, Vial (CCP-14/AASHTO) | 1.50 | 1.75 | 1.25 | 1.35 | 0 |
| Sísmico (ambas) | 1.00 | 0.50 | 1.00 | 1.00 | 1.0 |

Solo EH y LS entran a w(y); DC, EV y EQ no se usan (no hay peso propio ni EQ explícito: el sismo está en Ka,s). El agua se mayora con **EH** (no con un factor de fluido F).

**3.12 Análisis por rigidez** (`MuroCortinaService.vb:177-423`):

- Elementos viga Euler-Bernoulli (1 por tramo), 2 GDL por nodo (v, θ). `EI = Ec·t³/12` (b = 1 m), `Ec = 4700·√f'c` MPa (C.8.5.1) → ×1000 kPa (`:198-199`). Sección **bruta**, sin agrietamiento.
- Carga trapezoidal equivalente por tramo con w evaluada solo en los nodos extremos (`:215-216`): la distribución dentro del tramo es lineal; con nivel freático dentro de un tramo, el quiebre de w se pierde (aproximación).
- Condiciones de borde: Empotrado → v, θ restringidos; Simple → v; Libre → nada. Estabilidad mínima: ≥ 1 empotrado o ≥ 2 simples (`:100-106`).
- Solución: Gauss con pivoteo parcial (`:428-477`). Diagramas M, V muestreados con 21 puntos por tramo (`NMUESTRAS = 20`, `:294`). Reacciones = K·u − F_eq (`:357-381`).
- Si `IncluirSismo`, se corre una segunda vez con Ka,s y factores sísmicos; el diseño toma la **envolvente** (§3.13). ⚠ `MomentoMaximo`, `CortanteMaximo` y `YMomentoMax` del resumen salen **solo del caso estático** (`:75-77`) aunque el sísmico gobierne.

Convención de signos (validada en comentarios `:413-416` y `MuroCortinaTests.vb`): simplemente apoyado → M(L/2) = −wL²/8; voladizo → M(base) = +wL²/2.

**3.13 Diseño por tramo** (`MuroCortinaService.vb:514-599`):

```
M+  = max(M>0 en el tramo) sobre {estático, sísmico}     → CaraPositiva, d+ = t − rec_ext
M−  = max(−M>0 en el tramo) sobre {estático, sísmico}    → CaraNegativa, d− = t − rec_int
Vu  = max|V| en el tramo sobre {estático, sísmico}
d_v = min(d+, d−)
φVc = 0.75 · 0.17 · √f'c · 1.0 · d_v · 1000   [kN/m]    (C.11.2.1.1, λ = 1, sin Vs)
As_req(cara) = AreaAceroFlexion(b=1, d_cara, M_cara, f'c, fy)   (MuroContencionService.vb:690-712)
As_temp = 0.0018·b·t   (fy ≥ 420)  |  0.0020·b·t  (fy < 420)      (MuroContencionService.vb:718-724)
```

`AreaAceroFlexion`: `Mn = Mu/0.90`, `ρ = [1 − √(1 − 2·m·Rn/fy)]/m`, `m = fy/(0.85·f'c)`, `Rn = Mn/(b·d²)`; si radicando < 0 → `+∞` (sección insuficiente); mínimo `max(1.4/fy, 0.25·√f'c/fy)` con la regla `min(ρmin, 1.33·ρ)` (C.10.5.3). Para muros/placas la norma pide como mínimo la cuantía de **temperatura (C.7.12 / C.14.3)**, no la de vigas (D-9).

**Doble capa** (`:560-585`): `PorAnálisis` si hay M+ y M− en el tramo; `PorNorma` si `t ≥ 0.25 m` (NSR-10 C.14.3.4); `Forzada` por el usuario. Si se exige doble capa y solo una cara tiene momento, la cara vacía lleva `As_temp/2`.

**Propuesta de barra por cara** (`:630-651`): recorre `#4, #5, #6`; `s = floor(A_b·100/As_req / 2.5)·2.5` cm; descarta s < 7.5 cm; tope s ≤ 20 cm; toma la **primera** barra que sirve. Si ninguna sirve (As_req > 3 791 mm²/m o ∞), queda el default **#5 @ 20** y el C/D sale bajo (no es silencioso, pero la propuesta es engañosa).

**Temperatura** (`:591-593`): **siempre #4 @ 20 cm** (645 mm²/m) aunque `AsReqTemperatura` sea mayor (t > 0.358 m con fy = 420). No hay C/D de temperatura (D-10).

**Verificaciones** (`MuroCortina.vb:302-393`):

```
C/D_flex(cara) = As_prov / As_req        (0 si sin cálculo)
C/D_cort       = φVc / Vu
CumpleTodo     = (As_req ≤ 0 ∨ C/D_flex+ ≥ UMBRAL_CD) ∧ (… cara −) ∧ C/D_cort ≥ UMBRAL_CD
```

Este módulo **sí** usa `Funciones_00_Varias.UMBRAL_CD` (= 0.895).

---

## 4. Tabla de verificaciones

| id | Elemento | Verificación | Demanda | Capacidad | Métrica | Límite | Artículo | ARCO |
|---|---|---|---|---|---|---|---|---|
| `mne.fp` | divisorio | Fuerza de componente | — | — | Fp | ≥ Aa·I·Wm/2 | A.9.4.2 | `MNEService.vb:75` |
| `mne.flex.as` | divisorio/antepecho | As requerido | Mu | — | As [mm²/m], s [m] | (sin C/D) | A.9 + C.10 (ver D-4) | `MNEService.vb:79,107` |
| `mne.shear` | edificio | Cortante mampostería | max(Vu_div, 1.6) | 0.6·t_ef·√f'm/6 | binario | Vu < φVn | D.5.4 (ver D-5) | `MNEService.vb:122`, `Form_05…vb:368` |
| `cort.flex.pos` | tramo | Flexión cara exterior | M+ | As_prov | C/D | ≥ UMBRAL_CD | C.10.2–C.10.5 | `MuroCortina.vb:302-314` |
| `cort.flex.neg` | tramo | Flexión cara interior | M− | As_prov | C/D | ≥ UMBRAL_CD | C.10.2–C.10.5 | idem |
| `cort.shear` | tramo | Cortante sin estribos | Vu | φVc | C/D | ≥ UMBRAL_CD | C.11.2.1.1, φ C.9.3.2.3 | `MuroCortina.vb:372-384` |
| `cort.two_layers` | tramo | Doble capa | — | — | flag | t ≥ 0.25 m | C.14.3.4 | `MuroCortinaService.vb:562` |
| `cort.temp` | tramo | Temperatura | As_temp | #4@20 fijo | (no se verifica) | — | C.7.12 | `MuroCortinaService.vb:558,591-593` |

En CivilCode, `mne.flex.as` debe convertirse en un `Check` C/D (`As_prov/As_req`) y `mne.shear` en `C/D = φVn/Vu` evaluado **por piso**, ambos contra `umbral_cd`.

---

## 5. Detallado

**MNE**
- Una sola cortina de barras verticales en el centro del espesor (d = t/2), en celdas inyectadas.
- Separación s = A_b/As (m), redondeo y tope a cargo del ingeniero. Sin s_max en código.
- Sin ld, ganchos ni traslapos: no se calcula el anclaje de la barra a la losa (dovelas). Hay que añadirlo en CivilCode (ld de mampostería D.4.?/C.12 — D-7).
- Refuerzo horizontal / grafil: no se trata.

**Muro cortina**
- Barra principal por cara: `#4/#5/#6`, s ∈ [7.5, 20] cm en pasos de 2.5 cm.
- d = t − recubrimiento (el "recubrimiento" se interpreta como distancia al **centroide** de la barra; no se resta db/2 ni el refuerzo transversal).
- Recubrimientos por defecto 0.05 m (cara libre) y 0.075 m (contra el suelo, C.7.7.1).
- Temperatura #4 @ 20 en ambas caras (fijo).
- Sin longitudes de desarrollo/traslapo en apoyos ni en cambios de espesor.

---

## 6. Criterios de empresa (marcar como `company_criteria` en `DesignOptions`)

| # | Criterio | Valor | Dónde |
|---|---|---|---|
| CE-1 | Espesor efectivo bloque sin inyectar | 0.10→0.066; 0.12→0.071; 0.15→0.090 m | `MNEService.vb:23-35` |
| CE-2 | Antepecho: carga lineal en corona × factor | 1.0 kN/m × 1.6 → Mu = 1.6·h, Vu = 1.6 | `MNEService.vb:105-120` |
| CE-3 | Rango tabla antepechos | 0.60–2.00 m, paso 0.10 (antes 0.6–1.7) | `MNEService.vb:105` |
| CE-4 | Divisorio siempre biapoyado: Mu = Fp·hw/8, Vu = Fp/2, también sin inyectar | confirmado 2026-11-28 | ARCO `CLAUDE.md:730-735` |
| CE-5 | d = t/2 con t nominal | — | `MNEService.vb:79` |
| CE-6 | ap/Rp por inyección: 1.0/1.5 inyectado, 2.5/1.5 sin inyectar | ver D-3 | `Form_05…vb:201-210` |
| CE-7 | Cortante: un solo chequeo global contra max(Vu_div, 1.6) | — | `Form_05…vb:363-374` |
| CE-8 | Pantalla: Ka sísmico = Ka·1.3 (simplificación M-O) | FactorSismico 1.2–1.5 | `MuroCortinaService.vb:47` |
| CE-9 | Pantalla: factores de carga residencial/vial y sísmico (EH 1.0, LS 0.5) | tabla §3.11 | `MuroCortinaService.vb:482-492` |
| CE-10 | Pantalla: propuesta de barras #4–#6, s 7.5–20 cm; temperatura #4@20 | — | `MuroCortinaService.vb:591-593, 630-651` |
| CE-11 | Pantalla: recubrimientos 5 cm / 7.5 cm | — | `MuroCortina.vb:192-195` |
| CE-12 | Pantalla: γw = 9.81 kN/m³ | — | `MuroCortina.vb:224` |

---

## 7. Casos de referencia (calculados con las fórmulas de ARCO)

Valores reproducidos con un script independiente que replica `MNEService.Calcular` y `DiseñoFlexion` en doble precisión (ARCO usa `Single`: esperar diferencias < 0.1 %). Tolerancia sugerida para fixtures: 1 %.

### 7.1 MNE — entrada de `ServiciosModulosMenoresTests.vb:70-75`

Aa = 0.20, I = 1.0, Sa = 0.60, As = 0.25, ap = 1.0, Rp = 1.5, f'm = 10 MPa, γ = 20 kN/m³, t = 0.12 m inyectado (t_ef = 0.12), 4 pisos × 2.5 m, heq = 7.5 m, barra #3 (A = 71 mm²).

| Piso | hx (m) | Wm (kN/m) | ax | Fp (kN/m) | Mu (kN·m/m) | Vu (kN/m) | As (mm²/m) | s #3 (m) |
|---|---|---|---|---|---|---|---|---|
| 4 | 10.0 | 6.000 | 0.8000 | 3.200 | 1.000 | 1.600 | 59.75 | 1.188 |
| 3 | 7.5 | 6.000 | 0.6000 | 2.400 | 0.750 | 1.200 | 44.60 | 1.592 |
| 2 | 5.0 | 6.000 | 0.4833 | 1.933 | 0.604 | 0.967 | 35.83 | 1.982 |
| 1 | 2.5 | 6.000 | 0.3667 | 1.467 | 0.458 | 0.733 | 27.11 | 2.619 |

En todos los pisos gobierna `ax·ap·Wm/Rp` sobre el mínimo `Aa·I·Wm/2 = 0.60 kN/m`. As = 1.33·ρ·b·d porque 1.33·ρ < ρmin = 1.4/420 = 0.00333.

φVn = 0.6·0.12·√10·1000/6 = **37.95 kN/m**; Vu,máx = max(1.60, 1.60) = 1.60 → cumple.

Antepechos (mismos datos): h = 0.60 → Mu 0.96, As 57.31 mm²/m, s#3 1.239 m · h = 1.00 → Mu 1.60, As 96.72, s 0.734 · h = 1.50 → Mu 2.40, As 147.47, s 0.481 · h = 2.00 → Mu 3.20, As **200.00** (= ρmin·b·d = 0.00333·1000·60), s 0.355 m.

Invariantes que ya prueba ARCO (`ServiciosModulosMenoresTests.vb:85-120`): `Mu = Fp·hw/8`; `Hn = Σ alturas`; la barra no cambia Mu ni As; primera altura de antepecho 0.6, `Vu_Antepecho = 1.6`; `EspesorEfectivo(0.12, sinInyectar) = 0.071`.

### 7.2 Muro cortina — voladizo con empuje triangular

H = 3.0 m (1 tramo, t = 0.30 m), base empotrada + corona libre, Rankine φ = 30° → Ka = 1/3, γ = 18 kN/m³, sin agua ni sobrecarga, Residencial (EH = 1.6), f'c = 21, fy = 420, rec_ext 0.05, rec_int 0.075.

- w(base) = 1.6·(1/3)·18·3 = 28.8 kN/m²
- Mu,base = w·H²/6 = **43.2 kN·m/m** (positivo en la convención ARCO → CaraPositiva); Vu,base = w·H/2 = **43.2 kN/m**
- As_req (d = 0.25) = **621.7 mm²/m** (ρ = 0.00249 → 1.33ρ > ρmin? no: ρ < ρmin = 0.00333 y 1.33ρ = 0.00331 < ρmin → As = 1.33·ρ·b·d)
- φVc (d_v = min(0.25, 0.225) = 0.225) = 0.75·0.17·√21·225 = **131.5 kN/m** → C/D = 3.04
- As_temp = 0.0018·1000·300 = 540 mm²/m; provisto #4@20 = 645 mm²/m
- `DobleCapaPorNorma` = True (t ≥ 0.25).

El test de ARCO `Cantilever_EmpujeTierraTriangular_MomentoEmpotramiento` (`ARCO.Tests/MuroCortinaTests.vb:186-210`) valida el momento con tolerancia 3 %. Otros casos analíticos ya cubiertos ahí y reutilizables como fixtures: simple-simple uniforme (wL²/8, reacciones wL/2), empotrado-apoyado (wL²/8 en el empotramiento), voladizo uniforme (wL²/2, wL), dos tramos continuos (wL²/8 en el apoyo central), Ka Rankine φ=30 = 1/3.

⚠ Ver D-8: en el voladizo, la tracción física está en la **cara del relleno**, pero ARCO asigna M+ a la **cara exterior** (rec 0.05) — el valor de As cambia (d = 0.25 vs 0.225 → 621.7 vs 694.5 mm²/m).

---

## 8. Comparación con CivilCode

**Nada existe aún.** No hay en `packages/engine` ni en `apps/worker` ningún módulo de elementos no estructurales, mampostería, empuje de tierras o pantallas. Piezas reutilizables:

| Necesidad | En CivilCode | Estado |
|---|---|---|
| Aa, Fa, Fv por municipio | `packages/engine/src/engine/seismic/nsr10_data.py` (`FA_TABLE`, `MUNICIPIOS`, `MICROZONIFICACION`) | Sirve para `As = Aa·Fa`; ARCO MNE las pide a mano. |
| Sa(T) del edificio | `packages/engine/src/engine/seismic/spectrum.py` | Permitiría calcular Sa en vez de digitarlo (D-1). |
| Flexión rectangular por metro | `apps/worker/.../_rc_helpers.py:67-85` (`as_req_flex_cm2`, unidades cm) | Usable para la pantalla tras migrarlo a `engine.design.common` en mm. No sirve para mampostería (0.85·f'c). |
| φVc | `_rc_helpers.vc_kN` (cita mal C.22.5.5) | Ver `00_bases_comunes.md` §9. |
| Solver de vigas | — | No hay; el port puede ser numpy directo (matriz densa ≤ 2(N+1) GDL). |

---

## 9. Propuesta de módulos

### 9.1 `engine.design.nonstructural_wall`

```
engine/design/nonstructural_wall/
  __init__.py          # registra DesignModule(element_type="nonstructural_wall")
  inputs.py            # NSWallSite, NSWallGeometry, NSWallComponent, NSWallReinforcement(bar, s_m)
  seismic_force.py     # ax(hx), Fp(...) con mínimo A.9.4.2  -> Check "A.9.4.2"
  masonry.py           # t_ef (CE-1), flexión mampostería, cortante φVn  (parámetros 0.80/0.85 f'm, φv seleccionables)
  parapet.py           # tabla de antepechos (CE-2/CE-3) y, opcional, antepecho por Fp con ap=2.5 (A.9.5-1)
  designer.py          # design(): por piso -> (As_req, s), check(): C/D flex y cortante por piso
```

- `design()` devuelve una `Reinforcement` por piso (barra, s) y `checks` por piso: `A.9.4.2` (Fp con su mínimo, informativo), flexión C/D, cortante C/D (`φVn/Vu`). Veredicto por piso, no global.
- `DesignOptions.company_criteria` lleva CE-1…CE-7 con sus valores ARCO por defecto y un flag `arco_compat=True` para reproducir bit a bit (0.85·f'm, ρmin de vigas, sin s_max, cortante global). Con `arco_compat=False` se aplicarían los criterios normativos a confirmar (D-4, D-5).
- Sísmica tomada del proyecto (`Aa`, `Fa`, `I`, `hn`, `Sa(T)`), no redigitada.

### 9.2 `engine.design.curtain_wall` (pantalla de contención)

Sugerencia de nombre más preciso: `engine.design.basement_wall` con alias `curtain_wall`, para no confundir con fachadas.

```
engine/design/curtain_wall/
  inputs.py            # Spans, Supports, Soil(phi, delta, gamma, gamma_sat, Ka_manual, theory), Surcharge, Water, Seismic(factor)
  earth_pressure.py    # Ka Rankine/Coulomb, w(y)
  load_factors.py      # tablas Residencial/Vial/Sísmico (CE-9)
  beam_fem.py          # EB 2 GDL/nodo, carga trapezoidal, numpy.linalg.solve, muestreo M/V
  designer.py          # envolvente est∪sís por tramo y cara, flexión, cortante, doble capa, temperatura
```

- Reutiliza `engine.design.common.flexure.as_req_rect` y `engine.design.common.shear.phi_vc` (ver `00_bases_comunes.md`).
- Corregir/decidir antes de portar: D-8 (cara de tracción), D-10 (temperatura fija), resumen solo estático. Mantener un modo `arco_compat` para los fixtures.
- Checks: `C.10` flexión por cara, `C.11.2.1.1` cortante, `C.14.3.4` doble capa, `C.7.12`/`C.14.3` cuantía mínima horizontal/vertical.

---

## 10. Dudas para el ingeniero

- **D-1 · Sa.** ARCO pide Sa a mano (default 0.12). En A.9.4.2.1 Sa es la aceleración espectral del edificio para su periodo T. ¿Se toma de `cParametrosSismicos`/espectro (T de diseño) o sigue manual? El criterio HTML dice `Sa = Av·Fv`, que no coincide con el código ni con la norma.
- **D-2 · I en Fp.** El código usa `I` solo en el mínimo `Aa·I·Wm/2`. Confirmar contra el texto vigente de A.9.4.2 si la rama principal también debe llevar I (o si el coeficiente de importancia del componente es otro).
- **D-3 · ap/Rp.** El radio de inyección cambia ap (1.0 ↔ 2.5). ¿La intención era asociar ap = 2.5 a **antepechos** (Tabla A.9.5-1) y no a "sin inyectar"? Los antepechos hoy no usan ap/Rp. El manual dice Rp = 1.0 para antepechos (A.9.4.9.2) y el código no lo aplica.
- **D-4 · Flexión en mampostería.** ¿Mantener 0.85·f'm, fy = 420 y ρmin de vigas (1.4/fy) o pasar a Título D (0.80·f'm, cuantías mínimas D.4.3, s_max)?
- **D-5 · Cortante.** `φVn = 0.6·t_ef·√f'm/6`. ¿De qué artículo sale (D.5.4 / D.7)? El veredicto es global y con `<` estricto; ¿por piso con `UMBRAL_CD`?
- **D-6 · Reporte PDF.** La conclusión "diseño adecuado" es fija y los ap/Rp citados también (`Form_05…vb:590-591, 685-686`). En CivilCode se generaría desde los checks.
- **D-7 · Anclaje.** ¿Se debe incorporar el diseño del anclaje/dovelas a la losa y la longitud de desarrollo en mampostería (A.9.4.8, D.4)?
- **D-8 · Cara de tracción en la pantalla.** Con w empujando del relleno hacia el lado libre, el voladizo y los apoyos empotrados traccionan la **cara del relleno**, y los vanos simplemente apoyados la **cara libre**. ARCO asigna M+ (empotramientos/voladizo) a la cara **exterior** y M− (vanos) a la **interior**, y el test `SimpleApoyada_SoloMenos…` (`MuroCortinaTests.vb:251-260`) lo afirma así. Además el comentario de `MuroCortina.vb:268` dice "+y (lado del relleno)" mientras `MuroCortinaService.vb:11-12` define w positiva hacia el lado libre. Parece una inversión de etiquetas (afecta d por el recubrimiento distinto y el plano de despiece). Confirmar.
- **D-9 · Cuantía mínima de la pantalla.** Se usa ρmin de vigas (`max(1.4/fy, 0.25√f'c/fy)` con 1.33ρ). Para muros, ¿C.14.3 (0.0012/0.0020) / temperatura?
- **D-10 · Temperatura.** #4@20 fijo (645 mm²/m) aunque As_temp > 645 para t > 0.358 m. ¿Verificar y proponer?
- **D-11 · Sismo en pantalla.** ¿Seguir con Ka·factor o usar Mononobe-Okabe (como el módulo 12) con kh = Aa·Fa/2 u otro criterio? ¿LS = 0.5 en sísmico es correcto para residencial?
- **D-12 · Resumen.** `MomentoMaximo/CortanteMaximo` solo del caso estático. ¿Error o intencional?
- **D-13 · Defaults incoherentes MNE.** Hn = 80.25 con 25 × 2.95 = 73.75 y Heq = 28 ≠ 0.75·Hn. Irrelevante en cálculo (Hn se recalcula) pero heq queda en 28 si el usuario no toca Hn.

---

## 11. Referencias `file:line` (ARCO)

| Tema | Archivo:línea |
|---|---|
| Servicio único MNE | `Formularios/05_MurosNoEstructurales/MNEService.vb:17-126` |
| Espesor efectivo | `MNEService.vb:23-35` |
| ax, Fp, Mu, Vu divisorios | `MNEService.vb:65-100` |
| Antepechos | `MNEService.vb:102-120` |
| φVn mampostería | `MNEService.vb:122` |
| Lectura de entradas, As = Aa·Fa | `Form_05_MurosNoEstructurales.vb:121-172` |
| heq = 0.75·hn | `Form_05_MurosNoEstructurales.vb:109-117` |
| ap/Rp por radio de inyección | `Form_05_MurosNoEstructurales.vb:201-210` |
| Veredicto de cortante | `Form_05_MurosNoEstructurales.vb:363-374` |
| Reporte PDF (texto fijo) | `Form_05_MurosNoEstructurales.vb:583-591, 685-686` |
| Defaults de UI | `Form_05_MurosNoEstructurales.Designer.vb:318-758, 1107` |
| Modelo de datos MNE | `Clases/MurosNoEstructurales/Proyecto_MNE.vb:1-84` |
| `DiseñoFlexion` | `Funciones/Funciones_00_Varias.vb:68-109` |
| `Funciones_05_MurosNoEstructurales` (vacío) | `Funciones/Funciones_05_MurosNoEstructurales.vb:1-5` |
| Pruebas MNE | `ARCO.Tests/ServiciosModulosMenoresTests.vb:70-120` |
| Documentación (desactualizada respecto al código) | `Documentacion/criterios/08_muros_no_estructurales.html`, `Documentacion/manual/10_muros_no_estructurales.html` |
| Modelo pantalla | `Clases/MurosContencion/MuroCortina.vb:42-402` |
| Ka | `Formularios/13_MuroCortina/MuroCortinaService.vb:112-127` |
| w(y) | `MuroCortinaService.vb:132-170` |
| Rigidez, carga equivalente, Gauss | `MuroCortinaService.vb:177-477` |
| Factores de carga | `MuroCortinaService.vb:482-500` |
| Diseño por tramo / doble capa / temperatura | `MuroCortinaService.vb:514-599` |
| Propuesta de barras | `MuroCortinaService.vb:630-661` |
| Flexión y temperatura (módulo 12) | `Formularios/12_MurosContencion/MuroContencionService.vb:25-26, 690-724` |
| C/D y UMBRAL_CD en pantalla | `Clases/MurosContencion/MuroCortina.vb:302-393` |
| Defaults UI pantalla | `Formularios/13_MuroCortina/Form_13_MuroCortina.vb:113-121, 408-431` |
| Pruebas pantalla | `ARCO.Tests/MuroCortinaTests.vb:26-300` |

### Discrepancias documentación ↔ código (MNE)

El HTML de criterios (`08_muros_no_estructurales.html`) describe la versión **anterior** a 2026-11-28: `Sa = Av·Fv`; sin inyectar en voladizo (`Mu = Fp·hw²/2`); antepechos con Fp, Rp = 1.0 y alturas 0.6–1.7 m; s_max = min(1200 mm, 3B); criterio "As_prov ≥ 0.9·As_req". **Nada de eso está en el código actual.** El manual (`10_…html`) también lista ap = 1.0 / Rp = 1.5 para ambos casos y columnas de tabla (`As_req cm²/m`, `Cumple_F`) que no existen. Para el port, **manda el código** (verificado bit a bit contra `f21379d`, ARCO `CLAUDE.md:738`), con las dudas de §10.

---

## 12. Implementación CivilCode y matriz de requisitos por nivel (2026-12-14)

Módulos: `engine.design.nonstructural_wall` (MNE) y `engine.design.basement_wall` (muro de sótano;
el "muro cortina" de ARCO — **no** es una fachada). Textos verificados contra NSR-10 Títulos A, B, C
(Apéndice C-D), D y H. ARCO es solo referencia: donde difiere, manda la norma.

### 12.1 Muros no estructurales — dos ejes explícitos

**Eje 1 — grado de desempeño** (A.9.2; mínimo por grupo de uso, Tabla A.9.2-1: IV y III Superior,
II Bueno, I Bajo). Fuente: Tabla A.9.5-1 (`levels.py::_TABLE`).

| Requisito | Superior | Bueno | Bajo | Artículo |
|---|---|---|---|---|
| Grado ≥ mínimo del grupo de uso | check `ns.grade` | idem | idem | A.9.2.3 |
| ap | por elemento: 1.0 (divisorio total, fachada apoyada arriba y abajo, encierros), 2.5 (altura parcial, parapeto, fachada en voladizo) — igual en los tres grados | | | A.9.4.2.2, Tabla A.9.5-1 |
| Anclaje mínimo (⇒ Rp) | dúctil (6) en fachadas, encierros, corredores, parapetos; no dúctil (1.5) en divisorios | no dúctil (1.5) | no dúctil; húmedo (0.5) en divisorios y encierros | Tabla A.9.5-1, A.9.4.9 |
| Mampostería no reforzada en fachada | no permitida (`ns.*.permitted`) | no permitida | permitida con verificación de deriva (notas 1-2) | Tabla A.9.5-1 |
| Deriva | separado: holgura ≥ Δ; adosado: capacidad de deriva del muro ≥ deriva (dato obligatorio) | idem | idem (nota 1: integridad) | A.9.4.1, A.9.4.3, A.9.5.6 |

**Eje 2 — disipación de la estructura** (`DesignOptions.dissipation`, `levels.py::level_rules`):

| Requisito | DES | DMO | DMI | Artículo |
|---|---|---|---|---|
| Anclajes al concreto: 0.75 en modos del concreto, control por acero dúctil o 0.4× | sí | sí | no | C-D.3.3.3/4/6 |
| φ de anclajes | 0.65 acero (cortante), 0.70 concreto condición B | idem | idem | C-D.4.4 |
| Paño reforzado: s ≤ 1.2 m; fachadas reforzadas ρv, ρh ≥ 0.0007, ρv + ρh ≥ 0.002, ρv ≥ ρh/2 | sí | sí | sí (P-4) | D.7.3.1, D.7.3.2(a) |

Filas que no varían con ninguno de los ejes (implementadas una vez): Fp = ax·ap·Wp/Rp ≥ Aa·I·Wp/2
(A.9.4-1; I solo en el mínimo — D-2 resuelto); ax por A.9.4-2 con As = Aa·Fa·I (A.2.6-7, T = 0) y
ax = Aa·I en la base o bajo ella (A.9.4.8); flexión D.5.7 (φ 0.80, bloque 0.80 f'm, Re por esbeltez,
ρ ≤ 0.5ρb); cortante D.5.7.4 (φ 0.60, Amv = área efectiva, por paño y con umbral C/D — D-5);
no reforzada por esfuerzos admisibles (D.9.3.1, Ft Tabla D-1.5-1, 0.6D + 0.7E); desarrollo en mortero
D.4.2-1; dovelas de fachada para 3.0·Fp (A.9.4.10); viento de fachada si Fw > 0.7Fp (A.9.5.4);
deriva de la estructura (Tabla A.6.4-1); exención A.9.1.3 (grupos I-II en zona baja).

`design()` decide por paño: no reforzada si la tabla lo permite y cumple; si no, barra vertical y
separación mínima en acero (inyectando solo celdas reforzadas, o todas si el cortante lo exige),
refuerzo de junta en fachadas, y dovelas (barra, separación, hef ≤ 8db o > 8db según el tipo de
anclaje requerido, hef ≤ límite C-D.8.5 de la losa). Para el muro elige la estrategia de A.9.4.1
(adosado solo si se da su capacidad de deriva; si no, separado con holgura ⌈Δ⌉ a 5 mm).

### 12.2 Muro de sótano

| Requisito | DES | DMO | DMI | Artículo |
|---|---|---|---|---|
| Empuje en reposo K0 = (1 − sinφ')·OCR^sinφ'·(1 + sinβ) | sí | sí | sí | H.6.4.3, H.6.4.4 |
| Incremento sísmico (Wood o Seed-Whitman), kh = (Kst/amax)·amax ≥ 0.8·amax | obligatorio | obligatorio | obligatorio | H.6.8, H.5.2.5 |
| Combinaciones 1.4D; 1.2D + 1.6L + 1.6H; 0.9D + 1.0E + 1.6H | sí | sí | sí | B.2.4-1/2/7 |
| Flexión por cara con signo físico, φ por εt, ρ ≤ ρ(εt = 0.004) | sí | sí | sí | C.10.2, C.10.3.5 |
| Cortante sin estribos φVc = 0.75·0.17√f'c·b·d | sí | sí | sí | C.11.2.1.1 |
| Cuantías y separaciones (muro que solo contiene el terreno) | C.14.3.2/3, s ≤ min(3t, 450) | idem | idem | C.14.3 |
| Idem si `sfrs_member=True` (muro en el sistema sísmico) | ρ ≥ 0.0025, s ≤ 450, ld ×1.25 en empalmes | idem (vía C.21.4) | C.14.3 | C.21.9.2.1, C.21.9.2.3 |
| Fisuración en ambas caras | sí | sí | sí | C.10.6.4 |
| Espesor ≥ 190 mm | sí | sí | sí | C.14.5.3.2 (referencia) |

`design()` aumenta el espesor del tramo que no cumple (pasos de 50 mm, tope `company["basement_t_max_m"]`
= 0.60 m), propone barra por cara y horizontal por cara, y reporta reacciones a cada losa
(envolvente mayorada y servicio) y traslapos clase B. Correcciones a ARCO: D-8 (cara de tracción por
signo físico, cara del terreno con rec. 75 mm), D-9 (C.14.3, no ρmin de vigas), D-10 (temperatura
verificada y propuesta), D-11 (K0 + H.6.8 con 1.6H, no Ka·1.3 con EH = 1.0), D-12 (envolvente con sismo).

### 12.3 Preguntas abiertas para el ingeniero

- **P-1 · Rp con anclaje mejor que el mínimo.** A.9.4.9 asigna Rp por tipo de anclaje: un muro de
  mampostería no dúctil con dovelas profundas (hef > 8db) toma Rp = 6. `design()` usa el anclaje
  mínimo exigido (no "compra" Rp); ¿limitar Rp para mampostería frágil aunque el anclaje sea dúctil?
- **P-2 · Ancho efectivo b (D.5.4.4.1).** El texto dice "la mayor" entre 6t y la separación; se usó la
  menor (TMS 402, conservador). Confirmar.
- **P-3 · Capacidad de deriva de muros adosados.** La norma no da valores; es dato obligatorio del
  ingeniero. ¿Criterio de empresa por tipo de muro y grado?
- **P-4 · Mínimos D.7.3 en paños no estructurales.** Se aplican a fachadas reforzadas (para que sean
  "mampostería reforzada" en la Tabla A.9.5-1) y s ≤ 1.2 m a todo paño reforzado, en los tres niveles.
- **P-5 · Deflexión fuera del plano (A.9.5.7).** No se verifica: falta el límite de capacidad.
- **P-6 · Empuje sísmico.** Wood (rígido) por defecto recomendado para muros apuntalados; γ total aun
  bajo el NF y sin presión hidrodinámica. Confirmar el método de empresa.
- **P-7 · Cortante en el eje del apoyo.** Se toma Vu en el eje (conservador); ¿permitir sección a d
  de la cara de la losa (C.11.1.3.1)?
- **P-8 · Barras de la cara del terreno.** Se reporta traslapo; no se hace despiece de cortes (C.12.10).
