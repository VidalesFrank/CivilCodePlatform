'use client'

import {
  type ElementDesignSummary,
  apiErrorMessage,
  elementDesigns as designsApi,
} from '@/lib/api'
import { MODULES, MODULE_GROUPS, moduleLabel } from '@/lib/design-modules'
import {
  Alert,
  Badge,
  Button,
  Card,
  FormField,
  Select,
  Skeleton,
  StatusDot,
  type StatusTone,
  useToast,
} from '@civilcode/ui'
import Link from 'next/link'
import { useCallback, useEffect, useMemo, useState } from 'react'
import { revisionStatusText, useProjectRevisions } from './useProjectRevisions'

interface Counts {
  total: number
  ok: number
  warn: number
  fail: number
  busy: number
}

/**
 * Panel «Revisión» del proyecto (mode="check" en element_designs).
 *
 * El flujo de revisión captura el refuerzo + geometría as-built leído de planos y lo
 * verifica contra las demandas de ETABS. Todo el pipeline backend ya existe (worker ejecuta
 * `module.check()` cuando llega `provided_reinforcement`); aquí sólo listamos y enlazamos.
 *
 * TODO F4b: formulario estructurado por tipo (geometría + barras + estribos + tags) con
 * live SVG de la sección. Por ahora el enlace lleva a la página del módulo de diseño con
 * un marcador `mode=check` que habilita campos de refuerzo as-built.
 */
export function RevisionHub({
  projectId,
  onGoTo,
}: {
  projectId: string
  onGoTo?: (tab: 'model' | 'base' | 'design') => void
}) {
  const { toast } = useToast()
  const { options, defaultRevisionId, loading: revLoading } = useProjectRevisions(projectId)
  const [revId, setRevId] = useState<string | null>(null)
  const effectiveRev = revId ?? defaultRevisionId
  const revOpt = options.find((o) => o.revision.id === effectiveRev) ?? null

  const [reviews, setReviews] = useState<ElementDesignSummary[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [downloading, setDownloading] = useState<'all' | 'failing' | null>(null)

  const loadReviews = useCallback(async () => {
    try {
      const filters: { mode: 'check'; limit: number; building_revision_id?: string } = {
        mode: 'check',
        limit: 500,
      }
      if (effectiveRev) filters.building_revision_id = effectiveRev
      const list = await designsApi.list(projectId, filters)
      setReviews(list)
      setError(null)
    } catch (e) {
      setError(apiErrorMessage(e))
    }
  }, [projectId, effectiveRev])

  useEffect(() => {
    if (revLoading) return
    setLoading(true)
    loadReviews().finally(() => setLoading(false))
  }, [revLoading, loadReviews])

  const countsByType = useMemo(() => {
    const c: Record<string, Counts> = {}
    for (const r of reviews) {
      const x = c[r.element_type] ?? { total: 0, ok: 0, warn: 0, fail: 0, busy: 0 }
      x.total++
      if (r.status === 'ok') x.ok++
      else if (r.status === 'warn') x.warn++
      else if (r.status === 'fail' || r.status === 'error') x.fail++
      else x.busy++
      c[r.element_type] = x
    }
    return c
  }, [reviews])

  const recent = useMemo(() => reviews.slice(0, 10), [reviews])
  const nFinal = reviews.filter((r) => r.status === 'ok' || r.status === 'warn' || r.status === 'fail').length
  const nFailing = reviews.filter((r) => r.status === 'warn' || r.status === 'fail' || r.status === 'error').length

  async function downloadConsolidated(onlyFailing: boolean) {
    setDownloading(onlyFailing ? 'failing' : 'all')
    try {
      await designsApi.downloadProjectRevisionsReport(projectId, {
        onlyFailing,
        buildingRevisionId: effectiveRev ?? undefined,
      })
      toast({ title: 'Memoria descargada', variant: 'success' })
    } catch (e) {
      toast({
        title: 'No se pudo descargar la memoria',
        description: apiErrorMessage(e),
        variant: 'danger',
      })
    } finally {
      setDownloading(null)
    }
  }

  const revQ = effectiveRev ? `?rev=${effectiveRev}` : ''

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="font-semibold text-fg text-lg tracking-tight">Revisión estructural</h2>
          <p className="max-w-2xl text-fg-muted text-sm">
            Cargue el refuerzo y la geometría leídos del plano as-built. El motor calcula la
            capacidad y la cruza con las demandas de ETABS; si cumple, verde. El flujo normativo
            es el mismo que en diseño, pero quien propone el refuerzo es usted.
          </p>
        </div>
        <div className="flex flex-wrap items-end gap-2">
          {options.length > 0 && (
            <FormField id="rev-hub-rev" label="Revisión del modelo" className="min-w-[16rem]">
              <Select
                selectSize="sm"
                value={effectiveRev ?? ''}
                onChange={(e) => setRevId(e.target.value)}
              >
                {options.map((o) => (
                  <option key={o.revision.id} value={o.revision.id}>
                    {o.label} — {revisionStatusText(o.revision.status)}
                  </option>
                ))}
              </Select>
            </FormField>
          )}
          <Button
            size="sm"
            variant="outline"
            disabled={nFinal === 0}
            loading={downloading === 'all'}
            onClick={() => void downloadConsolidated(false)}
          >
            Memoria del proyecto ({nFinal})
          </Button>
          <Button
            size="sm"
            variant="outline"
            disabled={nFailing === 0}
            loading={downloading === 'failing'}
            onClick={() => void downloadConsolidated(true)}
          >
            Solo las que no cumplen ({nFailing})
          </Button>
        </div>
      </div>

      {error && <Alert variant="danger">{error}</Alert>}

      <Alert variant="info" title="Captura estructurada disponible">
        Elige un módulo y entra a su workspace de revisión: ahí capturas geometría + refuerzo
        as-built + tags de trazabilidad (confianza, fuente, plano), el motor corre{' '}
        <code>module.check()</code> y cruza con las demandas de ETABS. SVG en vivo de la sección
        llega en el próximo hito.
      </Alert>

      {!revLoading && options.length === 0 && (
        <Alert
          variant="info"
          title="Sin modelo importado"
          action={
            onGoTo ? (
              <button
                type="button"
                onClick={() => onGoTo('model')}
                className="cc-link text-sm font-medium"
              >
                Importar .e2k
              </button>
            ) : undefined
          }
        >
          Importe el modelo para cruzar las demandas con el refuerzo as-built.
        </Alert>
      )}

      {revOpt && revOpt.revision.status !== 'imported' && (
        <Alert variant="info">
          La revisión está {revisionStatusText(revOpt.revision.status)}; los módulos desde el modelo
          se habilitan cuando termine de importarse.
        </Alert>
      )}

      {/* Tarjetas por tipo con contador de revisiones (todos los módulos registrados) */}
      {loading ? (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {[0, 1, 2, 3, 4, 5].map((i) => (
            <Skeleton key={i} className="h-36" />
          ))}
        </div>
      ) : (
        <div className="space-y-6">
          {MODULE_GROUPS.map((g) => {
            const modulesInGroup = MODULES.filter((m) => m.group === g.id)
            if (modulesInGroup.length === 0) return null
            return (
              <section key={g.id}>
                <div className="mb-2.5 flex flex-wrap items-baseline gap-x-3">
                  <h3 className="font-semibold text-fg text-sm">{g.label}</h3>
                  <p className="text-fg-muted text-xs">{g.description}</p>
                </div>
                <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                  {modulesInGroup.map((m) => (
                    <RevisionModuleCard
                      key={m.type}
                      type={m.type}
                      label={m.label}
                      counts={countsByType[m.type]}
                      href={`/projects/${projectId}/revision/${m.type}${revQ}`}
                    />
                  ))}
                </div>
              </section>
            )
          })}
        </div>
      )}

      {/* Lista reciente */}
      {recent.length > 0 && (
        <section>
          <h3 className="mb-2 font-semibold text-fg text-sm">Revisiones recientes</h3>
          <Card className="divide-y divide-line">
            {recent.map((r) => (
              <RecentRow key={r.id} row={r} />
            ))}
          </Card>
        </section>
      )}
    </div>
  )
}

function statusTone(s: ElementDesignSummary['status']): StatusTone {
  if (s === 'ok') return 'success'
  if (s === 'warn') return 'warning'
  if (s === 'fail' || s === 'error') return 'danger'
  return 'neutral'
}

function confianzaBadge(c: ElementDesignSummary['confianza']) {
  if (!c) return null
  const map: Record<string, 'success' | 'info' | 'warning'> = {
    alta: 'success',
    normal: 'info',
    baja: 'warning',
  }
  return (
    <Badge variant={map[c] ?? 'neutral'} className="shrink-0">
      Confianza {c}
    </Badge>
  )
}

function RevisionModuleCard({
  type,
  label,
  counts,
  href,
}: {
  type: string
  label: string
  counts: Counts | undefined
  href: string
}) {
  const total = counts?.total ?? 0
  return (
    <Card interactive className="flex flex-col">
      <Link
        href={href}
        className="flex flex-1 flex-col gap-2 rounded-xl p-4 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cc-cyan-500"
      >
        <div className="flex items-center justify-between">
          <p className="font-semibold text-fg">{label}</p>
          <Badge variant="neutral" className="shrink-0 font-mono text-[11px]">
            {type}
          </Badge>
        </div>
        <div className="text-fg-muted text-sm">
          {total === 0
            ? 'Aún no se han revisado'
            : `${total} ${total === 1 ? 'revisión' : 'revisiones'}`}
        </div>
        {counts && total > 0 && (
          <div className="flex flex-wrap items-center gap-2 text-xs">
            {counts.ok > 0 && (
              <span className="text-cc-success-700 dark:text-cc-success-500">
                {counts.ok} ok
              </span>
            )}
            {counts.warn > 0 && (
              <span className="text-cc-warn-700 dark:text-cc-warn-500">
                {counts.warn} revisar
              </span>
            )}
            {counts.fail > 0 && (
              <span className="text-cc-danger-600 dark:text-cc-danger-500">
                {counts.fail} no cumple
              </span>
            )}
            {counts.busy > 0 && <span className="text-fg-subtle">{counts.busy} procesando</span>}
          </div>
        )}
        <div className="mt-auto flex items-center justify-between border-line border-t pt-2 text-xs">
          <span className="text-fg-muted">
            {total === 0 ? 'Iniciar revisión' : 'Ver y revisar más'}
          </span>
          <span className="font-medium text-accent">Abrir →</span>
        </div>
      </Link>
    </Card>
  )
}

function RecentRow({ row }: { row: ElementDesignSummary }) {
  return (
    <Link
      href={`/projects/${row.project_id}/revision/${row.element_type}?design=${row.id}`}
      className="flex items-center gap-3 p-3 hover:bg-surface-2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cc-cyan-500"
    >
      <StatusDot tone={statusTone(row.status)} />
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-2">
          <span className="truncate font-medium text-fg text-sm">
            {row.label || `${moduleLabel(row.element_type)} ${row.id.slice(0, 8)}`}
          </span>
          <Badge variant="neutral" className="font-mono text-[10px]">
            {row.element_type}
          </Badge>
          {confianzaBadge(row.confianza)}
          {row.fuente && (
            <Badge variant="neutral" className="text-[10px]">
              {row.fuente}
            </Badge>
          )}
          {row.plano_ref && (
            <span className="truncate text-fg-muted text-xs">Plano: {row.plano_ref}</span>
          )}
        </div>
        <div className="mt-0.5 text-fg-muted text-xs">
          {row.governing?.description ?? row.status}
          {row.n_failed > 0 && (
            <span className="text-cc-danger-600 dark:text-cc-danger-500">
              {' '}
              · {row.n_failed} chequeos no cumplen
            </span>
          )}
        </div>
      </div>
    </Link>
  )
}
