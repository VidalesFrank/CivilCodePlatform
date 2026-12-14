'use client'

import {
  type ResultsListing,
  type TableLoaded,
  apiErrorMessage,
  revisionResults as resultsApi,
} from '@/lib/api'
import {
  Alert,
  Badge,
  Button,
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
  Skeleton,
  StatusDot,
  useToast,
} from '@civilcode/ui'
import { useCallback, useEffect, useRef, useState } from 'react'

const PKG_STATUS: Record<string, { label: string; v: 'info' | 'success' | 'danger' | 'neutral' }> =
  {
    queued: { label: 'En cola', v: 'info' },
    importing: { label: 'Leyendo', v: 'info' },
    loaded: { label: 'Cargado', v: 'success' },
    invalid: { label: 'Inválido', v: 'danger' },
  }

/**
 * Paquetes de tablas de resultados ETABS de una revisión (flujo §4): un .xlsx con una o varias
 * tablas; CivilCode detecta cuáles trae y actualiza el semáforo de todos los módulos.
 */
export function ResultsPackagesCard({
  revisionId,
  onChanged,
}: {
  revisionId: string
  /** Se llama cuando un paquete termina de leerse (para refrescar el semáforo). */
  onChanged?: () => void
}) {
  const { toast } = useToast()
  const [data, setData] = useState<ResultsListing | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [uploading, setUploading] = useState(false)
  const fileRef = useRef<HTMLInputElement>(null)
  const wasBusy = useRef(false)

  const load = useCallback(async () => {
    try {
      const d = await resultsApi.list(revisionId)
      setData(d)
      setError(null)
      return d
    } catch (e) {
      setError(apiErrorMessage(e))
      return null
    }
  }, [revisionId])

  useEffect(() => {
    void load()
  }, [load])

  const busy = data?.packages.some((p) => p.status === 'queued' || p.status === 'importing')
  useEffect(() => {
    if (busy) {
      wasBusy.current = true
      const t = setInterval(() => void load(), 2000)
      return () => clearInterval(t)
    }
    if (wasBusy.current) {
      wasBusy.current = false
      onChanged?.()
    }
  }, [busy, load, onChanged])

  async function upload(file: File) {
    setUploading(true)
    try {
      await resultsApi.upload(revisionId, file)
      toast({ title: 'Paquete subido', description: 'Detectando tablas…' })
      await load()
    } catch (e) {
      toast({ title: 'No se pudo subir', description: apiErrorMessage(e), variant: 'danger' })
    } finally {
      setUploading(false)
      if (fileRef.current) fileRef.current.value = ''
    }
  }

  const tables = Object.entries(data?.tables ?? {}) as [string, TableLoaded][]

  return (
    <Card>
      <CardHeader>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <CardTitle>Tablas de resultados ETABS</CardTitle>
            <CardDescription>
              En ETABS: <span className="font-mono">Display › Show Tables…</span>, marque las tablas
              que piden los módulos, elija las combinaciones y exporte a Excel (kN, m). Un archivo
              puede traer varias tablas.
            </CardDescription>
          </div>
          <input
            ref={fileRef}
            type="file"
            accept=".xlsx,.xlsm"
            className="hidden"
            onChange={(e) => {
              const f = e.target.files?.[0]
              if (f) void upload(f)
            }}
          />
          <Button
            variant="secondary"
            size="sm"
            loading={uploading}
            onClick={() => fileRef.current?.click()}
          >
            Subir paquete .xlsx
          </Button>
        </div>
      </CardHeader>
      <CardContent className="space-y-4">
        {error && <Alert variant="danger">{error}</Alert>}
        {!data ? (
          <Skeleton className="h-24 w-full" />
        ) : (
          <>
            <ul className="grid gap-2 sm:grid-cols-2">
              {tables.map(([name, t]) => (
                <li
                  key={name}
                  className="flex items-start gap-2.5 rounded-lg border border-line px-3 py-2"
                >
                  <StatusDot tone={t.loaded ? 'success' : 'neutral'} className="mt-1" />
                  <div className="min-w-0">
                    <p className="font-mono text-[12px] text-fg">{name}</p>
                    <p className="truncate text-fg-muted text-xs" title={t.detail}>
                      {t.loaded ? t.detail : 'No cargada'}
                    </p>
                  </div>
                </li>
              ))}
            </ul>
            {data.packages.length > 0 && (
              <div>
                <p className="cc-label-mono mb-1.5 text-[10px]">Paquetes subidos</p>
                <ul className="divide-y divide-line rounded-lg border border-line">
                  {data.packages.map((p) => {
                    const st = PKG_STATUS[p.status] ?? { label: p.status, v: 'neutral' as const }
                    return (
                      <li
                        key={p.id}
                        className="flex flex-wrap items-center gap-3 px-3 py-2 text-sm"
                      >
                        <Badge variant={st.v}>{st.label}</Badge>
                        <span className="font-mono text-[12px] text-fg">{p.filename}</span>
                        <span
                          className="min-w-0 flex-1 truncate text-fg-muted text-xs"
                          title={p.notes ?? ''}
                        >
                          {Object.keys(p.tables ?? {}).join(' · ') || p.notes}
                        </span>
                      </li>
                    )
                  })}
                </ul>
              </div>
            )}
          </>
        )}
      </CardContent>
    </Card>
  )
}
