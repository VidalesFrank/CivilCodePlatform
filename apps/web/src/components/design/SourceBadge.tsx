'use client'

import type { Fuente } from '@/lib/api'
import { FUENTE_BADGE, origenLabel } from '@/lib/design-modules'
import { Badge, Tooltip } from '@civilcode/ui'

/** Fuente de un dato base: usuario · municipio · tabla · por defecto · sin definir. */
export function SourceBadge({ fuente, nota }: { fuente: Fuente; nota?: string | null }) {
  const meta = FUENTE_BADGE[fuente] ?? { label: fuente, variant: 'neutral' as const }
  const badge = (
    <Badge variant={meta.variant} className="font-mono text-[10px]">
      {meta.label}
    </Badge>
  )
  return nota ? <Tooltip content={nota}>{badge}</Tooltip> : badge
}

/** Marca de campo heredado de los datos base del proyecto (settings_snapshot.origen). */
export function InheritedBadge({ origen }: { origen: string }) {
  return (
    <Tooltip content={origenLabel(origen)}>
      <Badge variant="info" className="font-mono text-[10px]">
        heredado
      </Badge>
    </Tooltip>
  )
}
