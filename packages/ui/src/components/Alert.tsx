import { type VariantProps, cva } from 'class-variance-authority'
import type * as React from 'react'
import { cn } from '../lib/cn'

const alertVariants = cva(
  'flex items-start gap-2.5 rounded-lg border px-3.5 py-2.5 text-sm leading-snug',
  {
    variants: {
      variant: {
        info: 'border-cc-cyan-500/30 bg-cc-cyan-500/8 text-cc-cyan-700 dark:text-cc-cyan-300',
        success:
          'border-cc-success-500/30 bg-cc-success-500/8 text-cc-success-700 dark:text-cc-success-500',
        warning: 'border-cc-warn-500/35 bg-cc-warn-500/10 text-cc-warn-700 dark:text-cc-warn-500',
        danger:
          'border-cc-danger-500/30 bg-cc-danger-500/8 text-cc-danger-700 dark:text-cc-danger-500',
      },
    },
    defaultVariants: { variant: 'info' },
  },
)

const ICON_PATH: Record<NonNullable<AlertProps['variant']>, string> = {
  info: 'M8 1a7 7 0 100 14A7 7 0 008 1zm-.75 3h1.5v1.5h-1.5V4zm0 3h1.5v5h-1.5V7z',
  success:
    'M8 1a7 7 0 100 14A7 7 0 008 1zm3.28 5.03l-4 4a.75.75 0 01-1.06 0l-2-2 1.06-1.06L6.75 8.44l3.47-3.47 1.06 1.06z',
  warning:
    'M8.87 1.5a1 1 0 00-1.74 0L.6 13a1 1 0 00.87 1.5h13.06A1 1 0 0015.4 13L8.87 1.5zM7.25 5.5h1.5v4h-1.5v-4zm0 5.5h1.5v1.5h-1.5V11z',
  danger: 'M8 1a7 7 0 100 14A7 7 0 008 1zm-.75 3.5h1.5v4.5h-1.5V4.5zm0 6h1.5V12h-1.5v-1.5z',
}

export interface AlertProps
  extends Omit<React.HTMLAttributes<HTMLDivElement>, 'title'>,
    VariantProps<typeof alertVariants> {
  title?: React.ReactNode
  /** Acción opcional a la derecha (p. ej. botón "Reintentar"). */
  action?: React.ReactNode
}

/**
 * Mensaje en línea (error de servidor, advertencia de diseño, nota informativa).
 * Los errores se anuncian a lectores de pantalla (`role="alert"`).
 */
export function Alert({ className, variant, title, action, children, ...props }: AlertProps) {
  const v = variant ?? 'info'
  return (
    <div
      role={v === 'danger' ? 'alert' : 'status'}
      className={cn(alertVariants({ variant: v }), className)}
      {...props}
    >
      <svg
        aria-hidden="true"
        viewBox="0 0 16 16"
        fill="currentColor"
        className="mt-0.5 size-4 shrink-0"
      >
        <path fillRule="evenodd" d={ICON_PATH[v]} />
      </svg>
      <div className="min-w-0 flex-1">
        {title && <p className="font-semibold">{title}</p>}
        {children && <div className={cn(title && 'mt-0.5 opacity-90')}>{children}</div>}
      </div>
      {action && <div className="shrink-0">{action}</div>}
    </div>
  )
}
