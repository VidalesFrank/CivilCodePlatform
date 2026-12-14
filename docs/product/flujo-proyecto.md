# Flujo de proyecto completo y chequeo individual

> Estado: propuesta (2026-12-14). Alcance: cómo trabaja el ingeniero en CivilCode, desde crear el
> proyecto hasta diseñar varios tipos de elemento a la vez, sin perder el uso de un módulo suelto.

## Dos formas de trabajar, un solo motor

| | Proyecto completo | Chequeo individual |
|---|---|---|
| Para qué | Diseñar un edificio: cimentaciones, columnas, vigas, nervios… | Verificar un solo elemento rápido (una zapata, una viga, un muro de contención) |
| Datos base | Los del proyecto, que se heredan | Los mismos campos, llenados en el momento (o tomados de un proyecto existente) |
| Geometría | Modelo `.e2k` importado | Digitada en el formulario del módulo |
| Fuerzas | Tablas ETABS que pide cada módulo | Digitadas o pegadas desde Excel |
| Resultado | Diseños ligados al modelo, revisión por revisión | El mismo resultado y la misma memoria |

Los dos usan la misma API (`/element-designs`) y los mismos módulos del motor. Un chequeo individual
se guarda en el espacio **«Chequeos rápidos»** del usuario y se puede mover después a un proyecto.

## Proyecto completo, paso a paso

### 1. Nuevo proyecto: información general
Código, nombre, cliente, ubicación (municipio), descripción. Equipo y permisos por organización.

### 2. Datos base de diseño (se heredan en todos los módulos)
Cada valor muestra de dónde sale y se puede sobrescribir en un módulo o un elemento.

| Grupo | Datos | Fuente / uso |
|---|---|---|
| Amenaza sísmica | Municipio → Aa, Av, Ae, Ad, zona de amenaza | NSR-10 Apéndice A-4 (autocompletar); A.2 |
| Suelo | Perfil de suelo (A–F), Fa, Fv; o microzonificación | A.2.4; estudio de suelos |
| Uso | Grupo de uso, coeficiente de importancia I | A.2.5 |
| Sistema estructural | Sistema y material, R0, nivel de disipación (DES/DMO/DMI) | A.3; define reglas por nivel en cada módulo |
| Materiales por defecto | f'c por tipo de elemento, fy, fyt, recubrimientos | Título C |
| Estudio de suelos | q_adm estática y sísmica, γ, μ, Df, empujes (φ, K₀), nivel freático | Título H; zapatas, dados, muros de contención y de sótano |
| Criterios de empresa | Umbral C/D, catálogo de barras, preferencias de armado | `DesignOptions.company` |

### 3. Edificio(s) e importación del modelo `.e2k`
El `.e2k` trae la geometría completa: pisos, ejes, nudos, pórticos, losas y muros, secciones,
materiales, ejes locales, piers, diafragmas, cargas aplicadas y **definiciones de combinaciones**.
Con las combinaciones se clasifican solas en *servicio*, *mayoradas* y *sísmicas* (hoy se adivinan
por el nombre). Cada importación crea una **revisión**; los diseños quedan ligados a la revisión.

### 4. Cada módulo pide lo suyo («Datos requeridos»)
Cada apartado muestra un semáforo con lo que tiene y lo que falta, y el paso para completarlo:

| Módulo | Del `.e2k` | Tablas de resultados ETABS | Datos del ingeniero |
|---|---|---|---|
| Vigas | geometría, secciones, apoyos | *Element Forces – Beams* | combinación gravitacional (DES/DMO) |
| Columnas | geometría, secciones, ejes locales | *Element Forces – Columns* | esbeltez (k, desplazable) |
| Muros | piers, espesores | *Pier Forces*; *Story Drifts* o desplazamientos para δu | — |
| Zapatas / dados / pilas | columnas y muros de la base | *Joint Reactions* (base, ejes globales) | estudio de suelos (heredado), Df |
| Vigas de amarre | zapatas conectadas | *Joint Reactions* | asentamiento diferencial |
| Nervios y losas | losas, cargas aplicadas | — (se calculan con las cargas del `.e2k`) | — |
| Muros de contención / sótano | — | — | geometría del muro; suelo heredado |
| Escaleras, no estructurales | — | — | geometría; Fp con datos sísmicos heredados |

Las tablas de resultados se suben como **paquetes** por revisión (un `.xlsx` exportado de ETABS con una
o varias tablas); CivilCode detecta qué tablas trae y actualiza el semáforo de todos los módulos.

### 5. Diseñar todo o por partes
«Diseñar» en un módulo, o **«Diseñar proyecto»**: el ingeniero marca los módulos listos (p. ej.
cimentaciones, columnas, vigas y nervios) y se lanzan en un solo lote. Cada diseño queda con su
estado (ok / revisar / no cumple), la verificación que gobierna y su memoria de cálculo.

### 6. Revisión, edición y entregables
Editar el refuerzo propuesto y re-verificar; cuadros de despiece, planos DXF y memoria PDF por módulo
o del proyecto completo. Al importar una revisión nueva del modelo, se marcan los diseños afectados.

## Orden de implementación propuesto

1. **Datos base del proyecto** (modelo, API, formulario con autocompletado sísmico por municipio) y
   herencia hacia `DesignOptions` / entradas de los módulos.
2. **Requisitos por módulo + semáforo** (catálogo en `/design-types`, estado por revisión).
3. **Combinaciones desde el `.e2k`** y **paquetes de tablas de resultados** (*Pier Forces*,
   *Joint Reactions*, *Element Forces*), con detección automática de tablas.
4. **Web**: asistente de nuevo proyecto, panel «Datos requeridos» en cada módulo, formulario genérico
   por tipo, vista de resultados y «Chequeos rápidos».
5. **Diseñar proyecto** en lote y tablero de estado por módulo.
6. Memorias y planos por proyecto; aviso de diseños desactualizados al cambiar de revisión.
