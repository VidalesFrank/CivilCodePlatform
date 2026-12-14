'use client'

import { Breadcrumb } from '@/components/shell/Breadcrumb'
import {
  BuildingIcon,
  CheckIcon,
  ChevronLeftIcon,
  ChevronRightIcon,
  PlusIcon,
  SearchIcon,
  SparkleIcon,
} from '@/components/shell/nav-icons'
import {
  ApiError,
  type OrganizationWithRole,
  type OverviewStats,
  type Project,
  organizations as orgsApi,
  projects as projectsApi,
  stats as statsApi,
} from '@/lib/api'
import {
  PROJECT_PALETTES,
  projectPalette as hashColor,
  hashPaletteIndex,
  paletteByIndex,
  setPaletteOverride,
} from '@/lib/project-colors'
import {
  Alert,
  Badge,
  Button,
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
  EmptyState,
  FormField,
  Input,
  PageBody,
  PageHeader,
  Select,
  Skeleton,
  Textarea,
  cn,
} from '@civilcode/ui'
import Link from 'next/link'
import { useRouter, useSearchParams } from 'next/navigation'
import { Suspense, useEffect, useMemo, useState } from 'react'

type ModalState =
  | { kind: 'closed' }
  | { kind: 'create' }
  | { kind: 'edit'; project: Project }
  | { kind: 'delete'; project: Project }

type SortKey = 'name-asc' | 'name-desc' | 'code-asc' | 'activity-desc'
type ViewMode = 'grid' | 'list'

// useSearchParams() exige un límite de Suspense para que `next build` pueda
// prerenderizar la página (si no, falla con missing-suspense-with-csr-bailout).
export default function ProjectsPage() {
  return (
    <Suspense fallback={null}>
      <ProjectsPageContent />
    </Suspense>
  )
}

function ProjectsPageContent() {
  const router = useRouter()
  const searchParams = useSearchParams()
  const [orgs, setOrgs] = useState<OrganizationWithRole[]>([])
  const [projects, setProjects] = useState<Project[]>([])
  const [statsMap, setStatsMap] = useState<Record<string, OverviewStats>>({})
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [modal, setModal] = useState<ModalState>({ kind: 'closed' })

  const [query, setQuery] = useState('')
  const [sort, setSort] = useState<SortKey>('name-asc')
  const [view, setView] = useState<ViewMode>('grid')
  const [orgFilter, setOrgFilter] = useState<string>('all')

  async function reload() {
    try {
      const [orgList, projectList] = await Promise.all([orgsApi.list(), projectsApi.list()])
      setOrgs(orgList)
      setProjects(projectList)
      setLoading(false)
      const results = await Promise.all(
        projectList.map((p) => statsApi.overview(p.id).catch(() => null)),
      )
      const map: Record<string, OverviewStats> = {}
      projectList.forEach((p, i) => {
        const s = results[i]
        if (s) map[p.id] = s
      })
      setStatsMap(map)
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Error de red')
      setLoading(false)
    }
  }

  // biome-ignore lint/correctness/useExhaustiveDependencies: carga inicial única
  useEffect(() => {
    void reload()
  }, [])

  useEffect(() => {
    if (searchParams?.get('new') === '1') {
      setModal({ kind: 'create' })
      router.replace('/projects')
    }
  }, [searchParams, router])

  const close = () => setModal({ kind: 'closed' })
  const afterChange = async () => {
    close()
    await reload()
  }

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase()
    let items = [...projects]
    if (orgFilter !== 'all') items = items.filter((p) => p.organization_id === orgFilter)
    if (q) {
      items = items.filter(
        (p) =>
          p.name.toLowerCase().includes(q) ||
          p.code.toLowerCase().includes(q) ||
          (p.client ?? '').toLowerCase().includes(q) ||
          (p.location ?? '').toLowerCase().includes(q),
      )
    }
    items.sort((a, b) => {
      switch (sort) {
        case 'name-asc':
          return a.name.localeCompare(b.name)
        case 'name-desc':
          return b.name.localeCompare(a.name)
        case 'code-asc':
          return a.code.localeCompare(b.code)
        case 'activity-desc': {
          const sa = statsMap[a.id]?.recent_activity[0]?.created_at ?? ''
          const sb = statsMap[b.id]?.recent_activity[0]?.created_at ?? ''
          return sb.localeCompare(sa)
        }
      }
    })
    return items
  }, [projects, query, sort, orgFilter, statsMap])

  return (
    <div>
      <PageHeader
        width="xl"
        breadcrumb={
          <Breadcrumb items={[{ href: '/dashboard', label: 'Inicio' }, { label: 'Proyectos' }]} />
        }
        title="Proyectos"
        description="Crea, lista y abre los proyectos estructurales de tu organización."
        actions={
          <Button onClick={() => setModal({ kind: 'create' })} leadingIcon={<PlusIcon size={16} />}>
            Nuevo proyecto
          </Button>
        }
      />

      <PageBody width="xl" className="space-y-5">
        {error && <Alert variant="danger">{error}</Alert>}

        {!loading && projects.length > 0 && (
          <Toolbar
            query={query}
            onQuery={setQuery}
            sort={sort}
            onSort={setSort}
            view={view}
            onView={setView}
            orgs={orgs}
            orgFilter={orgFilter}
            onOrgFilter={setOrgFilter}
            total={projects.length}
            filteredCount={filtered.length}
            onCreate={() => setModal({ kind: 'create' })}
          />
        )}

        {loading ? (
          <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
            {[0, 1, 2].map((i) => (
              <Skeleton key={i} className="h-56 w-full" />
            ))}
          </div>
        ) : projects.length === 0 ? (
          <ProjectsEmpty onCreate={() => setModal({ kind: 'create' })} />
        ) : filtered.length === 0 ? (
          <EmptyState
            size="sm"
            icon={<SearchIcon size={20} />}
            title="Sin resultados"
            description="Prueba otro término o limpia los filtros."
            action={
              <Button
                variant="outline"
                size="sm"
                onClick={() => {
                  setQuery('')
                  setOrgFilter('all')
                }}
              >
                Limpiar filtros
              </Button>
            }
          />
        ) : view === 'grid' ? (
          <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
            {filtered.map((p, i) => (
              <ProjectCard
                key={p.id}
                project={p}
                orgName={orgs.find((o) => o.id === p.organization_id)?.name}
                stat={statsMap[p.id]}
                index={i}
                onEdit={() => setModal({ kind: 'edit', project: p })}
                onDelete={() => setModal({ kind: 'delete', project: p })}
              />
            ))}
          </div>
        ) : (
          <div className="overflow-hidden rounded-xl border border-line bg-surface">
            {filtered.map((p, i) => (
              <ProjectRow
                key={p.id}
                project={p}
                orgName={orgs.find((o) => o.id === p.organization_id)?.name}
                stat={statsMap[p.id]}
                isLast={i === filtered.length - 1}
                onEdit={() => setModal({ kind: 'edit', project: p })}
                onDelete={() => setModal({ kind: 'delete', project: p })}
              />
            ))}
          </div>
        )}

        <Dialog
          size={modal.kind === 'create' ? 'lg' : 'md'}
          open={modal.kind === 'create' || modal.kind === 'edit'}
          onOpenChange={(open) => !open && close()}
        >
          {modal.kind === 'create' && (
            <ProjectForm
              mode="create"
              organizations={orgs}
              onClose={close}
              onSubmitDone={afterChange}
              onCreated={(p) => router.push(`/projects/${p.id}/setup`)}
            />
          )}
          {modal.kind === 'edit' && (
            <ProjectForm
              mode="edit"
              organizations={orgs}
              project={modal.project}
              onClose={close}
              onSubmitDone={afterChange}
            />
          )}
        </Dialog>

        <Dialog size="sm" open={modal.kind === 'delete'} onOpenChange={(open) => !open && close()}>
          {modal.kind === 'delete' && (
            <DeleteConfirm project={modal.project} onClose={close} onDeleted={afterChange} />
          )}
        </Dialog>
      </PageBody>
    </div>
  )
}

function Toolbar({
  query,
  onQuery,
  sort,
  onSort,
  view,
  onView,
  orgs,
  orgFilter,
  onOrgFilter,
  total,
  filteredCount,
  onCreate,
}: {
  query: string
  onQuery: (q: string) => void
  sort: SortKey
  onSort: (s: SortKey) => void
  view: ViewMode
  onView: (v: ViewMode) => void
  orgs: OrganizationWithRole[]
  orgFilter: string
  onOrgFilter: (v: string) => void
  total: number
  filteredCount: number
  onCreate: () => void
}) {
  return (
    <div className="cc-toolbar">
      <label className="cc-toolbar-search">
        <SearchIcon size={15} aria-hidden="true" />
        <input
          type="text"
          placeholder="Buscar por nombre, código, cliente…"
          value={query}
          onChange={(e) => onQuery(e.target.value)}
          aria-label="Buscar proyectos"
        />
        {query && (
          <button
            type="button"
            onClick={() => onQuery('')}
            aria-label="Limpiar búsqueda"
            className="rounded px-1 text-fg-subtle hover:text-fg"
          >
            ×
          </button>
        )}
      </label>

      {orgs.length > 1 && (
        <select
          className="cc-toolbar-select"
          value={orgFilter}
          onChange={(e) => onOrgFilter(e.target.value)}
          aria-label="Filtrar por organización"
        >
          <option value="all">Todas las orgs</option>
          {orgs.map((o) => (
            <option key={o.id} value={o.id}>
              {o.name}
            </option>
          ))}
        </select>
      )}

      <select
        className="cc-toolbar-select"
        value={sort}
        onChange={(e) => onSort(e.target.value as SortKey)}
        aria-label="Ordenar"
      >
        <option value="name-asc">Nombre A-Z</option>
        <option value="name-desc">Nombre Z-A</option>
        <option value="code-asc">Código</option>
        <option value="activity-desc">Última actividad</option>
      </select>

      <fieldset className="cc-toolbar-group" aria-label="Vista">
        <button
          type="button"
          className="cc-toolbar-group-btn"
          data-active={view === 'grid'}
          onClick={() => onView('grid')}
          aria-pressed={view === 'grid'}
          aria-label="Vista en cuadrícula"
          title="Vista en cuadrícula"
        >
          <svg width="14" height="14" viewBox="0 0 16 16" fill="none" aria-hidden="true">
            <rect
              x="1.5"
              y="1.5"
              width="5"
              height="5"
              rx="1"
              stroke="currentColor"
              strokeWidth="1.5"
            />
            <rect
              x="9.5"
              y="1.5"
              width="5"
              height="5"
              rx="1"
              stroke="currentColor"
              strokeWidth="1.5"
            />
            <rect
              x="1.5"
              y="9.5"
              width="5"
              height="5"
              rx="1"
              stroke="currentColor"
              strokeWidth="1.5"
            />
            <rect
              x="9.5"
              y="9.5"
              width="5"
              height="5"
              rx="1"
              stroke="currentColor"
              strokeWidth="1.5"
            />
          </svg>
        </button>
        <button
          type="button"
          className="cc-toolbar-group-btn"
          data-active={view === 'list'}
          onClick={() => onView('list')}
          aria-pressed={view === 'list'}
          aria-label="Vista en lista"
          title="Vista en lista"
        >
          <svg width="14" height="14" viewBox="0 0 16 16" fill="none" aria-hidden="true">
            <path
              stroke="currentColor"
              strokeWidth="1.5"
              strokeLinecap="round"
              d="M2 4h12M2 8h12M2 12h12"
            />
          </svg>
        </button>
      </fieldset>

      <span className="cc-toolbar-count">
        {filteredCount === total ? `${total} proyectos` : `${filteredCount} de ${total}`}
      </span>

      <Button size="sm" onClick={onCreate} leadingIcon={<PlusIcon size={14} />}>
        Nuevo proyecto
      </Button>
    </div>
  )
}

function ProjectCard({
  project,
  orgName,
  stat,
  index,
  onEdit,
  onDelete,
}: {
  project: Project
  orgName?: string
  stat?: OverviewStats
  index: number
  onEdit: () => void
  onDelete: () => void
}) {
  const palette = hashColor(project.code || project.id, project.id)
  const style: React.CSSProperties & Record<string, string> = {
    '--_cover-1': palette.c1,
    '--_cover-2': palette.c2,
    '--_accent': palette.accent,
    animationDelay: `${index * 40}ms`,
  }

  return (
    <div className="cc-project-card cc-fade-up" style={style}>
      <Link href={`/projects/${project.id}`} className="block focus-visible:outline-none">
        <div className="cc-project-card-cover">
          <div className="flex items-start justify-between">
            <span className="cc-project-badge">{orgName ?? 'Proyecto'}</span>
            <BuildingIcon size={18} style={{ opacity: 0.7 }} />
          </div>
          <div className="mt-6 cc-project-code">{project.code}</div>
        </div>
      </Link>

      <div className="cc-project-card-body">
        <div className="flex items-start justify-between gap-2">
          <Link
            href={`/projects/${project.id}`}
            className="min-w-0 flex-1 focus-visible:outline-none"
          >
            <h3 className="truncate font-semibold text-fg text-[15px] tracking-tight">
              {project.name}
            </h3>
            <p className="mt-0.5 truncate text-fg-muted text-xs">
              {project.client || 'Sin cliente'} · {project.location || 'Sin ubicación'}
            </p>
          </Link>
          <DropdownMenu>
            <DropdownMenuTrigger>
              <Button
                variant="ghost"
                size="icon-sm"
                className="shrink-0"
                aria-label={`Acciones de ${project.name}`}
              >
                <KebabIcon />
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end">
              <DropdownMenuItem onSelect={onEdit}>Editar</DropdownMenuItem>
              <DropdownMenuItem
                onSelect={onDelete}
                className="text-cc-danger-600 hover:bg-cc-danger-500/10 hover:text-cc-danger-600 dark:text-cc-danger-500"
              >
                Eliminar
              </DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>
        </div>

        <div className="cc-project-chips">
          <StatChip label="Edificios" value={stat?.n_buildings} dot="#00b8e0" />
          <StatChip label="Revisiones" value={stat?.n_revisions_imported} dot="#1e6fe8" />
          <StatChip label="Análisis" value={stat?.n_analyses_completed} dot="#10b981" />
          <StatChip label="Diseños" value={stat?.n_designs_completed} dot="#244a8e" />
        </div>
      </div>
    </div>
  )
}

function StatChip({ label, value, dot }: { label: string; value?: number; dot: string }) {
  return (
    <div className="cc-project-chip">
      <span className="cc-project-chip-dot" style={{ ['--_dot' as string]: dot }} />
      <span className="cc-project-chip-num">{value ?? '—'}</span>
      <span className="truncate">{label}</span>
    </div>
  )
}

function ProjectRow({
  project,
  orgName,
  stat,
  isLast,
  onEdit,
  onDelete,
}: {
  project: Project
  orgName?: string
  stat?: OverviewStats
  isLast: boolean
  onEdit: () => void
  onDelete: () => void
}) {
  const palette = hashColor(project.code || project.id, project.id)
  return (
    <div
      className={cn(
        'flex items-center gap-4 px-4 py-3.5 transition-colors hover:bg-surface-2',
        !isLast && 'border-b border-line',
      )}
    >
      <Link
        href={`/projects/${project.id}`}
        className="flex min-w-0 flex-1 items-center gap-4 focus-visible:outline-none"
      >
        <div
          className="flex h-11 w-11 shrink-0 items-center justify-center rounded-lg font-mono text-sm font-bold text-white"
          style={{
            background: `linear-gradient(135deg, ${palette.c1} 0%, ${palette.c2} 100%)`,
          }}
        >
          {project.code.slice(0, 3)}
        </div>
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2">
            <h3 className="truncate font-semibold text-fg text-sm">{project.name}</h3>
            <Badge variant="info" className="text-[10px]">
              {project.code}
            </Badge>
          </div>
          <p className="mt-0.5 truncate text-fg-muted text-xs">
            {project.client || 'Sin cliente'} · {project.location || 'Sin ubicación'} · {orgName}
          </p>
        </div>
      </Link>

      <div className="hidden items-center gap-4 text-xs sm:flex">
        <RowStat label="Edificios" value={stat?.n_buildings} />
        <RowStat label="Revisiones" value={stat?.n_revisions_imported} />
        <RowStat label="Diseños" value={stat?.n_designs_completed} />
      </div>

      <DropdownMenu>
        <DropdownMenuTrigger>
          <Button variant="ghost" size="icon-sm" aria-label={`Acciones de ${project.name}`}>
            <KebabIcon />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end">
          <DropdownMenuItem onSelect={onEdit}>Editar</DropdownMenuItem>
          <DropdownMenuItem
            onSelect={onDelete}
            className="text-cc-danger-600 hover:bg-cc-danger-500/10 hover:text-cc-danger-600 dark:text-cc-danger-500"
          >
            Eliminar
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
    </div>
  )
}

function RowStat({ label, value }: { label: string; value?: number }) {
  return (
    <div className="flex items-baseline gap-1.5">
      <span className="font-mono font-bold text-fg">{value ?? '—'}</span>
      <span className="text-fg-subtle">{label}</span>
    </div>
  )
}

function KebabIcon() {
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
      <circle cx="5" cy="12" r="1.6" />
      <circle cx="12" cy="12" r="1.6" />
      <circle cx="19" cy="12" r="1.6" />
    </svg>
  )
}

function ProjectsEmpty({ onCreate }: { onCreate: () => void }) {
  return (
    <EmptyState
      icon={<PlusIcon size={24} />}
      title="Crea tu primer proyecto"
      description="Un proyecto agrupa edificios, revisiones ETABS, análisis y diseños. Toma menos de un minuto."
      action={
        <Button onClick={onCreate} leadingIcon={<SparkleIcon size={14} />}>
          Comenzar ahora
        </Button>
      }
    />
  )
}

function ProjectForm({
  mode,
  organizations,
  project,
  onClose,
  onSubmitDone,
  onCreated,
}: {
  mode: 'create' | 'edit'
  organizations: OrganizationWithRole[]
  project?: Project
  onClose: () => void
  onSubmitDone: () => void | Promise<void>
  /** Tras crear: continúa con el asistente (datos base → modelo). */
  onCreated?: (p: Project) => void
}) {
  if (mode === 'edit' && project) {
    return (
      <ProjectEditForm
        organizations={organizations}
        project={project}
        onClose={onClose}
        onSubmitDone={onSubmitDone}
      />
    )
  }
  return (
    <ProjectCreateWizard
      organizations={organizations}
      onClose={onClose}
      onSubmitDone={onSubmitDone}
      onCreated={onCreated}
    />
  )
}

// ──────────────────────────────────────────────────────────────────────────
// Wizard de creación de proyecto — 3 pasos con preview en vivo
// ──────────────────────────────────────────────────────────────────────────

type WizardStep = 1 | 2 | 3

const STEPS: { n: WizardStep; label: string; title: string; subtitle: string }[] = [
  {
    n: 1,
    label: 'Identifica',
    title: 'Identifica el proyecto',
    subtitle: 'Un código y un nombre memorables para encontrarlo rápido.',
  },
  {
    n: 2,
    label: 'Contexto',
    title: 'Agrega contexto',
    subtitle: 'Cliente, ubicación y una descripción corta ayudan a tu equipo.',
  },
  {
    n: 3,
    label: 'Toque final',
    title: 'Elige su identidad visual',
    subtitle: 'Un color de portada único y confirmas para crear.',
  },
]

function ProjectCreateWizard({
  organizations,
  onClose,
  onSubmitDone,
  onCreated,
}: {
  organizations: OrganizationWithRole[]
  onClose: () => void
  onSubmitDone: () => void | Promise<void>
  onCreated?: (p: Project) => void
}) {
  const [step, setStep] = useState<WizardStep>(1)
  const [orgId, setOrgId] = useState(organizations[0]?.id ?? '')
  const [code, setCode] = useState('')
  const [name, setName] = useState('')
  const [client, setClient] = useState('')
  const [location, setLocation] = useState('')
  const [description, setDescription] = useState('')
  const [paletteIdx, setPaletteIdx] = useState<number | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const autoIdx = useMemo(() => hashPaletteIndex(code || 'CC'), [code])
  const activeIdx = paletteIdx ?? autoIdx
  const palette = paletteByIndex(activeIdx)
  const org = organizations.find((o) => o.id === orgId)

  const canContinue =
    step === 1 ? code.trim().length > 0 && name.trim().length > 0 && orgId.length > 0 : true

  function goNext() {
    setError(null)
    if (step < 3) setStep((s) => (s + 1) as WizardStep)
  }
  function goBack() {
    setError(null)
    if (step > 1) setStep((s) => (s - 1) as WizardStep)
  }
  async function create() {
    setLoading(true)
    setError(null)
    try {
      const created = await projectsApi.create({
        organization_id: orgId,
        code,
        name,
        client: client || null,
        location: location || null,
        description: description || null,
      })
      if (paletteIdx !== null && paletteIdx !== autoIdx) {
        setPaletteOverride(created.id, paletteIdx)
      }
      if (onCreated) {
        onCreated(created)
        return
      }
      await onSubmitDone()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Error de red')
      setLoading(false)
    }
  }

  function handleSubmit(e: React.FormEvent) {
    e.preventDefault()
    if (step < 3) {
      if (canContinue) goNext()
    } else {
      void create()
    }
  }

  const stepDef = STEPS.find((s) => s.n === step) ?? STEPS[0]

  return (
    <form onSubmit={handleSubmit} className="w-full">
      <DialogContent className="p-0">
        <div className="px-6 pt-6 pb-4">
          <div className="mb-4">
            <p className="cc-label-mono text-[10px]">Nuevo proyecto</p>
            <h2 className="mt-1 font-bold text-fg text-xl tracking-tight">{stepDef.title}</h2>
            <p className="mt-1 text-fg-muted text-sm">{stepDef.subtitle}</p>
          </div>

          <WizardProgress step={step} onJump={(s) => s < step && setStep(s)} />
        </div>

        <div
          className="px-6 pb-5"
          style={{
            ['--_cover-1' as string]: palette.c1,
            ['--_cover-2' as string]: palette.c2,
          }}
        >
          <PreviewCard
            code={code}
            name={name}
            client={client}
            location={location}
            orgName={org?.name}
            accent={palette.accent}
          />
        </div>

        <div className="px-6 pb-4">
          {step === 1 && (
            <Step1Essentials
              orgId={orgId}
              setOrgId={setOrgId}
              organizations={organizations}
              code={code}
              setCode={setCode}
              name={name}
              setName={setName}
            />
          )}
          {step === 2 && (
            <Step2Context
              client={client}
              setClient={setClient}
              location={location}
              setLocation={setLocation}
              description={description}
              setDescription={setDescription}
            />
          )}
          {step === 3 && (
            <Step3Identity
              code={code}
              name={name}
              client={client}
              location={location}
              orgName={org?.name}
              activeIdx={activeIdx}
              autoIdx={autoIdx}
              onPickPalette={setPaletteIdx}
            />
          )}

          {error && (
            <Alert variant="danger" className="mt-4">
              {error}
            </Alert>
          )}
        </div>

        <div className="flex items-center justify-between gap-2 border-line border-t bg-surface-2 px-6 py-4">
          <div className="flex items-center gap-2 text-fg-muted text-xs">
            <span className="cc-kbd">esc</span>
            <span>cerrar</span>
            {canContinue && step < 3 && (
              <>
                <span className="mx-2 text-fg-subtle">·</span>
                <span className="cc-kbd">⏎</span>
                <span>continuar</span>
              </>
            )}
          </div>
          <div className="flex items-center gap-2">
            {step > 1 ? (
              <Button type="button" variant="ghost" onClick={goBack} disabled={loading}>
                <ChevronLeftIcon size={14} /> Atrás
              </Button>
            ) : (
              <Button type="button" variant="ghost" onClick={onClose} disabled={loading}>
                Cancelar
              </Button>
            )}
            {step < 3 ? (
              <Button
                type="submit"
                variant="secondary"
                disabled={!canContinue}
                trailingIcon={<ChevronRightIcon size={14} />}
              >
                Continuar
              </Button>
            ) : (
              <Button type="submit" loading={loading}>
                <SparkleIcon size={14} /> Crear proyecto
              </Button>
            )}
          </div>
        </div>
      </DialogContent>
    </form>
  )
}

function WizardProgress({
  step,
  onJump,
}: {
  step: WizardStep
  onJump: (s: WizardStep) => void
}) {
  return (
    <div className="cc-wizard-progress">
      {STEPS.map((s, i) => {
        const state: 'done' | 'active' | 'todo' =
          s.n < step ? 'done' : s.n === step ? 'active' : 'todo'
        return (
          <div key={s.n} className="cc-wizard-progress-step">
            <button
              type="button"
              onClick={() => onJump(s.n)}
              disabled={state === 'todo'}
              className="flex min-w-0 items-center gap-2 disabled:cursor-not-allowed"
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
  )
}

function PreviewCard({
  code,
  name,
  client,
  location,
  orgName,
  accent,
}: {
  code: string
  name: string
  client: string
  location: string
  orgName?: string
  accent: string
}) {
  return (
    <div className="cc-wizard-preview">
      <div className="flex items-start justify-between gap-3">
        <span
          className="rounded-md border px-2 py-1 font-mono text-[10px] font-bold tracking-widest uppercase"
          style={{
            borderColor: 'rgba(255,255,255,0.22)',
            background: 'rgba(255,255,255,0.1)',
            color: 'rgba(255,255,255,0.9)',
          }}
        >
          {orgName ?? 'Organización'}
        </span>
        <div
          className="flex h-6 w-6 shrink-0 items-center justify-center rounded-md"
          style={{
            background: `color-mix(in srgb, ${accent} 20%, transparent)`,
            color: accent,
          }}
        >
          <BuildingIcon size={14} />
        </div>
      </div>
      <div className="cc-wizard-preview-code mt-4">{code || '—'}</div>
      <div className="cc-wizard-preview-name truncate">{name || 'Nombre del proyecto'}</div>
      <div className="cc-wizard-preview-meta truncate">
        {client || 'Sin cliente'} · {location || 'Sin ubicación'}
      </div>
    </div>
  )
}

function Step1Essentials({
  orgId,
  setOrgId,
  organizations,
  code,
  setCode,
  name,
  setName,
}: {
  orgId: string
  setOrgId: (v: string) => void
  organizations: OrganizationWithRole[]
  code: string
  setCode: (v: string) => void
  name: string
  setName: (v: string) => void
}) {
  return (
    <div className="space-y-4 cc-fade-up">
      {organizations.length > 1 && (
        <FormField id="org" label="Organización" required>
          <Select value={orgId} onChange={(e) => setOrgId(e.target.value)}>
            {organizations.map((o) => (
              <option key={o.id} value={o.id}>
                {o.name}
              </option>
            ))}
          </Select>
        </FormField>
      )}

      <div className="grid gap-4 sm:grid-cols-[140px_1fr]">
        <FormField id="code" label="Código" required hint="Corto y único (máx. 12).">
          <Input
            value={code}
            onChange={(e) => setCode(e.target.value.toUpperCase())}
            placeholder="VT-01"
            maxLength={12}
            autoFocus
            className="font-mono text-base tracking-wider"
          />
        </FormField>
        <FormField
          id="name"
          label="Nombre del proyecto"
          required
          hint="Cómo lo conoces y lo buscarás."
        >
          <Input value={name} onChange={(e) => setName(e.target.value)} placeholder="Torre Vita" />
        </FormField>
      </div>

      <div className="cc-wizard-tip">
        <span className="cc-wizard-tip-icon">
          <SparkleIcon size={13} />
        </span>
        <span>
          El código aparece en portadas de memorias y en el buscador{' '}
          <span className="cc-kbd">Ctrl K</span>. Mantenlo corto (3–6 caracteres).
        </span>
      </div>
    </div>
  )
}

function Step2Context({
  client,
  setClient,
  location,
  setLocation,
  description,
  setDescription,
}: {
  client: string
  setClient: (v: string) => void
  location: string
  setLocation: (v: string) => void
  description: string
  setDescription: (v: string) => void
}) {
  return (
    <div className="space-y-4 cc-fade-up">
      <div className="grid gap-4 sm:grid-cols-2">
        <FormField id="client" label="Cliente">
          <Input
            value={client}
            onChange={(e) => setClient(e.target.value)}
            placeholder="Constructora XYZ S.A.S."
          />
        </FormField>
        <FormField id="location" label="Ubicación">
          <Input
            value={location}
            onChange={(e) => setLocation(e.target.value)}
            placeholder="Medellín, Antioquia"
          />
        </FormField>
      </div>

      <FormField
        id="description"
        label="Descripción"
        hint="Opcional. Aparece en la portada del proyecto y en memorias técnicas."
      >
        <Textarea
          rows={4}
          value={description}
          onChange={(e) => setDescription(e.target.value)}
          placeholder="Torre residencial de 12 pisos en zona de amenaza sísmica alta (Aa=0.25g). Sistema DMO en concreto reforzado."
        />
      </FormField>

      <div className="cc-wizard-tip">
        <span className="cc-wizard-tip-icon">
          <SparkleIcon size={13} />
        </span>
        <span>Todos los campos son opcionales. Puedes dejarlos vacíos y completarlos después.</span>
      </div>
    </div>
  )
}

function Step3Identity({
  code,
  name,
  client,
  location,
  orgName,
  activeIdx,
  autoIdx,
  onPickPalette,
}: {
  code: string
  name: string
  client: string
  location: string
  orgName?: string
  activeIdx: number
  autoIdx: number
  onPickPalette: (i: number | null) => void
}) {
  return (
    <div className="space-y-4 cc-fade-up">
      <div>
        <div className="mb-2 flex items-center justify-between">
          <p id="palette-label" className="font-medium text-fg-secondary text-sm">
            Color de portada
          </p>
          {activeIdx !== autoIdx && (
            <Button variant="link" size="xs" onClick={() => onPickPalette(null)}>
              Auto por código
            </Button>
          )}
        </div>
        <fieldset className="cc-palette-grid" aria-labelledby="palette-label">
          {PROJECT_PALETTES.map((p, i) => {
            const selected = i === activeIdx
            return (
              <button
                key={`${p.c1}-${p.c2}`}
                type="button"
                className="cc-palette-swatch"
                data-selected={selected}
                aria-pressed={selected}
                onClick={() => onPickPalette(i)}
                aria-label={`Paleta ${i + 1}`}
                style={{
                  ['--_sw-c1' as string]: p.c1,
                  ['--_sw-c2' as string]: p.c2,
                  ['--_sw-accent' as string]: p.accent,
                }}
              >
                <span className="cc-palette-swatch-fill" />
                <span className="cc-palette-swatch-dot" />
                {selected && (
                  <span className="cc-palette-swatch-check">
                    <CheckIcon size={11} />
                  </span>
                )}
              </button>
            )
          })}
        </fieldset>
        <p className="mt-1.5 text-fg-muted text-xs">
          {activeIdx === autoIdx
            ? 'Elegida automáticamente por el código. Puedes personalizarla.'
            : 'Personalizada. Se guarda en este navegador.'}
        </p>
      </div>

      <div>
        <p className="mb-1.5 font-medium text-fg-secondary text-sm">Resumen</p>
        <div className="cc-wizard-summary">
          <span className="cc-wizard-summary-label">Código</span>
          <span className="cc-wizard-summary-value font-mono">{code || '—'}</span>
          <span className="cc-wizard-summary-label">Nombre</span>
          <span className="cc-wizard-summary-value">{name || '—'}</span>
          <span className="cc-wizard-summary-label">Cliente</span>
          <span className="cc-wizard-summary-value">{client || '—'}</span>
          <span className="cc-wizard-summary-label">Ubicación</span>
          <span className="cc-wizard-summary-value">{location || '—'}</span>
          <span className="cc-wizard-summary-label">Organización</span>
          <span className="cc-wizard-summary-value">{orgName ?? '—'}</span>
        </div>
      </div>
    </div>
  )
}

// ──────────────────────────────────────────────────────────────────────────
// Edit form (sin wizard — form simple)
// ──────────────────────────────────────────────────────────────────────────

function ProjectEditForm({
  organizations,
  project,
  onClose,
  onSubmitDone,
}: {
  organizations: OrganizationWithRole[]
  project: Project
  onClose: () => void
  onSubmitDone: () => void | Promise<void>
}) {
  const [code, setCode] = useState(project.code)
  const [name, setName] = useState(project.name)
  const [client, setClient] = useState(project.client ?? '')
  const [location, setLocation] = useState(project.location ?? '')
  const [description, setDescription] = useState(project.description ?? '')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault()
    setLoading(true)
    setError(null)
    try {
      await projectsApi.update(project.id, {
        code,
        name,
        client: client || null,
        location: location || null,
        description: description || null,
      })
      await onSubmitDone()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Error de red')
      setLoading(false)
    }
  }

  const orgName = organizations.find((o) => o.id === project.organization_id)?.name

  return (
    <form onSubmit={onSubmit} className="w-full">
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Editar proyecto</DialogTitle>
          <DialogDescription>
            {orgName && `${orgName} · `}
            Los cambios se aplican de inmediato.
          </DialogDescription>
        </DialogHeader>
        <div className="space-y-4">
          <div className="grid grid-cols-[120px_1fr] gap-3">
            <FormField id="edit-code" label="Código" required>
              <Input
                value={code}
                onChange={(e) => setCode(e.target.value.toUpperCase())}
                className="font-mono"
                maxLength={12}
              />
            </FormField>
            <FormField id="edit-name" label="Nombre" required>
              <Input value={name} onChange={(e) => setName(e.target.value)} />
            </FormField>
          </div>
          <FormField id="edit-client" label="Cliente">
            <Input value={client} onChange={(e) => setClient(e.target.value)} />
          </FormField>
          <FormField id="edit-location" label="Ubicación">
            <Input value={location} onChange={(e) => setLocation(e.target.value)} />
          </FormField>
          <FormField id="edit-description" label="Descripción">
            <Textarea
              rows={3}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
            />
          </FormField>
        </div>
        {error && (
          <Alert variant="danger" className="mt-4">
            {error}
          </Alert>
        )}
        <DialogFooter>
          <Button type="button" variant="outline" onClick={onClose} disabled={loading}>
            Cancelar
          </Button>
          <Button type="submit" loading={loading}>
            Guardar cambios
          </Button>
        </DialogFooter>
      </DialogContent>
    </form>
  )
}

function DeleteConfirm({
  project,
  onClose,
  onDeleted,
}: {
  project: Project
  onClose: () => void
  onDeleted: () => void | Promise<void>
}) {
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function onConfirm() {
    setLoading(true)
    setError(null)
    try {
      await projectsApi.remove(project.id)
      await onDeleted()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Error de red')
      setLoading(false)
    }
  }

  return (
    <div className="w-full">
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Eliminar proyecto</DialogTitle>
          <DialogDescription>
            Vas a eliminar <strong>{project.name}</strong> ({project.code}) y todos sus edificios,
            revisiones y archivos asociados. Esta acción no se puede deshacer.
          </DialogDescription>
        </DialogHeader>
        {error && (
          <Alert variant="danger" className="mt-4">
            {error}
          </Alert>
        )}
        <DialogFooter>
          <Button variant="outline" onClick={onClose} disabled={loading}>
            Cancelar
          </Button>
          <Button variant="danger" onClick={onConfirm} loading={loading}>
            Eliminar
          </Button>
        </DialogFooter>
      </DialogContent>
    </div>
  )
}
