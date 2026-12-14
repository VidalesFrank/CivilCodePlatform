'use client'

import type {
  DesignRequirement,
  EvaluatedRequirement,
  RequirementKind,
  RequirementStatus,
  TypeReadiness,
} from '@/lib/api'
import { READINESS_META } from '@/lib/design-modules'
import {
  Badge,
  Button,
  Card,
  CardContent,
  CardHeader,
  CardTitle,
  Skeleton,
  StatusDot,
  type StatusTone,
} from '@civilcode/ui'

const KIND_LABEL: Record<RequirementKind, string> = {
  model_table: 'Modelo .e2k',
  results_table: 'Tabla de resultados ETABS',
  user_param: 'Dato del ingeniero',
  project_setting: 'Datos base del proyecto',
  manual_input: 'Formulario del módulo',
}

const STATUS_TEXT: Record<RequirementStatus, string> = {
  satisfied: 'Disponible',
  partial: 'Parcial',
  missing: 'Falta',
  input: 'Se digita',
}

function toneOf(r: EvaluatedRequirement): StatusTone {
  if (r.status === 'satisfied') return 'success'
  if (r.status === 'partial') return 'warning'
  if (r.status === 'input') return 'info'
  return r.required ? 'danger' : 'warning'
}

export interface RequirementsPanelProps {
  readiness: TypeReadiness | null
  /** Catálogo sin evaluar (si aún no hay semáforo). */
  catalog?: DesignRequirement[]
  loading?: boolean
  /** Aplica una sugerencia del API (p. ej. {gravity_combo: "1.2D+1.0L"}) a los parámetros. */
  onApplySuggestion?: (params: Record<string, string>) => void
  /** Texto extra bajo el título (p. ej. "Revisión 3 de Torre A"). */
  context?: React.ReactNode
  /** Requisitos de modelo/tablas que no aplican (entrada manual de un tipo con modelo). */
  hideModelRequirements?: boolean
}

/**
 * «Datos requeridos» (flujo §4): qué necesita el módulo, qué hay y cómo conseguir lo que falta
 * (tablas ETABS a exportar, datos base o datos del formulario).
 */
export function RequirementsPanel({
  readiness,
  catalog,
  loading,
  onApplySuggestion,
  context,
  hideModelRequirements,
}: RequirementsPanelProps) {
  const reqs: EvaluatedRequirement[] = (
    readiness?.requirements ??
    (catalog ?? []).map((r) => ({ ...r, status: 'input' as const, detail: '' }))
  ).filter(
    (r) => !hideModelRequirements || (r.kind !== 'model_table' && r.kind !== 'results_table'),
  )
  const meta = readiness && !hideModelRequirements ? READINESS_META[readiness.status] : null

  return (
    <Card>
      <CardHeader className="pb-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <CardTitle>Datos requeridos</CardTitle>
          <div className="flex items-center gap-2">
            {readiness && (
              <Badge variant="neutral" className="font-mono">
                {readiness.dissipation}
              </Badge>
            )}
            {meta && (
              <Badge variant={meta.badge}>
                <StatusDot tone={meta.tone} className="size-2" />
                {meta.label}
              </Badge>
            )}
          </div>
        </div>
        <p className="text-fg-muted text-sm">
          Lo que necesita este módulo y de dónde sale. Las tablas de ETABS se exportan a Excel y se
          suben como paquete de resultados de la revisión.
        </p>
        {context && <div className="text-fg-muted text-xs">{context}</div>}
      </CardHeader>
      <CardContent>
        {loading && !reqs.length ? (
          <div className="space-y-2">
            <Skeleton className="h-14 w-full" />
            <Skeleton className="h-14 w-full" />
          </div>
        ) : (
          <ul className="divide-y divide-line rounded-lg border border-line">
            {reqs.map((r) => (
              <RequirementRow key={r.id} req={r} onApplySuggestion={onApplySuggestion} />
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  )
}

function RequirementRow({
  req,
  onApplySuggestion,
}: {
  req: EvaluatedRequirement
  onApplySuggestion?: (params: Record<string, string>) => void
}) {
  const tone = toneOf(req)
  const open = req.status !== 'satisfied'
  return (
    <li className="px-3.5 py-3">
      <div className="flex items-start gap-3">
        <StatusDot tone={tone} className="mt-1.5" label={STATUS_TEXT[req.status]} />
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
            <span className="font-medium text-fg text-sm">{req.label}</span>
            <Badge variant={req.required ? 'info' : 'neutral'} className="text-[10px]">
              {req.required ? 'Obligatorio' : 'Opcional'}
            </Badge>
            <span className="cc-label-mono text-[9.5px]">{KIND_LABEL[req.kind] ?? req.kind}</span>
          </div>
          {req.etabs_tables.length > 0 && (
            <div className="mt-1.5 flex flex-wrap gap-1.5">
              {req.etabs_tables.map((t) => (
                <code
                  key={t}
                  className="rounded border border-line bg-surface-2 px-1.5 py-0.5 font-mono text-[11.5px] text-fg"
                >
                  {t}
                </code>
              ))}
            </div>
          )}
          {req.detail && (
            <p className="mt-1 text-fg-secondary text-xs">
              <span className="font-semibold">{STATUS_TEXT[req.status]}:</span> {req.detail}
            </p>
          )}
          {req.suggestion && onApplySuggestion && (
            <div className="mt-2">
              <Button
                size="xs"
                variant="outline"
                onClick={() => onApplySuggestion(req.suggestion ?? {})}
              >
                Usar la sugerencia ({Object.values(req.suggestion).join(', ')})
              </Button>
            </div>
          )}
          {req.how_to && (
            <details className="group mt-1.5" open={open && req.status === 'missing'}>
              <summary className="cursor-pointer select-none text-accent text-xs hover:underline">
                ¿Cómo obtenerlo?
              </summary>
              <p className="mt-1 text-fg-muted text-xs leading-relaxed">{req.how_to}</p>
            </details>
          )}
          {req.note && <p className="mt-1 text-fg-subtle text-xs italic">{req.note}</p>}
        </div>
      </div>
    </li>
  )
}
