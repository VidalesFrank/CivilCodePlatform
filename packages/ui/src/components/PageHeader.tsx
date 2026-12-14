import type * as React from 'react'
import { cn } from '../lib/cn'

export interface PageHeaderProps {
  title: React.ReactNode
  description?: React.ReactNode
  /** Migas de pan (normalmente `<Breadcrumb />` de la app). */
  breadcrumb?: React.ReactNode
  /** Icono o avatar a la izquierda del título. */
  icon?: React.ReactNode
  /** Badges junto al título. */
  badges?: React.ReactNode
  /** Botones de acción a la derecha. */
  actions?: React.ReactNode
  /** Contenido extra bajo la descripción (metadatos, chips). */
  children?: React.ReactNode
  /** Ancho máximo del contenido; debe coincidir con el del cuerpo de la página. */
  width?: 'md' | 'lg' | 'xl'
  className?: string
}

const WIDTH = { md: 'max-w-5xl', lg: 'max-w-6xl', xl: 'max-w-7xl' } as const

/**
 * Cabecera estándar de página: banda con fondo de superficie, migas, título,
 * descripción y acciones. Todas las vistas internas deben usarla.
 */
export function PageHeader({
  title,
  description,
  breadcrumb,
  icon,
  badges,
  actions,
  children,
  width = 'lg',
  className,
}: PageHeaderProps) {
  return (
    <header className={cn('border-line border-b bg-surface', className)}>
      <div className={cn('mx-auto px-4 py-6 sm:px-6 sm:py-7 lg:px-8', WIDTH[width])}>
        {breadcrumb}
        <div
          className={cn(
            'flex flex-wrap items-start justify-between gap-4',
            breadcrumb ? 'mt-3' : undefined,
          )}
        >
          <div className="flex min-w-0 flex-1 items-start gap-4">
            {icon}
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-2">
                <h1 className="font-bold text-2xl text-fg tracking-tight sm:text-[28px]">
                  {title}
                </h1>
                {badges}
              </div>
              {description && (
                <p className="mt-1.5 max-w-2xl text-fg-muted text-sm leading-relaxed">
                  {description}
                </p>
              )}
              {children}
            </div>
          </div>
          {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
        </div>
      </div>
    </header>
  )
}

export interface PageBodyProps extends React.HTMLAttributes<HTMLDivElement> {
  width?: 'md' | 'lg' | 'xl'
}

/** Contenedor del cuerpo de página con el mismo ancho y padding que PageHeader. */
export function PageBody({ width = 'lg', className, ...props }: PageBodyProps) {
  return (
    <div
      className={cn('mx-auto space-y-6 px-4 py-6 sm:px-6 lg:px-8', WIDTH[width], className)}
      {...props}
    />
  )
}
