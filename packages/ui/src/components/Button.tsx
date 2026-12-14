import { type VariantProps, cva } from 'class-variance-authority'
import * as React from 'react'
import { cn } from '../lib/cn'

/**
 * Estilos de botón de CivilCode. Exportados para poder aplicarlos también a
 * enlaces (`<Link className={buttonVariants({ variant: 'outline' })}>`), así un
 * "botón" que navega se ve idéntico a uno que ejecuta una acción.
 */
export const buttonVariants = cva(
  [
    'inline-flex shrink-0 select-none items-center justify-center gap-2 whitespace-nowrap rounded-lg font-semibold',
    'transition-[background-color,border-color,color,box-shadow,filter,transform] duration-150',
    'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cc-cyan-500 focus-visible:ring-offset-2 focus-visible:ring-offset-canvas',
    'disabled:pointer-events-none disabled:opacity-50 aria-disabled:pointer-events-none aria-disabled:opacity-50',
    '[&_svg]:shrink-0',
  ].join(' '),
  {
    variants: {
      variant: {
        /** Acción principal de la vista (una por pantalla). Degradado de marca. */
        primary:
          'border border-transparent bg-gradient-to-br from-cc-cyan-500 to-cc-blue-600 text-white shadow-[0_6px_18px_-8px_rgba(0,184,224,0.7)] hover:brightness-110 active:brightness-95',
        /** Acción secundaria con peso visual (sólido, sin degradado). */
        secondary:
          'border border-transparent bg-cc-blue-600 text-white hover:bg-cc-blue-700 dark:bg-cc-blue-600 dark:hover:bg-cc-blue-500',
        /** Acción neutra: cancelar, volver, filtros. */
        outline:
          'border border-line bg-surface text-fg hover:border-line-strong hover:bg-surface-2',
        /** Acción de baja jerarquía dentro de barras o tarjetas. */
        ghost:
          'border border-transparent bg-transparent text-fg-secondary hover:bg-hover hover:text-fg',
        /** Texto con aspecto de enlace. */
        link: 'h-auto border-0 bg-transparent px-0 text-accent underline-offset-4 hover:underline',
        danger:
          'border border-transparent bg-cc-danger-600 text-white hover:bg-cc-danger-700 focus-visible:ring-cc-danger-500',
        'danger-outline':
          'border border-cc-danger-500/40 bg-transparent text-cc-danger-600 hover:bg-cc-danger-500/10 focus-visible:ring-cc-danger-500 dark:text-cc-danger-500',
        success:
          'border border-transparent bg-cc-success-600 text-white hover:bg-cc-success-700 focus-visible:ring-cc-success-500',
        /** Botón translúcido para usar sobre los héroes oscuros. */
        'hero-ghost':
          'border border-white/25 bg-white/5 text-white hover:border-white/45 hover:bg-white/10 focus-visible:ring-offset-cc-navy-950',
      },
      size: {
        xs: 'h-7 px-2.5 text-xs [&_svg]:size-3.5',
        sm: 'h-8 px-3 text-xs [&_svg]:size-4',
        md: 'h-10 px-4 text-sm [&_svg]:size-4',
        lg: 'h-11 px-5 text-sm [&_svg]:size-4',
        icon: 'size-9 p-0 [&_svg]:size-4',
        'icon-sm': 'size-8 p-0 [&_svg]:size-4',
      },
    },
    defaultVariants: {
      variant: 'primary',
      size: 'md',
    },
  },
)

export interface ButtonProps
  extends React.ButtonHTMLAttributes<HTMLButtonElement>,
    VariantProps<typeof buttonVariants> {
  /** Muestra un spinner, deshabilita el botón y marca `aria-busy`. */
  loading?: boolean
  leadingIcon?: React.ReactNode
  trailingIcon?: React.ReactNode
}

export const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(
  (
    {
      className,
      variant,
      size,
      loading,
      disabled,
      leadingIcon,
      trailingIcon,
      children,
      type,
      ...props
    },
    ref,
  ) => {
    return (
      <button
        ref={ref}
        type={type ?? 'button'}
        disabled={disabled || loading}
        aria-busy={loading || undefined}
        className={cn(buttonVariants({ variant, size }), className)}
        {...props}
      >
        {loading ? <ButtonSpinner /> : leadingIcon}
        {children}
        {!loading && trailingIcon}
      </button>
    )
  },
)
Button.displayName = 'Button'

function ButtonSpinner() {
  return (
    <svg aria-hidden="true" className="animate-spin" viewBox="0 0 24 24" fill="none">
      <circle cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" className="opacity-25" />
      <path d="M4 12a8 8 0 018-8v4a4 4 0 00-4 4H4z" fill="currentColor" className="opacity-75" />
    </svg>
  )
}
