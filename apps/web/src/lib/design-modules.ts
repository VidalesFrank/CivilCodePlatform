import type { Dissipation, ElementDesignStatus, Fuente, ReadinessStatus } from '@/lib/api'
import type { StatusTone } from '@civilcode/ui'

/**
 * Metadatos de presentación de los tipos de diseño de `engine.design`
 * (GET /design-types da la lógica; esto solo da nombre, grupo y orden en la UI).
 */
export type ModuleGroup = 'cimentaciones' | 'estructura' | 'contencion' | 'no_estructurales'

export interface ModuleMeta {
  type: string
  label: string
  /** Singular para títulos de resultado ("Zapata Z-3"). */
  singular: string
  group: ModuleGroup
  description: string
  /** Qué digita / exporta el ingeniero, en una línea. */
  needs: string
}

export const MODULE_GROUPS: { id: ModuleGroup; label: string; description: string }[] = [
  {
    id: 'cimentaciones',
    label: 'Cimentaciones',
    description: 'Reacciones de la base del modelo + estudio de suelos del proyecto.',
  },
  {
    id: 'estructura',
    label: 'Estructura',
    description: 'Elementos del modelo .e2k con las fuerzas exportadas de ETABS.',
  },
  {
    id: 'contencion',
    label: 'Contención',
    description: 'Geometría del muro digitada; empujes con el suelo heredado.',
  },
  {
    id: 'no_estructurales',
    label: 'No estructurales',
    description: 'Fp con los datos sísmicos heredados del proyecto (Capítulo A.9).',
  },
]

export const MODULES: ModuleMeta[] = [
  {
    type: 'footing',
    label: 'Zapatas',
    singular: 'Zapata',
    group: 'cimentaciones',
    description:
      'Zapatas aisladas bajo las columnas de base: dimensionado por q_adm, punzonamiento y flexión.',
    needs: 'Joint Reactions (o Element Forces - Columns) + suelo y Df del proyecto',
  },
  {
    type: 'pile_cap',
    label: 'Dados',
    singular: 'Dado',
    group: 'cimentaciones',
    description: 'Dados (cabezales) sobre pilas: bielas y tirantes, cortante y punzonamiento.',
    needs: 'Geometría del dado y cargas por combinación',
  },
  {
    type: 'pier',
    label: 'Pilas',
    singular: 'Pila',
    group: 'cimentaciones',
    description: 'Pilas preexcavadas: capacidad geotécnica y refuerzo según C.15.11.',
    needs: 'Geometría de la pila, suelo y cargas por combinación',
  },
  {
    type: 'grade_beam',
    label: 'Vigas de amarre',
    singular: 'Viga de amarre',
    group: 'cimentaciones',
    description:
      'Vigas de amarre entre zapatas: fuerza sísmica de amarre y asentamiento diferencial.',
    needs: 'Geometría, cargas y Aa del proyecto',
  },
  {
    type: 'column',
    label: 'Columnas',
    singular: 'Columna',
    group: 'estructura',
    description: 'Tramos de columna del modelo: flexocompresión biaxial, cortante y confinamiento.',
    needs: 'Element Forces - Columns + ejes locales del .e2k',
  },
  {
    type: 'beam',
    label: 'Vigas',
    singular: 'Viga',
    group: 'estructura',
    description: 'Vigas continuas del modelo: flexión, cortante por capacidad y despiece.',
    needs: 'Element Forces - Beams + combinación gravitacional (DES/DMO)',
  },
  {
    type: 'wall',
    label: 'Muros',
    singular: 'Muro',
    group: 'estructura',
    description: 'Piers de muro: flexocompresión, cortante y elementos de borde.',
    needs: 'Pier Forces + desplazamiento δu (Story Drifts)',
  },
  {
    type: 'joist',
    label: 'Nervios',
    singular: 'Nervio',
    group: 'estructura',
    description: 'Losas nervadas: nervios, loseta y viguetas de repartición.',
    needs: 'Geometría del sistema nervado y cargas',
  },
  {
    type: 'slab',
    label: 'Losas',
    singular: 'Losa',
    group: 'estructura',
    description: 'Losas macizas en una o dos direcciones.',
    needs: 'Geometría del panel y cargas',
  },
  {
    type: 'stair',
    label: 'Escaleras',
    singular: 'Escalera',
    group: 'estructura',
    description: 'Tramos de escalera con descansos: flexión, deflexiones y despiece.',
    needs: 'Huella, contrahuella, tramo y cargas',
  },
  {
    type: 'retaining_wall',
    label: 'Muros de contención',
    singular: 'Muro de contención',
    group: 'contencion',
    description: 'Muros en voladizo: estabilidad (H.6.9), empujes y diseño de vástago y base.',
    needs: 'Geometría del muro; suelo heredado (φ, γ, q_adm)',
  },
  {
    type: 'basement_wall',
    label: 'Muros de sótano',
    singular: 'Muro de sótano',
    group: 'contencion',
    description: 'Muros de sótano apoyados en las placas: empuje en reposo y flexión.',
    needs: 'Geometría del muro; suelo heredado (φ, K₀)',
  },
  {
    type: 'nonstructural_wall',
    label: 'Muros no estructurales',
    singular: 'Muro no estructural',
    group: 'no_estructurales',
    description: 'Muros divisorios y fachadas: fuerza sísmica Fp y anclajes (A.9).',
    needs: 'Geometría del muro; Aa heredado',
  },
]

export const MODULE_BY_TYPE: Record<string, ModuleMeta> = Object.fromEntries(
  MODULES.map((m) => [m.type, m]),
)

export function moduleLabel(type: string): string {
  return MODULE_BY_TYPE[type]?.label ?? type
}

// --- Estados ---

export const READINESS_META: Record<
  ReadinessStatus,
  { label: string; tone: StatusTone; badge: 'success' | 'warning' | 'danger' }
> = {
  ready: { label: 'Listo', tone: 'success', badge: 'success' },
  ready_with_warnings: { label: 'Listo con avisos', tone: 'warning', badge: 'warning' },
  blocked: { label: 'Faltan datos', tone: 'danger', badge: 'danger' },
}

export const DESIGN_STATUS_META: Record<
  ElementDesignStatus,
  { label: string; tone: StatusTone; badge: 'success' | 'warning' | 'danger' | 'info' | 'neutral' }
> = {
  pending: { label: 'En cola', tone: 'neutral', badge: 'neutral' },
  running: { label: 'Calculando', tone: 'info', badge: 'info' },
  ok: { label: 'Cumple', tone: 'success', badge: 'success' },
  warn: { label: 'Revisar', tone: 'warning', badge: 'warning' },
  fail: { label: 'No cumple', tone: 'danger', badge: 'danger' },
  error: { label: 'Error', tone: 'danger', badge: 'danger' },
}

export function isFinal(status: ElementDesignStatus): boolean {
  return status !== 'pending' && status !== 'running'
}

export const FUENTE_BADGE: Record<
  Fuente,
  { label: string; variant: 'info' | 'success' | 'neutral' | 'warning' }
> = {
  usuario: { label: 'usuario', variant: 'success' },
  municipio: { label: 'municipio', variant: 'info' },
  tabla: { label: 'tabla', variant: 'info' },
  'por defecto': { label: 'por defecto', variant: 'neutral' },
  'sin definir': { label: 'sin definir', variant: 'warning' },
}

export const DISSIPATIONS: { value: Dissipation; label: string }[] = [
  { value: 'DES', label: 'DES · especial' },
  { value: 'DMO', label: 'DMO · moderada' },
  { value: 'DMI', label: 'DMI · mínima' },
]

/** "proyecto:materiales.fc_MPa.losas" → "Datos base · materiales.fc_MPa.losas". */
export function origenLabel(origen: string): string {
  if (origen.startsWith('proyecto:')) return `Datos base · ${origen.slice('proyecto:'.length)}`
  if (origen === 'solicitud') return 'Indicado en el diseño'
  return origen
}
