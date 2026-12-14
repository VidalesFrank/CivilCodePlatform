import * as React from 'react'
import { cn } from '../lib/cn'
import { Label } from './Label'

export interface FormFieldProps {
  /** id del control; se usa para `htmlFor` y para enlazar ayuda y error. */
  id: string
  label: React.ReactNode
  /** Texto de ayuda bajo el control (se oculta si hay error). */
  hint?: React.ReactNode
  /** Mensaje de error. Si existe, el control queda `aria-invalid`. */
  error?: React.ReactNode
  required?: boolean
  /** Contenido a la derecha de la etiqueta (p. ej. "¿Olvidaste tu contraseña?"). */
  labelAside?: React.ReactNode
  className?: string
  /**
   * El control. Si es un único elemento React, FormField le inyecta `id`,
   * `aria-describedby`, `aria-invalid` y `required`.
   */
  children: React.ReactElement<Record<string, unknown>>
}

/**
 * Campo de formulario estándar: etiqueta + control + ayuda/error, con los
 * atributos ARIA conectados. Úsalo en todos los formularios para que se vean
 * y se comporten igual.
 */
export function FormField({
  id,
  label,
  hint,
  error,
  required,
  labelAside,
  className,
  children,
}: FormFieldProps) {
  const hintId = hint ? `${id}-hint` : undefined
  const errorId = error ? `${id}-error` : undefined
  const describedBy = [errorId ?? hintId].filter(Boolean).join(' ') || undefined

  const control = React.cloneElement(children, {
    id,
    'aria-describedby': describedBy,
    'aria-invalid': error ? true : undefined,
    required: required ?? children.props.required,
  })

  return (
    <div className={cn('space-y-1.5', className)}>
      <div className="flex items-center justify-between gap-2">
        <Label htmlFor={id} required={required}>
          {label}
        </Label>
        {labelAside}
      </div>
      {control}
      {error ? (
        <p
          id={errorId}
          role="alert"
          className="flex items-start gap-1.5 text-cc-danger-600 text-xs dark:text-cc-danger-500"
        >
          <svg
            aria-hidden="true"
            viewBox="0 0 16 16"
            className="mt-px size-3.5 shrink-0"
            fill="currentColor"
          >
            <path d="M8 1a7 7 0 100 14A7 7 0 008 1zm-.75 3.5h1.5v4.5h-1.5V4.5zm0 6h1.5V12h-1.5v-1.5z" />
          </svg>
          <span>{error}</span>
        </p>
      ) : hint ? (
        <p id={hintId} className="text-fg-muted text-xs">
          {hint}
        </p>
      ) : null}
    </div>
  )
}
