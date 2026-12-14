import { BrandLockup, BrandLogoFull } from '@/components/shell/BrandLogo'
import Link from 'next/link'

export default function AuthLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex min-h-screen bg-canvas">
      {/* Panel de marca (lg+): siempre oscuro, con el logo oficial */}
      <aside className="cc-hero-dark relative hidden lg:flex lg:w-[46%] xl:w-[42%]">
        <div className="flex w-full flex-col justify-between px-12 py-10 xl:px-16 xl:py-12">
          <Link
            href="/"
            className="inline-flex w-fit rounded-md focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cc-cyan-500 focus-visible:ring-offset-2 focus-visible:ring-offset-cc-navy-950"
          >
            <BrandLockup tone="dark" size={32} />
          </Link>

          <div className="cc-fade-up" style={{ animationDelay: '120ms' }}>
            <BrandLogoFull
              tone="dark"
              width={200}
              className="mb-8 drop-shadow-[0_12px_40px_rgba(0,184,224,0.25)]"
            />
            <h1 className="cc-hero-headline max-w-md text-3xl xl:text-[34px]">
              Diseña, analiza y despieza{' '}
              <span className="cc-hero-gradient-text">en una sola herramienta.</span>
            </h1>
            <p className="mt-4 max-w-md text-[color:var(--hero-text-muted)] text-sm leading-relaxed">
              Importa ETABS, corre el análisis, diseña vigas, columnas, muros y zapatas con la
              NSR-10 y entrega planos DXF y memorias PDF. Todo en el navegador.
            </p>
            <dl className="mt-8 grid max-w-md grid-cols-2 gap-x-6 gap-y-4">
              <Feature title="ETABS" desc="Importa E2K / XLSX y visor 3D" />
              <Feature title="NSR-10" desc="Vigas · columnas · muros · zapatas" />
              <Feature title="DES / DMO / DMI" desc="Disipación por elemento" />
              <Feature title="DXF / PDF" desc="Despiece y memoria de cálculo" />
            </dl>
          </div>

          <p className="text-[11px] text-[color:var(--hero-text-muted)]">
            © {new Date().getFullYear()} CivilCode Solution · Ingeniería civil · Desarrollo de
            software
          </p>
        </div>
      </aside>

      {/* Panel del formulario */}
      <main className="flex w-full flex-1 flex-col items-center justify-center px-4 py-10 sm:px-6">
        <div className="w-full max-w-[420px]">
          <Link
            href="/"
            className="mx-auto mb-8 flex w-fit rounded-md focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cc-cyan-500 focus-visible:ring-offset-2 lg:hidden"
          >
            <BrandLockup size={34} />
          </Link>
          {children}
        </div>
      </main>
    </div>
  )
}

function Feature({ title, desc }: { title: string; desc: string }) {
  return (
    <div className="border-cc-cyan-500/40 border-l-2 pl-3">
      <dt className="font-bold font-mono text-[11px] text-cc-cyan-400 uppercase tracking-wider">
        {title}
      </dt>
      <dd className="mt-0.5 text-[12.5px] text-[color:var(--hero-text-muted)]">{desc}</dd>
    </div>
  )
}
