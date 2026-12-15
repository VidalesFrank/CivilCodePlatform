'use client'

import { RevisionWorkspace } from '@/components/design/RevisionWorkspace'
import { use } from 'react'

export default function RevisionTypePage({
  params,
}: {
  params: Promise<{ id: string; type: string }>
}) {
  const { id, type } = use(params)
  return (
    <div className="mx-auto max-w-7xl p-4 sm:p-6 lg:p-8">
      <RevisionWorkspace projectId={id} elementType={type} />
    </div>
  )
}
