import { BrandLockup, BrandLogoFull } from '@/components/shell/BrandLogo'
import { MODULE_ACCENT } from '@/lib/module-accents'
import { BeamIcon, ColumnIcon, CubeIcon, FootingIcon, SheetIcon, WallIcon } from '@civilcode/icons'
import { buttonVariants } from '@civilcode/ui'
import Link from 'next/link'

export default function LandingPage() {
  return (
    <div className="min-h-screen bg-canvas">
      <section className="cc-hero-dark relative">
        <header className="relative mx-auto flex max-w-6xl items-center justify-between px-6 py-5">
          <Link
            href="/"
            className="rounded-md focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cc-cyan-500 focus-visible:ring-offset-2 focus-visible:ring-offset-cc-navy-950"
          >
            <BrandLockup tone="dark" size={32} />
          </Link>
          <nav aria-label="Acceso" className="flex items-center gap-2">
            <Link href="/login" className={buttonVariants({ variant: 'hero-ghost', size: 'sm' })}>
              Iniciar sesión
            </Link>
            <Link
              href="/register"
              className={buttonVariants({ size: 'sm', className: 'hidden sm:inline-flex' })}
            >
              Crear cuenta
            </Link>
          </nav>
        </header>

        <div className="relative mx-auto grid max-w-6xl items-center gap-10 px-6 pt-8 pb-16 sm:pb-20 lg:grid-cols-[1fr_auto] lg:pt-12 lg:pb-24">
          <div className="cc-fade-up">
            <span className="cc-hero-pill">
              <span className="cc-hero-pill-dot" />
              Plataforma estructural · NSR-10
            </span>
            <h1 className="cc-hero-headline mt-5 text-4xl sm:text-5xl lg:text-6xl">
              Diseña estructuras <br />
              <span className="cc-hero-gradient-text">completas en un solo lugar.</span>
            </h1>
            <p className="mt-5 max-w-2xl text-[color:var(--hero-text-muted)] text-base sm:text-lg">
              Importa tu modelo ETABS, visualízalo en 3D, corre el análisis, diseña vigas, columnas,
              muros y zapatas con la NSR-10 y entrega DXF + PDF al cliente. Sin salir del navegador.
            </p>
            <div className="mt-8 flex flex-wrap gap-3">
              <Link href="/register" className={buttonVariants({ size: 'lg' })}>
                Crear cuenta gratis
              </Link>
              <Link href="/login" className={buttonVariants({ variant: 'hero-ghost', size: 'lg' })}>
                Ya tengo cuenta
              </Link>
            </div>

            <div className="mt-10 flex flex-wrap gap-3">
              <HeroStat num="4" label="Módulos listos" accent="#00b8e0" />
              <HeroStat num="NSR-10" label="Normativa" accent="#1e6fe8" />
              <HeroStat num=".E2K" label="Importa ETABS" accent="#4dd0f0" />
              <HeroStat num="DXF+PDF" label="Entregables" accent="#5aa0ff" />
            </div>
          </div>

          <BrandLogoFull
            tone="dark"
            width={300}
            className="hidden drop-shadow-[0_20px_60px_rgba(0,184,224,0.25)] lg:block"
          />
        </div>
      </section>

      <main className="px-6 py-16 sm:py-20">
        <div className="mx-auto max-w-6xl">
          <div className="mb-10 text-center">
            <p className="cc-label-mono text-accent">Qué podrás hacer</p>
            <h2 className="mt-2 font-bold text-2xl text-fg tracking-tight sm:text-3xl">
              Un flujo completo, desde el modelo hasta los planos
            </h2>
            <p className="mx-auto mt-3 max-w-xl text-fg-muted text-sm">
              Cada módulo está acoplado al modelo 3D, así que no duplicas información entre ETABS,
              Excel y AutoCAD.
            </p>
          </div>

          <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {MODULES.map((m, i) => (
              <li
                key={m.title}
                className="cc-tool-card cc-fade-up"
                data-active="true"
                style={{
                  ['--_card-accent' as string]: m.accent,
                  animationDelay: `${i * 60}ms`,
                }}
              >
                <span className="cc-tool-card-icon">
                  <m.icon size={20} />
                </span>
                <div>
                  <h3 className="font-semibold text-fg text-sm">{m.title}</h3>
                  <p className="mt-1 text-fg-muted text-xs leading-relaxed">{m.desc}</p>
                </div>
              </li>
            ))}
          </ul>
        </div>
      </main>

      <footer className="border-line border-t">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-4 px-6 py-8">
          <BrandLockup size={26} />
          <p className="text-fg-muted text-xs">
            © {new Date().getFullYear()} CivilCode Solution · Ingeniería civil · Desarrollo de
            software · Diseño y modelación
          </p>
        </div>
      </footer>
    </div>
  )
}

function HeroStat({ num, label, accent }: { num: string; label: string; accent: string }) {
  return (
    <div className="cc-stat-chip" style={{ ['--_stat-accent' as string]: accent }}>
      <span className="cc-stat-chip-num">{num}</span>
      <span>{label}</span>
    </div>
  )
}

const MODULES = [
  {
    icon: CubeIcon,
    accent: MODULE_ACCENT.analysis,
    title: 'Importar ETABS',
    desc: 'E2K y XLSX con validación automática. Visor 3D con nodos, elementos y niveles.',
  },
  {
    icon: BeamIcon,
    accent: MODULE_ACCENT.beams,
    title: 'Diseño de vigas',
    desc: 'Flexión + cortante NSR-10, confinamiento DMO/DES, DXF (cuadro de despiece) y PDF (memoria).',
  },
  {
    icon: ColumnIcon,
    accent: MODULE_ACCENT.columns,
    title: 'Diseño de columnas',
    desc: 'P-M Bresler, confinamiento NSR-10 C.21.6.4, cuantías 0.01–0.04, estribos sísmicos.',
  },
  {
    icon: WallIcon,
    accent: MODULE_ACCENT.walls,
    title: 'Diseño de muros',
    desc: 'Clasificación pier/muro, malla H+V, elementos de borde, cortante Vn ≤ 0.83·√f′c.',
  },
  {
    icon: FootingIcon,
    accent: MODULE_ACCENT.footings,
    title: 'Diseño de zapatas',
    desc: 'q_adm_net, punzonamiento, flexión en cara de columna, ρ mínimo por retracción.',
  },
  {
    icon: SheetIcon,
    accent: MODULE_ACCENT.joists,
    title: 'Memorias y planos',
    desc: 'DXF listos para AutoCAD y memorias técnicas PDF con portada, tablas y detalles.',
  },
]
