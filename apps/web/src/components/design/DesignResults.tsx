'use client'

import {
  type DesignCheck,
  type DesignTypeDetail,
  type ElementDesignPublic,
  type ElementDesignSummary,
  apiErrorMessage,
  elementDesigns as designsApi,
} from '@/lib/api'
import { DESIGN_STATUS_META, MODULE_BY_TYPE, isFinal, origenLabel } from '@/lib/design-modules'
import {
  Alert,
  Badge,
  Button,
  Card,
  EmptyState,
  Select,
  Skeleton,
  StatusDot,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
  Tabs,
  TabsContent,
  TabsList,
  TabsTrigger,
  cn,
  useToast,
} from '@civilcode/ui'
import { Fragment, useCallback, useEffect, useMemo, useState } from 'react'
import { JsonField, SchemaForm } from './SchemaForm'
import { InheritedBadge } from './SourceBadge'
import { type JsonObject, isObj } from './schema-utils'

const POLL_MS = 1500

export function fmtNum(v: number | null | undefined): string {
  if (v == null || !Number.isFinite(v)) return '—'
  const a = Math.abs(v)
  if (a >= 1000) return v.toFixed(0)
  if (a >= 100) return v.toFixed(1)
  if (a >= 1) return v.toFixed(2)
  return v.toPrecision(3)
}

function when(iso: string | null): string {
  if (!iso) return ''
  return new Date(iso).toLocaleString('es-CO', {
    hour12: false,
    day: '2-digit',
    month: 'short',
    hour: '2-digit',
    minute: '2-digit',
  })
}

export function DesignStatusBadge({ status }: { status: ElementDesignSummary['status'] }) {
  const m = DESIGN_STATUS_META[status] ?? DESIGN_STATUS_META.pending
  return (
    <Badge variant={m.badge}>
      <StatusDot
        tone={m.tone}
        className="size-2"
        pulse={status === 'running' || status === 'pending'}
      />
      {m.label}
    </Badge>
  )
}

function GoverningText({ g }: { g: DesignCheck | null }) {
  if (!g) return <span className="text-fg-subtle">—</span>
  return (
    <span className="min-w-0">
      <span className="font-mono text-[11.5px] text-fg-muted">{g.clause}</span>{' '}
      <span className="text-fg">{g.description}</span>{' '}
      <span
        className={cn(
          'font-mono text-xs',
          g.passes ? 'text-fg-secondary' : 'text-cc-danger-600 dark:text-cc-danger-500',
        )}
      >
        {g.kind === 'cd' ? 'C/D' : 'rel.'} {fmtNum(g.value)} {g.kind === 'cd' ? '≥' : '≤'}{' '}
        {fmtNum(g.limit)}
      </span>
    </span>
  )
}

// =============================================================================== lista

export interface DesignResultsListProps {
  projectId: string
  elementType: string
  revisionId?: string | null
  typeDetail: DesignTypeDetail | null
  /** Cambie el valor para forzar recarga (p. ej. tras lanzar un diseño). */
  refreshKey?: number
  /** Diseño a abrir de entrada. */
  openId?: string | null
  /** Filtrar por modo: 'design' muestra sólo diseños; 'check' sólo revisiones. */
  mode?: 'design' | 'check'
  /** Mensaje del empty state cuando no hay resultados. */
  emptyTitle?: string
  emptyDescription?: string
}

export function DesignResultsList({
  projectId,
  elementType,
  revisionId,
  typeDetail,
  refreshKey,
  openId,
  mode,
  emptyTitle,
  emptyDescription,
}: DesignResultsListProps) {
  const { toast } = useToast()
  const [rows, setRows] = useState<ElementDesignSummary[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [open, setOpen] = useState<string | null>(openId ?? null)
  const [filter, setFilter] = useState<'all' | 'ok' | 'warn' | 'fail'>('all')

  const load = useCallback(async () => {
    try {
      const list = await designsApi.list(projectId, {
        element_type: elementType,
        building_revision_id: revisionId ?? undefined,
        mode,
        limit: 500,
      })
      setRows(list)
      setError(null)
      return list
    } catch (e) {
      setError(apiErrorMessage(e))
      return null
    } finally {
      setLoading(false)
    }
  }, [projectId, elementType, revisionId, mode])

  // biome-ignore lint/correctness/useExhaustiveDependencies: refreshKey fuerza recarga
  useEffect(() => {
    void load()
  }, [load, refreshKey])

  useEffect(() => {
    if (openId) setOpen(openId)
  }, [openId])

  const busy = rows.some((r) => !isFinal(r.status))
  useEffect(() => {
    if (!busy) return
    const t = setInterval(() => void load(), POLL_MS)
    return () => clearInterval(t)
  }, [busy, load])

  const counts = useMemo(() => {
    const c = { ok: 0, warn: 0, fail: 0, other: 0 }
    for (const r of rows) {
      if (r.status === 'ok') c.ok++
      else if (r.status === 'warn') c.warn++
      else if (r.status === 'fail' || r.status === 'error') c.fail++
      else c.other++
    }
    return c
  }, [rows])

  const shown = rows.filter((r) =>
    filter === 'all'
      ? true
      : filter === 'fail'
        ? r.status === 'fail' || r.status === 'error'
        : r.status === filter,
  )

  async function remove(r: ElementDesignSummary) {
    try {
      await designsApi.remove(r.id)
      toast({ title: 'Diseño eliminado' })
      await load()
    } catch (e) {
      toast({ title: 'No se pudo eliminar', description: apiErrorMessage(e), variant: 'danger' })
    }
  }

  const meta = MODULE_BY_TYPE[elementType]

  if (loading) return <Skeleton className="h-40 w-full" />
  if (error) return <Alert variant="danger">{error}</Alert>
  if (!rows.length)
    return (
      <EmptyState
        size="sm"
        title={emptyTitle ?? 'Aún no hay diseños'}
        description={
          emptyDescription ??
          `Cuando diseñe ${meta?.label.toLowerCase() ?? 'elementos'}, los resultados aparecen aquí con su estado, la verificación que gobierna y la memoria.`
        }
      />
    )

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <Badge variant="success">{counts.ok} cumplen</Badge>
          <Badge variant="warning">{counts.warn} por revisar</Badge>
          <Badge variant="danger">{counts.fail} no cumplen / error</Badge>
          {counts.other > 0 && <Badge variant="info">{counts.other} en curso</Badge>}
        </div>
        <Select
          selectSize="sm"
          className="w-44"
          aria-label="Filtrar por estado"
          value={filter}
          onChange={(e) => setFilter(e.target.value as typeof filter)}
        >
          <option value="all">Todos</option>
          <option value="ok">Cumplen</option>
          <option value="warn">Por revisar</option>
          <option value="fail">No cumplen / error</option>
        </Select>
      </div>
      <Card className="overflow-hidden">
        <ul className="divide-y divide-line">
          {shown.map((r) => (
            <li key={r.id}>
              <button
                type="button"
                onClick={() => setOpen(open === r.id ? null : r.id)}
                aria-expanded={open === r.id}
                className="flex w-full flex-wrap items-center gap-x-4 gap-y-1 px-4 py-3 text-left text-sm hover:bg-surface-2"
              >
                <DesignStatusBadge status={r.status} />
                <span className="min-w-[8rem] font-semibold text-fg">
                  {r.label || r.group_key || meta?.singular || r.element_type}
                </span>
                <span className="min-w-0 flex-1 truncate">
                  {r.error ? (
                    <span className="text-cc-danger-600 dark:text-cc-danger-500">
                      {r.error.split('\n')[0]}
                    </span>
                  ) : (
                    <GoverningText g={r.governing} />
                  )}
                </span>
                <span className="flex items-center gap-2 text-fg-muted text-xs">
                  <Badge variant="neutral" className="font-mono">
                    {r.dissipation}
                  </Badge>
                  {r.mode === 'check' && <Badge variant="info">verificación</Badge>}
                  {r.n_checks > 0 && (
                    <span className="font-mono">
                      {r.n_checks - r.n_failed}/{r.n_checks}
                    </span>
                  )}
                  <span>{when(r.created_at)}</span>
                </span>
              </button>
              {open === r.id && (
                <div className="border-line border-t bg-surface-2/40 px-4 py-4">
                  <DesignDetail
                    id={r.id}
                    typeDetail={typeDetail}
                    onChanged={() => void load()}
                    onDelete={() => void remove(r)}
                  />
                </div>
              )}
            </li>
          ))}
        </ul>
      </Card>
    </div>
  )
}

// =============================================================================== detalle

export function DesignDetail({
  id,
  typeDetail,
  onChanged,
  onDelete,
}: {
  id: string
  typeDetail: DesignTypeDetail | null
  onChanged?: () => void
  onDelete?: () => void
}) {
  const { toast } = useToast()
  const [d, setD] = useState<ElementDesignPublic | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [tab, setTab] = useState('checks')

  const load = useCallback(async () => {
    try {
      const x = await designsApi.get(id)
      setD(x)
      return x
    } catch (e) {
      setError(apiErrorMessage(e))
      return null
    }
  }, [id])

  useEffect(() => {
    void load()
  }, [load])

  useEffect(() => {
    if (!d || isFinal(d.status)) return
    const t = setTimeout(async () => {
      const x = await load()
      if (x && isFinal(x.status)) onChanged?.()
    }, POLL_MS)
    return () => clearTimeout(t)
  }, [d, load, onChanged])

  if (error) return <Alert variant="danger">{error}</Alert>
  if (!d) return <Skeleton className="h-32 w-full" />

  const res = d.result
  const origen = d.settings_snapshot?.origen ?? {}
  const inputOrigen = Object.fromEntries(
    Object.entries(origen)
      .filter(([k]) => k.startsWith('input.'))
      .map(([k, v]) => [k.slice('input.'.length), v]),
  )
  const isCheck = d.mode === 'check'
  const canDownload = isCheck && (d.status === 'ok' || d.status === 'warn' || d.status === 'fail')

  async function downloadDocx() {
    if (!d) return
    try {
      const fname = `revision_${d.element_type}_${(d.label || d.id.slice(0, 8)).replace(/[^a-z0-9_-]/gi, '_')}.docx`
      await designsApi.downloadRevisionReport(d.id, fname)
      toast({ title: 'Memoria descargada', variant: 'success' })
    } catch (e) {
      toast({
        title: 'No se pudo descargar la memoria',
        description: apiErrorMessage(e),
        variant: 'danger',
      })
    }
  }

  return (
    <div className="space-y-4">
      {!isFinal(d.status) && (
        <Alert variant="info" title="Calculando…">
          El diseño está en cola o ejecutándose; esta vista se actualiza sola.
        </Alert>
      )}
      {d.error && (
        <Alert variant="danger" title="El motor no pudo completar el diseño">
          <pre className="whitespace-pre-wrap font-mono text-xs">{d.error}</pre>
        </Alert>
      )}

      {canDownload && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-cc-cyan-500/30 bg-cc-cyan-500/5 px-4 py-2.5">
          <div>
            <p className="font-medium text-fg text-sm">Memoria de revisión lista</p>
            <p className="text-fg-muted text-xs">
              Documento .docx con portada, trazabilidad, refuerzo capturado, chequeos y
              advertencias.
            </p>
          </div>
          <Button size="sm" onClick={() => void downloadDocx()}>
            Descargar .docx
          </Button>
        </div>
      )}

      {isFinal(d.status) && d.status !== 'error' && (
        <div className="space-y-2 rounded-lg border border-line bg-surface-2 px-4 py-2.5">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div>
              <p className="font-medium text-fg text-sm">Despiece CAD</p>
              <p className="text-fg-muted text-xs">
                {d.element_type === 'beam' || d.element_type === 'column'
                  ? 'Despiece profesional estilo CDI: capas CC_*, ganchos integrados, estribos con óvalo, cotas aligned editables y membrete.'
                  : 'Ficha baseline con metadatos + gobernante + refuerzo + tabla de chequeos. El despiece profesional de este tipo llega en el próximo hito.'}
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <Button
                size="sm"
                variant="outline"
                onClick={() => {
                  const slug = `${d.mode === 'check' ? 'revision' : 'diseno'}_${d.element_type}_${(d.label || d.id.slice(0, 8)).replace(/[^a-z0-9_-]/gi, '_')}`
                  const style =
                    d.element_type === 'beam' || d.element_type === 'column'
                      ? 'professional'
                      : 'baseline'
                  void designsApi
                    .downloadDxf(d.id, { filename: `${slug}.dxf`, style })
                    .then(() => toast({ title: 'DXF descargado', variant: 'success' }))
                    .catch((e) =>
                      toast({
                        title: 'No se pudo descargar el DXF',
                        description: apiErrorMessage(e),
                        variant: 'danger',
                      }),
                    )
                }}
              >
                Descargar .dxf
              </Button>
              <Button
                size="sm"
                onClick={() => {
                  const slug = `${d.mode === 'check' ? 'revision' : 'diseno'}_${d.element_type}_${(d.label || d.id.slice(0, 8)).replace(/[^a-z0-9_-]/gi, '_')}`
                  const style =
                    d.element_type === 'beam' || d.element_type === 'column'
                      ? 'professional'
                      : 'baseline'
                  void designsApi
                    .downloadDwg(d.id, { filename: `${slug}.dwg`, style })
                    .then(() => toast({ title: 'DWG descargado', variant: 'success' }))
                    .catch((e) =>
                      toast({
                        title: 'No se pudo descargar el DWG',
                        description: apiErrorMessage(e),
                        variant: 'danger',
                      }),
                    )
                }}
              >
                Descargar .dwg
              </Button>
            </div>
          </div>
        </div>
      )}

      {res?.governing && (
        <div className="rounded-lg border border-line bg-surface px-4 py-3">
          <p className="cc-label-mono text-[10px]">Verificación que gobierna</p>
          <p className="mt-1 text-sm">
            <GoverningText g={res.governing} />
          </p>
          {res.governing.equation && (
            <p className="mt-1 font-mono text-[11.5px] text-fg-muted">{res.governing.equation}</p>
          )}
        </div>
      )}

      {Object.keys(origen).length > 0 && (
        <div className="flex flex-wrap items-center gap-1.5 text-xs">
          <span className="text-fg-muted">Heredado de los datos base:</span>
          {Object.entries(origen).map(([k, v]) => (
            <span
              key={k}
              title={origenLabel(v)}
              className="rounded border border-cc-cyan-500/30 bg-cc-cyan-500/8 px-1.5 py-0.5 font-mono text-[10.5px] text-cc-cyan-700 dark:text-cc-cyan-300"
            >
              {k}
            </span>
          ))}
        </div>
      )}

      <Tabs value={tab} onValueChange={setTab}>
        <TabsList className="overflow-x-auto">
          <TabsTrigger value="checks">Verificaciones ({res?.checks.length ?? 0})</TabsTrigger>
          <TabsTrigger value="warnings">
            Avisos ({(res?.warnings.length ?? 0) + d.adapter_notes.length})
          </TabsTrigger>
          <TabsTrigger value="reinf">Refuerzo</TabsTrigger>
          <TabsTrigger value="trace">Memoria</TabsTrigger>
          <TabsTrigger value="input">Entrada usada</TabsTrigger>
        </TabsList>
        <TabsContent value="checks">
          {res ? <ChecksTable checks={res.checks} /> : <Pending />}
        </TabsContent>
        <TabsContent value="warnings">
          <div className="space-y-3">
            {res?.warnings.length ? (
              <Alert variant="warning" title="Advertencias del diseño">
                <ul className="list-disc space-y-0.5 pl-4">
                  {res.warnings.map((w) => (
                    <li key={w}>{w}</li>
                  ))}
                </ul>
              </Alert>
            ) : (
              <p className="text-fg-muted text-sm">Sin advertencias del motor.</p>
            )}
            {d.adapter_notes.length > 0 && (
              <Alert variant="info" title="Notas de armado de la entrada">
                <ul className="list-disc space-y-0.5 pl-4">
                  {d.adapter_notes.map((n) => (
                    <li key={String(n)}>{String(n)}</li>
                  ))}
                </ul>
              </Alert>
            )}
          </div>
        </TabsContent>
        <TabsContent value="reinf">
          {res?.reinforcement ? (
            <div className="space-y-4">
              <ReinforcementView value={res.reinforcement} />
              <EditReinforcement design={d} typeDetail={typeDetail} onSent={() => void load()} />
            </div>
          ) : (
            <Pending text="Sin refuerzo en el resultado." />
          )}
        </TabsContent>
        <TabsContent value="trace">
          {res?.trace.length ? (
            <ol className="space-y-2">
              {res.trace.map((s, i) => (
                // biome-ignore lint/suspicious/noArrayIndexKey: pasos de memoria en orden
                <li key={i} className="rounded-lg border border-line bg-surface px-3.5 py-2.5">
                  <div className="flex flex-wrap items-baseline justify-between gap-2">
                    <p className="font-semibold text-fg text-sm">
                      <span className="mr-2 font-mono text-fg-subtle text-xs">{i + 1}.</span>
                      {s.title}
                    </p>
                    {s.clause && (
                      <span className="font-mono text-[11px] text-fg-muted">{s.clause}</span>
                    )}
                  </div>
                  {s.equation && (
                    <p className="mt-1 font-mono text-[12px] text-fg-secondary">{s.equation}</p>
                  )}
                  {s.result && <p className="mt-0.5 text-fg text-sm">→ {s.result}</p>}
                </li>
              ))}
            </ol>
          ) : (
            <Pending text="Sin memoria." />
          )}
        </TabsContent>
        <TabsContent value="input">
          <div className="space-y-3">
            {Object.keys(inputOrigen).length > 0 && (
              <div className="flex flex-wrap gap-1.5">
                {Object.entries(inputOrigen).map(([k, v]) => (
                  <span key={k} className="inline-flex items-center gap-1 text-xs">
                    <span className="font-mono text-fg-secondary">{k}</span>
                    <InheritedBadge origen={v} />
                  </span>
                ))}
              </div>
            )}
            <pre className="max-h-96 overflow-auto rounded-lg border border-line bg-surface p-3 font-mono text-[11.5px] text-fg-secondary">
              {JSON.stringify(
                {
                  dissipation: d.dissipation,
                  options: d.options,
                  params: d.params,
                  input: d.input,
                  demands: d.demands,
                },
                null,
                2,
              )}
            </pre>
          </div>
        </TabsContent>
      </Tabs>

      <div className="flex flex-wrap items-center justify-between gap-2 border-line border-t pt-3">
        <p className="font-mono text-[11px] text-fg-subtle">
          {d.module_code} · {d.module_name} {d.module_version} · {d.id.slice(0, 8)}
        </p>
        <div className="flex gap-2">
          <RerunButton design={d} onSent={() => void load()} />
          {onDelete && (
            <Button size="xs" variant="danger-outline" onClick={onDelete}>
              Eliminar
            </Button>
          )}
        </div>
      </div>
    </div>
  )
}

function Pending({ text = 'Aún sin resultado.' }: { text?: string }) {
  return <p className="text-fg-muted text-sm">{text}</p>
}

function RerunButton({ design, onSent }: { design: ElementDesignPublic; onSent: () => void }) {
  const { toast } = useToast()
  const [busy, setBusy] = useState(false)
  return (
    <Button
      size="xs"
      variant="outline"
      loading={busy}
      disabled={!isFinal(design.status)}
      onClick={async () => {
        setBusy(true)
        try {
          await designsApi.rerun(design.id, { refresh_project_settings: true })
          toast({ title: 'Diseño re-ejecutado con los datos base actuales' })
          onSent()
        } catch (e) {
          toast({
            title: 'No se pudo re-ejecutar',
            description: apiErrorMessage(e),
            variant: 'danger',
          })
        } finally {
          setBusy(false)
        }
      }}
    >
      Re-ejecutar
    </Button>
  )
}

// =============================================================================== verificaciones

export function ChecksTable({ checks }: { checks: DesignCheck[] }) {
  const [open, setOpen] = useState<string | null>(null)
  const [onlyFailed, setOnlyFailed] = useState(false)
  const list = onlyFailed ? checks.filter((c) => !c.passes) : checks
  if (!checks.length) return <Pending text="Sin verificaciones." />
  return (
    <div className="space-y-2">
      <label className="flex items-center gap-2 text-fg-muted text-xs">
        <input
          type="checkbox"
          className="size-3.5 accent-cc-cyan-600"
          checked={onlyFailed}
          onChange={(e) => setOnlyFailed(e.target.checked)}
        />
        Solo las que no cumplen
      </label>
      <div className="rounded-lg border border-line bg-surface">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Cláusula</TableHead>
              <TableHead>Verificación</TableHead>
              <TableHead className="text-right">Demanda</TableHead>
              <TableHead className="text-right">Capacidad</TableHead>
              <TableHead className="text-right">C/D · rel.</TableHead>
              <TableHead className="text-right">Límite</TableHead>
              <TableHead>Cumple</TableHead>
              <TableHead>Combinación</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {list.map((c) => (
              <Fragment key={c.id}>
                <TableRow
                  className="cursor-pointer"
                  onClick={() => setOpen(open === c.id ? null : c.id)}
                  aria-expanded={open === c.id}
                >
                  <TableCell className="whitespace-nowrap font-mono text-[11.5px] text-fg-muted">
                    {c.clause}
                  </TableCell>
                  <TableCell>
                    <span className="mr-1 text-fg-subtle text-xs">{open === c.id ? '▾' : '▸'}</span>
                    {c.description}
                  </TableCell>
                  <TableCell className="text-right font-mono text-xs">
                    {fmtNum(c.demand)}{' '}
                    <span className="text-fg-subtle">{c.demand != null ? c.unit : ''}</span>
                  </TableCell>
                  <TableCell className="text-right font-mono text-xs">
                    {fmtNum(c.capacity)}{' '}
                    <span className="text-fg-subtle">{c.capacity != null ? c.unit : ''}</span>
                  </TableCell>
                  <TableCell
                    className={cn(
                      'text-right font-mono text-xs font-semibold',
                      !c.passes && 'text-cc-danger-600 dark:text-cc-danger-500',
                    )}
                  >
                    {fmtNum(c.value)}
                  </TableCell>
                  <TableCell className="whitespace-nowrap text-right font-mono text-xs text-fg-muted">
                    {c.kind === 'cd' ? '≥' : '≤'} {fmtNum(c.limit)}
                  </TableCell>
                  <TableCell>
                    <Badge variant={c.passes ? 'success' : 'danger'}>
                      {c.passes ? 'Sí' : 'No'}
                    </Badge>
                  </TableCell>
                  <TableCell className="font-mono text-[11px] text-fg-muted">
                    {c.governing_combo ?? '—'}
                  </TableCell>
                </TableRow>
                {open === c.id && (
                  <TableRow className="hover:bg-transparent">
                    <TableCell colSpan={8} className="bg-surface-2/60">
                      <p className="font-mono text-[12px] text-fg-secondary">
                        {c.equation || 'Sin ecuación registrada.'}
                      </p>
                      {c.note && <p className="mt-1 text-fg-muted text-xs">{c.note}</p>}
                      <p className="mt-1 font-mono text-[10.5px] text-fg-subtle">{c.id}</p>
                    </TableCell>
                  </TableRow>
                )}
              </Fragment>
            ))}
          </TableBody>
        </Table>
      </div>
    </div>
  )
}

// =============================================================================== refuerzo

function scalarText(v: unknown): string {
  if (v == null) return '—'
  if (typeof v === 'number') return fmtNum(v)
  if (typeof v === 'boolean') return v ? 'Sí' : 'No'
  return String(v)
}

/** Resumen legible del refuerzo: `#4 @ 200 mm`, `4 #5`, tablas para listas de marcas. */
export function ReinforcementView({ value, depth = 0 }: { value: unknown; depth?: number }) {
  if (!isObj(value)) {
    if (Array.isArray(value)) return <ArrayView items={value} depth={depth} />
    return <span className="font-mono text-xs">{scalarText(value)}</span>
  }
  const bar = barText(value)
  if (bar) return <span className="font-mono text-xs text-fg">{bar}</span>
  const entries = Object.entries(value).filter(([, v]) => v !== null && v !== undefined)
  const simple = entries.filter(([, v]) => !isObj(v) && !Array.isArray(v))
  const complex = entries.filter(([, v]) => isObj(v) || Array.isArray(v))
  return (
    <div className={cn('space-y-3', depth > 0 && 'pl-3')}>
      {simple.length > 0 && (
        <dl className="grid gap-x-6 gap-y-1.5 sm:grid-cols-2 lg:grid-cols-3">
          {simple.map(([k, v]) => (
            <div
              key={k}
              className="flex items-baseline justify-between gap-3 border-line border-b border-dashed py-1"
            >
              <dt className="font-mono text-[11px] text-fg-muted">{k}</dt>
              <dd className="font-mono text-xs text-fg">{scalarText(v)}</dd>
            </div>
          ))}
        </dl>
      )}
      {complex.map(([k, v]) => {
        const b = isObj(v) ? barText(v) : null
        return b ? (
          <div key={k} className="flex items-baseline gap-3">
            <span className="w-32 shrink-0 font-mono text-[11px] text-fg-muted">{k}</span>
            <span className="font-mono text-xs text-fg">{b}</span>
          </div>
        ) : (
          <div key={k}>
            <p className="cc-label-mono mb-1.5 text-[10px]">{k}</p>
            <ReinforcementView value={v} depth={depth + 1} />
          </div>
        )
      })}
    </div>
  )
}

function barText(o: JsonObject): string | null {
  const bar = typeof o.bar === 'string' ? o.bar : null
  if (!bar) return null
  const keys = Object.keys(o)
  if (keys.length > 4) return null
  if (typeof o.s_mm === 'number') return `${bar} @ ${fmtNum(o.s_mm)} mm`
  if (typeof o.n === 'number') return `${o.n} ${bar}`
  if (typeof o.count === 'number') return `${o.count} ${bar}`
  return null
}

function ArrayView({ items, depth }: { items: unknown[]; depth: number }) {
  if (!items.length) return <span className="text-fg-subtle text-xs">—</span>
  if (items.every((x) => !isObj(x) && !Array.isArray(x)))
    return <span className="font-mono text-xs">{items.map(scalarText).join(', ')}</span>
  if (items.every(isObj)) {
    const cols = Array.from(new Set(items.flatMap((x) => Object.keys(x as JsonObject)))).filter(
      (k) =>
        items.some((x) => {
          const v = (x as JsonObject)[k]
          return v !== null && v !== '' && v !== false && !isObj(v) && !Array.isArray(v)
        }),
    )
    return (
      <div className="rounded-lg border border-line bg-surface">
        <Table>
          <TableHeader>
            <TableRow>
              {cols.map((c) => (
                <TableHead key={c}>{c}</TableHead>
              ))}
            </TableRow>
          </TableHeader>
          <TableBody>
            {items.map((x, i) => (
              // biome-ignore lint/suspicious/noArrayIndexKey: filas posicionales
              <TableRow key={i}>
                {cols.map((c) => (
                  <TableCell key={c} className="font-mono text-[11.5px]">
                    {scalarText((x as JsonObject)[c])}
                  </TableCell>
                ))}
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>
    )
  }
  return (
    <div className="space-y-2">
      {items.map((x, i) => (
        // biome-ignore lint/suspicious/noArrayIndexKey: posicional
        <ReinforcementView key={i} value={x} depth={depth + 1} />
      ))}
    </div>
  )
}

/** «Editar refuerzo y verificar»: el refuerzo propuesto como formulario → POST /run (modo check). */
function EditReinforcement({
  design,
  typeDetail,
  onSent,
}: {
  design: ElementDesignPublic
  typeDetail: DesignTypeDetail | null
  onSent: () => void
}) {
  const { toast } = useToast()
  const [editing, setEditing] = useState(false)
  const [asJson, setAsJson] = useState(false)
  const [busy, setBusy] = useState(false)
  const variants = typeDetail ? Object.keys(typeDetail.reinforcement_schema) : []

  const initial = useMemo(() => {
    const r = design.result?.reinforcement
    const t = design.result?.reinforcement_type
    if (design.provided_reinforcement) {
      const { variant, ...rest } = design.provided_reinforcement as JsonObject
      return { variant: (variant as string) ?? variants[0] ?? '', value: rest as JsonObject }
    }
    if (t && variants.includes(t) && isObj(r)) return { variant: t, value: r as JsonObject }
    if (isObj(r) && isObj(r.reinforcement))
      return { variant: variants[0] ?? '', value: r.reinforcement as JsonObject }
    return { variant: variants[0] ?? '', value: (isObj(r) ? r : {}) as JsonObject }
  }, [design, variants])

  const [variant, setVariant] = useState(initial.variant)
  const [value, setValue] = useState<JsonObject>(initial.value)
  const schema = typeDetail?.reinforcement_schema[variant]

  if (!typeDetail || !variants.length) return null

  if (!editing)
    return (
      <div className="flex flex-wrap items-center gap-2">
        <Button size="sm" variant="secondary" onClick={() => setEditing(true)}>
          Editar refuerzo y verificar
        </Button>
        {design.mode === 'check' && (
          <Button
            size="sm"
            variant="ghost"
            loading={busy}
            onClick={async () => {
              setBusy(true)
              try {
                await designsApi.rerun(design.id, { clear_reinforcement: true })
                toast({ title: 'Se volverá a diseñar el refuerzo' })
                onSent()
              } catch (e) {
                toast({ title: 'Error', description: apiErrorMessage(e), variant: 'danger' })
              } finally {
                setBusy(false)
              }
            }}
          >
            Volver al refuerzo propuesto por el motor
          </Button>
        )}
      </div>
    )

  async function submit() {
    setBusy(true)
    try {
      const reinforcement = variants.length > 1 ? { variant, ...value } : value
      await designsApi.rerun(design.id, { reinforcement })
      toast({ title: 'Verificando el refuerzo editado…', variant: 'success' })
      setEditing(false)
      onSent()
    } catch (e) {
      toast({ title: 'Refuerzo inválido', description: apiErrorMessage(e), variant: 'danger' })
    } finally {
      setBusy(false)
    }
  }

  return (
    <Card className="space-y-4 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <p className="font-semibold text-fg text-sm">Editar refuerzo y verificar</p>
          <p className="text-fg-muted text-xs">
            Se verifica este refuerzo (modo verificación) en lugar de diseñarlo.
          </p>
        </div>
        <div className="flex items-center gap-2">
          {variants.length > 1 && (
            <Select
              selectSize="sm"
              aria-label="Variante de refuerzo"
              value={variant}
              onChange={(e) => {
                setVariant(e.target.value)
                setValue({})
              }}
            >
              {variants.map((v) => (
                <option key={v} value={v}>
                  {v}
                </option>
              ))}
            </Select>
          )}
          <Button size="xs" variant="ghost" onClick={() => setAsJson(!asJson)}>
            {asJson ? 'Ver como formulario' : 'Editar como JSON'}
          </Button>
        </div>
      </div>
      {asJson || !schema ? (
        <JsonField
          id={`reinf-json-${design.id}`}
          label="Refuerzo (JSON)"
          value={value}
          rows={12}
          onChange={(v) => setValue(isObj(v) ? (v as JsonObject) : {})}
        />
      ) : (
        <SchemaForm
          key={variant}
          schema={schema}
          value={value}
          onChange={setValue}
          idPrefix={`reinf-${design.id.slice(0, 6)}`}
        />
      )}
      <div className="flex justify-end gap-2">
        <Button size="sm" variant="ghost" onClick={() => setEditing(false)}>
          Cancelar
        </Button>
        <Button size="sm" loading={busy} onClick={() => void submit()}>
          Verificar refuerzo
        </Button>
      </div>
    </Card>
  )
}
