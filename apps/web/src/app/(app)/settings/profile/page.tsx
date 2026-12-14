'use client'

import { LogOutIcon, SparkleIcon } from '@/components/shell/nav-icons'
import { ApiError, type UserPublic, auth } from '@/lib/api'
import {
  Alert,
  Avatar,
  AvatarFallback,
  Badge,
  Button,
  FormField,
  Input,
  Skeleton,
} from '@civilcode/ui'
import { useRouter } from 'next/navigation'
import { useEffect, useState } from 'react'

function initials(name: string | undefined) {
  if (!name) return '??'
  return name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((p) => p[0]?.toUpperCase() ?? '')
    .join('')
}

export default function ProfilePage() {
  const router = useRouter()
  const [user, setUser] = useState<UserPublic | null>(null)
  const [fullName, setFullName] = useState('')
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [message, setMessage] = useState<{ kind: 'ok' | 'err'; text: string } | null>(null)

  useEffect(() => {
    auth
      .me()
      .then((u) => {
        setUser(u)
        setFullName(u.full_name)
      })
      .finally(() => setLoading(false))
  }, [])

  async function onSave(e: React.FormEvent) {
    e.preventDefault()
    setSaving(true)
    setMessage(null)
    try {
      const updated = await auth.updateMe({ full_name: fullName })
      setUser(updated)
      setMessage({ kind: 'ok', text: 'Perfil actualizado.' })
    } catch (err) {
      setMessage({
        kind: 'err',
        text: err instanceof ApiError ? err.message : 'No pudimos conectar con el servidor.',
      })
    } finally {
      setSaving(false)
    }
  }

  async function onLogout() {
    try {
      await auth.logout()
    } finally {
      router.push('/login')
    }
  }

  if (loading) {
    return (
      <div className="space-y-5">
        <Skeleton className="h-28 w-full rounded-xl" />
        <Skeleton className="h-64 w-full rounded-xl" />
      </div>
    )
  }

  return (
    <div className="space-y-5">
      <div className="cc-panel flex flex-wrap items-center gap-5">
        <Avatar className="size-16">
          <AvatarFallback className="text-lg">{initials(user?.full_name)}</AvatarFallback>
        </Avatar>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="font-semibold text-fg text-lg tracking-tight">{user?.full_name}</h2>
            {user?.is_admin && <Badge variant="info">Admin</Badge>}
          </div>
          <p className="truncate text-fg-muted text-sm">{user?.email}</p>
        </div>
        <div className="shrink-0 text-right">
          <p className="cc-label-mono text-[10px]">Plan</p>
          <p className="mt-1 font-mono text-fg text-sm">Beta</p>
        </div>
      </div>

      <div className="cc-panel">
        <div className="cc-panel-title">
          <h3>Información personal</h3>
          <span className="cc-label-mono text-[10px]">Datos de cuenta</span>
        </div>
        <form onSubmit={onSave} className="space-y-4">
          <div className="grid gap-4 sm:grid-cols-2">
            <FormField
              id="email"
              label="Correo electrónico"
              hint="Contacta al soporte para cambiar el correo."
            >
              <Input value={user?.email ?? ''} disabled />
            </FormField>
            <FormField
              id="full_name"
              label="Nombre completo"
              required
              error={fullName.trim() ? undefined : 'El nombre no puede quedar vacío.'}
            >
              <Input
                autoComplete="name"
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
              />
            </FormField>
          </div>
          {message && (
            <Alert variant={message.kind === 'ok' ? 'success' : 'danger'}>{message.text}</Alert>
          )}
          <div className="flex justify-end">
            <Button
              type="submit"
              loading={saving}
              disabled={!fullName.trim() || fullName === user?.full_name}
            >
              Guardar cambios
            </Button>
          </div>
        </form>
      </div>

      <div className="cc-panel">
        <div className="cc-panel-title">
          <h3>Seguridad</h3>
          <Badge variant="neutral">Pronto</Badge>
        </div>
        <div className="space-y-3">
          <div className="flex items-start justify-between gap-4 rounded-lg border border-line p-3">
            <div className="min-w-0">
              <p className="font-medium text-fg text-sm">Contraseña</p>
              <p className="text-fg-muted text-xs">Actualiza tu contraseña periódicamente.</p>
            </div>
            <Button variant="outline" size="sm" disabled>
              Cambiar
            </Button>
          </div>
          <div className="flex items-start justify-between gap-4 rounded-lg border border-line p-3">
            <div className="min-w-0">
              <p className="font-medium text-fg text-sm">Tokens de API</p>
              <p className="text-fg-muted text-xs">Para acceso programático (próximamente).</p>
            </div>
            <Button variant="outline" size="sm" disabled>
              Gestionar
            </Button>
          </div>
        </div>
      </div>

      <div className="cc-panel">
        <div className="cc-panel-title">
          <h3>Sesión</h3>
        </div>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <p className="font-medium text-fg text-sm">Este navegador</p>
            <p className="text-fg-muted text-xs">
              Cerrar sesión limpiará las cookies de autenticación de este dispositivo.
            </p>
          </div>
          <Button variant="danger-outline" onClick={onLogout} leadingIcon={<LogOutIcon />}>
            Cerrar sesión
          </Button>
        </div>
      </div>

      <div className="cc-panel bg-gradient-to-br from-cc-cyan-500/5 to-cc-blue-500/5">
        <div className="flex items-start gap-3">
          <span className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-cc-cyan-500/15 text-accent">
            <SparkleIcon size={18} />
          </span>
          <div className="min-w-0 flex-1">
            <p className="font-semibold text-fg text-sm">¿Quieres feedback personalizado?</p>
            <p className="mt-0.5 text-fg-muted text-xs">
              CivilCode Studio está en beta. Tu opinión como ingeniero estructural guía la hoja de
              ruta.
            </p>
          </div>
        </div>
      </div>
    </div>
  )
}
