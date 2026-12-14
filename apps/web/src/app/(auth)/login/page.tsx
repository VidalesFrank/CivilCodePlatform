'use client'

import { PasswordInput } from '@/components/auth/PasswordInput'
import { EMAIL_RE, authErrorMessage, safeNext } from '@/components/auth/auth-errors'
import { auth } from '@/lib/api'
import { Alert, Button, Card, FormField, Input } from '@civilcode/ui'
import Link from 'next/link'
import { useRouter } from 'next/navigation'
import { type FormEvent, useState } from 'react'

type Field = 'email' | 'password'

function validate(values: Record<Field, string>): Partial<Record<Field, string>> {
  const errors: Partial<Record<Field, string>> = {}
  if (!values.email.trim()) errors.email = 'Escribe tu correo.'
  else if (!EMAIL_RE.test(values.email.trim()))
    errors.email = 'El correo no tiene un formato válido.'
  if (!values.password) errors.password = 'Escribe tu contraseña.'
  return errors
}

export default function LoginPage() {
  const router = useRouter()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [touched, setTouched] = useState<Partial<Record<Field, boolean>>>({})
  const [submitted, setSubmitted] = useState(false)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const errors = validate({ email, password })
  const show = (f: Field) => (submitted || touched[f] ? errors[f] : undefined)

  async function onSubmit(e: FormEvent) {
    e.preventDefault()
    setSubmitted(true)
    setError(null)
    if (Object.keys(errors).length > 0) return
    setLoading(true)
    try {
      await auth.login({ email: email.trim(), password })
      const next = safeNext(new URLSearchParams(window.location.search).get('next'))
      router.push(next)
    } catch (err) {
      setError(authErrorMessage(err, 'login'))
      setLoading(false)
    }
  }

  return (
    <div className="cc-fade-up">
      <div className="mb-6 text-center lg:text-left">
        <h1 className="font-bold text-2xl text-fg tracking-tight">Inicia sesión</h1>
        <p className="mt-1.5 text-fg-muted text-sm">
          Bienvenido de vuelta. Ingresa para continuar con tus proyectos.
        </p>
      </div>

      <Card className="p-6 sm:p-7">
        <form onSubmit={onSubmit} noValidate className="space-y-5">
          {error && <Alert variant="danger">{error}</Alert>}

          <FormField id="email" label="Correo electrónico" error={show('email')} required>
            <Input
              type="email"
              autoComplete="email"
              inputMode="email"
              autoFocus
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              onBlur={() => setTouched((t) => ({ ...t, email: true }))}
              placeholder="nombre@empresa.com"
            />
          </FormField>

          <FormField id="password" label="Contraseña" error={show('password')} required>
            <PasswordInput
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              onBlur={() => setTouched((t) => ({ ...t, password: true }))}
              placeholder="••••••••"
            />
          </FormField>

          <Button type="submit" size="lg" loading={loading} className="w-full">
            {loading ? 'Ingresando…' : 'Ingresar'}
          </Button>
        </form>
      </Card>

      <p className="mt-6 text-center text-fg-muted text-sm">
        ¿Aún no tienes cuenta?{' '}
        <Link
          href="/register"
          className="rounded-sm font-semibold text-accent hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cc-cyan-500"
        >
          Crea una gratis
        </Link>
      </p>
    </div>
  )
}
