'use client'

import { ModuleHub } from '@/components/shell/ModuleHub'
import { MODULE_ACCENT } from '@/lib/module-accents'
import { MomentIcon } from '@civilcode/icons'

export default function AnalysisPage() {
  return (
    <ModuleHub
      slug="analysis"
      title="Análisis estructural"
      tagline="Chequeos preliminares sobre la geometría importada: masa por nivel, elementos, consistencia. OpenSees (modal + espectral NSR-10) en progreso."
      status="beta"
      phase="Fase 2 · preliminar"
      accent={MODULE_ACCENT.analysis}
      Icon={MomentIcon}
      openTab="analysis"
      highlights={[
        { label: 'Preliminar', value: 'Masa · Rigidez' },
        { label: 'Modal', value: 'OpenSees (pronto)' },
        { label: 'Espectral', value: 'NSR-10 A.2.6' },
        { label: 'Workers', value: 'Celery' },
      ]}
    />
  )
}
