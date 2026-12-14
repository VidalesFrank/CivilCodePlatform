'use client'

import { type ElementDesignSummary, elementDesigns as designsApi } from '@/lib/api'
import { DESIGN_STATUS_META, isFinal, moduleLabel } from '@/lib/design-modules'
import {
  Alert,
  Badge,
  Button,
  Card,
  CardContent,
  CardHeader,
  CardTitle,
  ProgressBar,
  StatusDot,
  buttonVariants,
} from '@civilcode/ui'
import Link from 'next/link'
import { useCallback, useEffect, useState } from 'react'

export interface BatchItem {
  type: string
  batch_id: string | null
  error?: string
}

export interface StoredBatch {
  launchedAt: string
  revisionId: string | null
  items: BatchItem[]
}

const KEY = (projectId: string) => `cc-design-batch:${projectId}`

export function loadStoredBatch(projectId: string): StoredBatch | null {
  try {
    const raw = localStorage.getItem(KEY(projectId))
    return raw ? (JSON.parse(raw) as StoredBatch) : null
  } catch {
    return null
  }
}

export function storeBatch(projectId: string, b: StoredBatch | null) {
  try {
    if (b) localStorage.setItem(KEY(projectId), JSON.stringify(b))
    else localStorage.removeItem(KEY(projectId))
  } catch {
    // ignore
  }
}

/** Tablero de «Diseñar proyecto»: un lote por módulo, consultado por batch_id. */
export function BatchBoard({
  projectId,
  batch,
  onClose,
}: {
  projectId: string
  batch: StoredBatch
  onClose: () => void
}) {
  const [rows, setRows] = useState<Record<string, ElementDesignSummary[]>>({})

  const poll = useCallback(async () => {
    const entries = await Promise.all(
      batch.items
        .filter((i) => i.batch_id)
        .map(async (i) => {
          try {
            const list = await designsApi.list(projectId, {
              batch_id: i.batch_id ?? undefined,
              limit: 1000,
            })
            return [i.type, list] as const
          } catch {
            return [i.type, [] as ElementDesignSummary[]] as const
          }
        }),
    )
    setRows(Object.fromEntries(entries))
    return entries
  }, [batch, projectId])

  const [done, setDone] = useState(false)
  useEffect(() => {
    let alive = true
    let timer: ReturnType<typeof setTimeout>
    const tick = async () => {
      const entries = await poll()
      if (!alive) return
      const finished = entries.every(([, l]) => l.length > 0 && l.every((r) => isFinal(r.status)))
      setDone(finished)
      if (!finished) timer = setTimeout(tick, 2000)
    }
    void tick()
    return () => {
      alive = false
      clearTimeout(timer)
    }
  }, [poll])

  const revQ = batch.revisionId ? `?rev=${batch.revisionId}` : ''

  return (
    <Card>
      <CardHeader className="pb-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <CardTitle>Diseño del proyecto</CardTitle>
            <p className="text-fg-muted text-xs">
              Lanzado {new Date(batch.launchedAt).toLocaleString('es-CO', { hour12: false })} ·{' '}
              {done ? 'terminado' : 'en curso, se actualiza solo'}
            </p>
          </div>
          <Button size="xs" variant="ghost" onClick={onClose}>
            Ocultar tablero
          </Button>
        </div>
      </CardHeader>
      <CardContent>
        <ul className="divide-y divide-line rounded-lg border border-line">
          {batch.items.map((item) => {
            const list = rows[item.type] ?? []
            const c = { ok: 0, warn: 0, fail: 0, error: 0, running: 0, pending: 0 }
            for (const r of list) c[r.status] = (c[r.status] ?? 0) + 1
            const total = list.length
            const finished = total > 0 && list.every((r) => isFinal(r.status))
            return (
              <li key={item.type} className="space-y-2 px-4 py-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <StatusDot
                      tone={
                        item.error
                          ? 'danger'
                          : !finished
                            ? 'info'
                            : c.fail + c.error > 0
                              ? 'danger'
                              : c.warn > 0
                                ? 'warning'
                                : 'success'
                      }
                      pulse={!item.error && !finished}
                    />
                    <span className="font-semibold text-fg text-sm">{moduleLabel(item.type)}</span>
                    <span className="font-mono text-fg-muted text-xs">
                      {item.error ? '' : `${total} ${total === 1 ? 'diseño' : 'diseños'}`}
                    </span>
                  </div>
                  <div className="flex flex-wrap items-center gap-1.5">
                    {(['ok', 'warn', 'fail', 'error', 'running', 'pending'] as const).map((s) =>
                      c[s] ? (
                        <Badge key={s} variant={DESIGN_STATUS_META[s].badge}>
                          {c[s]} {DESIGN_STATUS_META[s].label.toLowerCase()}
                        </Badge>
                      ) : null,
                    )}
                    {!item.error && (
                      <Link
                        href={`/projects/${projectId}/design/${item.type}${revQ}`}
                        className={buttonVariants({ variant: 'link', size: 'xs' })}
                      >
                        Ver resultados →
                      </Link>
                    )}
                  </div>
                </div>
                {item.error ? (
                  <Alert variant="danger">{item.error}</Alert>
                ) : (
                  <ProgressBar
                    size="sm"
                    max={Math.max(total, 1)}
                    label={`Progreso de ${moduleLabel(item.type)}`}
                    segments={[
                      { value: c.ok, tone: 'success', label: 'Cumple' },
                      { value: c.warn, tone: 'warning', label: 'Revisar' },
                      { value: c.fail + c.error, tone: 'danger', label: 'No cumple / error' },
                      { value: c.running, tone: 'info', label: 'Calculando' },
                    ]}
                  />
                )}
              </li>
            )
          })}
        </ul>
      </CardContent>
    </Card>
  )
}
