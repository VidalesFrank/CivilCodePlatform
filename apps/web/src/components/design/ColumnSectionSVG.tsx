'use client'

import { resolveBar } from '@/lib/rebar-catalog'
import { useMemo } from 'react'

/**
 * SVG en vivo de la sección transversal de una columna.
 *
 * Renderiza en tiempo real lo que el ingeniero está capturando en el formulario
 * de revisión: contorno, estribo (dash DMO / solid DES), recubrimiento, barras
 * longitudinales en sus posiciones reales (4 esquinas distintas si aplica), y
 * cotas b/h. Pensado para columnas rectangulares (t2×t3) y circulares (D).
 *
 * El layout de barras emula el del motor (`engine.design.common.interaction.rect_perimeter_bars`):
 * nx barras por cara paralela a x (incluye esquinas) + ny por cara paralela a y.
 *
 * API: recibe el `geometry` y `longitudinal`/`transverse` tal como viven en el
 * `reinforcement`/`input` del SchemaForm del workspace de revisión. Si faltan
 * datos clave, muestra placeholder — nunca crashea.
 */

export type ColumnSectionInputs = {
  shape?: 'rect' | 'circ' | string | null
  /** Dimensión en x (eje local 3). */
  t2_mm?: number | null
  /** Dimensión en y (eje local 2). */
  t3_mm?: number | null
  /** Diámetro (circular). */
  D_mm?: number | null
  /** Recubrimiento libre al estribo (mm). */
  clear_cover_mm?: number | null
}

export type ColumnSectionLongitudinal = {
  bar?: string | null
  n_x?: number | null
  n_y?: number | null
  n_circ?: number | null
  corner_bar?: string | null
}

export type ColumnSectionTransverse = {
  bar?: string | null
  /** Para elegir estilo: 'seismic' / 'tie_135' → confinamiento sísmico (estribo sólido). */
  hook?: string | null
}

export function ColumnSectionSVG({
  geometry,
  longitudinal,
  transverse,
  size = 320,
  dissipation,
}: {
  geometry: ColumnSectionInputs
  longitudinal: ColumnSectionLongitudinal
  transverse: ColumnSectionTransverse | null
  /** Lado del SVG en px (cuadrado). */
  size?: number
  /** Para estilo de estribo (DES/DMO → sólido; DMI → dash). */
  dissipation?: string
}) {
  const shape = (geometry?.shape || 'rect').toLowerCase()
  const isCirc = shape === 'circ'
  const t2 = num(geometry?.t2_mm)
  const t3 = num(geometry?.t3_mm)
  const D = num(geometry?.D_mm)
  const cover = num(geometry?.clear_cover_mm) ?? 40
  const longBar = resolveBar(longitudinal?.bar)
  const cornerBar = resolveBar(longitudinal?.corner_bar) ?? longBar
  const tieBar = resolveBar(transverse?.bar)

  // Datos mínimos por forma
  const okGeometry = isCirc ? D !== null && D > 0 : t2 !== null && t2 !== undefined && t2 > 0 && t3 !== null && t3 > 0
  const okBars = longBar !== null && (isCirc ? (longitudinal?.n_circ ?? 0) > 0 : (longitudinal?.n_x ?? 0) >= 2 && (longitudinal?.n_y ?? 0) >= 2)

  const bars = useMemo(() => {
    if (!okGeometry || !okBars || !longBar) return []
    // Recubrimiento al eje de la barra (como build_section del motor)
    const tieDb = tieBar?.db_mm ?? 9.5
    const cc = cover + tieDb + longBar.db_mm / 2
    if (isCirc && D) {
      const r = D / 2 - cc
      const n = longitudinal.n_circ ?? 0
      return Array.from({ length: n }, (_, i) => {
        const t = (2 * Math.PI * i) / n + Math.PI / 2
        return { x: r * Math.cos(t), y: r * Math.sin(t), db: longBar.db_mm, corner: false }
      })
    }
    if (!t2 || !t3) return []
    const nx = longitudinal.n_x ?? 0
    const ny = longitudinal.n_y ?? 0
    const x0 = t2 / 2 - cc
    const y0 = t3 / 2 - cc
    const pts: { x: number; y: number; db: number; corner: boolean }[] = []
    // Caras paralelas a x (incluye las 4 esquinas)
    for (let i = 0; i < nx; i++) {
      const x = -x0 + (2 * x0 * i) / (nx - 1)
      for (const y of [-y0, y0]) {
        const corner = i === 0 || i === nx - 1
        const db = corner ? (cornerBar?.db_mm ?? longBar.db_mm) : longBar.db_mm
        pts.push({ x, y, db, corner })
      }
    }
    // Barras intermedias en caras paralelas a y (sin repetir esquinas)
    for (let j = 1; j < ny - 1; j++) {
      const y = -y0 + (2 * y0 * j) / (ny - 1)
      for (const x of [-x0, x0]) {
        pts.push({ x, y, db: longBar.db_mm, corner: false })
      }
    }
    return pts
  }, [okGeometry, okBars, longBar, cornerBar, tieBar, cover, isCirc, D, t2, t3, longitudinal])

  if (!okGeometry || !okBars) {
    return (
      <div
        className="flex items-center justify-center rounded-lg border border-dashed border-line bg-surface-2 p-6 text-center"
        style={{ minHeight: size * 0.75 }}
      >
        <div className="max-w-[16rem] space-y-1">
          <p className="font-medium text-fg text-sm">Sección en vivo</p>
          <p className="text-fg-muted text-xs">
            {!okGeometry
              ? isCirc
                ? 'Captura el diámetro D para ver la sección.'
                : 'Captura t2 y t3 para ver la sección.'
              : !longBar
                ? 'Elige el calibre longitudinal (#3–#11).'
                : isCirc
                  ? 'Indica cuántas barras equiespaciadas (n_circ).'
                  : 'Indica n_x y n_y (barras por cara, ≥ 2).'}
          </p>
        </div>
      </div>
    )
  }

  // Dimensiones de referencia (mm) y escala
  const W = isCirc ? D! : t2!
  const H = isCirc ? D! : t3!
  const padding = 44 // px para cotas
  const availableW = size - padding * 2
  const availableH = size - padding * 2
  const scale = Math.min(availableW / W, availableH / H) // mm→px
  const vbW = size
  const vbH = size
  const cx = size / 2
  const cy = size / 2

  // Helper mm→px (centrado)
  const px = (xmm: number) => cx + xmm * scale
  const py = (ymm: number) => cy - ymm * scale // y positivo arriba
  const dbPx = (db: number) => Math.max(2.2, (db / 2) * scale)

  // Estribo: offset = cover + tieDb/2 (centro del estribo)
  const tieDb = tieBar?.db_mm ?? 9.5
  const estriboOff = cover + tieDb / 2
  const estriboDash = dissipation === 'DMI' ? '4 3' : undefined

  const diss = (dissipation ?? '').toUpperCase()

  return (
    <div className="space-y-2">
      <svg
        viewBox={`0 0 ${vbW} ${vbH}`}
        width={size}
        height={size}
        role="img"
        aria-label="Sección transversal de la columna"
        className="rounded-lg border border-line bg-surface-1"
      >
        {/* Fondo del concreto */}
        {isCirc ? (
          <circle cx={cx} cy={cy} r={(D! / 2) * scale} fill="rgba(146, 158, 180, 0.08)" stroke="#5A5A5A" strokeWidth={1.2} />
        ) : (
          <rect
            x={px(-t2! / 2)}
            y={py(t3! / 2)}
            width={t2! * scale}
            height={t3! * scale}
            fill="rgba(146, 158, 180, 0.08)"
            stroke="#5A5A5A"
            strokeWidth={1.2}
          />
        )}

        {/* Estribo */}
        {isCirc ? (
          <circle
            cx={cx}
            cy={cy}
            r={(D! / 2 - estriboOff) * scale}
            fill="none"
            stroke="#1E6FE8"
            strokeWidth={Math.max(1, (tieDb / 2) * scale)}
            strokeDasharray={estriboDash}
          />
        ) : (
          <rect
            x={px(-t2! / 2 + estriboOff)}
            y={py(t3! / 2 - estriboOff)}
            width={(t2! - 2 * estriboOff) * scale}
            height={(t3! - 2 * estriboOff) * scale}
            rx={Math.min(8, (t2! - 2 * estriboOff) * scale * 0.08)}
            ry={Math.min(8, (t3! - 2 * estriboOff) * scale * 0.08)}
            fill="none"
            stroke="#1E6FE8"
            strokeWidth={Math.max(1, (tieDb / 2) * scale)}
            strokeDasharray={estriboDash}
          />
        )}

        {/* Barras */}
        {bars.map((b, i) => (
          <circle
            key={i}
            cx={px(b.x)}
            cy={py(b.y)}
            r={dbPx(b.db)}
            fill={b.corner ? '#0B1E3F' : '#1A1A1A'}
            stroke={b.corner ? '#F0B429' : 'transparent'}
            strokeWidth={b.corner ? 1.5 : 0}
          />
        ))}

        {/* Cotas (rect) */}
        {!isCirc && (
          <g fontSize={10} fill="#5A5A5A" fontFamily="Consolas, ui-monospace, monospace">
            {/* b (t2) abajo */}
            <line
              x1={px(-t2! / 2)}
              y1={py(-t3! / 2) + 18}
              x2={px(t2! / 2)}
              y2={py(-t3! / 2) + 18}
              stroke="#9CA3AF"
              strokeWidth={0.8}
            />
            <line
              x1={px(-t2! / 2)}
              y1={py(-t3! / 2) + 14}
              x2={px(-t2! / 2)}
              y2={py(-t3! / 2) + 22}
              stroke="#9CA3AF"
              strokeWidth={0.8}
            />
            <line
              x1={px(t2! / 2)}
              y1={py(-t3! / 2) + 14}
              x2={px(t2! / 2)}
              y2={py(-t3! / 2) + 22}
              stroke="#9CA3AF"
              strokeWidth={0.8}
            />
            <text x={cx} y={py(-t3! / 2) + 32} textAnchor="middle">
              t2 = {Math.round(t2!)} mm
            </text>

            {/* h (t3) izquierda */}
            <line
              x1={px(-t2! / 2) - 18}
              y1={py(-t3! / 2)}
              x2={px(-t2! / 2) - 18}
              y2={py(t3! / 2)}
              stroke="#9CA3AF"
              strokeWidth={0.8}
            />
            <line
              x1={px(-t2! / 2) - 14}
              y1={py(-t3! / 2)}
              x2={px(-t2! / 2) - 22}
              y2={py(-t3! / 2)}
              stroke="#9CA3AF"
              strokeWidth={0.8}
            />
            <line
              x1={px(-t2! / 2) - 14}
              y1={py(t3! / 2)}
              x2={px(-t2! / 2) - 22}
              y2={py(t3! / 2)}
              stroke="#9CA3AF"
              strokeWidth={0.8}
            />
            <text
              x={px(-t2! / 2) - 26}
              y={cy}
              textAnchor="middle"
              transform={`rotate(-90 ${px(-t2! / 2) - 26} ${cy})`}
            >
              t3 = {Math.round(t3!)} mm
            </text>
          </g>
        )}

        {/* Cotas (circ) */}
        {isCirc && (
          <g fontSize={10} fill="#5A5A5A" fontFamily="Consolas, ui-monospace, monospace">
            <line
              x1={cx - (D! / 2) * scale}
              y1={cy + (D! / 2) * scale + 18}
              x2={cx + (D! / 2) * scale}
              y2={cy + (D! / 2) * scale + 18}
              stroke="#9CA3AF"
              strokeWidth={0.8}
            />
            <text x={cx} y={cy + (D! / 2) * scale + 32} textAnchor="middle">
              Ø {Math.round(D!)} mm
            </text>
          </g>
        )}
      </svg>

      {/* Leyenda compacta */}
      <div className="flex flex-wrap items-center gap-3 text-fg-muted text-xs">
        <span className="flex items-center gap-1.5">
          <span className="inline-block size-2 rounded-full bg-[#0B1E3F] ring-1 ring-[#F0B429]" />
          Esquina {longitudinal?.corner_bar && longitudinal.corner_bar !== longitudinal.bar
            ? `(${longitudinal.corner_bar})`
            : ''}
        </span>
        <span className="flex items-center gap-1.5">
          <span className="inline-block size-2 rounded-full bg-[#1A1A1A]" />
          Longitudinal {longitudinal?.bar ?? ''}
        </span>
        <span className="flex items-center gap-1.5">
          <span className="inline-block h-[3px] w-4 bg-[#1E6FE8]" />
          Estribo {transverse?.bar ?? ''}
          {diss && diss !== 'DMI' ? ` · ${diss}` : ''}
        </span>
        <span>
          Recubrimiento {cover.toFixed(0)} mm
          {' · '}
          {bars.length} barras
        </span>
      </div>
    </div>
  )
}

function num(v: unknown): number | null {
  if (v === null || v === undefined || v === '') return null
  const n = typeof v === 'number' ? v : Number.parseFloat(String(v))
  return Number.isFinite(n) ? n : null
}
