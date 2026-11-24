'use client'

/**
 * Sección transversal de columna en SVG puro.
 *
 * - Rectángulo exterior (b × h) con cover visible.
 * - Estribo en contorno (gancho 135° DES / 90° DMO).
 * - Barras longitudinales en las posiciones devueltas por el layout del backend.
 * - Cotas b y h, escala en cm.
 */

export interface ColumnBarPosition {
  bar: string
  position_label: string
  x_cm: number
  y_cm: number
}

export interface ColumnCrossSectionProps {
  bCm: number
  hCm: number
  coverCm?: number
  bars: ColumnBarPosition[]
  ductility?: 'DES' | 'DMO' | 'Ninguna'
  size?: number // lado del SVG en px (cuadrado)
  label?: string
}

const BAR_DIAM_MM: Record<string, number> = {
  '#3': 9.525,
  '#4': 12.70,
  '#5': 15.875,
  '#6': 19.05,
  '#7': 22.225,
  '#8': 25.4,
  '#9': 28.65,
  '#10': 32.26,
}

export function ColumnCrossSection({
  bCm,
  hCm,
  coverCm = 4,
  bars,
  ductility = 'DMO',
  size = 260,
  label,
}: ColumnCrossSectionProps) {
  // Padding visual dentro del SVG
  const pad = 32
  const draw = size - 2 * pad
  // Escala: lado mayor de la sección mapea a `draw`
  const maxSide = Math.max(bCm, hCm)
  const scale = draw / maxSide
  const w = bCm * scale
  const h = hCm * scale
  const x0 = (size - w) / 2
  const y0 = (size - h) / 2
  const coverPx = coverCm * scale
  const stirrupBarPx = 0.953 * scale // #3 ~ 9.5 mm → 0.95 cm
  const stirrupInset = coverPx + stirrupBarPx / 2

  // Transformación de coord locales (centro de sección) → SVG
  const cx = x0 + w / 2
  const cy = y0 + h / 2
  const barXy = (xCm: number, yCm: number): [number, number] => [
    cx + xCm * scale,
    cy - yCm * scale, // y en SVG crece hacia abajo
  ]

  return (
    <div className="flex flex-col items-center gap-2">
      {label && (
        <div className="cc-label-mono text-[10px] text-cc-gray-500">{label}</div>
      )}
      <svg
        width={size}
        height={size}
        viewBox={`0 0 ${size} ${size}`}
        style={{ fontFamily: 'var(--font-mono)' }}
      >
        {/* Fondo concreto */}
        <rect
          x={x0}
          y={y0}
          width={w}
          height={h}
          fill="var(--cc-concrete, rgba(100,116,139,0.08))"
          stroke="currentColor"
          strokeWidth={1.5}
          className="text-cc-gray-700 dark:text-cc-gray-300"
          rx={2}
        />
        {/* Estribo */}
        <rect
          x={x0 + stirrupInset}
          y={y0 + stirrupInset}
          width={w - 2 * stirrupInset}
          height={h - 2 * stirrupInset}
          fill="none"
          stroke="#f59e0b"
          strokeWidth={Math.max(1.5, stirrupBarPx * 0.9)}
          rx={3}
          strokeDasharray={ductility === 'DES' ? undefined : '4 2'}
        />
        {/* Gancho del estribo (visual, esquina SW) */}
        <g
          stroke="#f59e0b"
          strokeWidth={Math.max(1.5, stirrupBarPx * 0.9)}
          fill="none"
        >
          {ductility === 'DES' ? (
            <path
              d={`M ${x0 + stirrupInset + 4} ${y0 + stirrupInset + 4}
                  l 10 10`}
            />
          ) : (
            <path
              d={`M ${x0 + stirrupInset + 4} ${y0 + stirrupInset}
                  l 8 0`}
            />
          )}
        </g>
        {/* Barras longitudinales */}
        {bars.map((b, i) => {
          const [bx, by] = barXy(b.x_cm, b.y_cm)
          const dbMm = BAR_DIAM_MM[b.bar] ?? 15.875
          const r = (dbMm / 10 / 2) * scale
          return (
            <g key={`${b.position_label}-${i}`}>
              <circle
                cx={bx}
                cy={by}
                r={Math.max(3, r)}
                fill="#0ea5e9"
                stroke="#0369a1"
                strokeWidth={1}
              />
            </g>
          )
        })}
        {/* Cota b (abajo) */}
        <g
          stroke="currentColor"
          className="text-cc-gray-500"
          strokeWidth={0.75}
          fill="none"
        >
          <line x1={x0} y1={size - pad / 2} x2={x0 + w} y2={size - pad / 2} />
          <line x1={x0} y1={size - pad / 2 - 3} x2={x0} y2={size - pad / 2 + 3} />
          <line
            x1={x0 + w}
            y1={size - pad / 2 - 3}
            x2={x0 + w}
            y2={size - pad / 2 + 3}
          />
        </g>
        <text
          x={size / 2}
          y={size - 4}
          textAnchor="middle"
          fontSize="10"
          fill="currentColor"
          className="text-cc-gray-600"
        >
          b = {bCm.toFixed(0)} cm
        </text>
        {/* Cota h (izquierda) */}
        <g
          stroke="currentColor"
          className="text-cc-gray-500"
          strokeWidth={0.75}
          fill="none"
        >
          <line x1={pad / 2} y1={y0} x2={pad / 2} y2={y0 + h} />
          <line x1={pad / 2 - 3} y1={y0} x2={pad / 2 + 3} y2={y0} />
          <line x1={pad / 2 - 3} y1={y0 + h} x2={pad / 2 + 3} y2={y0 + h} />
        </g>
        <text
          x={6}
          y={size / 2}
          textAnchor="middle"
          fontSize="10"
          fill="currentColor"
          className="text-cc-gray-600"
          transform={`rotate(-90 10 ${size / 2})`}
        >
          h = {hCm.toFixed(0)} cm
        </text>
      </svg>
      {/* Resumen armado */}
      <div className="cc-label-mono text-[10px] text-cc-gray-600 dark:text-cc-gray-400">
        {bars.length} barras {bars[0]?.bar ?? '#5'} · estribo #3 {ductility === 'DES' ? '(gancho 135°)' : '(gancho 90°)'}
      </div>
    </div>
  )
}
