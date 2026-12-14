import { cn } from '@civilcode/ui'

/*
 * Logo oficial de CivilCode (ADR-0008: `Logos.png`, no rediseñar).
 * Los PNG de /public/brand se recortaron del archivo oficial con fondo
 * transparente: variante para fondo claro y para fondo oscuro.
 *
 *  - <BrandMark />      isotipo (hexágono) — topbar, sidebar colapsada, favicon.
 *  - <BrandLockup />    isotipo + "CivilCode Studio" en texto — cabeceras.
 *  - <BrandLogoFull />  logo completo con "SOLUTION" — pantallas de acceso.
 *
 * `tone` fuerza la variante: "auto" sigue el tema, "dark" es para fondos
 * siempre oscuros (los héroes), "light" para fondos siempre claros.
 */

type Tone = 'auto' | 'light' | 'dark'

function ThemedImg({
  light,
  dark,
  alt,
  tone,
  className,
  width,
  height,
}: {
  light: string
  dark: string
  alt: string
  tone: Tone
  className?: string
  width: number
  height: number
}) {
  if (tone !== 'auto') {
    return (
      <img
        src={tone === 'dark' ? dark : light}
        alt={alt}
        width={width}
        height={height}
        className={className}
        decoding="async"
      />
    )
  }
  return (
    <>
      <img
        src={light}
        alt={alt}
        width={width}
        height={height}
        className={cn(className, 'dark:hidden')}
        decoding="async"
      />
      <img
        src={dark}
        alt={alt}
        width={width}
        height={height}
        className={cn(className, 'hidden dark:block')}
        decoding="async"
      />
    </>
  )
}

export function BrandMark({
  size = 32,
  tone = 'auto',
  className,
  alt = 'CivilCode',
}: {
  size?: number
  tone?: Tone
  className?: string
  alt?: string
}) {
  return (
    <ThemedImg
      light="/brand/mark-light.png"
      dark="/brand/mark-dark.png"
      alt={alt}
      tone={tone}
      width={size}
      height={size}
      className={cn('shrink-0 select-none', className)}
    />
  )
}

/** Isotipo + nombre del producto en texto (nítido a cualquier tamaño). */
export function BrandLockup({
  size = 30,
  tone = 'auto',
  showProduct = true,
  className,
}: {
  size?: number
  tone?: Tone
  showProduct?: boolean
  className?: string
}) {
  const civil =
    tone === 'dark'
      ? 'text-white'
      : tone === 'light'
        ? 'text-cc-navy-900'
        : 'text-cc-navy-900 dark:text-white'
  const code =
    tone === 'dark'
      ? 'text-cc-blue-400'
      : tone === 'light'
        ? 'text-cc-blue-700'
        : 'text-cc-blue-700 dark:text-cc-blue-400'
  const product =
    tone === 'dark' ? 'text-white/60' : tone === 'light' ? 'text-cc-gray-500' : 'text-fg-muted'
  return (
    <span className={cn('inline-flex items-center gap-2.5', className)}>
      <BrandMark size={size} tone={tone} alt="" />
      <span className="flex items-baseline gap-1.5 whitespace-nowrap font-bold text-[17px] leading-none tracking-tight">
        <span>
          <span className={civil}>Civil</span>
          <span className={code}>Code</span>
        </span>
        {showProduct && <span className={cn('font-medium text-[15px]', product)}>Studio</span>}
      </span>
    </span>
  )
}

/** Logo oficial completo (isotipo + wordmark + "SOLUTION"). */
export function BrandLogoFull({
  width = 220,
  tone = 'auto',
  className,
}: {
  width?: number
  tone?: Tone
  className?: string
}) {
  // Proporción del recorte oficial ≈ 507×472
  const height = Math.round((width * 472) / 507)
  return (
    <ThemedImg
      light="/brand/logo-light.png"
      dark="/brand/logo-dark.png"
      alt="CivilCode Solution"
      tone={tone}
      width={width}
      height={height}
      className={cn('select-none', className)}
    />
  )
}
