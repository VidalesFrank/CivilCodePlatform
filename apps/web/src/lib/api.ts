/**
 * Thin fetch wrapper that always sends cookies (credentials: 'include')
 * and parses JSON responses. Throws on non-2xx with a typed error.
 */

export class ApiError extends Error {
  status: number
  body: unknown

  constructor(status: number, message: string, body: unknown) {
    super(message)
    this.status = status
    this.body = body
  }
}

const API_BASE = process.env.NEXT_PUBLIC_API_URL ?? 'http://localhost:8000'

// Endpoints exentos de auto-refresh (evita bucles).
const AUTH_EXEMPT = ['/api/v1/auth/login', '/api/v1/auth/refresh', '/api/v1/auth/register']

// Promesa compartida: si varias requests reciben 401 a la vez, todas esperan al mismo refresh.
let refreshPromise: Promise<boolean> | null = null

async function tryRefresh(): Promise<boolean> {
  if (refreshPromise) return refreshPromise
  refreshPromise = (async () => {
    try {
      const res = await fetch(`${API_BASE}/api/v1/auth/refresh`, {
        method: 'POST',
        credentials: 'include',
      })
      return res.ok
    } catch {
      return false
    } finally {
      // Permite siguientes intentos cuando venza otra vez
      setTimeout(() => {
        refreshPromise = null
      }, 100)
    }
  })()
  return refreshPromise
}

export async function api<T = unknown>(path: string, init: RequestInit = {}): Promise<T> {
  const url = path.startsWith('http') ? path : `${API_BASE}${path}`
  const headers = new Headers(init.headers)
  if (init.body && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }

  let res = await fetch(url, { ...init, credentials: 'include', headers })

  if (res.status === 401 && !AUTH_EXEMPT.some((p) => path.startsWith(p))) {
    const refreshed = await tryRefresh()
    if (refreshed) {
      res = await fetch(url, { ...init, credentials: 'include', headers })
    } else if (typeof window !== 'undefined' && !window.location.pathname.startsWith('/login')) {
      window.location.href = '/login'
      // Devuelve una promesa que nunca resuelve mientras redirige
      return new Promise<T>(() => {})
    }
  }

  const text = await res.text()
  const body = text ? safeJson(text) : null

  if (!res.ok) {
    const message =
      body && typeof body === 'object' && 'detail' in body
        ? String((body as { detail: unknown }).detail)
        : `HTTP ${res.status}`
    throw new ApiError(res.status, message, body)
  }

  return body as T
}

function safeJson(text: string): unknown {
  try {
    return JSON.parse(text)
  } catch {
    return text
  }
}

// --- Typed auth helpers ---

export interface UserPublic {
  id: string
  email: string
  full_name: string
  is_admin: boolean
}

export const auth = {
  register: (body: { email: string; password: string; full_name: string }) =>
    api<UserPublic>('/api/v1/auth/register', { method: 'POST', body: JSON.stringify(body) }),

  login: (body: { email: string; password: string }) =>
    api<{ user: UserPublic }>('/api/v1/auth/login', {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  logout: () => api<void>('/api/v1/auth/logout', { method: 'POST' }),

  me: () => api<UserPublic>('/api/v1/auth/me'),

  updateMe: (body: { full_name: string }) =>
    api<UserPublic>('/api/v1/auth/me', { method: 'PATCH', body: JSON.stringify(body) }),

  refresh: () => api<UserPublic>('/api/v1/auth/refresh', { method: 'POST' }),
}

// --- Organizations ---

export interface OrganizationWithRole {
  id: string
  name: string
  slug: string
  is_personal: boolean
  role: string
}

export interface Member {
  id: string
  organization_id: string
  user_id: string
  role: string
  email: string
  full_name: string
}

export const organizations = {
  list: () => api<OrganizationWithRole[]>('/api/v1/organizations'),
  members: (organizationId: string) =>
    api<Member[]>(`/api/v1/organizations/${organizationId}/members`),
}

// --- Projects ---

export interface Project {
  id: string
  organization_id: string
  code: string
  name: string
  client: string | null
  location: string | null
  description: string | null
}

export interface CreateProjectBody {
  organization_id: string
  code: string
  name: string
  client?: string | null
  location?: string | null
  description?: string | null
}

export const projects = {
  list: (organizationId?: string) => {
    const q = organizationId ? `?organization_id=${organizationId}` : ''
    return api<Project[]>(`/api/v1/projects${q}`)
  },
  create: (body: CreateProjectBody) =>
    api<Project>('/api/v1/projects', { method: 'POST', body: JSON.stringify(body) }),
  get: (id: string) => api<Project>(`/api/v1/projects/${id}`),
  update: (id: string, body: Partial<Omit<CreateProjectBody, 'organization_id'>>) =>
    api<Project>(`/api/v1/projects/${id}`, { method: 'PATCH', body: JSON.stringify(body) }),
  remove: (id: string) => api<void>(`/api/v1/projects/${id}`, { method: 'DELETE' }),
}

// --- Buildings ---

export interface BuildingRevision {
  id: string
  building_id: string
  revision_number: number
  source: string
  status: string
  notes: string | null
  forces_status?: 'none' | 'queued' | 'importing' | 'loaded' | 'invalid'
  forces_notes?: string | null
}

export interface ForcesSummary {
  status: 'none' | 'queued' | 'importing' | 'loaded' | 'invalid'
  notes: string | null
  n_records: number
  n_elements_with_forces: number
  n_load_cases: number
  load_cases: string[]
}

export interface Building {
  id: string
  project_id: string
  name: string
  active_revision_id: string | null
}

export interface BuildingDetail extends Building {
  revisions: BuildingRevision[]
}

// --- Geometría de revisión (para visor 3D) ---

export interface GeomLevel {
  id: string
  name: string
  elevation: number
  height: number | null
}

export interface GeomNode {
  id: string
  tag: string
  x: number
  y: number
  z: number
  level_id: string | null
}

export interface GeomElement {
  id: string
  tag: string
  kind: string
  level_id: string | null
  section_id: string | null
  node_i_id: string | null
  node_j_id: string | null
  properties: Record<string, unknown>
}

export interface RevisionGeometry {
  levels: GeomLevel[]
  nodes: GeomNode[]
  elements: GeomElement[]
}

export const buildings = {
  listByProject: (projectId: string) =>
    api<Building[]>(`/api/v1/buildings?project_id=${projectId}`),
  create: (body: { project_id: string; name: string }) =>
    api<Building>('/api/v1/buildings', { method: 'POST', body: JSON.stringify(body) }),
  get: (id: string) => api<BuildingDetail>(`/api/v1/buildings/${id}`),
  uploadRevision: async (buildingId: string, file: File) => {
    const form = new FormData()
    form.append('file', file)
    const url = `${API_BASE}/api/v1/buildings/${buildingId}/revisions/upload`
    const res = await fetch(url, { method: 'POST', body: form, credentials: 'include' })
    const text = await res.text()
    const body = text ? safeJson(text) : null
    if (!res.ok) {
      const msg =
        body && typeof body === 'object' && 'detail' in body
          ? String((body as { detail: unknown }).detail)
          : `HTTP ${res.status}`
      throw new ApiError(res.status, msg, body)
    }
    return body as BuildingRevision
  },
  dispatchImport: (buildingId: string, revisionId: string) =>
    api<BuildingRevision>(`/api/v1/buildings/${buildingId}/revisions/${revisionId}/import`, {
      method: 'POST',
    }),
  getGeometry: (buildingId: string, revisionId: string) =>
    api<RevisionGeometry>(`/api/v1/buildings/${buildingId}/revisions/${revisionId}/geometry`),
  uploadForces: async (buildingId: string, revisionId: string, file: File) => {
    const form = new FormData()
    form.append('file', file)
    const url = `${API_BASE}/api/v1/buildings/${buildingId}/revisions/${revisionId}/forces/upload`
    const res = await fetch(url, { method: 'POST', body: form, credentials: 'include' })
    const text = await res.text()
    const body = text ? safeJson(text) : null
    if (!res.ok) {
      const msg =
        body && typeof body === 'object' && 'detail' in body
          ? String((body as { detail: unknown }).detail)
          : `HTTP ${res.status}`
      throw new ApiError(res.status, msg, body)
    }
    return body as BuildingRevision
  },
  getForcesSummary: (buildingId: string, revisionId: string) =>
    api<ForcesSummary>(`/api/v1/buildings/${buildingId}/revisions/${revisionId}/forces/summary`),
  getBeamGroups: (buildingId: string, revisionId: string, levelId?: string) => {
    const q = levelId ? `?level_id=${levelId}` : ''
    return api<BeamGroupsResponse>(
      `/api/v1/buildings/${buildingId}/revisions/${revisionId}/beam-groups${q}`,
    )
  },
  getColumnStacks: (buildingId: string, revisionId: string, xyTolM = 0.3) =>
    api<ColumnStacksResponse>(
      `/api/v1/buildings/${buildingId}/revisions/${revisionId}/column-stacks?xy_tol_m=${xyTolM}`,
    ),
}

export interface ColumnStackElement {
  element_id: string
  tag: string
  section_name: string | null
  level_id: string | null
  level_name: string | null
  z_bottom: number
  z_top: number
  length_m: number
  flipped: boolean
  xy_mid: [number, number]
}

export interface ColumnStackPublic {
  id: string
  xy: [number, number]
  z_bottom: number
  z_top: number
  total_height_m: number
  n_stories: number
  elements: ColumnStackElement[]
}

export interface ColumnStacksResponse {
  n_columns: number
  n_stacks: number
  xy_tol_m: number
  stacks: ColumnStackPublic[]
}

export interface BeamGroupSpan {
  element_id: string
  tag: string
  section_name: string | null
  offset_m: number
  length_m: number
  flipped: boolean
  ni: [number, number, number]
  nj: [number, number, number]
}

export interface BeamGroupPublic {
  id: string
  level_id: string | null
  total_length_m: number
  n_spans: number
  direction: [number, number, number]
  origin: [number, number, number]
  end: [number, number, number]
  supports_m: number[]
  spans: BeamGroupSpan[]
}

export interface BeamGroupsResponse {
  level_id: string | null
  n_beams: number
  n_groups: number
  groups: BeamGroupPublic[]
}

// --- Analysis runs ---

export interface AnalysisRun {
  id: string
  building_revision_id: string
  created_by_user_id: string
  kind: string
  status: 'pending' | 'running' | 'completed' | 'failed'
  inputs: Record<string, unknown>
  result_summary: Record<string, unknown> | null
  log: string | null
  started_at: string | null
  completed_at: string | null
  created_at: string
}

export const analyses = {
  list: (buildingId: string, revisionId: string) =>
    api<AnalysisRun[]>(`/api/v1/buildings/${buildingId}/revisions/${revisionId}/analyses`),
  create: (buildingId: string, revisionId: string, kind = 'quick_check') =>
    api<AnalysisRun>(`/api/v1/buildings/${buildingId}/revisions/${revisionId}/analyses`, {
      method: 'POST',
      body: JSON.stringify({ kind }),
    }),
  get: (runId: string) => api<AnalysisRun>(`/api/v1/analyses/${runId}`),
}

// --- Beam designs ---

export interface BeamDesignConfig {
  fc_mpa: number
  fy_mpa: number
  fys_mpa: number
  cover_mm: number
  ductility: 'DES' | 'DMO' | 'Ninguna'
  live_load_kN_m2: number
  dead_extra_kN_m2: number
  tributary_width_m: number
}

export interface BeamDesign {
  id: string
  building_revision_id: string
  created_by_user_id: string
  name: string
  element_ids: string[]
  config: BeamDesignConfig
  status: 'pending' | 'running' | 'completed' | 'completed_with_warnings' | 'failed'
  result_summary: Record<string, unknown> | null
  log: string | null
  started_at: string | null
  completed_at: string | null
  created_at: string
}

// --- Stats overview ---

export interface RecentActivityItem {
  kind: 'import' | 'analysis' | 'design'
  label: string
  project_name: string | null
  project_id: string | null
  building_id: string | null
  revision_id: string | null
  status: string | null
  created_at: string
}

export interface OverviewStats {
  n_projects: number
  n_buildings: number
  n_revisions_total: number
  n_revisions_imported: number
  n_analyses_total: number
  n_analyses_completed: number
  n_designs_total: number
  n_designs_completed: number
  recent_activity: RecentActivityItem[]
}

export const stats = {
  overview: (projectId?: string) =>
    api<OverviewStats>(
      projectId ? `/api/v1/stats/overview?project_id=${projectId}` : '/api/v1/stats/overview',
    ),
}

// --- Column designs ---

export interface ColumnDesignConfig {
  fc_mpa: number
  fy_mpa: number
  fys_mpa: number
  cover_mm: number
  ductility: 'DES' | 'DMO' | 'Ninguna'
  rho_long_target: number
  tributary_area_m2: number
  levels_above: number
  dead_slab_kN_m2: number
  live_kN_m2: number
  Pu_kN?: number | null
  Mux_kNm?: number | null
  Muy_kNm?: number | null
  Vu_kN?: number | null
  // ── Modo envolvente real (desde element_forces ETABS) ──
  use_forces?: boolean
  combo_gravity?: string[]
  combo_axial_max?: string[]
  combo_moment_max?: string[]
  group_by_stack?: boolean
  xy_tol_m?: number
  // Dimensiones por defecto cuando el importer no linkeó la sección
  default_b_cm?: number
  default_h_cm?: number
}

export interface ColumnDesign {
  id: string
  building_revision_id: string
  created_by_user_id: string
  name: string
  element_ids: string[]
  config: ColumnDesignConfig
  status: 'pending' | 'running' | 'completed' | 'completed_with_warnings' | 'failed'
  result_summary: Record<string, unknown> | null
  log: string | null
  started_at: string | null
  completed_at: string | null
  created_at: string
}

export const columnDesigns = {
  list: (buildingId: string, revisionId: string) =>
    api<ColumnDesign[]>(`/api/v1/buildings/${buildingId}/revisions/${revisionId}/column-designs`),
  createByLevel: (
    buildingId: string,
    revisionId: string,
    levelId: string,
    config: Partial<ColumnDesignConfig>,
  ) =>
    api<ColumnDesign>(
      `/api/v1/buildings/${buildingId}/revisions/${revisionId}/column-designs/by-level`,
      { method: 'POST', body: JSON.stringify({ level_id: levelId, config }) },
    ),
  create: (
    buildingId: string,
    revisionId: string,
    body: { name: string; element_ids: string[]; config: Partial<ColumnDesignConfig> },
  ) =>
    api<ColumnDesign>(`/api/v1/buildings/${buildingId}/revisions/${revisionId}/column-designs`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  get: (id: string) => api<ColumnDesign>(`/api/v1/column-designs/${id}`),
  dxfUrl: (id: string) => `/api/v1/column-designs/${id}/dxf`,
  pdfUrl: (id: string) => `/api/v1/column-designs/${id}/pdf`,
}

// --- Wall designs ---

export interface WallDesignConfig {
  fc_mpa: number
  fy_mpa: number
  cover_mm: number
  ductility: 'DES' | 'DMO' | 'Ninguna'
  rho_h_target: number
  rho_v_target: number
  Pu_kN: number
  Vu_kN: number
  Mu_kNm: number
  t_cm?: number | null
  Lw_cm?: number | null
  hw_cm?: number | null
}

export interface WallDesign {
  id: string
  building_revision_id: string
  created_by_user_id: string
  name: string
  element_ids: string[]
  config: WallDesignConfig
  status: 'pending' | 'running' | 'completed' | 'completed_with_warnings' | 'failed'
  result_summary: Record<string, unknown> | null
  log: string | null
  started_at: string | null
  completed_at: string | null
  created_at: string
}

export const wallDesigns = {
  list: (buildingId: string, revisionId: string) =>
    api<WallDesign[]>(`/api/v1/buildings/${buildingId}/revisions/${revisionId}/wall-designs`),
  createByLevel: (
    buildingId: string,
    revisionId: string,
    levelId: string,
    config: Partial<WallDesignConfig>,
  ) =>
    api<WallDesign>(
      `/api/v1/buildings/${buildingId}/revisions/${revisionId}/wall-designs/by-level`,
      { method: 'POST', body: JSON.stringify({ level_id: levelId, config }) },
    ),
}

// --- Footing designs ---

export interface FootingDesignConfig {
  fc_mpa: number
  fy_mpa: number
  cover_mm: number
  Pu_kN: number
  P_serv_kN?: number | null
  q_adm_kPa: number
  gamma_soil_kN_m3: number
  overburden_depth_m: number
  bc_cm: number
  hc_cm: number
}

export interface FootingDesign {
  id: string
  building_revision_id: string
  created_by_user_id: string
  name: string
  element_ids: string[]
  config: FootingDesignConfig
  status: 'pending' | 'running' | 'completed' | 'completed_with_warnings' | 'failed'
  result_summary: Record<string, unknown> | null
  log: string | null
  started_at: string | null
  completed_at: string | null
  created_at: string
}

export const footingDesigns = {
  list: (buildingId: string, revisionId: string) =>
    api<FootingDesign[]>(`/api/v1/buildings/${buildingId}/revisions/${revisionId}/footing-designs`),
  createByLevel: (
    buildingId: string,
    revisionId: string,
    levelId: string,
    config: Partial<FootingDesignConfig>,
  ) =>
    api<FootingDesign>(
      `/api/v1/buildings/${buildingId}/revisions/${revisionId}/footing-designs/by-level`,
      { method: 'POST', body: JSON.stringify({ level_id: levelId, config }) },
    ),
}

export const designs = {
  list: (buildingId: string, revisionId: string) =>
    api<BeamDesign[]>(`/api/v1/buildings/${buildingId}/revisions/${revisionId}/beam-designs`),
  createByLevel: (
    buildingId: string,
    revisionId: string,
    levelId: string,
    config: Partial<BeamDesignConfig>,
  ) =>
    api<BeamDesign>(
      `/api/v1/buildings/${buildingId}/revisions/${revisionId}/beam-designs/by-level`,
      { method: 'POST', body: JSON.stringify({ level_id: levelId, config }) },
    ),
  create: (
    buildingId: string,
    revisionId: string,
    name: string,
    elementIds: string[],
    config: Partial<BeamDesignConfig>,
  ) =>
    api<BeamDesign>(`/api/v1/buildings/${buildingId}/revisions/${revisionId}/beam-designs`, {
      method: 'POST',
      body: JSON.stringify({ name, element_ids: elementIds, config }),
    }),
  get: (designId: string) => api<BeamDesign>(`/api/v1/beam-designs/${designId}`),
  dxfUrl: (designId: string) => `${API_BASE}/api/v1/beam-designs/${designId}/export/dxf`,
  pdfUrl: (designId: string) => `${API_BASE}/api/v1/beam-designs/${designId}/export/pdf`,
}

// =============================================================================
// Flujo de proyecto (docs/product/flujo-proyecto.md): datos base, requisitos,
// semáforo, paquetes de resultados, combinaciones y diseño genérico.
// =============================================================================

async function uploadMultipart<T>(path: string, file: File): Promise<T> {
  const form = new FormData()
  form.append('file', file)
  const res = await fetch(`${API_BASE}${path}`, {
    method: 'POST',
    body: form,
    credentials: 'include',
  })
  const text = await res.text()
  const body = text ? safeJson(text) : null
  if (!res.ok) {
    const msg =
      body && typeof body === 'object' && 'detail' in body
        ? String((body as { detail: unknown }).detail)
        : `HTTP ${res.status}`
    throw new ApiError(res.status, msg, body)
  }
  return body as T
}

/** Texto legible de un error de la API (FastAPI devuelve `detail` string o lista de errores). */
export function apiErrorMessage(err: unknown, fallback = 'Error de red'): string {
  if (err instanceof ApiError) {
    const b = err.body as { detail?: unknown } | null
    if (b && Array.isArray(b.detail)) {
      return b.detail
        .map((d: { loc?: unknown[]; msg?: string }) =>
          [Array.isArray(d.loc) ? d.loc.slice(1).join('.') : '', d.msg].filter(Boolean).join(': '),
        )
        .join(' · ')
    }
    return err.message
  }
  return err instanceof Error ? err.message : fallback
}

// --- Datos base de diseño ---

export type Dissipation = 'DES' | 'DMO' | 'DMI'
export type Fuente = 'usuario' | 'municipio' | 'tabla' | 'por defecto' | 'sin definir'
export type Familia = 'cimentacion' | 'columnas' | 'vigas' | 'muros' | 'losas'
export type PorFamilia = Partial<Record<Familia, number | null>>

export interface SismoInput {
  municipio_codigo?: string | null
  Aa?: number | null
  Av?: number | null
  Ae?: number | null
  Ad?: number | null
  zona?: 'baja' | 'intermedia' | 'alta' | null
  perfil_suelo?: 'A' | 'B' | 'C' | 'D' | 'E' | 'F' | null
  Fa?: number | null
  Fv?: number | null
  microzonificacion?: string | null
  grupo_uso?: 'I' | 'II' | 'III' | 'IV' | null
  I?: number | null
  sistema_estructural?: string | null
  sistema_id?: string | null
  R0?: number | null
  phi_a?: number | null
  phi_p?: number | null
  phi_r?: number | null
  disipacion?: Dissipation | null
}

export interface MaterialesInput {
  fc_MPa?: PorFamilia
  fy_MPa?: number | null
  fyt_MPa?: number | null
  recubrimiento_mm?: PorFamilia
}

export interface SueloInput {
  estudio?: string | null
  q_adm_static_kPa?: number | null
  q_adm_seismic_kPa?: number | null
  q_adm_is_net?: boolean | null
  gamma_kN_m3?: number | null
  gamma_sat_kN_m3?: number | null
  mu_base?: number | null
  Df_m?: number | null
  phi_deg?: number | null
  K0?: number | null
  nivel_freatico_m?: number | null
  a_max_g?: number | null
}

export interface EmpresaInput {
  umbral_cd?: number | null
  allowed_bars?: string[] | null
  aggregate_max_mm?: number | null
  preferencias?: Record<string, unknown>
}

export type SectionKind = 'beam' | 'joist' | 'column'

export interface DesignSettingsInput {
  sismo: SismoInput
  materiales: MaterialesInput
  suelo: SueloInput
  empresa: EmpresaInput
  section_classification?: Record<string, SectionKind>
}

export interface SectionCatalogEntry {
  name: string
  width_m: number
  depth_m: number
  fc_mpa: number
  design_type: string
  kind: SectionKind
  source: 'override' | 'prefix' | 'default' | 'etabs'
}

export interface SectionsCatalog {
  sections: SectionCatalogEntry[]
  section_classification: Record<string, SectionKind>
  load_cases: string[]
  stories: string[]
}

export interface ValorResuelto {
  valor: unknown
  fuente: Fuente
  nota?: string | null
}

/** resuelto[grupo][campo] = ValorResuelto, o (fc_MPa / recubrimiento_mm) por familia. */
export type ResueltoGrupo = Record<string, ValorResuelto | Record<string, ValorResuelto>>

export interface Municipio {
  codigo: string
  municipio: string
  departamento: string
  Aa: number
  Av: number
  Ae: number
  Ad: number
  zona: 'baja' | 'intermedia' | 'alta'
}

export interface DesignSettingsPublic {
  project_id: string
  entrada: DesignSettingsInput
  resuelto: Record<'sismo' | 'materiales' | 'suelo' | 'empresa', ResueltoGrupo>
  advertencias: string[]
  municipio: Municipio | null
  updated_at: string | null
}

export interface SeismicReference {
  municipio: Municipio
  perfil: string | null
  Fa: number | null
  Fv: number | null
  grupo_uso: string | null
  I: number | null
  disipacion_sugerida: Dissipation
  notas: string[]
}

export const designSettings = {
  get: (projectId: string) =>
    api<DesignSettingsPublic>(`/api/v1/projects/${projectId}/design-settings`),
  put: (projectId: string, body: DesignSettingsInput) =>
    api<DesignSettingsPublic>(`/api/v1/projects/${projectId}/design-settings`, {
      method: 'PUT',
      body: JSON.stringify(body),
    }),
}

export const despieceVigasPro = {
  catalog: (projectId: string, revisionId?: string) => {
    const q = revisionId ? `?building_revision_id=${revisionId}` : ''
    return api<SectionsCatalog>(`/api/v1/projects/${projectId}/design/sections-catalog${q}`)
  },
  exportUrl: (
    projectId: string,
    opts: { revisionId?: string; layout?: 'pliego' | 'detalle'; kind?: 'beam' | 'joist' | 'all'; fmt?: 'dxf' | 'dwg' } = {},
  ) => {
    const fmt = opts.fmt ?? 'dwg'
    const params = new URLSearchParams()
    if (opts.revisionId) params.set('building_revision_id', opts.revisionId)
    if (opts.layout) params.set('layout', opts.layout)
    if (opts.kind) params.set('kind', opts.kind)
    const qs = params.toString()
    return `/api/v1/projects/${projectId}/export/despiece-vigas-pro.${fmt}${qs ? `?${qs}` : ''}`
  },
}

export type StructuralMaterial =
  | 'concreto_reforzado'
  | 'mamposteria'
  | 'acero_estructural'
  | 'madera'
export type StructuralFamily = 'porticos' | 'muros_carga' | 'combinado' | 'dual'
export type SeismicZone = 'baja' | 'intermedia' | 'alta'

export interface StructuralSystem {
  id: string
  familia: StructuralFamily
  material: StructuralMaterial
  disipacion: Dissipation
  R0: number
  Omega0: number
  Cd: number
  altura_max_m: number | null
  zonas_permitidas: SeismicZone[]
  descripcion: string
  tabla: string
  notas: string[]
}

export interface FactorOption {
  id: string
  valor: number
  titulo: string
  descripcion: string
}

export interface StructuralSystemsResponse {
  systems: StructuralSystem[]
  phi_a_options: FactorOption[]
  phi_p_options: FactorOption[]
  phi_r_options: FactorOption[]
}

export interface ComputeRResponse {
  sistema: {
    id: string
    descripcion: string
    R0: number
    disipacion: Dissipation
    material: StructuralMaterial
    tabla: string
  }
  phi_a: number
  phi_p: number
  phi_r: number
  R: number
  advertencia_zona: string | null
}

export const reference = {
  municipios: (q: string, limit = 12) =>
    api<Municipio[]>(`/api/v1/reference/municipios?q=${encodeURIComponent(q)}&limit=${limit}`),
  seismic: (municipio: string, perfil?: string | null, grupoUso?: string | null) => {
    const p = new URLSearchParams({ municipio })
    if (perfil) p.set('perfil', perfil)
    if (grupoUso) p.set('grupo_uso', grupoUso)
    return api<SeismicReference>(`/api/v1/reference/seismic?${p.toString()}`)
  },
  structuralSystems: (opts: {
    material?: StructuralMaterial
    disipacion?: Dissipation
    familia?: StructuralFamily
    zona?: SeismicZone
  } = {}) => {
    const p = new URLSearchParams()
    if (opts.material) p.set('material', opts.material)
    if (opts.disipacion) p.set('disipacion', opts.disipacion)
    if (opts.familia) p.set('familia', opts.familia)
    if (opts.zona) p.set('zona', opts.zona)
    const qs = p.toString()
    return api<StructuralSystemsResponse>(
      `/api/v1/reference/structural-systems${qs ? `?${qs}` : ''}`,
    )
  },
  computeR: (opts: {
    sistema_id: string
    phi_a?: number
    phi_p?: number
    phi_r?: number
    zona?: SeismicZone
  }) => {
    const p = new URLSearchParams({ sistema_id: opts.sistema_id })
    if (opts.phi_a !== undefined) p.set('phi_a', String(opts.phi_a))
    if (opts.phi_p !== undefined) p.set('phi_p', String(opts.phi_p))
    if (opts.phi_r !== undefined) p.set('phi_r', String(opts.phi_r))
    if (opts.zona) p.set('zona', opts.zona)
    return api<ComputeRResponse>(`/api/v1/reference/structural-systems/compute-R?${p.toString()}`)
  },
}

// --- Catálogo de tipos de diseño y requisitos ---

export type RequirementKind =
  | 'model_table'
  | 'results_table'
  | 'user_param'
  | 'project_setting'
  | 'manual_input'

export interface DesignRequirement {
  id: string
  kind: RequirementKind
  label: string
  etabs_tables: string[]
  required: boolean
  required_by_level: Partial<Record<Dissipation, boolean>>
  params: string[]
  settings: string[]
  how_to: string
  note: string
}

export type RequirementStatus = 'satisfied' | 'partial' | 'missing' | 'input'

export interface EvaluatedRequirement extends DesignRequirement {
  status: RequirementStatus
  detail: string
  suggestion?: Record<string, string>
}

export interface DesignTypeSummary {
  element_type: string
  code: string
  module_version: string
  module: string
  source: 'model' | 'manual'
  description: string
  demands_required: boolean
  input_variants: string[]
  reinforcement_variants: string[]
  params: Record<string, string>
  requirements: DesignRequirement[]
}

/** Tipo de un campo según `describe_type` del API. */
export type SchemaType =
  | string
  | { $ref: string }
  | { enum: (string | number)[]; name?: string }
  | { nullable: SchemaType }
  | { array: SchemaType }
  | { tuple: SchemaType[] }
  | { map: { key: SchemaType; value: SchemaType } }
  | { anyOf: SchemaType[] }

export interface SchemaField {
  name: string
  type: SchemaType
  required?: boolean
  default?: unknown
}

export interface SchemaClass {
  doc: string
  fields: SchemaField[]
}

export interface TypeSchema {
  root: SchemaType
  definitions: Record<string, SchemaClass>
}

export interface DesignTypeDetail extends DesignTypeSummary {
  input_schema: Record<string, TypeSchema>
  reinforcement_schema: Record<string, TypeSchema>
  demand_schema: TypeSchema
  options_schema: TypeSchema
}

export const designTypes = {
  list: () => api<DesignTypeSummary[]>('/api/v1/design-types'),
  get: (elementType: string) => api<DesignTypeDetail>(`/api/v1/design-types/${elementType}`),
}

// --- Semáforo («Datos requeridos») ---

export type ReadinessStatus = 'ready' | 'ready_with_warnings' | 'blocked'

export interface ReadinessIssue {
  id: string
  label: string
  status: RequirementStatus
  detail: string
}

export interface TypeReadiness {
  element_type: string
  source: 'model' | 'manual'
  dissipation: Dissipation
  dissipation_source: string
  status: ReadinessStatus
  requirements: EvaluatedRequirement[]
  missing: ReadinessIssue[]
  warnings: ReadinessIssue[]
}

export interface TableLoaded {
  loaded: boolean
  detail: string
  package?: Record<string, unknown>
}

export interface CombinationSummary {
  defined: string[]
  service: number
  factored: number
  seismic: number
  gravity_suggestion: string | null
  source: string
}

export interface RevisionReadiness {
  revision_id: string
  project_id: string
  revision_status: string
  project_settings_available: boolean
  tables: Record<string, TableLoaded>
  combinations: CombinationSummary
  summary: Record<ReadinessStatus, number>
  types: TypeReadiness[]
}

export interface ProjectReadiness {
  project_id: string
  project_settings_available: boolean
  summary: Record<ReadinessStatus, number>
  types: TypeReadiness[]
}

interface ReadinessQuery {
  types?: string[]
  dissipation?: Dissipation | null
  params?: Record<string, unknown>
}

function readinessQs(q: ReadinessQuery): string {
  const p = new URLSearchParams()
  if (q.types?.length) p.set('types', q.types.join(','))
  if (q.dissipation) p.set('dissipation', q.dissipation)
  if (q.params && Object.keys(q.params).length) p.set('params', JSON.stringify(q.params))
  const s = p.toString()
  return s ? `?${s}` : ''
}

export const readiness = {
  revision: (revisionId: string, q: ReadinessQuery = {}) =>
    api<RevisionReadiness>(
      `/api/v1/buildings/revisions/${revisionId}/design-readiness${readinessQs(q)}`,
    ),
  project: (projectId: string, q: ReadinessQuery = {}) =>
    api<ProjectReadiness>(`/api/v1/projects/${projectId}/design-readiness${readinessQs(q)}`),
}

// --- Paquetes de resultados ETABS y combinaciones ---

export interface ResultPackage {
  id: string
  filename: string
  status: 'queued' | 'importing' | 'loaded' | 'invalid' | string
  notes: string | null
  tables: Record<string, unknown>
  created_at: string | null
}

export interface ResultsListing {
  packages: ResultPackage[]
  tables: Record<string, TableLoaded>
  legacy_forces: { status: string | null; notes: string | null }
}

export type ComboRole = 'service' | 'factored' | 'component' | 'mixed' | 'unknown'

export interface CombinationItem {
  id: string
  name: string
  kind: string | null
  members: unknown
  classification: Record<string, unknown> | null
  override: { role?: ComboRole; seismic?: boolean } | null
  effective: {
    role: ComboRole | null
    seismic: boolean | null
    wind: boolean | null
    envelope: boolean | null
    overridden: string[] | null
  }
}

export interface CombinationsListing {
  source: 'e2k' | 'none'
  combinations: CombinationItem[]
}

export const revisionResults = {
  upload: (revisionId: string, file: File) =>
    uploadMultipart<ResultPackage>(`/api/v1/buildings/revisions/${revisionId}/results`, file),
  list: (revisionId: string) =>
    api<ResultsListing>(`/api/v1/buildings/revisions/${revisionId}/results`),
}

export const combinations = {
  list: (revisionId: string) =>
    api<CombinationsListing>(`/api/v1/buildings/revisions/${revisionId}/combinations`),
  override: (
    revisionId: string,
    overrides: Record<string, { role?: ComboRole; seismic?: boolean } | null>,
  ) =>
    api<CombinationsListing>(`/api/v1/buildings/revisions/${revisionId}/combinations`, {
      method: 'PATCH',
      body: JSON.stringify({ overrides }),
    }),
}

// --- Diseño genérico de elementos ---

export type ElementDesignStatus = 'pending' | 'running' | 'ok' | 'warn' | 'fail' | 'error'

export interface DesignCheck {
  id: string
  clause: string
  description: string
  kind: 'cd' | 'ratio'
  value: number
  limit: number
  passes: boolean
  demand: number | null
  capacity: number | null
  unit: string
  governing_combo: string | null
  equation: string
  note: string
}

export interface TraceStep {
  title: string
  clause: string
  equation: string
  result: string
}

export interface DesignResultJson {
  element_type: string
  module_version: string
  status: 'ok' | 'warn' | 'fail'
  checks: DesignCheck[]
  governing: DesignCheck | null
  warnings: string[]
  trace: TraceStep[]
  reinforcement: Record<string, unknown> | null
  reinforcement_type: string | null
}

export type Confianza = 'baja' | 'normal' | 'alta'
export type RevisionFuente = 'manual' | 'import' | 'plano'

export interface ElementDesignSummary {
  id: string
  batch_id: string
  project_id: string
  building_revision_id: string | null
  element_type: string
  label: string
  group_key: string | null
  element_ids: string[]
  mode: 'design' | 'check' | string
  dissipation: Dissipation
  status: ElementDesignStatus
  governing: DesignCheck | null
  n_checks: number
  n_failed: number
  n_warnings: number
  module_version: string | null
  error: string | null
  started_at: string | null
  completed_at: string | null
  created_at: string
  // Revisión (null si mode === 'design')
  confianza?: Confianza | null
  fuente?: RevisionFuente | null
  plano_ref?: string | null
}

export interface SettingsSnapshot {
  origen?: Record<string, string>
  heredado?: boolean
  proyecto?: Record<string, unknown>
  solicitud?: Record<string, unknown>
}

export interface ElementDesignPublic extends ElementDesignSummary {
  created_by_user_id: string
  scope: Record<string, unknown>
  options: Record<string, unknown>
  params: Record<string, unknown>
  manual_input: Record<string, unknown> | null
  manual_demands: Record<string, unknown>[] | null
  provided_reinforcement: Record<string, unknown> | null
  input: Record<string, unknown> | null
  demands: Record<string, unknown>[] | null
  result: DesignResultJson | null
  adapter_notes: string[]
  module_name: string | null
  module_code: string | null
  task_id: string | null
  settings_snapshot: SettingsSnapshot | null
}

export interface CreateElementDesignBody {
  element_type: string
  building_revision_id?: string | null
  element_ids?: string[]
  level_id?: string | null
  label?: string
  dissipation?: Dissipation | null
  inherit_project_settings?: boolean
  options?: Record<string, unknown>
  params?: Record<string, unknown>
  input?: Record<string, unknown> | null
  demands?: Record<string, unknown>[] | null
  reinforcement?: Record<string, unknown> | null
  confianza?: Confianza | null
  fuente?: RevisionFuente | null
  plano_ref?: string | null
  run?: boolean
}

export interface CreateElementDesignResponse {
  batch_id: string
  designs: ElementDesignSummary[]
  task_id: string | null
}

export interface RerunElementDesignBody {
  dissipation?: Dissipation | null
  options?: Record<string, unknown> | null
  params?: Record<string, unknown> | null
  input?: Record<string, unknown> | null
  demands?: Record<string, unknown>[] | null
  reinforcement?: Record<string, unknown> | null
  clear_reinforcement?: boolean
  refresh_project_settings?: boolean
  confianza?: Confianza | null
  fuente?: RevisionFuente | null
  plano_ref?: string | null
}

export interface ElementDesignFilter {
  element_type?: string
  building_revision_id?: string
  status?: string
  mode?: 'design' | 'check'
  batch_id?: string
  limit?: number
}

export const elementDesigns = {
  create: (projectId: string, body: CreateElementDesignBody) =>
    api<CreateElementDesignResponse>(`/api/v1/projects/${projectId}/element-designs`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  list: (projectId: string, f: ElementDesignFilter = {}) => {
    const p = new URLSearchParams()
    for (const [k, v] of Object.entries(f)) if (v !== undefined && v !== '') p.set(k, String(v))
    const s = p.toString()
    return api<ElementDesignSummary[]>(
      `/api/v1/projects/${projectId}/element-designs${s ? `?${s}` : ''}`,
    )
  },
  get: (id: string) => api<ElementDesignPublic>(`/api/v1/element-designs/${id}`),
  rerun: (id: string, body: RerunElementDesignBody = {}) =>
    api<ElementDesignPublic>(`/api/v1/element-designs/${id}/run`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  remove: (id: string, batch = false) =>
    api<void>(`/api/v1/element-designs/${id}${batch ? '?batch=true' : ''}`, { method: 'DELETE' }),
  /** Descarga la memoria .docx de una revisión. Sólo válido si mode === 'check' y status final. */
  async downloadRevisionReport(id: string, filename?: string): Promise<void> {
    await downloadBlob(
      `${API_BASE}/api/v1/element-designs/${id}/report?format=docx`,
      filename ?? `revision-${id.slice(0, 8)}.docx`,
    )
  },
  /** Descarga la memoria consolidada del proyecto con TODAS las revisiones. */
  async downloadProjectRevisionsReport(
    projectId: string,
    opts: { onlyFailing?: boolean; buildingRevisionId?: string; filename?: string } = {},
  ): Promise<void> {
    const p = new URLSearchParams({ format: 'docx' })
    if (opts.onlyFailing) p.set('only_failing', 'true')
    if (opts.buildingRevisionId) p.set('building_revision_id', opts.buildingRevisionId)
    await downloadBlob(
      `${API_BASE}/api/v1/projects/${projectId}/revisions/report?${p.toString()}`,
      opts.filename ?? `revisiones_${projectId.slice(0, 8)}.docx`,
    )
  },
  /** Descarga el DXF del diseño/revisión. */
  async downloadDxf(
    id: string,
    opts: { filename?: string; style?: 'baseline' | 'professional' } = {},
  ): Promise<void> {
    const p = new URLSearchParams()
    if (opts.style) p.set('style', opts.style)
    const qs = p.toString()
    await downloadBlob(
      `${API_BASE}/api/v1/element-designs/${id}/export.dxf${qs ? `?${qs}` : ''}`,
      opts.filename ?? `diseno_${id.slice(0, 8)}.dxf`,
    )
  },
  /** Descarga el DWG nativo del diseño/revisión (ODA File Converter). */
  async downloadDwg(
    id: string,
    opts: { filename?: string; style?: 'baseline' | 'professional' } = {},
  ): Promise<void> {
    const p = new URLSearchParams()
    if (opts.style) p.set('style', opts.style)
    const qs = p.toString()
    await downloadBlob(
      `${API_BASE}/api/v1/element-designs/${id}/export.dwg${qs ? `?${qs}` : ''}`,
      opts.filename ?? `diseno_${id.slice(0, 8)}.dwg`,
    )
  },
  /** Descarga el plano consolidado del proyecto (DXF o DWG). */
  async downloadProjectConsolidatedPlan(
    projectId: string,
    opts: {
      fmt?: 'dxf' | 'dwg'
      buildingRevisionId?: string
      includeHookTables?: boolean
      includeQuantities?: boolean
      filename?: string
    } = {},
  ): Promise<void> {
    const fmt = opts.fmt ?? 'dwg'
    const p = new URLSearchParams()
    if (opts.buildingRevisionId) p.set('building_revision_id', opts.buildingRevisionId)
    if (opts.includeHookTables === false) p.set('include_hook_tables', 'false')
    if (opts.includeQuantities === false) p.set('include_quantities', 'false')
    const qs = p.toString()
    await downloadBlob(
      `${API_BASE}/api/v1/projects/${projectId}/export/plano-consolidado.${fmt}${qs ? `?${qs}` : ''}`,
      opts.filename ?? `plano_consolidado_${projectId.slice(0, 8)}.${fmt}`,
    )
  },
  /** Descarga ZIP con todos los DXFs de una revisión del proyecto. */
  async downloadProjectDxfPackage(
    projectId: string,
    opts: {
      buildingRevisionId?: string
      mode?: 'design' | 'check'
      elementType?: string
      onlyFailing?: boolean
      filename?: string
    } = {},
  ): Promise<void> {
    const p = new URLSearchParams()
    if (opts.buildingRevisionId) p.set('building_revision_id', opts.buildingRevisionId)
    if (opts.mode) p.set('mode', opts.mode)
    if (opts.elementType) p.set('element_type', opts.elementType)
    if (opts.onlyFailing) p.set('only_failing', 'true')
    const qs = p.toString()
    await downloadBlob(
      `${API_BASE}/api/v1/projects/${projectId}/element-designs/export.zip${qs ? `?${qs}` : ''}`,
      opts.filename ?? `paquete_dxf_${projectId.slice(0, 8)}.zip`,
    )
  },
}

async function downloadBlob(url: string, fallbackName: string): Promise<void> {
  const res = await fetch(url, { credentials: 'include' })
  if (!res.ok) {
    const text = await res.text()
    const body = text ? safeJson(text) : null
    const message =
      body && typeof body === 'object' && 'detail' in body
        ? String((body as { detail: unknown }).detail)
        : `HTTP ${res.status}`
    throw new ApiError(res.status, message, body)
  }
  const blob = await res.blob()
  const disposition = res.headers.get('content-disposition') || ''
  const match = disposition.match(/filename="?([^";]+)"?/i)
  const name = match?.[1] ?? fallbackName
  const objectUrl = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = objectUrl
  a.download = name
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(objectUrl), 1000)
}
