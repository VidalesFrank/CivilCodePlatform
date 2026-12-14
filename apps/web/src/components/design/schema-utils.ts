import type { SchemaClass, SchemaField, SchemaType, TypeSchema } from '@/lib/api'

/** Utilidades para el esquema compacto de `describe_type` (GET /design-types/{type}). */

export type Json = null | boolean | number | string | Json[] | { [k: string]: Json }
export type JsonObject = { [k: string]: Json }

export function isObj(v: unknown): v is JsonObject {
  return typeof v === 'object' && v !== null && !Array.isArray(v)
}

export function getIn(obj: unknown, path: (string | number)[]): unknown {
  let cur: unknown = obj
  for (const p of path) {
    if (cur == null || typeof cur !== 'object') return undefined
    cur = (cur as Record<string | number, unknown>)[p]
  }
  return cur
}

/** Copia con `value` en `path`; `undefined` borra la clave. */
export function setIn<T>(obj: T, path: (string | number)[], value: unknown): T {
  if (path.length === 0) return value as T
  const [head, ...rest] = path
  if (typeof head === 'number') {
    const arr = Array.isArray(obj) ? [...obj] : []
    arr[head] = setIn(arr[head], rest, value)
    return arr as T
  }
  const base: Record<string, unknown> = isObj(obj) ? { ...obj } : {}
  const next = setIn(base[head as string], rest, value)
  if (next === undefined) delete base[head as string]
  else base[head as string] = next
  return base as T
}

/** Tipo base sin `| null` (string) o sin {nullable}. */
export function unwrap(t: SchemaType): { type: SchemaType; nullable: boolean } {
  if (typeof t === 'string') {
    if (t.endsWith(' | null')) return { type: t.slice(0, -7), nullable: true }
    return { type: t, nullable: false }
  }
  if ('nullable' in t) return { type: t.nullable, nullable: true }
  return { type: t, nullable: false }
}

export function refName(t: SchemaType): string | null {
  return typeof t === 'object' && '$ref' in t ? t.$ref : null
}

export function rootClass(schema: TypeSchema): SchemaClass | null {
  const name = refName(schema.root)
  return name ? (schema.definitions[name] ?? null) : null
}

/** Unidad deducida del sufijo del nombre (convención del motor: tread_m, fc_MPa, q_kPa…). */
const UNIT_SUFFIX: [RegExp, string][] = [
  [/_kN_m3$/, 'kN/m³'],
  [/_kN_m2$/, 'kN/m²'],
  [/_kN_m$/, 'kN/m'],
  [/_kNm$/, 'kN·m'],
  [/_kN$/, 'kN'],
  [/_kPa$/, 'kPa'],
  [/_MPa$/, 'MPa'],
  [/_mm2$/, 'mm²'],
  [/_mm$/, 'mm'],
  [/_cm$/, 'cm'],
  [/_m2$/, 'm²'],
  [/_m$/, 'm'],
  [/_deg$/, '°'],
  [/_g$/, 'g'],
]

const NAMES: Record<string, string> = {
  materials: 'Materiales',
  geometry: 'Geometría',
  loads: 'Cargas',
  fc: "f'c",
  fy: 'fy',
  fyt: 'fyt',
  Es: 'Es',
  lambda_: 'λ concreto liviano',
  tread: 'Huella',
  riser: 'Contrahuella',
  n_steps: 'Número de peldaños',
  flight: 'Longitud del tramo',
  landing_bottom: 'Descanso inferior',
  landing_top: 'Descanso superior',
  h: 'Espesor h',
  b: 'Ancho b',
  finish: 'Acabados',
  live: 'Carga viva',
  gamma: 'γ',
  gamma_sat: 'γ saturado',
  gamma_c: 'γ concreto',
  finish_on_riser: 'Acabado también en la contrahuella',
  start: 'Apoyo inicial',
  end: 'Apoyo final',
  use: 'Uso',
  partitions: 'Particiones',
  sustained_live_fraction: 'Fracción sostenida de la viva',
  slides_at_one_end: 'Apoyo deslizante en un extremo',
  backfill: 'Relleno',
  foundation: 'Suelo de fundación',
  seismic: 'Sismo',
  surcharge: 'Sobrecarga',
  water: 'Nivel freático',
  limits: 'Límites de estabilidad',
  constraints: 'Restricciones',
  phi: "φ'",
  beta: 'β talud',
  delta: 'δ fricción muro-suelo',
  theory: 'Teoría de empuje',
  q_adm_static: 'q admisible estática',
  q_adm_seismic: 'q admisible sísmica',
  q_adm_is_net: 'q admisible neta',
  mu_base: 'μ suelo-base',
  Df_front: 'Df delante del muro',
  H_stem: 'Altura del vástago',
  t_top: 'Espesor en la corona',
  t_stem_base: 'Espesor en la base del vástago',
  t_base: 'Espesor de la base',
  toe: 'Puntera',
  heel: 'Talón',
  kh: 'kh',
  kv: 'kv',
  include_front_fill: 'Incluir relleno delante',
  supports_building: 'Soporta la edificación',
  bottom: 'Inferior',
  transverse: 'Transversal',
  top_start: 'Superior al inicio',
  top_end: 'Superior al final',
  marks: 'Marcas de despiece',
  bar: 'Barra',
  s: 'Separación',
  combo: 'Combinación',
  station: 'Estación',
}

export function fieldUnit(name: string): string | null {
  for (const [re, u] of UNIT_SUFFIX) if (re.test(name)) return u
  return null
}

export function fieldLabel(name: string): string {
  let base = name
  for (const [re] of UNIT_SUFFIX) {
    if (re.test(name)) {
      base = name.replace(re, '')
      break
    }
  }
  return NAMES[name] ?? NAMES[base] ?? base.replace(/_/g, ' ')
}

export function typeText(t: SchemaType): string {
  if (typeof t === 'string') return t
  if ('$ref' in t) return t.$ref
  if ('enum' in t) return t.enum.join(' | ')
  if ('nullable' in t) return `${typeText(t.nullable)} | null`
  if ('array' in t) return `${typeText(t.array)}[]`
  if ('tuple' in t) return `[${t.tuple.map(typeText).join(', ')}]`
  if ('map' in t) return `{${typeText(t.map.key)}: ${typeText(t.map.value)}}`
  if ('anyOf' in t) return t.anyOf.map(typeText).join(' | ')
  return 'any'
}

export function isScalar(t: SchemaType): boolean {
  return typeof t === 'string' && ['number', 'integer', 'string', 'boolean'].includes(t)
}

/** Columnas para una tabla de objetos planos (todas sus claves escalares o enum). */
export function flatColumns(cls: SchemaClass | null): SchemaField[] | null {
  if (!cls) return null
  const ok = cls.fields.every((f) => {
    const { type } = unwrap(f.type)
    return isScalar(type) || (typeof type === 'object' && 'enum' in type)
  })
  return ok ? cls.fields : null
}

/** Convierte un texto (celda pegada de Excel) al tipo del campo. */
export function coerce(raw: string, t: SchemaType): unknown {
  const { type, nullable } = unwrap(t)
  const s = raw.trim()
  if (s === '') return nullable ? null : undefined
  if (type === 'number' || type === 'integer') {
    const n = Number(s.replace(/\s/g, '').replace(',', '.'))
    if (!Number.isFinite(n)) return undefined
    return type === 'integer' ? Math.round(n) : n
  }
  if (type === 'boolean') return /^(1|true|verdadero|s[ií]|x|yes)$/i.test(s)
  return s
}
