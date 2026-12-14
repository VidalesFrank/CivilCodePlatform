'use client'

import { ModuleWorkspace } from '@/components/design/ModuleWorkspace'
import { Suspense, use } from 'react'

export default function ModuleDesignPage({
  params,
}: {
  params: Promise<{ id: string; type: string }>
}) {
  const { id, type } = use(params)
  return (
    <Suspense fallback={null}>
      <ModuleWorkspace key={`${id}-${type}`} projectId={id} elementType={type} />
    </Suspense>
  )
}
