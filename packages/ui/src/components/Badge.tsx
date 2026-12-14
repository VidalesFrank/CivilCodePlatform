import { type VariantProps, cva } from 'class-variance-authority'
import type * as React from 'react'
import { cn } from '../lib/cn'

const badgeVariants = cva(
  'inline-flex items-center gap-1 whitespace-nowrap rounded-full border px-2 py-0.5 font-medium text-[11px] leading-4',
  {
    variants: {
      variant: {
        neutral: 'border-line bg-surface-2 text-fg-secondary',
        info: 'border-cc-cyan-500/30 bg-cc-cyan-500/10 text-cc-cyan-700 dark:text-cc-cyan-300',
        success:
          'border-cc-success-500/30 bg-cc-success-500/10 text-cc-success-700 dark:text-cc-success-500',
        warning: 'border-cc-warn-500/35 bg-cc-warn-500/10 text-cc-warn-700 dark:text-cc-warn-500',
        danger:
          'border-cc-danger-500/30 bg-cc-danger-500/10 text-cc-danger-700 dark:text-cc-danger-500',
      },
    },
    defaultVariants: {
      variant: 'neutral',
    },
  },
)

export interface BadgeProps
  extends React.HTMLAttributes<HTMLSpanElement>,
    VariantProps<typeof badgeVariants> {}

export function Badge({ className, variant, ...props }: BadgeProps) {
  return <span className={cn(badgeVariants({ variant, className }))} {...props} />
}
