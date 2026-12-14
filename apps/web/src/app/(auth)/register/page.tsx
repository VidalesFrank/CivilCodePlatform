'use client'

import { PasswordInput } from '@/components/auth/PasswordInput'
import { EMAIL_RE, authErrorMessage } from '@/components/auth/auth-errors'
import { auth } from '@/lib/api'
import { Alert, Button, Card, FormField, Input, cn } from '@civilcode/ui'
import Link from 'next/link'
import { useRouter } from 'next/navigation'
import { type FormEvent, useState } from 'react'

type Field = 'fullName' | 'email' | 'password' | 'confirm'

const MIN_PASSWORD = 8

function validate(v: Record<Field, string>): Partial<Record<Field, string>> {
  const errors: Partial<Record<Field, string>> = {}
  if (v.fullName.trim().length < 2) errors.fullName = 'Escribe tu nombre completo.'
  if (!v.email.trim()) errors.email = 'Escribe tu correo.'
  else if (!EMAIL_RE.test(v.email.trim())) errors.email = 'El correo no tiene un formato válido.'
  if (!v.password) errors.password = 'Crea una contraseña.'
  else if (v.password.length < MIN_PASSWORD)
    errors.password = `La contraseña debe tener al menos ${MIN_PASSWORD} caracteres.`
  if (!v.confirm) errors.confirm = 'Repite la contraseña.'
  else if (v.confirm !== v.password) errors.confirm = 'Las contraseñas no coinciden.'
  return errors
}

/** 0–4 según longitud y variedad de caracteres (solo orientativo). */
function passwordStrength(pw: string): number {
  if (!pw) return 0
  let score = 0
  if (pw.length >= MIN_PASSWORD) score++
  if (pw.length >= 12) score++
  if (/[a-z]/.test(pw) && /[A-Z]/.test(pw)) score++
  if (/\d/.test(pw) && /[^A-Za-z0-9]/.test(pw)) score++
  return Math.max(1, score)
}

const STRENGTH = [
  { label: '', bar: '' },
  { label: 'Débil', bar: 'bg-cc-danger-500' },
  { label: 'Aceptable', bar: 'bg-cc-warn-500' },
  { label: 'Buena', bar: 'bg-cc-cyan-500' },
  { label: 'Fuerte', bar: 'bg-cc-success-500' },
]

export default function RegisterPage() {
  const router = useRouter()
  const [fullName, setFullName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState('')
  const [touched, setTouched] = useState<Partial<Record<Field, boolean>>>({})
  const [submitted, setSubmitted] = useState(false)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const errors = validate({ fullName, email, password, confirm })
  const show = (f: Field) => (submitted || touched[f] ? errors[f] : undefined)
  const touch = (f: Field) => () => setTouched((t) => ({ ...t, [f]: true }))
  const strength = passwordStrength(password)

  async function onSubmit(e: FormEvent) {
    e.preventDefault()
    setSubmitted(true)
    setError(null)
    if (Object.keys(errors).length > 0) return
    setLoading(true)
    try {
      await auth.register({ full_name: fullName.trim(), email: email.trim(), password })
      await auth.login({ email: email.trim(), password })
      router.push('/dashboard')
    } catch (err) {
      setError(authErrorMessage(err, 'register'))
      setLoading(false)
    }
  }

  return (
    <div className="cc-fade-up">
      <div className="mb-6 text-center lg:text-left">
        <h1 className="font-bold text-2xl text-fg tracking-tight">Crea tu cuenta</h1>
        <p className="mt-1.5 text-fg-muted text-sm">
          Empieza gratis. Tu organización personal se crea automáticamente.
        </p>
      </div>

      <Card className="p-6 sm:p-7">
        <form onSubmit={onSubmit} noValidate className="space-y-5">
          {error && <Alert variant="danger">{error}</Alert>}

          <FormField id="full_name" label="Nombre completo" error={show('fullName')} required>
            <Input
              autoComplete="name"
              autoFocus
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              onBlur={touch('fullName')}
              placeholder="Nombre y apellido"
            />
          </FormField>

          <FormField id="email" label="Correo electrónico" error={show('email')} required>
            <Input
              type="email"
              autoComplete="email"
              inputMode="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              onBlur={touch('email')}
              placeholder="nombre@empresa.com"
            />
          </FormField>

          <FormField
            id="password"
            label="Contraseña"
            error={show('password')}
            hint={`Mínimo ${MIN_PASSWORD} caracteres. Combina mayúsculas, números y símbolos.`}
            required
          >
            <PasswordInput
              autoComplete="new-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              onBlur={touch('password')}
            />
          </FormField>

          {password && (
            <div className="-mt-2 flex items-center gap-3" aria-live="polite">
              <div className="grid flex-1 grid-cols-4 gap-1">
                {[1, 2, 3, 4].map((n) => (
                  <span
                    key={n}
                    className={cn(
                      'h-1 rounded-full transition-colors',
                      n <= strength ? STRENGTH[strength]?.bar : 'bg-line',
                    )}
                  />
                ))}
              </div>
              <span className="w-16 text-right text-fg-muted text-xs">
                {STRENGTH[strength]?.label}
              </span>
            </div>
          )}

          <FormField id="confirm" label="Confirmar contraseña" error={show('confirm')} required>
            <PasswordInput
              autoComplete="new-password"
              value={confirm}
              onChange={(e) => setConfirm(e.target.value)}
              onBlur={touch('confirm')}
            />
          </FormField>

          <Button type="submit" size="lg" loading={loading} className="w-full">
            {loading ? 'Creando cuenta…' : 'Crear cuenta'}
          </Button>
        </form>
      </Card>

      <p className="mt-6 text-center text-fg-muted text-sm">
        ¿Ya tienes cuenta?{' '}
        <Link
          href="/login"
          className="rounded-sm font-semibold text-accent hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cc-cyan-500"
        >
          Inicia sesión
        </Link>
      </p>
    </div>
  )
}
