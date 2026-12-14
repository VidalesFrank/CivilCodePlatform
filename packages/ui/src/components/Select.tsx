import * as React from 'react'
import { cn } from '../lib/cn'
import { fieldBaseClass } from './Input'

const CHEVRON =
  "url(\"data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='10' height='6' viewBox='0 0 10 6' fill='none'%3E%3Cpath d='M1 1l4 4 4-4' stroke='%238593a8' stroke-width='1.5' stroke-linecap='round' stroke-linejoin='round'/%3E%3C/svg%3E\")"

export interface SelectProps extends React.SelectHTMLAttributes<HTMLSelectElement> {
  error?: boolean
  /** Tamaño del control. `sm` para barras de herramientas y tablas densas. */
  selectSize?: 'sm' | 'md'
}

export const Select = React.forwardRef<HTMLSelectElement, SelectProps>(
  ({ className, error, selectSize = 'md', style, children, ...props }, ref) => {
    return (
      <select
        ref={ref}
        aria-invalid={error || props['aria-invalid'] || undefined}
        className={cn(
          fieldBaseClass,
          'cursor-pointer appearance-none bg-[length:10px_6px] bg-[position:right_0.75rem_center] bg-no-repeat pr-8',
          selectSize === 'sm' ? 'h-8 pl-2.5 text-[13px]' : 'h-10 pl-3',
          className,
        )}
        style={{ backgroundImage: CHEVRON, ...style }}
        {...props}
      >
        {children}
      </select>
    )
  },
)
Select.displayName = 'Select'
