import type * as React from 'react'
import { cn } from '../lib/cn'

export type StatusTone = 'success' | 'warning' | 'danger' | 'info' | 'neutral'

const TONE: Record<StatusTone, string> = {
  success: 'bg-cc-success-500',
  warning: 'bg-cc-warn-500',
  danger: 'bg-cc-danger-500',
  info: 'bg-cc-info-500',
  neutral: 'bg-cc-neutral-500',
}

export interface StatusDotProps extends React.HTMLAttributes<HTMLSpanElement> {
  tone?: StatusTone
  /** Halo pulsante para estados en curso (diseño ejecutándose, importación…). */
  pulse?: boolean
  /** Texto accesible si el punto va sin etiqueta visible. */
  label?: string
}

/**
 * Semáforo: punto de color con los tonos semánticos de ADR-0008
 * (cumple · revisión · no cumple · informativo · sin diseñar).
 */
export function StatusDot({ tone = 'neutral', pulse, label, className, ...props }: StatusDotProps) {
  return (
    <span
      role={label ? 'img' : undefined}
      aria-label={label}
      aria-hidden={label ? undefined : true}
      className={cn('relative inline-flex size-2.5 shrink-0', className)}
      {...props}
    >
      {pulse && (
        <span className={cn('absolute inset-0 animate-ping rounded-full opacity-60', TONE[tone])} />
      )}
      <span className={cn('relative inline-flex size-full rounded-full', TONE[tone])} />
    </span>
  )
}
