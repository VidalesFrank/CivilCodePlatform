'use client'

import { CopySettingsDialog } from '@/components/design/CopySettingsDialog'
import { DesignStatusBadge } from '@/components/design/DesignResults'
import { Breadcrumb } from '@/components/shell/Breadcrumb'
import {
  type ElementDesignSummary,
  type Project,
  apiErrorMessage,
  elementDesigns as designsApi,
  organizations as orgsApi,
  projects as projectsApi,
} from '@/lib/api'
import { MODULES, MODULE_GROUPS, moduleLabel } from '@/lib/design-modules'
import { findOrCreateQuickProject, isQuickProject } from '@/lib/quick-checks'
import {
  Alert,
  Button,
  Card,
  CardContent,
  CardHeader,
  CardTitle,
  PageBody,
  PageHeader,
  Spinner,
  buttonVariants,
} from '@civilcode/ui'
import Link from 'next/link'
import { useRouter } from 'next/navigation'
import { useCallback, useEffect, useState } from 'react'

/**
 * «Chequeos rápidos»: cualquier módulo sin modelo, con entrada manual. Se guardan en el proyecto
 * personal «Chequeos rápidos» (se crea la primera vez que se usa).
 */
export default function QuickChecksPage() {
  const router = useRouter()
  const [project, setProject] = useState<Project | null>(null)
  const [recent, setRecent] = useState<ElementDesignSummary[]>([])
  const [opening, setOpening] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [copyOpen, setCopyOpen] = useState(false)

  const find = useCallback(async () => {
    try {
      const orgs = await orgsApi.list()
      const org = orgs.find((o) => o.is_personal) ?? orgs[0]
      if (!org) return
      const list = await projectsApi.list(org.id)
      const qc = list.find(isQuickProject) ?? null
      setProject(qc)
      if (qc) setRecent(await designsApi.list(qc.id, { limit: 8 }))
    } catch (e) {
      setError(apiErrorMessage(e))
    }
  }, [])

  useEffect(() => {
    void find()
  }, [find])

  async function ensure(): Promise<Project | null> {
    if (project) return project
    try {
      const p = await findOrCreateQuickProject()
      setProject(p)
      return p
    } catch (e) {
      setError(apiErrorMessage(e))
      return null
    }
  }

  async function open(type: string) {
    setOpening(type)
    const p = await ensure()
    if (p) router.push(`/projects/${p.id}/design/${type}?mode=manual`)
    else setOpening(null)
  }

  return (
    <div>
      <PageHeader
        breadcrumb={
          <Breadcrumb
            items={[{ href: '/dashboard', label: 'Inicio' }, { label: 'Chequeos rápidos' }]}
          />
        }
        title="Chequeos rápidos"
        description="Verifique un solo elemento sin importar un modelo: digite la geometría y pegue las fuerzas desde Excel. Mismo motor, mismo resultado y misma memoria que en un proyecto completo."
        actions={
          <>
            <Button
              variant="outline"
              size="sm"
              onClick={async () => {
                if (await ensure()) setCopyOpen(true)
              }}
            >
              Copiar datos base de un proyecto
            </Button>
            {project && (
              <Link
                href={`/projects/${project.id}?tab=base`}
                className={buttonVariants({ variant: 'ghost', size: 'sm' })}
              >
                Editar datos base
              </Link>
            )}
          </>
        }
      />
      <PageBody>
        {error && <Alert variant="danger">{error}</Alert>}
        <Alert variant="info" title="Datos base del chequeo">
          Los chequeos usan los datos base del espacio «Chequeos rápidos» (sismo, materiales,
          suelo). Cópielos de un proyecto existente o digítelos en cada formulario.
        </Alert>

        {MODULE_GROUPS.map((g) => (
          <section key={g.id}>
            <h2 className="mb-2.5 font-semibold text-fg text-sm">{g.label}</h2>
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
              {MODULES.filter((m) => m.group === g.id).map((m) => (
                <Card key={m.type} interactive>
                  <button
                    type="button"
                    onClick={() => void open(m.type)}
                    disabled={opening !== null}
                    className="flex h-full w-full flex-col gap-1.5 rounded-xl p-4 text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cc-cyan-500"
                  >
                    <span className="flex items-center justify-between gap-2">
                      <span className="font-semibold text-fg">{m.label}</span>
                      {opening === m.type ? (
                        <Spinner />
                      ) : (
                        <span className="text-accent text-xs">Verificar →</span>
                      )}
                    </span>
                    <span className="text-fg-muted text-xs">{m.description}</span>
                    <span className="mt-1 text-fg-subtle text-xs">Necesita: {m.needs}</span>
                  </button>
                </Card>
              ))}
            </div>
          </section>
        ))}

        {project && recent.length > 0 && (
          <Card>
            <CardHeader>
              <CardTitle>Últimos chequeos</CardTitle>
            </CardHeader>
            <CardContent>
              <ul className="divide-y divide-line rounded-lg border border-line">
                {recent.map((d) => (
                  <li key={d.id}>
                    <Link
                      href={`/projects/${project.id}/design/${d.element_type}?mode=manual&design=${d.id}`}
                      className="flex flex-wrap items-center gap-3 px-3 py-2 text-sm hover:bg-surface-2"
                    >
                      <DesignStatusBadge status={d.status} />
                      <span className="font-medium text-fg">{moduleLabel(d.element_type)}</span>
                      <span className="text-fg-muted">{d.label}</span>
                      <span className="ml-auto text-fg-subtle text-xs">
                        {new Date(d.created_at).toLocaleString('es-CO', { hour12: false })}
                      </span>
                    </Link>
                  </li>
                ))}
              </ul>
            </CardContent>
          </Card>
        )}
      </PageBody>

      {project && (
        <CopySettingsDialog
          open={copyOpen}
          onOpenChange={setCopyOpen}
          targetProjectId={project.id}
        />
      )}
    </div>
  )
}
