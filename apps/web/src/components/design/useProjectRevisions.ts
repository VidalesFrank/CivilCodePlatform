'use client'

import { type BuildingDetail, type BuildingRevision, buildings as buildingsApi } from '@/lib/api'
import { useCallback, useEffect, useState } from 'react'

export interface RevisionOption {
  building: BuildingDetail
  revision: BuildingRevision
  label: string
}

/** Edificios del proyecto con sus revisiones (para elegir la revisión a diseñar). */
export function useProjectRevisions(projectId: string | null) {
  const [buildings, setBuildings] = useState<BuildingDetail[]>([])
  const [loading, setLoading] = useState(true)

  const reload = useCallback(async () => {
    if (!projectId) {
      setBuildings([])
      setLoading(false)
      return
    }
    try {
      const list = await buildingsApi.listByProject(projectId)
      const details = await Promise.all(list.map((b) => buildingsApi.get(b.id)))
      setBuildings(details)
    } catch {
      setBuildings([])
    } finally {
      setLoading(false)
    }
  }, [projectId])

  useEffect(() => {
    void reload()
  }, [reload])

  const options: RevisionOption[] = buildings.flatMap((b) =>
    b.revisions.map((r) => ({
      building: b,
      revision: r,
      label: `${b.name} · rev. ${r.revision_number}${r.id === b.active_revision_id ? ' (activa)' : ''}`,
    })),
  )

  /** Revisión por defecto: la activa importada del primer edificio, o la última importada. */
  const defaultRevisionId =
    buildings
      .map((b) => b.revisions.find((r) => r.id === b.active_revision_id && r.status === 'imported'))
      .find(Boolean)?.id ??
    options.find((o) => o.revision.status === 'imported')?.revision.id ??
    null

  return { buildings, options, defaultRevisionId, loading, reload }
}

const REV_STATUS: Record<string, string> = {
  draft: 'borrador',
  queued: 'en cola',
  importing: 'importando',
  imported: 'importada',
  invalid: 'inválida',
  failed: 'fallida',
}

export function revisionStatusText(status: string): string {
  return REV_STATUS[status] ?? status
}
