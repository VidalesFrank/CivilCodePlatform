'use client'

import {
  type CombinationItem,
  type ComboRole,
  apiErrorMessage,
  combinations as combosApi,
} from '@/lib/api'
import {
  Alert,
  Badge,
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
import { useCallback, useEffect, useState } from 'react'

const ROLE_LABEL: Record<ComboRole, string> = {
  service: 'Servicio',
  factored: 'Mayorada',
  component: 'Componente',
  mixed: 'Mixta',
  unknown: 'Sin clasificar',
}

/**
 * Combinaciones del .e2k con su clasificación automática (servicio / mayorada / sísmica) y la
 * corrección del ingeniero (null = vuelve a la automática).
 */
export function CombinationsEditor({
  revisionId,
  onChanged,
}: {
  revisionId: string
  onChanged?: () => void
}) {
  const { toast } = useToast()
  const [list, setList] = useState<CombinationItem[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [saving, setSaving] = useState<string | null>(null)

  const load = useCallback(async () => {
    try {
      const r = await combosApi.list(revisionId)
      setList(r.combinations)
    } catch (e) {
      setError(apiErrorMessage(e))
    }
  }, [revisionId])

  useEffect(() => {
    void load()
  }, [load])

  async function patch(
    c: CombinationItem,
    change: { role?: ComboRole | null; seismic?: boolean | null },
  ) {
    const cur = c.override ?? {}
    const role = 'role' in change ? change.role : cur.role
    const seismic = 'seismic' in change ? change.seismic : cur.seismic
    const next: { role?: ComboRole; seismic?: boolean } = {
      ...(role != null ? { role } : {}),
      ...(seismic != null ? { seismic } : {}),
    }
    setSaving(c.name)
    try {
      const r = await combosApi.override(revisionId, {
        [c.name]: Object.keys(next).length ? next : null,
      })
      setList(r.combinations)
      onChanged?.()
    } catch (e) {
      toast({ title: 'No se pudo guardar', description: apiErrorMessage(e), variant: 'danger' })
    } finally {
      setSaving(null)
    }
  }

  const auto = (c: CombinationItem) => {
    const cl = (c.classification ?? {}) as { role?: ComboRole; seismic?: boolean }
    return cl
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Combinaciones de carga</CardTitle>
        <CardDescription>
          Definidas en el .e2k y clasificadas solas. Corrija el rol o la marca sísmica si la
          clasificación automática no corresponde; «Automático» vuelve a la del .e2k.
        </CardDescription>
      </CardHeader>
      <CardContent>
        {error && <Alert variant="danger">{error}</Alert>}
        {!list ? (
          <Skeleton className="h-32 w-full" />
        ) : list.length === 0 ? (
          <Alert variant="warning">
            La revisión no trae definiciones de combinaciones ($ LOAD COMBINATIONS): los módulos las
            infieren por el nombre de las tablas de resultados.
          </Alert>
        ) : (
          <div className="max-h-[28rem] overflow-auto rounded-lg border border-line">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Combinación</TableHead>
                  <TableHead>Automática</TableHead>
                  <TableHead>Rol</TableHead>
                  <TableHead>Sísmica</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {list.map((c) => {
                  const a = auto(c)
                  return (
                    <TableRow key={c.id}>
                      <TableCell className="font-mono text-[12px]">
                        {c.name}
                        {(c.effective.overridden?.length ?? 0) > 0 && (
                          <Badge variant="info" className="ml-2">
                            corregida
                          </Badge>
                        )}
                      </TableCell>
                      <TableCell className="text-fg-muted text-xs">
                        {a.role ? ROLE_LABEL[a.role] : '—'}
                        {a.seismic ? ' · sísmica' : ''}
                      </TableCell>
                      <TableCell>
                        <Select
                          selectSize="sm"
                          aria-label={`Rol de ${c.name}`}
                          disabled={saving === c.name}
                          value={c.override?.role ?? ''}
                          onChange={(e) =>
                            void patch(c, { role: (e.target.value || null) as ComboRole | null })
                          }
                        >
                          <option value="">Automático</option>
                          {(Object.keys(ROLE_LABEL) as ComboRole[]).map((r) => (
                            <option key={r} value={r}>
                              {ROLE_LABEL[r]}
                            </option>
                          ))}
                        </Select>
                      </TableCell>
                      <TableCell>
                        <Select
                          selectSize="sm"
                          aria-label={`Sísmica ${c.name}`}
                          disabled={saving === c.name}
                          value={
                            c.override?.seismic == null ? '' : c.override.seismic ? 'si' : 'no'
                          }
                          onChange={(e) =>
                            void patch(c, {
                              seismic: e.target.value === '' ? null : e.target.value === 'si',
                            })
                          }
                        >
                          <option value="">Automático</option>
                          <option value="si">Sí</option>
                          <option value="no">No</option>
                        </Select>
                      </TableCell>
                    </TableRow>
                  )
                })}
              </TableBody>
            </Table>
          </div>
        )}
      </CardContent>
    </Card>
  )
}
