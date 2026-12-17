'use client'

import {
  type SectionCatalogEntry,
  type SectionKind,
  type SectionsCatalog,
  apiErrorMessage,
  designSettings as settingsApi,
  despieceVigasPro as despieceApi,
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
  Select,
  Skeleton,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
  useToast,
} from '@civilcode/ui'
import { useCallback, useEffect, useMemo, useState } from 'react'

const KIND_LABEL: Record<SectionKind, string> = {
  beam: 'Viga',
  joist: 'Nervio',
  column: 'Columna',
}

const SOURCE_LABEL: Record<SectionCatalogEntry['source'], string> = {
  override: 'Manual',
  prefix: 'Por prefijo',
  default: 'Por ancho',
  etabs: 'ETABS',
}

/**
 * Clasificación de secciones viga / nervio / columna para el despiece
 * profesional. El ingeniero marca manualmente qué secciones del modelo
 * ETABS son de vigas (prefijo V), nervios (N) o columnas (C); el adapter
 * TS usa esa clasificación para asignar combinaciones de carga distintas
 * (vigas: envolvente con sismo; nervios: sólo gravedad NSR-10 C.9.2.1)
 * y para filtrar qué grupos van a cada plano.
 */
export function SectionsClassifier({
  projectId,
  revisionId,
}: {
  projectId: string
  revisionId: string | null
}) {
  const { toast } = useToast()
  const [data, setData] = useState<SectionsCatalog | null>(null)
  const [draft, setDraft] = useState<Record<string, SectionKind>>({})
  const [loading, setLoading] = useState(false)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const load = useCallback(async () => {
    if (!revisionId) return
    setLoading(true)
    setError(null)
    try {
      const d = await despieceApi.catalog(projectId, revisionId)
      setData(d)
      setDraft(d.section_classification ?? {})
    } catch (e) {
      setError(apiErrorMessage(e))
    } finally {
      setLoading(false)
    }
  }, [projectId, revisionId])

  useEffect(() => {
    void load()
  }, [load])

  const dirty = useMemo(() => {
    if (!data) return false
    const base = data.section_classification ?? {}
    const keys = new Set([...Object.keys(base), ...Object.keys(draft)])
    for (const k of keys) {
      if ((base[k] ?? null) !== (draft[k] ?? null)) return true
    }
    return false
  }, [data, draft])

  const counts = useMemo(() => {
    const c = { beam: 0, joist: 0, column: 0 }
    for (const s of data?.sections ?? []) {
      const k = draft[s.name] ?? s.kind
      c[k] = (c[k] ?? 0) + 1
    }
    return c
  }, [data, draft])

  const onChangeKind = (sectionName: string, kind: SectionKind) => {
    setDraft((prev) => ({ ...prev, [sectionName]: kind }))
  }

  const onSave = async () => {
    if (!data) return
    setSaving(true)
    try {
      const prev = await settingsApi.get(projectId)
      const next = {
        ...prev.entrada,
        section_classification: draft,
      }
      await settingsApi.put(projectId, next)
      toast({ title: 'Clasificación guardada', variant: 'success' })
      await load()
    } catch (e) {
      toast({ title: 'No se pudo guardar', description: apiErrorMessage(e), variant: 'danger' })
    } finally {
      setSaving(false)
    }
  }

  const downloadDespiece = (kind: 'beam' | 'joist') => {
    if (!revisionId) return
    const url = despieceApi.exportUrl(projectId, {
      revisionId,
      layout: 'pliego',
      kind,
    })
    // Abre en la pestaña actual — el browser ofrece guardar porque el server
    // responde con Content-Disposition: attachment. El download toma ~15 s
    // porque corre upload + design + export en el TS backend.
    window.location.href = url
  }

  if (!revisionId) {
    return (
      <Alert variant="info">
        Importa primero una revisión ETABS (.xlsx) para ver las secciones del modelo.
      </Alert>
    )
  }

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader>
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <CardTitle>Clasificación de secciones</CardTitle>
              <CardDescription>
                Marca cuáles de las {data?.sections.length ?? 0} secciones del modelo son vigas
                principales, nervios o columnas. Las vigas se diseñan con envolvente sísmica; los
                nervios con combinaciones sólo de gravedad (NSR-10 C.9.2.1).
              </CardDescription>
            </div>
            <div className="flex gap-2">
              <Badge variant="info">Vigas: {counts.beam}</Badge>
              <Badge variant="neutral">Nervios: {counts.joist}</Badge>
              <Badge variant="neutral">Columnas: {counts.column}</Badge>
            </div>
          </div>
        </CardHeader>
        <CardContent>
          {error && (
            <Alert variant="danger" className="mb-3">
              {error}
            </Alert>
          )}
          {loading && !data ? (
            <div className="space-y-2">
              {[0, 1, 2].map((i) => (
                <Skeleton key={i} className="h-10" />
              ))}
            </div>
          ) : data && data.sections.length > 0 ? (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Sección</TableHead>
                  <TableHead className="text-right">b × h (m)</TableHead>
                  <TableHead className="text-right">f'c (MPa)</TableHead>
                  <TableHead>Tipo ETABS</TableHead>
                  <TableHead>Clasificación</TableHead>
                  <TableHead>Origen</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {data.sections.map((s) => {
                  const currentKind = draft[s.name] ?? s.kind
                  const changed = (data.section_classification[s.name] ?? s.kind) !== currentKind
                  return (
                    <TableRow key={s.name}>
                      <TableCell className="font-mono text-xs">{s.name}</TableCell>
                      <TableCell className="text-right font-mono text-xs">
                        {s.width_m.toFixed(2)} × {s.depth_m.toFixed(2)}
                      </TableCell>
                      <TableCell className="text-right font-mono text-xs">{s.fc_mpa}</TableCell>
                      <TableCell>
                        <Badge variant="neutral">{s.design_type}</Badge>
                      </TableCell>
                      <TableCell>
                        {s.design_type === 'Column' ? (
                          <Badge variant="neutral">{KIND_LABEL.column}</Badge>
                        ) : (
                          <Select
                            selectSize="sm"
                            value={currentKind}
                            onChange={(e) => onChangeKind(s.name, e.target.value as SectionKind)}
                          >
                            <option value="beam">Viga</option>
                            <option value="joist">Nervio</option>
                          </Select>
                        )}
                      </TableCell>
                      <TableCell>
                        <Badge variant={changed ? 'warning' : 'neutral'}>
                          {changed ? 'Modificado' : SOURCE_LABEL[s.source]}
                        </Badge>
                      </TableCell>
                    </TableRow>
                  )
                })}
              </TableBody>
            </Table>
          ) : (
            <Alert variant="info">No se detectaron secciones en el modelo.</Alert>
          )}
          <div className="mt-4 flex flex-wrap items-center justify-between gap-3">
            <p className="text-fg-muted text-xs">
              Los cambios se aplican al generar el próximo despiece. Combos de nervios detectados:{' '}
              <span className="font-mono">
                {data?.load_cases.filter((c) => !/(EX|EY|SISM|\/R)/i.test(c)).length ?? 0}
              </span>{' '}
              de {data?.load_cases.length ?? 0} casos.
            </p>
            <Button onClick={onSave} disabled={!dirty || saving}>
              {saving ? 'Guardando…' : 'Guardar clasificación'}
            </Button>
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Despiece profesional</CardTitle>
          <CardDescription>
            Descarga DWG generado por el motor de despiece. Cada tipo de elemento va en un plano
            separado; cuando descargues, el servidor corre upload → diseño → export (~15 s).
          </CardDescription>
        </CardHeader>
        <CardContent>
          <div className="flex flex-wrap gap-3">
            <Button
              variant="primary"
              onClick={() => downloadDespiece('beam')}
              disabled={!revisionId || counts.beam === 0 || dirty}
            >
              Descargar despiece de vigas ({counts.beam})
            </Button>
            <Button
              variant="secondary"
              onClick={() => downloadDespiece('joist')}
              disabled={!revisionId || counts.joist === 0 || dirty}
            >
              Descargar despiece de nervios ({counts.joist})
            </Button>
          </div>
          {dirty && (
            <p className="mt-3 text-fg-muted text-xs">
              Guarda la clasificación antes de descargar para que los planos reflejen los cambios.
            </p>
          )}
        </CardContent>
      </Card>
    </div>
  )
}
