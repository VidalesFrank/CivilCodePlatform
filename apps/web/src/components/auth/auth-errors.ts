import { ApiError } from '@/lib/api'

/**
 * Traduce un error de la API de autenticación a un mensaje claro en español.
 * Solo presentación: no cambia el protocolo ni los endpoints.
 */
export function authErrorMessage(err: unknown, context: 'login' | 'register'): string {
  if (err instanceof ApiError) {
    if (context === 'login' && (err.status === 401 || err.status === 400)) {
      return 'Correo o contraseña incorrectos.'
    }
    if (context === 'register' && (err.status === 409 || /exist|registr/i.test(err.message))) {
      return 'Ya existe una cuenta con ese correo. Inicia sesión o usa otro correo.'
    }
    if (err.status === 422) return 'Revisa los datos del formulario.'
    if (err.status === 429) return 'Demasiados intentos. Espera un momento y vuelve a intentarlo.'
    if (err.status >= 500)
      return 'El servidor no respondió correctamente. Intenta de nuevo en unos minutos.'
    if (err.message && !err.message.startsWith('[object')) return err.message
    return 'No se pudo completar la solicitud.'
  }
  return 'No pudimos conectar con el servidor. Revisa tu conexión e inténtalo de nuevo.'
}

export const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/

/** Ruta interna segura para redirigir tras el login (evita open-redirects). */
export function safeNext(next: string | null): string {
  if (!next || !next.startsWith('/') || next.startsWith('//')) return '/dashboard'
  if (next.startsWith('/login') || next.startsWith('/register')) return '/dashboard'
  return next
}
