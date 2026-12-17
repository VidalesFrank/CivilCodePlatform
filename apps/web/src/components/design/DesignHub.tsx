'use client'

import {
  type DesignTypeSummary,
  type ElementDesignSummary,
  type RevisionReadiness,
  type TypeReadiness,
  apiErrorMessage,
  elementDesigns as designsApi,
  readiness as readinessApi,
  designTypes as typesApi,
} from '@/lib/api'
import {
  MODULES,
  MODULE_GROUPS,
  type ModuleMeta,
  READINESS_META,
  moduleLabel,
} from '@/lib/design-modules'
import {
  Alert,
  Badge,
  Button,
  Card,
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  FormField,
  Select,
  Skeleton,
  StatusDot,
  type StatusTone,
  Tabs,
  TabsContent,
  TabsList,
  TabsTrigger,
  cn,
  useToast,
} from '@civilcode/ui'
import Link from 'next/link'
import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  BatchBoard,
  type BatchItem,
  type StoredBatch,
  loadStoredBatch,
  storeBatch,
} from './BatchBoard'
import { CombinationsEditor } from './CombinationsEditor'
import { ResultsPackagesCard } from './ResultsPackagesCard'
import { SectionsClassifier } from './SectionsClassifier'
import { revisionStatusText, useProjectRevisions } from './useProjectRevisions'

interface Counts {
  total: number
  ok: number
  warn: number
  fail: number
  busy: number
}

/**
 * Panel «Diseño» del proyecto (flujo §4–5): un módulo por tarjeta con su semáforo, lo que falta
 * y cómo conseguirlo; paquetes de tablas ETABS; combinaciones; y «Diseñar proyecto» en lote.
 */
export function DesignHub({
  projectId,
  onGoTo,
}: {
  projectId: string
  /** Cambia de pestaña en la página del proyecto ('model' | 'base'). */
  onGoTo?: (tab: 'model' | 'base') => void
}) {
  const { toast } = useToast()
  const { options, defaultRevisionId, loading: revLoading } = useProjectRevisions(projectId)
  const [revId, setRevId] = useState<string | null>(null)
  const effectiveRev = revId ?? defaultRevisionId
  const revOpt = options.find((o) => o.revision.id === effectiveRev) ?? null

  const [types, setTypes] = useState<DesignTypeSummary[]>([])
  const [readiness, setReadiness] = useState<Record<string, TypeReadiness>>({})
  const [revReady, setRevReady] = useState<RevisionReadiness | null>(null)
  const [settingsOk, setSettingsOk] = useState<boolean | null>(null)
  const [counts, setCounts] = useState<Record<string, Counts>>({})
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [batchOpen, setBatchOpen] = useState(false)
  const [batch, setBatch] = useState<StoredBatch | null>(null)
  const [section, setSection] = useState('modules')

  useEffect(() => {
    setBatch(loadStoredBatch(projectId))
  }, [projectId])

  const loadReadiness = useCallback(async () => {
    try {
      if (effectiveRev) {
        const r = await readinessApi.revision(effectiveRev)
        setRevReady(r)
        setSettingsOk(r.project_settings_available)
        setReadiness(Object.fromEntries(r.types.map((t) => [t.element_type, t])))
      } else {
        const r = await readinessApi.project(projectId, { types: MODULES.map((m) => m.type) })
        setRevReady(null)
        setSettingsOk(r.project_settings_available)
        setReadiness(Object.fromEntries(r.types.map((t) => [t.element_type, t])))
      }
      setError(null)
    } catch (e) {
      setError(apiErrorMessage(e))
    }
  }, [effectiveRev, projectId])

  const loadCounts = useCallback(async () => {
    try {
      const list = await designsApi.list(projectId, { limit: 1000 })
      const c: Record<string, Counts> = {}
      for (const d of list as ElementDesignSummary[]) {
        const x = c[d.element_type] ?? { total: 0, ok: 0, warn: 0, fail: 0, busy: 0 }
        x.total++
        if (d.status === 'ok') x.ok++
        else if (d.status === 'warn') x.warn++
        else if (d.status === 'fail' || d.status === 'error') x.fail++
        else x.busy++
        c[d.element_type] = x
      }
      setCounts(c)
    } catch {
      setCounts({})
    }
  }, [projectId])

  useEffect(() => {
    typesApi
      .list()
      .then(setTypes)
      .catch((e) => setError(apiErrorMessage(e)))
  }, [])

  useEffect(() => {
    if (revLoading) return
    setLoading(true)
    Promise.all([loadReadiness(), loadCounts()]).finally(() => setLoading(false))
  }, [revLoading, loadReadiness, loadCounts])

  const typeByName = useMemo(
    () => Object.fromEntries(types.map((t) => [t.element_type, t])),
    [types],
  )
  const revQ = effectiveRev ? `?rev=${effectiveRev}` : ''

  return (
    <div className="space-y-5">
      {/* ── Cabecera del panel ─────────────────────────────── */}
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="font-semibold text-fg text-lg tracking-tight">Diseño del proyecto</h2>
          <p className="max-w-2xl text-fg-muted text-sm">
            Cada módulo indica qué datos o tablas de ETABS necesita. Cuando estén en verde, diseñe
            uno a uno o todos a la vez con «Diseñar proyecto».
          </p>
        </div>
        <div className="flex flex-wrap items-end gap-2">
          {options.length > 0 && (
            <FormField id="hub-rev" label="Revisión del modelo" className="min-w-[16rem]">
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
            variant="outline"
            disabled={loading}
            onClick={() => {
              void designsApi
                .downloadProjectDxfPackage(projectId, {
                  buildingRevisionId: effectiveRev ?? undefined,
                  mode: 'design',
                })
                .then(() => toast({ title: 'Paquete DXF descargado', variant: 'success' }))
                .catch((e) =>
                  toast({
                    title: 'No se pudo descargar el paquete',
                    description: apiErrorMessage(e),
                    variant: 'danger',
                  }),
                )
            }}
          >
            Paquete DXF
          </Button>
          <Button
            disabled={loading}
            onClick={() => {
              void designsApi
                .downloadProjectConsolidatedPlan(projectId, {
                  fmt: 'dwg',
                  buildingRevisionId: effectiveRev ?? undefined,
                })
                .then(() => toast({ title: 'Plano consolidado descargado', variant: 'success' }))
                .catch((e) =>
                  toast({
                    title: 'No se pudo generar el plano consolidado',
                    description: apiErrorMessage(e),
                    variant: 'danger',
                  }),
                )
            }}
          >
            Plano DWG consolidado
          </Button>
          <Button onClick={() => setBatchOpen(true)} disabled={loading}>
            Diseñar proyecto
          </Button>
        </div>
      </div>

      {error && <Alert variant="danger">{error}</Alert>}

      {settingsOk === false && (
        <Alert
          variant="warning"
          title="Faltan los datos base del proyecto"
          action={
            <Button size="sm" variant="outline" onClick={() => onGoTo?.('base')}>
              Completar datos base
            </Button>
          }
        >
          Municipio, perfil de suelo, materiales y estudio de suelos se heredan en todos los
          módulos. Sin ellos, las cimentaciones y los muros de contención quedan bloqueados.
        </Alert>
      )}

      {!revLoading && options.length === 0 && (
        <Alert
          variant="info"
          title="Sin modelo importado"
          action={
            <Button size="sm" variant="outline" onClick={() => onGoTo?.('model')}>
              Importar .e2k
            </Button>
          }
        >
          Importe el .e2k para diseñar desde el modelo (vigas, columnas, muros, zapatas). Los
          módulos de entrada manual funcionan sin modelo.
        </Alert>
      )}

      {revOpt && revOpt.revision.status !== 'imported' && (
        <Alert variant="info">
          La revisión seleccionada está {revisionStatusText(revOpt.revision.status)}; los módulos
          desde el modelo se habilitan cuando termine de importarse.
        </Alert>
      )}

      {batch && (
        <BatchBoard
          projectId={projectId}
          batch={batch}
          onClose={() => {
            storeBatch(projectId, null)
            setBatch(null)
            void loadCounts()
          }}
        />
      )}

      <Tabs value={section} onValueChange={setSection}>
        <TabsList>
          <TabsTrigger value="modules">Módulos</TabsTrigger>
          <TabsTrigger value="tables">
            Tablas ETABS{' '}
            {revReady && (
              <span className="ml-1 font-mono text-fg-subtle text-xs">
                {Object.values(revReady.tables).filter((t) => t.loaded).length}/
                {Object.keys(revReady.tables).length}
              </span>
            )}
          </TabsTrigger>
          <TabsTrigger value="combos">
            Combinaciones{' '}
            {revReady && (
              <span className="ml-1 font-mono text-fg-subtle text-xs">
                {revReady.combinations.defined.length}
              </span>
            )}
          </TabsTrigger>
          <TabsTrigger value="sections">Secciones &amp; despiece</TabsTrigger>
        </TabsList>

        <TabsContent value="modules">
          {loading && !Object.keys(readiness).length ? (
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
              {[0, 1, 2, 3, 4, 5].map((i) => (
                <Skeleton key={i} className="h-44" />
              ))}
            </div>
          ) : (
            <div className="space-y-6">
              {MODULE_GROUPS.map((g) => (
                <section key={g.id}>
                  <div className="mb-2.5 flex flex-wrap items-baseline gap-x-3">
                    <h3 className="font-semibold text-fg text-sm">{g.label}</h3>
                    <p className="text-fg-muted text-xs">{g.description}</p>
                  </div>
                  <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                    {MODULES.filter((m) => m.group === g.id).map((m) => (
                      <ModuleCard
                        key={m.type}
                        meta={m}
                        type={typeByName[m.type]}
                        readiness={readiness[m.type]}
                        counts={counts[m.type]}
                        hasRevision={Boolean(effectiveRev)}
                        href={`/projects/${projectId}/design/${m.type}${revQ}`}
                      />
                    ))}
                  </div>
                </section>
              ))}
            </div>
          )}
        </TabsContent>

        <TabsContent value="tables">
          {effectiveRev ? (
            <ResultsPackagesCard revisionId={effectiveRev} onChanged={() => void loadReadiness()} />
          ) : (
            <Alert variant="info">
              Las tablas de resultados se suben por revisión: importe primero el modelo .e2k.
            </Alert>
          )}
        </TabsContent>

        <TabsContent value="combos">
          {effectiveRev ? (
            <CombinationsEditor revisionId={effectiveRev} onChanged={() => void loadReadiness()} />
          ) : (
            <Alert variant="info">
              Las combinaciones vienen del .e2k: importe primero el modelo.
            </Alert>
          )}
        </TabsContent>

        <TabsContent value="sections">
          <SectionsClassifier projectId={projectId} revisionId={effectiveRev} />
        </TabsContent>
      </Tabs>

      <BatchDialog
        open={batchOpen}
        onOpenChange={setBatchOpen}
        projectId={projectId}
        revisionId={effectiveRev}
        revisionImported={revOpt?.revision.status === 'imported'}
        types={typeByName}
        readiness={readiness}
        onLaunched={(b) => {
          storeBatch(projectId, b)
          setBatch(b)
          setBatchOpen(false)
          void loadCounts()
        }}
      />
    </div>
  )
}

// =============================================================================== tarjeta

function cardState(
  type: DesignTypeSummary | undefined,
  r: TypeReadiness | undefined,
  hasRevision: boolean,
): { tone: StatusTone; label: string } {
  if (!r) return { tone: 'neutral', label: 'Sin evaluar' }
  if (type?.source === 'manual' && r.status !== 'blocked')
    return { tone: 'info', label: 'Entrada manual' }
  if (type?.source === 'model' && !hasRevision) return { tone: 'neutral', label: 'Sin modelo' }
  const m = READINESS_META[r.status]
  return { tone: m.tone, label: m.label }
}

function ModuleCard({
  meta,
  type,
  readiness,
  counts,
  hasRevision,
  href,
}: {
  meta: ModuleMeta
  type: DesignTypeSummary | undefined
  readiness: TypeReadiness | undefined
  counts: Counts | undefined
  hasRevision: boolean
  href: string
}) {
  const st = cardState(type, readiness, hasRevision)
  // Lo que falta (obligatorio) primero; luego avisos de tablas / datos base.
  const issues = [
    ...(readiness?.missing ?? []),
    ...(readiness?.warnings ?? []).filter((w) => w.status !== 'input'),
  ]
  const reqById = Object.fromEntries((readiness?.requirements ?? []).map((r) => [r.id, r]))
  const showModelIssues = type?.source !== 'model' || hasRevision

  return (
    <Card interactive className="flex flex-col">
      <Link
        href={href}
        className="flex flex-1 flex-col gap-3 rounded-xl p-4 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cc-cyan-500"
      >
        <div className="flex items-start justify-between gap-2">
          <div>
            <p className="font-semibold text-fg">{meta.label}</p>
            <p className="mt-0.5 text-fg-muted text-xs">{meta.needs}</p>
          </div>
          <Badge variant={type?.source === 'model' ? 'info' : 'neutral'} className="shrink-0">
            {type?.source === 'model' ? 'Modelo' : 'Manual'}
          </Badge>
        </div>

        <div className="flex items-center gap-2 text-sm">
          <StatusDot tone={st.tone} />
          <span className="font-medium text-fg">{st.label}</span>
          {readiness && (
            <span className="font-mono text-fg-subtle text-xs">{readiness.dissipation}</span>
          )}
        </div>

        {showModelIssues && issues.length > 0 && (
          <ul className="space-y-1.5">
            {issues.slice(0, 3).map((i) => {
              const req = reqById[i.id]
              const missing = readiness?.missing.some((m) => m.id === i.id)
              return (
                <li key={i.id} className="text-xs">
                  <span
                    className={cn(
                      'font-medium',
                      missing
                        ? 'text-cc-danger-600 dark:text-cc-danger-500'
                        : 'text-cc-warn-700 dark:text-cc-warn-500',
                    )}
                  >
                    {missing ? 'Falta: ' : 'Revisar: '}
                  </span>
                  <span className="text-fg-secondary">{i.label}</span>
                  {req?.etabs_tables.length ? (
                    <span className="mt-0.5 block text-fg-muted">
                      Exporte de ETABS{' '}
                      {req.etabs_tables.map((t, k) => (
                        <span key={t}>
                          {k > 0 && ' o '}
                          <code className="font-mono text-[11px] text-fg">{t}</code>
                        </span>
                      ))}{' '}
                      y súbala en «Tablas ETABS».
                    </span>
                  ) : req?.kind === 'project_setting' ? (
                    <span className="mt-0.5 block text-fg-muted">Complételo en «Datos base».</span>
                  ) : null}
                </li>
              )
            })}
            {issues.length > 3 && (
              <li className="text-fg-subtle text-xs">+{issues.length - 3} más en el módulo</li>
            )}
          </ul>
        )}

        <div className="mt-auto flex items-center justify-between border-line border-t pt-2.5 text-xs">
          <span className="text-fg-muted">
            {counts?.total ? (
              <>
                {counts.total} {counts.total === 1 ? 'diseño' : 'diseños'}
                {counts.ok > 0 && (
                  <span className="text-cc-success-700 dark:text-cc-success-500">
                    {' '}
                    · {counts.ok} ok
                  </span>
                )}
                {counts.warn > 0 && (
                  <span className="text-cc-warn-700 dark:text-cc-warn-500">
                    {' '}
                    · {counts.warn} revisar
                  </span>
                )}
                {counts.fail > 0 && (
                  <span className="text-cc-danger-600 dark:text-cc-danger-500">
                    {' '}
                    · {counts.fail} no cumple
                  </span>
                )}
              </>
            ) : (
              'Sin diseños'
            )}
          </span>
          <span className="font-medium text-accent">Abrir →</span>
        </div>
      </Link>
    </Card>
  )
}

// =============================================================================== lote

function BatchDialog({
  open,
  onOpenChange,
  projectId,
  revisionId,
  revisionImported,
  types,
  readiness,
  onLaunched,
}: {
  open: boolean
  onOpenChange: (o: boolean) => void
  projectId: string
  revisionId: string | null
  revisionImported: boolean
  types: Record<string, DesignTypeSummary>
  readiness: Record<string, TypeReadiness>
  onLaunched: (b: StoredBatch) => void
}) {
  const { toast } = useToast()
  const modelTypes = MODULES.filter((m) => types[m.type]?.source === 'model')
  const manualTypes = MODULES.filter((m) => types[m.type]?.source !== 'model')
  const canRun = (t: string) =>
    Boolean(revisionId && revisionImported && readiness[t] && readiness[t].status !== 'blocked')
  const [sel, setSel] = useState<Set<string>>(new Set())
  const [busy, setBusy] = useState(false)

  // biome-ignore lint/correctness/useExhaustiveDependencies: preselección al abrir
  useEffect(() => {
    if (open) setSel(new Set(modelTypes.filter((m) => canRun(m.type)).map((m) => m.type)))
  }, [open])

  async function launch() {
    if (!revisionId) return
    setBusy(true)
    const items: BatchItem[] = []
    for (const t of sel) {
      // Sugerencias del semáforo (p. ej. combinación gravitacional de vigas desde el .e2k).
      const params: Record<string, unknown> = {}
      for (const r of readiness[t]?.requirements ?? [])
        if (r.suggestion) Object.assign(params, r.suggestion)
      try {
        const res = await designsApi.create(projectId, {
          element_type: t,
          building_revision_id: revisionId,
          params,
          run: true,
        })
        items.push({ type: t, batch_id: res.batch_id })
      } catch (e) {
        items.push({ type: t, batch_id: null, error: apiErrorMessage(e) })
      }
    }
    setBusy(false)
    const ok = items.filter((i) => i.batch_id).length
    toast({
      title: `${ok} de ${items.length} módulos lanzados`,
      variant: ok === items.length ? 'success' : 'warning',
    })
    onLaunched({ launchedAt: new Date().toISOString(), revisionId, items })
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange} size="lg">
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Diseñar proyecto</DialogTitle>
          <DialogDescription>
            Marque los módulos que están listos; se lanzan en un solo lote sobre la revisión
            seleccionada y cada diseño queda con su estado y su memoria.
          </DialogDescription>
        </DialogHeader>

        {!revisionId || !revisionImported ? (
          <Alert variant="info">
            El diseño en lote se arma desde el modelo: importe el .e2k (y espere a que termine) para
            habilitarlo.
          </Alert>
        ) : null}

        <ul className="divide-y divide-line rounded-lg border border-line">
          {modelTypes.map((m) => {
            const r = readiness[m.type]
            const ok = canRun(m.type)
            const st = r ? READINESS_META[r.status] : null
            return (
              <li key={m.type}>
                <label
                  className={cn(
                    'flex items-start gap-3 px-3.5 py-2.5',
                    ok ? 'cursor-pointer hover:bg-surface-2' : 'opacity-60',
                  )}
                >
                  <input
                    type="checkbox"
                    className="mt-1 size-4 accent-cc-cyan-600"
                    disabled={!ok}
                    checked={sel.has(m.type)}
                    onChange={(e) => {
                      const n = new Set(sel)
                      if (e.target.checked) n.add(m.type)
                      else n.delete(m.type)
                      setSel(n)
                    }}
                  />
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2">
                      <span className="font-medium text-fg text-sm">{m.label}</span>
                      {st && (
                        <Badge variant={st.badge}>
                          <StatusDot tone={st.tone} className="size-2" />
                          {st.label}
                        </Badge>
                      )}
                    </div>
                    {r?.missing.length ? (
                      <p className="mt-0.5 text-fg-muted text-xs">
                        Falta: {r.missing.map((x) => x.label).join(' · ')}
                      </p>
                    ) : null}
                  </div>
                </label>
              </li>
            )
          })}
        </ul>

        {manualTypes.length > 0 && (
          <p className="mt-3 text-fg-muted text-xs">
            Con entrada por elemento (se diseñan desde su módulo):{' '}
            {manualTypes.map((m) => moduleLabel(m.type)).join(', ')}.
          </p>
        )}

        <DialogFooter>
          <Button variant="ghost" onClick={() => onOpenChange(false)}>
            Cancelar
          </Button>
          <Button loading={busy} disabled={sel.size === 0} onClick={() => void launch()}>
            Lanzar {sel.size} {sel.size === 1 ? 'módulo' : 'módulos'}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
