'use client'

import { Breadcrumb } from '@/components/shell/Breadcrumb'
import { SettingsIcon, UsersIcon } from '@/components/shell/nav-icons'
import { PageBody, PageHeader } from '@civilcode/ui'
import Link from 'next/link'
import { usePathname } from 'next/navigation'

const TABS = [
  { href: '/settings/profile', label: 'Perfil', Icon: SettingsIcon },
  { href: '/settings/organization', label: 'Organización', Icon: UsersIcon },
]

export default function SettingsLayout({ children }: { children: React.ReactNode }) {
  const pathname = usePathname()
  const current = TABS.find((t) => pathname === t.href || pathname?.startsWith(`${t.href}/`))

  return (
    <div>
      <PageHeader
        width="md"
        title="Ajustes"
        description="Perfil, equipo y preferencias de tu cuenta."
        breadcrumb={
          <Breadcrumb
            items={[
              { href: '/dashboard', label: 'Inicio' },
              { href: '/settings/profile', label: 'Ajustes' },
              { label: current?.label ?? '' },
            ]}
          />
        }
      />

      <PageBody width="md">
        <div className="grid gap-6 lg:grid-cols-[200px_1fr] lg:gap-8">
          <nav aria-label="Secciones de ajustes" className="flex gap-1 lg:flex-col">
            {TABS.map((t) => {
              const active = pathname === t.href || pathname?.startsWith(`${t.href}/`)
              return (
                <Link
                  key={t.href}
                  href={t.href}
                  aria-current={active ? 'page' : undefined}
                  data-active={active}
                  className="cc-sidebar-item lg:mx-0"
                >
                  <t.Icon size={16} className="cc-sidebar-icon" />
                  <span>{t.label}</span>
                </Link>
              )
            })}
          </nav>
          <div className="min-w-0">{children}</div>
        </div>
      </PageBody>
    </div>
  )
}
