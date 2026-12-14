import * as React from 'react'
import { cn } from '../lib/cn'

/** Clases compartidas por Input, Select y Textarea: misma altura, borde, foco y estado de error. */
export const fieldBaseClass = [
  'w-full rounded-lg border bg-surface text-sm text-fg shadow-xs placeholder:text-fg-subtle',
  'transition-[border-color,box-shadow] duration-150',
  'hover:border-line-strong',
  'focus-visible:border-cc-cyan-500 focus-visible:outline-none focus-visible:ring-3 focus-visible:ring-cc-cyan-500/20',
  'disabled:cursor-not-allowed disabled:bg-surface-2 disabled:opacity-60',
  'aria-invalid:border-cc-danger-500 aria-invalid:focus-visible:ring-cc-danger-500/20',
].join(' ')

export interface InputProps extends React.InputHTMLAttributes<HTMLInputElement> {
  /** Marca el campo como inválido (borde rojo + `aria-invalid`). */
  error?: boolean
  /** Tamaño del control. `sm` para barras de herramientas y tablas densas. */
  inputSize?: 'sm' | 'md'
}

export const Input = React.forwardRef<HTMLInputElement, InputProps>(
  ({ className, error, inputSize = 'md', type = 'text', ...props }, ref) => {
    return (
      <input
        ref={ref}
        type={type}
        aria-invalid={error || props['aria-invalid'] || undefined}
        className={cn(
          fieldBaseClass,
          inputSize === 'sm' ? 'h-8 px-2.5 text-[13px]' : 'h-10 px-3',
          'file:border-0 file:bg-transparent file:font-medium file:text-sm',
          className,
        )}
        {...props}
      />
    )
  },
)
Input.displayName = 'Input'

export interface TextareaProps extends React.TextareaHTMLAttributes<HTMLTextAreaElement> {
  error?: boolean
}

export const Textarea = React.forwardRef<HTMLTextAreaElement, TextareaProps>(
  ({ className, error, rows = 3, ...props }, ref) => (
    <textarea
      ref={ref}
      rows={rows}
      aria-invalid={error || props['aria-invalid'] || undefined}
      className={cn(fieldBaseClass, 'min-h-[80px] px-3 py-2 leading-relaxed', className)}
      {...props}
    />
  ),
)
Textarea.displayName = 'Textarea'
