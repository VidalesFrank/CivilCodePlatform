'use client'

import { DesignSettingsForm } from '@/components/design/DesignSettingsForm'
import { revisionStatusText } from '@/components/design/useProjectRevisions'
import { UploadWizard } from '@/components/project/BuildingsPanel'
import { Breadcrumb } from '@/components/shell/Breadcrumb'
import { CheckIcon } from '@/components/shell/nav-icons'
import {
  type Building,
  type BuildingRevision,
  type DesignSettingsPublic,
  type Project,
  type ValorResuelto,
  apiErrorMessage,
  buildings as buildingsApi,
  projects as projectsApi,
} from '@/lib/api'
import {
  Alert,
  Badge,
  Button,
  Card,
  CardContent,
  CardHeader,
  CardTitle,
  PageBody,
  PageHeader,
  Skeleton,
  Spinner,
  StatusDot,
  buttonVariants,
} from '@civilcode/ui'
import Link from 'next/link'
import { useRouter, useSearchParams } from 'next/navigation'
import { Suspense, use, useEffect, useState } from 'react'

type Step = 1 | 2 | 3 | 4

const STEPS: { n: Step; label: string }[] = [
  { n: 1, label: 'Información general' },
  { n: 2, label: 'Datos base de diseño' },
  { n: 3, label: 'Modelo .e2k' },
  { n: 4, label: 'Listo' },
]

export default function ProjectSetupPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params)
  return (
    <Suspense fallback={null}>
      <SetupWizard projectId={id} />
    </Suspense>
  )
}

function SetupWizard({ projectId }: { projectId: string }) {
  const router = useRouter()
  const search = useSearchParams()
  const initial = Number(search?.get('step') ?? 2)
  const [step, setStepState] = useState<Step>(initial >= 1 && initial <= 4 ? (initial as Step) : 2)
  const [project, setProject] = useState<Project | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [settings, setSettings] = useState<DesignSettingsPublic | null>(null)
  const [existing, setExisting] = useState<Building[]>([])
  const [uploaded, setUploaded] = useState<{ buildingId: string; revisionId: string } | null>(null)
  const [revision, setRevision] = useState<BuildingRevision | null>(null)

  function setStep(s: Step) {
    setStepState(s)
    router.replace(`/projects/${projectId}/setup?step=${s}`, { scroll: false })
  }

  useEffect(() => {
    projectsApi
      .get(projectId)
      .then(setProject)
      .catch((e) => setError(apiErrorMessage(e)))
    buildingsApi
      .listByProject(projectId)
      .then(setExisting)
      .catch(() => setExisting([]))
  }, [projectId])

  // Seguimiento de la importación del .e2k.
  useEffect(() => {
    if (!uploaded) return
    let alive = true
    const tick = async () => {
      try {
        const b = await buildingsApi.get(uploaded.buildingId)
        const r = b.revisions.find((x) => x.id === uploaded.revisionId) ?? null
        if (!alive) return
        setRevision(r)
        if (r && (r.status === 'queued' || r.status === 'importing' || r.status === 'draft'))
          setTimeout(tick, 2000)
      } catch {
        if (alive) setTimeout(tick, 4000)
      }
    }
    void tick()
    return () => {
      alive = false
    }
  }, [uploaded])

  if (error)
    return (
      <PageBody>
        <Alert variant="danger" title="No se pudo abrir el proyecto">
          {error}
        </Alert>
      </PageBody>
    )

  if (!project)
    return (
      <PageBody>
        <Skeleton className="h-24 w-full" />
        <Skeleton className="h-64 w-full" />
      </PageBody>
    )

  const importing = revision && ['queued', 'importing', 'draft'].includes(revision.status)

  return (
    <div>
      <PageHeader
        width="md"
        breadcrumb={
          <Breadcrumb
            items={[
              { href: '/dashboard', label: 'Inicio' },
              { href: '/projects', label: 'Proyectos' },
              { href: `/projects/${projectId}`, label: project.code },
              { label: 'Configurar' },
            ]}
          />
        }
        title="Configurar el proyecto"
        description="Datos base que heredan todos los módulos y el modelo .e2k como geometría base. Puede omitir cualquier paso y completarlo después desde el proyecto."
      >
        <div className="cc-wizard-progress mt-5">
          {STEPS.map((s, i) => {
            const state: 'done' | 'active' | 'todo' =
              s.n < step ? 'done' : s.n === step ? 'active' : 'todo'
            return (
              <div key={s.n} className="cc-wizard-progress-step">
                <button
                  type="button"
                  onClick={() => s.n !== 1 && setStep(s.n)}
                  disabled={s.n === 1}
                  className="flex min-w-0 items-center gap-2 disabled:cursor-default"
                >
                  <span className="cc-wizard-step-num" data-state={state}>
                    {state === 'done' ? <CheckIcon size={13} /> : s.n}
                  </span>
                  <span className="cc-wizard-step-label hidden sm:inline" data-state={state}>
                    {s.label}
                  </span>
                </button>
                {i < STEPS.length - 1 && (
                  <span className="cc-wizard-step-bar" data-filled={s.n < step} />
                )}
              </div>
            )
          })}
        </div>
      </PageHeader>

      <PageBody width="md">
        {step === 2 && (
          <>
            <Card>
              <CardContent className="flex flex-wrap items-center justify-between gap-3 pt-5">
                <div className="flex items-center gap-3">
                  <StatusDot tone="success" />
                  <div>
                    <p className="font-semibold text-fg text-sm">
                      {project.code} · {project.name}
                    </p>
                    <p className="text-fg-muted text-xs">
                      {[project.client, project.location].filter(Boolean).join(' · ') ||
                        'Información general guardada'}
                    </p>
                  </div>
                </div>
                <Badge variant="success">Paso 1 completo</Badge>
              </CardContent>
            </Card>
            <DesignSettingsForm
              projectId={projectId}
              submitLabel="Guardar y continuar"
              onSaved={(s) => {
                setSettings(s)
                setStep(3)
              }}
              extraActions={
                <Button variant="ghost" onClick={() => setStep(3)}>
                  Omitir por ahora
                </Button>
              }
            />
          </>
        )}

        {step === 3 && (
          <>
            <Alert variant="info" title="El .e2k es la geometría base del proyecto">
              En ETABS: <span className="font-mono">File › Export › ETABS .e2k Text File</span>.
              Trae pisos, ejes, nudos, pórticos, losas, muros, secciones, ejes locales, piers y las
              definiciones de combinaciones. Las fuerzas (tablas de resultados) se suben después,
              desde el panel de diseño, cuando cada módulo las pida.
            </Alert>
            {!uploaded ? (
              <Card>
                <UploadWizard
                  projectId={projectId}
                  existingBuildings={existing}
                  onClose={() => setStep(4)}
                  onDone={(u) => setUploaded(u)}
                />
              </Card>
            ) : (
              <Card>
                <CardHeader>
                  <CardTitle>Importación del modelo</CardTitle>
                </CardHeader>
                <CardContent className="space-y-3">
                  <div className="flex items-center gap-3 text-sm">
                    {importing ? (
                      <Spinner />
                    ) : (
                      <StatusDot tone={revision?.status === 'imported' ? 'success' : 'danger'} />
                    )}
                    <span className="text-fg">
                      Revisión {revision ? `#${revision.revision_number}` : ''}:{' '}
                      <strong>{revision ? revisionStatusText(revision.status) : 'en cola'}</strong>
                    </span>
                  </div>
                  {revision?.notes && (
                    <p className="whitespace-pre-wrap font-mono text-fg-muted text-xs">
                      {revision.notes}
                    </p>
                  )}
                  {revision?.status === 'invalid' && (
                    <Alert variant="danger">
                      El archivo no se pudo importar. Revise las notas y vuelva a intentarlo desde
                      la pestaña «Modelo 3D» del proyecto.
                    </Alert>
                  )}
                </CardContent>
              </Card>
            )}
            <div className="flex justify-between gap-2">
              <Button variant="ghost" onClick={() => setStep(2)}>
                Atrás
              </Button>
              <div className="flex gap-2">
                {!uploaded && (
                  <Button variant="outline" onClick={() => setStep(4)}>
                    Omitir: trabajaré con entrada manual
                  </Button>
                )}
                {uploaded && (
                  <Button onClick={() => setStep(4)} disabled={Boolean(importing)}>
                    {importing ? 'Importando…' : 'Continuar'}
                  </Button>
                )}
              </div>
            </div>
          </>
        )}

        {step === 4 && <DoneStep projectId={projectId} settings={settings} revision={revision} />}
      </PageBody>
    </div>
  )
}

function DoneStep({
  projectId,
  settings,
  revision,
}: {
  projectId: string
  settings: DesignSettingsPublic | null
  revision: BuildingRevision | null
}) {
  const v = (g: 'sismo' | 'suelo', k: string) =>
    (settings?.resuelto?.[g]?.[k] as ValorResuelto | undefined)?.valor
  return (
    <Card>
      <CardHeader>
        <CardTitle>Proyecto listo para diseñar</CardTitle>
      </CardHeader>
      <CardContent className="space-y-5">
        <ul className="space-y-2 text-sm">
          <li className="flex items-center gap-2">
            <StatusDot tone="success" /> Información general
          </li>
          <li className="flex items-center gap-2">
            <StatusDot tone={settings ? 'success' : 'warning'} />
            {settings
              ? `Datos base: ${settings.municipio ? `${settings.municipio.municipio} · ` : ''}disipación ${String(v('sismo', 'disipacion') ?? '—')}`
              : 'Datos base sin completar (puede hacerlo en la pestaña «Datos base»)'}
          </li>
          <li className="flex items-center gap-2">
            <StatusDot tone={revision?.status === 'imported' ? 'success' : 'warning'} />
            {revision
              ? `Modelo: revisión #${revision.revision_number} ${revisionStatusText(revision.status)}`
              : 'Sin modelo .e2k: los módulos funcionan con entrada manual'}
          </li>
        </ul>
        <p className="text-fg-muted text-sm">
          En el panel de diseño cada módulo (zapatas, columnas, vigas, nervios…) le indica qué
          tablas de ETABS o datos necesita. Cuando estén listos, use «Diseñar proyecto» para
          lanzarlos en un solo lote.
        </p>
        <div className="flex flex-wrap gap-2">
          <Link href={`/projects/${projectId}?tab=design`} className={buttonVariants()}>
            Ir al panel de diseño
          </Link>
          <Link
            href={`/projects/${projectId}?tab=model`}
            className={buttonVariants({ variant: 'outline' })}
          >
            Ver modelo 3D
          </Link>
        </div>
      </CardContent>
    </Card>
  )
}
