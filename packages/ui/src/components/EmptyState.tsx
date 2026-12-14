import type * as React from 'react'
import { cn } from '../lib/cn'

export interface EmptyStateProps {
  icon?: React.ReactNode
  title: React.ReactNode
  description?: React.ReactNode
  /** Botón(es) de acción. */
  action?: React.ReactNode
  /** `sm` para estados vacíos dentro de tarjetas o paneles. */
  size?: 'sm' | 'md'
  className?: string
}

/** Estado vacío estándar: icono + título + descripción + acción. */
export function EmptyState({
  icon,
  title,
  description,
  action,
  size = 'md',
  className,
}: EmptyStateProps) {
  return (
    <div
      className={cn(
        'flex flex-col items-center rounded-xl border border-line-strong border-dashed bg-surface-2/60 text-center',
        size === 'sm' ? 'px-4 py-8' : 'px-6 py-14',
        className,
      )}
    >
      {icon && (
        <span
          className={cn(
            'mb-4 inline-flex items-center justify-center rounded-xl bg-gradient-to-br from-cc-cyan-500 to-cc-blue-600 text-white shadow-[0_10px_24px_-12px_rgba(0,184,224,0.7)]',
            size === 'sm' ? 'size-10 [&_svg]:size-5' : 'size-14 [&_svg]:size-6',
          )}
        >
          {icon}
        </span>
      )}
      <h3 className={cn('font-semibold text-fg', size === 'sm' ? 'text-sm' : 'text-base')}>
        {title}
      </h3>
      {description && (
        <p className="mx-auto mt-1.5 max-w-md text-fg-muted text-sm leading-relaxed">
          {description}
        </p>
      )}
      {action && <div className="mt-5 flex flex-wrap justify-center gap-2">{action}</div>}
    </div>
  )
}
