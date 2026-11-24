'use client'

import type { ColumnStackPublic } from '@/lib/api'
import { useEffect, useMemo, useRef, useState } from 'react'

declare global {
  interface Window {
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    Plotly: any
  }
}

export interface ColumnPlanViewProps {
  stacks: ColumnStackPublic[]
  selectedIds: Set<string>
  onToggle: (stackId: string) => void
  height?: number
}

export function ColumnPlanView({
  stacks,
  selectedIds,
  onToggle,
  height = 420,
}: ColumnPlanViewProps) {
  const ref = useRef<HTMLDivElement>(null)
  const [plotlyReady, setPlotlyReady] = useState(false)
  const [hoveredId, setHoveredId] = useState<string | null>(null)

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

  const bbox = useMemo(() => {
    let xMin = Infinity
    let xMax = -Infinity
    let yMin = Infinity
    let yMax = -Infinity
    for (const st of stacks) {
      xMin = Math.min(xMin, st.xy[0])
      xMax = Math.max(xMax, st.xy[0])
      yMin = Math.min(yMin, st.xy[1])
      yMax = Math.max(yMax, st.xy[1])
    }
    if (!Number.isFinite(xMin)) return { xMin: 0, xMax: 10, yMin: 0, yMax: 10 }
    const pad = 2.5
    return { xMin: xMin - pad, xMax: xMax + pad, yMin: yMin - pad, yMax: yMax + pad }
  }, [stacks])

  // biome-ignore lint/correctness/useExhaustiveDependencies: render self-contained
  useEffect(() => {
    if (!plotlyReady || !ref.current) return
    const Plotly = window.Plotly

    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const traces: any[] = []

    // Punto por stack (todas)
    const xs: number[] = []
    const ys: number[] = []
    const colors: string[] = []
    const sizes: number[] = []
    const ids: string[] = []
    const tooltips: string[] = []
    for (const st of stacks) {
      xs.push(st.xy[0])
      ys.push(st.xy[1])
      const sel = selectedIds.has(st.id)
      const hovered = hoveredId === st.id
      colors.push(sel ? '#0ea5e9' : '#94a3b8')
      sizes.push(hovered ? 20 : sel ? 16 : 10)
      ids.push(st.id)
      tooltips.push(
        `<b>${st.id}</b><br>${st.n_stories} pisos · H = ${st.total_height_m.toFixed(2)} m<br>` +
        `${sel ? '✓ seleccionada' : 'click para seleccionar'}`,
      )
    }
    traces.push({
      type: 'scatter',
      mode: 'markers',
      x: xs,
      y: ys,
      marker: {
        size: sizes,
        color: colors,
        symbol: 'square',
        line: { color: '#ffffff', width: 1.5 },
      },
      customdata: ids,
      hovertemplate: tooltips.map((t) => `${t}<extra></extra>`),
      showlegend: false,
    })

    // Etiquetas de ID en las seleccionadas
    const lx: number[] = []
    const ly: number[] = []
    const lt: string[] = []
    for (const st of stacks) {
      if (!selectedIds.has(st.id) && hoveredId !== st.id) continue
      lx.push(st.xy[0])
      ly.push(st.xy[1])
      lt.push(st.id)
    }
    if (lx.length > 0) {
      traces.push({
        type: 'scatter',
        mode: 'text',
        x: lx,
        y: ly,
        text: lt,
        textposition: 'top center',
        textfont: { size: 10, color: '#0369a1', family: 'var(--font-mono)' },
        hoverinfo: 'skip',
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
        paper_bgcolor: 'rgba(0,0,0,0)',
        plot_bgcolor: 'rgba(0,0,0,0)',
        margin: { l: 40, r: 10, t: 10, b: 40 },
        xaxis: {
          title: { text: 'X (m)', font: { size: 10 } },
          range: [bbox.xMin, bbox.xMax],
          gridcolor: isDark ? 'rgba(148,163,184,0.12)' : 'rgba(100,116,139,0.15)',
          zerolinecolor: isDark ? 'rgba(34,211,238,0.35)' : 'rgba(14,165,233,0.4)',
          scaleanchor: 'y',
          scaleratio: 1,
          color: isDark ? '#94a3b8' : '#475569',
        },
        yaxis: {
          title: { text: 'Y (m)', font: { size: 10 } },
          range: [bbox.yMin, bbox.yMax],
          gridcolor: isDark ? 'rgba(148,163,184,0.12)' : 'rgba(100,116,139,0.15)',
          zerolinecolor: isDark ? 'rgba(34,211,238,0.35)' : 'rgba(14,165,233,0.4)',
          color: isDark ? '#94a3b8' : '#475569',
        },
        font: { size: 11 },
      },
      { responsive: true, displayModeBar: true, displaylogo: false },
    )

    const el = ref.current as unknown as {
      on?: (ev: string, h: (ev: unknown) => void) => void
      removeAllListeners?: (ev: string) => void
    }
    const clickHandler = (evt: unknown) => {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const pts = (evt as any)?.points
      if (!pts || !pts.length) return
      const id = pts[0].customdata as string | undefined
      if (id) onToggle(id)
    }
    const hoverHandler = (evt: unknown) => {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const pts = (evt as any)?.points
      if (!pts || !pts.length) return
      const id = pts[0].customdata as string | undefined
      if (id) setHoveredId(id)
    }
    const unhoverHandler = () => setHoveredId(null)
    el.on?.('plotly_click', clickHandler)
    el.on?.('plotly_hover', hoverHandler)
    el.on?.('plotly_unhover', unhoverHandler)
    return () => {
      el.removeAllListeners?.('plotly_click')
      el.removeAllListeners?.('plotly_hover')
      el.removeAllListeners?.('plotly_unhover')
    }
  }, [plotlyReady, stacks, selectedIds, hoveredId, bbox, onToggle])

  return (
    <div
      className="relative rounded-md border border-cc-gray-200 bg-white dark:border-cc-navy-700 dark:bg-cc-navy-900"
      style={{ height }}
    >
      {!plotlyReady && (
        <div className="absolute inset-0 flex items-center justify-center text-sm text-cc-gray-500">
          Cargando vista en planta…
        </div>
      )}
      <div ref={ref} style={{ width: '100%', height: '100%' }} />
    </div>
  )
}
