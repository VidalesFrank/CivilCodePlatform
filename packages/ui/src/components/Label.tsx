import * as React from 'react'
import { cn } from '../lib/cn'

export interface LabelProps extends React.LabelHTMLAttributes<HTMLLabelElement> {
  /** Añade un asterisco visual (el `required` real va en el control). */
  required?: boolean
}

export const Label = React.forwardRef<HTMLLabelElement, LabelProps>(
  ({ className, required, children, ...props }, ref) => (
    // biome-ignore lint/a11y/noLabelWithoutControl: el `htmlFor` llega por props
    <label
      ref={ref}
      className={cn(
        'font-medium text-fg-secondary text-sm leading-none',
        'peer-disabled:cursor-not-allowed peer-disabled:opacity-70',
        className,
      )}
      {...props}
    >
      {children}
      {required && (
        <span aria-hidden="true" className="ml-0.5 text-cc-danger-500">
          *
        </span>
      )}
    </label>
  ),
)
Label.displayName = 'Label'
