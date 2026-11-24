'use client'

import { useEffect, useRef, useState } from 'react'

declare global {
  interface Window {
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    Plotly: any
  }
}

export interface StirrupBand {
  kind: 'confined_bottom' | 'confined_top' | 'general'
  z_start_m: number
  z_end_m: number
  spacing_mm: number
  bar: string
  n_legs?: number
  hook_angle_deg?: number
}

export interface CommercialPiece {
  bar: string
  position_label: string
  z_start_m: number
  z_end_m: number
  piece_length_m: number
  splice_top: boolean
}

export interface ColumnStackElevationProps {
  stackId: string
  totalHeightM: number
  bCm: number
  hCm: number
  storyHeightsM: number[]
  storyLabels?: string[]
  continuousBar: string
  continuousCount: number
  stirrupBands: StirrupBand[]
  commercialPieces: CommercialPiece[]
  height?: number
}

export function ColumnStackElevation({
  stackId,
  totalHeightM,
  bCm,
  hCm,
  storyHeightsM,
  storyLabels,
  continuousBar,
  continuousCount,
  stirrupBands,
  commercialPieces,
  height = 520,
}: ColumnStackElevationProps) {
  const ref = useRef<HTMLDivElement>(null)
  const [plotlyReady, setPlotlyReady] = useState(false)

  useEffect(() => {
    if (typeof window === 'undefined') return
    if (window.Plotly) {
      setPlotlyReady(true)
      return
    }
    const script = document.createElement('script')
    script.src = 'https://cdn.plot.ly/plotly-2.35.2.min.js'
    script.onload = () => setPlotlyReady(true)
    document.head.appendChild(script)
  }, [])

  // biome-ignore lint/correctness/useExhaustiveDependencies: self-contained
  useEffect(() => {
    if (!plotlyReady || !ref.current) return
    const Plotly = window.Plotly

    // Escala horizontal: representar la sección con b_cm mapeado a ±b/2 en el eje X.
    // Convertimos cm a m para compatibilidad con eje Z.
    const bM = bCm / 100

    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const traces: any[] = []

    // Contorno de la columna (rectángulo lateral: ancho = b, alto = totalHeight)
    traces.push({
      type: 'scatter',
      mode: 'lines',
      x: [-bM / 2, bM / 2, bM / 2, -bM / 2, -bM / 2],
      y: [0, 0, totalHeightM, totalHeightM, 0],
      line: { color: '#475569', width: 2 },
      fill: 'toself',
      fillcolor: 'rgba(148,163,184,0.12)',
      hoverinfo: 'skip',
      showlegend: false,
    })

    // Líneas horizontales en cada losa (nivel)
    let zCursor = 0
    const levelZs: number[] = [0]
    for (const hs of storyHeightsM) {
      zCursor += hs
      levelZs.push(zCursor)
    }
    for (let i = 1; i < levelZs.length; i++) {
      traces.push({
        type: 'scatter',
        mode: 'lines',
        x: [-bM / 2 - 0.1, bM / 2 + 0.1],
        y: [levelZs[i], levelZs[i]],
        line: { color: '#64748b', width: 1, dash: 'dash' },
        hoverinfo: 'skip',
        showlegend: false,
      })
    }
    // Etiqueta de piso (centro)
    if (storyLabels) {
      const lx: number[] = []
      const ly: number[] = []
      const lt: string[] = []
      for (let i = 0; i < storyHeightsM.length; i++) {
        lx.push(-bM / 2 - 0.3)
        ly.push((levelZs[i] + levelZs[i + 1]) / 2)
        lt.push(storyLabels[i] ?? `L${i + 1}`)
      }
      traces.push({
        type: 'scatter',
        mode: 'text',
        x: lx,
        y: ly,
        text: lt,
        textposition: 'middle left',
        textfont: { size: 10, color: '#475569', family: 'var(--font-mono)' },
        hoverinfo: 'skip',
        showlegend: false,
      })
    }

    // Barras longitudinales (2 líneas laterales: representamos 2 caras visibles)
    // Para visualizar continuidad, dibujamos 2 líneas en el perímetro (left y right)
    const barOffset = bM / 2 - 0.03 // dentro del cover
    for (const side of [-1, 1]) {
      traces.push({
        type: 'scatter',
        mode: 'lines',
        x: [side * barOffset, side * barOffset],
        y: [0, totalHeightM],
        line: { color: '#dc2626', width: 2.5 },
        hoverinfo: 'skip',
        showlegend: false,
      })
    }
    // Empalmes visibles como pequeños segmentos superpuestos en los niveles
    for (let i = 1; i < levelZs.length - 1; i++) {
      const z = levelZs[i]
      // Ligeramente arriba y abajo del nivel representando traslapo
      for (const side of [-1, 1]) {
        traces.push({
          type: 'scatter',
          mode: 'lines',
          x: [side * (barOffset + 0.015), side * (barOffset + 0.015)],
          y: [z - 0.3, z + 0.3],
          line: { color: '#f59e0b', width: 2 },
          hoverinfo: 'text',
          hovertext: `Empalme a ${z.toFixed(2)} m (tercio central)`,
          showlegend: false,
        })
      }
    }

    // Estribos — representar cada banda como marcas horizontales a su spacing real
    for (const band of stirrupBands) {
      const sp = band.spacing_mm / 1000 // m
      const color =
        band.kind === 'general' ? '#94a3b8' : band.kind === 'confined_top' ? '#f59e0b' : '#f59e0b'
      const x1 = -bM / 2 + 0.015
      const x2 = bM / 2 - 0.015
      // Dibujar estribos como pequeños segmentos horizontales
      const ys: number[] = []
      for (let z = band.z_start_m; z <= band.z_end_m + 1e-6; z += sp) {
        ys.push(z)
      }
      if (ys.length === 0) continue
      const xx: number[] = []
      const yy: number[] = []
      for (const y of ys) {
        xx.push(x1, x2, NaN)
        yy.push(y, y, NaN)
      }
      traces.push({
        type: 'scatter',
        mode: 'lines',
        x: xx,
        y: yy,
        line: {
          color,
          width: band.kind === 'general' ? 0.5 : 1,
          dash: band.kind === 'general' ? 'dot' : 'solid',
        },
        hoverinfo: 'text',
        hovertext: `E${band.bar} @ ${band.spacing_mm.toFixed(0)}mm · ${band.kind}`,
        showlegend: false,
      })
    }

    const isDark =
      typeof document !== 'undefined' &&
      document.documentElement.getAttribute('data-theme') === 'dark'

    Plotly.react(
      ref.current,
      traces,
      {
        title: {
          text: `<b>${stackId}</b>  ·  ${continuousCount}${continuousBar} continuas  ·  H = ${totalHeightM.toFixed(2)} m`,
          font: { size: 12 },
          x: 0.5,
          xanchor: 'center',
        },
        paper_bgcolor: 'rgba(0,0,0,0)',
        plot_bgcolor: 'rgba(0,0,0,0)',
        margin: { l: 70, r: 40, t: 40, b: 40 },
        xaxis: {
          title: { text: 'x (m)', font: { size: 10 } },
          range: [-bM / 2 - 0.6, bM / 2 + 0.6],
          gridcolor: isDark ? 'rgba(148,163,184,0.08)' : 'rgba(100,116,139,0.1)',
          zeroline: false,
          color: isDark ? '#94a3b8' : '#475569',
        },
        yaxis: {
          title: { text: 'z (m)', font: { size: 10 } },
          range: [-0.5, totalHeightM + 0.5],
          gridcolor: isDark ? 'rgba(148,163,184,0.08)' : 'rgba(100,116,139,0.1)',
          zerolinecolor: isDark ? 'rgba(34,211,238,0.35)' : 'rgba(14,165,233,0.4)',
          color: isDark ? '#94a3b8' : '#475569',
        },
        font: { size: 11 },
      },
      { responsive: true, displayModeBar: true, displaylogo: false },
    )
  }, [plotlyReady, stackId, totalHeightM, bCm, hCm, storyHeightsM, storyLabels, continuousBar, continuousCount, stirrupBands, commercialPieces])

  return (
    <div
      className="relative rounded-md border border-cc-gray-200 bg-white dark:border-cc-navy-700 dark:bg-cc-navy-900"
      style={{ height }}
    >
      {!plotlyReady && (
        <div className="absolute inset-0 flex items-center justify-center text-sm text-cc-gray-500">
          Cargando alzado…
        </div>
      )}
      <div ref={ref} style={{ width: '100%', height: '100%' }} />
    </div>
  )
}
