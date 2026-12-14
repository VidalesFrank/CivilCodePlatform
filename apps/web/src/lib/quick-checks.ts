import { type Project, organizations as orgsApi, projects as projectsApi } from '@/lib/api'

/** Espacio personal «Chequeos rápidos» (flujo §«Dos formas de trabajar»). */
export const QUICK_PROJECT_NAME = 'Chequeos rápidos'
export const QUICK_PROJECT_CODE = 'RAPIDOS'

export function isQuickProject(p: Pick<Project, 'name' | 'code'>): boolean {
  return p.name === QUICK_PROJECT_NAME && p.code === QUICK_PROJECT_CODE
}

/** Busca el proyecto «Chequeos rápidos» del usuario (org personal) o lo crea. */
export async function findOrCreateQuickProject(): Promise<Project> {
  const orgs = await orgsApi.list()
  const org = orgs.find((o) => o.is_personal) ?? orgs[0]
  if (!org) throw new Error('No pertenece a ninguna organización')
  const list = await projectsApi.list(org.id)
  const found = list.find(isQuickProject)
  if (found) return found
  return projectsApi.create({
    organization_id: org.id,
    code: QUICK_PROJECT_CODE,
    name: QUICK_PROJECT_NAME,
    description:
      'Espacio personal para verificar elementos sueltos sin modelo (una zapata, una viga, un muro de contención…).',
  })
}
