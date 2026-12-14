'use client'

import { Breadcrumb } from '@/components/shell/Breadcrumb'
import { ArrowRightIcon, PlusIcon } from '@/components/shell/nav-icons'
import { ApiError, type Project, projects as projectsApi } from '@/lib/api'
import { projectPalette } from '@/lib/project-colors'
import {
  Alert,
  Badge,
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
  EmptyState,
  PageBody,
  PageHeader,
  Skeleton,
  buttonVariants,
} from '@civilcode/ui'
import Link from 'next/link'
import { type ComponentType, useEffect, useState } from 'react'

export interface ModuleHubProps {
  slug: string
  title: string
  tagline: string
  status: 'ready' | 'beta' | 'soon'
  phase: string
  accent: string
  Icon: ComponentType<{ size?: number; className?: string }>
  highlights: { label: string; value: string }[]
  openTab?: 'model' | 'design' | 'analysis'
}

export function ModuleHub({
  slug,
  title,
  tagline,
  status,
  phase,
  accent,
  Icon,
  highlights,
  openTab = 'design',
}: ModuleHubProps) {
  const [list, setList] = useState<Project[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    projectsApi
      .list()
      .then(setList)
      .catch((err) =>
        setError(err instanceof ApiError ? err.message : 'No pudimos cargar tus proyectos.'),
      )
      .finally(() => setLoading(false))
  }, [])

  const statusBadge =
    status === 'ready' ? (
      <Badge variant="success">Listo · NSR-10</Badge>
    ) : status === 'beta' ? (
      <Badge variant="info">Beta</Badge>
    ) : (
      <Badge variant="neutral">Pronto</Badge>
    )

  return (
    <div>
      <PageHeader
        title={title}
        description={tagline}
        badges={statusBadge}
        breadcrumb={
          <Breadcrumb items={[{ href: '/dashboard', label: 'Inicio' }, { label: title }]} />
        }
        icon={
          <span
            className="flex size-12 shrink-0 items-center justify-center rounded-xl"
            style={{
              background: `color-mix(in srgb, ${accent} 14%, transparent)`,
              color: accent,
              border: `1px solid color-mix(in srgb, ${accent} 30%, transparent)`,
            }}
          >
            <Icon size={24} />
          </span>
        }
      >
        <p className="cc-label-mono mt-3">{phase}</p>
      </PageHeader>

      <PageBody>
        {highlights.length > 0 && (
          <dl className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {highlights.map((h) => (
              <div key={h.label} className="cc-panel py-4">
                <dt className="cc-label-mono">{h.label}</dt>
                <dd className="mt-1.5 font-bold font-mono text-base text-fg">{h.value}</dd>
              </div>
            ))}
          </dl>
        )}

        <Card>
          <CardHeader className="flex-row items-start justify-between gap-4">
            <div>
              <CardTitle>Abrir en un proyecto</CardTitle>
              <CardDescription className="mt-1">
                {slug === 'analysis'
                  ? 'Los análisis se corren sobre una revisión importada de un edificio.'
                  : 'Los diseños se disparan desde una revisión importada dentro de un proyecto.'}
              </CardDescription>
            </div>
            <Link
              href="/projects?new=1"
              className={buttonVariants({ variant: 'outline', size: 'sm' })}
            >
              <PlusIcon size={14} /> Nuevo proyecto
            </Link>
          </CardHeader>
          <CardContent>
            {error && (
              <Alert variant="danger" className="mb-4">
                {error}
              </Alert>
            )}

            {loading ? (
              <div className="grid gap-3 sm:grid-cols-2">
                {[0, 1].map((i) => (
                  <Skeleton key={i} className="h-16" />
                ))}
              </div>
            ) : list.length === 0 ? (
              !error && (
                <EmptyState
                  size="sm"
                  icon={<PlusIcon />}
                  title="Aún no tienes proyectos"
                  description="Crea uno y sube un modelo ETABS para empezar a usar este módulo."
                  action={
                    <Link href="/projects?new=1" className={buttonVariants()}>
                      <PlusIcon size={14} /> Crear proyecto
                    </Link>
                  }
                />
              )
            ) : (
              <ul className="grid gap-3 sm:grid-cols-2">
                {list.map((p) => {
                  const palette = projectPalette(p.code || p.id, p.id)
                  return (
                    <li key={p.id}>
                      <Link
                        href={`/projects/${p.id}?tab=${openTab}`}
                        className="group flex items-center gap-3 rounded-lg border border-line bg-surface p-3 transition-colors hover:border-cc-cyan-500/50 hover:bg-surface-2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cc-cyan-500"
                      >
                        <div
                          className="flex size-11 shrink-0 items-center justify-center rounded-lg font-bold font-mono text-white text-xs"
                          style={{
                            background: `linear-gradient(135deg, ${palette.c1} 0%, ${palette.c2} 100%)`,
                          }}
                        >
                          {p.code.slice(0, 3)}
                        </div>
                        <div className="min-w-0 flex-1">
                          <p className="truncate font-semibold text-fg text-sm">{p.name}</p>
                          <p className="truncate text-fg-muted text-xs">
                            {p.code} · {p.client || 'Sin cliente'}
                          </p>
                        </div>
                        <ArrowRightIcon
                          size={16}
                          className="text-fg-subtle transition-transform group-hover:translate-x-1 group-hover:text-accent"
                        />
                      </Link>
                    </li>
                  )
                })}
              </ul>
            )}
          </CardContent>
        </Card>
      </PageBody>
    </div>
  )
}
