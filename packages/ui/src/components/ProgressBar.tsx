import type * as React from 'react'
import { cn } from '../lib/cn'
import type { StatusTone } from './StatusDot'

const FILL: Record<StatusTone | 'brand', string> = {
  brand: 'bg-gradient-to-r from-cc-cyan-500 to-cc-blue-600',
  success: 'bg-cc-success-500',
  warning: 'bg-cc-warn-500',
  danger: 'bg-cc-danger-500',
  info: 'bg-cc-info-500',
  neutral: 'bg-cc-neutral-500',
}

export interface ProgressSegment {
  value: number
  tone: StatusTone | 'brand'
  label?: string
}

export interface ProgressBarProps extends Omit<React.HTMLAttributes<HTMLDivElement>, 'children'> {
  /** 0–max. Se ignora si se pasan `segments`. */
  value?: number
  max?: number
  tone?: StatusTone | 'brand'
  /** Barra apilada (p. ej. ok / revisar / no cumple de un lote). */
  segments?: ProgressSegment[]
  /** Etiqueta accesible. */
  label?: string
  size?: 'sm' | 'md'
}

/** Barra de progreso (simple o por segmentos) con los tonos semánticos. */
export function ProgressBar({
  value = 0,
  max = 100,
  tone = 'brand',
  segments,
  label,
  size = 'md',
  className,
  ...props
}: ProgressBarProps) {
  const total = max > 0 ? max : 1
  const segs = segments ?? [{ value, tone }]
  const done = segs.reduce((a, s) => a + s.value, 0)
  return (
    // biome-ignore lint/a11y/useFocusableInteractive: una barra de progreso es de solo lectura
    <div
      role="progressbar"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={total}
      aria-valuenow={Math.min(done, total)}
      className={cn(
        'flex w-full overflow-hidden rounded-full bg-surface-2 ring-1 ring-line ring-inset',
        size === 'sm' ? 'h-1.5' : 'h-2.5',
        className,
      )}
      {...props}
    >
      {segs.map((s, i) =>
        s.value > 0 ? (
          <span
            // biome-ignore lint/suspicious/noArrayIndexKey: segmentos posicionales
            key={i}
            title={s.label}
            className={cn('h-full transition-[width] duration-300', FILL[s.tone])}
            style={{ width: `${Math.min(100, (s.value / total) * 100)}%` }}
          />
        ) : null,
      )}
    </div>
  )
}
