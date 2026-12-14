'use client'

import { PlusIcon, UsersIcon } from '@/components/shell/nav-icons'
import {
  ApiError,
  type Member,
  type OrganizationWithRole,
  organizations as orgsApi,
} from '@/lib/api'
import {
  Alert,
  Avatar,
  AvatarFallback,
  Badge,
  Button,
  EmptyState,
  Skeleton,
  cn,
} from '@civilcode/ui'

const ROLE_LABEL: Record<string, string> = {
  owner: 'Propietario',
  admin: 'Administrador',
  member: 'Miembro',
  editor: 'Editor',
  viewer: 'Lector',
}
const roleLabel = (r: string) => ROLE_LABEL[r] ?? r
import { useEffect, useState } from 'react'

function initialsOf(name: string): string {
  return (
    name
      .split(/\s+/)
      .filter(Boolean)
      .slice(0, 2)
      .map((p) => p[0]?.toUpperCase() ?? '')
      .join('') || '??'
  )
}

function orgBadge(name: string) {
  return (
    name
      .split(/\s+/)
      .filter(Boolean)
      .slice(0, 2)
      .map((p) => p[0]?.toUpperCase() ?? '')
      .join('') || 'CC'
  )
}

export default function OrganizationSettingsPage() {
  const [orgs, setOrgs] = useState<OrganizationWithRole[]>([])
  const [selected, setSelected] = useState<OrganizationWithRole | null>(null)
  const [members, setMembers] = useState<Member[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [membersLoading, setMembersLoading] = useState(false)

  useEffect(() => {
    orgsApi
      .list()
      .then((list) => {
        setOrgs(list)
        if (list.length > 0) setSelected(list[0])
      })
      .catch((err: unknown) =>
        setError(err instanceof ApiError ? err.message : 'No pudimos cargar tus organizaciones.'),
      )
      .finally(() => setLoading(false))
  }, [])

  useEffect(() => {
    if (!selected) return
    setMembers([])
    setMembersLoading(true)
    orgsApi
      .members(selected.id)
      .then(setMembers)
      .catch((err: unknown) =>
        setError(err instanceof ApiError ? err.message : 'No pudimos cargar los miembros.'),
      )
      .finally(() => setMembersLoading(false))
  }, [selected])

  if (loading) {
    return (
      <div className="space-y-5">
        <Skeleton className="h-28 w-full rounded-xl" />
        <Skeleton className="h-64 w-full rounded-xl" />
      </div>
    )
  }

  if (error) {
    return <Alert variant="danger">{error}</Alert>
  }

  return (
    <div className="space-y-5">
      <div className="cc-panel">
        <div className="cc-panel-title">
          <h3>Tus organizaciones</h3>
          <span className="cc-label-mono text-[10px]">{orgs.length}</span>
        </div>
        <div className="grid gap-2 sm:grid-cols-2">
          {orgs.map((o) => (
            <button
              key={o.id}
              type="button"
              onClick={() => setSelected(o)}
              aria-pressed={selected?.id === o.id}
              className={cn(
                'flex items-center gap-3 rounded-lg border px-3 py-2.5 text-left transition-colors',
                selected?.id === o.id
                  ? 'border-cc-cyan-500 bg-cc-cyan-500/10 ring-1 ring-cc-cyan-500'
                  : 'border-line bg-surface hover:border-line-strong hover:bg-surface-2',
              )}
            >
              <span className="cc-org-avatar">{orgBadge(o.name)}</span>
              <span className="min-w-0 flex-1">
                <span className="block truncate font-semibold text-fg text-sm">{o.name}</span>
                <span className="block truncate text-fg-muted text-xs">
                  {o.is_personal ? 'Personal' : `Compartida · ${roleLabel(o.role)}`}
                </span>
              </span>
            </button>
          ))}
          <button
            type="button"
            disabled
            className="flex items-center gap-3 rounded-lg border border-line-strong border-dashed bg-surface-2/60 px-3 py-2.5 text-fg-subtle disabled:cursor-not-allowed"
          >
            <span className="flex h-6 w-6 items-center justify-center rounded-md bg-line">
              <PlusIcon size={14} />
            </span>
            <span className="text-sm">Nueva organización (pronto)</span>
          </button>
        </div>
      </div>

      {selected && (
        <>
          <div className="cc-panel">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div className="flex items-center gap-3">
                <span className="cc-org-avatar h-10 w-10 text-sm">{orgBadge(selected.name)}</span>
                <div>
                  <h2 className="font-semibold text-fg text-base">{selected.name}</h2>
                  <p className="mt-0.5 text-fg-muted text-xs">
                    slug: <code className="font-mono text-[11px]">{selected.slug}</code> ·{' '}
                    {selected.is_personal ? 'Personal' : 'Compartida'}
                  </p>
                </div>
              </div>
              <Badge variant={selected.role === 'owner' ? 'success' : 'info'}>
                Tu rol: {roleLabel(selected.role)}
              </Badge>
            </div>
          </div>

          <div className="cc-panel">
            <div className="cc-panel-title">
              <h3 className="flex items-center gap-2">
                <UsersIcon size={15} />
                Miembros
              </h3>
              <div className="flex items-center gap-2">
                <span className="cc-label-mono text-[10px]">{members.length}</span>
                <Button variant="outline" size="sm" disabled leadingIcon={<PlusIcon />}>
                  Invitar (pronto)
                </Button>
              </div>
            </div>
            {membersLoading ? (
              <div className="space-y-2">
                {[0, 1].map((i) => (
                  <Skeleton key={i} className="h-14 w-full" />
                ))}
              </div>
            ) : members.length === 0 ? (
              <EmptyState
                size="sm"
                icon={<UsersIcon />}
                title="Sin miembros activos"
                description="Cuando invites a tu equipo, aparecerá aquí."
              />
            ) : (
              <ul className="divide-y divide-line">
                {members.map((m) => (
                  <li key={m.id} className="flex items-center gap-3 py-3">
                    <Avatar>
                      <AvatarFallback>{initialsOf(m.full_name)}</AvatarFallback>
                    </Avatar>
                    <div className="min-w-0 flex-1">
                      <p className="truncate font-medium text-fg text-sm">{m.full_name}</p>
                      <p className="truncate text-fg-muted text-xs">{m.email}</p>
                    </div>
                    <Badge variant={m.role === 'owner' ? 'success' : 'info'}>
                      {roleLabel(m.role)}
                    </Badge>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </>
      )}
    </div>
  )
}
