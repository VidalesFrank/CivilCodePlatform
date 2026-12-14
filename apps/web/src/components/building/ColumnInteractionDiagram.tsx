'use client'

import { useMemo } from 'react'

/**
 * Diagrama de interacción P-M simplificado (uniaxial) para columnas.
 *
 * - Grafica la curva de capacidad φPn vs φMn con 5 puntos clave:
 *   1. Compresión pura (M=0, P=φPn_max)
 *   2. Entre φPn_max y balanceada
 *   3. Balanceada aprox (interpolación ~0.5·φPn_max, φMn_max)
 *   4. Flexión pura (M=φMn_vigas, P=0)
 *   5. Tracción pura (M=0, P=-fy·Ast·φ_tens)
 * - Plotea el punto de demanda (Mu, Pu) con un marcador rojo si fuera de la
 *   envolvente, verde si dentro.
 * - Dos ejes (Mx y My) se grafican en subplots separados.
 */

export interface ColumnInteractionDiagramProps {
  phiPnMaxKN: number
  phiMnxKNm: number
  phiMnyKNm: number
  puKN: number
  muxKNm: number
  muyKNm: number
  asTotalCm2?: number
  fyMpa?: number
  size?: number
  axis?: 'x' | 'y' | 'both'
}

interface Pt {
  m: number
  p: number
}

function buildCurve(phiPnMaxKN: number, phiMnKNm: number, phiTnKN: number): Pt[] {
  // 5 puntos clave de la curva de interacción simplificada
  // Punto 1: compresión pura
  const p1: Pt = { m: 0, p: phiPnMaxKN }
  // Punto 2: transición alta compresión (~0.8·phiPn_max, pequeño M)
  const p2: Pt = { m: 0.45 * phiMnKNm, p: 0.8 * phiPnMaxKN }
  // Punto 3: balanceada (aprox)
  const p3: Pt = { m: phiMnKNm * 1.15, p: 0.4 * phiPnMaxKN }
  // Punto 4: flexión pura (M=phiMn, P=0)
  const p4: Pt = { m: phiMnKNm, p: 0 }
  // Punto 5: tracción pura
  const p5: Pt = { m: 0, p: -phiTnKN }
  return [p1, p2, p3, p4, p5]
}

function Subplot({
  title,
  phiPnMax,
  phiMn,
  phiTn,
  mu,
  pu,
  size,
}: {
  title: string
  phiPnMax: number
  phiMn: number
  phiTn: number
  mu: number
  pu: number
  size: number
}) {
  const padL = 55
  const padR = 18
  const padT = 32
  const padB = 38
  const w = size
  const h = size

  // Dominio
  const mMax = Math.max(phiMn * 1.3, Math.abs(mu) * 1.15, 1)
  const pMax = Math.max(phiPnMax * 1.1, pu * 1.1, 1)
  const pMin = Math.min(-phiTn * 1.1, -10)

  const curve = useMemo(() => buildCurve(phiPnMax, phiMn, phiTn), [phiPnMax, phiMn, phiTn])

  const sx = (m: number) => padL + (m / mMax) * (w - padL - padR)
  const sy = (p: number) => {
    // Mapea pMin..pMax → h-padB..padT (invertido)
    const t = (p - pMin) / (pMax - pMin)
    return h - padB - t * (h - padT - padB)
  }

  // Path de la curva: smooth con línea entre puntos (Bezier suave quadratica)
  const curvePath = curve
    .map((pt, i) => {
      const x = sx(pt.m)
      const y = sy(pt.p)
      if (i === 0) return `M ${x} ${y}`
      // control point suave: punto medio
      const prev = curve[i - 1]
      const cx = (sx(prev.m) + x) / 2
      const cy = (sy(prev.p) + y) / 2
      return `Q ${cx} ${cy}, ${x} ${y}`
    })
    .join(' ')

  // Verificar si el punto de demanda está dentro de la curva (aproximación linear)
  // Para cada segmento, chequear si demanda está "a la izquierda" (interior)
  const demandInside = useMemo(() => {
    if (pu > phiPnMax) return false
    if (pu < -phiTn) return false
    // Interpolación linear: para pu dado, encontrar el m_max de la curva
    for (let i = 0; i < curve.length - 1; i++) {
      const a = curve[i]
      const b = curve[i + 1]
      const [pMin_seg, pMax_seg] = [Math.min(a.p, b.p), Math.max(a.p, b.p)]
      if (pu >= pMin_seg && pu <= pMax_seg) {
        const t = (pu - a.p) / (b.p - a.p || 1e-9)
        const mInt = a.m + t * (b.m - a.m)
        return mu <= mInt
      }
    }
    return false
  }, [pu, mu, phiPnMax, phiTn, curve])

  const demandColor = demandInside ? '#10b981' : '#ef4444'

  // Ticks
  const pTicks: number[] = []
  for (let v = 0; v <= pMax; v += pMax / 4) pTicks.push(v)
  if (pMin < 0) {
    for (let v = -pMax / 4; v >= pMin; v -= pMax / 4) pTicks.push(v)
  }
  const mTicks: number[] = []
  for (let v = 0; v <= mMax; v += mMax / 4) mTicks.push(v)

  return (
    <svg
      role="img"
      aria-label="Diagrama de interacción P-M"
      width={w}
      height={h}
      viewBox={`0 0 ${w} ${h}`}
      style={{ fontFamily: 'var(--font-mono)' }}
    >
      {/* Título */}
      <text
        x={w / 2}
        y={18}
        textAnchor="middle"
        fontSize="11"
        fontWeight="600"
        fill="currentColor"
        className="text-fg-secondary"
      >
        {title}
      </text>

      {/* Grid vertical */}
      {pTicks.map((pt) => (
        <g key={`py-${pt}`}>
          <line
            x1={padL}
            x2={w - padR}
            y1={sy(pt)}
            y2={sy(pt)}
            stroke="currentColor"
            className="text-line"
            strokeWidth={0.5}
            strokeDasharray={pt === 0 ? undefined : '2 2'}
          />
          <text
            x={padL - 6}
            y={sy(pt) + 3}
            textAnchor="end"
            fontSize="9"
            fill="currentColor"
            className="text-fg-muted"
          >
            {pt.toFixed(0)}
          </text>
        </g>
      ))}
      {mTicks.map((mt) => (
        <g key={`mt-${mt}`}>
          <line
            x1={sx(mt)}
            x2={sx(mt)}
            y1={padT}
            y2={h - padB}
            stroke="currentColor"
            className="text-line"
            strokeWidth={0.5}
            strokeDasharray={mt === 0 ? undefined : '2 2'}
          />
          <text
            x={sx(mt)}
            y={h - padB + 14}
            textAnchor="middle"
            fontSize="9"
            fill="currentColor"
            className="text-fg-muted"
          >
            {mt.toFixed(0)}
          </text>
        </g>
      ))}

      {/* Área capacidad (fill) */}
      <path
        d={`${curvePath} L ${sx(0)} ${sy(-phiTn)} Z`}
        fill="url(#pm-gradient)"
        fillOpacity={0.15}
      />
      <defs>
        <linearGradient id="pm-gradient" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor="#0ea5e9" />
          <stop offset="100%" stopColor="#6366f1" />
        </linearGradient>
      </defs>

      {/* Curva de capacidad */}
      <path d={curvePath} stroke="#0ea5e9" strokeWidth={2} fill="none" />

      {/* Puntos clave */}
      {curve.map((pt, i) => (
        // biome-ignore lint/suspicious/noArrayIndexKey: puntos de una curva estática, pueden repetirse
        <circle key={i} cx={sx(pt.m)} cy={sy(pt.p)} r={2.5} fill="#0369a1" />
      ))}

      {/* Punto demanda */}
      <g>
        <line
          x1={sx(mu)}
          y1={sy(pu)}
          x2={padL}
          y2={sy(pu)}
          stroke={demandColor}
          strokeWidth={0.7}
          strokeDasharray="3 2"
        />
        <line
          x1={sx(mu)}
          y1={sy(pu)}
          x2={sx(mu)}
          y2={h - padB}
          stroke={demandColor}
          strokeWidth={0.7}
          strokeDasharray="3 2"
        />
        <circle cx={sx(mu)} cy={sy(pu)} r={5} fill={demandColor} />
        <circle
          cx={sx(mu)}
          cy={sy(pu)}
          r={9}
          fill="none"
          stroke={demandColor}
          strokeWidth={1}
          strokeOpacity={0.3}
        />
      </g>

      {/* Ejes labels */}
      <text
        x={w - padR}
        y={h - padB + 28}
        textAnchor="end"
        fontSize="9"
        fill="currentColor"
        className="cc-label-mono text-fg-muted"
      >
        M (kN·m)
      </text>
      <text
        x={padL - 48}
        y={padT - 5}
        fontSize="9"
        fill="currentColor"
        className="cc-label-mono text-fg-muted"
      >
        P (kN)
      </text>

      {/* Chip demanda */}
      <g transform={`translate(${w - padR - 118}, ${padT - 2})`}>
        <rect
          width={110}
          height={18}
          rx={4}
          fill={demandInside ? 'rgba(16,185,129,0.1)' : 'rgba(239,68,68,0.1)'}
          stroke={demandColor}
          strokeWidth={0.75}
        />
        <text x={6} y={13} fontSize="10" fill={demandColor} fontWeight="600">
          {demandInside ? '✓ dentro' : '✗ fuera'} ({mu.toFixed(0)}, {pu.toFixed(0)})
        </text>
      </g>
    </svg>
  )
}

export function ColumnInteractionDiagram({
  phiPnMaxKN,
  phiMnxKNm,
  phiMnyKNm,
  puKN,
  muxKNm,
  muyKNm,
  asTotalCm2 = 0,
  fyMpa = 420,
  size = 320,
  axis = 'both',
}: ColumnInteractionDiagramProps) {
  const phiTnKN = (0.9 * fyMpa * asTotalCm2 * 100) / 1000 // φ·As·fy en kN (simplificado)

  if (axis === 'x') {
    return (
      <Subplot
        title="Interacción P-Mx (eje mayor)"
        phiPnMax={phiPnMaxKN}
        phiMn={phiMnxKNm}
        phiTn={phiTnKN}
        mu={muxKNm}
        pu={puKN}
        size={size}
      />
    )
  }
  if (axis === 'y') {
    return (
      <Subplot
        title="Interacción P-My (eje menor)"
        phiPnMax={phiPnMaxKN}
        phiMn={phiMnyKNm}
        phiTn={phiTnKN}
        mu={muyKNm}
        pu={puKN}
        size={size}
      />
    )
  }
  return (
    <div className="flex flex-wrap items-center justify-center gap-4">
      <Subplot
        title="Interacción P-Mx"
        phiPnMax={phiPnMaxKN}
        phiMn={phiMnxKNm}
        phiTn={phiTnKN}
        mu={muxKNm}
        pu={puKN}
        size={size}
      />
      <Subplot
        title="Interacción P-My"
        phiPnMax={phiPnMaxKN}
        phiMn={phiMnyKNm}
        phiTn={phiTnKN}
        mu={muyKNm}
        pu={puKN}
        size={size}
      />
    </div>
  )
}
