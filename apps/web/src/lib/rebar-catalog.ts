/**
 * Catálogo de barras NSR-10 C.3.5 (espejo del catálogo del motor en Python
 * `engine/design/common/rebar.py`). Valores nominales oficiales.
 */

export interface RebarSize {
  number: number
  label: string
  db_mm: number
  area_mm2: number
}

const BARS_BY_LABEL: Record<string, RebarSize> = {}

const _BARS: RebarSize[] = [
  { number: 2, label: '#2', db_mm: 6.4, area_mm2: 32 },
  { number: 3, label: '#3', db_mm: 9.5, area_mm2: 71 },
  { number: 4, label: '#4', db_mm: 12.7, area_mm2: 129 },
  { number: 5, label: '#5', db_mm: 15.9, area_mm2: 199 },
  { number: 6, label: '#6', db_mm: 19.1, area_mm2: 284 },
  { number: 7, label: '#7', db_mm: 22.2, area_mm2: 387 },
  { number: 8, label: '#8', db_mm: 25.4, area_mm2: 510 },
  { number: 9, label: '#9', db_mm: 28.7, area_mm2: 645 },
  { number: 10, label: '#10', db_mm: 32.3, area_mm2: 819 },
  { number: 11, label: '#11', db_mm: 35.8, area_mm2: 1006 },
  { number: 14, label: '#14', db_mm: 43.0, area_mm2: 1452 },
]
for (const b of _BARS) BARS_BY_LABEL[b.label] = b

export const REBAR_SIZES: readonly RebarSize[] = _BARS

/**
 * Resuelve una barra por designación. Acepta '#5', '5', 'N5', 'n°5'.
 * Devuelve null si no existe (por simetría con los Pydantic enums de la UI).
 */
export function resolveBar(label: string | number | null | undefined): RebarSize | null {
  if (label === null || label === undefined) return null
  const raw = typeof label === 'number' ? `#${label}` : String(label).trim()
  const match = raw.match(/^(?:#|N[°ºo]?)?\s*(\d{1,2})$/i)
  if (!match) return null
  return BARS_BY_LABEL[`#${Number.parseInt(match[1], 10)}`] ?? null
}
